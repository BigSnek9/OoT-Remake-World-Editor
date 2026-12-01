"""A chest that appears, or a gate that opens, when a switch is hit or pressed (MAKER.md 10 and 11), by cloning the game's
own group (tasks/STATUS_D.md "Appearing chests: recipe" and "Switch recipes"). Untested in game.

The game does it with a logic module (AINB), not with keys or links: the piece that reacts (a hidden chest with Dynamic
SpawnType 1, or a gate), an EventRequestActor that plays the cutscene, some DestinationAnchors the cutscene's event flow
names, and one `AiGroups` entry in the layout's _Static file that binds those actors (and the switch) to the slots of a
compiled module in romfs/Logic. The module holds the condition and the flag. The ready-made groups
here (PRESETS, GATE_PRESETS...) are the ones the game has with a single switch, so they are the proven ones. Every other pair is built with a generated
module by oot.logic_general (the When ... then ... card); the old `condition` change refuses it (`UNAVAILABLE`) and points to the card.

One-time triggers (MAKER.md 12): the event must fire once and never repeat, even when the switch can turn on and off. We do
not write any logic: the copied module is the game's own, and every module used here sets a saved game-data flag
(TriggerGameDataSetBoolTrue) and reads it back at load (HoldGameDataGetBoolSimple), several with a "first on" / update-once
node. That is how the game keeps its own room one-time, but whether a second press fires the event again is inside the
compiled module (not decoded) and is NOT proven in game; there is only one chest object, so a replay can't duplicate it.
What the build does guard: one switch, one piece, one group per area and kind, and a warning (appear-shared-flag) when the
area holds the game's own copy of the group (the two would share the flag).

Document change (one shape for both):
  {"op": "condition", "set": "<Area>/<Set>", "chest": <hash or "@id">, "on": [<switch hash or "@id">], "style"?: "drop" | "materialize" ("how"?: "drop" | "magic" is the same)}
  {"op": "condition", "set": "<Area>/<Set>", "gate":  <hash or "@id">, "on": [<switch hash or "@id">]}
- `on` empty: nothing is written (an ordinary chest, a gate that stays as it is; a chest can never be lost behind a condition).
- chest: one hit switch (Obj_SwitchHit_A_05) or eye switch (Obj_EyeSwitch_A_02): the chest becomes hidden (SpawnType 1) and
  appears when the switch is hit. A chest of the types that have a *_NoBake twin (Obj_TBox_A_01/02/06) becomes that twin, as
  every appearing chest in the game is.
- chest, style "materialize": a floor switch only; the game's Ganon's Castle room 8 group (magic sparkle instead of the drop-in): no
  SpawnType is set (the module hides and shows the chest: untested in game), the *_NoBake swap stays.
- gate: a floor switch (Obj_StepSwitch_A_01) with an Obj_ForestTemple_SwitchShutter_A_02, or an eye switch with an
  Obj_SwitchShutter_A_05 (the pairs the game uses): the gate opens when the switch is pressed and stays open (one way).
- platform: {"op": "condition", "set", "platform": <hash or "@id">, "on": [<switch>]}: a Jabu-Jabu hit switch (Obj_InsideJabu_Jabu_SwitchHit_A_01)
  with an Obj_InsideJabu_Jabu_MoveFloor_A_01 (the lift): the game's Jabu-Jabu room 1 group. The lift goes down once when the
  switch is hit and stays there (one way). The group's rail (2 points, 16.85 m straight down from the lift) and its trigger areas
  are copied with the lift. The game's module moves the lift only while Link stands far below it; a copy
  of the module (oot.ainb_gen.make_lift_down_module, in the mod's Logic folder) moves it on the switch alone. The drop was seen in
  game; riding it down was not.
- the group's helper objects are copies of the game's, moved with the chest or gate (same offsets); the chest or gate and the
  switch are the user's own pieces (moved into the Static layout when they were in the Dynamic one: the game keeps the whole
  group in one file).
"""
import copy
import hashlib

from . import byml
from .build import ChangeError, W, hexh, mod_key, parse_hash, story_key, to_byml

# chest: switch type -> (the game's group to copy: set, AiGroups Hash, the flag the module keeps)
PRESETS = {
    "Obj_SwitchHit_A_05": ("SpiritTemple/SpiritTemple", 0xa65fbb0f353717d3, "SpiritTemple_Room07_TBox_On"),
    "Obj_EyeSwitch_A_02": ("ForestTemple/ForestTemple", 0xc998efffb2701c43, "ForestTemple_Room08_EyeSwitch_Clear"),
}
# chest, style "materialize" (the magic sparkle instead of the drop-in): switch type -> (set, AiGroups Hash, flag). The game's
# Ganon's Castle room 8 group: floor switch + a big chest with no SpawnType + a PushAirWall_Box, a nested
# Gimmick_TreasureBoxAppear_Magic module (tasks/STATUS_D.md "MATERIALIZING CHEST")
MAGIC_PRESETS = {
    "Obj_StepSwitch_A_01": ("InsideGanonCastle/InsideGanonCastle", 0x27b11d20a7359cec, "InsideGanonCastle_Dungeon_Room08_StepSwitch"),
    # a candle to light (fire, a Deku stick, Din's fire): Spirit Temple room 8 ("Switch to chest: all groups"); untested in game
    "Obj_CandleStick_A_02": ("SpiritTemple/SpiritTemple", 0x4720f181882a914b, "SpiritTemple_Room08_TBox_On_01"),
}
# the same shape from another group, used only when the first one's own set is the one being edited (its saved flag would clash
# with the game's own copy there): (style, switch type) -> (set, AiGroups Hash, flag)
FALLBACK = {
    ("drop", "Obj_EyeSwitch_A_02"): ("GerudoTrainingGround/GerudoTrainingGround", 0x02d9027b6f7ad8e6, "GerudoTrainingGround_Dungeon_Room00_EyeSwitch"),
}
# Presets that were tried in game and failed: kept in code for a later try, but not offered and refused. Remove a row to
# offer it again. (style, switch type) -> what happened.
BROKEN = {
    ("drop", "Obj_EyeSwitch_A_02"): "tried in the game: the chest showed from the start and shooting the eye did nothing (game test, "
                                    "Desert Colossus, Forest Temple room 11's group)",
}
# why a switch is not offered in a style (the greyed reason): the game has no one-switch group of that kind
NO_GROUP = "the game has no such group"
KNOWN_SWITCHES = ("Obj_SwitchHit_A_05", "Obj_EyeSwitch_A_02", "Obj_StepSwitch_A_01", "Obj_CandleStick_A_02")
STYLES = ("drop", "materialize")
# gate: switch type -> (set, AiGroups Hash, the gate type the group opens)
GATE_PRESETS = {
    "Obj_StepSwitch_A_01": ("ForestTemple/ForestTemple", 0x35a672334951436a, "Obj_ForestTemple_SwitchShutter_A_02"),
    "Obj_EyeSwitch_A_02": ("ForestTemple/ForestTemple", 0x82fa1609ab7db9c7, "Obj_SwitchShutter_A_05"),
}
# platform: switch type -> (set, AiGroups Hash, the platform type the group moves). Jabu-Jabu room 1 ("Switch recipes"): a hit
# switch + a lift on a closed 2-point rail + an EventRequestActor + two Areas + a PushAirWall_Cone; the lift goes down once.
PLATFORM_PRESETS = {
    "Obj_InsideJabu_Jabu_SwitchHit_A_01": ("InsideJabuJabuBelly/InsideJabuJabuBelly", 0xcae0e7de0f2c763b, "Obj_InsideJabu_Jabu_MoveFloor_A_01"),
}
# pieces a switch cannot move (they need a new logic module): raising and lowering platforms
PLATFORM = ("MoveFloor", "Elevator", "ExtendingPlatform", "RiseFloor", "RotateFloor", "ElevatorLift")
PLATFORM_ONLY = "the game has one switch-started platform: the Jabu-Jabu lift, with the Jabu-Jabu hit switch"
# what the editor shows greyed, with the reason (also in kit.json "appears" and "opens")
UNAVAILABLE = {
    "enemies": "defeating enemies is set up with the When ... then ... card, not here",
    "several": "more than one condition is set up with the When ... then ... card, not here",
    "toggle": "an object that switches back and forth (state A and B) can't be built yet",
    "platform": "starting a platform is set up with the When ... then ... card (only the Cave Platform can be started)",
}


def preset_for(kind, style, switch_type, set_id=None):
    """the (set, AiGroups Hash, third) of the game group to copy for this switch; the fallback group when the first one is in
    the very set being edited (the two would share a saved flag)"""
    if kind == "gate": return GATE_PRESETS[switch_type]
    if kind == "platform": return PLATFORM_PRESETS[switch_type]
    pre = (MAGIC_PRESETS if style == "materialize" else PRESETS)[switch_type]
    fb = FALLBACK.get((style, switch_type))
    return fb if fb and pre[0] == set_id else pre


def chest_switches():
    """what the chest link mode may highlight, from the presets: {"drop": [switch types], "materialize": [...], "all": [...]}"""
    drop = [t for t in PRESETS if ("drop", t) not in BROKEN]
    mat = [t for t in MAGIC_PRESETS if ("materialize", t) not in BROKEN]
    return {"drop": drop, "materialize": mat, "all": sorted(set(drop) | set(mat))}


def decorate(kit):
    """the kit's chest blocks and pieces from the presets (the one source): `appears.switches` (every switch that works, for
    the link mode), `appears.styles.<style>.switches`, `...unavailableSwitches` (the known switches a style has no group for,
    with the reason) and `triggersChest: [styles]` on each piece that can be a chest's switch"""
    sw = chest_switches()
    ap = dict(kit.get("appears") or {})
    styles = {k: dict(v) for k, v in (ap.get("styles") or {}).items()}
    for style, key in (("drop", "drop"), ("materialize", "materialize")):
        if style in styles:
            styles[style]["switches"] = sw[key]
            styles[style]["unavailableSwitches"] = {t: (NO_GROUP if (style, t) not in BROKEN else "it didn't work when tried in the game")
                                                    for t in KNOWN_SWITCHES if t not in sw[key]}
            styles[style]["broken"] = {t: why for (s2, t), why in BROKEN.items() if s2 == style}
    ap["switches"], ap["styles"] = sw["all"], styles
    pieces = []
    for p in kit.get("pieces", []):
        st = [s for s in ("drop", "materialize") if p.get("type") in sw[s]]
        q = dict(p, triggersChest=st) if st else dict(p)
        if p.get("type") in PLATFORM_PRESETS: q["startsPlatform"] = PLATFORM_PRESETS[p["type"]][2]   # (the one platform this switch starts)
        pieces.append(q)
    return dict(kit, appears=ap, pieces=pieces) if ap else dict(kit, pieces=pieces)


def _template(game, switch_type, kind="chest", style="drop", set_id=None):
    """the game's group for this switch type: (Layout, AiGroups entry, {role: hash}); the roles are switch, era and target
    (the chest, or the gate)"""
    from .build import Layout
    sid, gh, third = preset_for(kind, style, switch_type, set_id)
    gate_type = third if kind in ("gate", "platform") else None
    lay = Layout(game, *sid.split("/"))
    ag = next((g for g in (lay.root.get("Static") or {}).get("AiGroups", []) or [] if int(g["Hash"]) == gh), None)
    if ag is None: raise ChangeError(f"condition: the game's group {hexh(gh)} is not in {sid} (a game update?)")
    roles = {}
    for r in ag.get("References", []):
        if r.get("Id") == "AiGroup": continue
        a = lay.find(int(r["Reference"]))[1]
        t = a["Gyaml"] if a else ""
        if t == switch_type: roles["switch"] = int(r["Reference"])
        elif t == gate_type or (kind == "chest" and t.startswith("Obj_TBox_")): roles["target"] = int(r["Reference"])
        elif t == "EventRequestActor": roles["era"] = int(r["Reference"])
    if kind == "platform":   # (members the event does not link to, like the trigger areas, are copied too)
        taken = set(roles.values()) | {int(l["Dst"]) for l in (lay.find(roles["era"])[1].get("Links") or [])} if "era" in roles else set()
        roles["members"] = [int(r["Reference"]) for r in ag.get("References", []) if r.get("Id") != "AiGroup"]
        roles["extra"] = [int(r["Reference"]) for r in ag.get("References", []) if r.get("Id") != "AiGroup" and int(r["Reference"]) not in taken]
    if set(roles) - {"extra", "members"} != {"switch", "target", "era"}: raise ChangeError(f"condition: the game's group {hexh(gh)} has changed shape")
    return lay, ag, roles


def apply(b, lay, c, cid, made, warn, touched):
    """one `condition` change on layout `lay` (Builder `b`): the log line. Raises ChangeError for a missing piece."""
    kind = "gate" if "gate" in c else "platform" if "platform" in c else "chest"
    style = c.get("style")
    if "how" in c:   # ("how": "drop" | "magic" is the same choice as "style": "drop" | "materialize")
        if c["how"] not in ("drop", "magic"): raise ChangeError("condition: how must be drop or magic")
        how = "materialize" if c["how"] == "magic" else "drop"
        if style is not None and style != how: raise ChangeError("condition: style and how disagree")
        style = how
    style = style or "drop"
    if style not in STYLES: raise ChangeError(f"condition: style must be one of {', '.join(STYLES)}")
    if kind != "chest" and ("style" in c or "how" in c): raise ChangeError(f"condition: a {kind} has no style (only a chest drops in or materializes)")
    if kind == "chest" and "chest" not in c: raise ChangeError("condition: no 'chest' (or 'gate' or 'platform')")
    if sum(k in c for k in ("chest", "gate", "platform")) > 1: raise ChangeError("condition: a chest, a gate or a platform, not several")
    ch = parse_hash(c[kind], made)
    cw, chest = lay.find(ch)
    if chest is None: raise ChangeError(f"condition: no {kind} {hexh(ch)} in {lay.id}")
    tt = str(chest["Gyaml"])
    if kind == "chest" and not tt.startswith("Obj_TBox_"): raise ChangeError(f"condition: {tt} {hexh(ch)} is not a chest")
    on = c.get("on", [])
    if not isinstance(on, list): raise ChangeError("condition: 'on' must be a list of objects")
    if not on: return f"{tt} {hexh(ch)}: no conditions, nothing written"
    if len(on) > 1:
        warn.append(W("error", "condition-unavailable", UNAVAILABLE["several"], change=cid, set=lay.id, hash=ch))
        return f"{tt} {hexh(ch)}: several conditions refused"
    sh = parse_hash(on[0], made)
    sw_file, sw = lay.find(sh)
    if sw is None: raise ChangeError(f"condition: no object {hexh(sh)} in {lay.id} to wait for")
    st = sw["Gyaml"]
    if st.startswith("Enemy_"):
        warn.append(W("error", "condition-unavailable", UNAVAILABLE["enemies"], change=cid, set=lay.id, hash=ch))
        return f"{tt} {hexh(ch)}: an enemy as condition refused"
    presets = GATE_PRESETS if kind == "gate" else PLATFORM_PRESETS if kind == "platform" else MAGIC_PRESETS if style == "materialize" else PRESETS
    if kind == "chest" and (style, st) in BROKEN:
        warn.append(W("error", "condition-unavailable", f"a {st} can't start a chest that way: {BROKEN[(style, st)]}",
                      change=cid, set=lay.id, hash=sh))
        return f"{tt} {hexh(ch)}: {st} refused (tried in game, failed)"
    if st not in presets:
        warn.append(W("error", "condition-source", f"a {st} can't count as a condition for a {kind}"
                      + (" that materializes" if style == "materialize" else "") + ": only "
                      + " or ".join(presets)
                      + f" can ({NO_GROUP} for a {st})",
                      change=cid, set=lay.id, hash=sh))
        return f"{tt} {hexh(ch)}: {st} refused as a condition"
    if kind in ("gate", "platform") and tt != presets[st][2]:
        if kind == "platform":
            warn.append(W("error", "condition-source", f"a {st} starts an {presets[st][2]} (the game's pair); a {tt} can't be started by a switch yet",
                          change=cid, set=lay.id, hash=ch))
        elif any(w in tt for w in PLATFORM):
            warn.append(W("error", "condition-unavailable", UNAVAILABLE["platform"], change=cid, set=lay.id, hash=ch))
        else:
            warn.append(W("error", "condition-source", f"a {st} opens an {presets[st][2]} (the game's pair); a {tt} can't be "
                          "opened by a switch yet", change=cid, set=lay.id, hash=ch))
        return f"{tt} {hexh(ch)}: refused as a gate for {st}"
    used = b.appears
    if (lay.id, ch) in used:
        from . import multi
        raise multi.clash(b, cid, used[(lay.id, ch)], kind)
    kk = kind if style == "drop" else f"{kind}-{style}"
    if (lay.id, kk, st) in used and not c.get("own_flags"):      # (the signal layer renames the copied group's flags to the change's own, `own_flags`: then any number per area. Seen 2026-11-13: a second Cave Platform was refused)
        raise ChangeError(f"condition: {lay.id} already has one {kind} of this kind (change {used[(lay.id, kk, st)]}); "
                          "only one per area and kind, because the module keeps one saved flag")
    if "Static" not in lay.root: raise ChangeError(f"condition: {lay.id} has no Static layout to put the group in")
    used[(lay.id, ch)] = used[(lay.id, kk, st)] = cid

    pre = preset_for(kind, style, st, lay.id)
    tlay, ag, roles = _template(b.game, st, kind, style, lay.id)
    flag = pre[2] if kind == "chest" else None
    ttarget = tlay.find(roles["target"])[1]
    delta = [chest["Translate"][i] - ttarget["Translate"][i] for i in range(3)]

    # the helper objects: the event request actor and every anchor it links to (except the target and the switch)
    era = tlay.find(roles["era"])[1]
    members = set(roles.get("members", []))
    anchors = lambda dst: (tlay.find(dst)[1] or {}).get("Gyaml") == "DestinationAnchor"
    helpers = [roles["era"]] + [int(l["Dst"]) for l in era.get("Links", []) or []
                                if int(l["Dst"]) not in (roles["target"], roles["switch"])
                                and (kind != "platform" or int(l["Dst"]) in members or anchors(int(l["Dst"])))]   # (not the NPC the event also looks at)
    if kind == "platform": helpers += [h for h in roles["extra"] if h not in helpers]
    moved = []
    travel = None      # (a platform: how its path differs from the game's, and which helper pieces sit at the path's far end)
    if kind == "platform":
        # THE PLATFORM'S TRAVEL (seen in testing 2026-11-13: two Cave Platforms on the ground glowed and made a sound but never moved: the game's path, copied, runs 16.85 m
        # STRAIGHT DOWN from the lift). The piece's own settings (oot/options.py: Moves down / up, How far) set the path's far end: the same line as the game's,
        # the chosen length, turned round for "up". The helper pieces the game keeps at the far end (the landing's push wall and its two areas) go with it.
        from . import multi
        trail0 = next(r for r in (tlay.root.get("Static") or {}).get("Rails", []) or [] if int(r["Hash"]) == int(ttarget["Rails"][0]["Dst"]))
        p0, p1 = ([float(v) for v in trail0["Points"][i]["Translate"]] for i in (0, -1))
        tv = [p1[i] - p0[i] for i in range(3)]
        length = sum(v * v for v in tv) ** 0.5
        far = float(multi.state(b, lay, ch, "far", length) or length)
        k = (far / length) * (-1.0 if multi.state(b, lay, ch, "moves", "down") == "up" else 1.0)
        travel = {"p0": p0, "p1": p1, "k": k, "shift": [tv[i] * (k - 1.0) for i in range(3)], "far": far}
    at_end = lambda p: travel is not None and sum((float(p[i]) - travel["p1"][i]) ** 2 for i in range(3)) < sum((float(p[i]) - travel["p0"][i]) ** 2 for i in range(3))
    new_of = {roles["target"]: ch, roles["switch"]: sh}
    for i, th in enumerate(helpers):
        key = f"{cid}#{i}"
        new_of[th] = b.fresh_hash(lay, key, made)
        made[key] = new_of[th]
    statics = lay.root["Static"].setdefault("Actors", [])
    for h, f, a in ((ch, cw, chest), (sh, sw_file, sw)):   # (the game keeps the whole group in the Static layout)
        if f != "Static":
            lay.root[f]["Actors"] = [x for x in lay.root[f]["Actors"] if x is not a]
            statics.append(a)
            moved.append(hexh(h))
    for th in helpers:
        a = copy.deepcopy(tlay.find(th)[1])
        h = new_of[th]
        a["Hash"] = byml.U64(h)
        a["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(h.to_bytes(8, "little"), digest_size=4).digest(), "little"))
        a["Phive"] = {"Placement": {"ID": byml.U64(h)}}
        end = at_end(a["Translate"])      # (a piece of the landing goes where this platform lands)
        a["Translate"] = [float(a["Translate"][i]) + delta[i] + (travel["shift"][i] if end else 0.0) for i in range(3)]
        if a.get("Links"):
            if kind == "platform": a["Links"] = [l for l in a["Links"] if int(l["Dst"]) in new_of]   # (the event's link to Ruto is left out)
            for l in a["Links"]:
                dst = int(l["Dst"])
                if dst not in new_of: raise ChangeError(f"condition: the game's group links to {hexh(dst)}, which is not copied")
                l["Src"], l["Dst"] = byml.U64(h), byml.U64(new_of[dst])
        statics.append(a)
        touched[h] = "add"
        if any(story_key(k, v) for k, v in (a.get("Dynamic") or {}).items()):     # (the group's own event, SpritTemple_Room07_AppearTreasure: the camera turns to the
            b.__dict__.setdefault("group_events", set()).add((lay.id, h))       #  chest as it appears. It is what the group does, so the area check says no "a story scene may play")

    swapped = ""
    if kind == "chest":   # the chest: hidden until the module says so; the *_NoBake twin when there is one
        if style == "drop":   # (the magic group's own chest has no SpawnType: its module hides and shows it; untested in game)
            d = chest.setdefault("Dynamic", {})
            d["SpawnType"] = to_byml(1, d.get("SpawnType"))
        twin = chest["Gyaml"] + "_NoBake"
        if not chest["Gyaml"].endswith("_NoBake") and twin in b.types:
            swapped = f", as {twin}"
            chest["Gyaml"] = twin
    rail_note = ""
    if kind == "platform":   # the lift: the game's rail (copied at the lift's place), its speeds, and the trigger areas moved with it
        trail = next(r for r in (tlay.root.get("Static") or {}).get("Rails", []) or []
                     if int(r["Hash"]) == int(ttarget["Rails"][0]["Dst"]))
        rail_h = b.fresh_hash(lay, f"{cid}#rail", made)
        made[f"{cid}#rail"] = rail_h
        pts = []
        for i, p in enumerate(trail["Points"]):
            np_ = copy.deepcopy(p)
            ph = b.fresh_hash(lay, f"{cid}#p{i}", made)
            made[f"{cid}#p{i}"] = ph
            np_["Hash"] = byml.U64(ph)
            np_["Translate"] = [travel["p0"][k] + (float(p["Translate"][k]) - travel["p0"][k]) * travel["k"] + delta[k] for k in range(3)]      # (the game's line, this platform's length and direction)
            pts.append(np_)
        rail = copy.deepcopy(trail)
        rail["Hash"], rail["Points"] = byml.U64(rail_h), pts
        lay.root["Static"].setdefault("Rails", []).append(rail)
        chest["Translate"] = [float(v) for v in pts[0]["Translate"]]   # (the lift starts on the rail's first point)
        chest["Rails"] = [type(chest)({"Dst": byml.U64(rail_h), "Gyaml": "Reference", "Name": "Reference"})]
        d = chest.setdefault("Dynamic", {})
        for k, v in (ttarget.get("Dynamic") or {}).items():
            if k in ("BackSpeed", "ForwardSpeed", "DecelDistance", "LimitMinSpeed") and k not in d: d[k] = to_byml(v, None)
        rail_note = f", rail {hexh(rail_h)} of {len(pts)} points, {travel['far']:g} m {'up' if travel['k'] < 0 else 'down'}"
    touched.setdefault(ch, "set")

    # the group: the game's references, bound to the new objects; the nested instance marker (if any) gets a fresh id
    group = b.fresh_hash(lay, f"{cid}#group", made)
    made[f"{cid}#group"] = group
    refs = []
    for r in ag["References"]:
        nr = copy.deepcopy(r)
        if r.get("Id") == "AiGroup":
            marker = b.fresh_hash(lay, f"{cid}#ai", made)
            made[f"{cid}#ai"] = marker
            nr["Reference"] = byml.U64(marker)
        else:
            old = int(r["Reference"])
            if old not in new_of: raise ChangeError(f"condition: the game's group names {hexh(old)}, which is not copied")
            nr["Reference"] = byml.U64(new_of[old])
        refs.append(nr)
    entry = type(ag)({k: v for k, v in ag.items() if k not in ("Hash", "References")})
    entry["Hash"] = byml.U64(group)
    entry["References"] = refs
    lay.root["Static"].setdefault("AiGroups", []).append(entry)
    if kind == "platform":   # the lift goes down on the flag alone (tasks/STATUS_D.md 0000000000; confirmed in game): a copy of
        import os              # the game's module whose lift reads the flag, not "the flag and Link standing far below"
        from . import ainb_gen
        name = "MkLift_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{cid}".encode(), digest_size=4).hexdigest()
        data, rel = ainb_gen.make_lift_down_module(os.path.join(b.game.folder, "romfs", "Logic"), name)
        b.extra_files[rel] = (data, None, None)
        entry["Logic"] = "Logic/Module/%s/%s.logic.module.ain" % (name, name)

    if tlay.id == lay.id and not c.get("own_flags"):   # (the game's own copy of this group is in this very set: the two share the module's flag)
        warn.append(W("warning", "appear-shared-flag", f"{lay.id} already holds the game's own copy of this group (the logic "
                      f"module {ag['Logic'].rsplit('/', 1)[-1].split('.')[0]}), which uses the same saved flag: the two may "
                      "trigger each other, so the event could play for the wrong object or twice", change=cid, set=lay.id, hash=ch))
    if kind == "platform":
        msg = ("the game's module keeps one saved flag (InsideJabuJabuBelly_Room01_LiftMoveDown): once the switch has been hit in a "
               "save, the lift is down on every later load, and the game's own Jabu-Jabu room shares the flag; it goes down once and does "
               "not come back up")
        what = f"goes down when {st} {hexh(sh)} is hit (one way)"
    elif kind == "chest":
        msg = (f"the game's module keeps one saved flag ({flag}): once the switch has been "
               + ("pressed" if style == "materialize" else "hit") + " in a save, every later load "
               "shows the chest at once, and the game's own room that uses the same flag shares it")
        what = (f"materializes when {st} {hexh(sh)} is pressed" if style == "materialize" else f"appears when {st} {hexh(sh)} is hit")
    else:
        msg = ("the game's module may keep a saved flag (its name was not read): once the switch has been pressed in a "
               "save, the gate may stay open on later loads; it opens once and does not close again")
        what = f"opens when {st} {hexh(sh)} is pressed (one way)"
    if not c.get("own_flags"): warn.append(W("info", "appear-flag", msg, change=cid, set=lay.id, hash=ch))      # (with `own_flags` the copied group's flags are the change's own: nothing is shared with the game's room)
    return (f"{tt} {hexh(ch)} {what} (copy of the game's group {hexh(pre[1])}{swapped}; {len(helpers)} helper "
            f"objects{rail_note}, group {hexh(group)}" + (f"; moved to the Static layout: {', '.join(moved)}" if moved else "") + ")")

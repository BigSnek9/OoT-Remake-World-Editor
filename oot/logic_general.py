"""General triggers built with generated logic modules (MAKER.md 15 C, 21: any switch of any kind can make a chest appear):
"When <switch / torch / enemies / a chest opened> then <a chest appears / a gate opens / a door unlocks / a platform starts>", for every When
with every Then. Registered with oot.trigger (imported by `trigger.load_providers`); the game's own ready-made groups (the presets in
oot.appear) are still used first where they exist, because they are the proven ones.

Built from `ainb_gen` (any source -> a target, tasks/STATUS_D.md "ANY SWITCH OPENS ANYTHING"): a new module `Logic/MkTrig_<id>.logic.module.ainb`
(plain, `b.extra_files`) and one `AiGroups` entry in the Static layout binding the actors to the module's slots by their `Id` strings:
  {"Hash": <new>, "Logic": "Logic/Module/<name>/<name>.logic.module.ain", "References": [{"Id": <slot id>, "Path": <slot id>, "Reference": <actor hash>}, ...]}
There is no saved flag: the target follows its sources while the area is loaded (a gate or door closes again on reload; a chest that appeared is
gone again; a switch that stays on keeps it on).

Sources: the slot class the game itself uses for that actor type (found by reading every group of the game: `SOURCE_KIND`), its "on" output:
  hit switches (Obj_SwitchHit_A_02..06, the Jabu and Lake Hylia ones), floor switches (Obj_StepSwitch_A_01/04/05, the dive switch), eye switches
  (A_02/03/05), the silver eye switches (A_01/07), the hammer switch, the timed floor switch (A_02), the Jabu floor switches (A_03/04), the sun
  switches (Obj_SolarSwitch_A_01..03), the lightable candles (Obj_CandleStick_A_02, the timed Obj_CandleStick_TimeExtinguish_A_01 that goes out
  again, Obj_SwitchCandleStick_A_01/02), any enemy ("defeated"), any chest ("opened").
  NOT sources: torches the game never tells the logic about (the Shadow Temple skull candles, the Well candles, the Forest Temple switch candles
  and lamps: their logic slots have no "lit" output), and torches that are always lit.
Targets: a chest (every chest size, including the Large and the Boss Key chest: the game's own chest-appear group is copied as the preset does, its
trigger is the generated module), the two gates of the kit (`ActorLogicShutter`), the three doors (`ActorLogicDungeonDoor`; its air wall is bound
too), the Jabu-Jabu platform (the one platform the game has a switch-started module for).
Seen in the game: a hit switch opening a Forest gate (game test run 32). Everything else here is built the same way and NOT seen: the build says so."""
import copy
import hashlib
import os

from . import appear, byml, trigger
from .build import ChangeError, W, hexh, mod_key, parse_hash

SOURCE_KIND = {}
for _t in ("Obj_SwitchHit_A_02", "Obj_SwitchHit_A_03", "Obj_SwitchHit_A_04", "Obj_SwitchHit_A_05", "Obj_SwitchHit_A_06", "Obj_LakeHrl_SwitchHit_A_01",
           "Obj_InsideJabu_Jabu_SwitchHit_A_01", "Obj_InsideJabu_Jabu_SwitchHit_A_02", "Obj_InsideJabu_Jabu_SwitchHit_A_03"): SOURCE_KIND[_t] = "hit"
for _t in ("Obj_StepSwitch_A_01", "Obj_StepSwitch_A_04", "Obj_StepSwitch_A_05", "Obj_DiveSwitch_A_01"): SOURCE_KIND[_t] = "floor"
# (the stone plate and the plate an Armos can press are pressure plates: the game's slot is `ActorLogicStepSwitchSteppingOn`, on only while something stands on it)
for _t in ("Obj_Stepswitch_A_03", "Obj_Stepswitch_A_03_Amos", "Obj_WaterTemple_Stepswitch_A_03"): SOURCE_KIND[_t] = "jabustep"
for _t in ("Obj_EyeSwitch_A_02", "Obj_EyeSwitch_A_03", "Obj_EyeSwitch_A_05", "Obj_EyeSwitch_GlassTruth_A_02"): SOURCE_KIND[_t] = "eye"
for _t in ("Obj_EyeSwitch_A_01", "Obj_EyeSwitch_A_07"): SOURCE_KIND[_t] = "silvereye"
for _t in ("Obj_CandleStick_A_02", "Obj_CandleStick_TimeExtinguish_A_01", "Obj_SwitchCandleStick_A_01", "Obj_SwitchCandleStick_A_02"): SOURCE_KIND[_t] = "candle"
SOURCE_KIND.update({"Obj_HammerSwitch_A_01": "hammer", "Obj_StepSwitch_A_02": "stepoff", "Obj_InsideJabu_Jabu_StepSwitch_A_03": "jabustep",
                    "Obj_InsideJabu_Jabu_StepSwitch_A_04": "jabustep", "Obj_SolarSwitch_A_01": "solar", "Obj_SolarSwitch_A_02": "solar",
                    "Obj_SolarSwitch_A_03": "solar"})
from . import breaks as _breaks
for _t in _breaks.TYPES: SOURCE_KIND[_t] = "bombed"      # (a cracked wall or floor, a breakable rock: set off once it has broken, oot/breaks.py)
from . import hitbox as _hitbox
SOURCE_KIND[_hitbox.TYPE] = _hitbox.SOURCE_KIND      # (the Hit Box: an attack hit inside it, oot/hitbox.py)
GATES = ("Obj_ForestTemple_SwitchShutter_A_02", "Obj_SwitchShutter_A_05")
DOORS = ("Obj_ForestTemple_Door_A_01", "Obj_FireTemple_Door_A_01", "Obj_HrlCity_Shop_Door_A_01")
LIFT = "Obj_InsideJabu_Jabu_MoveFloor_A_01"
WHENS = ("switch", "torch", "enemies", "chest", "near", "broken", "struck")
THENS = ("chest_appear", "gate_open", "platform_start", "door_unlock", "enemy_appear", "firewall_on", "firewall_off", "enemy_disappear", "gate_close", "door_lock", "seal_on", "seal_off", "box_on", "rupeegate_on", "ladder_fall", "ladder_up", "log_fall", "torch_light",
         "torch_out", "box_off", "rupeegate_off", "platform_stop", "chest_disappear")
HIDE_BELOW = 4.0      # (m: a stand-in switch the copied group needs sits this far under the chest or the lift; nothing ever uses it)
THEN_WORDS = {"gate_open": ("gate", "opens"), "door_unlock": ("door", "unlocks"), "chest_appear": ("chest", "appears"), "platform_start": ("platform", "starts")}
UNTESTED = ("trigger-untested", "made with a generated module: built from the game's own parts, but not yet seen working in the game")
NO_SOURCE = ("The {name} doesn't tell the game when it is used, so nothing can wait for it. A hit, floor, eye, sun or hammer switch, a candle you light, "
             "enemies or a chest can be waited for.")


def source_kind(typ):
    """the module slot kind of a piece type, or None when it can't be a source"""
    t = str(typ)
    from . import platevariant
    t = platevariant.base_of(t) or t   # (a floor switch an Armos can press has its look's logic slot)
    if t in SOURCE_KIND: return SOURCE_KIND[t]
    if t == "Area": return "area"   # (Link is inside this zone: oot/area.py)
    if t.startswith("Enemy_"): return "enemy"
    if t.startswith("Obj_TBox_") and not t.startswith("Obj_TBoxPedestal"): return "chest"
    return None


def door_source_kind(typ):
    """the Door opened Trigger's kind of a door type (trigger.py DOOR): "slidedoor" (a sliding door: its door set's module writes the signal, oot/doorset.py),
    "doorpass" (a hinged dungeon door: a slot of its own, ainb_gen.SLOT_PROTOS), or None. Kept out of `source_kind`, which sorts the Toolbox's switches"""
    from . import doorset
    t = str(typ)
    if doorset.is_door(t): return "slidedoor"
    if t in DOORS: return "doorpass"
    return None


def source_types():
    """{When kind: [piece types]} for the switches and torches (enemies and chests are families: any)"""
    return {"switch": sorted(t for t, k in SOURCE_KIND.items() if k not in ("candle", "bombed", _hitbox.SOURCE_KIND)), "torch": sorted(t for t, k in SOURCE_KIND.items() if k == "candle"),
            "broken": sorted(t for t, k in SOURCE_KIND.items() if k == "bombed"), "struck": [_hitbox.TYPE]}


def _sources(lay, on, made, warn, cid, ts, game=None, notices=False):
    """[(hash, kind, file, actor)] for the picked When pieces, or None after an error line"""
    srcs = []
    for x in on:
        h = parse_hash(x, made)
        w, a = lay.find(h)
        if a is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to wait for")
        k = source_kind(a["Gyaml"])
        if k is None and door_source_kind(a["Gyaml"]):      # (the Door opened Trigger: the signal layer's only, oot/trigger.py DOOR)
            from .trigger import DOOR_OLD
            warn.append(W("error", "condition-source", DOOR_OLD, change=cid, set=lay.id, hash=h))
            return None
        if k is None:
            from .project import piece_name      # (the player's name for it, not its type)
            warn.append(W("error", "condition-source", NO_SOURCE.format(name=piece_name(a["Gyaml"])), change=cid, set=lay.id, hash=h))
            return None
        if any(h == s[0] for s in srcs): raise ChangeError(f"trigger: {hexh(h)} is listed twice")
        if k == "bombed" and _in_group(lay, h):      # (the old path: a piece the level's own logic runs is read through the game's flag by the signal layer only)
            warn.append(W("error", "condition-source", "The level's own logic already runs this object: turn the signal layer on to wait for it.", change=cid, set=lay.id, hash=h))
            return None
        if k == "enemy" and game is not None:   # (the enemy's own slot class, so the module reads its Dead output from the right kind of slot)
            from . import brain
            k = "enemy@" + brain.logic_class(game, a["Gyaml"]) + ("!IsBattle" if notices else "")      # (notices: its "I see Link" output, not Dead: experimental Plan B for 'near')
        srcs.append((h, k, w, a))
    return srcs


def _to_static(lay, pieces, touched):
    """move (hash, file, actor) pieces into the Static layout (the game keeps a whole group there); the hashes moved"""
    statics = lay.root["Static"].setdefault("Actors", [])
    moved = []
    for h, w, a in pieces:
        if w != "Static":
            lay.root[w]["Actors"] = [x for x in lay.root[w]["Actors"] if x is not a]
            statics.append(a)
            moved.append(hexh(h))
        touched.setdefault(h, "move")
    return moved


def _name(b, lay, cid):
    return "MkTrig_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{cid}".encode(), digest_size=4).hexdigest()


def _logic(b):
    return os.path.join(b.game.folder, "romfs", "Logic")


def _warn_untested(warn, cid, lay, h, then, srcs):
    code, msg = UNTESTED
    seen = then == "gate_open" and all(k == "hit" for _, k, _, _ in srcs)   # (a hit switch opening a Forest gate: game test run 32)
    if not seen: warn.append(W("info", code, msg, change=cid, set=lay.id, hash=h))


# ---------------------------------------------------------------------------------------------------------------- gates and doors
def general(b, lay, trig, cid, made, warn, touched):
    """one `trigger` change for a gate or a door (see the module doc)"""
    on, t = trig["when"]["on"], trig["then"]
    then = t["kind"]
    ts = parse_hash(t["target"], made)
    tw, target = lay.find(ts)
    what, verb = THEN_WORDS[then]
    if target is None: raise ChangeError(f"trigger: no {what} {hexh(ts)} in {lay.id}")
    ttype = str(target["Gyaml"])
    allowed = DOORS if then == "door_unlock" else GATES
    if ttype not in allowed:
        warn.append(W("error", "condition-source", f"a {ttype} is not a {what} the editor can use here: {', '.join(allowed)}", change=cid, set=lay.id, hash=ts))
        return f"{ttype} {hexh(ts)}: refused as a {what}"
    used = b.appears
    if (lay.id, "trigger", ts) in used or (lay.id, ts) in used or (lay.id, "lock", ts) in used:
        from . import multi
        raise multi.clash(b, cid, used.get((lay.id, "trigger", ts)) or used.get((lay.id, ts)) or used.get((lay.id, "lock", ts)), what)
    srcs = _sources(lay, on, made, warn, cid, ts, b.game)
    if srcs is None: return f"{ttype} {hexh(ts)}: refused (an object that can't be waited for)"
    used[(lay.id, "trigger", ts)] = cid
    if "Static" not in lay.root: raise ChangeError(f"trigger: {lay.id} has no Static layout to put the group in")
    wall = None
    if then == "door_unlock":
        for l in target.get("Links") or []:
            d = lay.find(int(l["Dst"]))[1]
            if d is not None and str(d["Gyaml"]).startswith("PushAirWall_DoorFront"): wall = (int(l["Dst"]),) + lay.find(int(l["Dst"]))
    moved = _to_static(lay, [(h, w, a) for h, _, w, a in srcs] + [(ts, tw, target)] + ([(wall[0], wall[1], wall[2])] if wall else []), touched)
    name = _name(b, lay, cid)
    ids = [f"Src{i:02d}_{hexh(h)[-6:]}" for i, (h, _, _, _) in enumerate(srcs)]
    tid, wid = f"Target_{hexh(ts)[-6:]}", (f"Wall_{hexh(wall[0])[-6:]}" if wall else None)
    from . import ainb_gen
    sources = [(k, i) for (_, k, _, _), i in zip(srcs, ids)]
    combine, latch = trigger.options_of(trig)   # (needs all / any one; stays solved / resets)
    if then == "door_unlock": data, rel = ainb_gen.make_door_module(_logic(b), name, sources, tid, wid, combine, latch)
    else: data, rel = ainb_gen.make_trigger_module(_logic(b), name, sources, ("shutter", tid), combine, latch)
    b.extra_files[rel] = (data, None, None)
    group = b.fresh_hash(lay, f"{cid}#group", made)
    made[f"{cid}#group"] = group
    refs = [{"Id": i, "Path": i, "Reference": byml.U64(h)} for i, (h, _, _, _) in zip(ids, srcs)]
    refs.append({"Id": tid, "Path": tid, "Reference": byml.U64(ts)})
    if wall: refs.append({"Id": wid, "Path": wid, "Reference": byml.U64(wall[0])})
    lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (name, name), "References": refs})
    _warn_untested(warn, cid, lay, ts, then, srcs)
    kinds = ", ".join(sorted({k for _, k, _, _ in srcs}))
    return (f"{ttype} {hexh(ts)} {verb} when {len(srcs)} object(s) ({kinds}) are on (module {name}, group {hexh(group)}"
            + (f"; moved to the Static layout: {', '.join(moved)}" if moved else "") + ")")


# ---------------------------------------------------------------------------------------------------------------- chests and platforms
def _standin(b, lay, cid, made, touched, switch_type, kind, style, at):
    """the game's group for a chest or a platform has one switch the copied module is built around (a module without it crashed the game in testing); a copy
    of the template's switch is hidden under the target and never used. Returns the stand-in's hash."""
    tlay, ag0, roles = appear._template(b.game, switch_type, kind, style, lay.id)
    sw = copy.deepcopy(tlay.find(roles["switch"])[1])
    sh = b.fresh_hash(lay, f"{cid}#standin", made)
    made[f"{cid}#standin"] = sh
    sw["Hash"] = byml.U64(sh)
    sw["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(sh.to_bytes(8, "little"), digest_size=4).digest(), "little"))
    sw["Phive"] = {"Placement": {"ID": byml.U64(sh)}}
    sw["Links"] = []
    sw["Translate"] = [float(at[0]), float(at[1]) - HIDE_BELOW, float(at[2])]
    lay.root["Static"].setdefault("Actors", []).append(sw)
    touched[sh] = "add"
    return sh


def _point_group_at(b, lay, cid, made, sh, srcs, rel, data, name):
    """the copied group's Logic string goes to the new module, and every source gets the stand-in switch's reference under its own Id"""
    gh = parse_hash(made[f"{cid}#group"])
    grp = next(g for g in lay.root["Static"]["AiGroups"] if int(g["Hash"]) == gh)
    b.extra_files[rel] = (data, None, None)
    grp["Logic"] = "Logic/Module/%s/%s.logic.module.ain" % (name, name)
    tmpl = next(r for r in grp["References"] if int(r["Reference"]) == sh)
    ids = [f"Src{i:02d}_{hexh(h)[-6:]}" for i, (h, _, _, _) in enumerate(srcs)]
    for eid, (h, _, _, _) in zip(ids, srcs):
        nr = copy.deepcopy(tmpl)
        nr["Id"], nr["Path"] = eid, eid
        nr["Reference"] = byml.U64(h)
        grp["References"].insert(0, nr)
    return grp, ids


def _groups(trig, srcs):
    """[(indices into srcs, combine, latch)] of the wires folded into this chest or platform (`trig["groups"]`: [([hash, ...], combine, latch)]), or None for one wire"""
    if not trig.get("groups") and not trig.get("flag_groups"): return None
    at = {h: i for i, (h, _, _, _) in enumerate(srcs)}
    # the flags a multi module writes for this chest or platform (`trig["flags"]`, one group each) come after the pieces
    return [([at[h] for h in hs], comb, lat) for hs, comb, lat in trig.get("groups") or []] + [([len(srcs) + i for i in g[0]], *g[1:]) for g in trig.get("flag_groups") or []]      # (a flag group's 4th: the wire's wait, ainb_gen.join_sources)


def _flag_sources(trig):
    """[(kind, id)] of the saved flags a chest or platform waits for (see oot/multi.py `bridged`): each read as the signal layer reads it (signals.read_kind: a
    flag, Link entering the area's always-on node, a story flag, a flag turned round)"""
    from .signals import read_kind
    return [(read_kind(f), f"Flag{j:02d}") for j, f in enumerate(trig.get("flags") or [])]


def _own_flag(b, lay, cid, old):
    """the saved Bool that takes the place of the game's flag `old` in the chest group copied for change `cid` (the signal layer): named by the mod, the set, the change and the old name"""
    from . import savedflags
    from .build import mod_key
    fl = savedflags.flag_name(savedflags.key(b), lay.id, f"chestown/{cid}/{old}", 0)
    if fl not in b.saved_flags: b.saved_flags.append(fl)
    b.__dict__.setdefault("flag_info", {})[fl] = {"role": "chestown", "key": f"chestown/{cid}/{old}", "reset": False}
    return fl


def chest_general(b, lay, trig, cid, made, warn, touched):
    """a chest appears when the picked pieces are on: the game's chest-appear group copied (as the preset does), its module made for the sources"""
    on, t = trig["when"]["on"], trig["then"]
    how = t.get("how") or "drop"
    style = "materialize" if how == "magic" else "drop"
    ch = parse_hash(t["target"], made)
    cw, chest = lay.find(ch)
    if chest is None or not str(chest["Gyaml"]).startswith("Obj_TBox_"): raise ChangeError(f"trigger: no chest {hexh(ch)} in {lay.id}")
    srcs = _sources(lay, on, made, warn, cid, ch, b.game)
    if srcs is None: return f"{chest['Gyaml']} {hexh(ch)}: refused (an object that can't be waited for)"
    if "Static" not in lay.root: raise ChangeError(f"trigger: {lay.id} has no Static layout to put the group in")
    moved = _to_static(lay, [(h, w, a) for h, _, w, a in srcs], touched)
    sh = _standin(b, lay, cid, made, touched, "Obj_SwitchHit_A_05" if style == "drop" else "Obj_StepSwitch_A_01", "chest", style, chest["Translate"])
    cond = {"id": cid, "set": lay.id, "chest": hexh(ch), "on": [hexh(sh)], "style": style, **({"own_flags": True} if trig.get("own_flags") else {})}
    line = appear.apply(b, lay, cond, cid, made, warn, touched)
    gh = parse_hash(made[f"{cid}#group"])
    grp0 = next(g for g in lay.root["Static"]["AiGroups"] if int(g["Hash"]) == gh)
    template_file = grp0["Logic"].rsplit("/", 1)[-1][:-len(".ain")] + ".ainb"
    from . import ainb_gen
    name = _name(b, lay, cid)
    ids = [f"Src{i:02d}_{hexh(h)[-6:]}" for i, (h, _, _, _) in enumerate(srcs)]
    data, rel = ainb_gen.make_chest_module(_logic(b), name, [(k, i) for (_, k, _, _), i in zip(srcs, ids)] + _flag_sources(trig), style, trigger.options_of(trig)[0], template_file, True, _groups(trig, srcs), trig.get("join", "or"), gone_groups=[([len(srcs) + i for i in g[0]], *g[1:]) for g in trig.get("gone_groups") or []] or None, gone_join=trig.get("gone_join", "or"), gone_flag=trig.get("gone_flag"), finish_flag=trig.get("finish_flag"), stay_flag=trig.get("stay_flag"), opened_flag=trig.get("opened_flag"), opened_signal=trig.get("opened_signal"), rename=(lambda old: _own_flag(b, lay, cid, old)) if trig.get("own_flags") else None, scene=t.get("scene") is not False)      # (a wire's Wait: in its flag group)
    _point_group_at(b, lay, cid, made, sh, srcs, rel, data, name)
    _warn_untested(warn, cid, lay, ch, "chest_appear", srcs)
    kinds = ", ".join(sorted({k for _, k, _, _ in srcs}))
    return f"{line}; instead of the switch, {len(srcs)} object(s) ({kinds}) (module {name})" + (f"; moved to the Static layout: {', '.join(moved)}" if moved else "")


def platform_general(b, lay, trig, cid, made, warn, touched):
    """the Jabu-Jabu platform goes down when the picked pieces are on (the game's lift group copied, its module rewired to the sources)"""
    on, t = trig["when"]["on"], trig["then"]
    pl = parse_hash(t["target"], made)
    pw, lift = lay.find(pl)
    from . import dodongo
    if lift is not None and str(lift["Gyaml"]) == dodongo.PILLAR: return dodongo.platform(b, lay, trig, cid, made, warn, touched)      # (Dodongo's lava pillar: its own room module)
    if lift is None or str(lift["Gyaml"]) != LIFT:
        warn.append(W("error", "condition-source", f"only the Cave Platform ({LIFT}) can be started by a trigger: the game has one module for it",
                      change=cid, set=lay.id, hash=pl))
        return f"{lift and lift['Gyaml']} {hexh(pl)}: refused as a platform"
    srcs = _sources(lay, on, made, warn, cid, pl, b.game)
    if srcs is None: return f"{lift['Gyaml']} {hexh(pl)}: refused (an object that can't be waited for)"
    if "Static" not in lay.root: raise ChangeError(f"trigger: {lay.id} has no Static layout to put the group in")
    moved = _to_static(lay, [(h, w, a) for h, _, w, a in srcs], touched)
    sh = _standin(b, lay, cid, made, touched, "Obj_InsideJabu_Jabu_SwitchHit_A_01", "platform", "drop", lift["Translate"])
    cond = {"id": cid, "set": lay.id, "platform": hexh(pl), "on": [hexh(sh)], **({"own_flags": True} if trig.get("own_flags") else {})}
    line = appear.apply(b, lay, cond, cid, made, warn, touched)
    for k in [k for k in b.extra_files if k.startswith("Logic/MkLift_")]: b.extra_files.pop(k)   # (the preset's own lift module: ours replaces it)
    from . import ainb_gen
    name = _name(b, lay, cid)
    ids = [f"Src{i:02d}_{hexh(h)[-6:]}" for i, (h, _, _, _) in enumerate(srcs)]
    data, rel = ainb_gen.make_platform_module(_logic(b), name, [(k, i) for (_, k, _, _), i in zip(srcs, ids)] + _flag_sources(trig), *trigger.options_of(trig), groups=_groups(trig, srcs), join=trig.get("join", "or"), stay_flag=trig.get("stay_flag"), rename=(lambda old: _own_flag(b, lay, cid, old)) if trig.get("own_flags") else None,
                                               camera=bool(t.get("camera")) and lay.id.startswith("InsideJabuJabuBelly/"))      # (the lift's own camera only in Jabu-Jabu, its home)
    _point_group_at(b, lay, cid, made, sh, srcs, rel, data, name)
    _warn_untested(warn, cid, lay, pl, "platform_start", srcs)
    kinds = ", ".join(sorted({k for _, k, _, _ in srcs}))
    return f"{line}; instead of the Jabu switch, {len(srcs)} object(s) ({kinds}) (module {name})" + (f"; moved to the Static layout: {', '.join(moved)}" if moved else "")


# ---------------------------------------------------------------------------------------------------------------- an enemy appears (MAKER 24)
def _in_group(lay, h):
    """the logic module of the level's own group that names piece `h`, or None"""
    for gw in ("Static", "Dynamic"):
        for ag in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            for r in ag.get("References", []):
                if "Reference" in r and r.get("Id") != "AiGroup" and int(r["Reference"]) == h: return str(ag.get("Logic", "?")).rsplit("/", 1)[-1].split(".")[0]
    return None


def enemy_general(b, lay, trig, cid, made, warn, touched):
    """one `trigger` change whose Then is "the enemy appears": the enemy's logic slot (`ActorLogicSimpleEnemy`) is created only while the AND of the
    sources is on (its `Logic_Create` input), so the enemy is not there until the When happens. A piece the level's own logic already uses is refused.
    Not seen in the game: the game tests have seen constants-only enemy slots create Skulltulas and Keese, not one waiting for a source."""
    on, t = trig["when"]["on"], trig["then"]
    ts = parse_hash(t["target"], made)
    tw, target = lay.find(ts)
    if target is None: raise ChangeError(f"trigger: no enemy {hexh(ts)} in {lay.id}")
    ttype = str(target["Gyaml"])
    if not ttype.startswith("Enemy_"):
        warn.append(W("error", "condition-source", f"A {ttype} is not an enemy. Only an enemy can be made to appear this way.", change=cid, set=lay.id, hash=ts))
        return f"{ttype} {hexh(ts)}: refused as an enemy"
    used = b.appears
    if (lay.id, "trigger", ts) in used:
        from . import multi
        raise multi.clash(b, cid, used[(lay.id, "trigger", ts)], "enemy")
    mod = _in_group(lay, ts)
    if mod:
        warn.append(W("error", "condition-source", "The level's own logic already controls this enemy, so it can't also wait for something. "
                      "Use an enemy from the object list.", change=cid, set=lay.id, hash=ts, module=mod))
        return f"{ttype} {hexh(ts)}: refused (part of {mod})"
    srcs = _sources(lay, on, made, warn, cid, ts, b.game, bool(trig["when"].get("notices")))
    if srcs is None: return f"{ttype} {hexh(ts)}: refused (an object that can't be waited for)"
    if any(h == ts for h, _, _, _ in srcs): raise ChangeError("trigger: an enemy can't wait for itself")
    used[(lay.id, "trigger", ts)] = cid
    if "Static" not in lay.root: raise ChangeError(f"trigger: {lay.id} has no Static layout to put the group in")
    from . import brain, multi, spawn
    multi.note_wire(b, lay, cid, ts, [h for h, _, _, _ in srcs])
    style = spawn.apply_style(b, lay, ts, target)       # (its own appear animation, MAKER 35)
    moved = [hexh(h) for h in [x[0] for x in srcs] + [ts] if lay.find(h)[0] != "Static"]   # (attach moves them)
    name = _name(b, lay, cid)
    combine, latch = trigger.options_of(trig)
    group = brain.attach(b, lay, ts, tw, target, srcs, cid, made, touched, name, combine=combine, latch=latch)   # (the enemy's own class slot, created when the sources are on: oot/brain.py)
    warn.append(W("info", UNTESTED[0], "The enemy appears when its When happens, through a generated module: built from the game's own parts, but not yet seen working in the game", change=cid, set=lay.id, hash=ts))
    kinds = ", ".join(sorted({k for _, k, _, _ in srcs}))
    return (f"{ttype} {hexh(ts)} appears when {len(srcs)} object(s) ({kinds}) are on (module {name}, group {hexh(group)}" + (f"; {style}" if style else "")
            + (f"; moved to the Static layout: {', '.join(moved)}" if moved else "") + ")")


def multi_one(b, lay, trig, cid, made, warn, touched):
    """a Then only the multi builder knows (turns on / off, disappears, closes, locks) reached alone (the build normally defers it to its component: oot/multi.py)"""
    from . import multi
    return multi.build_component(b, lay, [({"op": "trigger", "id": cid, "set": lay.id, "when": trig["when"], "then": trig["then"]}, cid)], made, warn, touched, [], _name(b, lay, cid))


PROVIDERS = {"gate_open": general, "door_unlock": general, "chest_appear": chest_general, "platform_start": platform_general, "enemy_appear": enemy_general,
             "firewall_on": multi_one, "firewall_off": multi_one, "enemy_disappear": multi_one, "gate_close": multi_one, "door_lock": multi_one, "seal_on": multi_one, "seal_off": multi_one, "box_on": multi_one, "rupeegate_on": multi_one,
             "ladder_fall": multi_one, "ladder_up": multi_one, "log_fall": multi_one, "torch_light": multi_one, "torch_out": multi_one, "box_off": multi_one, "rupeegate_off": multi_one, "platform_stop": multi_one, "chest_disappear": multi_one}
def _rupee_gates():
    from . import signals
    return signals.RUPEE_GATE_TYPES


def _slide_doors():
    from . import doorset
    return tuple(doorset.types())


def _lifts():
    from . import lift
    return tuple(lift.TYPES)      # (a lift the game runs as an elevator: the ones that can be stopped, oot/multi.py OFF_THENS "platform_stop")


def _ladders():
    from . import falls
    return falls.LADDERS      # (the kit's ladders; the build takes any ladder the game's collision marks as one: oot/falls.py)


TARGETS = {"gate_open": GATES, "door_unlock": DOORS + _slide_doors(), "platform_start": (LIFT, "Obj_DodongoCave_MoveFloor_A_02"), "chest_appear": (), "enemy_appear": (),   # (chest_appear: any chest; enemy_appear: any enemy)
           "firewall_on": (), "firewall_off": (), "enemy_disappear": (), "gate_close": GATES, "door_lock": DOORS + _slide_doors(), "seal_on": (), "seal_off": (), "box_on": ("Area",), "rupeegate_on": _rupee_gates(),
           "ladder_fall": _ladders(), "ladder_up": _ladders(), "log_fall": ("Obj_InsideTheDekuTree_FallingFloor_A_02", "Obj_InsideTheDekuTree_FallingFloor_A_01"),
           "torch_light": tuple(t for t, k in SOURCE_KIND.items() if k == "candle"), "torch_out": tuple(t for t, k in SOURCE_KIND.items() if k == "candle"),
           "box_off": ("Area",), "rupeegate_off": _rupee_gates(), "platform_stop": _lifts(), "chest_disappear": ()}      # (chest_disappear: any chest, as chest_appear)
for _then, _fn in PROVIDERS.items():
    for _when in WHENS:
        if (_when, _then) == ("enemies", "chest_appear"): continue   # (its own provider: oot.logic_triggers)
        trigger.register_logic(_when, _then, _fn, multi=True,
                               note="made with a generated module; every picked object must be on" + ("; a hit switch opening a Forest gate was seen in the game" if (_then == "gate_open" and _when == "switch") else "; not yet seen in the game"),
                               pieces=({"switch": source_types()["switch"], "torch": source_types()["torch"], "broken": source_types()["broken"], "struck": source_types()["struck"], "near": ["Area"]}.get(_when, [])), targets=list(TARGETS[_then]))

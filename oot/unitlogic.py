"""UNIT LOGIC: the game's own wires from a unit's pieces to the pieces they drive (2026-11-28, tasks/atlas/bosses.md "Bongo Bongo"; a design decision:
every boss gets a placeable version that works on its own well enough for a battle).

THE GAME'S WAY [files]. A boss's prefab module holds the slots of the boss, its parts and the pieces they drive, and wires them inside the module:
- Bongo Bongo (`Enemy_DungeonBoss_BongoBongo_Prefab_c62d`): the two hands' `IsBeatDrum` (class ActorLogicBongoBongoHand) -> OR -> the drum's `Hop`
  (Obj_ShadowTemple_DrumField_A_01, ActorLogicDrumField); that OR one frame late (HoldGeneralDelayBool) AND Link inside Area_d0b6 AND his state ->
  `On` of three JumpField and three JumpFieldForRagdoll (the drum throws Link and the fallen up); an OR pulse of the hands -> `On` of three
  JumpFieldForObject. The drum object has no collision (its pack: a model and its Hop animation); the floor is the room's `Land_ShadowTemple_DrumField_A_01`.
- Volvagia (`Enemy_DungeonBoss_Volvagia_Main_e0cf`): her `FallRockActivate` -> the falling-rock manager's `IsActive`, her `FallRockEffectActivate`
  inverted -> its `IsFadeRockFire`.
A placed boss had none of it: each enemy got its own controller module (oot/brain.py) and nothing wired one slot's output to another's input.

THE RULE, READ FROM THE GAME (no per-boss code; `record`, called by oot/units.py `scan`). In a unit's template placement, the module that holds the
slots of the body and its parts (the set's AI group that names them, or a module it calls). A DRIVEN piece is the slot of another actor whose inputs
(other than Logic_Create / Delete / RespawnTrigger) are fed only through the game's operators (`Operate*`, `HoldGeneralDelayBool`) from the unit's own
slots, Link-in-an-area sources (`ActorLogicAreaActor` -> `HoldActorObserverBySensorHitInfo`) and Link's state: the whole wire stays inside the unit
(a room's puzzle, a flag, a door or an event is never taken: `STORY`). Kept: those elements, in the game's module; the members to add: the driven actors and
the areas, each in the body's frame with its Scale and keys.
`members` (oot/units.py `expand`): a placed body gets them, added like its `auto` parts (never linked). `finish` (oot/units.py `finish`: after the
rooms, before oot/brain.py's controllers): the game's module with every other element dropped, an input from a dropped element made a constant
(Logic_Create 1, the rest 0), each enemy slot's class inputs driven as oot/brain.py drives them; written plain, one AI group in Static naming each
kept slot's actor by the game's own InstanceName. oot/brain.py then leaves those enemies alone (they are in a group). NOT SEEN IN THE GAME."""
import math
import os
import struct

OPS = ("Operate", "HoldGeneralDelayBool")
SOURCES = ("HoldActorObserverBySensorHitInfo", "ActorLogicAreaActor", "HoldPlayerrCheckEventQueryPlayerState")
LOGIC_IN = ("Logic_Create", "Logic_Delete", "RespawnTrigger")
STORY = ("ActorLogicEventRequestActor",)      # (an event: the story's, never a placed copy's; the Dream stages' Iron Knuckles stop the boss-rush clock with one)
# Volvagia placed alone with her rock manager [seen 2026-11-28, tasks/atlas/bosses.md: the game opened the manager's and a rock's packs]: she fought;
# no rock was in any shot (Link fell within about 8 s). Bongo Bongo's drum: not seen.
SEEN_WIRES = {"Enemy_DungeonBoss_Volvagia": "Seen in the game: she sets her falling rocks going (the game made a rock); the rocks were not seen falling yet."}


def _inst(a, s):
    for e in s.props[3]:
        if a.s(struct.unpack_from("<I", e, 0)[0]) == "InstanceName": return a.s(struct.unpack_from("<I", e, 8)[0])
    return None


def _inputs(a, s):
    """[(input name, [source elements])] of one element, in input order (a multi input: every source)"""
    from . import ainb_edit as ed
    out = []
    for k in range(6):
        off, poff = ed._src_at(k)
        for e in s.ins[k]:
            n = a.s(struct.unpack_from("<I", e, 0)[0])
            src = struct.unpack_from("<h", e, off)[0]
            if src >= 0: out.append((n, [src]))
            elif src <= -100:
                base, cnt = -100 - src, struct.unpack_from("<h", e, poff)[0]
                out.append((n, [struct.unpack_from("<H", x, 0)[0] for x in s.multi[base:base + cnt]]))
            else: out.append((n, []))
    return out


def _find(logic, fn, name, depth=0):
    """(file, ainb, specs, element) of the slot named `name` in module file `fn` or a module it calls, or None"""
    from . import ainb, ainb_edit as ed
    p = os.path.join(logic, fn)
    if depth > 4 or not os.path.isfile(p): return None
    with open(p, "rb") as f: a = ainb.parse(f.read())
    sp = ed.decompose(a)
    for i, s in enumerate(sp):
        if _inst(a, s) == name and ed.element_name(a, s).startswith("ActorLogic"): return fn, a, sp, i
    for s in sp:
        nm = ed.element_name(a, s)
        if nm.endswith(".logic.module"):
            r = _find(logic, nm + ".ainb", name, depth + 1)
            if r: return r
    return None


def record(game, u, act, acts, groups):
    """the unit's game wires (see the module's text) from its template placement `act` in a set of `acts` with AI `groups`, or None"""
    from . import ainb_edit as ed
    from .units import _plain, _wrap, yaw_of, ROOM_KEYS
    from .build import clean_dynamic
    part_types = {p["type"] for p in u["parts"]}
    seeds_h = {int(act["Hash"]): {"body": True}}
    for l in act.get("Links") or []:
        d = acts.get(int(l["Dst"]))
        if d is not None and d["Gyaml"] in part_types and int(d["Hash"]) not in seeds_h:
            seeds_h[int(d["Hash"])] = {"part": d["Gyaml"], "name": str(d["Name"]) if d.get("Name") else None}
    grp = next((g for g in groups or [] if any(int(r.get("Reference", 0)) in seeds_h for r in g.get("References") or [])), None)
    if grp is None: return None
    refs = {int(r["Reference"]): str(r.get("Path") or r.get("Id")).rsplit("/", 1)[-1] for r in grp.get("References") or [] if "Reference" in r}
    by_name = {v: k for k, v in refs.items()}
    logic = os.path.join(game.folder, "romfs", "Logic")
    root = str(grp.get("Logic", "")).rsplit("/", 1)[-1] + "b"
    found, seeds = None, {}
    for h, role in seeds_h.items():
        r = _find(logic, root, refs[h]) if h in refs else None
        if r is None or (found and r[0] != found[0]): continue
        found = r
        seeds[r[3]] = role
    if not found: return None
    fn, a, sp, _ = found
    name = [ed.element_name(a, s) for s in sp]
    ins = [_inputs(a, s) for s in sp]
    op = lambda i: name[i].startswith(OPS)
    src_ok = lambda i: name[i] in SOURCES
    reach, todo = set(), list(seeds)      # (the operators the unit's slots feed)
    while todo:
        x = todo.pop()
        for d in range(len(sp)):
            if d not in reach and op(d) and any(x in srcs for n, srcs in ins[d]): reach.add(d); todo.append(d)

    def closed(i, seen):
        for n, srcs in ins[i]:
            if n in LOGIC_IN: continue
            for s_ in srcs:
                if s_ in seeds or s_ in seen: continue
                if not (op(s_) or src_ok(s_)): return False
                seen.add(s_)
                if not closed(s_, seen): return False
        return True
    driven = [d for d in range(len(sp)) if d not in seeds and name[d].startswith("ActorLogic") and name[d] not in SOURCES + STORY
              and any(n not in LOGIC_IN and any(s_ in seeds or s_ in reach for s_ in srcs) for n, srcs in ins[d]) and closed(d, set())]
    if not driven: return None
    keep, todo = set(driven), list(driven)
    while todo:      # (what the driven slots read: the operators, the areas and their watchers, Link's state, and the unit's slots that feed them)
        x = todo.pop()
        for n, srcs in ins[x]:
            if n in LOGIC_IN and name[x].startswith("ActorLogic"): continue
            for s_ in srcs:
                if s_ in keep: continue
                if s_ in seeds: keep.add(s_)      # (a slot of the unit that feeds the wire: kept, its own inputs not followed)
                elif op(s_) or src_ok(s_): keep.add(s_); todo.append(s_)
    yaw = yaw_of(act.get("Rotate"))
    cs, sn = math.cos(-yaw), math.sin(-yaw)
    x0, y0, z0 = (float(v) for v in act["Translate"])
    members, slots = [], {}
    for i in sorted(keep):
        nm = _inst(a, sp[i])
        if nm is None or not name[i].startswith("ActorLogic"): continue
        if i in seeds:
            slots[nm] = seeds[i]; continue
        d = acts.get(by_name.get(nm, -1))
        if d is None: return None      # (a driven actor the set does not hold: not this placement's own)
        dx, dy, dz = float(d["Translate"][0]) - x0, float(d["Translate"][1]) - y0, float(d["Translate"][2]) - z0
        m = {"type": d["Gyaml"], "at": [round(dx * cs + dz * sn, 3), round(dy, 3), round(-dx * sn + dz * cs, 3)], "yaw": round(_wrap(yaw_of(d.get("Rotate")) - yaw), 4),
             "dynamic": {k: _plain(v) for k, v in clean_dynamic(dict(d.get("Dynamic") or {})).items() if k not in ROOM_KEYS}}
        if d.get("Scale") is not None: m["scale"] = [round(float(v), 4) for v in d["Scale"]]
        if d.get("Name"): m["name"] = str(d["Name"])
        slots[nm] = {"member": len(members)}
        members.append(m)
    return {"module": fn, "keep": sorted(keep), "slots": slots, "members": members}


def members(b, u, bid, ring):
    """the add changes of body `b`'s driven members (ids `<body>#logic<i>`): at the game's places round the body (`ring`: oot/units.py `_ring`)"""
    rec = u.get("logic")
    if not rec: return []
    out = []
    for i, (p, at, turn) in enumerate(ring(b, rec["members"])):
        c = {"id": f"{bid}#logic{i}", "set": b["set"], "op": "add", "type": p["type"], "translate": at, "dynamic": dict(p["dynamic"]), "replace_dynamic": True}
        if abs(turn) > 1e-6: c["rotate"] = [0.0, round(turn, 4), 0.0]
        if p.get("scale"): c["scale"] = list(p["scale"])
        if p.get("name"): c["name"] = p["name"]
        if b.get("ages"): c["ages"] = b["ages"]
        out.append(c)
    return out


def module(game_logic, rec, name):
    """(bytes, 'Logic/<name>.logic.module.ainb'): the game's module of the unit with only the kept elements (see the module's text)"""
    from . import ainb_edit as ed, ainb_gen as ag, brain
    src = ag._read(game_logic, rec["module"])
    sp = ed.decompose(src)
    new = ag._read(game_logic, ag.BASE_FROM)
    keep = list(rec["keep"])
    idx = {old: n for n, old in enumerate(keep)}
    specs = [ag.import_spec(new, src, sp[i]) for i in keep]
    for s in specs:
        old_multi, s.multi = s.multi, []
        for k in range(6):
            off, poff = ed._src_at(k)
            for j, e in enumerate(s.ins[k]):
                e = bytearray(e)
                n = new.s(struct.unpack_from("<I", e, 0)[0])
                src_i = struct.unpack_from("<h", e, off)[0]
                if src_i >= 0 and src_i in idx: struct.pack_into("<h", e, off, idx[src_i])
                elif src_i <= -100:
                    base, cnt = -100 - src_i, struct.unpack_from("<h", e, poff)[0]
                    kept = [x for x in old_multi[base:base + cnt] if struct.unpack_from("<H", x, 0)[0] in idx]
                    if kept:
                        struct.pack_into("<h", e, off, -100 - len(s.multi)); struct.pack_into("<h", e, poff, len(kept))
                        s.multi += [struct.pack("<H", idx[struct.unpack_from("<H", x, 0)[0]]) + bytes(x[2:]) for x in kept]
                    else: src_i = 0x7fff      # (every source dropped: a constant, below)
                if (src_i >= 0 and src_i not in idx) or src_i == 0x7fff:
                    struct.pack_into("<h", e, off, -1); struct.pack_into("<h", e, poff, 0)
                    if k in (0, 1):      # (bool / s32: created, never deleted, no respawn; anything else off)
                        struct.pack_into("<I", e, 8, 0x01800000); struct.pack_into("<I", e, 12, 1 if n == "Logic_Create" else 0)
                s.ins[k][j] = e
        s.qrank = s.mrank = None
    for i, s in enumerate(specs):
        ed.refresh_links(new, specs, i)
        for n, v in brain.DRIVES.get(ed.element_name(new, s), {}).items():      # (an enemy's class inputs as oot/brain.py drives them)
            ed.set_const(new, s, n, v)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def finish(b, lay, made, warn, units):
    """after the rooms: each placed body with game wires gets its module and group (see the module's text). (log lines)"""
    from . import byml, multi
    from .build import W, hexh
    from .logic_general import _in_group, _logic, _to_static
    from .units import base_type, ROOM_KEYS, names
    out = []
    acts = {int(a["Hash"]): a for _, a in lay.actors()}
    rev = {}
    for k, v in made.items():
        try: rev[int(v, 16) if isinstance(v, str) else int(v)] = k
        except (TypeError, ValueError): pass
    for h, a in list(acts.items()):
        t = base_type(a["Gyaml"], units)
        rec = (units.get(t) or {}).get("logic") if t else None
        if not rec or h not in rev or "Static" not in lay.root: continue
        bid = rev[h]
        linked = [acts[int(l["Dst"])] for l in a.get("Links") or [] if int(l["Dst"]) in acts]
        who, used = {}, set()
        for inst, role in rec["slots"].items():
            if role.get("body"): x = a
            elif "part" in role:
                x = next((d for d in linked if (str(d["Gyaml"]) == role["part"] or str(d["Gyaml"]).startswith(role["part"] + "_Mk")) and int(d["Hash"]) not in used
                          and (role.get("name") is None or str(d.get("Name")) == role["name"])), None)
            else:
                mh = made.get(f"{bid}#logic{role['member']}")
                x = acts.get(int(mh, 16) if isinstance(mh, str) else mh) if mh is not None else None
            if x is None: who = None; break
            used.add(int(x["Hash"]))
            who[inst] = x
        if not who: continue
        busy = [x for x in who.values() if _in_group(lay, int(x["Hash"]))]
        if busy:      # (a piece another wire already drives, an appear wire: an actor is in one group only)
            warn.append(W("info", "unit-logic-off", f"{names(t, t)[0]}'s own game wires are not made: {names(busy[0]['Gyaml'], busy[0]['Gyaml'])[1]} is already driven "
                          "by another wire.", set=lay.id, hash=h))
            continue
        room = {k: (a.get("Dynamic") or {}).get(k) for k in ROOM_KEYS}
        for inst, x in who.items():
            if x is a or rec["slots"][inst].get("member") is None: continue
            d = x.setdefault("Dynamic", {})
            for k, v in room.items():
                if v is None: d.pop(k, None)
                else: d[k] = v
        mname = multi._name(b, lay, f"unit{h:x}")
        data, rel = module(_logic(b), rec, mname)
        b.extra_files[rel] = (data, None, None)
        moved = _to_static(lay, [(int(x["Hash"]),) + lay.find(int(x["Hash"])) for x in who.values()], {})
        gh = b.fresh_hash(lay, f"{mname}#group", made)
        made[f"{mname}#group"] = gh
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(gh), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mname, mname),
                                                              "References": [{"Id": i, "Path": i, "Reference": byml.U64(int(x["Hash"]))} for i, x in who.items()]})
        drv = sorted({x["Gyaml"] for i, x in who.items() if "member" in rec["slots"][i]})
        n = sum(1 for i in who if "member" in rec["slots"][i])
        warn.append(W("info", "unit-logic", f"{names(t, t)[0]} comes with the objects the game wires to it ({n} added), wired as in the game. " + SEEN_WIRES.get(t, "Not yet seen in the game."),
                      set=lay.id, hash=h))
        out.append(f"{a['Gyaml']} {hexh(h)}: the game's wires ({rec['module']}, {len(rec['keep'])} elements) to {', '.join(drv)} (module {mname})"
                   + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
    return out

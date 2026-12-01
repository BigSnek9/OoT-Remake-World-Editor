"""Dodongo's Cavern, room 1: the lava pillar and the octagon floor on it (a design decision, 2026-11-19: their paths and the
triggers that set them off are editable, when and how far they move; the game's own behaviour is switched off, ours takes priority and is kept in saves).

What the game does, FROM THE FILES (not seen in the game):
- The room's group (Static, 0x72abacebc28900fe) runs `DodongoCavern_Level_Room_01_Prefab_2f65`. Its floor switch slot (`ActorLogicBootUpActorIsFirstOn`)
  drives, with its OnState, the pillar's `Move` (sub-module MovingGround_02) and the octagon's `IsShortcut` (MovingGround_01). Its FirstOn plays the focus
  event, whose end writes the saved Bool `DodongoCavern_StepSwitch_03`; the switch boots up pressed from that flag.
- The pillar (Obj_DodongoCave_MoveFloor_A_02) is moved by a GroundControlActor_SimpleMoveTo: TargetPosX 12.25 m at LinearVelX 1.656 m/s.
- The octagon (Obj_DodongoCave_MoveFloor_A_01) rides a closed rail: 112.35 (the top, the shortcut: 12.25 m over the middle), 100.1, 96.5, 100.1 (its bob).

What the editor makes of it:
- `travel`: the pillar's Rise and Speed, the octagon's Bob (oot/options.py), written into the mover's Dynamic and the octagon's rail.
- `platform`: "the pillar rises" from any wire (oot/logic_general.platform_general). A copy of the room module whose pillar and octagon follow OUR sources
  OR the game's flag; our sources write that same flag, so it stays up in the save, and the floor switch's own press, focus and flag write are cut.
  Lowering it again is not built: nothing in the files shows the game's mover going back.
"""
from . import ainb_edit as ed

ROOM = "DodongoCavern_Level_Room_01_Prefab_2f65"
PILLAR = "Obj_DodongoCave_MoveFloor_A_02"
FLOOR = "Obj_DodongoCave_MoveFloor_A_01"
MOVER = "GroundControlActor_SimpleMoveTo"
FLAG = "DodongoCavern_StepSwitch_03"
GAME_RISE, GAME_SPEED, GAME_BOB = 12.25, 1.656, 3.6


def _group_actors(lay, g):
    """[(hash, actor)] the group's references name"""
    out = []
    for r in g.get("References", []) or []:
        if r.get("Id") == "AiGroup" or r.get("Reference") is None: continue
        h = int(r["Reference"])
        a = lay.find(h)[1]
        if a is not None: out.append((h, a))
    return out


def room_group(lay, h=None):
    """the group that runs a pillar (the game's room group, or our copy of it), or None; with `h`: the one whose pillar is piece `h`"""
    for gw in ("Static", "Dynamic"):
        for g in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            acts = _group_actors(lay, g)
            if any(str(a["Gyaml"]) == PILLAR and (h is None or ah == h) for ah, a in acts) and any(str(a["Gyaml"]) == MOVER for _, a in acts): return g
    return None


def owns(lay, h):
    """is piece `h` a pillar its room's group runs (a target a wire can raise, though the level's own logic holds it)"""
    a = lay.find(h)[1]
    return a is not None and str(a["Gyaml"]) == PILLAR and room_group(lay, h) is not None


def _rail(lay, a):
    """the octagon's rail (its first), or None"""
    rs = a.get("Rails") or []
    if not rs: return None
    dst = int(rs[0]["Dst"])
    for gw in ("Static", "Dynamic"):
        for r in (lay.root.get(gw) or {}).get("Rails", []) or []:
            if int(r["Hash"]) == dst: return r
    return None


def travel(b, lay, warn):
    """the pillar's Rise and Speed and the octagon's Bob (the editor's own settings, oot/options.py `maker`) into the mover and the rail -> log lines"""
    from . import multi
    from .build import W, hexh
    out = []
    st = getattr(b, "piece_state", {})
    mine = [k[1] for k in st if k[0] == lay.id]
    if not any(str((lay.find(h)[1] or {}).get("Gyaml")) in (PILLAR, FLOOR) for h in mine): return out      # (only a level whose pillar or octagon has settings: its groups are looked over)
    for gw in ("Static", "Dynamic"):
        for g in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            acts = _group_actors(lay, g)
            pil = next(((h, a) for h, a in acts if str(a["Gyaml"]) == PILLAR), None)
            mov = next(((h, a) for h, a in acts if str(a["Gyaml"]) == MOVER), None)
            if pil is None or mov is None: continue
            flo = next(((h, a) for h, a in acts if str(a["Gyaml"]) == FLOOR and a.get("Rails")), None)
            rise = multi.state(b, lay, pil[0], "rise", None)
            speed = multi.state(b, lay, pil[0], "speed", None)
            bob = multi.state(b, lay, flo[0], "bob", None) if flo else None
            if rise is None and speed is None and bob is None: continue
            d = mov[1].setdefault("Dynamic", {})
            game_to = float(d.get("TargetPosX", GAME_RISE))
            game_v = float(d.get("LinearVelX", GAME_SPEED))
            if rise is not None: d["TargetPosX"] = float(rise) * (-1.0 if game_to < 0 else 1.0)      # (the sign is the mover's own way up)
            if speed is not None: d["LinearVelX"] = float(speed) * (-1.0 if game_v < 0 else 1.0)
            line = f"lava pillar {hexh(pil[0])}: rises {abs(float(d['TargetPosX'])):g} m at {abs(float(d['LinearVelX'])):g} m/s"
            r = _rail(lay, flo[1]) if flo else None
            pts = (r or {}).get("Points") or []
            if flo and (len(pts) != 4 or abs(float(pts[1]["Translate"][1]) - float(pts[3]["Translate"][1])) > 0.01):
                warn.append(W("warning", "dodongo-rail", "The octagon floor's path is not the game's shape (top, middle, bottom, middle), so its heights were left as they are.", set=lay.id, hash=flo[0]))
            elif flo:
                mid = float(pts[1]["Translate"][1])
                low0 = float(pts[2]["Translate"][1])
                up = abs(float(d["TargetPosX"]))
                down = float(bob) if bob is not None else mid - low0
                ys = [mid + up, mid, mid - down, mid]
                for p, y in zip(pts, ys): p["Translate"] = [float(p["Translate"][0]), y, float(p["Translate"][2])]
                for i, p in enumerate(pts):      # (the rail's lengths follow its points: closed, so the last runs back to the first)
                    nxt, prv = pts[(i + 1) % 4], pts[(i - 1) % 4]
                    p["NextDistance"] = sum((float(p["Translate"][k]) - float(nxt["Translate"][k])) ** 2 for k in range(3)) ** 0.5
                    p["PrevDistance"] = sum((float(p["Translate"][k]) - float(prv["Translate"][k])) ** 2 for k in range(3)) ** 0.5
                fa = flo[1]
                if abs(float(fa["Translate"][1]) - low0) < 0.01: fa["Translate"] = [float(fa["Translate"][0]), mid - down, float(fa["Translate"][2])]      # (it starts at the bottom of its bob, as the game's)
                line += f"; octagon floor {hexh(flo[0])}: bobs {down:g} m, top {mid + up:g}"
            out.append(line)
    return out


def make_module(game_logic, name, sources, combine="and", latch=False, groups=None, join="or"):
    """the room module, its pillar and octagon driven by the sources (OR the game's saved flag, which the sources write); the floor switch's own drive, focus and
    flag write cut (ours takes priority)"""
    from . import ainb_gen
    new = ainb_gen._read(game_logic, ROOM + ".logic.module.ainb")
    specs = ed.decompose(new)
    nm = lambda i: ed.element_name(new, specs[i])
    one = lambda pre: next(i for i in range(len(specs)) if nm(i).startswith(pre))
    pillar, floor, focus, write = one("Gimmick_DodongoCavern_MovingGround_02"), one("Gimmick_DodongoCavern_MovingGround_01"), one("Gimmick_FocusOnGimmick"), one("TriggerGameDataSetBoolTrue")
    on = ainb_gen.join_sources(game_logic, new, specs, ainb_gen.add_sources(game_logic, new, specs, sources), combine, latch, groups, join)
    ainb_gen.flag_write(game_logic, new, specs, on, FLAG)
    up = ainb_gen.combiner(game_logic, new, specs, [on, ainb_gen.flag_read(game_logic, new, specs, FLAG)], "or")
    ed.connect(new, specs, pillar, "Move", up[0], up[1])
    ed.connect(new, specs, floor, "IsShortcut", up[0], up[1])
    ed.set_const(new, specs[focus], "play", 0)
    ed.set_const(new, specs[write], "IsDrive", 0)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def platform(b, lay, trig, cid, made, warn, touched):
    """a wire (or several, folded) raises the lava pillar: its room group runs a copy of the room module made for the sources"""
    from . import byml, logic_general as lg, trigger
    from .build import W, hexh, parse_hash
    ph = parse_hash(trig["then"]["target"], made)
    g = room_group(lay, ph)
    if g is None:
        warn.append(W("error", "condition-source", "This lava pillar has no room logic of its own: only the game's pillar in Dodongo's Cavern can be raised by a wire.", change=cid, set=lay.id, hash=ph))
        return f"{PILLAR} {hexh(ph)}: refused (no room group)"
    srcs = lg._sources(lay, trig["when"]["on"], made, warn, cid, ph, b.game)
    if srcs is None: return f"{PILLAR} {hexh(ph)}: refused (an object that can't be waited for)"
    moved = lg._to_static(lay, [(h, w, a) for h, _, w, a in srcs], touched) if srcs else []
    name = lg._name(b, lay, cid)
    ids = [f"Src{i:02d}_{hexh(h)[-6:]}" for i, (h, _, _, _) in enumerate(srcs)]
    data, rel = make_module(lg._logic(b), name, [(k, i) for (_, k, _, _), i in zip(srcs, ids)] + lg._flag_sources(trig), *trigger.options_of(trig),
                            groups=lg._groups(trig, srcs), join=trig.get("join", "or"))
    b.extra_files[rel] = (data, None, None)
    g["Logic"] = "Logic/Module/%s/%s.logic.module.ain" % (name, name)
    for eid, (h, _, _, _) in zip(ids, srcs): g["References"].insert(0, {"Id": eid, "Path": eid, "Reference": byml.U64(h)})
    lg._warn_untested(warn, cid, lay, ph, "platform_start", srcs)
    n = len(srcs) + len(trig.get("flags") or [])
    return (f"lava pillar {hexh(ph)}: rises from {n} source(s) instead of its floor switch, and stays up through the game's flag {FLAG} (module {name})"
            + (f"; moved to the Static layout: {', '.join(moved)}" if moved else ""))

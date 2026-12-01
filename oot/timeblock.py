"""SONG OF TIME BLOCKS (2026-11-24: how the blocks move when Link plays the Song of Time, and picking where one moves; the kit's
`block_time_pair`, experiments/time_blocks_1124.py): the module the game gives its signs, for every sign the level placed that no group drives yet.

THE GAME'S WAY (files: the Spirit Temple's room 16 group, SpiritTemple_Level_Room_16_Prefab_77f2, the pair the kit copies):
- each sign's slot ActorLogicSongOfTimeSymbol (the sign answers the song by its own program; the slot's `isEnableAttention` lets it);
- `isEnableAttention` of both signs = Link inside either of the pair's round Areas (one HoldActorObserverBySensorHitInfo 'Player' over both
  ActorLogicAreaActor slots, as room 16 has it) AND not inside the room's own small box (Area_7e40: that room's alone, so not built here);
- the blocks and their safe spots (DestinationAnchor) as ActorLogicSimpleActor slots, the scene's EventProxyRequestActor as its own slot
  (ActorLogicEventProxyRequestActor), all made at the load (`Logic_Create` 1), all in the module's group by their slots' names.
- each Area: room 16's, 8 m round (RigidBodyShapeType 0, scale 8), 8 m under its sign and 4 m in front of it (the sign's own +z, turned with it).
HERE: the signs a level added that are linked to each other (a pair, or more) are one module; a sign alone is one too. The blocks a sign links, their safe
spots and the scene that links a sign come with it. Not run in game."""
import math

from . import byml
from .build import W, hexh, parse_hash

SIGN = "Obj_SongOfTimeSign_A_01"
BLOCK = "Obj_SongOfTimeBlock_A_01"
SAFE = "DestinationAnchor"
SCENE = "EventProxyRequestActor"
PROTO = "SpiritTemple_Level_Room_16_Prefab_77f2.logic.module.ainb"      # (0 a SimpleActor, 4 the scene's slot, 5 a sign's slot)
SLOTS = {"simple": ("ActorLogicSimpleActor", (PROTO, 0)), "scene": ("ActorLogicEventProxyRequestActor", (PROTO, 4)), "sign": ("ActorLogicSongOfTimeSymbol", (PROTO, 5))}
# ROOM 16's AREAS (files: Area_2092 at [44.44, 94.84, -54.59] for the sign at [40.43, 102.84, -54.59] turned pi/2; Area_7257 the same for the other)
AREA_SCALE = [8.0, 8.0, 8.0]
AREA_OFF = (0.0, 94.83999633789062 - 102.83999633789062, 44.44 - 40.43)      # (the sign's own x, y, z: 4 m in front (+z turned pi/2 is world +x), 8 m down)


def _links(a, gy=None):
    return [(int(l["Dst"]), str(l.get("Name"))) for l in a.get("Links", []) or [] if gy is None or str(l.get("Name")) == gy]


def area_at(sign):
    """(translate, rotate) of a sign's Area: room 16's place, turned with this sign (its yaw)"""
    t = float((sign.get("Rotate") or [0, 0, 0])[1])
    c, s = math.cos(t), math.sin(t)
    x, y, z = AREA_OFF
    p = [float(v) for v in sign["Translate"]]
    return [p[0] + x * c + z * s, p[1] + y, p[2] - x * s + z * c], [0.0, 0.0, 0.0]


def sets_of(lay, signs):
    """the signs joined by their links to each other: [[hash, ...]] (a pair is one set)"""
    left, out = set(signs), []
    while left:
        st, got = [min(left)], []
        while st:
            h = st.pop()
            if h not in left: continue
            left.discard(h); got.append(h)
            _, a = lay.find(h)
            st += [d for d, _ in _links(a) if d in left]
            st += [x for x in left if any(d == h for d, _ in _links(lay.find(x)[1]))]
        out.append(sorted(got))
    return out


def _pointer_multi(a, specs, dst, in_name, sources):
    """a POINTER multi input (the observer's SensorHitInfoMulti over several areas) as room 16's own entry has it [files: its E9]: the input's source at
    byte 8 is -100 and its count at 10, the rest 0; each multi entry (element u16, that element's pointer output index u16, 0 u32). ainb_edit.set_multi
    writes bool ones (its output index is a bool's, and it clears byte 8, where a pointer input keeps its source)."""
    import struct
    from . import ainb_edit as ed
    d = specs[dst]
    ent = d.ins[5][ed.input_index(a, d, in_name, 5)]
    d.multi = [struct.pack("<HHI", src, ed.output_index(a, specs[src], out, 5), 0) for src, out in sources]
    struct.pack_into("<hh", ent, 8, -100, len(sources))
    ent[12:] = bytes(len(ent) - 12)
    ed.refresh_links(a, specs, dst)


def module(game_logic, name, signs, simples, scenes, areas):
    """(bytes, 'Logic/<name>.logic.module.ainb'): slot ids (signs, simples, scenes, areas) as room 16 wires them"""
    from . import ainb_edit as ed, ainb_gen as ag
    new = ag._read(game_logic, ag.BASE_FROM)
    specs = []
    for i in simples: specs.append(ag.class_slot(game_logic, new, *SLOTS["simple"], i))
    for i in scenes: specs.append(ag.class_slot(game_logic, new, *SLOTS["scene"], i))
    sign_at = []
    for i in signs:
        specs.append(ag.class_slot(game_logic, new, *SLOTS["sign"], i))
        sign_at.append(len(specs) - 1)
    obs = ag.add_source(game_logic, new, specs, "area", areas[0])      # (the first Area and the observer)
    if len(areas) > 1:
        firsts = [obs[0] - 1]
        for i in areas[1:]:
            specs.append(ag.slot(game_logic, new, "area", i))
            firsts.append(len(specs) - 1)
        _pointer_multi(new, specs, obs[0], "SensorHitInfoMulti", [(x, "SensorHitInfo") for x in firsts])
    for s in sign_at: ed.connect(new, specs, s, "isEnableAttention", obs[0], obs[1])
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def lone_signs(b, lay, touched, made, warn):
    """after all changes: the signs the level added that no group drives get their module (above). The log lines."""
    from . import logic_general as lg, multi
    out = []
    mine = [h for h, what in touched.items() if what == "add" and (lay.find(h)[1] or {}).get("Gyaml") == SIGN and "Static" in lay.root and not lg._in_group(lay, h)]
    for group in sets_of(lay, mine):
        acts = {h: lay.find(h) for h in group}
        blocks = sorted({d for h in group for d, _ in _links(acts[h][1]) if str((lay.find(d)[1] or {}).get("Gyaml")) == BLOCK})
        safes = sorted({d for x in blocks for d, _ in _links(lay.find(x)[1]) if str((lay.find(d)[1] or {}).get("Gyaml")) == SAFE})
        scenes = sorted({int(a["Hash"]) for _, a in lay.actors() if str(a["Gyaml"]) == SCENE and any(d in group for d, _ in _links(a, "EventProxyRequestLink"))})
        spots = sorted({d for x in scenes for d, n in _links(lay.find(x)[1], "Reference") if str((lay.find(d)[1] or {}).get("Gyaml")) == SAFE} - set(safes))
        if any(lg._in_group(lay, x) for x in blocks + safes + scenes + spots):
            warn.append(W("warning", "time-in-group", "A Song of Time block or its scene is already in another group, so its signs were left as they are.", set=lay.id, hash=group[0]))
            continue
        mname = multi._name(b, lay, f"time{group[0]:x}")
        ids, areas = {}, []
        for n, h in enumerate(group):
            p, r = area_at(acts[h][1])
            key = f"time/{hexh(h)}#area"
            b._one(lay, {"op": "add", "type": "Area", "translate": p, "scale": AREA_SCALE, "rotate": r, "file": "Static", "dynamic": {"RigidBodyShapeType": 0},
                         "replace_dynamic": True}, key, made, warn, touched)
            ids[f"Area_{n:02d}"] = parse_hash(made[key], made)
            areas.append(f"Area_{n:02d}")
        signs = [f"Sign_{n:02d}" for n in range(len(group))]
        ids.update(zip(signs, group))
        simples = [f"Block_{n:02d}" for n in range(len(blocks))] + [f"Safe_{n:02d}" for n in range(len(safes) + len(spots))]
        ids.update(zip(simples, blocks + safes + spots))
        sc = [f"Scene_{n:02d}" for n in range(len(scenes))]
        ids.update(zip(sc, scenes))
        moved = lg._to_static(lay, [(x,) + lay.find(x) for x in ids.values()], touched)
        data, rel = module(lg._logic(b), mname, signs, simples, sc, areas)
        b.extra_files[rel] = (data, None, None)
        gh = b.fresh_hash(lay, f"{mname}#group", made)
        made[f"{mname}#group"] = gh
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(gh), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mname, mname),
                                                           "References": [{"Id": i, "Path": i, "Reference": byml.U64(x)} for i, x in ids.items()]})
        if not blocks: warn.append(W("warning", "time-no-block", "This Song of Time sign links no block, so the song moves nothing.", set=lay.id, hash=group[0]))
        out.append(f"song of time: {len(group)} sign(s) {', '.join(hexh(h) for h in group)}, {len(blocks)} block(s), {len(safes)} safe spot(s), {len(scenes)} scene(s) (module {mname})"
                   + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
    return out

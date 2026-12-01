"""THE LAVA SPOUT LIFT (2026-11-24: the Fire Temple platforms a lava geyser moves, placed under platforms; the kit's `lift_spout_lava`,
experiments/spout_lift_1124.py): the Fire Temple's floor that a lava geyser carries up, built as the game builds its own in room 24.

THE GAME'S WAY (files: module Logic/GimmicSpoutLavaAndFloatFloor_2794.logic.module.ainb and room 24's FireTemple_Level_Room_24_Prefab_11ed, which calls it):
- the floor's slot, ActorLogicFireTempleFloatFloor (element 0): `GimmickOn` in (room 24: the Flare Dancer beaten), `RequestMove` out (Link is on it);
- the geyser's slot, ActorLogicSpoutLavaForMoveFloor (element 1): `StartSpout` = OR(the floor's RequestMove, Link at the top, a room flag). Link at the top is
  the room's Area_2859 watched for Link (ActorLogicAreaActor, Layer Player, then HoldActorObserverBySensorHitInfo 'Player': ainb_gen.add_source "area");
- the floor and the geyser in the Static layout, in the module's group by their slots' names.
HERE, for each Lava Spout Lift the level added that no group drives yet: the same module (oot/ainb_gen.py parts: the game's own two slots, its area pair, its OR)
with `GimmickOn` on (a placed one works from the load, as room 24's once its Flare Dancer is beaten); an Area at the top, where room 24 has its own: the same
size (8 x 2.5 x 9 m), the same place beside the floor (turned with it), 0.42 m above where the geyser stops; and the floor's sound tunnel (`TunnelStartY`,
`TunnelEndY`: world heights the game reads for its sound, TunnelOcclusionParam) at room 24's distances from the geyser. Not run in game."""
import math

from . import byml
from .build import W, hexh, parse_hash

FLOOR = "Obj_FireTemple_RiseFloor_A_01"
GEYSER_PREFIX = "Obj_FireTemple_Lava_A_"
PROTO = "GimmicSpoutLavaAndFloatFloor_2794.logic.module.ainb"      # (element 0 the floor's slot, 1 the geyser's)
FLOOR_SLOT, GEYSER_SLOT = ("ActorLogicFireTempleFloatFloor", (PROTO, 0)), ("ActorLogicSpoutLavaForMoveFloor", (PROTO, 1))
# ROOM 24's OWN NUMBERS (files: FireTemple_Static, the floor 0x2b036ba185e24dd4 at [-71.944, 171, 2.372] turned -pi/2, its geyser at y 150 with FirePillarMaxLength 24.1,
# Area_2859 at [-69.321, 174.525, 5.523] scale [8, 2.5, 9], not turned; the floor's TunnelStartY 160.6, TunnelEndY 174.53)
GAME_YAW = -math.pi / 2
AREA_SCALE = [8.0, 2.5, 9.0]
AREA_OFF = (-69.3206787109375 - -71.9437484741211, 5.5225372314453125 - 2.372079372406006)      # (x and z from the floor; its height: AREA_ABOVE)
AREA_ABOVE = 174.5245819091797 - 150.0 - 24.100000381469727      # (above where the geyser stops)
TUNNEL = (160.60000610351562 - 150.0, 174.52999877929688 - 150.0 - 24.100000381469727)      # (start above the geyser; end above where it stops)
LENGTH = 26.299999237060547      # (the geyser's own default FirePillarMaxLength: its BlackboardParamTable)
NO_GEYSER = "This Lava Spout Lift has lost its geyser (the lava under it), so nothing can carry it up. Place the Lava Spout Lift again from Objects (Platforms)."


def geyser_of(lay, a):
    """(hash, file, actor) of the floor's geyser: the lava it links (`Reference`) that links it back (`SpoutLava`), or None"""
    h = int(a["Hash"])
    for l in a.get("Links", []) or []:
        g = int(l["Dst"])
        w, b = lay.find(g)
        if b is not None and str(b["Gyaml"]).startswith(GEYSER_PREFIX) and any(int(x["Dst"]) == h and x.get("Name") == "SpoutLava" for x in b.get("Links", []) or []):
            return g, w, b
    return None


def top_of(geyser):
    """where the geyser stops: its y + its length (its own setting, else the pack's default)"""
    d = geyser.get("Dynamic") or {}
    return float(geyser["Translate"][1]) + float(d.get("FirePillarMaxLength", LENGTH))


def area_at(floor, geyser):
    """(translate, rotate) of the Area at the top: room 24's place beside its floor, turned with this floor"""
    t = (float((floor.get("Rotate") or [0, 0, 0])[1]) - GAME_YAW)
    c, s = math.cos(t), math.sin(t)
    x, z = AREA_OFF
    p = [float(v) for v in floor["Translate"]]
    return [p[0] + x * c + z * s, top_of(geyser) + AREA_ABOVE, p[2] - x * s + z * c], [0.0, t, 0.0]


def module(game_logic, name, floor_id, geyser_id, top_id):
    """(bytes, 'Logic/<name>.logic.module.ainb'): the game's module of the lift, switched on"""
    from . import ainb_edit as ed, ainb_gen as ag
    new = ag._read(game_logic, ag.BASE_FROM)
    specs = [ag.class_slot(game_logic, new, *FLOOR_SLOT, floor_id, {"GimmickOn": 1}), ag.class_slot(game_logic, new, *GEYSER_SLOT, geyser_id)]
    top = ag.add_source(game_logic, new, specs, "area", top_id)
    on = ag.combiner(game_logic, new, specs, [(0, "RequestMove"), top], "or")
    ed.connect(new, specs, 1, "StartSpout", on[0], on[1])
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def lone_lifts(b, lay, touched, made, warn):
    """after all changes: every Lava Spout Lift floor the level added that no group drives gets the game's module (above). The log lines."""
    from . import logic_general as lg, multi
    out = []
    for h, what in list(touched.items()):
        if what != "add": continue
        w, a = lay.find(h)
        if a is None or str(a["Gyaml"]) != FLOOR or "Static" not in lay.root or lg._in_group(lay, h): continue
        g = geyser_of(lay, a)
        if g is None:
            warn.append(W("warning", "spout-no-geyser", NO_GEYSER, set=lay.id, hash=h)); continue
        if lg._in_group(lay, g[0]): continue
        mname = multi._name(b, lay, f"spout{h:x}")
        p, r = area_at(a, g[2])
        key = f"spout/{hexh(h)}#top"
        b._one(lay, {"op": "add", "type": "Area", "translate": p, "scale": AREA_SCALE, "rotate": r, "file": "Static", "dynamic": {}, "replace_dynamic": True}, key, made, warn, touched)
        th = parse_hash(made[key], made)
        dyn = a.setdefault("Dynamic", {})
        dyn["TunnelStartY"], dyn["TunnelEndY"] = float(g[2]["Translate"][1]) + TUNNEL[0], top_of(g[2]) + TUNNEL[1]
        ids = {"Floor": h, "Geyser": g[0], "Top": th}
        moved = lg._to_static(lay, [(h, w, a), g, (th,) + lay.find(th)], touched)
        data, rel = module(lg._logic(b), mname, "Floor", "Geyser", "Top")
        b.extra_files[rel] = (data, None, None)
        group = b.fresh_hash(lay, f"{mname}#group", made)
        made[f"{mname}#group"] = group
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mname, mname),
                                                           "References": [{"Id": i, "Path": i, "Reference": byml.U64(x)} for i, x in ids.items()]})
        out.append(f"lava spout lift {hexh(h)}: geyser {hexh(g[0])} up to y {top_of(g[2]):.2f}, its top area {hexh(th)} (module {mname})"
                   + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
    return out

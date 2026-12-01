"""Things that fall from a Logic wire (a design decision, 2026-11-20: any trigger can be chosen, Link is never moved, the ladder falls where it is told and
nothing more; focus cutscenes and the jingle are set up separately with logic). Two Thens, built by the signal layer only (oot/signals.py):

THE FALLING LADDER (`ladder_fall`; since 2026-11-23 ANY ladder, not only the Deku Tree's,
with no need of the two stone parts that drop it, and with its landing spot set by the user). A ladder is a piece the game's collision marks
as one (oot/climb.py), the kit's Metal and Wooden Ladders and the Deku Tree's Falling Ladder among them. It falls as the game moves its own lifts, cages and the
Forest Temple's boss-key chest: a ResidentMoveTo placement group (oot/movegroup.py), the ladder and a mover in it, that glides down `drop` metres at `speed` m/s
when its saved flag turns on, and stays down after a load (the flag is saved). The wire's signal writes the flag (`TriggerGameDataSetBoolTrue`, as the Fire Temple's
cage rooms write theirs). GOES BACK UP (`ladder_up`, since 2026-11-26): its flag cleared, and the group glides back to where it stood [program: oot/movegroup.py];
the latest of Fall and Go back up wins, the flag being the memory (ainb_gen.follow_latest). How far and how fast are the ladder's own: `fall: {drop, speed}` on the change that placed it (the editor's landing ghost), else DROPS
and SPEED. The Deku Tree's ladder fell by its own clip before (`Obj_InsideTheDekuTree_Ladder_A_01_Fall`: its root straight down 10.53 m, no turn, read from the
files), which the group does the same way at any distance. A stopper beside it (the Deku Tree's room C pair, InsideTheDekuTree_Level_Room_C_Prefab_efa7 element 7,
`BootUp`) still opens with it; none is needed. A ladder baked into the area (the game's own scenery ladders) cannot move: its collision is in the area's bake.
A ladder that is an actor near Link stood still in its group (the Deku Tree's, and the Metal and Wooden Ladders' solid copies): each falls as a stand-in that
never turns into an actor (oot/standin.py). SEEN in the game (2026-11-25, runs/logic/near_ladder_fall, near_kit_ladders_fall): all three fell, and Link
climbed each where it landed. Going back up SEEN (2026-11-26, runs/logic/near_ladder_up): sent back up it rose and could not be climbed, stayed up after a
change of map, and fell again from its Fall wire.

THE FALLING LOG (`log_fall`, kit `tr_deku_falling_log`): the Deku Tree's log bridge, its stub and its break point. The stub (FallingFloor_A_01)
falls when Link stands on it and tells the log (its `Reference` link), which breaks at its break point. The stub's logic class is ActorLogicFallFloor; the game uses
that class once (ShadowTemple_Level_Room_B1F_B_Prefab_e203, element 16), with `StartFallImmediate` a constant 0. Ours drives `StartFallImmediate` from the wire: going
by its name it drops the stub with no one on it. Whether it does, and whether it still shakes first, is NOT KNOWN. "Stays done" is not offered: the game keeps a
fallen floor gone with a flag of its own read into `Logic_Delete` of the floor AND a stand-in for its fallen look (the Shadow Temple's), which this log has not.

Nothing else here has been seen in the game."""
import math

LADDER = "Obj_InsideTheDekuTree_FallingLadder_A_01"
STOPPER = "Obj_InsideTheDekuTree_Stopper_A_01"
LOG = "Obj_InsideTheDekuTree_FallingFloor_A_02"
STUB = "Obj_InsideTheDekuTree_FallingFloor_A_01"
NEAR = 2.5      # (m: a stopper this close to a ladder is its own when the editor did not say; the kit puts it 0.85 m away)

THINGS = {LADDER: "ladder", LOG: "log", STUB: "log"}
NO_STUB = "This Falling Log has lost its stub (the object it rests on), so nothing can make it fall. Place the Falling Log again from the Toolbox."
# HOW FAR A LADDER FALLS when its change does not say: its own height (`height`: its model's size in the game's actor database, the size the editor draws it at),
# so its top lands where its foot was; the Deku Tree's ladder as far as its own clip took it (DROPS). HOW FAST: SPEED, the Deku Tree ladder's own clip (9.9 m between
# frames 107 and 147 of 160; 7.4 m/s at 30 frames a second, a frame rate NOT read from the files); the game's own groups move at 1.75 (the Spirit Temple's lift) to
# 10 m/s (the Forest Temple's chest). The editor's landing ghost shows the same numbers (multi.decorate gives the kit's ladders `fall`)
DROPS = {LADDER: 10.53}
LADDERS = (LADDER, "Land_Gerudo_Ladder_A_02", "Land_Kokiri_LadderWood_A")      # (the Toolbox's ladders: the Falling, Metal and Wooden Ladders)
SPEED = 7.5
DROP_RANGE = (0.1, 100.0)
SPEED_RANGE = (0.5, 20.0)
BAKED = "This ladder is the game's own scenery: its collision is baked into the area, so it cannot fall. Place a ladder from Objects (Climbing) instead."
IN_GROUP = "This ladder already moves with a group of the game's (a lift or similar), so it cannot also fall."
CUT = ("A Cut Box crosses this ladder, so it is built as a cut copy, which may not fall with its group: it is an actor, as the Toolbox ladders' solid "
       "copies are, and those stood still in their groups. Move the Cut Box off the ladder to let it fall.")
NO_FLAGS = "A ladder falls through a saved flag, and saved flags are switched off."
BAD_FALL = "The ladder's fall must be {0} to {1} m down at {2} to {3} m/s."


def _base(t):
    t = str(t)
    if t.endswith(("_MkS", "_MkG")): return t[:-4]      # (its solid copy, oot/solid.py; its stand-in copy in its group, oot/standin.py)
    from . import cut
    return cut.base_of(t) or t      # (its cut copy, oot/cut.py: a Cut Box crosses it)


def thing(typ):
    """'ladder' | 'log' | None. A ladder: the kit's, or a type oot/climb.py has found to be one (`is_ladder`, which the build and the area's load ask first)"""
    t = str(typ)
    if t in THINGS: return THINGS[t]
    from . import climb
    b = _base(t)
    return "ladder" if b in LADDERS or climb._seen.get(b) else None


def is_ladder(game, typ):
    """is this type a ladder (the kit's, or by its own collision: oot/climb.py)"""
    from . import climb
    return _base(typ) in LADDERS or climb.is_ladder(game, str(typ))


def height(game, typ):
    """a type's height: its model's size in the game's actor database (oot/level.py Catalog `bounds`, what the editor draws it at); 0.0 when it has none"""
    from . import level
    b = level.catalog(game).bounds.get(_base(typ))
    return round(float(b[1][1]) - float(b[0][1]), 4) if b else 0.0


def default_drop(game, typ):
    """how far a ladder of this type falls when its change does not say (at scale 1): DROPS, else its height"""
    return DROPS.get(_base(typ)) or height(game, typ)


def refuse(b, lay, h, a, touched, made):
    """why the ladder `h` (actor `a`) cannot fall, or None: saved flags off, in a placement group of the game's, baked into the area, or its fall out of range"""
    from . import baked, savedflags
    if not savedflags.enabled(): return NO_FLAGS
    if "GroupGUID" in ((a.get("Phive") or {}).get("Placement") or {}): return IN_GROUP
    if (touched or {}).get(h) != "add" and baked.has_body(b.game, lay.area, lay.name, h): return BAKED
    try: fall_of(b, lay, h, made)
    except ValueError as e: return str(e)
    return None


def fall_of(b, lay, h, made):
    """(drop m, speed m/s, said) of the ladder `h`: the `fall` of the change that placed it, else `default_drop` times its scale, and SPEED.
    Raises ValueError (BAD_FALL) for numbers out of range"""
    cid = next((k for k, v in (made or {}).items() if _hash(v) == h and "#" not in str(k)), None)
    c = (getattr(b, "change_index", None) or {}).get(cid) or {}
    f = c.get("fall") if isinstance(c.get("fall"), dict) else {}
    a = lay.find(h)[1]
    t = str(a.get("Gyaml"))
    sy = a.get("Scale")
    sy = float(sy[1]) if isinstance(sy, list) else float(sy) if sy is not None else 1.0
    try:
        drop = float(f["drop"]) if f.get("drop") is not None else default_drop(b.game, t) * sy
        speed = float(f["speed"]) if f.get("speed") is not None else SPEED
    except (TypeError, ValueError):
        raise ValueError(BAD_FALL.format(*DROP_RANGE, *SPEED_RANGE))
    if not (DROP_RANGE[0] <= drop <= DROP_RANGE[1] and SPEED_RANGE[0] <= speed <= SPEED_RANGE[1]): raise ValueError(BAD_FALL.format(*DROP_RANGE, *SPEED_RANGE))
    return round(drop, 4), round(speed, 4), bool(f)


def _hash(v):
    try: return int(v, 16) if isinstance(v, str) else int(v)
    except (TypeError, ValueError): return None


def stopper_of(b, lay, h, made):
    """the stopper of the ladder `h`: the part of the same merged piece (its add's editor.group names the ladder's add), else the nearest within NEAR; or None"""
    cid = next((k for k, v in (made or {}).items() if _hash(v) == h), None)
    if cid is not None:
        for k, c in (getattr(b, "change_index", None) or {}).items():
            if c.get("op") == "add" and c.get("type") == STOPPER and (c.get("editor") or {}).get("group") == "@" + str(cid) and k in made:
                s = _hash(made[k])
                if s is not None and lay.find(s)[1] is not None: return s
    a = lay.find(h)[1]
    p = [float(v) for v in a.get("Translate") or (0.0, 0.0, 0.0)]
    best, far = None, NEAR
    for _w, x in lay.actors():
        if str(x.get("Gyaml")) != STOPPER: continue
        d = math.dist(p, [float(v) for v in x.get("Translate") or (0.0, 0.0, 0.0)])
        if d <= far: best, far = int(x["Hash"]), d
    return best


def stub_of(lay, h):
    """the stub (FallingFloor_A_01) of the log `h`: the log's own `Reference` link, as the game links them (or `h` itself when it is the stub); or None"""
    a = lay.find(h)[1]
    if a is None: return None
    if str(a.get("Gyaml")) == STUB: return h
    for l in a.get("Links") or ():
        if str(l.get("Name") or l.get("Gyaml")) != "Reference": continue
        d = int(l.get("Dst", -1))
        x = lay.find(d)[1]
        if x is not None and str(x.get("Gyaml")) == STUB: return d
    return None

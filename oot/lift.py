"""THE GAME'S LIFTS (a design decision, 2026-11-24: a lift can be linked to a wire that sets it off, its path can be set, and it moves as
smoothly as in the unmodded game): the platforms the game runs with the logic class `ActorLogicElevatorLift_A_00`, linked the game's way and moved by their own motor.

What the game does [files, read 2026-11-24]:
- WHICH: every actor pack whose ActorParam (its own or its nearest parent's) names `ActorLogicNodeRef` .../ActorLogicElevatorLift_A_00 (a scan of all 8,373 packs):
  `Obj_ForestTemple_Elevator_A_01`, `Obj_InsideGanonCastle_ElevatedFloor_A_01`, `Obj_FireTemple_RiseFloor_A_02`, `Obj_InsideJabu_Jabu_MoveFloor_A_01` (and the base
  `Obj_Base_ElevatorLift_A_00`). The Jabu-Jabu Cave Platform keeps its own build (the game's room 1 group copied: oot/logic_general.py `platform_general`, seen
  in the game); the others are built here.
- THE SLOT: 8 placements in the game's modules (Forest Temple rooms 2 and 11, Meg's stage, Ganon's Castle room 1, Jabu room 1). Inputs `IsTargetFloor`, `IsInPlayer`,
  `IisForceWarp`, `IsLightReverse`, `WarpRailIndex` (2 in all 8), `Logic_Create`, `Logic_Delete`, `RespawnTrigger`. A switch drives `IsTargetFloor` (Forest Temple room
  11: AND(Link in the far landing's area, the switch's saved flag `ForestTemple_SageOfForest_ElevatorSwitch_02`); Jabu room 1: AND(the flag, Link below)). The editor's
  Jabu build drives `IsTargetFloor` straight from the flag and the lift went down in the game (tasks/STATUS_D.md "JABU LIFT FIXED", `30_jabu2`). `IsLightReverse` only
  turns its lamp's on/off look round (the lift's AI: XOR(moving, IsLightReverse) -> OnOffAnimController `IsOn`): 0 in 7 of the 8.
- THE MOVE (its own AI, `AI/Obj_Base_ElevatorLift_A_00.root.ainb` in its pack, and `AI/ElevatorLiftMove.module.ainb` in Pack/AI.Global.Product.111.pack.zs): a physics
  slider (`OneShotSliderConstraintSetting` "Constraint") from its home `BeginPos` to `EndPos` = home + MoveDirection x MoveDistance (`QueryActorGetHomePosition`,
  `QueryMathMulF32AndVector3f`, `QueryMathAddVector3f`; world axes, the lift's turn is not applied). When the lift has a rail (`QueryHasValidRail`) the slider runs
  from its rail's point 0 to point 1 instead. A motor (`ExecuteControlSliderMotorObject`, positive toward EndPos) moves it; "StoppingAtTarget" / "StoppingAtBase" at the
  ends; the stop sound `ExecuteEmitElevatorStopSE` (StopSEThreshold). Its blackboard (MoveLift table, instance values, the Dynamic block): ForwardSpeed 1.0, BackSpeed
  1.0, LimitMinSpeed 0.01, DecelDistance 0.5, MoveDistance 10.0, MoveForce 100.0, MoveBeginWaitFrame 60.0, StopSEThreshold 0.025, MoveDirection (0, 1, 0),
  IsFirstMoveInstance false. The game's Forest Temple lifts set ForwardSpeed = BackSpeed (3.5 in room 11, 4.0 in room 2) and StopSEThreshold 0.02; nothing else.
  So how smoothly it starts and stops is the lift's own (its motor, DecelDistance, LimitMinSpeed): the editor writes only the path and the speed.
- A lift in no group of logic stands still (tasks/STATUS_D.md: placed in the Colossus, it did not move in 12 s).
- THE STOPS [files, read 2026-11-24]: every pack's MoveLift table is the same file (MoveDirection (0, 1, 0), MoveDistance 10), and four of the game's switch lifts run on a
  rail (`Rails`: point 0 where it stands, point 1 its far stop; Ganon's has a third, its `WarpRailIndex` 2): Forest Temple room 11 125.48 -> 103.52 (down), the Fire Temple's
  rising floor 158.05 -> 178.05 (up), Ganon's Castle 128.43 -> 105.87, Jabu 91 -> 74.15. Forest Temple room 2's goes by its Dynamic: 100 -> 59.73 (down 40.27).
- HOW THE GAME RUNS A SWITCH LIFT [files, the same in all five]: two invisible `Area` zones watched for Link ('Player'), each ANDed with the enabling flag when there is one:
  `IsInPlayer` <- Link in THE SHAFT, a thin column round the lift from its lower stop to above its upper stop (he is on it); `IsTargetFloor` <- Link in THE CALL AREA, the
  floor round its far stop (he is down there, so it comes to him). Forest Temple room 11, the switch lift: both ANDed with `ForestTemple_SageOfForest_ElevatorSwitch_02`,
  the flag the switch's own Focus event sets; Jabu room 1: with `InsideJabuJabuBelly_Room01_LiftMoveDown`; room 2, Ganon's (and the Fire Temple, its prefab's inputs
  `Activate` / `TargetFloor`, room 5) have no flag. So once switched on, the lift is the game's ordinary elevator: Link stands on it and it takes him to the other stop,
  and it comes to the floor he is on. What its AI does with the two (AI/Obj_Base_ElevatorLift_A_00.root.ainb: `IsMoveToPos` <- `IsTargetFloor`; at a stop with
  OR(`IsInPlayer`, Link touching it) a counter of MoveBeginWaitFrame) is read in part only; the riding was seen in the game: below.
- THE AREA'S BOX [files, by fit]: its Translate is the middle of its BOTTOM face; it reaches 2 x Scale.y up and Scale.x / Scale.z to each side (`RigidBodyShapeType` 3: a
  cylinder of radius Scale.x). Every one of the five shafts then runs from its lower stop to 1 to 4.4 m over its upper stop, and every call area holds its far stop; read
  as centred, three shafts miss a stop and room 11's call area misses its floor. (The game tests' Trigger Box run agrees: a box fired only with its Translate at most 0.5 m
  over the floor, oot/area.py FLOOR_REACH. The Trigger Box is built bottom-on-the-floor either way.)
  The zones, from each stop [files]: Forest Temple room 11 shaft a6d2 half 1 x 1 m, 0.09 m over the lower stop to 3.13 over the upper (room 2's 837b: half 1, +0.66 / +3.11);
  Ganon 4aa2 half 2.37 x 2.39, 5.04 under / 4.4 over; Fire Temple 9be9 round r 1.5, 1.04 under / 0.96 over; Jabu c66e round r 2.07, 0.05 under / 2.8 over. Call areas: room
  2's bcee round r 42 centred on its lift, from the far stop up 6 m; room 11's 3ec8 a box 72 x 89 m over the room below (7.89 under the stop, 5.67 over); Ganon 725e 19 x 33 m;
  Fire dd62 50 x 50 m; Jabu 378a 65 x 15 m: each drawn over its room's floor.

Ours: "Moves" (platform_start) on one of TYPES puts the lift in a module of the signal layer (oot/signals.py) as the game's slot class (ainb_gen.SLOT_PROTOS "lift": the
Forest Temple room 2 lift's slot), driven as the game drives its room 11 switch lift: the build places the two zones (`zones`, below; Areas in the lift's own file and module),
and `IsInPlayer` <- AND(Link in the shaft, the wire), `IsTargetFloor` <- AND(Link in the call area, the wire), the wire latched (the game's flag stays set). So a switch
switches the lift on for good (a design decision, 2026-11-24: once switched on the lift moves whenever Link stands on it, as its ordinary
behaviour, not only once to the chosen stop); before, `IsTargetFloor` was the wire alone: it went to its far stop once and stayed. The shaft is the game's
own for that lift type; the call area is room 2's (the game's one call area centred on its lift, not drawn to a room), cut so it never holds Link at the other stop. Its
path is its Dynamic MoveDirection and MoveDistance, written by the editor's lift handle (web/js/edit/lifts.js), or its rail.
"""
import math

NODE = "ActorLogicElevatorLift_A_00"
CAVE = "Obj_InsideJabu_Jabu_MoveFloor_A_01"      # (logic_general.LIFT: its own build)
TYPES = ("Obj_ForestTemple_Elevator_A_01", "Obj_InsideGanonCastle_ElevatedFloor_A_01", "Obj_FireTemple_RiseFloor_A_02")
ALL = TYPES + (CAVE,)
# the lift's own blackboard values when its Dynamic block says nothing (Component/Blackboard/BlackboardParamTable/MoveLift, InitVal)
DEFAULTS = {"ForwardSpeed": 1.0, "BackSpeed": 1.0, "LimitMinSpeed": 0.01, "DecelDistance": 0.5, "MoveDistance": 10.0, "MoveForce": 100.0, "MoveBeginWaitFrame": 60.0,
            "StopSEThreshold": 0.025, "MoveDirection": (0.0, 1.0, 0.0)}
# what the editor lets you set (the game's own: 0.97 to 40.28 m, 2 to 5 m/s)
DISTANCES = (0.5, 100.0)
SPEEDS = (0.5, 10.0)
RAIL = "This lift follows the level's own rail: its path is the rail's first two points."
NO_PATH = "This lift's path has no length: give it a direction and a distance."


def base(t):
    t = str(t)
    return t[:-4] if t.endswith("_MkS") else t


def is_lift(t):
    """one of the lifts built here (not the Cave Platform, which keeps its own build)"""
    return base(t) in TYPES


def has_rail(a):
    return bool(a and a.get("Rails"))


def _vec(v):
    if isinstance(v, dict): v = [v.get("X", 0.0), v.get("Y", 0.0), v.get("Z", 0.0)]
    try:
        out = [float(x) for x in v]
        return out if len(out) == 3 and all(math.isfinite(x) for x in out) else None
    except (TypeError, ValueError):
        return None


def path_of(a):
    """{dir: unit [x, y, z] or None, dist, speed, back, rail}: the path the game reads from the lift's Dynamic block (its defaults where it says nothing)"""
    d = dict((a or {}).get("Dynamic") or {})
    raw = _vec(d.get("MoveDirection", DEFAULTS["MoveDirection"]))
    n = math.sqrt(sum(x * x for x in raw)) if raw else 0.0
    try: dist = float(d.get("MoveDistance", DEFAULTS["MoveDistance"]))
    except (TypeError, ValueError): dist = float("nan")
    num = lambda k: float(d[k]) if isinstance(d.get(k), (int, float)) and not isinstance(d.get(k), bool) else DEFAULTS[k]
    return {"dir": [x / n for x in raw] if n > 1e-6 else None, "dist": dist * n if n > 1e-6 and math.isfinite(dist) else 0.0,      # (the game multiplies: a longer vector goes further)
            "speed": num("ForwardSpeed"), "back": num("BackSpeed"), "rail": has_rail(a)}


def end_of(a):
    """the world point the lift's home goes to (home + MoveDirection x MoveDistance), or None when it follows a rail or has no path"""
    p = path_of(a)
    if p["rail"] or not p["dir"] or p["dist"] <= 0: return None
    home = [float(x) for x in a["Translate"]]
    return [home[i] + p["dir"][i] * p["dist"] for i in range(3)]


def why_not(a):
    """a plain reason the lift won't go anywhere, or None"""
    p = path_of(a)
    if p["rail"]: return None
    if not p["dir"] or not (p["dist"] > 0): return NO_PATH
    return None


def words(a):
    """'22 m up' / '5 m down' / '4 m sideways' / 'along its rail'"""
    p = path_of(a)
    if p["rail"]: return "along its rail"
    if not p["dir"]: return "nowhere"
    y = p["dir"][1]
    way = "up" if y > 0.99 else "down" if y < -0.99 else "sideways" if abs(y) < 0.01 else "up and across" if y > 0 else "down and across"
    return f"{p['dist']:g} m {way}"


def rail_stops(lay, a):
    """[point 0, point 1] of the rail the lift names (its `Rails` reference, looked up in every file of the layout), or None"""
    want = {int(r.get("Dst", 0)) for r in (a.get("Rails") or []) if isinstance(r, dict)}
    for root in (getattr(lay, "root", None) or {}).values():
        for r in (root or {}).get("Rails", []) or []:
            if int(r.get("Hash", 0)) in want:
                pts = [_vec(p.get("Translate")) for p in r.get("Points", []) or []]
                return pts[:2] if len(pts) >= 2 and all(pts[:2]) else None
    return None


def stops(a, lay=None):
    """(where it stands, its far stop) in world metres: its rail's first two points, else home and home + MoveDirection x MoveDistance; None when it goes nowhere"""
    if has_rail(a): return tuple(rail_stops(lay, a) or ()) or None
    far = end_of(a)
    return ([float(x) for x in a["Translate"]], far) if far else None


# THE SHAFT the game gives its own lift of each type ({round, half: (x, z), under: m under the lower stop, over: m over the upper}): see the docstring
SHAFT = {"Obj_ForestTemple_Elevator_A_01": {"round": False, "half": (1.0, 1.0), "under": -0.09, "over": 3.13},      # (room 11's a6d2, the switch lift)
         "Obj_InsideGanonCastle_ElevatedFloor_A_01": {"round": False, "half": (2.37, 2.39), "under": 5.04, "over": 4.4},      # (room 1's 4aa2)
         "Obj_FireTemple_RiseFloor_A_02": {"round": True, "half": (1.5, 1.5), "under": 1.04, "over": 0.96}}      # (room 5's 9be9)
# THE CALL AREA: Forest Temple room 2's bcee, round, r 42 m, from the far stop up 6 m. Cut so Link standing at the other stop is never in it: his body counts from about
# 0.5 to 1.5 m over his feet (the game tests' Trigger Box run, oot/area.py FLOOR_REACH), so its top stays CLEAR m under the near stop (a lift going down), or its edge CLEAR m
# short of the near stop's shaft (a lift going across)
CALL = {"r": 42.0, "up": 6.0}
CLEAR = 1.0
LOWEST = 1.5      # (a call area is never lower than this: Link standing at the far stop must reach into it)


def zones(a, lay=None):
    """the two Areas the build places for a lift linked by a wire, as the game's own: {"shaft": z, "call": z}, z = {translate (the middle of its bottom), scale, rotate,
    round}; None when it goes nowhere"""
    st = stops(a, lay)
    if not st: return None
    home, far = st
    sh = SHAFT.get(base(a.get("Gyaml")), SHAFT[TYPES[0]])
    dx, dy, dz = far[0] - home[0], far[1] - home[1], far[2] - home[2]
    across = math.hypot(dx, dz)
    lo, hi = min(home[1], far[1]), max(home[1], far[1])
    # the shaft: round it, from under the lower stop to over the upper; a lift that goes across gets a box along its way (turned to it on Y)
    yaw = math.atan2(-dz, dx) if across > 1e-3 else 0.0
    hx, hz = sh["half"]
    if across > 1e-3: hx, round_ = across / 2.0 + max(hx, hz), False
    else: round_ = sh["round"]
    shaft = {"translate": [(home[0] + far[0]) / 2.0, lo - sh["under"], (home[2] + far[2]) / 2.0], "scale": [hx, (hi - lo + sh["under"] + sh["over"]) / 2.0, hz],
             "rotate": [0.0, yaw, 0.0], "round": round_}
    # the call area: round the far stop
    r, up = CALL["r"], CALL["up"]
    if dy < 0: up = max(LOWEST, min(up, -dy - CLEAR))      # (going down: its top under the near stop)
    if abs(dy) < LOWEST + CLEAR + 0.5: r = max(LOWEST, min(r, across - max(sh["half"]) - CLEAR))      # (going across, or nearly: its edge short of the near stop)
    call = {"translate": [far[0], far[1], far[2]], "scale": [r, up / 2.0, r], "rotate": [0.0, 0.0, 0.0], "round": True}
    return {"shaft": shaft, "call": call}


def kit_info():
    """for the editor (multi.decorate puts it on a lift's kit piece as `lift`): the game's defaults and the editor's limits"""
    return {"types": list(TYPES), "defaults": {"dir": list(DEFAULTS["MoveDirection"]), "dist": DEFAULTS["MoveDistance"], "speed": DEFAULTS["ForwardSpeed"]},
            "distances": list(DISTANCES), "speeds": list(SPEEDS), "rail": RAIL, "noPath": NO_PATH}

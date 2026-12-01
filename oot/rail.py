"""A platform that moves along a rail drawn by the user (MAKER.md 12, tasks/STATUS_D.md "Moving platforms: rails, lens, switch").
Untested in game.

A rail is plain layout data: an entry of the `Rails` list in the layout's _Static file, {Hash, IsClosed, Gyaml "Guide", Name
"Guide", Points: [{Hash, Translate, NextDistance, PrevDistance, Dynamic: {WaitFrame}}]}; the mover names it in its own top-level
"Rails": [{"Dst": rail hash, "Gyaml": "Reference", "Name": "Reference"}] and takes its speed from Dynamic.MoveSpeed. Only the two
game movers that run by themselves from load (and the spike disc, which the game always puts on a rail) (no logic module, no switch) are offered: Obj_FireTemple_MoveFloor_A_01 (a 5 m
slab) and Obj_ShadowTemple_MoveFloor_A_03 (a vertical lift). Moving any other piece, a switch start, and the Lens of Truth are
refused with a reason (UNAVAILABLE): moving any piece failed in game (a rock clone did not appear), a switch start needs
a logic module. In game (Desert Colossus): the Fire Temple slab on a drawn rail moves and pushes Link; riding on it and
the Shadow Temple lift, which also moves on a drawn rail, are untested for carrying Link.

Document change:
  {"op": "rail", "set": "<Area>/<Set>", "hash": <mover hash or "@id">, "points": [[x, y, z], ...],
   "closed"?: false, "wait"?: <frames> | [<frames per point>], "speed"?: "slow" | "normal" | "fast" | <m/s 0.5..8>}
- closed false (default): an open rail, the platform goes to the end and back (the game's 2-point platforms); true: a loop.
  ("once along the rail" is not a mode the game has.)
- wait: frames to pause at each point (60 frames = 1 s; one number for every point, or one per point; default 0).
- speed: slow / normal / fast = 1.5 / 3.5 / 5 (what the game's own movers use), or a number (0.5 to 8 m/s; a sliding spike 0.5 to 12:
  the game's own spikes run at 1 to 11, oot/movespike.py).
- the platform is moved onto the first point and into the Static layout (where the game keeps rails).
- a sliding spike (Obj_MoveSpike_A_01 / _A_03, oot/movespike.py): the same rail; it heads for point 2 first and turns back at each end, and
  early when it bumps into something ahead [program]. A path that is not the game's shape (2 points, open, no pause) is built as drawn, with an
  info line (`spike-path`).
"""
import hashlib
import math

from . import byml
from .build import ChangeError, W, hexh, parse_hash, to_byml

MOVERS = ("Obj_FireTemple_MoveFloor_A_01", "Obj_ShadowTemple_MoveFloor_A_03", "Obj_ShadowTemple_MoveFloor_A_01")      # (the last: a real moving platform, added 2026-11-15; 1 in the game, on a rail with MoveSpeed 2 and WaitTime 2. Not seen on a path of ours)
# a hazard the game itself puts on a rail: all 21 placements of the spike disc (Obj_MoveSpike_A_01: 18, in 5 areas; _A_03: 3) have one, with
# the same `Rails` key and `MoveSpeed` as the platforms. Seen in the files only: a disc on a drawn rail was not run in game.
# and its three rolling rocks (a design decision, 2026-11-14): all 15 placements sit on a rail
# with a MoveSpeed (Kokiri Forest 1 at 6.5 m/s, the Fire Temple 10 at 3.5, the Gerudo Training Ground 4 at 8). Files only, not run in game.
# (_A_03: the Water Temple's spike, the same actor with a water splash; 3 of 3 on a 2-point rail: oot/movespike.py, 2026-11-27)
HAZARDS = ("Obj_MoveSpike_A_01", "Obj_MoveSpike_A_03", "Obj_Kokiri_RollingRock_A_01", "Obj_Firetemple_RollingRock_A_01", "Obj_GerudoTrainingGround_RollingRock_A_01")
SPEEDS = {"slow": 1.5, "normal": 3.5, "fast": 5.0}
MAX_POINTS, MIN_GAP, MAX_WAIT = 32, 0.2, 3600
PUSH = "a moving platform may push Link; riding on top of it is untested in game"
UNAVAILABLE = {
    "piece": "making any object move failed in game (a rock cloned onto the mover's pack did not appear at all); only the "
             "Fire Temple moving floor, the Shadow Temple lift and the Spike Disc follow a rail",
    "switch": "a platform is started with the When ... then ... card, not on its path (only the Cave Platform can be started)",
    "lens": "an object that only shows with the Lens of Truth is a fixed game type, not an option; not available yet",
}


def vec(p, what):
    if not (isinstance(p, (list, tuple)) and len(p) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                                 and math.isfinite(v) for v in p)):
        raise ChangeError(f"rail: {what} must be three numbers")
    return [float(v) for v in p]


def speed_of(v):
    if v is None: return SPEEDS["normal"]
    if isinstance(v, str):
        if v not in SPEEDS: raise ChangeError(f"rail: speed must be one of {', '.join(SPEEDS)} or a number")
        return SPEEDS[v]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0.5 <= v <= 8): raise ChangeError("rail: speed must be 0.5 to 8 m/s")
    return float(v)


def write_rail(b, lay, a, w, pts, closed, waits, cid, made):
    """The rail itself, as the game keeps it: an entry of the Static layout's `Rails` list, and the actor `a` (in layout file `w`) moved into the
    Static layout, onto the first point, with its `Rails` reference. Shared by the platforms (above) and the enemies that patrol (oot.enemyset).
    -> the rail's hash"""
    n = len(pts)
    rail_h = b.fresh_hash(lay, f"{cid}#rail", made)
    made[f"{cid}#rail"] = rail_h
    points = []
    for i, p in enumerate(pts):
        ph = b.fresh_hash(lay, f"{cid}#p{i}", made)
        made[f"{cid}#p{i}"] = ph
        d = {"Gyaml": "Guide", "Hash": byml.U64(ph), "Translate": p}
        if closed or i < n - 1: d["NextDistance"] = math.dist(p, pts[(i + 1) % n])
        if closed or i > 0: d["PrevDistance"] = math.dist(p, pts[(i - 1) % n])
        if waits[i]: d["Dynamic"] = {"WaitFrame": float(waits[i])}
        points.append(type(a)(d) if isinstance(a, dict) else d)
    rail = type(a)({"Gyaml": "Guide", "Hash": byml.U64(rail_h), "IsClosed": closed, "Name": "Guide", "Points": points})
    lay.root["Static"].setdefault("Rails", []).append(rail)
    if w != "Static":   # (the game keeps its movers and their rails in the Static layout)
        lay.root[w]["Actors"] = [x for x in lay.root[w]["Actors"] if x is not a]
        lay.root["Static"].setdefault("Actors", []).append(a)
    a["Translate"] = list(pts[0])
    a["Rails"] = [type(a)({"Dst": byml.U64(rail_h), "Gyaml": "Reference", "Name": "Reference"})]
    return rail_h


def apply(b, lay, c, cid, made, warn, touched):
    """one `rail` change on layout `lay` (Builder `b`): the log line"""
    for key, why in (("switch", "switch"), ("lens", "lens"), ("invisible", "lens")):
        if c.get(key):
            warn.append(W("error", "rail-unavailable", UNAVAILABLE[why], change=cid, set=lay.id))
            return f"rail: {key} refused"
    h = parse_hash(c.get("hash"), made) if "hash" in c else None
    if h is None: raise ChangeError("rail: no 'hash' (the platform)")
    w, a = lay.find(h)
    if a is None: raise ChangeError(f"rail: no object {hexh(h)} in {lay.id}")
    t = str(a["Gyaml"])
    from . import enemyset
    enemy = enemyset.is_enemy(t)   # (an enemy with its own numbers is named <Enemy>_Mk<hex>: its base decides)
    if enemy and not enemyset.patrol_ok(b.game, enemyset.base_of(t) or t):
        warn.append(W("error", "rail-unavailable", enemyset.why_no_patrol(t), change=cid, set=lay.id, hash=h))
        return f"rail: {t} refused"
    if not enemy and t not in MOVERS + HAZARDS:
        warn.append(W("error", "rail-unavailable", UNAVAILABLE["piece"], change=cid, set=lay.id, hash=h))
        return f"rail: {t} refused"
    pts = c.get("points")
    if not isinstance(pts, list) or not 2 <= len(pts) <= MAX_POINTS: raise ChangeError(f"rail: 2 to {MAX_POINTS} points")
    pts = [vec(p, f"point {i}") for i, p in enumerate(pts)]
    closed = c.get("closed", False)
    if not isinstance(closed, bool): raise ChangeError("rail: closed must be true or false")
    n = len(pts)
    for i in range(n if closed and n > 2 else n - 1):
        if math.dist(pts[i], pts[(i + 1) % n]) < MIN_GAP: raise ChangeError(f"rail: points {i} and {(i + 1) % n} are less than {MIN_GAP} m apart")
    wait = c.get("wait", 0)
    waits = wait if isinstance(wait, list) else [wait] * n
    if len(waits) != n or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x <= MAX_WAIT for x in waits):
        raise ChangeError(f"rail: wait is a number of frames (0 to {MAX_WAIT}), one for all points or one per point")
    from . import movespike
    spike = movespike.is_slider(t)
    if spike and isinstance(c.get("speed"), (int, float)) and not isinstance(c.get("speed"), bool): speed = movespike.speed_of(c["speed"])   # (a spike: up to 12 m/s)
    else: speed = speed_of(c.get("speed"))
    used = b.appears
    if (lay.id, "rail", h) in used: raise ChangeError(f"rail: this platform already has a rail (change {used[(lay.id, 'rail', h)]})")
    if "Static" not in lay.root: raise ChangeError(f"rail: {lay.id} has no Static layout to put the rail in")
    used[(lay.id, "rail", h)] = cid

    rail_h = write_rail(b, lay, a, w, pts, closed, waits, cid, made)
    touched.setdefault(h, "move")
    if enemy:   # (an enemy walks it at its own speed: the Speed setting; a patrol is the game's own AI for the Bubbles, the Moblin and the Big Poe)
        warn.append(W("info", "enemy-untested", "A path for an enemy is built the way the game's own patrols are, but has not been seen working in the game yet.",
                      change=cid, set=lay.id, hash=h))
        return f"{t} {hexh(h)} walks a {'loop' if closed else 'back-and-forth'} path of {n} points (rail {hexh(rail_h)})"
    d = a.setdefault("Dynamic", {})
    d["MoveSpeed"] = to_byml(speed, d.get("MoveSpeed"))
    if spike:   # (a spike pushes nobody: it hurts. Its path checked against the game's shape)
        odd = movespike.shape_warning(pts, closed, waits)
        if odd: warn.append(W("info", "spike-path", odd, change=cid, set=lay.id, hash=h))
        return f"{t} {hexh(h)} slides {'round a loop' if closed else 'back and forth'} on a rail of {n} points, {speed:g} m/s (rail {hexh(rail_h)})"
    warn.append(W("info", "rail-push", PUSH, change=cid, set=lay.id, hash=h))
    return (f"{t} {hexh(h)} on a {'loop' if closed else 'back-and-forth'} rail of {n} points, {speed:g} m/s"
            + (f", pausing {waits[0]:g} frames" if len(set(waits)) == 1 and waits[0] else "") + f" (rail {hexh(rail_h)})")

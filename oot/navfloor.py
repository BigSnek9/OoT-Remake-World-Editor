"""The Enemy Floor (kit `sw_enemy_floor`): an invisible, stretchable box that marks walkable ground for enemies (a design decision,
2026-11-17: a resizable invisible floor, so enemies put into new spaces work).

It is the game's invisible nav-mesh box `NavMeshDummyBox` (a 1 m box under its origin) in the editor, and NEVER placed in the game: the build puts a flat
rectangle of its size, at its top, into the area's own walk map (oot/navbake.py), with the walkable tops of every solid piece. Use it where a piece
gives no floor of its own (its collision can't be read, a gap between pieces, a spot to make sure of).

Its first version (2026-11-17, night) was placed as a copy of the box carrying a moving walk map of its own, the way the Shadow Temple's ferry carries
one: the game loaded the map and enemies did nothing different (quiet boots, then a test in the game). Gone; tasks/RESEARCH.md 19 has it.
"""
import math

BASE = "NavMeshDummyBox"
LIMITS = {"width": (1.0, 200.0), "length": (1.0, 200.0)}


def is_floor(t):
    return t == BASE


def size_of(scale):
    """(width, length) m of a floor placed at `scale` (decimetre steps, within LIMITS)"""
    s = list(scale or [1, 1, 1]) + [1, 1, 1]
    out = []
    for k, v in zip(("width", "length"), (s[0], s[2])):
        v = abs(float(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else 1.0
        lo, hi = LIMITS[k]
        out.append(min(max(round(v * 10) / 10, lo), hi))
    return tuple(out)


def rect(change):
    """an Enemy Floor change as (centre (its top), yaw, width, length): turned about the vertical only (it stays flat)"""
    t = [float(v) for v in (change.get("translate") or [0, 0, 0])]
    if len(t) != 3 or not all(math.isfinite(v) for v in t): raise ValueError("its place is not three numbers")
    r = change.get("rotate") or [0, 0, 0]
    yaw = float(r[1]) if isinstance(r, (list, tuple)) and len(r) == 3 else 0.0
    return (t, yaw, *size_of(change.get("scale")))

"""A TELEPORT LINK SPOT THAT SENDS LINK STRAIGHT BACK: the check before Play (oot/project.py problems(), wording in oot/friendly.py).

The game's own rule behind it: landing inside a Trigger Box that teleports sets it off, so a Teleport Spot standing inside a box that teleports every time
sends Link back at once. Checked for every Teleport Link wire ({"op": "trigger", "when": {"kind": "near", "on": [box]}, "then": {"kind": "teleport",
"target": spot}}): any such box (a Trigger Box set to fire every time) with any wire's spot inside it, in the same map.

    problems(doc) -> [{"level": "blocks", "code": "teleport-lands-in-box", "message", "change", "set"}]      one pass over the changes
Not seen in the game.
"""
import math

from .bounds import outline
from .build import ChangeError

REACH = 0.5        # (m: a spot this near a teleport box counts as inside it: Link stands about this wide)
CODE = "teleport-lands-in-box"
MESSAGE = "Link would land inside a teleport box and be sent straight back."


def _sibling(s):
    """the other age's map by its name (the editor's own fallback rule, web/js/edit/changes.js): "Area/X_Child" <-> "Area/X_Adult", else None"""
    if not isinstance(s, str): return None
    if s.endswith("_Child"): return s[:-6] + "_Adult"
    if s.endswith("_Adult"): return s[:-6] + "_Child"
    return None


def _same_map(a, b):
    if a.get("set") == b.get("set"): return True
    both = lambda c: c.get("ages") == "both" and _sibling(c.get("set"))
    return bool(both(a) and both(b) and _sibling(a.get("set")) == b.get("set"))


def _inside(box, p, reach):
    """is point p within `reach` of the box (an Area change: its middle, its turn about the vertical, its half sizes)"""
    try: x, z, yaw, hw, hl, y, hh = outline(box)
    except ChangeError: return False
    try: px, py, pz = (float(v) for v in p)
    except (TypeError, ValueError): return False
    dx, dz = px - x, pz - z
    c, s = math.cos(yaw), math.sin(yaw)
    lx, lz = dx * c - dz * s, dx * s + dz * c      # (into the box's own frame: the editor's turn, x' = x cos + z sin, z' = -x sin + z cos, undone)
    return abs(lx) <= hw + reach and abs(lz) <= hl + reach and abs(py - y) <= hh + reach


def problems(doc):
    changes = [c for c in (doc or {}).get("changes") or [] if isinstance(c, dict)]
    adds, fires, wires = {}, {}, []
    for c in changes:
        op = c.get("op")
        if op == "add": adds["@" + str(c.get("id"))] = c
        elif op == "tune":
            o = ((c.get("values") or {}).get("options") or {}) if isinstance(c.get("values"), dict) else {}
            if isinstance(o, dict) and "fires" in o: fires[c.get("hash")] = o.get("fires")
        elif op == "trigger" and isinstance(c.get("then"), dict) and c["then"].get("kind") == "teleport" and isinstance(c.get("when"), dict):
            wires.append(c)
    boxes = []
    for t in wires:
        if t["when"].get("kind") != "near": continue
        for r in t["when"].get("on") or []:
            b = adds.get(r)
            if b is not None and b.get("type") == "Area" and b.get("floorBox") is True and fires.get(r) == "every" and b not in boxes: boxes.append(b)
    out = []
    for t in wires:
        s = adds.get(t["then"].get("target"))
        if s is None or not isinstance(s.get("translate"), list): continue
        if any(_same_map(b, s) and _inside(b, s["translate"], REACH) for b in boxes):
            out.append({"level": "blocks", "code": CODE, "message": MESSAGE, "change": str(t.get("id")), "set": t.get("set")})
    return out

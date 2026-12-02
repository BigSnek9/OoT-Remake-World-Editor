"""THE WARP CORRIDOR'S CHECKS BEFORE PLAY (web/js/edit/warp.js; a design decision, 2026-12-01: any two doors joined through a small room out of the way).

What the editor writes is only what the build already builds: a Warp Corridor is a Safe Box (its anchor, never placed: oot/bounds.py) with scenery, two
Trigger Boxes and two Teleport Spots (its ends A and B); a Warp Door is a Trigger Box and a Teleport Spot. A door paired with an end is two Teleport Link
wires ({"op": "trigger", "when": {"kind": "near", "on": [box]}, "then": {"kind": "teleport", "target": spot}}): the door's box onto the end's spot, the
end's box onto the door's spot. Which is which the editor keeps in each add's `editor.warp` mark, which the build never reads:
    corridor members  {"id": "W<n>", "side": "corridor", "part"?: "box" | "spot" | "safe" | "wall" | "look", "end"?: 1 | 2}   (the anchor: no part)
    a Warp Door       {"side": "door", "part": "box" | "spot", "id"?, "end"?}                                                 (id and end: while paired)
This module only reads the document and says what would not work, in plain words (oot/friendly.py), so a level with a corridor whose numbers were
broken by hand, a part deleted alone, or a box set to fire once is caught before Play:
    warp-end-unpaired, warp-door-unpaired, warp-gone, warp-not-safe           likely: it builds, but a way leads nowhere or is not void-safe
    warp-id-twice, warp-part-missing, warp-wire-wrong, warp-other-map,
    warp-ages, warp-once, teleport-lands-in-box                                 blocks: Link would be lost, trapped or sent straight back
The game's own rule behind teleport-lands-in-box: landing inside a Trigger Box that teleports sets it off, so a spot inside an every-time warp box sends
Link back at once (the reason every spot stands 3 m from its box's middle). It is checked for any Teleport Link wire, not only the warps'.

    problems(doc) -> [{"level", "code", "message", "change", "set"}]      one pass over the changes, then lookups by id
Not seen in the game yet.
"""
import math

from .bounds import outline
from .build import ChangeError

REACH = 0.5        # (m: a spot this near a warp box counts as inside it: Link stands about this wide)
SAFE_REACH = 0.05  # (m: a spot on the Safe Box's floor is inside it)
END = {1: "A", 2: "B"}
SIDES = ("corridor", "door")


def _mark(c):
    ed = c.get("editor")
    w = ed.get("warp") if isinstance(ed, dict) else None
    return w if isinstance(w, dict) and w.get("side") in SIDES else None


def _num(wid):
    s = str(wid or "")
    return int(s[1:]) if s.startswith("W") and s[1:].isdigit() else None


def _sibling(s):
    """the other age's map by its name (the editor's own fallback rule, web/js/edit/changes.js): "Area/X_Child" <-> "Area/X_Adult", else None"""
    if not isinstance(s, str): return None
    if s.endswith("_Child"): return s[:-6] + "_Adult"
    if s.endswith("_Adult"): return s[:-6] + "_Child"
    return None


def _age(c):
    """"both", "Child", "Adult", or None (a map with no other age)"""
    a, s = c.get("ages"), c.get("set")
    if a == "both" and _sibling(s): return "both"
    if a in ("Child", "Adult"): return a
    return "Child" if isinstance(s, str) and s.endswith("_Child") else "Adult" if isinstance(s, str) and s.endswith("_Adult") else None


def _same_map(a, b):
    if a.get("set") == b.get("set"): return True
    return _age(a) == "both" and _age(b) == "both" and _sibling(a.get("set")) == b.get("set")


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


def _at(p, c):
    p["change"], p["set"] = str(c.get("id")), c.get("set")
    return p


def problems(doc):
    changes = [c for c in (doc or {}).get("changes") or [] if isinstance(c, dict)]
    labels = (doc or {}).get("labels") if isinstance((doc or {}).get("labels"), dict) else {}
    adds, groups, fires, wires = {}, {}, {}, []
    for c in changes:
        op = c.get("op")
        if op == "add":
            ref = "@" + str(c.get("id"))
            adds[ref] = c
            w = _mark(c)
            if w:
                ed = c.get("editor") or {}
                groups.setdefault(ed.get("group") if isinstance(ed.get("group"), str) else ref, []).append((c, w))
        elif op == "tune":
            o = ((c.get("values") or {}).get("options") or {}) if isinstance(c.get("values"), dict) else {}
            if isinstance(o, dict) and "fires" in o: fires[c.get("hash")] = o.get("fires")
        elif op == "trigger" and isinstance(c.get("then"), dict) and c["then"].get("kind") == "teleport" and isinstance(c.get("when"), dict):
            wires.append(c)
    into = {}      # (a spot -> the teleport wires onto it)
    for t in wires: into.setdefault(t["then"].get("target"), []).append(t)

    def wired(src_box, spot):
        return any(t["when"].get("kind") == "near" and list(t["when"].get("on") or []) == [src_box] for t in into.get(spot, []))

    corridors, doors = {}, []      # (id -> {anchor, ends: {1: {box, spot}, 2: {...}}}; [{box, spot}])
    out, orphans = [], set()
    for g, members in groups.items():
        anchor = next(((c, w) for c, w in members if "@" + str(c.get("id")) == g), None)
        if anchor is None:      # (the members of a corridor or a door whose anchor has gone)
            for c, w in members:
                if w["side"] == "corridor" and w.get("id") and w["id"] not in orphans:
                    orphans.add(w["id"])
                    out.append(_at({"level": "blocks", "code": "warp-part-missing", "message": f"Corridor {_num(w['id']) or '?'} is missing its Safe Box."}, c))
            continue
        a, wa = anchor
        if wa["side"] == "corridor" and not wa.get("part"):
            if not wa.get("id"): continue      # (not numbered yet: the editor numbers it as it is placed)
            if wa["id"] in corridors:
                out.append(_at({"level": "blocks", "code": "warp-id-twice", "message": "Two corridors (or two doors) use the same number."}, a))
                continue
            ends = {1: {"box": None, "spot": None}, 2: {"box": None, "spot": None}}
            for c, w in members:
                if w.get("part") in ("box", "spot") and w.get("end") in (1, 2) and ends[w["end"]][w["part"]] is None: ends[w["end"]][w["part"]] = c
            corridors[wa["id"]] = {"anchor": a, "ends": ends}
        elif wa["side"] == "door" and wa.get("part") == "box":
            spot = next((c for c, w in members if w["side"] == "door" and w.get("part") == "spot"), None)
            doors.append({"box": a, "spot": spot, "id": wa.get("id"), "end": wa.get("end")})

    def name(cid):
        C = corridors.get(cid)
        own = labels.get("@" + str(C["anchor"].get("id"))) if C else None
        return own if isinstance(own, str) and own.strip() else f"Corridor {_num(cid) or '?'}"

    by_end = {}
    for D in doors:
        box = D["box"]
        if D["spot"] is None: out.append(_at({"level": "blocks", "code": "warp-part-missing", "message": "This Warp Door is missing its Door Spot."}, box))
        if not D["id"]:
            out.append(_at({"level": "likely", "code": "warp-door-unpaired", "message": "This Warp Door leads nowhere yet."}, box))
            continue
        if D["id"] not in corridors or D["end"] not in (1, 2):
            out.append(_at({"level": "likely", "code": "warp-gone", "message": "This Warp Door's corridor end is gone."}, box))
            continue
        k = (D["id"], D["end"])
        if k in by_end:
            out.append(_at({"level": "blocks", "code": "warp-id-twice", "message": "Two corridors (or two doors) use the same number."}, box))
            continue
        by_end[k] = D

    for cid, C in corridors.items():
        a = C["anchor"]
        for e in (1, 2):
            E = C["ends"][e]
            missing = [w for w in ("box", "spot") if E[w] is None]
            for w in missing:
                out.append(_at({"level": "blocks", "code": "warp-part-missing", "message": f"{name(cid)} is missing its End {END[e]} {w}."}, a))
            if E["spot"] is not None and a.get("oob") == "safe" and not _inside(a, E["spot"].get("translate"), SAFE_REACH):
                out.append(_at({"level": "likely", "code": "warp-not-safe", "message": f"{name(cid)}'s End {END[e]} spot is outside its Safe Box."}, E["spot"]))
            D = by_end.get((cid, e))
            if D is None:
                if not missing: out.append(_at({"level": "likely", "code": "warp-end-unpaired", "message": f"{name(cid)}'s End {END[e]} leads nowhere yet."}, E["box"]))
                continue
            if missing or D["spot"] is None: continue
            if not _same_map(D["box"], a):
                out.append(_at({"level": "blocks", "code": "warp-other-map", "message": "This Warp Door is in another map from its corridor."}, D["box"]))
                continue
            if _age(D["box"]) != _age(a):
                out.append(_at({"level": "blocks", "code": "warp-ages", "message": "This Warp Door and its corridor are not for the same ages."}, D["box"]))
            ref = lambda c: "@" + str(c.get("id"))
            if not (wired(ref(D["box"]), ref(E["spot"])) and wired(ref(E["box"]), ref(D["spot"]))):
                out.append(_at({"level": "blocks", "code": "warp-wire-wrong", "message": f"{name(cid)}'s End {END[e]} isn't wired to its door. Pick Leads to again."}, E["box"]))
            for b in (E["box"], D["box"]):
                if fires.get(ref(b)) != "every":
                    out.append(_at({"level": "blocks", "code": "warp-once", "message": "This warp box works only once, so Link could be trapped. Set it to Every time."}, b))

    # ANY Teleport Link wire whose spot stands inside a box that teleports every time: Link lands, the box sets off, he is sent straight back
    boxes = []
    for t in wires:
        if t["when"].get("kind") != "near": continue
        for r in t["when"].get("on") or []:
            b = adds.get(r)
            if b is not None and b.get("type") == "Area" and b.get("floorBox") is True and fires.get(r) == "every" and b not in boxes: boxes.append(b)
    for t in wires:
        s = adds.get(t["then"].get("target"))
        if s is None or not isinstance(s.get("translate"), list): continue
        if any(_same_map(b, s) and _inside(b, s["translate"], REACH) for b in boxes):
            out.append(_at({"level": "blocks", "code": "teleport-lands-in-box", "message": "Link would land inside a warp box and be sent straight back."}, t))
    return out

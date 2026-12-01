"""My pieces: a piece made from a real room (MAKER.md 17). A box in any area of the game is turned into one kit piece that holds every
game piece inside it, at its exact position, turn and size from the game's own layout files.

`POST /api/capture {"area": "ForestTemple", "set"?: "ForestTemple", "min": [x, y, z], "max": [x, y, z], "name"?: "...", "hint"?: "...",
                     "exclude"?: [types, "Prefix*" or "0xhash"], "category"?: "Rooms", "theme"?: "ForestTemple", "save"?: true}`
  area, set: a folder and a set of the game's Banc layouts (`set` may be left out when the area has one set, or one named like the
             area, or `<area>_Child`); the box is in the game's world coordinates (what the editor shows).
  -> {"piece": the kit piece, "saved": bool, "path": ..., "summary": {...}}. Saved as kit/mine/<id>.json (git-tracked, one file per piece;
     the same box gives the same id, so capturing it again replaces it).
`GET /api/mine` -> {"pieces": [...]}     `POST /api/mine/delete {"id"}`
`POST /api/mine/expand {"id", "at": [x, y, z], "yaw"?: radians}` -> {"changes": [the `add` changes of its game pieces, anchor first]}
`GET /api/kit` also lists them (section "My pieces", `mine: true`, `tier` core), after the kit's own pieces.

The piece (kit fields as for any piece, plus):
  type, anchor    the anchor is the biggest captured piece (by model box; a tie goes to the one nearest the box centre). Its type is the piece's `type`; its own turn, size, Dynamic
                  block and layer are in `anchor`. The piece's origin is the anchor's position.
  parts           every other captured piece: {"type", "p": [dx, dy, dz] its position minus the anchor's (world axes, exact), "rotate":
                  [rx, ry, rz] its own turn from the file (left out when none), "scale" (left out when 1), "yaw" (= ry, radians, when it
                  turns only about the vertical), "dynamic" (the file's Dynamic block without room numbers and story events), "file"
                  ("Static" | "Dynamic": the layer it was in), "solid" (scenery: made solid by the solid-clone recipe, when that works),
                  "hash" (its hash in the game, for tracing)}. Placing the piece at a spot and a turn `yaw` moves every part's `p` round the
                  anchor and adds the turn to each part's own.
  captured        where it came from: {"area", "set", "min", "max", "anchorAt": [x, y, z] the anchor's world position, "count", "skipped":
                  {type: how many} (markers and logic objects that are not pieces: areas, anchors, air walls, events...), "links": {...}}
  solidNote       scenery that can't be made solid (Link may walk through it; `captured.notSolid` names the types), or ""
  linksNote       what is NOT rebuilt, in plain words (the pieces come over; the game's wiring between them does not: logic modules,
                  switch links, paths). When nothing inside is wired it says so.

A door's one needed wire, its link to its PushAirWall_DoorFront, is kept when both are in the box (the part's `links`; `expand` turns it
into a link change). `exclude` leaves out pieces a box catches by accident (a whole room's model whose origin is in the box: see
`captured.large`).

What is not carried: other links between pieces, the game's logic groups (`AiGroups`: a switch and what it opens, an enemy counter...),
rails (paths of moving pieces), Presence conditions and names. Triggers can be made again with the trigger tool on the pieces after
they are placed. A piece the editor cannot place (no actor of that type) is left out and counted in `skipped`."""
import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time

from . import level

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MINE = os.path.join(HERE, "kit", "mine")
SECTION = "My pieces"
MAX_PARTS = 800        # (a whole big room has a few hundred pieces)
MAX_SIDE = 300.0       # (m: a box bigger than this on a side is not a room)
# markers and logic objects that are not pieces a player places (types matched whole)
HELPER = re.compile(r"^(StartPos.*|Area|AreaCamera.*|.*Anchor.*|.*Area|DungeonRoom.*|EventRequestActor|VolumeFog.*|ForbiddenCreate.*|"
                    r"AirWall.*|PushAirWall.*|EftLoc_.*|Guide|.*Marker.*|Sound.*|Camera.*|.*Trigger.*)$")
_lock = threading.Lock()


class CaptureError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


# ------------------------------------------------------------------------------------------------ reading the game
def _plain(dyn):
    """a Dynamic block as plain JSON, without room numbers, story events and cross-references (64-bit hashes)"""
    from .build import clean_dynamic
    out = {}
    for k, v in clean_dynamic(dyn).items():
        j = level.jsonable(v)
        if isinstance(j, (bool, int, float)) or (isinstance(j, str) and not re.fullmatch(r"0x[0-9a-f]{16}", j)): out[k] = j
        elif isinstance(j, list) and all(isinstance(x, (bool, int, float)) for x in j): out[k] = j
    return out


def sets_of(game, area):
    """the set names of an area folder"""
    base = game.path("Banc/" + area)
    if not os.path.isdir(base): return []
    suf = "_Static" + level.SUFFIX
    return sorted(f[: -len(suf)] for f in os.listdir(base) if f.endswith(suf))


def _vec(v, what):
    if not (isinstance(v, (list, tuple)) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)):
        raise CaptureError("bad-box", f"{what} must be three numbers [x, y, z]")
    return [float(x) for x in v]


def _pick_set(game, area, name):
    if not re.fullmatch(r"[A-Za-z0-9_]+", str(area or "")): raise CaptureError("bad-area", "area must be an area folder name, like ForestTemple")
    sets = sets_of(game, area)
    if not sets: raise CaptureError("no-area", f"the game has no area called {area}", 404)
    if name:
        if name not in sets: raise CaptureError("no-set", f"{area} has no set {name} (it has {', '.join(sets)})", 404)
        return name
    for cand in (area, area + "_Child"):
        if cand in sets: return cand
    if len(sets) == 1: return sets[0]
    raise CaptureError("which-set", f"{area} has several sets ({', '.join(sets)}): say which with set", 400)


_huge_cache = {}
_vol_cache = {}


def _volume(game, typ):
    """the volume (m3) of the type's model box, 0 when it has none: the biggest piece is the one a tile hangs from"""
    if typ not in _vol_cache:
        try:
            from . import kitgen
            b = kitgen.measure(game, level.Catalog(game), typ)
            _vol_cache[typ] = (b[1][0] - b[0][0]) * (b[1][1] - b[0][1]) * (b[1][2] - b[0][2]) if b else 0.0
        except Exception:
            _vol_cache[typ] = 0.0
    return _vol_cache[typ]


def _huge(game, typ, limit=30.0):
    """True when the type's model is more than `limit` m across (a whole room's mesh: probably not wanted in a small tile)"""
    if typ not in _huge_cache:
        try:
            from . import kitgen
            b = kitgen.measure(game, level.Catalog(game), typ)
            _huge_cache[typ] = bool(b) and max(b[1][i] - b[0][i] for i in range(3)) > limit
        except Exception:
            _huge_cache[typ] = False
    return _huge_cache[typ]


def _size_and_bounds(game, parts_types, anchor_type, rel_positions):
    """(size, bounds) of the whole piece relative to the anchor: each type's model box moved to where its pieces stand (turns and sizes
    ignored: the box is approximate). Falls back to the pieces' positions alone."""
    boxes = {}
    try:
        from . import kitgen
        cat = level.Catalog(game)
        for t in sorted(set(parts_types) | {anchor_type})[:80]:
            try: boxes[t] = kitgen.measure(game, cat, t)
            except Exception: boxes[t] = None
    except Exception:
        pass
    lo = [min(p[i] for _, p in rel_positions) for i in range(3)]
    hi = [max(p[i] for _, p in rel_positions) for i in range(3)]
    for t, p in rel_positions:
        b = boxes.get(t)
        if b:
            for i in range(3):
                lo[i] = min(lo[i], p[i] + b[0][i]); hi[i] = max(hi[i], p[i] + b[1][i])
    lo, hi = [round(v, 3) for v in lo], [round(v, 3) for v in hi]
    return [round(hi[i] - lo[i], 3) for i in range(3)], [lo, hi]


def _excluded(typ, hexhash, rules):
    """True when an `exclude` rule names this piece: a type ("Obj_X"), a type prefix ("Land_Kokiri_DeadLeaves*") or a hash ("0x...")"""
    for r in rules:
        if r == typ or r == hexhash or (r.endswith("*") and typ.startswith(r[:-1])): return True
    return False


def capture(game, area, lo, hi, set_name=None, name=None, types=None, exclude=None, hint=None, category=None, theme=None):
    """the piece for the box (not saved): see the module doc. `types`: the game's actor types (Builder.types); `exclude`: types, type
    prefixes ending in * and hashes to leave out (a room model whose origin happens to sit in the box, leaves on the floor...)"""
    from . import build, solid
    lo, hi = _vec(lo, "min"), _vec(hi, "max")
    if any(lo[i] > hi[i] for i in range(3)): raise CaptureError("bad-box", "min must be below max on every side")
    if any(hi[i] - lo[i] > MAX_SIDE for i in range(3)): raise CaptureError("too-big", f"the box is more than {MAX_SIDE:g} m on a side: capture a room, not an area")
    sname = _pick_set(game, area, set_name)
    lay = build.Layout(game, area, sname)
    if not isinstance(exclude or [], list): raise CaptureError("bad-box", "exclude must be a list of types or hashes")
    rules = [str(x) for x in (exclude or [])]
    inside, skipped, left_out = [], {}, {}
    in_box = [(w, a) for w, a in lay.actors()
              if isinstance(a.get("Translate"), list) and len(a["Translate"]) == 3 and all(lo[i] <= float(a["Translate"][i]) <= hi[i] for i in range(3))]
    # the one wire a door needs: its link to its PushAirWall_DoorFront (the game's door opens through it), kept when both are in the box
    boxed = {int(a["Hash"]): a for _, a in in_box}
    door_walls = {}
    for _, a in in_box:
        typ = str(a["Gyaml"])
        if "Door" in typ and not HELPER.match(typ) and not _excluded(typ, "0x%016x" % int(a["Hash"]), rules):
            for l in a.get("Links") or []:
                d = boxed.get(int(l["Dst"]))
                if d is not None and str(d["Gyaml"]).startswith("PushAirWall_DoorFront") and l.get("Name", "Reference") == "Reference":
                    door_walls[int(a["Hash"])] = int(l["Dst"])
    wall_hashes = set(door_walls.values())
    for w, a in in_box:
        typ = str(a["Gyaml"])
        if _excluded(typ, "0x%016x" % int(a["Hash"]), rules):
            left_out[typ] = left_out.get(typ, 0) + 1
            continue
        if (HELPER.match(typ) and int(a["Hash"]) not in wall_hashes) or (types is not None and typ not in types):
            skipped[typ] = skipped.get(typ, 0) + 1
            continue
        inside.append((w, a))
    if not inside: raise CaptureError("empty", "there is no object of the game inside that box", 404)
    if len(inside) > MAX_PARTS: raise CaptureError("too-many", f"{len(inside)} objects are inside that box (at most {MAX_PARTS}): use a smaller box", 400)
    centre = [(lo[i] + hi[i]) / 2 for i in range(3)]
    # the anchor is the biggest piece (a room's or a wall's model, not a lamp that happens to hang at the centre); ties go to the nearest the centre
    inside.sort(key=lambda wa: (-round(_volume(game, str(wa[1]["Gyaml"])), 1), math.dist([float(x) for x in wa[1]["Translate"]], centre),
                                str(wa[1]["Gyaml"]), int(wa[1]["Hash"])))
    (aw, anchor), rest = inside[0], inside[1:]
    at = [float(x) for x in anchor["Translate"]]
    solids = {}

    def solid_ok(typ):
        if typ not in solids: solids[typ] = typ.startswith("Land_") and solid.problem(game, typ) is None
        return solids[typ]

    def turn(a):
        r = a.get("Rotate")
        return [float(x) for x in r] if isinstance(r, list) and len(r) == 3 and any(abs(float(x)) > 1e-9 for x in r) else None

    def size(a):
        s = a.get("Scale")
        if isinstance(s, (int, float)): s = [s, s, s]
        return [float(x) for x in s] if isinstance(s, list) and len(s) == 3 and any(abs(float(x) - 1.0) > 1e-9 for x in s) else None

    def common(w, a):
        d = {"file": w, "hash": "0x%016x" % int(a["Hash"])}
        if int(a["Hash"]) in door_walls: d["links"] = [{"to": "0x%016x" % door_walls[int(a["Hash"])], "name": "Reference"}]
        r, s, dyn = turn(a), size(a), _plain(a.get("Dynamic"))
        if r:
            d["rotate"] = r
            if abs(r[0]) < 1e-6 and abs(r[2]) < 1e-6: d["yaw"] = r[1]
        if s: d["scale"] = s
        if dyn: d["dynamic"] = dyn
        if str(a["Gyaml"]).startswith("Land_"): d["solid"] = solid_ok(str(a["Gyaml"]))
        return d

    parts = []
    for w, a in rest:
        t = [float(x) for x in a["Translate"]]
        parts.append(dict({"type": str(a["Gyaml"]), "p": [t[i] - at[i] for i in range(3)]}, **common(w, a)))
    anch = common(aw, anchor)
    members = {int(a["Hash"]) for _, a in inside}

    # what is not carried (plain words)
    inside_links = outside_links = kept_links = 0
    for _, a in inside:
        for l in a.get("Links") or []:
            if int(a["Hash"]) in door_walls and int(l["Dst"]) == door_walls[int(a["Hash"])]: kept_links += 1
            elif int(l["Dst"]) in members: inside_links += 1
            else: outside_links += 1
    logic = set()
    kinds = {int(a["Hash"]): str(a["Gyaml"]) for _, a in inside}
    for wk in ("Static", "Dynamic"):
        for ag in (lay.root.get(wk) or {}).get("AiGroups", []) or []:
            mine = [kinds[int(r["Reference"])] for r in ag.get("References", []) if r.get("Id") != "AiGroup" and int(r.get("Reference", -1)) in members]
            # (a door's own opening group is not wiring the user sees: the door opens through its air wall, which is kept)
            if mine and not all(re.search(r"Door|Hinge|ChainLock", t) for t in mine):
                logic.add(str(ag.get("Logic", "?")).rsplit("/", 1)[-1].split(".")[0])
    movers = sum(1 for _, a in inside if a.get("Rails"))
    wired = [str(a["Gyaml"]) for _, a in inside if re.search(r"Switch|CandleStick|Shutter|Lift|MoveFloor|Elevator|Door", str(a["Gyaml"]))]
    links = {"inside": inside_links, "outside": outside_links, "keptDoorWalls": kept_links, "logicGroups": sorted(logic), "paths": movers}
    notes = []
    if any("Switch" in t or "CandleStick" in t for t in wired): notes.append("switches and torches inside won't be linked yet: they come over, but they won't open or start anything")
    elif logic: notes.append(f"{len(logic)} of the game's wired groups inside (what a switch or an enemy count opens) won't be linked yet")
    if inside_links and not notes: notes.append(f"{inside_links} links between the objects inside are left out")
    if movers: notes.append(f"{movers} moving object{'s' if movers != 1 else ''} come without their paths")
    link_note = ("Some wiring is not carried: " + "; ".join(notes) + ". Trigger them again after you place the object.") if notes else "Nothing inside is wired, so nothing is left out."

    rel = [(str(anchor["Gyaml"]), [0.0, 0.0, 0.0])] + [(p["type"], p["p"]) for p in parts]
    sz, bounds = _size_and_bounds(game, [p["type"] for p in parts], str(anchor["Gyaml"]), rel)
    big = sorted({t for t, _ in rel if _huge(game, t)})
    not_solid = {}
    for _, a in inside:
        t = str(a["Gyaml"])
        if t.startswith("Land_") and not solid_ok(t): not_solid[t] = not_solid.get(t, 0) + 1
    solid_note = ("Link may walk through " + ", ".join(f"{n} object{'s' if n != 1 else ''} of scenery that can't be made solid" for n in [sum(not_solid.values())])
                  + ".") if not_solid else ""
    key = hashlib.blake2b(json.dumps([area, sname, lo, hi]).encode(), digest_size=4).hexdigest()
    nm = (str(name).strip() if name else "") or f"{area} object"
    if len(nm) > 40: raise CaptureError("bad-name", "a name is 40 letters at most")
    slug = re.sub(r"[^a-z0-9]+", "_", nm.lower()).strip("_")[:24] or "piece"
    piece = {"id": f"mine_{slug}_{key}", "type": str(anchor["Gyaml"]), "name": nm,
             "hint": (str(hint).strip() if hint else "") or f"A custom object made from {area}.", "internalName": f"Captured from {area}/{sname}", "category": category or "Props",
             "section": SECTION, "mine": True, "dynamic": anch.get("dynamic", {}), "size": sz, "bounds": bounds, "boundsApprox": True,
             "pivot": "bottom", "grid": 0.5, "turn": 90, "solid": "unknown", "proven": "no",
             "anchor": anch, "parts": parts,
             **({"theme": theme} if theme else {}),
             "captured": {"area": area, "set": sname, "min": lo, "max": hi, "anchorAt": at, "count": len(inside), "skipped": dict(sorted(skipped.items())),
                          "excluded": dict(sorted(left_out.items())), "large": big, "notSolid": dict(sorted(not_solid.items())), "links": links},
             "linksNote": link_note, "solidNote": solid_note,
             "note": f"{len(inside)} game objects from {area}/{sname}, each at its exact place, turn and size. Not run in game. {link_note}" + (f" {solid_note}" if solid_note else "")}
    return piece


# ------------------------------------------------------------------------------------------------ a tile made in the Studio
# The Studio (web/js/edit/studio.js; a design decision, 2026-11-19: pieces grouped into a new named tile that can go in any category): kit pieces lined up
# by hand, saved as one of My pieces in the same form as a captured one, so it places, moves, turns and breaks apart the same way.
# `POST /api/mine/studio {"name", "tab", "items": [{"type", "p", "r" (radians, the game's Z-Y-X), "s"?, "dynamic"?, "kit"?}], "anchor"?: index,
#                        "bounds"?: [[lo], [hi]] round the anchor, "studio"?: {the bench, to open it again}, "png"?: base64, "replace"?: id}`
#   -> {"piece", "path"}. The anchor (biggest by default: the client says which) is the piece's `type`; every other item is a part at its place
#   minus the anchor's. The same name saves over the same file (a new name: a new tile). Not carried yet: wiring between the pieces.
STUDIO_MAX = 200
STUDIO_TABS = ("switches", "doors", "platforms", "climbing", "hazards", "treasure", "props", "plants", "structures", "cliffs", "enemies")
PNG_MAX = 200 << 10


def _studio_vec(v, what, default=None):
    if v is None and default is not None: return list(default)
    if not (isinstance(v, (list, tuple)) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)):
        raise CaptureError("bad-items", f"{what} must be three numbers")
    return [round(float(x), 6) for x in v]


def studio_piece(name, tab, items, anchor=0, bounds=None, studio=None, types=None, hint=None):
    """the piece for a Studio bench (not saved): see above"""
    nm = str(name or "").strip()
    if not nm: raise CaptureError("bad-name", "give the tile a name")
    if len(nm) > 40: raise CaptureError("bad-name", "a name is 40 letters at most")
    if tab not in STUDIO_TABS: raise CaptureError("bad-tab", f"tab must be one of {', '.join(STUDIO_TABS)}")
    if not isinstance(items, list) or not items: raise CaptureError("bad-items", "a tile needs at least one object")
    if len(items) > STUDIO_MAX: raise CaptureError("too-many", f"a tile holds at most {STUDIO_MAX} objects")
    clean = []
    for i, it in enumerate(items):
        if not isinstance(it, dict) or not isinstance(it.get("type"), str) or not re.fullmatch(r"[A-Za-z0-9_\-]{1,96}", it["type"]):
            raise CaptureError("bad-items", f"object {i + 1} has no game type")
        if types is not None and it["type"] not in types: raise CaptureError("bad-items", f"the game has no {it['type']}")
        s = _studio_vec(it.get("s"), f"object {i + 1}'s size", [1, 1, 1])
        if any(abs(x) < 1e-4 for x in s): raise CaptureError("bad-items", f"object {i + 1} is sized to nothing")
        dyn = it.get("dynamic") if isinstance(it.get("dynamic"), dict) else {}
        clean.append({"type": it["type"], "p": _studio_vec(it.get("p"), f"object {i + 1}'s place"), "r": _studio_vec(it.get("r"), f"object {i + 1}'s turn", [0, 0, 0]),
                      "s": s, "dynamic": dyn, "kit": str(it["kit"])[:96] if isinstance(it.get("kit"), str) else None})
    if not isinstance(anchor, int) or isinstance(anchor, bool) or not 0 <= anchor < len(clean): anchor = 0
    a = clean[anchor]
    at = a["p"]

    def own(it):
        d = {}
        if any(abs(x) > 1e-9 for x in it["r"]):
            d["rotate"] = it["r"]
            if abs(it["r"][0]) < 1e-9 and abs(it["r"][2]) < 1e-9: d["yaw"] = it["r"][1]
        if any(abs(x - 1.0) > 1e-9 for x in it["s"]): d["scale"] = it["s"]
        if it["dynamic"]: d["dynamic"] = it["dynamic"]
        return d
    parts = [dict({"type": it["type"], "p": [round(it["p"][k] - at[k], 6) for k in range(3)]}, **own(it)) for i, it in enumerate(clean) if i != anchor]
    if bounds is not None:
        lo, hi = _studio_vec((bounds or [None])[0], "bounds"), _studio_vec((bounds or [None, None])[1], "bounds")
        if any(lo[k] > hi[k] for k in range(3)): raise CaptureError("bad-items", "bounds: lo above hi")
    else:      # (only where the pieces stand: the client measures the models)
        lo = [min([0.0] + [q["p"][k] for q in parts]) - 0.5 for k in range(3)]
        hi = [max([0.0] + [q["p"][k] for q in parts]) + 0.5 for k in range(3)]
    lo, hi = [round(v, 3) for v in lo], [round(v, 3) for v in hi]
    key = hashlib.blake2b(json.dumps(["studio", nm.lower()]).encode(), digest_size=4).hexdigest()
    slug = re.sub(r"[^a-z0-9]+", "_", nm.lower()).strip("_")[:24] or "tile"
    pid = f"mine_{slug}_{key}"
    n = len(clean)
    note = f"{n} object{'s' if n != 1 else ''} lined up in the Studio, each at its exact place, turn and size. Not run in game. Wiring is not carried yet."
    return {"id": pid, "type": a["type"], "name": nm, "hint": (str(hint).strip() if hint else "") or f"A tile of {n} objects made in the Studio.",
            "internalName": "Made in the Studio", "category": "Props", "tab": tab,
            "section": SECTION, "mine": True, "studioTile": True, "dynamic": a["dynamic"], "size": [round(hi[k] - lo[k], 3) for k in range(3)], "bounds": [lo, hi],
            "pivot": "bottom", "grid": 0.5, "turn": 90, "solid": "unknown", "proven": "no",
            "anchor": own(a), "parts": parts, "picture": pid,
            "studio": studio if isinstance(studio, dict) else None,
            "linksNote": "Wiring between the objects is not carried yet.", "solidNote": "", "note": note}


def save_picture(pid, png_b64, folder=None):
    """kit/mine/<id>.png from a base64 PNG (a tile's picture); the path"""
    import base64
    folder = folder or MINE
    _file(pid)
    try: data = base64.b64decode(png_b64, validate=True)
    except (ValueError, TypeError): raise CaptureError("bad-png", "png is not base64")
    if len(data) > PNG_MAX: raise CaptureError("bad-png", "a picture may be 200 KB at most", 413)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"): raise CaptureError("bad-png", "not a PNG")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, pid + ".png")
    with _lock:
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp", suffix=".png")
        try:
            with os.fdopen(fd, "wb") as f: f.write(data)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp): os.remove(tmp)
    return path


def picture_path(name, folder=None):
    """a tile's stored picture for GET /api/thumb?type=<id>, or None: kit/mine/<id>.png (a `-n` ending, the client's version, is not part of the file)"""
    base = str(name).split("-", 1)[0]
    if not re.fullmatch(r"mine_[a-z0-9_]{1,40}", base): return None
    path = os.path.join(folder or MINE, base + ".png")
    return path if os.path.isfile(path) else None


# ------------------------------------------------------------------------------------------------ storage
def _file(pid):
    if not re.fullmatch(r"mine_[a-z0-9_]{1,40}", str(pid)): raise CaptureError("bad-id", "that is not one of your objects")
    return os.path.join(MINE, pid + ".json")


def save(piece, folder=None):
    """write kit/mine/<id>.json atomically (replacing the same box captured again); the path"""
    global MINE
    folder = folder or MINE
    pid = piece["id"]
    if not re.fullmatch(r"mine_[a-z0-9_]{1,40}", pid): raise CaptureError("bad-id", "that is not one of your objects")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, pid + ".json")
    with _lock:
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f: json.dump(piece, f, ensure_ascii=False, indent=1); f.write("\n")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp): os.remove(tmp)
    return path


def list_mine(folder=None):
    folder = folder or MINE
    out = []
    if os.path.isdir(folder):
        for f in sorted(os.listdir(folder)):
            if not f.endswith(".json") or f.startswith("."): continue
            try:
                with open(os.path.join(folder, f), encoding="utf-8") as fh: p = json.load(fh)
                if isinstance(p, dict) and p.get("mine") and p.get("id") == f[:-5]: out.append(p)
            except (OSError, ValueError):
                pass
    return out


def delete(pid, folder=None):
    path = os.path.join(folder or MINE, _file(pid).rsplit(os.sep, 1)[-1])
    if not os.path.isfile(path): raise CaptureError("no-piece", "you have no such object", 404)
    os.remove(path)
    if os.path.isfile(path[:-5] + ".png"): os.remove(path[:-5] + ".png")      # (a Studio tile's picture)


def decorate(kit, folder=None):
    """the kit with the user's own pieces added (section "My pieces", listed last; the section list gains it)"""
    from . import where
    mine = []
    for p in list_mine(folder):   # (where from: the area the piece was captured in)
        area = (p.get("captured") or {}).get("area")
        if not area:      # (made in the Studio: from no area)
            mine.append(dict(p, dungeon=None, area=None, areaId=None, region=None, common=False, areas=[]))
            continue
        name, dungeon, region = where.info(area)
        mine.append(dict(p, dungeon=dungeon, area=name, areaId=area, region=region, common=False,
                         areas=[{"id": area, "name": name, "dungeon": dungeon, "region": region, "count": 1}]))
    secs = list(kit.get("sections") or [])
    if SECTION not in secs: secs.append(SECTION)
    ids = {p["id"] for p in kit.get("pieces", [])}
    return dict(kit, sections=secs, pieces=list(kit.get("pieces", [])) + [p for p in mine if p["id"] not in ids], mineCount=len(mine))


# ------------------------------------------------------------------------------------------------ building
def expand(piece, at, yaw=0.0, prefix="cap"):
    """(the `add` changes for a captured piece placed with its anchor at `at` and turned `yaw` radians about the vertical (anchor first, and the pieces that link to another last;
    the caller adds "id" and "set"), the indexes of the changes whose turn is only approximate). Part positions are moved round the
    anchor exactly; the turn is added to each part's own vertical turn, which is exact for parts that turn only about the vertical."""
    at = _vec(at, "at")
    c, s = math.cos(yaw), math.sin(yaw)
    out = []
    order = [piece["anchor"].get("hash")] + [q.get("hash") for q in piece.get("parts", [])]
    ids = {h: f"{prefix}{i}" for i, h in enumerate(order)}

    approx = []

    def change(src, p):
        d = {"op": "add", "id": f"{prefix}{len(out)}", "type": src["type"], "translate": [at[0] + p[0], at[1] + p[1], at[2] + p[2]], "replace_dynamic": True,
             "dynamic": dict(src.get("dynamic") or {}), "file": src.get("file", "Static")}
        r = list(src.get("rotate") or [0.0, 0.0, 0.0])
        if yaw:
            r[1] += yaw
            if abs(r[0]) > 1e-6 or abs(r[2]) > 1e-6: approx.append(len(out))
        if any(abs(x) > 1e-9 for x in r): d["rotate"] = r
        if src.get("scale"): d["scale"] = list(src["scale"])
        if "solid" in src: d["solid"] = bool(src["solid"])
        if src.get("links"): d["links"] = [{"to": "@" + ids[l["to"]], "name": l.get("name", "Reference")} for l in src["links"] if l["to"] in ids]
        return d
    out.append(change(dict(piece["anchor"], type=piece["type"]), [0.0, 0.0, 0.0]))
    for q in piece.get("parts", []):
        x, y, z = q["p"]
        out.append(change(q, [x * c + z * s, y, -x * s + z * c]))
    # a change that links to another must come after it (the build needs the target to exist): the linking ones go last, in their order
    linking = [i for i, d in enumerate(out) if d.get("links")]
    if linking:
        order = [i for i in range(len(out)) if i not in linking] + linking
        out = [out[i] for i in order]
        approx = [order.index(i) for i in approx]
    return out, approx


def routes(ApiError, game, get_types=None, folder=None):
    def err(e):
        return ApiError(e.status, e.code, str(e))

    def post_capture(q, body):
        if not isinstance(body, dict): raise ApiError(400, "bad-body", 'the body must be {"area", "min", "max"}')
        try:
            piece = capture(game, body.get("area"), body.get("min"), body.get("max"), body.get("set"), body.get("name"),
                            get_types() if get_types else None, body.get("exclude"), body.get("hint"), body.get("category"), body.get("theme"))
            saved = body.get("save", True) is not False
            path = save(piece, folder) if saved else None
        except CaptureError as e:
            raise err(e)
        return 200, {"piece": piece, "saved": saved, "path": path,
                     "summary": {"count": piece["captured"]["count"], "skipped": piece["captured"]["skipped"], "linksNote": piece["linksNote"]}}

    def get_mine(q, body):
        return 200, {"pieces": list_mine(folder)}

    def post_delete(q, body):
        try:
            delete(str((body or {}).get("id", "")), folder)
        except CaptureError as e:
            raise err(e)
        return 200, {"deleted": body["id"]}

    def post_expand(q, body):
        body = body or {}
        piece = next((p for p in list_mine(folder) if p["id"] == body.get("id")), None)
        if piece is None: raise ApiError(404, "no-piece", "you have no such object")
        try:
            yaw = float(body.get("yaw", 0.0) or 0.0)
            changes, approx = expand(piece, body.get("at"), yaw)
            return 200, {"id": piece["id"], "changes": changes, "approxTurn": approx, "linksNote": piece["linksNote"]}
        except (CaptureError, TypeError, ValueError) as e:
            raise ApiError(400, getattr(e, "code", "bad-body"), str(e))

    def post_studio(q, body):
        if not isinstance(body, dict): raise ApiError(400, "bad-body", 'the body must be {"name", "tab", "items"}')
        try:
            piece = studio_piece(body.get("name"), body.get("tab"), body.get("items"), body.get("anchor", 0), body.get("bounds"), body.get("studio"),
                                 get_types() if get_types else None, body.get("hint"))
            if body.get("png"):
                save_picture(piece["id"], body["png"], folder)
                piece["picture"] = f"{piece['id']}-{int(time.time())}"      # (a new name each save: the Pieces panel keeps pictures by name)
            else: piece.pop("picture", None)
            path = save(piece, folder)
        except CaptureError as e:
            raise err(e)
        return 200, {"piece": piece, "path": path}

    return {("POST", "/api/capture"): post_capture, ("GET", "/api/mine"): get_mine, ("POST", "/api/mine/delete"): post_delete,
            ("POST", "/api/mine/expand"): post_expand, ("POST", "/api/mine/studio"): post_studio}

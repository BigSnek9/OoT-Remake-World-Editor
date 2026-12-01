"""The Load meter's server routes (the editor's top bar, web/js/edit/loadmeter.js; the count and its rule: oot/actorcount.py), mounted by server.py
(every oot/routes_*.py's ROUTES).

    POST /api/load        {"area", "set", "doc"?, "name"?}  ->  the meter's numbers for that map as the build makes it with the level `doc` (oot/actorcount.py
        `load`): {"set", "near", "total", "spot", "logic", "ceiling", "froze", "thinkMost", "logicMost", "kinds", "byKind", "rooms", "roomBoxes",
        "typeNames", "types", "rows", "people", "vanilla", "moved", "added", "warning"}. Asked ONCE when a map opens or a level loads; the editor keeps
        it up to date itself.
        The game's own part is kept per game folder; the level's build (`Builder.apply`) is shared with POST /api/validate (actorcount.applied).
    POST /api/load/types  {"types": [type, ...]}  ->  {type: [full, LoadRadius | -1, 3D, CalcRadius | -1, 3D, kind index, solid flags]} (actorcount.type_info
        with its flags) for an object placed after the map opened.
    POST /api/load/moved  {"area", "set", "hash", "at": [x, y, z]}  ->  {"own": type | null, "copy": type | null}: a game object moved after the map opened,
        as the build will place it (actorcount.moved_verdict).
    GET  /api/load/room?id=<kit room id>  ->  {"id", "label", "area", "type", "origin", "box", "anchor": {"p", "rotate"}}: a Full Room placed after the map
        opened, to tell what stands in it (kit/rooms_full.json).
Errors: 400 {"error": "bad-request" | "bad-doc" | "bad-change", "message"}.
"""
import threading

_lock = threading.Lock()
_ctx = {}


def _context():
    with _lock:
        if not _ctx:
            from .files import Game
            from . import level
            _ctx["game"] = Game()
            _ctx["cat"] = level.catalog(_ctx["game"])      # (the one kept per game folder: the server's own, not a second reading)
        return _ctx["game"], _ctx["cat"]


def _bad(code, message):
    return 400, {"error": code, "message": message}


def _set_of(game, area, set_name):
    from . import level
    return any(a["name"] == area and any(s["name"] == set_name for s in a["sets"]) for a in level.areas(game))


def load_route(query, body):
    from . import actorcount, build, project
    b = body if isinstance(body, dict) else {}
    area, set_name = b.get("area") or query.get("area"), b.get("set") or query.get("set")
    if not isinstance(area, str) or not isinstance(set_name, str) or not area or not set_name: return _bad("bad-request", "the body needs area and set")
    game, cat = _context()
    if not _set_of(game, area, set_name): return _bad("bad-request", f"there is no map {area}/{set_name}")
    doc = b.get("doc")
    if doc is not None:
        try: doc = project.Store.check_doc(doc)
        except project.StoreError as e: return _bad("bad-doc", e.message)
    name = b.get("name") if isinstance(b.get("name"), str) and b.get("name") else str((doc or {}).get("name", ""))      # (as the checks name it: project.problems)
    try:
        return 200, actorcount.load(game, cat, area, set_name, doc, name, str((doc or {}).get("modId") or ""))
    except build.ChangeError as e:
        return _bad("bad-change", str(e))


def types_route(query, body):
    from . import actorcount
    ts = (body or {}).get("types") if isinstance(body, dict) else None
    if not isinstance(ts, list) or not all(isinstance(t, str) and t for t in ts) or len(ts) > 2000: return _bad("bad-request", "the body needs types: [type, ...]")
    game, cat = _context()
    return 200, {t: actorcount.type_info(game, cat, t, flags=True) for t in dict.fromkeys(ts)}


def moved_route(query, body):
    from . import actorcount
    b = body if isinstance(body, dict) else {}
    area, set_name, h, at = b.get("area"), b.get("set"), b.get("hash"), b.get("at")
    if not isinstance(area, str) or not isinstance(set_name, str) or not isinstance(h, str) or not isinstance(at, list) or len(at) != 3:
        return _bad("bad-request", "the body needs area, set, hash and at: [x, y, z]")
    try: hv, at = int(h, 16), [float(v) for v in at]
    except (TypeError, ValueError): return _bad("bad-request", "hash is 0x and hex digits, at three numbers")
    game, cat = _context()
    if not _set_of(game, area, set_name): return _bad("bad-request", f"there is no map {area}/{set_name}")
    own, copy = actorcount.moved_verdict(game, area, set_name, hv, at)
    return 200, {"own": own, "copy": copy, "types": {t: actorcount.type_info(game, cat, t) for t in (own, copy) if t}}


def room_route(query, body):
    from . import roomlight
    rid = str(query.get("id") or "")
    r = next((r for rs in roomlight.rooms().values() for r in rs if r.get("id") == rid), None)
    if r is None: return 404, {"error": "no-room", "message": f"there is no full room {rid!r}"}
    return 200, {"id": r["id"], "label": r["name"], "area": r.get("areaName"), "type": r["type"], "origin": r["origin"], "box": r["box"],
                 "anchor": {"p": r["anchor"]["p"], "rotate": r["anchor"].get("rotate") or [0.0, 0.0, 0.0]}}


ROUTES = {("POST", "/api/load"): load_route, ("POST", "/api/load/types"): types_route, ("POST", "/api/load/moved"): moved_route,
          ("GET", "/api/load/room"): room_route}

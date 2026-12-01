"""The Light Zone's server routes, mounted by server.py (every oot/routes_*.py's ROUTES).

    GET  /api/looks              ->  oot.lightzone.looks: every look a Light Zone can take, grouped as the game uses them
        {"groups": [{"id", "name", "looks": [{"id": "kind/name", "name", "kind", "sun"}]}], "tweak": {field: {"min", "max"}},
         "defaults": {look id: {field: value}}, "default": look id, "full": share}
        Read once per game folder from Pack/EnvPalette.pack.zs and kept. Read only.
    GET  /api/looks/mine         ->  {"presets": [{"id", "name", "look", "tweak", "full"?}]}: the user's own saved looks (savable presets,
                                     a design decision of 2026-11-24), kept for the whole editor in kit/looks_mine.json (every mod can use them; a zone keeps its own copy of the
                                     values, so a mod shared with someone needs nothing from this file)
    POST /api/looks/mine         {"name", "look", "tweak"?, "full"?} -> the list: saved (a preset of the same name is replaced). Checked as the build checks
                                     a zone (oot/lightzone.py parse: a look of the game, settings it has, inside the game's own range)
    POST /api/looks/mine/delete  {"id"} -> the list
"""
import json
import os
import re
import tempfile
import threading

from .build import ChangeError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MINE = os.path.join(ROOT, "kit", "looks_mine.json")
NAME_MAX = 60
LIMIT = 500      # (presets at most: a list the card shows whole)
_lock = threading.Lock()
_ctx = {}


def _game():
    with _lock:
        if "game" not in _ctx:
            from .files import Game
            _ctx["game"] = Game()
        return _ctx["game"]


def looks(q, body):
    from . import lightzone
    return 200, lightzone.looks(_game())


def _read():
    try:
        with open(MINE, encoding="utf-8") as f: d = json.load(f)
        return [p for p in d.get("presets", []) if isinstance(p, dict) and p.get("id") and p.get("look")]
    except (OSError, ValueError, AttributeError):
        return []


def _write(presets):
    os.makedirs(os.path.dirname(MINE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(MINE), prefix=".tmp", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f: json.dump({"presets": presets}, f, indent=1, ensure_ascii=False)
    os.replace(tmp, MINE)


def mine_get(q, body):
    with _lock: return 200, {"presets": _read()}


def mine_post(q, body):
    from . import lightzone, env
    if not isinstance(body, dict): return 400, {"error": "bad-body", "message": "expected {name, look, tweak}"}
    name = " ".join(str(body.get("name") or "").split())[:NAME_MAX]
    if not name: return 400, {"error": "bad-name", "message": "A preset needs a name."}
    g = _game()
    mark = {"look": body.get("look"), "tweak": body.get("tweak") or {}}
    if body.get("full") is not None: mark["full"] = body.get("full")
    try: k, n, full, tweak = lightzone.parse(mark, env._pack_files(g), lightzone.looks(g))
    except ChangeError as e: return 400, {"error": "bad-look", "message": str(e)}
    p = {"id": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "look", "name": name, "look": f"{k}/{n}", "tweak": tweak}
    if body.get("full") is not None: p["full"] = full
    with _lock:
        ps = [x for x in _read() if x["name"].lower() != name.lower()]
        ids = {x["id"] for x in ps}
        base, i = p["id"], 2
        while p["id"] in ids: p["id"], i = f"{base}-{i}", i + 1
        if len(ps) >= LIMIT: return 400, {"error": "too-many", "message": f"At most {LIMIT} presets."}
        ps.append(p)
        ps.sort(key=lambda x: x["name"].lower())
        _write(ps)
        return 200, {"presets": ps, "saved": p["id"]}


def mine_delete(q, body):
    pid = str((body or {}).get("id") or "")
    with _lock:
        ps = _read()
        left = [x for x in ps if x["id"] != pid]
        if len(left) == len(ps): return 404, {"error": "not-found", "message": "No such preset."}
        _write(left)
        return 200, {"presets": left}


ROUTES = {("GET", "/api/looks"): looks, ("GET", "/api/looks/mine"): mine_get, ("POST", "/api/looks/mine"): mine_post,
          ("POST", "/api/looks/mine/delete"): mine_delete}

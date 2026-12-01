"""A small, trusted piece list (MAKER.md 14). Every kit piece has a `tier`: "core" (the drawer's default: only pieces known to
work) or "extra" (everything else: still there, still searchable). Kept pieces count as core: the hand picks become the
official list over time.

The main list is hand-picked (MAKER.md 16, 2026-11-12). Core is:
  - `kept`: its type was kept by hand (kept_pieces.json, below)                                tierWhy "kept"
  - the user's own captured pieces (oot.capture)                                               tierWhy "mine"
  - every enemy the kit has                                                                    tierWhy "enemy"
  - the four chests: Small, Large, Special and Boss Key (CORE_CHESTS)                          tierWhy "chest"
  - every trap (the Traps section)                                                             tierWhy "trap"
  - every prop (the Props section)                                                             tierWhy "prop"
  - anything proven in game (`proven: "game"`: the proven presets, the moving slab, the walked rooms...) tierWhy "proven"
  - the reviewed list kit/core.json (solid and drawn, from the earlier hand review)            tierWhy "reviewed"
Everything else is "extra" (tierWhy null). The player calls that tab "Untested" (`tierLabels`).

The kept list is `map_editor/kept_pieces.json` ({"kept": [actor types]}, git-tracked, written atomically):
  GET  /api/kit/keep                  -> {"kept": [types], "count": n}
  POST /api/kit/keep {type, keep}     -> the same, after keeping (true) or un-keeping (false) a type; 404 `no-piece` when no kit
                                         piece has that type, 400 `bad-type` / `bad-body`
A kept type makes every kit piece of that type core (two chests share one type).
`GET /api/kit` adds `tier`, `tierWhy` and `kept` to every piece (see `decorate`)."""
import json
import os
import tempfile
import threading

from . import appear, sections

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEPT = os.path.join(HERE, "kept_pieces.json")
CORE = os.path.join(HERE, "kit", "core.json")
_lock = threading.Lock()


def read_kept(path=KEPT):
    """the kept actor types (a sorted list); a missing or unreadable file is an empty list"""
    try:
        with open(path, encoding="utf-8") as f: data = json.load(f)
        kept = data.get("kept", []) if isinstance(data, dict) else []
        return sorted({t for t in kept if isinstance(t, str)})
    except (OSError, ValueError):
        return []


def write_kept(types, path=KEPT):
    """write the kept list atomically (temp file in the same folder, then rename)"""
    body = json.dumps({"kept": sorted(set(types))}, indent=1) + "\n"
    folder = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".kept", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f: f.write(body)
        os.replace(tmp, path)
    except BaseException:
        try: os.remove(tmp)
        except OSError: pass
        raise


def reviewed(path=CORE):
    """the reviewed core ids: {piece id: why}"""
    try:
        with open(path, encoding="utf-8") as f: data = json.load(f)
        return {k: str(v) for k, v in (data.get("core") or {}).items()}
    except (OSError, ValueError, AttributeError):
        return {}


CORE_CHESTS = ("chest_small", "chest_big", "chest_special", "chest_boss")
TIER_LABELS = {"core": "", "extra": "Untested"}   # (what the player sees: the tab behind the main list is "Untested")


def proven_switches(kit):
    """the switch types a preset has been seen working with in game (a chest drops in or materializes, a gate opens): they count as
    proven in game, so they are core. An eye switch (its chest failed, its gate is untested) and the candle (its chest never seen
    appearing) are not."""
    out = set()
    for block in list((((kit.get("appears") or {}).get("styles")) or {}).values()) + [kit.get("opens") or {}]:
        out |= {t for t, v in (block.get("proven") or {}).items() if v == "game"}
    return out


def tier_of(piece, kept, switches, reviewed_ids):
    """(tier, why) for one piece; `switches`: proven_switches"""
    if piece.get("type") in kept: return "core", "kept"
    if piece.get("mine"): return "core", "mine"   # (the user's own captured pieces)
    if piece.get("id") in CORE_CHESTS: return "core", "chest"
    # MAKER 23: a piece is on show only once it is proven in the game; the rest is "Untested". A prop that is a solid scenery piece the game
    # places as it is (rocks, fences, crates, pots: `solid` yes or recipe, seen in the files) counts as robust; enemies and traps need the game's word.
    if piece.get("proven") == "game" or str(piece.get("type")) in switches:
        return "core", {"Enemies": "enemy", "Traps": "trap", "Props": "prop"}.get(piece.get("section"), "proven")
    if piece.get("section") == "Props" and piece.get("proven") == "files" and piece.get("solid") in ("yes", "recipe"): return "core", "prop"
    if piece.get("id") in reviewed_ids: return "core", "reviewed"
    return "extra", None


def decorate(kit, kept=None, reviewed_ids=None):
    """the kit with `tier`, `tierWhy` and `kept` on every piece (a copy), and `tiers: {core, extra}` counts"""
    kept = set(read_kept() if kept is None else kept)
    rev = reviewed() if reviewed_ids is None else reviewed_ids
    switches = proven_switches(kit)
    pieces, n = [], {"core": 0, "extra": 0}
    for p in kit.get("pieces", []):
        tier, why = tier_of(p, kept, switches, rev)
        n[tier] += 1
        why_hidden = sections.maker_hidden(p)
        pieces.append(dict(p, tier=tier, tierWhy=why, kept=p.get("type") in kept, makerHidden=bool(why_hidden), makerHiddenWhy=why_hidden))
    return dict(kit, pieces=pieces, tiers=n, tierLabels=TIER_LABELS)


def routes(ApiError, kit_load, path=KEPT):
    """GET and POST /api/kit/keep"""
    def listing():
        kept = read_kept(path)
        return {"kept": kept, "count": len(kept)}

    def get(q, body):
        return 200, listing()

    def post(q, body):
        if not isinstance(body, dict) or not isinstance(body.get("type"), str) or not isinstance(body.get("keep"), bool):
            raise ApiError(400, "bad-body", 'the body must be {"type": "<actor type>", "keep": true | false}')
        t = body["type"]
        if not t.strip() or len(t) > 96: raise ApiError(400, "bad-type", "type must be a game type name")
        try:
            known = {p.get("type") for p in kit_load().get("pieces", [])}
        except (OSError, ValueError) as e:
            raise ApiError(500, "no-kit", f"kit/kit.json can't be read: {e}")
        if t not in known: raise ApiError(404, "no-piece", f"no kit object has the type {t}")
        with _lock:
            kept = set(read_kept(path))
            (kept.add if body["keep"] else kept.discard)(t)
            write_kept(kept, path)
        return 200, listing()

    return {("GET", "/api/kit/keep"): get, ("POST", "/api/kit/keep"): post}

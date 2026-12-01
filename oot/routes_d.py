"""Server routes, mounted by server.py (every oot/routes_*.py's ROUTES): references, and (D3) characters.

    GET /api/refs?event=<row | flowchart | flowchart<entry>>   oot.refs.event
    GET /api/refs?item=<actor>                                 oot.refs.item
    GET /api/refs?flag=<name>                                  oot.refs.flag
    GET /api/animations?actor=<type>                           oot.npc.animations
    GET /api/conversation?actor=<type>[&entry=<name>]          oot.npc.conversation
    GET /api/cast                                              oot.npc.cast

Each handler is fn(query: dict of str, body) -> (status, json-able). Errors are {"error": code, "message": text}.
The first call builds the game-wide scan (a few seconds); later calls are immediate.
"""


def _err(status, code, message):
    return status, {"error": code, "message": message}


def refs(q, body):
    from . import refs as r
    given = [k for k in ("event", "item", "flag") if q.get(k)]
    if len(given) != 1: return _err(400, "bad-query", "give exactly one of event=, item=, flag=")
    k = given[0]
    v = q[k].strip()
    if not v or len(v) > 256: return _err(400, "bad-query", "%s: a name, at most 256 characters" % k)
    return 200, getattr(r, k)(v)


def animations(q, body):
    from . import npc
    a = (q.get("actor") or "").strip()
    if not a: return _err(400, "bad-query", "actor= is required")
    out = npc.animations(a)
    if out is None: return _err(404, "not-found", "no actor type %s" % a)
    return 200, out


def conversation(q, body):
    from . import npc
    a = (q.get("actor") or "").strip()
    if not a: return _err(400, "bad-query", "actor= is required")
    out = npc.conversation(a, (q.get("entry") or "").strip() or None)
    if out is None: return _err(404, "not-found", "no talk found for %s" % a)
    return 200, out


def cast(q, body):
    from . import npc
    return 200, npc.cast()


ROUTES = {("GET", "/api/refs"): refs}
import os as _os
if _os.path.exists(_os.path.join(_os.path.dirname(__file__), "npc.py")):   # (the character routes come with D3)
    ROUTES.update({("GET", "/api/animations"): animations, ("GET", "/api/conversation"): conversation,
                   ("GET", "/api/cast"): cast})

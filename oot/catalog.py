r"""The Add catalogue (EDITOR_UI_DESIGN.md section 4, tasks/README.md 2.2): what can be placed, from the index in
oot/schema.py.

    GET /api/catalog?area=&set=&scope=here|game&q=
    -> [{type, name, nameFrom, role, family, variants, game, here, model, neverPlaced, typical: {set, hash, dynamic, share}}]

- `here`: placements in the open layout; `game`: in all layouts. scope=here lists the types placed in the layout,
  scope=game every type a layout places plus the actor database's types that none does (`neverPlaced`).
- `typical`: the most common Dynamic block among the type's placements and one placement that has it: what an `add`
  should copy (`from` that hash when it is in the open layout; otherwise build.py copies the type's first placement and
  the client sends `dynamic`). `share`: the fraction of placements with exactly that block.
- `name`: from the game's text where the type has one ("game"), the hand-kept family table `oot.level.FAMILY_NAMES` ("table": Chest, Pot, Sign, Door...), a similar ID's text ("guess"), else the ID tidied ("id").
  The real `type` is always there.
- `model`: "ok" the type has a model file (drawn when it decodes), "box" only its size is known (drawn as a box),
  "none" a logic object with no model.
- `variants`: the other types of its family (the same ID without the variant ending), at most 40.
"""
import collections

from . import level, schema

MAX_VARIANTS = 40


def catalog(ix, sid=None, scope="here", q=""):
    q = (q or "").lower()
    fams = collections.defaultdict(list)
    all_types = set(ix["types"]) | set(ix["rsdb"])
    for t in all_types: fams[schema.family(t)].append(t)
    if scope == "here":
        pick = [t for t, e in ix["types"].items() if sid in e["sets"]]
    else:
        pick = sorted(all_types)
    out = []
    for t in pick:
        e = ix["types"].get(t)
        name, src = schema.name_of(t, ix["names"])
        if q and q not in t.lower() and q not in name.lower(): continue
        fam = schema.family(t)
        out.append({"type": t, "name": name, "nameFrom": src,
                    "role": e["role"] if e else level.role({"Gyaml": t}, _Bounds(ix)),
                    "family": fam, "variants": sorted(x for x in fams[fam] if x != t)[:MAX_VARIANTS],
                    "game": e["n"] if e else 0, "here": e["sets"].get(sid, 0) if e and sid else 0,
                    "model": ix["models"].get(t, "none"), "neverPlaced": e is None,
                    "typical": e["typical"] if e else None})
    out.sort(key=lambda r: (-r["here"], -r["game"], r["type"]))
    return out


class _Bounds:
    """level.role needs the catalogue's bounds only to tell logic objects (no model, no size) from the rest"""

    def __init__(self, ix):
        self.bounds = {t for t, m in ix["models"].items() if m != "none"}


def routes(ApiError, know):
    def r_catalog(q, body):
        ix = know.wait()
        if ix is None:
            err = ApiError(503, "indexing", "the game index is still being built: try again shortly")
            err.extra = {"retryAfter": 3}
            raise err
        scope = q.get("scope", "here")
        if scope not in ("here", "game"): raise ApiError(400, "bad-scope", "scope is here or game")
        sid = None
        if q.get("set"):
            sid = q["set"] if "/" in q["set"] else f"{q.get('area', '')}/{q['set']}"
        elif scope == "here":
            raise ApiError(400, "missing", "scope=here needs area= and set=")
        return 200, catalog(ix, sid, scope, q.get("q", ""))

    return {("GET", "/api/catalog"): r_catalog}

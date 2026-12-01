"""Both ages: one added piece in the Child map and the Adult map of an area (a design decision, 2026-11-15: "both" is the
default, and it is a main toggle at the top). The game keeps one layout per age for the overworld (<Area>_Child, <Area>_Adult:
Static and Dynamic each) and loads the one for Link's age, so a piece for both ages has to be written into both files.

The rule, the same as the editor's (web/js/edit/changes.js `_in`):
  - an `add` with "ages": "both", in a Child or Adult set of an area that has the other one, is built in both;
  - any other change is built in both when every piece it names is such a piece (its "@<id>" references), and it names no
    game piece ("0x..." hashes: those live in one map only). So a wire between two Both pieces is in both maps; a wire from
    a Both piece to a game chest of the Child map stays in the Child map.
  - an add copied from a game piece (`from` "0x...") stays in its own map: the other map does not have that piece.
The copy for the other map gets the id "<id>~<Child|Adult>", and the "@<id>" references inside it point at the copies.

  expand(changes, sibling) -> changes with the copies after the originals. sibling(set) -> the other age's "Area/Set", or None
  sibling_of(areas) -> that function, from level.areas(game) rows [{name, sets: [{name, kind}]}]
"""
import copy
import re

GAME_HASH = re.compile(r"^0x[0-9a-fA-F]+$")


def _strings(v):
    if isinstance(v, str): yield v
    elif isinstance(v, dict):
        for x in v.values(): yield from _strings(x)
    elif isinstance(v, list):
        for x in v: yield from _strings(x)


def _rename(v, ids, kind):
    if isinstance(v, str):
        if not v.startswith("@"): return v
        m = re.match(r"^@([^:#]+)(.*)$", v)      # ("@c12", or "@c12:part")
        return f"@{m.group(1)}~{kind}{m.group(2)}" if m and m.group(1) in ids else v
    if isinstance(v, dict): return {k: _rename(x, ids, kind) for k, x in v.items()}
    if isinstance(v, list): return [_rename(x, ids, kind) for x in v]
    return v


def is_both_add(c, sibling, adds=None, seen=0):
    if not isinstance(c, dict) or c.get("op") != "add" or c.get("ages") != "both" or not sibling(c.get("set")) or seen > 20: return False
    fr = c.get("from")
    if not isinstance(fr, str): return True
    if not fr.startswith("@"): return False      # (a copy of a game piece stays in its map)
    return adds is not None and is_both_add(adds.get(fr[1:]), sibling, adds, seen + 1)      # (a copy of a Both piece: both)


def both_only(c, both_ids):
    """a change that names only Both pieces (and at least one), no game piece"""
    refs = [s for s in _strings({k: v for k, v in c.items() if k not in ("id", "set", "op")}) if s.startswith("@") or GAME_HASH.match(s)]
    return bool(refs) and all(s.startswith("@") and s[1:].split(":")[0].split("#")[0] in both_ids for s in refs)


def expand(changes, sibling):
    adds = {str(c.get("id")): c for c in changes if isinstance(c, dict) and c.get("op") == "add"}
    both = {i for i, c in adds.items() if is_both_add(c, sibling, adds)}
    if not both: return changes
    out = list(changes)
    for c in changes:
        cid = str(c.get("id"))
        if cid in both: pass
        elif c.get("op") == "add" and "ages" in c: continue      # (a piece set to one age)
        elif not both_only(c, both): continue      # (a Camera piece filming a Both piece, a part of one, a wire between two: both maps)
        other = sibling(c.get("set"))
        if not other: continue
        kind = getattr(sibling, "kind", {}).get(other) or ("Adult" if other.endswith("_Adult") else "Child")
        x = _rename(copy.deepcopy(c), both, kind)
        x["id"] = f"{cid}~{kind}"
        x["set"] = other
        x.pop("ages", None)
        if isinstance(x.get("links"), list):      # (a link to a game piece stays in its own map: that piece is not in the other one)
            x["links"] = [l for l in x["links"] if not (isinstance(l, dict) and isinstance(l.get("to"), str) and GAME_HASH.match(l["to"]))]
            if not x["links"]: x.pop("links")
        out.append(x)
    return out


def sibling_of(areas):
    pair, kinds = {}, {}
    for a in areas or []:
        ages = {x["kind"]: x["name"] for x in a.get("sets", []) if x.get("kind") in ("Child", "Adult")}
        if "Child" in ages and "Adult" in ages:
            c, d = f"{a['name']}/{ages['Child']}", f"{a['name']}/{ages['Adult']}"
            pair[c], pair[d] = d, c
            kinds[c], kinds[d] = "Child", "Adult"
            pair[ages["Child"]], pair[ages["Adult"]] = d, c      # (a set named without its area)

    def sibling(s):
        return pair.get(s) if isinstance(s, str) else None
    sibling.kind = kinds
    return sibling

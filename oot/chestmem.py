"""Memory for an opened chest ("Stays done" on a chest; MAKER 36, Carbon's recycled IDs; files only, a game test proves it later).

The game remembers an opened chest by the chest's own placement `Hash` (a `Bool64bitKey` row, reset type 24 "kept"). A chest the editor adds has a NEW hash with no row, so it refills when Link
leaves the area; adding a row for it does nothing (tasks/specs/saving.md, test 34 v2: chest 3). A new chest that TAKES OVER the hash of a game chest of the same room does keep its opened state (chest 2:
stays open after leaving and after a reboot). So `add` of a chest with `"remember": "done"` gets the hash of a SPARE chest: a game chest of its set that the document removes (an `empty` op, or a
`delete` of that chest that the game's own logic does not name) and that has a row. There are only as many spares as the room had chests; the chests beyond them refill (info `chest-refills`,
said in plain words), and a document can say so up front: POST /api/memory {doc} -> per set {spare, wanting, willRefill}.

One more honest limit: the recycled hash starts with that game chest's own saved state, so if the player already opened that chest in the real game, the new chest starts open.
`assign(b, changes)` runs at the start of Builder.apply: it sets `hash` on those adds (and moves an add behind the delete that frees its hash, so the build never has two objects with one hash)."""
import copy

from . import byml
from .build import ChangeError, Layout, W, hexh, parse_hash

_ROWS = {}


def rows(game):
    """the set of 64-bit placement hashes the game's flag table keeps a row for (`Bool64bitKey`)"""
    if id(game) not in _ROWS:
        from . import savedflags
        root = savedflags._meta().load(game)
        _ROWS[id(game)] = {int(r["Hash"]) for r in root["Data"]["Bool64bitKey"]}
    return _ROWS[id(game)]


def is_chest(a): return str(a.get("Gyaml", "")).startswith("Obj_TBox_") and "Pedestal" not in str(a.get("Gyaml", ""))


def named_by_logic(lay, h):
    """is the placement `h` named by an AI group of the level (a delete would be refused: the logic module needs it)?"""
    for gw in ("Static", "Dynamic"):
        for ag in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            for r in ag.get("References", []) or []:
                if "Reference" in r and int(r["Reference"]) == h: return True
    return False


def candidates(b, sid):
    """the game chests of set `sid` that a document could remove to free a memory slot: [{hash, type, at, room}] (a flag row, not named by the level's logic). The editor can offer "remove this one to keep your chest open"; removing it takes
    the real chest out of the level"""
    area, name = sid.split("/", 1)
    lay = Layout(b.game, area, name)
    known = rows(b.game)
    out = []
    for _, a in lay.actors():
        h = int(a["Hash"])
        if is_chest(a) and h in known and not named_by_logic(lay, h):
            out.append({"hash": hexh(h), "type": str(a["Gyaml"]), "at": [round(float(v), 2) for v in a["Translate"]], "room": (a.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")})
    return out


def wants(c):
    """an `add` of a chest that asks to stay opened"""
    return c.get("op") == "add" and c.get("remember") == "done" and str(c.get("type", "")).startswith("Obj_TBox_") and "Pedestal" not in str(c.get("type", ""))


def plan(b, changes):
    """-> (changes, report): `changes` with `hash` set on the chest adds that got a spare (a copy; the document is not touched), `report` {set id: {"spare": [hash], "wanting": [change id],
    "given": {change id: hash}, "refill": [change id]}}"""
    peek, spare, owner = {}, {}, {}      # set id -> Layout; set id -> [spare hash]; hash -> index of the change that frees it
    out = [dict(c) for c in changes]

    def layout(sid):
        if sid not in peek:
            area, name = sid.split("/", 1)
            peek[sid] = Layout(b.game, area, name)
        return peek[sid]
    known = rows(b.game)
    for i, c in enumerate(out):
        op = c.get("op")
        if op not in ("empty", "delete"): continue
        try:
            area, name = b.set_id(c.get("set"))
        except ChangeError:
            continue
        sid = f"{area}/{name}"
        lay = layout(sid)
        if op == "empty":
            keep = c.get("keep", ["StartPos"])
            for _, a in lay.actors():
                h = int(a["Hash"])
                if is_chest(a) and str(a["Gyaml"]) not in keep and h in known and h not in owner:
                    spare.setdefault(sid, []).append(h)
                    owner[h] = c
        else:
            try:
                h = parse_hash(c.get("hash"), {})
            except Exception:
                continue
            w, a = lay.find(h)
            if a is not None and is_chest(a) and h in known and h not in owner and not named_by_logic(lay, h):
                spare.setdefault(sid, []).append(h)
                owner[h] = c
    report, moves = {}, []
    for i, c in enumerate(out):
        if not wants(c): continue
        try:
            area, name = b.set_id(c.get("set"))
        except ChangeError:
            continue
        sid = f"{area}/{name}"
        r = report.setdefault(sid, {"spare": list(spare.get(sid, [])), "wanting": [], "given": {}, "refill": []})
        r["wanting"].append(str(c.get("id")))
        pinned = None
        if "hash" in c:
            try:
                pinned = parse_hash(c["hash"], {})
            except Exception:
                pinned = None
        taken = set(r["given"].values())
        if pinned is not None and pinned in spare.get(sid, []) and pinned not in taken:
            h = pinned                      # (the author recycled the hash by hand: that is the spare)
        elif c.get("keepHash") is True:
            r["refill"].append(str(c.get("id")))      # (`keepHash`: the hash was pinned on purpose and is not a spare: left alone)
            continue
        else:
            # the editor pins a random hash on every add (the scene's identity), and a document refers to a piece as "@id", so that hash is only a placeholder and may be replaced (2026-11-14)
            free = [x for x in spare.get(sid, []) if x not in taken]
            if not free:
                r["refill"].append(str(c.get("id")))
                continue
            h = free[0]
        r["given"][str(c.get("id"))] = h
        c["hash"] = hexh(h)
        if _at(out, owner[h]) > i: moves.append((c, owner[h]))      # (the add came before the delete that frees its hash: it moves right behind it)
    for add, own in moves:
        out.pop(_at(out, add))
        out.insert(_at(out, own) + 1, add)
    return out, report


def _at(lst, x):
    """the index of the very object `x` in `lst` (identity, not equality)"""
    return next(i for i, y in enumerate(lst) if y is x)


def routes(ApiError, game, builder):
    def post(q, body):
        d = body.get("doc") if isinstance(body, dict) else None
        if not isinstance(d, dict): raise ApiError(400, "bad-body", "send {\"doc\": the mod document}")
        b = builder()
        try:
            from .build import check_doc
            _, rep = plan(b, check_doc(d))
        except ChangeError as e:
            raise ApiError(400, "bad-change", str(e))
        sets = {}
        for sid, r in rep.items():
            n, m = len(r["spare"]), len(r["wanting"])
            sets[sid] = {"spare": n, "wanting": m, "willRefill": len(r["refill"]), "given": {k: hexh(v) for k, v in r["given"].items()}, "message": words(n, m, len(r["refill"])),
                         "candidates": [x for x in candidates(b, sid) if int(x["hash"], 16) not in r["spare"]]}
        return 200, {"sets": sets, "limits": limits_words()}
    return {("POST", "/api/memory"): post}


def words(spare, wanting, refill):
    """the plain sentence for the editor"""
    if not wanting: return ""
    if not refill: return "Every chest that should stay open can: the room's old chests are reused for them."
    if spare == 0: return "These chests will refill every time: the room has no old chest to reuse (remove the room's own chests first, or start from an empty room)."
    return f"{wanting - refill} of {wanting} chests can stay open: the room had only {spare} old chest{'s' if spare != 1 else ''} to reuse. The other {refill} refill every time."


def limits_words():
    return ("A chest stays open by taking over the memory of one of the room's own chests that you removed, so a room can have as many staying-open chests as it had chests. "
            "The rest refill every time Link comes back. If the player already opened that old chest in the real game, the new chest starts open.")

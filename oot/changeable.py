"""What the build can and can't do with the game's own pieces (MAKER.md 20), told up front so the editor's menu can say it in one plain line
instead of refusing at Play.

`GET /api/pieceinfo?set=<Area>/<Set>` -> {"set", "pieces": {"0x<hash>": {"type", "move": {"ok", "note"?, "why"?}, "delete": {"ok", "note"?, "why"?}}},
"counts": {...}, "types": {"<Enemy type>": {"settings", "options", "unsupported"}: what that enemy supports (oot/enemyset.py `settings`: ranges, defaults,
why not; the editor's enemy card reads it)}}. Only pieces with something to say are listed; any other game piece moves and deletes like a placed one.
  ok false + why   the build refuses it (a delete that would leave the area black); `why` is the sentence for the menu
  ok true + note   it works, with a catch the user should know (the piece's solid part stays where it was, ...)
The rules are the build's own (oot/build.py: `validate`, the `delete` and `move` changes), each with the evidence it rests on:
  - a piece a logic module names (an `AiGroups` reference): deleting it leaves the area black when it loads (seen in game, test 1) ->
    refused. Moving it is allowed (untested).
  - scenery (Land_*, Tree_*, anything `Bakeable`): its collision is baked per area at the original place, and the game switches it off when the
    piece moves (FINDINGS test 1: no collision at the new place, and the old place open too). A moved piece whose type can take the solid recipe
    (oot/solid.py) is built as its solid clone, so it stays solid; any other shows in its new place but is not solid. A deleted one may leave an
    invisible wall (not tried).
  - a piece in a physics placement group (it moves with a platform or similar): moving it alone is untested.
  - a start spot (StartPos): the game takes arrivals from its own table, which the build updates when one moves; deleting it leaves the table's entry.
Several areas: one mod changes any number of areas; a change names its set, and every changed set is written into the mod (the build report's `areas`)."""
from . import build

STARTPOS = "StartPos"


_ok = {}


def _solid_ok(game, t):
    """can this type take the solid recipe (oot/solid.py)? Asked once per type: it reads the type's pack."""
    if t not in _ok:
        from . import solid
        try: _ok[t] = solid.problem(game, t) is None
        except Exception: _ok[t] = False
    return _ok[t]


def reasons(lay, game=None):
    """{hash: {"type", "move": {...}, "delete": {...}}} for the pieces of a loaded `build.Layout` that need a word"""
    ai = {}
    for gw in build.WHICH:
        for ag in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            for r in ag.get("References", []):
                if "Reference" in r and r.get("Id") != "AiGroup":
                    ai.setdefault(int(r["Reference"]), str(ag.get("Logic", "?")).rsplit("/", 1)[-1].split(".")[0])
    out = {}
    for _, a in lay.actors():
        h = int(a.get("Hash", -1))
        t = str(a["Gyaml"])
        move, delete = {"ok": True}, {"ok": True}
        scenery = t.startswith(("Land_", "Tree_")) or a.get("Bakeable") is True
        from . import markers
        wall = markers.kind(t) == "airwall"      # (the game's invisible walls: built into the area ahead like scenery, oot/build.py `move`)
        if h in ai:
            delete = {"ok": False, "why": "The level's own logic uses this object, so taking it away may break the level. Move it instead.",
                      "module": ai[h]}
            move["note"] = "The level's own logic uses this object: moving it was not tried in the game."
        if wall and not scenery:
            if game is not None and _solid_ok(game, t):
                move["note"] = "The game's own invisible wall: moved or resized, a solid copy of it stands in the new place and stops the same things. Not seen in the game yet."
            else:
                move["note"] = "The game's own invisible wall: moved, it will not stop anything in its new place (this kind can't be rebuilt as a solid copy)."
            from . import baked
            if delete["ok"] and game is not None and baked.keeps_bake(game, lay, a):
                delete["note"] = "It is hidden instead of removed, so the game turns its wall off. Not seen in the game yet."
        if scenery:
            if game is not None and _solid_ok(game, t):
                # (the build places a moved one as its solid copy, oot/build.py `move`: its collision goes with it)
                move["note"] = ("The game's own scenery: moved, a solid copy of it stands in the new place, so it stays solid (and climbable), "
                                "and no invisible wall stays where it was. Not seen in the game yet.")
            else:
                move["note"] = ("It will show in its new place but will not be solid there: the game turns the solid part of a moved scenery object off, "
                                "and this kind can't be rebuilt as a solid copy.")
            # (the grass, moss and ferns the game painted on it are the area's foliage files, not the piece: they stay where it stood, floating)
            move["note"] += " Grass or moss the game grew on it stays where it was."
            from . import baked      # (a piece with a baked body is hidden, not removed, so its collision goes too: oot/build.py `delete`)
            if delete["ok"] and game is not None and baked.keeps_bake(game, lay, a):
                delete["note"] = "It is hidden instead of removed, so no invisible wall stays. Not seen in the game yet. Grass or moss the game grew on it stays."
            elif delete["ok"] and game is None: delete["note"] = "Its picture goes, but the solid part of it may stay as an invisible wall (not tried)."
        if "GroupGUID" in (a.get("Phive") or {}).get("Placement", {}):
            move["note"] = (move.get("note", "") + " " if move.get("note") else "") + "It is tied to other objects (it moves with a platform or similar): moving it alone was not tried."
        if t.startswith(STARTPOS):
            move["note"] = "Link's start spot: the game's arrival list is updated to match, which was not tried in the game."
            delete["note"] = "The arrival stays in the game's list, so Link may still start there."
        if move != {"ok": True} or delete != {"ok": True}:
            out["0x%016x" % h] = {"type": t, "move": move, "delete": delete}
    return out


def info(game, area, set_name):
    lay = build.Layout(game, area, set_name)
    pieces = reasons(lay, game)
    counts = {"pieces": sum(1 for _ in lay.actors()), "listed": len(pieces),
              "cantDelete": sum(1 for v in pieces.values() if not v["delete"]["ok"]),
              "scenery": sum(1 for v in pieces.values() if v["type"].startswith(("Land_", "Tree_")))}
    from . import enemyset
    types = sorted({str(a["Gyaml"]) for _, a in lay.actors() if enemyset.is_enemy(str(a["Gyaml"])) and enemyset.facts(game, str(a["Gyaml"]))["pack"]})
    from . import options
    kinds = {t: enemyset.settings(game, t) for t in types}
    for t, o in options.types_for({str(a["Gyaml"]) for _, a in lay.actors()}).items():   # (a switch or an enemy of a group: its options)
        k = kinds.setdefault(t, {"type": t, "settings": {}, "options": [], "unsupported": {}})
        k["options"] = o["options"]
        if o.get("looks"): k["looks"] = o["looks"]      # (which game actor each answer makes: the editor draws that model at once, a shop shelf's goods among them)
    return {"set": lay.id, "pieces": pieces, "counts": counts, "types": kinds}


def routes(ApiError, game):
    def get(q, body):
        s = q.get("set", "")
        if "/" not in s: raise ApiError(400, "bad-set", "set= is <Area>/<Set>")
        area, name = s.split("/", 1)
        try:
            return 200, info(game, area, name)
        except (build.ChangeError, OSError, KeyError) as e:
            raise ApiError(404, "no-set", f"{s}: {e}")
    return {("GET", "/api/pieceinfo"): get}

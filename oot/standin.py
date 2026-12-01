"""STAND-IN COPIES: a piece the game would turn into an actor near Link, copied so it never does, to move with a placement group (2026-11-25: a moved Falling Ladder
did not drop).

HOW THE GAME DRAWS A PIECE (RSDB ActorInfo, files; tasks/atlas/physics.md "Stand-ins"): a type with UsePreActorRenderer is drawn by the stand-in renderer while
Link is far. With IsNotTurnToActor as well it stays a stand-in for good (the Metal and Wooden Ladders, the Fire Temple's cages, the water planes, the hookshot
targets: 5,523 rows); without it, the game makes the type's actor when Link comes near and hides the stand-in (the Deku Tree's Falling Ladder: UsePreActorRenderer
and IsSinglePreActorRender, no IsNotTurnToActor).

WHAT A GROUP MOVES NEAR LINK (game, 2026-11-25, reading the game's memory read only: tasks/atlas/program.md "Placement groups", runs/logic/diag_mem,
diag_group_static, diag_mks): our group is registered and moves (its matrix goes down with the drop), and the ladder's placement record and its stand-in carry the
group's slot, as the game's own water plane carries its group's. A stand-in that never turns follows the group (the Metal Ladder placed as its own type dropped).
An actor did not, live or after a reload: the Deku Tree's ladder (its actor near Link), and the build's solid copies of the Metal and Wooden Ladders (`_MkS`,
actors always, oot/solid.py). Why an actor does not follow is not read [open]: all three bodies are Ptm_ObjKinematicLarge_01's, whose Body tracks the model's
Root bone, while the game's own moved actors have a body baked still (shutters) or no tracking bone (the Forest Temple chest).

THE GAME'S WAY: the scenery the game moves in its groups is stand-ins that never turn into actors (cages, water planes, hookshot targets), their collision baked
under the group (oot/groupbake.py). So a member is placed as one (`member_type`): a solid copy as its base, when the base is such a stand-in (`stays`); a type
that would turn into an actor as this copy: the base's pack, its ActorParam under the copy's name (body, model and look the base's, as oot/water.py copies a
plane), and the base's ActorInfo row with IsNotTurnToActor true (as the Wooden Ladder's row: UsePreActorRenderer, IsSinglePreActorRender, IsNotTurnToActor),
its GameActorInfo and Tag rows the base's. Only when the group bake takes the member's collision: a stand-in has no body of its own, so one the bake cannot
take keeps its type (and the build's "cannot move with its group" warning). SEEN in the game, 2026-11-25: the Deku Tree's ladder (its copy) and the Metal and Wooden Ladders (their bases) fell, and
Link climbed each where it landed (runs/logic/near_ladder_fall, near_kit_ladders_fall)."""
from . import byml

SUFFIX = "_MkG"
KEY = "IsNotTurnToActor"


class StandinError(ValueError):
    pass


def clone_name(base): return base + SUFFIX


def base_of(t):
    """the type a stand-in copy's name is made from, or None"""
    return t[:-len(SUFFIX)] if isinstance(t, str) and t.endswith(SUFFIX) else None


def turns_to_actor(game, t, rows=None):
    """does the game turn this type into an actor near Link (its ActorInfo row has UsePreActorRenderer and not IsNotTurnToActor)? False for a type with no
    row (a copy the build makes) or one that is never a stand-in"""
    from . import npc_pack
    r = npc_pack.find_row(rows if rows is not None else npc_pack.read_table(game, "ActorInfo")[0], str(t))
    return bool(r and r.get("UsePreActorRenderer") and not r.get(KEY))


def stays(game, t, rows=None):
    """is this type a stand-in that never turns into an actor (UsePreActorRenderer and IsNotTurnToActor: the Metal and Wooden Ladders)?"""
    from . import npc_pack
    r = npc_pack.find_row(rows if rows is not None else npc_pack.read_table(game, "ActorInfo")[0], str(t))
    return bool(r and r.get("UsePreActorRenderer") and r.get(KEY))


def _bakes(game, t):
    from . import groupbake
    try: groupbake.body(game, t)
    except groupbake.Unbakeable: return False
    return True


def wanted(game, t, rows=None):
    """should a member of type `t` of a moving group be placed as its stand-in copy: the game turns it into an actor near Link, and the group bake takes its
    collision (oot/groupbake.py) -> bool"""
    return turns_to_actor(game, t, rows) and _bakes(game, t)


def member_type(game, t, solid_base=None, rows=None):
    """the type a member of a moving group is placed as, so that it moves with the group near Link, or None to keep `t`:
      - the build's solid copy (`solid_base` its base, oot/solid.py) of a stand-in that never turns: the base itself. The solid copy is an actor and stood
        still in its group (the Metal and Wooden Ladders, game 2026-11-25, runs/logic/diag_mks); the base is what the game moves, and the group bake gives
        it the collision the solid copy was made for;
      - a type the game turns into an actor near Link: its stand-in copy (`wanted`).
    Either only when the group bake takes the member's collision."""
    from . import npc_pack
    rows = rows if rows is not None else npc_pack.read_table(game, "ActorInfo")[0]
    if solid_base: return solid_base if stays(game, solid_base, rows) and _bakes(game, solid_base) else None
    return clone_name(t) if wanted(game, t, rows) else None


def rows(game, base, ai_rows=None, gai_rows=None):
    """(ActorInfo row, GameActorInfo row) of `base`'s stand-in copy: the base's, the ActorInfo one with IsNotTurnToActor true"""
    from . import npc_pack
    new = clone_name(base)
    ai = npc_pack.actor_info_row(game, base, new, ai_rows)
    if not ai.get("UsePreActorRenderer"): raise StandinError(f"{base} is not drawn as a stand-in")
    ai[KEY] = True
    return ai, npc_pack.game_actor_info_row(game, base, new, gai_rows)


def clone_pack(game, base):
    """the copy's pack: the base's own, with its ActorParam under the copy's name: {path, data (decompressed SARC), dict_id}"""
    from .files import sarc_read, sarc_write
    raw, did = game.read("Pack/Actor/%s.pack.zs" % base)
    files = dict(sarc_read(raw))
    ap = "Actor/%s.engine__actor__ActorParam.bgyml" % base
    if ap not in files: raise StandinError(f"{base}'s pack has no ActorParam")
    files["Actor/%s.engine__actor__ActorParam.bgyml" % clone_name(base)] = files.pop(ap)
    return {"path": "Pack/Actor/%s.pack.zs" % clone_name(base), "data": sarc_write(files), "dict_id": did}


def files(game, bases, wanted_=None):
    """every file the stand-in copies of `bases` need: their packs, and the ActorInfo, GameActorInfo and Tag tables with their rows, merged into `wanted_`'s copy
    when the build already wrote one (the solid copies', the water copies'): [{path, data (decompressed), dict_id, original_size, rows?}]"""
    from . import npc_pack, tags
    out, ai_new, gai_new = [], [], []
    ai_rows, ai_info = npc_pack.read_table(game, "ActorInfo")
    gai_rows, gai_info = npc_pack.read_table(game, "GameActorInfo")
    for base in sorted(set(bases)):
        out.append(dict(clone_pack(game, base), original_size=None))
        ai, gai = rows(game, base, ai_rows, gai_rows)
        ai_new.append(ai)
        gai_new.append(gai)
    for rows_, info, new in ((ai_rows, ai_info, ai_new), (gai_rows, gai_info, gai_new)):
        have = (wanted_ or {}).get(info["path"])
        if have is not None:
            ver, cur, be = byml.read(have[0])
            out.append({"path": info["path"], "data": byml.write(npc_pack.insert_rows(cur, new), ver, be), "dict_id": have[1], "original_size": have[2],
                        "rows": [r["__RowId"] for r in new]})
        else:
            out.append({"path": info["path"], "data": byml.write(npc_pack.insert_rows(rows_, new), info["version"], info["bigEndian"]), "dict_id": info["dictId"],
                        "original_size": info["size"], "rows": [r["__RowId"] for r in new]})
    tag_wanted = dict(wanted_ or {})
    for f in out:
        if f["path"] in tag_wanted: tag_wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
    return out + tags.files(game, [(clone_name(b), b) for b in sorted(set(bases))], tag_wanted)


def add_rows(game, table, data, bases):
    """an RSDB table already written (decompressed bytes, e.g. by the character builder) with the stand-in copies' rows added when missing: new bytes"""
    from . import npc_pack
    v, cur, be = byml.read(data)
    have = {r["__RowId"] for r in cur}
    ai_rows = npc_pack.read_table(game, "ActorInfo")[0]
    gai_rows = npc_pack.read_table(game, "GameActorInfo")[0]
    new = [rows(game, b, ai_rows, gai_rows)[0 if table == "ActorInfo" else 1] for b in sorted(set(bases)) if clone_name(b) not in have]
    return byml.write(npc_pack.insert_rows(cur, new), v, be) if new else data

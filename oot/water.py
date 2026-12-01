"""Water of any rectangle (MAKER.md 19), from a recipe tried in the game (tasks/STATUS_D.md "MAKER 19, OUR OWN WATER"; one quiet run in Hyrule Field).

The game's water is one flat actor, `Obj_WaterPlane_A_01`: a 10 x 10 m model with no collision and no depth parameter. The game stretches it
freely in x and z; **its depth is only how far its surface sits above the ground under it** (the ground is not dug). One rectangle is one
`add` change: scale [width / 10, 1, length / 10], placed at the rectangle's centre with y = the ground's height there + the depth, turned
about the vertical only, no Dynamic keys. Link wades in it (seen in game: a 5 x 15 m plane 1.3 m above a gully floor draws with ripples and
Link walks through it). NOT tried: swimming (deeper than about 1.3 m), joined rectangles, the Circle / Field / Dynamic variants, a puddle
over a flat floor.

`change(width, length, depth, centre, ground_y, yaw)` -> the add change; `POST /api/water {width, length, depth, centre: [x, z], ground:
y of the ground at the centre, yaw?: radians}` -> {"change": {...}, "plain": a sentence for the user}. The kit piece `water` carries the
same numbers (`water` block: the limits and what each number means) for the editor's stretch handles. **Swimming:** the build turns the added plane into a
copy of the Market's swimmable plane that the game makes a real actor (`clone_name(SWIM_TYPE)`: the same sheet, plus a flat physics height field on the Water
layer; `swims`, "THE WATER COPY" below); the change, the kit piece and the viewer keep `Obj_WaterPlane_A_01`. Not seen in the game yet.

THE WATER COPY (2026-11-16: the water tile looked right but did not act as water; tasks/RESEARCH.md "Water Link can swim in").
That build placed the Market's plane itself, and Link did not swim. From the files: the Market's plane is drawn by a stand-in that never becomes an actor
(its ActorInfo row: IsNotTurnToActor, UsePreActorRenderer), so it never makes its own swim body, and a new one is in no bake (oot/baked.py). The game's own
stand-in water planes have no baked body either: not the Market's two, nor any of the 370 placed in the game (their rows name no shape and own no instance;
read 2026-11-23, when oot/baked.py stopped reading each row's shapes from the next row, which had given the moat the drawbridge's). Where their water
comes from is not known yet. The game's water that is a real actor (Lake Hylia's Obj_LakeHrl_WaterPlane_A_05, Zora's
Domain's Land_Zora_WaterPlane_A_02, the Water Temple's Obj_WaterTemple_WaterPlane_A_11, Zora's River's flowing planes) has the very same body set
(Ptm_ModelHeightFieldObjStatic_01: one height field on the Water layer) and NO baked body: it makes its own. So the Water piece is placed as <SWIM_TYPE>_MkW:
the Market plane's pack as it is (only its ActorParam named for the copy), and its ActorInfo row without those two stand-in keys, with the instance heap
of the largest such real water actor, as the solid copies are made (oot/solid.py rows). Guess, not seen: that the body stretches with the piece (the game's
real water actors are placed at their own size; the Market's stretched planes are stand-ins)."""
import math

TYPE = "Obj_WaterPlane_A_01"
# Swimmable water (seen in the game: Obj_WaterPlane_A_01 is look only, Link walks on the bottom; in the same run Link swam in Obj_HrlCity_WaterPlane_A_02). From the game's
# files: the two actors share the same flat 10 x 10 m model and the same water look; the Market's plane adds a physics height field on the Water layer
# (ShapeParam HeightField, Material_Water, `Phive/ModelHeightField/Obj_HrlCity_WaterPlane_A_02.bphhf`: 23 x 23 samples, 0.5 m apart, flat, -5.5 to 5.5 m),
# which is what the game swims in. The game stretches that very actor: its two Market planes sit at scale [11.46, 0.2, 1.45]. So the build places the
# swimmable actor wherever the editor adds a Water piece (the editor's piece, its size handles and the viewer keep the plain type; same model, same look).
SWIM_TYPE = "Obj_HrlCity_WaterPlane_A_02"
SUFFIX = "_MkW"
SWIM_NOTE = ("This water is built as a copy of the game's swimmable water (the same sheet with a swimming layer, as in the Market), "
             "so it makes its own body of water. Child Link swims where it is deeper than about 1 m (his game setting). Not seen in the game yet.")
STANDIN = ("IsNotTurnToActor", "UsePreActorRenderer")      # (the ActorInfo keys of a piece drawn by a stand-in that never becomes an actor: oot/baked.py)
# What Link does in water, from his own files (Pack/Actor/Player_Child.pack.zs, Player_Base.pack.zs: PlayerGameParam). Child: WaterSurfaceSwimHeight 1.0 m,
# WaterSurfaceSwimRiseHeight 1.1 m. Adult: no WaterSurfaceSwimHeight in his files (it is the program's own number), WaterSurfaceSwimRiseHeight 1.55 m.
CHILD_SWIM = 1.0
ADULT_RISE = 1.55
UNIT = 10.0                     # (m: the model's side at scale 1)
LIMITS = {"width": (1.0, 200.0), "length": (1.0, 200.0), "depth": (0.2, 10.0)}   # (the game's own planes go from 0.2 to 7.6 times: 2 to 76 m, the Market's 33 x 5 times)
DEFAULT = {"width": 10.0, "length": 10.0, "depth": 1.3}
# what the editor shows (kit piece `water`)
BLOCK = {
    "type": TYPE, "unit": UNIT, "default": DEFAULT, "limits": {k: list(v) for k, v in LIMITS.items()},
    "scale": "scale = [width / 10, 1, length / 10]; the height (y scale) stays 1: the plane is flat",
    "depth": "how far the surface sits above the ground where you place it (the ground is not dug: on a slope the water is deeper downhill, and "
             "it shows nothing where the ground is higher than the surface)",
    "turn": "about the vertical only (keep it flat)",
    "proven": "a 5 x 15 m plane 1.3 m above a gully floor: draws, Link wades (game test, Hyrule Field). Swimming: built as a copy of the game's swimmable plane "
              "(Obj_HrlCity_WaterPlane_A_02, same look) that becomes a real actor, not seen in the game yet. Not tried: joined rectangles",
    "swim": "Link swims in it where the water is deeper than he can wade (built as a copy of the game's swimmable water plane; not seen with this object yet)",
    "swimDepth": {"child": CHILD_SWIM, "adultRise": ADULT_RISE},
}

# LAVA (a design decision, 2026-11-16: the whole lava object burns Link, so lava of any shape can be made from it;
# tasks/RESEARCH.md section 13). The game's one flat lava sheet is MinusObj_EldinHardLavaPlane_A_01: 10 x 10 m (1 m thick under its surface), the lava look
# (Mt_Lavaplane_A_01), placed in six areas and stretched freely ([5.3, 1.3, 6.72] in Ganon's castle, [0.85, 1.3, 5.25] in the Fire Temple). Its own surface is
# 7 / 1 / 0x40000 = Stone / Soft / DisableImpulse: the floor under the lava, not lava (Dodongo's molten floors, 7 / 19, are Stone too; the reading here before
# 2026-11-24, that they burn by their surface, was wrong). THE BURN is the Lava box the area's bake holds for each sheet (oot/lavabox.py: proven against the
# game's 21 rule-made boxes); the build gives a placed sheet its box. The sheet is drawn by a stand-in with a fixed, baked body, so a new one has no collision of
# its own: the kit marks it "recipe", and the build places its solid copy (oot/solid.py), whose moving body takes the plane's own mesh (the floor). The editor
# stretches it like the Water piece. Not seen in the game: that the box burns Link (in a Play), and that the copy's floor stretches with it (the solid
# copies are proven even-sized only).
LAVA_TYPE = "MinusObj_EldinHardLavaPlane_A_01"
LAVA_BLOCK = {
    "type": LAVA_TYPE, "kind": "lava", "unit": UNIT, "default": {"width": 10.0, "length": 10.0, "depth": 0.3},
    "limits": {"width": [1.0, 200.0], "length": [1.0, 200.0], "depth": [0.1, 10.0]},
    "scale": "scale = [width / 10, 1, length / 10]: one flat sheet of the game's lava, 1 m thick under its surface",
    "depth": "how far the surface sits above the ground where you place it (the ground is not dug)",
    "turn": "about the vertical only (keep it flat)",
    "proven": "built as the solid copy of the game's lava sheet (the floor) with the Lava box the game bakes for each sheet (what burns); not seen in the game yet",
    "burn": "Link is burned in it, as in the game's lava (the Lava box baked over the sheet, as the game bakes its own; not seen with this object yet)",
}


# POISON WATER (a design decision, 2026-11-23). From the files (packs, RSDB rows):
# - The bog the Graveyard (child and adult) shows is Obj_WaterPlaneDirty_A_06: the same flat 10 x 10 m plane as the water's (ModelAabb +-5, y 0), the
#   poison bog's look (model Obj_WaterPlane_PoisonBog_A_01, material Mt_PoisonBog: oot/bfres.py poison_marker), its clip played by itself (ASInfo
#   AutoPlayMaterials). It is drawn by a stand-in (IsNotTurnToActor, UsePreActorRenderer) and has no baked body in either Graveyard set (oot/baked.py), so
#   it is look only; its pack's one body is a 10 x 1 x 10 m box under the surface on the ChemicalObject sensor layer, Material_Water_Poison (the
#   chemistry's, not a body Link stands or swims in). Obj_WaterPlaneDirty_A_02 / _04 are the same plane with the other clips (_02 has no body at all).
# - The game's poison water that IS a body: Obj_WaterPlaneDirty_A_07 and Land_HrlCityAdult_PoisonBog_A_01 (the adult Market's). Both are real actors
#   (no stand-in keys), GameActorInfo MainRigidBodyLayer Water, with the swimmable water's body set (Ptm_ModelHeightFieldObjStatic_01: one height field,
#   LayerEntity Water) whose ShapeParam names Material_Poison_Bog: material PoisonBog, one of the four IsWater materials (tasks/atlas/physics.md).
#   A_07's ActorParam's parent is A_06's: it is A_06 made a real actor with that body, PreActorSetting ActorOnly.
# - A height field's samples carry no material of their own (byte 7 of every 8-byte sample is 0 in the Market's water and the adult Market's bog alike:
#   the index into the ShapeParam's one preset), so the same flat field is water or poison by its ShapeParam alone.
# So the Poison Water piece is placed as A_06's copy made as A_07 is: A_06's pack (its model, look and clip) with A_07's body set, named for the copy,
# its height field the Market plane's flat 10 x 10 m one (the very file the Water piece swims in: same plane, same size), its rows A_06's without the
# stand-in keys, with Water as its body layer and a real water actor's heap. Not seen in the game: that Link swims in it, and what the poison does to him
# (the program's reading of PoisonBog is not traced).
POISON_TYPE = "Obj_WaterPlaneDirty_A_06"
POISON_LIKE = "Obj_WaterPlaneDirty_A_07"       # (the game's own real-actor poison plane: its body set is the copy's)
POISON_MATERIAL = "Material_Poison_Bog"
POISON_STANDIN = STANDIN + ("IsSinglePreActorRender",)      # (A_07's row has none of the three)
POISON_NOTE = ("This poison water is built as a copy of the game's poison bog, with the bog's own body, "
               "so it makes its own body of poison. Not seen in the game yet.")
POISON_BLOCK = {
    "type": POISON_TYPE, "kind": "poison", "unit": UNIT, "default": dict(DEFAULT), "limits": {k: list(v) for k, v in LIMITS.items()},
    "scale": "scale = [width / 10, 1, length / 10]: one flat sheet of the game's poison bog (the Graveyard's), stretched",
    "depth": BLOCK["depth"],
    "turn": "about the vertical only (keep it flat)",
    "proven": "built as a copy of the Graveyard's poison bog plane with the body of the game's real poison bog (Obj_WaterPlaneDirty_A_07: "
              "Material_Poison_Bog, a water material); not seen in the game yet",
    "poison": "the game's poison bog body: one of its four water materials, whose numbers are lava's, not water's (so no swim depth is offered); what "
              "it does to Link is the game's own and not seen with this object yet",
}
COPIES = {TYPE: SWIM_TYPE, POISON_TYPE: POISON_TYPE}      # (the piece's type -> the base its copy is made from)
NOTES = {SWIM_TYPE: SWIM_NOTE, POISON_TYPE: POISON_NOTE}


def swims(change, typ):
    """whether an `add` of `typ` becomes the swimmable plane: a Water piece's rectangle (not a copy of a game plane, and not when the change says "swim": false)"""
    return copy_of(change, typ) == SWIM_TYPE


def copy_of(change, typ):
    """the base whose copy an `add` of `typ` is built as (a Water piece: the Market's swimmable plane; a Poison Water piece: the Graveyard's bog), or None:
    not a piece of either, a copy of a game plane ("from"), or a change that says "swim": false"""
    if typ not in COPIES or "from" in change or change.get("swim", True) is False: return None
    return COPIES[typ]


def clone_name(base=SWIM_TYPE):
    return base + SUFFIX


def base_of(t):
    """the water plane a water copy's name is made from, or None"""
    return t[:-len(SUFFIX)] if isinstance(t, str) and t.endswith(SUFFIX) else None


def _heap(ai_rows, gai_rows):
    """the largest instance heap of the game's water planes that are real actors with a body on the Water layer (67664: the Water Temple's flowing water)"""
    water = {str(r.get("__RowId")) for r in gai_rows if r.get("MainRigidBodyLayer") == "Water"}
    return max(int(r.get("InstanceHeapSize") or 0) for r in ai_rows
               if str(r.get("__RowId")) in water and not any(r.get(k) for k in STANDIN) and "WaterPlane" in str(r.get("__RowId")))


def rows(game, base, ai_rows=None, gai_rows=None):
    """(ActorInfo row, GameActorInfo row) of `base`'s water copy: the base's rows, the ActorInfo one without the stand-in keys and with a real water actor's heap"""
    from . import byml, npc_pack
    ai_rows = ai_rows if ai_rows is not None else npc_pack.read_table(game, "ActorInfo")[0]
    gai_rows = gai_rows if gai_rows is not None else npc_pack.read_table(game, "GameActorInfo")[0]
    new = clone_name(base)
    ai = npc_pack.actor_info_row(game, base, new, ai_rows)
    for k in (POISON_STANDIN if base == POISON_TYPE else STANDIN): ai.pop(k, None)
    heap = max(int(ai.get("InstanceHeapSize") or 0), _heap(ai_rows, gai_rows))
    ai["InstanceHeapSize"] = byml.U32(heap) if isinstance(ai.get("InstanceHeapSize"), byml.U32) else heap
    gai = npc_pack.game_actor_info_row(game, base, new, gai_rows)
    if base == POISON_TYPE: gai["MainRigidBodyLayer"] = npc_pack.find_row(gai_rows, POISON_LIKE)["MainRigidBodyLayer"]      # ("Water", as A_07's)
    return ai, gai


def clone_pack(game, base):
    """the water copy's pack: the base's own, with its ActorParam under the copy's name (its body, model and look are the base's): {path, data, dict_id}.
    The poison bog's copy takes A_07's body as well (`_poison_pack`)"""
    from .files import sarc_read, sarc_write
    if base == POISON_TYPE: return _poison_pack(game)
    raw, did = game.read("Pack/Actor/%s.pack.zs" % base)
    files = dict(sarc_read(raw))
    ap = "Actor/%s.engine__actor__ActorParam.bgyml" % base
    if ap not in files: raise WaterError(f"{base}'s pack has no ActorParam")
    files["Actor/%s.engine__actor__ActorParam.bgyml" % clone_name(base)] = files.pop(ap)
    return {"path": "Pack/Actor/%s.pack.zs" % clone_name(base), "data": sarc_write(files), "dict_id": did}


def _poison_pack(game):
    """the Poison Water copy's pack (POISON WATER above): A_06's files without its own body (its PhysicsParam and Phive files); its ActorParam under the
    copy's name, pointing at the copy's PhysicsParam, with A_07's PreActorSetting; A_07's PhysicsParam, ControllerSetParam and ShapeParam named for the
    copy, each pointing at the next; the shared Ptm_ModelHeightFieldObjStatic_01 files as A_07 has them; and the Market plane's flat height field (its own
    name and bytes, as the Water copy carries it): {path, data, dict_id}"""
    from . import byml
    from .files import sarc_read, sarc_write
    raw, did = game.read("Pack/Actor/%s.pack.zs" % POISON_TYPE)
    own = dict(sarc_read(raw))
    like = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % POISON_LIKE)[0]))
    swim = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % SWIM_TYPE)[0]))
    new = clone_name(POISON_TYPE)
    PHYS, CTRL, SHAPE = ("Component/Physics/%s.engine__component__PhysicsParam.bgyml", "Phive/ControllerSetParam/%s.phive__ControllerSetParam.bgyml",
                         "Phive/ShapeParam/%s.phive__ShapeParam.bgyml")
    hf = next(k for k in swim if k.startswith("Phive/ModelHeightField/"))
    work = lambda k: "Work/" + (k[:-len(".bgyml")] + ".gyml" if k.endswith(".bgyml") else k)
    out = {k: v for k, v in own.items() if not (k.startswith("Phive/") or k == PHYS % POISON_TYPE)}

    def put(path, data, fn):
        ver, v, be = byml.read(data)
        fn(v)
        out[path] = byml.write(v, ver, be)

    ap = "Actor/%s.engine__actor__ActorParam.bgyml" % POISON_TYPE
    if ap not in out: raise WaterError(f"{POISON_TYPE}'s pack has no ActorParam")
    like_ap = byml.read(like["Actor/%s.engine__actor__ActorParam.bgyml" % POISON_LIKE])[1]["Components"]

    def actor(v):
        v["Components"]["PhysicsRef"] = "?" + PHYS % new
        v["Components"]["PreActorSettingRef"] = like_ap["PreActorSettingRef"]

    def physics(v): v["ControllerSetPath"] = work(CTRL % new)

    def controller(v):
        for e in v["ShapeNamePathAry"]: e["FilePath"] = work(SHAPE % new)

    def shape(v):
        for e in v["HeightField"]:
            if e.get("MaterialPresets") != [POISON_MATERIAL]: raise WaterError(f"{POISON_LIKE}'s height field is not {POISON_MATERIAL}")
            e["Path"] = work(hf)
    put("Actor/%s.engine__actor__ActorParam.bgyml" % new, out.pop(ap), actor)
    for f, fn in ((PHYS, physics), (CTRL, controller), (SHAPE, shape)):
        put(f % new, like[f % POISON_LIKE], fn)
    for k, v in like.items():
        if "/Ptm_ModelHeightFieldObjStatic_01" in k: out[k] = v
    out[hf] = swim[hf]
    return {"path": "Pack/Actor/%s.pack.zs" % new, "data": sarc_write(out), "dict_id": did}


def files(game, bases, wanted=None):
    """every file the water copies of `bases` need: their packs, and the two RSDB tables and the Tag table with their rows, merged into `wanted`'s copy when the
    build already wrote one (the solid copies', the enemy variants'): [{path, data (decompressed), dict_id, original_size, rows?}]"""
    from . import byml, npc_pack, tags
    out, ai_new, gai_new = [], [], []
    ai_rows, ai_info = npc_pack.read_table(game, "ActorInfo")
    gai_rows, gai_info = npc_pack.read_table(game, "GameActorInfo")
    for base in sorted(set(bases)):
        out.append(dict(clone_pack(game, base), original_size=None))
        ai, gai = rows(game, base, ai_rows, gai_rows)
        ai_new.append(ai)
        gai_new.append(gai)
    for rows_, info, new in ((ai_rows, ai_info, ai_new), (gai_rows, gai_info, gai_new)):
        have = (wanted or {}).get(info["path"])
        if have is not None:
            ver, cur, be = byml.read(have[0])
            out.append({"path": info["path"], "data": byml.write(npc_pack.insert_rows(cur, new), ver, be), "dict_id": have[1], "original_size": have[2],
                        "rows": [r["__RowId"] for r in new]})
        else:
            out.append({"path": info["path"], "data": byml.write(npc_pack.insert_rows(rows_, new), info["version"], info["bigEndian"]), "dict_id": info["dictId"],
                        "original_size": info["size"], "rows": [r["__RowId"] for r in new]})
    pairs = [(clone_name(b), b) for b in sorted(set(bases))]
    tag_wanted = dict(wanted or {})
    for f in out:
        if f["path"] in tag_wanted: tag_wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
    return out + tags.files(game, pairs, tag_wanted)


def add_rows(game, table, data, bases):
    """an RSDB table already written (decompressed bytes, e.g. by the character builder) with the water copies' rows added when missing: new bytes"""
    from . import byml, npc_pack
    v, cur, be = byml.read(data)
    have = {r["__RowId"] for r in cur}
    ai_rows = npc_pack.read_table(game, "ActorInfo")[0]
    gai_rows = npc_pack.read_table(game, "GameActorInfo")[0]
    new = [rows(game, b, ai_rows, gai_rows)[0 if table == "ActorInfo" else 1] for b in sorted(set(bases)) if clone_name(b) not in have]
    return byml.write(npc_pack.insert_rows(cur, new), v, be) if new else data


class WaterError(ValueError):
    pass


def _num(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v): raise WaterError(f"{name} must be a number")
    return float(v)


def change(width, length, depth, centre, ground_y, yaw=0.0):
    """the `add` change of one water rectangle (the caller adds "id" and "set")"""
    vals = {"width": _num(width, "width"), "length": _num(length, "length"), "depth": _num(depth, "depth")}
    for k, (lo, hi) in LIMITS.items():
        if not lo <= vals[k] <= hi: raise WaterError(f"the water's {k} must be between {lo:g} and {hi:g} m")
    if not (isinstance(centre, (list, tuple)) and len(centre) == 2): raise WaterError("centre must be [x, z]")
    x, z = _num(centre[0], "centre x"), _num(centre[1], "centre z")
    y = _num(ground_y, "ground") + vals["depth"]
    out = {"op": "add", "type": TYPE, "translate": [x, y, z], "scale": [vals["width"] / UNIT, 1.0, vals["length"] / UNIT]}
    yaw = _num(yaw, "yaw")
    if abs(yaw) > 1e-9: out["rotate"] = [0.0, yaw, 0.0]
    return out


def plain(width, length, depth):
    return f"{width:g} x {length:g} m of water, {depth:g} m above the ground it is placed on"


def routes(ApiError):
    def post(q, body):
        b = body if isinstance(body, dict) else {}
        try:
            w, l, d = (b.get(k, DEFAULT[k]) for k in ("width", "length", "depth"))
            ch = change(w, l, d, b.get("centre"), b.get("ground", 0.0), b.get("yaw", 0.0))
        except WaterError as e:
            raise ApiError(400, "bad-water", str(e))
        return 200, {"change": ch, "plain": plain(float(w), float(l), float(d))}
    return {("POST", "/api/water"): post}

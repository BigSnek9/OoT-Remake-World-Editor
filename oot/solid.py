"""Solid scenery through the recipe proven in the game (tasks/STATUS_D.md "The recipe on a clone type", Maker M1).

A scenery type's collision is baked per area, so a new or moved piece has none (FINDINGS tests 1-3). The build places
a *clone* type instead. The clone is <base>_MkS, so the game's own instances of the base are untouched.
- Pack: Pack/Actor/<base>_MkS.pack.zs is the base's pack with the ActorParam renamed. Its PhysicsRef points at a
  renamed PhysicsParam, whose ControllerSetPath points at a renamed ControllerSetParam:
  {"$parent": Ptm_ObjKinematicLarge_01, "ShapeNamePathAry": [the base's own Physical ShapeParam]}. The Kinematic
  set's three files are copied from Land_Kakariko_OuterSet_A_10.
- Rows: the base's ActorInfo row without IsNotTurnToActor and UsePreActorRenderer, with InstanceHeapSize 114504,
  plus the base's GameActorInfo row (npc_pack's row and table writers).
- Placement: in the Dynamic layout, with Bakeable false, its size kept (the game sizes this body itself: oot/build.py `move`).
- Stairs: a piece with stair shapes on the game's moving stair set (STAIRS below).

Since 2026-11-25 most Solid pieces never get here: oot/stillbake.py bakes a piece whose type is a stand-in with one mesh body
into the area's collision cells, as the makers did, and places it as plain scenery. A clone is a full actor, and 438 of them
near one spot froze the game (oot/actorcount.py). This module makes clones only for the rest (stillbake.takes says why).

In game (Desert Colossus): solid from the side, Link climbs a 0.46 m step, stands and walks on top, and 30
pieces run at 60 fps. Untested: scaled pieces, slopes and stairs, steps higher than 0.46 m, adult Link.
"""
import json
import os

from . import byml, npc_pack
from .files import sarc_read, sarc_write

SUFFIX = "_MkS"
KIN_FROM = "Land_Kakariko_OuterSet_A_10"
KIN_FILES = ("Phive/ControllerSetParam/Ptm_ObjKinematicLarge_01.phive__ControllerSetParam.bgyml",
             "Phive/RigidBodyControllerEntityParam/Ptm_ObjKinematicLarge_01_Body.phive__RigidBodyControllerEntityParam.bgyml",
             "Phive/RigidBodyEntityParam/Ptm_ObjKinematicLarge_00_Physical.phive__RigidBodyEntityParam.bgyml")
KIN_PARENT = "Work/Phive/ControllerSetParam/Ptm_ObjKinematicLarge_01.phive__ControllerSetParam.gyml"
# STAIRS (a reported bug, 2026-11-16, the Wooden Steps Land_Kakariko_Stairs_A_04: only the middle wood part had collision, not the steps). A piece the game makes
# walkable as stairs has two more shapes besides Physical, StairSlope and StairStep (764 types), and its still set (Ptm_FldObjStatic_05, Ptm_DgnObjStatic_*) a
# body for each, on their own ground kinds (GroundHighResSmooth, GroundHighResRough). The plain moving set above has the Physical body only, so its copy had
# the frame and no steps. The game's own MOVING set with the three bodies is Ptm_DgnObjKinematicLarge_02 (the Fire Temple's turning spiral staircase): a piece
# with both stair shapes is cloned on that one, its files copied from the staircase's pack, all three of its shapes named.
STAIRS = ("StairSlope", "StairStep")
KIN_STAIR_FROM = "Obj_FireTemple_SpiralStaircase_A_01"
KIN_STAIR_FILES = ("Phive/ControllerSetParam/Ptm_DgnObjKinematicLarge_02.phive__ControllerSetParam.bgyml",
                   "Phive/RigidBodyControllerEntityParam/Ptm_DgnObjKinematicLarge_02_Physical.phive__RigidBodyControllerEntityParam.bgyml",
                   "Phive/RigidBodyEntityParam/Ptm_DgnObjKinematicLarge_00_Physical.phive__RigidBodyEntityParam.bgyml",
                   "Phive/RigidBodyEntityParam/Ptm_DgnObjKinematicLarge_02_StairSlope.phive__RigidBodyEntityParam.bgyml",
                   "Phive/RigidBodyEntityParam/Ptm_DgnObjKinematicLarge_02_StairStep.phive__RigidBodyEntityParam.bgyml")
KIN_STAIR_PARENT = "Work/Phive/ControllerSetParam/Ptm_DgnObjKinematicLarge_02.phive__ControllerSetParam.gyml"
HEAP = 114504
KIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit", "kit.json")


class SolidError(Exception):
    pass


def clone_name(base):
    return base + SUFFIX


def base_of(t):
    """the base type of a clone name, or None"""
    return t[:-len(SUFFIX)] if isinstance(t, str) and t.endswith(SUFFIX) else None


_recipe = {}


def recipe_types(path=KIT):
    """the types the kit marks solid "recipe" or "trunk" (read again when kit.json changes)"""
    try:
        m = os.path.getmtime(path)
    except OSError:
        return set()
    if _recipe.get(path, (None,))[0] != m:
        try:
            with open(path, encoding="utf-8") as f: kit = json.load(f)
            types = {p["type"] for p in kit.get("pieces", []) if p.get("solid") in ("recipe", TRUNK)}
            if path == KIT:      # (and the Game Scene's scenery: kit/scene.json, oot/kit.py with_scene)
                from . import kit as _kit
                types |= {p["type"] for p in _kit.load_scene()["pieces"] if p.get("solid") == "recipe"}
        except (OSError, ValueError, KeyError, TypeError):
            types = set()
        _recipe[path] = (m, types)
    return _recipe[path][1]


def wanted(change, typ=None):
    """an `add` change is placed as a solid clone: "solid": true, or the type is a kit "recipe" piece and the change
    does not say "solid": false"""
    if change.get("op") != "add": return False
    s = change.get("solid")
    if s is not None: return s is True
    return (typ or change.get("type")) in recipe_types()


def _key(work_path):
    """a pack file's name from the path a param names it by ("Work/Phive/X.gyml" or "?Phive/X.bgyml")"""
    w = str(work_path).lstrip("?")
    if w.startswith("Work/"): w = w[len("Work/"):]
    return w[:-len(".gyml")] + ".bgyml" if w.endswith(".gyml") else w


def _physics(files, base):
    """(byml version, PhysicsParam, big endian) of `base`: its own ActorParam's PhysicsRef, else the nearest parent's in the pack (a torch's ActorParam only says how it
    differs from the plain candle's)"""
    name, seen = "Actor/%s.engine__actor__ActorParam.bgyml" % base, set()
    while name in files and name not in seen:
        seen.add(name)
        ap = byml.read(files[name])[1]
        ref = (ap.get("Components") or {}).get("PhysicsRef")
        if ref and _key(ref) in files: return byml.read(files[_key(ref)])
        name = _key(ap.get("$parent") or "")
    return None


def _controller_set(files, path):
    """the controller set a PhysicsParam names, its parents in the pack folded in: {array name: {entry Name: FilePath}} (a child gives the files of the slots its parent names)"""
    chain, name, seen = [], _key(path), set()
    while name in files and name not in seen:
        seen.add(name)
        d = byml.read(files[name])[1]
        chain.append(d)
        name = _key(d.get("$parent") or "")
    out = {}
    for d in reversed(chain):
        for k, v in d.items():
            if not isinstance(v, list): continue
            for e in v:
                if isinstance(e, dict) and e.get("Name") and (e.get("FilePath") or e["Name"] not in out.get(k, {})): out.setdefault(k, {})[e["Name"]] = e.get("FilePath") or ""
    return out


SENSORS = ("ControllerSensorNamePathAry", "RigidBodySensorNamePathAry")      # (what a piece feels with: a torch's fire sensor. Kept on the clone; its body is what changes)


def _model_name(files, base):
    """the model a piece draws (its ModelInfo's FmdbName), or None"""
    root = byml.read(files.get("Actor/%s.engine__actor__ActorParam.bgyml" % base, b""))[1] if "Actor/%s.engine__actor__ActorParam.bgyml" % base in files else {}
    ref = str((root.get("Components") or {}).get("ModelInfoRef") or "")
    key = ref.lstrip("?").replace("Work/", "", 1)
    key = key[:-len(".gyml")] + ".bgyml" if key.endswith(".gyml") else key
    if key not in files: return None
    name = byml.read(files[key])[1].get("FmdbName")
    return str(name) if name else None


# A PIECE WITH ONE BODY OF ITS OWN AND NO "Physical" (a reported bug, 2026-11-16: the Invisible Wall tile, FldObj_AirWall_Player, could be passed right through). The
# game's air walls are all baked per area (2,000+ placements, every one with a body in its area's bake: oot/baked.py), so a new one stops nothing, as new scenery.
# Their physics is one body, "Body_0": their own box, on the AirWall sub-layer, with a mask of who it stops (HitOnlyPlayer). So the clone's moving body takes
# that shape and that body's own layer settings over the moving set's (the game has moving bodies on the AirWall sub-layer: the flying carpet's CameraAirWall,
# the animal and NPC air walls' bodies carry a MotionType). Not seen in the game.
OWN_BODY = "_ownBody"
# A PIECE WHOSE WHOLE COLLISION IS STAIRS (2026-11-16, the Hyrule Field props need their collision). 23 Hyrule Field rocks, stones and
# rubble heaps (Land_HrlField_Rock_B_01, _Stone_C_01, _RubbleDebris_A_01 ...) have no Physical shape: only StairSlope and StairStep, on the game's still set
# Ptm_FldObjStatic_11, which has those two bodies and no Physical one. Their copy is the moving stair set (KIN_STAIR_FROM) the same way: its two stair bodies,
# their two shapes, and its body controller without the Physical unit, so no body is left without a shape. Not seen in the game.
STAIRS_ONLY = "_stairsOnly"      # (a key of the clone set while it is made, never written)
LAYERS = ("LayerEntity", "SubLayerEntity", "EnableLayerHitMask", "EnableSubLayerHitMask", "BlockableLayerHitMask", "BlockableSubLayerHitMask")


def _entity(files, path):
    """a RigidBodyEntityParam with its parents in the pack folded in (the child's keys win)"""
    out, name, seen = {}, _key(path), set()
    while name in files and name not in seen:
        seen.add(name)
        d = byml.read(files[name])[1]
        for k, v in d.items():
            if k != "$parent" and k not in out: out[k] = v
        name = _key(d.get("$parent") or "")
    return out


def _own_body(files, cset):
    """(shape path, {layer settings}) of a set with exactly one rigid body whose shape the pack has, else None"""
    bodies = [(n, f) for n, f in cset.get("RigidBodyEntityNamePathAry", {}).items() if f and _key(f) in files]
    if len(bodies) != 1: return None
    e = _entity(files, bodies[0][1])
    shp = cset.get("ShapeNamePathAry", {}).get(str(e.get("ShapeName") or ""))
    if not shp or _key(shp) not in files: return None
    return shp, {k: e[k] for k in LAYERS if k in e}


def _clone_set(files, base):
    """the clone's controller set: the kinematic parent with the base's own Physical shape, and the base's SENSORS with the shapes they name (a torch still catches fire), or SolidError"""
    ph = _physics(files, base)
    if ph is None: raise SolidError(f"{base} has no physics")
    cset = _controller_set(files, ph[1].get("ControllerSetPath") or "")
    shapes = cset.get("ShapeNamePathAry", {})
    own = "Phive/ShapeParam/%s__Physical.phive__ShapeParam.bgyml" % base      # (the piece's own shape file by its name, as the recipe has always taken it: the ivy names its slot "Body"; else the slot the set calls Physical: a torch uses the plain candle's)
    if own not in files:      # (or by its MODEL's name, when its own physics collides with that very file: the climbing vines Land_IvyClimbable_A_01 draw the model
        mdl = _model_name(files, base)      # Land_IvyClimbable_A and the game gives them Land_IvyClimbable_A__Physical; 2026-11-16)
        by_model = "Phive/ShapeParam/%s__Physical.phive__ShapeParam.bgyml" % mdl if mdl else None
        if by_model and any(_key(f) == by_model for f in shapes.values() if f): own = by_model
    # (scenery: its own file, or its own model's, or nothing, as the recipe has always been. A pillar FOOT borrows the whole column's shape in the game: cloned with that it would be an unseen column)
    phys = "Work/" + own[:-len(".bgyml")] + ".gyml" if own in files else None if base.startswith(("Land_", "Tree_")) else shapes.get("Physical")
    body = None
    stairs = [shapes.get(n) for n in STAIRS]
    if (not phys or _key(phys) not in files) and all(f and _key(f) in files for f in stairs):      # (its whole collision is the two stair shapes: STAIRS_ONLY)
        return {"$parent": KIN_STAIR_PARENT, "ShapeNamePathAry": [{"FilePath": f, "Name": n} for n, f in zip(STAIRS, stairs)], STAIRS_ONLY: True}, ph
    if not phys or _key(phys) not in files:
        body = _own_body(files, cset)
        if body is None: raise SolidError(f"{base} has no Physical shape (nothing to collide with)")
        phys = body[0]
    cs = {"$parent": KIN_PARENT, "ShapeNamePathAry": [{"FilePath": phys, "Name": "Physical"}]}
    if body is not None: cs[OWN_BODY] = body[1]      # (clone_pack writes the moving body with these layers)
    if all(f and _key(f) in files for f in stairs):      # (stairs: the moving set with their bodies)
        cs["$parent"] = KIN_STAIR_PARENT
        cs["ShapeNamePathAry"] += [{"FilePath": f, "Name": n} for n, f in zip(STAIRS, stairs)]
    used = set()
    for k in SENSORS:
        rows_ = [{"FilePath": f, "Name": n} for n, f in cset.get(k, {}).items() if f and _key(f) in files]
        if not rows_: continue
        cs[k] = rows_
        if k == "RigidBodySensorNamePathAry":
            for r in rows_:
                sn = byml.read(files[_key(r["FilePath"])])[1].get("ShapeName")
                if sn: used.add(str(sn))
    for n in sorted(used - {"Physical"}):
        if shapes.get(n) and _key(shapes[n]) in files: cs["ShapeNamePathAry"].append({"FilePath": shapes[n], "Name": n})
    return cs, ph


def problem(game, base):
    """why `base` can't be cloned solid (a message), or None"""
    try:
        raw, _ = game.read("Pack/Actor/%s.pack.zs" % base)
    except (OSError, KeyError):
        return f"{base} has no actor pack"
    files = dict(sarc_read(raw))
    if "Actor/%s.engine__actor__ActorParam.bgyml" % base not in files: return f"{base}'s pack has no ActorParam"
    try:
        if base in trunk_types() and _physics(files, base) is None: trunk(game, base)
        else: _clone_set(files, base)
    except SolidError as e: return str(e)
    return None


# ---------------------------------------------------------------------------------------------------------------- a trunk of its own
# Some of the game's trees have no collision at all (2026-11-15, desert trees 1 and 2: Land_Gerudo_Tree_A_03 and _A_04 have no
# PhysicsRef in their packs; Link walks through them where the game places them too). The game's own trees are solid by a simple wooden trunk, a ShapeParam
# Cylinder (Obj_Tree_Base__StaticBody: CenterA 8 m up, CenterB at the ground, Radius 0.25, Material_Wood; the valley's dry tree a Capsule). So a kit piece marked
# "solid": "trunk" gets such a cylinder, measured from its own model: the model's points in 0.5 m bands from its foot up, the trunk being the bands from the
# ground up to the first one wider than TRUNK_WIDE (the crown or a fork), its two ends the middles of the lowest and the highest of those bands (a leaning
# trunk leans), its radius the median of the bands' median distances from their middles. Then it is cloned like the recipe's pieces, with this shape in the
# kinematic set and the recipe donor's PhysicsParam. Not seen in the game.
TRUNK = "trunk"
TRUNK_BAND, TRUNK_WIDE = 0.5, 1.2


_TRUNKS = {}


def trunk_types(path=KIT):
    """the kit's pieces whose body is a trunk. Remembered until the kit file changes: the level's check asks once per solid piece (178 times on
    a test level, 0.6 s of every check reading the same file)"""
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
        if key not in _TRUNKS:
            with open(path, encoding="utf-8") as f: kit = json.load(f)
            _TRUNKS.clear()
            _TRUNKS[key] = frozenset(p["type"] for p in kit.get("pieces", []) if p.get("solid") == TRUNK)
        return set(_TRUNKS[key])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def _median(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def trunk(game, base):
    """(bottom [x, y, z], top [x, y, z], radius) of `base`'s trunk, from its model, or SolidError"""
    import math
    from . import bfres, level
    rel = level.catalog(game).model.get(base)
    if not rel: raise SolidError(f"{base} has no model to measure a trunk from")
    ps = [p for s in bfres.read(game.read(rel)[0]) for p in s["positions"]]
    if not ps: raise SolidError(f"{base}'s model has no points")
    foot = min(p[1] for p in ps)
    bands, y = [], foot
    while True:
        band = [p for p in ps if y <= p[1] < y + TRUNK_BAND]
        if not band: break
        cx, cz = sum(p[0] for p in band) / len(band), sum(p[2] for p in band) / len(band)
        ds = sorted(math.hypot(p[0] - cx, p[2] - cz) for p in band)
        if ds[int(len(ds) * 0.9)] > TRUNK_WIDE: break
        bands.append((y, cx, cz, _median(ds)))
        y += TRUNK_BAND
    if len(bands) < 2: raise SolidError(f"{base} has no trunk (its model is wide from the ground up)")
    r = round(_median([b[3] for b in bands]), 3)
    lo, hi = bands[0], bands[-1]
    return [round(lo[1], 3), round(foot, 3), round(lo[2], 3)], [round(hi[1], 3), round(hi[0] + TRUNK_BAND, 3), round(hi[2], 3)], r


def trunk_shape(game, base):
    """the ShapeParam of `base`'s trunk: a wooden Cylinder, with the AutoCalc the game's own cylinders carry (their centre, box, volume, and the Tensor of a
    solid cylinder: (3r^2 + h^2) / 12 across, r^2 / 2 along; Obj_Tree_Base's 8 m by 0.25 m gives the game's 5.3489 and 0.03125)"""
    import math
    a, b, r = trunk(game, base)
    h = math.dist(a, b)
    V = lambda v: {"X": float(v[0]), "Y": float(v[1]), "Z": float(v[2])}
    mid = [(a[i] + b[i]) / 2 for i in range(3)]
    across, along = (3 * r * r + h * h) / 12, r * r / 2
    auto = {"Axis": V([0, 0, 0]), "Center": V(mid), "Max": V([max(a[0], b[0]) + r, max(a[1], b[1]), max(a[2], b[2]) + r]),
            "Min": V([min(a[0], b[0]) - r, min(a[1], b[1]), min(a[2], b[2]) - r]), "Tensor": V([across, along, across]), "Volume": float(math.pi * r * r * h)}
    return {"AutoCalc": auto, "Cylinder": [{"CenterA": V(b), "CenterB": V(a), "MaterialPresets": ["Material_Wood"], "Radius": float(r)}]}


def fixed_body(game, base):
    """whether `base`'s body is FIXED: its pack has rigid bodies and none of them has a MotionType (the game bakes such a body per area, so a new piece has no collision: the
    torch `Ptm_DgnObjStatic_10`, the stone sign boards and the blue fire bowl `Ptm_FldObjStatic_02`). A body with a MotionType moves or is moved (a crate, a rolling rock): the
    game makes it with the piece. None: no pack. Read from the pack; a play test of 2026-11-14 agrees on all four pieces it covered"""
    try:
        files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % base)[0]))
    except (OSError, KeyError):
        return None
    for n, d in files.items():
        if "RigidBodyEntityParam" not in n: continue
        try:
            if "MotionType" in byml.read(d)[1]: return False
        except Exception:      # (a file this reader cannot open says nothing)
            continue
    return True


def clone_pack(game, base):
    """the clone's pack: {path, data (decompressed SARC), dict_id}"""
    new = clone_name(base)
    raw, did = game.read("Pack/Actor/%s.pack.zs" % base)
    files = dict(sarc_read(raw))
    ap_name = "Actor/%s.engine__actor__ActorParam.bgyml" % base
    if ap_name not in files: raise SolidError(f"{base}'s pack has no ActorParam")
    donor = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % KIN_FROM)[0]))
    kin_files = KIN_FILES
    if base in trunk_types() and _physics(files, base) is None:      # (no collision of its own: a trunk measured from its model, and the donor's PhysicsParam)
        pv, pp, pbe = byml.read(donor["Component/Physics/%s.engine__component__PhysicsParam.bgyml" % KIN_FROM])
        shape = "Phive/ShapeParam/%s__Physical.phive__ShapeParam.bgyml" % new
        files[shape] = byml.write(trunk_shape(game, base), pv, pbe)
        cs = {"$parent": KIN_PARENT, "ShapeNamePathAry": [{"FilePath": "Work/" + shape[:-len(".bgyml")] + ".gyml", "Name": "Physical"}]}
    else:
        cs, (pv, pp, pbe) = _clone_set(files, base)
        if cs["$parent"] == KIN_STAIR_PARENT:
            donor = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % KIN_STAIR_FROM)[0]))
            kin_files = KIN_STAIR_FILES
        if cs.pop(STAIRS_ONLY, False):      # (stairs only: the stair set's two bodies and a controller without the Physical unit)
            dset = byml.read(donor[KIN_STAIR_FILES[0]])[1]
            cs["RigidBodyEntityNamePathAry"] = [e for e in dset["RigidBodyEntityNamePathAry"] if e["Name"] in STAIRS]
            cv, ctl, cbe = byml.read(donor[KIN_STAIR_FILES[1]])
            ctl["RigidBodyControllerUnitAry"] = [u for u in ctl["RigidBodyControllerUnitAry"] if u.get("Name") in STAIRS]
            ctl_new = "Phive/RigidBodyControllerEntityParam/%s_Body.phive__RigidBodyControllerEntityParam.bgyml" % new
            files[ctl_new] = byml.write(ctl, cv, cbe)
            cs["ControllerEntityNamePathAry"] = [{"FilePath": "Work/" + ctl_new[:-len(".bgyml")] + ".gyml", "Name": "Body"}]
    own = cs.pop(OWN_BODY, None)
    if own is not None:      # (one body of its own: the moving body with that body's layers and masks, none of the moving set's masks it did not have)
        ev, ent, ebe = byml.read(donor[KIN_FILES[2]])
        for k in LAYERS:
            if k in own: ent[k] = own[k]
            else: ent.pop(k, None) if k != "LayerEntity" else None
        ent_new = "Phive/RigidBodyEntityParam/%s_Physical.phive__RigidBodyEntityParam.bgyml" % new
        files[ent_new] = byml.write(ent, ev, ebe)
        cs["RigidBodyEntityNamePathAry"] = [{"FilePath": "Work/" + ent_new[:-len(".bgyml")] + ".gyml", "Name": "Physical"}]
    v, ap, be = byml.read(files.pop(ap_name))
    comps = ap.setdefault("Components", {})
    cs_new = "Phive/ControllerSetParam/%s.phive__ControllerSetParam.bgyml" % new
    phys_new = "Component/Physics/%s.engine__component__PhysicsParam.bgyml" % new
    files[cs_new] = byml.write(cs, pv, pbe)
    pp["ControllerSetPath"] = "Work/" + cs_new[:-len(".bgyml")] + ".gyml"
    files[phys_new] = byml.write(pp, pv, pbe)
    comps["PhysicsRef"] = "?" + phys_new
    files["Actor/%s.engine__actor__ActorParam.bgyml" % new] = byml.write(ap, v, be)
    for f in kin_files: files[f] = donor[f]
    return {"path": "Pack/Actor/%s.pack.zs" % new, "data": sarc_write(files), "dict_id": did}


# ---------------------------------------------------------------------------------------------------------------- pieces the wires name (the Torch)
# A piece whose body is FIXED has no collision when it is new: the game bakes fixed bodies per area (seen in testing, 2026-11-14: the torches had no collision; the
# Stone Slab and the round pillar before it). Scenery is cloned when it is placed (`wanted`). A piece the build still has to recognise by its type (a torch is
# a When; its Look picks another actor) is cloned LAST, when everything else is done: kit `"solid": "clone"`.
_late = {}


def late_types(path=KIT):
    """the types cloned at the end of the build: the kit's `"solid": "clone"` pieces and the actors their options can turn them into"""
    try:
        m = os.path.getmtime(path)
    except OSError:
        return set()
    if _late.get(path, (None,))[0] != m:
        from . import options
        types = set()
        try:
            with open(path, encoding="utf-8") as f: kit = json.load(f)
            for p in kit.get("pieces", []):
                if p.get("solid") != "clone": continue
                types.add(p["type"])
                g = options.group_of(p["type"])
                if g: types |= set(g["actors"])
        except (OSError, ValueError, KeyError, TypeError):
            types = set()
        _late[path] = (m, types)
    return _late[path][1]


def finish(b, lay, touched, warn):
    """the end of the build: every piece this build added whose type is a late clone becomes its solid clone, where it stands (a wired piece stays in the Static layout
    with its group: a body that is not fixed is made there too, as a door's is). (log lines)"""
    from .build import W, hexh
    types, out = late_types(), []
    if not types: return out
    for w, a in list(lay.actors()):
        h, t = int(a["Hash"]), str(a["Gyaml"])
        if t not in types or touched.get(h) != "add" or (lay.id, h) in b.clones: continue
        why = problem(b.game, t)
        if why:
            warn.append(W("warning", "no-collision", f"{t} could not be made solid: {why}", set=lay.id, hash=h))
            continue
        a["Gyaml"] = clone_name(t)
        a["Bakeable"] = False
        b.clones[(lay.id, h)] = t
        out.append(f"{t} {hexh(h)}: placed as its solid clone {clone_name(t)}")
    return out


def rows(game, base, ai_rows=None, gai_rows=None):
    """(ActorInfo row, GameActorInfo row) of the clone"""
    new = clone_name(base)
    ai = npc_pack.actor_info_row(game, base, new, ai_rows)
    ai.pop("IsNotTurnToActor", None)
    ai.pop("UsePreActorRenderer", None)
    have = int(ai.get("InstanceHeapSize") or 0)
    heap = HEAP if base.startswith(("Land_", "Tree_")) else max(have, HEAP)      # (scenery: the recipe's own number, as proven in the game. A piece with a mind of its own, a torch: never less than it already has)
    ai["InstanceHeapSize"] = byml.U32(heap) if isinstance(ai.get("InstanceHeapSize"), byml.U32) else heap
    return ai, npc_pack.game_actor_info_row(game, base, new, gai_rows)


def files(game, bases):
    """every file the clones of `bases` need: [{path, data (decompressed), dict_id, original_size, rows?}]. The two
    RSDB tables are the game's with the clones' rows added."""
    out, ai_new, gai_new = [], [], []
    ai_rows, ai_info = npc_pack.read_table(game, "ActorInfo")
    gai_rows, gai_info = npc_pack.read_table(game, "GameActorInfo")
    for base in sorted(set(bases)):
        p = clone_pack(game, base)
        out.append(dict(p, original_size=None))
        ai, gai = rows(game, base, ai_rows, gai_rows)
        ai_new.append(ai)
        gai_new.append(gai)
    for rows_, info, new in ((ai_rows, ai_info, ai_new), (gai_rows, gai_info, gai_new)):
        data = byml.write(npc_pack.insert_rows(rows_, new), info["version"], info["bigEndian"])
        out.append({"path": info["path"], "data": data, "dict_id": info["dictId"], "original_size": info["size"],
                    "rows": [r["__RowId"] for r in new]})
    from . import tags   # (the Tag table too: the clone keeps the base's tags, when the base has any)
    return out + tags.files(game, [(clone_name(b), b) for b in sorted(set(bases))])


def add_rows(game, table_bytes, table, bases):
    """an RSDB table already written (decompressed bytes, e.g. by the character builder) with the clones' rows added
    when missing: new decompressed bytes"""
    v, cur, be = byml.read(table_bytes)
    have = {r["__RowId"] for r in cur}
    ai_rows = npc_pack.read_table(game, "ActorInfo")[0] if table == "ActorInfo" else None
    gai_rows = npc_pack.read_table(game, "GameActorInfo")[0] if table == "GameActorInfo" else None
    new = []
    for base in sorted(set(bases)):
        if clone_name(base) in have: continue
        ai, gai = rows(game, base, ai_rows, gai_rows) if table == "ActorInfo" else (None, None)
        if table == "ActorInfo": new.append(ai)
        else: new.append(npc_pack.game_actor_info_row(game, base, clone_name(base), gai_rows))
    return byml.write(npc_pack.insert_rows(cur, new), v, be) if new else table_bytes

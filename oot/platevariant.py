"""A floor switch that an Armos can press, on any skin (MAKER.md 25; the enemy book, "Armos Switch"). NOT run in game.

The game has one plate an enemy can press, `Obj_Stepswitch_A_03_Amos` (the stone look). What makes it so is not its model or its logic: its controller set
(`Phive/ControllerSetParam/Obj_Stepswitch_A_03_Amos`) is the stone plate's set with three of the five rigid bodies swapped for three tiny files that only inherit the
ordinary step-switch bodies:
    Button        Obj_Stepswitch_A_03_Amos_Button   ($parent SwitchStep_Body_1, nothing changed)
    Cover         Obj_Stepswitch_A_03_Amos_Cover    ($parent SwitchStep_Cover, EnableSubLayerHitMask FilterEnemy, GroupHitTypeCollide false)
    Button_Slope  Obj_Stepswitch_A_03_Amos_Body_2   ($parent SwitchStep_Body_2, EnableSubLayerHitMask Default)
(every other plate's cover is on the sub layer `SwitchStepCover`, which an enemy's body does not reach). The skins `Obj_StepSwitch_A_01`, `_A_02`, `_A_04`
and `_A_05` all use the same controller set (`Obj_StepSwitch_A_01`), with the same five body names, so a copy of the skin's pack whose controller set names
those three files gives the same press. The variant is `<skin>_MkA`: its pack is the skin's with
  - the ActorParam renamed (its `PhysicsRef` points at a renamed copy of the skin's physics file),
  - which points at a renamed copy of the skin's controller set with Button / Cover / Button_Slope replaced by renamed copies of the three files above,
  - plus the two RSDB rows a new actor needs (as oot/enemyset.py, oot/solid.py).
Nothing else changes: the model, the animation, the logic slot class (so the plate is a When source like its skin), `CountTime` of the timed plate.
The stone plate needs none (the game has it). Whether the engine honours it on another skin is what a run in the game has to show.
"""
import copy
import re

from . import byml, enemyset
from .files import sarc_read, sarc_write

SUFFIX = "_MkA"
SKINS = ("Obj_StepSwitch_A_01", "Obj_StepSwitch_A_02", "Obj_StepSwitch_A_04", "Obj_StepSwitch_A_05")
AMOS = "Obj_Stepswitch_A_03_Amos"
PARTS = (("Button", "Obj_Stepswitch_A_03_Amos_Button"), ("Cover", "Obj_Stepswitch_A_03_Amos_Cover"), ("Button_Slope", "Obj_Stepswitch_A_03_Amos_Body_2"))
ENTITY = "Phive/RigidBodyEntityParam/%s.phive__RigidBodyEntityParam.bgyml"


class PlateError(ValueError):
    pass


def name(skin):
    return skin + SUFFIX


def base_of(t):
    """the skin a generated plate is made from, or None"""
    return t[:-len(SUFFIX)] if isinstance(t, str) and t.endswith(SUFFIX) and t[:-len(SUFFIX)] in SKINS else None


def _bg(path):
    return enemyset._bg(path)


def _chain_ref(files, actor, key):
    """the first `Components[key]` along the actor's ActorParam and its $parent chain inside the pack, or None"""
    seen = set()
    while actor and actor not in seen:
        seen.add(actor)
        p = "Actor/%s.engine__actor__ActorParam.bgyml" % actor
        if p not in files: return None
        root = byml.read(files[p])[1]
        ref = (root.get("Components") or {}).get(key)
        if ref: return ref
        par = root.get("$parent")
        actor = re.sub(r"\.engine__actor__ActorParam\.gyml$", "", str(par or "").split("/")[-1]) if par else None
    return None


def pack(game, skin):
    """-> {path: bytes} of the generated plate's pack"""
    if skin not in SKINS: raise PlateError(f"{skin} is not a plate the editor can make press for an Armos")
    new = name(skin)
    files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % skin)[0]))
    donor = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % AMOS)[0]))
    phys_ref = _chain_ref(files, skin, "PhysicsRef")
    if not phys_ref or _bg(phys_ref) not in files: raise PlateError(f"{skin} has no physics file in its pack")
    pv, phys, pbe = byml.read(files[_bg(phys_ref)])
    cs_ref = phys.get("ControllerSetPath")
    if not cs_ref or _bg(cs_ref) not in files: raise PlateError(f"{skin}'s controller set is not in its pack")
    cv, cs, cbe = byml.read(files[_bg(cs_ref)])
    bodies = list(cs.get("RigidBodyEntityNamePathAry") or [])
    names = {b.get("Name") for b in bodies}
    for part, _ in PARTS:
        if part not in names: raise PlateError(f"{skin}'s controller set has no {part} body")
    # the three files, renamed for this plate
    ent_new = {}
    for part, src in PARTS:
        key = ENTITY % src
        if key not in donor: raise PlateError(f"the Armos plate pack has no {src}")
        v, root, be = byml.read(donor[key])
        nn = ENTITY % f"{new}_{part}"
        files[nn] = byml.write(root, v, be)
        ent_new[part] = "Work/" + nn[:-len(".bgyml")] + ".gyml"
    out = []
    for b in bodies:
        if b.get("Name") in ent_new:
            b = copy.copy(b)
            b["FilePath"] = ent_new[b["Name"]]
        out.append(b)
    cs["RigidBodyEntityNamePathAry"] = out
    cs_new = "Phive/ControllerSetParam/%s.phive__ControllerSetParam.bgyml" % new
    files[cs_new] = byml.write(cs, cv, cbe)
    phys["ControllerSetPath"] = "Work/" + cs_new[:-len(".bgyml")] + ".gyml"
    phys_new = "Component/Physics/%s.engine__component__PhysicsParam.bgyml" % new
    files[phys_new] = byml.write(phys, pv, pbe)
    ap_old = "Actor/%s.engine__actor__ActorParam.bgyml" % skin
    v, ap, be = byml.read(files.pop(ap_old))
    ap.setdefault("Components", {})["PhysicsRef"] = "?" + phys_new
    files["Actor/%s.engine__actor__ActorParam.bgyml" % new] = byml.write(ap, v, be)
    return files


def files(game, plates, wanted=None):
    """every file the generated plates need (`plates`: {name: skin}): [{path, data, dict_id, original_size}], the RSDB tables merged into `wanted`'s copy"""
    pairs = []
    out = []
    for nm, skin in sorted(plates.items()):
        raw, did = game.read("Pack/Actor/%s.pack.zs" % skin)
        out.append({"path": "Pack/Actor/%s.pack.zs" % nm, "data": sarc_write(pack(game, skin)), "dict_id": did, "original_size": None})
        pairs.append((nm, skin))
    return out + enemyset.row_files(game, pairs, wanted)

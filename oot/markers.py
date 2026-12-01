"""A box for the pieces that have no model: the fire, the lava spout, the blue fire (a design decision, 2026-11-14 and 15:
they were invisible in the editor, so each gets a box that can be seen, moved and placed).

These are placed pieces like any other; the game draws them with an effect, not a model, so the editor had nothing but a pin for them. Each does have a shape of its
own in its actor pack: `Phive/ShapeParam/<type>__*.bgyml`, whose `AutoCalc` holds the shape's own box (`Min` / `Max`, metres, in the piece's space). The Fire Temple's
fire between the pillars (`Obj_FireWall_A_03`) is 3.4 m across and reaches 3.7 m up; the small pillar (`_A_01`) 1.6 m and 2.8 m.

`box(game, t)`: that box for a type of one of the FAMILIES (the union of the type's own shapes; the shapes its parent brought along are left out when it has its own),
or None. `kind(t)`: "fire" / "lava" / "bluefire", which the editor colours the box by. Read once per type.
Not covered: a spout's column is as tall as its own `FirePillarMaxLength` setting; the box is the piece's shape, not the column.

Some of these pieces have a LOOK the game draws: a mesh their effect draws as its particles (oot/vfxmesh.py). LOOKS names, per kind, that mesh and the picture
along it, both as the effect file names them; the effect is the piece's own ELink user (its pack's `Component/ELink/*.bgyml` `UserName`). Such a piece is drawn
with that mesh (server.py models()), its box is the mesh's box, and it is a thing in the level, not a logic helper (level.role: "Interactive").
  fairynote: the 25 fairy notes `HrlField_Note_*` (a fairy's hint you check, ModelInfo `None`; the marking on the wall in Zora's River is `HrlField_Note_13`).
             Their effect `HrlField_Note_00` draws three meshes: the marking, a soft glow ball (`Shape_Sphere_Low_Mesh_00`, shared by 34 effects) and the box
             a picture is projected from (`Shape_BoundBox_ForProjectionMap_00`, not a surface). The marking is the line."""
import re

from . import byml, vfxmesh
from .files import sarc_read

FAMILIES = (("Obj_FireWallPlane_A_", "fire"), ("Obj_FireWall_A_", "fire"),
            ("Obj_FireTemple_FireWallTrap_A_", "fire"),      # (the Fire Temple's fire-wall segment, 3.75 m: the Fire Wall Row, web/js/edit/firerow.js)
            ("Obj_FireTemple_Lava_A_", "lava"), ("Obj_BlueFire_A_", "bluefire"),
            ("HrlField_Note_", "fairynote"),
            # THE INVISIBLE WALLS (a design decision, 2026-11-16): the game's FldObj_AirWall_* and AirWall* pieces have no model, so
            # the editor drew each as a 1 m cube at its origin. Their shape is a box of their own: FldObj_AirWall_Base_Body_0 is 4 m each way from the foot up
            # (Min -2 0 -2, Max 2 4 2), FldObj_AirWall_All_Body_0 1 m. Drawn now at that size, so they are seen where they really stand. (Not PushAirWall_*:
            # a door's push volume, drawn with its door, oot/doorset.py)
            ("FldObj_AirWall_", "airwall"), ("AirWallEnemy", "airwall"), ("AirWall_", "airwall"),
            # THE ENEMY FLOOR (oot/navfloor.py): the game's invisible nav-mesh box, a 1 m box under its origin; drawn green, stretched to the floor's size
            ("NavMeshDummyBox", "enemyfloor"))
LOOKS = {"fairynote": ("Shape_Line_FairyNote_00", "Glow_Shape_FairyNote_00_Fi")}   # kind -> (the mesh its effect draws, the glow picture along it)
_seen = {}
_users = {}


def kind(t):
    t = str(t or "")
    if t.endswith("_MkS"): t = t[:-4]
    return next((k for p, k in FAMILIES if t.startswith(p)), None)


def drawn(t):
    """does the game draw this kind of piece (a LOOKS kind), rather than only an effect with no shape of its own?"""
    return kind(t) in LOOKS


# THE GAME'S EFFECTS ARE THINGS IN THE LEVEL, NOT HIDDEN BOXES (a design decision, 2026-11-23: every hidden type named
# correctly, never misidentified; these moved out of Hidden Boxes & Wires). Each of these has no model but an effect of its own (its pack's Component/ELink) that the game draws:
# the EftLoc effect spots (smoke, mist, spray, fireflies, an effect played inside a box), the fire, lava and blue fire (Chemical: they burn), light rays,
# barriers, the magic bridge, a waterfall. [files: every one of these 412 types has an ELink user; the audit, side note hidden_boxes_audit.md 3.2]
# Not here: the candle's burn box (Obj_ChemicalCollision_For_CandleStick: no effect, an unseen box) and the fire-wall maker (MoveFireWallSpawnActor).
EFFECT_RE = re.compile(r"(?i:eftloc)|Obj_(\w+_)?(FireWall|FireWallPlane|FireWallTrap|Fire|Lava|BlueFire|ThreeFaceFire|FireWallCircle)(_|$)"
                       r"|Obj_FireTemple_(Fire|Lava|FireWallTrap|ThreeFaceFire)_|Obj_InsideGanonCastle_Fire_"
                       r"|Obj_(SpiritTemple|InsideGanonCastle)_RayShaft|Obj_GanonCastle_(Barrier|Bridge)_A|Obj_ZeldaBarrier_A|Obj_Zora_WaterFall_A")


def effect(t):
    """is this a model-less piece the game draws with its effect (level.role: a thing in the level, "Interactive")?"""
    t = str(t or "")
    if t.endswith("_MkS"): t = t[:-4]
    return bool(EFFECT_RE.match(t)) and not is_wall(t)


def elink_user(game, t):
    """the type's effect user: its pack's Component/ELink/*.bgyml UserName (cached), or None"""
    base = t[:-4] if t.endswith("_MkS") else t
    if base not in _users:
        _users[base] = None
        try:
            for n, d in sarc_read(game.read(f"Pack/Actor/{base}.pack.zs")[0]).items():
                if n.startswith("Component/ELink/"): _users[base] = byml.read(d)[1].get("UserName") or None
        except (OSError, ValueError, KeyError):
            pass
    return _users[base]


def look(game, t):
    """{"mesh": {pos, uv, nrm, idx}, "tex": "@glow:<picture>"} the look the game draws for a LOOKS piece, or None.
    The Fire Temple's fire wall segment: its flame cards ("@flame:...", oot/flame.py); its box stays its own shape's (box() below)"""
    k = kind(t)
    if k not in LOOKS:
        from . import flame
        return flame.look(game, t)
    user = elink_user(game, t)
    mesh = vfxmesh.meshes(game, user).get(LOOKS[k][0]) if user else None
    return {"mesh": mesh, "tex": "@glow:" + LOOKS[k][1]} if mesh else None


def box(game, t):
    """[[x, y, z], [x, y, z]] the shape box of a model-less effect piece, or None (not one of the families, no pack, no shape)"""
    if not kind(t): return None
    base = t[:-4] if t.endswith("_MkS") else t
    if base in _seen: return _seen[base]
    if drawn(base):      # (the box of the mesh it is drawn with)
        lk = look(game, base)
        _seen[base] = vfxmesh.bounds(lk["mesh"]) if lk else None
        return _seen[base]
    out = None
    try:
        arc = sarc_read(game.read(f"Pack/Actor/{base}.pack.zs")[0])
        shapes = {n: d for n, d in arc.items() if n.startswith("Phive/ShapeParam/")}
        own = {n: d for n, d in shapes.items() if n.split("/")[-1].startswith(base + "__")
               or (kind(base) == "airwall" and n.split("/")[-1].startswith(base + "_Body_"))}      # (an invisible wall's own shape is <type>_Body_0; its parents' come along in the pack)
        # (a sensor is where the piece looks, not what it is: the fire-wall segment's GeneralSensor is 20 x 20 m round its 3.75 m fire. Left out when it
        # has a shape of its own besides; no other piece of these families has an own sensor shape, 2026-11-24)
        body = {n: d for n, d in own.items() if "Sensor" not in n.split("/")[-1]}
        if body: own = body
        lo, hi = [None] * 3, [None] * 3
        for d in (own or shapes).values():
            ac = byml.read(d)[1].get("AutoCalc") or {}
            mn, mx = ac.get("Min"), ac.get("Max")
            if not (mn and mx): continue
            for i, ax in enumerate("XYZ"):
                a, b = float(mn[ax]), float(mx[ax])
                lo[i] = a if lo[i] is None else min(lo[i], a)
                hi[i] = b if hi[i] is None else max(hi[i], b)
        if None not in lo and all(h > l for l, h in zip(lo, hi)): out = [[round(v, 3) for v in lo], [round(v, 3) for v in hi]]
    except Exception:      # (a pack the game does not have, or a shape file of another form: the piece stays a pin)
        out = None
    _seen[base] = out
    return out


# WHO AN INVISIBLE WALL STOPS (seen in testing, 2026-11-16: boxes Show invisible walls drew in Hyrule Field were not walls to Link, he walked
# through them). From the game's files: each air wall's body (its RigidBodyEntityParam: EnableLayerHitMask, EnableSubLayerHitMask) and its shape's MaterialPresets say
# what it stops. The big box at the Hyrule Field bridge is FldObj_AirWall_Horse_GenerateNavMesh: sub-layer mask HitOnlyHorse, a wall for Epona only. A body
# with no mask and a plain air wall material (FldObj_AirWall_Base, _All, _Common_Cube, the Land_*_Airwall_* boundaries) stops everyone, Link too ("all").
# Every wall is read so, never taken for a Link wall unread (a design decision, 2026-11-23; the audit of all
# 781 hidden types, side note hidden_boxes_audit.md): a door's push wall and a hole's lid are known by their own logic (ActorLogicPushAirWall*,
# ActorLogicAirWallHidingHoleCover), a sight blocker with no body by its sensor (EnemyPerceptionSightNoThrough). [files]
SUB_WHO = (("Horse", "horse"), ("Enemy", "enemy"), ("Dodongo", "enemy"), ("Poe", "enemy"), ("Gohma", "enemy"), ("Animal", "animal"), ("Cucco", "animal"),
           ("Npc", "npc"), ("Bomb", "bomb"), ("Hookshot", "hookshot"), ("RollingRock", "objects"))
LAYER_WHO = {"HitOnlyCharacterSight": "sight", "ObjectAndSmallObject": "objects", "HitOnlySmallObject": "objects", "HitOnlyCameraBody": "camera"}
# (Material_AirWall_HitBomb is the plain air wall's mask with bombs added: it stops everyone and bombs too, so "all". Filter_Player on an air wall lets Link
# through: the fishing pond's wall for the lure and line)
MATERIAL_WHO = (("Material_AirWall_ForCamera", "camera"), ("Material_AirWall_ForShop", "shop"), ("AirWallForClimb", "climb"),
                ("Material_AirWall_ForCrawlHole", "crawl"), ("HitOnly_Animal", "animal"), ("Filter_Player", "fishing"))
LOGIC_WHO = (("PushAirWall", "push"), ("HidingHoleCover", "lid"))      # (ActorLogicNodeRef words: the wall's own logic)
WHO_NAMES = {"link": "Link wall", "all": "Invisible wall", "push": "Push wall", "lid": "Hole lid", "horse": "Horse wall", "enemy": "Enemy wall",
             "animal": "Animal wall", "npc": "People wall", "bomb": "Bomb wall", "hookshot": "Hookshot wall", "objects": "Object wall", "sight": "Sight wall",
             "camera": "Camera wall", "shop": "Mini-game wall", "climb": "Climb stop", "crawl": "Crawl-hole plug", "fishing": "Fishing wall",
             "none": "Sensing zone", "other": "Wall"}
STOPS_LINK = ("link", "all")      # (the walls Show invisible walls draws with its main switch: they stop Link as he walks)
WALL_RE = re.compile(r"airwall", re.I)      # (the game's wall types: FldObj_AirWall_*, AirWallEnemy*, AirWall_*, PushAirWall_*, *_Airwall, Land_*_Airwall_*)
_who = {}


def is_wall(t):
    return bool(WALL_RE.search(str(t or "")))


def _body_who(layer, sub, mats):
    if layer == "HitOnlyPlayer": return "link"
    for word, who in SUB_WHO:
        if sub.startswith("HitOnly") and word in sub: return who
    if layer in LAYER_WHO: return LAYER_WHO[layer]
    for m, who in MATERIAL_WHO:
        if m in mats: return who
    return "all" if not layer and not sub else "other"      # (no mask: the air wall layer's own, which meets everyone; a mask not known here: "other")


def _logic(files, base):
    """the ActorLogicNodeRef of `base`'s ActorParam, or its nearest parent's in the pack ("" when none)"""
    from . import solid
    name, seen = "Actor/%s.engine__actor__ActorParam.bgyml" % base, set()
    while name in files and name not in seen:
        seen.add(name)
        ap = byml.read(files[name])[1]
        ref = (ap.get("Components") or {}).get("ActorLogicNodeRef")
        if ref: return str(ref)
        name = solid._key(ap.get("$parent") or "")
    return ""


def stops(game, t):
    """who an air wall stops, a WHO_NAMES key, from its own logic, bodies and shapes (cached): "link" when one body stops Link only, "all" when one stops
    everyone; "sight" for one with no body but a sight sensor; "none" for physics with nothing in it; "" when its files can't be read (never guessed)"""
    from . import solid
    base = t[:-4] if str(t).endswith("_MkS") else str(t)
    if base in _who: return _who[base]
    out, read, own = [], False, ""
    try:
        files = dict(sarc_read(game.read(f"Pack/Actor/{base}.pack.zs")[0]))
        logic = _logic(files, base)
        own = next((who for word, who in LOGIC_WHO if word in logic), "")
        ph = solid._physics(files, base)
        cs = solid._controller_set(files, ph[1].get("ControllerSetPath") or "") if ph else {}
        for n, f in cs.get("RigidBodyEntityNamePathAry", {}).items():
            e = solid._entity(files, f) if f and solid._key(f) in files else {}
            sp = cs.get("ShapeNamePathAry", {}).get(str(e.get("ShapeName") or n))
            mats = set()
            if sp and solid._key(sp) in files:
                s = byml.read(files[solid._key(sp)])[1]
                mats = {m for v in s.values() if isinstance(v, list) for x in v if isinstance(x, dict) for m in (x.get("MaterialPresets") or [])}
            out.append(_body_who(str(e.get("EnableLayerHitMask") or ""), str(e.get("EnableSubLayerHitMask") or ""), mats))
        if not out:
            for n, f in cs.get("RigidBodySensorNamePathAry", {}).items():
                e = solid._entity(files, f) if f and solid._key(f) in files else {}
                if str(e.get("LayerSensor") or "").startswith("EnemyPerceptionSight"): out.append("sight")
        read = True
    except Exception:
        pass
    _who[base] = own or (("none" if read else "") if not out else next((w for w in STOPS_LINK if w in out), out[0]))
    return _who[base]

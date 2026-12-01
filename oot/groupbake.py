"""A GROUP MEMBER'S COLLISION, BAKED AS THE GAME BAKES IT (2026-11-24; a reported bug: the falling ladder did not move at all).

Why: a ResidentMoveTo placement group (oot/movegroup.py) moves what the area's baked cells hold under it. Every solid member of all 59 of the game's groups has
its collision baked into the cell under it, in a compound of its own group [files]; the falling ladder (oot/falls.py) had a row and no baked shape, and did not
move (seen in the game). This bakes a member's collision into the cell the way the makers' tool did, so the group carries it.

WHAT THE GAME'S BAKE HOLDS FOR ONE GROUP MEMBER (read from the files 2026-11-24; tests/test_groupbake.py proves each line against the game's own cells):
- A COMPOUND of its own (`compound`): an embedded Havok tagfile part (TAG0: SDKV, DATA, TYPE, INDX/ITEM) holding an hknpCompoundShape with one
  hknpShapeInstance over the member's own mesh. The field names are the tagfile's own TYPE section (hknpCompoundShape: instances +0x38, simdTree +0x50,
  estimatedNumShapeKeys +0x70, isMutable +0x74, enableSAH3 +0x75, boundingRadius (hkHalf16, a float's top 16 bits) +0x76, aabb +0x78 (max x, y, z, min z,
  x, y), shapeTagCodecInfo +0xB0; hknpShapeInstance: rotation quaternion, translation, leafIdAndFlags, scale, shapeTag (the member's link), shape (a
  relative pointer)). DATA: the compound's head (0xC0), the instance (64 bytes), two hkcdSimdTree nodes (node 0 empty, its boxes Havok's own
  HK_REAL_MAX 0x7F7FFFEE; node 1 one leaf: the instance's box in lane 0), then the member's .bphsh DATA byte for byte. numShapeKeyBits is the
  instance count's bit length (all 17 compounds read); estimatedNumShapeKeys 1 << the mesh's key bits; the radius the mesh box's half diagonal rounded to
  the nearest hkHalf16 (all 5 single-section meshes; one of the two many-section ones (the Gerudo Training Ground's 16-section turning floor) is one
  step higher, unexplained); the instance's flags 0x60 + 2 when it is moved, + 4 when it is turned past 1e-3, + 8 when it is scaled (10,641
  instances), and its leaf (the SIMD node holding it, 1) in the bits above. The TYPE section is the game's own for a compound of one mesh, the same
  bytes in every such compound of the game, taken from one (`_reference`). 17 of the game's 20 group compounds of one mesh rebuild from the piece's
  .bphsh and its instance byte for byte, save the box's floats: the game worked them out in float32 and they differ by up to 2e-6 m (our ladder's
  instance is exactly the pivot, so its box is the mesh's own, exactly).
- The instance is the member RELATIVE TO THE GROUP'S PIVOT (the group's own Trans and Rot): rotation Rp^T Ra, translation Rp^T (ta - tp), the member's
  scale (Deku Tree, Gohma, Forest and Fire Temple, to about 1e-7).
- Part 0's TABLE A gets an entry (GroupID, group number, layer, 0) after the area's own still batches and the groups before it; the compound part sits at
  the same place among the parts (part 11 on: table A's compounds, then table B's).
- A LINK (part 4, 20 bytes a link, padded to 16 bytes): (its number, word, row, its index in its compound, first and count of its material runs). Links
  run in row order; the instance's shapeTag and the row's first and last shape are the link's number. The word: byte 0 is 1 for a sensor-layer batch
  (table B), byte 1 the body's entity layer, byte 2 its sub-layer, byte 3 its controller's BakedBehaviorType (Body 0, StaticBody 1; PhiveConfig).
- MATERIAL RUNS (parts 5 and 6, 16 bytes an entry): part 5 is the .bphsh's material table as it is; part 6 its filter table with each "all" half
  (0xFFFFFFFFFFFFFFFF) given the body's own mask: the first half its EnableLayerHitMask (PhiveConfig LayerHitMaskEntityCollection; "Default"
  0x3FFFFF when it names none; the moving ladder's FilterGroundAndWater is 0x34BC1F), the second the sub-layer mask "Default" 0x07FFFFFFEEFFFFFF.
  The table holds one run a shape of the baker's, in the order links first use them: 191 of 198 cells read (23,242 links) follow "one run per
  (compound, shape)"; the rest show one shape shared by several compounds (Kakariko's two group shutters, the Water Temple's group boxes, the Fire
  Temple's A12 to A16), so a member whose type already has a run of the same bytes in the cell shares it (`add` `share`).
- COUNTS (part 0 +0xC000): [0] table A instances, [2] table A entries, [5] links, [6] and [7] material entries.
- The parts lie back to back after the head's two tables of 160 (starts at 0x0C, sizes at 0x28C); nothing else in the file names a size.
- MEMORY (`COMPOUND_MEMORY`). The game loads a cell into the memory its size table gives it, and the cell's reader makes objects of its own
  there: for each compound a 0x80-byte holder and its tagfile's load, two arrays of 8 bytes a compound (program: the reader 0x98d1d0).
  So a cell's entry is its bytes plus a margin set by what it holds [files, the game's table, all 1,772 cells]: cells with the same water
  boxes, extra meshes and group arrays and one compound more differ by 288, 296 or 320 bytes (30 pairs; 123 pairs further apart give 288
  to 320 a compound), whatever the compound's size or instances (rows, links and bytes change nothing beyond the bytes). The size table
  script raises a changed file's entry only by its growth, so each compound added here gets 320 more (size_extra.json). Without it the
  game ran out (seen in a test level, 2026-11-24): the Graveyard's water boxes, the reader's last objects, got no shape and the game
  crashed reading it (thread ModuleSystemWorker5, the water box loop 0x6eb220 calling 0x395840).

WHAT IT TAKES: a member whose collision is ONE mesh (a ShapeParam with one PhshMesh, the three Toolbox ladders among them) on a layer the game bakes
(PhiveConfig LayerEntityIsIncludeStaticCompoundCollection), with one controller. Others raise Unbakeable with the reason.
Not seen in the game: whether the moving ladder now moves."""
import struct
import threading

import numpy as np

from . import byml
from .files import sarc_read

STARTS, SIZES = 0x0C, 0x28C
NPARTS = 160
FIRST_COMPOUND = 11            # (part 11 on: table A's compounds, then table B's)
COUNTS = 0xC000
TABLE_A, TABLE_B, TABLE_LEN = 0x0, 0x6000, 0x6000
ENTRY = struct.Struct("<HBBH")
EMPTY_ENTRY = bytes.fromhex("000000ffff00")
LINK = struct.Struct("<IIHHII")
ROW = struct.Struct("<iiQIIII")
ALL = 0xFFFFFFFFFFFFFFFF
HK_REAL_MAX = struct.unpack("<f", bytes.fromhex("eeff7f7f"))[0]      # (Havok's 3.40282e38f: the empty SIMD lanes of every compound read)
TURNED = 1e-3                  # (a rotation further than this from none sets the instance's rotation flag: off up to 1.7e-4, on from 7.3e-4 in 10,641 instances)
REFERENCE = "Phive/StaticCompoundBody/InsideTheDekuTree/InsideTheDekuTree.Nin_Ounce_NVN2.bphsc.zs"      # (a cell with the game's compound of one mesh)
MESH_TYPES = ("hknpMeshShape", "hknpMeshShape::ShapeTagTableEntry", "hkcdSimdTreeNamespace::Node", "hknpMeshShape::GeometrySection",
              "hknpAabb8TreeNode", "hknpMeshShape::GeometrySection::Primitive", "hkUint8")
LINKS_MAX = 0xFFFF             # (the instance's shapeTag is 16 bits)
COMPOUND_MEMORY = 320          # (the memory a cell needs beyond its bytes for each compound added: MEMORY)

_lock = threading.Lock()
_ref, _cfg, _bodies, _shared = {}, {}, {}, {}
SHARED_PACKS = ("Pack/ResidentCommon.pack.zs",)      # (where a resource ref is looked for after the actor's own pack: tasks/GAME_MAP.md "Resource refs")


class Unbakeable(ValueError):
    """a member the bake cannot take, with the reason in plain words"""


# ---------------------------------------------------------------------------------------------------------------- the tagfile
def _sections(d, start, end):
    out, o = [], start
    while o < end:
        size = struct.unpack_from(">I", d, o)[0] & 0x3FFFFFFF
        if size < 8: break
        out.append((d[o + 4:o + 8], o + 8, o + size))
        o += size
    return out


def _top(d, base):
    size = struct.unpack_from(">I", d, base)[0] & 0x3FFFFFFF
    if d[base + 4:base + 8] != b"TAG0": raise ValueError("not a TAG0")
    return {t: (s, e) for t, s, e in _sections(d, base + 8, base + size)}


def _items(d, base):
    """[(type name, offset in DATA, count, flag word)] of a TAG0's ITEM list, the empty first entry left out"""
    from .phive import tagfile
    top = _top(d, base)
    s0, e0 = {t: (s, e) for t, s, e in _sections(d, *top[b"INDX"])}[b"ITEM"]
    _, items, _ = tagfile(d, base)
    return [(n, o, c, struct.unpack_from("<I", d, at)[0]) for (n, o, c), at in zip(items, range(s0 + 12, e0, 12))]


def _reference(game):
    """the game's own pieces of a compound of one mesh: SDKV, TYPE, the section heads' flag bits and each type's ITEM flag word (once a game folder)"""
    with _lock:
        if game.romfs in _ref: return _ref[game.romfs]
    d = game.read(REFERENCE)[0]
    st, sz = parts(d)
    for i in range(FIRST_COMPOUND, NPARTS):
        if not sz[i] or d[st[i] + 4:st[i] + 8] != b"TAG0": continue
        it = _items(d, st[i])
        if [x[0] for x in it[:4]] != ["hknpCompoundShape", it[1][0], "hkcdSimdTreeNamespace::Node", "hknpMeshShape"] or it[1][2] != 1: continue
        if any(x[0] not in MESH_TYPES for x in it[4:]): continue
        top = _top(d, st[i])
        sub = {t: (s, e) for t, s, e in _sections(d, *top[b"INDX"])}
        head = lambda s: struct.unpack_from(">I", d, s - 8)[0] & 0xC0000000
        ref = {"sdkv": bytes(d[top[b"SDKV"][0] - 8:top[b"SDKV"][1]]), "type": bytes(d[top[b"TYPE"][0] - 8:top[b"TYPE"][1]]),
               "flag": {n: f for n, o, c, f in it}, "element": it[1][0],
               "bits": {"tag0": struct.unpack_from(">I", d, st[i])[0] & 0xC0000000, "data": head(top[b"DATA"][0]), "indx": head(top[b"INDX"][0]), "item": head(sub[b"ITEM"][0])}}
        with _lock: _ref[game.romfs] = ref
        return ref
    raise ValueError("the game's cell %s has no compound of one mesh to take the compound's type section from" % REFERENCE)


# ---------------------------------------------------------------------------------------------------------------- the compound
def _half(x):
    """an hkHalf16 (a float's top 16 bits), rounded to the nearest (even)"""
    u = struct.unpack("<I", struct.pack("<f", x))[0]
    return ((u + 0x7FFF + ((u >> 16) & 1)) >> 16) & 0xFFFF


def _mesh_box(m):
    """(lo, hi) float32 of a mesh's DATA: the union of its top tree's root node's lanes in use"""
    at = 0x68 + struct.unpack_from("<q", m, 0x68)[0]
    root = struct.unpack_from("<I", m, 0x78)[0]
    box = np.frombuffer(m, "<f4", 24, at + 128 * root).reshape(6, 4)
    use = box[0] <= box[1]
    if not use.any(): raise Unbakeable("its collision mesh is empty")
    return (np.array([box[0][use].min(), box[2][use].min(), box[4][use].min()], np.float32),
            np.array([box[1][use].max(), box[3][use].max(), box[5][use].max()], np.float32))


def _quat_rot(q):
    x, y, z, w = [float(v) for v in q]
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def compound(game, mesh, q, t, s, tag):
    """the cell part (bytes, padded to 16) of a compound of one instance of the mesh (a .bphsh's bytes) at rotation `q` (x, y, z, w), translation `t`,
    scale `s`, its shapeTag `tag` (the member's link)"""
    ref = _reference(game)
    mtop = _top(mesh, 0x30)
    m = bytes(mesh[mtop[b"DATA"][0]:mtop[b"DATA"][1]])
    mitems = _items(mesh, 0x30)
    if not mitems or mitems[0][0] != "hknpMeshShape": raise Unbakeable("its collision is not a mesh")
    if any(n not in ref["flag"] for n, o, c, f in mitems): raise Unbakeable("its collision mesh holds parts the game's group bake has no example of")
    lo, hi = _mesh_box(m)
    R = _quat_rot(q)
    corners = np.array([[a, b, c] for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])], np.float64) * np.asarray(s, np.float64)
    P = corners @ R.T + np.asarray(t, np.float64)
    clo, chi = P.min(0).astype(np.float32), P.max(0).astype(np.float32)
    h = bytearray(0x200)
    struct.pack_into("<BBH", h, 0x18, 9, 2, 0)                                   # (hknpShape: type 9 (compound), dispatch 2, flags 0)
    h[0x1C] = 1                                                                  # (numShapeKeyBits: one instance)
    struct.pack_into("<qiiiI", h, 0x38, 0xC0 - 0x38, 1, 0, -1, 1)               # (instances: at 0xC0, one; firstFree -1, numAllocated 1)
    struct.pack_into("<qiiIIIB", h, 0x50, 0x100 - 0x50, 2, 0, 1, 0, 0, 1)       # (simdTree: nodes at 0x100, two; root 1; compact)
    struct.pack_into("<i", h, 0x70, 1 << m[0x1C])                                # (estimatedNumShapeKeys)
    h[0x74], h[0x75] = 1, 1                                                      # (isMutable, enableSAH3)
    struct.pack_into("<H", h, 0x76, _half(float(np.linalg.norm((hi - lo).astype(np.float64)) / 2)))
    struct.pack_into("<6f", h, 0x78, chi[0], chi[1], chi[2], clo[2], clo[0], clo[1])
    struct.pack_into("<I", h, 0xB0, 0xFFFFFFFF)                                  # (shapeTagCodecInfo)
    fl = 0x60 | (2 if any(float(v) != 0 for v in t) else 0) | (4 if abs(R - np.eye(3)).max() > TURNED else 0) | (8 if any(float(v) != 1 for v in s) else 0)
    struct.pack_into("<4f3fI3fHHq", h, 0xC0, *[float(v) for v in q], *[float(v) for v in t], fl | (1 << 8), *[float(v) for v in s], tag, 0xFFFF, 0x200 - 0xF0)
    e = np.empty((6, 4), np.float64)
    e[0::2], e[1::2] = HK_REAL_MAX, -HK_REAL_MAX
    h[0x100:0x160] = e.astype("<f4").tobytes()
    e[:, 0] = [clo[0], chi[0], clo[1], chi[1], clo[2], chi[2]]
    h[0x180:0x1E0] = e.astype("<f4").tobytes()
    struct.pack_into("<4I", h, 0x1E0, 0, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF)     # (node 1: one leaf, the instance)
    struct.pack_into("<4xBBBBII", h, 0x1F0, 1, 1, 0, 0, 0, 1)                    # (flags leaf, depth 1, parent 0, one leaf)
    data = bytes(h) + m
    fl_of = ref["flag"]
    R_ = [(0, 0, 0), (fl_of["hknpCompoundShape"], 0, 1), (fl_of[ref["element"]], 0xC0, 1), (fl_of["hkcdSimdTreeNamespace::Node"], 0x100, 2)]
    R_ += [(fl_of[n], o + 0x200, c) for n, o, c, f in mitems]
    bits = ref["bits"]
    sect = lambda tag_, body, b: struct.pack(">I", b | (len(body) + 8)) + tag_ + body
    indx = sect(b"ITEM", b"".join(struct.pack("<III", *r) for r in R_), bits["item"])
    body = ref["sdkv"] + sect(b"DATA", data, bits["data"]) + ref["type"] + sect(b"INDX", indx, bits["indx"])
    out = struct.pack(">I", bits["tag0"] | (len(body) + 8)) + b"TAG0" + body
    return out + bytes(-len(out) % 16)


def relative(pivot, rot, translate, rotate, scale):
    """(q, t, s) of a member at (`translate`, `rotate`, `scale`) in its group whose pivot is (`pivot`, `rot`) (radians, as the layout's)"""
    from .bfres import _quat
    from .cut import rot as rmat
    Rp, Ra = rmat(rot), rmat(rotate)
    M = Rp.T @ Ra
    q = (0.0, 0.0, 0.0, 1.0) if np.allclose(M, np.eye(3), rtol=0, atol=1e-12) else tuple(float(v) for v in _quat(M))
    t = Rp.T @ (np.asarray(translate, np.float64) - np.asarray(pivot, np.float64))
    t = tuple(0.0 if abs(v) < 1e-9 else float(v) for v in t)
    if scale is None: s = (1.0, 1.0, 1.0)
    elif isinstance(scale, (list, tuple)): s = tuple(float(v) for v in scale)
    else: s = (float(scale),) * 3
    return q, t, s


# ---------------------------------------------------------------------------------------------------------------- the member's body
def _config(game):
    with _lock:
        if game.romfs in _cfg: return _cfg[game.romfs]
    root = byml.read(sarc_read(game.read("Pack/Bootup.Nin_Ounce_NVN2.pack.zs")[0])["Phive/Config/PhiveConfig.byml"])[1]
    c = {"layers": [str(x) for x in root["LayerEntityCollection"]], "baked_layer": [bool(x) for x in root["LayerEntityIsIncludeStaticCompoundCollection"]],
         "subs": [str(x) for x in root["SubLayerEntityCollection"]],
         "hit": {str(e["ComponentName"]): int(e["MaskValue"]) for e in root["LayerHitMaskEntityCollection"]},
         "subhit": {str(e["ComponentName"]): int(e["MaskValue"]) for e in root["SubLayerHitMaskEntityCollection"]},
         "bbt": dict(zip(map(str, root["RigidBodyControllerNameEntityCollection"]), map(int, root["RigidBodyControllerNameEntityBakedBehaviorTypeCollection"])))}
    with _lock: _cfg[game.romfs] = c
    return c


def _name(ref):
    """a pack file's name from the way a param names it ("Work/Phive/X.gyml", "?Phive/X.bgyml")"""
    w = str(ref or "").lstrip("?")
    if w.startswith("Work/"): w = w[len("Work/"):]
    return w[:-len(".gyml")] + ".bgyml" if w.endswith(".gyml") else w


def _file(game, files, name):
    """a resource's bytes: the actor's pack, then the shared packs, then the loose romfs (tasks/GAME_MAP.md "Resource refs"); None if nowhere"""
    if not name: return None
    if name in files: return files[name]
    with _lock: sh = _shared.get(game.romfs)
    if sh is None:
        sh = {}
        for p in SHARED_PACKS:
            try: sh.update(sarc_read(game.read(p)[0]))
            except OSError: pass
        with _lock: _shared[game.romfs] = sh
    if name in sh: return sh[name]
    for rel in (name, name + ".zs"):
        try: return game.read(rel)[0]
        except OSError: pass
    return None


def _chain(game, files, name):
    """a BYML param folded over its `$parent` chain (the child's keys win; a list is the child's own when it has one)"""
    out, seen = {}, set()
    while name and name not in seen:
        seen.add(name)
        raw = _file(game, files, name)
        if raw is None: break
        d = byml.read(raw)[1]
        if not isinstance(d, dict): break
        for k, v in d.items():
            if k != "$parent" and k not in out: out[k] = v
        name = _name(d.get("$parent"))
    return out


def _pack(game, t):
    """the type's pack files: the editor's solid copy (_MkS) as oot/solid.py writes it, its stand-in copy (_MkG) as oot/standin.py does, else the game's"""
    from . import solid, standin
    if t.endswith(solid.SUFFIX):
        return dict(sarc_read(solid.clone_pack(game, solid.base_of(t))["data"]))
    if t.endswith(standin.SUFFIX):
        return dict(sarc_read(standin.clone_pack(game, standin.base_of(t))["data"]))
    try: return dict(sarc_read(game.read(f"Pack/Actor/{t}.pack.zs")[0]))
    except (OSError, ValueError, KeyError): raise Unbakeable(f"{t} has no pack in the game")


def body(game, t):
    """what the bake needs of a member of type `t`: {mesh (the .bphsh's bytes), layer, sub, bbt, word, p5, p6 (bytes)}; once a game folder and type.
    Raises Unbakeable"""
    key = (game.romfs, t)
    with _lock:
        if key in _bodies:
            v = _bodies[key]
            if isinstance(v, Unbakeable): raise v
            return v
    try: v = _body(game, t)
    except Unbakeable as e: v = e
    with _lock: _bodies[key] = v
    if isinstance(v, Unbakeable): raise v
    return v


def _body(game, t):
    cfg = _config(game)
    files = _pack(game, t)
    ap = _chain(game, files, f"Actor/{t}.engine__actor__ActorParam.bgyml")
    pref = (ap.get("Components") or {}).get("PhysicsRef")
    if not pref: raise Unbakeable("it has no collision")
    ph = _chain(game, files, _name(pref))
    cs = _chain(game, files, _name(ph.get("ControllerSetPath"))) if ph.get("ControllerSetPath") else {}
    ctl = [str(e.get("Name")) for e in cs.get("ControllerEntityNamePathAry") or [] if isinstance(e, dict) and e.get("Name")]
    if len(ctl) != 1 or ctl[0] not in cfg["bbt"]: raise Unbakeable("it has %d physics controllers; the bake takes one" % len(ctl))
    ents = [e for e in cs.get("RigidBodyEntityNamePathAry") or [] if isinstance(e, dict)]
    if len(ents) != 1: raise Unbakeable("it has %d bodies; the bake takes one" % len(ents))
    ent = _chain(game, files, _name(ents[0].get("FilePath")))
    name = str(ent.get("ShapeName") or ents[0].get("Name") or "Physical")      # (the body's own shape; a shape for a sensor (the Deku floor's Tgt box) is not in the group's bake [files])
    shapes = [e for e in cs.get("ShapeNamePathAry") or [] if isinstance(e, dict) and str(e.get("Name")) == name]
    if len(shapes) != 1: raise Unbakeable("its body's shape %s is not found" % name)
    sp = _chain(game, files, _name(shapes[0].get("FilePath")))
    kinds = [k for k in ("Box", "Sphere", "Capsule", "Cylinder", "Polytope", "Prism", "HeightField", "Cone") if sp.get(k)]
    meshes = [x for x in sp.get("PhshMesh") or [] if isinstance(x, dict)]
    if kinds or len(meshes) != 1: raise Unbakeable("its collision is not one mesh")
    path = _name(meshes[0].get("PhshMeshPath"))
    if not path.endswith(".phsh"): raise Unbakeable("its collision mesh is not named as the game names one")
    try: mesh = game.read(path[:-len(".phsh")] + ".Nin_Ounce_NVN2.bphsh.zs")[0]
    except OSError: raise Unbakeable("its collision mesh %s is not in the game" % path)
    lname = str(ent.get("LayerEntity") or "")
    if lname not in cfg["layers"]: raise Unbakeable("its body's layer %r is not one the game knows" % lname)
    layer = cfg["layers"].index(lname)
    if not cfg["baked_layer"][layer]: raise Unbakeable("its body's layer %s is not one the game bakes" % lname)
    sname = str(ent.get("SubLayerEntity") or "Unspecified")
    if sname != "Unspecified": raise Unbakeable("its body's sub-layer is %s; the bake is proven only for bodies with none" % sname)
    hit = cfg["hit"].get(str(ent.get("EnableLayerHitMask") or "Default"))
    subhit = cfg["subhit"].get("Default")
    if hit is None or subhit is None: raise Unbakeable("its body's hit mask is not one the game knows")
    mt, ft, _end, _x, ms, fs = struct.unpack_from("<6I", mesh, 0x10)
    if ms != fs or ms % 16 or not ms: raise Unbakeable("its collision mesh's material tables are not as read")
    p5 = bytes(mesh[mt:mt + ms])
    p6 = bytearray()
    for k in range(ms // 16):
        a, b = struct.unpack_from("<QQ", mesh, ft + 16 * k)
        p6 += struct.pack("<QQ", a & hit, b & subhit)
    bbt = cfg["bbt"][ctl[0]]
    return {"type": t, "mesh": bytes(mesh), "layer": layer, "bbt": bbt, "word": (layer << 8) | (bbt << 24), "p5": p5, "p6": bytes(p6)}


# ---------------------------------------------------------------------------------------------------------------- the cell
def parts(d):
    return list(struct.unpack_from("<160I", d, STARTS)), list(struct.unpack_from("<160I", d, SIZES))


def _assemble(d, chunks):
    """the cell from its head and its parts' bytes (`chunks`: 160 entries, None for a part not in use), back to back"""
    st, _ = parts(d)
    head = bytearray(d[:st[0]])
    out, at = [], st[0]
    for i, c in enumerate(chunks):
        if c is None:
            struct.pack_into("<I", head, STARTS + 4 * i, 0)
            struct.pack_into("<I", head, SIZES + 4 * i, 0)
            continue
        struct.pack_into("<I", head, STARTS + 4 * i, at)
        struct.pack_into("<I", head, SIZES + 4 * i, len(c))
        out.append(c)
        at += len(c)
    return bytes(head) + b"".join(out)


def _chunks(d):
    st, sz = parts(d)
    used = max(i for i in range(NPARTS) if st[i] or sz[i])
    return [bytes(d[st[i]:st[i] + sz[i]]) if i <= used else None for i in range(NPARTS)]


def add(game, d, row, gid, gnum, b, q, t, s, share=None):
    """the cell `d` with the member of row index `row` (a row already in the cell, its group (`gid`, `gnum`) given, no shape yet) baked under its group:
    its compound, table A entry, link, material runs and counts (see the module doc). `b`: body(); (q, t, s) relative to the group's pivot (`relative`);
    `share`: the first entry of a run of the same type and bytes to share, or None for a run of its own"""
    from .phive import tagfile
    ch = _chunks(d)
    p0 = bytearray(ch[0])
    cnt = list(struct.unpack_from("<18I", p0, COUNTS))
    na, nb = cnt[2], cnt[3]
    A = [ENTRY.unpack_from(p0, TABLE_A + 6 * k) for k in range(na)]
    comp = [i for i in range(FIRST_COMPOUND, NPARTS) if ch[i] is not None and ch[i][4:8] == b"TAG0"]
    if comp != list(range(FIRST_COMPOUND, FIRST_COMPOUND + na + nb)): raise ValueError("the cell's compounds are not as read")
    rows = [list(ROW.unpack_from(ch[1], ROW.size * j)) for j in range(len(ch[1]) // ROW.size)]
    if rows[row][0] != -1 or rows[row][4] != gid or rows[row][5] != gnum: raise ValueError("the member's row is not an unbaked row of its group")
    nl = cnt[5]
    if len(ch[4]) < LINK.size * nl: raise ValueError("the cell's links are not as read")
    if nl + 1 > LINKS_MAX: raise Unbakeable("the cell holds the most shapes it can")
    links = [list(LINK.unpack_from(ch[4], LINK.size * k)) for k in range(nl)]
    k = 1 + max([r[1] for r in rows[:row] if r[0] >= 0] or [-1])                 # (links run in row order)
    # renumber the links from k on: their own numbers, their rows' first and last, every instance's shapeTag (none when the member's row is the last
    # with a link, as every row the build adds is)
    for e in links:
        if e[0] >= k: e[0] += 1
    for r in rows:
        if r[0] >= k: r[0] += 1
        if r[1] >= k: r[1] += 1
    for i in (comp if k < nl else ()):      # (the compound's own instances: its first instance array, as oot/baked.py reads them; a compound inside it numbers no links)
        D, its, _by = tagfile(ch[i], 0)
        c = bytearray(ch[i])
        first = next(((off, n) for name, off, n in its if "FreeListArrayElement" in name), None)
        if first is None: continue
        for j in range(first[1]):
            at = D + first[0] + 64 * j + 0x2C
            v = struct.unpack_from("<H", c, at)[0]
            if k <= v < 0xFFFF: struct.pack_into("<H", c, at, v + 1)
        ch[i] = bytes(c)
    # the material runs: one a shape, in the order the links first use them; the new link's own run, or the one it shares
    P5 = [bytes(ch[5][16 * j:16 * j + 16]) for j in range(len(ch[5]) // 16)]
    P6 = [bytes(ch[6][16 * j:16 * j + 16]) for j in range(len(ch[6]) // 16)]
    n_new = len(b["p5"]) // 16
    order = [("old", e[4], e[5]) for e in links[:k]] + [("new" if share is None else "old", share if share is not None else -1, n_new)] + [("old", e[4], e[5]) for e in links[k:]]
    where, t5, t6 = {}, [], []
    starts = []
    for kind, st0, n in order:
        if (kind, st0, n) not in where:
            where[(kind, st0, n)] = len(t5)
            if kind == "old": t5 += P5[st0:st0 + n]; t6 += P6[st0:st0 + n]
            else: t5 += [b["p5"][16 * j:16 * j + 16] for j in range(n)]; t6 += [b["p6"][16 * j:16 * j + 16] for j in range(n)]
        starts.append(where[(kind, st0, n)])
    links = links[:k] + [[k, b["word"], row, 0, 0, n_new]] + links[k:]
    for e, s0 in zip(links, starts): e[4] = s0
    rows[row][0] = rows[row][1] = k
    # table A: after the still batches and the groups up to this one; the compound part at the same place
    pos = sum(1 for e in A if e[1] == 0 or e[1] <= gnum)
    A.insert(pos, (gid, gnum, b["layer"], 0))
    tab = b"".join(ENTRY.pack(*e) for e in A)
    p0[TABLE_A:TABLE_A + TABLE_LEN] = tab + EMPTY_ENTRY * ((TABLE_LEN - len(tab)) // 6)
    cnt[0] += 1; cnt[2] += 1; cnt[5] += 1; cnt[6] = cnt[7] = len(t5)
    struct.pack_into("<18I", p0, COUNTS, *cnt)
    ch[0] = bytes(p0)
    ch[1] = b"".join(ROW.pack(*r) for r in rows)
    l4 = b"".join(LINK.pack(*e) for e in links)
    ch[4] = l4 + bytes(-len(l4) % 16)
    ch[5], ch[6] = b"".join(t5), b"".join(t6)
    new = compound(game, b["mesh"], q, t, s, k)
    at = FIRST_COMPOUND + pos
    if ch[NPARTS - 1] is not None: raise ValueError("the cell has no room for another part")
    ch = ch[:at] + [new] + ch[at:NPARTS - 1]
    return _assemble(d, ch)


def share_of(d, b, types_of_rows):
    """the first entry of a run the cell already holds for the type `b` was read for, with the same bytes (the game shares one shape's run between its
    compounds), or None. `types_of_rows`: {row index: actor type} of the cell's rows"""
    st, sz = parts(d)
    nl = struct.unpack_from("<I", d, st[0] + COUNTS + 20)[0]
    rows = [ROW.unpack_from(d, st[1] + ROW.size * j) for j in range(sz[1] // ROW.size)]
    n = len(b["p5"]) // 16
    for k in range(nl):
        e = LINK.unpack_from(d, st[4] + LINK.size * k)
        if e[5] != n or types_of_rows.get(e[2]) != b["type"]: continue
        if d[st[5] + 16 * e[4]:st[5] + 16 * (e[4] + n)] == b["p5"] and d[st[6] + 16 * e[4]:st[6] + 16 * (e[4] + n)] == b["p6"]: return e[4]
    return None

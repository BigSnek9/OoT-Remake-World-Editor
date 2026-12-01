"""WHAT GOES INTO AN AREA'S WALK MAP: the makers' generator's input, read from the area's own files (tasks/WALKMAP.md "Our generator").

Nothing here is improvised (a design decision, 2026-11-20): it follows the game's rules and never breaks vanilla. Each rule here was
measured on the game's own maps (tasks/walkmap/inputs.md, 75 single-set maps) or read from the program (tasks/walkmap/program.md); the
note at each rule says which.

THE CELLS. A set's collision is its `.bphsc` cells (`Phive/StaticCompoundBody/<area>/<set>_X*_Z*`). Each holds:
- the GROUND: embedded hknpMeshShape files (oot/phive.py `shapes`), each with its own material table;
- the PIECES: compound shapes whose instances (64 bytes: quaternion, translate, scale, u16 link at +0x2C, a relative pointer to the shape at
  +0x30) point at meshes, boxes, convex hulls, cylinders, capsules or ANOTHER COMPOUND. A compound's instances: a relative view at +0x38,
  their count at +0x40. A compound inside a compound (53 in Dodongo's Cavern X0_Z0 alone: a gate's frame of three boxes ...) places its own
  instances inside its parent's, and they carry link 0xFFFF: the parent's link is theirs. (oot/baked.py and the study's cell reader read the
  top compounds only: found 2026-11-23.)
- the LINK TABLE (part 4, 20 bytes a link: u32 k, u32 filter word, u16 piece row, u16 its number, u16 first material, u16 0, u32 materials),
  the cell's MATERIAL TABLE (part 5, 16 bytes: u32 surface kind, u32 sub-kind, u64 user shape tag flags) and the PIECE LIST (part 1, a row's
  u64 at +8 is the level actor's Hash). A mesh triangle's material is the link's first material + the mesh's own local tag.
- The FILTER WORD (inputs.md "How a cell's collision is laid out"): byte 0 bit 0 = a sensor, byte 1 = the layer (LayerEntityCollection, or
  LayerSensorCollection for a sensor), byte 3 = the body's controller's BakedBehaviorType.

THE RULES (inputs.md "Which collision makes floor", "Which collision blocks"; measured over 75 maps, each a few thousand points or more):
- WALKABLE (floor, and solid): the ground mesh; pieces on the GroundHighRes, GroundHighResSmooth and GroundHighResRough layers. These are the
  only layers that make floor (ground mesh 75.6 %, GroundHighRes 50.0 % of exclusive points, as plain floor scores; every other kind ~0 %).
- CUTTING ONLY (solid, never floor): a body under a pack controller whose name holds "Cutting" (StaticCutting, StaticCuttingBody,
  StaticCuttingStaticBody: every testable enemy and player air wall under one is a hole in the map, tagged or not; the `.bphsc` does not say
  which controller made a body, so the makers' tool read the actors, as this does); a face tagged DontGenerateNavMesh (0 of 57,597 points
  are floor). Whether a DontGenerateNavMesh face on an ordinary solid piece also cuts was not tested (inputs.md): it is taken as solid, as
  everything on a floor layer is, until tasks/walkmap/clipping.md says how the program feeds tags in (open).
- LEFT OUT: IgnoredByNavMesh faces (0.1 % floor, and the volumes keep their map inside: 75-100 %); the GroundObject layer (switchable and
  moving things: 0.9 %); sensors; AirWall material under any other controller (the `_GenerateNavMesh` walls: 86-100 % map inside); every
  other layer (none of them makes floor in the study; GroundStaticTree and LowTree were not measured: open); an actor whose pack carries a
  NavMeshObjectRef (the game cuts it while playing: runtime.md "cut test"); a piece the build took out of the world (oot/baked.py
  `drop_bodies` puts its body 30 km down).
- A StaticCutting SENSOR paints instead (ForbidHorseToEnterAreaBox: material 7 exactly inside it, file.md): kept as a painter, not solid.
"""
import struct

import numpy as np

from . import byml, phive
from .files import sarc_read

WALK, CUT = 1, 2      # (what a triangle is to the generator: floor that also blocks what is under it, or only blocks)
GONE_Y = -10000.0      # (a piece's body this far down was taken out of the world by the build: oot/baked.py drop_bodies, FAR)
SC = "Phive/StaticCompoundBody/"
FLOOR_LAYERS = ("GroundHighRes", "GroundHighResSmooth", "GroundHighResRough")
# PAINTERS: what each paints, measured (file.md "Face data": Kakariko child's 9,544 material-7 faces are exactly the union of its two boxes, cut
# along their sides; Hyrule Field's patches sit on its 14). The box's own material is AirWall / HorseReturnToSafePos and no config table maps it
# to a walk map material: the makers' tool knew it by the actor (tasks/walkmap/clipping.md: the tag and layer mapping is the makers' own code,
# not in the program).
PAINT = {"ForbidHorseToEnterAreaBox": "ForbidHorseToEnter"}
SHARED_PACKS = ("Pack/ResidentCommon.pack.zs",)      # (where a resource ref is looked for after the actor's own pack: tasks/GAME_MAP.md "Resource refs")
MESH, BOX, CONVEX, CYLINDER, CAPSULE, COMPOUND = 7, 5, 0, 3, 2, 9      # (hknp shape type, the byte at +0x18 of a shape; named from the tag files' items, Dodongo's Cavern)

_cfg, _packs, _ctrl = {}, {}, {}


class Config:
    """the physics config's names the rules use (Pack/Bootup > Phive/Config/PhiveConfig.byml: tasks/atlas/physics.md "Config")"""

    def __init__(self, root):
        self.layers = [str(x) for x in root["LayerEntityCollection"]]
        self.sensor_layers = [str(x) for x in root["LayerSensorCollection"]]
        self.materials = [str(m["ComponentName"]) for m in root["MaterialCollection"]]
        tags = {str(e["ComponentName"]): int(e["MaskValue"]) for e in root["UserShapeTagMaskCollection"]}
        self.dgn, self.ign = tags["DontGenerateNavMesh"], tags["IgnoredByNavMesh"]
        self.baked = dict(zip(map(str, root["RigidBodyControllerNameEntityCollection"]), map(int, root["RigidBodyControllerNameEntityBakedBehaviorTypeCollection"])))
        self.floor = {self.layers.index(n) for n in FLOOR_LAYERS}
        self.ground_object = self.layers.index("GroundObject")
        self.air_wall = self.materials.index("AirWall")
        self.nav_materials = [str(x) for x in root["NavMeshMaterialCollection"]]
        self.user_tags = [str(x) for x in root["NavMeshUserTagCollection"]]


def config(game):
    if game.romfs not in _cfg:
        boot = sarc_read(game.read("Pack/Bootup.Nin_Ounce_NVN2.pack.zs")[0])
        _cfg[game.romfs] = Config(byml.read(boot["Phive/Config/PhiveConfig.byml"])[1])
    return _cfg[game.romfs]


# ------------------------------------------------------------------------------------------------------------ an actor's pack
def _key(ref):
    """a pack file's name from the way a param names it ("Work/Phive/X.gyml", "?Phive/X.bgyml")"""
    w = str(ref or "").lstrip("?")
    if w.startswith("Work/"): w = w[len("Work/"):]
    return w[:-len(".gyml")] + ".bgyml" if w.endswith(".gyml") else w


def _shared(game):
    k = (game.romfs, "shared")
    if k not in _packs:
        out = {}
        for p in SHARED_PACKS:
            try: out.update(sarc_read(game.read(p)[0]))
            except OSError: pass
        _packs[k] = out
    return _packs[k]


def _file(game, files, name):
    """a resource's bytes: the actor's pack, then the shared packs, then the loose romfs (tasks/GAME_MAP.md "Resource refs"); None if nowhere"""
    if not name: return None
    if name in files: return files[name]
    sh = _shared(game)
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
        name = _key(d.get("$parent"))
    return out


def controllers(game, actor):
    """(the names of the pack's physics controllers with their BakedBehaviorType [(name, type)], whether it carries a NavMeshObjectRef) of an
    actor type; ((), False) when it has no pack or no physics. Read once a type (a few ms a pack)."""
    k = (game.romfs, actor)
    if k in _ctrl: return _ctrl[k]
    res = ((), False)
    try: files = sarc_read(game.read(f"Pack/Actor/{actor}.pack.zs")[0])
    except (OSError, ValueError, KeyError): files = None
    if files is not None:
        cfg = config(game)
        ap = _chain(game, files, f"Actor/{actor}.engine__actor__ActorParam.bgyml")
        comps = ap.get("Components") or {}
        nav = bool(comps.get("NavMeshObjectRef"))
        ph = _chain(game, files, _key(comps.get("PhysicsRef"))) if comps.get("PhysicsRef") else {}
        cs = _chain(game, files, _key(ph.get("ControllerSetPath"))) if ph.get("ControllerSetPath") else {}
        names = [str(e.get("Name")) for e in cs.get("ControllerEntityNamePathAry") or [] if isinstance(e, dict) and e.get("Name")]
        res = (tuple((n, cfg.baked.get(n, -1)) for n in names), nav)
    _ctrl[k] = res
    return res


def level_actors(game, area, setname, have=None):
    """{Hash: actor type} of the set's level files (Static and Dynamic): the build's own copy where it has one (`have`: {path: (data, ...)})"""
    have = have or {}
    out = {}
    for which in ("Static", "Dynamic"):
        rel = f"Banc/{area}/{setname}_{which}.bcett.byml.zs"
        try:
            root = byml.read(have[rel][0] if rel in have else game.read(rel)[0])
            root = root[1] if isinstance(root, tuple) else root
        except OSError: continue
        for a in root.get("Actors") or []:
            if "Hash" in a and a.get("Gyaml"): out[int(a["Hash"])] = str(a["Gyaml"])
    return out


def set_cells(game, area, setname, have=None):
    """[(romfs path, bytes)] of a set's cells: the build's own copy where it has one (`have`: {path: (data, dict id, size)})"""
    import os
    base = SC + area + "/"
    folder = game.path(base)
    if not os.path.isdir(folder): return []
    have = have or {}
    out = []
    for fn in sorted(os.listdir(folder)):
        if not (fn.startswith(setname + "_X") or fn.startswith(setname + ".")): continue
        rel = base + fn
        out.append((rel, have[rel][0] if rel in have else game.read(rel)[0]))
    return out


# ------------------------------------------------------------------------------------------------------------ reading a cell
def _view(d, at):
    off, n = struct.unpack_from("<ii", d, at)
    return at + off, n


def _rot(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _part(d, i):
    return struct.unpack_from("<I", d, 0x0C + 4 * i)[0], struct.unpack_from("<I", d, 0x28C + 4 * i)[0]


MAT = np.dtype([("k", "<u4"), ("s", "<u4"), ("f", "<u8")])
LINK = np.dtype([("k", "<u4"), ("filt", "<u4"), ("row", "<u2"), ("own", "<u2"), ("mb", "<u2"), ("z", "<u2"), ("mn", "<u4")])


def _mesh(d, s):
    """(triangles (n, 3, 3) in the shape's metres, the local material tag of each) of the hknpMeshShape at `s` (oot/phsh.py has the layout;
    a section whose offset is 0x7FFFFFFF three times holds f32 points: oot/phive.py FULL)"""
    inv = np.array(struct.unpack_from("<3f", d, s + 0x50), np.float64)
    to, tn = _view(d, s + 0x60)
    T = np.frombuffer(d, np.dtype([("k", "<u4"), ("t", "<u2"), ("p", "<u2")]), tn, to) if tn else None
    at, n = _view(d, s + 0x88)
    out, keys = [], []
    for i in range(n):
        g = at + 64 * i
        pr, npr = _view(d, g + 0x08)
        vb, nvb = _view(d, g + 0x10)
        off = struct.unpack_from("<3i", d, g + 0x20)
        if off == (phive.FULL,) * 3: V = np.frombuffer(d, "<f4", nvb // 12 * 3, vb).reshape(-1, 3).astype(np.float64)
        else: V = (np.frombuffer(d, "<u2", nvb // 6 * 3, vb).reshape(-1, 3) + np.array(off, np.float64)) * inv
        a, b, c, e = np.frombuffer(d, np.uint8, npr * 4, pr).reshape(-1, 4).astype(np.intp).T
        ok = (a != b) & (b != c) & (a != c)      # (a removed primitive has its corners all one: nothing)
        quad = ok & (c != e) & (a != e)
        prim = np.arange(npr, dtype=np.int64)
        out += [V[np.stack([a[ok], b[ok], c[ok]], 1)], V[np.stack([a[quad], c[quad], e[quad]], 1)]]
        keys += [(i << 9) | (prim[ok] << 1), (i << 9) | (prim[quad] << 1) | 1]
    if not out: return np.zeros((0, 3, 3)), np.zeros(0, np.int64)
    tris, keys = np.concatenate(out), np.concatenate(keys)
    if T is None: return tris, np.zeros(len(tris), np.int64)
    return tris, T["t"][np.maximum(np.searchsorted(T["k"].astype(np.int64), keys, "right") - 1, 0)].astype(np.int64)


def _hull(V):
    """the outward triangles (n, 3, 3) of a convex point set (a box, a cylinder, a hull of a few hundred points), by adding the points one at
    a time to a hull (beneath-beyond); a flat or too small set gives none"""
    V = np.unique(np.round(np.asarray(V, np.float64), 6), axis=0)
    if len(V) < 4: return np.zeros((0, 3, 3))
    size = float(np.ptp(V, 0).max()) or 1.0
    eps = 1e-7 * size
    a = 0
    b = int(np.argmax(np.linalg.norm(V - V[a], axis=1)))
    u = V[b] - V[a]
    c = int(np.argmax(np.linalg.norm(np.cross(V - V[a], u), axis=1)))
    n0 = np.cross(u, V[c] - V[a])
    if np.linalg.norm(n0) < eps * size: return np.zeros((0, 3, 3))
    h = (V - V[a]) @ n0
    e = int(np.argmax(np.abs(h)))
    if abs(h[e]) < eps * np.linalg.norm(n0): return np.zeros((0, 3, 3))
    if h[e] > 0: b, c = c, b      # (faces wind so their normal points out: the fourth point under the first face)
    faces = [(a, b, c), (a, e, b), (b, e, c), (c, e, a)]
    for p in range(len(V)):
        if p in (a, b, c, e): continue
        vis, keep = [], []
        for f in faces:
            i, j, k = f
            n = np.cross(V[j] - V[i], V[k] - V[i])
            (vis if (V[p] - V[i]) @ n > eps * np.linalg.norm(n) else keep).append(f)
        if not vis: continue
        edges = {(i, j) for f in vis for i, j in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0]))}
        faces = keep + [(i, j, p) for i, j in edges if (j, i) not in edges]
    return V[np.array(faces)]


def _shape_tris(d, s, cache):
    """(triangles in the shape's metres, local tags or None) of a shape that is not a compound; cached by its place in the file"""
    if s in cache: return cache[s]
    t = d[s + 0x18]
    if t == MESH: r = _mesh(d, s)
    elif t in (BOX, CONVEX, CYLINDER):
        vo, vn = _view(d, s + 0x38)
        r = (_hull(np.frombuffer(d, "<f4", vn * 3, vo).reshape(-1, 3).astype(np.float64)), None) if 0 < vn <= 4096 else (np.zeros((0, 3, 3)), None)
    else: r = (np.zeros((0, 3, 3)), None)
    cache[s] = r
    return r


def _instances(d, at, n, M, link, cache, out, depth=0):
    """every leaf of the compound instance array at `at` (n records): out gets (world triangles, link index, local tags or None)"""
    for k in range(n):
        o = at + 64 * k
        q = struct.unpack_from("<4f", d, o)
        T = np.array(struct.unpack_from("<3f", d, o + 0x10), np.float64)
        S = np.array(struct.unpack_from("<3f", d, o + 0x20), np.float64)
        tag = struct.unpack_from("<H", d, o + 0x2C)[0]
        s = o + 0x30 + struct.unpack_from("<q", d, o + 0x30)[0]
        if not 0 <= s < len(d) - 0x90: continue
        lk = link if tag == 0xFFFF else tag
        R = _rot(q)
        place = lambda P, R=R, S=S, T=T: (P * S) @ R.T + T
        if d[s + 0x18] == COMPOUND:
            if depth > 4: continue
            sub = []
            ia, inn = _view(d, s + 0x38)[0], struct.unpack_from("<i", d, s + 0x40)[0]
            _instances(d, ia, inn, M, lk, cache, sub, depth + 1)
            out += [(place(P), l, t) for P, l, t in sub]
            continue
        if d[s + 0x18] == CAPSULE:      # (two points and a radius; where the radius is kept is not read yet: counted, left out. 30 in Dodongo X0_Z0, small)
            out.append((None, lk, None))
            continue
        P, tags = _shape_tris(d, s, cache)
        if len(P): out.append((place(P), lk, tags))


class Soup:
    """the set's input triangles. tris (n, 3, 3) world metres; kind (n,) WALK or CUT; who (n,) index into `pieces` ((Hash, actor type) of
    the level actor, or (0, "") for the ground); painters [(Hash, actor type, walk map material name, world points of its hull)]; out {reason: triangles left out}"""

    def __init__(self):
        self.tris, self.kind, self.who = [], [], []
        self.pieces, self.painters, self.out = [(0, "")], [], {}

    def add(self, P, kind, who):
        self.tris.append(P); self.kind.append(np.full(len(P), kind, np.uint8)); self.who.append(np.full(len(P), who, np.int32))

    def left(self, why, n):
        if n: self.out[why] = self.out.get(why, 0) + int(n)

    def done(self):
        self.tris = np.concatenate(self.tris) if self.tris else np.zeros((0, 3, 3))
        self.kind = np.concatenate(self.kind) if self.kind else np.zeros(0, np.uint8)
        self.who = np.concatenate(self.who) if self.who else np.zeros(0, np.int32)
        return self


def soup(game, cells, actors):
    """the walk map's input from a set's cells [(path, bytes)] and its level actors {Hash: actor type} (THE RULES above) -> Soup"""
    cfg = config(game)
    res = Soup()
    who_of = {}
    for _rel, d in cells:
        if d[:5] != b"Phive": continue
        cache = {}
        o1, s1 = _part(d, 1)
        rows = [struct.unpack_from("<Q", d, x)[0] for x in range(o1 + 8, o1 + s1 - 31, 32)]
        o4, s4 = _part(d, 4)
        L = np.frombuffer(d, LINK, s4 // 20, o4)
        o5, s5 = _part(d, 5)
        M = np.frombuffer(d, MAT, s5 // 16, o5)
        # the ground
        for base, pos in phive.shapes(d):
            e = d.rfind(b"Phive\0\1\0", 0, base + 1)
            mo, ms = struct.unpack_from("<I", d, e + 0x10)[0], struct.unpack_from("<I", d, e + 0x20)[0]
            GM = np.frombuffer(d, MAT, ms // 16, e + mo)
            D, _items, it = phive.tagfile(d, base)
            P, lt = _mesh(d, D + it["hknpMeshShape"][0][0])
            if not len(P): continue
            P = P + np.array(pos, np.float64)
            f = GM["f"][np.clip(lt, 0, len(GM) - 1)].astype(np.uint64) if len(GM) else np.zeros(len(P), np.uint64)
            k = GM["k"][np.clip(lt, 0, len(GM) - 1)] if len(GM) else np.zeros(len(P), np.uint32)
            ign = (f & np.uint64(cfg.ign)) != 0
            dgn = ~ign & ((f & np.uint64(cfg.dgn)) != 0)
            wall = ~ign & ~dgn & (k == cfg.air_wall)
            walk = ~(ign | dgn | wall)
            res.left("ground: IgnoredByNavMesh", ign.sum()); res.left("ground: air wall", wall.sum())
            if dgn.any(): res.add(P[dgn], CUT, 0)
            if walk.any(): res.add(P[walk], WALK, 0)
        # the pieces
        for c0, cnt in _top_compounds(d):
            leaves = []
            _instances(d, c0, cnt, M, 0xFFFF, cache, leaves)
            for P, lk, tags in leaves:
                if P is None: res.left("capsules (not read yet)", 1); continue
                if lk >= len(L): res.left("piece: no link", len(P)); continue
                if P[:, :, 1].max() < GONE_Y: res.left("piece: taken out by the build", len(P)); continue
                ln = L[lk]
                filt, row, mb = int(ln["filt"]), int(ln["row"]), int(ln["mb"])
                h = rows[row] if row < len(rows) else 0
                typ = actors.get(h, "")
                sensor, layer, bb = filt & 1, (filt >> 8) & 0xFF, (filt >> 24) & 0xFF
                ctrl, nav = controllers(game, typ) if typ else ((), False)
                cutting = any("Cutting" in n and t == bb for n, t in ctrl)
                if sensor:      # (a painter is baked as its sensor: ForbidHorseToEnterAreaBox's Area, filter 0xE0E01, behaviour byte 0, under its StaticCutting actor)
                    if typ in PAINT and any("Cutting" in n for n, _t in ctrl): res.painters.append((h, typ, PAINT[typ], P.reshape(-1, 3)))
                    else: res.left("sensor", len(P))
                    continue
                if nav: res.left("cut by the game while playing (NavMeshObjectRef)", len(P)); continue
                g = np.clip(mb + (tags if tags is not None else np.zeros(len(P), np.int64)), 0, max(len(M) - 1, 0))
                f = M["f"][g].astype(np.uint64) if len(M) else np.zeros(len(P), np.uint64)
                k = M["k"][g] if len(M) else np.zeros(len(P), np.uint32)
                if (h, typ) not in who_of:
                    who_of[(h, typ)] = len(res.pieces)
                    res.pieces.append((h, typ))
                w = who_of[(h, typ)]
                ign = (f & np.uint64(cfg.ign)) != 0
                res.left("piece: IgnoredByNavMesh", ign.sum())
                if cutting:
                    if (~ign).any(): res.add(P[~ign], CUT, w)
                    continue
                if layer not in cfg.floor:
                    res.left("piece: layer %s" % (cfg.layers[layer] if layer < len(cfg.layers) else layer), (~ign).sum())
                    continue
                dgn = ~ign & ((f & np.uint64(cfg.dgn)) != 0)
                wall = ~ign & ~dgn & (k == cfg.air_wall)
                walk = ~(ign | dgn | wall)
                res.left("piece: air wall, not a cutting controller", wall.sum())
                if dgn.any(): res.add(P[dgn], CUT, w)
                if walk.any(): res.add(P[walk], WALK, w)
    return res.done()


def _top_compounds(d):
    """[(file offset of the first instance record, count)] of a cell's top compounds (each its own tag file, first item hknpCompoundShape)"""
    out, pos = [], 0
    while True:
        i = d.find(b"TAG0", pos)
        if i < 0: break
        pos = i + 4
        try: D, items, _it = phive.tagfile(d, i - 4)
        except (ValueError, KeyError, struct.error, IndexError): continue
        if not items or items[0][0] != "hknpCompoundShape": continue
        rec = D + items[0][1]
        at, _ = _view(d, rec + 0x38)
        out.append((at, struct.unpack_from("<i", d, rec + 0x40)[0]))
    return out


# ------------------------------------------------------------------------------------------------------------ seed points
# SEEDS keep a small region through pruning (oot/navgen.py prune) and mark the face under them (face data bit 24). The makers' tool chose
# them; the program only takes them (program.md G+0x38). Measured (file.md "bit 24"): these types stand on a marked face 98.5 to 100 % of
# the time. They do not explain every mark (875 of 3,725 in the game's maps): the game's own marks are seeds too, where its map is there
# (`marks`): the makers' seeds, known by what they left.
SEED_TYPES = ("DestinationAnchor", "DungeonRoomCenterAnchor", "NaviAnchorAction", "MapIconEntranceAnchor", "EventProxyRequestActor",
              "Obj_GossipStone", "Obj_SignBoard", "Obj_FairySpirit", "HeartPieceAnchor", "AnchorGoBackHome", "DungeonRoomIdAnchor",
              "Obj_WarpPoint", "Obj_Plant_MagicBeanLeaf", "FldObj_AirWall_HidingHoleCover")


def is_seed_type(name):
    return name in SEED_TYPES or (name.startswith("AnchorAction") and name[12:].isdigit()) or (name.startswith("Obj_TBox_")
                                                                                             and name.endswith("_NoBake"))


def seeds(game, area, setname, have=None):
    """(m, 3) metres: where the set's actors of the seed types stand, from its level files (the build's own copy where it has one: `have`
    {path: (data, ...)})"""
    have = have or {}
    out = []
    for which in ("Static", "Dynamic"):
        rel = f"Banc/{area}/{setname}_{which}.bcett.byml.zs"
        try: d = have[rel][0] if rel in have else game.read(rel)[0]
        except OSError: continue
        root = byml.read(d)
        root = root[1] if isinstance(root, tuple) else root
        for a in root.get("Actors") or []:
            if a.get("Translate") is not None and is_seed_type(str(a.get("Gyaml") or "")):
                out.append([float(x) for x in a["Translate"]])
    return np.array(out, np.float64).reshape(-1, 3)


def marks(m):
    """(k, 3) metres: the middle of every face the game's map `m` (oot/navmesh.py read) marks as under a seed (face data word 0 bit 24)"""
    fd = np.array(m["face_data"], np.int64).reshape(len(m["faces"]), -1) if m["face_data"] else np.zeros((len(m["faces"]), 1), np.int64)
    V = np.array([v[:3] for v in m["vertices"]], np.float64)
    E = np.array([e[0] for e in m["edges"]], np.int64)
    out = []
    for i in np.nonzero((fd[:, 0] >> 24) & 1)[0]:
        s, _, n, _ = m["faces"][i]
        out.append(V[E[s:s + n]].mean(0))
    return np.array(out, np.float64).reshape(-1, 3)

"""THE FLOOR UNDER YOUR OWN GROUND (a reported bug, 2026-11-16: a hill raised with oot/ground.py was only visual;
Link passed through it and the grass stayed on the original floor). Link's floor on an area's heightmap ground is not the .hght: it is a triangle mesh baked into the area's collision,
Phive/StaticCompoundBody/<area>/<set>_X<n>_Z<n>.Nin_Ounce_NVN2.bphsc.zs (zstd, the game's dictionary 1), one file per cell of the set. This moves
that mesh's points up and down by the level's ground stamps, in place: every byte count stays the same.

Read from the files (2026-11-16, Hyrule Field and Kokiri Forest; nothing booted):
  A .bphsc starts "Phive", then u32 offsets from 0x0C. Its shapes are embedded "Phive\\0\\1\\0" files, each holding a Havok tagfile (big-endian
  section heads "TAG0", "SDKV" 20250200, "DATA", "TYPE", "INDX"; INDX/ITEM: u32 flags|type, u32 offset in DATA, u32 count). Before the shapes, one
  0x2C-byte record per shape: f32 scale[3], f32 rotation[3], f32 position[3] (the cell's corner), u32, u32. The ground's shapes are those whose
  first item is an hknpMeshShape (Hyrule Field keeps two identical copies per cell; a cell with pieces also holds a compound shape for them).
  hknpMeshShape items: hkcdSimdTreeNamespace::Node (128 B: f32 boxes of four children, rows min x, max x, min y, max y, min z, max z; u32 data[4];
  16 B more), a float box tree over the sections (node 0 is empty; node 1 the root); hknpMeshShape::GeometrySection (64 B):
    +0x00 rel array (s32 offset from the field, u32 count) of hknpAabb8TreeNode, +0x08 of Primitive (u8 x 4 vertex indices), +0x10 the vertex
    bytes (u16 x 3 each; a count of bytes), +0x18 a bit field, +0x20 u32 sectionOffset[3], +0x2C f32 step[3], +0x38 s16 boxOffset[3], +0x3E u16.
  A vertex is at (sectionOffset + u16) / 512 m from the shape's position (checked against the .hght: 93 to 100 % within 0.25 m). A section's float
  box is its vertices' bounds exactly. hknpAabb8TreeNode (28 B): u8 boxes of four children (rows as above), u8 child[4]: a node (a later node of the
  section) or a primitive. An 8-bit box edge is metres / step - boxOffset, floor for a min and ceil for a max (476,257 of 477,330 min edges and
  476,638 of 477,330 max edges match; the rest are a step off where the value is whole, which only makes a box bigger).
WHAT IT DOES to a section a stamp reaches: moves each point's height by the stamps' change there (oot/ground.py delta), sets the section's offset
and the height's step and box offset afresh, writes the 8-bit boxes' heights again (a leaf from its primitive's points, a node from its children),
and the float boxes' heights. X and Z are untouched. Which child is a node: the one whose box is exactly the union of a later node's boxes, as the
game wrote it (checked: every primitive is reached once).
LIMITS: only the existing points move: on flat ground the game's triangles are up to ~50 m across, so a smaller hill there comes out blunt. A section
whose heights would span over 128 m stops there (its points are 16-bit: a few cliff sections already span nearly that), counted. Not seen in the game: whether the game takes the changed file.
FULL-PRECISION SECTIONS (read from the files 2026-11-19): a section whose sectionOffset is 0x7FFFFFFF three times holds its points as f32 x, y, z
(12 bytes each; the vertex count is still bytes, so 16 points read as "32" u16 triples), in metres from the shape; its 8-bit boxes, step and box
offset are as any section's. The game uses them where a section spans over 128 m, which 16-bit points cannot: big flat quads (Desert Colossus
child X3_Z4: 16 points, 4 quads 40 to 90 m across under the cliffs, y 97.6 to 98.0; its 8-bit boxes hold them to the step). 540 of the
Colossus's 5,688 sections, 617 of Hyrule Field's 61,405 (223 of its 256 cells have one), 176 of Zora's River's, 117 of Gerudo Valley's. Until
2026-11-19 this module read them as 16-bit points 4,194 km out (0x7FFFFFFF / 512): `move` wrote those heights into the float tree's boxes,
and `remake` took the cliffs' floor for a hole, kept the quads unmoved and gave their float tree slot (and every node over it) a box 4,194 km
across, all three ways (a Desert Colossus test level: 3 of the 6 changed child cells, the one under its 29 enemies among them).

THE SIZE TABLE (`SIZES`, `_replace`; read from the files 2026-11-19): a .bphsc's head holds two lists of 160 u32: where each part starts (from
0x0C) and how long it is (from 0x28C), in the same order; every .bphsc of the game has them there (each part's size is the next part's start
minus its own; the last part ends the file). Until 2026-11-19 `remake` moved the starts but left the sizes, so the game read only the old
length of the grown mesh: on a Desert Colossus test level every remade cell's floor told the game 305,264 bytes for 437,392 (child X4_Z3). The game logs no
error and the sand still holds Link (THE HEIGHT GRID, below), but every walker there fell through, on new ground and on sections copied byte
for byte from the game's alike, and stood only on a placed slab (seen in testing, 2026-11-19).

THE HEIGHT GRID (`grid`, `move_grid`; read from the files 2026-11-19): THE SAND. The same file holds a second copy of the cell's ground that the
mesh moves never touched: an 80-byte head (f32 size x, y, z: 250, 800, 250; f32 centre x, y, z; u32 columns, rows, bytes) at an offset of the
table, then rows x columns samples of four u16 (rows are z, columns x; a sample at the middle of its square: x = centre - size / 2 + (i + 0.5) x
size / columns). The first u16 is the ground's height, y = centre - size / 2 + u16 x size / 65536 (1.2 cm steps): 0.24 m apart on the Colossus,
4 mm from the .hght (0.06 m under it, the game's own). The other three are 32767, 32767, 2304 (rarely 0x09FF). A u16 a sample follows (a second
layer, mostly 0: a pool), left alone. Only the sand maps have one (Desert Colossus 128 of 128 cells, Spirit Temple 4 of 4 at 2048 a side,
Haunted Wasteland 38 of 128, Gerudo Training Ground 4 of 16); elsewhere the head is all 0. It is the sand's surface: the game's PhiveConfig
makes Sand water-like (IsWater, Density 2, CharacterBuoyancyScale 8) and the player stands on it (CreateBlockableContactOnSand), so Link and a
bomb float at it. Until 2026-11-19 the build left it as it was, so on a Desert Colossus test level Link and the bombs floated up to 11 m over the lowered sand
where the cliffs had been, and sank in the pit (seen in testing: Link floated near the tower, and a Bombu followed the invisible floor too). `move_grid`
adds the stamps' change to each height (the game's own value plus the change, so the 6 cm stays).
"""
import hashlib
import struct

import numpy as np

SCALE = 512.0
FULL = 0x7FFFFFFF      # (a section's offset, three times: its points are f32: FULL-PRECISION SECTIONS)


# ---------------------------------------------------------------------------------------------------------------- the tagfile
def _sections(d, start, end):
    out, o = [], start
    while o < end:
        h = struct.unpack_from(">I", d, o)[0]
        size = h & 0x3FFFFFFF
        if size < 8: break
        out.append((d[o + 4:o + 8], o + 8, o + size))
        o += size
    return out


def _varint(d, o):
    b = d[o]
    if b < 0x80: return b, o + 1
    if b < 0xC0: return ((b << 8) | d[o + 1]) & 0x3FFF, o + 2
    if b < 0xE0: return ((b << 16) | (d[o + 1] << 8) | d[o + 2]) & 0x1FFFFF, o + 3
    if b < 0xE8: return int.from_bytes(d[o:o + 4], "big") & 0x7FFFFFF, o + 4
    if b < 0xF0: return int.from_bytes(d[o:o + 5], "big") & 0x7FFFFFFFF, o + 5
    return int.from_bytes(d[o + 1:o + 9], "big"), o + 9


def tagfile(d, base):
    """(DATA start, {type name: [(offset in DATA, count)]}) of the TAG0 whose head is at `base`"""
    size = struct.unpack_from(">I", d, base)[0] & 0x3FFFFFFF
    if d[base + 4:base + 8] != b"TAG0": raise ValueError("not a TAG0")
    top = {t: (s, e) for t, s, e in _sections(d, base + 8, base + size)}
    typ = {t: (s, e) for t, s, e in _sections(d, *top[b"TYPE"])}
    idx = {t: (s, e) for t, s, e in _sections(d, *top[b"INDX"])}
    s, e = typ[b"TST1"]
    strs = d[s:e].split(b"\0")
    s, e = typ[b"TNA1"]
    n, o = _varint(d, s)
    names = [None]
    for _ in range(1, n):
        ni, o = _varint(d, o)
        nt, o = _varint(d, o)
        for _ in range(nt):
            _, o = _varint(d, o)
            _, o = _varint(d, o)
        names.append(strs[ni].decode("latin1"))
    s, e = idx[b"ITEM"]
    items = []
    for o in range(s + 12, e, 12):
        f, off, cnt = struct.unpack_from("<III", d, o)
        t = f & 0xFFFFFF
        items.append((names[t] if t < len(names) else str(t), off, cnt))
    out = {}
    for name, off, cnt in items: out.setdefault(name, []).append((off, cnt))
    return top[b"DATA"][0], items, out


def _table(d):
    """the .bphsc's offset table: u32s from 0x0C up to the file's end (15 in a plain cell, more where pieces add parts)"""
    offs = []
    for o in range(0x0C, min(len(d), 0x0C + 4 * 64), 4):
        v = struct.unpack_from("<I", d, o)[0]
        if v == 0 or v > len(d): break
        offs.append(v)
    return offs


def shapes(d):
    """[(TAG0 head offset, its record's position (x, y, z))] of the ground meshes of a .bphsc (bytes, unpacked): the embedded shapes whose
    first item is an hknpMeshShape, each with the position of its 0x2C-byte record"""
    if d[:5] != b"Phive": return []
    offs = _table(d)
    # the embedded shape files, in order (each "Phive\0\1\0" at an offset of the table); their 0x2C-byte records, one each, start at the
    # table's last offset before the first of them (Hyrule Field X8_Z6, X7_Z7, Kokiri Forest X1_Z1, X2_Z2 alike)
    starts = [o for o in offs if d[o:o + 8] == b"Phive\0\1\0"]
    if not starts: return []
    before = [o for o in offs if o < starts[0]]
    if not before: return []
    rec0 = max(before)
    if rec0 + 0x2C * len(starts) > starts[0]: return []
    out = []
    for k, o in enumerate(starts):
        base = d.find(b"TAG0", o) - 4
        if base < 0: continue
        _, items, _ = tagfile(d, base)
        if not items or items[0][0] != "hknpMeshShape": continue
        r = rec0 + 0x2C * k
        out.append((base, struct.unpack_from("<3f", d, r + 0x18)))
    return out


# ---------------------------------------------------------------------------------------------------------------- the height grid
def grid(d):
    """(offset of the samples, (size x, y, z), (centre x, y, z), columns, rows) of a .bphsc's height grid, or None (THE HEIGHT GRID, above)"""
    if d[:5] != b"Phive": return None
    offs = _table(d)
    for k in range(len(offs) - 2):
        if offs[k + 1] - offs[k] != 80: continue
        h = struct.unpack_from("<6f3I", d, offs[k])
        n, m, b = h[6:9]
        if n and m and b == 8 * n * m and offs[k + 2] - offs[k + 1] == b and h[1] > 0:
            return offs[k + 1], h[0:3], h[3:6], n, m
    return None


GRID_BLOCK = 64      # (samples a side asked of change() at once: the stamps' own box test then skips the far ones. Colossus, 51 stamps: 0.12 s a cell, one call 1.1 s)


def move_grid(d, change, memo=None):
    """`d` (bytearray, an unpacked .bphsc) with its height grid's heights moved by change(x, z) → metres (absolute x, z arrays, as `move`), in
    place. → (samples moved, samples stopped at the grid's top or bottom). `memo` as `remake`'s: the change is asked once per grid place"""
    g = grid(d)
    if g is None: return 0, 0
    at, (sx, sy, sz), (cx, cy, cz), n, m = g
    A = np.frombuffer(d, "<u2", 4 * n * m, at).reshape(m, n, 4)
    key = bytes(d[at - 80:at])      # (the grid's head: its size and place)
    ks = memo.get(key) if memo is not None else None
    if ks is None:
        xs = cx - sx / 2 + (np.arange(n) + 0.5) * sx / n
        zs = cz - sz / 2 + (np.arange(m) + 0.5) * sz / m
        ks = []      # (block, its steps: the blocks the change reaches)
        for j in range(0, m, GRID_BLOCK):
            for i in range(0, n, GRID_BLOCK):
                X, Z = np.meshgrid(xs[i:i + GRID_BLOCK], zs[j:j + GRID_BLOCK])
                dy = np.asarray(change(X.ravel(), Z.ravel()), np.float64).reshape(X.shape)
                k = np.rint(dy * 65536.0 / sy)
                if k.any(): ks.append((j, i, k.astype(np.int32)))
        if memo is not None: memo[key] = ks
    moved = stopped = 0
    for j, i, k in ks:
        v = A[j:j + GRID_BLOCK, i:i + GRID_BLOCK, 0].astype(np.int64) + k
        stopped += int(np.count_nonzero((v < 0) | (v > 0xFFFF)))
        A[j:j + GRID_BLOCK, i:i + GRID_BLOCK, 0] = np.clip(v, 0, 0xFFFF).astype(np.uint16)
        moved += int(np.count_nonzero(k))
    return moved, stopped


# ---------------------------------------------------------------------------------------------------------------- one mesh
class Section:
    def __init__(self, d, at):
        self.at = at
        bo, self.bn = struct.unpack_from("<iI", d, at)
        po, self.pn = struct.unpack_from("<iI", d, at + 8)
        vo, vb = struct.unpack_from("<iI", d, at + 0x10)
        self.tree, self.prims, self.verts = at + bo, at + 8 + po, at + 0x10 + vo
        self.nv = vb // 6
        self.off = np.array(struct.unpack_from("<3i", d, at + 0x20), np.int64)      # (signed: 165 of Kakariko's 60,384 sections lie below their shape's origin; read unsigned they came out 8,388 km up)
        self.step = np.array(struct.unpack_from("<3f", d, at + 0x2C), np.float64)
        self.boff = np.array(struct.unpack_from("<3h", d, at + 0x38), np.int64)
        self.flt = bool((self.off == FULL).all())      # (FULL-PRECISION SECTIONS: its points are f32, 12 bytes each)
        self.F = np.frombuffer(d, "<f4", vb // 12 * 3, self.verts).reshape(-1, 3).astype(np.float64) if self.flt else None
        self.V = np.frombuffer(d, "<u2", self.nv * 3, self.verts).reshape(-1, 3).astype(np.int64)
        self.P = np.frombuffer(d, np.uint8, self.pn * 4, self.prims).reshape(-1, 4).astype(np.int64)
        N = np.frombuffer(d, np.uint8, 28 * self.bn, self.tree).reshape(-1, 28)
        self.box = N[:, :24].reshape(-1, 6, 4).astype(np.int64)
        self.kid = N[:, 24:].astype(np.int64)
        self._node = None

    @property
    def node(self):
        """(read when first asked: only the sections a stamp reaches need it)"""
        if self._node is None: self._node = self._nodes()
        return self._node

    def _nodes(self):
        """(bn, 4) True where a child is a node (else a primitive). The nodes are numbered depth first (a node's first child node is the next
        number), so the tree is read that way: a child is a node when it is the next number and its box is the union of that node's boxes. A
        primitive that only happens to carry a later node's number is then never taken for it. Every node and every primitive is reached once."""
        node = np.zeros((self.bn, 4), bool)
        if not self.bn: return node
        nxt, leaves, stack = 1, [], [(0, 0)]
        while stack:
            j, c = stack.pop()
            if c > 3: continue
            stack.append((j, c + 1))
            b, k = self.box[j, :, c], int(self.kid[j, c])
            if b[0] > b[1]: continue
            if k == nxt and k < self.bn:
                cb = self.box[k]
                ok = cb[0] <= cb[1]
                if ok.any() and list(b) == [cb[0][ok].min(), cb[1][ok].max(), cb[2][ok].min(), cb[3][ok].max(), cb[4][ok].min(), cb[5][ok].max()]:
                    node[j, c] = True
                    nxt += 1
                    stack.append((k, 0))
                    continue
            leaves.append(k)
        if nxt != self.bn or sorted(leaves) != list(range(self.pn)): raise ValueError("a section's 8-bit tree is not one tree")
        return node

    def metres(self):
        return self.F.copy() if self.flt else (self.off + self.V) / SCALE


def _simd(d, D, at, n):
    """the float box tree: boxes (n, 6, 4) f32 and data (n, 4) u32"""
    raw = np.frombuffer(d, np.uint8, 128 * n, D + at).reshape(n, 128)
    box = np.frombuffer(raw[:, :96].tobytes(), "<f4").reshape(n, 6, 4).astype(np.float64)
    data = np.frombuffer(raw[:, 96:112].tobytes(), "<u4").reshape(n, 4).astype(np.int64)
    return box, data


def move(d, change):
    """`d` (bytearray, an unpacked .bphsc) with its ground meshes' heights moved by change(x, z) → metres (absolute x, z arrays), in place.
    → (points moved, points stopped short: a section's heights are 16-bit, 128 m from its lowest point)"""
    moved, stopped = 0, [0]
    for base, pos in shapes(bytes(d)):
        D, _, it = tagfile(bytes(d), base)
        if "hknpMeshShape::GeometrySection" not in it: continue
        so, sc = it["hknpMeshShape::GeometrySection"][0]
        secs = [Section(d, D + so + 64 * k) for k in range(sc)]
        changed = {}
        for k, s in enumerate(secs):
            if not s.nv: continue
            P = s.metres()
            dy = change(P[:, 0] + pos[0], P[:, 2] + pos[2])
            if not np.any(np.abs(dy) > 1e-4): continue
            P[:, 1] = P[:, 1] + dy
            stopped[0] += _write_section(d, s, P)
            changed[k] = s
            moved += int(np.count_nonzero(np.abs(dy) > 1e-4))
        if changed and "hkcdSimdTreeNamespace::Node" in it:
            to, tc = it["hkcdSimdTreeNamespace::Node"][0]
            _refit_simd(d, D + to, tc, secs, changed)
    return moved, stopped[0]


def _write_section(d, s, P):
    """the section's points P (metres from the shape) written back: heights only, with its offset, step, box offset and 8-bit boxes' heights
    (a full-precision section: its f32 heights, its offset kept)"""
    if s.flt:
        s.F[:, 1] = P[:, 1].astype(np.float32)
        d[s.verts:s.verts + 12 * len(s.F)] = s.F.astype("<f4").tobytes()
        over, y0, y1 = 0, float(s.F[:, 1].min()), float(s.F[:, 1].max())
    else:
        lo, hi = float(P[:, 1].min()), float(P[:, 1].max())
        off = int(np.floor(lo * SCALE))      # (signed, as the game's own: ground may go below the shape's origin)
        v = np.rint(P[:, 1] * SCALE - off).astype(np.int64)
        over = int(np.count_nonzero(v > 0xFFFF))      # (a section's heights are 16-bit: 128 m from its lowest point. A raise past that stops there)
        v = np.minimum(v, 0xFFFF)
        s.V[:, 1] = v
        s.off[1] = off
        Vb = s.V.astype("<u2").tobytes()
        d[s.verts:s.verts + len(Vb)] = Vb
        struct.pack_into("<i", d, s.at + 0x24, off)
        y0, y1 = off / SCALE, (off + int(v.max())) / SCALE
    step = max((y1 - y0) / 250.0, 1e-4, (max(abs(y0), abs(y1)) + 1.0) / 30000.0)
    step = float(np.float32(step))
    boff = int(np.floor(y0 / step)) - 1
    struct.pack_into("<f", d, s.at + 0x30, step)
    struct.pack_into("<h", d, s.at + 0x3A, boff)
    s.step[1], s.boff[1] = step, boff
    Pm = s.metres()
    # leaves first (from their primitive's points), then nodes from the last to the first (a node's children come after it)
    for j in range(s.bn - 1, -1, -1):
        for c in range(4):
            if s.box[j, 0, c] > s.box[j, 1, c]: continue
            if s.node[j, c]:
                cb = s.box[s.kid[j, c]]
                ok = cb[0] <= cb[1]
                s.box[j, 2, c], s.box[j, 3, c] = cb[2][ok].min(), cb[3][ok].max()
            else:
                q = Pm[np.unique(s.P[s.kid[j, c]]), 1]
                s.box[j, 2, c] = np.clip(np.floor(q.min() / step - 1e-6) - boff, 0, 255)
                s.box[j, 3, c] = np.clip(np.ceil(q.max() / step + 1e-6) - boff, 0, 255)
    for j in range(s.bn):
        d[s.tree + 28 * j + 8:s.tree + 28 * j + 16] = s.box[j, 2:4].astype(np.uint8).tobytes()
    return over


def _refit_simd(d, at, n, secs, changed):
    """the float box tree's heights again: a leaf from its section's points, a node from its children"""
    box, data = _simd(d, 0, at, n)
    bounds = []
    for s in secs:
        P = s.metres() if s.nv else np.zeros((1, 3))
        bounds.append((P.min(0), P.max(0)))
    # which slots are sections: (a node's slot is the union of a later node's slots; else its data is a section)
    kind = np.zeros((n, 4), np.int8)      # 0 empty, 1 node, 2 section
    for j in range(n):
        for c in range(4):
            b = box[j, :, c]
            if not b[0] <= b[1]: continue
            k = int(data[j, c])
            if j < k < n:
                cb = box[k]
                ok = cb[0] <= cb[1]
                if ok.any() and np.allclose(b, [cb[0][ok].min(), cb[1][ok].max(), cb[2][ok].min(), cb[3][ok].max(), cb[4][ok].min(), cb[5][ok].max()], atol=1e-4):
                    kind[j, c] = 1
                    continue
            kind[j, c] = 2
    for j in range(n - 1, -1, -1):
        for c in range(4):
            k = int(data[j, c])
            if kind[j, c] == 1:
                cb = box[k]
                ok = cb[0] <= cb[1]
                box[j, 2, c], box[j, 3, c] = cb[2][ok].min(), cb[3][ok].max()
            elif kind[j, c] == 2 and k < len(secs):
                box[j, 2, c], box[j, 3, c] = bounds[k][0][1], bounds[k][1][1]
    for j in range(n):
        d[at + 128 * j + 32:at + 128 * j + 64] = box[j, 2:4].astype("<f4").tobytes()


# ---------------------------------------------------------------------------------------------------------------- the new floor
# THE NEW FLOOR (`remake`, 2026-11-19; a reported bug on a Desert Colossus test level: at the edited spot Link fell through the floor and walked
# under the map, or floated or clipped through). Moving the game's own points (`move`) cannot fill a hole and comes out blunt: the game's ground
# mesh has few or no triangles where a piece stood on it (the Colossus child: 100 x 80 m under its cliffs, the tested spot, holds 4 flat
# quads of a full-precision section at the old ground, taken for a hole until 2026-11-19: FULL-PRECISION SECTIONS), and on flat sand its
# triangles are up to 50 m across. So where the level's stamps reach, the floor is made again from the new ground:
#   WHERE: the cell's 2 m squares the stamps change (over FLOOR_EPS at any of its 1 m points), where the ground is (the .hght has no hole). Every
#     game primitive that overlaps one of them goes, and the squares those covered are made again too (at the old height where the stamps do not
#     reach), so nothing opens. Squares no game triangle covered are made only where the stamps change them. Sections the stamps miss are
#     copied byte for byte; a section that loses some primitives is written again with the rest.
#   HOW: per 8 m block, quads of 2, 1 or 0.5 m, the coarsest within FLOOR_TOL of the new ground at every 0.5 m point (a hard edge gets the fine
#     ones), each quad's diagonal the one that fits better, as far under the ground as the game's own floor lies at that spot (`_depth`: the
#     game's floor plus the stamps' change; where the game had none, the depth its terrain paint gives by the game's own rule (`_by_paint`),
#     else the nearest square's). A quad's material (shape tag) is that of the game primitive over its square, else the nearest square's.
#   THE SAND (read from the files 2026-11-19, after testing showed no Leevers on the new floor: the ground no longer spawned
#     them): the game marks sand by depth, not by the shape tag. Its height grid (THE HEIGHT GRID) lies 6 cm under the ground everywhere,
#     and its floor lies 0.1 to 0.2 m under the ground where the ground is sand (open Colossus desert: 0.20 m, the sand's surface 0.14 m over
#     the floor, on 100 % of it), but at the ground where it is not (before the Spirit Temple: 0.00 m, the floor 6 cm over the sand's surface on
#     97 % of it). The same tag is used for both. A first new floor at the cell's median depth (0 m in the temple's cell) lifted the
#     desert there out of its sand.
#   WHERE THINGS STAND (2026-11-19, seen in testing on a Desert Colossus test level: enemies on the new ground never appeared, a rupee lay
#     where an enemy should be; Like Like and Tailpasaran stayed). The game's floor on firm ground lies at the ground give or take 2 cm, and the new
#     floor took that, so on flat ground it stood 0 to 4 cm OVER the ground the editor sets things on: every enemy there began inside the
#     floor. Of the game's own 434 enemies over a ground mesh, the 60 that begin inside their floor (to 6 cm) are all kinds that burrow, hop,
#     swim, fly or stand fixed (Mad Scrubs, Tektites, Deku Babas, Octoroks, Poes, a Peahat) or a club Moblin: the very kinds that lived in the
#     tests. No Lizalfos, Wolfos, Iron Knuckle and so on ever begins inside; the temple's three Lizalfos that did appear began 0.2 m over theirs.
#     Most likely a walker begun inside falls through, into the sand (water to the game), and drowns: the rupee its drop, afloat. So the new floor lies
#     at least FLOOR_UNDER under the ground at its points (soft sand keeps its 0.2 m; firm ground stays over the sand's surface, 6 cm under the
#     ground), and where a smallest quad's two diagonals fit alike it takes the lower. On the test level (walkable shaped ground, 45,000
#     points) the floor at or over the ground went from 17 % of points (7 % by 1 cm or more, up to 0.5 m) to 0.18 % (0.1 %, up to 6 cm: old
#     ripples between the 0.5 m points), the floor step 2.48 s before, 2.49 s after. Also keeping each quad from rising over its points between
#     them took that to 0.02 % but cost 0.6 to 1.5 s a Play (3 to 4 times the quads): not done. Not seen in the game yet.
#   THE FILE (read from the files 2026-11-19; nothing booted): the mesh's DATA is written again, every array an item of its own, 16-aligned, in
#     the game's order (the shape, the tag table, the float tree, the sections, then every section's 8-bit tree, its primitives, its points, its
#     interior bits), its ITEM table again (no PTCH: every link is relative), the TAG0 and DATA sizes, the embedded file's head (+0x10 its
#     tables after the TAG0, +0x14 the second, +0x18 its end, +0x1C the TAG0's size padded to 16; the tables are kept) and the .bphsc's offset
#     table past it.
#     The 8-bit tree: a node is a leaf when data[2] > data[3] (oot/phsh.py; all 799,056 nodes of 120 cells read agree), so a leaf's primitives
#       go in that order ([p, 0, 1, 0] for one, as the game) and a node's empty slots repeat its last child; an empty slot's box is 255..0.
#     The float tree: node 0 empty, node 1 the root, depth first; flags 1 on a node of sections (an empty slot's data 0xFFFFFFFF), 0 on a node
#       of nodes (0); maxDepth 1 on a node of sections, one more than its deepest child above; parent; numLeaves the sections under it.
#     The tag table: (key, tag) where a key is section << 9 | primitive << 1 | triangle, sorted, each tag holding to the next key; the last
#       entry (sections << 9 | 510, 0xFFFF). numShapeKeyBits = 9 + the bits of the last section's number (all 2,273 ground meshes of the game:
#       9 to 21 bits, the most 2,836 sections). New and rewritten sections' interior bits are 0 (the game sets 17 to 40 % of them; by the name, edges that
#       need no welding).
#   LIMITS: a cell needing over FLOOR_MAX_SECTIONS keeps `move` (counted). Not seen in the game yet.
FLOOR_SQUARE = 2.0      # metres: the squares the work is decided on
FLOOR_EPS = 0.01        # metres of change that count as changed
FLOOR_TOL = 0.08        # metres the new floor may miss the new ground by at a 0.5 m point
FLOOR_UNDER = 0.015     # metres the new floor lies under the ground at the least, at its points (WHERE THINGS STAND, above)
FLOOR_MAX_SECTIONS = 4096      # (the most 21 key bits hold; the game's biggest meshes: Ice Cavern 2,836 sections, Hyrule Field X8_Z8 2,212, 21 bits)
FLOOR_CELL = 250.0      # metres: a cell's side, its mesh from 0 to that from the shape's place (every set read; the height grid's size says 250)
_FMAX = float(np.float32(3.4028235e38))


def _a16(n): return (n + 15) & ~15


def _read_mesh(d, base):
    """the game's mesh at `base`: [{sec (Section), tags (a primitive's shape tag), raw (its tree, primitives, points, bits as bytes), head
    (its bytes +0x20..+0x40)}]"""
    D, _, it = tagfile(d, base)
    so, sc = it["hknpMeshShape::GeometrySection"][0]
    to, tn = it["hknpMeshShape::ShapeTagTableEntry"][0]
    T = np.frombuffer(bytes(d[D + to:D + to + 8 * tn]), np.dtype([("k", "<u4"), ("t", "<u2"), ("p", "<u2")]))
    keys, tags = T["k"].astype(np.int64), T["t"].astype(np.int64)
    out = []
    for k in range(sc):
        s = Section(d, D + so + 64 * k)
        bo, bb = struct.unpack_from("<iI", d, s.at + 0x18)
        bits = s.at + 0x18 + bo
        pk = (k << 9) | (np.arange(s.pn, dtype=np.int64) << 1)
        out.append({"sec": s, "tags": tags[np.maximum(np.searchsorted(keys, pk, "right") - 1, 0)],
                    "raw": (bytes(d[s.tree:s.tree + 28 * s.bn]), bytes(d[s.prims:s.prims + 4 * s.pn]), bytes(d[s.verts:s.verts + 6 * s.nv]),
                            bytes(d[bits:bits + bb])), "head": bytes(d[s.at + 0x20:s.at + 0x40])})
    return out


def _tris(sec):
    """(the section's triangles (t, 3, 3) metres from the shape, the primitive of each)"""
    V, P = sec.metres(), sec.P
    q = P[:, 3] != P[:, 2]
    return np.concatenate([V[P[:, [0, 1, 2]]], V[P[q][:, [0, 2, 3]]]]), np.concatenate([np.arange(len(P)), np.nonzero(q)[0]])


def _overlap(T, n, Q):
    """(triangle, square i * n + k) pairs that overlap with area: T (t, 3, 3) metres, the cell's n x n squares of Q m (i along x, k along z).
    The separating axes of a triangle and a square: x, z (the squares are taken from the triangle's box) and its three edges' normals"""
    X, Z = T[:, :, 0], T[:, :, 2]
    i0 = np.clip(np.floor(X.min(1) / Q).astype(np.int64), 0, n - 1); i1 = np.clip(np.ceil(X.max(1) / Q).astype(np.int64) - 1, 0, n - 1)
    k0 = np.clip(np.floor(Z.min(1) / Q).astype(np.int64), 0, n - 1); k1 = np.clip(np.ceil(Z.max(1) / Q).astype(np.int64) - 1, 0, n - 1)
    w, h = np.maximum(i1 - i0 + 1, 0), np.maximum(k1 - k0 + 1, 0)
    cnt = w * h
    t = np.repeat(np.arange(len(T)), cnt)
    if not len(t): return t, t
    j = np.arange(len(t)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    I, K = i0[t] + j % w[t], k0[t] + j // w[t]
    ok = np.ones(len(t), bool)
    cx, cz = (I + 0.5) * Q, (K + 0.5) * Q
    sgn = np.sign((X[:, 1] - X[:, 0]) * (Z[:, 2] - Z[:, 0]) - (Z[:, 1] - Z[:, 0]) * (X[:, 2] - X[:, 0]))[t]
    for a in range(3):
        b = (a + 1) % 3
        nx, nz = (Z[t, b] - Z[t, a]) * sgn, -(X[t, b] - X[t, a]) * sgn      # (the edge's outward normal)
        reach = (np.abs(nx) + np.abs(nz)) * Q / 2
        ok &= nx * (cx - X[t, a]) + nz * (cz - Z[t, a]) - reach < -1e-9 * (reach + 1)
    return t[ok], I[ok] * n + K[ok]


def _diag(h00, h10, h01, h11, u, v):
    """heights of a quad's two triangulations at fractions (u along x, v along z): the diagonal 00-11, and 10-01"""
    a = np.where(u >= v, h00 + u * (h10 - h00) + v * (h11 - h10), h00 + v * (h01 - h00) + u * (h11 - h01))
    b = np.where(u + v <= 1, h00 + u * (h10 - h00) + v * (h01 - h00), h11 + (1 - u) * (h01 - h11) + (1 - v) * (h10 - h11))
    return a, b


def _quantize(Pm):
    """(sectionOffset (3,), points u16 (n, 3), step (3,), box offset (3,)) of points Pm in metres from the shape, as the game's: the offset the
    lowest point's 1/512 m, an 8-bit box step of the span / 250 or more"""
    off = np.floor(Pm.min(0) * SCALE).astype(np.int64)      # (signed, as the game's own sections below their shape's origin)
    V = np.clip(np.rint(Pm * SCALE - off), 0, 0xFFFF).astype(np.int64)
    Q = (off + V) / SCALE
    lo, hi = Q.min(0), Q.max(0)
    step = np.maximum.reduce([(hi - lo) / 250.0, np.full(3, 1e-4), (np.abs(hi) + 1.0) / 30000.0]).astype(np.float32).astype(np.float64)
    return off, V, step, np.floor(lo / step).astype(np.int64) - 1


def _halves(ids, mid):
    m = mid[ids]
    ax = int(np.argmax(m.max(0) - m.min(0)))
    o = [ids[i] for i in np.argsort(m[:, ax], kind="stable")]
    h = (len(o) + 1) // 2
    return [o[:h], o[h:]]


def _quarters(ids, mid):
    out = []
    for half in _halves(ids, mid):
        out += _halves(half, mid) if len(half) > 1 else [half]
    return [g for g in out if g]


def _tree8(B):
    """(the 28-byte nodes, their count) of an 8-bit tree over primitives whose boxes are B (p, 6: lx hx ly hy lz hz), depth first. Split in four
    by the primitives' middles along the longest way and each half again"""
    B = B.tolist()
    mid = np.array([[(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2] for b in B])
    nodes = []

    def build(ids):
        j = len(nodes)
        nodes.append(None)
        if len(ids) <= 4:
            ids = sorted(ids)
            if len(ids) == 4: ids = [ids[1], ids[2], ids[3], ids[0]]      # (data[2] > data[3]: a leaf)
            data = ids + [0, 1, 0][len(ids) - 1:]
            boxes = [B[p] for p in ids]
        else:
            kids = [build(g) for g in _quarters(ids, mid)]
            data = [k for k, _ in kids] + [kids[-1][0]] * (4 - len(kids))      # (ascending, the last repeated: data[2] <= data[3], a node)
            boxes = [b for _, b in kids]
        rows = [[b[r] for b in boxes] + [255 if r % 2 == 0 else 0] * (4 - len(boxes)) for r in range(6)]
        nodes[j] = bytes(sum(rows, [])) + bytes(data)
        return j, [min(rows[0]), max(rows[1]), min(rows[2]), max(rows[3]), min(rows[4]), max(rows[5])]

    build(list(range(len(B))))
    return b"".join(nodes), len(nodes)


def _new_section(Pm, P, tags, full=False):
    """a section made from points Pm (metres from the shape), primitives P (p, 4: a b c d; c == d a triangle) and their shape tags. full: a
    full-precision one (FULL-PRECISION SECTIONS: what is left of the game's own, which may span over the 128 m 16-bit points hold)"""
    if full:
        Q = Pm.astype(np.float32).astype(np.float64)
        lo, hi = Q.min(0), Q.max(0)
        step = np.maximum.reduce([(hi - lo) / 250.0, np.full(3, 1e-4), (np.maximum(np.abs(lo), np.abs(hi)) + 1.0) / 30000.0])
        step = step.astype(np.float32).astype(np.float64)
        off, boff, Vb = np.full(3, FULL, np.int64), np.floor(lo / step).astype(np.int64) - 1, Q.astype("<f4").tobytes()
    else:
        off, V, step, boff = _quantize(Pm)
        Q, Vb = (off + V) / SCALE, V.astype("<u2").tobytes()
    C = (Q / step - boff)[P]      # (p, 4, 3) in box steps
    B = np.empty((len(P), 6), np.int64)
    B[:, 0::2] = np.clip(np.floor(C.min(1) - 1e-6), 0, 255)
    B[:, 1::2] = np.clip(np.ceil(C.max(1) + 1e-6), 0, 255)
    tree, bn = _tree8(B)
    nb = (2 * len(P) + 7) // 8
    head = struct.pack("<3i3f3hH", *[int(v) for v in off], *[float(v) for v in step], *[int(v) for v in boff], 0)
    return {"raw": (tree, P.astype(np.uint8).tobytes(), Vb, bytes(nb)), "head": head, "counts": (bn, len(P), len(Vb), nb),
            "tags": np.asarray(tags, np.int64), "lo": Q.min(0), "hi": Q.max(0)}


def _kept(s):
    """a game section copied as it is"""
    sec = s["sec"]
    Pm = sec.metres()
    return {"raw": s["raw"], "head": s["head"], "counts": (sec.bn, sec.pn, 6 * sec.nv, len(s["raw"][3])), "tags": s["tags"], "lo": Pm.min(0), "hi": Pm.max(0)}


def _simd_tree(secs):
    """(the float tree's 128-byte nodes, their count) over sections (their lo, hi): node 0 empty, node 1 the root, depth first"""
    nodes = [None]
    mid = np.array([(s["lo"] + s["hi"]) / 2 for s in secs])

    def build(ids, parent):
        j = len(nodes)
        nodes.append(None)
        box = np.empty((6, 4), np.float64)
        box[0::2], box[1::2] = _FMAX, -_FMAX
        if len(ids) <= 4:
            flags, depth, leaves = 1, 1, len(ids)
            data = list(ids) + [0xFFFFFFFF] * (4 - len(ids))
            for c, i in enumerate(ids): box[0::2, c], box[1::2, c] = secs[i]["lo"], secs[i]["hi"]
        else:
            kids = [build(g, j) for g in _quarters(ids, mid)]
            flags, depth, leaves = 0, 1 + max(k[2] for k in kids), sum(k[3] for k in kids)
            data = [k[0] for k in kids] + [0] * (4 - len(kids))
            for c, k in enumerate(kids): box[:, c] = k[1]
        nodes[j] = box.astype("<f4").tobytes() + struct.pack("<4I", *data) + bytes(4) + struct.pack("<BBBBII", flags, depth, 0, 0, parent, leaves)
        return j, np.array([box[0].min(), box[1].max(), box[2].min(), box[3].max(), box[4].min(), box[5].max()]), depth, leaves

    build(list(range(len(secs))), 0)
    empty = np.empty((6, 4), np.float64)
    empty[0::2], empty[1::2] = _FMAX, -_FMAX
    nodes[0] = empty.astype("<f4").tobytes() + bytes(32)
    return b"".join(nodes), len(nodes)


def _write_mesh(d, base, secs):
    """the TAG0 (bytes) of the mesh at `base` with its sections replaced by `secs` (each {raw, head, counts, tags, lo, hi}): THE FILE, above"""
    size = struct.unpack_from(">I", d, base)[0] & 0x3FFFFFFF
    top = {t: (s, e) for t, s, e in _sections(d, base + 8, base + size)}
    D, items, _ = tagfile(d, base)
    s0, e0 = {t: (s, e) for t, s, e in _sections(d, *top[b"INDX"])}[b"ITEM"]
    rows = [struct.unpack_from("<III", d, o) for o in range(s0 + 12, e0, 12)]
    kind = {}
    for (f, _, _), (name, _, _) in zip(rows, items): kind.setdefault(name, f)
    nsec = len(secs)
    K, Tg = [], []
    for k, s in enumerate(secs):
        t = s["tags"]
        for p in np.nonzero(np.r_[True, t[1:] != t[:-1]])[0]:
            if Tg and Tg[-1] == int(t[p]): continue
            K.append((k << 9) | (int(p) << 1)); Tg.append(int(t[p]))
    K[0] = 0
    K.append((nsec << 9) | 510); Tg.append(0xFFFF)
    tagb = np.zeros(len(K), np.dtype([("k", "<u4"), ("t", "<u2"), ("p", "<u2")]))
    tagb["k"], tagb["t"] = K, Tg
    simd, nn = _simd_tree(secs)
    tag_at = 160
    node_at = _a16(tag_at + 8 * len(K))
    sec_at = _a16(node_at + len(simd))
    at = sec_at + 64 * nsec
    where = [[0] * 4 for _ in secs]
    for part in range(4):
        for k, s in enumerate(secs):
            at = _a16(at)
            where[k][part] = at
            at += len(s["raw"][part])
    data = bytearray(_a16(at))
    data[:160] = d[D:D + 160]
    data[tag_at:tag_at + 8 * len(K)] = tagb.tobytes()
    data[node_at:node_at + len(simd)] = simd
    for k, s in enumerate(secs):
        h = sec_at + 64 * k
        for part in range(4):
            struct.pack_into("<iI", data, h + 8 * part, where[k][part] - (h + 8 * part), s["counts"][part])
            data[where[k][part]:where[k][part] + len(s["raw"][part])] = s["raw"][part]
        data[h + 0x20:h + 0x40] = s["head"]
    data[0x1C] = 9 + max(1, (nsec - 1).bit_length())
    struct.pack_into("<iI", data, 0x60, tag_at - 0x60, len(K))
    struct.pack_into("<qiI", data, 0x68, node_at - 0x68, nn, 0)
    struct.pack_into("<iI", data, 0x88, sec_at - 0x88, nsec)
    struct.pack_into("<q", data, 0x90, 0)
    R = [(0, 0, 0), (kind["hknpMeshShape"], 0, 1), (kind["hknpMeshShape::ShapeTagTableEntry"], tag_at, len(K)),
         (kind["hkcdSimdTreeNamespace::Node"], node_at, nn), (kind["hknpMeshShape::GeometrySection"], sec_at, nsec)]
    for part, name in enumerate(("hknpAabb8TreeNode", "hknpMeshShape::GeometrySection::Primitive", "hkUint8", "hkUint8")):
        R += [(kind[name], where[k][part], s["counts"][part]) for k, s in enumerate(secs)]

    def sect(tag, body, like):
        return struct.pack(">I", (struct.unpack_from(">I", d, like - 8)[0] & 0xC0000000) | (len(body) + 8)) + tag + body

    indx = sect(b"ITEM", b"".join(struct.pack("<III", *r) for r in R), s0)
    body = (bytes(d[top[b"SDKV"][0] - 8:top[b"SDKV"][1]]) + sect(b"DATA", bytes(data), top[b"DATA"][0]) + bytes(d[top[b"TYPE"][0] - 8:top[b"TYPE"][1]])
            + sect(b"INDX", indx, top[b"INDX"][0]))
    return struct.pack(">I", (struct.unpack_from(">I", d, base)[0] & 0xC0000000) | (len(body) + 8)) + b"TAG0" + body


SIZES = 0x28C      # (the .bphsc's size table: a u32 per part, in the offset table's order (it holds 160 from 0x0C): THE SIZE TABLE)


def _replace(d, base, tag):
    """the .bphsc `d` with the embedded file whose TAG0 is at `base` written around the new TAG0 `tag`: its head's sizes, its tables after the
    TAG0 kept, the .bphsc's offset table past it moved and its part's size in the size table (THE SIZE TABLE)"""
    offs = _table(d)
    st = max(o for o in offs if o <= base and d[o:o + 8] == b"Phive\0\1\0")
    nxt = min([o for o in offs if o > st] + [len(d)])
    part = offs.index(st)
    hs, a_old, b_old, end_old = struct.unpack_from("<4I", d, st + 0x0C)
    old_tag = struct.unpack_from(">I", d, base)[0] & 0x3FFFFFFF
    if base != st + hs or end_old != nxt - st or a_old != _a16(hs + old_tag) or not a_old <= b_old <= end_old:
        raise ValueError("the embedded file's head is not as read")
    if struct.unpack_from("<I", d, SIZES + 4 * part)[0] != nxt - st: raise ValueError("the .bphsc's size table is not as read")
    a = _a16(hs + len(tag))
    head = bytearray(d[st:st + hs])
    struct.pack_into("<4I", head, 0x10, a, a + (b_old - a_old), a + (end_old - a_old), a - hs)
    chunk = bytes(head) + tag + bytes(a - hs - len(tag)) + bytes(d[st + a_old:st + end_old])
    grow = len(chunk) - (nxt - st)
    out = bytearray(d[:st]) + chunk + bytes(d[nxt:])
    for i, v in enumerate(offs):
        if v > st: struct.pack_into("<I", out, 0x0C + 4 * i, v + grow)
    struct.pack_into("<I", out, SIZES + 4 * part, len(chunk))
    return out


def remake(d, height, change, memo=None, paint=None):
    """`d` (bytes, an unpacked .bphsc) with its ground meshes made again where change(x, z) moves the ground (THE NEW FLOOR). height(x, z) →
    the new ground's height (nan: none; height(x, z, True) → (it, the change there)), change(x, z) → the level's change there, both at
    absolute x, z as `move` asks. → (new bytes, or None
    when the stamps change no square, {"sections": new, "rewritten": game sections written again with the rest, "dropped": game primitives
    taken out, "quads": new quads, "holes": squares made where no game triangle was}). Raises ValueError when a mesh does not read as expected
    or would need over FLOOR_MAX_SECTIONS. `memo`: a dict kept across calls with the same height and change (the same set place): a mesh
    already made is not made again (a child cell and its adult one hold the same mesh: all 64 of Desert Colossus's). paint(x, z) → the
    terrain's materials there ((p, 4) indices, (p, 4) weights), for the depth where the game had no floor (`_depth`); None: the nearest's"""
    out, info, done = bytearray(d), dict.fromkeys(("sections", "rewritten", "dropped", "quads", "holes"), 0), False
    for base, pos in reversed(shapes(bytes(out))):      # (the last first: an earlier one's place does not move when a later one grows)
        src = bytes(out)
        got = key = None
        if memo is not None:
            size = struct.unpack_from(">I", src, base)[0] & 0x3FFFFFFF
            key = (tuple(pos), hashlib.blake2b(memoryview(src)[base:base + size], digest_size=20).digest())
            got = memo.get(key)
        if got is None:
            one = dict.fromkeys(info, 0)
            got = _remake_one(src, base, pos, height, change, one, paint), one
            if memo is not None: memo[key] = got
        tag, one = got
        for k in info: info[k] += one[k]
        if tag is None: continue
        out = _replace(out, base, tag)
        done = True
    return (bytes(out) if done else None), info


def _remake_one(d, base, pos, height, change, info, paint=None):
    Q, F, B = FLOOR_SQUARE, FLOOR_SQUARE / 4, 4      # (squares of 2 m, heights every 0.5 m, blocks of 4 x 4 squares)
    secs = _read_mesh(d, base)
    n = int(round(FLOOR_CELL / Q))
    here = []      # (sections in the cell: all the game's, full-precision ones too (FULL-PRECISION SECTIONS); one outside is kept as it is)
    for s in secs:
        sec = s["sec"]
        if not sec.pn: here.append(False); continue
        lo, hi = sec.metres().min(0), sec.metres().max(0)
        here.append(bool(lo[0] > -1 and lo[2] > -1 and hi[0] < FLOOR_CELL + 1 and hi[2] < FLOOR_CELL + 1))
    if not any(here): return None
    cl = lambda X, Z: change(X + pos[0], Z + pos[2])
    p = np.arange(2 * n + 1) * (Q / 2)
    X, Z = np.meshgrid(p, p, indexing="ij")
    ch = np.abs(cl(X.ravel(), Z.ravel()).reshape(X.shape)) > FLOOR_EPS
    c3 = ch[:-1, :-1] | ch[1:, :-1] | ch[:-1, 1:] | ch[1:, 1:]
    shaped = (c3[0::2, 0::2] | c3[1::2, 0::2] | c3[0::2, 1::2] | c3[1::2, 1::2]).ravel()
    if not shaped.any(): return None
    tri, owner = [], []
    for k, s in enumerate(secs):
        if not here[k]: continue
        T, prim = _tris(s["sec"])
        tri.append(T); owner.append(np.stack([np.full(len(prim), k), prim], 1))
    T, owner = np.concatenate(tri), np.concatenate(owner)
    t, sq = _overlap(T, n, Q)
    drop = np.zeros((len(secs), 256), bool)
    hit = shaped[sq]
    drop[owner[t[hit], 0], owner[t[hit], 1]] = True
    gone = drop[owner[t, 0], owner[t, 1]]      # (pairs of a dropped primitive's triangle)
    covered = np.zeros(n * n, bool); covered[sq[gone]] = True
    anyt = np.zeros(n * n, bool); anyt[sq] = True
    tagof = np.full((len(secs), 256), -1, np.int64)
    for k, s in enumerate(secs): tagof[k, :s["sec"].pn] = s["tags"]
    tg = np.full(n * n, -1, np.int64)
    tg[sq] = tagof[owner[t, 0], owner[t, 1]]
    redo = (shaped | covered).reshape(n, n)
    ii, kk = np.nonzero(redo)
    sl = (int(ii.min()), int(ii.max()) + 1, int(kk.min()), int(kk.max()) + 1)
    xs = np.arange(sl[0] * Q, sl[1] * Q + F / 2, F); zs = np.arange(sl[2] * Q, sl[3] * Q + F / 2, F)
    GX, GZ = np.meshgrid(xs, zs, indexing="ij")
    H, dy = height(GX.ravel() + pos[0], GZ.ravel() + pos[2], True)      # (the new ground and the change there: the old ground is their difference)
    H, dy = H.reshape(GX.shape) - pos[1], dy.reshape(GX.shape)
    mine = redo.ravel()[sq]      # (the game's triangles over the squares made again: how deep its floor lay there)
    pl = None if paint is None else (lambda X, Z: paint(X + pos[0], Z + pos[2]))
    H = H + np.minimum(_depth(T, t[mine], sq[mine], n, sl, xs, zs, H - dy, pl), -FLOOR_UNDER)      # (WHERE THINGS STAND)
    w, h = sl[1] - sl[0], sl[3] - sl[2]
    fsq = np.ones((w, h), bool)
    for a in range(5):
        for b in range(5): fsq &= np.isfinite(H[a::4, b::4])[:w, :h]
    make = np.zeros((n, n), bool)
    make[sl[0]:sl[1], sl[2]:sl[3]] = redo[sl[0]:sl[1], sl[2]:sl[3]] & fsq
    info["holes"] += int((make.ravel() & ~anyt).sum())
    tg = tg.reshape(n, n)
    if (tg < 0).all(): tg[:] = int(np.bincount(np.concatenate([s["tags"] for s in secs])).argmax())
    while ((tg < 0) & make).any():      # (no game primitive over it: the nearest square's material)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            src = np.roll(tg, (dx, dz), (0, 1))
            take = (tg < 0) & (src >= 0)
            tg[take] = src[take]
    new = []
    for bi in range(sl[0] // B, (sl[1] - 1) // B + 1):
        for bk in range(sl[2] // B, (sl[3] - 1) // B + 1):
            m = make[bi * B:(bi + 1) * B, bk * B:(bk + 1) * B]
            if m.any(): new += _block((bi * B - sl[0]) * 4, (bk * B - sl[2]) * 4, m, H, xs, zs, tg[bi * B:(bi + 1) * B, bk * B:(bk + 1) * B])
    allsec = []
    for k, s in enumerate(secs):
        sec = s["sec"]
        if not sec.pn: continue
        g = drop[k, :sec.pn]
        if not g.any(): allsec.append(_kept(s)); continue
        info["dropped"] += int(g.sum())
        left = np.nonzero(~g)[0]
        if not len(left): continue
        P = sec.P[left]
        used, inv = np.unique(P, return_inverse=True)
        allsec.append(_new_section(sec.metres()[used], inv.reshape(P.shape), s["tags"][left], sec.flt))
        info["rewritten"] += 1
    allsec += new
    if len(allsec) > FLOOR_MAX_SECTIONS: raise ValueError("the new floor needs %d sections (the most: %d)" % (len(allsec), FLOOR_MAX_SECTIONS))
    info["sections"] += len(new)
    info["quads"] += int(sum(len(s["tags"]) for s in new))
    return _write_mesh(d, base, allsec)


FLOOR_DEPTH_MAX = 1.0      # metres: a game triangle further from the old ground than this is another layer, not the floor there (it lies 0 to 0.25 m under)


def _depth(T, t, sq, n, sl, xs, zs, old, paint=None):
    """the game's own floor minus the old ground (metres; under 0 below it: THE SAND, above) at each 0.5 m point (xs, zs) of the squares sl,
    from its triangles T over the squares sq (pairs t, sq of `_overlap`), the one nearest the old ground `old`. Where the game had no floor
    (a piece stood there): by the terrain's paint (`_by_paint`), else its square's nearest square's mean"""
    w, h = sl[1] - sl[0], sl[3] - sl[2]
    nz, flat = len(zs), old.ravel()
    best, val, got = np.full(old.size, np.inf), np.full(old.size, np.nan), []
    u = np.arange(5)
    ua, ub = np.repeat(u, 5), np.tile(u, 5)      # (a square's 5 x 5 points)
    for c in range(0, len(t), 32768):
        tt, ss = t[c:c + 32768], sq[c:c + 32768]
        gi = (4 * (ss // n - sl[0]))[:, None] + ua[None]
        gk = (4 * (ss % n - sl[2]))[:, None] + ub[None]
        px, pz = xs[gi], zs[gk]
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = [T[tt, i].T[:, :, None] for i in range(3)]
        det = (bz - cz) * (ax - cx) + (cx - bx) * (az - cz)
        with np.errstate(divide="ignore", invalid="ignore"):
            l1 = ((bz - cz) * (px - cx) + (cx - bx) * (pz - cz)) / det
            l2 = ((cz - az) * (px - cx) + (ax - cx) * (pz - cz)) / det
        l3 = 1 - l1 - l2
        inside = (l1 >= -1e-6) & (l2 >= -1e-6) & (l3 >= -1e-6) & (np.abs(det) > 1e-12)
        idx = (gi * nz + gk)[inside]
        dy = (l1 * ay + l2 * by + l3 * cy)[inside] - flat[idx]
        ok = np.abs(dy) < FLOOR_DEPTH_MAX
        idx, dy = idx[ok], dy[ok]
        np.minimum.at(best, idx, np.abs(dy))
        got.append((idx, dy))
    for idx, dy in got:
        take = np.abs(dy) == best[idx]
        val[idx[take]] = dy[take]
    V = val.reshape(old.shape)
    if paint is not None and np.isnan(V).any() and np.isfinite(V).any(): V = _by_paint(V, paint, xs, zs)
    S = V[:4 * w, :4 * h].reshape(w, 4, h, 4)
    fin = np.isfinite(S)
    cnt = fin.sum((1, 3))
    mean = np.where(cnt > 0, np.where(fin, S, 0.0).sum((1, 3)) / np.maximum(cnt, 1), np.nan)
    if not cnt.any(): mean[:] = 0.0
    while np.isnan(mean).any():      # (no game floor in the square: the nearest square's)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            src = np.full_like(mean, np.nan)
            src[max(dx, 0):w + min(dx, 0), max(dz, 0):h + min(dz, 0)] = mean[max(-dx, 0):w - max(dx, 0), max(-dz, 0):h - max(dz, 0)]
            take = np.isnan(mean) & np.isfinite(src)
            mean[take] = src[take]
    fill = mean[np.minimum(np.arange(V.shape[0]) // 4, w - 1)[:, None], np.minimum(np.arange(V.shape[1]) // 4, h - 1)[None, :]]
    return np.where(np.isfinite(V), V, fill)


FLOOR_PAINT_SEEN = 200      # points of the game's floor a material must be seen on before its depth is trusted


def _by_paint(V, paint, xs, zs):
    """V (depths at the points xs x zs, nan where the game had no floor) with its gaps filled from the terrain's paint, by the game's own rule
    read off V's known points: each material has a depth, a point's is theirs weighed by their weights there (Desert Colossus: its soft sand,
    material 22, 0.20 m at full weight, every other 0 m; read over 96,856 points of 10 cells, tasks/GROUND.md 11). Fitted (least squares) on
    the known points; a gap whose materials were not seen on FLOOR_PAINT_SEEN known points stays nan"""
    v = V.ravel()
    known, gap = np.nonzero(np.isfinite(v))[0], np.nonzero(np.isnan(v))[0]
    known = known[::max(1, len(known) // 50000)]      # (enough to fit a few materials' depths)
    at = np.concatenate([known, gap])      # (the paint is read only there)
    i, j = np.unravel_index(at, V.shape)
    ids, wts = paint(xs[i], zs[j])
    ids = np.asarray(ids, np.int64) & 0x7F
    wts = np.asarray(wts, np.float64)
    tot = wts.sum(1)
    wts = wts / np.maximum(tot, 1)[:, None]
    u, inv = np.unique(ids, return_inverse=True)      # (the materials there: a few)
    inv, row = inv.reshape(ids.shape), np.arange(len(at))
    W = np.zeros((len(at), len(u)))
    for c in range(4): W[row, inv[:, c]] += wts[:, c]      # (a point's four slots: each row once a slot)
    k = np.nonzero(tot[:len(known)] > 0)[0]
    seen = (W[k] > 0).sum(0) >= FLOOR_PAINT_SEEN
    if not seen.any(): return V
    coef = np.zeros(len(u))
    coef[seen] = np.linalg.lstsq(W[k][:, seen], v[known[k]], rcond=None)[0]
    g = np.arange(len(known), len(at))
    ok = g[(tot[g] > 0) & ~((W[g] > 0) & ~seen[None, :]).any(1)]
    out = v.copy()
    out[at[ok]] = W[ok] @ coef
    return out.reshape(V.shape)


def _block(fi0, fk0, m, H, xs, zs, tg):
    """the new sections of one 8 m block: its made squares m (4 x 4), the heights H every 0.5 m (the block's first at fi0, fk0), its squares'
    tags tg. Quads of 2, 1 or 0.5 m (4, 2, 1 points a side), the coarsest within FLOOR_TOL; up to 8 x 8 quads a section"""
    si, sk = np.nonzero(m)
    for r in (4, 2, 1):
        o = np.arange(0, 4, r)
        A = ((fi0 + 4 * si)[:, None, None] + o[None, :, None] + 0 * o[None, None, :]).ravel()
        C = ((fk0 + 4 * sk)[:, None, None] + 0 * o[None, :, None] + o[None, None, :]).ravel()
        u = np.arange(r + 1)
        true = H[A[:, None, None] + u[None, :, None], C[:, None, None] + u[None, None, :]]
        U, V = np.meshgrid(u / r, u / r, indexing="ij")
        d0, d1 = _diag(true[:, :1, :1], true[:, -1:, :1], true[:, :1, -1:], true[:, -1:, -1:], U[None], V[None])
        e0, e1 = np.abs(d0 - true).max((1, 2)), np.abs(d1 - true).max((1, 2))
        if r == 1 or max(e0.max(), e1.max()) <= FLOOR_TOL or np.minimum(e0, e1).max() <= FLOOR_TOL: break
    low1 = (true[:, -1, 0] + true[:, 0, -1]) < (true[:, 0, 0] + true[:, -1, -1])      # (a tie goes to the lower diagonal: WHERE THINGS STAND)
    diag = np.where(e1 != e0, e1 < e0, low1)
    side = 8 * r      # (points a section side: 8 quads)
    key = ((A - fi0) // side) * 64 + (C - fk0) // side
    out = []
    for g in np.unique(key):
        q = np.nonzero(key == g)[0]
        a, c, dg = A[q], C[q], diag[q]
        cs = np.concatenate([np.stack([a, c], 1), np.stack([a + r, c], 1), np.stack([a + r, c + r], 1), np.stack([a, c + r], 1)])
        uc, inv = np.unique(cs[:, 0] * 100000 + cs[:, 1], return_inverse=True)
        inv = inv.reshape(4, -1).T      # (quad, corner 00 10 11 01)
        pa, pc = uc // 100000, uc % 100000
        Pm = np.stack([xs[pa], H[pa, pc], zs[pc]], 1)
        p00, p10, p11, p01 = inv.T
        # the game's normals point up (cross(b - a, c - a).y > 0): (00, 01, 11) and (00, 11, 10), or across the other way (10, 00, 01), (10, 01, 11)
        P = np.where(dg[:, None], np.stack([p10, p00, p01, p11], 1), np.stack([p00, p01, p11, p10], 1))
        out.append(_new_section(Pm, P, tg[(a - fi0) // 4, (c - fk0) // 4]))
    return out

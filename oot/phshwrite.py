r"""A piece's collision mesh (.bphsh, oot/phsh.py has the layout) written WHOLE from a list of triangles, so a cut can add faces.

    write(like, points, tris, tags, interior=None) -> bytes
        like      the original file (decompressed): everything that is not geometry comes from it (the Phive header and its
                  material and layer tables, the Havok type table, the shape's fixed fields)
        points    (n, 3) metres, the piece's own frame; points in the same 1/512 m step are one point
        tris      (m, 3) point numbers, wound as the game's (oot/phsh.py's Mesh.triangles() gives them back so)
        tags      (m,) the shape tag of each triangle: its row in the file's material table (oot/climb.py reads that table)
        interior  (m,) 0 or 1, each triangle's interiorPrimitiveBitField bit (INTERIOR below); 0 when not given
      Triangles of no size at 1/512 m are dropped (the game's reader skips them too). Raises PhshError on a tag past the
      material table, a point number not there, no triangles left, a point not a number.
    per_triangle(data) -> (tags, interior bits) of a file's triangles, in Mesh.triangles() order (to write them back)
    sections(data) -> [Section]; encode(like, sections, tree=None) -> bytes: a file from sections, each of which may leave
      its tree, bitScale8Inv / bitOffset and box to be made; steps8(lo, hi), bvh(...), top_tree(boxes) make them.

WHAT THE FILE IS, and how each rule is known (each checked over the game's 5,877 files: tests/test_phshwrite.py):
  DATA, in this order, each array starting on 16 bytes: the shape (160 bytes, the same in every file but +0x1C
    numShapeKeyBits and its views), the shapeTagTable, the top tree's nodes, the sections (64 bytes each), then every
    section's sectionBvh, then every section's primitives, every vertexBuffer, every interiorPrimitiveBitField. The ITEM
    table lists them so (null, shape, tags, nodes, sections, then n of each). The TYPE section is the same bytes in all
    5,877 files and is copied; so are SDKV and the flag bits of each section head. The Phive header's tables start on 16
    bytes after the tag file (+0x1C is its padded size). PROOF: encode(sections(f), the file's own top tree) == f byte for
    byte for all 5,877 files, with the header, tag table, key bits, offsets, sizes, ITEM table and padding made.
  numShapeKeyBits = 9 + ceil(log2(sections)) (9 for one). A key = section << 9 | primitive << 1 | which triangle.
  shapeTagTable: an entry {key, tag, 0} where the tag changes, the first at key 0, the last {sections << 9 | 510, 0xFFFF}.
    Its keys are all even: a quad's two triangles always have one tag.
  vertexBuffer: u16 x y z over sectionOffset (the section's lowest point in 1/512 m steps: the smallest u16 is 0 on each
    axis). The LAST section's buffer has 2 zero bytes more (every one of the 5,877 files; no other section has them).
    Full-precision sections (oot/phsh.py): f32 x y z, sectionOffset 0x7FFFFFFF three times.
  interiorPrimitiveBitField: ceil(primitives / 4) bytes, 2 bits a primitive from the low bits up, the first for (a b c),
    the second for (a c d); a triangle primitive never has the second. Bits past the last primitive are 0.
  sectionBvh (hknpAabb8TreeNode, 28 bytes): node 0 is the root, nodes numbered depth first. A box byte is floor (low) or
    ceil (high) of the points in 8-bit steps (147,019 of 147,169 leaf boxes in 294 files; the rest one off, float
    rounding). An unused slot is (255, 0, 255, 0, 255, 0). A LEAF is marked by data[2] > data[3] (oot/phsh.py), and the
    game orders a leaf's entries so: one primitive [p, 0, 1, 0], two [p, q, 1, 0], three [p, q, r, 0] with r > 0. An
    inner node lists its children rising, padded [a, b, c, c] or [a, b, 0, 0].
  bitScale8Inv / bitOffset from the section's box lo..hi, in float32: l = lo - 0.0025, h = hi + 0.0025,
    s = max(h - l, |l|) / 255, l2 = l - s, h2 = h + s, scale = 255 / (h2 - l2), bitScale8Inv = 1 / scale,
    bitOffset = round(l2 * scale). Made from each section's own top-tree box this gives 96,700 of the 100,611 axes
    bit for bit and the offset in 99,972 (the rest are a few ulps off: the box the game used is not always the one it
    stored). The room a side is at least 255/257 of a step, so the rounded offset never cuts a point.
  Top tree (hkcdSimdTree, 128-byte nodes): node 0 is empty (every box 0x7f7fffee .. 0xff7fffee, the rest 0), the root is
    node 1; root 1, firstFree 0, firstDeferredFree 0, isCompact 1, capacity 0. A leaf (flags 1) holds up to four
    sections (data = section numbers, unused 0xFFFFFFFF); an inner node (flags 0) child node numbers (unused 0), its boxes
    the children's. maxDepth 1 for a leaf, one more than the deepest child above; parent; numLeaves = sections below.
    One section: an inner root over one leaf (3 nodes); two to four: the root is the leaf. Made from the boxes, it equals
    the game's in all 4,921 files of one or four sections.
  Sections: the game makes 1, 4, 7, 10, 13 ... sections (5,869 of 5,877 files; 6 or 9 in the rest): it splits a mesh in
    four until each part fits: at most 256 points and 256 primitives (their numbers are bytes) within 128 m (65,535
    steps); a single primitive wider than that is a full-precision section. This writer splits the same way (in two along
    the widest axis of the primitives' centres, twice), numbers the sections depth first and puts runs of them in leaves.
  Quads: 84% of the game's triangles are in quads, joining two triangles of one tag that share an edge, at any angle
    (fold 0 to 180 degrees, 5% not convex); only 846 of 23,664 lone triangles (294 files) lie next to another lone one in
    their section. This writer joins greedily: triangles sharing an edge and a tag, in input order.

NOT THE GAME'S, so a file written from the game's own triangles is sound but not the game's bytes:
  - its tree builders: the section trees split by cost, not in halves (the rock's root holds 59, 60, 59 and 48
    primitives; 9-primitive sections' roots hold 4, 4 and 1, the 1 the farthest out); 85 of 33,537 section trees come out the same. Its top
    tree over more than four sections is grouped its own way (96 of 956 the same). Its order of points and primitives is
    its source's. With the game's own section trees and the rest made, 4,384 of 5,877 files come out byte for byte (the
    others for the few-ulps steps above, or for a top tree over more than four sections); with everything made, 15.
  - INTERIOR: what the bits mean is NOT known. Ruled out against the files: the triangle's edges being boundary, convex,
    flat or concave; lying on the convex hull of its section or of the shape; every edge shared inside its section;
    greedy covers of the points in primitive or tree order; area; facing. About 40% of triangles have it; files with none
    exist (Land_DampeGrave_Arch_A_01__StairSlope), so 0 is a value the game ships for any triangle. Kept as given; new
    triangles get 0 unless the caller says.
Speed: 5,090 triangles in about 32 ms; all 5,877 files (5,291,353 triangles) in 42 s. All 5,877 written from their own
triangles read back to the same triangles, tags and bits with sound trees (2026-12-01). The game has NOT yet been seen to
load a file this module wrote."""
import math
import struct

import numpy as np

from .phsh import FULL, PhshError, _tag

ALIGN = 16
SHAPE_SIZE = 0xA0
NODE = 28
TNODE = 128
SECTION = 64
MAX_VERTS = 256
MAX_PRIMS = 256
RANGE16 = 65535
PAD = 0.0025                       # (metres a side the game adds to a section's box before the 8-bit steps)
EMPTY8 = bytes((255, 0, 255, 0, 255, 0))
FMAX = struct.pack("<I", 0x7f7fffee)      # (an unused top-tree box: lo, as the game writes it)
FMIN = struct.pack("<I", 0xff7fffee)      # (and hi)
NOLEAF = 0xFFFFFFFF


def _al(n):
    return (n + ALIGN - 1) & ~(ALIGN - 1)


class Section:
    """one geometry section. `raw` (n, 3) u16 steps over `offset` (3,) in 1/512 m, or `full` with `points` (n, 3) f32 metres;
    `prims` (m, 4) vertex numbers; `tags` (m,) shape tags; `interior` (m,) 2-bit values. Left None, the encoder makes them:
    `s8`, `o8` (bitScale8Inv, bitOffset), `bvh` (the tree's bytes), `box` ((lo, hi) float32: the section's box in the top tree)"""

    def __init__(self, prims, tags, interior, raw=None, offset=None, points=None, s8=None, o8=None, bvh=None, box=None):
        self.prims = np.asarray(prims, dtype=np.int64).reshape(-1, 4)
        self.tags = np.asarray(tags, dtype=np.int64).reshape(-1)
        self.interior = np.asarray(interior, dtype=np.int64).reshape(-1)
        self.full = raw is None
        self.raw = None if raw is None else np.asarray(raw, dtype=np.int64).reshape(-1, 3)
        self.offset = None if offset is None else np.asarray(offset, dtype=np.int64)
        self.points = None if points is None else np.asarray(points, dtype=np.float32).reshape(-1, 3)
        self.s8, self.o8, self.bvh, self.box = s8, o8, bvh, box

    def metres(self):
        """the points in metres, float64 (exactly what the reader gives)"""
        if self.full: return self.points.astype(np.float64)
        return (self.raw + self.offset) / 512.0


# ------------------------------------------------------------------------------------------------------------------ reading
def _view(b, at):
    off, n = struct.unpack_from("<ii", b, at)
    return at + off, n


def _tags_of_keys(table, ns, counts):
    """per section, the tag of each primitive, from the shapeTagTable"""
    keys = np.array([k for k, _ in table], dtype=np.int64)
    vals = np.array([t for _, t in table], dtype=np.int64)
    out = []
    for k in range(ns):
        pk = (k << 9) | (np.arange(counts[k], dtype=np.int64) << 1)
        out.append(vals[np.searchsorted(keys, pk, side="right") - 1] if len(pk) else np.zeros(0, np.int64))
    return out


def _table(b, D):
    at, n = _view(b, D + 0x60)
    return [struct.unpack_from("<IH", b, at + 8 * i) for i in range(n)]


def materials(data):
    """how many rows the file's material table has (what a tag may be)"""
    return struct.unpack_from("<I", data, 0x20)[0] // 16


def sections(data):
    """the file's sections as stored, with the tree bytes, the 8-bit steps and the top tree's boxes: encode() gives the file back"""
    b = bytes(data)
    D, _ = _tag(b)
    if b[D + 0x18] != 7: raise PhshError(f"shape type {b[D + 0x18]}, not a mesh")
    at, ns = _view(b, D + 0x88)
    raw_secs = []
    for i in range(ns):
        g = at + i * SECTION
        raw_secs.append((g, _view(b, g), _view(b, g + 8), _view(b, g + 16), _view(b, g + 24)))
    tags = _tags_of_keys(_table(b, D), ns, [x[2][1] for x in raw_secs])
    boxes = {}
    off, = struct.unpack_from("<q", b, D + 0x68)
    cnt, = struct.unpack_from("<i", b, D + 0x70)
    for i in range(cnt):
        o = D + 0x68 + off + TNODE * i
        if not b[o + 0x74] & 1: continue
        f = np.frombuffer(b, "<f4", 24, o).reshape(6, 4)
        for c, s in enumerate(struct.unpack_from("<4I", b, o + 0x60)):
            if s != NOLEAF and f[0][c] <= f[1][c]:
                boxes[s] = (np.array([f[0][c], f[2][c], f[4][c]], np.float32), np.array([f[1][c], f[3][c], f[5][c]], np.float32))
    out = []
    for k, (g, (bv, nb), (pr, npr), (vb, nvb), (ib, nib)) in enumerate(raw_secs):
        so = np.array(struct.unpack_from("<3i", b, g + 0x20), dtype=np.int64)
        prims = np.frombuffer(b, np.uint8, npr * 4, pr).reshape(-1, 4).astype(np.int64)
        bits = np.frombuffer(b, np.uint8, nib, ib)
        inter = (bits[np.arange(npr) // 4] >> (2 * (np.arange(npr) % 4))) & 3 if npr else np.zeros(0, np.int64)
        kw = dict(s8=np.frombuffer(b, "<f4", 3, g + 0x2C).copy(), o8=np.frombuffer(b, "<i2", 3, g + 0x38).astype(np.int64),
                  bvh=b[bv:bv + nb * NODE], box=boxes.get(k))
        if (so == FULL).all():
            s = Section(prims, tags[k], inter, points=np.frombuffer(b, "<f4", nvb // 4, vb).reshape(-1, 3), **kw)
        else:
            s = Section(prims, tags[k], inter, raw=np.frombuffer(b, "<u2", (nvb // 6) * 3, vb).reshape(-1, 3), offset=so, **kw)
        out.append(s)
    return out


def tree_of(data):
    """the file's top tree's node bytes, as stored"""
    b = bytes(data)
    D, _ = _tag(b)
    off, = struct.unpack_from("<q", b, D + 0x68)
    cnt, = struct.unpack_from("<i", b, D + 0x70)
    return b[D + 0x68 + off:D + 0x68 + off + TNODE * cnt]


def per_triangle(data):
    """(tags, interior bits) of every triangle of the file, in the order oot/phsh.py's Mesh.triangles() gives them"""
    tg, bits = [], []
    for s in sections(data):
        for (a, b_, c, d), t, v in zip(s.prims, s.tags, s.interior):
            if a == b_ or b_ == c or a == c: continue
            tg.append(t); bits.append(v & 1)
            if c != d and a != d: tg.append(t); bits.append(v >> 1 & 1)
    return np.array(tg, dtype=np.int64), np.array(bits, dtype=np.int64)


def tags(data):
    """the tag of every triangle of the file, in the order oot/phsh.py's Mesh.triangles() gives them"""
    return per_triangle(data)[0]


# --------------------------------------------------------------------------------------------------------------- 8-bit steps
def steps8(lo, hi):
    """(bitScale8Inv f32 (3,), bitOffset (3,)) for a section box lo..hi metres, in float32 as the game's (WHAT THE WRITER MAKES
    above). The room a side, max(h - l, |l|) / 255, is at least 255/257 of a step, so rounding the offset never cuts a point."""
    f = np.float32
    lo = np.asarray(lo, dtype=f); hi = np.asarray(hi, dtype=f)
    l = lo - f(PAD); h = hi + f(PAD)
    s = np.maximum(h - l, np.abs(l)) / f(255)
    l2 = l - s; h2 = h + s
    scale = f(255) / (h2 - l2)
    o8 = np.rint(l2 * scale).astype(np.int64)
    if (np.abs(o8) > 32767).any(): raise PhshError("a section too far out for its 8-bit tree")
    return (f(1) / scale).astype(f), o8


def _box8(pts, s8, o8):
    """(lo, hi) bytes (k, 3) of boxes of points (k, j, 3) metres"""
    s8 = s8.astype(np.float64)
    lo = np.floor(pts.min(1) / s8 - o8); hi = np.ceil(pts.max(1) / s8 - o8)
    return np.clip(lo, 0, 255).astype(np.int64), np.clip(hi, 0, 255).astype(np.int64)


# ------------------------------------------------------------------------------------------------------------------- trees
def _split(idx, cen, size):
    """idx in two along the widest axis of their centres, the first part a multiple of `size` (full leaves)"""
    c = cen[idx]
    ax = int(np.argmax(c.max(0) - c.min(0)))
    order = idx[np.argsort(c[:, ax], kind="stable")]
    n = len(order)
    cut = max(size, min(n - 1, int(round(n / 2 / size)) * size)) if n > size else n // 2
    return order[:cut], order[cut:]


def _quarters(idx, cen, size):
    out = []
    for half in _split(idx, cen, size):
        out.extend(_split(half, cen, size) if len(half) > size else [half])
    return [g for g in out if len(g)]


def bvh(prims, pts, s8, o8):
    """a section's tree bytes: (lo, hi) byte boxes of each primitive, four to a leaf"""
    m = len(prims)
    if not m: raise PhshError("a section with no primitives")
    lo, hi = _box8(pts[prims], s8, o8)
    cen = (lo + hi).astype(np.float64)
    nodes = []

    def build(idx):
        me = len(nodes)
        nodes.append(None)
        if len(idx) <= 4:
            ent = [int(i) for i in idx]
            if len(ent) == 3 and ent[2] == 0: ent[0], ent[2] = ent[2], ent[0]
            if len(ent) == 4 and ent[2] <= ent[3]: ent[2], ent[3] = ent[3], ent[2]
            boxes = [(lo[i], hi[i]) for i in ent]
            data = ent + {1: [0, 1, 0], 2: [1, 0], 3: [0], 4: []}[len(ent)]
            nodes[me] = (boxes, data)
            return lo[idx].min(0), hi[idx].max(0)
        kids = _quarters(idx, cen, 4)
        boxes, data = [], []
        for g in kids:
            data.append(len(nodes))
            boxes.append(build(g))
        data += [data[-1]] * (4 - len(data)) if len(data) == 3 else [0] * (4 - len(data))
        nodes[me] = (boxes, data)
        return np.min([x[0] for x in boxes], 0), np.max([x[1] for x in boxes], 0)

    build(np.arange(m))
    out = bytearray()
    for boxes, data in nodes:
        n = bytearray(NODE)
        for c in range(4):
            if c < len(boxes):
                l, h = boxes[c]
                n[c], n[4 + c], n[8 + c], n[12 + c], n[16 + c], n[20 + c] = l[0], h[0], l[1], h[1], l[2], h[2]
            else:
                n[c], n[4 + c], n[8 + c], n[12 + c], n[16 + c], n[20 + c] = EMPTY8
        n[24:28] = bytes(data)
        out += n
    return bytes(out)


def _tnode(boxes, data, leaf, depth, parent, leaves):
    n = bytearray(TNODE)
    for c in range(4):
        if c < len(boxes):
            lo, hi = boxes[c]
            for a in range(3):
                struct.pack_into("<f", n, 0x20 * a + 4 * c, lo[a]); struct.pack_into("<f", n, 0x20 * a + 0x10 + 4 * c, hi[a])
        else:
            for a in range(3):
                n[0x20 * a + 4 * c:0x20 * a + 4 * c + 4] = FMAX; n[0x20 * a + 0x10 + 4 * c:0x20 * a + 0x14 + 4 * c] = FMIN
    d = list(data) + [NOLEAF if leaf else 0] * (4 - len(data))
    struct.pack_into("<4I", n, 0x60, *d)
    n[0x74], n[0x75] = int(leaf), depth
    struct.pack_into("<II", n, 0x78, parent, leaves)
    return bytes(n)


def top_tree(boxes, groups=None):
    """the top tree's node bytes over the sections' boxes [(lo, hi)]. `groups`: a nested list of section numbers (the split
    that made the sections: a list of up to four parts, each a section number or such a list); None: sections in fours"""
    ns = len(boxes)
    if groups is None:
        groups = list(range(ns))
        while len(groups) > 4: groups = [groups[i:i + 4] for i in range(0, len(groups), 4)]
    nodes = [_tnode([], [], False, 0, 0, 0)]

    def flat(g): return [g] if isinstance(g, (int, np.integer)) else [x for y in g for x in flat(y)]

    def box(g):
        s = flat(g)
        return np.min([boxes[i][0] for i in s], 0), np.max([boxes[i][1] for i in s], 0)

    def make(g, parent):
        """g: a list of parts; → (node number, depth)"""
        me = len(nodes)
        nodes.append(None)
        g = list(g)
        if all(isinstance(x, (int, np.integer)) for x in g):
            nodes[me] = _tnode([boxes[i] for i in g], [int(i) for i in g], True, 1, parent, len(g))
            return me, 1
        kids, runs, cur = [], [], []      # (lone sections next to each other share one leaf)
        for x in g:
            if isinstance(x, (int, np.integer)): cur.append(x)
            else:
                if cur: runs.append(cur); cur = []
                runs.append(x)
        if cur: runs.append(cur)
        data, kb, depth = [], [], 0
        for r in runs:
            n, d = make(r, me)
            data.append(n); kb.append(box(r)); depth = max(depth, d)
        nodes[me] = _tnode(kb, data, False, depth + 1, parent, len(flat(g)))
        return me, depth + 1

    if ns == 1:
        nodes.append(None)
        nodes.append(_tnode([boxes[0]], [0], True, 1, 1, 1))
        nodes[1] = _tnode([boxes[0]], [2], False, 2, 0, 1)
    else:
        make(groups, 0)
    return b"".join(nodes)


# ------------------------------------------------------------------------------------------------------------------ encoding
def _items(like):
    """the type numbers of the ITEM table's kinds, from the original file: shape, tag entry, node, section, aabb8 node,
    primitive, u8 (its items: null, shape, tags, nodes, sections, then n of each array)"""
    o = struct.unpack_from("<I", like, 0x0C)[0]
    i = like.find(b"ITEM", o)
    if i < 0: raise PhshError("no ITEM table")
    D, _ = _tag(like)
    n = _view(like, D + 0x88)[1]
    t = lambda k: struct.unpack_from("<I", like, i + 4 + 12 * k)[0] & 0xFFFFFF
    return t(1), t(2), t(3), t(4), t(5), t(5 + n), t(5 + 2 * n)


def _fill(sec):
    """make what a section leaves to the encoder"""
    pts = sec.metres()
    if sec.box is None:
        sec.box = (pts.min(0).astype(np.float32), pts.max(0).astype(np.float32))
        lo64, hi64 = sec.box[0].astype(np.float64), sec.box[1].astype(np.float64)
        sec.box = (np.where(lo64 > pts.min(0), np.nextafter(sec.box[0], np.float32(-np.inf)), sec.box[0]),
                   np.where(hi64 < pts.max(0), np.nextafter(sec.box[1], np.float32(np.inf)), sec.box[1]))
    if sec.s8 is None or sec.o8 is None: sec.s8, sec.o8 = steps8(sec.box[0], sec.box[1])
    if sec.bvh is None: sec.bvh = bvh(sec.prims, pts, np.asarray(sec.s8, np.float32), np.asarray(sec.o8))
    return sec


def encode(like, secs, tree=None, groups=None):
    """the whole file: `like`'s header, tables and type table, these sections' geometry. `tree`: the top tree's node bytes
    (None: made over the sections' boxes, `groups` as top_tree)"""
    like = bytes(like)
    ns = len(secs)
    if not ns: raise PhshError("no sections")
    if ns > 1 << 23: raise PhshError("too many sections")
    for s in secs:
        _fill(s)
        if len(s.prims) > MAX_PRIMS or (len(s.prims) and s.prims.max() >= min(MAX_VERTS, len(s.metres()))):
            raise PhshError("a section past 256 primitives or naming a point it has not")
    t_shape, t_tag, t_node, t_sec, t_aabb, t_prim, t_u8 = _items(like)
    if tree is None: tree = top_tree([s.box for s in secs], groups)
    D, _ = _tag(like)

    # shapeTagTable
    table, last = [], None
    for k, s in enumerate(secs):
        for i, t in enumerate(s.tags):
            if t != last:
                table.append(((k << 9) | (i << 1), int(t))); last = t
    if not table or table[0][0] != 0: raise PhshError("no primitives")
    table.append(((ns << 9) | 510, 0xFFFF))

    # layout
    at = {}
    pos = SHAPE_SIZE
    at["tags"] = pos; pos = _al(pos + 8 * len(table))
    at["tree"] = pos; pos = _al(pos + len(tree))
    at["secs"] = pos; pos = _al(pos + SECTION * ns)
    blobs = {"bvh": [], "prims": [], "verts": [], "bits": []}
    for k, s in enumerate(secs):
        blobs["bvh"].append(bytes(s.bvh))
        blobs["prims"].append(s.prims.astype(np.uint8).tobytes())
        if s.full: blobs["verts"].append(s.points.astype("<f4").tobytes())
        else:
            if s.raw.size and (s.raw.min() < 0 or s.raw.max() > RANGE16): raise PhshError("a point past the section's 16-bit range")
            blobs["verts"].append(s.raw.astype("<u2").tobytes() + (b"\0\0" if k == ns - 1 else b""))   # (the last only)
        n = len(s.prims)
        bits = np.zeros((n + 3) // 4, dtype=np.uint8)
        for i, v in enumerate(s.interior): bits[i // 4] |= (int(v) & 3) << (2 * (i % 4))
        blobs["bits"].append(bits.tobytes())
    where = {}
    for kind in ("bvh", "prims", "verts", "bits"):
        where[kind] = []
        for blob in blobs[kind]:
            where[kind].append(pos); pos = _al(pos + len(blob))
    size = pos
    d = bytearray(size)
    d[:SHAPE_SIZE] = like[D:D + SHAPE_SIZE]
    d[0x1C] = 9 + (math.ceil(math.log2(ns)) if ns > 1 else 0)
    struct.pack_into("<ii", d, 0x60, at["tags"] - 0x60, len(table))
    struct.pack_into("<qiiIIIB", d, 0x68, at["tree"] - 0x68, len(tree) // TNODE, 0, 1, 0, 0, 1)
    struct.pack_into("<ii", d, 0x88, at["secs"] - 0x88, ns)
    struct.pack_into("<q", d, 0x90, 0)
    for i, (k, t) in enumerate(table): struct.pack_into("<IHH", d, at["tags"] + 8 * i, k, t, 0)
    d[at["tree"]:at["tree"] + len(tree)] = tree
    for k, s in enumerate(secs):
        g = at["secs"] + SECTION * k
        for j, (kind, unit) in enumerate((("bvh", NODE), ("prims", 4), ("verts", 1), ("bits", 1))):
            blob, p = blobs[kind][k], where[kind][k]
            d[p:p + len(blob)] = blob
            struct.pack_into("<ii", d, g + 8 * j, p - (g + 8 * j), len(blob) // unit)
        if s.full: struct.pack_into("<3I", d, g + 0x20, FULL, FULL, FULL)
        else: struct.pack_into("<3i", d, g + 0x20, *[int(x) for x in s.offset])
        struct.pack_into("<3f", d, g + 0x2C, *[float(x) for x in np.asarray(s.s8, np.float32)])
        struct.pack_into("<3h", d, g + 0x38, *[int(x) for x in s.o8])

    # ITEM
    items = [(0, 0, 0), (t_shape | 1 << 28, 0, 1), (t_tag | 2 << 28, at["tags"], len(table)),
             (t_node | 2 << 28, at["tree"], len(tree) // TNODE), (t_sec | 2 << 28, at["secs"], ns)]
    for kind, t, unit in (("bvh", t_aabb, NODE), ("prims", t_prim, 4), ("verts", t_u8, 1), ("bits", t_u8, 1)):
        for k in range(ns): items.append((t | 2 << 28, where[kind][k], len(blobs[kind][k]) // unit))
    item = b"".join(struct.pack("<3I", *x) for x in items)

    # the tag file: SDKV, DATA, TYPE (the original's), INDX { ITEM }; each head keeps the original's flag bits
    hs = struct.unpack_from("<I", like, 0x0C)[0]
    flags = {}

    def walk(o, end):
        out = {}
        while o < end:
            v = struct.unpack_from(">I", like, o)[0]
            sz, name = v & 0x3FFFFFFF, like[o + 4:o + 8]
            if sz < 8: break
            out[name] = like[o:o + sz]; flags[name] = v & 0xC0000000
            o += sz
        return out

    parts = walk(hs + 8, hs + (struct.unpack_from(">I", like, hs)[0] & 0x3FFFFFFF))
    flags[b"TAG0"] = struct.unpack_from(">I", like, hs)[0] & 0xC0000000
    walk(hs + 8 + len(parts[b"SDKV"]) + len(parts[b"DATA"]) + len(parts[b"TYPE"]) + 8, hs + 8 + sum(len(p) for p in parts.values()))

    def head(name, body):
        return struct.pack(">I", flags[name] | (len(body) + 8)) + name + body

    tagf = head(b"TAG0", parts[b"SDKV"] + head(b"DATA", bytes(d)) + parts[b"TYPE"] + head(b"INDX", head(b"ITEM", item)))
    mat0, lay0, end0 = struct.unpack_from("<3I", like, 0x10)
    mats, lays = like[mat0:lay0], like[lay0:end0]
    tagf += bytes(_al(len(tagf)) - len(tagf))      # (the header's tables start on 16 bytes; +0x1C is the padded size)
    out = bytearray(like[:hs]) + tagf + mats + lays
    mat = hs + len(tagf)
    struct.pack_into("<4I", out, 0x10, mat, mat + len(mats), mat + len(mats) + len(lays), len(tagf))
    return bytes(out)


# --------------------------------------------------------------------------------------------------------------- the writer
def _pair(tris, tags, inter):
    """greedy quads: triangles (a b c) and (a c d) sharing the edge a c, one tag. → [(a, b, c, d, tag, bits)]"""
    edge = {}
    for t, (a, b, c) in enumerate(tris):
        for e in ((a, b), (b, c), (c, a)): edge.setdefault(e, []).append(t)
    used = np.zeros(len(tris), bool)
    out = []
    for t, (a, b, c) in enumerate(tris):
        if used[t]: continue
        used[t] = True
        best = None
        for r in range(3):                  # (t rotated so that its edge c→a is the shared one: (a b c), the other (a c d))
            p, q, s = (a, b, c)[r:] + (a, b, c)[:r]
            for u in edge.get((p, s), ()):  # (the other triangle runs a → c)
                if used[u] or tags[u] != tags[t]: continue
                x, y, z = tris[u]
                d = None
                for xx, yy, zz in ((x, y, z), (y, z, x), (z, x, y)):
                    if xx == p and yy == s: d = zz
                if d is None or d in (p, q, s): continue
                best = (p, q, s, d, u); break
            if best: break
        if best:
            p, q, s, d, u = best
            used[u] = True
            out.append((p, q, s, d, tags[t], (inter[t] & 1) | (inter[u] & 1) << 1))
        else:
            out.append((a, b, c, c, tags[t], inter[t] & 1))
    return out


def write(like, points, tris, tags, interior=None):
    """a whole .bphsh of these triangles (see the top). Points within 1/1024 m are one point (the 16-bit steps)."""
    like = bytes(like)
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    tri = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    tg = np.asarray(tags, dtype=np.int64).reshape(-1)
    inter = np.zeros(len(tri), np.int64) if interior is None else np.asarray(interior, dtype=np.int64).reshape(-1)
    if len(tg) != len(tri) or len(inter) != len(tri): raise PhshError("one tag and one interior bit a triangle")
    if not len(tri): raise PhshError("no triangles")
    if tri.min() < 0 or tri.max() >= len(pts): raise PhshError("a triangle names a point that is not there")
    if not np.isfinite(pts).all(): raise PhshError("a point is not a number")
    nm = materials(like)
    if tg.min() < 0 or tg.max() >= nm: raise PhshError(f"a tag past the file's {nm} materials")
    q = np.rint(pts * 512).astype(np.int64)                   # (1/512 m steps: what every section stores)
    uq, inv = np.unique(q, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    t2 = inv[tri]
    keep = (t2[:, 0] != t2[:, 1]) & (t2[:, 1] != t2[:, 2]) & (t2[:, 0] != t2[:, 2])   # (no size: nothing to hit)
    t2, tg, inter = t2[keep], tg[keep], inter[keep]
    if not len(t2): raise PhshError("every triangle has no size")
    prims = _pair([tuple(int(x) for x in t) for t in t2], tg, inter)
    P = np.array([p[:4] for p in prims], dtype=np.int64)
    cen = uq[P].astype(np.float64).mean(1)
    secs = []

    def fits(idx):
        v = np.unique(P[idx])
        span = uq[v].max(0) - uq[v].min(0)
        return len(v) <= MAX_VERTS and len(idx) <= MAX_PRIMS and (span <= RANGE16).all()

    def part(idx):
        """→ a section number, or a list of parts"""
        if fits(idx) or len(idx) == 1:
            secs.append(_section(idx)); return len(secs) - 1
        return [part(g) for g in _quarters(idx, cen, 1)]

    def _section(idx):
        v, local = np.unique(P[idx], return_inverse=True)
        local = local.reshape(-1, 4)
        g = uq[v]
        pr = [prims[i] for i in idx]
        tg_, it_ = [p[4] for p in pr], [p[5] for p in pr]
        if (g.max(0) - g.min(0) > RANGE16).any() or len(v) > MAX_VERTS:
            if len(v) > MAX_VERTS: raise PhshError("a primitive past 256 points")
            return Section(local, tg_, it_, points=(g / 512.0).astype(np.float32))
        off = g.min(0)
        return Section(local, tg_, it_, raw=g - off, offset=off)

    groups = part(np.arange(len(P)))
    return encode(like, secs, groups=groups if isinstance(groups, list) else [groups])

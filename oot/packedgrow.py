r"""A packed model file (FSHP flag 0x10: meshlets for the game's mesh shaders) written again with changed geometry: what a cut of a packed piece needs
(oot/packed.py reads them; this writes them).

WHAT THE FILE HOLDS (Switch BFRES v10; oot/packed.py has the meshlet bits, oot/bfresgrow.py the rest of the file). Each fact says how it is known:
"all" = checked on every packed shape of the game (779 files, 896 shapes, 535,636 meshlets) by `same()` writing the file again byte for byte from what
`parse()` read, with the field rebuilt from the rule, not copied; "sample" = counted on a share of them, the numbers given.
  FSHP +0x18 -> the shape's record:
    +0x00 u64 -> the file's memory pool (the same pointer as FRES +0xA8; a relocated pointer, it moves with the pool) (all)
    +0x08 -> 0x48 zero bytes (all); +0x10 -> {u32 the shape's block size, u32 0x40} (all); +0x18 -> {u32 the block's offset in the buffer, u32 0} (all)
    +0x20 -> u32[LODs] triangles, +0x28 -> u32[LODs] meshlets (all); +0x3C u32 64, +0x40 u32 124 (most vertices / triangles a meshlet) (all);
    +0x44 u8 1, +0x45 u8 LOD count (all)
    +0x50 f32[6] bounding box centre, half size (the FSHP's +0x38 box points here): from the positions BEFORE they were put on the grid: the grid's
          origin is exactly the box's low corner, its high corner is within one grid step of the highest stored position (all of a 136-file sample)
    +0x68 f32[4] bounding sphere (FSHP +0x40): the smallest sphere round every LOD's positions: `_miniball` of the stored corners gives the stored
          radius to 0.08% (median 0.001%) and centre to 0.2% of the radius (147 shapes, a 1/6 sample); meshoptimizer's quick sphere is larger
  The buffer (FRES +0xB0 {u32 36, u32 size, u64 place}) holds the shapes' blocks back to back in shape order; each block's size is its used bytes
  rounded up to the next 0x100, a whole 0x100 more when they end on one (4 shapes; at least 1 byte follows in all 896); the buffer's size is the
  blocks' total rounded up to 0x1000 (all). After it the 0x120-byte pool and the relocation table, as for plain models: the section at the buffer
  holds its size, the sections after it the pool and the table (all).
  A block: f32[3] origin, f32 step (0.0005 in every file), u32 attribute flags, u32[16] each LOD's end in the meshlet table (past the last LOD: the
  total), then the table: a record of 0x20 bytes + 8 per two-component set + 8 per colour (all), then the meshlets' bits back to back, byte aligned,
  starting right after the table, in table order (all).
  A meshlet record (u32 words):
    w0-w1 3 x 21 bits: the lowest grid position of its vertices; w2-w3 3 x 21 bits: highest minus lowest (all)
    w4 bits 0-15: the CULLING CONE's axis, octahedral, x in bits 0-7, y in 8-15, each (v + 1) / 2 * 255; bits 16-23 triangles, 24-31 vertices
    w5: the data's offset from the table's start << 4 | (normal bits - 6) (all)
    w6 bits 0-8 bits a vertex, bits 10-15 the cone's cutoff (6 bits), 16-20 / 21-25 / 26-30 the bits of x / y / z (= the extent's bit length) (all)
    w7: 2 when the shape has tangents (flag 0x40), else 0 (all)
    a two-component set: w0 = i16 U base | i16 V base << 16; w1 = U exponent eu (bits 0-3) | V exponent ev (bits 12-15) | (U bits - 1) << 24 |
       (V bits - 1) << 28. A value is (base + stored) * 2^(e - 16): e is 4 (1/4096) unless the base would not fit 16 signed bits or the range
       16 bits; then the smallest e that fits (5, 6, 7 seen). FOUND 2026-12-01 by the same corner in two meshlets of different e (Death Mountain
       Crater's cliff: 768 of 768 agree this way, none the old way) and by the bases' signs (a negative base is a negative UV: read unsigned, it was
       off by 16). The base is round(lowest * 4096) shifted down by (e - 4); the values round(v * 2^(16 - e)) minus it: this predicts the share of
       meshlets whose lowest stored value is 1 not 0 (25 / 37.5 / 43.75 % for e = 5 / 6 / 7; seen 22 / 36 / 43 %); bits = bit length of the highest
       stored value (all).
    a colour: w0 = constant-channel mask (bits 0-3) | format nibble << 4; w1 = the constant channels' u8 values, channel c in byte c. Format 0xF: every
       channel of the meshlet lies in 0..1 and the varying ones are stored as 8-bit unorm; otherwise bit c says channel c lies in 0..1 and every varying
       channel is a 32-bit float (all: the nibble is rebuilt from the values). A channel is constant when its values are all the same and in 0..1;
       the game also stores some all-same channels as varying (1 in 10: in 8-bit form they were most likely different before rounding to 8 bits;
       in float form every such one is outside 0..1): the mask is kept as read, and a new meshlet uses "all the same and in 0..1".
  A vertex's bits, from bit 0: position x, y, z (stored + lowest); normal, octahedral, 2 x k bits; with tangents: 1 bit (the bitangent's sign bit, kept
  as it is) + tangent, octahedral, 2 x 8 bits; the colours' varying channels, channel order; each two-component set, U then V. Then the triangles,
  3 local indices each, bit_length(vertices - 1) bits (all).

THE CULLING CONE (w4 bits 0-15, w6 bits 10-15), found 2026-12-01: it is meshoptimizer's cluster cone. The triangles' normals are bounded by a sphere
  (meshoptimizer's computeBoundingSphere), its centre made unit is the axis; mindp = the least dot of a triangle normal with the axis; when
  mindp <= 0.1 the cone is "none": axis 0, cutoff 63 (15,568 of 15,609 such meshlets in a 1/15 sample; the 41 others are within the rounding of
  the stored positions); else cutoff = ceil(63 * sqrt(1 - mindp^2)) (92.4% exact on the stored, rounded positions; 3.5% one less, 4.2% one more;
  95% of axes within one step). The axis error is not added to the cutoff (adding it fits 47%). "none" is what the game writes for a meshlet
  whose triangles face more than a hemisphere (56% and 89% of the meshlets in two samples), which no cone test may cull, so it is safe by the
  game's own rule: `build(cones=False)` writes it everywhere. The shader that reads the cone is not in the model archive (Shader/Model...bfsha
  holds vertex and fragment programs only); Shader/ApplicationPackage...sarc's Model.Nin_Ounce_NVN2.bfsha names "model_meshlet_taskmesh_override"
  and "gsys_meshlet_vertex_attribute_bitmask_0..2": the task / mesh stage is there (not read yet).

HOW THE GAME FORMED ITS MESHLETS (from the files; the tool itself is not in them): every LOD is its own set of meshlets (its own simplified mesh);
  a meshlet that is not its LOD's last holds 64 vertices or stops when the next triangle would need more (27% stop below 64; none reaches 124
  triangles); they are spatially compact. The vertex order inside a meshlet is NOT the first use of the triangle list (90% not), and NOT one order
  for the whole mesh (the orders of vertices shared by two meshlets contradict in 310 of 312 LODs tested): most likely meshoptimizer's
  buildMeshlets followed by a triangle reorder. That cannot be rebuilt without the original index buffer; `build` uses the same kind of greedy:
  grow a meshlet by the adjacent triangle that adds the fewest new vertices (nearest first), start the next at the nearest unused triangle, vertices
  in first-use order. Any partition within the limits draws the same.
  Not known from the files: how the tool chose the normal bits k per meshlet (6..12; not the angular error, not the size, not the LOD). `build`
  takes the bits each corner needs (the most of its meshlet is used), so a corner from a game meshlet keeps at least the game's precision.

THE OTHER WAY, a packed shape written as a plain one (looked at 2026-12-01, not built, nothing can be booted here): the files show the switch is
  the material's render info gsys_meshlet_override: "taskmesh" on all 887 materials of packed models, "none" on 20,522 of the 20,628 materials of
  plain ones (the rest have no such entry), and no shader option differs between them (the same archive "Model", model "model"; no option's
  share is 100% one side and 0% the other; the biggest gaps are texture-set options that follow what the models are, not how they are stored).
  So a plain copy would need its material's gsys_meshlet_override set to "none" (a pointer to another string of the file) and a whole FVTX
  (_p0 _n0 _t0 _c0 _u0 _u1 bake, as plain models with the same options have them), index buffers, LOD meshes and sub-mesh boxes, which
  oot/bfresgrow.py does not make (it only regrows buffers a file already has). Whether the game then draws it as the packed one is not known.

WRITING (`write`): the blocks are laid out again by the rules above, the records' counts, sizes, offsets and bounds written, the buffer's size, and
everything after it moved (the pool, the relocation table, every relocated pointer into them, the file's size), as oot/bfresgrow.py does for plain
models. A meshlet read and not changed keeps its stored bytes (`parse(full=False)`, the default): only new ones are encoded.
PROOF: `same(d)` (every meshlet read into numbers and written again from them) is True for all 779 packed files (run 2026-12-01; the test runs
every sixth model and the odd ones by name). A cut copy (tests/test_packedgrow.py `Changed`): kept meshlets byte for byte, every asked triangle
there, corners within half a grid step, UVs within half their step, colours within half of 1/255, normals the asked ones on their octahedral grid.
SEEN IN THE GAME: not yet.

USE (a cut): sh = parse(d); per shape and LOD: touched = the meshlets whose `box` a cut box reaches; g = geometry(sh[s], lod, touched); clip
g's triangles (a new corner's attributes weighted from its triangle's, its nbits the most of the triangle's); then
clip_packed(d, {s: {lod: dict(g, keep=the others)}}) -> the file's bytes.
SPEED (2026-12-01, one core): a 18,298-triangle wall made again whole from floats: geometry 0.05 s, build 0.09 s, bounds 0.09 s, write 0.04 s;
the 100,046-triangle Shadow Temple room 22: 0.3 + 0.6 + 0.46 + 0.2 s; the Deku wall cut above (a quarter of every LOD's meshlets): 0.08 s."""
import heapq
import struct

import numpy as np

from . import packed

SETS = packed.SETS
MAX_V, MAX_T = 64, 124
NO_CONE = (0, 63)


class PackedError(ValueError):
    pass


def _q(d, o): return struct.unpack_from("<Q", d, o)[0]


def _i16(x): return ((int(x) & 0xFFFF) ^ 0x8000) - 0x8000


class Meshlet:
    """one meshlet in whole numbers. pos (n,3) grid positions (absolute); k normal bits; nrm (n,2) octahedral; tan (n,3) (sign bit, x, y) or None;
    cols [(mask, const (4 u8), vals (n,4): u8 or float32 bits, wide)]; uvs [(e (eu, ev), base (bu, bv) signed, vals (n,2) stored)]; tri (t,3) local;
    cone (axis u16, cutoff 0..63). raw: (its record's words, its data bytes) as read: such a meshlet is written again by copying them (its data
    offset written anew); its numbers are read only when asked (`load`)."""
    __slots__ = ("pos", "k", "nrm", "tan", "cols", "uvs", "tri", "cone", "raw", "flags")

    def __init__(self, pos=None, k=6, nrm=None, tan=None, cols=(), uvs=(), tri=None, cone=(0, 63), raw=None, flags=0):
        self.pos, self.k, self.nrm, self.tan, self.cols, self.uvs, self.tri, self.cone = pos, k, nrm, tan, list(cols), list(uvs), tri, cone
        self.raw, self.flags = raw, flags

    def load(self):
        """the meshlet with its numbers read (from raw, once)"""
        if self.pos is None: _decode(self)
        return self

    @property
    def counts(self):
        """(vertices, triangles)"""
        if self.raw is not None: return self.raw[0][4] >> 24, (self.raw[0][4] >> 16) & 0xFF
        return len(self.pos), len(self.tri)


class Shape:
    """a packed shape: rec / blk (its record's and block's places in the file read), head (the block's first 16 bytes: origin, step), flags,
    lods [[Meshlet]], bounds (the record's 10 floats, as bytes)"""
    __slots__ = ("rec", "blk", "head", "flags", "lods", "bounds")

    def __init__(self, rec, blk, head, flags, lods, bounds):
        self.rec, self.blk, self.head, self.flags, self.lods, self.bounds = rec, blk, head, flags, lods, bounds

    @property
    def origin(self): return np.array(struct.unpack_from("<3f", self.head, 0), dtype=np.float64)

    @property
    def step(self): return struct.unpack_from("<f", self.head, 12)[0]

    def sets(self): return [x for x in SETS if self.flags & x]

    def n_colours(self): return bin(self.flags & 0xC00).count("1")


# ---------------------------------------------------------------------------------------------------------------- reading
def _field(buf, at, w):
    if w == 0: return np.zeros(len(at), dtype=np.int64)
    if w <= 25: return packed._fields(buf, at, w).astype(np.int64)
    lo = packed._fields(buf, at, 16).astype(np.int64)
    return lo | (packed._fields(buf, at + 16, w - 16).astype(np.int64) << 16)


def _nbytes(r):
    nv, nt = r[4] >> 24, (r[4] >> 16) & 0xFF
    return (nv * (r[6] & 0x1FF) + 3 * nt * max(1, (nv - 1).bit_length()) + 7) // 8


def _decode(m):
    """fill a raw meshlet's numbers from its words and bytes"""
    r, data = m.raw
    flags = m.flags
    buf = np.frombuffer(bytes(data) + bytes(8), np.uint8)
    have = [x for x in SETS if flags & x]
    n_col = bin(flags & 0xC00).count("1")
    nt, nv = (r[4] >> 16) & 0xFF, r[4] >> 24
    lo, ex = r[0] | r[1] << 32, r[2] | r[3] << 32
    off = [(lo >> s) & 0x1FFFFF for s in (0, 21, 42)]
    bits = [((ex >> s) & 0x1FFFFF).bit_length() for s in (0, 21, 42)]
    k = (r[5] & 15) + 6
    vb = r[6] & 0x1FF
    if r[7] != (2 if flags & 0x40 else 0) or (r[6] >> 9) & 1 or r[6] >> 31: raise PackedError("a meshlet record with unknown bits")
    vat = np.arange(nv, dtype=np.int64) * vb
    at = 0
    pos = np.empty((nv, 3), dtype=np.int64)
    for a in range(3):
        pos[:, a] = _field(buf, vat + at, bits[a]) + off[a]
        at += bits[a]
    nrm = np.stack([_field(buf, vat + at, k), _field(buf, vat + at + k, k)], 1)
    at += 2 * k
    tan = None
    if flags & 0x40:
        tan = np.stack([_field(buf, vat + at, 1), _field(buf, vat + at + 1, 8), _field(buf, vat + at + 9, 8)], 1)
        at += 17
    cols = []
    for c in range(n_col):
        w0, w1 = r[8 + 2 * (len(have) + c)], r[9 + 2 * (len(have) + c)]
        if w0 >> 8: raise PackedError("a colour word with unknown bits")
        mask, wide = w0 & 15, (w0 >> 4) & 15 != 15
        cw = 32 if wide else 8
        vals = np.zeros((nv, 4), dtype=np.int64)
        for ch in range(4):
            if (mask >> ch) & 1: vals[:, ch] = (w1 >> (8 * ch)) & 0xFF
            else:
                vals[:, ch] = _field(buf, vat + at, cw)
                at += cw
        cols.append((mask, w1, vals, wide))
    uvs = []
    for si in range(len(have)):
        w0, w1 = r[8 + 2 * si], r[9 + 2 * si]
        if w1 & 0x00FF0FF0: raise PackedError("a UV word with unknown bits")
        ub, vbits = ((w1 >> 24) & 15) + 1, (w1 >> 28) + 1
        vals = np.stack([_field(buf, vat + at, ub), _field(buf, vat + at + ub, vbits)], 1)
        at += ub + vbits
        uvs.append(((w1 & 15, (w1 >> 12) & 15), (_i16(w0), _i16(w0 >> 16)), vals))
    if at != vb: raise PackedError("a vertex of %d bits read as %d" % (vb, at))
    ib = max(1, (nv - 1).bit_length())
    tri = _field(buf, nv * vb + np.arange(3 * nt, dtype=np.int64) * ib, ib).reshape(-1, 3)
    if len(tri) and tri.max() >= nv: raise PackedError("a meshlet index out of range")
    m.pos, m.k, m.nrm, m.tan, m.cols, m.uvs, m.tri, m.cone = pos, k, nrm, tan, cols, uvs, tri, (r[4] & 0xFFFF, (r[6] >> 10) & 63)


def _parse_shape(d, rec, blk, full):
    flags = struct.unpack_from("<I", d, blk + 0x10)[0]
    cum = struct.unpack_from("<16I", d, blk + 0x14)
    n_lod = d[rec + 0x45]
    if not 1 <= n_lod <= 16: raise PackedError("a LOD count of %d" % n_lod)
    n_all = cum[n_lod - 1]
    stride = 0x20 + 8 * (bin(flags & 0x13000).count("1") + bin(flags & 0xC00).count("1"))
    table = blk + 0x54
    words = struct.unpack_from("<%dI" % (n_all * stride // 4), d, table)
    mls = []
    for m in range(n_all):
        r = words[m * stride // 4:(m + 1) * stride // 4]
        at = table + (r[5] >> 4)
        ml = Meshlet(raw=(r, bytes(d[at:at + _nbytes(r)])), flags=flags)
        if full:
            _decode(ml)
            ml.raw = None
        mls.append(ml)
    ends = (0,) + cum[:n_lod]
    lods = [mls[ends[i]:ends[i + 1]] for i in range(n_lod)]
    return Shape(rec, blk, bytes(d[blk:blk + 16]), flags, lods, bytes(d[rec + 0x50:rec + 0x78]))


def parse(d, full=False):
    """{shape index: Shape} for every packed shape of the file's first model (empty when it has none). full: every meshlet's numbers read now
    (and written again from them); else each meshlet keeps its stored bytes and is read when asked."""
    return {s: _parse_shape(d, rec, blk, full) for s, (rec, blk) in packed.blocks(d).items()}


# ---------------------------------------------------------------------------------------------------------------- writing
def _bl(x): return int(x).bit_length()


def _colour_words(col, nv):
    """(w0, w1, [(channel values, bits)]) of a colour as the game writes it"""
    mask, const, vals, wide = col[0], col[1], col[2], col[3]
    if wide:
        fmt = 0
        for ch in range(4):
            if (mask >> ch) & 1: fmt |= 1 << ch
            else:
                f = vals[:, ch].astype(np.uint32).view(np.float32)
                if nv == 0 or bool(np.all((f >= 0) & (f <= 1))): fmt |= 1 << ch
        if fmt == 15: raise PackedError("a colour stored wide whose channels are all within 0..1")
    else: fmt = 15
    out = [(vals[:, ch], 32 if wide else 8) for ch in range(4) if not (mask >> ch) & 1]
    return mask | fmt << 4, int(const), out


def _layout(m, tangent):
    """(record words without the data offset, vertex fields [(values, bits)], vertex bits, triangle index bits, data bytes) of a meshlet"""
    nv, nt = len(m.pos), len(m.tri)
    if nv > MAX_V or nt > MAX_T: raise PackedError("a meshlet of %d vertices, %d triangles" % (nv, nt))
    if nv and (m.pos.min() < 0 or m.pos.max() >= 1 << 21): raise PackedError("a position off the grid")
    lo = m.pos.min(0) if nv else np.zeros(3, dtype=np.int64)
    ext = (m.pos.max(0) - lo) if nv else np.zeros(3, dtype=np.int64)
    pb = [_bl(e) for e in ext]
    fields = [(m.pos[:, a] - lo[a], pb[a]) for a in range(3)]
    fields += [(m.nrm[:, 0], m.k), (m.nrm[:, 1], m.k)]
    if tangent: fields += [(m.tan[:, 0], 1), (m.tan[:, 1], 8), (m.tan[:, 2], 8)]
    cw = []
    for col in m.cols:
        w0, w1, f = _colour_words(col, nv)
        cw.append((w0, w1))
        fields += f
    sw = []
    for (eu, ev), (bu, bv), vals in m.uvs:
        ub = max(1, _bl(vals[:, 0].max())) if nv else 1
        vbb = max(1, _bl(vals[:, 1].max())) if nv else 1
        if ub > 16 or vbb > 16 or (nv and vals.min() < 0): raise PackedError("a UV set that does not fit its meshlet's base")
        sw.append(((bu & 0xFFFF) | (bv & 0xFFFF) << 16, eu | ev << 12 | (ub - 1) << 24 | (vbb - 1) << 28))
        fields += [(vals[:, 0], ub), (vals[:, 1], vbb)]
    vb = sum(w for _v, w in fields)
    if vb > 0x1FF: raise PackedError("a vertex of %d bits" % vb)
    ib = max(1, (nv - 1).bit_length())
    axis, cut = m.cone
    lo_w = int(lo[0]) | int(lo[1]) << 21 | int(lo[2]) << 42
    ex_w = int(ext[0]) | int(ext[1]) << 21 | int(ext[2]) << 42
    words = [lo_w & 0xFFFFFFFF, lo_w >> 32, ex_w & 0xFFFFFFFF, ex_w >> 32, axis | nt << 16 | nv << 24, m.k - 6,
             vb | cut << 10 | pb[0] << 16 | pb[1] << 21 | pb[2] << 26, 2 if tangent else 0]
    for w0, w1 in sw + cw: words += [w0, w1]
    return words, fields, vb, ib, (nv * vb + 3 * nt * ib + 7) // 8


def _block(shape):
    """the shape's block bytes and its LOD counts [(triangles, meshlets)]"""
    stride = 0x20 + 8 * (len(shape.sets()) + shape.n_colours())
    tangent = bool(shape.flags & 0x40)
    mls = [m for lod in shape.lods for m in lod]
    n = len(mls)
    table = bytearray(n * stride)
    groups = {}      # bits -> ([bit positions from the data's start], [values])
    copies = []      # (byte from the data's start, bytes)
    at = 0
    for i, m in enumerate(mls):
        if m.raw is not None:
            words = list(m.raw[0])
            if len(words) * 4 != stride: raise PackedError("a stored meshlet of another layout")
            words[5] = (n * stride + at) << 4 | (words[5] & 15)
            copies.append((at, m.raw[1]))
            size = len(m.raw[1])
        else:
            words, fields, vb, ib, size = _layout(m, tangent)
            words[5] |= (n * stride + at) << 4
            nv, nt = len(m.pos), len(m.tri)
            vrow = at * 8 + np.arange(nv, dtype=np.int64) * vb
            o = 0
            for vals, w in fields:
                if w:
                    g = groups.setdefault(w, ([], []))
                    g[0].append(vrow + o)
                    g[1].append(vals)
                o += w
            if nt:
                g = groups.setdefault(ib, ([], []))
                g[0].append(at * 8 + nv * vb + np.arange(3 * nt, dtype=np.int64) * ib)
                g[1].append(m.tri.reshape(-1))
        struct.pack_into("<%dI" % len(words), table, i * stride, *words)
        at += size
    if groups:
        bits = np.zeros(at * 8 + 64, dtype=np.uint8)
        for w, (pos, vals) in groups.items():
            pos = np.concatenate(pos)
            vals = np.concatenate(vals).astype(np.uint64)
            r = np.arange(w, dtype=np.uint64)
            bits[pos[:, None] + r.astype(np.int64)[None, :]] = ((vals[:, None] >> r[None, :]) & np.uint64(1)).astype(np.uint8)
        data = bytearray(np.packbits(bits, bitorder="little").tobytes()[:at])
    else: data = bytearray(at)
    for o, b in copies: data[o:o + len(b)] = b
    cum, total = [], 0
    for lod in shape.lods:
        total += len(lod)
        cum.append(total)
    cum += [total] * (16 - len(cum))
    out = bytes(shape.head) + struct.pack("<I16I", shape.flags, *cum) + bytes(table) + bytes(data)
    out += bytes(0x100 - len(out) % 0x100)      # (to the next 0x100, and a whole 0x100 when it ends on one: all 896 shapes)
    return out, [(sum(m.counts[1] for m in lod), len(lod)) for lod in shape.lods]


def write(d, shapes=None):
    """the file with its packed shapes written from `shapes` ({shape index: Shape}; a shape not named keeps its stored block). Every packed
    shape keeps its LOD count."""
    d = bytes(d)
    shapes = shapes or {}
    blocks = packed.blocks(d)
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    bi = q(0xB0)
    _u, bsize, data_at = struct.unpack_from("<IIQ", d, bi)
    pool0 = data_at + bsize
    out = bytearray(d[:data_at])
    blob = bytearray()
    for s in sorted(blocks):
        rec, blk = blocks[s]
        if s in shapes:
            sh = shapes[s]
            if len(sh.lods) != d[rec + 0x45]: raise PackedError("shape %d: %d LODs, the file has %d" % (s, len(sh.lods), d[rec + 0x45]))
            block, counts = _block(sh)
            for i, (nt, nm) in enumerate(counts):
                struct.pack_into("<I", out, q(rec + 0x20) + 4 * i, nt)
                struct.pack_into("<I", out, q(rec + 0x28) + 4 * i, nm)
            out[rec + 0x50:rec + 0x78] = sh.bounds
        else: block = d[blk:blk + struct.unpack_from("<I", d, q(rec + 0x10))[0]]
        struct.pack_into("<I", out, q(rec + 0x10), len(block))
        struct.pack_into("<I", out, q(rec + 0x18), len(blob))
        blob += block
    new_size = (len(blob) + 0xFFF) // 0x1000 * 0x1000
    blob += bytes(new_size - len(blob))
    struct.pack_into("<I", out, bi + 4, new_size)
    out += blob
    delta = data_at + new_size - pool0
    out += d[pool0:]
    rlt = struct.unpack_from("<I", d, 0x18)[0] + delta
    if out[rlt:rlt + 4] != b"_RLT": raise PackedError("the relocation table is not where the file says")
    struct.pack_into("<I", out, 0x18, rlt)
    struct.pack_into("<I", out, 0x1C, len(out))
    struct.pack_into("<I", out, rlt + 4, rlt)
    nsec = struct.unpack_from("<I", out, rlt + 8)[0]
    entries_at, n_entries = rlt + 0x10 + nsec * 0x18, 0
    for k in range(nsec):
        o = rlt + 0x10 + k * 0x18
        _ptr, pos, size, first, cnt = struct.unpack_from("<QIIII", out, o)
        n_entries = max(n_entries, first + cnt)
        if pos >= pool0: struct.pack_into("<I", out, o + 8, pos + delta)
        elif pos == data_at and size: struct.pack_into("<I", out, o + 12, new_size)      # (the buffer)
    if delta:
        for k in range(n_entries):
            o = entries_at + k * 8
            pos, structs, ptrs, pad = struct.unpack_from("<IHBB", out, o)
            if pos >= pool0:
                pos += delta
                struct.pack_into("<I", out, o, pos)
            for _s in range(structs):
                for j in range(ptrs):
                    at = pos + j * 8
                    v = struct.unpack_from("<Q", out, at)[0]
                    if v >= pool0: struct.pack_into("<Q", out, at, v + delta)
                pos += (ptrs + pad) * 8
    return bytes(out)


def same(d):
    """THE PROOF: is the file given back byte for byte when every meshlet is read into numbers and written again from them by the rules (no stored
    word or byte copied but the origin, step, flags, bounds, colour masks, UV bases and exponents, normal bits and cones)?"""
    try: return write(d, parse(d, full=True)) == bytes(d)
    except (PackedError, struct.error, IndexError, ValueError): return False


# ---------------------------------------------------------------------------------------------------------------- floats in and out
def _oct_enc(n, k):
    """octahedral whole numbers (k bits each) of unit vectors (n,3), as the decoder reads them back"""
    km = (1 << k) - 1
    n = np.asarray(n, dtype=np.float64)
    l1 = np.maximum(np.abs(n).sum(1, keepdims=True), 1e-30)
    p = n / l1
    x, y, z = p[:, 0], p[:, 1], p[:, 2]
    sx, sy = np.where(x >= 0, 1.0, -1.0), np.where(y >= 0, 1.0, -1.0)
    fx = np.where(z < 0, (1 - np.abs(y)) * sx, x)
    fy = np.where(z < 0, (1 - np.abs(x)) * sy, y)
    return np.stack([np.floor((fx * 0.5 + 0.5) * km + 0.5), np.floor((fy * 0.5 + 0.5) * km + 0.5)], 1).astype(np.int64)


def _oct_dec(xy, k):
    km = float((1 << k) - 1)
    return packed._octahedral(xy[:, 0] / km * 2 - 1, xy[:, 1] / km * 2 - 1)


def geometry(shape, lod, meshlets=None):
    """one LOD of a parsed shape as floats, the meshlets' vertices one after another (as oot.packed.decode): {positions (N,3), normals (N,3),
    nbits (N,) the normal bits each corner was stored with, tangents (N,3) and tsign (N,) the stored sign bit (or None), colours [(N,4)],
    uvs [(N,2)] (one per set, flag order: UV 0, UV 1, the lightmap), tris (M,3), meshlet (M,) each triangle's meshlet (its number in the LOD)}.
    meshlets: only these (numbers in the LOD)."""
    org, step = shape.origin, shape.step
    pick = range(len(shape.lods[lod])) if meshlets is None else meshlets
    P, N, K, T, TS, C, U, I, W = [], [], [], [], [], [[] for _c in range(shape.n_colours())], [[] for _s in shape.sets()], [], []
    base = 0
    for mi in pick:
        m = shape.lods[lod][mi].load()
        nv = len(m.pos)
        P.append(m.pos * step + org)
        N.append(_oct_dec(m.nrm, m.k))
        K.append(np.full(nv, m.k, dtype=np.int64))
        if m.tan is not None:
            T.append(_oct_dec(m.tan[:, 1:], 8))
            TS.append(m.tan[:, 0].copy())
        for ci, (mask, _c, vals, wide, *_r) in enumerate(m.cols):
            f = vals / 255.0
            if wide:
                for ch in range(4):
                    if not (mask >> ch) & 1: f[:, ch] = vals[:, ch].astype(np.uint32).view(np.float32)
            C[ci].append(f)
        for si, ((eu, ev), (bu, bv), vals) in enumerate(m.uvs):
            U[si].append(np.stack([(vals[:, 0] + bu) * 2.0 ** (eu - 16), (vals[:, 1] + bv) * 2.0 ** (ev - 16)], 1))
        I.append(m.tri + base)
        W.append(np.full(len(m.tri), mi, dtype=np.int64))
        base += nv
    cat = lambda a, shp: np.concatenate(a) if a else np.zeros(shp)
    return {"positions": cat(P, (0, 3)), "normals": cat(N, (0, 3)), "nbits": cat(K, (0,)).astype(np.int64),
            "tangents": cat(T, (0, 3)) if shape.flags & 0x40 else None, "tsign": cat(TS, (0,)).astype(np.int64) if shape.flags & 0x40 else None,
            "colours": [cat(c, (0, 4)) for c in C], "uvs": [cat(u, (0, 2)) for u in U],
            "tris": cat(I, (0, 3)).astype(np.int64), "meshlet": cat(W, (0,)).astype(np.int64)}


def _bsphere_quick(pts):
    """meshoptimizer's computeBoundingSphere (the cluster cone's axis is its centre): the widest axis pair, then grown point by point"""
    pts = [tuple(p) for p in pts.tolist()]
    pmin, pmax = [0, 0, 0], [0, 0, 0]
    for i, p in enumerate(pts):
        for a in range(3):
            if p[a] < pts[pmin[a]][a]: pmin[a] = i
            if p[a] > pts[pmax[a]][a]: pmax[a] = i
    best, axis = 0.0, 0
    for a in range(3):
        p1, p2 = pts[pmin[a]], pts[pmax[a]]
        d2 = (p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2 + (p2[2] - p1[2]) ** 2
        if d2 > best: best, axis = d2, a
    p1, p2 = pts[pmin[axis]], pts[pmax[axis]]
    c = [(p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2, (p1[2] + p2[2]) / 2]
    r = best ** 0.5 / 2
    for p in pts:
        d2 = (p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2
        if d2 > r * r:
            dd = d2 ** 0.5
            kk = 0.5 + (r / dd) / 2
            c = [c[0] * kk + p[0] * (1 - kk), c[1] * kk + p[1] * (1 - kk), c[2] * kk + p[2] * (1 - kk)]
            r = (r + dd) / 2
    return np.array(c)


def cone(P, tris):
    """(axis u16, cutoff 0..63) of a meshlet the game's way (meshoptimizer's cluster cone, quantised as the files hold it)"""
    p0, p1, p2 = P[tris[:, 0]], P[tris[:, 1]], P[tris[:, 2]]
    n = np.cross(p1 - p0, p2 - p0)
    a = np.linalg.norm(n, axis=1)
    n = n[a > 0] / a[a > 0, None]
    if not len(n): return NO_CONE
    c = _bsphere_quick(n)
    ln = float(np.linalg.norm(c))
    if ln == 0: return NO_CONE
    axis = c / ln
    mindp = float((n @ axis).min())
    if mindp <= 0.1: return NO_CONE
    xy = _oct_enc(axis[None], 8)[0]
    cut = min(63, int(np.ceil(63 * np.sqrt(max(0.0, 1 - mindp * mindp)) - 1e-9)))
    return int(xy[0]) | int(xy[1]) << 8, cut


def _miniball(P):
    """the smallest sphere round the points (centre, radius): pivoting on a support of at most 4, each step exact"""
    P = np.asarray(P, dtype=np.float64)
    if not len(P): return np.zeros(3), 0.0

    def circ(S):
        p0 = S[0]
        if len(S) == 1: return p0.copy(), 0.0
        A = S[1:] - p0
        M = 2 * A @ A.T
        b = (A * A).sum(1)
        try: lam = np.linalg.solve(M, b)
        except np.linalg.LinAlgError: return None
        c = p0 + lam @ A
        return c, float(np.linalg.norm(S - c, axis=1).max())

    def ball(S):
        best = None
        n = len(S)
        for mask in range(1, 1 << n):
            sub = S[[i for i in range(n) if mask >> i & 1]]
            if len(sub) > 4: continue
            r = circ(sub)
            if r is None: continue
            c, rad = r
            if np.linalg.norm(S - c, axis=1).max() <= rad * (1 + 1e-9) + 1e-12 and (best is None or rad < best[1]): best = (c, rad, sub)
        return best

    S = P[[int(np.argmax(np.linalg.norm(P - P[0], axis=1)))]]
    c, r = S[0].copy(), 0.0
    for _i in range(200):
        dist = np.linalg.norm(P - c, axis=1)
        far = int(np.argmax(dist))
        if dist[far] <= r * (1 + 1e-9) + 1e-12: break
        c, r, S = ball(np.vstack([S, P[far]]))
        sup = np.abs(np.linalg.norm(S - c, axis=1) - r) <= 1e-9 * max(r, 1e-12) + 1e-12
        S = S[sup] if sup.any() else S
    return c, r


def _uv_set(u):
    """(exponent, base, stored values) of one UV component in a meshlet, the game's way"""
    q4 = int(np.floor(u.min() * 4096 + 0.5))
    for e in range(4, 16):
        base = q4 >> (e - 4)
        vals = np.floor(u * 2.0 ** (16 - e) + 0.5).astype(np.int64) - base
        if -32768 <= base < 32768 and vals.min() >= 0 and _bl(vals.max()) <= 16: return e, base, vals
    raise PackedError("a UV out of the range the format holds")


def _colour(c):
    """(mask, const, vals, wide) of one colour set in a meshlet from floats (n,4)"""
    c = np.asarray(c, dtype=np.float32).astype(np.float64)      # (judged as stored: a cut's blend of 1.0s can come to 1.0000000002, which is 1.0 in a float32)
    in01 = [bool(np.all((c[:, ch] >= 0) & (c[:, ch] <= 1))) for ch in range(4)]
    wide = not all(in01)
    mask, const = 0, 0
    vals = np.zeros(c.shape, dtype=np.int64)
    for ch in range(4):
        col = c[:, ch]
        if in01[ch] and np.all(col == col[0]):
            mask |= 1 << ch
            b = int(np.floor(col[0] * 255 + 0.5))
            const |= b << (8 * ch)
            vals[:, ch] = b
        elif wide: vals[:, ch] = col.astype(np.float32).view(np.uint32).astype(np.int64)
        else: vals[:, ch] = np.floor(np.clip(col, 0, 1) * 255 + 0.5).astype(np.int64)
    return mask, const, vals, wide


def _meshlets(tris, P):
    """greedy meshlets (the game's limits: 64 vertices, 124 triangles) over welded triangles: [(triangle numbers, vertex numbers in first use)]"""
    M = len(tris)
    if not M: return []
    cen = P[tris].mean(1)
    lo, hi = cen.min(0), cen.max(0)
    g = np.floor((cen - lo) / np.maximum(hi - lo, 1e-9) * 1023).astype(np.int64).clip(0, 1023)
    code = np.zeros(M, dtype=np.int64)
    for b in range(10):
        for a in range(3): code |= ((g[:, a] >> b) & 1) << (3 * b + a)
    order = np.argsort(code, kind="stable")
    rank = np.empty(M, dtype=np.int64)
    rank[order] = np.arange(M)
    flat = tris.reshape(-1)
    srt = np.argsort(flat, kind="stable")
    starts = np.searchsorted(flat[srt], np.arange(int(flat.max()) + 2))
    adj_t = (srt // 3).tolist()
    starts = starts.tolist()
    tl = tris.tolist()
    rk = rank.tolist()
    order = order.tolist()
    used = [False] * M
    out, seed = [], 0
    while True:
        while seed < M and used[order[seed]]: seed += 1
        if seed == M: break
        verts, mtris, cnt = {}, [], {}
        heaps = ([], [], [])
        t = order[seed]
        while True:
            vs = tl[t]
            need = sum(1 for v in set(vs) if v not in verts)
            if len(verts) + need > MAX_V or len(mtris) >= MAX_T: break
            used[t] = True
            mtris.append(t)
            for v in vs:
                if v in verts: continue
                verts[v] = len(verts)
                for t2 in adj_t[starts[v]:starts[v + 1]]:
                    if used[t2]: continue
                    c = cnt.get(t2, 0) + 1
                    cnt[t2] = c
                    heapq.heappush(heaps[max(0, 3 - c)], (rk[t2], t2))
            t = None
            for h in range(3):      # (the adjacent triangle that adds the fewest corners; the nearest in space order among those)
                hp = heaps[h]
                while hp:
                    _r, t2 = hp[0]
                    if used[t2] or max(0, 3 - cnt[t2]) != h:
                        heapq.heappop(hp)
                        continue
                    t = t2
                    break
                if t is not None: break
            if t is None:      # (nothing touches it: the nearest unused one, in space order)
                while seed < M and used[order[seed]]: seed += 1
                if seed == M: break
                t = order[seed]
        out.append((mtris, list(verts)))
    return out


def build(shape, geom, nbits=8, cones=True):
    """[Meshlet] of one LOD from float geometry (the keys `geometry` gives; nbits / tangents / tsign / colours / uvs as the shape has them): corners
    put on the shape's grid, welded where every stored number is the same, formed into meshlets and stored the game's way. nbits: the normal bits
    of a corner that has none given. cones=False: every meshlet gets the "no cone" value."""
    org, step = shape.origin, shape.step
    P = np.asarray(geom["positions"], dtype=np.float64)
    n = len(P)
    grid = np.floor((P - org) / step + 0.5).astype(np.int64)
    if n and (grid.min() < 0 or grid.max() >= 1 << 21): raise PackedError("a corner off the shape's grid (origin %s)" % (org.tolist(),))
    nb = np.asarray(geom.get("nbits") if geom.get("nbits") is not None else np.full(n, nbits), dtype=np.int64).clip(6, 21)
    nrm = np.asarray(geom["normals"], dtype=np.float64)
    tangent = bool(shape.flags & 0x40)
    cols = [np.asarray(c, dtype=np.float64) for c in geom.get("colours") or []]
    uvs = [np.asarray(u, dtype=np.float64) for u in geom.get("uvs") or []]
    if len(cols) != shape.n_colours() or len(uvs) != len(shape.sets()): raise PackedError("the geometry's colour or UV sets are not the shape's")
    parts = [grid.astype(np.float64), nrm, nb[:, None].astype(np.float64)]
    tq = None
    if tangent:
        tq = np.concatenate([np.asarray(geom["tsign"], dtype=np.int64)[:, None] & 1, _oct_enc(geom["tangents"], 8)], 1)
        parts.append(tq.astype(np.float64))
    parts += cols + uvs
    if n:
        key = np.ascontiguousarray(np.concatenate(parts, 1))
        _u, first, inv = np.unique(key.view(np.dtype((np.void, key.shape[1] * 8))).ravel(), return_index=True, return_inverse=True)
        inv = inv.ravel()
    else: first, inv = np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    tris = inv[np.asarray(geom["tris"], dtype=np.int64)] if len(geom["tris"]) else np.zeros((0, 3), dtype=np.int64)
    tris = tris[(tris[:, 0] != tris[:, 1]) & (tris[:, 1] != tris[:, 2]) & (tris[:, 2] != tris[:, 0])]
    W = first      # (welded corner -> one of its source corners)
    out = []
    for mt, mv in _meshlets(tris, grid[W].astype(np.float64)):
        src = W[np.asarray(mv, dtype=np.int64)]
        local = {v: i for i, v in enumerate(mv)}
        tri = np.array([[local[v] for v in tris[t]] for t in mt], dtype=np.int64).reshape(-1, 3)
        k = int(nb[src].max())
        mcols = [_colour(c[src]) for c in cols]
        muvs = []
        for u in uvs:
            eu, bu, vu = _uv_set(u[src, 0])
            ev, bv, vv = _uv_set(u[src, 1])
            muvs.append(((eu, ev), (bu, bv), np.stack([vu, vv], 1)))
        cn = cone(grid[src] * step + org, tri) if cones else NO_CONE
        out.append(Meshlet(grid[src], k, _oct_enc(nrm[src], k), tq[src] if tangent else None, mcols, muvs, tri, cn))
    return out


def positions(m):
    """a meshlet's grid positions (n,3), read from its stored bytes alone when its other numbers are not needed"""
    if m.pos is not None: return m.pos
    r, data = m.raw
    nv, vb = r[4] >> 24, r[6] & 0x1FF
    lo, ex = r[0] | r[1] << 32, r[2] | r[3] << 32
    buf = np.frombuffer(bytes(data) + bytes(8), np.uint8)
    vat = np.arange(nv, dtype=np.int64) * vb
    out, at = np.empty((nv, 3), dtype=np.int64), 0
    for a in range(3):
        w = ((ex >> (21 * a)) & 0x1FFFFF).bit_length()
        out[:, a] = _field(buf, vat + at, w) + ((lo >> (21 * a)) & 0x1FFFFF)
        at += w
    return out


def box(shape, m):
    """a meshlet's box in the model's space (lo (3,), hi (3,)), from its record's words alone when it is stored: which meshlets a cut box reaches"""
    if m.raw is not None:
        r = m.raw[0]
        lo, ex = r[0] | r[1] << 32, r[2] | r[3] << 32
        a = np.array([(lo >> (21 * k)) & 0x1FFFFF for k in range(3)], dtype=np.float64)
        b = a + np.array([(ex >> (21 * k)) & 0x1FFFFF for k in range(3)], dtype=np.float64)
    else: a, b = m.pos.min(0).astype(np.float64), m.pos.max(0).astype(np.float64)
    return a * shape.step + shape.origin, b * shape.step + shape.origin


def bounds(shape):
    """the record's 10 floats as bytes: the stored box and sphere while they still hold every corner of every LOD (a cut only takes away or
    splits: the game's own bounds stay, a little loose at most); else the box round the corners and the smallest sphere round them, each grown
    by half a grid step (the corners' rounding onto the grid)."""
    step, org = shape.step, shape.origin
    pts = [positions(m) for lod in shape.lods for m in lod if m.counts[0]]
    if not pts: return shape.bounds
    W = np.unique(np.concatenate(pts), axis=0) * step + org
    lo, hi = W.min(0), W.max(0)
    old = np.array(struct.unpack("<10f", shape.bounds), dtype=np.float64)
    tol = step      # (the game's bounds are of the corners before rounding: a stored corner may be up to half a step past them)
    box = old[0:6] if np.all(old[0:3] - old[3:6] <= lo + tol) and np.all(old[0:3] + old[3:6] >= hi - tol) else \
        np.concatenate([(lo + hi) / 2, (hi - lo) / 2 + step * 0.5])
    if np.linalg.norm(W - old[6:9], axis=1).max() <= old[9] + tol: sph = old[6:10]
    else:
        c, r = _miniball(W)
        sph = np.concatenate([c, [r + step * 0.5]])
    return struct.pack("<10f", *box, *sph)


def regrid(shape, lo_world):
    """move the shape's grid origin down (whole steps) so a corner at lo_world fits; every meshlet's numbers (and stored words) move with it"""
    org, step = shape.origin, shape.step
    j = np.maximum(0, np.ceil((org - np.asarray(lo_world)) / step - 1e-9)).astype(np.int64)
    if not j.any(): return shape
    new = np.array(org - j * step, dtype=np.float32)
    for lod in shape.lods:
        for m in lod:
            if m.pos is not None: m.pos = m.pos + j
            if m.raw is not None:
                r = list(m.raw[0])
                lo = r[0] | r[1] << 32
                lo = sum((((lo >> (21 * a)) & 0x1FFFFF) + int(j[a])) << (21 * a) for a in range(3))
                if lo >> 63: raise PackedError("a position off the grid")
                r[0], r[1] = lo & 0xFFFFFFFF, lo >> 32
                m.raw = (tuple(r), m.raw[1])
    shape.head = struct.pack("<3f", *new.tolist()) + shape.head[12:16]
    return shape


def clip_packed(d, changes, nbits=8, cones=True):
    """the file with new geometry for some LODs of some packed shapes. changes: {shape index: {lod: change}}; a change is
    {"keep": [meshlet numbers kept exactly as stored], **geometry} (the geometry as `geometry` gives it, for the triangles that replace the
    others; "keep" may be left out: every meshlet is made again from the geometry). Bounds are made again (`bounds`). -> bytes"""
    shapes = parse(d)
    for s, lods in changes.items():
        if s not in shapes: raise PackedError("shape %d is not packed" % s)
        sh = shapes[s]
        lo = [np.asarray(g["positions"]).min(0) for g in lods.values() if len(g.get("positions", ()))]
        if lo: regrid(sh, np.min(lo, 0))
        for lod, g in lods.items():
            keep = [sh.lods[lod][i] for i in sorted(set(g.get("keep") or []))]
            sh.lods[lod] = keep + (build(sh, g, nbits=nbits, cones=cones) if len(g.get("tris", ())) else [])
            if not sh.lods[lod]:      # (no file of the game has a LOD without meshlets: what the game does with one is not known)
                raise PackedError("shape %d LOD %d would have no triangles left" % (s, lod))
        sh.bounds = bounds(sh)
    return write(d, {s: shapes[s] for s in changes})

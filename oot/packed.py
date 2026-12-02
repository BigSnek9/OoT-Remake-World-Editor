"""Packed model shapes: the meshlet form about 1 model in 8 stores its shapes in (FSHP flag 0x10), decoded on the CPU.

Worked out from the files (2026-11-11); see FINDINGS.md "Packed model shapes". The game draws these with task/mesh
shaders, so nothing in its CPU code decodes them; every field below was found by testing against the data.

FSHP +0x18 points to the shape's packed record (not a mesh list):
  +0x00 u32 the whole buffer's size, +0x10 -> {u32 this shape's block size, u32 0x40}, +0x20 -> u32[LODs] triangle
  counts, +0x28 -> u32[LODs] meshlet counts, +0x3C u32 max vertices per meshlet (64), +0x40 u32 max triangles (124),
  +0x45 u8 LOD count, +0x50 f32[6] bounding box centre and half size, f32[4] bounding sphere
The buffer (FRES +0xB0) holds one block per packed shape, in shape order, each block's size as above. A block:
  +0x00 f32[3] grid origin, +0x0C f32 grid step (0.0005), +0x10 u32 attribute flags (0x1 position, 0x20 normal,
  0x40 tangent, 0x400 / 0x800 colours 0 / 1, 0x1000 / 0x2000 / 0x10000 two-component sets: UV 0, UV 1, a third),
  +0x14 u32[16] each LOD's end in the meshlet table (cumulative), +0x54 the meshlet table, then the meshlets' bits.
A meshlet record (0x20 bytes, then 8 per two-component set, then 8 per colour):
  w0-w1: 3 x 21 bits, the meshlet's offset on the grid; w2-w3: 3 x 21 bits, its extent (axis bits = extent's bit length)
  w4: u16 the culling cone's axis (not needed to read), u8 triangles, u8 vertices; w5: data offset from the table start << 4 | (normal bits - 6)
  w6 & 0x1FF: vertex size in bits, bits 10-15 the cone's cutoff, 16-30 the position bits x / y / z; w7: 2 (0 without tangents)
  a two-component set: i16 U base, i16 V base; then U exponent eu (bits 0-3), V exponent ev (bits 12-15), top byte (V bits - 1) << 4 |
  (U bits - 1). A value is (base + stored) * 2^(e - 16): e is 4 (1/4096) unless the meshlet's UVs need a coarser step to fit (5..7 seen).
  Read as an unsigned base over 4096 before 2026-12-01: negative UVs came out 16 too high (unseen on tiled pictures) and e > 4 ones at the
  wrong scale; proved by the same corner in two meshlets of different e (oot/packedgrow.py has the facts).
  a colour: a mask byte (low nibble: the channels that are constant; high nibble 0xF: 8 bits a channel, else 32 bits, a float, each);
  then the constant RGBA
A meshlet's data, a little-endian bit stream: its vertices (fixed size each), then its triangles (3 local indices each,
bit_length(vertices - 1) bits). A vertex, from bit 0: position x, y, z (offset + value, times the step, plus the
origin); normal, octahedral, 2 x k bits; 1 bit bitangent sign + tangent, octahedral, 2 x 8 bits (if flag 0x40); the
colours' varying channels; then each two-component set, (base + value) * 2^(e - 16), in flag order (0x1000, 0x2000, 0x10000).
The third set (0x10000) is the lightmap coordinate (the "bake" attribute of unpacked shapes): checked 2026-11-12 on
Zora's Domain's procedural ivy, a Deku cave prop and a Gerudo sign: its triangles never overlap (1.00) and fill about half
of 0-1, as a lightmap's are, where UV 0 overlaps (tiled textures). Every static piece sampled carries it.
"""
import struct

import numpy as np


def _q(d, o): return struct.unpack_from("<Q", d, o)[0]


def _octahedral(x, y):
    """unit vectors from octahedral coordinates in [-1, 1]"""
    z = 1.0 - np.abs(x) - np.abs(y)
    t = np.clip(-z, 0.0, None)
    x = x - np.copysign(t, x)
    y = y - np.copysign(t, y)
    v = np.stack([x, y, z], 1)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _fields(buf, bitpos, width):
    """the width-bit values (width <= 25) starting at each bit position in bitpos, from the little-endian stream buf"""
    byte = bitpos >> 3
    w = buf[byte].astype(np.uint32) | (buf[byte + 1].astype(np.uint32) << 8) | \
        (buf[byte + 2].astype(np.uint32) << 16) | (buf[byte + 3].astype(np.uint32) << 24)
    return (w >> (bitpos & 7).astype(np.uint32)) & np.uint32((1 << width) - 1)


def blocks(d):
    """{shape index: (record address, block address)} for the file's first model's packed shapes"""
    mdl = _q(d, 0x28)
    shps = _q(d, mdl + 0x28)
    n_shp = struct.unpack_from("<H", d, mdl + 0x6A)[0]
    at = _q(d, _q(d, 0xB0) + 8)
    out = {}
    for s in range(n_shp):
        so = shps + s * 0x60
        if not struct.unpack_from("<I", d, so + 4)[0] & 0x10: continue
        rec = _q(d, so + 0x18)
        out[s] = (rec, at)
        at += struct.unpack_from("<I", d, _q(d, rec + 0x10))[0]
    return out


SETS = (0x1000, 0x2000, 0x10000)   # (UV 0, UV 1, the lightmap coordinate)


def decode(d, rec, block, lod=0):
    """one packed shape at a level of detail (or its last): positions (N,3), normals (N,3), uvs (N,2), indices (M,),
    bake (N,2) the lightmap coordinates (or (0,2) when the shape has none)"""
    ox, oy, oz, step, flags = struct.unpack_from("<4fI", d, block)
    tangent = 17 if flags & 0x40 else 0   # (bitangent sign + tangent)
    have = [x for x in SETS if flags & x]
    n_sets = len(have)   # (two-component sets; the colours' words follow theirs)
    n_colours = bin(flags & 0xC00).count("1")
    cum = (0,) + struct.unpack_from("<16I", d, block + 0x14)
    n_lod = min(16, max(1, d[rec + 0x45]))
    lod = min(lod, n_lod - 1)
    first, last = cum[lod], cum[lod + 1]
    table = block + 0x54
    n_all = max(cum)
    stride = (struct.unpack_from("<I", d, table + 0x14)[0] >> 4) // n_all if n_all else 0x28
    buf = np.frombuffer(bytes(d) + bytes(8), np.uint8)   # (reads take 4 bytes)
    pos, nrm, uvs, bake, idx, base = [], [], [], [], [], 0
    for m in range(first, last):
        r = struct.unpack_from("<%dI" % (stride // 4), d, table + m * stride)
        n, t = r[4] >> 24, (r[4] >> 16) & 0xFF
        if not n: continue
        lo, ex = r[0] | r[1] << 32, r[2] | r[3] << 32
        offset = [(lo >> s) & 0x1FFFFF for s in (0, 21, 42)]
        bits = [((ex >> s) & 0x1FFFFF).bit_length() for s in (0, 21, 42)]
        k = (r[5] & 15) + 6
        vb = r[6] & 0x1FF
        colours = 0
        for c in range(n_colours):
            mask = r[8 + 2 * (n_sets + c)] & 0xFF
            colours += (4 - bin(mask & 15).count("1")) * (8 if mask >> 4 == 15 else 32)
        start = (table + (r[5] >> 4)) * 8
        vstart = start + np.arange(n, dtype=np.int64) * vb
        at, p = 0, np.empty((n, 3))
        for a in range(3):
            p[:, a] = (_fields(buf, vstart + at, bits[a]) + offset[a]) if bits[a] else offset[a]
            at += bits[a]
        pos.append(p * step + (ox, oy, oz))
        km = float((1 << k) - 1)
        nx = _fields(buf, vstart + at, k) / km * 2 - 1
        ny = _fields(buf, vstart + at + k, k) / km * 2 - 1
        nrm.append(_octahedral(nx, ny))
        at += 2 * k + tangent + colours
        got = {}
        for si, which in enumerate(have):   # (each set: i16 U base, i16 V base; then the exponents, and the bit widths in the top byte)
            w0, w1 = r[8 + 2 * si], r[9 + 2 * si]
            ub, vbits = ((w1 >> 24) & 15) + 1, (w1 >> 28) + 1
            bu, bv = ((w0 & 0xFFFF) ^ 0x8000) - 0x8000, ((w0 >> 16) ^ 0x8000) - 0x8000
            u = (_fields(buf, vstart + at, ub).astype(np.int64) + bu) * 2.0 ** ((w1 & 15) - 16)
            v = (_fields(buf, vstart + at + ub, vbits).astype(np.int64) + bv) * 2.0 ** (((w1 >> 12) & 15) - 16)
            at += ub + vbits
            got[which] = np.stack([u, v], 1)
        uvs.append(got.get(0x1000, np.zeros((n, 2))))
        if 0x10000 in got: bake.append(got[0x10000])
        ib = max(1, (n - 1).bit_length())
        tri = _fields(buf, start + n * vb + np.arange(3 * t, dtype=np.int64) * ib, ib).astype(np.int64)
        if len(tri) and tri.max() >= n: raise ValueError("packed shape: meshlet index out of range")
        idx.append(tri + base)
        base += n
    if not pos: return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2)), np.zeros(0, np.int64), np.zeros((0, 2))
    p = np.concatenate(pos)
    bk = np.concatenate(bake) if bake and sum(len(b) for b in bake) == len(p) else np.zeros((0, 2))
    return p, np.concatenate(nrm), np.concatenate(uvs), np.concatenate(idx), bk

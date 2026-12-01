"""The game's textures (Tex/<name>.bntx.zs): one texture per file, as RGBA pixels for the viewer.

BNTX as this game has it (offsets found from its files; field names after BfresLibrary / BnTxx):
  BRTI (texture info): +0x16 u16 mip count, +0x1C u32 format, +0x24 u32 width, +0x28 u32 height,
        +0x34 u32 block height (log2, in GOBs), +0x70 u64 pointer to the mip offsets (u64 each, from the file start)
  format: high byte the kind (0x1A BC1, 0x1C BC3, 0x1D BC4, 0x1E BC5, 0x20 BC7, 0x2D-0x3A ASTC 4x4..12x12, 0x0B RGBA8),
        low byte the type (1: unorm, 2: snorm, 6: sRGB)
SIGNED (snorm) BC4 / BC5 (2026-11-25; e.g. Noise_Perlin_Distrotion_02_Dst, 0x1E02, the distortion picture of the Fire Temple's fire wall):
their two end values are signed bytes and the GPU gives the shader -1..1, so decode() reads them as signed (`_bc45_signed`) and hands back
biased bytes: 128 + 127 x value (128 is 0; 1 is -1, 255 is 1; a channel the format has not: 128, alpha 255). signed(fmt) says when.
Data is block-linear (Tegra GOBs: 64 bytes x 8 rows; inside one, see _deswizzle: found by trying every bit order). A mip's block height shrinks with it (see _mip_block_height);
checked against the mips' sizes in the file.
Decoding is texture2ddecoder's (in HookshotBuilder's Python); it gives BGRA.
"""
import struct

import numpy as np
import texture2ddecoder as t2d

ASTC = {0x2D: (4, 4), 0x2E: (5, 4), 0x2F: (5, 5), 0x30: (6, 5), 0x31: (6, 6), 0x32: (8, 5), 0x33: (8, 6), 0x34: (8, 8),
        0x35: (10, 5), 0x36: (10, 6), 0x37: (10, 8), 0x38: (10, 10), 0x39: (12, 10), 0x3A: (12, 12)}
BC = {0x1A: (8, t2d.decode_bc1), 0x1C: (16, t2d.decode_bc3), 0x1D: (8, t2d.decode_bc4), 0x1E: (16, t2d.decode_bc5),
      0x20: (16, t2d.decode_bc7)}


def info(d, at=None):
    """`at`: where the texture's BRTI block starts, for a file that holds many (the layout archive: oot/talkbox.py); else the file's first"""
    i = d.find(b"BRTI") if at is None else at
    if i < 0: raise ValueError("no texture")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    mips = struct.unpack_from("<H", d, i + 0x16)[0]
    fmt, = struct.unpack_from("<I", d, i + 0x1C)
    w, h = struct.unpack_from("<II", d, i + 0x24)
    layers, bh_log2 = struct.unpack_from("<II", d, i + 0x30)
    image_size, = struct.unpack_from("<I", d, i + 0x50)
    offsets = [q(q(i + 0x70) + 8 * k) for k in range(mips)]
    # (channels: where the GPU's view of it takes each of R, G, B, A from: 0 zero, 1 one, 2..5 the stored R G B A. A normal map keeps
    # Y in A and is read as R, A, 0, 1; a one-channel map as R, R, R, R; a colour picture as it is: 2, 3, 4, 5)
    return {"format": fmt, "width": w, "height": h, "block_height_log2": bh_log2, "mips": offsets, "layers": layers,
            "image_size": image_size, "channels": tuple(d[i + 0x58:i + 0x5C])}


def signed(fmt):
    """is this format one the GPU reads as -1..1 (snorm BC4 / BC5: decode() gives biased bytes, 128 = 0)?"""
    return fmt >> 8 in (0x1D, 0x1E) and fmt & 0xFF == 2


def swizzled(px, channels, signed_bytes=False):
    """RGBA bytes as the GPU's view of the texture gives them to a shader (info()["channels"]); unchanged when the channels are unknown.
    signed_bytes: the bytes are biased signed values (signed()), so a channel the view fills with 0 is 128"""
    if len(channels) != 4 or tuple(channels) == (2, 3, 4, 5) or any(c > 5 for c in channels): return px
    a = np.frombuffer(px, np.uint8).reshape(-1, 4)
    out = np.empty_like(a)
    for k, c in enumerate(channels): out[:, k] = (128 if signed_bytes else 0) if c == 0 else 255 if c == 1 else a[:, c - 2]
    return out.tobytes()


def _bc4_signed(b):
    """the 16 values of signed BC4 blocks (b: (rows, cols, 8) bytes) as floats -1..1, (rows, cols, 16) in pixel order y * 4 + x"""
    e0 = b[..., 0].view(np.int8).astype(np.float32)
    e1 = b[..., 1].view(np.int8).astype(np.float32)
    e0, e1 = np.maximum(e0, -127) / 127, np.maximum(e1, -127) / 127      # (-128 reads as -1 too)
    bits = np.zeros(b.shape[:2], np.uint64)
    for k in range(6): bits |= b[..., 2 + k].astype(np.uint64) << np.uint64(8 * k)
    idx = ((bits[..., None] >> (np.uint64(3) * np.arange(16, dtype=np.uint64))) & np.uint64(7)).astype(np.int64)
    i = np.arange(8, dtype=np.float32)
    eight = (b[..., 0].view(np.int8) > b[..., 1].view(np.int8))[..., None]      # (first above second: 8 values, else 6 and the two ends -1, 1)
    w8 = np.where(i == 0, 1, np.where(i == 1, 0, (8 - i) / 7))
    w6 = np.where(i == 0, 1, np.where(i == 1, 0, (6 - i) / 5))
    w = np.where(eight, w8, w6)                                          # (rows, cols, 8): the weight of e0 for each index
    pal = w * e0[..., None] + (1 - w) * e1[..., None]
    pal = np.where(~eight & (i == 6), -1.0, np.where(~eight & (i == 7), 1.0, pal))
    return np.take_along_axis(pal, idx, axis=-1)


def _bc45_signed(blocks, cols, rows, w, h, two):
    """RGBA biased bytes (see SIGNED) of signed BC4 (one channel) or BC5 (two: R then G, 8 bytes each)"""
    b = np.frombuffer(blocks, np.uint8).reshape(rows, cols, 16 if two else 8)
    out = np.full((rows * 4, cols * 4, 4), 128, np.uint8)
    out[..., 3] = 255
    for ch in range(2 if two else 1):
        v = _bc4_signed(b[..., 8 * ch: 8 * ch + 8].copy())                 # (rows, cols, 16)
        v = v.reshape(rows, cols, 4, 4).transpose(0, 2, 1, 3).reshape(rows * 4, cols * 4)
        out[..., ch] = np.clip(np.rint(v * 127 + 128), 1, 255).astype(np.uint8)
    return out[:h, :w].tobytes()


def _mip_block_height(rows, bh):
    """the block height (in GOBs) a mip of that many block rows uses: the texture's, halved while it's too tall"""
    while bh > 1 and rows <= (bh // 2) * 8: bh //= 2
    return bh


def _deswizzle(src, cols, rows, bpp, bh):
    """block-linear bytes -> rows of blocks (bpp bytes each)"""
    width_gobs = (cols * bpp + 63) // 64
    y = np.arange(rows, dtype=np.int64)[:, None]
    xb = (np.arange(cols, dtype=np.int64) * bpp)[None, :]
    gob = ((y // (8 * bh)) * 512 * bh * width_gobs + (xb // 64) * 512 * bh + ((y % (8 * bh)) // 8) * 512)
    xo, yo = xb % 64, y % 8
    addr = gob + (xo // 32) * 256 + (yo // 4) * 128 + ((xo % 32) // 16) * 64 + ((yo % 4) // 2) * 32 + (yo % 2) * 16 + (xo % 16)
    need = int(addr.max()) + bpp
    buf = np.frombuffer(src, np.uint8)
    if len(buf) < need: buf = np.concatenate([buf, np.zeros(need - len(buf), np.uint8)])
    take = addr[..., None] + np.arange(bpp)
    return buf[take].tobytes()


def decode(d, max_dim=512, layer=0, at=None):
    """(width, height, RGBA bytes) of the largest mip no bigger than max_dim (or the smallest mip), of that layer of an
    array texture (each layer's mips follow the last's, 0x200-aligned: e.g. MaterialAlb, 90 layers)."""
    t = info(d, at)
    if layer:
        if layer >= t["layers"]: raise ValueError(f"layer {layer} of {t['layers']}")
        stride = (t["image_size"] // t["layers"]) & ~0x1FF
        t["mips"] = [o + layer * stride for o in t["mips"]]
    kind = t["format"] >> 8
    if kind in ASTC: (bw, bh_px), bpp = ASTC[kind], 16
    elif kind in BC: (bw, bh_px), bpp = (4, 4), BC[kind][0]
    elif kind == 0x0B: (bw, bh_px), bpp = (1, 1), 4
    else: raise ValueError(f"format 0x{t['format']:04x} not supported")
    m = 0
    while m + 1 < len(t["mips"]) and max(t["width"] >> m, t["height"] >> m) > max_dim: m += 1
    w, h = max(1, t["width"] >> m), max(1, t["height"] >> m)
    cols, rows = -(-w // bw), -(-h // bh_px)
    start = t["mips"][m]
    gbh = _mip_block_height(rows, 1 << t["block_height_log2"])
    # (the last or only mip runs to its own size in whole GOB blocks: 64 bytes wide, 8 x bh rows tall; not a fixed
    # 64 KB, which cut big single-mip textures short, e.g. UI/Tex/Icon/Item_Hammer, 1440 x 1440 ASTC 4x4)
    size = -(-cols * bpp // 64) * -(-rows // (8 * gbh)) * 512 * gbh
    end = t["mips"][m + 1] if m + 1 < len(t["mips"]) else min(len(d), start + size)
    blocks = _deswizzle(d[start:end], cols, rows, bpp, gbh)
    if signed(t["format"]): return w, h, _bc45_signed(blocks, cols, rows, w, h, kind == 0x1E)
    if kind in ASTC: bgra = t2d.decode_astc(blocks, w, h, bw, bh_px)
    elif kind in BC: bgra = BC[kind][1](blocks, w, h)
    else:
        rgba = np.frombuffer(blocks, np.uint8).reshape(rows, cols, 4)
        return w, h, rgba[:h, :w].tobytes()
    px = np.frombuffer(bgra, np.uint8).reshape(h, w, 4)[..., [2, 1, 0, 3]].copy()
    if kind == 0x1A: px[..., 3] = _bc1_alpha(blocks, cols, rows)[:h, :w]
    return w, h, px.tobytes()


def _bc1_alpha(blocks, cols, rows):
    """BC1's 1-bit alpha (texture2ddecoder leaves it opaque): in a block whose first colour is not above the second,
    index 3 is transparent"""
    b = np.frombuffer(blocks, np.uint8).reshape(rows, cols, 8)
    c0 = b[..., 0].astype(np.uint16) | (b[..., 1].astype(np.uint16) << 8)
    c1 = b[..., 2].astype(np.uint16) | (b[..., 3].astype(np.uint16) << 8)
    bits = b[..., 4].astype(np.uint32) | (b[..., 5].astype(np.uint32) << 8) | (b[..., 6].astype(np.uint32) << 16) |         (b[..., 7].astype(np.uint32) << 24)
    idx = (bits[..., None] >> (2 * np.arange(16, dtype=np.uint32))) & 3   # (rows, cols, 16): pixel y*4+x
    clear = (c0 <= c1)[..., None] & (idx == 3)
    a = np.where(clear, 0, 255).astype(np.uint8).reshape(rows, cols, 4, 4)
    return a.transpose(0, 2, 1, 3).reshape(rows * 4, cols * 4)

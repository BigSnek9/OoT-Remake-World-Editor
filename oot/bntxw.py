"""WRITING the game's single-texture BNTX files (Tex/<name>.bntx.zs) as its own tool wrote them: the baked light pictures
(RBake_Scene_*) a placed room's light is packed into (oot/roomlight.py).

THE LAYOUT (files: all 1,430 Tex/RBake_Scene_* rebuilt byte for byte from what parse() reads, tests/test_bntxw.py; reading as oot/bntx.py):
  0x000 header: "BNTX", version 0x00040101, BOM FEFF, alignment log2 12, target 0x40; +0x10 u32 the name's chars; +0x16 u16 0x1A0 (_STR);
        +0x18 u32 _RLT; +0x1C u32 file size.
  0x020 "Ounc" (this console's NX block): texture count 1, +0x08 -> the texture array (0x198), +0x10 -> BRTD (0xFF0), +0x18 -> _DIC,
        +0x20 -> the memory pool (0x58, 0x140 zero bytes); 0x198: -> BRTI.
  0x1A0 _STR: its size (to BRTI) twice, count 1, the empty string (the _DIC root's key), then u16 length + name + NUL, 8-aligned.
  _DIC: one name (oot/evfl.py build_dic), then BRTI (8-aligned), running to BRTD at 0xFF0:
        +0x10 0x209, +0x14 0x10000 (one mip), +0x18 1, +0x1C format, +0x20 0x21, +0x24 width, +0x28 height, +0x2C 1, +0x30 layers,
        +0x34 block height (log2 GOBs), +0x38 0x100C9, +0x50 image size, +0x54 0x200, +0x58 channels, +0x5C dimension (1 2D, 5 2D array),
        +0x60 -> name, +0x68 -> 0x20, +0x70 -> mip offsets, +0x80/+0x88 -> two 0x100-byte zero areas right after BRTI's 0xA0 bytes,
        then the mip offset array (one u64: 0x1000).
  0xFF0 BRTD: size = data + 0x10; the data at 0x1000, padded to 0x1000; then _RLT (two sections: 0 .. mip array + 8, and BRTD).
BLOCK HEIGHT: the GOB count round(rows / 8) taken up to a power of two (at most 16), kept only when it pads the block rows no more than one
GOB does, else one GOB (files: 1,430 of 1,430; e.g. rows 9 and 10 one GOB, 12 to 15 two, 26 to 31 four, 41 to 48 one, 250 to 256 sixteen).
DATA: each layer block-linear (oot/bntx.py _deswizzle), layers one after another, each padded to 0x200; the bytes no block uses are zero."""
import struct

import numpy as np

from .evfl import build_dic

STR_AT, BRTD_AT, DATA_AT, POOL_AT, POOL = 0x1A0, 0xFF0, 0x1000, 0x58, 0x140
BPP = {0x1A: 8, 0x1D: 8}         # bytes per 4x4 block by format kind (the rest of the kinds the light pictures use, BC5/BC6H/BC7: 16)


def bpp(fmt): return BPP.get(fmt >> 8, 16)


def block_height(rows):
    """log2 of the GOB height the game's tool picks for that many block rows (above)"""
    g, b = max(1, (rows + 4) // 8), 0
    while (1 << b) < g and b < 4: b += 1
    return b if -(-rows // (8 << b)) * (8 << b) == -(-rows // 8) * 8 else 0


def _addr(cols, rows, bp, bh):
    width_gobs = (cols * bp + 63) // 64
    y = np.arange(rows, dtype=np.int64)[:, None]
    xb = (np.arange(cols, dtype=np.int64) * bp)[None, :]
    gob = ((y // (8 * bh)) * 512 * bh * width_gobs + (xb // 64) * 512 * bh + ((y % (8 * bh)) // 8) * 512)
    xo, yo = xb % 64, y % 8
    return gob + (xo // 32) * 256 + (yo // 4) * 128 + ((xo % 32) // 16) * 64 + ((yo % 4) // 2) * 32 + (yo % 2) * 16 + (xo % 16)


def layer_size(cols, rows, bp, bhl):
    bh = 1 << bhl
    return -(-cols * bp // 64) * 64 * (-(-rows // (8 * bh)) * 8 * bh)


def image_size(cols, rows, bp, bhl, layers):
    per = layer_size(cols, rows, bp, bhl)
    if layers > 1: per = -(-per // 0x200) * 0x200
    return per * layers


def parse(d):
    """{name, format, width, height, layers, channels, dim, blocks: [(rows, cols, bpp) uint8 array per layer]} of a one-texture, one-mip file"""
    b = struct.unpack_from("<Q", d, 0x198)[0]
    u = lambda o: struct.unpack_from("<I", d, b + o)[0]
    if d[b:b + 4] != b"BRTI" or struct.unpack_from("<H", d, b + 0x16)[0] != 1: raise ValueError("not a one-mip texture")
    fmt, w, h, layers, bhl, size = u(0x1C), u(0x24), u(0x28), u(0x30), u(0x34), u(0x50)
    np_ = struct.unpack_from("<Q", d, b + 0x60)[0]
    n = struct.unpack_from("<H", d, np_)[0]
    name = d[np_ + 2:np_ + 2 + n].decode()
    bp = bpp(fmt)
    cols, rows = -(-w // 4), -(-h // 4)
    start = struct.unpack_from("<Q", d, struct.unpack_from("<Q", d, b + 0x70)[0])[0]
    per = size // layers
    addr = _addr(cols, rows, bp, 1 << bhl)
    take = addr[..., None] + np.arange(bp)
    out = []
    for k in range(layers):
        buf = np.frombuffer(d, np.uint8, count=per, offset=start + k * per)
        out.append(buf[take].reshape(rows, cols, bp).copy())
    return {"name": name, "format": fmt, "width": w, "height": h, "layers": layers, "channels": bytes(d[b + 0x58:b + 0x5C]),
            "dim": u(0x5C), "blocks": out}


def build(name, fmt, width, height, blocks, channels, dim=None):
    """the file's bytes; blocks: one (rows, cols, bpp) uint8 array per layer (rows = ceil(height / 4), cols = ceil(width / 4))"""
    layers = len(blocks)
    dim = dim if dim is not None else (5 if layers > 1 else 1)
    bp = bpp(fmt)
    cols, rows = -(-width // 4), -(-height // 4)
    bhl = block_height(rows)
    size = image_size(cols, rows, bp, bhl, layers)
    per = size // layers
    data = np.zeros(-(-size // 0x1000) * 0x1000, np.uint8)
    addr = _addr(cols, rows, bp, 1 << bhl)
    take = (addr[..., None] + np.arange(bp)).reshape(-1)
    for k, bl in enumerate(blocks):
        if bl.shape != (rows, cols, bp): raise ValueError(f"layer {k}: blocks {bl.shape}, want {(rows, cols, bp)}")
        data[k * per + take] = bl.reshape(-1)
    nm = name.encode()
    out = bytearray(DATA_AT)
    put = lambda f, o, *v: struct.pack_into("<" + f, out, o, *v)
    # strings: the empty one (the root's key) at STR_AT + 0x14, the name after it
    empty_at = STR_AT + 0x14
    name_at = empty_at + 4
    dic_at = -(-(name_at + 2 + len(nm) + 1) // 8) * 8
    brti = dic_at + 0x28
    put("I", STR_AT, 0x5254535F); put("I", STR_AT + 4, brti - STR_AT); put("I", STR_AT + 8, brti - STR_AT); put("I", STR_AT + 0x10, 1)
    put("H", name_at, len(nm)); out[name_at + 2:name_at + 2 + len(nm)] = nm
    nodes = build_dic([name])
    put("I", dic_at, 0x4349445F); put("I", dic_at + 4, 1)
    for i, (bit, left, right, key) in enumerate(nodes):
        e = dic_at + 8 + 16 * i
        put("IHHQ", e, bit, left, right, empty_at if i == 0 else name_at)
    # header and the Ounc block
    put("4sI", 0, b"BNTX", 0); put("I", 8, 0x00040101); put("HBB", 0xC, 0xFEFF, 12, 0x40)
    put("I", 0x10, name_at + 2); put("HH", 0x14, 0, STR_AT)
    put("4sI", 0x20, b"Ounc", 1); put("Q", 0x28, 0x198); put("Q", 0x30, BRTD_AT); put("Q", 0x38, dic_at); put("Q", 0x40, POOL_AT)
    put("Q", 0x198, brti)
    # BRTI
    mips = brti + 0xA0 + 0x200
    put("4sII", brti, b"BRTI", BRTD_AT - brti, BRTD_AT - brti)
    put("IIIIIIIIIII", brti + 0x10, 0x209, 0x10000, 1, fmt, 0x21, width, height, 1, layers, bhl, 0x100C9)
    put("II", brti + 0x50, size, 0x200); out[brti + 0x58:brti + 0x5C] = channels; put("I", brti + 0x5C, dim)
    put("QQQQQQ", brti + 0x60, name_at, 0x20, mips, 0, brti + 0xA0, brti + 0x1A0)
    put("Q", mips, DATA_AT)
    # BRTD, the data, _RLT
    put("4sIQ", BRTD_AT, b"BRTD", 0, len(data) + 0x10)
    rlt = DATA_AT + len(data)
    r = bytearray(b"_RLT" + struct.pack("<II", rlt, 2) + bytes(4))
    r += struct.pack("<QIIII", 0, 0, mips + 8, 0, 4)
    r += struct.pack("<QIIII", 0, BRTD_AT, len(data) + 0x10, 4, 1)
    r += struct.pack("<IHBB", 0x28, 2, 1, (0x198 - 0x28 - 8) // 8)
    r += struct.pack("<IHBB", 0x38, 2, 2, (brti + 0x80 - 0x38 - 16) // 8)
    r += struct.pack("<IHBB", dic_at + 0x10, 2, 1, 1)
    r += struct.pack("<IHBB", brti + 0x60, 1, 3, 0)
    r += struct.pack("<IHBB", 0x30, 2, 1, (mips - 0x30 - 8) // 8)
    put("I", 0x18, rlt); put("I", 0x1C, rlt + len(r))
    return bytes(out) + data.tobytes() + bytes(r)

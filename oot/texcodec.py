"""BLOCK-COMPRESSED PICTURES the game's baked light is stored in: BC6H (half floats, signed or not), BC5 (two bytes) and BC7 (RGBA bytes, the
light's directions), decoded and encoded by native/texcodec.cpp (built into oot/lightbake.dll), and the Switch's block-linear layout they sit in.

The encoder searches every BC6H mode and shape, as the game's own encoder did (its ground light uses all 14 modes; texcodec.cpp says
which how often). Proven on the game's blocks (tests/test_texcodec.py): the decoder gives the game's values bit for bit as the D3D11
format defines them, and re-encoding the game's decoded blocks gives them back within the format's own steps.

    bc6h_decode(blocks, signed=True)       -> (n, 16, 3) float32, texels of each 4x4 block row by row
    bc6h_encode(texels, signed=True)       -> bytes (n blocks of 16)
    bc5_decode(blocks) / bc5_encode(texels (n, 16, 2) uint8)
    bc7_decode(blocks) -> (n, 16, 4) uint8 RGBA / bc7_encode(texels (n, 16, 3 or 4) uint8, opaque) -> bytes   (modes 0-6 searched, as the
                                           game's un3 pictures use: texcodec.cpp says which how often)
    to_blocks(img) / from_blocks(blocks, h, w)   -> a picture (h, w, c) to its 4x4 blocks (n, 16, c) and back
    linear(cols, rows, bpp, block_height)  -> each block's byte offset in the block-linear layout (rows, cols)
    unswizzle(data, cols, rows, bpp, bh) / swizzle(blocks, cols, rows, bpp, bh, size)
"""
import ctypes

import numpy as np

from . import lightbake


def _lib():
    lib = lightbake._load()
    if not getattr(lib, "_tc_ready", False):
        u8p, u16p = ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(ctypes.c_uint16)
        lib.tc_bc6h_decode.argtypes = [u8p, ctypes.c_int64, ctypes.c_int, u16p, ctypes.c_int]
        lib.tc_bc6h_encode.argtypes = [u16p, ctypes.c_int64, ctypes.c_int, u8p, ctypes.c_int]
        lib.tc_bc5_decode.argtypes = [u8p, ctypes.c_int64, u8p, ctypes.c_int]
        lib.tc_bc5_encode.argtypes = [u8p, ctypes.c_int64, u8p, ctypes.c_int]
        lib.tc_bc7_decode.argtypes = [u8p, ctypes.c_int64, u8p, ctypes.c_int]
        lib.tc_bc7_encode.argtypes = [u8p, ctypes.c_int64, u8p, ctypes.c_int]
        lib.tc_bc7_tune.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lib._tc_ready = True
    return lib


def _ptr(a, t):
    return a.ctypes.data_as(ctypes.POINTER(t))


def bc6h_decode(blocks, signed=True, threads=0):
    b = np.ascontiguousarray(np.frombuffer(bytes(blocks), np.uint8))
    n = len(b) // 16
    out = np.empty((n, 16, 3), np.uint16)
    if n: _lib().tc_bc6h_decode(_ptr(b, ctypes.c_uint8), n, int(bool(signed)), _ptr(out, ctypes.c_uint16), threads)
    return out.view(np.float16).astype(np.float32)


def bc6h_encode(texels, signed=True, threads=0):
    h = np.ascontiguousarray(np.asarray(texels, np.float32).reshape(-1, 16, 3).astype(np.float16).view(np.uint16))
    n = len(h)
    out = np.zeros(n * 16, np.uint8)
    if n: _lib().tc_bc6h_encode(_ptr(h, ctypes.c_uint16), n, int(bool(signed)), _ptr(out, ctypes.c_uint8), threads)
    return out.tobytes()


def bc5_decode(blocks, threads=0):
    b = np.ascontiguousarray(np.frombuffer(bytes(blocks), np.uint8))
    n = len(b) // 16
    out = np.empty((n, 16, 2), np.uint8)
    if n: _lib().tc_bc5_decode(_ptr(b, ctypes.c_uint8), n, _ptr(out, ctypes.c_uint8), threads)
    return out


def bc5_encode(texels, threads=0):
    t = np.ascontiguousarray(np.asarray(texels, np.uint8).reshape(-1, 16, 2))
    n = len(t)
    out = np.zeros(n * 16, np.uint8)
    if n: _lib().tc_bc5_encode(_ptr(t, ctypes.c_uint8), n, _ptr(out, ctypes.c_uint8), threads)
    return out.tobytes()


def bc7_decode(blocks, threads=0):
    """n BC7 blocks -> (n, 16, 4) uint8 RGBA"""
    b = np.ascontiguousarray(np.frombuffer(bytes(blocks), np.uint8))
    n = len(b) // 16
    out = np.empty((n, 16, 4), np.uint8)
    if n: _lib().tc_bc7_decode(_ptr(b, ctypes.c_uint8), n, _ptr(out, ctypes.c_uint8), threads)
    return out


BC7_ENCODER = 1      # the BC7 encoder's version (native/texcodec.cpp bc7_encode_block and what it calls): BUMP IT when its output can change, as kept
                     # answers made with it are keyed by it (oot/roomlight.py turned patches kept on disk)
BC7_TUNE = (4, 2, 4)      # the search bc7_tune set last (parts, refined, ramp): texcodec.cpp's defaults until it is called


def bc7_encode(texels, threads=0):
    """(n, 16, 3 or 4) uint8 -> n BC7 blocks, opaque: alpha 255 (a given alpha must be 255 everywhere, as in the game's own pictures)"""
    t = np.asarray(texels, np.uint8)
    t = t.reshape(-1, 16, t.shape[-1])
    if t.shape[-1] == 3: t = np.concatenate([t, np.full(t.shape[:2] + (1,), 255, np.uint8)], 2)
    elif t.shape[-1] != 4: raise ValueError("bc7_encode: 3 or 4 channels")
    elif (t[..., 3] != 255).any(): raise ValueError("bc7_encode: opaque only (alpha 255)")
    t = np.ascontiguousarray(t)
    n = len(t)
    out = np.zeros(n * 16, np.uint8)
    if n: _lib().tc_bc7_encode(_ptr(t, ctypes.c_uint8), n, _ptr(out, ctypes.c_uint8), threads)
    return out.tobytes()


def bc7_tune(parts=4, refined=2, ramp=4):
    """the encoder's search: partitions of each of modes 0-3 fitted in full (1-64), candidates refined, index steps from each end the extreme
    pixels are tried on (1-16) (texcodec.cpp)"""
    global BC7_TUNE
    _lib().tc_bc7_tune(int(parts), int(refined), int(ramp))
    BC7_TUNE = (int(parts), int(refined), int(ramp))


def to_blocks(img):
    """(h, w, c) with h, w multiples of 4 -> (h/4 * w/4, 16, c), blocks row by row"""
    h, w, c = img.shape
    return img.reshape(h // 4, 4, w // 4, 4, c).transpose(0, 2, 1, 3, 4).reshape(-1, 16, c)


def from_blocks(blocks, h, w):
    c = blocks.shape[-1]
    return blocks.reshape(h // 4, w // 4, 4, 4, c).transpose(0, 2, 1, 3, 4).reshape(h, w, c)


def linear(cols, rows, bpp, bh):
    """the byte offset of each block (rows, cols) in the Switch's block-linear layout, `bh` GOBs high (oot/bntx.py _deswizzle's formula)"""
    width_gobs = (cols * bpp + 63) // 64
    y = np.arange(rows, dtype=np.int64)[:, None]
    xb = (np.arange(cols, dtype=np.int64) * bpp)[None, :]
    gob = (y // (8 * bh)) * 512 * bh * width_gobs + (xb // 64) * 512 * bh + ((y % (8 * bh)) // 8) * 512
    xo, yo = xb % 64, y % 8
    return gob + (xo // 32) * 256 + (yo // 4) * 128 + ((xo % 32) // 16) * 64 + ((yo % 4) // 2) * 32 + (yo % 2) * 16 + (xo % 16)


def unswizzle(data, cols, rows, bpp, bh):
    """block-linear bytes -> (rows * cols, bpp) bytes, blocks row by row"""
    addr = linear(cols, rows, bpp, bh).ravel()
    buf = np.frombuffer(bytes(data), np.uint8)
    return buf[addr[:, None] + np.arange(bpp)]


def swizzle(blocks, cols, rows, bpp, bh, size, base=None):
    """(rows * cols, bpp) bytes -> block-linear bytes of `size` (the gaps as in `base`, else zero)"""
    out = np.zeros(size, np.uint8) if base is None else np.frombuffer(bytes(base), np.uint8).copy()
    addr = linear(cols, rows, bpp, bh).ravel()
    out[addr[:, None] + np.arange(bpp)] = np.asarray(blocks, np.uint8).reshape(-1, bpp)
    return out.tobytes()

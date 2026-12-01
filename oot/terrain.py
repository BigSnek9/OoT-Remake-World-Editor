"""Heightmap terrain (romfs/TerrainArc): the ground under many overworld areas, which no placed model draws.

Worked out from the files (2026-11-11); see FINDINGS.md "Terrain".

An area's set names its terrain in Banc/GameBancParam/<set>.game__banc__GameBancParam.bgyml, TerrainSceneName (often
inherited through "$parent"). TerrainArc/<scene>.tscb lists the scene's tiles, a quadtree; TerrainArc/<scene>/ holds a
tile's files by name, only for the tiles that have data.

.tscb (little endian; offsets at +0x70.. are relative to where they're stored):
  +0x10 f32 world scale (500: tile coordinates x 500 = metres), +0x14 f32 height scale (800)
  +0x34 u32 material count, +0x38 u32 tile count, +0x74 -> material offsets, +0x78 -> tile offsets
  a material (0x40): +0x00 u32 index (its layer of MaterialAlb), +0x10 f32[2] texture scale (repeats per metre),
    +0x30 f32[3] colour (linear; the layer's average). The 90 materials are the same in every scene.
  a tile: +0x00 f32 centre x, +0x04 centre z, +0x08 edge length (2.0 for the root); +0x60 -> its name ("1300000024")
Tile files are TARB: "TARB", u32 1, u16 1, u16 header size (0x14), u32 size, u32 compressed size, then a zstd frame.
Inside: a 0x1C-byte header, then blocks given as (offset from where the pair is stored, size) at +0x1C, +0x24, +0x2C.
Images are 260 x 260 samples, block-linear (block height 16); samples 2..258 span the tile (257 points, 256 cells).
  .hght: the last block is f32 heights / the height scale; the first (260 x 260 x 4, not block-linear) is the same heights packed for
    the game's own code (oot/ground.py `packed`: a file with one changed and not the other shows holes in the ground)
  .mate: two RGBA8 layers: 0 = up to four material indices (127: none), 1 = their weights (sum about 255). The first index's
    high bit is a flag: a hole, the ground is not drawn there (HOLE below)
"""
import os
import struct

import numpy as np

from . import byml
from .bntx import _deswizzle

N, BORDER, CELLS = 260, 2, 256
# A sample's first material index carries a flag in its high bit: the game cuts the ground away there (it sits on every grotto hole of
# Hyrule Field, on Kakariko's well and the floors of its houses you can enter, on a flat sheet through Death Mountain Trail's path). The
# index itself is the low seven bits (127: none; 255: none, flagged). Read from the files 2026-11-14; web/js/terrain.js groundMask.
HOLE = 0x80


def _tarb(d):
    if d[:4] != b"TARB": raise ValueError("not TARB")
    hs, size, csize = struct.unpack_from("<HII", d, 0x0A)
    from compression import zstd
    out = zstd.decompress(d[hs:hs + csize])
    if len(out) != size: raise ValueError("TARB size")
    return out


def _blocks(d):
    """the TARB payload's blocks, in order (absent ones skipped)"""
    out = []
    for at in (0x1C, 0x24, 0x2C):
        off, size = struct.unpack_from("<II", d, at)
        if size: out.append(d[at + off: at + off + size])
    return out


def _image(b, bpp, layer=0):
    size = len(b) // max(1, len(b) // 0x66000) if bpp == 4 else len(b)
    return np.frombuffer(_deswizzle(b[layer * size:(layer + 1) * size], N, N, bpp, 16), np.uint8)


_SCENE_NAMES = {}


def scene_name(game, set_name):
    """the terrain scene a set uses, or None. Remembered per game folder: the grass step asks it for every plant it checks (16,000 times on a
    Kokiri Forest test level, 6.8 s of the build reading the same few files)"""
    key = (id(game), getattr(game, "romfs", None), set_name)
    if key not in _SCENE_NAMES: _SCENE_NAMES[key] = _scene_name(game, set_name)
    return _SCENE_NAMES[key]


def _scene_name(game, set_name):
    path = f"Banc/GameBancParam/{set_name}.game__banc__GameBancParam.bgyml"
    for _ in range(8):
        if not os.path.exists(game.path(path)): return None
        p = byml.read(game.read(path)[0])[1]
        if p.get("TerrainSceneName"): return p["TerrainSceneName"]
        parent = p.get("$parent")
        if not parent: return None
        path = parent.replace("Work/", "", 1).replace(".gyml", ".bgyml")
    return None


def scene(game, name):
    """(height scale, materials [(layer, rgb, uv scale)], tiles [(name, x0, z0, size)] in metres), tiles with height data
    only"""
    d = game.read(f"TerrainArc/{name}.tscb")[0] if not os.path.exists(game.path(f"TerrainArc/{name}.tscb")) \
        else open(game.path(f"TerrainArc/{name}.tscb"), "rb").read()
    u = lambda o: struct.unpack_from("<I", d, o)[0]
    rel = lambda o: o + u(o)
    world, hscale = struct.unpack_from("<2f", d, 0x10)
    mats = []
    for i in range(u(0x34)):
        m = rel(rel(0x74) + 4 * i)
        mats.append((u(m), struct.unpack_from("<3f", d, m + 0x30), struct.unpack_from("<2f", d, m + 0x10)))
    tiles = []
    for i in range(u(0x38)):
        a = rel(rel(0x78) + 4 * i)
        cx, cz, e = struct.unpack_from("<3f", d, a)
        n = rel(a + 0x60)
        tname = d[n:d.index(b"\0", n)].decode()
        if os.path.exists(game.path(f"TerrainArc/{name}/{tname}.hght")):
            tiles.append((tname, (cx - e / 2) * world, (cz - e / 2) * world, e * world))
    return hscale, mats, tiles


def _tile_maps(game, name, tname, hscale):
    """a tile's heights (257, 257) f32 in metres and materials (257, 257, 8) u8: 4 indices (127: none), 4 weights"""
    H = np.frombuffer(_image(_blocks(_tarb(open(game.path(f"TerrainArc/{name}/{tname}.hght"), "rb").read()))[-1], 4), "<f4")
    H = (H.reshape(N, N)[BORDER:BORDER + CELLS + 1, BORDER:BORDER + CELLS + 1] * hscale).astype("<f4")
    M = np.zeros((CELLS + 1, CELLS + 1, 8), np.uint8)
    M[..., :4] = 127
    mpath = game.path(f"TerrainArc/{name}/{tname}.mate")
    if os.path.exists(mpath):
        b = _blocks(_tarb(open(mpath, "rb").read()))[-1]
        for layer in range(2):
            M[..., 4 * layer:4 * layer + 4] = _image(b, 4, layer).reshape(N, N, 4)[BORDER:BORDER + CELLS + 1, BORDER:BORDER + CELLS + 1]
    return H, M


_HEIGHT_CACHE = {}


def height_at(game, set_name, x, z):
    """the terrain height (m) under (x, z) in a set, the finest tile with data; None for a set with no heightmap (a dungeon room) or a spot no tile covers. Rough in absolute terms (Kokiri Forest's
    was 5 m off the arrival's own y): the viewer's own raycast is better where it has one"""
    name = scene_name(game, set_name)
    if not name: return None
    key = (id(game), name)
    if key not in _HEIGHT_CACHE: _HEIGHT_CACHE[key] = (scene(game, name), {})
    (hs, _, tl), maps = _HEIGHT_CACHE[key]
    best = None
    for tn, x0, z0, size in tl:
        if x0 <= x < x0 + size and z0 <= z < z0 + size and (best is None or size < best[0]):
            if tn not in maps: maps[tn] = _tile_maps(game, name, tn, hs)
            r, c = int(round((z - z0) / size * 256)), int(round((x - x0) / size * 256))
            v = float(maps[tn][0][r, c])
            if v > 0: best = (size, v, bool(maps[tn][1][r, c, 0] & HOLE))
    return best[1] if best and not best[2] else None      # (a hole in the finest tile there: no ground, whatever a coarser tile says)


def heights_at(game, set_name, X, Z):
    """height_at at many points at once, by its very rule (the finest tile with data, its nearest sample, a hole there: none): an array, nan where
    height_at says None (2026-11-17: Play seemed stuck: the grass step asked height_at one plant at a time, 28 s of a build)"""
    X, Z = np.asarray(X, np.float64), np.asarray(Z, np.float64)
    val = np.full(X.shape, np.nan)
    name = scene_name(game, set_name)
    if not name or not X.size: return val
    key = (id(game), name)
    if key not in _HEIGHT_CACHE: _HEIGHT_CACHE[key] = (scene(game, name), {})
    (hs, _, tl), maps = _HEIGHT_CACHE[key]
    best = np.full(X.shape, np.inf)
    hole = np.zeros(X.shape, bool)
    for tn, x0, z0, size in tl:
        m = (x0 <= X) & (X < x0 + size) & (z0 <= Z) & (Z < z0 + size) & (size < best)
        if not m.any(): continue
        if tn not in maps: maps[tn] = _tile_maps(game, name, tn, hs)
        r = np.round((Z[m] - z0) / size * 256).astype(np.int64)
        c = np.round((X[m] - x0) / size * 256).astype(np.int64)
        v = maps[tn][0][r, c].astype(np.float64)
        ok = v > 0
        idx = np.nonzero(m)[0][ok]
        best[idx], val[idx] = size, v[ok]
        hole[idx] = (maps[tn][1][r[ok], c[ok], 0] & HOLE) != 0
    val[hole] = np.nan
    return val


def tiles(game, name):
    """the scene for the viewer, full resolution: (header, blobs). header: {"materials": [{layer, scale, rgb}],
    "tiles": [{name, x0, z0, size, h, m}]}, h and m being indices into blobs (heights f32 257x257 in metres;
    materials u8 257x257x8). The viewer draws each tile only where no finer tile has data, and where height > 0."""
    hscale, mats, tl = scene(game, name)
    head = {"scene": name, "materials": [{"layer": l, "rgb": list(rgb), "scale": list(sc)} for l, rgb, sc in mats], "tiles": []}      # (scene: what the level's `ground` is keyed by, oot/ground.py)
    blobs = []
    for tname, x0, z0, size in tl:
        H, M = _tile_maps(game, name, tname, hscale)
        if not (H > 0).any(): continue
        head["tiles"].append({"name": tname, "x0": x0, "z0": z0, "size": size, "h": len(blobs), "m": len(blobs) + 1})
        blobs += [H.tobytes(), M.tobytes()]
    return head, blobs

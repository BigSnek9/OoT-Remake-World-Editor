"""The game's baked lighting for a set (Bake/), as found in its files (2026-11-11).

Bake/Scene/<set>_G_<x>_<y>.bkres.zs (level of detail 0) and <set>_G1_<x>_<y>.bkres.zs (level 1): SARC holding
bkdat.byaml (BYML v7): {Version 10, LevelOfDetail, ExternalTexture, DataElements: [...]}, two data elements:
  DataType 3: one texture "RBake_Scene_<cell>_d0_t0" (BC5: R ambient occlusion, G a mask filled only outdoors,
              meaning not known);
  DataType 5 (MonoSH, SkyVisibility, BouncedSkyLight true): "…_d1_shgi0_uf3" (BC6H unsigned, 3 layers: RGB HDR, the
              L0 term of three light components) and "…_d1_shgi0_un3" (BC7, 3 layers: RGB = each component's L1
              direction, stored as 0.5 + 0.5·d).
  Both list the same ModelElements: {Guid "<actor hash>_<n>", ModelName, OriginalMaterialCount, MaterialElements:
  [{MaterialName, OriginalMaterialIndex, TexcoordOffset {X,Y}, TexcoordScale {X,Y}, TextureIndex, TextureIndex1}]}.
  A model's lightmap coordinates are its vertex attribute "bake" (unorm16 x2) · TexcoordScale + TexcoordOffset; its
  materials sample the textures through the samplers bake0 (d0) and bake1 (shgi), which name placeholder textures
  (CmnTex_BakeDefault, CmnTex_BakeLightDefault) in the model file.
Some cells' textures are not in the game at all (absent from Tex/ and from the resource size table): those cells
have no lightmap. An instance is in one cell per level of detail.
Not decoded: Bake/Light/<set>.bklight (BKLT v1: the baked lights) and Bake/Probe/Scene/<set>/X_Y_Z_<lod>.bkprb (light
probes for moving things).
"""
import os
import re
import struct

import numpy as np

from . import bntx, byml
from .files import sarc_read

CELL = re.compile(r"^(.*)_G(1?)_(\d+)_(\d+)\.bkres\.zs$")


def cells(game, set_name):
    """[{name, lod, x, y, textures: {d0, uf, un} (only those in the game), models: [(hash, [(material index,
    ox, oy, sx, sy)])]}] of the set's bake cells"""
    folder = game.path("Bake/Scene")
    out = []
    for f in sorted(os.listdir(folder)):
        m = CELL.match(f)
        if not m or m.group(1) != set_name: continue
        d = byml.read(sarc_read(game.read("Bake/Scene/" + f)[0])["bkdat.byaml"])[1]
        cell = {"name": f[:-9], "lod": d.get("LevelOfDetail", 0), "x": int(m.group(3)), "y": int(m.group(4)),
                "textures": {}, "models": []}
        for de in d["DataElements"]:
            names = de.get("TextureNames", [])
            have = [n for n in names if os.path.exists(game.path(f"Tex/{n}.bntx.zs"))]
            if de.get("DataType") == 3:
                if have: cell["textures"]["d0"] = have[0]
                for me in de["ModelElements"]:
                    mats = [(e["OriginalMaterialIndex"], e["TexcoordOffset"]["X"], e["TexcoordOffset"]["Y"],
                             e["TexcoordScale"]["X"], e["TexcoordScale"]["Y"]) for e in me["MaterialElements"]]
                    cell["models"].append((me["Guid"].split("_")[0], mats))
            elif de.get("DataType") == 5:
                for n in have:
                    if n.endswith("_uf3"): cell["textures"]["uf"] = n
                    elif n.endswith("_un3"): cell["textures"]["un"] = n
        out.append(cell)
    return out


def summary(game, set_name):
    """For the viewer: {cells: [{name, lod, tex: {d0, uf, un}}], inst: {hash: [cell index, [[mat, ox, oy, sx, sy]]]},
    gpuBytes: the GPU memory of all those cells' light textures}.
    Each instance uses its level-0 cell when that cell's light textures are in the game, else its level-1 cell."""
    cs = cells(game, set_name)
    inst = {}
    for lod in (1, 0):   # (level 0 last: it wins where it has its textures)
        for ci, c in enumerate(cs):
            if c["lod"] != lod or not ("uf" in c["textures"] and "un" in c["textures"]): continue
            for h, mats in c["models"]:
                inst[h] = [ci, [list(m) for m in mats]]
    used = sorted({v[0] for v in inst.values()})
    remap = {ci: k for k, ci in enumerate(used)}
    # (GPU memory the used cells' light textures take: their top mips, as uploaded; for the Quality switch)
    gpu = 0
    for ci in used:
        for n in cs[ci]["textures"].values():
            t = bntx.info(game.read(f"Tex/{n}.bntx.zs")[0])
            bpp = KINDS.get(t["format"] >> 8, ("", 16))[1]
            gpu += -(-t["width"] // 4) * -(-t["height"] // 4) * bpp * t["layers"]
    return {"cells": [{"name": cs[ci]["name"], "lod": cs[ci]["lod"], "tex": cs[ci]["textures"]} for ci in used],
            "inst": {h: [remap[v[0]], v[1]] for h, v in inst.items()}, "gpuBytes": gpu}


# GPU formats, as the viewer names them: BC5 unorm, BC6H unsigned float, BC7 unorm
KINDS = {0x1E: ("bc5", 16), 0x1F: ("bc6h", 16), 0x20: ("bc7", 16)}


def texture_blocks(game, name):
    """A light texture as the GPU takes it: u32 length of a JSON header {format, width, height, layers, layerBytes},
    the header, then each layer's top mip as rows of 4x4 blocks (block-linear undone)."""
    d = game.read(f"Tex/{name}.bntx.zs")[0]
    t = bntx.info(d)
    kind = t["format"] >> 8
    if kind not in KINDS: raise ValueError(f"format 0x{t['format']:04x}")
    fmt, bpp = KINDS[kind]
    w, h = t["width"], t["height"]
    cols, rows = -(-w // 4), -(-h // 4)
    stride = (t["image_size"] // t["layers"]) & ~0x1FF
    bh = bntx._mip_block_height(rows, 1 << t["block_height_log2"])
    layers = []
    for L in range(t["layers"]):
        start = t["mips"][0] + L * stride
        layers.append(bntx._deswizzle(d[start:start + stride], cols, rows, bpp, bh))
    import json
    head = json.dumps({"format": fmt, "width": w, "height": h, "layers": t["layers"], "layerBytes": len(layers[0])}).encode()
    head += b" " * (-len(head) % 4)
    return struct.pack("<I", len(head)) + head + b"".join(layers)


# ---------- light probes (Bake/Probe/Scene/<set>/), for things with no lightmap ----------
# meta.bkprmb: u32 version 2, ..., +0x10 f32 origin xyz, f32 brick size (64 m), +0x20 u32 bricks x y z, u32 cells per
#   brick side at level 0 (32; level n: 32 >> n), ... Bricks are X<i>_Y<j>_Z<k>_<level>.bkprb (levels 0-2: 2, 4, 8 m
#   cells); resident.bkprcb holds every brick at level 3 (16 m).
# A brick: u32 version 2, 3 x u32 0, u32 cells per side n; n^3 cells (x fastest, then y, then z), 48 bytes each:
#   8 x u32 corner probe indices (corner bit 0 = +x, bit 1 = +y, bit 2 = +z), then f32 x y z and f32 size: the box
#   inside the cell the corners stand at (in cells; mostly 0,0,0,1; smaller where the cell was cut by geometry);
#   then u32 4, u32 probe count, 6 x u32 0; probes, 72 bytes: f32 x y z, u32 flags, 28 x f16:
#   [A0 rgb, B0, A1y rgb, B1, A1z rgb, B1z, A1x rgb, B1x] and [C0 rgb, C1y rgb, C1z rgb, C1x rgb]: SH order 1
#   (projections, unnormalised: L0 = integral of f*Y00), A the area's own lights (RGB), B the sky's visibility
#   (one channel: ~1.6 under open sky), C the sun's bounce per unit of sun (RGB). Flags: bit 1 set on probes inside
#   geometry or lights (huge A, no B): skipped here. Meanings read from the values, not the game's shader.
PROBE_LEVEL = 1


def _probe_meta(game, set_name):
    rel = f"Bake/Probe/Scene/{set_name}/meta.bkprmb.zs"
    if not os.path.exists(game.path(rel)): return None
    m = game.read(rel)[0]
    ox, oy, oz, size = struct.unpack_from("<4f", m, 0x10)
    bx, by, bz, res0 = struct.unpack_from("<4I", m, 0x20)
    return {"origin": np.array([ox, oy, oz]), "size": size, "bricks": (bx, by, bz), "res0": res0}


def _brick(game, set_name, i, j, k, level):
    rel = f"Bake/Probe/Scene/{set_name}/X{i}_Y{j}_Z{k}_{level}.bkprb.zs"
    if not os.path.exists(game.path(rel)): return None
    d = game.read(rel)[0]
    n = struct.unpack_from("<I", d, 0x10)[0]
    raw = np.frombuffer(d, np.uint32, n ** 3 * 12, 0x14).reshape(n ** 3, 12)
    corners = raw[:, :8]
    box = raw[:, 8:12].copy().view(np.float32)
    o = 0x14 + n ** 3 * 48
    count = struct.unpack_from("<I", d, o + 4)[0]
    p = np.frombuffer(d[o + 0x20: o + 0x20 + count * 72], np.uint8).reshape(count, 72)
    flags = p[:, 12:16].copy().view(np.uint32)[:, 0]
    sh = p[:, 16:].copy().view(np.float16).astype(np.float32)
    return {"n": n, "corners": corners, "box": box, "flags": flags, "sh": sh}


# LEAVES (files, 2026-11-24): a brick's n^3 cells are grouped into cubic leaves of 1, 2, 4 or 8 cells; each cell names its leaf's 8 corner
# probes (bit 0 x, bit 1 y, bit 2 z) and its place in the leaf as (x, y, z, size) in leaf units: offsets k * size, size = 1 / cells a side. So a
# point at t (cell units) in cell c reads the leaf at f = offset + (t - c) * size. Proven by the probes' stored positions: 97 to 100% of every
# cell's corners lie exactly on its leaf's corners (the rest nudged under 0.5 m), against a median miss of 3 to 16 m read the other way round
# ((t - c - offset) / size, which this read before).
def probes_at(game, set_name, points, level=PROBE_LEVEL):
    """the 28 probe values (see above) at each point (metres), interpolated from the cell's eight corners; None
    outside the probe bricks or where all corners are skipped"""
    meta = _probe_meta(game, set_name)
    out = [None] * len(points)
    if meta is None: return out
    bricks = {}
    size, cell = meta["size"], meta["size"] / (meta["res0"] >> level)
    for idx, pt in enumerate(points):
        rel = (np.asarray(pt, dtype=np.float64) - meta["origin"]) / size
        b = np.floor(rel).astype(int)
        if (b < 0).any() or (b >= meta["bricks"]).any(): continue
        key = tuple(b)
        if key not in bricks: bricks[key] = _brick(game, set_name, *key, level)
        br = bricks[key]
        if br is None: continue
        n = br["n"]
        t = (rel - b) * n
        c = np.minimum(np.floor(t).astype(int), n - 1)
        ci = c[0] + c[1] * n + c[2] * n * n
        bx, by, bz, bs = br["box"][ci]
        f = np.clip(np.array([bx, by, bz]) + (t - c) * bs, 0, 1)      # (the cell's place in its leaf: LEAVES above)
        acc, wsum = np.zeros(28), 0.0
        for k in range(8):
            w = (f[0] if k & 1 else 1 - f[0]) * (f[1] if k & 2 else 1 - f[1]) * (f[2] if k & 4 else 1 - f[2])
            pi = br["corners"][ci][k]
            if w <= 0 or pi >= len(br["sh"]) or br["flags"][pi] & 2: continue
            acc += w * br["sh"][pi]
            wsum += w
        if wsum > 1e-4: out[idx] = acc / wsum
    return out

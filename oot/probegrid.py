r"""THE LIGHT PROBE GRID MADE LARGER for placed rooms that stand outside it (a reported bug, 2026-11-24: in a Gerudo Training Ground room set down
in Kakariko, Link was not lit by the baked light and stayed shadowy). Link, enemies, pots and every probe-lit piece take their
light from the set's light probes; Kakariko child's cover x -130 to 62 m only, so a room further out had none at all. Off with
ZMAKER_ROOMPROBES_GROW=0 (the probes as before: rooms outside the grid unlit by probes).

THE FILES (files, 2026-11-24, all 80 sets; oot/bake.py reads them):
  Bake/Probe/Scene/<set>/meta.bkprmb: u32 2 and 12 zero bytes; +0x10 origin x, y, z and brick size (64 m) as f32; +0x20 bricks x, y, z and
    res0 (32) as u32; +0x30 u32 4, 4, 1, 0; +0x40 per level 0..3 {u32 the most probes any brick of that level holds, 3 x u32 0} (79 of 80: the
    80th, a cutscene set with no bricks, holds 8); +0x80 per grid place (x fastest, then y, then z) {u32 code, 3 x u32 0}. Size 0x80 + 16 a place.
  The code is the finest level the place has: 0, 1, 2: brick files X<i>_Y<j>_Z<k>_<level>.bkprb from that level to 2 (0: 3,055 places, 1: 148,
    2: 213); 3, 4, 5: none, only its block in resident.bkprcb, of 4, 2 or 1 cells a side (386, 581, 656 places).
  resident.bkprcb: u32 2 and 12 zero bytes; +0x10 u32 the place count (= the grid's, 80 of 80), 3 x u32 0; then a block per place in grid order.
  A block (in a brick file from +0x10, in resident.bkprcb as it is): u32 n, n^3 cells of {8 x u32 corner probes (bit 0 x, 1 y, 2 z), f32 x, y, z,
    size: the cell's place in its leaf (oot/bake.py LEAVES)}, u32 4, u32 probe count, 6 x u32 0, then 72 bytes a probe: f32 x, y, z (its place
    in the world, a leaf's corner), u32 flags (2: not used), 28 f16 (oot/bake.py). A brick file is u32 2, 12 zero bytes and one block (all
    parse to their size: files). n = res0 >> level (32, 16, 8; 4 in resident.bkprcb at code 3).
  SIZE TABLE (files: rows against the game's own): a brick's row is 2 x its bytes + 56 a probe (1,076 bricks, within 14 bytes);
    resident.bkprcb's 315 + 2 x bytes + 56 a probe + 36 a place (80 of 80, within 17); meta.bkprmb's its bytes + 266 (within 15). The size
    table script gives a new file the row of the file it is like plus what it grew, so the rest goes in size_extra.json (memory()).
  STREAMING (program 0x6f0d90): the bricks round the player are loaded into slots from a free list of the probe manager's own, so a larger grid
    does not load more at once; a slot holds a brick of its level up to the header's count, so the bricks made here hold no more probes than the
    set's own largest (LEAVES below), and the header stays as it was.

WHAT THE BUILD DOES, per set with a placed room (oot/roomlight.py room_places) reaching outside the grid:
  1. The grid grows by whole bricks to take in every room's box; the origin moves by whole bricks, the game's bricks keep their light and are
     written again under their new numbers (and every brick this build already changed: oot/probes.py, the rooms' probes inside the grid).
  2. Each new place a room's box reaches gets bricks at levels 0-2 and a level-3 block: leaves of one cell over the room's box (one more cell
     round it), the largest leaves the game uses elsewhere (8, 4, 2 cells at levels 0, 1, 2), larger leaves inside the room where a brick would
     hold more probes than the set's own largest. Each probe holds the room's home light at that place in the room's own frame (oot/roomlight.py
     _home_probe: its home set's probes, interpolated as the game does; the order-1 terms turned with the room), the flags of its home corner.
  3. Every other new place: code 5, a one-cell block whose 8 probes hold the set's own level-3 light at the nearest point of the old grid.
  4. meta.bkprmb with the new grid, resident.bkprcb with a block per place; size rows (SIZE TABLE).
NOT KNOWN: whether the program checks the grid against anything else (the set's WorldAabb: a room stands inside it); seen in the game: not yet."""
import math
import os
import re
import struct

import numpy as np

DIR = "Bake/Probe/Scene/{}"
BRICK = re.compile(r"^Bake/Probe/Scene/([^/]+)/X(\d+)_Y(\d+)_Z(\d+)_(\d)\.bkprb\.zs$")
BIG_LEAF = (8, 4, 2, 1)      # cells a side of the largest leaves the game uses at levels 0..3 (files: box sizes 0.125, 0.25, 0.5 the smallest)
ROW_SLACK = 32               # bytes over the rules (SIZE TABLE), which hold within 17


def enabled():
    return os.environ.get("ZMAKER_ROOMPROBES_GROW", "1") != "0"


def parse_block(d, o):
    """the block at o -> {n, corners (n^3 x 8), box (n^3 x 4), pos (m x 3), flags (m), sh (m x 28 f32), end}"""
    n = struct.unpack_from("<I", d, o)[0]
    cells = np.frombuffer(d, np.uint32, n ** 3 * 12, o + 4).reshape(n ** 3, 12)
    q = o + 4 + n ** 3 * 48
    cnt = struct.unpack_from("<I", d, q + 4)[0]
    p = np.frombuffer(d, np.uint8, cnt * 72, q + 0x20).reshape(cnt, 72)
    return {"n": n, "corners": cells[:, :8].copy(), "box": cells[:, 8:].copy().view(np.float32), "pos": p[:, :12].copy().view(np.float32),
            "flags": p[:, 12:16].copy().view(np.uint32)[:, 0], "sh": p[:, 16:].copy().view(np.float16).astype(np.float32),
            "raw": bytes(d[o:q + 0x20 + cnt * 72]), "end": q + 0x20 + cnt * 72}


def write_block(n, corners, box, pos, flags, sh):
    cells = np.zeros((n ** 3, 12), np.uint32)
    cells[:, :8] = corners
    cells[:, 8:] = np.asarray(box, np.float32).view(np.uint32)
    p = np.zeros((len(pos), 72), np.uint8)
    p[:, :12] = np.asarray(pos, np.float32).view(np.uint8).reshape(-1, 12)
    p[:, 12:16] = np.asarray(flags, np.uint32).view(np.uint8).reshape(-1, 4)
    p[:, 16:] = np.asarray(sh, np.float16).view(np.uint8).reshape(-1, 56)
    return struct.pack("<I", n) + cells.tobytes() + struct.pack("<8I", 4, len(pos), 0, 0, 0, 0, 0, 0) + p.tobytes()


def build_block(n, cell, org, fine, leaf_fine, leaf_far, value):
    """a block of n^3 cells of `cell` m from `org`: leaves of leaf_fine cells where a leaf meets `fine` ((lo, hi) world boxes), else leaf_far;
    value(points m x 3) -> (sh m x 28, flags m). -> (bytes, probe count)"""
    leaf = np.zeros((n, n, n), np.int32)      # (each cell's leaf size, indexed x, y, z)
    for X in range(0, n, leaf_far):
        for Y in range(0, n, leaf_far):
            for Z in range(0, n, leaf_far):
                lo = org + np.array([X, Y, Z]) * cell
                hi = lo + leaf_far * cell
                hit = any((lo < fh).all() and (fl < hi).all() for fl, fh in fine)
                leaf[X:X + leaf_far, Y:Y + leaf_far, Z:Z + leaf_far] = leaf_fine if hit else leaf_far
    lattice, corners, box = {}, np.zeros((n ** 3, 8), np.uint32), np.zeros((n ** 3, 4), np.float32)
    for ci in range(n ** 3):
        x, y, z = ci % n, (ci // n) % n, ci // (n * n)
        s = int(leaf[x, y, z])
        lx, ly, lz = x - x % s, y - y % s, z - z % s
        for bit in range(8):
            key = (lx + (bit & 1) * s, ly + ((bit >> 1) & 1) * s, lz + ((bit >> 2) & 1) * s)
            if key not in lattice: lattice[key] = len(lattice)
            corners[ci, bit] = lattice[key]
        box[ci] = ((x - lx) / s, (y - ly) / s, (z - lz) / s, 1.0 / s)
    if value is None: return None, len(lattice)      # (the count only)
    keys = np.array(sorted(lattice, key=lattice.get), np.float64)
    pos = org + keys * cell
    sh, flags = value(pos)
    return write_block(n, corners, box, pos, flags, sh), len(keys)


def _meta(d):
    bx, by, bz, res0 = struct.unpack_from("<4I", d, 0x20)
    return {"origin": np.array(struct.unpack_from("<3f", d, 0x10), np.float64), "size": struct.unpack_from("<f", d, 0x1c)[0],
            "bricks": (bx, by, bz), "res0": res0, "levels": [struct.unpack_from("<I", d, 0x40 + 16 * k)[0] for k in range(4)],
            "codes": [struct.unpack_from("<I", d, 0x80 + 16 * i)[0] for i in range(bx * by * bz)]}


def _blocks(d):
    """the resident.bkprcb's blocks' raw bytes, in grid order"""
    n = struct.unpack_from("<I", d, 0x10)[0]
    o, out = 0x20, []
    for _ in range(n):
        b = parse_block(d, o)
        out.append(b)
        o = b["end"]
    return out


def brick_row(data):
    n = struct.unpack_from("<I", data, 0x10)[0]
    cnt = struct.unpack_from("<I", data, 0x14 + n ** 3 * 48 + 4)[0]
    return 2 * len(data) + 56 * cnt


def resident_row(data):
    return 315 + 2 * len(data) + 56 * sum(len(b["pos"]) for b in _blocks(data)) + 36 * struct.unpack_from("<I", data, 0x10)[0]


def _grow_by(row_want, like_row, size, like_size):
    """size_extra bytes so the size table script's row (like's row + what it grew, in 32s) reaches row_want"""
    r32 = lambda v: (v + 31) & ~31
    return max(0, row_want + ROW_SLACK - like_row - max(0, r32(size) - r32(like_size)))


def grow(game, set_name, places, wanted, home_value, home_meta):
    """the set's probe files with the grid grown over the rooms in `places` that reach outside it -> ([{path, data, dict_id, original_size,
    like?, extra?}], report) or ([], None) when every room is inside. home_value(place, points, level) -> (sh, flags) of the room's home light
    at those world points; home_meta: unused (kept for the caller's report)."""
    rel_meta = DIR.format(set_name) + "/meta.bkprmb.zs"
    rel_res = DIR.format(set_name) + "/resident.bkprcb.zs"
    if not os.path.exists(game.path(rel_meta)) or not os.path.exists(game.path(rel_res)): return [], None
    mraw, mdid = game.read(rel_meta)
    rraw, rdid = wanted[rel_res][:2] if rel_res in wanted else game.read(rel_res)
    m = _meta(mraw)
    B, size, org = np.array(m["bricks"]), m["size"], m["origin"]
    boxes = []      # (place, world lo, world hi)
    for pl in places:
        lo, hi = pl["box"]
        c = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        W = pl["T"] + c @ pl["M"].T
        boxes.append((pl, W.min(0), W.max(0)))
    need_lo = np.minimum.reduce([np.floor((w0 - org) / size).astype(int) for _, w0, _ in boxes] + [np.zeros(3, int)])
    need_hi = np.maximum.reduce([np.floor((w1 - org) / size).astype(int) for _, _, w1 in boxes] + [B - 1])
    if (need_lo >= 0).all() and (need_hi < B).all(): return [], None
    shift = -need_lo
    NB = need_hi - need_lo + 1
    norg = org - shift * size
    old_blocks = _blocks(rraw)
    nx, ny, nz = (int(v) for v in NB)
    out, codes, blocks, maxes = [], [], [], list(m["levels"])
    report = {"set": set_name, "grid": [int(v) for v in B], "now": [nx, ny, nz], "shift": [int(v) for v in shift], "bricks": 0, "probes": 0}
    # the game's bricks, and those this build changed, under their new numbers
    moved = {}
    for i in range(B[0]):
        for j in range(B[1]):
            for k in range(B[2]):
                for lev in range(3):
                    rel = f"{DIR.format(set_name)}/X{i}_Y{j}_Z{k}_{lev}.bkprb.zs"
                    if rel in wanted: data, did = wanted[rel][0], wanted[rel][1]
                    elif os.path.exists(game.path(rel)): data, did = game.read(rel)
                    else: continue
                    to = f"{DIR.format(set_name)}/X{i + shift[0]}_Y{j + shift[1]}_Z{k + shift[2]}_{lev}.bkprb.zs"
                    moved[rel] = to
                    if to != rel:      # (the table's row is the game's file at `to` when there is one, else the file it is like)
                        base = game.read(to)[0] if os.path.exists(game.path(to)) else game.read(rel)[0]
                        f = {"path": to, "data": data, "dict_id": did, "original_size": len(base) if os.path.exists(game.path(to)) else None,
                             "extra": _grow_by(brick_row(data), brick_row(base), len(data), len(base))}
                        if f["original_size"] is None: f["like"] = rel[:-3]
                        out.append(f)
                    elif rel in wanted:
                        out.append({"path": rel, "data": data, "dict_id": did, "original_size": len(game.read(rel)[0])})
    # every place of the new grid
    like_brick = [None, None, None]
    for lev in range(3):
        for i in range(B[0]):
            for j in range(B[1]):
                for k in range(B[2]):
                    rel = f"{DIR.format(set_name)}/X{i}_Y{j}_Z{k}_{lev}.bkprb.zs"
                    if like_brick[lev] is None and os.path.exists(game.path(rel)): like_brick[lev] = rel
    for z in range(nz):
        for y in range(ny):
            for x in range(nx):
                oi, oj, ok = x - shift[0], y - shift[1], z - shift[2]
                if 0 <= oi < B[0] and 0 <= oj < B[1] and 0 <= ok < B[2]:
                    at = oi + oj * B[0] + ok * B[0] * B[1]
                    codes.append(m["codes"][at])
                    blocks.append(old_blocks[at]["raw"])
                    continue
                bo = norg + np.array([x, y, z]) * size
                bh = bo + size
                reach = [(pl, w0, w1) for pl, w0, w1 in boxes if (w0 < bh).all() and (bo < w1).all()]
                if not reach:      # (3: one cell, the set's own far light at the nearest point of the old grid)
                    corner = np.array([[bo[0] + (b & 1) * size, bo[1] + ((b >> 1) & 1) * size, bo[2] + ((b >> 2) & 1) * size] for b in range(8)])
                    near = np.clip(corner, org, org + B * size - 1e-3)
                    sh, fl = _own(old_blocks, m, near)
                    codes.append(5)
                    blocks.append(write_block(1, np.arange(8, dtype=np.uint32)[None, :], np.array([[0, 0, 0, 1]], np.float32), corner, fl, sh))
                    continue
                codes.append(0)
                for lev in range(4):
                    n = m["res0"] >> lev
                    cell = size / n
                    fine = [(w0 - cell, w1 + cell) for _, w0, w1 in reach]
                    def value(P, lev=lev, reach=reach):
                        best = np.array([min(range(len(reach)), key=lambda r: _dist(p, reach[r][1], reach[r][2])) for p in P])
                        sh = np.zeros((len(P), 28), np.float32)
                        fl = np.zeros(len(P), np.uint32)
                        for r in set(best.tolist()):
                            sel = best == r
                            sh[sel], fl[sel] = home_value(reach[r][0], P[sel], lev)
                        return sh, fl
                    leaf = 1      # (no more probes than the set's own largest brick of the level holds: STREAMING)
                    while leaf < n and build_block(n, cell, bo, fine, leaf, max(BIG_LEAF[lev], leaf), None)[1] > maxes[lev]: leaf *= 2
                    data, cnt = build_block(n, cell, bo, fine, leaf, max(BIG_LEAF[lev], leaf), value)
                    report["probes"] += cnt
                    if lev == 3:
                        blocks.append(data)
                        continue
                    rel = f"{DIR.format(set_name)}/X{x}_Y{y}_Z{z}_{lev}.bkprb.zs"
                    fdata = struct.pack("<4I", 2, 0, 0, 0) + data
                    here = os.path.exists(game.path(rel))
                    lb = rel if here else like_brick[lev]
                    lraw, ldid = game.read(lb) if lb else (None, 0)
                    f = {"path": rel, "data": fdata, "dict_id": ldid, "original_size": len(lraw) if here else None,
                         "extra": _grow_by(brick_row(fdata), brick_row(lraw), len(fdata), len(lraw)) if lb else brick_row(fdata) + ROW_SLACK - len(fdata)}
                    if not here and lb: f["like"] = lb[:-3]
                    out.append(f)
                    report["bricks"] += 1
    head = bytearray(mraw[:0x80])
    struct.pack_into("<3f", head, 0x10, *norg)
    struct.pack_into("<3I", head, 0x20, nx, ny, nz)
    meta = bytes(head) + b"".join(struct.pack("<4I", c, 0, 0, 0) for c in codes)
    out.append({"path": rel_meta, "data": meta, "dict_id": mdid, "original_size": len(mraw)})
    res = struct.pack("<4I", 2, 0, 0, 0) + struct.pack("<4I", len(codes), 0, 0, 0) + b"".join(blocks)
    out.append({"path": rel_res, "data": res, "dict_id": rdid, "original_size": len(game.read(rel_res)[0]),
                "extra": _grow_by(resident_row(res), resident_row(game.read(rel_res)[0]), len(res), len(game.read(rel_res)[0]))})
    report["moved"] = sum(1 for a, b in moved.items() if a != b)
    report["drop"] = [a for a, b in moved.items() if a != b and a in wanted and a not in {f["path"] for f in out}]      # (a changed brick whose place moved: the game's own file there)
    return out, report


def _dist(p, lo, hi):
    return float(np.linalg.norm(np.maximum(0, np.maximum(lo - p, p - hi))))


def _own(blocks, m, P):
    """(sh, flags) of the set's own level-3 light (resident.bkprcb) at points inside its old grid"""
    size, org, B = m["size"], m["origin"], m["bricks"]
    sh, fl = np.zeros((len(P), 28), np.float32), np.zeros(len(P), np.uint32)
    for idx, pt in enumerate(P):
        rel = (pt - org) / size
        b = np.minimum(np.floor(rel).astype(int), np.array(B) - 1)
        blk = blocks[b[0] + b[1] * B[0] + b[2] * B[0] * B[1]]
        v = sample(blk, rel - b)
        if v is not None: sh[idx], fl[idx] = v
    return sh, fl


def sample(blk, u):
    """(28 values, flags of the corner with the most weight) of a block at u (0..1 across it, each axis), as the game reads it (LEAVES)"""
    n = blk["n"]
    t = np.asarray(u, np.float64) * n
    c = np.minimum(np.maximum(np.floor(t).astype(int), 0), n - 1)
    ci = c[0] + c[1] * n + c[2] * n * n
    bx, by, bz, bs = blk["box"][ci]
    f = np.clip(np.array([bx, by, bz]) + (t - c) * bs, 0, 1)
    acc, wsum, top = np.zeros(28), 0.0, (-1.0, 0)
    for k in range(8):
        w = (f[0] if k & 1 else 1 - f[0]) * (f[1] if k & 2 else 1 - f[1]) * (f[2] if k & 4 else 1 - f[2])
        pi = blk["corners"][ci][k]
        if w <= 0 or pi >= len(blk["sh"]) or blk["flags"][pi] & 2: continue
        acc += w * blk["sh"][pi]
        wsum += w
        if w > top[0]: top = (w, int(blk["flags"][pi]))
    return (acc / wsum, top[1]) if wsum > 1e-4 else None

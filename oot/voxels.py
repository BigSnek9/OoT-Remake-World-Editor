"""The game's voxel sheet: `Phive/VolumeStats/<area>/<set>_X<i>_Z<j>.bpvsts.zs` (tasks/RESEARCH.md 20 "THE VOXEL SHEET").

A thin sheet of 1 m cubes lying on the game's ground over the part of an area a player can be in; Link reads it every frame. This module
reads a cell into its cubes and writes a cell from cubes alone. `write(read(d)) == d` for every voxel file of the game (1,065 files;
tests/test_voxels.py keeps a sample). What the bits of a cube's record MEAN is not decoded: records are carried as they are.

The file: header 0x40 bytes ("Phive", i32 x y z of the cell's low corner at 0x14, u32 blocks along x y z at 0x20, and at 0x34 three bytes:
the bits a record takes at tree levels 5, 6, 7), then each block, then "Phive" again. A block is 250 m and holds a tree 8 levels deep (every
node splits 2 x 2 x 2; child number bit 0 = x, bit 1 = up, bit 2 = z): u32 bytes of node tables | per level a u32 count and that many u32
(low byte: which children exist; the rest: the index of its first child in the next level) | per level a u32 byte count and that level's
records (one per child, bit-packed, low bit first). Only levels 5, 6, 7 carry records: one per 4 m, 2 m and 1 m cube.
Block number = z + nz * (y + ny * x).

Where a cube is (found 2026-11-26; before, cubes were taken as 250/256 m from the block's corner, which put them up to 3 m off near a block's
sides and left a 6 m strip without cubes along every 250 m line in the editor's view): a block's tree is 256 cubes of 1 m a side and starts
3 m before its 250 m block on every axis (the header's bytes 0x2c..0x2e, 3 in all 1,065 files). The program walks a block in plain metres
from that corner (0x542828..0x5428dc: the ray's start less the corner, no scale) and only inside the block's own box, the corner + 3 to
+ 253 (0x54264c, 0x542650). So the 3 cubes past each side of a block (MARGIN) are never read: they are the game's tools' copies of the
next block's edge (all 434,061 of them in the game's files are the next block's cube at the same metre). Measured against the game's
ground, the cubes' bottoms lie within 0.5 m of it on 87% of Hyrule Field child's columns (with 250/256 m cubes from the corner: 19 to 70%
of the columns in four areas, depending on height). The build keeps the margins as the game made them and out of every rule (`_core`)."""
import glob
import json
import os
import re
import struct
import threading

import numpy as np

DEPTH = 8
SPAN = 1 << DEPTH                    # (smallest cubes along a block's tree: 256)
BLOCK = 250.0                        # (m: a block's own part, the box the program reads it in)
CUBE = 1.0                           # (m: the smallest cube; the program walks a tree in metres: above)
MARGIN = 3                           # (smallest cubes: a block's tree starts this far before its own part on every axis, and as far past
                                     # it it holds copies of the next block's edge the game never reads: above)
LEVELS = (6, 7, 8)                   # (the cubes that have a record: 4 m, 2 m, 1 m; their records sit in the data of levels 5, 6, 7)
_EMPTY = struct.pack("<I", 4 * DEPTH) + b"\0" * (8 * DEPTH)


class Cell:
    """one voxel file: `origin` (x, y, z of its low corner, metres), `dims` (blocks along x, y, z), `bits` {6: n, 7: n, 8: n} a record,
    `blocks` [None or {6: (coords int32 (n, 3) as x y z in cubes of that level, records uint8 (n, bits))...}] in the file's block order;
    `raw` [None, or a block's bytes kept as they are: one not taken apart (`read`'s box)]; `own` [every block's bytes as read, or None]"""

    def __init__(self, head, blocks, tail, raw=None, own=None):
        self.head, self.blocks, self.tail = head, blocks, tail
        self.raw = raw or [None] * len(blocks)
        self.own = own or [None] * len(blocks)
        self.origin = struct.unpack_from("<3i", head, 0x14)
        self.dims = struct.unpack_from("<3I", head, 0x20)
        self.bits = {6: head[0x34], 7: head[0x35], 8: head[0x36]}

    def block_origin(self, i):
        """the low corner of block i's own part, metres (its tree starts MARGIN m before it: `_w`)"""
        nx, ny, nz = self.dims
        return (self.origin[0] + BLOCK * (i // (ny * nz)), self.origin[1] + BLOCK * (i // nz % ny), self.origin[2] + BLOCK * (i % nz))


def _flat(c):
    """smallest cubes `c` (int, along an axis or (n, 3)), counted in the file's blocks of SPAN from a block's corner, as whole metres from
    that block's own low corner (above: each tree starts MARGIN before its block). A cube's place does not grow by one with its number at a
    block's side: the next block's first cube of its own is 6 numbers on and 1 m on"""
    c = np.asarray(c, np.int64)
    return c + (int(BLOCK) - SPAN) * (c >> DEPTH) - MARGIN


def _w(o, c):
    """metres of the low corner of smallest cubes `c` (as `_flat` counts them) from `o`, the low corner of the block they count from (m)"""
    return np.asarray(o, np.float64) + _flat(c)


def _c(o, p):
    """the smallest cube (as `_flat` counts them from `o`) that holds points `p` (m), in the block whose own part holds it: never a copy"""
    u = np.floor(np.asarray(p, np.float64) - np.asarray(o, np.float64)).astype(np.int64)
    return u + (SPAN - int(BLOCK)) * np.floor_divide(u, int(BLOCK)) + MARGIN


def _core(c):
    """bool per cube (n, 3), as `_flat` counts them: in its block's own part on every axis, not one of the copies past it"""
    r = np.asarray(c, np.int64) & (SPAN - 1)
    return ((r >= MARGIN) & (r < SPAN - MARGIN)).all(-1)


def _own4(o, B):
    """(low, high) metres of the own part of 4 m cubes B (int, as `_flat` counts smallest cubes, in 4s, from the block corner `o`) along an
    axis: a block's first and last 4 m cubes hold one smallest cube of its own each (the rest of them are copies of the next block's), the
    others all four"""
    c = np.asarray(B, np.int64) * STEP
    blk = (c >> DEPTH) << DEPTH
    lo, hi = np.maximum(c, blk + MARGIN), np.minimum(c + STEP, blk + SPAN - MARGIN)
    return _w(o, lo), _w(o, lo) + (hi - lo) * CUBE


def _mid4(o, B):
    """metres of the middle of 4 m cubes B along an axis (`_own4`: of their own part)"""
    a, b = _own4(o, B)
    return (a + b) / 2


def _range4(o, a, b):
    """the 4 m cubes along an axis (as `_own4` counts them from `o`) from the one whose own part holds a to the one whose own part holds b
    (m): at a block's side, the last of one block and the first of the next both"""
    return max(int(_c(o, a)) >> 2, 0), int(_c(o, b)) >> 2


def _cols4(B):
    """the smallest columns (int64 (m, 2): whole metres from the block corner they count from, `_flat`) of the own parts of 4 m columns B
    (int (n, 2), x and z as `_own4` counts them)"""
    B = np.asarray(B, np.int64).reshape(-1, 2)
    q = np.arange(STEP)
    X = (B[:, 0, None, None] * STEP + q[None, :, None]).repeat(STEP, 2).reshape(-1)
    Z = (B[:, 1, None, None] * STEP + q[None, None, :]).repeat(STEP, 1).reshape(-1)
    rx, rz = X & (SPAN - 1), Z & (SPAN - 1)
    ok = (rx >= MARGIN) & (rx < SPAN - MARGIN) & (rz >= MARGIN) & (rz < SPAN - MARGIN)
    return np.stack([_flat(X[ok]), _flat(Z[ok])], 1)


def _land(origin, L, idx, c, shift):
    """where moved smallest cubes land: (c with each moved one's height made by its metres; bool: in its block's own part). `L[idx]`: where
    each was; `c`: where `_expand` puts it (as `_flat` counts); `shift` int (n, 3): the whole 4 m cubes it moved by. One moved up or down
    past its block's own part goes into the next block by its metres (the two blocks' 4 m cubes are 2 m apart there, so no 4 m cube can be
    set down whole: its own cubes and 2 m cubes go, each where it lands, `settle_cells`); one laid across onto a copy past a block's side
    (x, z) is left out: that metre is the next block's own, laid by that block's column"""
    c = np.array(c, np.int64)
    m = np.asarray(shift).any(1)
    if m.any(): c[m, 1] = _c(origin[1], _w(origin[1], L[idx[m], 1]) + shift[m, 1] * (STEP * CUBE) + 0.5 * CUBE)
    return c, _core(c)


def _order(c, depth):
    """the file's order of the cubes of one level: by the child numbers on the way down from the root"""
    k = np.zeros(len(c), np.int64)
    for b in range(depth - 1, -1, -1):
        k = (k << 3) | (((c[:, 2] >> b) & 1) << 2) | (((c[:, 1] >> b) & 1) << 1) | ((c[:, 0] >> b) & 1)
    return k


def read(d, box=None):
    """a voxel file taken apart (`Cell`). `box` (lo_x, hi_x, lo_z, hi_z), metres: only the blocks of the 250 m columns it meets are taken
    apart, the others kept as their bytes (a ground edit reaches one or two of a cell's columns, and a cube moves only up or down its own)"""
    d = bytes(d)
    if d[:5] != b"Phive": raise ValueError("not a voxel file")
    head = d[:0x40]
    x0, _, z0 = struct.unpack_from("<3i", d, 0x14)
    nx, ny, nz = struct.unpack_from("<3I", d, 0x20)
    per = {5: d[0x34], 6: d[0x35], 7: d[0x36]}
    o, blocks, raw, own = 0x40, [], [], []
    for i in range(nx * ny * nz):
        end = o + 4 + struct.unpack_from("<I", d, o)[0]
        if box is not None:
            bx, bz = i // (ny * nz), i % nz
            if not (x0 + BLOCK * bx <= box[1] and x0 + BLOCK * (bx + 1) >= box[0] and z0 + BLOCK * bz <= box[3] and z0 + BLOCK * (bz + 1) >= box[2]):
                start, o = o, end
                for _ in range(DEPTH): o += 4 + struct.unpack_from("<I", d, o)[0]
                blocks.append(None); raw.append(d[start:o]); own.append(raw[-1])
                continue
        raw.append(None)
        start = o
        o += 4
        tables = []
        while o < end:
            n = struct.unpack_from("<I", d, o)[0]
            tables.append(np.frombuffer(d, "<u4", n, o + 4)); o += 4 + 4 * n
        if o != end or len(tables) != DEPTH: raise ValueError("a block's node tables do not add up")
        parts, coords = {}, np.zeros((1, 3), np.int32)
        for lv, t in enumerate(tables):
            node, child = np.nonzero((((t & 0xff)[:, None] >> np.arange(8)) & 1).astype(bool))
            coords = coords[node] * 2
            coords[:, 0] += child & 1; coords[:, 1] += (child >> 1) & 1; coords[:, 2] += (child >> 2) & 1
            n = struct.unpack_from("<I", d, o)[0]; o += 4
            if lv in per:
                b = np.unpackbits(np.frombuffer(d, np.uint8, n, o), bitorder="little")
                if len(b) < per[lv] * len(coords): raise ValueError("a level's records are short")
                parts[lv + 1] = (coords, b[: per[lv] * len(coords)].reshape(len(coords), per[lv]))
            elif n: raise ValueError("records where none are expected")
            o += n
        blocks.append(parts if len(parts[DEPTH][0]) else None)
        own.append(d[start:o])
    return Cell(head, blocks, d[o:], raw, own)


def _block(parts):
    if not parts or not len(parts[DEPTH][0]): return _EMPTY
    # (all by a cube's place in the file's order, one number: its parent's is that number less its last three bits, which are its child number.
    # Sorting rows of x y z instead took 0.75 s of each second here)
    keys, recs = {}, {}
    for lv in LEVELS:
        c, r = parts[lv]
        k = _order(c, lv)
        o = np.argsort(k, kind="stable"); keys[lv], recs[lv] = k[o], r[o]
    cubes = {DEPTH: keys[DEPTH]}                             # (the tree is made from the smallest cubes alone)
    for lv in range(DEPTH - 1, -1, -1):
        up = cubes[lv + 1] >> 3
        cubes[lv] = up[np.r_[True, up[1:] != up[:-1]]]
    for lv in LEVELS[:-1]:
        if not np.array_equal(cubes[lv], keys[lv]): raise ValueError("the %d-level cubes and their records do not match" % lv)
    if len(cubes[DEPTH]) > 1 and not np.all(cubes[DEPTH][1:] != cubes[DEPTH][:-1]): raise ValueError("two cubes in one place")
    out, data = [], []
    for lv in range(DEPTH):
        kids, me = cubes[lv + 1], cubes[lv]
        par = kids >> 3
        mask = np.zeros(len(me), np.uint32)
        np.bitwise_or.at(mask, np.searchsorted(me, par), (1 << (kids & 7)).astype(np.uint32))
        t = (mask | (np.searchsorted(par, me).astype(np.uint32) << 8)).astype("<u4")
        out.append(struct.pack("<I", len(t)) + t.tobytes())
        blob = np.packbits(recs[lv + 1].reshape(-1), bitorder="little").tobytes() if lv + 1 in recs else b""
        data.append(struct.pack("<I", len(blob)) + blob)
    body = b"".join(out)
    return struct.pack("<I", len(body)) + body + b"".join(data)


def write(cell):
    return cell.head + b"".join(_block(b) if r is None else r for b, r in zip(cell.blocks, cell.raw)) + cell.tail


# ------------------------------------------------------------------------------------------------- the sheet follows shaped ground
# Seen in testing, 2026-11-18: the cubes over lowered ground did not follow it. Link dies about where the ground
# lies six cubes under the sheet (tasks/RESEARCH.md 20). What a cube's record says is not decoded, so nothing is rewritten: a 4 m cube is
# lifted out with all it holds (its record, its 2 m cubes and theirs, its smallest cubes and theirs) and set down a whole number of 4 m
# higher or lower. It lands on the ground or up to one cube over it, never more than GIVE under: the game's own sheet is almost never under
# its ground (more than 2 m under on 0.1% of Hyrule Field's columns), and Link walked under the sheet unharmed until it lay about 6 m over him.
# Going to the nearest whole cube instead left 2.6% of a test level's columns more than 2 m under the ground, the gizmo's among them.
STEP = 4            # (smallest cubes along a side of the cube that is moved whole)
ON = 1.5            # (m: a smallest cube this near the game's ground lies on the ground)
GIVE = 0.5          # (m: how far under the game's place on the ground a moved cube may land, so a 4.0 m drop is one cube and not none)
_BITS = 21


def _key(c):
    c = c.astype(np.int64)
    return (c[:, 0] << (2 * _BITS)) | (c[:, 1] << _BITS) | c[:, 2]


def _rows(a):
    """the rows of int (n, 2 or 3) once each, in order: as np.unique(axis=0), a sixth of the time (a flat key sorted, not rows)"""
    a = np.asarray(a, np.int64)
    if not len(a) or a.min() < 0 or a.max() >= 1 << _BITS: return np.unique(a, axis=0)
    k = _key(a) if a.shape[1] == 3 else (a[:, 0] << _BITS) | a[:, 1]
    return a[np.unique(k, return_index=True)[1]]


def plan(origin, leaves, old, change):
    """which 4 m cubes of a cell follow the ground, and how far.
    `leaves`: integers (n, 3), x y z of smallest cubes of the blocks' own parts, as `_flat` counts them from the block corner `origin` (m). `old(X, Z)`: the game's ground height at
    world points (m; nan where there is none). `change(X, Z)`: what the level adds to it there (m).
    -> (big: the 4 m cubes, int64 (m, 3), in `_key` order; inv: each leaf's cube; k: whole cubes each goes up (+) or down, 0 = it stays)
    A cube follows when one of its smallest cubes lies within ON of the game's ground under it: the sheet on the ground. What lies on rocks,
    bridges and trees stays with them, as they do. It goes by the ground's change at its middle, rounded up (GIVE, above)."""
    keys, inv = np.unique(_key(leaves >> 2), return_inverse=True)
    mask = (1 << _BITS) - 1
    big = np.stack([keys >> (2 * _BITS), (keys >> _BITS) & mask, keys & mask], 1)
    side = STEP * CUBE
    k = np.ceil((np.nan_to_num(change(_mid4(origin[0], big[:, 0]), _mid4(origin[2], big[:, 2]))) - GIVE) / side).astype(np.int64)
    if not k.any(): return big, inv, k
    m = k[inv] != 0                                              # (the smallest cubes of the cubes whose ground moved)
    x, y, z = (_w(origin[i], leaves[m, i]) + 0.5 * CUBE for i in range(3))
    with np.errstate(invalid="ignore"): on = np.abs(y - old(x, z)) <= ON
    follows = np.zeros(len(big), bool)
    follows[inv[m][on]] = True
    k[~follows] = 0
    return big, inv, k


def _first(dkey, rank, mag):
    """bool: of the cubes that end in one place (`dkey`), the one that keeps it: the lowest rank, then the one that moved least (`mag`)"""
    keep = np.zeros(len(dkey), bool)
    if not len(dkey): return keep
    o = np.lexsort((mag, rank, dkey))
    d = dkey[o]
    keep[o[np.r_[True, d[1:] != d[:-1]]]] = True
    return keep


def _lands(big, src, dst):
    """one number per entry of `settle`'s answer (4 m cube `big[src]` set down at `dst`, as `_own4` counts them) for where it lands: its column,
    and the metre its own part's bottom lands at. The same as its new place's own bottom, but for one that went up or down across a block's
    side: the two blocks' 4 m cubes are 2 m apart there, and it lands half in one, half in the next (`_after`)"""
    y = _own4(0.0, big[src, 1])[0] + (dst[:, 1] - big[src, 1]) * (STEP * CUBE)
    return _key(np.stack([dst[:, 0], np.floor(y).astype(np.int64) + 64, dst[:, 2]], 1))


def _moved(big, k, rows, fell=None):
    """(keep: the cubes still there; y: every cube's height after, in 4 m cubes). A cube that would leave the cell (`rows` of them high) is
    dropped. Where cubes end in one place one keeps it: one that followed the ground (the ground came up through the one that stayed there), else
    the one that stayed, else of those that came down with a removed piece (`fell`, `Gone`) the one that came down least."""
    y = big[:, 1] + k
    keep = (y >= 0) & (y < rows)
    go = (k != 0) & keep
    if go.any():
        i = np.nonzero(keep)[0]
        rank = np.where(go[i], 0, 1) if fell is None else np.where(go[i], np.where(fell[i], 3, 0), 1)
        keep[i] = _first(_key(np.stack([big[i, 0], y[i], big[i, 2]], 1)), rank, np.abs(k[i]))
    return keep, y


# ------------------------------------------------------------------------------------------------- the sheet comes down with removed pieces
# Seen in testing, 2026-11-19, on a flattened Desert Colossus (281 cliffs and rocks deleted, the sand flattened where they stood): there Link
# stood a little above the floor with a constant dust effect. The cubes that lay on the cliffs stayed at the cliffs' tops: in the columns
# the level changed, 35% had their lowest cube 2 to 5 m over the new sand and 21% more than 5 m (the game's own sheet: 2 to 5 m over in 3%).
# So a 4 m cube that lay on a removed piece (one of its smallest cubes within ON of the piece's baked surface), on no kept piece and not on
# the game's ground, comes down whole, as a ground cube follows the ground: by the whole cubes from the removed surface at its column's
# middle to what is under it there now (the level's ground, or the top of a kept piece under the removed one), rounded up (GIVE). With
# nothing under it, it goes. Surfaces are the bakes' meshes (oot/baked.py surfaces): a kept piece whose body is a box or a cylinder holds up no
# cube. A moved piece's cubes do not go with it.
# The same day (the cubes had not followed the new flat ground and behaved as if the cliffs were still there): the game's cubes
# wrap every side of a piece, not only its top, and those on a removed cliff's sides and underside stayed in the air, 6 to 18 m over the
# flat sand (the flattened Colossus, child: 944 smallest cubes in 66 columns; 925 of them within 4.1 m of a removed piece's surface, 18 within 2.5 m of
# a kept one). So a 4 m cube that is not on the game's ground, did not follow it and did not come down, with a removed piece's surface
# within SHED smallest cubes of it any way (not only under it) and no kept piece's as near, goes with the piece (`Gone.shed`); the new
# ground under it gets cubes where none lie on it, as where cubes came down. A kept piece whose body is not a mesh keeps the cubes within
# GUARD of its middle.
LOST = -(1 << 24)               # (k of a cube that goes: nothing under it)
SHED = 2                        # (smallest cubes: a removed piece's surface this near a 4 m cube's box takes it with it)
GUARD = 4.0                     # (m: a kept piece's body that is no mesh keeps the cubes this near its middle)
_Q, _YOFF = 1024.0, 8192.0      # (a crossing's height in its key: 1/1024 m steps from 8,192 m down)
_POINTS = 1 << 20               # (column middles tried against triangles at once)
MIDS = 2.0                      # (m: the world's grid whose columns' middles are those of the 4 m cubes: a 4 m cube's corner is a block's corner
                                # less 3 and some 4s, an odd metre, so its middle is one too. A block's first and last 4 m cubes: the 2 m
                                # column that holds the middle of their own metre)


def _col(ix, iz):
    """one number for a column of a grid (column numbers counted from the world's 0, under 32,768 either way)"""
    return ((np.asarray(ix, np.int64) + 32768) << 16) | (np.asarray(iz, np.int64) + 32768)


def _hkey(col, y):
    return (col << 24) | np.clip(np.floor((np.asarray(y, np.float64) + _YOFF) * _Q), 0, (1 << 24) - 1).astype(np.int64)


def _height(h):
    return (h & 0xFFFFFF) / _Q - _YOFF


def crossings(T, step, want=None):
    """where the upright lines through the middles of a grid's columns (`step` m wide, from the world's 0) cross the triangles T (n, 3, 3), as
    sorted keys (`_hkey`: the column, then the height). `want`: sorted column keys (`_col`), the only columns asked about"""
    T = np.asarray(T, np.float64).reshape(-1, 3, 3)
    X, Z = T[:, :, 0] / step - 0.5, T[:, :, 2] / step - 0.5          # (a column's middle falls on a whole number)
    i0, j0 = np.ceil(X.min(1)).astype(np.int64), np.ceil(Z.min(1)).astype(np.int64)
    nx = np.maximum(np.floor(X.max(1)).astype(np.int64) - i0 + 1, 0)
    nz = np.maximum(np.floor(Z.max(1)).astype(np.int64) - j0 + 1, 0)
    cnt = nx * nz
    ends, out, a = np.cumsum(cnt), [], 0
    while a < len(T):
        b = max(int(np.searchsorted(ends, (ends[a - 1] if a else 0) + _POINTS, "right")), a + 1)
        c = cnt[a:b]
        t = np.repeat(np.arange(a, b), c)
        r = np.arange(len(t)) - np.repeat(np.cumsum(c) - c, c)
        ix, iz = i0[t] + r % nx[t], j0[t] + r // nx[t]
        col = _col(ix, iz)
        if want is not None:
            ok = want[np.minimum(np.searchsorted(want, col), len(want) - 1)] == col if len(want) else np.zeros(len(col), bool)
            t, ix, iz, col = t[ok], ix[ok], iz[ok], col[ok]
        px, pz = ix - X[t, 2], iz - Z[t, 2]
        ax, az, bx, bz = X[t, 0] - X[t, 2], Z[t, 0] - Z[t, 2], X[t, 1] - X[t, 2], Z[t, 1] - Z[t, 2]
        d = ax * bz - az * bx
        with np.errstate(divide="ignore", invalid="ignore"):
            u, v = (px * bz - pz * bx) / d, (ax * pz - az * px) / d          # (the weights of corners a and b)
            ok = (np.abs(d) > 1e-12) & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)
        t, u, v = t[ok], u[ok], v[ok]
        y = T[t, 2, 1] + u * (T[t, 0, 1] - T[t, 2, 1]) + v * (T[t, 1, 1] - T[t, 2, 1])
        out.append(_hkey(col[ok], y))
        a = b
    return np.sort(np.concatenate(out)) if out else np.zeros(0, np.int64)


def _wkey(c):
    """one number for a smallest cube of the world's grid (`CUBE` from the world's 0, under 2^20 either way), sortable"""
    c = np.asarray(c, np.int64) + (1 << 20)
    return (c[..., 0] << 42) | (c[..., 1] << 21) | c[..., 2]


def _unwkey(k):
    m = (1 << 21) - 1
    return np.stack([(k >> 42) & m, (k >> 21) & m, k & m], -1) - (1 << 20)


def _cells(T):
    """the smallest cubes of the world's grid that the triangles T (n, 3, 3) pass through, as sorted `_wkey`s: points on each a cube apart at
    most (one a surface crosses between two of them is next to one of theirs: `shed` reaches SHED cubes from them)"""
    T = np.asarray(T, np.float64).reshape(-1, 3, 3)
    if not len(T): return np.zeros(0, np.int64)
    e = np.max(np.linalg.norm(T - np.roll(T, 1, axis=1), axis=2), 1)
    v = np.clip(np.ceil(e / CUBE), 1, 512).astype(np.int64)
    out = []
    for s in np.unique(v).tolist():
        I, J = np.nonzero(np.add.outer(np.arange(s + 1), np.arange(s + 1)) <= s)
        a, b = (I / s)[None, :, None], (J / s)[None, :, None]
        t = T[v == s]
        per = max(1, _POINTS // len(I))
        for i0 in range(0, len(t), per):
            q = t[i0:i0 + per]
            P = q[:, None, 0] + a * (q[:, None, 1] - q[:, None, 0]) + b * (q[:, None, 2] - q[:, None, 0])
            out.append(_wkey(np.floor(P.reshape(-1, 3) / CUBE).astype(np.int64)))
    return np.unique(np.concatenate(out))


def _boxes(cells, origin, lo, hi, reach):
    """the 4 m cubes (`_key`s, sorted, as `_own4` counts them from the block corner `origin`, m) whose boxes lie within `reach` smallest cubes
    of one of `cells` (`_wkey`s), of those from 4 m cube lo to hi"""
    if not len(cells): return np.zeros(0, np.int64)
    c = _c(np.asarray(origin, np.float64), (_unwkey(cells) + 0.5) * CUBE)
    ok = np.all((c >= lo * STEP - reach) & (c < (hi + 1) * STEP + reach), 1)
    c = c[ok]
    if not len(c): return np.zeros(0, np.int64)
    a, b = (c - reach) // STEP, (c + reach) // STEP
    out = []
    for dx in range(int((b - a)[:, 0].max()) + 1):
        for dy in range(int((b - a)[:, 1].max()) + 1):
            for dz in range(int((b - a)[:, 2].max()) + 1):
                q = a + (dx, dy, dz)
                m = np.all((q <= b) & (q >= lo) & (q <= hi), 1)
                out.append(_key(q[m]))
    return np.unique(np.concatenate(out))


def _near(H, col, lo, hi):
    """per column `col`: a crossing of H (`crossings`) between heights lo and hi"""
    return np.searchsorted(H, _hkey(col, hi), "right") > np.searchsorted(H, _hkey(col, lo), "left")


def _under(H, col, y):
    """per column `col`: the highest crossing of H at or under height y (nan: none)"""
    if not len(H): return np.full(len(col), np.nan)
    i = np.searchsorted(H, _hkey(col, y), "right") - 1
    h = H[np.maximum(i, 0)]
    return np.where((i >= 0) & ((h >> 24) == col), _height(h), np.nan)


def _nearest(H, col, y):
    """per column `col`: the crossing of H nearest height y (nan: none)"""
    if not len(H): return np.full(len(col), np.nan)
    i = np.searchsorted(H, _hkey(col, y))
    lo, hi = H[np.maximum(i - 1, 0)], H[np.minimum(i, len(H) - 1)]
    a = np.where((i > 0) & ((lo >> 24) == col), _height(lo), np.nan)
    b = np.where((i < len(H)) & ((hi >> 24) == col), _height(hi), np.nan)
    return np.where(np.isnan(b) | (np.abs(a - y) <= np.abs(b - y)), a, b)


class Gone:
    """the baked surfaces under a set's cubes: those of the game's pieces a level removed or moved (`hashes`), and of the pieces it kept near
    them, read from the set's collision cells as the game has them. `box` (lo_x, hi_x, lo_z, hi_z) m: where the removed ones lie, or None"""

    def __init__(self, game, area, set_, hashes):
        from . import baked
        want, rem, kept, oth = {int(h) for h in hashes}, [], [], []
        base = f"Phive/StaticCompoundBody/{area}/"
        folder = game.path(base)
        for fn in sorted(os.listdir(folder)) if want and os.path.isdir(folder) else ():
            if not (fn.startswith(set_ + "_X") or fn.startswith(set_ + ".")): continue
            d = game.read(base + fn)[0]
            for h, T in baked.surfaces(d) or ():
                (rem if h in want else kept).append(T)
            oth += [p for h, p in baked.others(d) if h not in want]      # (the kept pieces whose bodies are no mesh: `shed`)
        rem = np.concatenate(rem) if rem else np.zeros((0, 3, 3), np.float32)
        self.leaf, self.mid = crossings(rem, CUBE), crossings(rem, MIDS)
        self.box = None
        if len(rem):
            lo, hi, w = rem.reshape(-1, 3).min(0), rem.reshape(-1, 3).max(0), 2 * STEP * CUBE
            self.box = (float(lo[0]) - w, float(hi[0]) + w, float(lo[2]) - w, float(hi[2]) + w)
            b = self.box
            kept = [T for T in kept if T[:, :, 0].min() <= b[1] and T[:, :, 0].max() >= b[0] and T[:, :, 2].min() <= b[3] and T[:, :, 2].max() >= b[2]]
        self.kept = np.concatenate(kept) if kept and len(rem) else np.zeros((0, 3, 3), np.float32)
        self._lo, self._hi = self.kept.min(1), self.kept.max(1)          # (each kept triangle's box)
        self._rem, self._near_cells = rem, None
        b = self.box
        oth = [p for p in oth if b[0] <= p[0] <= b[1] and b[2] <= p[2] <= b[3]] if b else []
        self._others = np.array(oth) if oth else np.zeros((0, 3))

    def _crossed(self, step, col):
        """the kept pieces' crossings (`crossings`) in the columns `col` of a grid `step` m wide"""
        want = np.unique(col)
        if not len(want) or not len(self.kept): return np.zeros(0, np.int64)
        ix, iz = (want >> 16) - 32768, (want & 0xFFFF) - 32768
        x0, x1, z0, z1 = ix.min() * step, (ix.max() + 1) * step, iz.min() * step, (iz.max() + 1) * step
        m = (self._lo[:, 0] <= x1) & (self._hi[:, 0] >= x0) & (self._lo[:, 2] <= z1) & (self._hi[:, 2] >= z0)
        return crossings(self.kept[m], step, want)

    def _surface_cells(self):
        """(the smallest cubes the removed pieces' surfaces pass through, those the kept ones' near them do and those near a kept piece's body
        that is no mesh), as sorted `_wkey`s; worked out the first time asked"""
        if self._near_cells is None:
            rem = _cells(self._rem)
            kept = np.zeros(0, np.int64)
            if len(rem) and len(self.kept):      # (only the kept triangles near a removed surface: 8 smallest cubes a block, a block around)
                blk = np.unique(_unwkey(rem) >> 3, axis=0)
                near = np.unique(_wkey((blk[:, None, :] + np.stack(np.meshgrid(*[np.arange(-1, 2)] * 3, indexing="ij"), -1).reshape(1, -1, 3)).reshape(-1, 3)))
                tb = np.floor(self.kept.mean(1) / (CUBE * 8)).astype(np.int64)
                big_ = np.max(self._hi - self._lo, 1) > 4 * CUBE      # (long ones whatever their middle)
                m = np.isin(_wkey(tb), near) | big_
                kept = _cells(self.kept[m])
            if len(self._others):
                g = int(np.ceil(GUARD / CUBE)) - SHED
                c = np.floor(self._others / CUBE).astype(np.int64)
                if g > 0:
                    r = np.arange(-g, g + 1)
                    c = (c[:, None, :] + np.stack(np.meshgrid(r, r, r, indexing="ij"), -1).reshape(1, -1, 3)).reshape(-1, 3)
                kept = np.union1d(kept, _wkey(c))
            self._near_cells = (rem, kept)
        return self._near_cells

    def shed(self, origin, leaves, big, inv, k, fell, old):
        """(k with the cubes of a removed piece's sides and underside LOST (above: SHED); fell with them in it)"""
        cand = (k == 0) & ~fell
        if not len(self.leaf) or not cand.any(): return k, fell
        lo, hi = big[cand].min(0), big[cand].max(0)
        rem, kept = self._surface_cells()
        bk = _key(big)
        near = np.isin(bk, _boxes(rem, origin, lo, hi, SHED)) & cand
        if not near.any(): return k, fell
        near &= ~np.isin(bk, _boxes(kept, origin, lo, hi, SHED))
        m = near[inv]
        if not m.any(): return k, fell
        x, y, z = (_w(origin[i], leaves[m, i]) + 0.5 * CUBE for i in range(3))
        with np.errstate(invalid="ignore"): on = np.abs(y - old(x, z)) <= ON         # (one of its smallest cubes on the game's ground: it stays)
        near[inv[m][on]] = False
        k, fell = k.copy(), fell.copy()
        k[near], fell[near] = LOST, True
        return k, fell

    def fall(self, origin, leaves, big, inv, k, old, change):
        """(k (`plan`) with the cubes that lay on a removed piece come down, LOST where nothing is under them; fell: those, a bool per cube;
        onto: those of them whose ground is what is under them now, not a kept piece)"""
        fell, onto = np.zeros(len(big), bool), np.zeros(len(big), bool)
        if not len(self.leaf) or not len(leaves): return k, fell, onto
        col = _col(np.floor(_w(origin[0], leaves[:, 0])).astype(np.int64), np.floor(_w(origin[2], leaves[:, 2])).astype(np.int64))      # (the world's
        mid = _w(origin[1], leaves[:, 1]) + 0.5 * CUBE                                                                                # 1 m columns)
        on = _near(self.leaf, col, mid - ON, mid + ON)
        if not on.any(): return k, fell, onto
        cand = np.zeros(len(big), bool)
        cand[inv[on]] = True
        cand &= k == 0                                                  # (a cube on the game's ground that followed the ground went with it)
        m = cand[inv]
        if not m.any(): return k, fell, onto
        x, z = _w(origin[0], leaves[m, 0]) + 0.5 * CUBE, _w(origin[2], leaves[m, 2]) + 0.5 * CUBE
        with np.errstate(invalid="ignore"): stays = np.abs(mid[m] - old(x, z)) <= ON         # (on the game's ground, or on a kept piece)
        stays |= _near(self._crossed(CUBE, col[m]), col[m], mid[m] - ON, mid[m] + ON)
        cand[inv[m][stays]] = False
        c = np.nonzero(cand)[0]
        if not len(c): return k, fell, onto
        low = np.full(len(big), np.inf)
        np.minimum.at(low, inv[on], mid[on])                            # (each cube's lowest smallest cube on the removed piece)
        side = STEP * CUBE
        X, Z = _mid4(origin[0], big[c, 0]), _mid4(origin[2], big[c, 2])
        mcol = _col(np.floor(X / MIDS).astype(np.int64), np.floor(Z / MIDS).astype(np.int64))
        bottom = low[c] - 0.5 * CUBE
        r = _nearest(self.mid, mcol, bottom)                            # (the removed surface at the column's middle)
        r = np.where(np.isnan(r), bottom, r)
        with np.errstate(invalid="ignore"):
            kept, g = _under(self._crossed(MIDS, mcol), mcol, r - 0.25), old(X, Z) + np.nan_to_num(change(X, Z))
            s = np.fmax(kept, g)
            k = k.copy()
            k[c] = np.where(np.isnan(s), LOST, np.ceil((np.nan_to_num(s) - r - GIVE) / side)).astype(np.int64)
            onto[c] = np.isfinite(g) & ~(kept > g)
        fell[c] = True
        return k, fell, onto


# ------------------------------------------------------------------------------------------------- new ground gets cubes
# 2026-11-19 (both: the cubes on deleted cliffs come down onto the sand, and cubes past the old edge). Cubes that came
# down a whole number of 4 m still lay 2 to 5 m over the flat sand in half its columns (a cliff's cube sat on rock, at its own height in its
# cube), and past where the game's cubes end there were none, nor was the game's box of them (Game/VolumeStatsAABB) there: Link died out of
# bounds on test pieces at z 110 to 170, the box ending at 101. So where nothing lies on the level's new ground, in the circles
# of its stamps and where cubes came down onto the ground, the ground cubes of the nearest column of the game's own ground that is fully
# covered are laid, whole with their records (the sand's, not the cliff's), as that column lay on its ground: by the whole cubes of the
# difference of the two grounds at the columns' middles, rounded up (GIVE), as a ground cube follows the ground. The cubes that came down
# onto the ground there go. Records are copied only between cells whose records are the same size (oot/ground.py voxels).
# Which column (2026-11-19, following the game's own rules): copies still lay 2 to
# 4 m over the new sand in a stretch of a test level 40 by 100 m, no cube at Link's feet and none within 8 m (the abyss). A column's cubes
# move a whole number of 4 m, so how they sit on the new ground depends on where the two grounds lie in the 4 m cubes; the column was
# chosen by where its lowest cube landed against one height for the whole set (the middle of the game's own, +0.88 m on the Colossus), which
# a column sitting low on its own ground met by landing a cube high. Now the column laid from is the one whose cubes land on the new ground as
# they lay on its own, within PHASE up or down: the game's own column, as it is. Near first, then within REACH, then any of the set's (FAR);
# where none of the set's does, the one nearest to it. Ground cubes of shaped ground that followed it (or stayed, the change under GIVE + a
# cube) and sit more than PHASE off how they sat are laid anew the same way where a copy sits nearer.
REACH = 160.0       # (m: the farthest a column's cubes are laid from)
NEAR = 48.0         # (m: looked for this near first)
FULL = 16           # (a column laid from has a cube on its ground over each of its 4 x 4 smallest columns)
PHASE = 0.5         # (m: how far from where they lay on their own ground a column's cubes may land on the new ground, up or down)
LEAN = 1 / 64.0     # (m of fit given up for each metre nearer)
FAR = 4000.0        # (m: where none is within REACH, the columns laid from are looked for this far: the whole set. A test level, 2026-11-19:
                    # new ground on the flattened Colossus 66 to 240 m from any of the game's fully covered ground columns; half of it got no cubes, and Link
                    # voided out there, jump or not, as he does where there are none within 8 m)
THIN = 16           # (4 m columns: that far, one column laid from per square of THIN x THIN for each PHASE / 2 of where its ground lies in the
                    # 4 m cubes, so the search stays small in a big set)


def _thin(sx, sz, gs, side):
    """the first of `_templates`' columns (sorted, so the same whichever cubes were read with them) in each square of THIN x THIN for each
    PHASE / 2 of where its ground `gs` lies in cubes of `side`: so one there sits on the new ground within PHASE wherever one of them does"""
    if not len(sx): return np.zeros(0, np.int64)
    ph = np.minimum(np.floor(np.mod(gs, side) / (PHASE / 2)), 15).astype(np.int64)
    return np.unique(_col(sx // THIN, sz // THIN) * 16 + ph, return_index=True)[1]


def _fit(tx, tz, gt, sx, sz, gs, side, reach=REACH, origin=None):
    """per column to lay cubes in (tx, tz, its new ground gt), the column to lay from (an index into sx, sz, its ground gs; -1: none within
    `reach`), and how far from where they lay on that ground its cubes land on the new ground (m, -GIVE up to a cube less GIVE). A column's
    cubes move a whole number of 4 m, rounded up (GIVE), so how they sit on the new ground depends on where the two grounds lie in the 4 m
    cubes: of those that land within PHASE of how they lay (else of all), the one that lands nearest as it lay, less LEAN for each metre
    nearer (above). The nearest alone left them 2 to 5 m over the flattened Colossus's sand. (Not the floor kind: of its sand columns,
    copies of sand alone left half of them a cube higher, whatever the reach; the kind is set afterwards instead: `_ground_kinds`)"""
    best, off = np.full(len(tx), -1, np.int64), np.full(len(tx), np.inf)
    if not len(tx) or not len(sx): return best, off
    if origin is not None:      # (columns as `_own4` counts them from the block corner `origin`: how far apart in metres, by their middles)
        tx, tz, sx, sz = (_mid4(origin[i], v) / side for i, v in ((0, tx), (2, tz), (0, sx), (2, sz)))
    order = np.argsort(sx, kind="stable")
    sxs, R = sx[order], int(np.ceil(reach / side))
    o = np.lexsort((tz // 16, tx // 16))      # (the columns to lay in, by squares of 16 x 16)
    key = (tx[o] // 16) * 65536 + tz[o] // 16
    cut = np.r_[0, np.nonzero(np.diff(key))[0] + 1, len(o)]
    for a, b in zip(cut[:-1], cut[1:]):
        I = o[a:b]
        lo, hi = np.searchsorted(sxs, tx[I].min() - R, "left"), np.searchsorted(sxs, tx[I].max() + R, "right")
        J = order[lo:hi]
        J = J[(sz[J] >= tz[I].min() - R) & (sz[J] <= tz[I].max() + R)]
        if not len(J): continue
        D = np.hypot(tx[I, None] - sx[None, J], tz[I, None] - sz[None, J]) * side
        up = gt[I, None] - gs[None, J]
        e = np.ceil((up - GIVE) / side) * side - up
        score = np.abs(e) + LEAN * D + (np.abs(e) > PHASE) * (LEAN * FAR)      # (one within PHASE before any that is not, however near)
        score[D > reach] = np.inf
        j = score.argmin(1)
        r = np.arange(len(I))
        ok = np.isfinite(score[r, j])
        best[I[ok]], off[I[ok]] = J[j[ok]], e[r, j][ok]
    return best, off


def _templates(origin, leaves, big, inv, ckey, fell, old, ok=None):
    """the columns of the game's own ground cubes are laid from: fully covered by cubes on its ground, as the game has them (`fell`: not those
    on removed pieces; `ok`: per smallest cube, it may be copied: inside the play area, `PlayArea.may_copy`). -> (their column keys, x, z
    (4 m columns), the ground at their middles, and per 4 m cube: it lies on the game's ground)"""
    side = STEP * CUBE
    X, Y, Z = (_w(origin[i], leaves[:, i]) + 0.5 * CUBE for i in range(3))
    _u, first, back = np.unique(leaves[:, 0] * (1 << 32) + leaves[:, 2], return_index=True, return_inverse=True)
    with np.errstate(invalid="ignore"): on = np.abs(Y - old(X[first], Z[first])[back]) <= ON      # (the ground asked once a column)
    on &= ~fell[inv]
    grd = np.zeros(len(big), bool)
    grd[inv[on]] = True
    full = on if ok is None else on & ok
    u = np.unique(ckey[inv[full]] * 16 + (leaves[full, 0] & 3) * 4 + (leaves[full, 2] & 3))
    cols, cnt = np.unique(u >> 4, return_counts=True)
    tm = cols[cnt >= FULL]
    sx, sz = (tm >> 16) - 32768, (tm & 0xFFFF) - 32768
    with np.errstate(invalid="ignore"): gs = old(_mid4(origin[0], sx), _mid4(origin[2], sz))
    ok = np.isfinite(gs)
    return tm[ok], sx[ok], sz[ok], gs[ok], grd


# ------------------------------------------------------------------------------------------------- the play area: what lies outside it
# Found 2026-11-19 on a flattened Desert Colossus (tasks/GROUND.md 10): a smallest cube's record says whether it lies OUTSIDE the play area (bit OUT) and
# how far from the edge (FIELD, 4 bits, 0 to 15). The program reads both at Link's feet every frame: outside and 5 or more steps out is the
# game's abyss, the void out of a pit. The game's tools drew the edge where the map's edge wall (`<map>_Airwall_Outer_Boundary`) stands.
# Copied cubes carried their own column's marks, so the build's laid and painted cubes said "outside" on most of the flattened Colossus's new sand,
# and the game's own cubes past the wall the level removed still did. So now:
# - The play area is the game's, and where a level removes the map's edge wall it grows over the level's ground (its stamps' circles and the
#   cubes painted by hand: `grow`) and over the columns its removed pieces opened (where their cubes came down or went: `opened`), as the
#   game's tools would have drawn it with the wall round that ground. (The flattened Colossus: 2,500 copies laid where its outer cliffs stood said
#   "outside" without the second.)
# - An outside cube's field is how far it is from the nearest cube inside, in steps of 2/3 of a cube, rounded down, from 1 to 15. That is
#   the game's own rule: it gives the game's own field on 99.9% of the Colossus's outside cubes, 99.3% of Kokiri Forest's and 99.4% of
#   Hyrule Field's (from the files). Every outside cube near where cubes moved, came, went or changed side gets it again.
# - An inside cube's field follows something the cubes do not show (likely the wall itself), and the program reads the field only for
#   outside cubes. A cube that comes inside, and a copy where the game has no cube, get the distance in columns to the nearest column
#   outside (`_inside_field`): the game's own on 73% of the Colossus's inside cubes, within one step on 83%, Kokiri Forest 84% and 95%.
#   A copy where the game has cubes of its own gets that column's own mark.
# - Cubes are copied only from columns inside the play area, and from ground of the same floor kind as the game's ground where they are
#   laid where there is one near (sand on sand: before, 13,700 of the flattened Colossus's sand columns were copies of stone).
# Only sets whose smallest records are MARKS bits long (the 37 outdoor sets) are known well enough: the others' records are left as before.
MARKS = 249         # (a smallest cube's record this long: the outdoor sets')
OUT = 244           # (bit: outside the play area)
FIELD = 245         # (4 bits from here, low first: how far from its edge, 0 to 15)
FLOOR = 152         # (8 bits, low first: the material kind of the surface under the cube; 255 none. 3 sand, 7 stone, 28 water)
NONE = 255
REDGE = 12          # (smallest cubes: farther than this from the edge the field is 15 either way)
DEADLY = 16 + 5     # (a mark this or more: outside and far enough out for the abyss, 5 x 2/3 = 3.3 cubes)
_WANT = np.arange(OUT, FIELD + 4)


def _marks_of(b):
    """out * 16 + field from bits (n, 5): OUT, then FIELD's four"""
    b = b.astype(np.uint8)
    return (b[:, 0] << 4) | b[:, 1] | (b[:, 2] << 1) | (b[:, 3] << 2) | (b[:, 4] << 3)


def rec_marks(rec):
    """each record's out * 16 + field (records uint8 bits (n, MARKS))"""
    return _marks_of(rec[:, OUT:FIELD + 4])


def rec_kinds(rec):
    """each record's floor kind"""
    return np.packbits(rec[:, FLOOR:FLOOR + 8].astype(np.uint8), axis=1, bitorder="little")[:, 0]


def _put_marks(rec, rows, m):
    """the marks m written into the records `rows` (indices) of rec"""
    m = np.asarray(m, np.uint8)
    rec[rows, OUT] = m >> 4
    for i in range(4): rec[rows, FIELD + i] = (m >> i) & 1


def _blob_marks(blob, n, bits):
    """the marks of n records `bits` long packed in `blob` (a level's record data), NONE when the records are not known"""
    if bits != MARKS or not n: return np.full(n, NONE, np.uint8)
    pos = np.arange(n, dtype=np.int64)[:, None] * bits + _WANT[None, :]
    return _marks_of((np.frombuffer(blob, np.uint8)[pos >> 3] >> (pos & 7).astype(np.uint8)) & 1)


def _line(mask, r):
    """per cell of a 2D grid, how many cells along axis 0 to the nearest True, at most r + 1"""
    n = mask.shape[0]
    ar = np.arange(n, dtype=np.int64)[:, None]
    big = np.int64(1) << 40
    f = np.where(mask, ar, -big)
    np.maximum.accumulate(f, axis=0, out=f)
    b = np.where(mask, ar, big)[::-1]
    b = np.minimum.accumulate(b, axis=0)[::-1]
    return np.minimum(np.minimum(ar - f, b - ar), r + 1)


def _edt2(mask, r):
    """per cell of a 2D grid, the squared distance in cells to the nearest True: exact to r, over r * r past it"""
    g = _line(mask, r)
    g2 = g * g
    out = g2.copy()
    for d in range(1, r + 1):
        np.minimum(out[:, d:], g2[:, :-d] + d * d, out=out[:, d:])
        np.minimum(out[:, :-d], g2[:, d:] + d * d, out=out[:, :-d])
    return out


def _inside_field(d2):
    """an inside cube's field from the squared distance in columns to the nearest column outside"""
    with np.errstate(invalid="ignore"):
        f = np.clip(np.floor(1.5 * (np.sqrt(d2.astype(np.float64)) - 1.0) + 0.25), 0, 15)
    return np.where(d2 > REDGE * REDGE, 15, f).astype(np.uint8)


def _near3(T, S, cap, lb=None):
    """per smallest cube of T (n, 3), the squared distance in cubes to the nearest of S (m, 3), when under `cap`; else `cap`. Column by
    column outward, nearest first, the nearest height in each found in one sorted search. `lb`: per cube of T, the squared distance in
    columns to the nearest column of S (`_edt2`) if known: a cube joins the search only at that distance (most outside cubes are far from
    any inside: a third of the build's voxel step went in searching the columns round them for nothing)"""
    best = np.full(len(T), cap, np.int64)
    if not len(T) or not len(S): return best
    Y = np.int64(1) << 20
    sk = np.sort((_col(S[:, 0], S[:, 2]) << 20) | S[:, 1])
    r = int(np.ceil(np.sqrt(cap)))
    if lb is None: lb = np.zeros(len(T), np.int64)
    order = np.argsort(lb, kind="stable")
    lbs = lb[order]
    act, k = np.zeros(0, np.int64), 0
    for h, dx, dz in sorted((dx * dx + dz * dz, dx, dz) for dx in range(-r, r + 1) for dz in range(-r, r + 1) if dx * dx + dz * dz < cap):
        e = int(np.searchsorted(lbs, h, "right"))
        if e > k: act, k = np.concatenate([act, order[k:e]]), e
        act = act[best[act] > h]
        if not len(act):
            if k == len(T) or lbs[k] >= cap: break
            continue
        c = _col(T[act, 0] + dx, T[act, 2] + dz) << 20
        y = T[act, 1]
        p = np.searchsorted(sk, c | y)
        hi, lo = sk[np.minimum(p, len(sk) - 1)], sk[np.maximum(p - 1, 0)]
        dy = np.minimum(np.where((p < len(sk)) & ((hi >> 20) == (c >> 20)), (hi & (Y - 1)) - y, Y),
                        np.where((p > 0) & ((lo >> 20) == (c >> 20)), y - (lo & (Y - 1)), Y))
        best[act] = np.minimum(best[act], h + dy * dy)
    return best


SIDES = {DEPTH: (136, 184), 6: (62, 110)}      # (where a record keeps its six sides' material kind, then their sub-kinds: 8 bits each)
LIQUIDS = (28, 31, 32, 43)                     # (water, lava, bog, poison bog: a side of one of these keeps it)


def _f8(rec, at):
    return np.packbits(rec[:, at:at + 8].astype(np.uint8), axis=1, bitorder="little")[:, 0]


def _ground_kinds(origin, leaves, recs, old, cols):
    """per 4 m column of `cols` (int64 (m, 2), from `origin`): the material (kind, sub-kind) of the game's own ground there, the most
    common floor of its smallest cubes on the game's ground; where it has none, the nearest column's that has, up to REACH away.
    `leaves`, `recs`: the game's smallest cubes and their records. -> (kind, sub) uint8 each, NONE where none"""
    side = STEP * CUBE
    out_k, out_s = np.full(len(cols), NONE, np.uint8), np.full(len(cols), NONE, np.uint8)
    if not len(cols) or not len(leaves): return out_k, out_s
    R = int(np.ceil(REACH / side))
    lo, hi = cols.min(0) - R, cols.max(0) + R
    w = np.nonzero((leaves[:, 0] >> 2 >= lo[0]) & (leaves[:, 0] >> 2 <= hi[0]) & (leaves[:, 2] >> 2 >= lo[1]) & (leaves[:, 2] >> 2 <= hi[1]))[0]
    L = leaves[w]
    X, Y, Z = (_w(origin[i], L[:, i]) + 0.5 * CUBE for i in range(3))
    _u, first, back = np.unique(L[:, 0] * (1 << 32) + L[:, 2], return_index=True, return_inverse=True)
    with np.errstate(invalid="ignore"): on = np.abs(Y - old(X[first], Z[first])[back]) <= ON
    k = _f8(recs[w], SIDES[DEPTH][0] + 16)      # (the floor side: the third)
    on &= k != NONE
    if not on.any(): return out_k, out_s
    pair = k[on].astype(np.int64) * 256 + _f8(recs[w[on]], SIDES[DEPTH][1] + 16)
    gc, gp = _mode((L[on, 0] >> 2) * 65536 + (L[on, 2] >> 2), pair)
    gx, gz = gc // 65536, gc % 65536
    x0, z0 = min(int(gx.min()), int(cols[:, 0].min())), min(int(gz.min()), int(cols[:, 1].min()))
    W, H = max(int(gx.max()), int(cols[:, 0].max())) + 1 - x0, max(int(gz.max()), int(cols[:, 1].max())) + 1 - z0
    lab = np.zeros((W, H), np.int64)      # (pair + 1; 0: none yet)
    lab[gx - x0, gz - z0] = gp + 1
    tx, tz = cols[:, 0] - x0, cols[:, 1] - z0
    for _ in range(R):      # (the nearest, a column at a time outward)
        if (lab[tx, tz] > 0).all(): break
        nb = np.zeros_like(lab)
        nb[1:] = lab[:-1]
        nb[:-1] = np.where(nb[:-1] > 0, nb[:-1], lab[1:])
        nb[:, 1:] = np.where(nb[:, 1:] > 0, nb[:, 1:], lab[:, :-1])
        nb[:, :-1] = np.where(nb[:, :-1] > 0, nb[:, :-1], lab[:, 1:])
        lab = np.where(lab > 0, lab, nb)
    v = lab[tx, tz] - 1
    ok = v >= 0
    out_k[ok], out_s[ok] = (v[ok] // 256).astype(np.uint8), (v[ok] % 256).astype(np.uint8)
    return out_k, out_s


def _put_kinds(rec, rows, lv, kind, sub):
    """the material of every side of the records `rows` (of tree level `lv`) that has one set to (kind, sub) (per row), a liquid's kept"""
    if not len(rows): return 0
    kb, sb = SIDES[lv]
    part = rec[rows]
    n = np.zeros(len(rows), bool)
    for s_ in range(6):
        k = _f8(part, kb + 8 * s_)
        m = (k != NONE) & ~np.isin(k, LIQUIDS) & (kind != NONE) & ((k != kind) | (_f8(part, sb + 8 * s_) != sub))
        if not m.any(): continue
        for i in range(8):
            part[m, kb + 8 * s_ + i] = (kind[m] >> i) & 1
            part[m, sb + 8 * s_ + i] = (sub[m] >> i) & 1
        n |= m
    rec[rows] = part
    return int(n.sum())


def _mode(keys, vals):
    """(the distinct keys, sorted; each one's most common value)"""
    if not len(keys): return keys[:0], vals[:0]
    o = np.lexsort((vals, keys))
    k, v = keys[o], vals[o]
    st = np.nonzero(np.r_[True, (k[1:] != k[:-1]) | (v[1:] != v[:-1])])[0]
    cnt = np.diff(np.r_[st, len(k)])
    pk, pv = k[st], v[st]
    o2 = np.lexsort((-cnt, pk))
    pk, pv = pk[o2], pv[o2]
    first = np.r_[True, pk[1:] != pk[:-1]]
    return pk[first], pv[first]


def _lookup(keys, vals, q, default):
    """vals of the sorted keys at q, `default` where q is not one of them"""
    out = np.full(len(q), default, vals.dtype if len(vals) else np.uint8)
    if not len(keys) or not len(q): return out
    p = np.minimum(np.searchsorted(keys, q), len(keys) - 1)
    hit = keys[p] == q
    out[hit] = vals[p[hit]]
    return out


def _reach(g, pad=0.0):
    """the box (x0, x1, z0, z1) world m of a shape the play area grows over: a circle (x, z, r) or a Safe Box's outline (x, z, yaw, half width,
    half length: its own x and z turned by yaw about the vertical, as the game turns a piece; and its middle's height and half height, `_fill`),
    `pad` m wider each way"""
    if len(g) == 3:
        x, z, r = g
        return x - r - pad, x + r + pad, z - r - pad, z + r + pad
    x, z, yaw, hw, hl = g[:5]
    c, s = abs(np.cos(yaw)), abs(np.sin(yaw))
    ex, ez = hw * c + hl * s + pad, hw * s + hl * c + pad
    return x - ex, x + ex, z - ez, z + ez


def _covers(g, X, Z, pad=0.0):
    """bool: the points (X, Z: arrays that broadcast) lie in the shape (`_reach`), `pad` m wider each way"""
    if len(g) == 3:
        x, z, r = g
        return (X - x) ** 2 + (Z - z) ** 2 <= (r + pad) * (r + pad)
    x, z, yaw, hw, hl = g[:5]
    c, s = np.cos(yaw), np.sin(yaw)
    u, v = (X - x) * c - (Z - z) * s, (X - x) * s + (Z - z) * c      # (along its own x and z)
    return (np.abs(u) <= hw + pad) & (np.abs(v) <= hl + pad)


def _shape_ok(g):
    return len(g) in (3, 5, 7) and all(np.isfinite(float(v)) for v in g) and (g[2] > 0 if len(g) == 3 else g[3] > 0 and g[4] > 0 and (len(g) == 5 or g[6] > 0))


# A FILLED SAFE BOX (2026-11-24, a room built in the air over no ground: a Safe Box there did not save Link, so the box is filled with cubes,
# scaled with its size, and the first fill had too many cubes, so it is thinned). How the game finds Link's ground (side-session note voxel_lookup_research.md, program): from the
# query point (feet + 0.36 m) it sends rays straight down, one a frame from 9 points, the point itself and (+-0.6, +-0.6) about it (0x38af4c),
# up to 5000 m (FloorVoxelSearchDistance -1); a ray stops only at a smallest cube with the face it leaves by in fields 0 | 19 (bit 2: -Y,
# 0x54360c). The nearest hit is R1; none and none around within 8 m sideways: the abyss. So the first fill, open-air cubes (no face bits), was
# seen through: over ground it held (the rays found the ground's cubes), in a test room under Kakariko nothing was under it and Link died
# at once (play 20261124-022722). A filled box gets the set's own floor cube (`made_facts` leaf: fields 0 and 16 = 4, the -Y face), only as
# many as the rays need:
# - LAYERS every FILL_STEP smallest cubes up from the box's lowest, so from any point in it the first floor face below is under 4 cubes
#   (4 m) down: the game's own distance rule (R1 5.0 m or more off sets status 0x1000000) is never met;
# - COLUMNS every other one each way (from the box's first): 3 rays 0.6 m apart along an axis always reach a column of each parity, so one of
#   the 9 lands on a kept column wherever Link is. A column whose kept neighbours that needs are not all in the box (its edges, a turned
#   outline) is kept too.
# A quarter of the columns and a quarter of the layers: 1/16 of a whole fill (a 108 x 47 x 79 m test box: 450,016 -> about 30,000).
# A cube already there stays as it is. Boxes are filled smallest first, each whole or not at all, up to FILL_MAX cubes in a set; a box past
# that is left out (the build names it: the first cap, for all a set's boxes together, left out every box when one went past it).
RAY_SIDE = 0.6          # (m: the game's ground search casts its rays this far to each side of Link's point, along x and z: program, voxel_lookup_research.md)
FILL_STEP = 4           # (smallest cubes between a filled box's layers)
FILL_MAX = 600000       # (smallest cubes a set's Safe Boxes fill at most. The game's own biggest cube files hold 448,907 (HyruleField_Adult_X3_Z4)
                        # and 535,164 (DreamWorld/WolfosStage_X0_Z0), measured 2026-11-24; Kakariko child's 25 hold some 30,000)


def _fill_cols(I, K, i0, k0):
    """the columns (I, K) of one box kept (above): bool"""
    key = (I - i0) * 65536 + (K - k0)
    have = np.sort(key)
    def has(i, k):
        q = (i - i0) * 65536 + (k - k0)
        at = np.minimum(np.searchsorted(have, q), len(have) - 1)
        return have[at] == q
    ei, ek = (I - i0) % 2 == 0, (K - k0) % 2 == 0
    keep = ei & ek
    ok = np.ones(len(I), bool)      # (each needed neighbour kept: even ones of the box)
    for di in (-1, 1):
        for dk in (-1, 1):
            ni, nk = np.where(ei, I, I + di), np.where(ek, K, K + dk)
            ok &= has(ni, nk)
    return keep | ~ok


# A FILL KEEPS OUT OF LIQUID (2026-11-27, a test level: Gerudo Training Room 06's lava under the Graveyard did not burn). Seen in the
# game (MAKER_DAMAGE=1, a game test): with the level's Safe Boxes, Link walked the pool at life 16; without them
# (`nosafe`) and with only the room (`shell06`) he burned 16 -> 12 at once. Files (scratch b06*.py, cubes_pt.py): the one difference at Link is
# the fill. With it, the cubes the game reads there (the `_presence_` variants, 249-bit records: the Graveyard's own 254-bit file gets no fill,
# `made_facts` cannot read it) hold a floor layer at y 56 (Link stands at 55.73, the box 55.43 .. 57.43) and its 2 m and 4 m cubes (4 m:
# WaterMat_ 255, no water); without it no cube at any level within metres. Marking those cubes as the game marks its pools' (oot/lavavox.py,
# ZMAKER_LAVA_VOXELS=1: surface cubes, side below 31, the 4 m cube WaterMat_ 31 WaterDist 0, as Gerudo Training Ground's own) did NOT bring the
# burn back (seen, `as` with the switch). Which field of the cubes the hero's liquid test takes over the box is not known (the program:
# 0x54b940 reads a cube's u8 material and u8 depth, tasks/atlas/physics.md; not traced to the hero). THE RULE: the fill leaves every liquid
# box's space as the game's pools leave the space under their surface, empty. A filled cube whose 4 m cube meets a liquid box (any material:
# lava, water, poison bog; its footprint grown by LIQUID_SIDE, its height) is not laid, and nothing is laid under the liquid in its place.
# A floor cube there (the fix's first form) switched the burn off just as the fill's own cubes did (`_dry`, seen). Seen in the game
# 2026-11-27 with this rule: the test level's Room 06 lava burns with its Safe Boxes in place.
LIQUID_SIDE = 2.0       # (m: a 4 m cube's half side, the footprint grown by it: a 4 m cube whose square only reaches the footprint counts)


def _liquids(liquid):
    """[(size, matrix, place, low, high)] of liquid box records (oot/lavabox.py REC): low and high their vertical reach, m"""
    from .cut import rot
    out = []
    for r in liquid or ():
        try:
            size, R, pl = np.abs(np.array(r[4:7], float)), rot(list(r[7:10])), np.array(r[10:13], float)
        except (TypeError, ValueError, IndexError): continue
        if not (np.isfinite(size).all() and np.isfinite(pl).all() and np.isfinite(R).all()): continue
        hy = float(np.abs(R[1, :]) @ size) / 2
        out.append((size, R, pl, pl[1] - hy, pl[1] + hy))
    return out


def _wet(origin, F, boxes):
    """bool per smallest cube F (as `_flat` counts them from `origin`): its 4 m cube meets one of the liquid boxes `boxes` (`_liquids`), and the
    lowest bottom of those it meets (nan where none)"""
    hit, low = np.zeros(len(F), bool), np.full(len(F), np.nan)
    if not len(F) or not boxes: return hit, low
    b4 = (F >> 2) << 2
    w4 = np.asarray(origin, np.float64) + _flat(b4)      # (each one's 4 m cube's low corner)
    mid = w4 + 2.0 * CUBE
    for size, R, pl, lo, hi in boxes:
        loc = (mid - pl) @ R
        m = (np.abs(loc[:, 0]) <= size[0] / 2 + LIQUID_SIDE) & (np.abs(loc[:, 2]) <= size[2] / 2 + LIQUID_SIDE) & (w4[:, 1] < hi) & (w4[:, 1] + 4 * CUBE > lo)
        hit |= m
        low[m] = np.fmin(low[m], lo)
    return hit, low


def _dry(origin, F, liquid):
    """the filled cubes F (int64 (m, 3), `_fill`) with the liquids' space kept clear (above): those whose 4 m cube meets a liquid box go, and
    NOTHING is laid under the liquid in their place.
    SEEN IN THE GAME 2026-11-27 (a game test on a test level, Gerudo Training Room 06's lava under two Safe Boxes,
    heart protection off): with a floor laid under the liquid (the top of the highest 4 m cube wholly under it: 3 to 4 m under Link, the only
    cube his ground rays found) Link stood in the lava unharmed, in a normal Play too; with no floor (`nofloor`) he is burned at once
    (16 -> 12) and held, and is not voided out; with the floor kept and every fill cube over the pool left out (`noover`) he is not burned.
    So a plain floor cube found under him switches the liquid off, as the fill's own cubes at his point did. The game's own pool has none
    either [files: Gerudo Training Ground's, nothing under its surface cubes; the Fire Temple's one cube at Link's point is marked InWater].
    Not tried: water and poison bog under a Safe Box (the same rule is applied to them); a pool much wider than the game's 50 m with no cube
    under it, and whether Link can be voided out in its middle (no cube under him and none within 8 m sideways)."""
    hit, _low = _wet(origin, F, _liquids(liquid))
    return F[~hit] if hit.any() else F


def _fill(origin, safe, left=None, liquid=None):
    """the smallest cubes (int64 (m, 3), as `_flat` counts them from the block corner `origin`) the Safe Boxes with a height in `safe` fill
    (above). `left` (a list): the boxes left out, past FILL_MAX, are put in it. Laid out in whole metres from `origin` (every cube's corner is
    a whole metre), each then in the block whose own part holds it. `liquid`: the set's liquid box records (oot/lavabox.py `liquid`): the fill
    keeps out of them (`_dry`)"""
    out, n, each = [], 0, []
    for g in safe or ():
        if len(g) != 7 or not _shape_ok(g): continue
        x0, x1, z0, z1 = _reach(g)
        each.append(((x1 - x0) * (z1 - z0) * float(g[6]), g))
    for _v, g in sorted(each, key=lambda e: e[0]):
        x0, x1, z0, z1 = _reach(g)
        y, hh = float(g[5]), float(g[6])
        i0, i1 = int(np.floor((x0 - origin[0]) / CUBE)), int(np.floor((x1 - origin[0]) / CUBE))
        k0, k1 = int(np.floor((z0 - origin[2]) / CUBE)), int(np.floor((z1 - origin[2]) / CUBE))
        j0, j1 = int(np.floor((y - hh - origin[1]) / CUBE)), int(np.ceil((y + hh - origin[1]) / CUBE)) - 1
        if i1 < i0 or k1 < k0 or j1 < j0: continue
        I, K = np.meshgrid(np.arange(i0, i1 + 1, dtype=np.int64), np.arange(k0, k1 + 1, dtype=np.int64), indexing="ij")
        # (the square meets the outline: the world axes by the range above; the box's own, its square's reach along them added)
        c, s = abs(np.cos(g[2])), abs(np.sin(g[2]))
        m = _covers(g, origin[0] + (I + 0.5) * CUBE, origin[2] + (K + 0.5) * CUBE, 0.5 * CUBE * (c + s) - 1e-9)
        I, K = I[m], K[m]
        if len(I):
            m = _fill_cols(I, K, i0, k0)
            I, K = I[m], K[m]
        J = np.arange(j0, j1 + 1, FILL_STEP, dtype=np.int64)
        nj = len(J)
        if n + len(I) * nj > FILL_MAX:
            if left is not None: left.append(g)
            continue
        n += len(I) * nj
        if not len(I): continue
        out.append(np.stack([np.repeat(I, nj), np.tile(J, len(I)), np.repeat(K, nj)], 1))
    if not out: return np.zeros((0, 3), np.int64)
    c = _c(0.0, (_rows(np.concatenate(out)) + 0.5) * CUBE)
    c = c[(c >= 0).all(1) & (c < 1 << _BITS).all(1)]
    if liquid: c = _rows(_dry(origin, c, liquid))
    return c[(c >= 0).all(1) & (c < 1 << _BITS).all(1)]


def fill_past(grids, safe, liquid=None):
    """the Safe Boxes (with a height) of `safe` part of whose fill (`_fill`) lies past all of a set's cells, `grids` [(origin (x, y, z) m,
    blocks along x y z)] (every file's header): a set's grid is never grown (`_floor_src`), so there it gets no cubes. Each box's own fill is
    made only when its square, a metre wider, leaves the cells' blocks"""
    if not grids: return []
    o = np.min(np.array([g[0] for g in grids], np.int64), 0) - 16 * int(BLOCK)      # (16 blocks under the lowest: a box below every cell counts too)
    have = set()
    for c0, dims in grids:
        b = (np.array(c0, np.int64) - o) // int(BLOCK)
        have |= {(int(b[0]) + i, int(b[1]) + j, int(b[2]) + k) for i in range(dims[0]) for j in range(dims[1]) for k in range(dims[2])}
    origin, out = tuple(float(v) for v in o), []
    blk = lambda v, a: int(np.floor((v - origin[a]) / BLOCK))
    for g in safe or ():
        if len(g) != 7 or not _shape_ok(g): continue
        x0, x1, z0, z1 = _reach(g)
        y0, y1 = g[5] - g[6], g[5] + g[6]
        if all((i, j, k) in have for i in range(blk(x0 - 1, 0), blk(x1 + 1, 0) + 1) for j in range(blk(y0 - 1, 1), blk(y1 + 1, 1) + 1)
               for k in range(blk(z0 - 1, 2), blk(z1 + 1, 2) + 1)): continue
        F = _fill(origin, [g], None, liquid)
        if len(F) and not all(tuple(b) in have for b in _rows(F >> DEPTH).tolist()): out.append([float(v) for v in g])
    return out


class PlayArea:
    """the play area of a set's cells as a level leaves them, and the marks each smallest cube gets from it (above). `leaves` int64 (n, 3):
    the game's smallest cubes (as `_flat` counts them from the block corner `origin`, m; kept as whole metres from it, `_flat`, so its
    grids and distances run on across a block's side), `marks` their records' out * 16 + field; `grow` [shapes, `_reach`]: what the play area
    grows over (world m: the level's ground and its painted cubes, as circles, and its Safe Boxes' outlines, from the sky to under the
    ground: oot/bounds.py), or None. `wall`: the level removed the map's edge wall, so the play area grows over `opened` too: the smallest
    columns (int64 (m, 2), `_flat`: `_cols4` of the 4 m columns) where cubes came down or went with removed pieces (`settle` sets them).
    `files`: int64 per smallest cube (as `_flat` counts them, not flat), the file it is in (-1 none): an outside cube's field counts only the
    cubes of its own file, as the game's tools made it (all outdoor sets: where that and the whole set differ, the file is right at 3,222 of
    3,222 cubes, and the block's own tree with its copies at 0 of 1,044; tasks/atlas/areas/ground.md). None: one file"""

    def __init__(self, origin, leaves, marks, grow=None, wall=None, files=None):
        self.origin, self.leaves, self.marks, self.files = origin, _flat(leaves), marks, files
        self.growing, self.opened = (grow is not None) if wall is None else bool(wall), np.zeros((0, 2), np.int64)
        self.E = None
        c = [tuple(float(v) for v in g) for g in grow or () if _shape_ok(g)]
        if c:      # (the shapes drawn once on a grid of the smallest columns)
            ox, oz = origin[0], origin[2]
            # (a Safe Box: grown by what the game's ground search reaches from a point in it: its rays 0.6 m to each side, either way of a
            # turn (0.6 x 2^0.5), onto any column whose square they fall in (half a cube, turned). Without it a column just past the edge kept
            # "outside" and the nearest ray from Link inside the box stopped on it: 89 to 142 of 4,000 points of each of a test level's Kakariko
            # boxes, all within 0.4 m of a side, 2026-11-24: Safe Boxes with death spots in them)
            pads = [0.0 if len(g) == 3 else RAY_SIDE * 2 ** 0.5 + 0.5 * CUBE * (abs(np.cos(g[2])) + abs(np.sin(g[2]))) for g in c]
            R = np.array([_reach(g, p) for g, p in zip(c, pads)])
            i0, i1 = int(np.floor((R[:, 0].min() - ox) / CUBE)), int(np.floor((R[:, 1].max() - ox) / CUBE)) + 1
            j0, j1 = int(np.floor((R[:, 2].min() - oz) / CUBE)), int(np.floor((R[:, 3].max() - oz) / CUBE)) + 1
            g = np.zeros((i1 - i0, j1 - j0), bool)
            for sh, p, (x0, x1, z0, z1) in zip(c, pads, R):
                a0, a1 = int(np.floor((x0 - ox) / CUBE)), int(np.floor((x1 - ox) / CUBE)) + 1
                b0, b1 = int(np.floor((z0 - oz) / CUBE)), int(np.floor((z1 - oz) / CUBE)) + 1
                X, Z = ox + (np.arange(a0, a1) + 0.5) * CUBE, oz + (np.arange(b0, b1) + 0.5) * CUBE
                g[a0 - i0:a1 - i0, b0 - j0:b1 - j0] |= _covers(sh, X[:, None], Z[None, :], p)
            self.E = (i0, j0, g)

    def grown(self, ix, iz):
        """bool: the play area grows over these smallest columns"""
        out = np.zeros(len(ix), bool)
        if not len(ix): return out
        if self.E is not None:
            i0, j0, g = self.E
            a, b = ix - i0, iz - j0
            m = (a >= 0) & (b >= 0) & (a < g.shape[0]) & (b < g.shape[1])
            out[m] = g[a[m], b[m]]
        if self.growing and len(self.opened):
            out |= np.isin(_col(ix, iz), _col(self.opened[:, 0], self.opened[:, 1]))
        return out

    def _grown_on(self, x0, z0, W, H):
        out = np.zeros((W, H), bool)
        if self.E is not None:
            i0, j0, g = self.E
            a0, a1, b0, b1 = max(x0, i0), min(x0 + W, i0 + g.shape[0]), max(z0, j0), min(z0 + H, j0 + g.shape[1])
            if a0 < a1 and b0 < b1: out[a0 - x0:a1 - x0, b0 - z0:b1 - z0] = g[a0 - i0:a1 - i0, b0 - j0:b1 - j0]
        if self.growing and len(self.opened):
            X, Z = self.opened[:, 0] - x0, self.opened[:, 1] - z0
            m = (X >= 0) & (Z >= 0) & (X < W) & (Z < H)
            out[X[m], Z[m]] = True
        return out

    def may_copy(self):
        """bool per game cube: inside the play area after the level (cubes are copied only from those). Kept"""
        if getattr(self, "_may", None) is None: self._may = (self.marks < 16) | self.grown(self.leaves[:, 0], self.leaves[:, 2])
        return self._may

    def flips(self):
        """bool per game cube: outside, and the play area grows over it"""
        return (self.marks >= 16) & (self.marks < 32) & self.grown(self.leaves[:, 0], self.leaves[:, 2])

    def after(self, F, m0, copied, chg):
        """the mark of each smallest cube after the build: F int64 (n, 3) where each lies (as `_flat` counts them from `origin`), m0 the mark
        its record carries, copied: a copy from another column; chg int64 (m, 2): the 4 m columns where cubes changed place, came or went.
        -> uint8 (n,): m0 where nothing near it changed"""
        new = np.asarray(m0, np.uint8).copy()
        fid = self.files(F) if self.files is not None else None
        F = _flat(F)
        L, gm = self.leaves, self.marks
        flip = self.flips()
        R = REDGE
        cc = _cols4(chg) if len(chg) else np.zeros((0, 2), np.int64)      # (each 4 m column's smallest)
        Z = np.concatenate([L[flip][:, [0, 2]], F[copied][:, [0, 2]], cc])
        if not len(Z): return new
        x0, z0 = (int(v) - 3 * R for v in Z.min(0))
        W, H = int(Z[:, 0].max()) + 3 * R + 1 - x0, int(Z[:, 1].max()) + 3 * R + 1 - z0
        g_in, g_out, g_flip, g_chg = (np.zeros((W, H), bool) for _ in range(4))
        lx, lz = L[:, 0] - x0, L[:, 2] - z0
        m = (lx >= 0) & (lz >= 0) & (lx < W) & (lz < H)
        gi, go = m & (gm < 16), m & (gm >= 16) & (gm < 32)
        g_in[lx[gi], lz[gi]] = True
        g_out[lx[go], lz[go]] = True
        g_flip[lx[m & flip], lz[m & flip]] = True
        g_chg[Z[:, 0] - x0, Z[:, 1] - z0] = True
        colmin = np.full((W, H), NONE, np.uint8)      # (an inside column's own mark: its lowest)
        np.minimum.at(colmin, (lx[gi], lz[gi]), gm[gi])
        E = self._grown_on(x0, z0, W, H)
        P = g_in | E
        unknown = ~g_in & ~g_out
        if unknown.any():      # (a column with no cube of the game's: on the side of the nearer of the game's cubes, outside past R)
            di, do = _edt2(g_in, R), _edt2(g_out, R)
            P |= unknown & (di <= do) & (di <= R * R)
        near_flip = _edt2(g_flip, R) <= R * R if flip.any() else np.zeros((W, H), bool)
        near_chg = _edt2(g_chg, R) <= R * R
        f_in = _inside_field(_edt2(~P, R))
        fx, fz = F[:, 0] - x0, F[:, 2] - z0
        fm = (fx >= 0) & (fz >= 0) & (fx < W) & (fz < H)
        own = ~copied
        ins = (new < 16)
        ins[fm & own] |= E[fx[fm & own], fz[fm & own]]
        ins[copied] = P[fx[copied], fz[copied]]
        # (inside: a cube near where the play area grew; a copy)
        a = fm & ins & ((own & near_flip[np.where(fm, fx, 0), np.where(fm, fz, 0)]) | copied)
        v = f_in[fx[a], fz[a]]
        cm = colmin[fx[a], fz[a]]
        keep = copied[a] & (cm != NONE) & ~near_flip[fx[a], fz[a]] & ~E[fx[a], fz[a]]
        new[a] = np.where(keep, cm, v)
        # (outside: near where cubes changed, or a copy: the game's rule, from the nearest cube inside of its own file)
        t = ~ins & ((fm & near_chg[np.where(fm, fx, 0), np.where(fm, fz, 0)]) | copied)
        ti = np.nonzero(t)[0]
        for u in (np.unique(fid[ti]) if fid is not None and len(ti) else [None] * bool(len(ti))):
            tu = ti if u is None else ti[fid[ti] == u]
            T = F[tu]
            lo, hi = T.min(0) - 11, T.max(0) + 11
            s_ = ins & np.all((F >= lo) & (F <= hi), 1)
            if u is not None: s_ &= fid == u
            S_ = F[s_]
            g = np.zeros((int(hi[0] - lo[0]) + 1, int(hi[2] - lo[2]) + 1), bool)
            g[S_[:, 0] - lo[0], S_[:, 2] - lo[2]] = True
            d2 = _near3(T, S_, 100, _edt2(g, 10)[T[:, 0] - lo[0], T[:, 2] - lo[2]])      # (15 from 10 cubes out)
            f = np.where(d2 >= 100, 15, np.clip(np.floor(1.5 * np.sqrt(d2.astype(np.float64))), 1, 15))
            new[tu] = (16 + f).astype(np.uint8)
        return new


def _files_by(blocks):
    """for `PlayArea`: {(x, y, z) block number (from the cells' lowest corner): its cell} -> the file of smallest cubes c (-1 none)"""
    bl = np.array(list(blocks), np.int64).reshape(-1, 3)
    k = _key(bl) if len(bl) else np.zeros(0, np.int64)
    o = np.argsort(k)
    k, v = k[o], np.array(list(blocks.values()), np.int64)[o]

    def files(c):
        c = np.asarray(c, np.int64) >> DEPTH
        out = np.full(len(c), -1, np.int64)
        ok = (c >= 0).all(1)
        if not len(k) or not ok.any(): return out
        q = _key(c[ok])
        i = np.minimum(np.searchsorted(k, q), len(k) - 1)
        out[ok] = np.where(k[i] == q, v[i], -1)
        return out
    return files


def edge_walls(game, area, set_):
    """the Hashes of the set's own edge walls (`<map>_Airwall_Outer_Boundary`, one mesh round the part you play in: the edge of its play
    area). Kept"""
    key = (game.folder, area, set_)
    with _lock:
        if key in _walls: return _walls[key]
    out = set()
    if re.fullmatch(r"\w+", area or "") and re.fullmatch(r"\w+", set_ or ""):
        from . import byml
        for part in ("Static", "Dynamic"):
            rel = "Banc/%s/%s_%s.bcett.byml.zs" % (area, set_, part)
            if not os.path.exists(game.path(rel)): continue
            root = byml.read(game.read(rel)[0])[1]
            for a in (root.get("Actors") or []) if isinstance(root, dict) else []:
                if "_Airwall_Outer_Boundary" in str(a.get("Gyaml", "")): out.add(int(a.get("Hash", 0)))
    out = frozenset(out)
    with _lock: _walls[key] = out
    return out


# ------------------------------------------------------------------------------------------------- cubes painted by hand
# A design decision, 2026-11-19, from testing where Link dies on the flattened Colossus (painting cubes by hand is quicker to test): the
# Ground panel's Cubes brush (web/js/edit/ground.js). The level's `cubes` {"Area/Set": [[mode, x, y, z, r], ...]} (world metres, the point
# the brush was on) are done in order after the rule: mode 1 lays, in each 4 m column the brush's circle reaches, a copy of the game's own
# ground cubes on the point's height (as new ground gets them: `_fit`, records and all); mode 0 erases the cubes of those columns from UNDER
# under the point up; mode 2 erases only what hangs over it (a cube whose bottom is more than OVER over the point), so the ground's own stay.
# Cubes go only where the area has cells, as laid ones (and past the cells' top they go too).
PAINT_MODES = (0, 1, 2)
UNDER = 1.0         # (m: mode 0 erases from this far under the point)
OVER = 1.5          # (m: mode 2 leaves the cubes whose bottom is no higher than this over the point)
MAX_DABS = 50000    # (dabs a set at most)
MAX_DAB_R = 40.0    # (m: a dab's reach at most)


def paint_problems(cubes):
    """[message] for the level's `cubes`"""
    if not isinstance(cubes, dict): return ["cubes must be {\"Area/Set\": [[mode, x, y, z, r], ...]}"]
    for k, v in cubes.items():
        if not isinstance(k, str) or k.count("/") != 1: return [f"cubes: {k!r} is not an Area/Set"]
        if not isinstance(v, list) or len(v) > MAX_DABS: return [f"cubes {k}: a list of up to {MAX_DABS} dabs"]
        for d in v:
            if not (isinstance(d, list) and len(d) == 5 and all(isinstance(e, (int, float)) and not isinstance(e, bool) and np.isfinite(e) for e in d)
                    and d[0] in PAINT_MODES and 0 < d[4] <= MAX_DAB_R and all(abs(e) < 1e5 for e in d[1:4])):
                return [f"cubes {k}: a dab is [mode 0, 1 or 2, x, y, z, r over 0 and up to {MAX_DAB_R:g} m]"]
    return []


def _dab_cols(origin, x, z, r):
    """the 4 m columns (I, J as `_own4` counts them from the block corner `origin`) whose own square lies within r of (x, z): the one under
    the point always"""
    (i0, i1), (j0, j1) = _range4(origin[0], x - r, x + r), _range4(origin[2], z - r, z + r)
    I, J = np.meshgrid(np.arange(i0, i1 + 1, dtype=np.int64), np.arange(j0, j1 + 1, dtype=np.int64), indexing="ij")
    (x0, x1), (z0, z1) = _own4(origin[0], I), _own4(origin[2], J)
    dx = np.maximum(np.maximum(x0 - x, x - x1), 0.0)
    dz = np.maximum(np.maximum(z0 - z, z - z1), 0.0)
    m = dx * dx + dz * dz <= r * r
    return I[m], J[m]


def _paint(origin, leaves, big, inv, src, dst, how, paint, old, rows, inside, fell, area=None):
    """`settle`'s answer (src, dst, how) with the level's painted dabs done on it in order (above): laid cubes have how 4. `area`: as
    `settle`'s"""
    side = STEP * CUBE
    dabs = [d for d in paint or () if len(d) == 5 and int(d[0]) in PAINT_MODES and d[4] > 0]
    if not dabs: return src, dst, how
    cols = [_dab_cols(origin, float(d[1]), float(d[3]), float(d[4])) for d in dabs]
    for k, (I, J) in enumerate(cols):      # (only where the area has cells)
        m = (I >= 0) & (J >= 0) & (I < 1 << 15) & (J < 1 << 15)
        I, J = I[m], J[m]
        if inside is not None and len(I): m = inside(I, J); I, J = I[m], J[m]
        cols[k] = (I, J)
    allc = np.unique(np.concatenate([_col(I, J) for I, J in cols]))
    if not len(allc): return src, dst, how
    hit = np.isin(_col(dst[:, 0], dst[:, 2]), allc)
    lo4, hi4 = _own4(0.0, big[:, 1])
    lands = lambda s, y: float(lo4[s] + (y - big[s, 1]) * side)      # (the metre the own part's bottom of 4 m cube s lands at, set at y: `_lands`)
    cur, bycol = {}, {}      # ((x, that metre, z) -> (src, how, y, the metre its top lands at); (x, z) -> those metres)
    for i in np.nonzero(hit)[0].tolist():
        x, y, z = (int(v) for v in dst[i])
        s = int(src[i])
        b = lands(s, y)
        cur[(x, int(np.floor(b)), z)] = (s, int(how[i]), y, b + float(hi4[s] - lo4[s]))
        bycol.setdefault((x, z), set()).add(int(np.floor(b)))
    copies = {}      # (dab, column) -> [(src, y)] the cubes it lays
    adds = [k for k, d in enumerate(dabs) if int(d[0]) == 1]
    if adds and len(big) and sum(len(cols[k][0]) for k in adds):
        TX = np.concatenate([cols[k][0] for k in adds]); TZ = np.concatenate([cols[k][1] for k in adds])
        GT = np.concatenate([np.full(len(cols[k][0]), float(dabs[k][2])) for k in adds])
        ckey = _col(big[:, 0], big[:, 2])
        R = int(np.ceil(REACH / side))      # (only the cubes near enough to be copied from: as settle lays)
        bx, bz = big[inv, 0], big[inv, 2]
        near = (bx >= TX.min() - R) & (bx <= TX.max() + R) & (bz >= TZ.min() - R) & (bz <= TZ.max() + R)
        tm, sx, sz, gs, grd = _templates(origin, leaves[near], big, inv[near], ckey, fell, old, None if area is None else area.may_copy()[near])
        best, _off = _fit(TX, TZ, GT, sx, sz, gs, side, origin=origin)
        gi = np.nonzero(grd)[0]
        gi = gi[np.argsort(ckey[gi], kind="stable")]
        gk = ckey[gi]
        at = 0
        for k in adds:
            for j in range(len(cols[k][0])):
                b = int(best[at])
                if b >= 0:
                    a0, a1 = np.searchsorted(gk, tm[b], "left"), np.searchsorted(gk, tm[b], "right")
                    kc = int(np.ceil((GT[at] - gs[b] - GIVE) / side))
                    copies[(k, int(TX[at]), int(TZ[at]))] = [(int(s), int(big[s, 1]) + kc) for s in gi[a0:a1].tolist()]
                at += 1
    for k, d in enumerate(dabs):
        mode, y0 = int(d[0]), float(d[2])
        for x, z in zip(cols[k][0].tolist(), cols[k][1].tolist()):
            if mode == 1:
                for s, y in copies.get((k, x, z), ()):
                    b = lands(s, y)
                    q = (x, int(np.floor(b)), z)
                    if y < 0 or (rows is not None and y >= rows) or q in cur: continue
                    cur[q] = (s, 4, y, b + float(hi4[s] - lo4[s]))
                    bycol.setdefault((x, z), set()).add(q[1])
                continue
            ys = bycol.get((x, z))
            if not ys: continue
            for b in list(ys):
                bottom, top_ = origin[1] + b, origin[1] + cur[(x, b, z)][3]
                if (top_ > y0 - UNDER) if mode == 0 else (bottom > y0 + OVER):
                    del cur[(x, b, z)]
                    ys.discard(b)
    keep = np.nonzero(~hit)[0]
    if cur:
        ks = list(cur)
        ps = np.array([(q[0], cur[q][2], q[2]) for q in ks], np.int64).reshape(-1, 3)
        sh = np.array([cur[q][:2] for q in ks], np.int64).reshape(-1, 2)
        return (np.concatenate([src[keep], sh[:, 0]]), np.concatenate([dst[keep], ps]).astype(np.int64),
                np.concatenate([how[keep], sh[:, 1].astype(how.dtype)]))
    return src[keep], dst[keep], how[keep]


# ------------------------------------------------------------------------------------------------- cubes made from the ground
# New ground gets cubes MADE on it, one smallest column at a time, not whole columns copied from elsewhere (2026-11-19: copied
# cubes did not line up with the ground: a Safe Box on the Spirit Temple's sand got its cubes 2.8 m over the sand and Link died in it;
# tasks/GROUND.md 13). A copied column moves a whole number of 4 m, so it sits right only where a column of the game's happens to lie the
# same way in the cubes (`PHASE`), and a dungeon has none: its cubes lie on its rooms' floors, not on the terrain.
# The game's own rule, read from its files: over flat terrain a floor cube (a smallest cube whose side masks say "floor under me" and no
# more, fields 0 and 16 = 4, field 19 = 0) has its bottom in one band a cube high over the terrain, and where that band starts is the
# SET's own (`seat`: Desert Colossus +0.04 m, 91 % of its 7,780 such cubes; Spirit Temple +0.25, 97 %; Kokiri Forest -0.27; Hyrule Field
# -0.94: the terrain's heights and the floor the game's tools saw are not the same thing in every map). So a made cube's bottom is the
# first whole metre over ground + seat (every cube's corner is one), with its 2 m and 4 m cubes where there are none. Records: the set's commonest
# floor cube seated so on its own terrain, that one's 4 m record, and a 2 m record that says floor alone. Outdoors the play area's
# marks and the ground's material are put in after, as for any copy (`settle_cells`); a dungeon's record has no such marks (the program's
# table of record fields, 0x3ee8840: fields 20 and 21 are the 249-bit record's alone) but a room number, which a made cube takes from the
# nearest cube of the game's. Sets whose record sizes are not in the table below, or with too few floor cubes on flat terrain to read the
# seat from, are laid the old way (copies).
MADE = True                     # (False: new ground gets copied columns, as before)
KINDS = {249: (130, 238, None), 227: (113, 221, 8), 219: (111, 213, 7)}      # (bits of a smallest record: where its fields 16 and 19 are, and its room number's 8 bits)
BIGS = {164: 56, 155: 47}       # (bits of a 4 m record: where its field 16 is)
FLAT = 0.08                     # (m: terrain no more uneven than this under a cube is flat)
SEAT_MIN = 200                  # (floor cubes on flat terrain a set must have for its seat to be read)
SEAT_MAX = 20000                # (as many are looked at)
_facts = {}                     # (game folder, area, set, record sizes) -> `made_facts` (the game's files do not change)


def _f6(rec, at):
    return (rec[:, at:at + 6].astype(np.int64) << np.arange(6)).sum(1)


def _mode_rows(r):
    """the commonest row of r (uint8 bits (n, b))"""
    pk = np.ascontiguousarray(np.packbits(r, axis=1, bitorder="little"))
    _u, i, c = np.unique(pk.view(np.dtype((np.void, pk.shape[1]))).ravel(), return_index=True, return_counts=True)
    return r[i[np.argmax(c)]].copy()


def made_facts(game, area, set_, bits, old):
    """how the set's own cells of record sizes `bits` (3 bytes: 4, 2, 1 m) seat a floor cube on flat terrain, and the records a made
    cube gets (above): {"seat" m, "n" cubes it was read from, "share" of them in the band, "leaf", "big", "mid": records (uint8 bits),
    "mark": the leaf's play-area mark, "room": where a leaf's room number is, or None}; None where it cannot be read. `old(X, Z)`: the
    set's terrain. Read once per set (every cell of it, taken apart)"""
    key = (game.folder, area, set_, bytes(bits))
    with _lock:
        if key in _facts: return _facts[key]
    out, kind, b16 = None, KINDS.get(bits[2]), BIGS.get(bits[0])
    if MADE and kind is not None and b16 is not None and bits[1] == 18 and re.fullmatch(r"\w+", area or "") and re.fullmatch(r"\w+", set_ or ""):
        root = game.path("Phive/VolumeStats/%s" % area)
        P, R8, R6 = [], [], []
        for p in sorted(glob.glob(os.path.join(root, set_ + ".bpvsts.zs")) + glob.glob(os.path.join(root, set_ + "_X*_Z*.bpvsts.zs"))):
            if "_presence_" in os.path.basename(p) or os.path.getsize(p) < 2000: continue
            d = game.read("Phive/VolumeStats/%s/%s" % (area, os.path.basename(p)))[0]
            if bytes(d[0x34:0x37]) != bytes(bits): continue
            cell = read(d)
            for j, parts in enumerate(cell.blocks):
                if not parts: continue
                (c8, r8), (c6, r6) = parts[DEPTH], parts[6]
                m = (_f6(r8, 0) == 4) & (_f6(r8, kind[0]) == 4) & (_f6(r8, kind[1]) == 0) & _core(c8)      # (not the copies past a block's side)
                if bits[2] == MARKS: m &= r8[:, OUT] == 0
                k6 = _key(c6)
                o6 = np.argsort(k6)
                if not m.any(): continue
                at = np.minimum(np.searchsorted(k6[o6], _key(c8[m] >> 2)), len(k6) - 1)      # (each one's 4 m cube)
                P.append(np.array(cell.block_origin(j)) + _flat(c8[m]) * CUBE); R8.append(r8[m]); R6.append(r6[o6[at]])
        if P:
            P, R8, R6 = np.concatenate(P), np.concatenate(R8), np.concatenate(R6)
            step = max(1, len(P) // SEAT_MAX)
            P, R8, R6 = P[::step], R8[::step], R6[::step]
            with np.errstate(invalid="ignore"):
                g = np.stack([old(P[:, 0] + a * CUBE, P[:, 2] + b * CUBE) for a, b in ((0.5, 0.5), (0.05, 0.05), (0.95, 0.05), (0.05, 0.95), (0.95, 0.95))], 1)
                d = P[:, 1] - g[:, 0]
                m = np.isfinite(g).all(1) & (g.max(1) - g.min(1) < FLAT) & (np.abs(d) < 3.0)
            d, R8, R6 = d[m], R8[m], R6[m]
            if len(d) >= SEAT_MIN:
                o = np.argsort(d)
                ds = d[o]
                hi = np.searchsorted(ds, ds + CUBE, "right")
                j = int(np.argmax(hi - np.arange(len(ds))))      # (the band a cube high that holds the most)
                seat = float(ds[j] - (CUBE - (ds[hi[j] - 1] - ds[j])) / 2 - 1e-4)      # (set about what it holds)
                w = o[j:hi[j]]
                flat6 = (_f6(R6[w], 0) == 4) & (_f6(R6[w], b16) == 4)
                leaf = _mode_rows(R8[w[flat6]] if flat6.any() else R8[w])
                mid = np.zeros(18, np.uint8)
                mid[[2, 8]] = 1      # (fields 0 and 16 = 4: floor alone)
                out = {"seat": seat, "n": int(len(d)), "share": float(len(w)) / len(d), "leaf": leaf, "big": _mode_rows(R6[w[flat6]] if flat6.any() else R6[w]),
                       "mid": mid, "mark": int(rec_marks(leaf[None])[0]) if bits[2] == MARKS else NONE, "room": kind[2]}
    with _lock: _facts[key] = out
    return out


def _made_leaves(origin, cols, old, change, seat):
    """the smallest cubes made on the ground of the 4 m columns `cols` (`_col` keys): int64 (m, 3), as `_flat` counts them from the block
    corner `origin`: one over each smallest column of their own parts, its bottom the first whole metre (every cube's corner is one) over
    ground + seat"""
    if cols is None or not len(cols): return np.zeros((0, 3), np.int64)
    tx, tz = (cols >> 16) - 32768, (cols & 0xFFFF) - 32768
    q = np.arange(STEP)
    lx = (tx[:, None, None] * STEP + q[None, :, None]).repeat(STEP, 2).ravel()
    lz = (tz[:, None, None] * STEP + q[None, None, :]).repeat(STEP, 1).ravel()
    own = _core(np.stack([lx, np.full(len(lx), MARGIN), lz], 1))      # (not the copies past a block's side: that metre is the next block's)
    lx, lz = lx[own], lz[own]
    X, Z = _w(origin[0], lx) + 0.5 * CUBE, _w(origin[2], lz) + 0.5 * CUBE
    with np.errstate(invalid="ignore"): g = old(X, Z) + np.nan_to_num(change(X, Z))
    ok = np.isfinite(g)
    iy = _c(origin[1], (np.floor(g[ok] + seat) + 1.5) * CUBE)
    out = np.stack([lx[ok], iy, lz[ok]], 1)
    return out[(out >= 0).all(1)]


def _rooms(rec, at, new, cubes, recs):
    """the room number (8 bits at `at`) of each made smallest cube `new` (records `rec`, changed in place): that of the nearest of the cubes
    there already (`cubes`, `recs`), found per 4 m cube made"""
    if not len(new) or not len(cubes): return
    big = _rows(new >> 2)
    lo, hi = big.min(0) * STEP - 32, big.max(0) * STEP + 36
    m = ((cubes >= lo) & (cubes <= hi)).all(1)      # (those about the made ones; none there: any)
    C, room = (cubes[m], _f8(recs[m], at)) if m.any() else (cubes, _f8(recs, at))
    C, mid = _flat(C), _flat(big * STEP) + 1.5      # (in metres: across a block's side too)
    best = np.zeros(len(big), np.int64)
    for i in range(0, len(big), 256):
        best[i:i + 256] = ((C[None, :, :] - mid[i:i + 256, None, :]) ** 2).sum(2).argmin(1)
    r = room[best][np.searchsorted(_key(big), _key(new >> 2))].astype(np.int64)
    for i in range(8): rec[:, at + i] = (r >> i) & 1


# A SAFE BOX FILLED WHERE THERE IS NO TERRAIN (2026-12-01: in Inside the Deku Tree, the Forest Temple, Bottom of the Well and Gerudo Training
# Ground a Safe Box got no cubes: `made_facts` reads its floor cube against the terrain, and those maps have none, or their files of these
# records have none to read it from). A dungeon's cubes, read from its files (tasks/GROUND.md 20): a 227-bit smallest record (fields at the
# bits of the program's table 0x3ee8840: Intersect 0, InWater 6, IsWaterSurface 7, DungeonRoomId 8, OnGroundRoomArea 16, GlobalWindFlow 17,
# IntersectForAir 113, SixDirMaterials 119, buffer 215, IntersectWater 221), a 155-bit 4 m record and an 18-bit 2 m one. On every floor cube of
# the game's (fields 0 and 16 = 4, 19 = 0) Intersect, IntersectForAir, buffer and IntersectWater are one value in every dungeon; the room, the
# 96 wind bits and the six materials change from place to place (the wind is all but one of a kind per cube: 3,667 kinds in the Deku Tree's
# 3,798 floor cubes), so no one record is "the" floor cube. A filled cube takes, whole, the records of the game's floor cube nearest it (per 4 m
# cube, as `_rooms` finds a room): its smallest record (room, wind and materials included) and its 4 m record; the 2 m record says floor
# alone, as made cubes' do (the commonest 2 m record over the game's floor cubes in every dungeon). Only dry floor cubes are taken (InWater and
# IsWaterSurface 0, and a 4 m cube saying floor alone with no water face: a design decision, 2026-12-01, so a fill never says "water" where the
# game's own cubes have none). A filled cube's records are so field for field one of the game's own floor cubes'. Where the fill reaches past
# the set's cells (a file's blocks are its whole grid: Inside the Deku Tree's 2 x 2 x 2 of 250 m, -250 to 250 m every way) it is left out: the
# game's tools sized each grid to its map, and whether the game reads a grid grown past that is not known, so none is grown (`fill_out`).
FLOOR_WATER = {227: (6, 7), 249: (6, 7), 219: (6,)}      # (bits of a smallest record that say water: InWater, IsWaterSurface (219: field 7 is WaterMat_))
BIG_WATER = {155: (30, 149), 164: (30, 158)}            # (of a 4 m record: IsWaterSurface, and where IntersectWater starts)
_MID = np.zeros(18, np.uint8)
_MID[[2, 8]] = 1                                        # (a 2 m record saying floor alone: fields 0 and 16 = 4, as `made_facts`' "mid")


def _floor_src(rec, big, bits):
    """bool per smallest cube of the game's (records `rec`, the records of their 4 m cubes `big`): one a Safe Box's fill may take its records
    from (above); None where the records are not of a kind the program's table has"""
    kind, b16 = KINDS.get(bits[DEPTH]), BIGS.get(bits[6])
    if kind is None or b16 is None or bits[7] != 18 or bits[DEPTH] not in FLOOR_WATER or bits[6] not in BIG_WATER: return None
    m = (_f6(rec, 0) == 4) & (_f6(rec, kind[0]) == 4) & (_f6(rec, kind[1]) == 0)
    for b in FLOOR_WATER[bits[DEPTH]]: m &= rec[:, b] == 0
    if bits[DEPTH] == MARKS: m &= rec[:, OUT] == 0      # (outdoors: inside the play area)
    s, w = BIG_WATER[bits[6]]
    return m & (_f6(big, 0) == 4) & (_f6(big, b16) == 4) & (big[:, s] == 0) & (_f6(big, w) == 0)


def floor_any(game, area, set_, bits):
    """bool: the set's own cells of record sizes `bits` have a floor cube a Safe Box's fill may take its records from (`_floor_src`). Read once
    per set (for the editor's cubes, `moved`: the build reads the cells it writes)"""
    key = (game.folder, area, set_, bytes(bits), "floor")
    with _lock:
        if key in _facts: return _facts[key]
    out = False
    if re.fullmatch(r"\w+", area or "") and re.fullmatch(r"\w+", set_ or ""):
        root = game.path("Phive/VolumeStats/%s" % area)
        for p in sorted(glob.glob(os.path.join(root, set_ + ".bpvsts.zs")) + glob.glob(os.path.join(root, set_ + "_X*_Z*.bpvsts.zs"))):
            if out or "_presence_" in os.path.basename(p) or os.path.getsize(p) < 2000: continue
            d = game.read("Phive/VolumeStats/%s/%s" % (area, os.path.basename(p)))[0]
            if bytes(d[0x34:0x37]) != bytes(bits): continue
            for parts in read(d).blocks:
                if not parts: continue
                (c8, r8), (c6, r6) = parts[DEPTH], parts[6]
                k6 = _key(c6)
                o6 = np.argsort(k6)
                core = _core(c8)
                m = _floor_src(r8[core], r6[o6[np.minimum(np.searchsorted(k6[o6], _key(c8[core] >> 2)), len(k6) - 1)]], {6: bits[0], 7: bits[1], DEPTH: bits[2]})
                if m is None: break
                if m.any(): out = True; break
    with _lock: _facts[key] = out
    return out


def _nearest_floor(cubes, new):
    """for each smallest cube `new`, the index of the one of `cubes` (both as `_flat` counts them) nearest the middle of its 4 m cube (per
    4 m cube, as `_rooms`), and the farthest of those distances (m)"""
    big = _rows(new >> 2)
    C, M = _flat(cubes).astype(np.float64), _flat(big * STEP).astype(np.float64) + 1.5      # (in metres: across a block's side too)
    cc = (C * C).sum(1)
    best, dist = np.zeros(len(big), np.int64), np.zeros(len(big))
    step = max(1, 4000000 // max(len(C), 1))      # (a bounded matrix at a time)
    for i in range(0, len(big), step):
        m = M[i:i + step]
        d = cc[None, :] - 2.0 * (m @ C.T)
        j = d.argmin(1)
        best[i:i + step], dist[i:i + step] = j, d[np.arange(len(j)), j] + (m * m).sum(1)
    return best[np.searchsorted(_key(big), _key(new >> 2))], float(np.sqrt(max(dist.max(), 0.0))) if len(dist) else 0.0


def settle(origin, leaves, old, change, gone=None, lay=None, rows=None, far=None, inside=None, paint=None, area=None, safe=None, made=None):
    """the build's whole rule on cubes (a set's, or a cell's; `leaves` as `plan` takes them): ground cubes follow the ground (`plan`), those on
    removed pieces come down (`gone`, `Gone.fall`), and new ground gets cubes where none lies on it (`lay`: [(x, z, r)] circles, world metres,
    where the level shaped it; above). -> (big, inv (`plan`), src: per 4 m cube after, the one it is or is a copy of; dst int64 (m, 3): where
    it is, in 4 m cubes from `origin`; how int8: 0 as it was, 1 followed the ground, 2 came down, 3 laid). `rows`: 4 m cubes high the
    cells are (what ends over them goes). `far` (a list): 1 is put in it when columns to lay in had none to lay from within NEAR that sits
    within PHASE, 2 when none within REACH (the build reads to REACH then, or all of the cells: ground.voxels). `inside(x, z)`: which 4 m
    columns (from `origin`) the cells have: cubes are laid in those alone. `area`: the cells' `PlayArea` (where their records are known):
    cubes are copied only from inside it, but for columns with none within REACH (from any of the game's ground columns then: a copy's marks
    are its new place's, `PlayArea.after`).
    `safe`: the level's Safe Boxes' outlines (x, z, yaw, half width, half length; world m, `_reach`): every column of ground in them with no
    cube lying on it gets cubes, as new ground does (oot/bounds.py).
    `made` (a dict, `made_facts`): no column is copied for new ground: the columns that get cubes are put in it as "cols" (`_col` keys), for
    cubes made on the ground there (`_made_leaves`; above)"""
    big, inv, k = plan(origin, leaves, old, change)
    n = len(big)
    fell = onto = np.zeros(n, bool)
    if gone is not None:
        k, fell, onto = gone.fall(origin, leaves, big, inv, k, old, change)
        k, fell = gone.shed(origin, leaves, big, inv, k, fell, old)
        if area is not None: area.opened = _rows(_cols4(big[fell][:, [0, 2]]))      # (the columns the removed pieces opened: `PlayArea`)
    side = STEP * CUBE
    out = k != LOST
    cp_src, cp_dst, cp_k = np.zeros(0, np.int64), np.zeros((0, 3), np.int64), np.zeros(0, np.int64)
    down = fell & onto & out
    cand = np.zeros(0, np.int64)
    if n and (lay or safe or (fell & (onto | ~out)).any()):
        ckey = _col(big[:, 0], big[:, 2])
        # (the columns to lay cubes in: where cubes came down onto the ground or went with a removed piece, and the level's circles)
        cand = [np.unique(ckey[down | (fell & ~out)])]
        for x, z, r in lay or ():
            (i0, i1), (j0, j1) = _range4(origin[0], x - r, x + r), _range4(origin[2], z - r, z + r)
            if i1 < i0 or j1 < j0: continue
            I, J = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
            ring = (_mid4(origin[0], I) - x) ** 2 + (_mid4(origin[2], J) - z) ** 2 < r * r
            cand.append(_col(I[ring], J[ring]))
        for g in safe or ():      # (a Safe Box: each column whose middle it holds, as a circle above. Not the edge's others: their cubes past the
            # outline would say "outside", next to inside ones; a column's neighbours are 4 m away, well within the game's 8 m)
            if not _shape_ok(g): continue
            x0, x1, z0, z1 = _reach(g)
            (i0, i1), (j0, j1) = _range4(origin[0], x0, x1), _range4(origin[2], z0, z1)
            if i1 < i0 or j1 < j0: continue
            I, J = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
            m = _covers(g, _mid4(origin[0], I), _mid4(origin[2], J))
            cand.append(_col(I[m], J[m]))
        cand = np.unique(np.concatenate(cand))
        if inside is not None: cand = cand[inside((cand >> 16) - 32768, (cand & 0xFFFF) - 32768)]
    if len(cand):
        tx, tz = (cand >> 16) - 32768, (cand & 0xFFFF) - 32768
        MX, MZ = _mid4(origin[0], tx), _mid4(origin[2], tz)
        dy = np.nan_to_num(change(MX, MZ))
        with np.errstate(invalid="ignore"): gt = old(MX, MZ) + dy
        # (each cube's lowest middle over the new ground after it moved, in the columns asked about)
        low = np.full(n, STEP, np.int64)
        np.minimum.at(low, inv, leaves[:, 1] - STEP * big[inv, 1])
        at = np.minimum(np.searchsorted(cand, ckey), len(cand) - 1)
        inc = cand[at] == ckey
        with np.errstate(invalid="ignore", over="ignore"):
            ya = _w(origin[1], big[:, 1] * STEP + low) + k * side + 0.5 * CUBE - gt[at]      # (in metres: `_land`)
        # (a column's cubes on the game's ground, those that followed it and those it left where they were (a change under GIVE + a cube), sit
        # k cubes - its change off how they sat: more than PHASE off, they may be laid anew where a copy sits nearer, as where cubes came down
        # onto the ground)
        gnd = out & ~fell & inc
        m = (gnd & (k == 0))[inv]
        gnd &= k != 0
        if m.any():
            x, y, z = (_w(origin[i], leaves[m, i]) + 0.5 * CUBE for i in range(3))
            with np.errstate(invalid="ignore"): gnd[inv[m][np.abs(y - old(x, z)) <= ON]] = True
        own = np.full(len(cand), np.inf)
        own[at[gnd]] = np.abs(k[gnd] * side - dy[at[gnd]])
        swap = down | (gnd & (own > PHASE)[at])
        # (a column where a cube that stays, follows or came down onto a kept piece lies on the new ground gets none)
        with np.errstate(invalid="ignore"): lies = out & ~swap & inc & (ya >= -ON) & (ya <= side + ON)
        covered = np.zeros(len(cand), bool)
        covered[at[lies]] = True
        tgt = np.nonzero(~covered & np.isfinite(gt))[0]
        laid, cps = [], []
        if made is not None:      # (cubes are made on the ground there, each seated by the set's own rule: nearer than any copy)
            made["cols"] = cand[tgt]
            laid.append(cand[tgt])
            tgt = tgt[:0]
        for reach in (NEAR, REACH, FAR):      # (the columns laid from: looked for near first; farther only for those with none near)
            if not len(tgt): break
            if far is not None and reach != NEAR: far.append(1 if reach == REACH else 2)
            if reach == FAR:      # (none within REACH: of the game's ground columns, inside the play area or not, a few a square)
                tm, sx, sz, gs, grd = _templates(origin, leaves, big, inv, ckey, fell, old)
                th = _thin(sx, sz, gs, side)
                tm, sx, sz, gs = tm[th], sx[th], sz[th], gs[th]
            else:
                R = int(np.ceil(reach / side))
                bx, bz = big[inv, 0], big[inv, 2]
                w = (bx >= tx[tgt].min() - R) & (bx <= tx[tgt].max() + R) & (bz >= tz[tgt].min() - R) & (bz <= tz[tgt].max() + R)
                tm, sx, sz, gs, grd = _templates(origin, leaves[w], big, inv[w], ckey, fell, old, None if area is None else area.may_copy()[w])
            best, off = _fit(tx[tgt], tz[tgt], gt[tgt], sx, sz, gs, side, reach, origin)
            off = np.abs(off)
            fits = (best >= 0) & ((off <= PHASE) | (reach == FAR))      # (farther only for those with none within PHASE; the last takes the best)
            ok = fits & (off < own[tgt])      # (cubes on the ground are laid anew only where the copy sits nearer)
            t, bst = tgt[ok], best[ok]
            tgt = tgt[~fits]
            gi = np.nonzero(grd)[0]
            gi = gi[np.argsort(ckey[gi], kind="stable")]
            a0, a1 = np.searchsorted(ckey[gi], tm[bst], "left"), np.searchsorted(ckey[gi], tm[bst], "right")
            m = a1 - a0
            rep_ = np.repeat(np.arange(len(t)), m)
            src_ = gi[np.repeat(a0, m) + np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m)]
            kc = np.ceil((gt[t] - gs[bst] - GIVE) / side).astype(np.int64)[rep_]
            cps.append((src_, np.stack([tx[t][rep_], big[src_, 1] + kc, tz[t][rep_]], 1), kc))
            laid.append(cand[t])
        if cps:
            cp_src, cp_dst, cp_k = (np.concatenate([c[i] for c in cps]) for i in range(3))
        laid = np.concatenate(laid) if laid else np.zeros(0, np.int64)
        # (where cubes are laid, those they take the place of go; and those that came down onto ground covered already)
        there = np.zeros(len(cand), bool)
        there[np.searchsorted(cand, laid)] = True
        out &= ~(inc & ((swap & there[at]) | (down & covered[at])))
    i = np.nonzero(out)[0]
    src = np.concatenate([i, cp_src])
    dst = np.concatenate([np.stack([big[i, 0], big[i, 1] + k[i], big[i, 2]], 1), cp_dst]).astype(np.int64)
    how = np.concatenate([np.where(k[i] == 0, 0, np.where(fell[i], 2, 1)), np.full(len(cp_src), 3)]).astype(np.int8)
    rank = np.concatenate([np.where(k[i] == 0, 1, np.where(fell[i], 3, 0)), np.full(len(cp_src), 2)])
    mag = np.abs(np.concatenate([k[i], cp_k]))
    ok = (dst[:, 1] >= 0) & (dst[:, 1] < (rows if rows is not None else 1 << 20))
    src, dst, how, rank, mag = src[ok], dst[ok], how[ok], rank[ok], mag[ok]
    keep = _first(_lands(big, src, dst), rank, mag)
    if paint: return (big, inv) + _paint(origin, leaves, big, inv, src[keep], dst[keep], how[keep], paint, old, rows, inside, fell, area)
    return big, inv, src[keep], dst[keep], how[keep]


def _expand(of, coords, src, dst, big, lv, entry=False):
    """the cubes of tree level `lv` after `settle`: (index of each in `coords`, its place after, in cubes of that level; with `entry`, the
    index into src / dst it came by too). `of`: each one's 4 m cube (an index into `big`)"""
    cnt = np.bincount(of, minlength=len(big))
    order = np.argsort(of, kind="stable")
    m = cnt[src]
    f = np.repeat(np.arange(len(src)), m)
    idx = order[np.repeat((np.cumsum(cnt) - cnt)[src], m) + np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m)]
    if entry: return idx, coords[idx] + ((dst - big[src])[f] << (lv - 6)), f
    return idx, coords[idx] + ((dst - big[src])[f] << (lv - 6))


_RANK = np.array([1, 0, 3, 2, 4], np.int64)      # (by an entry's how: `settle`'s rank of the one that keeps a place; painted ones last)


def _after(origin, L, big, inv, src, dst, how):
    """the smallest cubes after `settle`'s answer (src, dst, how; L as it takes them): (idx: the cube of L each is, c: where it lies, as
    `_flat` counts them, f: its entry), in the answer's order. Each lands by its metres (`_land`: one laid onto a copy past a block's side
    goes, as does one past the lowest block). Where cubes of two entries land in one 4 m cube, those of the entry `settle` keeps in a place
    (`_first`) keep it: that is one entry but where a 4 m cube went up or down across a block's side, where it lands half in each of two
    (the blocks' 4 m cubes are 2 m apart) and takes the place of what was in each"""
    idx, c, f = _expand(inv, L, src, dst, big, DEPTH, True)
    if not len(f): return idx, c, f
    c, ok = _land(origin, L, idx, c, dst[f] - big[src[f]])
    ok &= (c >= 0).all(1) & (c < 1 << _BITS).all(1)
    idx, c, f = idx[ok], c[ok], f[ok]
    rm = _RANK[how[f]] * (1 << 40) + np.abs(dst[f, 1] - big[src[f], 1])
    cell = _key(c >> 2)
    o = np.lexsort((f, rm, cell))
    cs = cell[o]
    head = np.r_[True, cs[1:] != cs[:-1]] if len(o) else np.zeros(0, bool)
    o = o[rm[o] == rm[o][head][np.cumsum(head) - 1]]
    o = np.sort(o[np.unique(_key(c[o]), return_index=True)[1]])      # (and one cube in one place: the first)
    return idx[o], c[o], f[o]


def _copies(F, block_of=None):
    """the game's tools' copies of smallest cubes F (int64 (n, 3), as `_flat` counts them) past the blocks' sides (module doc): (i: the cube
    each copies, c: where it lies in the block it is a copy in). A cube within MARGIN of its block's side is copied into the next block on
    that side, across an edge or a corner into each next to it there; the copy's place is the same metre, 6 numbers on (`_flat`).
    `block_of(own, there)`: bool per copy (int64 (m, 3) block numbers): it is made (the game's: only in a block of the same file)"""
    r = F & (SPAN - 1)
    lo_, hi_ = r < 2 * MARGIN, r >= SPAN - 2 * MARGIN
    I = np.nonzero((lo_ | hi_).any(1))[0]
    out_i, out_c = [np.zeros(0, np.int64)], [np.zeros((0, 3), np.int64)]
    if not len(I): return out_i[0], out_c[0]
    lo_, hi_, FI = lo_[I], hi_[I], F[I]
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                d = (dx, dy, dz)
                if d == (0, 0, 0): continue
                m = np.ones(len(I), bool)
                for a, da in enumerate(d):
                    if da: m &= lo_[:, a] if da < 0 else hi_[:, a]
                if not m.any(): continue
                c = FI[m] + (SPAN - int(BLOCK)) * np.array(d, np.int64)
                i = I[m]
                if block_of is not None:
                    k = block_of(FI[m] >> DEPTH, c >> DEPTH)
                    i, c = i[k], c[k]
                out_i.append(i); out_c.append(c)
    return np.concatenate(out_i), np.concatenate(out_c)


def shifted(origin, rows, leaves, old, change, gone=None, lay=None):
    """the smallest cubes of a cell after `settle`: positions only, for a view of it"""
    big, inv, src, dst, how = settle(origin, leaves, old, change, gone, lay, rows)
    if len(src) == len(big) and not how.any(): return leaves
    return _after(origin, leaves, big, inv, src, dst, how)[1]


def settle_cells(cells, old, change, gone=None, lay=None, far=None, paint=None, grow=None, safe=None, wall=None, made=None, liquid=None, floor=None):
    """`liquid`: the set's liquid boxes, which a filled Safe Box keeps out of (`_dry`). `floor`: with no `made`, the Safe Boxes (as `safe`'s) a
    set fills with the game's own floor cubes of these cells (`_floor_src`, `_nearest_floor`: a map with no terrain, a file the game swaps in by a
    flag); it fills only those, and lays no cubes on their ground ("fill_kind": no fill, as the records are not of a kind the program's table
    has). `settle` on cells of one set together, as `read` took them apart (a column's cubes may be laid from a neighbour's; their records must be
    the same size: oot/ground.py voxels). -> ([the cell changed, or None where it is as it was], {"moved", "fell", "laid", "lost", "painted"}
    in 4 m cubes and {"marked": smallest cubes whose play-area marks changed, "outside": smallest columns with cubes of the level's ground
    (moved, came down, laid or painted) out of the play area far enough for the abyss, "outside_at": [x, y, z] m of one of them or None,
    "kinds": copied smallest cubes given the material of the game's ground where they lie}, the box [x0, y0,
    z0, x1, y1, z1] m of the cubes that changed place, or None). `far`, `safe`: as `settle`'s. `grow`, `wall`: what the play area grows
    over (`PlayArea`). `made` (`made_facts` of these cells' set, or None): new ground gets cubes made on it, not copied columns ("laid"
    counts their 4 m cubes).
    The rules work on the blocks' own parts alone (`_core`). A block that changes is written again from its smallest cubes: its own, and the
    copies of the next blocks' of the same file past its sides, as the game's tools made them (module doc: all 434,061 of the game's are,
    and none of another file's), so a block next to one that changed is written again too where its copies change. Its 2 m and 4 m cubes are
    those its smallest cubes are in, each with the record of the one its first smallest cube came from (as a 4 m cube that moves takes its
    record and its 2 m cubes' with it); a 2 m cube of copies alone has the record of the 2 m cube it copies, as all 804,396 of the game's
    have; a 4 m cube of copies alone keeps its own record where it was there, else takes the one of the 4 m cube its first copy is in (the
    blocks' 4 m cubes are 2 m apart, and how the game's tools made those records is not known: 94% of the game's are one of a next block's)"""
    o = np.min(np.array([c.origin for c in cells], np.int64), 0)
    C, R, blk = {lv: [] for lv in LEVELS}, {lv: [] for lv in LEVELS}, {}
    known = cells[0].bits[DEPTH] == MARKS and cells[0].bits[6] == 164      # (the play area's marks and the materials are known in these records)
    MK = []
    top = 0
    for ci, cell in enumerate(cells):
        nx, ny, nz = cell.dims
        b0 = np.array(cell.origin, np.int64) - o
        if np.any(b0 % int(BLOCK)) or cell.bits != cells[0].bits: raise ValueError("a set's cells are not on one grid, or their records differ")
        b0 //= int(BLOCK)
        top = max(top, int(b0[1]) + ny)
        for j, parts in enumerate(cell.blocks):
            bb = b0 + (j // (ny * nz), j // nz % ny, j % nz)
            blk[tuple(bb.tolist())] = (ci, j)
            if not parts: continue
            for lv in LEVELS:
                C[lv].append(parts[lv][0].astype(np.int64) + bb * (1 << lv)); R[lv].append(parts[lv][1])
            if known: MK.append(rec_marks(parts[DEPTH][1]))
    none = [None] * len(cells), {}, None
    if not C[DEPTH] and not lay and not paint and not safe and not floor: return none
    C[DEPTH] = np.concatenate(C[DEPTH]) if C[DEPTH] else np.zeros((0, 3), np.int64)
    own8 = _core(C[DEPTH])
    L = C[DEPTH][own8]      # (the blocks' own smallest cubes: the rules' alone)
    origin = tuple(float(v) for v in o)
    have = np.unique([(b[0] << 32) | b[2] for b in blk])      # (the cells' columns of blocks)
    inside = lambda x, z: np.isin(((x >> 6) << 32) | (z >> 6), have)
    area = None
    if known:
        MK = (np.concatenate(MK) if MK else np.zeros(0, np.uint8))[own8]
        area = PlayArea(origin, L, MK, grow, wall, _files_by({b: v[0] for b, v in blk.items()}))
    md = dict(made) if made else None
    big, inv, src, dst, how = settle(origin, L, old, change, gone, lay, top << 6, far, inside, paint, area, safe, md)
    bl = np.array(list(blk), np.int64).reshape(-1, 3)
    keys = np.sort(_key(bl)) if len(bl) else np.zeros(0, np.int64)
    exists = lambda c: (keys[np.minimum(np.searchsorted(keys, _key(c >> DEPTH)), len(keys) - 1)] == _key(c >> DEPTH)) if len(keys) else np.zeros(len(c), bool)
    N8 = _made_leaves(origin, md.get("cols"), old, change, md["seat"]) if md else np.zeros((0, 3), np.int64)
    if len(N8): N8 = N8[exists(N8)]
    # (a Safe Box with its height is filled with the set's floor cubes, spaced as the game's ground search needs: `_fill`. Only where a cell
    # is; none without the set's floor records)
    fills = [g for g in (floor if floor is not None and not md else safe) or () if len(g) == 7]
    F8, fill = np.zeros((0, 3), np.int64), {"filled": 0, "fill_over": [], "fill_none": False, "fill_kind": False}
    fsrc = None      # (no `made`: the game's own floor cubes of these cells the fill takes its records from, indices into L; `_floor_src`)
    if fills and not md and floor is not None:
        R6_, C6_ = (np.concatenate(R[6]), np.concatenate(C[6])) if R[6] else (np.zeros((0, cells[0].bits[6]), np.uint8), np.zeros((0, 3), np.int64))
        o6_ = np.argsort(_key(C6_))
        at_ = o6_[np.minimum(np.searchsorted(_key(C6_)[o6_], _key(L >> 2)), max(len(o6_) - 1, 0))] if len(o6_) else np.zeros(0, np.int64)
        fm = _floor_src(np.concatenate(R[DEPTH])[own8] if R[DEPTH] else np.zeros((0, cells[0].bits[DEPTH]), np.uint8), R6_[at_], cells[0].bits)
        fsrc = None if fm is None else np.nonzero(fm)[0]
    if fills and (md or (fsrc is not None and len(fsrc))):
        F8 = _fill(origin, fills, fill["fill_over"], liquid)
        if len(F8): F8 = F8[exists(F8)]      # (only where a cell is: the set's grid is not grown, `fill_past`)
        if len(F8) and len(N8): F8 = F8[~np.isin(_key(F8), _key(N8))]
    elif fills:
        fill["fill_none"] = True
        fill["fill_kind"] = not md and floor is not None and fsrc is None
        if fsrc is not None and far is not None: far.append(2)      # (none in the blocks taken apart: the build reads the whole cells)
    n = len(big)
    if len(src) == n and not how.any() and not len(N8) and not len(F8) and not (area is not None and area.flips().any()):
        if not (fill["fill_over"] or fill["fill_none"]): return none
        return none[0], {"moved": 0, "fell": 0, "laid": 0, "lost": 0, "painted": 0, "marked": 0, "outside": 0, "outside_at": None, "kinds": 0, **fill}, None
    # (the other levels' cubes and every record are joined only for cells something changes in: a variant cell is often untouched)
    C.update({lv: np.concatenate(v) if v else np.zeros((0, 3), np.int64) for lv, v in C.items() if lv != DEPTH})
    R = {lv: np.concatenate(v) if v else np.zeros((0, cells[0].bits[lv]), np.uint8) for lv, v in R.items()}
    RL = R[DEPTH][own8]
    still = np.zeros(n, bool)
    still[src[how == 0]] = True
    idx8, c8, e8 = _after(origin, L, big, inv, src, dst, how)
    m = exists(c8)      # (past every cell: goes)
    idx8, c8, e8 = idx8[m], c8[m], e8[m]
    rec8 = RL[idx8]
    # (each smallest cube's 4 m and 2 m cube it came from: a row of R[6], R[7]; made cubes' the made records, after them)
    srt = {lv: np.argsort(_key(C[lv]), kind="stable") for lv in (6, 7)}
    up = lambda lv, c: srt[lv][np.searchsorted(_key(C[lv])[srt[lv]], _key(c >> (DEPTH - lv)))]
    P6, P7 = up(6, L[idx8]), up(7, L[idx8])
    T6, T7 = R[6], R[7]
    if md: T6, T7 = np.concatenate([R[6], md["big"][None]]), np.concatenate([R[7], md["mid"][None]])
    cp8, ch8, m0 = how[e8] >= 3, how[e8] != 0, MK[idx8] if area is not None else None
    made6 = 0
    if len(N8):      # (the cubes made on new ground, where none is already: above)
        N8 = N8[~np.isin(_key(N8), _key(c8))]
        r8 = np.repeat(md["leaf"][None], len(N8), 0)
        if md["room"] is not None: _rooms(r8, md["room"], N8, c8, rec8)
        made6 = len(_rows(N8 >> 2))
        c8, rec8 = np.concatenate([c8, N8]), np.concatenate([rec8, r8])
        P6, P7 = np.r_[P6, np.full(len(N8), len(R[6]))], np.r_[P7, np.full(len(N8), len(R[7]))]
        cp8, ch8 = np.r_[cp8, np.ones(len(N8), bool)], np.r_[ch8, np.ones(len(N8), bool)]
        if m0 is not None: m0 = np.r_[m0, np.full(len(N8), md["mark"], np.uint8)]
    nF = 0
    if len(F8):      # (a filled Safe Box's floor cubes, where none is (a cube of the game's, moved, laid or made stays))
        F8 = F8[~np.isin(_key(F8), _key(c8))]
        nF = len(F8)
        if md:
            r8, p6 = np.repeat(md["leaf"][None], nF, 0), np.full(nF, len(R[6]))
            if md["room"] is not None: _rooms(r8, md["room"], F8, c8, rec8)
        else:      # (each 4 m cube's: the records of the nearest of the game's own floor cubes, whole, `_floor_src`)
            at, reach = _nearest_floor(L[fsrc], F8) if nF else (np.zeros(0, np.int64), 0.0)
            r8, p6 = RL[fsrc][at], up(6, L[fsrc])[at]
            T7 = np.concatenate([R[7], _MID[None]])
            if far is not None and reach > NEAR: far.append(1 if reach <= REACH else 2)      # (a nearer one may lie in blocks not taken apart)
        c8, rec8 = np.concatenate([c8, F8]), np.concatenate([rec8, r8])
        P6, P7 = np.r_[P6, p6], np.r_[P7, np.full(nF, len(R[7]))]
        cp8, ch8 = np.r_[cp8, np.zeros(nF, bool)], np.r_[ch8, np.ones(nF, bool)]      # (not copies: no ground's material to take)
        if m0 is not None: m0 = np.r_[m0, np.full(nF, md["mark"], np.uint8) if md else rec_marks(r8).astype(np.uint8)]
        fill["filled"] = int(nF)
    extra, marks = np.zeros((0, 3), np.int64), {"marked": 0, "outside": 0, "outside_at": None, "kinds": 0}
    kk = ks = bc = None
    if area is not None:      # (the play area's marks: `PlayArea`)
        chg = _rows(np.concatenate([big[~still][:, [0, 2]], dst[how != 0][:, [0, 2]], c8[ch8][:, [0, 2]] >> 2]))
        mk = area.after(c8, m0, cp8 | (np.arange(len(c8)) >= len(c8) - nF), chg)
        d = np.nonzero(mk != m0)[0]
        if len(d):
            _put_marks(rec8, d, mk[d])
            extra = c8[d] >> DEPTH
            marks["marked"] = int(len(d))
        # (a copy's material is the game's ground's where it lies: `_ground_kinds`. Copies of stone lay on 13,700 of the flattened Colossus's sand
        # columns: the height they land at matters more in choosing what to copy, `_fit`. Not from cubes that went with a removed piece or
        # came down from one: their floor was the piece's, a cliff's stone over the sand)
        cp = np.nonzero(cp8)[0]
        if len(cp):
            bc = _rows(c8[cp][:, [0, 2]] >> 2)
            stay = np.zeros(n, bool)
            stay[src[how <= 1]] = True
            lk = stay[inv]
            kk, ks = _ground_kinds(origin, L[lk], RL[lk], old, bc)
            at = np.searchsorted(bc[:, 0] * 65536 + bc[:, 1], (c8[cp, 0] >> 2) * 65536 + (c8[cp, 2] >> 2))
            nk = _put_kinds(rec8, cp, DEPTH, kk[at], ks[at])
            if nk: extra = np.concatenate([extra, c8[cp] >> DEPTH])
            marks["kinds"] = nk
        bad = (mk >= DEADLY) & ch8
        if bad.any():
            P = _w(np.array(origin), c8[bad]) + 0.5 * CUBE
            j = int(np.argmin(((P - np.median(P, 0)) ** 2).sum(1)))
            marks["outside"] = int(len(np.unique(c8[bad][:, 0] * 65536 + c8[bad][:, 2])))      # (smallest columns)
            marks["outside_at"] = [round(float(v), 1) for v in P[j]]
    touched = _rows(np.concatenate([big[~still] >> 6, c8[ch8] >> DEPTH, extra]))
    # (the copies past the blocks' sides: of every block's own cubes after, in the next blocks of its file. A block next to one that changed
    # is written again where its copies differ from what it holds. Copies of a block not taken apart are kept as they are: it did not change)
    bl = np.array(list(blk), np.int64).reshape(-1, 3)
    bk_, bo = _key(bl), np.argsort(_key(bl))
    bfile = np.array([blk[b][0] for b in blk], np.int64)
    def file_of(b):
        k = _key(b)
        at = np.minimum(np.searchsorted(bk_[bo], k), max(len(bo) - 1, 0))
        return np.where(bk_[bo][at] == k, bfile[bo][at], -1) if len(bo) else np.full(len(b), -1)
    rawk = _key(np.array([b for b, (ci, j) in blk.items() if cells[ci].raw[j] is not None], np.int64).reshape(-1, 3))
    ci_, cc = _copies(c8, lambda a, b: (file_of(a) == file_of(b)) & (file_of(b) >= 0))
    M0, MR0 = C[DEPTH][~own8], R[DEPTH][~own8]
    r0 = M0 & (SPAN - 1)
    kept0 = np.isin(_key((M0 >> DEPTH) + (r0 >= SPAN - MARGIN) - (r0 < MARGIN)), rawk)      # (copies of a block not taken apart)
    tk, cb, mb = _key(touched), _key(cc >> DEPTH), _key(M0 >> DEPTH)
    near = np.zeros((0, 3), np.int64)
    if len(touched):      # (the blocks next to one that changed, of the same file: where its copies are or were)
        r0s = (M0 >> DEPTH) + (r0 >= SPAN - MARGIN) - (r0 < MARGIN)
        near = _rows(np.concatenate([cc[np.isin(_key(c8[ci_] >> DEPTH), tk)] >> DEPTH, M0[np.isin(_key(r0s), tk)] >> DEPTH]))
        near = near[~np.isin(_key(near), tk)]
    redo = []
    for b in near.tolist():
        k = _key(np.array([b], np.int64))[0]
        a, z = np.nonzero(cb == k)[0], np.nonzero((mb == k) & ~kept0)[0]
        if len(a) != len(z): redo.append(b); continue
        oa, oz = np.argsort(_key(cc[a])), np.argsort(_key(M0[z]))
        if not (np.array_equal(cc[a][oa], M0[z][oz]) and np.array_equal(rec8[ci_[a]][oa], MR0[z][oz])): redo.append(b)
    if redo: touched = _rows(np.concatenate([touched, np.array(redo, np.int64)]))
    # (each block written again: its own smallest cubes and the copies, then the 2 m and 4 m cubes they are in)
    tk = _key(touched)
    w8, wc, wk = np.isin(_key(c8 >> DEPTH), tk), np.isin(cb, tk), np.isin(mb, tk) & kept0
    A8 = np.concatenate([c8[w8], cc[wc], M0[wk]])
    AR = np.concatenate([rec8[w8], rec8[ci_[wc]], MR0[wk]])
    ownA = np.r_[np.ones(int(w8.sum()), bool), np.zeros(int(wc.sum() + wk.sum()), bool)]
    PA = {6: np.r_[P6[w8], P6[ci_[wc]], up(6, M0[wk])], 7: np.r_[P7[w8], P7[ci_[wc]], up(7, M0[wk])]}
    cpA = np.r_[cp8[w8], cp8[ci_[wc]], np.zeros(int(wk.sum()), bool)]
    colA = np.concatenate([c8[w8], c8[ci_[wc]], M0[wk]])[:, [0, 2]] >> 2      # (the 4 m column each came from: its material, `_ground_kinds`)
    prt = {DEPTH: (A8, AR)}
    k6 = _key(C[6])
    o6 = np.argsort(k6)
    for lv, T in ((7, T7), (6, T6)):
        cl = A8 >> (DEPTH - lv)
        kl = _key(cl)
        o_ = np.lexsort((np.arange(len(cl)), ~ownA, kl))      # (a cube's first own smallest cube, else its first copy)
        first = o_[np.r_[True, kl[o_][1:] != kl[o_][:-1]]] if len(o_) else o_
        cells_, rec = cl[first], T[PA[lv][first]]
        if lv == 6:
            fresh = np.ones(len(first), bool)
            alone = np.nonzero(~ownA[first])[0]
            if len(alone) and len(o6):      # (a 4 m cube of copies alone keeps its own record where it was there)
                at = np.minimum(np.searchsorted(k6[o6], _key(cells_[alone])), len(o6) - 1)
                was = k6[o6][at] == _key(cells_[alone])
                rec[alone[was]] = R[6][o6[at[was]]]
                fresh[alone[was]] = False
            c6p = np.nonzero(cpA[first] & fresh)[0]
            if kk is not None and len(c6p):      # (a copied 4 m cube takes the material of the ground it came to, as its smallest)
                q = colA[first[c6p]]
                at6 = np.minimum(np.searchsorted(bc[:, 0] * 65536 + bc[:, 1], q[:, 0] * 65536 + q[:, 1]), len(bc) - 1)
                _put_kinds(rec, c6p, 6, kk[at6], ks[at6])
        prt[lv] = (cells_, rec)
    moved_to = _key(c8[ch8] >> DEPTH)
    news = {}
    for lv, (c, rec) in prt.items():
        bk = _key(c >> lv)
        order = np.argsort(bk, kind="stable")
        bk, c, rec = bk[order], c[order], rec[order]
        for bb in touched.tolist():
            if tuple(bb) not in blk: continue
            ci, j = blk[tuple(bb)]
            key = _key(np.array([bb], np.int64))[0]
            if cells[ci].raw[j] is not None:
                if lv == DEPTH and np.isin(key, moved_to): raise ValueError("a cube moved into a block that was not taken apart")
                continue      # (its copies alone would change: the game never reads them, and oot/ground.py takes 48 m round apart)
            a0, a1 = np.searchsorted(bk, key, "left"), np.searchsorted(bk, key, "right")
            news.setdefault((ci, j), {})[lv] = ((c[a0:a1] - np.array(bb, np.int64) * (1 << lv)).astype(np.int32), rec[a0:a1])
    out = [None] * len(cells)
    for (ci, j), p_ in news.items():
        if out[ci] is None:      # (its blocks the level did not reach are written as they were read)
            c = cells[ci]
            out[ci] = Cell(c.head, list(c.blocks), c.tail, [r if r is not None or (ci, i) in news else c.own[i] for i, r in enumerate(c.raw)], c.own)
        out[ci].blocks[j] = p_ if len(p_[DEPTH][0]) else None
    box = None
    if ch8.any():      # (where the cubes that changed place are: the game's box of its cubes grows to them, oot/ground.py voxels)
        P = _w(np.array(origin), c8[ch8])
        box = [float(v) for v in P.min(0)] + [float(v) for v in P.max(0)]      # (the highest cube's corner, not its far side: so the game's box is, in 72 of its 78 sets)
    kept = np.unique(e8)      # (the entries with a cube after)
    hk = how[kept]
    return out, {"moved": int((hk == 1).sum()), "fell": int((hk == 2).sum()), "laid": int((hk == 3).sum()) + made6,
                 "lost": int(n - len(np.unique(src[kept][hk < 3]))), "painted": int((hk == 4).sum()), **marks, **fill}, box


def follow(cell, old, change, gone=None, lay=None):
    """(the cell after `settle`, or None when nothing in it changes; {"moved", "fell", "laid", "lost"} in 4 m cubes)"""
    out, n, _box = settle_cells([cell], old, change, gone, lay)
    return out[0], n




# ------------------------------------------------------------------------------------------------- for the editor: where the cubes are
CHUNK = 64          # (cubes: the editor draws the sheet near the camera in squares of 64 x 64 columns, 62.5 m; `moved`'s laid cubes too)


def cubes(d, facts=False):
    """the smallest cubes of a cell, without their records (the node tables alone): (origin, dims, [(block number, coords int32 (n, 3))]).
    `facts`: each block's entry has their marks after the coords (`_blob_marks`: NONE where the records are not known)"""
    d = bytes(d)
    if d[:5] != b"Phive": raise ValueError("not a voxel file")
    origin, dims = struct.unpack_from("<3i", d, 0x14), struct.unpack_from("<3I", d, 0x20)
    o, out = 0x40, []
    for b in range(dims[0] * dims[1] * dims[2]):
        end = o + 4 + struct.unpack_from("<I", d, o)[0]; o += 4
        coords = np.zeros((1, 3), np.int32)
        for _ in range(DEPTH):
            n = struct.unpack_from("<I", d, o)[0]
            t = np.frombuffer(d, "<u4", n, o + 4); o += 4 + 4 * n
            node, child = np.nonzero((((t & 0xff)[:, None] >> np.arange(8)) & 1).astype(bool))
            coords = coords[node] * 2
            coords[:, 0] += child & 1; coords[:, 1] += (child >> 1) & 1; coords[:, 2] += (child >> 2) & 1
        if o != end: raise ValueError("a block's node tables do not add up")
        for lv in range(DEPTH):
            n = struct.unpack_from("<I", d, o)[0]
            if facts and lv == DEPTH - 1 and len(coords): fa = _blob_marks(d[o + 4:o + 4 + n], len(coords), d[0x36])
            o += 4 + n
        if len(coords): out.append((b, coords) + ((fa,) if facts else ()))
    return origin, dims, out


_lock = threading.Lock()
_sheets = {}        # (game folder, area, set) -> the answer's bytes (the game's files do not change)
_sheet_marks = {}   # (game folder, area, set) -> the marks of the answer's cubes (`PlayArea`)
_walls = {}         # (game folder, area, set) -> `edge_walls`


def _box(game, set_):
    """the set's voxel box (Game/VolumeStatsAABB/<set>: where the game's cubes may lie, its playable part) as [x0, y0, z0, x1, y1, z1] m, or None"""
    rel = "Game/VolumeStatsAABB/%s.game__VolumeStatsAABB.bgyml" % set_
    if not re.fullmatch(r"\w+", set_ or "") or not os.path.exists(game.path(rel)): return None
    from . import byml
    p = byml.read(game.read(rel)[0])[1]
    lo, hi = p.get("Min") or {}, p.get("Max") or {}
    return [round(float(d.get(k, 0.0)), 3) for d in (lo, hi) for k in "XYZ"]


def sheet(game, area, set_):
    """GET /api/voxels: the set's cubes as the game reads them (the blocks' own parts: `_core`). u32 length of a JSON header, the header
    {"count", "cube" (m), "span", "block" (m), "margin" (cubes), "base" [x, y, z] (m: the set's lowest block's own corner), "chunk" (cubes),
    "box" (`_box`), "marks": 1}, padded to 4, then int16 x y z per cube, counted as the game's blocks count them (`_flat`): span a block from
    base, each block's tree starting margin cubes before its own part, so a cube's low corner is base + (n + (block - span) * floor(n / span)
    - margin) * cube. Cubes of one square of `chunk` lie together (squares in order of x then z; a block is span / chunk squares a side).
    Then a byte per cube: its play-area mark, out * 16 + field (`PlayArea`; 255 not known; `sheet_marks`). The set's own files only, not the
    variants a flag swaps in (`_presence_`)."""
    key = (game.folder, area, set_)
    with _lock:
        if key in _sheets: return _sheets[key]
    cells = []
    if re.fullmatch(r"\w+", area or "") and re.fullmatch(r"\w+", set_ or ""):
        root = game.path("Phive/VolumeStats/%s" % area)
        for p in sorted(glob.glob(os.path.join(root, set_ + ".bpvsts.zs")) + glob.glob(os.path.join(root, set_ + "_X*_Z*.bpvsts.zs"))):
            if "_presence_" in os.path.basename(p) or os.path.getsize(p) < 2000: continue          # (under 2,000 bytes: an empty cell)
            origin, dims, blocks = cubes(game.read("Phive/VolumeStats/%s/%s" % (area, os.path.basename(p)))[0], True)
            for b, c, mk in blocks:
                lo = (origin[0] + BLOCK * (b // (dims[1] * dims[2])), origin[1] + BLOCK * (b // dims[2] % dims[1]), origin[2] + BLOCK * (b % dims[2]))
                own = _core(c)      # (not the copies past its sides: the game never reads them)
                cells.append((lo, c[own], mk[own]))
    if cells:
        base = [min(c[0][k] for c in cells) for k in range(3)]
        if any((lo[k] - base[k]) % BLOCK for lo, _c_, _m in cells for k in range(3)): raise ValueError("the set's cells are not on one grid")
        n = np.concatenate([c + (np.rint((np.array(lo) - base) / BLOCK).astype(np.int32) * SPAN) for lo, c, _m in cells])
        o = np.lexsort((n[:, 2] // CHUNK, n[:, 0] // CHUNK))
        n, mk = n[o], np.concatenate([c[2] for c in cells])[o]
        if len(n) and n.max() > 32767: raise ValueError("the sheet is wider than the answer can say")
    else:
        base, n, mk = [0.0, 0.0, 0.0], np.zeros((0, 3), np.int32), np.zeros(0, np.uint8)
    head = json.dumps({"count": int(len(n)), "cube": CUBE, "span": SPAN, "block": BLOCK, "margin": MARGIN, "base": [float(v) for v in base],
                       "chunk": CHUNK, "box": _box(game, set_), "marks": 1}).encode()
    head += b" " * (-(4 + len(head)) % 4)
    body = struct.pack("<I", len(head)) + head + n.astype("<i2").tobytes() + mk.astype(np.uint8).tobytes()
    with _lock: _sheets[key], _sheet_marks[key] = body, mk
    return body


def sheet_marks(game, area, set_):
    """each cube of `sheet`: its play-area mark (NONE where not known)"""
    sheet(game, area, set_)
    with _lock: return _sheet_marks[(game.folder, area, set_)]


def _arrays(b):
    """(cubes int16 (n, 3), header) of an answer of `sheet`"""
    n = struct.unpack_from("<I", b, 0)[0]
    head = json.loads(b[4:4 + n])
    return np.frombuffer(b, "<i2", head["count"] * 3, 4 + n).reshape(-1, 3), head


def _scene_pos(game, area, set_, scene):
    """the set's TerrainScenePosition when its ground is that terrain scene (oot/ground.py scene_sets), else None"""
    if not re.fullmatch(r"\w+", scene or ""): return None
    from . import ground
    for s, a, pos in ground.scene_sets(game, scene):
        if s == set_ and a == area: return pos
    return None


def _squares(n):
    """the answer's squares in order: (first cube, x, z) of each run of cubes in one square of CHUNK x CHUNK columns"""
    sx, sz = n[:, 0].astype(np.int64) // CHUNK, n[:, 2].astype(np.int64) // CHUNK
    start = np.nonzero(np.r_[True, (sx[1:] != sx[:-1]) | (sz[1:] != sz[:-1])])[0] if len(n) else np.zeros(0, np.int64)
    return start, sx[start], sz[start]


_facts = {}         # (game folder, area, set, scene) -> the answer's bytes


def ground_facts(game, area, set_, scene):
    """GET /api/voxels/ground: what never changes in moving the set's cubes with a level's ground by the build's rule (`plan`), so the editor can
    move them itself on every brush step (web/js/voxelmove.js) and draw what Play will write. u32 length of a JSON header {"count", "squares",
    "scene", "pos", "step", "give", "side"}, padded to 8, then per cube (the order of `sheet`) a byte: 1 when its 4 m cube lies on the game's
    ground (one of its smallest cubes within ON of it: it follows the ground), padded to 8; then per square of the answer, its 16 x 16 columns of
    4 m cubes (x major), float64: the game's ground at each column's middle in the scene's own metres (nan where none; flatten stamps need it)"""
    key = (game.folder, area, set_, scene)
    with _lock:
        if key in _facts: return _facts[key]
    n, head = _arrays(sheet(game, area, set_))
    start, sx, sz = _squares(n)
    per = CHUNK // STEP
    flags, mids = np.zeros(len(n), np.uint8), np.full((len(start), per * per), np.nan)
    pos = _scene_pos(game, area, set_, scene) if len(n) else None
    if pos is not None:
        from . import ground
        base, c = head["base"], n.astype(np.int64)
        X, Y, Z = (_w(base[i], c[:, i]) + 0.5 * CUBE for i in range(3))
        with np.errstate(invalid="ignore"): on = np.abs(Y - (ground.old_ground(game, scene, X - pos[0], Z - pos[2]) + pos[1])) <= ON
        keys, inv = np.unique(_key(c >> 2), return_inverse=True)
        f = np.zeros(len(keys), bool)
        f[inv[on]] = True
        flags = f[inv].astype(np.uint8)
        side, i = STEP * CUBE, np.arange(per)
        BX = (sx[:, None, None] * per + i[None, :, None]).repeat(per, 2)        # (square, column x, column z)
        BZ = (sz[:, None, None] * per + i[None, None, :]).repeat(per, 1)
        mids = ground.old_ground(game, scene, (_mid4(base[0], BX) - pos[0]).ravel(), (_mid4(base[2], BZ) - pos[2]).ravel()).reshape(len(start), -1)
    hd = json.dumps({"count": int(len(n)), "squares": int(len(start)), "scene": scene if pos is not None else None, "pos": list(pos) if pos is not None else None,
                     "step": STEP, "give": GIVE, "side": STEP * CUBE}).encode()
    hd += b" " * (-(4 + len(hd)) % 8)
    fb = flags.tobytes() + b"\0" * (-len(flags) % 8)
    body = struct.pack("<I", len(hd)) + hd + fb + mids.astype("<f8").tobytes()
    with _lock: _facts[key] = body
    return body


_grids = {}         # (game folder, area, set) -> [(origin, dims, the bits of its records)] of the set's own cells, the empty ones too


def _grid(game, area, set_):
    key = (game.folder, area, set_)
    with _lock:
        if key in _grids: return _grids[key]
    from . import ground
    out = []
    for rel in ground.voxel_files(game, area, set_, empty=True):
        if "_presence_" in rel: continue
        d = game.read(rel)[0]
        out.append((struct.unpack_from("<3i", d, 0x14), struct.unpack_from("<3I", d, 0x20), bytes(d[0x34:0x37])))
    with _lock: _grids[key] = out
    return out


_GONE = {}      # (the last few `Gone`s the editor asked with: its removed pieces change far less often than its stamps)


def _gone(game, area, set_, hashes):
    key = (game.path(""), area, set_, tuple(sorted(int(h) for h in hashes)))
    g = _GONE.pop(key, None) or Gone(game, area, set_, key[3])
    _GONE[key] = g
    while len(_GONE) > 3: _GONE.pop(next(iter(_GONE)))
    return g


_liq = {}       # (game folder, area, set) -> the game's own liquid box records in the set's cells (they do not change)


def game_liquids(game, area, set_, gone=(), sheets=()):
    """the liquid box records of the set's cells as the game has them (oot/lavabox.py), less those of lava sheets in `gone` (Hashes the level
    removed or moved), and a box by the game's rule for each sheet in `sheets` [(translate, rotate, scale)] the level places (oot/lavabox.py
    record). For the editor's cubes (`moved`): the build takes them from its own cells (oot/lavabox.py liquid)"""
    from . import lavabox
    key = (game.folder, area, set_)
    with _lock: recs = _liq.get(key)
    if recs is None:
        recs = []
        base = "Phive/StaticCompoundBody/%s/" % area
        folder = game.path(base)
        if re.fullmatch(r"\w+", area or "") and re.fullmatch(r"\w+", set_ or "") and os.path.isdir(folder):
            for fn in sorted(os.listdir(folder)):
                if not (fn.startswith(set_ + "_X") or fn.startswith(set_ + ".")): continue
                try: recs += lavabox.boxes(game.read(base + fn)[0])[1]
                except (OSError, ValueError, KeyError, struct.error): continue
        with _lock: _liq[key] = recs
    g = {int(h) for h in gone or ()}
    out = [r for r in recs if not (r[15] and int(r[15]) in g)]
    for t, r, s in sheets or ():
        try: out.append(lavabox.record(0, t, r, s))
        except (TypeError, ValueError, IndexError): continue
    return out


def moved(game, area, set_, scene, stamps, gone=(), paint=None, painted=None, marks=None, grow=None, safe=None, liquid=None):
    """the set's cubes after a level's stamps for `scene` and the game's pieces it removed or moved (`gone`, their Hashes), by the build's own
    rule (`settle`): (y int16 per cube of `sheet`: its height after, in cubes from the base, -32768 where it went; laid int16 (m, 3): the cubes
    laid, x y z from the base as `sheet`, square by square of CHUNK columns as `sheet` lists its own; how uint8 per cube of `sheet`: 0 as it
    was, 1 followed the ground, 2 came down). One rule for all the set's cells at once: a cube moves only up or down its own column, and one is
    laid only where a cell is (tests/test_voxels.py checks it is the build's cells, cube for cube). For the editor (POST /api/voxels/moved).
    `marks` (a list): (each cube of `sheet`'s play-area mark after, each laid cube's; `PlayArea`, NONE where not known) is put in it. `grow`:
    the level removed the map's edge wall (the play area grows over where removed pieces opened too); None: whether `gone` has one of the
    set's (`edge_walls`). `safe`: the level's Safe Boxes in this set (`settle`); `liquid`: the set's liquid box records, which the fill keeps
    out of (`_dry`; None: the game's own in the set's cells, `game_liquids`)"""
    n, head = _arrays(sheet(game, area, set_))
    smk = sheet_marks(game, area, set_)
    y = n[:, 1].astype(np.int32)
    hw = np.zeros(len(n), np.uint8)
    sm, lm = smk.copy(), []
    if marks is not None: marks.append(None)
    def ans(r, lmk=None):
        if marks is not None: marks[-1] = (sm, lmk if lmk is not None else np.full(len(r[1]), NONE, np.uint8))
        return r
    none = y.astype(np.int16), np.zeros((0, 3), np.int16), hw
    pos = _scene_pos(game, area, set_, scene)
    g = _gone(game, area, set_, gone) if gone and len(n) else None
    if g is not None and g.box is None: g = None
    safe = [tuple(float(v) for v in b) for b in safe or () if _shape_ok(b)]
    if not len(n) or (g is None and not paint and not safe and (pos is None or not stamps)): return ans(none)
    from . import ground
    if pos is None:      # (the stamps are not this set's ground: only the removed pieces count, over the set's own ground)
        t = ground.terrain_of(game, set_)
        scene, pos, stamps = (t[0], t[1], []) if t else (None, None, [])
    st = ground.capped(game, scene, stamps) if stamps else []
    old, change = ground._voxel_ground(game, scene, st, pos)
    lay = [(s[0] + pos[0], s[1] + pos[2], s[2]) for s in st]
    if grow is None: grow = bool(set(int(h) for h in gone or ()) & edge_walls(game, area, set_))
    gc = lay + [(float(d[1]), float(d[3]), float(d[4])) for d in paint or () if len(d) == 5 and int(d[0]) == 1] + safe      # (`grows`)
    leaves = n.astype(np.int64)
    laid, flags, any_ = [], [], False
    for bits in sorted({c[2] for c in _grid(game, area, set_)}):      # (as the build: the cells whose records are one size together)
        cells = [c for c in _grid(game, area, set_) if c[2] == bits]
        o = np.min(np.array([c[0] for c in cells], np.int64), 0)      # (from the lowest cell corner)
        origin = tuple(float(v) for v in o)
        sh = np.rint((np.array(head["base"]) - o) / BLOCK).astype(np.int64) * SPAN      # (the sheet's numbers from that corner's block)
        lo = (np.array([c[0] for c in cells], np.int64) - o) // int(BLOCK)      # (each cell's blocks)
        hi = lo + np.array([c[1] for c in cells], np.int64)
        fo = _files_by({(int(a_[0]) + i, int(a_[1]) + j, int(a_[2]) + k): ci for ci, (a_, b_) in enumerate(zip(lo, hi))
                        for i in range(b_[0] - a_[0]) for j in range(b_[1] - a_[1]) for k in range(b_[2] - a_[2])})      # (each block's cell)
        where = lambda c: fo(c) >= 0      # (bool: in one of the cells' blocks)
        mine = where(leaves + sh)
        if not mine.any() and not lay and not paint and not safe: continue
        have = np.unique([((x + i) << 32) | (z + j) for (x, _, z), (nx, _, nz) in zip(lo, [c[1] for c in cells]) for i in range(nx) for j in range(nz)])
        top = int(max(h[1] for h in hi)) << 6
        L = leaves[mine] + sh
        far = []
        pa = PlayArea(origin, L, smk[mine], gc, grow, fo) if bits[2] == MARKS else None
        md = made_facts(game, area, set_, bytes(bits), old) if scene is not None else None
        md = dict(md) if md else None
        big, inv, src, dst, how = settle(origin, L, old, change, g, lay, top, far,
                                         lambda x, z: np.isin(((x >> 6) << 32) | (z >> 6), have), paint, pa, safe, md)
        N8 = _made_leaves(origin, md.get("cols"), old, change, md["seat"]) if md else np.zeros((0, 3), np.int64)
        if len(N8): N8 = N8[where(N8)]      # (made on new ground: as the build, `settle_cells`)
        F8 = np.zeros((0, 3), np.int64)      # (a filled Safe Box's floor cubes: as the build, `settle_cells`; with no `made`, from the game's own floor cubes)
        if any(len(g_) == 7 for g_ in safe) and (md or floor_any(game, area, set_, bits)):
            if liquid is None: liquid = game_liquids(game, area, set_, gone)
            F8 = _fill(origin, [g_ for g_ in safe if len(g_) == 7], None, liquid)
            if len(F8): F8 = F8[where(F8)]
            if len(F8) and len(N8): F8 = F8[~np.isin(_key(F8), _key(N8))]
        if len(src) == len(big) and not how.any() and not len(N8) and not len(F8) and not (pa is not None and pa.flips().any()): continue
        any_ = True
        # (every smallest cube after, as the build puts them: `_after`, one laid only where a cell is)
        idx, c8, e8 = _after(origin, L, big, inv, src, dst, how)
        m_ = where(c8)
        idx, c8, e8 = idx[m_], c8[m_], e8[m_]
        he = how[e8]
        own = he < 3
        rows_ = np.nonzero(mine)[0]
        yy = np.full(len(L), -32768, np.int64)
        yy[idx[own]] = c8[own, 1] - sh[1]
        y[mine] = yy
        hb = np.zeros(len(L), np.uint8)
        hb[idx[own]] = he[own]
        hw[mine] = hb
        if len(N8): N8 = N8[~np.isin(_key(N8), _key(c8))]
        if len(F8): F8 = F8[~np.isin(_key(F8), _key(np.concatenate([c8, N8])))]
        lays = [np.nonzero(he == 3)[0], np.nonzero(he == 4)[0]]      # (laid by the rule; painted: `painted` gets a 1 for each of these)
        for h_, w_ in zip((3, 4), lays):
            laid.append(c8[w_] - sh); flags.append(np.full(len(w_), h_ == 4, np.uint8))
        laid.append(N8 - sh); flags.append(np.zeros(len(N8), np.uint8))
        laid.append(F8 - sh); flags.append(np.zeros(len(F8), np.uint8))
        if pa is not None:      # (the play area's marks, as the build writes them: settle_cells)
            F = np.concatenate([c8, N8, F8])
            m0 = np.r_[smk[mine][idx], np.full(len(N8) + len(F8), md["mark"] if md else NONE, np.uint8)].astype(np.uint8)
            still = np.zeros(len(big), bool)
            still[src[how == 0]] = True
            ch = np.r_[he != 0, np.ones(len(N8) + len(F8), bool)]
            chg = _rows(np.concatenate([big[~still][:, [0, 2]], dst[how != 0][:, [0, 2]], F[ch][:, [0, 2]] >> 2]))
            cp = np.r_[he >= 3, np.ones(len(N8), bool), np.ones(len(F8), bool)]      # (copies, made and filled: as the build)
            mk = pa.after(F, m0, cp, chg)
            sm[rows_[idx[own]]] = mk[:len(c8)][own]
            lm.extend([mk[:len(c8)][lays[0]], mk[:len(c8)][lays[1]], mk[len(c8):len(c8) + len(N8)], mk[len(c8) + len(N8):]])
        else: lm.extend(np.full(len(w_), NONE, np.uint8) for w_ in (lays[0], lays[1], N8, F8))
    if not any_: return ans(none)
    laid = np.concatenate(laid) if laid else np.zeros((0, 3), np.int64)
    fl = np.concatenate(flags) if flags else np.zeros(0, np.uint8)
    o_ = np.lexsort((laid[:, 2] >> 6, laid[:, 0] >> 6))      # (square by square of CHUNK columns, as the sheet)
    laid = laid[o_]
    if painted is not None: painted.append(fl[o_])
    lmk = (np.concatenate(lm) if lm else np.zeros(0, np.uint8))[o_]
    return ans((y.astype(np.int16), laid.astype(np.int16), hw), lmk)


def routes(ApiError, game):
    def facts(q, body):
        try: return 200, ground_facts(game, q.get("area", ""), q.get("set", ""), q.get("scene", ""))
        except (OSError, ValueError) as e: raise ApiError(500, "voxels-unreadable", "%s: %s" % (type(e).__name__, e))

    def check(q, body):
        b = body if isinstance(body, dict) else {}
        st = b.get("stamps")
        if not isinstance(st, list) or not all(isinstance(x, list) and len(x) in (4, 5, 7, 9) and all(isinstance(v, (int, float)) for v in x) for x in st):
            raise ApiError(400, "voxels-stamps", "stamps: a list of the level's stamps")
        area, set_, scene = str(b.get("area", "")), str(b.get("set", "")), str(b.get("scene", ""))
        gone = b.get("gone") or []
        paint = b.get("paint") or []
        pr = paint_problems({"x/y": paint})
        if pr: raise ApiError(400, "voxels-paint", pr[0].replace("cubes x/y: ", "paint: "))
        if not isinstance(gone, list) or not all(isinstance(h, (int, str)) and str(h).isdigit() for h in gone) or len(gone) > 100000:
            raise ApiError(400, "voxels-gone", "gone: the Hashes (numbers) of the game's objects the level removed or moved")
        safe = b.get("safe") or []
        if (not isinstance(safe, list) or len(safe) > 1000 or not all(isinstance(x, list) and len(x) in (5, 7) and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                                                                        for v in x) and _shape_ok(x) for x in safe)):
            raise ApiError(400, "voxels-safe", "safe: the Safe Boxes, [x, z, turn, half width, half length] or with [..., y, half height] each")
        sheets = b.get("sheets") or []      # (the lava sheets the level places in the set: their boxes, which a Safe Box's fill keeps out of: `_dry`)
        if (not isinstance(sheets, list) or len(sheets) > 1000 or not all(isinstance(x, list) and len(x) == 9 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and abs(float(v)) < 1e6 for v in x) for x in sheets)):
            raise ApiError(400, "voxels-sheets", "sheets: the level's lava sheets, [x, y, z, rotate x, y, z, scale x, y, z] each")
        try:
            from . import ground
            cap = ground.capped(game, scene, st) if _scene_pos(game, area, set_, scene) is not None else [tuple(map(float, s)) for s in st]
            pf, mk = [], []
            liq = game_liquids(game, area, set_, [int(h) for h in gone], [(x[0:3], x[3:6], x[6:9]) for x in sheets]) if safe else None
            y, laid, how = moved(game, area, set_, scene, cap, [int(h) for h in gone], paint, pf, mk, liquid=liq, safe=[tuple(min(abs(float(v)), 2000.0) if i in (3, 4, 6) else float(v)
                                                                                                                  for i, v in enumerate(x)) for x in safe])
            fl = pf[0] if pf else np.zeros(len(laid), np.uint8)
            sm, lm = mk[0]
            hd = json.dumps({"stamps": [list(s) for s in cap], "count": int(len(y)), "laid": int(len(laid)), "painted": 1, "marks": 1}).encode()      # (the stamps as the build takes them: a hard stamp's hardness capped, as the editor draws)
            hd += b" " * (-(4 + len(hd)) % 2)
            # (after each sheet cube's how: a byte per laid cube, 1 where it was painted by hand; then the play-area mark of each sheet cube
            # after, and of each laid cube: `PlayArea`)
            return 200, (struct.pack("<I", len(hd)) + hd + y.astype("<i2").tobytes() + laid.astype("<i2").tobytes() + how.astype(np.uint8).tobytes()
                         + fl.astype(np.uint8).tobytes() + sm.astype(np.uint8).tobytes() + lm.astype(np.uint8).tobytes())
        except (OSError, ValueError) as e: raise ApiError(500, "voxels-unreadable", "%s: %s" % (type(e).__name__, e))

    def get(q, body):
        try:
            b = sheet(game, q.get("area", ""), q.get("set", ""))
            if q.get("count"): return 200, {"count": json.loads(b[4:4 + struct.unpack_from("<I", b, 0)[0]])["count"]}      # (the list's number: no cubes sent)
            return 200, b
        except (OSError, ValueError) as e: raise ApiError(500, "voxels-unreadable", "%s: %s" % (type(e).__name__, e))
    return {("GET", "/api/voxels"): get, ("GET", "/api/voxels/ground"): facts, ("POST", "/api/voxels/moved"): check}

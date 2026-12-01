"""YOUR GROUND IN THE ENEMIES' WALK MAP (a design decision, 2026-11-17: enemies placed in new
spaces must work, everywhere, by one general fix; tasks/RESEARCH.md 19 "Enemies on new ground").

WHY. An enemy moves on its area's walk map (nav mesh), `Phive/NavMesh/<area>.Nin_Ounce_NVN2.bphnm.zs`, made by the game's makers ahead of time. Ground
the user builds is not on it, so enemies there misbehave: the Iron Knuckle's moves are held to the map (`IsLimitMoveOnNavMesh`), and its battle graph only
swings when the map has a clear line to Link (`QueryPathfindingCheckLineOfSight`, Enemy_IronKnuckle_LandBattle.actionseq). A moving map of its own (the
Shadow Temple ferry's way, oot/navfloor.py's first try) did nothing in the game (tested in the game, 2026-11-17).

WHAT THIS DOES: the build writes the area's walk map again with the user's ground IN it, as if the makers had baked it:
- every SOLID piece the build places in the set (its solid copy, oot/solid.py: `Builder.clones`, or baked as the game's still scenery, oot/stillbake.py: `Builder.still`) gives the up-facing triangles of its own collision mesh
  (oot/cut.py solid_of: the Physical shape, in the piece's frame), turned, sized and placed as the placement is; a triangle is walkable when it slopes
  less than SLOPE, and any part of it with something of the built pieces over it within HEADROOM is cut away (walkable());
- every ENEMY FLOOR box (kit `sw_enemy_floor`, the game's invisible NavMeshDummyBox, never placed itself) gives a flat rectangle at its top: the way to
  mark walkable ground the pieces can't give (a piece with no readable collision, a bridge of several pieces, a spot to make sure of);
- points of ours that meet from above at a small step (JOIN_Y) are one, and an edge of ours with a corner of ours on it is split there (_mend), so
  the bits of our ground link up;
- the new faces are added AFTER the game's own (every old face, edge and number keeps its place), joined to each other where they share an edge and
  to the game's faces where an edge of theirs lies along a border edge of the game's (the new side is split there so the two meet end to end);
- a group of new faces not joined to the game's map is a cluster of its own (the map's coarse route graph); a group joined to it is in the cluster of
  the face it meets;
- the map's face search tree (a binary tree of 6-byte nodes over every face, oot/navmesh.py) is built again for all faces, and its boxes made to hold
  them;
- written whole, in place of the game's file, for that set only.

READ AND CHECKED FROM THE FILES (2026-11-17): oot/navmesh.py writes 74 of the game's 77 area maps back byte for byte (not DeadHandStage,
PhantomGanonStage, SageRoom: another tree type); the tree as decoded holds every one of Kokiri Forest's 9,683 faces in its leaf's box. Every face of the
game's maps: flags 4 on its edges, no user edges, face data (0, 0) mostly. The game's faces wind clockwise seen from above.
NOT SEEN WORKING IN THE GAME: in two quiet boots with the map the Iron Knuckle never swung, nor walked (tasks/RESEARCH.md 19).
THE GAME'S OWN FACES FOLLOW THE GROUND (2026-11-19; tasks/GROUND.md 14). Where a level shapes the ground or removes a game piece, the map's own
points move: one lying on the ground goes up or down with it, one that lay on a removed piece comes down to the ground under it (`mover`,
`bake`'s `move`). Faces, edges and numbers are as the game's; only heights, the cluster points and the search tree's boxes change. Before, the
map stayed at the old ground: 2.0 to 2.6 m under a test level's new floor in Desert Colossus, on its removed cliffs' tops 7 to 36 m over it, and every enemy
that finds paths (`Component/PathFindingParam`) was gone from it in the game, while the two that do not stayed (seen in testing, 2026-11-19).
NOT DONE YET: ground with no face of the game's at all gets none (a Safe Box on a dungeon's sand); the game's faces under a solid piece are left (an enemy may walk into a wall you built on mapped ground); a piece moved or deleted leaves
its old faces; Hyrule Field Child's tiled map (Phive/StitchedNavMesh) and the three rooms above are not written.
"""
import hashlib
import math
import re

import numpy as np

from . import navmesh

SLOPE = math.cos(math.radians(45))     # (a triangle steeper than this is no floor: its up part of the normal under this)
HEADROOM = 1.8      # (m: a floor with a built piece over it nearer than this is under something: not walkable)
WELD = 0.01         # (m: points this near are one, seen from above, when they are within JOIN_Y in height: our ground's pieces meet there)
COVER = 0.01        # (m: a floor more than this over another covers it; two within this of each other are the same ground)
MIN_AREA = 1e-4     # (m², seen from above: a piece of floor smaller than this is dropped)
JOIN_XZ = 0.05      # (m: an edge of ours this near a border edge of the game's, sideways, runs along it)
JOIN_Y = 0.35       # (m: and this near in height)
NODE_SAFE = 1e-3    # (m: every box of the tree is at least this much bigger than what it holds)
ON_GROUND = 1.0     # (m: a point of the game's map this near the terrain lies on the ground, and goes with it)
ON_PIECE = 1.0      # (m: one this near a removed piece's surface, up or down, lay on that piece)
NAV_DIR = "Phive/NavMesh/"
NAV_EXT = ".Nin_Ounce_NVN2.bphnm.zs"
FACE_DATA = (0, 0)
EDGE_FLAGS = 4


class BakeError(Exception):
    pass


def map_path(set_id):
    """the walk map of a set: KokiriForest/KokiriForest_Adult -> Phive/NavMesh/KokiriForest_Adult..."""
    return NAV_DIR + str(set_id).split("/")[-1] + NAV_EXT


def rot(r):
    from .cut import rot as _rot
    return _rot(r)


def piece_triangles(game, base, translate, rotate, scale):
    """the collision triangles of a placed piece in the area, (n, 3, 3), or None when its collision can't be read"""
    from .cut import solid_of
    tris, _why = solid_of(game, base)
    if tris is None or not len(tris): return None
    s = np.array([float(v) for v in (scale if isinstance(scale, (list, tuple)) else [scale or 1] * 3)], dtype=np.float64) if scale is not None else np.ones(3)
    r = rot([float(v) for v in (rotate or [0, 0, 0])])
    t = np.array([float(v) for v in (translate or [0, 0, 0])], dtype=np.float64)
    return (np.asarray(tris, dtype=np.float64) * s) @ r.T + t


def floor_triangles(translate, yaw, width, length):
    """an Enemy Floor's rectangle (its top at its origin), two triangles, (2, 3, 3)"""
    hx, hz = width / 2, length / 2
    r = rot([0, yaw, 0])
    t = np.array(translate, dtype=np.float64)
    p = np.array([(-hx, 0, -hz), (hx, 0, -hz), (hx, 0, hz), (-hx, 0, hz)], dtype=np.float64) @ r.T + t
    return np.array([[p[0], p[2], p[1]], [p[0], p[3], p[2]]])      # (up-facing as a collision mesh's: the winding is set again later)


def _normals(tris):
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(n, axis=1)
    return n / np.maximum(ln, 1e-12)[:, None], ln / 2


def walkable(tris, blockers, near=None, native=True):
    """the ground of `tris` an enemy can stand on, as triangles (n, 3, 3): the up-facing, not too steep, not tiny ones, with every part of them that has
    something of `blockers` (n, 3, 3) over it within HEADROOM cut away, and where two of them lie on one another (within COVER) only the first kept.
    So a piece made of stacked slabs (a top 4 cm over a wider base, as Land_SacredForest_Prop_A_01 is) gives ONE floor, its top, and the base's rim
    round it: two floors on top of each other would leave an enemy and Link on different ones (the Iron Knuckle's quiet boot, 2026-11-17).
    `near`: Blockers(blockers), made once when one set's pieces are asked one by one (files()). `native` False: the cut in Python (the reference
    oot/navwalk.dll is checked against, tests/test_navmesh.py), as it is when the dll is missing.
    HOW IT STAYS QUICK (2026-11-25): a floor triangle is tried only against the triangles near it (Blockers' grid, not all of the set's), and only
    against those whose corners say they can be in the cut's height range over it (_can_hold); _cut_away passes over a piece clear of the
    triangle's box; the cut runs in native code (native/navwalk.cpp) on every core. Every pair left out is one that cut nothing before, and the
    native cut is the Python one's arithmetic, so the floor is the same to the bit. The all-kit build (tests/test_kit_solid.py: 70,146 floor
    triangles under 379,141 of the pieces' own, 439 pieces) sat here for over 500 s: every floor triangle looked at every triangle of the set,
    and each cut was done in numpy scalars."""
    if not len(tris): return tris
    tris = np.asarray(tris, dtype=np.float64)
    n, area = _normals(tris)
    cand = np.ascontiguousarray(tris[(n[:, 1] >= SLOPE) & (area > 1e-4)])
    if not len(cand): return cand
    over = near if near is not None else Blockers(blockers)
    cut_at, cut_by, on_at, on_by = _pairs(cand, over)
    lib = _native() if native else None
    if lib is not None: return _walk_native(lib, cand, over.tris, cut_at, cut_by, on_at, on_by)
    cut_at, cut_by, on_at, on_by = cut_at.tolist(), cut_by.tolist(), on_at.tolist(), on_by.tolist()
    under = lambda dy: COVER < dy < HEADROOM        # noqa: E731
    same = lambda dy: -COVER <= dy <= COVER         # noqa: E731
    out = []
    for i in range(len(cand)):
        polys = [tuple(map(tuple, cand[i].tolist()))]
        for kk in cut_by[cut_at[i]:cut_at[i + 1]]:
            polys = _cut_away(polys, over.tris[kk].tolist(), under)
            if not polys: break
        if polys:
            for kk in on_by[on_at[i]:on_at[i + 1]]:
                polys = _cut_away(polys, cand[kk].tolist(), same)
                if not polys: break
        for p in polys:
            for j in range(1, len(p) - 1):
                tri = (p[0], p[j], p[j + 1])
                if abs(_signed_area_xz(tri)) > MIN_AREA: out.append(tri)
    return np.array(out, dtype=np.float64).reshape(-1, 3, 3)


def _pairs(cand, over):
    """for each floor triangle of `cand` (n, 3, 3), in order: the triangles of `over` (Blockers) that may be over it from COVER to HEADROOM, and
    the earlier floor triangles that may lie on it within COVER -> (cut_at (n + 1), cut_by, on_at (n + 1), on_by): runs, each sorted"""
    clo, chi = cand.min(1), cand.max(1)
    mine = _Grid(clo, chi)
    nrm = np.cross(cand[:, 1] - cand[:, 0], cand[:, 2] - cand[:, 0])      # (each floor triangle's plane: its up part > 0, it slopes less than SLOPE)
    lo, hi = over.lo, over.hi
    cuts, ons = [], []
    for s in range(0, len(cand), CHUNK):
        e = min(s + CHUNK, len(cand))
        # what is over it: any part of a built piece from COVER to HEADROOM above
        q, k = over.grid.pairs(clo[s:e], chi[s:e])
        q += s
        m = over.flat[k] & (lo[k, 0] < chi[q, 0]) & (hi[k, 0] > clo[q, 0]) & (lo[k, 2] < chi[q, 2]) & (hi[k, 2] > clo[q, 2]) \
            & (hi[k, 1] > clo[q, 1] + COVER) & (lo[k, 1] < chi[q, 1] + HEADROOM)
        q, k = q[m], k[m]
        m = _can_hold(_heights_over(over.tris[k], cand[q, 0], nrm[q]), COVER, HEADROOM)
        cuts.append((q[m], k[m]))
        # what lies on it: an earlier floor triangle within COVER of it (the same ground twice: the first one is kept)
        q, k = mine.pairs(clo[s:e], chi[s:e])
        q += s
        m = (k < q) & (clo[k, 0] < chi[q, 0]) & (chi[k, 0] > clo[q, 0]) & (clo[k, 2] < chi[q, 2]) & (chi[k, 2] > clo[q, 2]) \
            & (chi[k, 1] > clo[q, 1] - COVER) & (clo[k, 1] < chi[q, 1] + COVER)
        q, k = q[m], k[m]
        m = _can_hold(_heights_over(cand[k], cand[q, 0], nrm[q]), -COVER, COVER)
        ons.append((q[m], k[m]))
    at = np.arange(len(cand) + 1)
    out = []
    for got in (cuts, ons):
        q = np.concatenate([g[0] for g in got])
        out += [np.ascontiguousarray(np.searchsorted(q, at), np.int64), np.ascontiguousarray(np.concatenate([g[1] for g in got]), np.int64)]
    return out


_lib = None


def _native():
    """oot/navwalk.dll (native/navwalk.cpp, built by native/build_navwalk.sh): walkable()'s cut, or None when it can't be loaded (the Python one runs)"""
    global _lib
    if _lib is None:
        import ctypes
        import os
        try: lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "navwalk.dll"))
        except OSError:
            _lib = False
            return None
        f64p, i64p, i64, f64 = ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int64), ctypes.c_int64, ctypes.c_double
        lib.nw_walk.restype = ctypes.c_void_p
        lib.nw_walk.argtypes = [f64p, i64, f64p, i64p, i64p, i64p, i64p, f64, f64, f64, ctypes.c_int]
        lib.nw_count.restype = i64
        lib.nw_count.argtypes = [ctypes.c_void_p]
        lib.nw_fetch.argtypes = [ctypes.c_void_p, f64p]
        lib.nw_free.argtypes = [ctypes.c_void_p]
        _lib = lib
    return _lib or None


def _walk_native(lib, cand, blk, cut_at, cut_by, on_at, on_by, threads=0):
    """walkable()'s cut in oot/navwalk.dll, on every core (threads 0) -> (n, 3, 3)"""
    import ctypes
    f64, i64 = ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int64)
    blk = np.ascontiguousarray(blk, np.float64).reshape(-1, 3, 3)
    if not len(blk): blk = np.zeros((1, 3, 3))      # (a pointer to something: no pair points into it)
    if not len(cut_by): cut_by = np.zeros(1, np.int64)
    if not len(on_by): on_by = np.zeros(1, np.int64)
    h = lib.nw_walk(cand.ctypes.data_as(f64), len(cand), blk.ctypes.data_as(f64), cut_at.ctypes.data_as(i64), cut_by.ctypes.data_as(i64),
                    on_at.ctypes.data_as(i64), on_by.ctypes.data_as(i64), COVER, HEADROOM, MIN_AREA, threads)
    try:
        out = np.empty((lib.nw_count(h), 3, 3), np.float64)
        if len(out): lib.nw_fetch(h, out.ctypes.data_as(f64))
    finally:
        lib.nw_free(h)
    return out


CHUNK = 2048        # (floor triangles whose pairs walkable() works out at once: memory stays small)


class Blockers:
    """the built pieces' triangles (n, 3, 3) as walkable() asks them: their boxes, which of them cover anything seen from above, and a grid of their
    boxes. Made once for a set; each of its pieces' floors then asks it (files())."""

    def __init__(self, blockers):
        self.tris = b = np.asarray(blockers, dtype=np.float64).reshape(-1, 3, 3)
        if len(b):
            bn, area = _normals(b)
            self.flat = np.abs(bn[:, 1]) * area > 1e-6      # (a wall seen from above is a line: covers nothing)
            self.lo, self.hi = b.min(1), b.max(1)
        else:
            self.flat, self.lo, self.hi = np.zeros(0, dtype=bool), np.zeros((0, 3)), np.zeros((0, 3))
        self.grid = _Grid(self.lo, self.hi)


class _Grid:
    """boxes (lo, hi: (n, 3)) in square cells seen from above, to find the ones near other boxes without looking at every one. A box goes in the
    finest of its levels where it is over at most BIG cells (each level's cells 8 x the last's): a big piece's long triangles among small ones
    never fill thousands of cells, nor get paired with everything"""
    BIG = 256
    STEP = 8
    ROWS = 4096

    def __init__(self, lo, hi, cell=None):
        self.n = max(len(lo), 1)
        ok = np.isfinite(lo).all(1) & np.isfinite(hi).all(1)
        ext = np.maximum(hi[ok, 0] - lo[ok, 0], hi[ok, 2] - lo[ok, 2])
        c = float(cell) if cell else float(np.clip(2 * np.median(ext), 0.25, 64.0)) if len(ext) else 1.0      # (twice the usual box: most are in one to four cells)
        self.levels = []        # [(cell, keys, ids, x0, z0, boxes)]: each level's cell keys sorted, the box of each, every box's first cell there, its boxes
        left = np.nonzero(ok)[0]
        while len(left):
            x0, z0, x1, z1 = _cells(lo, hi, ok, c)
            nz = z1 - z0 + 1
            cnt = (x1 - x0 + 1) * nz
            fit = cnt[left] <= self.BIG
            if len(self.levels) == 15: fit[:] = True      # (the last level takes the rest: its cells are 8^15 x the first's)
            ids = left[fit]
            k = cnt[ids]
            rep = np.repeat(ids, k)
            off = np.arange(len(rep)) - np.repeat(np.cumsum(k) - k, k)
            key = _cell_key(x0[rep] + off // nz[rep], z0[rep] + off % nz[rep])
            o = np.argsort(key, kind="stable")
            self.levels.append((c, key[o], rep[o], x0, z0, ids))
            left = left[~fit]
            c *= self.STEP

    def pairs(self, lo, hi):
        """(q, k): every box k of the grid in a cell box q of (lo, hi) is over, each pair once, sorted by q and then k. More than meet: the caller
        tests the boxes themselves"""
        ok = np.isfinite(lo).all(1) & np.isfinite(hi).all(1)
        codes = []
        for c, keys, ids, bx0, bz0, boxes in self.levels:
            x0, z0, x1, z1 = _cells(lo, hi, ok, c)
            rows = np.where(ok, x1 - x0 + 1, 0)
            wide = rows > self.ROWS         # (a box asked about over more rows than this: paired with every box of the level, not row by row)
            if wide.any():
                rows = np.where(wide, 0, rows)
                codes.append((np.repeat(np.nonzero(wide)[0], len(boxes)) * self.n + np.tile(boxes, int(wide.sum()))).astype(np.int64))
            qr = np.repeat(np.arange(len(lo)), rows)
            xs = x0[qr] + np.arange(len(qr)) - np.repeat(np.cumsum(rows) - rows, rows)
            a = np.searchsorted(keys, _cell_key(xs, z0[qr]), "left")      # (one row of cells is one run of keys)
            m = np.searchsorted(keys, _cell_key(xs, z1[qr]), "right") - a
            q = np.repeat(qr, m)
            pos = np.repeat(a, m) + np.arange(len(q)) - np.repeat(np.cumsum(m) - m, m)
            k = ids[pos]
            # (a pair is in every cell the two boxes share: kept once, in the first of them)
            x = np.repeat(xs, m)
            first = (x == np.maximum(x0[q], bx0[k])) & (keys[pos] - _cell_key(x, 0) == np.maximum(z0[q], bz0[k]))
            codes.append(q[first].astype(np.int64) * self.n + k[first])
        code = np.sort(np.concatenate(codes)) if codes else np.zeros(0, np.int64)
        return code // self.n, code % self.n


def _cells(lo, hi, ok, c):
    """the cells (x0, z0, x1, z1) of side c each box is over; 0 for a box with a coordinate that is not a number (it meets nothing: `ok` False)"""
    return [np.clip(np.floor(np.where(ok, v, 0) / c), -2 ** 30, 2 ** 30).astype(np.int64) for v in (lo[:, 0], lo[:, 2], hi[:, 0], hi[:, 2])]      # (kept so a key, x x 2^32 + z, is one cell's alone)


def _cell_key(x, z):
    return x * (1 << 32) + z


def _heights_over(b, t0, nrm):
    """how high the corners of triangles b (n, 3, 3) are over the planes of floor triangles (a corner t0 (n, 3) and normal nrm (n, 3) each) -> (n, 3)"""
    return b[:, :, 1] - (t0[:, None, 1] - (nrm[:, None, 0] * (b[:, :, 0] - t0[:, None, 0]) + nrm[:, None, 2] * (b[:, :, 2] - t0[:, None, 2])) / nrm[:, None, 1])


def _can_hold(d, lo, hi):
    """can a triangle with its corners d (n, 3) over a floor's plane be from lo to hi over it anywhere? Over any point under it the height is a blend
    of its corners' (_height_at's, a little outside allowed): when no blend reaches lo to hi, _cut_away cuts nothing with it, so it isn't tried"""
    dmin, dmax = d.min(1), d.max(1)
    eps = 1e-4 + 1e-5 * (dmax - dmin)
    return (dmax >= lo - eps) & (dmin <= hi + eps)


def _cut_away(polys, b, over):
    """the convex polygons `polys` [[(x, y, z)]] with the part under (or on) triangle `b` taken out, seen from above, where `over(height of b - height
    of the polygon)` holds there (asked once, at the middle of the shared part): -> convex polygons"""
    bb = b if _signed_area_xz(b) >= 0 else (b[0], b[2], b[1])      # (anticlockwise from above: its inside on the left of each edge)
    # a polygon clear of b's box is kept as it is: no part of it is on the left of all three edges. _halve counts a point within 1e-9 / edge
    # length of an edge as on it, so b's box grows by as far as that moves a corner (the triangle grown about its in-centre: the longest edge
    # x that / the in-radius), and a hair more
    e = [math.hypot(b[j][0] - b[j - 1][0], b[j][2] - b[j - 1][2]) for j in range(3)]
    a2 = abs(2 * _signed_area_xz(b))
    g = 1e-9 * max(e) * sum(e) / (min(e) * a2) + 1e-7 if a2 > 0 and min(e) > 0 else math.inf
    x0, x1 = min(b[0][0], b[1][0], b[2][0]) - g, max(b[0][0], b[1][0], b[2][0]) + g
    z0, z1 = min(b[0][2], b[1][2], b[2][2]) - g, max(b[0][2], b[1][2], b[2][2]) + g
    out = []
    for p in polys:
        if max(v[0] for v in p) < x0 or min(v[0] for v in p) > x1 or max(v[2] for v in p) < z0 or min(v[2] for v in p) > z1:
            out.append(p)
            continue
        rest, pieces = p, []
        for j in range(3):
            inside, outside = _halve(rest, bb[j], bb[(j + 1) % 3])
            if outside is not None: pieces.append(outside)
            rest = inside
            if rest is None: break
        if rest is None or abs(_signed_area_xz(rest)) <= MIN_AREA:
            out.append(p)
            continue
        k = len(rest)
        mx, my, mz = sum(v[0] for v in rest) / k, sum(v[1] for v in rest) / k, sum(v[2] for v in rest) / k
        y = _height_at(b[0], b[1], b[2], mx, mz)
        if y is not None and over(y - my):
            out += [q for q in pieces if abs(_signed_area_xz(q)) > MIN_AREA]
        else:
            out.append(p)
    return out


def _halve(p, a, c):
    """convex polygon p [(x, y, z)] split by the line a -> c seen from above: (the part on its left, the part on its right), None for an empty part.
    In plain floats: a big build calls it millions of times"""
    ax, az = a[0], a[2]
    dx, dz = c[0] - ax, c[2] - az
    s = [dx * (q[2] - az) - dz * (q[0] - ax) for q in p]      # (> 0: on the left, as seen from above with x right and z up)
    L, R = [], []
    n = len(p)
    for k in range(n):
        k1 = k + 1 if k + 1 < n else 0
        q, sq, sr = p[k], s[k], s[k1]
        if sq >= -1e-9: L.append(q)
        if sq <= 1e-9: R.append(q)
        if (sq > 1e-9 and sr < -1e-9) or (sq < -1e-9 and sr > 1e-9):
            r, f = p[k1], sq / (sq - sr)
            x = (q[0] + (r[0] - q[0]) * f, q[1] + (r[1] - q[1]) * f, q[2] + (r[2] - q[2]) * f)
            L.append(x)
            R.append(x)
    Lp = L if len(L) >= 3 and abs(_signed_area_xz(L)) > MIN_AREA else None
    Rp = R if len(R) >= 3 and abs(_signed_area_xz(R)) > MIN_AREA else None
    return Lp, Rp


def _height_at(a, b, c, x, z):
    """the height of triangle abc over (x, z), or None when (x, z) is not under it"""
    d = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
    if abs(d) < 1e-12: return None
    u = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / d
    v = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / d
    w = 1 - u - v
    if min(u, v, w) < -1e-6: return None
    return u * a[1] + v * b[1] + w * c[1]


# ------------------------------------------------------------------------------------------------------------------------ the build

_done = {}      # (set id, the triangles' bytes) -> bake(): a Play that changes nothing near the ground writes the same map again without the work
_walked = {}    # (the pieces' bytes, their counts) -> [walkable() of each]: a child and an adult set with the same pieces, or the next Play, work it out once
REMEMBER = 8    # (the last this many of each are kept: a map is megabytes)


def _keep(cache, key, value):
    cache.pop(key, None)
    cache[key] = value
    while len(cache) > REMEMBER: cache.pop(next(iter(cache)))
    return value


def files(b, layouts, warn, have=None):
    """the walk maps a build (oot/build.py Builder, after its changes) writes: one per set with solid pieces or Enemy Floors in it, the set's map with
    their ground added, and the walk map made in each of its Walk Map Boxes added after (box_meshes, append_meshes; `have` the build's own files
    so far, for the set as built). Never fails the build: a set whose map can't be written gets a warning and keeps the game's.
    -> [bake() + {set, pieces, floors, boxes}]"""
    from .build import W
    by_set = {}
    solid_pieces = dict(getattr(b, "clones", {}))
    solid_pieces.update(getattr(b, "still", None) or {})      # (and the solid pieces baked as the game's still scenery: oot/stillbake.py)
    for (sid, h), base in sorted(solid_pieces.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        by_set.setdefault(sid, ([], []))[0].append((h, base))
    for sid, rs in getattr(b, "enemy_floors", {}).items():
        by_set.setdefault(sid, ([], []))[1].extend(rs)
    moves = ground_moves(b.game, getattr(b, "ground_doc", None), getattr(b, "ground_gone", None), layouts)      # (the sets whose ground the level shaped or opened)
    for sid in moves: by_set.setdefault(sid, ([], []))
    wboxes = getattr(b, "walk_boxes", None) or {}
    for sid in wboxes: by_set.setdefault(sid, ([], []))
    out = []
    for sid, (pieces, floors) in sorted(by_set.items()):
        lay = layouts.get(sid)
        solids, solid_of = [], []
        for h, base in pieces:
            if lay is None: continue
            _w, a = lay.find(h)
            if a is None: continue
            try: t = piece_triangles(b.game, base, a.get("Translate"), a.get("Rotate"), a.get("Scale"))
            except Exception: t = None      # (a piece this reader does not know: no floor from it, never a failed build)
            if t is not None: solids.append(t); solid_of.append((h, base, t))
        if wboxes.get(sid):
            r = _boxes_into(b, sid, lay, wboxes[sid], solids, solid_of, floors, moves.get(sid), warn, have)
            if r is not None: out.append(r)
            continue
        blockers = np.concatenate(solids) if solids else np.zeros((0, 3, 3))
        wkey = (hashlib.sha1(blockers.tobytes()).digest(), tuple(len(t) for t in solids))
        if wkey not in _walked:
            near = Blockers(blockers)      # (once for the set: each piece's floor asks it)
            _keep(_walked, wkey, [walkable(t, blockers, near) for t in solids])
        walk = _walked[wkey]
        walk = list(walk) + [floor_triangles(*r) for r in floors]
        walk = [w for w in walk if len(w)]
        mv = moves.get(sid)
        if not walk and mv is None: continue
        tris = np.concatenate(walk) if walk else np.zeros((0, 3, 3))
        key = (sid, tris.round(4).tobytes(), mv[0] if mv else None)
        try:
            r = dict(_done[key] if key in _done else _keep(_done, key, bake(b.game, sid, tris, move=mover(b.game, *mv[1]) if mv else None)))
        except BakeError as e:
            if walk or str(e) != NOTHING:      # (ground shaped where the map has no point: nothing to say)
                warn.append(W("warning", "walk-map", f"Enemies won't know the ground you {'built' if walk else 'shaped'} in {sid.split('/')[-1]}: {e}.", set=sid))
            continue
        r.update(set=sid, pieces=len(solids), floors=len(floors))
        if r["faces_added"]:
            warn.append(W("info", "walk-map", "The ground you built in %s is in the enemies' walk map: %d floor triangle%s from %d solid object%s%s%s." % (
                sid.split("/")[-1], r["faces_added"], "" if r["faces_added"] == 1 else "s", len(solids), "" if len(solids) == 1 else "s",
                " and %d Enemy Floor%s" % (len(floors), "" if len(floors) == 1 else "s") if floors else "",
                "; joined to the game's ground in %d place%s" % (r["joined"], "" if r["joined"] == 1 else "s") if r["joined"] else ""), set=sid))
        if r["moved"] or r["dropped"]:
            warn.append(W("info", "walk-map-ground", "The enemies' walk map follows your ground in %s: %d of its points moved with the ground%s. Not seen in "
                          "the game yet." % (sid.split("/")[-1], r["moved"], ", %d came down from objects you removed" % r["dropped"] if r["dropped"] else ""), set=sid))
        out.append(r)
    return out


def files_generated(b, layouts, warn, have=None):
    """the walk maps a build (oot/build.py Builder, after its changes) writes: for every set whose collision the level changes (its cells
    in the build's own files `have` {path: (data, dict id, size)}: shaped ground, game pieces taken out), or with solid pieces or Enemy Floors
    in it, the set's whole map made again from the set as built, the makers' way (oot/navgen.py make, tasks/WALKMAP.md). Never fails the
    build: a set whose map can't be made gets a warning and keeps the game's. -> [{path, data, dict_id, original_size, set, pieces, floors,
    faces, clusters, seeds, seconds}]"""
    from .build import W
    have = have or {}
    by_set = {}
    for (sid, h), base in sorted(getattr(b, "clones", {}).items(), key=lambda kv: (kv[0][0], kv[0][1])):      # (not the pieces baked as the game's still scenery: they come in from the cells, as the game's own do)
        by_set.setdefault(sid, ([], []))[0].append((h, base))
    for sid, rs in getattr(b, "enemy_floors", {}).items():
        by_set.setdefault(sid, ([], []))[1].extend(rs)
    for sid in getattr(b, "walk_boxes", None) or {}:      # (a set with a Walk Map Box: its whole map is made again, the box's ground in it)
        by_set.setdefault(sid, ([], []))
        warn.append(W("info", "walk-box", f"Remake enemy walk map is on: all of {sid.split('/')[-1]}'s walk map is made again, so its Walk Map Box adds nothing more.", set=sid))
    sids = {(lay.area, lay.name): sid for sid, lay in (layouts or {}).items()}
    for rel in have:      # (the sets whose collision cells the build changed)
        if not rel.startswith(CELLS) or not rel.endswith(".bphsc.zs"): continue
        area, fn = rel[len(CELLS):].split("/", 1)
        name = re.sub(r"(_X-?\d+_Z-?\d+)?\.bphsc\.zs$", "", fn)
        by_set.setdefault(sids.get((area, name), f"{area}/{name}"), ([], []))
    out = []
    for sid, (pieces, floors) in sorted(by_set.items()):
        lay = layouts.get(sid)
        area, name = (lay.area, lay.name) if lay is not None else sid.split("/", 1)
        solids = []
        for h, base in pieces:
            if lay is None: continue
            _w, a = lay.find(h)
            if a is None: continue
            try: t = piece_triangles(b.game, base, a.get("Translate"), a.get("Rotate"), a.get("Scale"))
            except Exception: t = None      # (a piece this reader does not know: no floor from it, never a failed build)
            if t is not None: solids.append((h, base, t))
        try:
            r = generate(b.game, area, name, have, solids, [floor_triangles(*f) for f in floors])
        except BakeError as e:
            if pieces or floors: warn.append(W("warning", "walk-map", f"Enemies won't know the ground you built in {name}: {e}.", set=sid))
            continue
        except Exception as e:      # (never a failed build: said, and the game's map kept)
            warn.append(W("warning", "walk-map", f"The enemies' walk map of {name} could not be made again ({type(e).__name__}: {e}); "
                          "enemies there keep the game's own map.", set=sid))
            continue
        r = dict(r)
        r.update(set=sid, pieces=len(solids), floors=len(floors))
        warn.append(W("info", "walk-map", "The enemies' walk map of %s is made again from your level, the game's way: %d face%s in %d cluster%s%s. "
                      "Not seen in the game yet." % (name, r["faces"], "" if r["faces"] == 1 else "s", r["clusters"], "" if r["clusters"] == 1 else "s",
                                                    " (with %d solid object%s%s)" % (len(solids), "" if len(solids) == 1 else "s",
                                                    " and %d Enemy Floor%s" % (len(floors), "" if len(floors) == 1 else "s") if floors else "")
                                                    if solids or floors else ""), set=sid))
        out.append(r)
    return out


CELLS = "Phive/StaticCompoundBody/"


def generate(game, area, name, have, solids, floors):
    """the set's whole walk map made from the set as the build leaves it (oot/navgen.py make): its cells and level files (the build's own
    copies in `have`), the solid pieces it places [(hash, type, triangles)] and its Enemy Floors [triangles], the map's own erosion radius,
    its seeds (the level's seed actors and the game's own marks, oot/navinput.py). -> {path, data, dict_id, original_size, faces, clusters,
    seeds, seconds, timing}; BakeError when the area has no map of its own. Kept by its input: the same set as built is made once"""
    import time
    from . import navgen, navinput
    path = map_path(f"{area}/{name}")
    try: raw, did = game.read(path)
    except (OSError, KeyError) as e: raise BakeError(f"this area has no walk map of its own ({path.split('/')[-1]})") from e
    m = navmesh.read(raw)
    t0 = time.perf_counter()
    soup = _set_soup(game, area, name, have, solids, floors)
    seeds =np.concatenate([navinput.seeds(game, area, name, have), navinput.marks(m)]).reshape(-1, 3)
    LR = navgen.SIMPLIFY_LR.get(name, navgen.SIMPLIFY_DEFAULT)
    key = hashlib.sha1(b"".join([soup.tris.astype(np.float64).tobytes(), soup.kind.tobytes(), seeds.tobytes(),
                                 repr((LR, float(m["erosion"]), navgen.GAP_Q)).encode()])).digest()
    if key in _made: return _made[key]
    timing = {}
    T = navgen.make(soup, float(m["erosion"]), seeds, LR, timing=timing)
    if not len(T.fs): raise BakeError("no floor is left in it")
    V, faces, edges, fd = navgen.to_faces(T)
    marked = navgen.mark_seeds(V, faces, edges, fd, seeds)
    t1 = time.perf_counter()
    cl = navgen.clusters(V, faces, edges, fd, float(m["erosion"]))
    timing["clusters"] = round(time.perf_counter() - t1, 3)
    data = navgen.write_map(V, faces, edges, fd, cl, float(m["erosion"]), game)
    r = {"path": path, "data": data, "dict_id": did, "original_size": len(raw), "faces": len(faces), "clusters": len(cl[0]),
         "seeds": marked, "seconds": round(time.perf_counter() - t0, 2), "timing": timing}
    return _keep(_made, key, r)


def _boxes_into(b, sid, lay, boxes, solids, solid_of, floors, mv, warn, have):
    """files() for a set with Walk Map Boxes: its map with the level's ground added (bake(), as any set) and then the map made in each box
    added after it (box_meshes, append_meshes) -> the file, or None (said in `warn`)"""
    from .build import W
    blockers = np.concatenate(solids) if solids else np.zeros((0, 3, 3))
    near = Blockers(blockers)
    walk = [walkable(t, blockers, near) for t in solids] + [floor_triangles(*f) for f in floors]
    walk = [w for w in walk if len(w)]
    path = map_path(sid)
    try: raw, did = b.game.read(path)
    except (OSError, KeyError):
        warn.append(W("warning", "walk-box", f"{sid.split('/')[-1]} has no walk map of its own: its Walk Map Box makes nothing.", set=sid))
        return None
    r = {"path": path, "dict_id": did, "original_size": len(raw), "faces_added": 0, "joined": 0, "islands": 0, "moved": 0, "dropped": 0}
    base = raw
    if walk or mv is not None:
        try:
            r.update(bake(b.game, sid, np.concatenate(walk) if walk else np.zeros((0, 3, 3)), move=mover(b.game, *mv[1]) if mv else None))
            base = r["data"]
        except BakeError as e:
            if walk or str(e) != NOTHING: warn.append(W("warning", "walk-map", f"Enemies won't know the ground you built in {sid.split('/')[-1]}: {e}.", set=sid))
    area, name = (lay.area, lay.name) if lay is not None else sid.split("/", 1)
    try: made = box_meshes(b.game, area, name, have or {}, solid_of, [floor_triangles(*f) for f in floors], boxes)
    except Exception as e:      # (never a failed build: said, and the map as it was kept)
        warn.append(W("warning", "walk-box", f"The Walk Map Box{'es' if len(boxes) > 1 else ''} in {name} could not be made ({type(e).__name__}: {e}).", set=sid))
        made = []
    meshes = [m for m, _i in made if m is not None]
    for k, (m, i) in enumerate(made):
        where = "(%.0f, %.0f, %.0f)" % tuple((np.asarray(i["box"][0]) + np.asarray(i["box"][1])) / 2)
        if m is None:
            warn.append(W("warning", "walk-box", f"The Walk Map Box at {where} in {name} has no floor an enemy can stand on in it: it adds nothing.", set=sid))
        else:
            warn.append(W("info", "walk-box", "The Walk Map Box at %s in %s: the walk map made again inside it, %d face%s in %d cluster%s, in %.1f s%s. "
                          "Not seen in the game yet." % (where, name, i["faces"], "" if i["faces"] == 1 else "s", i["clusters"], "" if i["clusters"] == 1 else "s",
                                                         i["seconds"], "; %d face%s left out where the game's map has that ground already" % (i["games"], "" if i["games"] == 1 else "s") if i.get("games") else ""), set=sid))
    if not meshes:
        if "data" not in r: return None
    else:
        r["data"], r["box_faces"], r["box_clusters"] = append_meshes(base, b.game, meshes)
    r.update(set=sid, pieces=len(solids), floors=len(floors), boxes=[i for _m, i in made])
    return r


_made = {}      # (the set's input as built) -> generate(): a Play that changes nothing in a set's collision writes the same map without the work


def _set_soup(game, area, name, have, solids, floors):
    """the walk map's input of a set as the build leaves it (oot/navinput.py soup): its cells and level files (the build's own copies in
    `have`), with the level's solid pieces [(hash, type, triangles)] and Enemy Floors [triangles] in it"""
    from . import navinput
    soup = navinput.soup(game, navinput.set_cells(game, area, name, have), navinput.level_actors(game, area, name, have))
    # the level's own solid pieces and Enemy Floors: walkable, solid input as the set's floor pieces are (they stand in the set as the
    # game's baked pieces do; the Kinematic body the build gives a solid copy is only how it gets collision, oot/solid.py)
    extra_t, extra_w = [], []
    for h, base, t in solids:
        soup.pieces.append((int(h), str(base)))
        extra_t.append(np.asarray(t, np.float64)); extra_w.append(np.full(len(t), len(soup.pieces) - 1, np.int32))
    for t in floors:
        soup.pieces.append((0, "NavMeshDummyBox"))
        extra_t.append(np.asarray(t, np.float64)); extra_w.append(np.full(len(t), len(soup.pieces) - 1, np.int32))
    if extra_t:
        soup.tris = np.concatenate([soup.tris] + extra_t)
        soup.kind = np.concatenate([soup.kind, np.full(sum(len(t) for t in extra_t), navinput.WALK, np.uint8)])
        soup.who = np.concatenate([soup.who] + extra_w)
    return soup


# -------------------------------------------------------------------------------------------------- a Walk Map Box
# WALK MAP BOX (a design decision, 2026-11-24; tasks/WALKMAP.md): the walk map made again inside a box only, in seconds, and added to
# the area's map. The game's own generator works so when it is given a box (PROGRAM, tasks/walkmap/program.md section 1, the input struct G
# +0x00..0x14, 0x39e86a0 / 0x39e7b10): every input triangle is clipped to the box, grown by the erosion radius on every side when it erodes
# (+0x54), the seed points are only those in the box, and the box becomes the run's one positive bound (0x1fc5274). The game's DynamicNavMesh
# runs it so at play; the makers' tool made the areas' maps with no box (inputs.md "Bounds"). Ours: the same stages (oot/navgen.py make)
# on the set as built, clipped so. The box is the game's: axis-aligned, so a turned box is made over the square that holds it (labelled).
# What comes out is added AFTER the game's own faces (every old face, edge and cluster keeps its number), in clusters of its own, joined to
# nothing of the game's: enemies in the box walk it, and the game's map elsewhere is as it was. NOT DONE (labelled): the game's own faces
# inside the box stay, so a box over ground the game's map covers gives that ground twice (the build says so).

def box_of(c):
    """a Walk Map Box change -> (lo (3,), hi (3,)) world metres, the axis-aligned box that holds it (the box is 2 m at scale 1 about its middle,
    its Scale its half size: the game's Area, as oot/bounds.py outline reads a Safe Box)"""
    from .bounds import outline
    x, z, yaw, hw, hl, y, hh = outline(c)
    co, si = abs(math.cos(yaw)), abs(math.sin(yaw))      # (radians, as a change keeps its turn)
    ex, ez = co * hw + si * hl, si * hw + co * hl
    return np.array([x - ex, y - hh, z - ez]), np.array([x + ex, y + hh, z + ez])


def _clip_poly(P, ax, v, keep_ge):
    """convex polygon P (k, 3) cut by the plane P[:, ax] = v: the part on the kept side"""
    out = []
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        da, db = (a[ax] - v) if keep_ge else (v - a[ax]), (b[ax] - v) if keep_ge else (v - b[ax])
        if da >= 0: out.append(a)
        if (da >= 0) != (db >= 0):
            t = da / (da - db)
            out.append(a + (b - a) * t)
    return np.array(out) if len(out) >= 3 else None


def clip_soup(soup, lo, hi):
    """the Soup `soup` with every triangle clipped to the box lo..hi (the program's input clip, above): a triangle wholly in it kept as it is,
    one across its sides cut and its part inside fanned into triangles, the rest left out. A new Soup (pieces and painters shared)"""
    from . import navinput
    T = np.asarray(soup.tris, np.float64)
    tlo, thi = T.min(1), T.max(1)
    hit = np.all(thi >= lo, 1) & np.all(tlo <= hi, 1)
    whole = hit & np.all(tlo >= lo, 1) & np.all(thi <= hi, 1)
    tris, kind, who = [T[whole]], [soup.kind[whole]], [soup.who[whole]]
    for i in np.nonzero(hit & ~whole)[0]:
        P = T[i]
        for ax in range(3):
            if P is not None and P[:, ax].min() < lo[ax]: P = _clip_poly(P, ax, lo[ax], True)
            if P is not None and P[:, ax].max() > hi[ax]: P = _clip_poly(P, ax, hi[ax], False)
        if P is None: continue
        fan = np.stack([np.repeat(P[:1], len(P) - 2, 0), P[1:-1], P[2:]], 1)
        tris.append(fan); kind.append(np.full(len(fan), soup.kind[i], np.uint8)); who.append(np.full(len(fan), soup.who[i], np.int32))
    out = navinput.Soup()
    out.pieces, out.painters, out.out = soup.pieces, soup.painters, dict(soup.out)
    out.tris, out.kind, out.who = np.concatenate(tris).reshape(-1, 3, 3), np.concatenate(kind).astype(np.uint8), np.concatenate(who).astype(np.int32)
    return out


def box_meshes(game, area, name, have, solids, floors, boxes, timing=None):
    """the walk map made in each box of `boxes` [(lo, hi)] from the set as built (above) -> [(V, faces, edges, fd, clusters, info)], one per box
    with floor left in it (info: {box, faces, clusters, seeds, triangles, seconds}). Kept by its input, as generate() is"""
    import time
    from . import navgen, navinput
    path = map_path(f"{area}/{name}")
    try: raw, _did = game.read(path)
    except (OSError, KeyError) as e: raise BakeError(f"this area has no walk map of its own ({path.split('/')[-1]})") from e
    m = navmesh.read(raw)
    r = float(m["erosion"])
    soup = _set_soup(game, area, name, have, solids, floors)
    allseeds = np.concatenate([navinput.seeds(game, area, name, have), navinput.marks(m)]).reshape(-1, 3)
    LR = navgen.SIMPLIFY_LR.get(name, navgen.SIMPLIFY_DEFAULT)
    out = []
    for lo, hi in boxes:
        lo, hi = np.asarray(lo, np.float64), np.asarray(hi, np.float64)
        t0 = time.perf_counter()
        sub = clip_soup(soup, lo - r, hi + r)      # (grown by the erosion radius: the program's +0x54)
        inside = np.all((allseeds >= lo) & (allseeds <= hi), 1)
        seeds = allseeds[inside]
        info = {"box": [lo.round(2).tolist(), hi.round(2).tolist()], "triangles": int(len(sub.tris)), "faces": 0, "clusters": 0, "seeds": 0}
        if not len(sub.tris):
            info["seconds"] = round(time.perf_counter() - t0, 2)
            out.append((None, info)); continue
        key = hashlib.sha1(b"".join([sub.tris.astype(np.float64).tobytes(), sub.kind.tobytes(), seeds.tobytes(),
                                     repr((LR, r, navgen.GAP_Q)).encode()])).digest()
        if key not in _boxed:
            T = navgen.make(sub, r, seeds, LR)
            got = None
            if len(T.fs):
                V, faces, edges, fd = navgen.to_faces(T)
                V, faces, edges, fd, twice = _off_the_games(V, faces, edges, fd, m, lo, hi)
                info["games"] = twice
                if faces:
                    marked = navgen.mark_seeds(V, faces, edges, fd, seeds)
                    cl = navgen.clusters(V, faces, edges, fd, r)
                    got = (V, faces, edges, fd, cl, marked, twice)
            _boxed[key] = got
        got = _boxed[key]
        if got is not None:
            V, faces, edges, fd, cl, marked, twice = got
            info.update(faces=len(faces), clusters=len(cl[0]), seeds=marked, games=twice)
        info["seconds"] = round(time.perf_counter() - t0, 2)
        out.append((got[:5] if got is not None else None, info))
    return out


_boxed = {}     # (a box's clipped input) -> its mesh: a Play that changes nothing in the box makes it once
STEP = 0.5      # (m: the generator's maxStepHeight, PROGRAM program.md G +0x20: ground of ours this near a face of the game's over the same spot is that face)


def _off_the_games(V, faces, edges, fd, m, lo, hi):
    """the box's mesh (to_faces' lists) without the faces that lie on ground the game's map `m` already has (a face of ours whose middle is over
    or under a face of the game's, seen from above, within STEP in height): the game's own face stays, as it is, so no ground is in the map
    twice. Edges into a face left out become border edges. -> (V, faces, edges, fd, how many were left out)"""
    Vg = np.array([v[:3] for v in m["vertices"]], np.float64).reshape(-1, 3)
    E0 = np.array([e[0] for e in m["edges"]], np.int64)
    near = []
    if len(Vg):
        inb = np.all((Vg >= lo - STEP) & (Vg <= hi + STEP), 1)
        for s, _u, n, _un in m["faces"]:
            if inb[E0[s:s + n]].any(): near.append(Vg[E0[s:s + n]])
    if not near: return V, faces, edges, fd, 0
    Ea = np.array([e[0] for e in edges], np.int64)
    drop = np.zeros(len(faces), bool)
    for i, (s, _u, n, _un) in enumerate(faces):
        p = V[Ea[s:s + n]]
        c = p.mean(0)
        for P in near:
            h = _height_in(P, c[0], c[2])
            if h is not None and abs(h - c[1]) <= STEP: drop[i] = True; break
    if not drop.any(): return V, faces, edges, fd, 0
    keep = np.nonzero(~drop)[0]
    newf = np.full(len(faces), -1, np.int64); newf[keep] = np.arange(len(keep))
    F2, E2, newe = [], [], {}
    for fi in keep:
        s, u, n, un = faces[fi]
        for k in range(n): newe[s + k] = len(E2) + k
        F2.append((len(E2), u, n, un))
        E2 += [list(edges[s + k]) for k in range(n)]
    for e in E2:
        o, of = e[3], e[4]
        if o >= 0 and newf[of] >= 0: e[3], e[4] = newe[o], int(newf[of])
        else: e[3], e[4] = -1, -1
    used = np.unique(np.array([e[0] for e in E2] + [e[1] for e in E2], np.int64))
    newv = np.full(len(V), -1, np.int64); newv[used] = np.arange(len(used))
    E2 = [(int(newv[a]), int(newv[b]), sec, o, of, fl, pad, cost) for a, b, sec, o, of, fl, pad, cost in E2]
    return V[used], F2, E2, np.asarray(fd)[keep], int(drop.sum())


def _height_in(P, x, z):
    """the height of the game's face P (k, 3), a flat convex polygon, over (x, z); None when (x, z) is not inside it seen from above"""
    a = P[:, [0, 2]]
    d = np.roll(a, -1, 0) - a
    cr = d[:, 0] * (z - a[:, 1]) - d[:, 1] * (x - a[:, 0])
    if not ((cr >= -1e-9).all() or (cr <= 1e-9).all()): return None
    for k in range(1, len(P) - 1):      # (the fan triangle it is in: its plane's height there)
        h = _height_at(P[0], P[k], P[k + 1], x, z)
        if h is not None: return h
    return float(P[:, 1].mean())


def append_meshes(raw, game, meshes):
    """the walk map `raw` (not compressed) with the meshes [(V, faces, edges, fd, clusters)] added after its own faces, each in clusters of its
    own and joined to nothing of the game's (above) -> (data, faces added, clusters added). The game's faces, edges and clusters keep their numbers;
    the face search tree is made again over all faces (build_tree), as bake() does"""
    import struct
    m = navmesh.read(raw)
    V = [tuple(v[:3]) for v in m["vertices"]]
    w_of = {i: v[3] for i, v in enumerate(m["vertices"]) if len(v) > 3}
    F, E = list(m["faces"]), [tuple(e) for e in m["edges"]]
    fdat, edat = list(m["face_data"]), list(m["edge_data"])
    cg_pos, cg_nodes, cg_edges, f2n = list(m["cg_pos"]), list(m["cg_nodes"]), list(m["cg_edges"]), list(m["f2n"])
    nF0, nC0 = len(F), len(cg_pos)
    stride = len(fdat) // max(nF0, 1) if nF0 else 2
    for Vb, faces, edges, fd, (cp, cn, ce, fn) in meshes:
        nv, nf, ne, nc, nce = len(V), len(F), len(E), len(cg_pos), len(cg_edges)
        V += [tuple(float(x) for x in v) for v in np.asarray(Vb)]
        F += [(s + ne, u, n, un) for s, u, n, un in faces]
        E += [(a + nv, b + nv, sec, (o + ne) if o >= 0 else -1, (of + nf) if of >= 0 else -1, fl, pad, cost) for a, b, sec, o, of, fl, pad, cost in edges]
        fdb = np.asarray(fd, np.int64).reshape(len(faces), -1)
        for row in fdb: fdat += [int(x) for x in row[:stride]] + [0] * (stride - min(stride, len(row)))
        edat += [0] * len(edges)
        cg_pos += [tuple(float(x) for x in p) for p in cp]
        cg_nodes += [(s + nce, k) for s, k in cn]
        for raw16 in ce:
            cost, z0, z1, to = struct.unpack("<HHIQ", raw16)
            cg_edges.append(struct.pack("<HHIQ", cost, z0, z1, to + nc))
        f2n += [(c + nc) if c >= 0 else -1 for c in fn]
    nF = len(F)
    Va = np.array(V, np.float64)
    Ea = np.array([e[0] for e in E], np.int64)
    lo, hi = np.empty((nF, 3)), np.empty((nF, 3))
    for fi, (s, _u, n, _un) in enumerate(F):
        p = Va[Ea[s:s + n]]
        lo[fi], hi[fi] = p.min(0), p.max(0)
    domain, codec = build_tree(lo, hi)
    aabb = ((domain[0][0] - 1, domain[0][1] - 1, domain[0][2] - 1), (domain[1][0] + 1, domain[1][1] + 1, domain[1][2] + 1))
    verts = [V[i] + ((w_of[i],) if i in w_of else ()) for i in range(len(V))]
    data = navmesh.write(faces=F, edges=E, vertices=verts, face_data=fdat, edge_data=edat, aabb=aabb, cg_pos=cg_pos, cg_nodes=cg_nodes,
                         cg_edges=cg_edges, f2n=f2n, domain=domain, codec=codec, erosion=m["erosion"], extra=m.get("extra", b""), game=game)
    return data, nF - nF0, len(cg_pos) - nC0


def game_faces_in(raw, lo, hi):
    """how many of the map's faces have a corner inside the box lo..hi (the game's own ground the box covers: it stays, above)"""
    m = navmesh.read(raw)
    Vv = np.array([v[:3] for v in m["vertices"]], np.float64).reshape(-1, 3)
    if not len(Vv): return 0
    inb = np.all((Vv >= lo) & (Vv <= hi), 1)
    if not inb.any(): return 0
    E0 = np.array([e[0] for e in m["edges"]], np.int64)
    return int(sum(1 for s, _u, n, _un in m["faces"] if inb[E0[s:s + n]].any()))


# -------------------------------------------------------------------------------------------------- the game's own faces follow the ground

def ground_moves(game, gd, gone, layouts):
    """{set id: (a key of what moves its ground, (area, set name, terrain scene, where the set stands in it, capped stamps, removed pieces'
    hashes))} for the sets whose ground a level shaped (`gd`: its "ground", {scene: stamps}) or whose pieces it removed or moved (`gone`:
    {(area, set name): hashes}, as oot/ground.py voxels takes them)"""
    from . import ground
    by = {}
    for scene, stamps in sorted((gd or {}).items()) if isinstance(gd, dict) else ():
        try: st = ground.capped(game, scene, stamps)
        except Exception: continue
        if not st: continue
        for name, area, pos in ground.scene_sets(game, scene): by[(area, name)] = [scene, pos, st, ()]
    for (area, name), hs in sorted((gone or {}).items()):
        if not hs: continue
        if (area, name) not in by:
            t = ground.terrain_of(game, name)
            if not t: continue      # (no terrain under it: nothing to come down to)
            by[(area, name)] = [t[0], t[1], [], ()]
        by[(area, name)][3] = tuple(sorted(int(h) for h in hs))
    sids = {(lay.area, lay.name): sid for sid, lay in (layouts or {}).items()}
    out = {}
    for (area, name), (scene, pos, st, hs) in by.items():
        sid = sids.get((area, name), f"{area}/{name}")
        out[sid] = (hashlib.sha1(repr((scene, pos, [tuple(float(v) for v in t) for t in st], hs)).encode()).digest(), (area, name, scene, pos, st, hs))
    return out


def mover(game, area, name, scene, pos, st, hashes):
    """move(P (n, 3) the map's points) -> (their heights after, how many went with the ground, how many came down from a removed piece).
    A point within ON_GROUND of the game's terrain goes with what the stamps `st` add to it. One over the ground that lay on a piece the level
    removed (`hashes`: within ON_PIECE of its baked surface, in its own smallest column or one beside it, and no kept piece's surface at
    its height there) comes down to the new ground. Every other stays: it lies on something the level kept, which the ground never moves"""
    from . import ground, voxels as vx
    old, change = ground._voxel_ground(game, scene, st, pos)
    g = vx._gone(game, area, name, hashes) if hashes else None      # (kept from the last few asked for: the editor's and the last Play's)
    if g is not None and g.box is None: g = None

    def move(P):
        P = np.asarray(P, np.float64)
        y = P[:, 1].copy()
        with np.errstate(invalid="ignore"):
            go = old(P[:, 0], P[:, 2])
            dy = np.nan_to_num(change(P[:, 0], P[:, 2]))
            on = np.isfinite(go) & (np.abs(y - go) <= ON_GROUND)
        drop = np.zeros(len(P), bool)
        if g is not None:
            b = g.box
            c = np.nonzero(np.isfinite(go) & ~on & (y > go) & (P[:, 0] >= b[0]) & (P[:, 0] <= b[1]) & (P[:, 2] >= b[2]) & (P[:, 2] <= b[3]))[0]
            if len(c):
                ix, iz = np.floor(P[c, 0] / vx.CUBE).astype(np.int64), np.floor(P[c, 2] / vx.CUBE).astype(np.int64)
                hit = np.zeros(len(c), bool)
                for a in (-1, 0, 1):
                    for d in (-1, 0, 1): hit |= vx._near(g.leaf, vx._col(ix + a, iz + d), y[c] - ON_PIECE, y[c] + ON_PIECE)
                col = vx._col(ix, iz)
                kept = vx._near(g._crossed(vx.CUBE, col[hit]), col, y[c] - 0.5, y[c] + 0.5) if hit.any() else np.zeros(len(c), bool)
                drop[c[hit & ~kept]] = True
        y[on] += dy[on]
        y[drop] = go[drop] + dy[drop]
        return y, int((on & (dy != 0)).sum()), int(drop.sum())
    return move


# ------------------------------------------------------------------------------------------------------------------------ the map

def _signed_area_xz(pts):
    return sum(pts[k][0] * pts[(k + 1) % len(pts)][2] - pts[(k + 1) % len(pts)][0] * pts[k][2] for k in range(len(pts))) / 2


def _weld(points):
    """[(x, y, z)] -> (unique points, index of each): points within WELD of each other seen from above and JOIN_Y in height are one, at the higher's
    height (where two bits of our ground meet at a small step, as a cut floor's rim and the top over it do, they are joined by a gentle slope)"""
    cells = {}
    uniq, idx = [], []
    for p in points:
        x, y, z = (float(v) for v in p)
        cx, cz = math.floor(x / WELD), math.floor(z / WELD)
        hit = None
        for i in range(cx - 1, cx + 2):
            for k in range(cz - 1, cz + 2):
                for u in cells.get((i, k), ()):
                    q = uniq[u]
                    if (q[0] - x) ** 2 + (q[2] - z) ** 2 <= WELD * WELD and abs(q[1] - y) <= JOIN_Y:
                        hit = u
                        break
                if hit is not None: break
            if hit is not None: break
        if hit is None:
            hit = len(uniq)
            uniq.append((x, y, z))
            cells.setdefault((cx, cz), []).append(hit)
        elif y > uniq[hit][1]:
            uniq[hit] = (uniq[hit][0], y, uniq[hit][2])
        idx.append(hit)
    return uniq, idx


def _mend(pts, tris):
    """our triangles with every corner of ours that lies on a border edge of ours (seen from above within WELD, in height within JOIN_Y) made a corner of
    that edge too, so the two sides meet end to end and can be joined (a cut leaves such corners: a rim's inner edge under the top's corners)"""
    P = np.array(pts, dtype=np.float64)
    for _round in range(4):
        cnt = {}
        for t in tris:
            for s in range(3):
                e = (min(t[s], t[(s + 1) % 3]), max(t[s], t[(s + 1) % 3]))
                cnt[e] = cnt.get(e, 0) + 1
        used = np.array(sorted({v for t in tris for v in t}), dtype=np.int64)
        U = P[used]
        # (each border edge of ours with the corners of ours in its box grown by WELD, all at once: one numpy pass, not one an edge (2026-11-25: the
        # all-kit build's 170,805 floor triangles spent 23 s here); the same tests in the same arithmetic, so the same splits)
        ab = np.array([(t[s], t[(s + 1) % 3]) for t in tris for s in range(3)], dtype=np.int64).reshape(-1, 2)
        ab = ab[np.fromiter((cnt[(min(a, b), max(a, b))] == 1 for a, b in ab.tolist()), dtype=bool, count=len(ab))]
        p, q = P[ab[:, 0]], P[ab[:, 1]]
        d = q - p
        L2 = d[:, 0] ** 2 + d[:, 2] ** 2
        keep = ~(L2 < WELD * WELD)
        ab, p, q, d, L2 = ab[keep], p[keep], q[keep], d[keep], L2[keep]
        g = WELD + 1e-6 * (1 + np.sqrt(L2))
        elo = np.stack([np.minimum(p[:, 0], q[:, 0]) - g, np.minimum(p[:, 1], q[:, 1]), np.minimum(p[:, 2], q[:, 2]) - g], 1)
        ehi = np.stack([np.maximum(p[:, 0], q[:, 0]) + g, np.maximum(p[:, 1], q[:, 1]), np.maximum(p[:, 2], q[:, 2]) + g], 1)
        e, w = _Grid(U, U, cell=max(4 * WELD, float(np.median(np.sqrt(L2))) if len(L2) else 1.0)).pairs(elo, ehi)
        Uw = U[w]
        m = (Uw[:, 0] >= elo[e, 0]) & (Uw[:, 0] <= ehi[e, 0]) & (Uw[:, 2] >= elo[e, 2]) & (Uw[:, 2] <= ehi[e, 2])
        e, w, Uw = e[m], w[m], Uw[m]
        pe, de, Le = p[e], d[e], L2[e]
        u = ((Uw[:, 0] - pe[:, 0]) * de[:, 0] + (Uw[:, 2] - pe[:, 2]) * de[:, 2]) / Le
        off = np.abs((Uw[:, 0] - pe[:, 0]) * de[:, 2] - (Uw[:, 2] - pe[:, 2]) * de[:, 0]) / np.sqrt(Le)
        dy = np.abs(Uw[:, 1] - (pe[:, 1] + u * de[:, 1]))
        ok = (u > WELD / np.sqrt(Le)) & (u < 1 - WELD / np.sqrt(Le)) & (off <= WELD) & (dy <= JOIN_Y)
        v = used[w]
        ok &= (v != ab[e, 0]) & (v != ab[e, 1])
        splits = {}
        for (a, b), uu, vv in zip(ab[e[ok]].tolist(), u[ok].tolist(), v[ok].tolist()):
            splits.setdefault((a, b), []).append((uu, vv))
        if not splits: break
        nxt = []
        for t in tris:
            pieces = [t]
            for s in range(3):
                a, b = t[s], t[(s + 1) % 3]
                cur = a
                for _u, v in sorted(set(splits.get((a, b), ()))):
                    pieces = _split_on_any(pieces, cur, b, v)
                    cur = v
            nxt += [q for q in pieces if len(set(q)) == 3]
        tris = nxt
    return tris


def _split_on(tri, at):
    """triangle (i, j, k) (vertex indices) split at points `at` [(edge (i, j) as a pair, vertex index on it)]: [(i, j, k), ...] strictly convex pieces"""
    out = [tri]
    for (a, b), v in at:
        nxt = []
        for t in out:
            for s in range(3):
                if (t[s], t[(s + 1) % 3]) == (a, b):
                    o = t[(s + 2) % 3]
                    nxt += [(a, v, o), (v, b, o)]
                    break
            else:
                nxt.append(t)
        out = nxt
    return out


NOTHING = "nothing to add"


def bake(game, set_id, tris, original=None, move=None):
    """the set's walk map with the walkable triangles `tris` (n, 3, 3) in the area added, its own points moved first by `move` (`mover`: the
    ground a level shaped or opened; None: none moves). -> {path, data (not compressed), dict_id, original_size, faces_added, joined, islands,
    moved, dropped}; BakeError when the area's map can't be written, or nothing in it changes"""
    path = map_path(set_id)
    try: raw, did = original if original is not None else game.read(path)
    except (OSError, KeyError) as e: raise BakeError(f"this area has no walk map of its own ({path.split('/')[-1]})") from e
    try: m = navmesh.read(raw)
    except Exception as e: raise BakeError(f"its walk map is laid out another way ({type(e).__name__})") from e
    tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    V = [tuple(v[:3]) for v in m["vertices"]]
    w_of = {i: v[3] for i, v in enumerate(m["vertices"]) if len(v) > 3}
    F = list(m["faces"])
    E = [list(e) for e in m["edges"]]
    nV0, nF0, nE0 = len(V), len(F), len(E)
    moved = dropped = 0
    cg_moved = None
    if move is not None and V:
        y, moved, dropped = move(np.array(V, np.float64))
        if moved or dropped:
            V = [(v[0], float(h), v[2]) for v, h in zip(V, y)]
            if m["cg_pos"]:      # (the clusters' points go the same way)
                cp = np.array([c[:3] for c in m["cg_pos"]], np.float64)
                cg_moved = [tuple(c[:1]) + (float(h),) + tuple(c[2:]) for c, h in zip(m["cg_pos"], move(cp)[0])]
    if not len(tris) and not (moved or dropped): raise BakeError(NOTHING)

    # our points, welded; our triangles wound as the game's (clockwise from above)
    pts, idx = _weld(tris.reshape(-1, 3))
    ours = []
    for k in range(len(tris)):
        a, b, c = idx[3 * k:3 * k + 3]
        if len({a, b, c}) < 3: continue
        s = _signed_area_xz([pts[a], pts[b], pts[c]])
        if abs(s) <= MIN_AREA: continue
        if s > 0: b, c = c, b
        ours.append((a, b, c))
    ours = _mend(pts, ours) if ours else ours
    seen = set()
    kept = []
    for t in ours:      # (one face to a side of an edge: a triangle that would make a third is the same ground twice)
        sides = [(t[s], t[(s + 1) % 3]) for s in range(3)]
        if any(e in seen for e in sides): continue
        seen.update(sides)
        kept.append(t)
    ours = kept
    if not ours and not (moved or dropped): raise BakeError(NOTHING)

    # the game's border edges, for joining: (face, edge index, p, q)
    border = [(fi, ei) for fi, (s, _u, n, _un) in enumerate(F) for ei in range(s, s + n) if E[ei][4] == -1]
    B = np.array([[*V[E[ei][0]], *V[E[ei][1]]] for _fi, ei in border], dtype=np.float64).reshape(-1, 6)

    # our border edges that run along one of the game's: split ours at its ends, so the two meet end to end
    def edge_count(trs):
        cnt = {}
        for t in trs:
            for s in range(3):
                e = (min(t[s], t[(s + 1) % 3]), max(t[s], t[(s + 1) % 3]))
                cnt[e] = cnt.get(e, 0) + 1
        return cnt
    joins = []      # (our pair (a, b) as wound, game's face, game's edge)
    if len(B):
        cnt = edge_count(ours)
        new_pts = list(pts)
        point_of = {}
        splits = {}
        # (which of the game's border edges can lie along one of ours: both its ends in our edge's box, grown by what the test below allows. Found
        # by the game's edges sorted by their least x, then the rest of the box; the test itself runs on those alone, in the same order as over all.
        # Over all of them it was the build's slowest step: a Desert Colossus test level, 6,420 floor triangles, 127 million tests and 300 s a set)
        bx_lo, bx_hi = np.minimum(B[:, 0], B[:, 3]), np.maximum(B[:, 0], B[:, 3])
        by_lo, by_hi = np.minimum(B[:, 1], B[:, 4]), np.maximum(B[:, 1], B[:, 4])
        bz_lo, bz_hi = np.minimum(B[:, 2], B[:, 5]), np.maximum(B[:, 2], B[:, 5])
        by_x = np.argsort(bx_lo, kind="stable")
        sx = bx_lo[by_x]
        for t in ours:
            for s in range(3):
                a, b = t[s], t[(s + 1) % 3]
                if cnt[(min(a, b), max(a, b))] != 1: continue
                p, q = np.array(new_pts[a]), np.array(new_pts[b])
                d = q - p
                L2 = d[0] ** 2 + d[2] ** 2
                if L2 < 1e-6: continue
                gx = JOIN_XZ + 1e-5 * (1 + math.sqrt(L2))           # (u from -1e-6 to 1 + 1e-6, off up to JOIN_XZ: a little more, never less)
                gy = JOIN_Y + 1e-5 * (1 + abs(d[1]))
                x0, x1 = min(p[0], q[0]) - gx, max(p[0], q[0]) + gx
                w = by_x[np.searchsorted(sx, x0, "left"):np.searchsorted(sx, x1, "right")]
                w = w[(bx_hi[w] <= x1) & (bz_lo[w] >= min(p[2], q[2]) - gx) & (bz_hi[w] <= max(p[2], q[2]) + gx)
                      & (by_lo[w] >= min(p[1], q[1]) - gy) & (by_hi[w] <= max(p[1], q[1]) + gy)]
                for j in np.sort(w).tolist():
                    fi, ei = border[j]
                    r0, r1 = B[j, :3], B[j, 3:]
                    hits = []
                    for r in (r0, r1):
                        u = ((r[0] - p[0]) * d[0] + (r[2] - p[2]) * d[2]) / L2
                        off = abs((r[0] - p[0]) * d[2] - (r[2] - p[2]) * d[0]) / math.sqrt(L2)
                        y = p[1] + u * d[1]
                        hits.append((u, off, abs(r[1] - y)))
                    # the game's edge (r0 -> r1) lies along ours, and runs the other way (r1 nearer our a): two faces side by side, not one on the other
                    if all(-1e-6 <= u <= 1 + 1e-6 and off <= JOIN_XZ and dy <= JOIN_Y for u, off, dy in hits) and hits[1][0] < hits[0][0]:
                        ends = []
                        for r, (u, _o, _d) in zip((r0, r1), hits):
                            if u <= WELD / math.sqrt(L2): ends.append(a)              # (at our own corner: that corner)
                            elif u >= 1 - WELD / math.sqrt(L2): ends.append(b)
                            else:
                                k = tuple(float(x) for x in r)
                                if k not in point_of:
                                    point_of[k] = len(new_pts)
                                    new_pts.append(k)
                                ends.append(point_of[k])
                                splits.setdefault((a, b), []).append((u, point_of[k]))
                        joins.append(((ends[1], ends[0]), fi, ei))
        if splits:
            nxt = []
            for t in ours:
                at = []
                for s in range(3):
                    a, b = t[s], t[(s + 1) % 3]
                    for u, v in sorted(set(splits.get((a, b), ()))):
                        if v not in (a, b) and 1e-6 < u < 1 - 1e-6: at.append((a, b, u, v))
                pieces = [t]
                cur = {}
                for a, b, u, v in sorted(at, key=lambda x: (x[0], x[1], x[2])):     # (along each edge from its start: each point splits what is left of it)
                    s0 = cur.get((a, b), a)
                    pieces = _split_on_any(pieces, s0, b, v)
                    cur[(a, b)] = v
                nxt += pieces
            ours = nxt
        pts = new_pts

    # our faces and edges after the game's
    base = nV0
    newV = [pts[i] for i in range(len(pts))]
    loops = [(base + a, base + b, base + c) for a, b, c in ours]
    our_edge = {}
    for li, lp in enumerate(loops):
        fi = nF0 + li
        F.append((len(E), -1, 3, 0))
        for s in range(3):
            a, b = lp[s], lp[(s + 1) % 3]
            our_edge[(a, b)] = len(E)
            E.append([a, b, -1, -1, -1, EDGE_FLAGS, 0, 0])
    V += newV
    face_of_edge = {}
    for li, lp in enumerate(loops):
        for s in range(3):
            face_of_edge[our_edge[(lp[s], lp[(s + 1) % 3])]] = nF0 + li
    for (a, b), ei in our_edge.items():      # (ours to ours)
        o = our_edge.get((b, a))
        if o is not None:
            E[ei][3], E[ei][4] = o, face_of_edge[o]
    joined = 0
    for (a, b), gfi, gei in joins:          # (ours to the game's: both ways)
        ei = our_edge.get((base + a, base + b))
        if ei is None or E[gei][4] != -1 or E[ei][4] != -1: continue
        E[ei][3], E[ei][4] = gei, gfi
        E[gei][3], E[gei][4] = ei, face_of_edge[ei]
        joined += 1

    # clusters: a group of our faces joined to the game's is in the cluster of the face it meets; one not joined is a cluster of its own
    f2n = list(m["f2n"])
    cg_pos = list(cg_moved if cg_moved is not None else m["cg_pos"])
    cg_nodes = list(m["cg_nodes"])
    nF = len(F)
    group = list(range(nF0, nF))
    gi = {f: k for k, f in enumerate(group)}
    parent = list(range(len(group)))

    def top(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for ei in range(nE0, len(E)):
        f, o = face_of_edge[ei], E[ei][4]
        if o >= nF0: parent[top(gi[f])] = top(gi[o])
    meets = {}
    for ei in range(nE0, len(E)):
        o = E[ei][4]
        if 0 <= o < nF0: meets.setdefault(top(gi[face_of_edge[ei]]), f2n[o])
    cluster_of = {}
    islands = 0
    roots = [top(k) for k in range(len(group))]
    members = {}        # (each island's faces in order, gathered once: not a pass over all faces per island)
    for k, r in enumerate(roots): members.setdefault(r, []).append(group[k])
    for k, f in enumerate(group):
        r = roots[k]
        if r not in cluster_of:
            if r in meets: cluster_of[r] = meets[r]
            else:
                mem = members[r]
                c = np.mean([V[E[F[g][0] + s][0]] for g in mem for s in range(3)], axis=0)
                cluster_of[r] = len(cg_pos)
                cg_pos.append(tuple(float(x) for x in c))
                cg_nodes.append((len(m["cg_edges"]), 0))
                islands += 1
        f2n.append(cluster_of[r])

    # the tree and its boxes
    lo = np.empty((nF, 3)); hi = np.empty((nF, 3))
    Va = np.array(V, dtype=np.float64)
    for fi, (s, _u, n, _un) in enumerate(F):
        p = Va[[E[s + k][0] for k in range(n)]]
        lo[fi], hi[fi] = p.min(0), p.max(0)
    domain, codec = build_tree(lo, hi)
    aabb = ((domain[0][0] - 1, domain[0][1] - 1, domain[0][2] - 1), (domain[1][0] + 1, domain[1][1] + 1, domain[1][2] + 1))
    verts = [V[i] + ((w_of[i],) if i in w_of else ()) for i in range(len(V))]
    data = navmesh.write(faces=F, edges=[tuple(e) for e in E], vertices=verts, face_data=list(m["face_data"]) + list(FACE_DATA) * (nF - nF0),
                         edge_data=list(m["edge_data"]) + [0] * (len(E) - nE0), aabb=aabb, cg_pos=cg_pos, cg_nodes=cg_nodes,
                         cg_edges=m["cg_edges"], f2n=f2n, domain=domain, codec=codec, erosion=m["erosion"], extra=m.get("extra", b""), game=game)
    return {"path": path, "data": data, "dict_id": did, "original_size": len(raw), "faces_added": nF - nF0, "joined": joined, "islands": islands,
            "moved": moved, "dropped": dropped}


def _split_on_any(pieces, a, b, v):
    """split whichever piece has the edge (a, b) at the point v on it"""
    out = []
    for t in pieces:
        out += _split_on(t, [((a, b), v)]) if any((t[s], t[(s + 1) % 3]) == (a, b) for s in range(3)) else [t]
    return out


# ------------------------------------------------------------------------------------------------------------------------ the search tree

def _f32(x, up):
    """x as the nearest float32 at or beyond it (up: not under it; else not over it)"""
    v = float(np.float32(x))
    if up and v < x: v = float(np.nextafter(np.float32(v), np.float32(np.inf)))
    if not up and v > x: v = float(np.nextafter(np.float32(v), np.float32(-np.inf)))
    return v


def _code(plo, phi, clo, chi):
    """the node's three bytes (each axis: high nibble the min's step in, low nibble the max's) for a box clo..chi in the parent's plo..phi, and the box
    they stand for (never smaller than clo..chi)"""
    out, dlo, dhi = [], [], []
    for a in range(3):
        s = phi[a] - plo[a]
        if s <= 0:
            out.append(0); dlo.append(plo[a]); dhi.append(phi[a])
            continue
        i = min(15, int(math.sqrt(max(clo[a] - plo[a], 0.0) / s * 226)))
        while i > 0 and plo[a] + i * i / 226 * s > clo[a] - NODE_SAFE: i -= 1
        j = min(15, int(math.sqrt(max(phi[a] - chi[a], 0.0) / s * 226)))
        while j > 0 and phi[a] - j * j / 226 * s < chi[a] + NODE_SAFE: j -= 1
        out.append(i << 4 | j)
        dlo.append(plo[a] + i * i / 226 * s)
        dhi.append(phi[a] - j * j / 226 * s)
    return out, dlo, dhi


def build_tree(lo, hi):
    """the face search tree over faces with boxes lo[i]..hi[i]: (domain ((x, y, z), (x, y, z)), codec [(x, y, z, hi, lo)]): one leaf a face, an inner
    node's left half right after it, its right half 2 x (the left's faces) further on (the game's layout, oot/navmesh.py)"""
    n = len(lo)
    dlo = tuple(_f32(v - NODE_SAFE, False) for v in lo.min(0))
    dhi = tuple(_f32(v + NODE_SAFE, True) for v in hi.max(0))
    cen = (lo + hi) / 2
    codec = []
    stack = [(np.arange(n), list(dlo), list(dhi), None)]
    # preorder: a node, then its left half, then its right half
    while stack:
        ids, plo, phi, slot = stack.pop()
        clo, chi = lo[ids].min(0), hi[ids].max(0)
        xyz, blo, bhi = _code(plo, phi, clo, chi)
        at = len(codec)
        if len(ids) == 1:
            codec.append((*xyz, 0, 0))
            f = int(ids[0])
            codec[at] = (*xyz, (f >> 16) & 0x7F, f & 0xFFFF)
            continue
        ax = int(np.argmax(cen[ids].max(0) - cen[ids].min(0)))
        order = ids[np.argsort(cen[ids, ax], kind="stable")]
        half = len(order) // 2
        left, right = order[:half], order[half:]
        nl = len(left)
        codec.append((*xyz, 0x80 | ((nl >> 16) & 0x7F), nl & 0xFFFF))
        stack.append((right, blo, bhi, None))
        stack.append((left, blo, bhi, None))
    return (dlo, dhi), codec


def check_tree(V, F, E, domain, codec):
    """how many faces lie outside their leaf's box as the game reads the tree (0 when it is right), and how many leaves"""
    leaves, bad = 0, 0
    stack = [(0, list(domain[0]), list(domain[1]))]
    while stack:
        i, plo, phi = stack.pop()
        x, y, z, h, l = codec[i]
        blo, bhi = [], []
        for a, b in enumerate((x, y, z)):
            s = phi[a] - plo[a]
            blo.append(plo[a] + ((b >> 4) ** 2) / 226 * s)
            bhi.append(phi[a] - ((b & 15) ** 2) / 226 * s)
        d = ((h & 0x7F) << 16) | l
        if h & 0x80:
            stack.append((i + 1, blo, bhi))
            stack.append((i + 2 * d, blo, bhi))
            continue
        leaves += 1
        s, _u, n, _un = F[d]
        for k in range(n):
            v = V[E[s + k][0]]
            if any(v[t] < blo[t] - 1e-4 or v[t] > bhi[t] + 1e-4 for t in range(3)):
                bad += 1
                break
    return bad, leaves

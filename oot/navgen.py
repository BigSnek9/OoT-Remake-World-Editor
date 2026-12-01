"""OUR OWN WALK MAP GENERATOR: an area's walk map made again from its final collision, the way the makers' Havok generator made it
(tasks/WALKMAP.md "Our generator"; the rules: tasks/walkmap/clipping.md, erosion.md, settings.md; the input: oot/navinput.py).

The rule (a design decision, 2026-11-20): nothing improvised or made up; every rule is researched, the result is robust, follows the
game's rules as closely as they can be known and never breaks vanilla.

STAGE 1, THE WALKABLE SURFACE (clipping.md; the program's face clip, 0x39f4a50 and 0x39f7a30):
- Every input point is put on the 1/128 m grid first (the generator's quantum, program.md section 2); all of this works in those units.
- A walkable input triangle can be floor when it faces up (its whole-number normal's up part at least 1) and slopes at most 50 degrees
  (clipping.md section 1: per input triangle, on its 1/128 m points; 50 degrees measured, settings.md).
- Every other input triangle over it clips it (floor or not, any slope, facing up or down; clipping.md section 3): seen from above, the part
  of the floor where another triangle lies between 0 and 1.75 m over it is dropped; where one lies between 1.75 and 4.0 m over it, it stays
  and is marked LowCeiling (the makers' two surface extrusions, measured: clipping.md section 2). A vertical triangle covers nothing seen
  from above. Two triangles on one plane: one facing down over the floor (a solid sitting on it) clips it; of two floors on one plane, the
  later one in the input clips the earlier (the program's tie-break, clipping.md section 3).
- The result is a list of convex pieces, each on one input triangle's plane, with a label (plain or LowCeiling).

HOW IT STAYS FAST: one Python loop per ROUND, not per triangle. Candidate pairs (floor triangle, triangle over it) come from a
grid of boxes in several sizes (each triangle in the grid whose cell is at least its size: a few cells each), then an exact test seen from
above (separating axes) and a height test, all in numpy. A blocker's region is at most five half-planes (its three sides, and "over the
floor", "under the height"), so taking it away from a convex piece is five clips of a half-plane, done for every piece at once. Floor
triangles are first cut into 8 m cells; each piece then goes down its own list of the blockers whose box meets it, one a round (_rounds).
Most meetings leave a piece whole or take all of it, found without cutting (_classify). The cutting itself runs in native code
(oot/navgen.dll, native/navgen.cpp: piece by piece on every core; _rounds_np is the numpy reference it is checked against), as do
erosion's floods. Measured 2026-11-23, stage 1: Dodongo's Cavern 33 s, Desert Colossus child 46 s (1.48 M pieces from 488 K floor
triangles; most of it now finding the pairs, in numpy); erosion of Dodongo's Cavern 33 s (was 652 s in numpy).

THE STAGES, in the program's order (program.md section 3; each has its notes at its section below):
1. the walkable surface: surface();
2. edge connection: sides(), connect(); the gap pass, gap_pass(); sides(), connect() again; hole filling, fill_holes(); sides(),
   connect() again (connect.md);
3. snap rounding, erosion's own first task: snap();
4. erosion: erode() on the snapped mesh, then the pieces joined again (sides(), connect());
5. region pruning: prune();
6. snap rounding again: snap(V, S, joins, keep);
7. canonicalization: canonicalize().
8. simplification: simplify() (native, navsimp.cpp).
Still to come: the faces' data, clusters, the search tree, writing.
"""
import math
import os

import numpy as np

from . import navinput

Q = 128                      # (points per metre: the generator's quantum, program.md section 2)
SLOPE = math.radians(50.0)   # (steepest floor: clipping.md section 1, settings.md)
HEIGHTS = (4.0, 1.75)        # (the makers' surface extrusions, tallest first: clipping.md section 2)
STEP = 0.5                   # (largest step joined: clipping.md section 5, settings.md)
K = 32                       # (most corners a piece may have: a stage 1 piece (up to 16) inside an erosion 12-gon)
CELL = 8 * Q                 # (HOW IT STAYS FAST: the side of the cells floor triangles are cut into before the blockers)
EPS = 1e-6                   # (quanta: a gap this small is no gap)
TINY = 0.0                   # (quanta squared: a piece must have more area than this. The program keeps every piece its exact cuts make
                             # (snapping keeps even faces with no area: erosion.md section 3), so ours keeps every piece with any area;
                             # a sliver snaps away by the snap's own rules. A cut-off of 0.01 dropped slivers and left hairline holes that
                             # erosion then widened: measured 2026-11-23, Dark Link 97.9 / 98.1 % -> 98.3 / 98.8 % coverage)


class GenError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------- convex pieces, many at once
def _nxt(X, C):
    """X (n, k, ...) moved one corner on: slot i holds corner i + 1, the last live slot corner 0"""
    Y = np.roll(X, -1, axis=1)
    r = np.arange(len(X))
    last = np.maximum(C - 1, 0)
    Y[r, last] = X[r, 0]
    return Y


def _clip(P, C, E, a, b, c, lid):
    """the convex polygons P (n, k, 2), counter-clockwise, C (n,) corners each, cut to where a x + b z <= c (each its own line, line id
    lid (n,)). E (n, k): the line each side lies on (side i runs from corner i to the next). -> (P, C, E)"""
    n, k = P.shape[:2]
    if not n: return P.copy(), C.copy(), E.copy()
    live = np.arange(k)[None, :] < C[:, None]
    v = a[:, None] * P[:, :, 0] + b[:, None] * P[:, :, 1] - c[:, None]
    vn = _nxt(v, C)
    Pn = _nxt(P, C)
    ins = live & (v <= 0.0)
    cross = live & (((v < 0.0) & (vn > 0.0)) | ((v > 0.0) & (vn < 0.0)))
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(cross, v / (v - vn), 0.0)
    ne = ins.astype(np.int64) + cross
    oc = ne.sum(1)
    w = int(oc.max(initial=0))
    if w > K: raise GenError("a piece has more than %d corners" % K)
    pos = np.cumsum(ne, 1) - ne
    out = np.zeros((n, max(w, 1), 2))
    eo = np.full((n, max(w, 1)), -1, np.int64)
    ri, ci = np.nonzero(ins)
    out[ri, pos[ri, ci]] = P[ri, ci]
    # (a kept corner's side: its own, unless the next corner is cut away from a corner on the line: then along the line)
    eo[ri, pos[ri, ci]] = np.where((vn[ri, ci] <= 0.0) | (v[ri, ci] < 0.0), E[ri, ci], lid[ri])
    ri, ci = np.nonzero(cross)
    out[ri, pos[ri, ci] + ins[ri, ci]] = P[ri, ci] + (Pn[ri, ci] - P[ri, ci]) * t[ri, ci, None]
    eo[ri, pos[ri, ci] + ins[ri, ci]] = np.where(v[ri, ci] < 0.0, lid[ri], E[ri, ci])      # (leaving: along the line; entering: its side)
    return out, oc, eo


def _area(P, C):
    """the areas (n,) of convex polygons (n, k, 2), in quanta squared"""
    Pn = _nxt(P, C)
    live = np.arange(P.shape[1])[None, :] < C[:, None]
    return 0.5 * np.where(live, P[:, :, 0] * Pn[:, :, 1] - Pn[:, :, 0] * P[:, :, 1], 0.0).sum(1)


def _pad(P, k):
    """polygons (n, w, 2) or their side lines (n, w) widened to k slots (lines: -1)"""
    if P.shape[1] >= k: return P
    out = np.zeros((len(P), k, 2)) if P.ndim == 3 else np.full((len(P), k), -1, np.int64)
    out[:, :P.shape[1]] = P
    return out


def _subtract(P, C, E, Hs, Hid, M):
    """take each piece's cutter away: the cutter of piece i is where Hs[i, j] (a, b, c) all hold (a x + b z <= c, j < M[i]; line ids Hid).
    -> (outside pieces (P, C, E, owner i), inside pieces (P, C, E) one per input piece, C 0 where the cutter misses it)"""
    cur, cc, ce = P, C, E
    outs = []
    for j in range(int(M.max(initial=0))):
        sel = np.nonzero((j < M) & (cc > 2))[0]
        if not len(sel): break
        a, b, c, lid = Hs[sel, j, 0], Hs[sel, j, 1], Hs[sel, j, 2], Hid[sel, j]
        oP, oC, oE = _clip(cur[sel], cc[sel], ce[sel], -a, -b, -c, lid)
        keep = (oC > 2) & (_area(oP, oC) > TINY)
        outs.append((oP[keep], oC[keep], oE[keep], sel[keep]))
        iP, iC, iE = _clip(cur[sel], cc[sel], ce[sel], a, b, c, lid)
        cur = _pad(cur, iP.shape[1]).copy()
        cur[sel] = _pad(iP, cur.shape[1])
        ce = _pad(ce, iE.shape[1]).copy()
        ce[sel] = _pad(iE, ce.shape[1])
        cc = cc.copy(); cc[sel] = iC
    cc = np.where((cc > 2) & (_area(cur, cc) > TINY), cc, 0)
    if outs:
        k = max(o[0].shape[1] for o in outs)
        return ((np.concatenate([_pad(o[0], k) for o in outs]), np.concatenate([o[1] for o in outs]),
                 np.concatenate([_pad(o[2], k) for o in outs]), np.concatenate([o[3] for o in outs])), (cur, cc, ce))
    return (np.zeros((0, 3, 2)), np.zeros(0, np.int64), np.zeros((0, 3), np.int64), np.zeros(0, np.int64)), (cur, cc, ce)


def _classify(P, C, Hs, M):
    """what each piece's cutter does to it, without cutting: -> (miss (n,): one of the cutter's half-planes leaves the piece all out,
    swallow (n,): the piece is all inside). The rest are split. (HOW IT STAYS FAST: most meetings found by boxes are one of the two)"""
    n = len(P)
    miss, swallow = np.zeros(n, bool), np.zeros(n, bool)
    k = int(C.max(initial=3))
    m = Hs.shape[1]
    step = max(1, (1 << 22) // (k * m))      # (rows a chunk: about 4 million numbers an array)
    for s in range(0, n, step):
        sl = slice(s, s + step)
        p, c, h, mm = P[sl, :k], C[sl], Hs[sl], M[sl]
        live = (np.arange(k)[None, :] < c[:, None])[:, :, None]
        v = h[:, None, :, 0] * p[:, :, None, 0] + h[:, None, :, 1] * p[:, :, None, 1] - h[:, None, :, 2]
        tol = (EPS * np.hypot(h[:, :, 0], h[:, :, 1]))[:, None, :]
        use = np.arange(m)[None, :] < mm[:, None]
        out_all = np.where(live, v >= -tol, True).all(1) & use
        in_all = np.where(live, v <= tol, True).all(1) | ~use
        miss[sl] = out_all.any(1)
        swallow[sl] = ~miss[sl] & in_all.all(1)
    return miss, swallow


# ---------------------------------------------------------------------------------------------------------- which triangles meet
def _pairs(lo, hi, floor, H):
    """(face, blocker) index pairs: `face` a floor candidate, their boxes overlapping seen from above, the blocker's heights meeting the face's
    from its lowest point to its highest + H. Each triangle goes in a grid of cells at least its size (1 m, 2 m, 4 m ...), so it is in at
    most four; a pair is found in the grid of the bigger one. A blocker whose top is level with the face's lowest point counts: two floors
    on one plane are decided by the program's tie-break (_cutters), so they must meet here (a chest pedestal's two top squares, 2026-11-23)."""
    ext = np.maximum(hi[:, 0] - lo[:, 0], hi[:, 2] - lo[:, 2])
    lev = np.clip(np.ceil(np.log2(np.maximum(ext, 1.0) / Q)), 0, 30).astype(np.int64)
    out = []

    def cells(ids, size):
        c0 = np.floor(lo[ids][:, [0, 2]] / size).astype(np.int64)
        c1 = np.floor(hi[ids][:, [0, 2]] / size).astype(np.int64)
        ks, ws = [], []
        for dx in (0, 1):
            for dz in (0, 1):
                ok = (c0[:, 0] + dx <= c1[:, 0]) & (c0[:, 1] + dz <= c1[:, 1])
                ks.append(((c0[ok, 0] + dx + (1 << 30)) << 32) | (c0[ok, 1] + dz + (1 << 30))); ws.append(ids[ok])
        return np.concatenate(ks), np.concatenate(ws)

    def join(fa, bs, size):
        if not len(fa) or not len(bs): return
        kf, wf = cells(fa, size)
        kb, wb = cells(bs, size)
        o = np.argsort(kb, kind="stable"); kb, wb = kb[o], wb[o]
        left, right = np.searchsorted(kb, kf, "left"), np.searchsorted(kb, kf, "right")
        n = right - left
        m = n > 0
        kf, wf, left, n = kf[m], wf[m], left[m], n[m]
        tot = int(n.sum())
        if not tot: return
        A = np.repeat(wf, n)
        B = wb[np.repeat(left, n) + (np.arange(tot) - np.repeat(np.cumsum(n) - n, n))]
        ok = ((A != B) & (lo[B, 0] < hi[A, 0]) & (hi[B, 0] > lo[A, 0]) & (lo[B, 2] < hi[A, 2]) & (hi[B, 2] > lo[A, 2])
              & (hi[B, 1] >= lo[A, 1]) & (lo[B, 1] < hi[A, 1] + H))
        out.append(A[ok] * np.int64(len(lo)) + B[ok])

    for L in np.unique(lev):
        size = Q * float(2 ** int(L))
        at = lev == L
        join(np.nonzero(at & floor)[0], np.nonzero(lev <= L)[0], size)      # (the face is the bigger, or both the same)
        join(np.nonzero((lev < L) & floor)[0], np.nonzero(at)[0], size)      # (the blocker is the bigger)
    if not out: return np.zeros((0, 2), np.int64)
    u = np.unique(np.concatenate(out))
    return np.stack([u // len(lo), u % len(lo)], 1)


def _flipped(Tp):
    """(n,) True where plan triangles (n, 3, 2) are wound clockwise (x right, z up): _ccw turns them round, so their sides 0, 1, 2 become
    the original sides 1, 0, 2"""
    return (Tp[:, 1, 0] - Tp[:, 0, 0]) * (Tp[:, 2, 1] - Tp[:, 0, 1]) - (Tp[:, 1, 1] - Tp[:, 0, 1]) * (Tp[:, 2, 0] - Tp[:, 0, 0]) < 0


def _ccw(Tp):
    """plan triangles (n, 3, 2) wound counter-clockwise (x right, z up)"""
    f = _flipped(Tp)
    out = Tp.copy()
    out[f] = Tp[f][:, ::-1]
    return out


def _unique_rows(X, inverse=False):
    """the distinct rows of a 2D whole-number array, in order (first column first): np.unique(X, axis=0)'s answer, with the inverse when
    asked. HOW IT STAYS FAST: a lexsort of the columns, where np.unique(axis=0) sorts the rows as records (measured 2026-11-23: 2.4 s
    of DarkLink's 3.2 s erosion)"""
    X = np.asarray(X)
    if not len(X): return (X, np.zeros(0, np.int64)) if inverse else X
    o = np.lexsort(X.T[::-1])
    Xs = X[o]
    keep = np.r_[True, (Xs[1:] != Xs[:-1]).any(1)]
    if not inverse: return Xs[keep]
    inv = np.empty(len(X), np.int64)
    inv[o] = np.cumsum(keep) - 1
    return Xs[keep], inv


def _canon(a, b, c):
    """whole-number lines a x + b z = c in one form each: divided by their common factor, (a, b) pointing to +x (or +z when a is 0)"""
    g = np.gcd(np.gcd(np.abs(a), np.abs(b)), np.abs(c))
    g = np.where(g == 0, 1, g)
    a, b, c = a // g, b // g, c // g
    s = np.where((a < 0) | ((a == 0) & (b < 0)), -1, 1)
    return a * s, b * s, c * s


def _separated(A, B):
    """(n,) True where plan triangles A and B (n, 3, 2), counter-clockwise, share no area (an axis of either's sides parts them)"""
    sep = np.zeros(len(A), bool)
    for X, Y in ((A, B), (B, A)):
        for e in range(3):
            p, q = X[:, e], X[:, (e + 1) % 3]
            nx, nz = q[:, 1] - p[:, 1], p[:, 0] - q[:, 0]      # (outward, counter-clockwise)
            c = nx * p[:, 0] + nz * p[:, 1]
            Ln = np.hypot(nx, nz)
            ymin = (Y[:, :, 0] * nx[:, None] + Y[:, :, 1] * nz[:, None]).min(1)
            sep |= ymin >= c - EPS * Ln
    return sep


def _cutters(T, N, D, F, B, h, tid, nid):
    """the region each pair's blocker covers within 0..h over its face: half-planes (n, 5, 3), their line ids (n, 5), how many (n,: 0 =
    covers nothing), its box seen from above (n, 4: x lo, x hi, z lo, z hi), the new lines (m, 3) and the next free id. T (t, 3, 3) quanta,
    N (t, 3) whole-number normals, D (t,) offsets (N . p = D), tid (t, 3) the line ids of the triangles' sides (LINES), nid the first free id.
    A band line is left out where the blocker is over the floor, or under the height, all the way (judged at both triangles' corners: the
    region they share lies between them)"""
    n = len(F)
    Hs = np.zeros((n, 5, 3))
    Hid = np.full((n, 5), -1, np.int64)
    M = np.full(n, 3, np.int64)
    Bp = _ccw(T[B][:, :, [0, 2]])
    Hid[:, :3] = np.where(_flipped(T[B][:, :, [0, 2]])[:, None], tid[B][:, [1, 0, 2]], tid[B])
    for e in range(3):      # (inside the blocker: left of each side)
        p, q = Bp[:, e], Bp[:, (e + 1) % 3]
        a, b = q[:, 1] - p[:, 1], p[:, 0] - q[:, 0]
        Hs[:, e] = np.stack([a, b, a * p[:, 0] + b * p[:, 1]], 1)
    box = np.stack([Bp[:, :, 0].min(1), Bp[:, :, 0].max(1), Bp[:, :, 1].min(1), Bp[:, :, 1].max(1)], 1)
    nf, nb = N[F].astype(np.float64), N[B].astype(np.float64)
    # d(x, z) = y_blocker - y_face = g - al x - be z
    al = nb[:, 0] / nb[:, 1] - nf[:, 0] / nf[:, 1]
    be = nb[:, 2] / nb[:, 1] - nf[:, 2] / nf[:, 1]
    g = D[B] / nb[:, 1] - D[F] / nf[:, 1]
    hq = h * Q
    flat = (np.abs(al) < 1e-12) & (np.abs(be) < 1e-12)
    same = flat & (np.abs(g) < 1e-9)
    # the same plane: a down-facing solid sitting on the floor clips it; of two floors, the later clips the earlier
    on = same & ((nb[:, 1] < 0) | (B > F))
    M[same & ~on] = 0
    M[flat & ~same & ~((g > 0) & (g < hq))] = 0
    V = np.concatenate([T[F][:, :, [0, 2]], T[B][:, :, [0, 2]]], 1)
    d = g[:, None] - al[:, None] * V[:, :, 0] - be[:, None] * V[:, :, 1]
    dlo, dhi = d.min(1), d.max(1)
    sl = ~flat
    M[sl & ((dhi <= 0) | (dlo >= hq))] = 0
    need0 = sl & (M > 0) & (dlo <= 0)
    need1 = sl & (M > 0) & (dhi >= hq)
    Hs[need0, 3] = np.stack([al[need0], be[need0], g[need0]], 1)                       # (d > 0: al x + be z < g)
    k0 = int(need0.sum())
    Hid[need0, 3] = nid + np.arange(k0)
    M[need0] = 4
    j = np.where(need0, 4, 3)
    r = np.nonzero(need1)[0]
    Hs[r, j[r]] = np.stack([-al[r], -be[r], hq - g[r]], 1)                             # (d < h)
    Hid[r, j[r]] = nid + k0 + np.arange(len(r))
    M[r] += 1
    return Hs, Hid, M, box, np.concatenate([Hs[need0, 3], Hs[r, j[r]]]), nid + k0 + len(r)


def _boxes(P, C):
    """(x lo, x hi, z lo, z hi) of each polygon"""
    live = np.arange(P.shape[1])[None, :] < C[:, None]
    x, z = P[:, :, 0], P[:, :, 1]
    return (np.where(live, x, np.inf).min(1), np.where(live, x, -np.inf).max(1), np.where(live, z, np.inf).min(1), np.where(live, z, -np.inf).max(1))


def _cat(parts):
    """pieces joined: each part (P, C, E, ...), as wide as their most corners (HOW IT STAYS FAST: less to copy each round)"""
    k = max(max(int(p[1].max(initial=0)) for p in parts), 3)
    return tuple(np.concatenate([_pad(p[i][:, :k], k) for p in parts]) if i in (0, 2) else np.concatenate([p[i] for p in parts])
                 for i in range(len(parts[0])))


def _grid(P, C, E, size, gx, gz):
    """the pieces cut along the lines x = k size and z = k size (one piece a cell: a convex piece in a square is convex). gx, gz: (first k,
    line ids from it on) of those lines. -> (P, C, E, owner (n,) the input piece, cx, cz (n,) the cell)"""
    x0, x1, z0, z1 = _boxes(P, C)
    cx0, cz0 = np.floor(x0 / size).astype(np.int64), np.floor(z0 / size).astype(np.int64)
    cx1 = np.maximum(np.ceil(x1 / size).astype(np.int64) - 1, cx0)
    cz1 = np.maximum(np.ceil(z1 / size).astype(np.int64) - 1, cz0)
    w, h = cx1 - cx0 + 1, cz1 - cz0 + 1
    n = w * h
    owner = np.repeat(np.arange(len(P)), n)
    k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
    cx, cz = cx0[owner] + k % w[owner], cz0[owner] + k // w[owner]
    Pg, Cg, Eg = P[owner], C[owner], E[owner]
    many = np.nonzero(n[owner] > 1)[0]      # (a piece inside one cell stays as it is)
    if len(many):
        p, c, e = Pg[many], Cg[many], Eg[many]
        one = np.ones(len(many))
        kx, kz = cx[many], cz[many]
        for a, b, lim, lid in ((-one, 0 * one, -kx * size, gx[1][kx - gx[0]]), (one, 0 * one, (kx + 1) * size, gx[1][kx + 1 - gx[0]]),
                               (0 * one, -one, -kz * size, gz[1][kz - gz[0]]), (0 * one, one, (kz + 1) * size, gz[1][kz + 1 - gz[0]])):
            p, c, e = _clip(p, c, e, a, b, lim.astype(np.float64), lid)
        Pg = _pad(Pg, p.shape[1]).copy()
        Pg[many] = _pad(p, Pg.shape[1])
        Eg = _pad(Eg, e.shape[1]).copy()
        Eg[many] = _pad(e, Eg.shape[1])
        Cg = Cg.copy(); Cg[many] = c
    ok = (Cg > 2) & (_area(Pg, Cg) > TINY)
    return Pg[ok], Cg[ok], Eg[ok], owner[ok], cx[ok], cz[ok]


def _cell_key(f, cx, cz):
    return (f.astype(np.int64) << 32) | ((cx + (1 << 15)) << 16) | (cz + (1 << 15))


def _unit_rows(ukey, F, box, M, size):
    """which cutters each cell piece meets: cutter row r (face F[r]) belongs to every cell its box covers. ukey (u,) the cell pieces' keys
    (_cell_key: one piece a face and cell). Rows keep their order within a unit (the caller's: biggest first).
    -> (rows (k,) into the cutters, starts (u,), counts (u,))"""
    use = np.nonzero(M > 0)[0]
    b = box[use]
    c0x, c0z = np.floor(b[:, 0] / size).astype(np.int64), np.floor(b[:, 2] / size).astype(np.int64)
    w = np.maximum(np.ceil(b[:, 1] / size).astype(np.int64) - 1, c0x) - c0x + 1
    h = np.maximum(np.ceil(b[:, 3] / size).astype(np.int64) - 1, c0z) - c0z + 1
    n = w * h
    i = np.repeat(np.arange(len(use)), n)
    k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
    key = _cell_key(F[use][i], c0x[i] + k % w[i], c0z[i] + k // w[i])
    order = np.argsort(ukey, kind="stable")
    sk = ukey[order]
    j = np.searchsorted(sk, key)
    j = np.minimum(j, len(sk) - 1)
    hit = sk[j] == key
    unit, rows = order[j[hit]], use[i[hit]]
    o = np.argsort(unit, kind="stable")
    unit, rows = unit[o], rows[o]
    counts = np.bincount(unit, minlength=len(ukey))
    return rows, np.cumsum(counts) - counts, counts


def _lists(B, unit, box, starts, counts):
    """each piece's own cutter rows: its unit's rows whose box meets the piece's box B (n, 4), in the unit's order (made in chunks of
    about 8 million candidates) -> (rows (k,), first (n,), count (n,))"""
    n = len(unit)
    cnt = counts[unit]
    cs = np.cumsum(cnt)
    rows, piece = [], []
    i0 = 0
    while i0 < n:
        i1 = min(n, max(i0 + 1, int(np.searchsorted(cs, (cs[i0 - 1] if i0 else 0) + (1 << 23), "right"))))
        idx = np.arange(i0, i1)
        c = cnt[idx]
        p = np.repeat(idx, c)
        r = starts[unit[p]] + (np.arange(int(c.sum())) - np.repeat(np.cumsum(c) - c, c))
        bx = box[r]
        ok = (B[p, 0] < bx[:, 1]) & (B[p, 1] > bx[:, 0]) & (B[p, 2] < bx[:, 3]) & (B[p, 3] > bx[:, 2])
        rows.append(r[ok]); piece.append(p[ok])
        i0 = i1
    rows = np.concatenate(rows) if rows else np.zeros(0, np.int64)
    ln = np.bincount(np.concatenate(piece) if piece else np.zeros(0, np.int64), minlength=n)
    return rows, np.cumsum(ln) - ln, ln


_lib = None


def _load():
    """oot/navgen.dll (native/navgen.cpp, built by native/build_navgen.sh): the cutting, in native code as the program's own is"""
    global _lib
    if _lib is None:
        import ctypes
        lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "navgen.dll"))
        f64p, i64p, u8p, i64 = ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_uint8), ctypes.c_int64
        lib.ng_subtract.restype = ctypes.c_void_p
        lib.ng_subtract.argtypes = [f64p, i64p, i64p, i64, i64, u8p, i64p, i64p, i64p, f64p, i64p, i64p, f64p, i64, ctypes.c_int,
                                    ctypes.c_double, ctypes.c_double, i64, ctypes.c_int]
        lib.ng_sizes.restype = ctypes.c_int
        lib.ng_sizes.argtypes = [ctypes.c_void_p, i64p, i64p]
        lib.ng_fetch.argtypes = [ctypes.c_void_p, f64p, i64p, i64p, i64p, u8p]
        lib.ng_free.argtypes = [ctypes.c_void_p]
        lib.ng_subtract_erosion.restype = ctypes.c_void_p
        lib.ng_subtract_erosion.argtypes = ([f64p, i64p, i64p, i64, i64, u8p, i64p, i64p, i64p, i64p, i64p, i64, i64p] + [i64p] * 10 +
                                            [i64, ctypes.c_double, ctypes.c_double, i64, ctypes.c_int])
        lib.ng_floods.restype = ctypes.c_void_p
        lib.ng_floods.argtypes = [i64p] * 6 + [i64] + [i64p] * 6 + [i64, i64p, i64p, i64, ctypes.c_int]
        lib.ng_flood_sizes.argtypes = [ctypes.c_void_p, i64p, i64p]
        lib.ng_flood_fetch.argtypes = [ctypes.c_void_p, i64p, i64p]
        lib.ng_flood_free.argtypes = [ctypes.c_void_p]
        _lib = lib
    return _lib


def _rounds(P, C, E, unit, labels, Hs, Hid, M, box, starts, counts, inside_label=None, threads=0):
    """take every unit's cutters away from its pieces (`unit`: each piece's; `starts`, `counts`: each unit's run of cutter rows; Hs (rows,
    m, 3), Hid (rows, m), M (rows,): those rows' half-planes, line ids and counts; box (rows, 4)). With `inside_label`, nothing is taken
    away: the part inside a cutter gets that label instead, and a piece that has it is done. -> (P, C, E, unit, labels)
    The rules are _rounds_np's (the numpy version, kept as the reference the native one is checked against: tests/test_navgen.py); this
    one runs them in native code (oot/navgen.dll), piece by piece on every core (threads 0: all)."""
    import ctypes
    lib = _load()
    n = len(P)
    if not n: return P, C, E, unit, labels
    k = P.shape[1]
    P = np.ascontiguousarray(P, np.float64); C = np.ascontiguousarray(C, np.int64); E = np.ascontiguousarray(E, np.int64)
    lab = np.ascontiguousarray(labels, np.uint8); un = np.ascontiguousarray(unit, np.int64)
    st = np.ascontiguousarray(starts, np.int64); ct = np.ascontiguousarray(counts, np.int64)
    Hs = np.ascontiguousarray(Hs, np.float64); Hid = np.ascontiguousarray(Hid, np.int64); M = np.ascontiguousarray(M, np.int64)
    bx = np.ascontiguousarray(box, np.float64)
    if not len(Hs): Hs, Hid, M, bx = np.zeros((1, 1, 3)), np.full((1, 1), -1, np.int64), np.zeros(1, np.int64), np.zeros((1, 4))
    f64, i64, u8 = ctypes.c_double, ctypes.c_int64, ctypes.c_uint8
    ptr = lambda a, t: a.ctypes.data_as(ctypes.POINTER(t))
    h = lib.ng_subtract(ptr(P, f64), ptr(C, i64), ptr(E, i64), n, k, ptr(lab, u8), ptr(un, i64), ptr(st, i64), ptr(ct, i64),
                        ptr(Hs, f64), ptr(Hid, i64), ptr(M, i64), ptr(bx, f64), Hs.shape[1], -1 if inside_label is None else int(inside_label),
                        EPS, TINY, K, threads)
    Po, cnt, Eo, src, lo = _fetch(lib, h)
    return Po, cnt, Eo, un[src], lo


def _rounds_np(P, C, E, unit, labels, Hs, Hid, M, box, starts, counts, inside_label=None):
    """_rounds in numpy: the reference (the same pieces, in another order).
    HOW IT STAYS FAST: each piece goes through its own list, the cutters whose box meets its own (_lists), one a round; a piece split
    by one goes on down its parent's list, skipping those that miss its box. A piece carries its box, so a round looks only at what
    changed; a piece leaves the round loop as soon as its list ends (one cell under a ledge can hold thousands of erosion shapes)."""
    cut = lambda r: (Hs[r], Hid[r], M[r])
    B = np.stack(_boxes(P, C), 1)
    rows, first, ln = _lists(B, unit, box, starts, counts)
    src, pos = np.arange(len(P)), np.zeros(len(P), np.int64)
    fin = ln == 0
    if inside_label is not None: fin |= labels == inside_label
    done = [(P[fin], C[fin], E[fin], unit[fin], labels[fin])]
    a = ~fin
    P, C, E, unit, labels, B, src, pos = P[a], C[a], E[a], unit[a], labels[a], B[a], src[a], pos[a]
    while len(P):
        row = rows[first[src] + pos]
        bx = box[row]
        hit = np.nonzero((B[:, 0] < bx[:, 1]) & (B[:, 1] > bx[:, 0]) & (B[:, 2] < bx[:, 3]) & (B[:, 3] > bx[:, 2]))[0]
        hs, hid, mm = cut(row[hit])
        miss, swallow = _classify(P[hit], C[hit], hs, mm)
        miss |= mm == 0
        swallow &= mm > 0
        keep = np.ones(len(P), bool)
        keep[hit[~miss]] = False
        sw, sp = hit[swallow], hit[~miss & ~swallow]
        j = ~miss & ~swallow
        (oP, oC, oE, oi), (iP, iC, iE) = _subtract(P[sp], C[sp], E[sp], hs[j], hid[j], mm[j])
        o = sp[oi]
        parts = [(P[keep], C[keep], E[keep], unit[keep], labels[keep], B[keep], src[keep], pos[keep] + 1),
                 (oP, oC, oE, unit[o], labels[o], np.stack(_boxes(oP, oC), 1).reshape(-1, 4), src[o], pos[o] + 1)]
        if inside_label is not None:
            got = iC > 2
            done.append((iP[got], iC[got], iE[got], unit[sp[got]], np.full(int(got.sum()), inside_label, np.uint8)))
            done.append((P[sw], C[sw], E[sw], unit[sw], np.full(len(sw), inside_label, np.uint8)))
        P, C, E, unit, labels, B, src, pos = _cat(parts)
        fin = pos >= ln[src]
        done.append((P[fin], C[fin], E[fin], unit[fin], labels[fin]))
        a = ~fin
        P, C, E, unit, labels, B, src, pos = P[a], C[a], E[a], unit[a], labels[a], B[a], src[a], pos[a]
    return _cat(done)


class Surface:
    """stage 1's result: convex pieces seen from above, each on one input triangle's plane. poly (n, K, 2) quanta (x, z), counter-clockwise;
    cnt (n,) corners; face (n,) the input triangle; label (n,) 0 plain, 1 LowCeiling. T (t, 3, 3) the input in quanta, N, D its planes."""

    def height(self, x, z, f):
        """the height (quanta) of input triangle f's plane at x, z"""
        N, D = self.N[f].astype(np.float64), self.D[f].astype(np.float64)
        return (D - N[..., 0] * x - N[..., 2] * z) / N[..., 1]


def surface(s, timing=None):
    """the walkable surface of an input (oot/navinput.py Soup): THE RULES of stage 1 above -> Surface"""
    import time
    t0 = time.perf_counter()
    T = np.rint(s.tris * Q)
    Ti = T.astype(np.int64)
    N = np.cross(Ti[:, 1] - Ti[:, 0], Ti[:, 2] - Ti[:, 0])
    D = (N * Ti[:, 0]).sum(1)
    ny = N[:, 1].astype(np.float64)
    L = np.linalg.norm(N.astype(np.float64), axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        ang = math.pi / 2 - np.arcsin(np.sqrt(np.clip(ny * ny / (L * L), 0, 1)))
    floor = (s.kind == navinput.WALK) & (N[:, 1] >= 1) & ~(ang > SLOPE)
    vert = N[:, 1] == 0      # (covers nothing seen from above)
    lo, hi = T.min(1), T.max(1)
    t1 = time.perf_counter()
    pr = _pairs(lo, hi, floor, HEIGHTS[0] * Q)
    pr = pr[~vert[pr[:, 1]]]
    t2 = time.perf_counter()
    F, B = pr[:, 0], pr[:, 1]
    keep = np.ones(len(F), bool)
    for s0 in range(0, len(F), 1 << 20):
        sl = slice(s0, s0 + (1 << 20))
        keep[sl] = ~_separated(_ccw(T[F[sl]][:, :, [0, 2]]), _ccw(T[B[sl]][:, :, [0, 2]]))
    F, B = F[keep], B[keep]
    t3 = time.perf_counter()
    fl = np.nonzero(floor)[0]
    # LINES: every whole-number line one id (the sides of the floors and blockers, the grid's lines), then the band lines as made
    tu = np.unique(np.concatenate([fl, B]))
    p = Ti[tu][:, :, [0, 2]]
    q = np.roll(p, -1, axis=1)      # (side e runs from corner e to corner e + 1)
    a, b = q[..., 1] - p[..., 1], p[..., 0] - q[..., 0]
    rows = [np.stack(_canon(a, b, a * p[..., 0] + b * p[..., 1]), -1).reshape(-1, 3)]
    gr = []
    for axis in (0, 2):
        k0 = int(np.floor(T[fl][:, :, axis].min() / CELL)) if len(fl) else 0
        k1 = int(np.ceil(T[fl][:, :, axis].max() / CELL)) + 1 if len(fl) else 1
        k = np.arange(k0, k1 + 1, dtype=np.int64)
        rows.append(np.stack([np.ones_like(k), 0 * k, k * CELL] if axis == 0 else [0 * k, np.ones_like(k), k * CELL], 1))
        gr.append((k0, len(k)))
    uniq, inv = _unique_rows(np.concatenate(rows), inverse=True)
    inv = inv.reshape(-1)
    tid = np.full((len(T), 3), -1, np.int64)
    tid[tu] = np.where((uniq[inv[:3 * len(tu)], :2] == 0).all(1), -1, inv[:3 * len(tu)]).reshape(-1, 3)
    at = 3 * len(tu)
    gx = (gr[0][0], inv[at:at + gr[0][1]]); at += gr[0][1]
    gz = (gr[1][0], inv[at:at + gr[1][1]])
    lines, nid = [uniq.astype(np.float64)], len(uniq)
    P = _ccw(T[fl][:, :, [0, 2]])      # (slots are added as pieces need them: _pad)
    E = np.full((len(fl), 3), -1, np.int64)
    E[:, :3] = np.where(_flipped(T[fl][:, :, [0, 2]])[:, None], tid[fl][:, [1, 0, 2]], tid[fl])
    C = np.full(len(fl), 3, np.int64)
    P, C, E, owner, cx, cz = _grid(P, C, E, CELL, gx, gz)      # (HOW IT STAYS FAST: a cut runs across one cell, not the whole triangle)
    uface = fl[owner]
    ukey = _cell_key(uface, cx, cz)
    unit = np.arange(len(P))
    labels = np.zeros(len(P), np.uint8)
    Bp = T[B][:, :, [0, 2]]
    big = np.abs((Bp[:, 1, 0] - Bp[:, 0, 0]) * (Bp[:, 2, 1] - Bp[:, 0, 1]) - (Bp[:, 1, 1] - Bp[:, 0, 1]) * (Bp[:, 2, 0] - Bp[:, 0, 0]))
    order = np.lexsort((-big, F))      # (each face's cutters biggest first: they leave the fewest pieces for the rest)
    F, B = F[order], B[order]
    for band, h in enumerate((HEIGHTS[1], HEIGHTS[0])):
        Hs, Hid, M, box, new, nid = _cutters(T, N, D, F, B, h, tid, nid)
        lines.append(new)
        rows, starts, counts = _unit_rows(ukey, F, box, M, CELL)
        P, C, E, unit, labels = _rounds(P, C, E, unit, labels, Hs[rows], Hid[rows], M[rows], box[rows], starts, counts,
                                        inside_label=None if band == 0 else 1)
    t4 = time.perf_counter()
    out = Surface()
    out.poly, out.cnt, out.edge, out.face, out.label = P, C, E, uface[unit], labels
    out.lines = np.concatenate(lines)
    out.T, out.N, out.D = T, N, D
    out.ninput = len(T)      # (the level's own triangles: the rows after them are faces the later passes made)
    if timing is not None:
        timing.update(read=t1 - t0, pairs=t2 - t1, overlap=t3 - t2, clip=t4 - t3, pairs_n=len(pr), real_n=len(F), floor_n=int(floor.sum()))
    return out


# ============================================================================================================== STAGE 2: JOINS
# (clipping.md section 5; erosion.md section 1) Two pieces are joined along the part of a side they share: sides on one line seen from
# above, running opposite ways (each piece on its own side), overlapping, at most the step (0.5 m: floor(0.5 x 128) = 64 quanta) apart in
# height there. That covers the pieces of one triangle, neighbouring triangles (one side, the same heights) and steps (a floor's edge over
# the edge of the floor it cut: clipping.md section 3, why the maps' 5,674 step joins sit at plan offset 0). No join across a gap seen from
# above: the maps show none (clipping.md section 5 point 3; the makers' gap width is not known). What is not joined is a border, and
# erosion sweeps it.
STEP_Q = math.floor(STEP * Q)      # (64)
TOL_T = 1e-5                       # (quanta along a line: two side ends this close are one point)


def _components(n, a, b):
    """connected parts of n nodes linked by (a, b) pairs: (n,) the smallest node of each part (hooking and pointer jumping, all at once)"""
    lab = np.arange(n)
    a, b = np.asarray(a, np.int64), np.asarray(b, np.int64)
    while len(a):
        la, lb = lab[a], lab[b]
        diff = la != lb
        if not diff.any(): break
        a, b, la, lb = a[diff], b[diff], la[diff], lb[diff]
        m = np.minimum(la, lb)
        np.minimum.at(lab, la, m)
        np.minimum.at(lab, lb, m)
        while True:
            nxt = lab[lab]
            if (nxt == lab).all(): break
            lab = nxt
    return lab


def _line_groups(L):
    """lines L (n, 3: a x + b z = c) that are one line seen from above, grouped (rounded two ways, so no pair falls between):
    -> (group (n,), unit direction along each group's line (n, 2))"""
    n = np.hypot(L[:, 0], L[:, 1])
    n = np.where(n == 0, 1.0, n)
    a, b, c = L[:, 0] / n, L[:, 1] / n, L[:, 2] / n
    s = np.where((a < -1e-12) | ((np.abs(a) <= 1e-12) & (b < 0)), -1.0, 1.0)
    a, b, c = a * s, b * s, c * s
    pa, pb = [], []
    for off in (0.0, 0.5):
        k = np.stack([np.floor(a * 2.0 ** 30 + off), np.floor(b * 2.0 ** 30 + off), np.floor(c * 2.0 ** 10 + off)], 1).astype(np.int64)
        o = np.lexsort((k[:, 2], k[:, 1], k[:, 0]))
        same = (k[o[1:]] == k[o[:-1]]).all(1)
        pa.append(o[:-1][same]); pb.append(o[1:][same])
    g = _components(len(L), np.concatenate(pa), np.concatenate(pb))
    return g, np.stack([-b[g], a[g]], 1)      # (each group's direction as its smallest member has it)


class Sides:
    """every side of every piece, longer than nothing: piece, corner, p, q (n, 2) its ends seen from above (the piece on its left), h0, h1
    the heights there (quanta), line (its line id: Surface.lines), group (its line seen from above), dir (n, 2) the line's direction, t0, t1
    where its ends lie along the line"""


def sides(U):
    k = U.poly.shape[1]
    live = np.arange(k)[None, :] < U.cnt[:, None]
    pi, ci = np.nonzero(live)
    nx = np.where(ci + 1 < U.cnt[pi], ci + 1, 0)
    p, q = U.poly[pi, ci], U.poly[pi, nx]
    ok = np.hypot(q[:, 0] - p[:, 0], q[:, 1] - p[:, 1]) > TOL_T
    pi, ci, p, q = pi[ok], ci[ok], p[ok], q[ok]
    used, inv = np.unique(U.edge[pi, ci], return_inverse=True)
    inv = inv.reshape(-1)
    g, d = _line_groups(U.lines[used])
    S = Sides()
    S.piece, S.corner, S.p, S.q = pi, ci, p, q
    S.line = U.edge[pi, ci]
    S.group, S.dir = g[inv], d[inv]
    S.t0, S.t1 = (p * S.dir).sum(1), (q * S.dir).sum(1)
    f = U.face[pi]
    S.h0, S.h1 = U.height(p[:, 0], p[:, 1], f), U.height(q[:, 0], q[:, 1], f)
    return S


def _h_at(S, i, t):
    """side i's height (quanta) at t along its line"""
    return S.h0[i] + (S.h1[i] - S.h0[i]) * (t - S.t0[i]) / (S.t1[i] - S.t0[i])


def connect(S):
    """which parts of which sides are joined. -> (joins (side a, side b, t from, t to), open (side, t from, t to): the parts joined to
    nothing, the borders, counts) with t along each side's line"""
    n = len(S.t0)
    group = S.group
    lo, hi = np.minimum(S.t0, S.t1), np.maximum(S.t0, S.t1)
    fwd = S.t1 > S.t0
    # the points where sides start or end, per line, one id each (closer than TOL_T: one point)
    pt, pg = np.concatenate([lo, hi]), np.concatenate([group, group])
    o = np.lexsort((pt, pg))
    st, sg = pt[o], pg[o]
    new = np.ones(len(o), bool)
    new[1:] = (sg[1:] != sg[:-1]) | (st[1:] - st[:-1] > TOL_T)
    bt = st[new]
    at = np.empty(len(o), np.int64)
    at[o] = np.cumsum(new) - 1
    klo, khi = at[:n], at[n:]
    # every side over each stretch between those points: per stretch the sides one way, then the other
    cnt = khi - klo
    side = np.repeat(np.arange(n), cnt)
    k = klo[side] + (np.arange(int(cnt.sum())) - np.repeat(np.cumsum(cnt) - cnt, cnt))
    o = np.lexsort((~fwd[side], k))
    side, k = side[o], k[o]
    first = np.ones(len(k), bool)
    first[1:] = k[1:] != k[:-1]
    run = np.cumsum(first) - 1
    starts = np.nonzero(first)[0]
    total = np.bincount(run)
    nf = np.bincount(run, weights=fwd[side].astype(np.float64)).astype(np.int64)
    nb = total - nf
    ta, tb = bt[k[starts]], bt[k[starts] + 1]
    J = [[], [], [], []]
    jrow, ja, jb = [], [], []      # (rows of (side, stretch) joined, over which part)

    def join(ra, rb, a_, b_):
        """rows ra (one way) and rb (the other) over a_ .. b_: joined where within the step (a straight line of heights: one part)"""
        ia, ib = side[ra], side[rb]
        da = _h_at(S, ia, a_) - _h_at(S, ib, a_)
        db = _h_at(S, ia, b_) - _h_at(S, ib, b_)
        lim = STEP_Q + 1e-6
        sl = db - da
        flat = np.abs(sl) <= 1e-12
        with np.errstate(divide="ignore", invalid="ignore"):
            u_a = np.where(flat, np.where(np.abs(da) <= lim, 0.0, 2.0), (-lim - da) / sl)
            u_b = np.where(flat, np.where(np.abs(da) <= lim, 1.0, 2.0), (lim - da) / sl)
        u0 = np.clip(np.minimum(u_a, u_b), 0, 1)
        u1 = np.clip(np.maximum(u_a, u_b), 0, 1)
        ok = (u1 - u0) * (b_ - a_) > TOL_T
        t0_, t1_ = (a_ + (b_ - a_) * u0)[ok], (a_ + (b_ - a_) * u1)[ok]
        J[0].append(ia[ok]); J[1].append(ib[ok]); J[2].append(t0_); J[3].append(t1_)
        jrow.extend([ra[ok], rb[ok]]); ja.extend([t0_, t0_]); jb.extend([t1_, t1_])

    one = np.nonzero((nf == 1) & (nb == 1))[0]      # (the usual stretch: one side each way)
    join(starts[one], starts[one] + 1, ta[one], tb[one])
    many = np.nonzero((nf >= 1) & (nb >= 1) & ((nf > 1) | (nb > 1)))[0]
    for r in many:      # (floors over each other on one line: pairs by the nearest heights, each side once)
        rows = np.arange(starts[r], starts[r] + total[r])
        rf, rb = rows[fwd[side[rows]]], rows[~fwd[side[rows]]]
        mid = 0.5 * (ta[r] + tb[r])
        cand = sorted((abs(float(_h_at(S, side[x], mid) - _h_at(S, side[y], mid))), x, y) for x in rf for y in rb)
        used = set()
        for dh, x, y in cand:
            if dh > STEP_Q + 1e-6: break
            if x in used or y in used: continue
            used.add(x); used.add(y)
            join(np.array([x]), np.array([y]), ta[r:r + 1], tb[r:r + 1])
    # the rest of each (side, stretch) is open: all of it, or before and after its joined part
    a0, b0 = bt[k], bt[k + 1]
    jr = np.concatenate(jrow) if jrow else np.zeros(0, np.int64)
    pa, pb = np.full(len(k), np.nan), np.full(len(k), np.nan)
    pa[jr], pb[jr] = np.concatenate(ja) if ja else [], np.concatenate(jb) if jb else []
    has = ~np.isnan(pa)
    free, part = np.nonzero(~has)[0], np.nonzero(has)[0]
    orow = np.concatenate([free, part, part])
    oa = np.concatenate([a0[free], a0[part], pb[part]])
    ob = np.concatenate([b0[free], pa[part], b0[part]])
    keep = ob - oa > TOL_T
    cat = lambda x, dt: np.concatenate(x) if x else np.zeros(0, dt)
    joins = (cat(J[0], np.int64), cat(J[1], np.int64), cat(J[2], np.float64), cat(J[3], np.float64))
    return joins, (side[orow[keep]], oa[keep], ob[keep]), dict(stretches=len(starts), crowded=len(many))


# ============================================================================================================== STAGE 2b: THE GAP PASS
# (connect.md "General connection (the gap pass)", read in the program: 0x39fcc30 and its tasks; clips 0x207ef10; the after-emit section)
# Runs after the exact joins, before the step joins (the program's order: ConnectExactEdges, General, Welding, Horizontal). Every border
# edge e of the walkable surface tries to reach a floor edge facing it across a plan gap:
# - THE NEW FACES' PLANE contains e and is level across it: n = (-dz dx, -dz dy, dx^2 + dy^2) with e's direction (0x3a00960).
# - CANDIDATES (0x2093180): the pieces whose box meets e's strip (e moved gapQ along its outward normal; heights +- the step s). For a
#   piece f not parallel to the plane, each corner gets a zone by f's height over the plane: 0 at or under -s, 1 in (-s, 0], 2 in
#   (0, s], 3 over s; f's sides are split where they change zone; a part of a BORDER side of f (not e) is a candidate of TYPE 4 in
#   zone 1 and TYPE 2 in zone 2; and where f crosses the heights -s, 0 and s, that stretch of f is a TYPE 2 candidate too (its line
#   reversed: facing where f is higher). A piece parallel to the plane counts only if its first corner is within +-s; then all its
#   border sides are candidates, TYPE 2 if that corner is at or over the plane, else TYPE 4.
#   A candidate is kept only if it faces e (its outward normal against e's), has an end strictly on e's gap side (on e's line: kept
#   unless TYPE 4), and its box meets the strip. An edge with no TYPE 2 or 4 candidate makes nothing.
# - WALLS, TYPE 1 (0x3a04340): the level's triangles over the strip (every input triangle: floor or not, walkable or not), the part of
#   each between the plane raised by the step and the plane raised by e's face's clearance (overlay 3: 4.0 m, LowCeiling 1.75 m); its
#   sides seen from above, except a side wholly behind e. (The clearance test and the lowest-corner state are read in the code; which
#   sides of the clipped part are added: read, connect.md section 3. A vertical wall adds its own trace where it reaches into the band.)
# - THE GAP LINE, TYPE 1: e moved gapQ N / |(a, b)| out, N = trunc(float32 sqrt(a^2 + b^2)) of e's line (0x2095da0); e itself TYPE 3.
# - THE SWEEP (0x2096c80): along e, between events (ends and crossings), the segments in order out from e; segments on one line are one,
#   of the lowest type. The top: the nearest above e; none, or TYPE 1: no face; while it is TYPE 4 and the next exists and is not TYPE 1,
#   the next. A TYPE 2 or 4 top gives one face for the stretch: from e to the top's line, its corners on the new plane. A segment
#   lying on e's own line merges with e and keeps the lower type, so a wall or floor edge there means no face over that stretch.
# - THE CLIPS (0x207ef10 twice, s = 2 step + 1): the new faces clip each other, then the main faces; a clipper takes away the part of a
#   face it lies over by more than 0 and at most s (one on the same plane: always in clip 2; in clip 1 a tie-break, here the later face).
# - JOINS: a new face's edge on e joins e, its top edge the candidate's edge, its sides its neighbours (the step joins, connect()).
# Ours works on the stage 1 pieces and their joins (connect()), which already hold the step joins: a step-joined side still counts as a
# border side for the candidates, as it is in the program at this point; only open sides are e (a step edge's own pass makes nothing:
# its partner lies on its line). The new faces are triangles (a quad cut on a diagonal) so that stage 1's cutter takes them as it is.
# NOT YET FAST (measured 2026-11-23): one Python loop per border edge, 13 s for Dark Link's room, 310 s for Dodongo's Cavern (343 K
# edges). It is to go native as the program's own is (navsimp.cpp's way) once its rules are proven on the maps.
GAP_Q = 14                   # (floor(maxGapWidth x 128): not in the program for offline maps; the game's maps allow 14 to 22 (connect.md
                             # Q4). The smallest is used until the build setting is known: labelled)
GAP_S = 2 * STEP_Q + 1       # (the clips' height band: (step << 1) | 1, code 0x39ee94c)
CLEAR_Q = (512, 224)         # (face overlay 3 by label: the tallest clearance the face is clear under, 4.0 m / 1.75 m: connect.md)
G_TOL = 1e-9                 # (quanta: floating point's "exactly")


class _BoxGrid:
    """boxes (n, 4: x lo, x hi, z lo, z hi) in cells of `size`; query(box) -> the ids whose cells meet it (a superset)"""

    def __init__(self, box, size):
        self.size = size
        c = np.floor(box / size).astype(np.int64)
        w, h = c[:, 1] - c[:, 0] + 1, c[:, 3] - c[:, 2] + 1
        n = w * h
        i = np.repeat(np.arange(len(box)), n)
        k = _ramp(n)
        key = ((c[i, 0] + k % w[i]) << 32) + (c[i, 2] + k // w[i])
        o = np.argsort(key, kind="stable")
        self.key, self.id = key[o], i[o]

    def query(self, b):
        c = np.floor(np.asarray(b) / self.size).astype(np.int64)
        out = []
        for cx in range(int(c[0]), int(c[1]) + 1):
            lo = np.searchsorted(self.key, (cx << 32) + int(c[2]))
            hi = np.searchsorted(self.key, (cx << 32) + int(c[3]), "right")
            out.append(self.id[lo:hi])
        return np.unique(np.concatenate(out)) if out else np.zeros(0, np.int64)


def _wall_parts(T3, zn, lo, hi):
    """the part of each 3D triangle (corners (3, 3): x, y up, z) whose height over the plane zn(x, z) is over lo and at most hi -> its
    corners seen from above [(k, 2)] (none: empty)"""
    P = [np.array([c[0], c[2]]) for c in T3]
    hv = [c[1] - zn(c[0], c[2]) for c in T3]
    for bound, keep_above in ((lo, True), (hi, False)):
        Q, hq = [], []
        n = len(P)
        for j in range(n):
            a, b, ha, hb = P[j], P[(j + 1) % n], hv[j], hv[(j + 1) % n]
            ina = ha > bound if keep_above else ha <= bound
            inb = hb > bound if keep_above else hb <= bound
            if ina:
                Q.append(a); hq.append(ha)
            if ina != inb:
                t = (bound - ha) / (hb - ha)
                Q.append(a + (b - a) * t); hq.append(bound)
        P, hv = Q, hq
        if len(P) < 2: return []
    return P


def _gap_setup(U, S, joins, open_):
    """what the gap pass's search needs of the surface: the open parts, each side's border parts, (piece, corner) -> side"""
    ia, ib, j0, j1 = joins
    os_, oa, ob = open_
    # each side's border parts for the candidates: open parts, and step-joined parts (heights apart: borders until the step joins)
    step = np.abs(_h_at(S, ia, j0) - _h_at(S, ib, j0)) + np.abs(_h_at(S, ia, j1) - _h_at(S, ib, j1)) > 1e-6
    bs = np.concatenate([os_, ia[step], ib[step]])
    ba = np.concatenate([oa, j0[step], j0[step]])
    bb = np.concatenate([ob, j1[step], j1[step]])
    o = np.argsort(bs, kind="stable")
    bs, ba, bb = bs[o], ba[o], bb[o]
    K_ = U.poly.shape[1]
    side_at = np.full(len(U.poly) * K_, -1, np.int64)
    side_at[S.piece * K_ + S.corner] = np.arange(len(S.piece))      # (one side a corner: sides() keeps a corner's side once)
    fwd = S.t1 > S.t0

    def pt(i, t):
        return S.p[i] + (S.q[i] - S.p[i]) * ((t - S.t0[i]) / (S.t1[i] - S.t0[i]))
    return dict(os=os_, oa=oa, ob=ob, ba=ba, bb=bb, bfirst=np.searchsorted(bs, np.arange(len(S.t0))),
                blast=np.searchsorted(bs, np.arange(len(S.t0)), "right"), side_at=side_at, fwd=fwd, pt=pt)


def _gap_edge(U, S, G_, k, gap_q):
    """open part k's frame: its side i, start t, way, its ends A and B, direction u, outward normal, heights, slope, length, reach, piece"""
    i, ta, tb = int(G_["os"][k]), float(G_["oa"][k]), float(G_["ob"][k])
    fwd = bool(G_["fwd"][i])
    st_, en_ = (ta, tb) if fwd else (tb, ta)
    Ae, Be = G_["pt"](i, st_), G_["pt"](i, en_)
    hA, hB = float(_h_at(S, i, st_)), float(_h_at(S, i, en_))
    sg_ = 1.0 if fwd else -1.0
    u = S.dir[i] * sg_                            # (e's way along its line: the line's own direction, shared by every side on it)
    L = abs(en_ - st_)
    ln = U.lines[S.line[i]]
    nab = math.hypot(ln[0], ln[1])
    whole = float(ln[0]).is_integer() and float(ln[1]).is_integer()
    reach = gap_q * (math.trunc(float(np.float32(math.sqrt(ln[0] ** 2 + ln[1] ** 2)))) / nab if whole and nab >= 1 else 1.0)
    return dict(i=i, ta=ta, tb=tb, st=st_, en=en_, sg=sg_, A=Ae, B=Be, u=u, out=np.array([u[1], -u[0]]), hA=hA, hB=hB,
                slope=(hB - hA) / L if L > 0 else 0.0, L=L, reach=reach, own=S.piece[i])


def _gap_load():
    import ctypes
    lib = _load()
    if not hasattr(lib, "_gap"):
        f64p, i64p, i64, dbl = ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int64), ctypes.c_int64, ctypes.c_double
        lib.ng_gap.restype = ctypes.c_void_p
        lib.ng_gap.argtypes = ([i64p, f64p, f64p, i64] + [f64p] * 7 + [i64p, i64p] + [i64p] * 3 + [f64p, f64p] +
                               [f64p, i64p, i64p, ctypes.POINTER(ctypes.c_uint8), i64, i64] + [f64p, f64p, f64p, i64, f64p] + [dbl] * 6 +
                               [ctypes.c_int])
        lib.ng_gap_count.restype = i64
        lib.ng_gap_count.argtypes = [ctypes.c_void_p, i64p]
        lib.ng_gap_fetch.argtypes = [ctypes.c_void_p, i64p, f64p, i64p]
        lib.ng_gap_free.argtypes = [ctypes.c_void_p]
        lib._gap = True
    return lib


def _gap_find_native(U, S, G_, gap_q, threads=0):
    """the new faces' records [(k, x0, x1, wt0, wt1, type, line id or ("L", f, level, gx, gz, c))] and the counts, in native code
    (native/navgap.cpp): the same walk as _gap_find_py"""
    import ctypes
    lib = _gap_load()
    a = lambda x, t=np.float64: np.ascontiguousarray(x, t)
    f64 = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_double))
    i64 = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_int64))
    (os_, oa, ob, p, q, t0, t1, dr, h0, h1, line, piece, side_at, bfirst, blast, ba, bb, poly, cnt, face, label, N, D, T, lines) = (
        a(G_["os"], np.int64), a(G_["oa"]), a(G_["ob"]), a(S.p), a(S.q), a(S.t0), a(S.t1), a(S.dir), a(S.h0), a(S.h1),
        a(S.line, np.int64), a(S.piece, np.int64), a(G_["side_at"], np.int64), a(G_["bfirst"], np.int64), a(G_["blast"], np.int64),
        a(G_["ba"]), a(G_["bb"]), a(U.poly), a(U.cnt, np.int64), a(U.face, np.int64), a(U.label, np.uint8),
        a(U.N), a(U.D), a(U.T), a(U.lines))
    h = lib.ng_gap(i64(os_), f64(oa), f64(ob), len(os_), f64(p), f64(q), f64(t0), f64(t1), f64(dr), f64(h0), f64(h1), i64(line), i64(piece),
                   i64(side_at), i64(bfirst), i64(blast), f64(ba), f64(bb), f64(poly), i64(cnt), i64(face),
                   label.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)), len(poly), poly.shape[1], f64(N), f64(D), f64(T), len(T), f64(lines),
                   float(gap_q), float(STEP_Q), float(CLEAR_Q[0]), float(CLEAR_Q[1]), float(TOL_T), float(G_TOL), int(threads))
    try:
        c = np.zeros(3, np.int64)
        n = int(lib.ng_gap_count(h, i64(c)))
        kk, dd, ii = np.zeros(n, np.int64), np.zeros((n, 7)), np.zeros((n, 4), np.int64)
        lib.ng_gap_fetch(h, i64(kk), f64(dd), i64(ii))
    finally:
        lib.ng_gap_free(h)
    lev3 = (-float(STEP_Q), 0.0, float(STEP_Q))
    found = [(k, x0, x1, w0, w1, ty, lid if lid >= 0 else ("L", f, lev3[kv], gx, gz, cc))
             for k, (x0, x1, w0, w1, gx, gz, cc), (ty, lid, f, kv) in zip(kk.tolist(), dd.tolist(), ii.tolist())]
    return found, dict(edges=int(c[0]), with_candidates=int(c[1]), walls=int(c[2]))


def _gap_find_py(U, S, G_, gap_q, trace=None):
    """the reference search (numpy and Python, one edge at a time): the same records as _gap_find_native"""
    s_ = float(STEP_Q)
    os_, oa, ob, ba, bb, bfirst, blast, side_at, fwd, pt = (G_[k] for k in ("os", "oa", "ob", "ba", "bb", "bfirst", "blast", "side_at", "fwd", "pt"))
    K_ = U.poly.shape[1]
    pbox = np.stack(_boxes(U.poly, U.cnt), 1)
    pgrid = _BoxGrid(pbox, 256.0)
    Tq = U.T.astype(np.float64)
    tbox = np.stack([Tq[:, :, 0].min(1), Tq[:, :, 0].max(1), Tq[:, :, 2].min(1), Tq[:, :, 2].max(1)], 1)
    tgrid = _BoxGrid(tbox, 256.0)
    Nf, Df = U.N.astype(np.float64), U.D.astype(np.float64)
    found = []
    info = dict(edges=0, with_candidates=0, walls=0)
    for k in range(len(os_)):
        i, ta, tb = int(os_[k]), float(oa[k]), float(ob[k])
        if tb - ta <= TOL_T: continue
        fr = _gap_edge(U, S, G_, k, gap_q)
        Ae, Be = fr["A"], fr["B"]
        if float(np.hypot(*(Be - Ae))) <= TOL_T: continue
        info["edges"] += 1
        u, out, L, reach, hA, hB, slope = fr["u"], fr["out"], fr["L"], fr["reach"], fr["hA"], fr["hB"], fr["slope"]
        G = np.array([Ae, Be, Ae + out * reach, Be + out * reach])
        sbox = (G[:, 0].min(), G[:, 0].max(), G[:, 1].min(), G[:, 1].max())
        zn = lambda x, z: hA + slope * ((x - Ae[0]) * u[0] + (z - Ae[1]) * u[1])
        zlo, zhi = min(hA, hB) - s_, max(hA, hB) + s_
        segs = []                                     # (P0, P1, type, line id)
        own = S.piece[i]
        for f in pgrid.query(sbox):
            b = pbox[f]
            if b[0] > sbox[1] or b[1] < sbox[0] or b[2] > sbox[3] or b[3] < sbox[2]: continue
            P = U.poly[f, :U.cnt[f]]
            fc = U.face[f]
            gx = -Nf[fc, 0] / Nf[fc, 1] - slope * u[0]
            gz = -Nf[fc, 2] / Nf[fc, 1] - slope * u[1]
            g0 = Df[fc] / Nf[fc, 1] - hA + slope * (Ae[0] * u[0] + Ae[1] * u[1])
            dz = g0 + gx * P[:, 0] + gz * P[:, 1]
            par = abs(gx) < 1e-9 and abs(gz) < 1e-9
            if par and not (-s_ <= dz[0] <= s_): continue

            def border_parts(cn):
                si = int(side_at[int(f) * K_ + cn])
                if si < 0: return []
                out_ = []
                for r in range(bfirst[si], blast[si]):
                    a_, b_ = float(ba[r]), float(bb[r])
                    if si == i and min(b_, tb) - max(a_, ta) > TOL_T: continue        # (e itself)
                    sa, sb = (a_, b_) if fwd[si] else (b_, a_)
                    out_.append((si, pt(si, sa), pt(si, sb)))
                return out_

            for cn in range(U.cnt[f]):
                for si, Q0, Q1 in border_parts(cn):
                    if par:
                        segs.append((Q0, Q1, 2 if dz[0] >= 0 else 4, int(S.line[si])))
                        continue
                    # split at the zone lines -s, 0, s
                    z0 = g0 + gx * Q0[0] + gz * Q0[1]
                    z1 = g0 + gx * Q1[0] + gz * Q1[1]
                    ts = [0.0, 1.0]
                    for lev in (-s_, 0.0, s_):
                        if (z0 - lev) * (z1 - lev) < 0: ts.append((lev - z0) / (z1 - z0))
                    ts.sort()
                    for t_a, t_b in zip(ts[:-1], ts[1:]):
                        if t_b - t_a <= 1e-12: continue
                        zm = z0 + (z1 - z0) * 0.5 * (t_a + t_b)
                        zone = 0 if zm <= -s_ else 1 if zm <= 0 else 2 if zm <= s_ else 3
                        if zone in (1, 2):
                            segs.append((Q0 + (Q1 - Q0) * t_a, Q0 + (Q1 - Q0) * t_b, 4 if zone == 1 else 2, int(S.line[si])))
            if not par:
                # each line L_k (heights -s, 0, s over the plane): the points where f's ring edges whose ends are in different zones
                # cross it, sorted along it, taken in pairs: each pair a stretch of it inside f (0x2097b40, 0x20951d0). A corner's zone
                # is the first k whose height it is at or under (a corner on a line belongs to the zone below it)
                gn = math.hypot(gx, gz)
                nrm = np.array([gx, gz]) / gn
                dirv = np.array([-nrm[1], nrm[0]])      # (the line reversed: its outward normal points where f is higher)
                lev3 = (-s_, 0.0, s_)
                zv = [next((kk for kk in range(3) if dz[j] <= lev3[kk] + G_TOL), 3) for j in range(len(P))]
                cross = ([], [], [])
                for j in range(len(P)):
                    j2 = (j + 1) % len(P)
                    za, zb = zv[j], zv[j2]
                    if za == zb: continue
                    for kk in range(min(za, zb), max(za, zb)):
                        da_, db_ = dz[j] - lev3[kk], dz[j2] - lev3[kk]
                        t_ = 0.0 if abs(da_) <= G_TOL else 1.0 if abs(db_) <= G_TOL else min(1.0, max(0.0, da_ / (da_ - db_)))
                        cross[kk].append(P[j] + (P[j2] - P[j]) * t_)
                for kk in range(3):
                    cp = sorted(cross[kk], key=lambda q_: float(q_ @ dirv))
                    for m_ in range(0, len(cp) - 1, 2):
                        Q0, Q1 = cp[m_], cp[m_ + 1]
                        if np.hypot(*(Q1 - Q0)) <= TOL_T: continue
                        segs.append((Q0, Q1, 2, ("L", int(f), lev3[kk], gx, gz, lev3[kk] - g0)))
        # the adder: faces e, an end on the gap side (on e's line: not TYPE 4), box meets the strip
        kept = []
        for Q0, Q1, ty, lid in segs:
            dv = Q1 - Q0
            ln_ = math.hypot(dv[0], dv[1])
            if ln_ <= TOL_T: continue
            nc = np.array([dv[1], -dv[0]]) / ln_          # (its outward normal: right of its way)
            if not (nc @ out < -1e-12): continue
            w0, w1 = (Q0 - Ae) @ out, (Q1 - Ae) @ out
            if not (w0 > G_TOL or w1 > G_TOL):
                if abs(w0) <= G_TOL and abs(w1) <= G_TOL and ty != 4: pass
                else: continue
            if max(Q0[0], Q1[0]) < sbox[0] or min(Q0[0], Q1[0]) > sbox[1] or max(Q0[1], Q1[1]) < sbox[2] or min(Q0[1], Q1[1]) > sbox[3]: continue
            kept.append((Q0, Q1, ty, lid))
        if trace is not None and k in trace: trace[k] = dict(side=i, A=Ae, B=Be, out=out, reach=reach, segs=list(segs), kept=list(kept), faces=[])
        if not kept: continue
        info["with_candidates"] += 1
        # walls
        clr = CLEAR_Q[int(U.label[own])]
        tc = tgrid.query(sbox)
        tc = tc[(tbox[tc, 0] <= sbox[1]) & (tbox[tc, 1] >= sbox[0]) & (tbox[tc, 2] <= sbox[3]) & (tbox[tc, 3] >= sbox[2])]
        Hc = Tq[tc, :, 1] - zn(Tq[tc, :, 0], Tq[tc, :, 2])
        tc = tc[(Hc.max(1) > s_) & (Hc.min(1) <= clr)]      # (only a triangle reaching into the band makes a wall)
        for t in tc:
            T3 = Tq[t]
            part = _wall_parts(T3, zn, s_, float(clr))
            if len(part) < 2: continue
            for j in range(len(part)):
                Q0, Q1 = part[j], part[(j + 1) % len(part)]
                if np.hypot(*(Q1 - Q0)) <= TOL_T: continue
                w0, w1 = (Q0 - Ae) @ out, (Q1 - Ae) @ out
                if (w0 < -G_TOL or w1 < -G_TOL) and not (w0 > G_TOL or w1 > G_TOL): continue
                kept.append((Q0, Q1, 1, None)); info["walls"] += 1
        # the sweep, in e's frame: s along e, w out from it
        sg = []
        for Q0, Q1, ty, lid in kept:
            s0, w0 = (Q0 - Ae) @ u, (Q0 - Ae) @ out
            s1, w1 = (Q1 - Ae) @ u, (Q1 - Ae) @ out
            if abs(s1 - s0) <= G_TOL: continue
            if s1 < s0: s0, w0, s1, w1 = s1, w1, s0, w0
            if s1 <= 0 or s0 >= L: continue
            if s0 < 0: w0, s0 = w0 + (w1 - w0) * (0 - s0) / (s1 - s0), 0.0
            if s1 > L: w1, s1 = w0 + (w1 - w0) * (L - s0) / (s1 - s0), L
            sg.append((s0, w0, s1, w1, ty, lid))
        sg.append((0.0, reach, L, reach, 1, None))
        sg.append((0.0, 0.0, L, 0.0, 3, None))
        br = {0.0, L}
        for a_ in sg:
            for x in (a_[0], a_[2]):
                if 0 < x < L: br.add(x)
        for p_ in range(len(sg)):
            for q_ in range(p_ + 1, len(sg)):
                a_, b_ = sg[p_], sg[q_]
                lo_, hi_ = max(a_[0], b_[0]), min(a_[2], b_[2])
                if hi_ - lo_ <= G_TOL: continue
                wa = lambda S_, x: S_[1] + (S_[3] - S_[1]) * (x - S_[0]) / (S_[2] - S_[0])
                da, db = wa(a_, lo_) - wa(b_, lo_), wa(a_, hi_) - wa(b_, hi_)
                if da * db < 0: br.add(lo_ + (hi_ - lo_) * da / (da - db))
        br = sorted(br)
        bkeep = [br[0]]
        for x in br[1:]:
            if x - bkeep[-1] > 1e-7: bkeep.append(x)
        br = bkeep
        perp = {}
        wv = lambda S_, x: S_[1] + (S_[3] - S_[1]) * (x - S_[0]) / (S_[2] - S_[0])
        for bi in range(len(br) - 1):
            x0, x1 = br[bi], br[bi + 1]
            xm = 0.5 * (x0 + x1)
            over = [a_ for a_ in sg if a_[0] <= x0 + 1e-7 and a_[2] >= x1 - 1e-7]
            # a segment on e's own line merges with e and keeps the lower type (0x209bf20): the top search then finds no TYPE 3
            # there (0x209b1e0) and makes no face over this stretch
            if any(a_[4] < 3 and abs(wv(a_, x0)) <= G_TOL and abs(wv(a_, x1)) <= G_TOL for a_ in over): continue
            act = [a_ for a_ in over if wv(a_, xm) > G_TOL]
            if not act: continue
            act.sort(key=lambda a_: wv(a_, xm))
            merged = []
            for a_ in act:
                if merged and abs(wv(merged[-1], x0) - wv(a_, x0)) <= 1e-7 and abs(wv(merged[-1], x1) - wv(a_, x1)) <= 1e-7:
                    if a_[4] < merged[-1][4]: merged[-1] = a_
                    continue
                merged.append(a_)
            c = 0
            if merged[c][4] == 1: continue
            while merged[c][4] == 4 and c + 1 < len(merged) and merged[c + 1][4] != 1: c += 1
            top = merged[c]
            if top[4] not in (2, 4): continue
            wt0, wt1 = wv(top, x0), wv(top, x1)
            if wt0 <= G_TOL and wt1 <= G_TOL: continue
            found.append((k, x0, x1, wt0, wt1, top[4], top[5]))
            if trace is not None and k in trace: trace[k]["faces"].append((x0, x1, wt0, wt1, top[4], top[5], [m_[4] for m_ in merged]))
    return found, info


def gap_pass(U, S, joins, open_, gap_q=GAP_Q, timing=None, trace=None, native=True):
    """THE GAP PASS above on stage 1's surface U with its sides S and joins (connect()) -> (Surface with the new faces added and the faces
    under them clipped, info). The new faces' planes are added to U's (T, N, D): one row per new triangle. The search for the new faces
    runs in native code (native/navgap.cpp) unless `native` is False or a `trace` is asked for (_gap_find_py, its reference)"""
    import time
    t0 = time.perf_counter()
    G_ = _gap_setup(U, S, joins, open_)
    if native and trace is None: found, info = _gap_find_native(U, S, G_, gap_q)
    else: found, info = _gap_find_py(U, S, G_, gap_q, trace)
    lines = [U.lines]
    nid = [len(U.lines)]

    def new_line(a, b, c):
        lines.append(np.array([[a, b, c]], np.float64))
        nid[0] += 1
        return nid[0] - 1

    tris, tri_e, tri_lab, tri_plane, tri_lid = [], [], [], [], []
    perp_all = {}
    info["faces"] = len(found)
    last_k = None
    for k, x0, x1, wt0, wt1, _ty, lid in found:
        if k != last_k:
            last_k, perp = k, {}
            fr = _gap_edge(U, S, G_, k, gap_q)
            i, st_, sg_, Ae, u, out, hA, slope, own = fr["i"], fr["st"], fr["sg"], fr["A"], fr["u"], fr["out"], fr["hA"], fr["slope"], fr["own"]
            gk = int(S.group[i])
        if True:
            # the face: (x0, 0) -> (x0, wt0) -> (x1, wt1) -> (x1, 0), counter-clockwise; its sides' lines
            for x in (x0, x1):
                if x not in perp:
                    # the side across e at x: the line through that point square to e's line, one id for every edge on e's line
                    # (two edges end to end on one line share it, so their new faces join there, as the program's exact lines do)
                    tg = st_ + sg_ * x
                    key = ("P", gk, round(tg, 6))
                    if key not in perp_all: perp_all[key] = new_line(S.dir[i][0], S.dir[i][1], tg)
                    perp[x] = perp_all[key]
            if isinstance(lid, tuple):
                key = ("L", k) + lid[1:3]
                if key not in perp: perp[key] = new_line(lid[3], lid[4], lid[5])
                lid = perp[key]
            corners = [(x0, 0.0, perp[x0]), (x0, wt0, lid), (x1, wt1, perp[x1]), (x1, 0.0, int(S.line[i]))]
            Pq = [(Ae + u * x + out * w, l_) for x, w, l_ in corners]
            # drop a corner where the top meets e (a triangle)
            if wt0 <= G_TOL: Pq = [Pq[0], Pq[2], Pq[3]]; Pq[0] = (Pq[0][0], lid)
            elif wt1 <= G_TOL: Pq = [Pq[0], Pq[1], Pq[3]]; Pq[1] = (Pq[1][0], lid)
            plane = (hA, slope, Ae, u)
            if len(Pq) == 4:
                dg = new_line(Pq[2][0][1] - Pq[0][0][1], Pq[0][0][0] - Pq[2][0][0],
                              (Pq[2][0][1] - Pq[0][0][1]) * Pq[0][0][0] + (Pq[0][0][0] - Pq[2][0][0]) * Pq[0][0][1])
                halves = [[Pq[0], Pq[1], (Pq[2][0], dg)], [(Pq[2][0], Pq[2][1]), Pq[3], (Pq[0][0], dg)]]
            else:
                halves = [Pq]
            for h_ in halves:
                a2 = ((h_[1][0] - h_[0][0])[0] * (h_[2][0] - h_[0][0])[1] - (h_[1][0] - h_[0][0])[1] * (h_[2][0] - h_[0][0])[0])
                if a2 <= 1e-9: continue
                tris.append(np.array([c_[0] for c_ in h_])); tri_lid.append([c_[1] for c_ in h_])
                tri_e.append(i); tri_lab.append(int(U.label[own])); tri_plane.append(plane)
    t1 = time.perf_counter()
    info["new_triangles"] = len(tris)
    out_ = Surface()
    if not tris:
        out_.poly, out_.cnt, out_.edge, out_.face, out_.label = U.poly, U.cnt, U.edge, U.face, U.label
        out_.lines, out_.T, out_.N, out_.D = U.lines, U.T, U.N, U.D
        out_.ninput = getattr(U, "ninput", len(U.T))
        info["time"] = t1 - t0
        if timing is not None: timing.update(info)
        return out_, info
    # the new triangles' planes and corners (quanta), one input row each
    nt0 = len(U.T)
    Tn, Nn, Dn = [], [], []
    for P, (hA, slope, Ae, u) in zip(tris, tri_plane):
        y = hA + slope * ((P[:, 0] - Ae[0]) * u[0] + (P[:, 1] - Ae[1]) * u[1])
        Tn.append(np.stack([P[:, 0], y, P[:, 1]], 1))
        dx, dz = u[0], u[1]
        # n = (-dh dx, 1, -dh dz) per unit run: the plane y = hA + slope ((x, z) - Ae) . u
        Nn.append([-slope * dx, 1.0, -slope * dz])
        Dn.append(hA - slope * (Ae[0] * dx + Ae[1] * dz))
    Tn, Nn, Dn = np.array(Tn), np.array(Nn), np.array(Dn)
    Tall = np.concatenate([U.T.astype(np.float64), Tn])
    Nall = np.concatenate([U.N.astype(np.float64), Nn])
    Dall = np.concatenate([U.D.astype(np.float64), Dn])
    Lall = np.concatenate(lines)
    nt = len(tris)
    # the new pieces, counter-clockwise (they are: e's piece is on e's left, the new face on its right, walked the other way round)
    k_ = max(U.poly.shape[1], 3)
    Pn = np.zeros((nt, k_, 2)); En = np.full((nt, k_), -1, np.int64)
    for j, (P, lids) in enumerate(zip(tris, tri_lid)):
        Pn[j, :3] = P; En[j, :3] = lids
    P_all = np.concatenate([_pad(U.poly, k_), Pn]); E_all = np.concatenate([_pad(U.edge, k_), En])
    C_all = np.concatenate([U.cnt, np.full(nt, 3, np.int64)])
    F_all = np.concatenate([U.face, nt0 + np.arange(nt)])
    lab_all = np.concatenate([U.label, np.array(tri_lab, np.uint8)])
    # THE CLIPS: every piece (main and new) against the new triangles over it (clip 1, then clip 2: one pass, the cutters the unclipped
    # new faces: their union is the same either way)
    tb_ = np.stack([Tn[:, :, 0].min(1), Tn[:, :, 0].max(1), Tn[:, :, 2].min(1), Tn[:, :, 2].max(1)], 1)
    Bx = np.stack(_boxes(P_all, C_all), 1)
    agrid = _BoxGrid(Bx, 256.0)
    pf, pb = [], []
    for j in range(nt):
        c_ = agrid.query(tb_[j])
        c_ = c_[(Bx[c_, 0] < tb_[j, 1]) & (Bx[c_, 1] > tb_[j, 0]) & (Bx[c_, 2] < tb_[j, 3]) & (Bx[c_, 3] > tb_[j, 2]) & (F_all[c_] != nt0 + j)]
        pf.append(c_); pb.append(np.full(len(c_), j))
    pf = np.concatenate(pf) if pf else np.zeros(0, np.int64)
    pb = np.concatenate(pb) if pb else np.zeros(0, np.int64)
    tid = np.full((len(Tall), 3), -1, np.int64)
    tid[nt0:] = np.array([[l_[0], l_[1], l_[2]] for l_ in tri_lid])
    # (_cutters wants the blocker's sides in the order its corners go counter-clockwise: they are)
    Hs, Hid, M, box, new, nid2 = _cutters(Tall, Nall, Dall, F_all[pf], nt0 + pb, GAP_S / Q, tid, len(Lall))
    Lall = np.concatenate([Lall, new])
    o = np.argsort(pf, kind="stable")
    rows = o[M[o] > 0]
    counts = np.bincount(pf[rows], minlength=len(P_all))
    starts = np.cumsum(counts) - counts
    Po, Co, Eo, un, lo = _rounds(P_all, C_all, E_all, np.arange(len(P_all)), lab_all, Hs[rows], Hid[rows], M[rows], box[rows], starts, counts)
    t2 = time.perf_counter()
    out_.poly, out_.cnt, out_.edge, out_.face, out_.label = Po, Co, Eo, F_all[un], lo
    out_.lines, out_.T, out_.N, out_.D = Lall, Tall, Nall, Dall
    out_.ninput = getattr(U, "ninput", len(U.T))
    info.update(time_find=t1 - t0, time_clip=t2 - t1, pieces_in=len(U.poly), pieces_out=len(Po))
    if timing is not None: timing.update(info)
    return out_, info


# ============================================================================================================== STAGE 2c: FILL HOLES
# (connect.md Q3, read in the program: FindLoops 0x20ab5e0, the fillable test 0x20a5360, the fill 0x3a0bfc0) Runs after the gap pass
# and the joins. Every border loop is walked (the next border edge round the corner, 0x1fa9ba0). A loop is filled when:
# - its box (the loop's points) is at most gapQ across both ways seen from above, and at most stepQ tall;
# - it is a hole (wound against the faces), and simple;
# - nothing of the level touches the space over it: the hole seen from above, from its lowest point + stepQ up to its lowest point + the
#   tallest clearance of the faces round it (face overlay 3: 4.0 m plain, 1.75 m LowCeiling), the lowest point taken as
#   trunc(minZ - a hair) (0x1fbe420: an exact separating-axis test of each level triangle against that closed prism; touching blocks).
# Then the loop becomes a new face. The program cuts the hole into convex pieces and tests each; a triangle touching any piece touches the
# hole, so the answer is the hole's own, whatever the cut: ours cuts it by ear clipping. Ours makes the new face as those triangles, each
# on the plane of its three corners (the program's face keeps the loop's corners with their heights).
# Not known (connect.md): the edge flag that stops a loop (no flagged edges here yet); the new face's overlay 3: ours gives it LowCeiling
# only when every face round it is LowCeiling (what the clearance test checked), a guess.
# Ours walks the loops on our pieces' border parts (connect()'s open parts) as the program's walk goes round a corner through the faces:
# from a part's end along its piece to the side leaving that point, over each join there to the partner piece, until a border part.
def _ear_clip(P):
    """counter-clockwise simple polygon (n, 2) -> triangles [(i, j, k)], counter-clockwise (ear clipping)"""
    idx = list(range(len(P)))
    out = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    while len(idx) > 3:
        n = len(idx)
        for m in range(n):
            a, b, c = idx[(m - 1) % n], idx[m], idx[(m + 1) % n]
            if cross(P[a], P[b], P[c]) <= 0: continue
            if any(cross(P[a], P[b], P[q]) >= 0 and cross(P[b], P[c], P[q]) >= 0 and cross(P[c], P[a], P[q]) >= 0
                   for q in idx if q not in (a, b, c)): continue
            out.append((a, b, c))
            idx.pop(m)
            break
        else:
            return out      # (no ear: a degenerate polygon, the rest left out)
    out.append(tuple(idx))
    return out


def _prism_hit(T3, poly, lo, hi):
    """(t,) True where 3D triangles T3 (t, 3, 3: x, y up, z) touch the closed prism over the convex counter-clockwise polygon poly (k, 2: x,
    z) from height lo to hi: no axis separates them strictly (the prism's faces, the triangle's plane, the edge crosses)"""
    if not len(T3): return np.zeros(0, bool)
    k = len(poly)
    C = np.concatenate([np.stack([poly[:, 0], np.full(k, lo), poly[:, 1]], 1), np.stack([poly[:, 0], np.full(k, hi), poly[:, 1]], 1)])
    pe = np.roll(poly, -1, 0) - poly

    def sep(ax):
        a = np.broadcast_to(ax, (len(T3), 3))
        tp = np.einsum("tvc,tc->tv", T3, a)
        cp = np.einsum("vc,tc->tv", C, a)
        tol = 1e-9 * (1 + np.abs(cp).max(1))
        return (tp.max(1) < cp.min(1) - tol) | (cp.max(1) < tp.min(1) - tol)

    hit = np.ones(len(T3), bool)
    for ax in [np.array([0.0, 1.0, 0.0])] + [np.array([e[1], 0.0, -e[0]]) for e in pe]:
        hit &= ~sep(ax)
    te = np.roll(T3, -1, 1) - T3
    hit &= ~sep(np.cross(te[:, 0], te[:, 1]))
    for j in range(3):
        for d in [np.array([0.0, 1.0, 0.0])] + [np.array([e[0], 0.0, e[1]]) for e in pe]:
            ax = np.cross(te[:, j], d)
            ok = np.linalg.norm(ax, axis=1) > 1e-12
            hit &= ~(sep(np.where(ok[:, None], ax, [0.0, 1.0, 0.0])) & ok)
    return hit


def _simple(P):
    """True when the closed polygon P (n, 2) has no corner twice and no two sides crossing"""
    m = len(P)
    if len({(round(float(x), 6), round(float(z), 6)) for x, z in P}) < m: return False
    for i in range(m):
        p1, p2 = P[i], P[(i + 1) % m]
        for j in range(i + 2, m):
            if i == 0 and j == m - 1: continue
            p3, p4 = P[j], P[(j + 1) % m]
            d1 = (p4[0] - p3[0]) * (p1[1] - p3[1]) - (p4[1] - p3[1]) * (p1[0] - p3[0])
            d2 = (p4[0] - p3[0]) * (p2[1] - p3[1]) - (p4[1] - p3[1]) * (p2[0] - p3[0])
            d3 = (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])
            d4 = (p2[0] - p1[0]) * (p4[1] - p1[1]) - (p2[1] - p1[1]) * (p4[0] - p1[0])
            if d1 * d2 < 0 and d3 * d4 < 0: return False
    return True


def fill_holes(U, S, joins, open_, gap_q=GAP_Q, timing=None):
    """FILL HOLES above on a surface U with its sides S and joins (connect()) -> (Surface with the filled holes added, info)"""
    import time
    t0 = time.perf_counter()
    os_, oa, ob = open_
    fwd = S.t1 > S.t0
    n = len(os_)
    st_ = np.where(fwd[os_], oa, ob)
    en_ = np.where(fwd[os_], ob, oa)

    def pts(t):
        f_ = (t - S.t0[os_]) / (S.t1[os_] - S.t0[os_])
        return S.p[os_] + (S.q[os_] - S.p[os_]) * f_[:, None]

    A, B = pts(st_), pts(en_)
    # the walk round a corner through the faces (0x1fa9ba0): from the end of a border part, along its piece to the side leaving that
    # point; where that is joined, over the join to the partner piece, and on from the partner's side; until a border part leaves it.
    # Each side's parts in its own way (w = t along it, made to grow): its open parts and its joins
    sgn = np.where(fwd, 1.0, -1.0)
    w0, w1 = sgn * S.t0, sgn * S.t1
    parts = {}
    for k in range(n):
        i = int(os_[k]); parts.setdefault(i, []).append((sgn[i] * st_[k], sgn[i] * en_[k], 0, k))
    ja, jb, j0, j1 = joins
    for x, y in ((ja, jb), (jb, ja)):
        for i, j, a_, b_ in zip(x.tolist(), y.tolist(), j0.tolist(), j1.tolist()):
            ws, we = sorted((sgn[i] * a_, sgn[i] * b_))
            parts.setdefault(i, []).append((ws, we, 1, j))
    side_of = {(int(pc), int(cn)): i for i, (pc, cn) in enumerate(zip(S.piece.tolist(), S.corner.tolist()))}

    def next_side(i):
        pc, c = int(S.piece[i]), int(S.corner[i])
        m = int(U.cnt[pc])
        for d in range(1, m + 1):
            j = side_of.get((pc, (c + d) % m))
            if j is not None: return j
        return -1

    def nxt(k):
        i, w = int(os_[k]), float(sgn[os_[k]] * en_[k])
        for _ in range(256):
            if w >= w1[i] - TOL_T:
                i = next_side(i)
                if i < 0: return -1
                w = float(w0[i])
                continue
            hit = None
            for ws, we, kind, ref in parts.get(i, ()):
                if ws <= w + TOL_T and we > w + TOL_T:
                    hit = (kind, ref)
                    if kind == 0: break
            if hit is None: return -1
            if hit[0] == 0: return hit[1]
            j = hit[1]
            w = float(sgn[j] * sgn[i] * w)      # (the same point along the line, in the partner's way: it arrives there)
            i = j
        return -1

    hA = _h_at(S, os_, st_)
    seen = np.zeros(n, bool)
    info = dict(loops=0, small=0, holes=0, blocked=0, filled=0)
    new_tris, new_lid, new_lab = [], [], []
    nin = getattr(U, "ninput", len(U.T))
    Tin = U.T[:nin].astype(np.float64)
    tbox = np.stack([Tin[:, :, 0].min(1), Tin[:, :, 0].max(1), Tin[:, :, 2].min(1), Tin[:, :, 2].max(1)], 1)
    tgrid = None
    for k0 in range(n):
        if seen[k0]: continue
        loop, k = [], k0
        while k >= 0 and not seen[k]:
            seen[k] = True
            loop.append(k)
            k = nxt(k)
        info["loops"] += 1
        if k != k0 or len(loop) < 3: continue      # (not closed back on itself)
        L_ = np.array(loop)
        P, H = A[L_], hA[L_]
        if P[:, 0].max() - P[:, 0].min() > gap_q or P[:, 1].max() - P[:, 1].min() > gap_q or H.max() - H.min() > STEP_Q: continue
        info["small"] += 1
        if float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])) >= 0: continue      # (an outer border)
        Pr, Hr = P[::-1].copy(), H[::-1].copy()      # (the hole the faces' way round: counter-clockwise)
        m_ = len(Pr)
        if not _simple(Pr): continue
        info["holes"] += 1
        labs = U.label[S.piece[os_[L_]]]
        clr = max(CLEAR_Q[int(l_)] for l_ in labs)
        mz = float(H.min())
        base = math.trunc(mz - 1e-9 * max(1.0, abs(mz)))
        lo, hi = base + STEP_Q, base + clr
        tris = _ear_clip(Pr)
        if tgrid is None: tgrid = _BoxGrid(tbox, 256.0)
        bx = (Pr[:, 0].min(), Pr[:, 0].max(), Pr[:, 1].min(), Pr[:, 1].max())
        tc = tgrid.query(bx)
        tc = tc[(tbox[tc, 0] <= bx[1]) & (tbox[tc, 1] >= bx[0]) & (tbox[tc, 2] <= bx[3]) & (tbox[tc, 3] >= bx[2])]
        T3 = Tin[tc]
        T3 = T3[(T3[:, :, 1].max(1) >= lo) & (T3[:, :, 1].min(1) <= hi)]      # (wholly over the top or under the bottom: out)
        if any(_prism_hit(T3, Pr[list(t_)], lo, hi).any() for t_ in tris):
            info["blocked"] += 1
            continue
        info["filled"] += 1
        # the reversed loop's side j (corner j to j + 1) is the loop's part m - 2 - j run the other way: its line
        lid_r = [int(S.line[os_[L_[(m_ - 2 - j) % m_]]]) for j in range(m_)]
        lab = 1 if (labs == 1).all() else 0
        for t_ in tris:
            new_tris.append(np.stack([Pr[list(t_), 0], Hr[list(t_)], Pr[list(t_), 1]], 1))
            new_lid.append([(lid_r[t_[q]] if (t_[(q + 1) % 3] - t_[q]) % m_ == 1 else -2) for q in range(3)])
            new_lab.append(lab)
    info["time"] = time.perf_counter() - t0
    out = Surface()
    out.ninput = nin
    if not new_tris:
        out.poly, out.cnt, out.edge, out.face, out.label = U.poly, U.cnt, U.edge, U.face, U.label
        out.lines, out.T, out.N, out.D = U.lines, U.T, U.N, U.D
        if timing is not None: timing.update(info)
        return out, info
    Tn = np.array(new_tris)
    Nn = np.cross(Tn[:, 1] - Tn[:, 0], Tn[:, 2] - Tn[:, 0])
    Nn = np.where(Nn[:, 1:2] < 0, -Nn, Nn)
    Dn = (Nn * Tn[:, 0]).sum(1)
    lines = [U.lines]
    nid = len(U.lines)
    En = np.array(new_lid, np.int64)
    diag = {}
    for r, c in zip(*np.nonzero(En == -2)):      # (a diagonal: a line of its own, shared by the two triangles on it)
        p_, q_ = Tn[r, c, [0, 2]], Tn[r, (c + 1) % 3, [0, 2]]
        key = tuple(sorted([(round(p_[0], 6), round(p_[1], 6)), (round(q_[0], 6), round(q_[1], 6))]))
        if key not in diag:
            a, b = q_[1] - p_[1], p_[0] - q_[0]
            lines.append(np.array([[a, b, a * p_[0] + b * p_[1]]]))
            diag[key] = nid
            nid += 1
        En[r, c] = diag[key]
    k_ = max(U.poly.shape[1], 3)
    Pn = np.zeros((len(Tn), k_, 2)); Pn[:, :3] = Tn[:, :, [0, 2]]
    Enp = np.full((len(Tn), k_), -1, np.int64); Enp[:, :3] = En
    out.poly = np.concatenate([_pad(U.poly, k_), Pn]); out.edge = np.concatenate([_pad(U.edge, k_), Enp])
    out.cnt = np.concatenate([U.cnt, np.full(len(Tn), 3, np.int64)])
    out.face = np.concatenate([U.face, len(U.T) + np.arange(len(Tn))])
    out.label = np.concatenate([U.label, np.array(new_lab, np.uint8)])
    out.lines = np.concatenate(lines)
    out.T = np.concatenate([U.T.astype(np.float64), Tn])
    out.N = np.concatenate([U.N.astype(np.float64), Nn])
    out.D = np.concatenate([U.D.astype(np.float64), Dn])
    info["new_triangles"] = len(Tn)
    if timing is not None: timing.update(info)
    return out, info


# ============================================================================================================== STAGE 3: SNAP ROUNDING
# (erosion.md section 3, read in the program: hkaiNavMeshGenerationSnapRounding, 0x1fd4c20) The surface is put on the 1/128 m grid, seen
# from above. Every corner goes to the middle of its pixel (pixel k holds k - 1/2 <= x < k + 1/2: floor(x + 1/2)); every pixel holding a
# corner is HOT, and an edge that runs through a hot pixel is bent through its middle. Each point keeps its own height, rounded the same
# way (a bent point: the edge's height at the point of the edge nearest the pixel's middle), so floors on different levels never share a
# corner; a pixel gets one corner per height in it. Only pieces joined to each other bend each other (the program's groups: a separate
# floor above or below never does). Both sides of a joined edge keep their own heights (a step keeps its two), and the parts of a bent
# edge stay joined to the parts of its partner.
# Not yet as the program: our corners are floating point numbers, the program's exact fractions, so a point within about 1e-9 quanta of a
# pixel's border can round the other way (a few in a map, under a quantum each). Our pieces are convex parts of the program's faces, so
# the corners where our pieces meet inside a face are hot pixels the program does not have (they bend an edge by under a quantum).
# The loops made faces as the program does (code, erosion.md section 3 "Pieces at a hot pixel" and "Loops at a hot pixel"): an edge with
# both ends in one pixel makes no part, so the corner there is the next edge's start with its own height; a loop that comes back to a
# point seen from above is split there (heights not compared); a loop of two edges is dropped and its neighbours joined, one loop at a
# time as the program finds them, so two flattened faces side by side leave their outer neighbours joined (no slit); every longer
# loop is a face. Guesses (labelled, erosion.md section 3 "Open"): which borders of a pixel count when an edge only touches it (here:
# the half-open square, as the program's end-point test); a joined edge is cut only where its partner changes.
SNAP_G = 64                  # (quanta: HOW IT STAYS FAST, the cells hot pixels are looked up in)
TOL_H = 1e-3                 # (quanta: heights at one point this close are one height, the corner the faces meeting there share)


class Mesh:
    """a surface on the 1/128 m grid, faces with their edges' partners. V (v, 3) int64 corners: x, z seen from above and y the height
    (quanta). Face f's corners are ev[fs[f] : fs[f] + fn[f]], counter-clockwise seen from above; its edge i runs from its corner i to
    its corner i + 1 (the last to the first). opp (e,) the edge each edge is joined to (-1: a border). face (f,) the input triangle,
    label (f,) 0 plain, 1 LowCeiling, region (f,) the joined region (its smallest piece number before snapping)."""

    def area(self):
        """(f,) each face's area seen from above, quanta squared"""
        x, z = self.V[self.ev, 0].astype(np.float64), self.V[self.ev, 1].astype(np.float64)
        nx = np.arange(len(self.ev)) + 1
        last = self.fs + self.fn - 1
        nx[last] = self.fs
        return 0.5 * np.bincount(np.repeat(np.arange(len(self.fs)), self.fn), x * z[nx] - x[nx] * z, len(self.fs))


def _contain(qs, qt, rs, r0, r1):
    """for points (side qs, t qt) the interval (side rs, r0 <= t <= r1) of the same side holding each (the intervals of one side do not
    overlap) -> (q,) the interval's index, -1: none"""
    m = len(rs)
    side = np.concatenate([rs, qs])
    t = np.concatenate([r0, qt])
    kind = np.concatenate([np.zeros(m, np.int8), np.ones(len(qs), np.int8)])
    o = np.lexsort((kind, t, side))
    pos = np.where(o < m, np.arange(len(o)), -1)
    last = np.maximum.accumulate(pos)
    r = np.where(last >= 0, o[np.maximum(last, 0)], -1)
    isq = o >= m
    q, rr = o[isq] - m, r[isq]
    ok = rr >= 0
    ok[ok] = (rs[rr[ok]] == qs[q[ok]]) & (qt[q[ok]] <= r1[rr[ok]] + TOL_T)
    out = np.full(len(qs), -1, np.int64)
    out[q[ok]] = rr[ok]
    return out


def _ramp(c):
    """0 .. c[i] - 1 for each i, one after another"""
    return np.arange(int(c.sum())) - np.repeat(np.cumsum(c) - c, c)


def _seg_cells(a, b, g):
    """the cells of side g each segment a -> b (n, 2) runs through -> (segment (k,), cx, cz)"""
    n = len(a)
    d = b - a
    parts_s, parts_t = [np.arange(n), np.arange(n)], [np.zeros(n), np.ones(n)]
    for ax in (0, 1):
        g0 = np.floor(np.minimum(a[:, ax], b[:, ax]) / g)
        c = (np.floor(np.maximum(a[:, ax], b[:, ax]) / g) - g0).astype(np.int64)
        s = np.repeat(np.arange(n), c)
        k = np.repeat(g0 + 1, c) + _ramp(c)
        parts_s.append(s)
        parts_t.append((k * g - a[s, ax]) / d[s, ax])
    s, t = np.concatenate(parts_s), np.concatenate(parts_t)
    o = np.lexsort((t, s))
    s, t = s[o], t[o]
    m = s[1:] == s[:-1]
    s, tm = s[:-1][m], 0.5 * (t[:-1][m] + t[1:][m])
    p = a[s] + d[s] * tm[:, None]
    return s, np.floor(p[:, 0] / g).astype(np.int64), np.floor(p[:, 1] / g).astype(np.int64)


def _hits(a, b, k):
    """(n,) True where segment a -> b (n, 2) runs through pixel k (n, 2): k - 1/2 <= x < k + 1/2 (guess for the borders: erosion.md
    section 3 "Open")"""
    n = len(a)
    lo, hi = np.zeros(n), np.ones(n)
    lo_open, hi_open = np.zeros(n, bool), np.zeros(n, bool)
    empty = np.zeros(n, bool)
    for ax in (0, 1):
        x0, dx = a[:, ax], b[:, ax] - a[:, ax]
        s0, s1 = k[:, ax] - 0.5, k[:, ax] + 0.5
        with np.errstate(divide="ignore", invalid="ignore"):
            t0, t1 = (s0 - x0) / dx, (s1 - x0) / dx
        flat = dx == 0
        empty |= flat & ~((s0 <= x0) & (x0 < s1))
        # lower bounds: t >= t0 closed (dx > 0); t > t1 open (dx < 0)
        for v, op, use in ((t0, False, dx > 0), (t1, True, dx < 0)):
            up = use & ((v > lo) | ((v == lo) & op))
            lo = np.where(up, v, lo)
            lo_open = np.where(up, op, lo_open)
        # upper bounds: t < t1 open (dx > 0); t <= t0 closed (dx < 0)
        for v, op, use in ((t1, True, dx > 0), (t0, False, dx < 0)):
            dn = use & ((v < hi) | ((v == hi) & op))
            hi = np.where(dn, v, hi)
            hi_open = np.where(dn, op, hi_open)
    return ~empty & ((lo < hi) | ((lo == hi) & ~lo_open & ~hi_open))


def snap(V, S, joins, keep=None, timing=None):
    """V a Surface of convex pieces, S its sides, joins (connect()), keep (n,) the pieces that stay (prune(); None: all) -> Mesh on the
    grid, THE RULES above. The pieces become the faces (their convex shapes may bend a little)."""
    import time
    tm = [time.perf_counter()]
    n = len(V.poly)
    keep = np.ones(n, bool) if keep is None else np.asarray(keep, bool)
    ia, ib, j0, j1 = joins
    ok = keep[S.piece[ia]] & keep[S.piece[ib]]
    ia, ib, j0, j1 = ia[ok], ib[ok], j0[ok], j1[ok]
    reg = _components(n, S.piece[ia], S.piece[ib])
    # 1. EDGES: each side cut where a join starts or ends; a cut part is joined to one part of one other side, or to none (a border)
    ls = np.nonzero(keep[S.piece])[0]
    cs = np.concatenate([ls, ls, ia, ia, ib, ib])
    ct = np.concatenate([S.t0[ls], S.t1[ls], j0, j1, j0, j1])
    ck = np.concatenate([np.ones(2 * len(ls), np.int8), np.zeros(4 * len(ia), np.int8)])
    u = ct * np.where(S.t1 > S.t0, 1.0, -1.0)[cs]      # (along the side)
    o = np.lexsort((u, cs))
    cs, ct, ck, u = cs[o], ct[o], ck[o], u[o]
    new = np.ones(len(cs), bool)
    new[1:] = (cs[1:] != cs[:-1]) | (u[1:] - u[:-1] > TOL_T)
    cl = np.cumsum(new) - 1
    o = np.lexsort((ck, cl))      # (a cut where a join ends takes the join's value: both sides then cut at the same number)
    first = np.ones(len(o), bool)
    first[1:] = cl[o[1:]] != cl[o[:-1]]
    ks, kt = cs[o[first]], ct[o[first]]
    same = ks[1:] == ks[:-1]
    es, ea, eb = ks[:-1][same], kt[:-1][same], kt[1:][same]
    mid = 0.5 * (ea + eb)
    rs, ro = np.concatenate([ia, ib]), np.concatenate([ib, ia])
    r0, r1 = np.concatenate([j0, j0]), np.concatenate([j1, j1])
    jr = _contain(es, mid, rs, r0, r1)
    pside = np.where(jr >= 0, ro[np.maximum(jr, 0)], -1)
    pe = np.full(len(es), -1, np.int64)
    w = np.nonzero(pside >= 0)[0]
    pe[w] = _contain(pside[w], mid[w], es, np.minimum(ea, eb), np.maximum(ea, eb))
    bad_pair = int(((pe >= 0) & (pe[np.maximum(pe, 0)] != np.arange(len(es)))).sum())
    # (cut only where the partner changes: the parts of one side with the same partner side are one edge, on both sides alike)
    cont = np.zeros(len(es), bool)
    cont[1:] = (es[1:] == es[:-1]) & (pside[1:] == pside[:-1])
    grp = np.cumsum(~cont) - 1
    gf = np.nonzero(~cont)[0]
    gl = np.append(gf[1:], len(es)) - 1
    hside, ha = es[gf], ea[gf]
    hpart = np.where(pe[gf] >= 0, grp[np.maximum(pe[gf], 0)], -1)
    nh = len(gf)
    bad_pair += int(((hpart >= 0) & (hpart[np.maximum(hpart, 0)] != np.arange(nh))).sum())
    hpart = np.where((hpart >= 0) & (hpart[np.maximum(hpart, 0)] == np.arange(nh)), hpart, -1)
    tm.append(time.perf_counter())
    # 2. LOOPS: each piece's edges in order; the points each is at (an edge's start; it ends where the next one starts)
    hp = S.piece[hside]
    fst = np.nonzero(np.r_[True, hp[1:] != hp[:-1]])[0]
    fcnt = np.diff(np.append(fst, nh))
    nxt = np.arange(1, nh + 1)
    nxt[fst + fcnt - 1] = fst
    fr = (ha - S.t0[hside]) / (S.t1[hside] - S.t0[hside])
    P = S.p[hside] + (S.q[hside] - S.p[hside]) * fr[:, None]
    # (an edge and its partner run between the same two points: one point each, the smallest edge's)
    w = np.nonzero(hpart >= 0)[0]
    pt = _components(nh, w, nxt[hpart[w]])
    R = P[pt]
    f = V.face[hp]
    Y = V.height(R[:, 0], R[:, 1], f)
    # (heights at one point within TOL_H are one height: the corner the faces meeting there share)
    o = np.lexsort((Y, pt))
    newh = np.ones(nh, bool)
    newh[1:] = (pt[o[1:]] != pt[o[:-1]]) | (Y[o[1:]] - Y[o[:-1]] > TOL_H)
    hg = np.cumsum(newh) - 1
    Z = np.empty(nh)
    Z[o] = Y[o[newh]][hg]
    px = np.floor(R + 0.5).astype(np.int64)
    hreg = reg[hp]
    tm.append(time.perf_counter())
    # 3. HOT PIXELS met by each edge (one of each joined pair): looked up in cells of SNAP_G, then tested exactly
    hk = _unique_rows(np.stack([hreg, px[:, 0], px[:, 1]], 1))
    fwd = np.nonzero((hpart < 0) | (np.arange(nh) < hpart))[0]
    A, B = R[fwd], R[nxt[fwd]]
    pa, pb = px[fwd], px[nxt[fwd]]
    rk = np.unique(hk[:, 0], return_inverse=True)[1].reshape(-1)      # (regions numbered 0 ..)
    sreg = np.searchsorted(np.unique(hk[:, 0]), hreg[fwd])
    span = 1 << 16
    cell = lambda r, x, z: (r * span + (x + (span >> 1))) * span + (z + (span >> 1))
    hc_k, hc_i = [], []
    for dx in (-1, 1):
        for dz in (-1, 1):
            cx = np.floor((hk[:, 1] + dx) / SNAP_G).astype(np.int64)
            cz = np.floor((hk[:, 2] + dz) / SNAP_G).astype(np.int64)
            hc_k.append(cell(rk, cx, cz)); hc_i.append(np.arange(len(hk)))
    hc_k, hc_i = np.concatenate(hc_k), np.concatenate(hc_i)
    hc_k, keep_i = _unique_rows(np.stack([hc_k, hc_i], 1)).T
    seg_l, pix_l = [], []
    for s0 in range(0, len(fwd), 1 << 18):
        sl = slice(s0, s0 + (1 << 18))
        s, cx, cz = _seg_cells(A[sl], B[sl], SNAP_G)
        s += s0
        key = cell(sreg[s], cx, cz)
        l, r = np.searchsorted(hc_k, key, "left"), np.searchsorted(hc_k, key, "right")
        m = r - l
        cs_ = np.repeat(s, m)
        ci_ = keep_i[np.repeat(l, m) + _ramp(m)]
        pk = hk[ci_, 1:]
        own = ((pk == pa[cs_]).all(1)) | ((pk == pb[cs_]).all(1))
        cs_, ci_, pk = cs_[~own], ci_[~own], pk[~own]
        hit = _hits(A[cs_], B[cs_], pk)
        seg_l.append(cs_[hit]); pix_l.append(ci_[hit])
    sg, pxi = np.concatenate(seg_l), np.concatenate(pix_l)
    if len(sg):
        sg, pxi = _unique_rows(np.stack([sg, pxi], 1)).T
    tm.append(time.perf_counter())
    # 4. CHAINS: each edge through its hot pixels in order (by where each pixel's middle falls along it), each point its height
    c = hk[pxi, 1:].astype(np.float64)
    d = B[sg] - A[sg]
    dd = (d * d).sum(1)
    tt = np.clip(np.where(dd > 0, ((c - A[sg]) * d).sum(1) / np.where(dd > 0, dd, 1.0), 0.0), 0.0, 1.0)
    o = np.lexsort((c[:, 1] * np.sign(d[:, 1]), c[:, 0] * np.sign(d[:, 0]), tt, sg))
    sg, pxi, tt = sg[o], pxi[o], tt[o]
    nb = np.bincount(sg, minlength=len(fwd))
    m = nb + 1      # (parts each)
    # an edge with both ends in one pixel makes no part on either side: the loop goes straight from the edge before to the one after,
    # whose start (the next corner, its own height) is the corner there (code: the output loop 0x1fdd294..0x1fdee0c, erosion.md
    # section 3 "Pieces at a hot pixel and their heights")
    m[(pa == pb).all(1)] = 0
    # points along each chain: start, bent ..., end (k = 0 .. m)
    ps = np.repeat(np.arange(len(fwd)), m + 1)
    kk = _ramp(m + 1)
    first_b = np.cumsum(nb) - nb
    isb = (kk > 0) & (kk < m[ps])
    bi = first_b[ps[isb]] + kk[isb] - 1
    qx = np.empty((len(ps), 2), np.int64)
    qx[kk == 0] = pa
    qx[kk == m[ps]] = pb
    qx[isb] = hk[pxi[bi], 1:]
    qt = np.zeros(len(ps))
    qt[kk == m[ps]] = 1.0
    qt[isb] = tt[bi]
    # each edge's parts: the forward one starts at points 0 .. m-1 with its heights; its partner at points m .. 1 with its own
    h1 = fwd
    h2 = hpart[fwd]
    rnd = lambda z: np.floor(z + 0.5).astype(np.int64)
    zf = rnd(Z[h1][ps] + qt * (Z[nxt[h1]][ps] - Z[h1][ps]))
    zf[kk == 0] = rnd(Z[h1])
    zf[kk == m[ps]] = rnd(Z[nxt[h1]])
    two = h2[ps] >= 0
    h2s = np.where(two, h2[ps], 0)
    zb = rnd(Z[nxt[h2s]] + qt * (Z[h2s] - Z[nxt[h2s]]))
    zb[kk == 0] = rnd(Z[nxt[h2s]][kk == 0])
    zb[kk == m[ps]] = rnd(Z[h2s][kk == m[ps]])
    # parts per edge, and where each edge's parts start in the edge list (edges in loop order)
    mh = np.zeros(nh, np.int64)
    mh[h1] = m
    mh[h2[h2 >= 0]] = m[h2 >= 0]
    off = np.cumsum(mh) - mh
    ne = int(mh.sum())
    vk = np.empty((ne, 4), np.int64)      # (region, x, z, y)
    sf = ~(kk == m[ps])      # (points 0 .. m-1: the forward edge's part starts)
    ei = off[h1][ps[sf]] + kk[sf]
    vk[ei] = np.stack([hreg[h1][ps[sf]], qx[sf, 0], qx[sf, 1], zf[sf]], 1)
    sb = two & (kk > 0)      # (points m .. 1: the partner's part starts, its part m - k)
    ej = off[h2s[sb]] + (m[ps[sb]] - kk[sb])
    vk[ej] = np.stack([hreg[h1][ps[sb]], qx[sb, 0], qx[sb, 1], zb[sb]], 1)
    opp = np.full(ne, -1, np.int64)
    a_ = off[h1][ps[sf & two]] + kk[sf & two]
    b_ = off[h2s[sf & two]] + (m[ps[sf & two]] - 1 - kk[sf & two])
    opp[a_], opp[b_] = b_, a_
    ef = np.repeat(hp, mh)      # (each edge's piece)
    tm.append(time.perf_counter())
    # 5. CORNERS: one per pixel and height in each region; parts of no length dropped; faces with under three corners dropped, and the
    # faces either side of one joined
    uv, ev = _unique_rows(vk, inverse=True)
    ev = ev.reshape(-1)
    info = dict(edges_in=nh, bent=len(sg), bad_pairs=bad_pair)
    ev, opp, ef, fid, info2 = _tidy(ev, opp, ef, uv)
    info.update(info2)
    out = Mesh()
    out.V = uv[:, 1:].copy()
    pf = np.nonzero(np.r_[True, fid[1:] != fid[:-1]])[0]
    out.fs, out.fn = pf, np.diff(np.append(pf, len(ef)))
    out.ev, out.opp = ev, opp
    fp = ef[pf]
    out.face, out.label, out.region = V.face[fp], V.label[fp], reg[fp]
    tm.append(time.perf_counter())
    if timing is not None:
        timing.update(info, edges=tm[1] - tm[0], points=tm[2] - tm[1], hot=tm[3] - tm[2], chains=tm[4] - tm[3], corners=tm[5] - tm[4])
    return out


def _tidy(ev, opp, ef, uv):
    """the loops of the snapped edges made faces (erosion.md section 3 "Loops at a hot pixel"): parts of no length dropped; a loop that
    comes back to a point seen from above (its height not compared) split there, the stretch between its own loop (code: 0x1ffc6c0 /
    0x1ffd320 compare x and y only); a loop of two edges A -> B -> A dropped, the edges joined to its two joined to each other, or a border where only one is
    (code: 0x1ffd818); every loop of three or more edges a face, of no area too (code). Edges in face order, ef each edge's piece.
    -> (ev, opp, ef, fid each edge's face (sorted, from 0), counts)"""
    info = dict(zero_parts=0, splits=0, two_loops=0)
    pid = _unique_rows(uv[:, :3], inverse=True)[1]      # (each corner's point seen from above, in its region)
    fid = np.cumsum(np.r_[True, ef[1:] != ef[:-1]]) - 1
    for rnd_ in range(256):
        n = len(ev)
        fst = np.nonzero(np.r_[True, fid[1:] != fid[:-1]])[0]
        cnt = np.diff(np.append(fst, n))
        fof = np.repeat(np.arange(len(fst)), cnt)
        nx = np.arange(1, n + 1)
        nx[fst + cnt - 1] = fst
        if rnd_ == 0:
            info["flat"] = int(((uv[ev, 1:3] == uv[ev[nx], 1:3]).all(1) & (ev != ev[nx])).sum())
        zero = ev == ev[nx]
        two = cnt[fof] < 3
        if zero.any():
            drop = zero
            info["zero_parts"] += int(zero.sum())
        else:
            # a loop through one corner twice: split there (one split a face a round)
            pv = pid[ev]
            o = np.lexsort((np.arange(n), pv, fof))
            dup = np.nonzero((fof[o][1:] == fof[o][:-1]) & (pv[o][1:] == pv[o][:-1]))[0]
            if len(dup):
                a_, b_ = o[dup], o[dup + 1]
                first = np.r_[True, fof[a_][1:] != fof[a_][:-1]]
                a_, b_ = a_[first], b_[first]
                L = b_ - a_
                fid = fid.copy()
                fid[np.repeat(a_, L) + (np.arange(int(L.sum())) - np.repeat(np.cumsum(L) - L, L))] = np.repeat(fid.max() + 1 + np.arange(len(a_)), L)
                perm = np.argsort(fid, kind="stable")
                inv = np.empty(n, np.int64)
                inv[perm] = np.arange(n)
                opp = np.where(opp >= 0, inv[np.maximum(opp, 0)], -1)[perm]
                ev, ef, fid = ev[perm], ef[perm], fid[perm]
                fid = np.cumsum(np.r_[True, fid[1:] != fid[:-1]]) - 1
                info["splits"] += len(a_)
                continue
            if not two.any(): break
            # a loop of two edges A -> B -> A: the edges joined to its two are joined to each other
            w = np.nonzero(two & (cnt[fof] == 2))[0]
            if len(w):
                # (the program joins each loop's two neighbours as it finds the loop, one loop at a time (0x1ffd818), so a neighbour
                # that is itself in a 2-loop passes the join on: two flattened faces side by side leave their outer neighbours joined.
                # Loops with no 2-loop beside them are done together; the rest one by one, in order)
                a_, b_ = w[0::2], w[1::2]
                in2 = np.zeros(n, bool)
                in2[w] = True
                oa, ob = opp[a_], opp[b_]
                chained = ((oa >= 0) & in2[np.maximum(oa, 0)]) | ((ob >= 0) & in2[np.maximum(ob, 0)])
                lone = ~chained
                la, lb, loa, lob = a_[lone], b_[lone], oa[lone], ob[lone]
                opp[la], opp[lb] = -1, -1
                both = (loa >= 0) & (lob >= 0)
                opp[loa[both]], opp[lob[both]] = lob[both], loa[both]
                opp[loa[(loa >= 0) & ~both]] = -1
                opp[lob[(lob >= 0) & ~both]] = -1
                for x, y in zip(a_[chained].tolist(), b_[chained].tolist()):
                    ox, oy = int(opp[x]), int(opp[y])
                    opp[x] = opp[y] = -1
                    if ox >= 0 and oy >= 0:
                        opp[ox], opp[oy] = oy, ox
                    elif ox >= 0:
                        opp[ox] = -1
                    elif oy >= 0:
                        opp[oy] = -1
                info["two_loops"] += len(a_)
                info["two_loops_chained"] = info.get("two_loops_chained", 0) + int(chained.sum())
            drop = two
        # the dropped edges go: an edge joined to one of them is a border
        w = np.nonzero(drop & (opp >= 0))[0]
        opp[opp[w]] = -1
        keep = ~drop
        newi = np.cumsum(keep) - 1
        opp = np.where(opp >= 0, newi[np.maximum(opp, 0)], -1)
        ev, opp, ef, fid = ev[keep], opp[keep], ef[keep], fid[keep]
        fid = np.cumsum(np.r_[True, fid[1:] != fid[:-1]]) - 1 if len(fid) else fid
    else:
        raise GenError("the snapped loops do not settle")
    info["rounds"] = rnd_ + 1
    return ev, opp, ef, fid, info


def merge_convex(M):
    """neighbouring faces of one input triangle (and one label) joined into one where the face stays convex: an edge between them goes
    when the corners at both its ends then turn strictly the right way (code: face clipping's merge, 0x1fccd80; a straight corner goes
    to a further test not read, kept here). The program merges its cells as it clips, before snapping; here after the first snap, on the
    whole-number corners, in rounds (each face in one merge a round, the lowest edge first) rather than the program's order. -> Mesh"""
    ne, nf = len(M.ev), len(M.fs)
    nx = np.arange(1, ne + 1)
    nx[M.fs + M.fn - 1] = M.fs
    fof = np.repeat(np.arange(nf), M.fn)
    par = np.arange(nf)
    alive = np.ones(ne, bool)
    X = M.V[:, :2]
    opp = M.opp
    merged = 0
    for _ in range(10000):
        pv = np.empty(ne, np.int64)
        pv[nx[alive]] = np.nonzero(alive)[0]
        while True:
            nxt_par = par[par]
            if (nxt_par == par).all(): break
            par = nxt_par
        f = par[fof]
        e = np.nonzero(alive & (opp >= 0))[0]
        o = opp[e]
        ok = (e < o) & (f[e] != f[o]) & (M.face[fof[e]] == M.face[fof[o]]) & (M.label[fof[e]] == M.label[fof[o]])
        ok &= (M.ev[e] == M.ev[nx[o]]) & (M.ev[nx[e]] == M.ev[o])
        e, o = e[ok], o[ok]
        A, B = X[M.ev[e]], X[M.ev[o]]
        a0, b1 = X[M.ev[pv[e]]], X[M.ev[nx[nx[o]]]]
        b0, a1 = X[M.ev[pv[o]]], X[M.ev[nx[nx[e]]]]
        ok = (_cross(A - a0, b1 - A) > 0) & (_cross(B - b0, a1 - B) > 0)
        e, o = e[ok], o[ok]
        if not len(e): break
        # each face in one merge this round: the lowest edge of both
        best = np.full(nf, ne, np.int64)
        np.minimum.at(best, f[e], e)
        np.minimum.at(best, f[o], e)
        take = (best[f[e]] == e) & (best[f[o]] == e)
        e, o = e[take], o[take]
        # relink: ... -> pv(e) -> nx(o) ... pv(o) -> nx(e) ...
        nx[pv[e]] = nx[o]
        nx[pv[o]] = nx[e]
        alive[e] = alive[o] = False
        par[f[o]] = f[e]
        merged += len(e)
    while True:
        nxt_par = par[par]
        if (nxt_par == par).all(): break
        par = nxt_par
    # the faces again in order round each loop, from the loop's lowest edge
    live = np.nonzero(alive)[0]
    f = par[fof[live]]
    fu, fi = np.unique(f, return_inverse=True)
    fi = fi.reshape(-1)
    start = np.full(len(fu), ne, np.int64)
    np.minimum.at(start, fi, live)
    cnt = np.bincount(fi, minlength=len(fu))
    order = np.empty(int(cnt.sum()), np.int64)
    fs = np.cumsum(cnt) - cnt
    cur = start.copy()
    act = np.arange(len(fu))
    k = 0
    while len(act):
        order[fs[act] + k] = cur[act]
        cur[act] = nx[cur[act]]
        k += 1
        act = act[cnt[act] > k]
    newi = np.full(ne, -1, np.int64)
    newi[order] = np.arange(len(order))
    out = Mesh()
    out.V = M.V
    out.ev = M.ev[order]
    out.opp = np.where(opp[order] >= 0, newi[np.maximum(opp[order], 0)], -1)
    out.fs, out.fn = fs, cnt
    out.face, out.label, out.region = M.face[fu], M.label[fu], M.region[fu]
    out.merged = merged
    return out


# ============================================================================================================== STAGE 4: EROSION
# (erosion.md section 1 "The flood", read in the program: SegmentErosion 0x1fff3a0, CornerErosion 0x1fffa60, ClipFaces 0x20029d0)
# Erosion works on the surface snapped to the grid (snap(), its first task in the program: 0x1fd1500), as convex faces with their edges'
# partners. The program's faces are convex (face clipping merges its cells only while they stay convex: 0x1fccd80); snapping can bend a
# face a little out of convex, and its walk then follows one run of the face: here such a face is cut into convex parts first (ears
# clipped off), which the flood crosses like any joined edge.
# - SWEEP. Along every border edge s -> e (the walkable side on its left) the 12-gon's corner c furthest into the walkable side slides (of
#   two equally far: the later counter-clockwise from +x, the program's choice for an edge along x: erosion.md "The flood").
# - SEGMENT FLOOD. It starts at the edge's own face with the interval [lo, hi] = [v.s, v.e], v = c turned a quarter (v.p is constant along
#   c: the position along the edge in the sweep's own frame). From each face it reaches, it crosses a joined side on the face's far side
#   (v.p falling along it) into the face beyond when one end of the side lies within the sweep's depth (n.p <= n.(s + c), n the edge's
#   inward normal) and the side's span of v.p overlaps the interval (strictly); the face beyond gets the overlap. Each face reached
#   loses the slice lo <= v.p <= hi, n.s <= n.p <= n.(s + c).
# - CORNER FLOOD. At a border corner where the walkable side turns more than half a turn (reflex), each face round the corner (from the
#   edge ending there, across joined edges, to the next border edge) starts with its own angle there. A flood crosses a joined side that
#   turns round the corner (seen from it), meets the angle, and comes within the 12-gon's outer radius; the face beyond gets the angle
#   narrowed to the side. Each face reached loses the 12-gon's sector within its angle.
# - No visited set in the program: a face reached again, by another way, is cut again (the same union). No height window: only faces
#   joined to the eroded one are reached, and only forward of the border.
# Labelled here: the heights of the cut pieces are their input triangle's plane (the program's are the snapped face's); a face bent out
# of convex is cut into parts (the program walks one run of it); a reflex angle of a face (a bent face) at a corner is split in two.
K_ERODE = 1 << 30           # (no cap while erosion cuts: the program's lists grow as a piece needs (big merged faces on wide ground, Desert
                             # Colossus, pass 64); the pieces come back as wide as the widest)


class Pieces:
    """a Mesh's faces as convex pieces with their sides' partners: P (n, k, 2) int64 corners counter-clockwise, C (n,), S (n, k) each
    side's id (side i runs from corner i to i + 1); of each side id: at (piece, slot), part (the partner side id, -1: a border);
    face (n,) the Mesh face each piece is part of"""


def _convex_parts(P, C, S, nid):
    """polygons P (n, k, 2) whole numbers, counter-clockwise, C corners, S (n, k) their sides' ids, cut into convex parts: ears clipped
    off (a corner turning the right way whose triangle holds no corner turning the wrong way or none) until what is left turns no corner
    the wrong way. Each cut is a new pair of sides: the part left keeps id nid + 2j, the ear nid + 2j + 1. -> (P, C, S, owner, next id)"""
    n, k = P.shape[:2]
    alive = np.arange(k)[None, :] < C[:, None]
    NX = np.where(np.arange(k)[None, :] + 1 < C[:, None], np.arange(k)[None, :] + 1, 0)
    PV = np.where(np.arange(k)[None, :] > 0, np.arange(k)[None, :] - 1, C[:, None] - 1)
    S = S.copy()
    ears, ear_s, ear_o = [], [], []
    act = np.arange(n)
    row = np.arange(n)[:, None]
    for _ in range(k):
        if not len(act): break
        a_ = alive[act]
        p_, q_ = PV[act], NX[act]
        X = P[act]
        Xp, Xq = np.take_along_axis(X, p_[..., None], 1), np.take_along_axis(X, q_[..., None], 1)
        cr = (X[..., 0] - Xp[..., 0]) * (Xq[..., 1] - X[..., 1]) - (X[..., 1] - Xp[..., 1]) * (Xq[..., 0] - X[..., 0])
        bad = a_ & (cr < 0)
        more = bad.any(1) & (a_.sum(1) > 3)
        act, a_, p_, q_, X, Xp, Xq, cr, bad = act[more], a_[more], p_[more], q_[more], X[more], Xp[more], Xq[more], cr[more], bad[more]
        if not len(act): break
        # blocking corners (turning the wrong way, or straight), at most R a polygon, tested against each candidate ear's closed triangle
        blk = a_ & (cr <= 0)
        R = int(blk.sum(1).max())
        bo = np.argsort(~blk, 1, kind="stable")[:, :R]
        bv = np.take_along_axis(blk, bo, 1)
        B = np.take_along_axis(X, bo[..., None], 1)
        ok = a_ & (cr > 0)
        for j in range(R):
            b = B[:, j][:, None, :]
            same = ((b == X) | (b == Xp) | (b == Xq)).all(-1)
            c1 = (X[..., 0] - Xp[..., 0]) * (b[..., 1] - Xp[..., 1]) - (X[..., 1] - Xp[..., 1]) * (b[..., 0] - Xp[..., 0])
            c2 = (Xq[..., 0] - X[..., 0]) * (b[..., 1] - X[..., 1]) - (Xq[..., 1] - X[..., 1]) * (b[..., 0] - X[..., 0])
            c3 = (Xp[..., 0] - Xq[..., 0]) * (b[..., 1] - Xq[..., 1]) - (Xp[..., 1] - Xq[..., 1]) * (b[..., 0] - Xq[..., 0])
            ok &= ~(bv[:, j][:, None] & ~same & (c1 >= 0) & (c2 >= 0) & (c3 >= 0))
        # an ear next to a corner turning the wrong way first (it straightens that corner); else the first; none: the corner turning most
        nb = np.take_along_axis(bad, p_, 1) | np.take_along_axis(bad, q_, 1)
        score = np.where(ok, np.where(nb, 2, 1), 0)
        i = np.argmax(score, 1)
        none = score[np.arange(len(act)), i] == 0
        i = np.where(none, np.argmax(np.where(a_, cr, -np.inf), 1), i)
        r_ = np.arange(len(act))
        f = act
        p, q = PV[f, i], NX[f, i]
        nn = len(act)
        ids = nid + 2 * np.arange(nn)
        nid += 2 * nn
        ears.append(np.stack([P[f, p], P[f, i], P[f, q]], 1))
        ear_s.append(np.stack([S[f, p], S[f, i], ids + 1], 1))
        ear_o.append(f)
        S[f, p] = ids
        alive[f, i] = False
        NX[f, p] = q
        PV[f, q] = p
    # what is left of each polygon, in order from its first live corner
    st = np.argmax(alive, 1)
    cnt = alive.sum(1)
    k2 = int(cnt.max(initial=3))
    order = np.zeros((n, k2), np.int64)
    cur = st.copy()
    for j in range(k2):
        order[:, j] = cur
        cur = NX[np.arange(n), cur]
    live = np.arange(k2)[None, :] < cnt[:, None]
    OP = np.where(live[..., None], np.take_along_axis(P, order[..., None], 1), 0)
    OS = np.where(live, np.take_along_axis(S, order, 1), -1)
    parts = [(OP, cnt, OS, np.arange(n))]
    if ears:
        EP = np.concatenate(ears)
        parts.append((_pad_i(EP, k2), np.full(len(EP), 3), _pad(np.concatenate(ear_s), k2), np.concatenate(ear_o)))
    return (np.concatenate([x[0] for x in parts]), np.concatenate([x[1] for x in parts]), np.concatenate([x[2] for x in parts]),
            np.concatenate([x[3] for x in parts]), nid)


def _pad_i(P, k):
    out = np.zeros((len(P), max(k, P.shape[1]), 2), P.dtype)
    out[:, :P.shape[1]] = P
    return out


def mesh_pieces(M):
    """the Mesh's faces as convex Pieces (a face bent out of convex cut into parts; sides of no length seen from above left out, with
    their partners)"""
    nf, ne = len(M.fs), len(M.ev)
    k = int(M.fn.max(initial=3))
    nx = np.arange(1, ne + 1)
    nx[M.fs + M.fn - 1] = M.fs
    X = M.V[M.ev, :2]
    flat = (X == X[nx]).all(1)
    keep = ~flat
    f = np.repeat(np.arange(nf), M.fn)
    cnt = np.bincount(f[keep], minlength=nf)
    pos = np.cumsum(keep) - 1 - (np.cumsum(cnt) - cnt)[f]
    P = np.zeros((nf, k, 2), np.int64)
    S = np.full((nf, k), -1, np.int64)
    P[f[keep], pos[keep]] = X[keep]
    S[f[keep], pos[keep]] = np.nonzero(keep)[0]
    ok = cnt >= 3
    P, S, C, face = P[ok], S[ok], cnt[ok], np.nonzero(ok)[0]
    # faces that turn a corner the wrong way: cut into convex parts
    Pn = _nxt(P, C)
    Pp = np.roll(P, 1, axis=1)
    Pp[:, 0] = P[np.arange(len(P)), C - 1]
    cr = (P[..., 0] - Pp[..., 0]) * (Pn[..., 1] - P[..., 1]) - (P[..., 1] - Pp[..., 1]) * (Pn[..., 0] - P[..., 0])
    live = np.arange(k)[None, :] < C[:, None]
    bent = (live & (cr < 0)).any(1)
    b = np.nonzero(bent)[0]
    nid = ne
    out = Pieces()
    if len(b):
        bP, bC, bS, own, nid = _convex_parts(P[b], C[b], S[b], ne)
        k2 = max(k, bP.shape[1])
        P = np.concatenate([_pad_i(P[~bent], k2), _pad_i(bP, k2)])
        S = np.concatenate([_pad(S[~bent], k2), _pad(bS, k2)])
        C = np.concatenate([C[~bent], bC])
        face = np.concatenate([face[~bent], face[b][own]])
    out.P, out.C, out.S, out.face = P, C, S, face
    # each side id's place, and its partner
    live = np.arange(P.shape[1])[None, :] < C[:, None]
    pi, si = np.nonzero(live)
    sid = S[pi, si]
    at = np.full((nid, 2), -1, np.int64)
    at[sid] = np.stack([pi, si], 1)
    part = np.full(nid, -1, np.int64)
    part[:ne] = np.where(M.opp >= 0, M.opp, -1)
    part[ne:] = ne + ((np.arange(nid - ne)) ^ 1)
    part = np.where((part >= 0) & (at[np.maximum(part, 0), 0] >= 0), part, -1)      # (a partner left out (no length): a border)
    part[at[:, 0] < 0] = -1
    out.at, out.part = at, part
    out.flat = int(flat.sum())
    return out


def dodecagon(r):
    """the erosion shape's 12 corners (12, 2) for radius r metres, counter-clockwise from +x, quanta (erosion.md section 1: integer corners
    of a regular 12-gon round R = floor(r x 128), rounded outwards; the program's 0.26794922 and 0.73205078)"""
    R = math.floor(r * Q)
    a, b = math.ceil(R * np.float32(0.26794922)), math.ceil(R * np.float32(0.73205078))
    return np.array([(R, -a), (R, a), (b, b), (a, R), (-a, R), (-b, b), (-R, a), (-R, -a), (-b, -b), (-a, -R), (a, -R), (b, -b)], np.int64)


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _expand(Pc, nodes_piece, csr):
    """each node's piece's joined sides: (node (k,), side row (k,)) from csr = (first (n,), count (n,), rows sorted by piece)"""
    first, count, rows = csr
    c = count[nodes_piece]
    node = np.repeat(np.arange(len(nodes_piece)), c)
    r = rows[np.repeat(first[nodes_piece], c) + (np.arange(int(c.sum())) - np.repeat(np.cumsum(c) - c, c))]
    return node, r




def _union(key, lo, hi):
    """per key, overlapping or touching intervals [lo, hi] as one -> (key, lo, hi)"""
    o = np.lexsort((lo, key))
    key, lo, hi = key[o], lo[o], hi[o]
    if not len(key): return key, lo, hi
    grp = np.cumsum(np.r_[True, key[1:] != key[:-1]]) - 1
    span = int(max(np.abs(lo).max(), np.abs(hi).max())) * 2 + 2
    run = np.maximum.accumulate(hi + grp * span) - grp * span      # (the furthest end so far, within the key)
    new = np.r_[True, (key[1:] != key[:-1]) | (lo[1:] > run[:-1])]
    st = np.nonzero(new)[0]
    return key[st], lo[st], np.maximum.reduceat(hi, st)


def _union_angles(cor, n):
    """corner nodes (corner, piece, W0 (2), W1 (2)) with the angles from W0 round to W1 (counter-clockwise) of each (corner, piece) as one
    where they overlap or touch; an angle all the way round -> W0 = W1 = (0, 0)"""
    if not len(cor): return cor
    key = cor[:, 0] * n + cor[:, 1]
    o = np.argsort(key, kind="stable")
    cor, key = cor[o], key[o]
    grp = np.cumsum(np.r_[True, key[1:] != key[:-1]]) - 1
    ref = cor[np.r_[0, np.nonzero(key[1:] != key[:-1])[0] + 1], 2:4][grp].astype(np.float64)
    W0, W1 = cor[:, 2:4].astype(np.float64), cor[:, 4:6].astype(np.float64)
    a0 = np.arctan2(_cross(ref, W0), (ref * W0).sum(1))
    wd = np.arctan2(_cross(W0, W1), (W0 * W1).sum(1))
    wd = np.where(wd < 0, wd + 2 * np.pi, wd)
    a1 = a0 + wd
    o = np.lexsort((a0, grp))
    cor, grp, a0, a1 = cor[o], grp[o], a0[o], a1[o]
    span = 16.0
    run = np.maximum.accumulate(a1 + grp * span) - grp * span
    new = np.r_[True, (grp[1:] != grp[:-1]) | (a0[1:] > run[:-1])]
    st = np.nonzero(new)[0]
    seg_id = np.cumsum(new) - 1
    best = np.full(len(st), -np.inf)
    np.maximum.at(best, seg_id, a1)
    at_best = np.zeros(len(st), np.int64)
    hit = a1 >= best[seg_id]
    at_best[seg_id[hit]] = np.nonzero(hit)[0]
    out = np.concatenate([cor[st, :4], cor[at_best, 4:6]], 1)
    whole = best - a0[st] >= 2 * np.pi - 1e-9
    out[whole, 2:6] = 0
    return out


def _floods(csr, A, B, other, snodes, v, nrm, far, cnodes, cpt, maxsq, threads=0):
    """the floods (THE RULES above) from every source, in native code (oot/navgen.dll ng_floods): the distinct nodes reached, each
    source's own included -> (segment nodes (s, 4): source, piece, lo, hi; corner nodes (c, 6): corner, piece, W0, W1), in no set order.
    csr = (first, count, rows): each piece's joined sides (rows into A, B (sides' ends) and other (the piece across)); snodes (ms, 4) the
    segment sources' nodes with v, nrm, far per source; cnodes (mc, 6) the corner sources' first nodes, cpt the corners' points.
    _floods_np is the numpy version (the reference: the same nodes)"""
    import ctypes
    lib = _load()
    first, count, rows = (np.ascontiguousarray(x, np.int64) for x in csr)
    A, B, other = (np.ascontiguousarray(x, np.int64) for x in (A, B, other))
    sp, lo0, hi0 = (np.ascontiguousarray(snodes[:, i], np.int64) for i in (1, 2, 3))
    v, nrm, far = (np.ascontiguousarray(x, np.int64) for x in (v, nrm, far))
    cn, cpt = np.ascontiguousarray(cnodes, np.int64), np.ascontiguousarray(cpt, np.int64)
    if not len(cpt): cpt = np.zeros((1, 2), np.int64)
    i64 = ctypes.c_int64
    ptr = lambda a: a.ctypes.data_as(ctypes.POINTER(i64))
    h = lib.ng_floods(ptr(first), ptr(count), ptr(rows), ptr(A), ptr(B), ptr(other), len(snodes), ptr(sp), ptr(v), ptr(nrm), ptr(far),
                      ptr(lo0), ptr(hi0), len(cn), ptr(cn), ptr(cpt), int(maxsq), threads)
    try:
        ns, nc = i64(), i64()
        lib.ng_flood_sizes(h, ctypes.byref(ns), ctypes.byref(nc))
        seg, cor = np.zeros((ns.value, 4), np.int64), np.zeros((nc.value, 6), np.int64)
        lib.ng_flood_fetch(h, ptr(seg), ptr(cor))
    finally:
        lib.ng_flood_free(h)
    return seg, cor


def _floods_np(csr, A, B, other, snodes, v, nrm, far, cnodes, cpt, maxsq):
    """_floods in numpy, a round at a time (the reference)"""
    Bp = B
    nodes = snodes
    allseg = [nodes]
    rounds = 0
    while len(nodes):
        rounds += 1
        if rounds > 100000: raise GenError("an erosion flood does not end")
        nd, rw = _expand(None, nodes[:, 1], csr)
        kk = nodes[nd, 0]
        a_, b_ = (v[kk] * A[rw]).sum(1), (v[kk] * Bp[rw]).sum(1)
        ok = (a_ > b_)
        ok &= ((nrm[kk] * A[rw]).sum(1) <= far[kk]) | ((nrm[kk] * Bp[rw]).sum(1) <= far[kk])
        l2, h2 = np.maximum(b_, nodes[nd, 2]), np.minimum(a_, nodes[nd, 3])
        ok &= l2 < h2
        nodes = _unique_rows(np.stack([kk[ok], other[rw[ok]], l2[ok], h2[ok]], 1))
        allseg.append(nodes)
    nodes = cnodes
    allc = [nodes]
    rounds = 0
    while len(nodes):
        rounds += 1
        if rounds > 100000: raise GenError("an erosion flood does not end")
        nd, rw = _expand(None, nodes[:, 1], csr)
        kk = nodes[nd, 0]
        old, new = A[rw] - cpt[kk], Bp[rw] - cpt[kk]
        W0, W1 = nodes[nd, 2:4], nodes[nd, 4:6]
        ok = _cross(old, new) > 0
        ok &= (_cross(W0, new) >= 0) & (_cross(old, W1) >= 0)
        D = old - new
        nn = (new * D).sum(1)
        within = np.where(nn >= 0, (new * new).sum(1) <= maxsq,
                          _cross(new, old).astype(np.float64) ** 2 <= maxsq * (D * D).sum(1).astype(np.float64))
        ok &= within
        X0 = np.where((_cross(W0, old) > 0)[:, None], old, W0)
        X1 = np.where((_cross(new, W1) > 0)[:, None], new, W1)
        ok &= ~((_cross(X0, X1) == 0) & ((X0 * X1).sum(1) > 0))
        nodes = _unique_rows(np.concatenate([kk[ok][:, None], other[rw[ok]][:, None], X0[ok], X1[ok]], 1))
        allc.append(nodes)
    return _unique_rows(np.concatenate(allseg)), _unique_rows(np.concatenate(allc))


def erosion_cuts(Pc, r):
    """the slices and sectors the floods cut from the Pieces Pc (THE RULES above), radius r metres -> (piece (m,), Hs (m, 14, 3) half-planes
    a x + b z <= c (whole numbers, inside), M (m,) how many, box (m, 4), area (m,)), counts"""
    G = dodecagon(r)
    maxsq = int((G * G).sum(1).max())
    P, C = Pc.P, Pc.C
    n, k = P.shape[:2]
    live = np.arange(k)[None, :] < C[:, None]
    pi, si = np.nonzero(live)
    sid = Pc.S[pi, si]
    nxs = np.where(si + 1 < C[pi], si + 1, 0)
    A, Bp = P[pi, si], P[pi, nxs]
    prt = Pc.part[sid]
    # joined sides by piece, for the floods
    j = np.nonzero(prt >= 0)[0]
    jo = j[np.argsort(pi[j], kind="stable")]
    cnt = np.bincount(pi[jo], minlength=n)
    csr = (np.cumsum(cnt) - cnt, cnt, jo)
    other = np.full(len(sid), -1, np.int64)
    other[j] = Pc.at[prt[j], 0]
    # a side's row from its id
    row_of = np.full(len(Pc.part), -1, np.int64)
    row_of[sid] = np.arange(len(sid))
    # ---- segment floods: one per border side
    bs = np.nonzero(prt < 0)[0]
    s, e = A[bs], Bp[bs]
    d = e - s
    nrm = np.stack([-d[:, 1], d[:, 0]], 1)
    dots = nrm @ G.T
    c = G[11 - np.argmax(dots[:, ::-1], 1)]      # (of equal ones, the later)
    v = np.stack([c[:, 1], -c[:, 0]], 1)
    lo0, hi0 = (v * s).sum(1), (v * e).sum(1)
    nB, far = (nrm * s).sum(1), (nrm * (s + c)).sum(1)
    # ---- corner floods: at each border side's end where the walkable side turns more than half a turn
    m = len(bs)
    cur_row = bs.copy()                      # (the side ending at the corner, in the face being walked)
    Pt = Bp[bs]
    din = d
    fan_p, fan_w0, fan_w1, fan_k = [], [], [], []
    act = np.arange(m)
    inc = bs.copy()
    for _ in range(1000):
        if not len(act): break
        pc = pi[inc[act]]
        nxt_slot = np.where(si[inc[act]] + 1 < C[pc], si[inc[act]] + 1, 0)
        out_sid = Pc.S[pc, nxt_slot]
        out_row = row_of[out_sid]
        fan_k.append(act); fan_p.append(pc)
        fan_w0.append(Bp[out_row] - Pt[act]); fan_w1.append(A[inc[act]] - Pt[act])
        go = prt[out_row] >= 0
        done_ = act[~go]
        endrow = out_row[~go]
        if len(done_):
            cur_row[done_] = endrow
        inc[act[go]] = row_of[prt[out_row[go]]]
        act = act[go]
    dout = Bp[cur_row] - A[cur_row]
    crs = _cross(din, dout)
    reflex = (crs < 0) | ((crs == 0) & ((din * dout).sum(1) < 0))
    fk, fp, w0, w1 = (np.concatenate(x) for x in (fan_k, fan_p, fan_w0, fan_w1))
    sel = reflex[fk]
    corners = np.nonzero(reflex)[0]
    cid = np.full(m, -1, np.int64)
    cid[corners] = np.arange(len(corners))
    Pc_at = Pt[corners]
    cnodes = np.concatenate([cid[fk[sel]][:, None], fp[sel][:, None], w0[sel], w1[sel]], 1)
    snodes = np.stack([np.arange(len(bs)), pi[bs], lo0, hi0], 1)
    seg, cor = _floods(csr, A, Bp, other, snodes, v, nrm, far, cnodes, Pc_at, maxsq)      # (sorted and unique)
    n_seg, n_cor = len(seg), len(cor)
    # ---- the cuts: a segment node's slice (4 half-planes), a corner node's sector (the 12-gon's 12 and the angle's 2; an angle over half a
    # turn, a bent face's, split in two at -(W0 + W1)). HOW IT STAYS FAST: one face reached many ways is cut once per shape, by the union
    # of the slices (overlapping or touching intervals as one) or sectors (angles as one): the same area as cutting each
    key = seg[:, 0] * n + seg[:, 1]
    g, lo_, hi_ = _union(key, seg[:, 2], seg[:, 3])
    seg = np.stack([g // n, g % n, lo_, hi_], 1)
    cor = _union_angles(cor, n)
    w0, w1 = cor[:, 2:4], cor[:, 4:6]
    full = (w0 == 0).all(1) & (w1 == 0).all(1)
    big = (_cross(w0, w1) < 0) & ~full
    mid = -(w0 + w1)
    cor = np.concatenate([np.concatenate([cor[~big]]), np.concatenate([cor[big][:, :2], w0[big], mid[big]], 1),
                          np.concatenate([cor[big][:, :2], mid[big], w1[big]], 1)])
    X = Cuts()
    X.seg, X.cor, X.G = np.ascontiguousarray(seg), np.ascontiguousarray(cor), G
    X.v, X.nrm, X.nB, X.far, X.lo0 = v, nrm, nB, far, lo0
    X.A0, X.dd, X.c, X.cpt = A[bs], Bp[bs] - A[bs], c, Pc_at
    X.piece = np.concatenate([seg[:, 1], cor[:, 1]])
    X.area = np.concatenate([(seg[:, 3] - seg[:, 2]).astype(np.float64),
                             np.full(len(cor), float(_area(G[None].astype(np.float64), np.array([12]))[0]))])
    info = dict(borders=len(bs), corners=len(corners), seg_nodes=n_seg, corner_nodes=n_cor, seg_cuts=len(seg), corner_cuts=len(cor))
    return X, info


class Cuts:
    """erosion's cuts, as what they are (erosion_cuts): seg (s, 4) (border side k, piece, lo, hi): the slice lo <= v.p <= hi, n.s <= n.p
    <= far of side k; cor (c, 6) (corner, piece, W0, W1): the 12-gon G round corner point cpt, within the wedge W0..W1 unless both are 0.
    Per border side: v, nrm, nB (n.s), far, lo0 (v.s), A0 (its start), dd (its run), c (the 12-gon's support corner). piece (s + c,),
    area (s + c,): what orders each piece's cuts (biggest first). HOW IT STAYS FAST: a cut written out is 14 half-planes; the native cut
    makes them as it goes (native/navgen.cpp struct Erosion), _erosion_planes only for the reference and for the lines kept"""


def _erosion_planes(X, rows):
    """cuts `rows` (into seg then cor) as half-planes: Hs (r, 14, 3) whole numbers (a x + b z <= c inside), M (r,) how many"""
    ns = len(X.seg)
    rows = np.asarray(rows, np.int64)
    Hs = np.zeros((len(rows), 14, 3), np.int64)
    M = np.zeros(len(rows), np.int64)
    i = np.nonzero(rows < ns)[0]
    sg = X.seg[rows[i]]
    kk = sg[:, 0]
    vv, nn = X.v[kk], X.nrm[kk]
    Hs[i, 0] = np.stack([-vv[:, 0], -vv[:, 1], -sg[:, 2]], 1)
    Hs[i, 1] = np.stack([vv[:, 0], vv[:, 1], sg[:, 3]], 1)
    Hs[i, 2] = np.stack([-nn[:, 0], -nn[:, 1], -X.nB[kk]], 1)
    Hs[i, 3] = np.stack([nn[:, 0], nn[:, 1], X.far[kk]], 1)
    M[i] = 4
    i = np.nonzero(rows >= ns)[0]
    cr = X.cor[rows[i] - ns]
    Pk = X.cpt[cr[:, 0]]
    Gv = Pk[:, None, :] + X.G[None]
    Gw = np.roll(Gv, -1, axis=1)
    ga, gb = Gw[..., 1] - Gv[..., 1], Gv[..., 0] - Gw[..., 0]
    Hs[i, :12] = np.stack([ga, gb, ga * Gv[..., 0] + gb * Gv[..., 1]], -1)
    W0, W1 = cr[:, 2:4], cr[:, 4:6]
    Hs[i, 12] = np.stack([W0[:, 1], -W0[:, 0], W0[:, 1] * Pk[:, 0] - W0[:, 0] * Pk[:, 1]], 1)
    Hs[i, 13] = np.stack([-W1[:, 1], W1[:, 0], -(W1[:, 1] * Pk[:, 0] - W1[:, 0] * Pk[:, 1])], 1)
    M[i] = np.where((W0 == 0).all(1) & (W1 == 0).all(1), 12, 14)
    return Hs, M


def _erosion_boxes(X, rows):
    """cuts `rows` boxes (r, 4): the slice's corners, the 12-gon's"""
    ns = len(X.seg)
    rows = np.asarray(rows, np.int64)
    box = np.zeros((len(rows), 4))
    i = np.nonzero(rows < ns)[0]
    sg = X.seg[rows[i]]
    kk = sg[:, 0]
    dv = (X.v[kk] * X.dd[kk]).sum(1).astype(np.float64)
    s0, dd = X.A0[kk].astype(np.float64), X.dd[kk].astype(np.float64)
    u0 = ((sg[:, 2] - X.lo0[kk]) / dv)[:, None]
    u1 = ((sg[:, 3] - X.lo0[kk]) / dv)[:, None]
    q = np.stack([s0 + u0 * dd, s0 + u1 * dd, s0 + u1 * dd + X.c[kk], s0 + u0 * dd + X.c[kk]], 1)
    box[i] = np.stack([q[..., 0].min(1), q[..., 0].max(1), q[..., 1].min(1), q[..., 1].max(1)], 1)
    i = np.nonzero(rows >= ns)[0]
    Pk = X.cpt[X.cor[rows[i] - ns, 0]]
    box[i] = np.stack([Pk[:, 0] + X.G[:, 0].min(), Pk[:, 0] + X.G[:, 0].max(), Pk[:, 1] + X.G[:, 1].min(), Pk[:, 1] + X.G[:, 1].max()],
                      1).astype(np.float64)
    return box


def _rounds_erosion(P, C, E, labels, X, o, starts, counts, base, threads=0):
    """_rounds for erosion's cuts X (each piece its own unit; o the cut order, each piece's run starts..counts in it; a cut's line ids
    base + 14 cut + j), in native code (ng_subtract_erosion) -> (P, C, E, unit, labels)"""
    import ctypes
    lib = _load()
    n, k = P.shape[:2]
    if not n: return P, C, E, np.zeros(0, np.int64), labels
    a = lambda x, t=np.int64: np.ascontiguousarray(x, t)
    P, C, E, lab, un = a(P, np.float64), a(C), a(E), a(labels, np.uint8), np.arange(n, dtype=np.int64)
    st, ct, o = a(starts), a(counts), a(o)
    seg = X.seg if len(X.seg) else np.zeros((1, 4), np.int64)
    cor = X.cor if len(X.cor) else np.zeros((1, 6), np.int64)
    src = [a(x) for x in (X.v, X.nrm, X.nB, X.far, X.lo0, X.A0, X.dd, X.c)]
    src = [x if len(x) else np.zeros((1,) + x.shape[1:], np.int64) for x in src]
    cpt = a(X.cpt) if len(X.cpt) else np.zeros((1, 2), np.int64)
    G = a(X.G)
    f64, i64, u8 = ctypes.c_double, ctypes.c_int64, ctypes.c_uint8
    ptr = lambda x, t=i64: x.ctypes.data_as(ctypes.POINTER(t))
    h = lib.ng_subtract_erosion(ptr(P, f64), ptr(C), ptr(E), n, k, ptr(lab, u8), ptr(un), ptr(st), ptr(ct), ptr(o), ptr(a(seg)), len(X.seg),
                                ptr(a(cor)), *[ptr(x) for x in src], ptr(cpt), ptr(G), int(base), EPS, TINY, K, threads)
    return _fetch(lib, h)


def _fetch(lib, h):
    """a native cut's pieces -> (P, C, E, the input piece of each, labels)"""
    import ctypes
    f64, i64, u8 = ctypes.c_double, ctypes.c_int64, ctypes.c_uint8
    ptr = lambda x, t: x.ctypes.data_as(ctypes.POINTER(t))
    try:
        np_, nc = ctypes.c_int64(), ctypes.c_int64()
        if lib.ng_sizes(h, ctypes.byref(np_), ctypes.byref(nc)): raise GenError("a piece has more than %d corners" % K)
        xz, e = np.zeros((nc.value, 2)), np.zeros(nc.value, np.int64)
        cnt, src, lo = np.zeros(np_.value, np.int64), np.zeros(np_.value, np.int64), np.zeros(np_.value, np.uint8)
        lib.ng_fetch(h, ptr(xz, f64), ptr(e, i64), ptr(cnt, i64), ptr(src, i64), ptr(lo, u8))
    finally:
        lib.ng_free(h)
    w = max(int(cnt.max(initial=0)), 3)
    row = np.repeat(np.arange(len(cnt)), cnt)
    slot = np.arange(len(row)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    Po, Eo = np.zeros((len(cnt), w, 2)), np.full((len(cnt), w), -1, np.int64)
    Po[row, slot] = xz
    Eo[row, slot] = e
    return Po, cnt, Eo, src, lo


def _rounds_erosion_np(P, C, E, labels, X, o, starts, counts, base):
    """_rounds_erosion in numpy (the reference): the cuts written out as half-planes, then _rounds_np"""
    Hs, M = _erosion_planes(X, o)
    box = _erosion_boxes(X, o)
    Hid = np.where(np.arange(14)[None, :] < M[:, None], base + 14 * o[:, None] + np.arange(14)[None, :], -1)
    Po, Co, Eo, un, lab = _rounds_np(P.astype(np.float64), C, E, np.arange(len(P)), labels, Hs.astype(np.float64), Hid, M, box, starts, counts)
    return Po, Co, Eo, un, lab


def erode(M, U, r, timing=None):
    """the Mesh M (snap() of stage 1's surface U) less what the floods reach (THE RULES above) -> Surface of convex pieces (their heights:
    U's input planes), with .info"""
    import time
    t0 = time.perf_counter()
    Pc = mesh_pieces(M)
    t1 = time.perf_counter()
    X, info = erosion_cuts(Pc, r)
    t2 = time.perf_counter()
    # LINE IDS: every side's whole-number line and every cut's that a kept piece has a side on, one id each, numbered in the order of
    # the lines. A cut's half-plane goes into the cutting as a code (ns + 14 x its cut + its number) and gets its id after. HOW IT STAYS
    # FAST: most cuts' lines end on no kept piece (measured 2026-11-23: Dodongo's Cavern has 282 M half-planes in its cuts, its kept
    # pieces sides on 1.4 M lines). Only the ids' order matters after (sides(): a line group's direction is its lowest id's), and
    # leaving lines out keeps the order of the rest.
    P, C = Pc.P, Pc.C
    n, k = P.shape[:2]
    Pn = _nxt(P, C)
    sa, sb = Pn[..., 1] - P[..., 1], P[..., 0] - Pn[..., 0]
    live = np.arange(k)[None, :] < C[:, None]
    su, sinv = _unique_rows(np.stack(_canon(sa, sb, sa * P[..., 0] + sb * P[..., 1]), -1)[live], inverse=True)
    ns = len(su)
    E = np.full((n, k), -1, np.int64)
    E[live] = sinv
    o = np.lexsort((-X.area, X.piece))
    counts = np.bincount(X.piece, minlength=n)
    labels = M.label[Pc.face]
    global K
    K0, K = K, max(K, K_ERODE)
    try:
        Po, Co, Eo, un, lab = _rounds_erosion(P, C, E, labels, X, o, np.cumsum(counts) - counts, counts, ns)
    finally:
        K = K0
    big = (Co > 2) & (_area(Po, Co) > TINY)
    Po, Co, Eo, un, lab = Po[big], Co[big], Eo[big], un[big], lab[big]
    code = np.unique(Eo[Eo >= ns])
    r_, j_ = (code - ns) // 14, (code - ns) % 14
    ur, ui = np.unique(r_, return_inverse=True)
    h = _erosion_planes(X, ur)[0][ui.reshape(-1), j_]
    uniq, inv = _unique_rows(np.concatenate([su, np.stack(_canon(h[:, 0], h[:, 1], h[:, 2]), -1)]), inverse=True)
    sel = Eo >= 0
    e = Eo[sel]
    Eo[sel] = np.where(e < ns, inv[np.minimum(e, ns - 1)], inv[ns + np.searchsorted(code, e)])
    t3 = time.perf_counter()
    out = Surface()
    out.poly, out.cnt, out.edge, out.face, out.label = Po, Co, Eo, M.face[Pc.face[un]], lab
    out.lines = uniq.astype(np.float64)
    out.T, out.N, out.D = U.T, U.N, U.D
    info.update(pieces_in=n, flat_sides=Pc.flat, pieces_out=len(Po), lines=len(uniq))
    out.info = info
    if timing is not None:
        timing.update(info, pieces=t1 - t0, floods=t2 - t1, cut=t3 - t2)
    return out


# ============================================================================================================== STAGE 5: PRUNING
# (erosion.md section 2; program.md 0x203cd60) A region is the pieces joined through shared sides. A region goes when its area seen from
# above is under MIN_REGION and no seed point has its nearest piece in it (3D, within SEED_REACH). The area is summed per input face,
# each face's truncated to whole quanta squared (the program's sum; ours are pieces, not the program's faces: a region near the limit
# can differ by a few quanta squared).
MIN_REGION = 11.0            # (m^2: measured on the 78 maps, the program does not hold it: erosion.md section 2)
SEED_REACH = 1.0             # (m: minDistanceToSeedPoints, program.md 0x6c)
# (the seed points themselves: oot/navinput.py seeds())

def _piece_cells(V):
    live = np.arange(V.poly.shape[1])[None, :] < V.cnt[:, None]
    cen = np.where(live[..., None], V.poly, 0.0).sum(1) / np.maximum(V.cnt, 1)[:, None]
    return np.floor(cen / CELL).astype(np.int64)


def nearest(V, pts, reach):
    """for points (m, 3) quanta: the pieces nearest each in 3D within `reach` quanta (ties: all equally near) -> (point (k,), piece (k,))"""
    cell = _piece_cells(V)
    ck = ((cell[:, 0] + (1 << 20)) << 22) | (cell[:, 1] + (1 << 20))
    o = np.argsort(ck, kind="stable")
    sk = ck[o]
    pi, ce = [], []
    for dx in (0, 1):
        for dz in (0, 1):
            cx = np.floor((pts[:, 0] - reach) / CELL).astype(np.int64) + dx
            cz = np.floor((pts[:, 2] - reach) / CELL).astype(np.int64) + dz
            ok = (cx * CELL <= pts[:, 0] + reach) & (cz * CELL <= pts[:, 2] + reach)
            key = ((cx + (1 << 20)) << 22) | (cz + (1 << 20))
            l, r = np.searchsorted(sk, key, "left"), np.searchsorted(sk, key, "right")
            m = np.where(ok, r - l, 0)
            pi.append(np.repeat(np.arange(len(pts)), m))
            ce.append(o[np.repeat(l, m) + (np.arange(int(m.sum())) - np.repeat(np.cumsum(m) - m, m))])
    p, c = np.concatenate(pi), np.concatenate(ce)
    if not len(p): return p, c
    s = pts[p]
    k = V.poly.shape[1]
    live = np.arange(k)[None, :] < V.cnt[c][:, None]
    P2 = V.poly[c]
    f = V.face[c]
    Y = V.height(P2[..., 0], P2[..., 1], f[:, None])
    A = np.stack([P2[..., 0], Y, P2[..., 1]], -1)
    B = np.roll(A, -1, axis=1)
    last = V.cnt[c] - 1
    B[np.arange(len(c)), last] = A[:, 0]
    # inside: the point straight onto the plane falls in the piece seen from above
    N = V.N[f].astype(np.float64)
    dist_plane = ((N * s).sum(1) - V.D[f]) / np.linalg.norm(N, axis=1)
    sp = s - (dist_plane / np.linalg.norm(N, axis=1))[:, None] * N
    cr = (B[..., 0] - A[..., 0]) * (sp[:, None, 2] - A[..., 2]) - (B[..., 2] - A[..., 2]) * (sp[:, None, 0] - A[..., 0])
    inside = np.where(live, cr >= 0, True).all(1)
    # else the nearest point on its sides
    d = B - A
    t = np.clip(((s[:, None] - A) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-300), 0, 1)
    e = np.where(live, np.linalg.norm(A + d * t[..., None] - s[:, None], axis=-1), np.inf).min(1)
    dist = np.where(inside, np.abs(dist_plane), e)
    ok = dist <= reach
    p, c, dist = p[ok], c[ok], dist[ok]
    best = np.full(len(pts), np.inf)
    np.minimum.at(best, p, dist)
    tie = dist <= best[p] + 1e-9 * np.maximum(best[p], 1.0)
    return p[tie], c[tie]


def prune(V, S, joins, seeds, min_area=MIN_REGION):
    """the pieces of V in regions that stay -> (keep (n,) bool, region (n,), counts dict). seeds (m, 3) metres"""
    ia, ib = joins[0], joins[1]
    reg = _components(len(V.poly), S.piece[ia], S.piece[ib])
    kept = np.zeros(len(V.poly), bool)
    if len(seeds):
        _, c = nearest(V, np.asarray(seeds, np.float64) * Q, SEED_REACH * Q)
        kept[reg[c]] = True
    # area: per region and input face, truncated to whole quanta squared, then summed
    a = _area(V.poly, V.cnt)
    key, inv = _unique_rows(np.stack([reg, V.face], 1), inverse=True)
    fa = np.floor(np.bincount(inv.reshape(-1), a, len(key)))
    ra = np.bincount(key[:, 0], fa, len(V.poly))
    keep = kept[reg] | (ra[reg] >= min_area * Q * Q)
    roots = np.unique(reg)
    return keep, reg, dict(regions=len(roots), seeded=int(kept[roots].sum()), dropped=len(np.unique(reg[~keep])))


# ============================================================================================================== STAGE 7: CANONICALIZATION
# (erosion.md section 3 "Canonicalization", read in the program: 0x2049c20 -> 0x2049cd0) The corners are sorted and equal ones welded
# (SortAndWeldVertices: one corner for one point, whichever joined region it came from), the edges sorted by (start corner, end corner,
# the corner after) and the faces by their edges (CanonicalizeMesh). No corner is merged or dropped: a corner in the middle of a straight
# side stays. It only fixes the order, so what follows does not depend on how the work was split.
# Ours (labelled): a face's edges stay together, so each face starts at its least edge by that key, and the faces are sorted by it.
def canonicalize(M):
    """M with its corners welded and sorted (x, z, then height: the program's x, y, z) and its edges and faces in the canonical order"""
    V, vi = _unique_rows(M.V, inverse=True)
    ev = vi[M.ev]
    nf, ne = len(M.fs), len(M.ev)
    fid = np.repeat(np.arange(nf), M.fn)
    pos = np.arange(ne) - M.fs[fid]
    nx = M.fs[fid] + (pos + 1) % M.fn[fid]
    k1, k2, k3 = ev, ev[nx], ev[nx[nx]]
    # each face's least edge by (start, end, after): its first
    o = np.lexsort((k3, k2, k1, fid))
    first = o[np.r_[0, np.nonzero(np.diff(fid[o]))[0] + 1]]     # (every face has 3 corners or more, so each has a run)
    # the faces in the order of their first edges (a tie keeps the old order)
    fo = np.lexsort((np.arange(nf), k3[first], k2[first], k1[first]))
    fn = M.fn[fo]
    fs = np.cumsum(fn) - fn
    rank = np.empty(nf, np.int64); rank[fo] = np.arange(nf)
    rot = first - M.fs                                     # (each face's turn: its first edge's place in it)
    new = fs[rank[fid]] + (pos - rot[fid]) % M.fn[fid]     # (each old edge's new index)
    out = Mesh()
    out.V = V
    out.ev = np.empty(ne, np.int64); out.ev[new] = ev
    out.opp = np.full(ne, -1, np.int64)
    j = M.opp >= 0
    out.opp[new[j]] = new[M.opp[j]]
    out.fs, out.fn = fs, fn
    out.face, out.label, out.region = M.face[fo], M.label[fo], M.region[fo]
    return out


# ============================================================================================================== STAGE 8: SIMPLIFICATION
# (tasks/walkmap/simplify.md, read in the program) In native code (native/navsimp.cpp), step by step in the program's order: the cut
# into triangles (the ear clip), each triangle's height range, the merge of stacked corners, the collapse rounds, Delaunay flips and
# the merge into convex faces (simplify.md Q5). Face data (simplify.md "Features"):
# int 0 the material and links, int 1 the user tags (LowCeiling 1); the limit pair (face overlay 7, clipping.md section 2): (1.0, 0.1) m
# for a plain face, (0.1, 1.0) m for one with a material 1..12, an object link (bit 55) or any tag bit; trunc(h x 128) quanta.
PAIR_PLAIN, PAIR_SPECIAL = (128, 12), (12, 128)


def face_data(M):
    """each face's data ints (f, 2) and limit pair (f, 2) for the simplification. So far: LowCeiling (label 1) is user tag 1; the
    materials, object links and the other tags (Water, Damage, painters, Narrow...) come with the faces' data (still to come)"""
    fd = np.zeros((len(M.fs), 2), np.int32)
    fd[:, 1] = (M.label == 1).astype(np.int32)
    mat = (fd[:, 0] >> 26) & 63
    special = (fd[:, 1] != 0) | ((mat >= 1) & (mat <= 12)) | (((fd[:, 0] >> 23) & 1) == 1)      # (key bit 55 = int 0 bit 23)
    pair = np.where(special[:, None], np.array(PAIR_SPECIAL, np.int32), np.array(PAIR_PLAIN, np.int32))
    return fd, pair


def _ns_load():
    import ctypes
    lib = _load()
    if not hasattr(lib, "_ns"):
        i64p, i32p, i64 = ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_int32), ctypes.c_int64
        lib.ns_begin.restype = ctypes.c_void_p
        lib.ns_begin.argtypes = [i64, i64p, i64, i64p, i64p, i64p, i64p, i32p, i32p, i32p, i32p, i64, i64, i64]
        lib.ns_counts.argtypes = [ctypes.c_void_p, i64p]
        lib.ns_corners.restype = i64
        lib.ns_corners.argtypes = [ctypes.c_void_p]
        lib.ns_fetch.argtypes = [ctypes.c_void_p, i64p, i64p, i32p, i64p, i64p, i64p]
        lib.ns_free.argtypes = [ctypes.c_void_p]
        lib._ns = True
    return lib


def simplify(M, L, R, C):
    """the canonical Mesh M simplified with the height limits L, R and the border limit C (metres; floor(x 128) quanta, simplify.md Q1
    "Settings") -> (Mesh, counts): the collapse rounds, Delaunay flips and convex merges (simplify.md Q5), edges and vertices numbered as
    the program numbers them (Q5 "Output"); faces as corner lists from each face's first edge"""
    import ctypes
    lib = _ns_load()
    q = lambda x: int(math.floor(x * Q))
    fd, pair = face_data(M)
    a = lambda x, t=np.int64: np.ascontiguousarray(x, t)
    V, fs, fn, ev, opp = a(M.V), a(M.fs), a(M.fn), a(M.ev), a(M.opp)
    fd0, fd1, v1, v2 = a(fd[:, 0], np.int32), a(fd[:, 1], np.int32), a(pair[:, 0], np.int32), a(pair[:, 1], np.int32)
    p64 = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_int64))
    p32 = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_int32))
    h = lib.ns_begin(len(V), p64(V), len(fs), p64(fs), p64(fn), p64(ev), p64(opp), p32(fd0), p32(fd1), p32(v1), p32(v2), q(L), q(R), q(C))
    try:
        c = np.zeros(12, np.int64)
        lib.ns_counts(h, p64(c))
        n = int(lib.ns_corners(h))
        cnt, xyz, fdo = np.zeros(int(c[0]), np.int64), np.zeros((n, 3), np.int64), np.zeros((int(c[0]), 2), np.int32)
        eid, eopp, vid = np.zeros(n, np.int64), np.zeros(n, np.int64), np.zeros(n, np.int64)
        lib.ns_fetch(h, p64(cnt), p64(xyz), p32(fdo), p64(eid), p64(eopp), p64(vid))
    finally:
        lib.ns_free(h)
    out = Mesh()
    out.V = np.zeros((int(c[2]), 3), np.int64)        # the program's vertex order: first use as an edge start (simplify.md Q5 "Output")
    out.V[vid] = xyz
    out.ev = vid
    out.fn = cnt
    out.fs = np.cumsum(cnt) - cnt
    at = np.full(int(eid.max(initial=-1)) + 1, -1, np.int64)
    at[eid] = np.arange(n)
    out.opp = np.where(eopp >= 0, at[np.maximum(eopp, 0)], -1)
    out.fd = fdo
    out.label = (fdo[:, 1] & 1).astype(M.label.dtype)
    counts = dict(zip(("faces", "edges", "vertices", "unclipped", "stack_merges", "stack_new", "collapses", "three_borders",
                       "refused_height", "reflex", "flips", "merges"), c.tolist()))
    return out, counts


# ============================================================================================================== STAGE 9: THE FILE
# (tasks/walkmap/file.md; oot/navmesh.py writes it, oot/navbake.py's build_tree makes the face search tree.) The simplified Mesh as the
# game's map: points in metres (x, height, z), faces wound clockwise seen from above as every game map's are (file.md: the generator's
# plan here runs counter-clockwise in (x right, z up), so each face is written the other way round: an edge a -> b becomes b -> a, and
# its partner is its old partner's reverse), edge records (a, b, -1, partner, partner's face, flags 4 "original", 0, 0) as the game's,
# face data 2 ints (int 0 the material, the seed mark bit 24 and links; int 1 the user tags), edge data 0, the box the points' box grown by
# 1 m (navmesh.py), the erosion radius the map's own. Clusters: `clusters()` (tasks/walkmap/clusters.md).
SEED_BIT = 1 << 24
SEED_UP, SEED_DOWN = 0.5, 2.0       # (m: a seed marks the face under it, from this far over it to this far under it, the highest one. GUESS,
#                                     labelled: the makers' tool's rule is not read; measured, the seed types stand on a marked face 98.5-100 %)


def to_faces(T):
    """the simplified Mesh T as the file's lists: (V (v, 3) metres x, y up, z; faces [(start edge, -1, n, 0)]; edges [(a, b, -1, partner,
    partner's face, 4, 0, 0)]; fd (f, 2) int32), each face wound the game's way (clockwise seen from above)"""
    nf = len(T.fs)
    V = np.stack([T.V[:, 0], T.V[:, 2], T.V[:, 1]], 1).astype(np.float64) / Q
    fid = np.repeat(np.arange(nf), T.fn)
    pos = np.arange(len(T.ev)) - T.fs[fid]
    nx = T.fs[fid] + (pos + 1) % T.fn[fid]
    # the reversed face: corner 0 stays first, then the others backwards; old edge i (corner i -> i + 1) becomes the new edge from corner i + 1
    # to corner i, which is new edge number (n - 1 - i)
    new = T.fs[fid] + (T.fn[fid] - 1 - pos)
    a, b = np.empty(len(T.ev), np.int64), np.empty(len(T.ev), np.int64)
    a[new], b[new] = T.ev[nx], T.ev
    opp = np.full(len(T.ev), -1, np.int64)
    j = T.opp >= 0
    opp[new[j]] = new[T.opp[j]]
    ofc = np.where(opp >= 0, fid[np.maximum(opp, 0)], -1)      # (fid is the same for the new numbering: faces keep their edge ranges)
    faces = [(int(s), -1, int(n), 0) for s, n in zip(T.fs, T.fn)]
    edges = [(int(x), int(y), -1, int(o), int(f), 4, 0, 0) for x, y, o, f in zip(a.tolist(), b.tolist(), opp.tolist(), ofc.tolist())]
    fd = np.array(T.fd, np.int64).reshape(nf, 2).astype(np.int32) if getattr(T, "fd", None) is not None else np.zeros((nf, 2), np.int32)
    return V, faces, edges, fd


def face_boxes(V, faces, edges):
    """(lo, hi) (f, 3) each face's box, metres"""
    E0 = np.array([e[0] for e in edges], np.int64)
    fs = np.array([f[0] for f in faces], np.int64); fn = np.array([f[2] for f in faces], np.int64)
    fid = np.repeat(np.arange(len(faces)), fn)
    P = V[E0]
    lo = np.full((len(faces), 3), np.inf); hi = np.full((len(faces), 3), -np.inf)
    np.minimum.at(lo, fid, P); np.maximum.at(hi, fid, P)
    return lo, hi


def mark_seeds(V, faces, edges, fd, seeds):
    """sets the seed bit (int 0 bit 24) on the face under each seed point (metres): the highest face holding it seen from above whose
    height there is within SEED_UP over it to SEED_DOWN under it. -> how many faces were marked"""
    if not len(seeds) or not len(faces): return 0
    lo, hi = face_boxes(V, faces, edges)
    E0 = np.array([e[0] for e in edges], np.int64)
    done = set()
    for p in np.asarray(seeds, np.float64).reshape(-1, 3):
        c = np.nonzero((lo[:, 0] <= p[0]) & (hi[:, 0] >= p[0]) & (lo[:, 2] <= p[2]) & (hi[:, 2] >= p[2])
                       & (lo[:, 1] <= p[1] + SEED_UP) & (hi[:, 1] >= p[1] - SEED_DOWN))[0]
        best, bh = -1, -np.inf
        for f in c.tolist():
            s, _u, n, _un = faces[f]
            P = V[E0[s:s + n]]
            x, z = P[:, 0] - p[0], P[:, 2] - p[2]
            cr = x * np.roll(z, -1) - np.roll(x, -1) * z      # (clockwise seen from above: every cross <= 0 inside)
            if (cr > 1e-9).any(): continue
            nrm = np.cross(P[1] - P[0], P[2] - P[0])
            h = P[0, 1] if abs(nrm[1]) < 1e-12 else P[0, 1] - (nrm[0] * (p[0] - P[0, 0]) + nrm[2] * (p[2] - P[0, 2])) / nrm[1]
            if p[1] - SEED_DOWN <= h <= p[1] + SEED_UP and h > bh: best, bh = f, h
        if best >= 0: done.add(best)
    for f in done: fd[f, 0] |= SEED_BIT
    return len(done)


def write_map(V, faces, edges, fd, clusters, erosion, game=None):
    """the whole .bphnm (not compressed): `clusters` (cg_pos, cg_nodes, cg_edges, f2n) from clusters()"""
    from . import navmesh
    from .navbake import build_tree
    lo, hi = face_boxes(V, faces, edges)
    domain, codec = build_tree(lo, hi)
    vlo, vhi = V.min(0) - 1, V.max(0) + 1
    aabb = (tuple(float(x) for x in vlo), tuple(float(x) for x in vhi))
    cg_pos, cg_nodes, cg_edges, f2n = clusters
    return navmesh.write(faces=faces, edges=edges, vertices=[tuple(float(x) for x in v) for v in V], face_data=fd.reshape(-1).tolist(),
                         edge_data=[0] * len(edges), aabb=aabb, cg_pos=cg_pos, cg_nodes=cg_nodes, cg_edges=cg_edges, f2n=f2n, domain=domain,
                         codec=codec, erosion=erosion, extra=b"", game=game)


# ============================================================================================================== THE WHOLE GENERATOR
# The simplification's height limits per map (L = R, metres; tasks/walkmap/simplify.md "L and R per map": exact where the map has step
# joins or a sharp stop, measured). A map not in the table: SIMPLIFY_DEFAULT, a GUESS (labelled): the outdoor maps measured are 1.0, and
# every map's measured lower bounds (simplify.md, the 0.1/99.9 percentiles) are under it once the spikes from input the files lack are
# left out. C, the border limit: SIMPLIFY_C, a GUESS (simplify.md "C (guess)").
SIMPLIFY_LR = {"DodongoCavern": 0.1, "GerudoFortress_Adult": 0.2, "Graveyard_Child": 0.2, "KakarikoVillage_Adult": 1.0,
               "KakarikoVillage_Adult_Alternative": 1.0, "KakarikoVillage_Child": 1.0, "HountedWasteland_Adult": 1.0,
               "HountedWasteland_Child": 1.0, "GerudoThiefStage": 1.0}
SIMPLIFY_DEFAULT = 1.0
SIMPLIFY_C = 0.3


def make(soup, erosion, seeds, LR, C=SIMPLIFY_C, gap_q=GAP_Q, timing=None):
    """the whole generator, in the program's order (THE STAGES at the top), on an input Soup (oot/navinput.py), with the map's erosion
    radius (metres), its seed points (m, 3) and simplification limit LR -> the simplified Mesh (its faces' data in .fd)"""
    import time
    tm = timing if timing is not None else {}
    t = time.perf_counter()

    def lap(k):
        nonlocal t
        n = time.perf_counter()
        tm[k] = round(tm.get(k, 0.0) + n - t, 3)
        t = n
    U = surface(soup); lap("surface")
    S = sides(U); J, O, _ = connect(S); lap("connect")
    U, _gi = gap_pass(U, S, J, O, gap_q=gap_q); lap("gap pass")
    S = sides(U); J, O, _ = connect(S); lap("connect")
    U, _fi = fill_holes(U, S, J, O, gap_q=gap_q); lap("fill holes")
    S = sides(U); J, O, _ = connect(S); lap("connect")
    M0 = merge_convex(snap(U, S, J)); lap("snap")
    V = erode(M0, U, erosion); lap("erosion")
    S2 = sides(V); J2, _O2, _ = connect(S2); lap("connect")
    keep, _reg, _info = prune(V, S2, J2, np.asarray(seeds, np.float64).reshape(-1, 3)); lap("prune")
    M = canonicalize(snap(V, S2, J2, keep)); lap("snap")
    T, _c = simplify(M, LR, LR, C); lap("simplify")
    return T


# ============================================================================================================== THE CLUSTERS
# (tasks/walkmap/clusters.md, read in the program and rebuilt: f2n, the cluster count and the positions at a face's vertex mean exact on
# all 77 readable game maps; cg_nodes and the links' order and targets exact on 77 of 77.) In the program's order (clusterNavMesh 0x1f458e0):
# - generateClusters (native/navcluster.cpp): regions, each face's graph distances, the seeds, the k-means rounds;
# - lone faces: a cluster of one face with no traversable edge is dropped when the face holds no circle as wide as the erosion radius
#   (f2n -1; measured, clusters.md "Lone faces": dropped at most 0.959 r, kept at least 1.001 r; the program's own test is not read);
# - single-face clusters join the cluster across their first traversable edge (first only clusters of two or more faces);
#   each removal moves the last cluster into the freed number;
# - the positions: the representative face's vertex mean; one nearer the border than 0.51 d (d = 2 r) moves to a point with that
#   clearance in its own cluster (erosion.md section 4, measured: 0.408 m from the border at r 0.4). OURS: the nearest point with that
#   clearance among the cluster's face means pushed off the nearest border, an APPROXIMATION of the program's clearance query
#   (0x1e485a8), labelled;
# - the links: one record (from = the cluster across, to = the face's own) per pair, in face order, sorted by `from` with Havok's
#   quicksort (not stable). The cost: the program's findPath with the game's cost modifier, 1.0 a step (erosion.md "Link cost").
#   OURS: the fewest face steps from one representative face to the other; the program's non-whole costs (42 % of the game's) are not
#   known, so ours are whole numbers (labelled).
CL_PER, CL_SEED, CL_CAP = 20, 0x19D, 128


def _cl_load():
    import ctypes
    lib = _load()
    if not hasattr(lib, "_cl"):
        i64p, i64 = ctypes.POINTER(ctypes.c_int64), ctypes.c_int64
        lib.ng_clusters.restype = ctypes.c_void_p
        lib.ng_clusters.argtypes = [i64] + [i64p] * 7 + [ctypes.POINTER(ctypes.c_float), i64, ctypes.c_uint32, ctypes.c_int]
        lib.ng_cl_count.restype = i64
        lib.ng_cl_count.argtypes = [ctypes.c_void_p]
        lib.ng_cl_fetch.argtypes = [ctypes.c_void_p, i64p, i64p]
        lib.ng_cl_free.argtypes = [ctypes.c_void_p]
        lib._cl = True
    return lib


def _inradius(P):
    """the radius of the largest circle inside the convex polygon P (k, 2) (either way round)"""
    P = np.asarray(P, np.float64)
    s = np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
    if s < 0: P = P[::-1]
    d = np.roll(P, -1, 0) - P
    ln = np.hypot(d[:, 0], d[:, 1])
    ok = ln > 1e-12
    n = np.stack([d[ok, 1], -d[ok, 0]], 1) / ln[ok, None]      # (outward, counter-clockwise)
    c = (n * P[ok]).sum(1)

    def fits(r):
        Q = [tuple(p) for p in P]
        for (a, b), cc in zip(n, c):
            out, m = [], len(Q)
            for j in range(m):
                p, q = Q[j], Q[(j + 1) % m]
                fp, fq = a * p[0] + b * p[1] - (cc - r), a * q[0] + b * q[1] - (cc - r)
                if fp <= 0: out.append(p)
                if (fp < 0) != (fq < 0) and fp != fq:
                    t = fp / (fp - fq)
                    out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
            Q = out
            if len(Q) < 3: return False
        return True
    lo, hi = 0.0, float(ln.sum())
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if fits(mid) else (lo, mid)
    return lo


def _hk_sort(a, less):
    """hkAlgorithm::quickSortRecursive (0x1f51320): not stable"""
    def rec(d, h):
        while True:
            i, j = d, h
            piv = a[(d + h) >> 1]
            while True:
                while less(a[i], piv): i += 1
                while less(piv, a[j]): j -= 1
                if i <= j:
                    if i != j: a[i], a[j] = a[j], a[i]
                    i += 1
                    j -= 1
                if i > j: break
            if d < j: rec(d, j)
            if i < h:
                d = i
                continue
            return
    if len(a) > 1: rec(0, len(a) - 1)


def _bf16(x):
    """the top 16 bits of float32(x) (hkHalf16 is bfloat16, file.md)"""
    import struct
    return struct.unpack("<I", struct.pack("<f", float(np.float32(x))))[0] >> 16


def _cl_generate(V, faces, edges):
    """generateClusters in native code: (f2n, reps) as lists"""
    import ctypes
    lib = _cl_load()
    nf = len(faces)
    cols = [np.array([f[0] for f in faces], np.int64), np.array([f[2] for f in faces], np.int64)]
    cols += [np.array([e[j] for e in edges], np.int64) for j in (0, 1, 3, 4, 5)]
    V32 = np.ascontiguousarray(V, np.float32)
    i64 = lambda x: x.ctypes.data_as(ctypes.POINTER(ctypes.c_int64))
    h = lib.ng_clusters(nf, *[i64(x) for x in cols], V32.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), CL_PER, CL_SEED, CL_CAP)
    try:
        k = int(lib.ng_cl_count(h))
        f2n, reps = np.zeros(nf, np.int64), np.zeros(k, np.int64)
        lib.ng_cl_fetch(h, i64(f2n), i64(reps))
    finally:
        lib.ng_cl_free(h)
    return f2n.tolist(), reps.tolist()


def clusters(V, faces, edges, fd, erosion, lone=None):
    """the cluster graph of a map (to_faces' lists): (cg_pos [(x, y, z)], cg_nodes [(first edge, count)], cg_edges [16 bytes], f2n [int]).
    `lone(face) -> dropped?` stands in for the disc test when given (the check against the game's maps feeds it the game's answer)"""
    import struct
    from collections import deque
    nf = len(faces)
    V = np.asarray(V, np.float64)
    fs = np.array([f[0] for f in faces], np.int64); fn = np.array([f[2] for f in faces], np.int64)
    Ea = np.array([e[0] for e in edges], np.int64); Eb = np.array([e[1] for e in edges], np.int64)
    Eo = np.array([e[3] for e in edges], np.int64); Ef = np.array([e[4] for e in edges], np.int64)
    Efl = np.array([e[5] for e in edges], np.int64)
    f2n, reps = _cl_generate(V, faces, edges)

    def trav(f, e):
        return Eo[e] != -1 and not (Efl[e] & 0x20) and not (Efl[Eo[e]] & 0x20) and Ef[e] != f
    members = {}
    for f, c in enumerate(f2n): members.setdefault(c, []).append(f)
    cnt = [len(members.get(c, ())) for c in range(len(reps))]
    kk = [len(reps)]

    def swap_remove(c):
        kk[0] -= 1
        last = kk[0]
        if c != last:
            reps[c], cnt[c] = reps[last], cnt[last]
            for f in members.get(last, ()): f2n[f] = c
            members[c] = members.pop(last, [])
        else: members.pop(last, None)
    # lone faces (0x1f4718c..0x1f47d78)
    for c in range(len(reps) - 1, -1, -1):
        r = reps[c]
        if cnt[f2n[r]] > 1: continue
        if any(trav(r, e) for e in range(fs[r], fs[r] + fn[r])): continue
        drop = lone(r) if lone is not None else _inradius(V[Ea[fs[r]:fs[r] + fn[r]]][:, [0, 2]]) < erosion
        if not drop: continue
        f2n[r] = -1
        members.pop(c, None)
        swap_remove(c)
    # single-face clusters join a neighbour (0x1f47e24..0x1f48b30)
    anyok = False
    while True:
        changed = False
        c = kk[0]
        while c > 0:
            c -= 1
            r = reps[c]
            if cnt[f2n[r]] > 1: continue
            for e in range(fs[r], fs[r] + fn[r]):
                if not trav(r, e): continue
                n = f2n[Ef[e]]
                if not anyok and cnt[n] < 2: continue
                members.setdefault(n, []).append(r)
                members[f2n[r]] = []
                f2n[r] = n
                cnt[n] += 1
                swap_remove(c)
                changed = True
                break
        if changed: continue
        if anyok: break
        anyok = True
    reps = reps[:kk[0]]
    V32 = np.asarray(V, np.float32)

    def mean32(f):      # (the program's vertex mean, float32: 0x1e43ce0)
        acc = np.zeros(3, np.float32)
        for i in range(fn[f]): acc = (acc + V32[Ea[fs[f] + i]]).astype(np.float32)
        return (acc * (np.float32(1.0) / np.float32(fn[f]))).astype(np.float32)
    border = np.nonzero(Eo == -1)[0]
    BA, BB = V[Ea[border]][:, [0, 2]], V[Eb[border]][:, [0, 2]]
    want = 0.51 * 2 * erosion

    def clearance(p):
        if not len(BA): return np.inf, None
        d = BB - BA
        t = np.clip(((p - BA) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
        q = BA + d * t[:, None]
        w = np.hypot(*(p - q).T)
        j = int(np.argmin(w))
        return float(w[j]), q[j]
    cg_pos = []
    for c, r in enumerate(reps):
        p = mean32(r)
        if clearance(p[[0, 2]].astype(np.float64))[0] < want:
            best, bd = None, np.inf
            for f in members.get(c, ()):
                x = mean32(f).astype(np.float64)
                for _ in range(4):
                    cx, q = clearance(x[[0, 2]])
                    if cx >= want - 1e-6:
                        dd = float(np.hypot(*(x[[0, 2]] - p[[0, 2]])))
                        if dd < bd: best, bd = x.copy(), dd
                        break
                    v = x[[0, 2]] - q
                    nv = float(np.hypot(*v))
                    if nv < 1e-9: break
                    x[[0, 2]] = q + v / nv * want
            if best is not None: p = best.astype(np.float32)
        cg_pos.append(tuple(float(x) for x in p))
    # links: records in face order, then Havok's sort by `from`
    recs, seen = [], set()
    for f in range(nf):
        a = f2n[f]
        for e in range(fs[f], fs[f] + fn[f]):
            if not trav(f, e): continue
            b = f2n[Ef[e]]
            if a == -1 or b == -1 or a == b or (b, a) in seen: continue
            seen.add((b, a))
            recs.append((b, a))
    _hk_sort(recs, lambda x, y: x[0] < y[0])
    nbr = [[int(Ef[e]) for e in range(fs[f], fs[f] + fn[f]) if trav(f, e)] for f in range(nf)]

    def steps(s, t):      # (the cost, labelled above)
        if s == t: return 0
        got, q = {s: 0}, deque([s])
        while q:
            x = q.popleft()
            for y in nbr[x]:
                if y in got: continue
                got[y] = got[x] + 1
                if y == t: return got[y]
                q.append(y)
        return None
    cg_nodes, cg_edges = [], []
    j = 0
    for i in range(len(reps)):
        s = len(cg_edges)
        while j < len(recs) and recs[j][0] == i:
            b, a = recs[j]
            n = steps(reps[a], reps[b])
            if n is not None: cg_edges.append(struct.pack("<HHIQ", _bf16(max(n, 1) * 1.00390625), 0, 0, a))
            j += 1
        cg_nodes.append((s, len(cg_edges) - s))
    return cg_pos, cg_nodes, cg_edges, f2n

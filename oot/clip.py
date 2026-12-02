r"""THE TRUE CUT'S GEOMETRY: one triangle with a Cut Box taken out of it, as new triangles (a design decision, 2026-11-16:
a cut that adds new corners and faces so the edge is clean on the game's 3 to 5 m cliff facets).

`clip(tri, box)`: the part of a triangle OUTSIDE the box (or any convex cut shape: oot/cut.py Prism, its own faces in place of the box's six), as triangles whose corners are weights of the triangle's own three corners (so every
attribute of a new corner, its place, its picture coordinate, its normal, is the same weighted sum). Returns None when the box does not reach into
the triangle (it stays as it is), [] when the triangle lies wholly inside (it goes), else the list of weight triples, (k, 3, 3).

HOW. In the triangle's own plane (its weights are plane coordinates: the triangle is (0,0) (1,0) (0,1)):
  1. P = the triangle inside the box: the triangle clipped by the box's six faces in turn (a convex polygon; Sutherland and Hodgman).
  2. What is left, the triangle less P, is found from the two outlines: where P covers a stretch of the triangle's edge, the outline of what is left
     runs along the triangle's edge up to P, then back along P's own edge (through the triangle's inside) to where P leaves the edge again. Each such
     closed outline is filled by clipping ears. Where P touches no edge (a hole in the middle of a big facet: a 2 m doorway in a 5 m cliff facet), the
     ring between the triangle and P is filled by walking both outlines round P's middle together.
  3. Checked: the pieces' area is the triangle's less P's. When it is not (a degenerate case), None: the caller keeps the old rule for that triangle.
New corners lie only where the box's surface really crosses the triangle (never on a face's plane beyond the box), so two triangles that share an
edge get the same new corner on it and no gap opens between them."""
import numpy as np

EPS = 1e-9          # (in the triangle's plane, where its area is 0.5)
ON = 1e-7           # (a weight this small is 0: the corner is on the triangle's edge)


def _area(poly):
    p = np.asarray(poly, dtype=np.float64)
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _inside_box(loc, h, tol, box=None):
    if getattr(box, "poly", None) is not None: return bool((box.N @ loc - box.D <= tol).all())      # (a shape of other faces: oot/cut.py Prism)
    return bool((np.abs(loc) <= h + tol).all())


def _faces(box):
    """the shape's faces as (normal, offset) in its own frame, a point on its side of a face when normal . point <= offset: a box's six in the order the
    rule has always taken them (each axis, its low face first), a Prism's own (oot/cut.py)"""
    if getattr(box, "poly", None) is not None: return list(zip(box.N, box.D))
    return [(a, s) for a in range(3) for s in (-1.0, 1.0)]


def _side(box, face, q):
    """how far q lies on the shape's side of the face (m; < 0: beyond it)"""
    n, d = face
    if isinstance(n, int): return box.h[n] - d * q[n]      # (a box's face (axis, side): the very sum it has always been)
    return d - float(n @ q)


def _beyond(box, loc0):
    """are the three corners all beyond one face (the shape does not reach the triangle)"""
    if getattr(box, "poly", None) is not None: return bool(((loc0 @ box.N.T) >= box.D - 1e-9).all(0).any())
    h = box.h
    return bool(((loc0 >= h - 1e-9).all(0) | (loc0 <= -h + 1e-9).all(0)).any())


def _ears(poly):
    """a simple polygon (counter-clockwise, points in the plane) as triangles of its own points' indices; None when it can't be done"""
    idx = list(range(len(poly)))
    p = [np.asarray(q, dtype=np.float64) for q in poly]
    out = []
    cross = lambda a, b, c: (p[b][0] - p[a][0]) * (p[c][1] - p[a][1]) - (p[b][1] - p[a][1]) * (p[c][0] - p[a][0])
    guard = 0
    while len(idx) > 3:
        guard += 1
        if guard > 10000: return None
        n, done = len(idx), False
        for k in range(n):
            a, b, c = idx[k - 1], idx[k], idx[(k + 1) % n]
            if cross(a, b, c) <= EPS: continue
            ok = True
            for m in idx:
                if m in (a, b, c): continue
                if np.abs(p[m] - p[a]).max() < ON or np.abs(p[m] - p[b]).max() < ON or np.abs(p[m] - p[c]).max() < ON: continue
                if cross(a, b, m) > -EPS and cross(b, c, m) > -EPS and cross(c, a, m) > -EPS: ok = False; break
            if ok:
                out.append((a, b, c)); idx.pop(k); done = True
                break
        if not done:      # (no ear with an area: a corner on a straight stretch, or a doubled point, goes without a triangle)
            flat = [k for k in range(len(idx)) if abs(cross(idx[k - 1], idx[k], idx[(k + 1) % len(idx)])) <= EPS]
            if not flat: return None
            idx.pop(flat[0])
    if len(idx) == 3 and cross(*idx) > EPS: out.append(tuple(idx))
    return out


WHY = []      # (the last give-up's reason: for the tests)


def reach(tri, box):
    """how deep the triangle reaches into the box (m): 0 when it does not, else how far inside the box the middle of the triangle's part in the box
    lies. Exact, where four sample points of a big facet can all miss a small box."""
    tri = np.asarray(tri, dtype=np.float64)
    loc0, h = box.local(tri), box.h
    if _beyond(box, loc0): return 0.0
    poly = [loc0[0], loc0[1], loc0[2]]
    for face in _faces(box):
        if not poly: return 0.0
        d = [_side(box, face, q) for q in poly]
        new = []
        for i in range(len(poly)):
            q0, q1, d0, d1 = poly[i], poly[(i + 1) % len(poly)], d[i], d[(i + 1) % len(poly)]
            if d0 >= -1e-12: new.append(q0)
            if (d0 > 1e-12 and d1 < -1e-12) or (d0 < -1e-12 and d1 > 1e-12): new.append(q0 + (q1 - q0) * (d0 / (d0 - d1)))
        poly = new
    if len(poly) < 3: return 0.0
    mid = np.mean(poly, axis=0)
    if getattr(box, "poly", None) is not None: return max(0.0, float((box.D - box.N @ mid).min()))
    return max(0.0, float((h - np.abs(mid)).min()))


def clip(tri, box):
    """see the module's text. `tri`: (3, 3) points in the frame the box is given in; `box`: an oot.cut.Box (centre c, half sizes h, axes r)"""
    tri = np.asarray(tri, dtype=np.float64)
    loc0 = box.local(tri)                                # (3, 3): the corners in the box's own frame
    h = box.h
    if _beyond(box, loc0): return None      # (wholly beyond one face)
    W = [np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])]
    loc = lambda w: w @ loc0
    # 1. P: the triangle clipped by the shape's faces (a box's six) (weights kept)
    poly = list(W)
    for face in _faces(box):
        if not poly: break
        d = [_side(box, face, loc(w)) for w in poly]      # (>= 0: on the shape's side of this face)
        new = []
        for i in range(len(poly)):
            w0, w1, d0, d1 = poly[i], poly[(i + 1) % len(poly)], d[i], d[(i + 1) % len(poly)]
            if d0 >= -1e-12: new.append(w0)
            if (d0 > 1e-12 and d1 < -1e-12) or (d0 < -1e-12 and d1 > 1e-12):
                t = d0 / (d0 - d1)
                new.append(w0 + (w1 - w0) * t)
        poly = new
    P = []
    for w in poly:      # (doubled points off)
        w = np.where(np.abs(w) < ON, 0.0, w)
        w = w / w.sum()
        if not P or np.abs(P[-1] - w).max() > ON: P.append(w)
    if len(P) > 1 and np.abs(P[0] - P[-1]).max() <= ON: P.pop()
    xy = lambda w: (float(w[1]), float(w[2]))
    if len(P) < 3: return None
    aP = _area([xy(w) for w in P])
    if aP <= 1e-9: return None                           # (the box only touches it)
    if aP >= 0.5 - 1e-9: return np.zeros((0, 3, 3))      # (wholly inside)
    # 2. the triangle's outline with P's points that lie on it, in order
    on_edge = lambda w: [e for e in range(3) if w[(e + 2) % 3] <= ON]      # (edge e runs from corner e to corner e + 1: the third weight is 0)
    T = []
    for e in range(3):
        pts = [w for w in P if e in on_edge(w) and np.abs(w - W[e]).max() > ON and np.abs(w - W[(e + 1) % 3]).max() > ON]
        pts.sort(key=lambda w: w[(e + 1) % 3])
        T.append(W[e]); T += pts
    nT = len(T)
    same = lambda a, b: np.abs(a - b).max() <= ON
    nP = len(P)
    p_of = lambda w: next((k for k in range(nP) if same(P[k], w)), None)
    t_of = lambda w: next((k for k in range(nT) if same(T[k], w)), None)
    pk = [p_of(w) for w in T]
    # (a stretch of the triangle's outline is P's too when its two ends follow each other on P's outline: so also when the stretch lies IN a face)
    covered = [pk[i] is not None and pk[(i + 1) % nT] is not None and pk[(i + 1) % nT] == (pk[i] + 1) % nP for i in range(nT)]
    tris = []
    if all(k is None for k in pk):
        # a hole in the middle: the triangle's outline, a bridge to P's nearest corner it can see, P's outline the other way round, and back: one outline
        cr = lambda a, b, c: (xy(b)[0] - xy(a)[0]) * (xy(c)[1] - xy(a)[1]) - (xy(b)[1] - xy(a)[1]) * (xy(c)[0] - xy(a)[0])
        pairs = sorted((float(np.linalg.norm(np.subtract(xy(T[i]), xy(P[j])))), i, j) for i in range(nT) for j in range(nP))
        pick = next(((i, j) for _d, i, j in pairs if cr(P[j - 1], P[j], T[i]) < -EPS or cr(P[j], P[(j + 1) % nP], T[i]) < -EPS), None)
        if pick is None: WHY.append("bridge"); return None
        i, j = pick
        loop = [T[(i + k) % nT] for k in range(nT + 1)] + [P[(j - k) % nP] for k in range(nP + 1)]
        ears = _ears([xy(w) for w in loop])
        if ears is None: WHY.append("ears-hole"); return None
        tris = [(loop[a], loop[b], loop[c]) for a, b, c in ears]
    else:
        used = [False] * nT
        for start in range(nT):
            if covered[start] or used[start]: continue
            loop, i, guard = [], start, 0
            while True:
                guard += 1
                if guard > 200: WHY.append("walk"); return None
                loop.append(T[i]); used[i] = True      # (along the triangle's own edge, where P does not cover it)
                i = (i + 1) % nT
                if pk[i] is not None:                  # (a point of P's outline: what is left lies round P here, so back along P's edge, P on the right,
                    j = pk[i]                          #  until P's outline meets a stretch of the triangle's edge it does not cover. Also where P only
                    loop.append(P[j])                  #  touches the edge at one point: the two sides of that point are two pieces)
                    while True:
                        guard += 1
                        if guard > 200: WHY.append("walk-p"); return None
                        j = (j - 1) % nP
                        k = t_of(P[j])
                        if k is not None and not covered[k]:
                            i = k
                            break
                        loop.append(P[j])
                if i == start: break
            ears = _ears([xy(w) for w in loop])
            if ears is None: WHY.append("ears"); return None
            tris += [(loop[a], loop[b], loop[c]) for a, b, c in ears]
    out = []
    for a, b, c in tris:
        ar = _area([xy(a), xy(b), xy(c)])
        if abs(ar) <= 1e-10: continue
        out.append((a, b, c) if ar > 0 else (a, c, b))
    # 3. the check
    total = sum(_area([xy(a), xy(b), xy(c)]) for a, b, c in out)
    if abs(total - (0.5 - aP)) > 1e-6: WHY.append("area"); return None
    for a, b, c in out:      # (and no piece's middle inside the box)
        if _inside_box(loc((a + b + c) / 3), h, -1e-6, box): WHY.append("inside"); return None
    return np.array(out, dtype=np.float64).reshape(-1, 3, 3)

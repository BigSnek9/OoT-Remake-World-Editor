r"""CUT: take away the part of a solid piece that pokes into a Cut Box, so nothing clips through, in the game and in a mod used on another machine
(a design decision, 2026-11-16: a true cut of the files, not a stand-in).

WHAT A CUT IS. Each cut piece becomes a copy of its type under a name of its own (<base>_MkC<key>), as a solid copy is (oot/solid.py), with two files
changed IN PLACE (no byte moves, so no file has to be rebuilt): a copy of its model and a copy of its collision mesh. The same rule shapes both:
  1. THE SOLID is the piece's own collision mesh as the game has it (oot/phsh.py), in the piece's frame with its size applied.
  2. A corner that lies inside a Cut Box moves to the box's face: the nearest face point that still has the piece's solid behind it (so the part
     poking in is pressed flat against the box, and a corner at the mouth of a hole goes to the hole's rim, not across it).
  2b. A moved corner goes on to the EDGE between two faces when a neighbour went to the other face, or stayed outside beyond it (`crisp`): the
     triangles between two faces fold onto the edge, so none cuts across a box's edge.
  3. A triangle with a moved corner that still crosses the box more than a fifth of its half thickness is taken away (a triangle of no size).
     The pressed triangles stay: they are the cut's flat face, so the piece stays closed where it was pressed.
THE TRUE CUT (2026-11-16), for the MODEL: step 3 is replaced. A triangle that still crosses a box is clipped at the
box's faces into new triangles with new corners (oot/clip.py: its part outside the box, exactly), and the model file is written again with them
(oot/bfresgrow.py: every plain model of the kit is laid out as this writes it, proved by writing each again unchanged). So the picture's edge is the
box's own, straight, on any facet size; a doorway in the middle of one 5 m cliff facet is a clean hole. Every level of detail is cut the same way.
The COLLISION still follows the three steps as written (its file is not written whole yet), so what follows is true of the collision only:

What this can't do, because NOTHING IS ADDED (no new corner, no new triangle): where the piece's mesh is coarser than the box (one corner where the
cut needs four), step 3 leaves a hole into the piece, which is a shell; a box bored right through leaves the hole's inside wall open; and a triangle
bigger than the box, with every corner outside it, still crosses it (`left` in the report: how deep). The proper answer to all three is a cut that
adds corners and triangles: rebuilt files, not built yet (the collision file's whole layout is known now: oot/phsh.py).

FILES OF A CUT COPY (files()): its pack (the solid copy's, with its own ModelInfo and its own Physical ShapeParam), `Model/<name>.<FmdbName>.bfres.zs`
(its ModelInfo and its ActorInfo row: ModelProjectName <name>, FmdbName kept, as the model inside the file keeps its name. The game names every model
file <ModelProjectName>.<FmdbName>: all 7,227 actors. SEEN IN THE GAME, 2026-11-16: the pack and the collision file under their new names are loaded
(the log), and a model named <name>.<name> is never asked for, so the piece is not drawn),
`Phive/Shape/Dcc/<name>__Physical.Nin_Ounce_NVN2.bphsh.zs`, its rows in the ActorInfo / GameActorInfo / Tag tables, and SIZE HINTS
(`ZeldaMaker/size_hints.json` in the mod's romfs, read by oot/sizerows.py at install): each new file's size-table entry is the entry of the game's file
it is a same-size copy of (the game gives a model 21 to 40 KB over its file's size and a collision mesh about 380 bytes over: the table's own numbers).
SEEN IN THE GAME (2026-11-16, Kokiri Forest): a cut rock (Tall Jump Rock) is drawn from its model copy, cut where the box
was, and Link walks through the cut: the game takes a changed collision mesh and a model copy named <name>.<FmdbName>. The game's own cliffs were
drawn cut but kept their collision and their moss: their baked body stayed on (now moved off its bake, `scenery`) and the painted plants in the box
stayed (now taken away, oot/foliage.py `clear`). The cut rock stood dark (now lit from the probes, `_build`).

THE GAME'S OWN SCENERY a box reaches into is cut too (`scenery`): rebuilt as a cut copy where it stands, as a moved piece is rebuilt as a solid copy.

NOT cut (CutError says which): models stored packed (38 of the kit's 391 solid types), skinned models, the 15 boundary air walls, pieces without a
Physical mesh of their own, stair shapes (StairSlope / StairStep keep their shape), the ground itself (the Ground tool lowers it)."""
import hashlib
import os
import math
import struct

import numpy as np

from . import bfres, byml, npc_pack, phsh, solid
from .files import sarc_read, sarc_write

SUFFIX = "_MkC"
EPS = 0.002          # (m: a corner this near a face is on it)
SPAN = 0.2           # (of the box's half thickness: a moved triangle crossing deeper than this is taken away)
SPAN_MIN = 0.05      # (m)
REACH = 0.03         # (m: a collision face reaching deeper than this into a box goes)


class CutError(Exception):
    pass


# ============================================================================================================== the rule (pure geometry)
def winding(points, tris):
    """how many times the triangles wrap each point (about 1 inside a closed mesh, 0 outside; in between for an open one): (n,)
    (the solid angle of each triangle from the point, van Oosterom and Strackee's formula, summed; in single precision and by components: a cut of the
    game's own cliffs asks this of thousands of points against meshes of tens of thousands of triangles)"""
    points = np.asarray(points, dtype=np.float32)
    if not len(tris) or not len(points): return np.zeros(len(points))
    t = np.asarray(tris, dtype=np.float32)
    out = np.empty(len(points), dtype=np.float64)
    step = max(16, int(6_000_000 // max(1, len(t))))      # (about 6 million point-triangle pairs at a time)
    for i in range(0, len(points), step):
        p = points[i:i + step]
        ax, ay, az = (t[None, :, 0, k] - p[:, None, k] for k in range(3))
        bx, by, bz = (t[None, :, 1, k] - p[:, None, k] for k in range(3))
        cx, cy, cz = (t[None, :, 2, k] - p[:, None, k] for k in range(3))
        la, lb, lc = np.sqrt(ax * ax + ay * ay + az * az), np.sqrt(bx * bx + by * by + bz * bz), np.sqrt(cx * cx + cy * cy + cz * cz)
        num = ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)
        den = la * lb * lc + (ax * bx + ay * by + az * bz) * lc + (bx * cx + by * cy + bz * cz) * la + (cx * ax + cy * ay + cz * az) * lb
        out[i:i + step] = np.arctan2(num, den).sum(1, dtype=np.float64) / (2 * math.pi)
    return out


def inside(points, tris):
    return np.abs(winding(points, tris)) > 0.5


FIRM = 0.75      # (of a whole turn)


def firm(points, tris):
    """is the piece SOLID at these points, for sure: wrapped by its collision mesh nearly all the way round (FIRM). A closed rock is 1 inside; a
    cliff is an open sheet, a front with no back, about 0.5 just behind its face and less further in. SEEN IN THE GAME (2026-11-16, a
    Kokiri cliff): with 0.5 as the line, corners were pressed onto the box's far end behind the cliff's face, a wall in the picture (the cut did
    not go through every layer) and in the collision (Link could not walk through), where the cut should go right through and show out of bounds. So a cut
    face is made only where the piece is solid for sure; elsewhere the box cuts right through and what is behind shows."""
    return np.abs(winding(points, tris)) > FIRM


class Box:
    """a Cut Box in the piece's frame: centre, half sizes, axes (the columns of `r`)"""

    def __init__(self, centre, half, r=None):
        self.c, self.h = np.asarray(centre, dtype=np.float64), np.abs(np.asarray(half, dtype=np.float64))
        self.r = np.eye(3) if r is None else np.asarray(r, dtype=np.float64)
        self._samples = None
        self.cell = max(float(2 * self.h[k] / self.grid(k)) for k in range(3))      # (the face grid's widest cell)

    def grid(self, k): return int(min(24, max(4, math.ceil(2 * self.h[k] / 0.15))))      # (cells of the face grid along axis k: 15 cm, at most 24)

    def local(self, p): return (np.asarray(p, dtype=np.float64) - self.c) @ self.r

    def world(self, l): return np.asarray(l, dtype=np.float64) @ self.r.T + self.c

    def depth(self, p):
        """how deep each point is inside the box (m; 0 or less: outside)"""
        return (self.h - np.abs(self.local(p))).min(1)

    def samples(self, solid_tris):
        """points on the box's faces that have the solid behind them: (their box coordinates, axis, side)"""
        if self._samples is None:
            pts, ax, sd = [], [], []
            for a in range(3):
                u, v = [k for k in range(3) if k != a]
                nu, nv = self.grid(u), self.grid(v)
                gu, gv = np.meshgrid((np.arange(nu) + 0.5) / nu * 2 - 1, (np.arange(nv) + 0.5) / nv * 2 - 1)
                for s in (-1.0, 1.0):
                    q = np.zeros((gu.size, 3))
                    q[:, u], q[:, v], q[:, a] = gu.ravel() * self.h[u], gv.ravel() * self.h[v], s * self.h[a]
                    pts.append(q); ax.append(np.full(len(q), a)); sd.append(np.full(len(q), s))
            pts, ax, sd = np.concatenate(pts), np.concatenate(ax), np.concatenate(sd)
            behind = pts.copy()
            behind[np.arange(len(pts)), ax] += sd * 2 * EPS
            keep = firm(self.world(behind), solid_tris)
            self._samples = (pts[keep], ax[keep], sd[keep])
        return self._samples


def shave(points, solid_tris, boxes):
    """the rule's step 2 for a set of corners. → (their new places, which moved (bool), the cut face's normal at each moved one (pointing into the
    box: the way the new surface faces))"""
    p = np.array(points, dtype=np.float64)
    moved, normal = np.zeros(len(p), dtype=bool), np.zeros((len(p), 3))
    where = np.full((len(p), 3), -1, dtype=np.int64)      # (which box, which axis, which side (0 the low face, 1 the high one))
    for bi, box in enumerate(boxes):
        loc = box.local(p)
        idx = np.nonzero(((box.h - np.abs(loc)) > EPS).all(1))[0]
        if not len(idx): continue
        k = len(idx)
        cand = np.repeat(loc[idx][:, None, :], 6, axis=1)                 # (k, 6, 3): straight onto each of the six faces
        dist = np.zeros((k, 6))
        face = [(a, s) for a in range(3) for s in (-1.0, 1.0)]
        for f, (a, s) in enumerate(face):
            cand[:, f, a] = s * box.h[a]
            dist[:, f] = box.h[a] - s * loc[idx, a]
        behind = cand.copy()
        for f, (a, s) in enumerate(face): behind[:, f, a] += s * 2 * EPS
        ok = firm(box.world(behind.reshape(-1, 3)), solid_tris).reshape(k, 6)
        best = np.where(ok, dist, np.inf)
        pick = best.argmin(1)
        new = cand[np.arange(k), pick]
        nrm = np.array([[-s if a == x else 0.0 for x in range(3)] for a, s in face])[pick]
        fa, fs = np.array([a for a, _ in face])[pick], np.array([s for _, s in face])[pick]
        # the nearest point of the cut face itself (the box's faces where the solid is behind them), from a grid on the faces: taken when it is
        # nearer than the straight way by more than a grid cell (a corner beside a face the solid does not reach goes along that face, not across the box)
        sp, sa, ss = box.samples(solid_tris)
        straight = best[np.arange(k), pick]
        if len(sp):
            near_j, near_d = np.zeros(k, dtype=np.int64), np.zeros(k)
            for c0 in range(0, k, 512):
                d2 = ((loc[idx][c0:c0 + 512, None, :] - sp[None, :, :]) ** 2).sum(2)
                near_j[c0:c0 + 512] = d2.argmin(1)
                near_d[c0:c0 + 512] = np.sqrt(d2.min(1))
            use = near_d + box.cell < straight
            j = near_j[use]
            new[use], fa[use], fs[use] = sp[j], sa[j], ss[j]
            nrm[use] = np.array([[-ss[q] if sa[q] == x else 0.0 for x in range(3)] for q in j]).reshape(-1, 3)
        # (a corner with no solid face point to go to stays where it is: the piece is not solid there (an open sheet), so no cut face is made
        # of it. The true cut clips its triangles at the box; the collision's faces that reach in go)
        go = ok.any(1) | (use if len(sp) else np.zeros(k, dtype=bool))
        idx, new, nrm, fa, fs = idx[go], new[go], nrm[go], fa[go], fs[go]
        if not len(idx): continue
        p[idx] = box.world(new)
        normal[idx] = nrm @ box.r.T
        moved[idx] = True
        where[idx, 0], where[idx, 1], where[idx, 2] = bi, fa, (fs > 0).astype(np.int64)
    return p, moved, normal, where


def crisp(p, where, tris, boxes):
    """the rule's step 2b, in place on p: a moved corner goes on to the EDGE between its face and another when a neighbour (a corner it shares a
    triangle with) went to that other face, or stayed outside beyond that other face's plane without being beyond its own. Then no kept triangle
    cuts across a box's edge: the ones between two faces fold onto the edge itself."""
    if not len(tris): return p
    pairs = np.concatenate([tris[:, [0, 1]], tris[:, [1, 0]], tris[:, [1, 2]], tris[:, [2, 1]], tris[:, [0, 2]], tris[:, [2, 0]]])
    pairs = np.unique(pairs[pairs[:, 0] != pairs[:, 1]], axis=0)
    for bi, box in enumerate(boxes):
        mine = where[:, 0] == bi
        e = pairs[mine[pairs[:, 0]]]
        if not len(e): continue
        loc = box.local(p)
        v, n = e[:, 0], e[:, 1]
        av, sv = where[v, 1], where[v, 2] * 2.0 - 1.0
        want = np.zeros((len(p), 3))                       # (per corner and axis: -1 / +1 the face to go on to, 0 none, 9 both: none)
        n_mine = mine[n]
        # a neighbour on another (not opposite) face of this box
        other = n_mine & (where[n, 1] != av)
        tb, ts = where[n, 1], where[n, 2] * 2.0 - 1.0
        # a neighbour left outside: not beyond the corner's own face plane, but beyond another plane
        ln = loc[n]
        own = sv * ln[np.arange(len(n)), av] >= box.h[av] - EPS
        for axis in range(3):
            beyond = (~n_mine) & ~own & (av != axis) & (np.abs(ln[:, axis]) >= box.h[axis] - EPS)
            for cond, side in ((other & (tb == axis), ts), (beyond, np.sign(ln[:, axis]))):
                for vi, sd in zip(v[cond], side[cond]):
                    want[vi, axis] = sd if want[vi, axis] in (0, sd) else 9
        go = np.nonzero((want != 0).any(1))[0]
        for vi in go:
            for axis in range(3):
                if want[vi, axis] in (-1, 1): loc[vi, axis] = want[vi, axis] * box.h[axis]
        p[go] = box.world(loc[go])
    return p


def crossing(p, tris, boxes):
    """how deep each triangle (corner numbers into p) still crosses a box (m): the deepest of its middle and its sides' middles"""
    if not len(tris): return np.zeros(0)
    a, b, c = p[tris[:, 0]], p[tris[:, 1]], p[tris[:, 2]]
    pts = np.stack([(a + b + c) / 3, (a + b) / 2, (b + c) / 2, (c + a) / 2], axis=1).reshape(-1, 3)
    deep = np.zeros(len(pts))
    for box in boxes: deep = np.maximum(deep, box.depth(pts))
    return deep.reshape(-1, 4).max(1)


def limit(boxes):
    return max(SPAN_MIN, SPAN * min(float(b.h.min()) for b in boxes))


def cut_mesh(points, tris, solid_tris, boxes):
    """the whole rule for one mesh. → {points, moved, normal, gone (bool per triangle), left: the deepest a kept triangle still crosses (m)}"""
    tris = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    p, moved, normal, where = shave(points, solid_tris, boxes)
    crisp(p, where, tris, boxes)
    deep = crossing(p, tris, boxes)
    any_moved = moved[tris].any(1) if len(tris) else np.zeros(0, dtype=bool)
    flat = (tris[:, 0] == tris[:, 1]) | (tris[:, 1] == tris[:, 2]) | (tris[:, 0] == tris[:, 2]) if len(tris) else np.zeros(0, dtype=bool)
    gone = any_moved & (deep > limit(boxes)) & ~flat
    kept = ~gone & ~flat
    return {"points": p, "moved": moved, "normal": normal, "gone": gone, "left": float(deep[kept].max()) if kept.any() else 0.0}


# ================================================================================================================ the collision mesh
def collision(data, boxes, scale=(1, 1, 1)):
    """a .bphsh file's bytes with the rule applied in place. → (bytes, {moved, removed, left})"""
    try: m = phsh.read(data)
    except (phsh.PhshError, struct.error) as e: raise CutError(f"its collision is not a plain mesh ({e})")
    sc = np.asarray(scale, dtype=np.float64)
    solid_tris = m.triangles()[0] * sc
    if not len(solid_tris): raise CutError("its collision mesh has no triangles")
    if np.abs(solid_tris).max() > 1e5: raise CutError("its collision is stored another way (a boundary wall)")
    n_moved = n_gone = 0
    left = 0.0
    for k in range(len(m.sections)):
        v, pr = m.vertices(k) * sc, m.prims(k)
        tris, who = [], []
        for i, (a, b, c, d) in enumerate(pr):
            if a == b or b == c or a == c: continue
            tris.append((a, b, c)); who.append((i, 0))
            if c != d and a != d: tris.append((a, c, d)); who.append((i, 1))
        tri_arr = np.array(tris, dtype=np.int64).reshape(-1, 3)
        r = cut_mesh(v, tri_arr, solid_tris, boxes)
        for i in np.nonzero(r["moved"])[0]: m.move(k, int(i), r["points"][i] / sc)
        n_moved += int(r["moved"].sum())
        # WHAT GOES (seen in the game 2026-11-16, behind the Deku Tree: Link could not walk through the cut, the left-over collision was
        # still there): every face that really reaches into a box, moved corner or not. Three Kokiri cliffs kept faces 0.9, 0.6 and 0.1 m into a 2 m
        # box: big faces with every corner outside it, which the first rule left. Told exactly (clip.reach), not by sample points. The face goes whole,
        # so the opening is wider than the box until this file is written with new faces.
        from . import clip as _clip
        now = m.vertices(k) * sc      # (where the corners are in the file now: a pressed corner is kept inside its section's own box, so it may have stopped short)
        deep = np.zeros(len(tri_arr))
        if len(tri_arr):
            for box in boxes:
                loc = box.local(now[tri_arr].reshape(-1, 3)).reshape(-1, 3, 3)
                for t in np.nonzero((loc.min(1) < box.h - 1e-9).all(1) & (loc.max(1) > -box.h + 1e-9).all(1))[0]:
                    deep[t] = max(deep[t], _clip.reach(now[tri_arr[t]], box))
        if (deep <= REACH).any(): left = max(left, float(deep[deep <= REACH].max()))
        gone = {}
        for (i, w), g in zip(who, deep > REACH):
            if g: gone.setdefault(i, set()).add(w)
        for i, ws in gone.items():
            a, b, c, d = [int(x) for x in pr[i]]
            quad = c != d and a != d
            s = m.sections[k]
            if not quad or len(ws) == 2: m.remove(k, i)
            elif ws == {0}: m.b[s["prims"] + i * 4:s["prims"] + i * 4 + 4] = bytes([a, c, d, d])      # (the quad's other half stays, as a triangle)
            else: m.b[s["prims"] + i * 4:s["prims"] + i * 4 + 4] = bytes([a, b, c, c])
            n_gone += len(ws) if quad else 1
        if r["moved"].any() or gone: _refit(m, k)
    return m.bytes(), {"moved": n_moved, "removed": n_gone, "left": round(left, 3)}


def _refit(m, k):
    """section k's box tree made true again for its corners as they are now (bytes written in place), and the top tree's boxes widened to hold it"""
    s, b = m.sections[k], m.b
    v, pr = m.vertices(k), m.prims(k)
    u = v / s["scale8"] - s["off8"] if len(v) else v

    def node(i):
        at = s["bvh"] + i * phsh.NODE
        n = bytes(b[at:at + phsh.NODE])
        leaf = n[26] > n[27]
        lo_all, hi_all = np.full(3, 255.0), np.zeros(3)
        for c in range(4):
            if n[c] > n[4 + c]: continue      # (unused)
            if leaf:
                pts = u[pr[n[24 + c]]]
                lo, hi = np.floor(pts.min(0) + 1e-6), np.ceil(pts.max(0) - 1e-6)
            else:
                lo, hi = node(n[24 + c])
            lo, hi = np.clip(lo, 0, 255), np.clip(hi, 0, 255)
            for axis in range(3):
                b[at + axis * 8 + c] = int(lo[axis])
                b[at + axis * 8 + 4 + c] = int(hi[axis])
            lo_all, hi_all = np.minimum(lo_all, lo), np.maximum(hi_all, hi)
        return lo_all, hi_all

    if s["nodes"]: node(0)
    if not len(v): return
    lo, hi = v.min(0), v.max(0)
    top = m.data + 0x68                      # (hkcdSimdTree: +0x00 nodes hkRelArray {i64 offset, i32 count})
    off, count = struct.unpack_from("<qi", b, top)
    nodes = top + off
    child = k
    for i in range(count):                   # (the leaf node that holds this section, then its parents up to the root)
        at = nodes + i * 128
        if not b[at + 0x74] & 1: continue
        data = struct.unpack_from("<4I", b, at + 0x60)
        if child not in data: continue
        slot, is_leaf = data.index(child), True
        while True:
            for axis in range(3):
                l_at, h_at = at + axis * 0x20 + slot * 4, at + axis * 0x20 + 0x10 + slot * 4
                struct.pack_into("<f", b, l_at, min(struct.unpack_from("<f", b, l_at)[0], float(np.float32(lo[axis]) - np.float32(1e-3))))
                struct.pack_into("<f", b, h_at, max(struct.unpack_from("<f", b, h_at)[0], float(np.float32(hi[axis]) + np.float32(1e-3))))
            me, parent = (at - nodes) // 128, struct.unpack_from("<I", b, at + 0x78)[0]
            if parent == 0 or parent >= count or parent == me: break
            at = nodes + parent * 128
            data = struct.unpack_from("<4I", b, at + 0x60)
            if me not in data: break
            slot = data.index(me)
        break


# ====================================================================================================================== the model
def _pack10(n, w_bits):
    c = np.clip(np.rint(np.asarray(n) * 511.0), -511, 511).astype(np.int64) & 0x3FF
    return int(c[0] | c[1] << 10 | c[2] << 20 | (w_bits & 3) << 30)


def _enc(fmt, vals, old):
    """an attribute's bytes for these values in the format `fmt` (bfres.LAYOUT); `old`: a neighbour's bytes, kept for what is not a number to mix"""
    layout, kind = fmt >> 8, fmt & 0xFF
    if layout == 0x0E:
        w = struct.unpack_from("<I", old)[0] >> 30
        if kind == 2:
            v = np.asarray(vals[:3], dtype=np.float64)
            return struct.pack("<I", _pack10(v / max(np.linalg.norm(v), 1e-9), w))
        if kind == 1:
            c = np.clip(np.rint(np.asarray(vals[:3]) * 1023.0), 0, 1023).astype(np.int64)
            return struct.pack("<I", int(c[0] | c[1] << 10 | c[2] << 20 | w << 30))
        return bytes(old)
    if layout not in bfres.LAYOUT: return bytes(old)
    n, bits = bfres.LAYOUT[layout]
    v = np.asarray(vals[:n], dtype=np.float64)
    if kind == 5: return struct.pack("<%d%s" % (n, "e" if bits == 16 else "f"), *[float(x) for x in v]) if bits in (16, 32) else bytes(old)
    if kind in (1, 2):
        top = {(8, 1): 255, (8, 2): 127, (16, 1): 65535, (16, 2): 32767}.get((bits, kind))
        if top is None: return bytes(old)
        code = {(8, 1): "B", (8, 2): "b", (16, 1): "H", (16, 2): "h"}[(bits, kind)]
        return struct.pack("<%d%s" % (n, code), *[int(x) for x in np.clip(np.rint(v * top), -top if kind == 2 else 0, top)])
    return bytes(old)


def model(data, boxes, solid_tris, scale=(1, 1, 1)):
    """a .bfres file's bytes cut by the boxes, every shape and every level of detail. THE TRUE CUT when the file's layout is the one bfresgrow can
    write (every plain model of the kit): corners inside a box are pressed onto it (the rule's step 2), then every triangle that still crosses a box is
    clipped at the box's faces into new triangles with new corners (oot/clip.py), and the file is written again with them (oot/bfresgrow.py). Else the
    cut that adds nothing (`_model_in_place`: a crossing triangle is taken away whole). → (bytes, {moved, removed, added, left})"""
    from . import bfresgrow
    if bfresgrow.same(data):
        try: return _model_clip(data, boxes, solid_tris, scale)
        except bfresgrow.GrowError: pass
    out, rep = _model_in_place(data, boxes, solid_tris, scale)
    return out, dict(rep, added=0)


def _model_clip(data, boxes, solid_tris, scale):
    from . import bfresgrow, clip
    d = bytearray(data)
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    sc = np.asarray(scale, dtype=np.float64)
    pl = bfresgrow.plan(d)
    data_at = pl["data_at"]
    mdl = q(0x28)
    vbs, shps = q(mdl + 0x20), q(mdl + 0x28)
    n_vb, n_shp, _ = struct.unpack_from("<HHH", d, mdl + 0x68)
    bone_world, _m2b = bfres.skeleton(d, mdl)
    mats = {}
    for s_ in range(n_shp):
        so = shps + s_ * 0x60
        if struct.unpack_from("<I", d, so + 4)[0] & 0x10: raise CutError("its model is stored packed: it can't be cut yet")
        if d[so + 0x5A]: raise CutError("its model bends with a skeleton: it can't be cut")
        bone = struct.unpack_from("<H", d, so + 0x54)[0]
        mats.setdefault(struct.unpack_from("<H", d, so + 0x56)[0], bone_world[bone] if bone < len(bone_world) else np.eye(4))
    meshes = {}
    for c in pl["chunks"]:
        if c["kind"] == "idx" and c["prim"] == 3 and c["count"] >= 3: meshes.setdefault(c["vb"], []).append(c)
    vb_new, idx_new = {}, {}
    n_moved = n_gone = n_added = 0
    left = 0.0
    for c in pl["chunks"]:
        if c["kind"] != "vb" or c["vb"] not in mats: continue
        vbi, mat, count, v = c["vb"], mats[c["vb"]], c["count"], c["at"]
        attrs_at, strides_at = q(v + 0x08), q(v + 0x38)
        starts = [data_at + b["off"] for b in c["bufs"]]
        attr = {}
        for a in range(d[v + 0x4C]):
            ao = attrs_at + a * 0x10
            fmt, off, bi = struct.unpack_from("<IHH", d, ao + 8)
            attr[bfres._str(d, q(ao))] = (bi, off, fmt, c["bufs"][bi]["stride"])
        if "_p0" not in attr or attr["_p0"][2] not in (0x1505, 0x1805): raise CutError("its model keeps its corners in a form this can't write")
        p_bi, p_off, p_fmt, p_st = attr["_p0"]
        p_at = starts[p_bi] + p_off
        code = "<3e" if p_fmt == 0x1505 else "<3f"
        raw = np.array([struct.unpack_from(code, d, p_at + i * p_st) for i in range(count)], dtype=np.float64).reshape(-1, 3)
        world = (raw @ mat[:3, :3].T + mat[:3, 3]) * sc
        ms = meshes.get(vbi, [])
        tris_of = []
        for m in ms:
            icode, isize = bfresgrow.IDX[m["fmt"]]
            n3 = m["count"] - m["count"] % 3
            tris_of.append(np.array(struct.unpack_from("<%d%s" % (n3, icode), d, data_at + m["off"]), dtype=np.int64).reshape(-1, 3) + m["first"])
        all_tris = np.clip(np.concatenate(tris_of), 0, max(count - 1, 0)) if tris_of else np.zeros((0, 3), dtype=np.int64)
        r = cut_mesh(world, all_tris, solid_tris, boxes)
        pts = r["points"]
        inv = np.linalg.inv(mat[:3, :3])
        back = (pts / sc - mat[:3, 3]) @ inv.T
        for i in np.nonzero(r["moved"])[0]:      # (the pressed corners, written where they are)
            struct.pack_into(code, d, p_at + i * p_st, *[float(x) for x in back[i]])
            n_loc = r["normal"][i] / sc @ mat[:3, :3]
            n_loc = n_loc / max(np.linalg.norm(n_loc), 1e-9)
            for name in ("_n0", "_t0"):
                if name not in attr or attr[name][2] != 0x0E02: continue
                bi, off, _f, st = attr[name]
                at = starts[bi] + off + i * st
                old = struct.unpack_from("<I", d, at)[0]
                if name == "_n0": vec = n_loc
                else:
                    t = np.array([((old >> sh) & 0x3FF) - (1024 if (old >> sh) & 512 else 0) for sh in (0, 10, 20)], dtype=np.float64)
                    t = t - n_loc * (t @ n_loc)
                    if np.linalg.norm(t) < 1e-6: t = np.cross(n_loc, [0.0, 1.0, 0.0] if abs(n_loc[1]) < 0.9 else [1.0, 0.0, 0.0])
                    vec = t / np.linalg.norm(t)
                struct.pack_into("<I", d, at, _pack10(vec, old >> 30))
        n_moved += int(r["moved"].sum())
        # the triangles that still cross a box, clipped: new corners as weights of an old triangle's three
        new_key, new_rec = {}, []                 # (the corners' numbers and weights, sorted by number) -> new corner; [(ia, ib, ic, wa, wb, wc)]

        def corner(ids, w):
            nz = [(int(ids[k]), float(w[k])) for k in range(3) if w[k] > 1e-7]
            if len(nz) == 1: return nz[0][0]
            nz.sort()
            tot = sum(x for _i, x in nz)
            key = tuple((i, round(x / tot, 6)) for i, x in nz)
            if key not in new_key:
                new_key[key] = count + len(new_rec)
                new_rec.append(([i for i, _x in nz] + [nz[0][0]] * (3 - len(nz)), [x / tot for _i, x in nz] + [0.0] * (3 - len(nz))))
            return new_key[key]

        for m, tris in zip(ms, tris_of):
            icode, isize = bfresgrow.IDX[m["fmt"]]
            cand = np.zeros(len(tris), dtype=bool)
            safe = np.clip(tris, 0, max(count - 1, 0))
            for box in boxes:
                loc = box.local(pts[safe].reshape(-1, 3)).reshape(-1, 3, 3)
                cand |= (loc.min(1) < box.h - 1e-9).all(1) & (loc.max(1) > -box.h + 1e-9).all(1)
            out_tris, newpos = [], np.zeros(len(tris) + 1, dtype=np.int64)
            for t in range(len(tris)):
                ids = tris[t]
                if cand[t] and len({int(x) for x in ids}) == 3 and int(ids.max()) < count:
                    corners = pts[ids]
                    pieces, changed = [np.eye(3)], False
                    for box in boxes:
                        nxt = []
                        for w in pieces:
                            res = clip.clip(w @ corners, box)
                            if res is None: nxt.append(w)
                            else:
                                changed = True
                                nxt += [rw @ w for rw in res]
                        pieces = nxt
                    if changed:
                        for w in pieces:
                            tri = [corner(ids, w[k]) for k in range(3)]
                            if len(set(tri)) == 3: out_tris.append(tri)
                        newpos[t + 1] = len(out_tris)
                        if m["lod"] == 0: n_gone += 1
                        continue
                out_tris.append([int(x) for x in ids])
                newpos[t + 1] = len(out_tris)
            if len(out_tris) == len(tris) and all(tuple(a) == tuple(int(x) for x in b) for a, b in zip(out_tris, tris)): continue      # (this level untouched)
            flat = np.array(out_tris, dtype=np.int64).reshape(-1) - m["first"]
            top = {1: 255, 2: 65535, 4: 0xFFFFFFFF}[isize]
            if len(flat) and (flat.min() < 0 or flat.max() > top): raise bfresgrow.GrowError("more corners than its index format can name")
            # the sub-meshes: each keeps its own triangles, cut or not
            cum, unit = 0, None
            for hyp in (isize, 1):
                cum, ok = 0, True
                for so_, sc_ in m["subs"]:
                    if so_ != cum * hyp or sc_ % 3: ok = False; break
                    cum += sc_
                if ok and cum == len(tris) * 3: unit = hyp; break
            if unit is None: raise bfresgrow.GrowError("its sub-meshes are not one after the other")
            subs, at_tri = [], 0
            for _so, sc_ in m["subs"]:
                a0, a1 = int(newpos[at_tri]), int(newpos[at_tri + sc_ // 3])
                subs.append((a0 * 3 * unit, (a1 - a0) * 3))
                at_tri += sc_ // 3
            idx_new[(m["shape"], m["lod"])] = (struct.pack("<%d%s" % (len(flat), icode), *[int(x) for x in flat]), len(flat), subs)
            if m["lod"] == 0:
                allp = np.concatenate([pts, np.array([sum(wk * pts[ik] for ik, wk in zip(ii, ww)) for ii, ww in new_rec]).reshape(-1, 3)]) if new_rec else pts
                deep = crossing(allp, np.array(out_tris, dtype=np.int64).reshape(-1, 3), boxes)
                if len(deep): left = max(left, float(deep.max()))
        if new_rec:      # the new corners' bytes in every buffer: each attribute the same weighted sum of the triangle's three
            bufs = []
            for bi, b in enumerate(c["bufs"]):
                st = b["stride"]
                base = bytes(d[starts[bi]:starts[bi] + count * st])
                add = bytearray()
                here = [(nm, off, fmt) for nm, (abi, off, fmt, _st) in attr.items() if abi == bi]
                for ii, ww in new_rec:
                    k0 = int(np.argmax(ww))
                    rec = bytearray(base[ii[k0] * st:ii[k0] * st + st])
                    for nm, off, fmt in here:
                        old = bytes(rec[off:off + 8])
                        if nm == "_p0":      # (its three numbers; a fourth the format may keep stays the neighbour's)
                            enc = struct.pack(code, *[float(x) for x in sum(wk * back[ik] for ik, wk in zip(ii, ww))])
                        else:
                            if (fmt >> 8) != 0x0E and (fmt >> 8) not in bfres.LAYOUT: continue
                            got = [bfres._decode(base, ik * st + off, fmt, 1, st)[0] for ik in ii]
                            vals = sum(wk * np.asarray(g, dtype=np.float64) for g, wk in zip(got, ww))
                            enc = _enc(fmt, vals, old)
                        rec[off:off + len(enc)] = enc
                    add += rec
                bufs.append(base + bytes(add))
            vb_new[vbi] = (count + len(new_rec), bufs)
            n_added += len(new_rec)
    out = bfresgrow.rebuild(bytes(d), vb_new, idx_new) if (vb_new or idx_new) else bytes(d)
    return out, {"moved": n_moved, "removed": 0, "clipped": n_gone, "added": n_added, "left": round(left, 3)}


def _model_in_place(data, boxes, solid_tris, scale=(1, 1, 1)):
    """a .bfres file's bytes with the rule applied in place to every shape and every level of detail. → (bytes, {moved, removed, left})"""
    d = bytearray(data)
    if d[:4] != b"FRES": raise CutError("its model is not a BFRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    sc = np.asarray(scale, dtype=np.float64)
    data_at = q(q(0xB0) + 8)
    mdl = q(0x28)
    vbs, shps = q(mdl + 0x20), q(mdl + 0x28)
    n_vb, n_shp, _ = struct.unpack_from("<HHH", d, mdl + 0x68)
    bone_world, _m2b = bfres.skeleton(d, mdl)
    by_vb = {}                                   # vertex buffer -> (its bone matrix, [(index data address, code, size, corner numbers (n, 3), the level)])
    for s in range(n_shp):
        so = shps + s * 0x60
        if struct.unpack_from("<I", d, so + 4)[0] & 0x10: raise CutError("its model is stored packed: it can't be cut yet")
        vbi, bone, skin = struct.unpack_from("<H", d, so + 0x56)[0], struct.unpack_from("<H", d, so + 0x54)[0], d[so + 0x5A]
        if skin: raise CutError("its model bends with a skeleton: it can't be cut")
        mat = bone_world[bone] if bone < len(bone_world) else np.eye(4)
        entry = by_vb.setdefault(vbi, (mat, []))
        meshes = q(so + 0x18)
        for li in range(d[so + 0x5B]):
            mesh = meshes + li * 0x38
            ioff, prim, ifmt, icount, first = struct.unpack_from("<IIIII", d, mesh + 0x20)
            if prim != 3 or not icount: continue
            code, size = {0: ("B", 1), 1: ("H", 2), 2: ("I", 4)}[ifmt]
            idx = np.array(struct.unpack_from("<%d%s" % (icount - icount % 3, code), d, data_at + ioff), dtype=np.int64).reshape(-1, 3)
            entry[1].append((data_at + ioff, code, size, idx, first, li))
    n_moved, n_gone, left = 0, 0, 0.0
    for vbi, (mat, meshes) in by_vb.items():
        v = vbs + vbi * 0x58
        attrs_at, sizes_at, strides_at = q(v + 0x08), q(v + 0x30), q(v + 0x38)
        n_attr, n_buf, count = d[v + 0x4C], d[v + 0x4D], struct.unpack_from("<I", d, v + 0x50)[0]
        starts, at = [], data_at + struct.unpack_from("<I", d, v + 0x48)[0]
        for bi in range(n_buf):
            starts.append(at)
            size = struct.unpack_from("<I", d, sizes_at + bi * 0x10)[0]
            at += size + (-size % 8)
        attr = {}
        for a in range(n_attr):
            ao = attrs_at + a * 0x10
            fmt, off, bi = struct.unpack_from("<IHH", d, ao + 8)
            attr[bfres._str(d, q(ao))] = (starts[bi] + off, fmt, struct.unpack_from("<I", d, strides_at + bi * 0x10)[0])
        if "_p0" not in attr or attr["_p0"][1] not in (0x1505, 0x1805): raise CutError("its model keeps its corners in a form this can't write")
        p_at, p_fmt, p_st = attr["_p0"]
        code = "<3e" if p_fmt == 0x1505 else "<3f"
        raw = np.array([struct.unpack_from(code, d, p_at + i * p_st) for i in range(count)], dtype=np.float64).reshape(-1, 3)
        world = (raw @ mat[:3, :3].T + mat[:3, 3]) * sc
        tris = np.concatenate([idx + first for _a, _c, _s, idx, first, _l in meshes]) if meshes else np.zeros((0, 3), dtype=np.int64)
        tris = np.clip(tris, 0, max(count - 1, 0))
        r = cut_mesh(world, tris, solid_tris, boxes)
        inv = np.linalg.inv(mat[:3, :3])
        back = (r["points"] / sc - mat[:3, 3]) @ inv.T
        for i in np.nonzero(r["moved"])[0]:
            struct.pack_into(code, d, p_at + i * p_st, *[float(x) for x in back[i]])
            n_loc = r["normal"][i] / sc @ mat[:3, :3]      # (a normal turns with the inverse transpose)
            n_loc = n_loc / max(np.linalg.norm(n_loc), 1e-9)
            for name in ("_n0", "_t0"):
                if name not in attr or attr[name][1] != 0x0E02: continue
                a_at, _f, a_st = attr[name]
                old = struct.unpack_from("<I", d, a_at + i * a_st)[0]
                if name == "_n0": vec = n_loc
                else:      # (the tangent laid into the cut face)
                    t = np.array([((old >> sh) & 0x3FF) - (1024 if (old >> sh) & 512 else 0) for sh in (0, 10, 20)], dtype=np.float64)
                    t = t - n_loc * (t @ n_loc)
                    if np.linalg.norm(t) < 1e-6: t = np.cross(n_loc, [0.0, 1.0, 0.0] if abs(n_loc[1]) < 0.9 else [1.0, 0.0, 0.0])
                    vec = t / np.linalg.norm(t)
                struct.pack_into("<I", d, a_at + i * a_st, _pack10(vec, old >> 30))
        n_moved += int(r["moved"].sum())
        at_tri = 0
        for i_at, code_i, size, idx, first, li in meshes:
            gone = r["gone"][at_tri:at_tri + len(idx)]
            at_tri += len(idx)
            for t in np.nonzero(gone)[0]:
                struct.pack_into("<3" + code_i, d, i_at + int(t) * 3 * size, *[int(idx[t, 0])] * 3)
            if li == 0:      # (what is seen up close: the most detailed level. The coarser ones are drawn from far away)
                n_gone += int(gone.sum())
                deep = crossing(r["points"], np.clip(idx + first, 0, max(count - 1, 0)), boxes)
                kept = ~gone & ~((idx[:, 0] == idx[:, 1]) | (idx[:, 1] == idx[:, 2]) | (idx[:, 0] == idx[:, 2]))
                if kept.any(): left = max(left, float(deep[kept].max()))
    return bytes(d), {"moved": n_moved, "removed": n_gone, "left": round(left, 3)}


# ===================================================================================================== Cut Boxes in a level (the build)
# PUT AWAY (a design decision, 2026-11-17: the cut costs too much performance and is not finished, so it is shelved for now). Off: the Cut Box tile is not offered (oot/toolbox.py shelved), a Cut Box already in a level is still never placed and cuts
# nothing, and a tunnel piece cuts nothing out of its inside (oot/build.py apply). Nothing else is taken out: the code, the kit's marks and the tests
# stay, and the tests switch it on for themselves. True brings all of it back.
ON = False
MARK = "cutBox"      # (an `add` of the game's invisible box with this mark is a Cut Box: never placed, oot/build.py apply)
HINTS = "ZeldaMaker/size_hints.json"      # (in the mod's romfs: {new file's table key: the game file it is a same-size copy of}; mods/zz_SizeTable reads it)


def rot(r):
    """the matrix of a placement's Rotate (radians; X first, then Y, then Z, as the game and the editor turn a piece)"""
    cx, cy, cz, sx, sy, sz = *np.cos(np.asarray(r, dtype=np.float64)), *np.sin(np.asarray(r, dtype=np.float64))
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def _vec(v, default):
    if v is None: return np.array(default, dtype=np.float64)
    if isinstance(v, (int, float)): return np.array([v, v, v], dtype=np.float64)
    return np.array([float(x) for x in v], dtype=np.float64)


def world_box(change):
    """a Cut Box change as (centre, half sizes, axes) in the area: the game's box is 2 m a side at size 1"""
    return _vec(change.get("translate"), [0, 0, 0]), np.abs(_vec(change.get("scale"), [1, 1, 1])), rot(_vec(change.get("rotate"), [0, 0, 0]))


def local_boxes(world, translate, rotate, scale):
    """the area's Cut Boxes in a placed piece's frame (its turn and place taken off, its size kept): [Box]"""
    r = rot(_vec(rotate, [0, 0, 0]))
    t = _vec(translate, [0, 0, 0])
    return [Box((c - t) @ r, h, r.T @ a) for c, h, a in world]


_solid = {}


def solid_of(game, base):
    """(the type's Physical collision triangles in its own frame, or None when it can't be cut; why)"""
    if base not in _solid:
        try: why, tris = problem(game, base), None
        except Exception as e: why, tris = f"its files can't be read ({type(e).__name__})", None      # (a pack this reader does not know: never a failed build)
        if why is None:
            try:
                files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % base)[0]))
                tris = phsh.read(game.read(f"Phive/Shape/Dcc/{_shape(files, base)[1]}.Nin_Ounce_NVN2.bphsh.zs")[0]).triangles()[0]
                if not len(tris) or np.abs(tris).max() > 1e5: why, tris = "its collision is stored another way", None
            except (OSError, phsh.PhshError, struct.error, TypeError) as e: why, tris = f"its collision can't be read ({e})", None
        _solid[base] = (tris, why)
    return _solid[base]


def touching(game, base, boxes, scale):
    """the boxes that reach into the piece's solid (a corner inside, or a triangle crossing): the ones that cut it"""
    tris, _why = solid_of(game, base)
    if tris is None: return boxes      # (it can't be cut: the caller says why, for any box near it)
    sc = np.asarray(scale, dtype=np.float64)
    pts = (tris * sc).reshape(-1, 3)
    idx = np.arange(len(pts)).reshape(-1, 3)
    lo, hi = pts.min(0), pts.max(0)
    boxes = [b for b in boxes if near(b, lo, hi)]      # (a tunnel's inside is many boxes: most are nowhere near this piece)
    return [b for b in boxes if (b.depth(pts) > EPS).any() or (crossing(pts, idx, [b]) > EPS).any()]


def near(box, lo, hi):
    """may the box reach into the space lo..hi at all (its own box along the axes against it)?"""
    e = np.abs(box.r) @ box.h
    return bool(np.all(box.c - e <= hi) and np.all(box.c + e >= lo))


def boxes_of(b, sid, added=False):
    """the boxes that cut in a set: the Cut Boxes, and for the game's own pieces (not `added`) the space inside the level's tunnel pieces too
    (oot/hollow.py: a tunnel never cuts what the level placed)"""
    out = list(getattr(b, "cut_boxes", {}).get(sid) or [])
    if not added: out += list(getattr(b, "cut_auto", {}).get(sid) or [])
    return out


def changed(report):
    """did the cut move, clip or take away anything (a box that only grazes a piece changes nothing: no copy is needed)"""
    return any(report[k].get(w) for k in ("model", "collision") for w in ("moved", "removed", "clipped", "added"))


def _ground_frame(game, setname):
    from . import ground, terrain
    scene = terrain._scene_name(game, setname)
    if not scene: return None, None
    return scene, next((p for s, _a, p in ground.scene_sets(game, scene) if s == setname), None)


def _outline(game, scene, pos, box):
    """a box seen from above: (yaw, half x, half z, bottom, top, the ground's own height at 9 x 25 points of its outline (nan: none))"""
    from . import ground
    c, h, r = box
    yaw = float(np.arctan2(r[2, 0], r[0, 0]))                                      # (the box's own x axis seen from above)
    hx, hz = float(h[0]), float(h[2])
    up = float(sum(abs(r[1, k]) * h[k] for k in range(3)))
    u, v = np.meshgrid(np.linspace(-hx, hx, 9), np.linspace(-hz, hz, 25))
    cs, sn = np.cos(yaw), np.sin(yaw)
    X = (c[0] - pos[0]) + u.ravel() * cs + v.ravel() * sn
    Z = (c[2] - pos[2]) - u.ravel() * sn + v.ravel() * cs
    return yaw, hx, hz, float(c[1] - up) - pos[1], float(c[1] + up) - pos[1], ground.old_ground(game, scene, X, Z)


def ground_levels(game, world_boxes, setname):
    """THE GROUND IN A CUT BOX (seen in the game 2026-11-16: two boxes run into a hill, the ground 5 to 9 m over the box's floor
    inside them, and Link could not walk through): the terrain is one height a spot, so it has no tunnels; inside a box's outline it is brought
    down to the box's floor. Never lower than the lowest ground already in the box (a box that dips under a flat floor digs no pit).
    → (the set's terrain scene, [ground.level stamps in the scene's metres], [how far down each brings the ground at most (m)]), or (None, [], [])"""
    from . import ground
    scene, pos = _ground_frame(game, setname)
    if pos is None: return None, [], []
    stamps, drops = [], []
    for c, h, r in world_boxes:
        yaw, hx, hz, bottom, _top, old = _outline(game, scene, pos, (c, h, r))
        if not np.isfinite(old).any(): continue
        to = max(bottom, float(np.nanmin(old)))
        drop = float(np.nanmax(old) - to)
        if drop < 0.05: continue                                                   # (the ground is at or under the box's floor already)
        stamps.append(ground.level(c[0] - pos[0], c[2] - pos[2], hx, hz, -yaw, to))
        drops.append(drop)
    return scene, stamps, drops


JOIN = 0.3      # (m: two tunnel pieces whose insides come this near each other are one tunnel)


def tunnel_ground(game, pieces, setname):
    """THE GROUND UNDER A TUNNEL (oot/hollow.py; pieces: [[(centre, half sizes, axes)] the boxes of one added piece's inside]).
    The terrain is one sheet, one height a spot. Where that sheet runs THROUGH a tunnel's inside (a hillside the tunnel goes into), it has to
    come down under the tunnel's floor, and then along the whole tunnel: left high further in, it would stand across the inside as a wall where
    the two heights meet. A tunnel whose inside the sheet never enters (wholly under a hill, or wholly over the ground) leaves the ground as it is.
    So: pieces whose insides touch are one tunnel (JOIN); a tunnel is dug when the ground somewhere in its outline stands between a box's floor
    and its piece's top; in a dug tunnel the ground in every box's outline comes down to that box's floor (a box inside the outline of a lower
    one of the same tunnel adds nothing). No lowest-ground rule as for a Cut Box: the piece has its own floor, so no pit shows.
    → (scene, [ground.level stamps], [drops (m)], [the boxes of the dug tunnels: their grass goes too, oot/foliage.py]), or (None, [], [], [])"""
    from . import ground
    scene, pos = _ground_frame(game, setname)
    if pos is None or not pieces: return None, [], [], []
    seen = [[_outline(game, scene, pos, bx) for bx in boxes] for boxes in pieces]
    span = [[(np.asarray(c) - np.abs(r) @ h - JOIN / 2, np.asarray(c) + np.abs(r) @ h + JOIN / 2) for c, h, r in boxes] for boxes in pieces]
    group = list(range(len(pieces)))

    def top(i):
        while group[i] != i: i = group[i]
        return i
    for i in range(len(pieces)):
        for j in range(i):
            if top(i) != top(j) and any(np.all(a0 <= b1) and np.all(b0 <= a1) for a0, a1 in span[i] for b0, b1 in span[j]): group[top(i)] = top(j)
    dug = set()
    for i, outs in enumerate(seen):
        if not outs: continue
        roof = max(o[4] for o in outs)
        if any(np.any((o[5] > o[3] + 0.05) & (o[5] < roof)) for o in outs): dug.add(top(i))      # (nan compares false: no ground there)
    stamps, drops, boxes_out = [], [], []
    for g in sorted(dug):
        mine = sorted(((o, bx) for i in range(len(pieces)) if top(i) == g for o, bx in zip(seen[i], pieces[i])), key=lambda ob: ob[0][3])      # (the lowest floor first)
        kept = []
        for (yaw, hx, hz, bottom, _top, old), (c, h, r) in mine:
            boxes_out.append((c, h, r))
            q = [(np.asarray(c) - kc) @ kr for kc, _kh, kr, _ky in kept]
            if any(abs(ky - yaw) < 1e-6 and abs(d[0]) + hx <= kh[0] + 1e-6 and abs(d[2]) + hz <= kh[2] + 1e-6 for d, (_kc, kh, _kr, ky) in zip(q, kept)): continue
            kept.append((np.asarray(c), h, r, yaw))
            if not np.isfinite(old).any(): continue
            drop = float(np.nanmax(old) - bottom)
            if drop < 0.05: continue
            stamps.append(ground.level(c[0] - pos[0], c[2] - pos[2], hx, hz, -yaw, bottom))
            drops.append(drop)
    return scene, stamps, drops, boxes_out


def wall_meshes(game, t):
    """the collision meshes a type has that are not its Physical one: [(shape name, the .bphsh's romfs path)]: the game's walls nobody sees
    (Land_Kokiri_Airwall_Outer_Boundary: one mesh round the whole forest, its shape "Airwall")"""
    try: files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % t)[0]))
    except (OSError, KeyError, ValueError): return []
    out = []
    for n, d in files.items():
        if not n.startswith("Phive/ShapeParam/") or "__Physical" in n: continue
        try: meshes = byml.read(d)[1].get("PhshMesh") or []
        except Exception: continue
        for m in meshes:
            p = str(m.get("PhshMeshPath", ""))
            if p.endswith(".phsh"): out.append((n.rsplit("__", 1)[-1].split(".")[0], "Phive/Shape/Dcc/%s.Nin_Ounce_NVN2.bphsh.zs" % p.rsplit("/", 1)[-1][:-len(".phsh")]))
    return out


def open_walls(b, lay, have=None):
    """THE WALLS NOBODY SEES IN A CUT BOX (seen in the game 2026-11-16: Link still could not walk through; read from the files: the forest's
    outer boundary wall and its inner wall each put a face right across two of the three boxes tried). Such a wall is one mesh for the whole map,
    with a baked body and no picture; it can't be a cut copy (the solid recipe has no body for it). Its mesh lies in the area's baked collision
    cell as the very bytes of its .bphsh, so the faces that reach into a box are taken away THERE, in place (a triangle of no size), for a wall
    placed once in the map (a mesh the cell keeps once for many pieces is left alone).
    → ({cell path: (data, dict id, original size)}, [(type, faces taken away)])"""
    from . import baked, clip
    world = boxes_of(b, lay.id)
    have = have or {}
    out, did_what = {}, []
    if not world: return out, did_what
    count = {}
    for _w, a in lay.actors(): count[str(a["Gyaml"])] = count.get(str(a["Gyaml"]), 0) + 1
    base = f"Phive/StaticCompoundBody/{lay.area}/"
    folder = b.game.path(base)
    if not os.path.isdir(folder): return out, did_what
    cells = [base + fn for fn in sorted(os.listdir(folder)) if fn.startswith(lay.name + "_X") or fn.startswith(lay.name + ".")]
    for _w, a in list(lay.actors()):
        t, h = str(a["Gyaml"]), int(a["Hash"])
        if count.get(t) != 1 or not baked.has_body(b.game, lay.area, lay.name, h): continue
        meshes = wall_meshes(b.game, t)
        if not meshes: continue
        size = _vec(a.get("Scale"), [1, 1, 1])
        boxes = local_boxes(world, a.get("Translate"), a.get("Rotate"), size)
        gone_n = 0
        for _shape, rel in meshes:
            try: m = phsh.read(b.game.read(rel)[0])
            except (OSError, phsh.PhshError, struct.error): continue
            for k in range(len(m.sections)):
                s_ = m.sections[k]
                v, pr = m.vertices(k) * size, m.prims(k)
                if not len(v) or np.abs(v).max() > 1e5: continue      # (the odd first section of these meshes: not geometry)
                close = [bx for bx in boxes if near(bx, v.min(0), v.max(0))]
                if not close: continue
                kill = []
                for i, (pa, pb, pc, pd) in enumerate(pr):
                    if pa == pb or pb == pc or pa == pc: continue
                    tris = [v[[pa, pb, pc]]] + ([v[[pa, pc, pd]]] if pc != pd and pa != pd else [])
                    q = v[[pa, pb, pc, pd]]
                    mine = [bx for bx in close if near(bx, q.min(0), q.max(0))]
                    if any(clip.reach(tr, bx) > REACH for tr in tris for bx in mine): kill.append(i)
                if not kill: continue
                vb = bytes(m.b[s_["verts"]:s_["verts"] + s_["nverts"] * 6])
                pbytes = bytes(m.b[s_["prims"]:s_["prims"] + s_["count"] * 4])
                for cell in cells:
                    if cell in out: d, did, orig = out[cell]
                    elif cell in have: d, did, orig = have[cell]
                    else:
                        d, did = b.game.read(cell)
                        orig = len(d)
                    if d.count(vb) != 1 or d.count(pbytes) != 1: continue      # (this section's own bytes, once: its copy in this cell)
                    at = d.find(pbytes)
                    buf = bytearray(d)
                    for i in kill:
                        buf[at + i * 4:at + i * 4 + 4] = bytes([pbytes[i * 4]]) * 4
                    out[cell] = (bytes(buf), did, orig)
                    gone_n += len(kill)
        if gone_n: did_what.append((t, gone_n))
    return out, did_what


def scenery(b, lay, touched, made, warn):
    """THE GAME'S OWN SCENERY in a Cut Box (a design decision, 2026-11-16): each piece of the area a box reaches into is rebuilt as a
    cut copy where it stands, the way a moved piece is rebuilt as a solid copy (oot/build.py `move`): a piece with a baked body stays, shrunk out of
    sight inside its copy, so the game switches its baked collision off; one without becomes the copy itself. A piece already moved has its solid copy
    cut. → log lines"""
    import copy
    import hashlib
    from . import baked
    from .build import W, hexh
    manual, world = boxes_of(b, lay.id, added=True), boxes_of(b, lay.id)
    if not world: return []
    out = []
    reach = [(c, float(np.linalg.norm(h))) for c, h, _a in world]
    by_whom = "a Cut Box" if manual else "a tunnel object's inside"
    for w, a in list(lay.actors()):
        h, t0 = int(a["Hash"]), str(a["Gyaml"])
        if (lay.id, h) in b.cuts or base_of(t0) is not None: continue
        base = b.clones.get((lay.id, h))                 # (a solid copy the build already made here: a moved game piece's, cut in its new place)
        if base is None:
            if touched.get(h) in ("add", "delete") or (lay.id, h) in b.twins or (lay.id, h) in b.kept or solid.base_of(t0) is not None: continue
            if not (t0.startswith(("Land_", "Tree_")) or a.get("Bakeable") is True): continue
        if "Translate" not in a: continue
        at = _vec(a.get("Translate"), [0, 0, 0])
        if not any(np.linalg.norm(at - c) < r + 150.0 for c, r in reach): continue      # (far from every box: not looked at)
        t = base or t0
        size = _vec(a.get("Scale"), [1, 1, 1])
        mine = manual if touched.get(h) == "add" else world      # (a piece the level placed is cut by Cut Boxes only: a tunnel's inside leaves it, and the tunnel, whole)
        if not mine: continue
        tris, why = solid_of(b.game, t)
        boxes = local_boxes(mine, a.get("Translate"), a.get("Rotate"), size)
        if tris is None:      # (no mesh to tell by: only said when the box's centre is inside the piece's own box... not known: skipped quietly)
            continue
        boxes = touching(b.game, t, boxes, size)
        if not boxes: continue
        try:
            if not changed(build(b.game, t, boxes, tuple(float(x) for x in size))["report"]): continue      # (the box only grazes it: left as it is)
        except CutError as e:
            warn.append(W("warning", "cut-not-possible", f"{t} is crossed by {by_whom} but can't be cut: {e}. It is left whole.", set=lay.id, hash=h))
            continue
        name = clone_name(t, key(t, boxes, size))
        cut_of = (t, boxes, tuple(float(x) for x in size))
        if base is not None:      # (the build's own solid copy)
            a["Gyaml"] = name
            del b.clones[(lay.id, h)]
            b.cuts[(lay.id, h)] = cut_of
        elif baked.keeps_bake(b.game, lay, a):
            twin = copy.deepcopy(a)
            h2 = b.fresh_hash(lay, f"cut/{hexh(h)}/solid", made)
            for k in ("Name", "Links", "Presence"): twin.pop(k, None)
            twin["Hash"] = byml.U64(h2)
            twin["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(h2.to_bytes(8, "little"), digest_size=4).digest(), "little"))
            twin["Phive"] = {"Placement": {"ID": byml.U64(h2)}}
            twin["Gyaml"] = name
            twin["Bakeable"] = False
            lay.root["Dynamic" if "Dynamic" in lay.root else w].setdefault("Actors", []).append(twin)
            b.cuts[(lay.id, h2)] = cut_of
            b.twins[(lay.id, h)] = h2
            touched[h2] = "add"
            touched.setdefault(h, "move")
            # (DROP lower: SEEN IN THE GAME 2026-11-16, Kokiri Forest: shrunk where it stood, the cliff's baked collision stayed ("the cliffs still had the
            # ... colision"). The game switches a baked body off when the piece is somewhere else than its bake: a moved piece's twin is, a removed piece
            # is dropped DROP (oot/baked.py), and so is this one)
            baked.shrink(a, like=twin, drop=baked.DROP)
        else:
            a["Gyaml"] = name
            a["Bakeable"] = False
            b.cuts[(lay.id, h)] = cut_of
            touched.setdefault(h, "move")
        out.append(f"{t} {hexh(h)}: the game's own object, cut by {by_whom}: placed as {name}")
    return out


# ============================================================================================================ names, packs, rows, files
def key(base, boxes, scale):
    """a short name for this cut of this type: the same boxes on the same type at the same size are one copy"""
    h = hashlib.sha1(base.encode())
    for v in (*scale, *(x for b in boxes for x in (*b.c, *b.h, *b.r.ravel()))): h.update(struct.pack("<i", int(round(float(v) * 1000))))
    return h.hexdigest()[:8]


def clone_name(base, k): return f"{base}{SUFFIX}{k}"


def base_of(t):
    i = t.rfind(SUFFIX)
    return t[:i] if i > 0 and len(t) - i - len(SUFFIX) == 8 else None


def problem(game, base):
    """why this type can't be cut, or None (its solid copy can be made, and it has a Physical mesh and a plain model)"""
    why = solid.problem(game, base)
    if why: return why
    files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % base)[0]))
    if _shape(files, base) is None: return "it has no collision mesh of its own"
    return None


def _shape(files, base):
    """(the ShapeParam file's name in the pack, the mesh's name) of the piece's Physical shape, or None"""
    for n, d in files.items():
        if not n.startswith("Phive/ShapeParam/") or "__Physical" not in n: continue
        for m in byml.read(d)[1].get("PhshMesh") or []:
            p = str(m.get("PhshMeshPath", ""))
            if p.endswith(".phsh"): return n, p.rsplit("/", 1)[-1][:-len(".phsh")]
    return None


def _rename(v, old, new):
    if isinstance(v, dict): return {k: _rename(x, old, new) for k, x in v.items()}
    if isinstance(v, list): return [_rename(x, old, new) for x in v]
    if isinstance(v, str) and type(v) is str: return v.replace(old, new)
    return v


_built = {}      # (name -> the copy: the editor's check and the build ask for the same cut)


def build(game, base, boxes, scale=(1, 1, 1)):
    """everything one cut copy needs. → {name, base, files: [{path, data, dict_id, original_size, like}], report}"""
    why = problem(game, base)
    if why: raise CutError(why)
    k = key(base, boxes, scale)
    if clone_name(base, k) in _built: return _built[clone_name(base, k)]
    if len(_built) > 48: _built.clear()
    _built[clone_name(base, k)] = out = _build(game, base, boxes, scale, k)
    return out


def _build(game, base, boxes, scale, k):
    new, plain = clone_name(base, k), solid.clone_name(base)
    p = solid.clone_pack(game, base)
    files = {}
    for n, d in sarc_read(p["data"]).items():      # (the solid copy's pack under this copy's name)
        if n.endswith(".bgyml"):
            try:
                v, root, be = byml.read(d)
                d = byml.write(_rename(root, plain, new), v, be)
            except (ValueError, struct.error, KeyError): pass
        files[n.replace(plain, new)] = d
    sp_name, mesh = _shape(files, base)
    shape_rel = f"Phive/Shape/Dcc/{mesh}.Nin_Ounce_NVN2.bphsh.zs"
    raw_shape, shape_dict = game.read(shape_rel)
    cut_shape, rep_c = collision(raw_shape, boxes, scale)
    new_mesh = f"{new}__Physical"
    v, sp, be = byml.read(files.pop(sp_name))
    for m in sp.get("PhshMesh") or []:
        if str(m.get("PhshMeshPath", "")).endswith(f"/{mesh}.phsh"): m["PhshMeshPath"] = f"Work/Phive/Shape/Dcc/{new_mesh}.phsh"
    sp_new = f"Phive/ShapeParam/{new_mesh}.phive__ShapeParam.bgyml"
    files[sp_new] = byml.write(sp, v, be)
    old_ref, new_ref = "Work/" + sp_name[:-len(".bgyml")] + ".gyml", "Work/" + sp_new[:-len(".bgyml")] + ".gyml"
    for n in list(files):      # (who named the old ShapeParam names the new one)
        if not n.endswith(".bgyml") or n == sp_new: continue
        try: v2, root, be2 = byml.read(files[n])
        except (ValueError, struct.error, KeyError): continue
        new_root = _rename(root, old_ref, new_ref)
        if new_root != root: files[n] = byml.write(new_root, v2, be2)
    # the model: a copy under this copy's name, its ModelInfo in the pack naming it
    ap = byml.read(files[f"Actor/{new}.engine__actor__ActorParam.bgyml"])
    mi_ref = str((ap[1].get("Components") or {}).get("ModelInfoRef") or "").lstrip("?")
    if mi_ref not in files: raise CutError("its pack has no ModelInfo of its own")
    v3, mi, be3 = byml.read(files.pop(mi_ref))
    project, fmdb = str(mi.get("ModelProjectName") or ""), str(mi.get("FmdbName") or "")
    model_rel = f"Model/{project}.{fmdb}.bfres.zs"
    raw_model, model_dict = game.read(model_rel)
    solid_tris = phsh.read(raw_shape).triangles()[0] * np.asarray(scale, dtype=np.float64)
    cut_model, rep_m = model(raw_model, boxes, solid_tris, scale)
    from . import probelit      # (the copy has a model file of its own: lit from the light probes where its materials can be, as the build does for the
    if probelit.enabled():      # models of the pieces a level adds. Seen in the game 2026-11-16: the cut rock stood dark)
        try: cut_model = probelit.flip(game, cut_model)[0]
        except (ValueError, KeyError, struct.error): pass
    mi["ModelProjectName"] = new
    mi_new = f"Component/ModelInfo/{new}.engine__component__ModelInfo.bgyml"
    files[mi_new] = byml.write(mi, v3, be3)
    root = ap[1]
    root["Components"]["ModelInfoRef"] = "?" + mi_new
    files[f"Actor/{new}.engine__actor__ActorParam.bgyml"] = byml.write(root, ap[0], ap[2])
    out = [{"path": f"Pack/Actor/{new}.pack.zs", "data": sarc_write(files), "dict_id": p["dict_id"], "original_size": None,
            "like": f"Pack/Actor/{base}.pack"},
           {"path": f"Phive/Shape/Dcc/{new_mesh}.Nin_Ounce_NVN2.bphsh.zs", "data": cut_shape, "dict_id": shape_dict, "original_size": None,
            "like": shape_rel[:-3]},
           # (the game's own rule, true for all 7,227 actors with a model: Model/<ModelProjectName>.<FmdbName>.bfres. Seen in the game 2026-11-16 (Kokiri
           # Forest): a copy named <new>.<new> is never asked for, and the piece has no picture: the tall jump rock vanished)
           {"path": f"Model/{new}.{fmdb}.bfres.zs", "data": cut_model, "dict_id": model_dict, "original_size": None, "like": model_rel[:-3]}]
    return {"name": new, "base": base, "files": out, "report": {"collision": rep_c, "model": rep_m}}


def rows(game, base, new, ai_rows=None, gai_rows=None):
    """(ActorInfo row, GameActorInfo row) of a cut copy: the solid copy's, under its name, drawing its own model file"""
    ai, gai = solid.rows(game, base, ai_rows, gai_rows)
    plain = solid.clone_name(base)
    ai, gai = _rename(ai, plain, new), _rename(gai, plain, new)
    if "ModelProjectName" in ai: ai["ModelProjectName"] = new
    return ai, gai


def files(game, cuts, wanted=None):
    """every file the cut copies need. `cuts`: [(base, boxes, scale)]. The tables are merged into `wanted`'s copies when the build already wrote
    them (the solid copies', the water's). → ([{path, data, dict_id, original_size, like?, rows?}], {name: report})"""
    from . import tags
    out, ai_new, gai_new, reports, pairs = [], [], [], {}, []
    ai_rows, ai_info = npc_pack.read_table(game, "ActorInfo")
    gai_rows, gai_info = npc_pack.read_table(game, "GameActorInfo")
    seen = set()
    for base, boxes, scale in cuts:
        c = build(game, base, boxes, scale)
        if c["name"] in seen: continue
        seen.add(c["name"])
        out += c["files"]
        reports[c["name"]] = dict(c["report"], base=base)
        ai, gai = rows(game, base, c["name"], ai_rows, gai_rows)
        ai_new.append(ai); gai_new.append(gai); pairs.append((c["name"], base))
    for rows_, info, new in ((ai_rows, ai_info, ai_new), (gai_rows, gai_info, gai_new)):
        have = (wanted or {}).get(info["path"])
        if have is not None:
            ver, cur, be = byml.read(have[0])
            out.append({"path": info["path"], "data": byml.write(npc_pack.insert_rows(cur, new), ver, be), "dict_id": have[1], "original_size": have[2],
                        "rows": [r["__RowId"] for r in new]})
        else:
            out.append({"path": info["path"], "data": byml.write(npc_pack.insert_rows(rows_, new), info["version"], info["bigEndian"]),
                        "dict_id": info["dictId"], "original_size": info["size"], "rows": [r["__RowId"] for r in new]})
    tag_wanted = dict(wanted or {})
    for f in out:
        if f["path"] in tag_wanted or "rows" in f: tag_wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
    return out + tags.files(game, pairs, tag_wanted), reports

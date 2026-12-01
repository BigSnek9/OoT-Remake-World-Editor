r"""THE HOLLOW INSIDE A PIECE, as boxes (a design decision, 2026-11-16: boxes fitted automatically inside tunnels such as the Great
Fairy's tunnel, or other structures, cut out the geometry and cliffs in the way but leave the tunnel itself intact).

A tunnel, a hall or a doorway is a shell round a space. That space is found from the piece's own model, with nothing drawn by hand:
  1. The model's box is filled with small cells (STEP m; a big piece gets bigger cells, CELLS along its longest side).
  2. A cell is IN THE SPACE when the piece's faces look at it from above and from both sides: going straight up from the cell's middle, the first
     face met is seen from its front (a ceiling), and so are the first faces met going left and right, or forward and back. (A corridor is
     closed above and on two sides and open at its ends; a doorway's frame the same over its own depth; a hall all round. No floor is asked
     for: a frame has none.) A cell inside a wall's or a floor's own thickness meets a face from behind first, and is not in the space; so the
     boxes follow the inner faces and stop there.
     A face's front is the side its corners run anticlockwise on, as the game draws them (checked on the game's rocks: tests/test_hollow.py).
  3. The cells in the space are gathered into boxes: each layer of cells is cut into rectangles (the roomiest first: `_rectangles`), and a
     rectangle that stays the same, to within NEAR cells an edge, through the next layers is one box as wide as its widest layer. A corridor's straight walls give one tall box; its
     arched top a few flat ones.
  4. Each box is grown by PAD of a cell: a face lies up to half a cell from the cell middles that told it, so the grown box reaches the face for
     sure and goes past it by a cell at most: into the wall's thickness, where what it cuts away of the cliffs and ground is hidden.
The boxes are in the piece's own frame. `boxes(game, cat, type)` -> [(centre, half sizes)] (kept per model in cache/hollow.json);
`interior(tris)` is the rule on any triangles.

WHICH PIECES: the kit marks a tunnel, a hall or a doorway `"cutsInside": true` (kit/kit.json); an `add` may say "cutInside": true or false itself.
The build (oot/build.py apply) keeps such a piece's boxes apart from the Cut Boxes (`cut_auto`): they cut the GAME'S OWN scenery, ground, plants
and unseen walls, and never a piece the level placed (a tunnel set down by the user stays intact), nor whatever is put inside it."""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(HERE, "cache", "hollow.json")
VERSION = 2
STEP = 0.15          # (m: a cell, for a piece up to CELLS cells a side; bigger pieces get bigger cells)
CELLS = 120
MAX_BOXES = 24       # (the biggest; a piece's cut costs by the box)
MIN_CELLS = 3        # (a rectangle narrower than this many cells is left out: a crack between two stones, not a room)
NEAR = 1             # (cells: how far a layer's rectangle may differ from its box's first layer, an edge, and still be the same box)
PAD = 0.5            # (of a cell, added all round)
GAP = 2              # (cells: a hole this narrow in a layer is filled)
RECTS = 8            # (rectangles a layer)


def _crossings(tris, axis, lo, step, shape):
    """where rays along `axis` through the middles of the cells of the other two axes meet the triangles: (ray number (u * n_v + v), the place
    along the axis, +1 when the face's front looks along +axis else -1), each (n). u and v are the other two axes in order."""
    u, v = [k for k in range(3) if k != axis]
    nu, nv = shape[u], shape[v]
    cu, cv = lo[u] + (np.arange(nu) + 0.5) * step, lo[v] + (np.arange(nv) + 0.5) * step
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])[:, axis]
    rays, places, fronts = [], [], []
    for t, n in zip(tris, nrm):
        if n == 0: continue      # (edge on to the rays)
        pu, pv, pa = t[:, u], t[:, v], t[:, axis]
        i0, i1 = int(np.floor((pu.min() - lo[u]) / step - 0.5)), int(np.ceil((pu.max() - lo[u]) / step - 0.5))
        j0, j1 = int(np.floor((pv.min() - lo[v]) / step - 0.5)), int(np.ceil((pv.max() - lo[v]) / step - 0.5))
        i0, i1, j0, j1 = max(i0, 0), min(i1, nu - 1), max(j0, 0), min(j1, nv - 1)
        if i0 > i1 or j0 > j1: continue
        den = (pv[1] - pv[2]) * (pu[0] - pu[2]) + (pu[2] - pu[1]) * (pv[0] - pv[2])
        if abs(den) < 1e-12: continue
        U, V = np.meshgrid(cu[i0:i1 + 1], cv[j0:j1 + 1], indexing="ij")
        w0 = ((pv[1] - pv[2]) * (U - pu[2]) + (pu[2] - pu[1]) * (V - pv[2])) / den
        w1 = ((pv[2] - pv[0]) * (U - pu[2]) + (pu[0] - pu[2]) * (V - pv[2])) / den
        w2 = 1 - w0 - w1
        hit = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
        if not hit.any(): continue
        I, J = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1), indexing="ij")
        rays.append((I[hit] * nv + J[hit]).astype(np.int64))
        places.append((w0 * pa[0] + w1 * pa[1] + w2 * pa[2])[hit])
        fronts.append(np.full(int(hit.sum()), 1 if n > 0 else -1, dtype=np.int8))
    if not rays: return np.zeros(0, np.int64), np.zeros(0), np.zeros(0, np.int8)
    return np.concatenate(rays), np.concatenate(places), np.concatenate(fronts)


def _seen(tris, axis, lo, step, shape):
    """for every cell: does the first face met going along +axis from its middle look at it, and the first going along -axis? → two bool arrays
    (n_u, n_v, n_axis)"""
    u, v = [k for k in range(3) if k != axis]
    nr, n = shape[u] * shape[v], shape[axis]
    ray, place, front = _crossings(tris, axis, lo, step, shape)
    above = np.ceil((place - lo[axis]) / step - 0.5).astype(np.int64)      # (the cells 0 .. above-1 have their middles under the face)
    out = []
    for plus in (True, False):
        code = np.zeros((nr, n), dtype=np.int8)                            # (0 nothing told yet, 1 a face that looks at the cell, 2 one seen from behind)
        if plus:      # (the cell just under each face; of several over one cell the lowest is the first met: written last)
            order = np.argsort(-place, kind="stable")
            k = above[order] - 1
            ok = (k >= 0) & (k < n)
            code[ray[order][ok], k[ok]] = np.where(front[order][ok] < 0, 1, 2)
            code = code[:, ::-1]
        else:         # (the cell just over each face; the highest is the first met going down)
            order = np.argsort(place, kind="stable")
            k = above[order]
            ok = (k >= 0) & (k < n)
            code[ray[order][ok], k[ok]] = np.where(front[order][ok] > 0, 1, 2)
        # (each cell takes what the nearest told cell before it says)
        idx = np.where(code != 0, np.arange(n)[None, :], -1)
        idx = np.maximum.accumulate(idx, axis=1)
        got = np.where(idx >= 0, np.take_along_axis(code, np.maximum(idx, 0), axis=1), 0) == 1
        if plus: got = got[:, ::-1]
        out.append(got.reshape(shape[u], shape[v], n))
    return out


def _run(mask, axis, back):
    """how many cells in a row are true up to and with each cell, counted along `axis` (from the far end when `back`)"""
    m = np.flip(mask, axis) if back else mask
    c = np.cumsum(m, axis=axis)
    r = c - np.maximum.accumulate(np.where(m, 0, c), axis=axis)
    return np.flip(r, axis) if back else r


def _close(mask):
    """a layer with its pin holes filled: a cell between two cells of the space, GAP cells apart at most, along either axis (a ray that runs
    exactly along the seam of two faces tells nothing for its cells)"""
    out = mask.copy()
    for axis in (0, 1):
        n = mask.shape[axis]
        idx = np.arange(n).reshape((-1, 1) if axis == 0 else (1, -1))
        before = np.maximum.accumulate(np.where(mask, idx, -10 ** 6), axis=axis)
        after = np.flip(np.minimum.accumulate(np.flip(np.where(mask, idx, 10 ** 6), axis), axis=axis), axis)
        out |= (after - before - 1 <= GAP) & (before >= 0) & (after < n)
    return out


def _rectangles(mask):
    """a layer's cells (2-d, true = in the space) as rectangles [(i0, i1, j0, j1)] (ends not included), the roomiest first: each starts at the
    free cell farthest from every edge of the free cells and grows a row or a column at a time, each way in turn, while all of the new strip is
    free. A round room gives its middle square, then the four strips round it. At most RECTS a layer, none thinner than MIN_CELLS."""
    free, out = mask.copy(), []
    ni, nj = mask.shape
    for _ in range(RECTS):
        if not free.any(): break
        room = np.minimum(np.minimum(_run(free, 0, False), _run(free, 0, True)), np.minimum(_run(free, 1, False), _run(free, 1, True)))
        i, j = np.unravel_index(int(room.argmax()), room.shape)
        if room[i, j] * 2 - 1 < MIN_CELLS: break      # (nowhere MIN_CELLS wide both ways any more)
        i0, i1, j0, j1 = int(i), int(i) + 1, int(j), int(j) + 1
        grew = True
        while grew:
            grew = False
            if i0 > 0 and free[i0 - 1, j0:j1].all(): i0 -= 1; grew = True
            if i1 < ni and free[i1, j0:j1].all(): i1 += 1; grew = True
            if j0 > 0 and free[i0:i1, j0 - 1].all(): j0 -= 1; grew = True
            if j1 < nj and free[i0:i1, j1].all(): j1 += 1; grew = True
        free[i0:i1, j0:j1] = False
        if min(i1 - i0, j1 - j0) >= MIN_CELLS: out.append((i0, i1, j0, j1))
    return out


def _same(r, first):
    return all(abs(a - b) <= NEAR for a, b in zip(r, first))


def interior(tris, step=None):
    """[(centre (3), half sizes (3))] of the space inside the shell `tris` (n, 3, 3), in the triangles' own frame (the module's text)"""
    tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
    if not len(tris): return []
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    ext = hi - lo
    step = float(step or max(STEP, ext.max() / CELLS))
    shape = tuple(int(max(1, np.ceil(e / step))) for e in ext)
    xp, xm = _seen(tris, 0, lo, step, shape)                 # (y, z, x)
    yp, _ym = _seen(tris, 1, lo, step, shape)                # (x, z, y)
    zp, zm = _seen(tris, 2, lo, step, shape)                 # (x, y, z)
    sides = (xp & xm).transpose(2, 0, 1)
    over = yp.transpose(0, 2, 1)
    ends = zp & zm
    inside = over & (sides | ends)
    # layers along y: a layer's rectangles, each joined to the open box it is the same as (to within NEAR cells an edge of that box's first layer)
    open_, boxes = [], []      # open_: [first rectangle, widest so far [i0, i1, k0, k1], first layer]
    for j in range(shape[1] + 1):
        rects = _rectangles(_close(inside[:, j, :])) if j < shape[1] else []
        still = []
        for o in open_:
            m = next((r for r in rects if _same(r, o[0])), None)
            if m is None: boxes.append((tuple(o[1]), o[2], j)); continue
            rects.remove(m)
            o[1] = [min(o[1][0], m[0]), max(o[1][1], m[1]), min(o[1][2], m[2]), max(o[1][3], m[3])]
            still.append(o)
        open_ = still + [[r, list(r), j] for r in rects]
    out, pad = [], PAD * step
    for (i0, i1, k0, k1), j0, j1 in boxes:
        if j1 - j0 < 2 and min(i1 - i0, k1 - k0) < 2 * MIN_CELLS: continue      # (one layer of a narrow strip: a ledge's edge, not a room)
        a = np.array([lo[0] + i0 * step, lo[1] + j0 * step, lo[2] + k0 * step]) - pad
        b = np.array([lo[0] + i1 * step, lo[1] + j1 * step, lo[2] + k1 * step]) + pad
        out.append(((a + b) / 2, (b - a) / 2))
    out.sort(key=lambda cb: -float(np.prod(cb[1])))
    return out[:MAX_BOXES]


KIT = os.path.join(HERE, "kit", "kit.json")
_kit = {}


def kit_types(path=KIT):
    """the types the kit marks "cutsInside" (read again when kit.json changes)"""
    try: m = os.path.getmtime(path)
    except OSError: return set()
    if _kit.get(path, (None,))[0] != m:
        try:
            with open(path, encoding="utf-8") as f: kit = json.load(f)
            types = {p["type"] for p in kit.get("pieces", []) if p.get("cutsInside") is True}
        except (OSError, ValueError, KeyError, TypeError):
            types = set()
        _kit[path] = (m, types)
    return _kit[path][1]


def wanted(change):
    """does this `add` cut the game's scenery out of its own inside?"""
    if change.get("op") != "add" or change.get("cutBox") is True: return False
    w = change.get("cutInside")
    if w is not None: return w is True
    return change.get("type") in kit_types()


def world_boxes(game, cat, change):
    """the space inside an added piece as boxes in the area: [(centre, half sizes, axes)], as the Cut Boxes are kept (oot/cut.py world_box)"""
    from . import cut
    t, r = cut._vec(change.get("translate"), [0, 0, 0]), cut.rot(cut._vec(change.get("rotate"), [0, 0, 0]))
    s = cut._vec(change.get("scale"), [1, 1, 1])
    return [(t + r @ (c * s), h * np.abs(s), r) for c, h in boxes(game, cat, str(change.get("type")))]


_mem = None


def _load():
    global _mem
    if _mem is None:
        try:
            with open(CACHE, encoding="utf-8") as f: r = json.load(f)
            _mem = r.get("models", {}) if r.get("v") == VERSION else {}
        except (OSError, ValueError):
            _mem = {}
    return _mem


def boxes(game, cat, t):
    """the hollow inside the type `t`, from its model: [(centre, half sizes)] as arrays, in the model's frame; [] when it has no model or no inside"""
    from . import bfres, kitgen
    rel = cat.model.get(t)
    if not rel: return []
    mem = _load()
    if rel not in mem:
        try:
            shapes = bfres.read(game.read(rel)[0])
            shapes = [s for s in shapes if not any(h in s["name"] for h in kitgen.HIDDEN)] or shapes
            tris = []
            for s in shapes:
                p, i = np.array(s["positions"], dtype=np.float64), np.array(s["indices"], dtype=np.int64).reshape(-1, 3)
                if len(p) and len(i): tris.append(p[i])
            found = interior(np.concatenate(tris)) if tris else []
        except (OSError, ValueError, KeyError, IndexError):
            found = []
        mem[rel] = [[[round(float(x), 4) for x in c], [round(float(x), 4) for x in h]] for c, h in found]
        try:
            os.makedirs(os.path.dirname(CACHE), exist_ok=True)
            with open(CACHE + ".tmp", "w", encoding="utf-8") as f: json.dump({"v": VERSION, "models": mem}, f)
            os.replace(CACHE + ".tmp", CACHE)
        except OSError:
            pass
    return [(np.array(c), np.array(h)) for c, h in mem[rel]]

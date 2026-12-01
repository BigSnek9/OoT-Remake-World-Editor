"""THE GROUND'S BAKED LIGHT MADE AGAIN WHERE A LEVEL CHANGES WHAT LIGHTS IT (seen in the game, Lost Woods, 2026-11-23: past the old walls the fog
changed and it got dark; the ground fog still partly followed the invisible old walls, and the ground was too dark).

The ground's light is baked into its tiles (TerrainArc/<scene>/<tile>[.<variant>].bake_gi.extm and .bake_ao.extm; tasks/atlas/look.md
"Ground light" says what each layer is and how each rule is known). The game never bakes it again, so a removed wall leaves its shadow and
its closed-in sky on the ground, a lowered hill leaves the light of the old slope, and a new cliff casts no shadow. This bakes it again the
way the makers did (oot/lightbake.py: the same points, rays, pieces and rules, proven against the game's files) and writes the files back.

THE METHOD: new value = the game's own value + (our bake with the level's changes - our bake of the game as it is). Both bakes trace the
same scene except what the level changed, so where nothing changed for a texel the change is exactly zero and its bytes stay the game's;
what our bake does not have (the Lost Woods tree crowns, look.md) is in the game's value and stays there. Which texels can change is found
first by tracing every texel's rays against only what changed (the removed and added pieces, the old and new ground where the stamps
reach): a texel none of whose rays meets any of it keeps its value, exactly. The rest are baked in both scenes.

WHAT CHANGES, per terrain scene and bake variant (the set's GameBancParam TerrainSceneCategoryForBake: `variant`):
  - pieces that block light in the bake (lightbake.bakes: Bakeable, or a Tree_ type) the level removed (shrunk by the build: its `gone`
    hashes) or moved; and pieces it added: a solid copy (oot/solid.py, `_MkS`), a water copy (`_MkW`) or a cut copy (oot/cut.py, `_MkC`,
    its own cut model) blocks light when its base type does in the game (Bakeable is per type: no type mixes, look.md);
  - the ground the level's stamps raise or lower (oot/ground.py: the scene's heights + the stamps' change).
WHAT IS WRITTEN: the finest tiles (leaves of the quadtree) baked; every coarser tile over them as the average of its four children's
changes (coarse tiles are 2 x 2 averages of the finer: look.md, the direction layers averaged as they are). Only 4 x 4 blocks with a
changed texel are encoded again (oot/texcodec.py, the game's formats, proven on its own blocks); every other byte is the game's.
LAYERS: sky (2, 3) and the sun's share (AO green). Not yet: AO red (occlusion), the bounce (4, 5) and the lamps (0, 1), whose bake rules
are being pinned to the game's files (look.md); until then those keep the game's values (said in the build's report).
"""
import hashlib
import os
import struct
import sys
import time
import types
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import lightbake as lb

LAYER = 0x22000         # one 260 x 260 layer: 65 x 65 blocks of 16 bytes, block-linear 8 GOBs high (tests/test_texcodec.py)
N, BLOCKS, BH = 260, 65, 8
VARIANTS = {3784557986: "child", 3748694268: "adult", 3069107721: "", 1717909639: "dream", 4161045097: "dream2", 3825233078: "adult2"}
SKY_DIRS = 4096         # the sky's directions per texel: the game's ground light is the sky's integral converged (our bake of a Kokiri
                        # tile against the game's file, |err| p50: 256 dirs 0.0128, 1024 0.0056, 4096 0.0040, 16384 0.0036; neighbour noise
                        # 4096 0.0024 vs the game's 0.0012), and one direction's share of the open sky's L0 (0.0009) is under a half-float
                        # step there (0.001): a change made of whole directions is as fine as the file can hold
TREE_ANG = 0.05        # radians: a far tile looks at a node of the spheres' tree whole once it is seen no wider than this (tree_cut)
SPLIT = 8.0             # m: what changed is wrapped in spheres no wider than this (split_spheres)
PAD = 8.0               # m: over and under the coarse ground's heights, the box a tile's texels may fill (the first look only)
LIMIT = 4 * np.pi * lb.Y00 / 1024    # a change that can darken the ground's sky light by no more than this (1/1024 of open sky's, L0 units:
                        # under one screen brightness step even on the darkest ground, about a quarter of one on the brightest) is left out
SKY_MAX = 4 * np.pi * lb.Y00                    # L0 of the whole sphere open (a texel sees at most this)
D_MAX = lb.Y1 / (2 * lb.Y00)                    # |L1| / (2 L0) can be no more than this (all the open sky in one direction)
GROUPS = lb.tile_groups(N, 3)                   # (a tile's texels 3 x 3 a group: lightbake.gl_tile; 3 the fastest of 2, 3, 4, 8 on a
                                                # busy Lost Woods tile, 0.50 s against 1.07 per texel, the same answer bit for bit)
WRITERS = 4             # tiles written at once (their blocks encoded: the step's other long part)
AHEAD = 2               # tiles made ready (looked at, their fine grid read) while the tracer works on the one before
PIECES, COARSE_GROUND = -1.0, -2.0      # (the tags of what a sphere round a change holds, beside a lattice's step: relight, _reach)
_done = {}


# ------------------------------------------------------------------------------------------------------------------ the files and tiles

def variant(game, set_name):
    """the infix of the ground light a set reads ("child", "adult", "" for the plain files, ...): its GameBancParam's
    TerrainSceneCategoryForBake, or a parent's; none at all: "" (Spirit Temple's sets read the plain files). A value not known: None"""
    from . import byml
    path = f"Banc/GameBancParam/{set_name}.game__banc__GameBancParam.bgyml"
    for _ in range(8):
        if not os.path.exists(game.path(path)): return None
        p = byml.read(game.read(path)[0])[1]
        if "TerrainSceneCategoryForBake" in p: return VARIANTS.get(int(p["TerrainSceneCategoryForBake"]))
        if not p.get("$parent"): return ""
        path = p["$parent"].replace("Work/", "", 1).replace(".gyml", ".bgyml")
    return None


def file_name(scene, tile, var, kind):
    return f"TerrainArc/{scene}/{tile}{'.' + var if var else ''}.bake_{kind}.extm"


def quadtree(game, scene):
    """[(tile name, x0, z0, size)] in the scene's metres: every tile of its quadtree (terrain.scene lists only those with heights; the
    ground light has tiles with none: Lost Woods' 48 outer 62.5 m tiles)"""
    with open(game.path(f"TerrainArc/{scene}.tscb"), "rb") as fh: d = fh.read()
    u = lambda o: struct.unpack_from("<I", d, o)[0]
    rel = lambda o: o + u(o)
    world = struct.unpack_from("<f", d, 0x10)[0]
    out = []
    for i in range(u(0x38)):
        a = rel(rel(0x78) + 4 * i)
        cx, cz, e = struct.unpack_from("<3f", d, a)
        n = rel(a + 0x60)
        out.append((d[n:d.index(b"\0", n)].decode(), (cx - e / 2) * world, (cz - e / 2) * world, e * world))
    return out


def _read(game, path):
    """(the file's bytes, its unpacked payload, (offset, size) of its picture block)"""
    from . import ground, terrain
    with open(game.path(path), "rb") as fh: orig = fh.read()
    payload = bytearray(terrain._tarb(orig))
    return orig, payload, ground._blocks_at(payload)[-1]


def _ao(payload, at):
    from . import texcodec as tc
    return tc.from_blocks(tc.bc5_decode(tc.unswizzle(payload[at[0]:at[0] + LAYER], BLOCKS, BLOCKS, 16, BH).tobytes()), N, N)


def _layer(payload, at, k, kind):
    """layer k of a payload decoded: (260, 260, 3) float32 (gi) or (260, 260, 2) uint8 (AO)"""
    from . import texcodec as tc
    raw = tc.unswizzle(payload[at[0] + k * LAYER:at[0] + (k + 1) * LAYER], BLOCKS, BLOCKS, 16, BH).tobytes()
    return tc.from_blocks(tc.bc6h_decode(raw) if kind == "gi" else tc.bc5_decode(raw), N, N)


def _put(payload, at, k, img, changed, kind, old, read=None):
    """layer k of the payload with the 4 x 4 blocks where `changed` (260, 260) holds encoded again from `img`, each kept only when it
    comes closer to `img` than the game's block does (a change smaller than the format's own error leaves the game's bytes: encoding
    again would only move the error); the rest its own bytes. `old`: the layer as it is, decoded (_layer, _ao); `read`: the one channel
    the game reads (None: all), the only one measured. -> (the number of blocks written anew, the layer as written, decoded: `old` with
    those blocks' own decoding put in, as decoding the written layer gives it, a block decoding alone)"""
    from . import texcodec as tc
    blk = changed.reshape(BLOCKS, 4, BLOCKS, 4).any((1, 3)).ravel()
    if not blk.any(): return 0, old
    off = at[0] + k * LAYER
    layer = bytes(payload[off:off + LAYER])
    raw = tc.unswizzle(layer, BLOCKS, BLOCKS, 16, BH).copy()
    want = tc.to_blocks(img)[blk]
    enc = _encode(want, kind)
    w = want.astype(np.float64)
    if kind == "gi": w = w.astype(np.float16).astype(np.float64)      # (what the encoder is given: half floats)
    ch_ = slice(None) if read is None else slice(read, read + 1)       # (the channels the game reads: the sky layer's x only)
    err = lambda d: ((d.astype(np.float64)[..., ch_] - w[..., ch_]) ** 2).reshape(len(w), -1).sum(1)
    dnew = tc.bc6h_decode(enc.tobytes()) if kind == "gi" else tc.bc5_decode(enc.tobytes())
    ob = tc.to_blocks(old)
    better = err(dnew) < err(ob[blk])
    if not better.any(): return 0, old
    at_ = np.nonzero(blk)[0][better]
    raw[at_] = enc[better]
    payload[off:off + LAYER] = tc.swizzle(raw, BLOCKS, BLOCKS, 16, BH, LAYER, base=layer)
    nb = ob.copy(); nb[at_] = dnew[better]
    return int(better.sum()), tc.from_blocks(nb, N, N)


def _encode(want, kind):
    """(n, 16) bytes: the blocks `want` (n, 16, c) encoded, each different block once (the encoder's answer is the block's alone)"""
    from . import texcodec as tc
    if kind != "gi": return np.frombuffer(tc.bc5_encode(want), np.uint8).reshape(-1, 16)
    h = np.ascontiguousarray(np.asarray(want, np.float32).reshape(-1, 16, 3).astype(np.float16))
    u, inv = np.unique(h.view(np.uint16).reshape(len(h), 48), axis=0, return_inverse=True)
    enc = np.frombuffer(tc.bc6h_encode(u.view(np.float16).reshape(-1, 16, 3)), np.uint8).reshape(-1, 16)
    return enc[inv.ravel()]


# ------------------------------------------------------------------------------------------------------------------- what blocks light

def _model(game, cat, t, models):
    """model_parts of a type, or of a level's own model (`models` {type: unpacked .bfres bytes}, a cut copy's)"""
    if t in (models or {}):
        key = ("own", t, hashlib.sha1(models[t]).hexdigest())
        if key not in lb._models:
            try: lb._models[key] = lb.parts_of(game, models[t])
            except Exception: lb._models[key] = None
        return lb._models[key]
    return lb.model_parts(game, cat, t)


def _base(t):
    """(the type whose bake rule a piece follows, the type whose model it draws) of a layout type: a level's copy (solid, water, cut) follows
    its base type and draws its base's model, a cut copy its own"""
    from . import cut, solid, standin, water
    for mod in (solid, water, standin):
        b = mod.base_of(t)
        if b: return b, b
    b = cut.base_of(t)
    if b: return b, t
    return t, t


def occluders(game, cat, index, actors, gone=(), models=None):
    """{key: (triangles (t, 3, 3) world, uvs, masks)} of the actors that block light in the bake, keyed by what they draw and where (a
    piece the level kept has the same key in the game's layout and the built one). `gone`: hashes the build shrank out of sight; `index`
    (build.Index): a copy's base type's placements, whose Bakeable says whether it bakes (None: the copies follow lightbake.bakes as they are)"""
    out = {}
    for a in actors:
        if not isinstance(a, dict) or "Gyaml" not in a: continue
        try: h = int(a.get("Hash", 0) or 0)
        except (TypeError, ValueError): h = 0
        if h in gone: continue
        t = str(a["Gyaml"])
        rule, draw = _base(t)
        if rule != t and index is not None:
            first = index.first.get(rule)
            if not lb.bakes(dict(first[2]) if first else {"Gyaml": rule}): continue
        elif not lb.bakes(a): continue
        mp = _model(game, cat, draw, models)
        if mp is None: continue
        r = lambda k, d: tuple(round(float(v), 4) for v in (a.get(k) if isinstance(a.get(k), list) else [a.get(k, d)] * 3))
        key = (draw, r("Translate", 0.0), r("Rotate", 0.0), r("Scale", 1.0))
        if key in out: continue      # (two pieces of one kind in one place: one block)
        out[key] = (lb.placed(mp[0], a), mp[1], mp[2])
    return out


def _tracer(parts):
    """one Tracer over a list of (triangles, uvs, masks), or None when there are none"""
    parts = [p for p in parts if len(p[0])]
    if not parts: return None
    return lb.Tracer(np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts]), np.concatenate([p[2] for p in parts]))


# --------------------------------------------------------------------------------------------------------------------------- the ground

def _cells_tris(X, Z, H, cells):
    """the two triangles of each lattice cell where `cells` (rows - 1, cols - 1) holds, as lightbake._grid_tris splits them; cells with
    a corner off the ground (nan) give none"""
    V = np.stack([X, H, Z], -1).astype(np.float32)
    a, b, c, d = V[:-1, :-1][cells], V[:-1, 1:][cells], V[1:, :-1][cells], V[1:, 1:][cells]
    T = np.concatenate([np.stack([a, c, b], -2), np.stack([b, c, d], -2)])
    return T[np.isfinite(T).all((1, 2))]


BLOCK = 64      # lattice cells: the stamps' change is worked out once per square of this many cells it reaches, and kept


class Ground:
    """the scene's ground in world metres: the game's heights (`old`) and the level's (`new` on the lattice: the stamps' change, oot/ground.py
    delta, as the build writes it into the tiles: never under the bottom), and the lattice squares (BLOCK cells) the stamps reach (outside
    them old == new). All lattices share the scene's corner, so a texel's ground, a tile's and the stamps' are one"""

    def __init__(self, game, scene, pos, stamps):
        from . import ground
        self.game, self.scene = game, scene
        self.pos = tuple(float(v) for v in pos)
        self.stamps = [tuple(map(float, st)) for st in stamps]
        self.changed = bool(self.stamps)
        self.hscale = ground._old_scene(game, scene)[0]
        tl = quadtree(game, scene)
        px, pz = self.pos[0], self.pos[2]
        self.extent = (min(t[1] for t in tl) + px, max(t[1] + t[3] for t in tl) + px, min(t[2] for t in tl) + pz, max(t[2] + t[3] for t in tl) + pz)
        self.org = (self.extent[0], self.extent[2])
        self._blocks = {}      # step -> {(bi, bj): the change (BLOCK, BLOCK) at its lattice points}

    def old(self, X, Z):
        from . import ground
        X, Z = np.asarray(X, np.float64), np.asarray(Z, np.float64)
        return (ground.old_ground(self.game, self.scene, X.ravel() - self.pos[0], Z.ravel() - self.pos[2]) + self.pos[1]).reshape(X.shape)

    def old_grid(self, xs, zs):
        """old() on the grid of columns `xs` and rows `zs` (1-d): the same numbers, (ground.old_grid: a tile's fine grid 0.26 s -> 0.04 s)"""
        from . import ground
        return ground.old_grid(self.game, self.scene, np.asarray(xs, np.float64) - self.pos[0], np.asarray(zs, np.float64) - self.pos[2]) + self.pos[1]

    def blocks(self, step):
        """{(bi, bj): change} for the lattice `step`: the squares of BLOCK x BLOCK lattice points a stamp's reach touches, the change at each
        point (worked out once per square: a stamp that misses a square costs nothing there)"""
        if step in self._blocks: return self._blocks[step]
        from . import ground
        size = BLOCK * step
        want = set()
        for st in self.stamps:
            cx, cz, r = st[0] + self.pos[0], st[1] + self.pos[2], st[2]
            for bi in range(int(np.floor((cx - r - self.org[0]) / size)), int(np.floor((cx + r - self.org[0]) / size)) + 1):
                for bj in range(int(np.floor((cz - r - self.org[1]) / size)), int(np.floor((cz + r - self.org[1]) / size)) + 1):
                    want.add((bi, bj))
        out = {}
        floor = 1e-5 * self.hscale      # (the build lowers ground no further than this over the bottom: oot/ground.py files)
        for bi, bj in sorted(want):
            xs, zs = self.org[0] + (bi * BLOCK + np.arange(BLOCK)) * step, self.org[1] + (bj * BLOCK + np.arange(BLOCK)) * step
            X, Z = np.meshgrid(xs, zs)
            Xs, Zs = X - self.pos[0], Z - self.pos[2]
            Ho = ground.old_grid(self.game, self.scene, xs - self.pos[0], zs - self.pos[2])
            with np.errstate(invalid="ignore"):
                D = ground.delta(self.stamps, Xs, Zs, old=Ho)
                D = np.where(np.isfinite(Ho), np.maximum(Ho + D, floor) - Ho, 0.0)
            if D.any(): out[(bi, bj)] = D
        self._blocks[step] = out
        return out

    def lattice(self, x0, z0, nx, nz, step):
        """(X, Z, old heights, new heights) on nx x nz lattice points from (x0, z0), a point of the scene's lattice `step`"""
        xs, zs = x0 + step * np.arange(nx), z0 + step * np.arange(nz)
        X, Z = np.meshgrid(xs, zs)
        Ho = self.old_grid(xs, zs)
        if not self.changed: return X, Z, Ho, Ho
        Hn = Ho.copy()
        gi, gj = int(round((x0 - self.org[0]) / step)), int(round((z0 - self.org[1]) / step))
        for (bi, bj), D in self.blocks(step).items():
            a0, a1 = max(gi, bi * BLOCK), min(gi + nx, (bi + 1) * BLOCK)
            b0, b1 = max(gj, bj * BLOCK), min(gj + nz, (bj + 1) * BLOCK)
            if a1 > a0 and b1 > b0:
                Hn[b0 - gj:b1 - gj, a0 - gi:a1 - gi] += D[b0 - bj * BLOCK:b1 - bj * BLOCK, a0 - bi * BLOCK:a1 - bi * BLOCK]
        return X, Z, Ho, Hn


def _boxes(gr, near, step):
    """the lattice cell boxes (i0, i1, j0, j1) meshed fine for a bake near `near` (or None): MARGIN round it, then every square the stamps
    changed and the squares round those (so a coarse triangle with a moved corner is always cut out: a coarse cell is under one square)"""
    k = int(np.ceil(lb.MARGIN / step))
    boxes = []
    if near is not None:
        boxes.append((int(np.floor((near[0] - gr.org[0]) / step)) - k, int(np.ceil((near[1] - gr.org[0]) / step)) + k,
                      int(np.floor((near[2] - gr.org[1]) / step)) - k, int(np.ceil((near[3] - gr.org[1]) / step)) + k))
    sq = set()
    for bi, bj in gr.blocks(step) if gr.changed else ():
        for a in (-1, 0, 1):
            for b in (-1, 0, 1): sq.add((bi + a, bj + b))
    for bi, bj in sorted(sq):
        boxes.append((bi * BLOCK, (bi + 1) * BLOCK, bj * BLOCK, (bj + 1) * BLOCK))
    return boxes


def terrain_parts(gr, near, step, coarse=True):
    """the ground's triangles for a bake near `near` (x0, x1, z0, z1; None: only where the stamps reach): (common, old only, new only). Fine
    (on the scene's lattice `step`) within MARGIN of `near` and wherever the stamps reach, so the changed ground is on it in every bake;
    COARSE elsewhere (`coarse`), cut out where the fine lies. `common` is the same in both scenes; `old only` and `new only` are the cells
    a corner of which the stamps moved"""
    boxes = _boxes(gr, near, step)
    common, olds, news = [], [], []
    first = boxes[0] if near is not None else None
    for q, (i0, i1, j0, j1) in enumerate(boxes):
        X, Z, Ho, Hn = gr.lattice(gr.org[0] + i0 * step, gr.org[1] + j0 * step, i1 - i0 + 1, j1 - j0 + 1, step)
        cells = np.ones((j1 - j0, i1 - i0), bool)
        if first is not None and q > 0:      # (a square the near box already holds is not made twice; the squares never overlap each other)
            I, J = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1))
            cells &= ~((I >= first[0]) & (I < first[1]) & (J >= first[2]) & (J < first[3]))
            if not cells.any(): continue
        with np.errstate(invalid="ignore"):
            moved = ~((Ho == Hn) | (np.isnan(Ho) & np.isnan(Hn)))
        ch = moved[:-1, :-1] | moved[:-1, 1:] | moved[1:, :-1] | moved[1:, 1:]
        if coarse: common.append(_cells_tris(X, Z, Ho, cells & ~ch))
        if (cells & ch).any():
            olds.append(_cells_tris(X, Z, Ho, cells & ch)); news.append(_cells_tris(X, Z, Hn, cells & ch))
    if coarse:      # (the coarse ground everywhere else: old == new there)
        xs, zs = np.arange(gr.extent[0], gr.extent[1] + lb.COARSE, lb.COARSE), np.arange(gr.extent[2], gr.extent[3] + lb.COARSE, lb.COARSE)
        X, Z = np.meshgrid(xs, zs)
        T = lb._grid_tris(X, Z, gr.old_grid(xs, zs))
        c = T.mean(1)
        ci, cj = np.floor((c[:, 0] - gr.org[0]) / step).astype(np.int64), np.floor((c[:, 2] - gr.org[1]) / step).astype(np.int64)
        inside = np.zeros(len(T), bool)
        if first is not None: inside |= (ci >= first[0]) & (ci < first[1]) & (cj >= first[2]) & (cj < first[3])
        sq = [(b[0] // BLOCK, b[2] // BLOCK) for b in boxes[1 if first is not None else 0:]]
        if sq:
            big = 1 << 31
            keys = np.floor_divide(ci, BLOCK) * big + np.floor_divide(cj, BLOCK)
            inside |= np.isin(keys, np.array([a * big + b for a, b in sq], np.int64))
        common.append(T[~inside])
    cat = lambda L: np.concatenate(L).astype(np.float32) if L else np.zeros((0, 3, 3), np.float32)
    return cat(common), cat(olds), cat(news)


def _solid(T):
    return (T, np.zeros((len(T), 3, 2), np.float32), np.full(len(T), -1, np.int32))


def texel_points(gr, x0, z0, step):
    """(old points, old normals, new points, new normals, found (260, 260), moved (260, 260)): each texel's point on the old ground and
    on the new (lightbake.ground_points), and whether a corner of its cell moved"""
    X, Z, Ho, Hn = gr.lattice(x0 - 2 * step, z0 - 2 * step, N + 2, N + 2, step)
    s = np.arange(N)
    TX, TZ = np.meshgrid(x0 + (s - 1.5) * step, z0 + (s - 1.5) * step)
    Po, No, ok_o = lb.ground_points(types.SimpleNamespace(ground=(x0 - 2 * step, z0 - 2 * step, step, Ho)), TX, TZ)
    Pn, Nn, ok_n = lb.ground_points(types.SimpleNamespace(ground=(x0 - 2 * step, z0 - 2 * step, step, Hn)), TX, TZ)
    with np.errstate(invalid="ignore"):
        mv = ~((Ho == Hn) | (np.isnan(Ho) & np.isnan(Hn)))
    # (texel s's centre, x0 + (s - 1.5) step, lies in the cell between lattice points s and s + 1 of this lattice from x0 - 2 step)
    moved = mv[s][:, s] | mv[s][:, s + 1] | mv[s + 1][:, s] | mv[s + 1][:, s + 1]
    return Po, No, Pn, Nn, (ok_o & ok_n).reshape(N, N), moved


# ----------------------------------------------------------------------------------------------------------------------- the bake

def relight(game, scene, pos, var, sun, kept, removed, added, stamps, log=None, stage=None):
    """{path: TARB bytes} of the scene's ground light for bake variant `var` made again, and counts. `kept`, `removed`, `added`: occluders()
    values (the pieces both scenes have, those only the game has, those only the level has); `stamps`: the level's capped stamps for the
    scene; `sun`: lightbake.sun of the set (None: no fixed main light, the AO green stays 255).

    Ground that did not move keeps the game's light plus the change our bake finds (lightbake.gl_tile mode 1: only the directions that
    point at something that changed, the same sums as two whole bakes); ground that moved gets the game's light plus our bake of the level
    from its new point less our bake of the game from its old (mode 2, every direction both times). Never our bake alone: against the
    game's own file our whole bake is off by 0.02 typically and to 0.35 (L0, the worst 1 %: Lost Woods 0300000027, unmoved ground) where
    the makers baked with more than we have yet (the tree crowns), and the difference of two bakes cancels what they share. A tile, or a
    texel, that what changed can darken by no more than LIMIT keeps the game's sky light; its sun is still traced wherever what changed
    can stand in the sun's way"""
    t0 = time.perf_counter()
    say = log if log is not None else (lambda *a: None)
    stage = stage or (lambda text: None)      # (a phase begins: Play's card, files())
    stage("Finding shaded ground")
    gr = Ground(game, scene, pos, stamps)
    px, pz = gr.pos[0], gr.pos[2]
    tl = [(n, x0 + px, z0 + pz, s) for n, x0, z0, s in quadtree(game, scene) if os.path.exists(game.path(file_name(scene, n, var, "gi")))]
    counts = {"tiles": 0, "texels": 0, "blocks": 0, "candidates": 0, "moved": 0, "rays": 0, "traced_tiles": 0}
    if not tl or (not removed and not added and not gr.changed): return {}, counts
    sizes = sorted({t[3] for t in tl})
    pos_of = {(round(t[1], 3), round(t[2], 3), t[3]): t for t in tl}
    has_kids = lambda t: any((round(t[1] + dx * t[3] / 2, 3), round(t[2] + dz * t[3] / 2, 3), t[3] / 2) in pos_of for dx in (0, 1) for dz in (0, 1))
    leaves = [t for t in tl if not has_kids(t)]
    # (1) the ground as heights: the coarse grid over the whole scene, once (the fine grid round each tile, below)
    ex0, ex1, ez0, ez1 = gr.extent
    cn = (int(np.ceil((ex1 - ex0) / lb.COARSE)) + 1, int(np.ceil((ez1 - ez0) / lb.COARSE)) + 1)
    _, _, Hco, Hcn = gr.lattice(ex0, ez0, cn[0], cn[1], lb.COARSE)
    coarse = lb.Heights(Hco, Hcn, ex0, ez0, lb.COARSE)
    # (2) what changed, as spheres: each piece removed or added in parts SPLIT across, and the ground that moved, on every lattice it is
    # traced on (each leaf size's and the coarse: a sphere holds every triangle that differs)
    # (each sphere tagged by what it holds: PIECES, the ground on a leaf size's lattice (that step), or the COARSE ground; a tile's rays
    # meet the pieces, its own lattice inside its fine box and the coarse beyond it, and only those spheres pick its directions: _reach)
    S, tag = [split_spheres([p[0] for p in removed] + [p[0] for p in added])], []
    tag.append(np.full(len(S[0]), PIECES))
    if gr.changed:
        for step in sorted({t[3] / lb.LATTICE for t in leaves}):
            _, To, Tn = terrain_parts(gr, None, step, coarse=False)
            S.append(split_spheres([To, Tn])); tag.append(np.full(len(S[-1]), step))
        X, Z = np.meshgrid(ex0 + lb.COARSE * np.arange(cn[0]), ez0 + lb.COARSE * np.arange(cn[1]))
        with np.errstate(invalid="ignore"):
            mv = ~((Hco == Hcn) | (np.isnan(Hco) & np.isnan(Hcn)))
        cell = mv[:-1, :-1] | mv[:-1, 1:] | mv[1:, :-1] | mv[1:, 1:]
        S.append(split_spheres([_cells_tris(X, Z, Hco, cell), _cells_tris(X, Z, Hcn, cell)])); tag.append(np.full(len(S[-1]), COARSE_GROUND))
    S, tag = np.concatenate(S).reshape(-1, 4), np.concatenate(tag)
    tree = sphere_tree(S)
    T_kept, T_rem, T_add = _tracer(list(kept)), _tracer(list(removed)), _tracer(list(added))
    L, srad = (sun[0], sun[1]) if sun else (None, 0.0)
    t1 = time.perf_counter()
    say(f"ground light {scene}{'.' + var if var else ''}: {len(S)} spheres round what changed, {len(leaves)} tiles ({t1 - t0:.1f} s)")
    stage("Tracing light")
    deltas, rays, todo = {}, 0, {}

    def look(t):
        """what tile t's rays need (its fine grid, points, modes, spheres), or None when nothing that changed can reach it. Run a tile or
        two ahead in a thread while the tracer (native code, every core, the GIL let go) does the one before: alone, this Python step
        kept all but one core idle between tiles"""
        name, x0, z0, size = t
        step = size / lb.LATTICE
        # (a first look from the coarse ground: a tile that nothing changed can darken past the limit, cast a sun shadow on or move is passed)
        i0, i1 = int(np.floor((x0 - ex0) / lb.COARSE)), int(np.ceil((x0 + size - ex0) / lb.COARSE))
        j0, j1 = int(np.floor((z0 - ez0) / lb.COARSE)), int(np.ceil((z0 + size - ez0) / lb.COARSE))
        hh = np.concatenate([Hco[j0:j1 + 1, i0:i1 + 1].ravel(), Hcn[j0:j1 + 1, i0:i1 + 1].ravel()])
        hh = hh[np.isfinite(hh)]
        if not len(hh): return None
        lo, hi = np.r_[x0 - 2 * step, hh.min() - PAD, z0 - 2 * step], np.r_[x0 + size + 2 * step, hh.max() + PAD, z0 + size + 2 * step]
        moves = gr.changed and _moves(gr, x0, z0, size)
        St = tree_cut(tree, lo, hi)
        u = _bound(St, lo, hi)
        sun_s = _sun_near(St, lo, hi, L, srad)
        if not moves and u.sum() <= LIMIT and not len(sun_s): return None
        # (the tile's texels: their points, then the same with the box they really fill)
        Po, No, Pn, Nn, ok, moved = texel_points(gr, x0, z0, step)
        okm = ok.ravel()
        if not okm.any(): return None
        Q = Pn[okm]
        lo, hi = Q.min(0) - 1e-3, Q.max(0) + 1e-3
        St, ids = tree_cut(tree, lo, hi, ids=True)
        u = _bound(St, lo, hi)
        sun_s = _sun_near(St, lo, hi, L, srad)
        order = np.argsort(-u)
        tail = np.cumsum(u[order][::-1])[::-1]      # (each sphere's bound with all the smaller ones')
        keep = order[tail > LIMIT / 2]               # (the spheres that together could pass half the limit; the rest is `far`)
        far = float(u.sum() - u[keep].sum())
        mvm = (moved & ok).ravel()
        mode = np.where(mvm, 2, np.where(okm, 1 if (len(keep) or len(sun_s)) else 0, 0)).astype(np.int8)
        if not mode.any(): return None
        # (the fine grid round the tile: MARGIN each side, on its lattice)
        k = int(np.ceil(lb.MARGIN / step))
        fx0, fz0 = x0 - k * step, z0 - k * step
        _, _, Hfo, Hfn = gr.lattice(fx0, fz0, lb.LATTICE + 2 * k + 1, lb.LATTICE + 2 * k + 1, step)
        fine = lb.Heights(Hfo, Hfn, fx0, fz0, step)
        meets = _reach(tree, tag, ids, step, fine.box)
        return fine, Pn, Po, mode, St[keep], far, St[sun_s], St[keep][meets[keep]], St[sun_s][meets[sun_s]]

    with ThreadPoolExecutor(1) as ahead:      # (one thread: the ground's caches (ground._OLD, Ground.blocks) are filled by one at a time)
        coming = deque(ahead.submit(look, t) for t in leaves[:AHEAD])
        for i, t in enumerate(leaves):
            got = coming.popleft().result()
            if i + AHEAD < len(leaves): coming.append(ahead.submit(look, leaves[i + AHEAD]))
            if got is None: continue
            fine, Pn, Po, mode, Sk, far, Ss, Sm, Ssm = got
            todo[t[0]] = t
            r = lb.gl_tile(fine, coarse, T_kept, T_rem, T_add, Pn, mode, Sk, far, LIMIT, n=SKY_DIRS, light=L, sun_radius=srad,
                           sun_spheres=Ssm, groups=GROUPS, P_old=Po, mark_spheres=Sm)
            fine.close()
            deltas[_key(t)] = {"sh": r["sh"].astype(np.float64), "sun": r["sun"].astype(np.float64) if r["sun"] is not None else np.zeros(N * N)}
            rays += int(r["hits"].sum())
            counts["candidates"] += int((mode == 1).sum()); counts["moved"] += int((mode == 2).sum())
    counts["traced_tiles"] = len(todo)
    for tr in (T_kept, T_rem, T_add, coarse):
        if tr is not None: tr.close()
    t2 = time.perf_counter()
    counts["rays"] = rays
    say(f"ground light {scene}: {len(todo)} of {len(leaves)} tiles traced, {counts['candidates']} texels checked for a change, "
        f"{counts['moved']} on moved ground baked twice (new point, old point), {rays} rays ({t2 - t1:.1f} s)")
    if not todo: return {}, counts
    stage("Writing tiles")
    _share_borders(deltas, [_key(t) for t in leaves])
    # (3) the leaves written, then each coarser level over them from its children's changes as written
    # (the tiles of one size do not depend on each other: written WRITERS at once, each its own files and counts, so the encoder (native,
    # the GIL let go) has every core; one tile at a time left most idle, a tile's few hundred blocks being too few to share out)
    out, real = {}, {}

    def write(t, coarse):
        c = {"blocks": 0, "texels": 0}; o = {}
        d = _coarse(t, real, t[3]) if coarse else deltas[_key(t)]
        r = None if d is None else _write(game, scene, var, t, d, coarse, o, c)
        return t, r, o, c

    with ThreadPoolExecutor(WRITERS) as pool:
        for size in sizes:
            if size == sizes[0]: level = [(t, False) for t in todo.values()]
            else: level = [(t, True) for t in tl if t[3] == size and has_kids(t)]
            for t, r, o, c in list(pool.map(lambda a: write(*a), level)):      # (all of a size done before `real` takes them: the next size
                out.update(o)                                                     # reads `real`, and no writer may see it change meanwhile)
                counts["blocks"] += c["blocks"]; counts["texels"] += c["texels"]
                if r is not None: real[_key(t)] = r
    counts["tiles"] = len({p.rsplit("/", 1)[1].split(".")[0] for p in out})
    say(f"ground light {scene}: {counts['tiles']} tiles, {counts['texels']} texels, {counts['blocks']} blocks encoded again "
        f"({time.perf_counter() - t2:.1f} s; all {time.perf_counter() - t0:.1f} s)")
    return out, counts


def _moves(gr, x0, z0, size):
    """whether the stamps move a lattice point under the tile's texels (one cell past each side)"""
    step = size / lb.LATTICE
    w = BLOCK * step
    for (bi, bj) in gr.blocks(step):
        bx0, bz0 = gr.org[0] + bi * w, gr.org[1] + bj * w
        if bx0 <= x0 + size + 2 * step and bx0 + w >= x0 - 2 * step and bz0 <= z0 + size + 2 * step and bz0 + w >= z0 - 2 * step:
            return True
    return False


def _bound(S, lo, hi):
    """per sphere: the most of the ground's light it can block at any point of the box lo..hi (lightbake.KSH x its solid angle seen from
    the box's nearest point; every direction when the box reaches into it)"""
    if not len(S): return np.zeros(0)
    q = np.clip(S[:, :3], lo, hi)
    dist = np.linalg.norm(S[:, :3] - q, axis=1)
    r = S[:, 3]
    sn = np.clip(r / np.maximum(dist, 1e-9), 0.0, 1.0)
    om = np.where(dist <= r, 4 * np.pi, 2 * np.pi * (1 - np.sqrt(1 - sn * sn)))
    return lb.KSH * om


def _sun_near(S, lo, hi, L, radius):
    """the spheres that can stand in the sun's way of a point in the box lo..hi (its disc `radius` round L): indices"""
    if L is None or not len(S): return np.zeros(0, np.int64)
    L = np.asarray(L, np.float64); L = L / np.linalg.norm(L)
    e1 = np.cross(L, [0.0, 1.0, 0.0] if abs(L[1]) < 0.9 else [1.0, 0.0, 0.0]); e1 /= np.linalg.norm(e1); e2 = np.cross(L, e1)
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    C, r = S[:, :3].astype(np.float64), S[:, 3].astype(np.float64)
    amax = ((C @ L)[:, None] - (corners @ L)[None]).max(1)      # (how far toward the sun from the farthest corner)
    pc = np.stack([corners @ e1, corners @ e2], 1); ps = np.stack([C @ e1, C @ e2], 1)
    gap = np.maximum(0.0, np.maximum(pc.min(0) - ps, ps - pc.max(0)))      # (to the box's shadow, across the sun)
    reach = r + np.maximum(amax, 0.0) * np.tan(radius) * 1.01 + 1e-3
    return np.nonzero((amax >= -r) & (np.linalg.norm(gap, axis=1) <= reach))[0]


def split_spheres(parts, size=None):
    """(k, 4) spheres (centre, radius) round all the triangles of `parts` (a list of (t, 3, 3) arrays): each part halved along its longest
    side (at the middle triangle) until its sphere is no wider than SPLIT (or it is one triangle), so far ground looks only toward what
    changed, not toward the empty space round it"""
    size = SPLIT if size is None else size
    out = []
    for T in parts:
        T = np.asarray(T, np.float32).reshape(-1, 3, 3)
        if not len(T): continue
        stack = [T]
        while stack:
            Q = stack.pop()
            V = Q.reshape(-1, 3).astype(np.float64)
            lo_, hi_ = V.min(0), V.max(0)
            c = (lo_ + hi_) / 2
            r = float(np.sqrt(((V - c) ** 2).sum(1).max()))
            if r <= size / 2 or len(Q) == 1:
                out.append(np.r_[c, r]); continue
            ax = int(np.argmax(hi_ - lo_))
            o = np.argsort(Q[:, :, ax].mean(1), kind="stable")
            h = len(Q) // 2
            stack += [Q[o[:h]], Q[o[h:]]]
    return np.array(out, np.float32).reshape(-1, 4)


def sphere_tree(S):
    """(nodes (k, 4), children (k, 2), sphere (k,)) over the spheres S: halved along the longest side until one sphere is left, each node's
    sphere holding its children's (children -1: a leaf, S[sphere] as it is; an inner node's sphere -1). The root is node 0"""
    nodes, kids, which = [], [], []
    if not len(S): return np.zeros((0, 4), np.float32), np.zeros((0, 2), np.int64), np.zeros(0, np.int64)
    S = np.asarray(S, np.float64)

    def enclose(I):
        lo_, hi_ = (S[I, :3] - S[I, 3:]).min(0), (S[I, :3] + S[I, 3:]).max(0)
        c = (lo_ + hi_) / 2
        return np.r_[c, (np.linalg.norm(S[I, :3] - c, axis=1) + S[I, 3]).max() * (1 + 1e-6) + 1e-6]

    stack = [(np.arange(len(S)), -1, 0)]
    while stack:
        I, parent, side = stack.pop()
        k = len(nodes)
        if parent >= 0: kids[parent][side] = k
        if len(I) == 1:
            nodes.append(S[I[0]]); kids.append([-1, -1]); which.append(int(I[0])); continue
        nodes.append(enclose(I)); kids.append([-1, -1]); which.append(-1)
        ext = S[I, :3].max(0) - S[I, :3].min(0)
        o = I[np.argsort(S[I, int(np.argmax(ext)), ], kind="stable")]
        h = len(o) // 2
        stack += [(o[:h], k, 0), (o[h:], k, 1)]
    return np.array(nodes, np.float32), np.array(kids, np.int64), np.array(which, np.int64)


def tree_cut(tree, lo, hi, ang=None, ids=False):
    """the spheres a box lo..hi looks at: from the root down, a node taken whole once it is seen no wider than `ang` (radians; TREE_ANG)
    from every point of the box, else its children. Every leaf sphere is inside one taken, so they meet every ray the leaves meet: the
    rays stay exact, only bound more loosely (a far tile looks at a few wide spheres, not at every small one). `ids`: (spheres, their nodes)"""
    nodes, kids = tree[0], tree[1]
    if not len(nodes): return (nodes, np.zeros(0, np.int64)) if ids else nodes
    ang = TREE_ANG if ang is None else ang
    out, f = [], np.zeros(1, np.int64)
    while len(f):
        C = nodes[f].astype(np.float64)
        dist = np.linalg.norm(C[:, :3] - np.clip(C[:, :3], lo, hi), axis=1)
        take = ((dist > C[:, 3]) & (C[:, 3] < ang * dist)) | (kids[f, 0] < 0)
        out.append(f[take])
        f = kids[f[~take]].ravel()
    got = np.concatenate(out)
    return (nodes[got], got) if ids else nodes[got]


def _reach(tree, tag, ids, step, box):
    """per node of a tile's cut (`ids`): whether its rays can meet what it holds. The tile traces its own lattice (`step`) inside its fine
    box (`box`: x0, x1, z0, z1) and the coarse ground beyond it (native/lightbake.cpp ground_pair), so a leaf of another lattice holds
    nothing it can hit, nor one of its own lattice clear of the box, nor a coarse one inside it; pieces and inner nodes (holding several)
    always can. Each test keeps a cell's margin (the coarse walk starts in the cell the ray leaves the box by)"""
    sp = tree[2][ids]
    out = np.ones(len(ids), bool)
    leaf = sp >= 0
    if not leaf.any(): return out
    C = tree[0][ids[leaf]].astype(np.float64)
    tg = tag[sp[leaf]]
    x0, x1, z0, z1 = box
    m = step
    clear = (C[:, 0] + C[:, 3] < x0 - m) | (C[:, 0] - C[:, 3] > x1 + m) | (C[:, 2] + C[:, 3] < z0 - m) | (C[:, 2] - C[:, 3] > z1 + m)
    m = lb.COARSE
    inside = (C[:, 0] - C[:, 3] > x0 + m) & (C[:, 0] + C[:, 3] < x1 - m) & (C[:, 2] - C[:, 3] > z0 + m) & (C[:, 2] + C[:, 3] < z1 - m)
    own = np.abs(tg - step) < 1e-9
    out[leaf] = (tg == PIECES) | (own & ~clear) | ((tg == COARSE_GROUND) & ~inside)
    return out


def _share_borders(deltas, leaves=()):
    """each tile's outer ring of texels (2 a side) given its neighbour's own values there, as the game's files hold them (a tile's ring is
    its neighbour's inner texels exactly, every layer: the last 4 x 4 block column of one is the first of the next, byte for byte). A
    point is baked by the tile whose inside holds it: a neighbour of the same size (`leaves`: _key of every leaf) that changed nothing gives
    its ring no change; with no such neighbour (the scene's edge, a tile of another size) the ring keeps the tile's own. In place, on
    {key: {"sh", "sun"}} (_key)"""
    leaves = set(leaves) | set(deltas)
    for (x0, z0, size), d in deltas.items():
        mine = {k: v.reshape((N, N) + v.shape[1:]) for k, v in d.items()}
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if not (dx or dz): continue
                key = (round(x0 + dx * size, 3), round(z0 + dz * size, 3), size)
                if key not in leaves: continue
                o = deltas.get(key)
                # (texel s here is texel s - 256 dx there; the ring texels that are its neighbour's inside)
                rs = [r for r in range(N) if (2 <= r - 256 * dz < 258) and (dz or 2 <= r < 258)]
                cs = [c for c in range(N) if (2 <= c - 256 * dx < 258) and (dx or 2 <= c < 258)]
                if not rs or not cs: continue
                R, C = np.ix_(rs, cs)
                R2, C2 = np.ix_([r - 256 * dz for r in rs], [c - 256 * dx for c in cs])
                for k, v in mine.items():
                    v[R, C] = o[k].reshape(v.shape)[R2, C2] if o is not None and k in o else 0


def _key(t):
    return (round(t[1], 3), round(t[2], 3), t[3])


def _coarse(t, real, size):
    """a coarse tile's change: each texel the average of the four finer texels it covers (their centres half a fine texel either side of
    its own), as the finer tiles were written; None when no finer tile near it changed"""
    _, x0, z0, _s = t
    half = size / 2
    if not any(k[2] == half and k[0] < x0 + size + half and k[0] + half > x0 - half and k[1] < z0 + size + half and k[1] + half > z0 - half
               for k in real): return None
    fs = half / lb.LATTICE
    s = np.arange(N)
    out = {"l0": np.zeros((N, N)), "d": np.zeros((N, N, 3)), "g": np.zeros((N, N))}
    for oz in (-0.5, 0.5):
        for ox in (-0.5, 0.5):
            X = x0 + (s - 1.5) * 2 * fs + ox * fs
            Z = z0 + (s - 1.5) * 2 * fs + oz * fs
            for key in out: out[key] += 0.25 * _gather(real, X, Z, half, key)
    if not any(v.any() for v in out.values()): return None
    return out


def _gather(deltas, X, Z, size, key):
    """the change `key` of the tiles of `size` at world points X (cols) x Z (rows): each point's texel in the tile whose inside holds it"""
    fs = size / lb.LATTICE
    shape = (len(Z), len(X)) + ((3,) if key == "d" else ())
    out = np.zeros(shape)
    for (tx, tz, sz), d in deltas.items():
        if sz != size: continue
        ci = np.nonzero((X >= tx) & (X < tx + size))[0]
        ri = np.nonzero((Z >= tz) & (Z < tz + size))[0]
        if not len(ci) or not len(ri): continue
        sc = np.clip(np.round((X[ci] - tx) / fs + 1.5).astype(np.int64), 2, 257)
        sr = np.clip(np.round((Z[ri] - tz) / fs + 1.5).astype(np.int64), 2, 257)
        v = d[key].reshape((N, N) + shape[2:])
        out[np.ix_(ri, ci)] = v[np.ix_(sr, sc)]
    return out


def _write(game, scene, var, t, d, coarse, out, counts):
    """the tile's gi and AO with the change `d` put in, into `out`; counts added to. A leaf's `d` is the two bakes' difference {"sh": L0, L1
    (y, z, x), "sun": open share} per texel; a coarse tile's is its children's change as written {"l0", "d", "g"} averaged (its layers are
    averages of theirs, the direction layer's as it is: look.md). -> the change as written {"l0", "d", "g"} (N, N), or None"""
    from . import ground
    name = t[0]
    real = {"l0": np.zeros((N, N)), "d": np.zeros((N, N, 3)), "g": np.zeros((N, N))}
    any_ = False
    if coarse: ch = (d["l0"] != 0) | (d["d"] != 0).any(-1)
    else:
        dsh = d["sh"].reshape(N, N, 4)
        ch = (dsh != 0).any(-1)
    if ch.any():      # (then only where the half floats change, below)
        path = file_name(scene, name, var, "gi")
        orig, payload, at = _read(game, path)
        g2, g3 = _layer(payload, at, 2, "gi"), _layer(payload, at, 3, "gi")      # (the two layers a change is written to)
        l0, dd = g2[..., 0].astype(np.float64), g3.astype(np.float64)
        if coarse:
            l0n = np.clip(l0 + d["l0"], 0.0, SKY_MAX)
            dn = dd + d["d"]
        else:
            l0n = np.clip(l0 + dsh[..., 0], 0.0, SKY_MAX)
            l1n = 2 * l0[..., None] * dd + dsh[..., 1:]      # (the stored direction is L1 / (2 L0): L1 back, the change added, divided again)
            dn = np.where((l0n > 1e-6)[..., None], l1n / np.maximum(2 * l0n, 1e-6)[..., None], dd)
        norm = np.linalg.norm(dn, axis=-1, keepdims=True)
        dn = np.where(norm > D_MAX, dn * (D_MAX / np.maximum(norm, 1e-12)), dn)
        h = lambda x: np.asarray(x, np.float32).astype(np.float16)
        ch &= (h(l0n) != h(l0)) | (h(dn) != h(dd)).any(-1)      # (a change the file's half floats cannot hold is no change)
    if ch.any():
        # (the sky layer: the game reads its x only (look.md, t548 = 2 L2.x), and the game's own blocks drift y and z from it by up to 0.48:
        # the picture to encode is x in all three, so the encoder spends nothing on channels never read)
        sky, dl = np.repeat(g2[..., :1], 3, -1), g3
        sky[ch] = l0n[ch, None].astype(np.float32)      # (one grey value in all three: as the game's sky layer holds it)
        dl[ch] = dn[ch].astype(np.float32)
        n2, w2 = _put(payload, at, 2, sky, ch, "gi", g2, read=0)
        n3, w3 = _put(payload, at, 3, dl, ch, "gi", g3)
        nb = n2 + n3
        if nb:
            counts["blocks"] += nb
            out[path] = ground.tarb(orig, bytes(payload))
            l0w, dw = w2[..., 0].astype(np.float64), w3.astype(np.float64)
            real["l0"], real["d"] = l0w - l0, dw - dd      # (the change as written: what the coarser tiles average)
            counts["texels"] += int(((real["l0"] != 0) | (real["d"] != 0).any(-1)).sum())
            any_ = True
    gd = d["g"] if coarse else 255.0 * d["sun"].reshape(N, N)
    if (gd != 0).any():
        path = file_name(scene, name, var, "ao")
        orig, payload, at = _read(game, path)
        a = _ao(payload, at)
        gn = np.clip(np.round(a[..., 1] + gd), 0, 255)
        gn = gn.astype(np.uint8)
        ch = gn != a[..., 1]
        if ch.any():
            a2 = a.copy(); a2[..., 1] = gn
            nb, aw = _put(payload, at, 0, a2, ch, "ao", a)
            if nb:
                counts["blocks"] += nb
                out[path] = ground.tarb(orig, bytes(payload))
                real["g"] = aw[..., 1].astype(np.float64) - a[..., 1]
                any_ = True
    return real if any_ else None


# ---------------------------------------------------------------------------------------------------------------------- the build

def _groups(b, layouts):
    """{(terrain scene, variant): [(area, set name, position, built layout or None)]}: the sets whose layout the build changed or whose
    ground its stamps reach, by the ground light they read (two sets may read one: Dodongo's and the Lizalfos' stages, the Crater's adult
    and the Dinolfos stage)"""
    from . import ground
    game = b.game
    sets = {(lay.area, lay.name): lay for lay in (layouts or {}).values()}
    for scene in (getattr(b, "ground_doc", None) or {}):
        for name, area, _pos in ground.scene_sets(game, scene): sets.setdefault((area, name), None)
    out = {}
    for (area, name), lay in sorted(sets.items()):
        t = ground.terrain_of(game, name)
        if not t: continue
        var = variant(game, name)
        if var is None or not os.path.isdir(game.path(f"TerrainArc/{t[0]}")): continue
        out.setdefault((t[0], var), []).append((area, name, t[1], lay))
    return out


def _kept_folder(game):
    """cache/groundlight/<stamp>: a level's relit tiles kept between runs (a Play build of an unchanged level takes them as they are). The
    stamp names the code that makes them (this module, the baker and its native source, the codec, the ground) and the game folder"""
    from . import kept, ground, texcodec
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "native", "lightbake.cpp"), "rb") as f: native = f.read()
    return kept.folder("groundlight", sys.modules[__name__], lb, ground, texcodec, native, game.path(""))


def _kept_get(game, key):
    """(files, counts) kept for `key`, or None"""
    import json
    from . import kept
    raw = kept.get(_kept_folder(game), key + ".bin")
    if raw is None: return None
    try:
        n = struct.unpack_from("<I", raw, 0)[0]
        head = json.loads(raw[4:4 + n].decode())
        at, got = 4 + n, {}
        for path, size in head["files"]:
            got[path] = bytes(raw[at:at + size]); at += size
        if at != len(raw): return None
        return got, head["counts"]
    except (ValueError, KeyError, struct.error):
        return None


def _kept_put(game, key, result):
    import json
    from . import kept
    got, counts = result
    head = json.dumps({"counts": counts, "files": [[p, len(d)] for p, d in sorted(got.items())]}).encode()
    kept.put(_kept_folder(game), key + ".bin", struct.pack("<I", len(head)) + head + b"".join(d for _, d in sorted(got.items())))


def place_label(game, area, name):
    """a set's name as a player knows it, with its age (Lost Woods (child)): the set's, else its area's (oot/where.py), else the set's
    file name in words"""
    from . import where
    age = " (child)" if name.endswith("_Child") else " (adult)" if name.endswith("_Adult") else ""
    base = name[:-6] if age else name
    nm = where.place_name(name) or (area != "DreamWorld" and where.place_name(area)) or where.scene_title(area, base)[0]      # (the boss stages share one area)
    return nm + age


def files(b, layouts, warn, wanted):
    """the ground-light tiles a build writes ([{path, data (TARB, written as it is), dict_id None, original_size, set}]): every scene and bake
    variant whose light the level changed (_groups). Never fails the build: a set whose light can't be made keeps the game's, with a warning"""
    from .build import W
    from . import ground
    from .level import catalog
    game = b.game
    gd = getattr(b, "ground_doc", None) or {}
    gone = getattr(b, "ground_gone", None) or {}
    models = {}      # (a cut copy's own cut model, as the build made it: oot/cut.py)
    for rel, v in (wanted or {}).items():
        if rel.startswith("Model/") and rel.endswith(".bfres.zs"):
            nm = rel[len("Model/"):].split(".")[0]
            from . import cut
            if cut.base_of(nm): models[nm] = v[0]
    cat, out = catalog(game), []
    say = getattr(b, "build_part", None)      # (Play's card: a part each, under "Ground light": oot/build.py PARTS)
    part = (lambda text: say("groundlight", text, sub=label)) if say else (lambda text: None)      # (label: the place, below)
    for (scene, var), sets in sorted(_groups(b, layouts).items()):
        main = sorted(sets, key=lambda s: (s[0] == "DreamWorld", s[1]))[0]
        sid = f"{main[0]}/{main[1]}"
        label = place_label(game, main[0], main[1])
        part("Reading objects")
        try:
            st = ground.capped(game, scene, gd.get(scene) or []) if gd.get(scene) else []
            kept, removed, added = {}, {}, {}
            for area, name, pos, lay in sets:
                van = occluders(game, cat, b.index, lb.layout_actors(game, area, name))
                shadeless = (getattr(b, "light_plan", None) or {}).get("no_shadow", {}).get((area, name), set())      # (Light Live or None: no baked shadow, oot/objlight.py)
                new = van if lay is None else occluders(game, cat, b.index, [a for _w, a in lay.actors()], gone=set(gone.get((area, name), set())) | shadeless, models=models)
                rem, add = {k: v for k, v in van.items() if k not in new}, {k: v for k, v in new.items() if k not in van}
                if (area, name) == main[:2] or rem or add:      # (the pieces of the set the light was baked for, and of any other set the level changed)
                    kept.update({k: v for k, v in van.items() if k in new})
                removed.update(rem); added.update(add)
            if not st and not removed and not added: continue
            key = hashlib.sha1(repr((game.path(""), scene, var, st, sorted(removed), sorted(added),
                                     sorted((n, hashlib.sha1(d).hexdigest()) for n, d in models.items()))).encode()).hexdigest()
            if key not in _done:
                _done[key] = _kept_get(game, key)
                if _done[key] is not None: part("Saved copy")
                else:
                    _done[key] = relight(game, scene, main[2], var, lb.sun(game, main[1]), list(kept.values()), list(removed.values()),
                                         list(added.values()), st, stage=part)
                    _kept_put(game, key, _done[key])
                while len(_done) > 4: _done.pop(next(iter(_done)))
            got, counts = _done[key]
        except Exception as e:      # (a file not as read: the game's light stays)
            warn.append(W("warning", "ground-light", f"The ground's baked light in {label} stays the game's: {type(e).__name__}: {e}.", set=sid))
            continue
        for rel, data in sorted(got.items()):
            out.append({"path": rel, "data": data, "dict_id": None, "original_size": os.path.getsize(game.path(rel)), "set": sid})
        if counts["tiles"]:
            others = [place_label(game, s[0], s[1]) for s in sets if s[:2] != main[:2]]
            warn.append(W("info", "ground-light", "The ground's baked sky and sun shadows are made again where your level changed them in %s%s: %d texel%s in "
                          "%d tile%s. Its baked occlusion, bounced light and lamps are still the game's. Not seen in the game yet." % (
                              label, (" (also read by %s)" % ", ".join(others)) if others else "", counts["texels"],
                              "" if counts["texels"] == 1 else "s", counts["tiles"], "" if counts["tiles"] == 1 else "s"), set=sid))
    return out

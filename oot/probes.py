"""THE LIGHT ON THINGS OVER CLEARED GROUND: the game's light probes made again where a level removed pieces or lowered the ground.

A reported bug on a Desert Colossus test level (2026-11-19): the lighting went far too bright out there. Link, enemies, pots and anything else
with no baked light of its own take their light from the set's light probes (oot/bake.py: Bake/Probe/Scene/<set>/X<i>_Y<j>_Z<k>_<level>.bkprb,
levels 0 to 2 at 2, 4 and 8 m; each probe 72 bytes: f32 x y z, u32 flags, 28 x f16 of light). The game baked them with every piece standing.
Where the level removed the cliffs, a probe still holds the light from inside or beside a cliff: read from the files at the test level's enemies,
level 0, 0 to 8 m over the ground, the sky term B 0.18 to 0.30 and the sun's bounce C 0.01, against B 1.1 to 1.4 and C 0.11 over the open
sand around; and most lack flag 1, which 94 % of open sand's probes have (read: flag 1 rides with a probe that sees the sky; the game's
meaning is not known). A thing standing there is lit as if inside a cliff (most likely why the view goes "super bright": the camera's
exposure opens for the dark; not proven, the program is not read).

WHAT IT DOES, per set whose ground the level shaped or whose pieces it removed (the same sets the walk map follows, oot/navbake.py
`ground_moves`), on a 2 m grid over the probes' box:
  WHERE: the columns a removed piece's collision covers (oot/voxels.py `Gone`, its baked triangles), from the new ground to ABOVE over
    the piece's top, feathered to nothing FEATHER m outside; and the columns the stamps lower by LOWERED or more, from the new ground to
    2 m over the old (those probes lay in the old ground). Not where a kept piece's collision stands at the probe's height (+-1 m).
  WHAT: each such probe goes toward the light open sand has at its height over the new ground: the median, value by value, of the probes
    in the same bricks with flag 1, outside every place made again, at that height (bins up to 32 m), the brighter half by B. Only toward
    more sky (a probe already as open stays), weighted by the feather; flag 1 set and flag 2 (inside geometry) cleared where the weight is
    half or more.
  THE FILES: only the bricks with a changed probe, written in place (no byte moves, the same size, no size-table change). The level 3
    bricks (resident.bkprcb, every brick in one file, for things far off) are left as they are (format not read).
LIMITS: open sand's light, not a bake: no shade from kept or added pieces near the cleared spot beyond the kept-piece test above; the baked
light on the ground itself (its dark bands) is another file (shared notes `baked_shadows_research.md` step 1). Not seen in the game."""
import os
import struct

import numpy as np

Q = 2.0             # metres: the grid the cleared columns are found on
FEATHER = 6.0       # metres: past a removed piece's edge the change fades to nothing over this
ABOVE = 6.0         # metres: over a removed piece's top the change fades to nothing over this
LOWERED = 0.25      # metres: ground lowered by this or more opens the probes that lay in it
BINS = np.array([-1.0, 0.5, 1.5, 3.0, 5.0, 8.0, 12.0, 18.0, 25.0, 32.0])      # (heights over the new ground the open light is taken in)
LEVELS = (0, 1, 2)
FLAG_SKY, FLAG_INSIDE = 1, 2
_done = {}


def _records(d):
    """(offset of the first probe record, count) of an unpacked .bkprb"""
    n = struct.unpack_from("<I", d, 0x10)[0]
    o = 0x14 + n ** 3 * 48
    return o + 0x20, struct.unpack_from("<I", d, o + 4)[0]


def _rasterise(T, origin, n):
    """(cover (n, n) bool, top (n, n), bottom (n, n) metres) of triangles T (t, 3, 3, world) on the Q grid from origin (x, z)"""
    from .phive import _overlap
    cover, top, bot = np.zeros(n * n, bool), np.full(n * n, -np.inf), np.full(n * n, np.inf)
    if not len(T): return cover.reshape(n, n), top.reshape(n, n), bot.reshape(n, n)
    L = np.asarray(T, np.float64) - np.array([origin[0], 0.0, origin[1]])
    keep = (L[:, :, 0].max(1) >= 0) & (L[:, :, 0].min(1) <= n * Q) & (L[:, :, 2].max(1) >= 0) & (L[:, :, 2].min(1) <= n * Q)
    L = L[keep]
    if not len(L): return cover.reshape(n, n), top.reshape(n, n), bot.reshape(n, n)
    t, sq = _overlap(L, n, Q)
    cover[sq] = True
    np.maximum.at(top, sq, L[t, :, 1].max(1))
    np.minimum.at(bot, sq, L[t, :, 1].min(1))
    return cover.reshape(n, n), top.reshape(n, n), bot.reshape(n, n)


def _shift(a, dx, dz, fill):
    """a moved dx cells along x and dz along z, `fill` where nothing came (no wrap round the edges)"""
    out = np.full_like(a, fill)
    n, m = a.shape
    out[max(dx, 0):n + min(dx, 0), max(dz, 0):m + min(dz, 0)] = a[max(-dx, 0):n - max(dx, 0), max(-dz, 0):m - max(dz, 0)]
    return out


def _feather(cover, top):
    """(weight (n, n): 1 on `cover`, falling to 0 FEATHER m out; the nearest covered top out there)"""
    w, t = cover.astype(np.float64), np.where(cover, top, -np.inf)
    steps = int(np.ceil(FEATHER / Q))
    for k in range(1, steps + 1):
        g = 1.0 - k / (steps + 1)
        w2, t2 = w.copy(), t.copy()
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            src_w, src_t = _shift(w, dx, dz, 0.0), _shift(t, dx, dz, -np.inf)
            take = (src_w > 0) & (w2 < g)
            w2[take] = np.maximum(w2[take], g); t2[take] = np.maximum(t2[take], src_t[take])
        w, t = w2, t2
    return w, t


def relight(game, area, name, scene, pos, stamps, hashes):
    """{brick path: (unpacked bytes, its zstd dictionary)} of the set `name`'s light probes made again (above), and counts {probes, bricks}. `scene`, `pos`, `stamps`
    and `hashes` as oot/navbake.py `ground_moves` gives them"""
    from . import bake, ground, voxels as vx
    meta = bake._probe_meta(game, name)
    if meta is None: return {}, {"probes": 0, "bricks": 0}
    ox, oy, oz = meta["origin"]
    bx, by, bz = meta["bricks"]
    n = int(round(max(bx, bz) * meta["size"] / Q))      # (one square grid over the probes' box)
    old, change = ground._voxel_ground(game, scene, stamps, pos)
    g = vx._gone(game, area, name, hashes) if hashes else None
    rem = g._rem if g is not None and g.box is not None else np.zeros((0, 3, 3))
    kept = g.kept if g is not None and g.box is not None else np.zeros((0, 3, 3))
    cover, top, _ = _rasterise(rem, (ox, oz), n)
    kc, ktop, kbot = _rasterise(kept, (ox, oz), n)
    w_xz, top = _feather(cover, top)
    cx = ox + (np.arange(n) + 0.5) * Q
    GX, GZ = np.meshgrid(cx, oz + (np.arange(n) + 0.5) * Q, indexing="ij")
    with np.errstate(invalid="ignore"):
        go = old(GX.ravel(), GZ.ravel()).reshape(n, n)
        dy = np.nan_to_num(change(GX.ravel(), GZ.ravel())).reshape(n, n)
    low = dy <= -LOWERED
    if not (w_xz > 0).any() and not low.any(): return {}, {"probes": 0, "bricks": 0}
    cols = (w_xz > 0) | low
    ii, kk = np.nonzero(cols)
    x0, x1, z0, z1 = ox + ii.min() * Q, ox + (ii.max() + 1) * Q, oz + kk.min() * Q, oz + (kk.max() + 1) * Q
    out, changed, dicts = {}, 0, {}
    for level in LEVELS:
        bricks = []
        for i in range(bx):
            for k in range(bz):
                if ox + (i + 1) * meta["size"] < x0 or ox + i * meta["size"] > x1 or oz + (k + 1) * meta["size"] < z0 or oz + k * meta["size"] > z1: continue
                for j in range(by):
                    rel = f"Bake/Probe/Scene/{name}/X{i}_Y{j}_Z{k}_{level}.bkprb.zs"
                    if os.path.exists(game.path(rel)): bricks.append(rel)
        if not bricks: continue
        datas, recs = [], []
        for rel in bricks:
            d, dict_id = game.read(rel)
            d = bytearray(d)
            at, cnt = _records(d)
            datas.append((rel, d, at, cnt))
            dicts[rel] = dict_id
            recs.append(np.frombuffer(bytes(d[at:at + 72 * cnt]), np.uint8).reshape(cnt, 72))
        R = np.concatenate(recs)
        P = R[:, :12].copy().view(np.float32).astype(np.float64)
        F = R[:, 12:16].copy().view(np.uint32)[:, 0].copy()
        S = R[:, 16:].copy().view(np.float16).astype(np.float64)
        gi = np.clip(((P[:, 0] - ox) / Q).astype(np.int64), 0, n - 1)
        gk = np.clip(((P[:, 2] - oz) / Q).astype(np.int64), 0, n - 1)
        newg = go[gi, gk] + dy[gi, gk]
        h = P[:, 1] - newg
        wxz = w_xz[gi, gk]
        wy = np.clip(1.0 - (P[:, 1] - top[gi, gk]) / ABOVE, 0.0, 1.0)
        w = np.where(np.isfinite(top[gi, gk]), wxz * wy, 0.0)
        w = np.where(low[gi, gk] & (P[:, 1] <= go[gi, gk] + 2.0), 1.0, w)
        w[(h < -1.0) | ~np.isfinite(h)] = 0.0
        w[kc[gi, gk] & (P[:, 1] >= kbot[gi, gk] - 1.0) & (P[:, 1] <= ktop[gi, gk] + 1.0)] = 0.0      # (inside or against a kept piece)
        far = (wxz == 0) & ~low[gi, gk] & ((F & FLAG_SKY) > 0) & ((F & FLAG_INSIDE) == 0)
        b = np.digitize(h, BINS) - 1
        ref = np.full((len(BINS) - 1, S.shape[1]), np.nan)
        for q in range(len(BINS) - 1):
            m = far & (b == q)
            if m.sum() < 8: continue
            sm = S[m]
            sm = sm[sm[:, 3] >= np.median(sm[:, 3])]      # (the brighter half by the sky term: open sand, not under a kept rock)
            ref[q] = np.median(sm, 0)
        for q in range(len(BINS) - 2, -1, -1):      # (a bin with too few: the next higher one's)
            if np.isnan(ref[q, 0]) and q + 1 < len(ref): ref[q] = ref[q + 1]
        for q in range(1, len(ref)):
            if np.isnan(ref[q, 0]): ref[q] = ref[q - 1]
        if np.isnan(ref).all(): continue
        bq = np.clip(b, 0, len(BINS) - 2)
        go_ = (w > 0) & (b >= 0) & (b < len(BINS) - 1) & ~np.isnan(ref[bq, 0])
        go_ &= S[:, 3] < ref[bq, 3]      # (only toward more sky)
        if not go_.any(): continue
        idx = np.nonzero(go_)[0]
        S[idx] = S[idx] + w[idx, None] * (ref[bq[idx]] - S[idx])
        strong = idx[w[idx] >= 0.5]
        F[strong] = (F[strong] | FLAG_SKY) & ~np.uint32(FLAG_INSIDE)
        changed += len(idx)
        start = 0
        for rel, d, at, cnt in datas:
            sl = slice(start, start + cnt)
            mine = go_[sl]
            if mine.any():
                for p in np.nonzero(mine)[0]:
                    o = at + 72 * int(p)
                    struct.pack_into("<I", d, o + 12, int(F[start + p]))
                    d[o + 16:o + 72] = S[start + p].astype("<f2").tobytes()
                out[rel] = (bytes(d), dicts[rel])
            start += cnt
    return out, {"probes": changed, "bricks": len(out)}


def files(b, layouts, warn):
    """the probe bricks a build writes ([{path, data, dict_id, original_size, set}]): every set the walk map follows (oot/navbake.py
    `ground_moves`). Never fails the build: a set whose probes can't be read gets a warning and keeps the game's"""
    from .build import W
    from .navbake import ground_moves
    out = []
    for sid, (key, (area, name, scene, pos, st, hs)) in sorted(ground_moves(b.game, getattr(b, "ground_doc", None), getattr(b, "ground_gone", None), layouts).items()):
        k = (b.game.path(""), name, key)
        try:
            got = _done[k] if k in _done else _done.setdefault(k, relight(b.game, area, name, scene, pos, st, hs))
        except Exception as e:      # (a probe file not as read: the game's light stays)
            warn.append(W("warning", "probe-light", f"The light on things over your cleared ground in {name} stays the game's: {type(e).__name__}: {e}.", set=sid))
            continue
        while len(_done) > 4: _done.pop(next(iter(_done)))
        bricks, counts = got
        for rel, (data, dict_id) in sorted(bricks.items()):
            out.append({"path": rel, "data": data, "dict_id": dict_id, "original_size": len(data), "set": sid})
        if counts["probes"]:
            warn.append(W("info", "probe-light", "Things over the ground you cleared or lowered in %s are lit as on open ground: %d light probe%s made again in %d "
                          "file%s. Not seen in the game yet." % (name, counts["probes"], "" if counts["probes"] == 1 else "s", counts["bricks"],
                                                                 "" if counts["bricks"] == 1 else "s"), set=sid))
    return out

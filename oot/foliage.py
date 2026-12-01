"""The plants the game grew on a piece, taken away when the piece is moved or removed (seen in the game 2026-11-16: grass floated
where a removed tree used to be, though the editor did not show it; the invisible collision left there was the same kind of bug).

From the files (nothing run). The grass, moss, ferns and pebbles are not pieces: each area has painted foliage files,
Foliage/Placement/Scene/<area>/<set>.<scene>.<Kind>.flnt.zs, version 4 for the kinds here (KINDS): u32 version, u32 cell count n, 6 floats, then n u32
cell keys (x, y, z grid bytes, each less 127, times the scene's GridSize, 4 m unless the scene says), n + 1 u32 record starts, then 12-byte records, bytes
0..2 the place inside the cell (/256). The game paints them on whatever was there, pieces included: a Lost Woods forest tree (Land_Kokiri_Tree_A_01) carries
about 2,300 Moss and 100 Undergrowth4 records above its foot, so moved away they float where it stood.

The rule, for every game piece a level moves or removes: a record sat on it when it lies on the piece's own surface where the game placed it (within NEAR of
its model's triangles, sampled every STEP) and more than ABOVE over the ground there (the grass on the ground round it stays; a set with no ground, a
dungeon room, measures from the piece's lowest point). The
build writes the set's foliage files without those records (an empty cell is kept, its start equal to the next). LowTree and Ornament (another layout: oot/ground.py THE SHOOT FILES; the ground moves them, this step does not) are left as
they are: not decoded. Not seen in the game: whether the game reads these files from a mod."""
import glob
import math
import os
import struct

import numpy as np

KINDS = ("Moss", "Undergrowth4", "Undergrowth8", "Turf", "Stone")
NEAR = 0.5      # m from the piece's surface
STEP = 0.25     # m between the points a triangle is sampled at
ABOVE = 0.3     # m over the ground: lower is the ground's own grass


def rot(r):
    """the game's Rotate (radians, x y z) as a matrix: Rz . Ry . Rx (web/js/edit/snap/magnets.js fromEuler)"""
    x, y, z = (float(v) for v in (r or [0.0, 0.0, 0.0]))
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def _shapes(game, cat, typ, place):
    """the piece's shown shapes in the world at `place` {"Translate", "Rotate", "Scale"}: [(points (k x 3), triangles (m x 3 indices; none: m = 0))];
    None without a model"""
    from . import bfres
    rel = cat.model.get(typ)
    if not rel: return None
    try: shapes = bfres.read(game.read(rel)[0])
    except Exception: return None
    m = rot(place.get("Rotate")) * np.array([float(v) for v in (place.get("Scale") or [1.0, 1.0, 1.0])])
    t = np.array([float(v) for v in place["Translate"]])
    from .kitgen import HIDDEN
    shapes = [s for s in shapes if not any(h in s["name"] for h in HIDDEN)] or shapes      # (what is seen: no light probes, shadow stand-ins or far cards)
    return [(np.asarray(s["positions"], np.float64).reshape(-1, 3) @ m.T + t, np.asarray(s.get("indices") or [], np.int64).reshape(-1, 3)) for s in shapes]


CHUNK = 1_000_000      # sample points made at a time (24 MB): a piece's surface is never held whole


def _samples(shapes, box=None):
    """the sample points of `shapes` (as `_shapes` gives them), STEP apart over each triangle (a triangle's longest edge in at most 400 steps), a shape
    with no triangles as its own points: arrays of at most about CHUNK points, one after another. `box` (lo, hi): only the triangles that reach it"""
    for p, idx in shapes:
        if not len(idx):
            if len(p): yield p
            continue
        a, b, c = p[idx[:, 0]], p[idx[:, 1]], p[idx[:, 2]]
        if box is not None:
            lo, hi = np.minimum(np.minimum(a, b), c), np.maximum(np.maximum(a, b), c)
            keep = np.all(hi >= box[0], 1) & np.all(lo <= box[1], 1)
            if not keep.any(): continue
            a, b, c = a[keep], b[keep], c[keep]
        edge = np.maximum.reduce([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)])
        n = np.clip(np.ceil(edge / STEP), 1, 400).astype(np.int64)
        for k in np.unique(n):
            sel = np.nonzero(n == k)[0]
            ij = np.array([(i, j) for i in range(k + 1) for j in range(k + 1 - i)], np.float64) / k
            u, v = ij[:, 0][None, :, None], ij[:, 1][None, :, None]
            per = max(1, CHUNK // len(ij))
            for at in range(0, len(sel), per):
                ii = sel[at:at + per]
                A, B, C = a[ii][:, None, :], b[ii][:, None, :], c[ii][:, None, :]
                yield (A + (B - A) * u + (C - A) * v).reshape(-1, 3)


def surface(game, cat, typ, place):
    """points on the piece's model surface in the world, STEP apart, at `place` {"Translate", "Rotate", "Scale"}; None without a model"""
    shapes = _shapes(game, cat, typ, place)
    if shapes is None: return None
    out = list(_samples(shapes))
    return np.concatenate(out) if out else None


def _cells(pts):
    q = np.floor(pts / NEAR).astype(np.int64) + (1 << 20)
    return (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]


# A PIECE'S SURFACE AS THE PLANTS NEED IT (a reported bug, 2026-11-18: a level took so long to build that the game could not be reached; it had moved Hyrule
# Field's far Death Mountain, Land_DeathMountainFar_A_01: 58 million sample points, 1.4 GB, sorted 27 times for each of five plant files, minutes of
# a build, and not one plant within 100 m of it). The rule itself is unchanged (a plant sat on the piece when its NEAR-wide cell, or one of the 26
# round it, holds a sample point); only what cannot change the answer is left out:
#   - `cells`: the sorted cells the sample points fall in, made CHUNK points at a time; only the triangles within REACH of the box the set's plants
#     lie in are sampled (a plant further than REACH from a triangle's own box shares no cell, and no neighbouring cell, with a point of it);
#   - `lo`, `hi`, `f0`: the box of all the piece's sample points and their lowest, from its corners (a triangle's samples lie between its corners).
REACH = 2 * NEAR      # (a cell and its neighbour: under two cells apart on each axis)


class Surf:
    __slots__ = ("cells", "lo", "hi", "f0")

    def __init__(self, cells, lo, hi):
        self.cells, self.lo, self.hi, self.f0 = cells, lo, hi, float(lo[1])


def surf_of(shapes, box=None):
    """the `Surf` of `shapes` (as `_shapes` gives them), or None when they have no point. `box` (lo, hi): where the plants are; without it, everywhere"""
    used = [p[np.unique(idx)] if len(idx) else p for p, idx in shapes]
    used = [u for u in used if len(u)]
    if not used: return None
    lo, hi = np.min([u.min(0) for u in used], 0), np.max([u.max(0) for u in used], 0)
    reach = None if box is None else (np.asarray(box[0], np.float64) - REACH, np.asarray(box[1], np.float64) + REACH)
    if reach is not None and not (np.all(hi >= reach[0]) and np.all(lo <= reach[1])): return Surf(np.zeros(0, np.int64), lo, hi)      # (no plant anywhere near it)
    parts = [np.unique(_cells(pts)) for pts in _samples(shapes, reach)]
    return Surf(np.unique(np.concatenate(parts)) if parts else np.zeros(0, np.int64), lo, hi)


def _as_surf(s):
    """a `Surf` as it is; an array of sample points (`surface`) as one"""
    return s if isinstance(s, Surf) else Surf(np.unique(_cells(s)), s.min(0), s.max(0))


def near(surf, pts):
    """True for each of `pts` within about NEAR of a point of `surf` (cells NEAR wide, the 27 round each). `surf`: sample points (n x 3), or their
    sorted cells (`Surf.cells`)"""
    have = surf if getattr(surf, "ndim", 2) == 1 else np.unique(_cells(surf))
    out = np.zeros(len(pts), bool)
    if not len(have) or not len(pts): return out
    base = np.floor(pts / NEAR).astype(np.int64) + (1 << 20)
    top = len(have) - 1
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                q = ((base[:, 0] + dx) << 42) | ((base[:, 1] + dy) << 21) | (base[:, 2] + dz)
                out |= have[np.minimum(np.searchsorted(have, q), top)] == q      # (`have` is sorted: looked up, not sorted again for each of the 27)
    return out


def parse(d, grid):
    """(header bytes, keys, starts, records (m x 12 uint8), positions (m x 3)) of a version 4 file, or None"""
    ver, n = struct.unpack_from("<II", d, 0)
    if ver != 4: return None
    keys = np.frombuffer(d, "<u4", n, 0x20).astype(np.int64)
    off = 0x20 + 4 * n
    starts = np.frombuffer(d, "<u4", n + 1, off).astype(np.int64)
    m = int(starts[-1])
    if off + 4 * (n + 1) + 12 * m != len(d): return None
    rec = np.frombuffer(d, np.uint8, m * 12, off + 4 * (n + 1)).reshape(-1, 12)
    k = keys[np.repeat(np.arange(n), np.diff(starts))]
    pos = np.stack([(k & 255) - 127 + rec[:, 0] / 256, ((k >> 8) & 255) - 127 + rec[:, 1] / 256, ((k >> 16) & 255) - 127 + rec[:, 2] / 256], 1) * grid
    return d[:0x20], keys, starts, rec, pos


def write(head, keys, starts, rec, keep):
    """the file again with only the records `keep` marks (every cell kept)"""
    cell = np.repeat(np.arange(len(keys)), np.diff(starts))
    counts = np.bincount(cell[keep], minlength=len(keys))
    st = np.concatenate([[0], np.cumsum(counts)]).astype("<u4")
    return head + keys.astype("<u4").tobytes() + st.tobytes() + np.ascontiguousarray(rec[keep]).tobytes()


def _grid(game, scene):
    from .routes_b import _foliage
    sc = _foliage(game, "ResFoliageScene", scene) or {}
    return float(sc.get("GridSize") or 4.0)


def _files(game, area, setname):
    """[(romfs path, kind, scene)] of the set's foliage files of KINDS"""
    out = []
    for f in sorted(glob.glob(game.path(f"Foliage/Placement/Scene/{area}/{glob.escape(setname)}.*.flnt.zs"))):
        parts = os.path.basename(f).split(".")
        if len(parts) >= 5 and parts[2] in KINDS: out.append((os.path.relpath(f, game.path("")).replace(os.sep, "/"), parts[2], parts[1]))
    return out


_parsed = {}      # romfs path -> (data, dict id, parse(...)): the last few read (Hyrule Field's moss alone is 2 million records)


def _read(game, rel, scene):
    if rel not in _parsed:
        while len(_parsed) >= 6: _parsed.pop(next(iter(_parsed)))
        d, did = game.read(rel)
        _parsed[rel] = (d, did, parse(d, _grid(game, scene)))
    return _parsed[rel]


def _sat_on(game, setname, surfs, pos):
    """True for each of `pos` that sat on one of `surfs` (`Surf`s, or arrays of sample points) and above the ground there (the rule in the module's words)"""
    from . import terrain
    gone = np.zeros(len(pos), bool)
    surfs = [_as_surf(s) for s in surfs if s is not None and (isinstance(s, Surf) or len(s))]
    if not surfs: return gone
    lo = np.min([s.lo for s in surfs], 0) - NEAR
    hi = np.max([s.hi for s in surfs], 0) + NEAR
    cand = np.nonzero(np.all((pos >= lo) & (pos <= hi), 1))[0]
    if not len(cand): return gone
    for s in surfs:
        if not len(s.cells): continue
        mine = cand[np.all((pos[cand] >= s.lo - REACH) & (pos[cand] <= s.hi + REACH), 1)]      # (only the plants its own box can reach)
        if not len(mine): continue
        hit = mine[near(s.cells, pos[mine])]
        hit = hit[~gone[hit]]
        if not len(hit): continue
        g = terrain.heights_at(game, setname, pos[hit, 0], pos[hit, 2])      # (all at once; where the set has no ground, the piece's lowest point stands in)
        gone[hit] = pos[hit, 1] > np.where(np.isfinite(g), g, s.f0) + ABOVE      # (on the ground: kept)
    return gone


def taken(game, cat, area, setname, pieces):
    """{romfs path: (data, dict id, original size)} of the set's foliage files without the records that sat on `pieces` [(type, place where the game had
    it)], and {kind: records taken}; files with nothing taken are left out"""
    return changed(game, cat, area, setname, pieces, [])[:2]


# PLANTS THAT COME WITH A NEW PIECE (2026-11-16, Hyrule Field's mossy ruined wall Land_HrlField_FieldProp_A_02: its moss and foliage
# look right in the game, and a new copy of it should have them too). It is per area: the moss and ferns are the area's painted plants (26,050 Moss and 250
# Undergrowth4 records sit on that wall), not part of the piece. So a new piece of a type the game grew plants on takes those plants along: the records on
# the game's own placement of it that carries the most (SOURCE_TRIES of its placements looked at), carried by the same move, turn and size as the piece,
# written into the set's own foliage file of that kind (new buckets at the end, at most BUCKET records each, as the game's own files split a full cell;
# the game's files repeat a key that way 33,320 times). A record keeps its other bytes: they say how steep the surface under it is (byte 3 grows from about
# 55 on a top face to about 150 under an overhang) and no facing that could be found, so plants follow a piece turned flat (about the up axis); a piece tilted
# more than TILT against the game's own gets none. A set with no file of a kind (a dungeon room) gets none of that kind. Not seen in the game.
SOURCE_TRIES = 6
BUCKET = 256
TILT = 5.0      # degrees
_sources = {}


def _place_matrix(place):
    return rot(place.get("Rotate")), np.array([float(v) for v in (place.get("Scale") or [1.0, 1.0, 1.0])]), np.array([float(v) for v in place["Translate"]])


def level_sets(game, area):
    from . import level
    return [s["name"] for a in level.areas(game) if a["name"] == area for s in a["sets"]]


CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "plants")
CACHE_V = 1      # (raise when the rule changes: older files are then not read)


def _cache_path(t):
    return os.path.join(CACHE, "%s.v%d.npz" % (t, CACHE_V))


def _cache_load(t):
    try:
        z = np.load(_cache_path(t), allow_pickle=False)
    except (OSError, ValueError):
        return False
    if "none" in z.files: return None
    place = {k: [float(v) for v in z["place_" + k]] for k in ("Translate", "Rotate", "Scale") if "place_" + k in z.files}
    return place, {k[4:]: (z["pos_" + k[4:]], z[k]) for k in z.files if k.startswith("rec_")}


def _cache_save(t, src):
    try:
        os.makedirs(CACHE, exist_ok=True)
        arrs = {"none": np.zeros(1)} if src is None else dict(
            [("place_" + k, np.array([float(v) for v in src[0][k]])) for k in src[0]]
            + [("pos_" + k, v[0]) for k, v in src[1].items()] + [("rec_" + k, v[1]) for k, v in src[1].items()])
        tmp = _cache_path(t) + ".tmp.npz"
        np.savez_compressed(tmp, **arrs)
        os.replace(tmp, _cache_path(t))
    except OSError:
        pass


def source(game, cat, index, t):
    """(the game's place of `t` that carries the most plants, {kind: (positions in the piece's own space m x 3, records m x 12)}), or None. Kept in memory and
    on disk (CACHE: a few seconds per type the first time, the game's files never change)"""
    if t in _sources: return _sources[t]
    got = _cache_load(t)
    if got is not False:
        _sources[t] = got
        return got
    from . import build
    best, tried = None, 0
    areas = index.areas.get(t) or {}
    for area in sorted(areas, key=lambda a: -areas[a]):
        for sa in level_sets(game, area):
            if tried >= SOURCE_TRIES: break
            fs = _files(game, area, sa)
            if not fs: continue
            try: lay = build.Layout(game, area, sa)
            except Exception: continue
            for _, a in lay.actors():
                if a["Gyaml"] != t or tried >= SOURCE_TRIES or "Translate" not in a: continue
                tried += 1
                surf = surface(game, cat, t, a)
                if surf is None or not len(surf): continue
                R, sc, tr = _place_matrix(a)
                got = {}
                for rel, kind, scene in fs:
                    pz = _read(game, rel, scene)[2]
                    if pz is None: continue
                    on = _sat_on(game, sa, [surf], pz[4])
                    if on.any(): got[kind] = (((pz[4][on] - tr) @ R) / sc, pz[3][on].copy())
                n = sum(len(v[1]) for v in got.values())
                if n and (best is None or n > best[2]): best = ({k: a[k] for k in ("Translate", "Rotate", "Scale") if k in a}, got, n)
    _sources[t] = None if best is None else best[:2]
    _cache_save(t, _sources[t])
    return _sources[t]


_homes = {}


def home_source(game, cat, area, setname, actor):
    """`source` for a part of a placed Full Room (oot/roomlight.py match): the plants the game grew on that very piece in its home room, not on the
    placement of its type with the most (a Forest Temple floor's home has none, its courtyard copies are grassy: seen in testing 2026-11-24, a room set
    down under Kakariko grew grass indoors). None when it had none."""
    key = (area, setname, int(actor["Hash"]))
    if key in _homes: return _homes[key]
    t, got = str(actor.get("Gyaml", "")), {}
    surf = surface(game, cat, t, actor) if "Translate" in actor else None
    if surf is not None and len(surf):
        R, sc, tr = _place_matrix(actor)
        for rel, kind, scene in _files(game, area, setname):
            pz = _read(game, rel, scene)[2]
            if pz is None: continue
            on = _sat_on(game, setname, [surf], pz[4])
            if on.any(): got[kind] = (((pz[4][on] - tr) @ R) / sc, pz[3][on].copy())
    _homes[key] = ({k: actor[k] for k in ("Translate", "Rotate", "Scale") if k in actor}, got) if got else None
    return _homes[key]


# WHAT THE PLANTS LIE ON (the plants grown on new pieces and taken off moved ones, above). The plant files are painted once per area and never move:
# the game moves no record with an actor. So they lie only on the still world: the ground and the pieces drawn by a stand-in that never becomes an
# actor (ActorInfo IsNotTurnToActor, oot/baked.py standin: the Lost Woods trees, Hyrule Field's mossy walls). A real actor (an enemy, a pot, a
# breakable rock, a block) can walk, break or be pushed, and records "on" its model are the wall or floor round where the game placed it: the
# copied Skulltula of tests/util.py demo_doc took 621 Moss and 175 Undergrowth4 of the Bottom of the Well's wall along (2026-12-01), and every
# Moblin of the game has 1,000 to 2,000 records of its field within NEAR of its model. [files: cache/plants, 1,040 types: 465 stand-in Land_ types
# carry plants, and 25 enemies, 84 Obj_ actors, an Npc, an Animal only by what stands round them]
def bears(game, t):
    """True when the game's painted plants can lie on a piece of type `t`: it is drawn by a stand-in (the still world), not a real actor"""
    from . import baked
    return baked.standin(game, t)


def grow(src, place):
    """{kind: (world positions, records)} of a source's plants on a piece at `place`, or None when it is tilted against the game's own (TILT)"""
    R0 = rot(src[0].get("Rotate"))
    R, sc, tr = _place_matrix(place)
    up = R @ (R0.T @ np.array([0.0, 1.0, 0.0]))
    if up[1] < math.cos(math.radians(TILT)): return None
    return {k: ((lp * sc) @ R.T + tr, rec) for k, (lp, rec) in src[1].items()}


FLOOR_UNDER = 0.3      # (m: the ground's grass this far under a tunnel's inside still stands up into it)


def changed(game, cat, area, setname, pieces, grown, clear=None):
    """{romfs path: (data, dict id, original size)} of the set's foliage files without the records that sat on `pieces` [(type, place where the game had it)]
    and with `grown` [{kind: (world positions, records)}] added; {kind: records taken}; {kind: records added}. Files left as they were are left out.
    `clear`: [(centre, half sizes, axes)] boxes (the Cut Boxes, oot/cut.py): a record inside one and more than ABOVE over the ground goes too (the moss on
    what the box cut away; seen in the game 2026-11-16: the cliffs still had grass drawn on their invisible surface). A box with a fourth, true mark is
    the space inside a tunnel piece (oot/hollow.py): the ground's own grass anywhere over its outline goes as well."""
    from . import terrain
    files, seen = [], set()
    for rel, kind, scene in _files(game, area, setname):
        if kind in seen: continue      # (one file per kind: the first scene's)
        seen.add(kind)
        files.append((rel, kind, scene))
    surfs = []
    if pieces:      # (the pieces' surfaces, sampled only where the set's plants are: `Surf`)
        spans = [(got[4].min(0), got[4].max(0)) for got in (_read(game, rel, scene)[2] for rel, kind, scene in files) if got is not None and len(got[4])]
        box = (np.min([lo for lo, _ in spans], 0), np.max([hi for _, hi in spans], 0)) if spans else None
        if box is not None:
            for t, pl in pieces:
                sh = _shapes(game, cat, t, pl)
                sf = surf_of(sh, box) if sh else None
                if sf is not None: surfs.append(sf)
    out, taken_n, added_n = {}, {}, {}
    for rel, kind, scene in files:
        add = [g[kind] for g in grown if kind in g]
        if not surfs and not add and not clear: continue
        d, did, got = _read(game, rel, scene)
        if got is None: continue
        head, keys, starts, rec, pos = got
        gone = _sat_on(game, setname, surfs, pos)
        if clear and len(pos):
            inbox = np.zeros(len(pos), bool)
            floor = np.zeros(len(pos), bool)      # (over a tunnel piece's own floor, a box with a fourth mark: the ground comes down under that floor, and its grass would stand up through it)
            for c, h, ax, *mark in clear:
                c, h, ax = np.asarray(c, np.float64), np.asarray(h, np.float64), np.asarray(ax, np.float64)
                e = np.abs(ax) @ h + 1e-6      # (how far the box reaches from its centre along x and z: only the records over it are looked at; all of them
                near_ = np.nonzero((np.abs(pos[:, 0] - c[0]) <= e[0]) & (np.abs(pos[:, 2] - c[2]) <= e[2]))[0] \
                    if np.allclose(ax.T @ ax, np.eye(3), atol=1e-6) else np.arange(len(pos))      # was 28 s of a build, hundreds of boxes; axes that are not a pure turn: all)
                if not len(near_): continue
                l = (pos[near_] - c) @ ax
                inbox[near_] |= (np.abs(l) < h).all(1)
                if mark and mark[0]: floor[near_] |= (np.abs(l[:, 0]) < h[0]) & (np.abs(l[:, 2]) < h[2]) & (l[:, 1] > -h[1] - FLOOR_UNDER)
            ii = np.nonzero((inbox | floor) & ~gone)[0]
            if len(ii):      # (all at once: one plant at a time was 28 s of a build with the Great Fairy Fountain)
                g = terrain.heights_at(game, setname, pos[ii, 0], pos[ii, 2])
                rooted = np.isfinite(g) & (pos[ii, 1] <= g + ABOVE)
                gone[ii] = np.where(rooted, floor[ii], inbox[ii])      # (the ground's own grass in a Cut Box stays: the ground is not cut; over a tunnel's floor it goes)
        if not gone.any() and not add: continue
        body = write(head, keys, starts, rec, ~gone)
        n_add = 0
        if add:
            grid = _grid(game, scene)
            wp = np.concatenate([a[0] for a in add]); wr = np.concatenate([a[1] for a in add]).copy()
            q = wp / grid + 127.0
            ok = np.all((q >= 0) & (q < 256), 1)
            q, wr = q[ok], wr[ok]
            cell = np.floor(q).astype(np.int64)
            wr[:, 0:3] = np.clip(np.floor((q - cell) * 256), 0, 255).astype(np.uint8)
            k = cell[:, 0] | (cell[:, 1] << 8) | (cell[:, 2] << 16)
            order = np.argsort(k, kind="stable"); k, wr = k[order], wr[order]
            nk, nc = [], []
            uk, cnt = np.unique(k, return_counts=True)
            for key, m in zip(uk.tolist(), cnt.tolist()):
                while m > 0:
                    nk.append(key); nc.append(min(m, BUCKET)); m -= BUCKET
            body = _append(body, nk, nc, wr)
            n_add = len(wr)
        out[rel] = (body, did, len(d))
        if gone.any(): taken_n[kind] = int(gone.sum())
        if n_add: added_n[kind] = n_add
    return out, taken_n, added_n


# THE GAME'S OWN ORDER (a design decision, 2026-11-18: the files follow the game's own rules, no shortcuts; the frame rate fell facing shaped
# ground). Every one of the game's 226 version 4 files (all areas, read 2026-11-18) keeps four rules, without one exception:
#   1. the buckets stand in order of their cell: the key's low 24 bits (z, y, x from the top), then its top byte (the Undergrowth's 0..3);
#   2. no bucket is empty;
#   3. a cell with more than BUCKET records is split into buckets that are all full but its last;
#   4. a cell's buckets stand together.
# `write` (a cell left empty) and `_append` (new buckets at the end) broke all four: a flattened Hyrule Field's Turf had 83 empty buckets and 80 cells
# out of place. `in_order` puts any version 4 file into the game's order; the build runs every plant file it writes through it (oot/build.py). A file
# already in order comes back as it is, byte for byte: so do all of the game's own (tests/test_foliage_order.py).
def in_order(d):
    """the version 4 file `d` (unpacked) by the game's own rules, above; any other file as it is"""
    if len(d) < 0x24: return d
    ver, n = struct.unpack_from("<II", d, 0)
    if ver != 4 or n == 0: return d
    off = 0x20 + 4 * n
    if off + 4 * (n + 1) > len(d): return d
    keys = np.frombuffer(d, "<u4", n, 0x20).astype(np.int64)
    starts = np.frombuffer(d, "<u4", n + 1, off).astype(np.int64)
    m = int(starts[-1])
    if off + 4 * (n + 1) + 12 * m != len(d) or np.any(np.diff(starts) < 0): return d      # (another layout, e.g. Forest: left alone)
    cnt = np.diff(starts)
    rank = ((keys & 0xFFFFFF) << 8) | (keys >> 24)
    same = keys[1:] == keys[:-1]
    if (np.all(np.diff(rank) >= 0) and np.all(cnt > 0) and np.all(cnt <= BUCKET) and np.all(cnt[:-1][same] == BUCKET)): return d      # (already the game's order)
    rec = np.frombuffer(d, np.uint8, m * 12, off + 4 * (n + 1)).reshape(-1, 12)
    of = np.repeat(np.arange(n), cnt)      # (each record's bucket)
    order = np.argsort(rank[of], kind="stable")      # (records of one cell keep the order they had)
    rk = rank[of][order]
    cells, per = np.unique(rk, return_counts=True)      # (sorted: rule 1; only cells with records: rule 2)
    nb = -(-per // BUCKET)      # (buckets a cell takes: rule 3)
    key_of = (((cells >> 8) & 0xFFFFFF) | ((cells & 0xFF) << 24)).astype(np.int64)
    k2 = np.repeat(key_of, nb)
    c2 = np.full(int(nb.sum()), BUCKET, np.int64)
    last = np.cumsum(nb) - 1
    c2[last] = per - (nb - 1) * BUCKET
    head = bytearray(d[:0x20]); struct.pack_into("<I", head, 4, len(k2))
    return bytes(head) + k2.astype("<u4").tobytes() + np.concatenate([[0], np.cumsum(c2)]).astype("<u4").tobytes() + np.ascontiguousarray(rec[order]).tobytes()


def _append(d, new_keys, new_counts, new_rec):
    """a version 4 file with buckets added at the end"""
    n = struct.unpack_from("<I", d, 4)[0]
    keys = np.frombuffer(d, "<u4", n, 0x20)
    off = 0x20 + 4 * n
    starts = np.frombuffer(d, "<u4", n + 1, off)
    rec = d[off + 4 * (n + 1):]
    m = int(starts[-1])
    keys2 = np.concatenate([keys, np.array(new_keys, "<u4")])
    starts2 = np.concatenate([starts, m + np.cumsum(np.array(new_counts, np.int64))]).astype("<u4")
    head = bytearray(d[:0x20]); struct.pack_into("<I", head, 4, len(keys2))
    return bytes(head) + keys2.astype("<u4").tobytes() + starts2.tobytes() + rec + np.ascontiguousarray(new_rec, np.uint8).tobytes()

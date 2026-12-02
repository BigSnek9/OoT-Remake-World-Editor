"""YOUR OWN GROUND (a design decision, 2026-11-16: the game's own ground raised and lowered in place, not a
custom map in its stead): the level's `ground` raises and lowers an area's heightmap terrain, the game's own TerrainArc tiles.

THE LEVEL'S `ground`: {terrain scene: [[x, z, r, dh], ...]}, stamps in the scene's own metres (the editor's view less the scene's
TerrainScenePosition): each raises the ground by dh metres at (x, z) and less further out, to nothing at r (a smooth bump, `weight`). Lowering
is a negative dh. Stamps add up, in order.
A FLATTEN stamp (a design decision, 2026-11-16) has five numbers [x, z, r, k, to]: it brings the
ground at (x, z) a share k (over 0, up to 1) of the way to the height `to` (the scene's metres, as the ground's own), up or down, less further
out, nothing at r (`weight` again). A brush stroke of them levels the ground to the height where the stroke began.
A SLOPE stamp has seven numbers [x, z, r, k, to, gx, gz]: a flatten stamp whose target is a sloping surface through height `to` at (x, z), rising
gx metres a metre along x and gz along z. The editor's Smooth brush (a design decision, 2026-11-17) makes them: each step fits
such a surface to the ground under the brush and pulls the ground toward it, so bumps and pits ease out and an even slope stays as it is.
A HARD stamp (a design decision, 2026-11-17: how sharp the edge is can be set, since the game's own ground jumps up
at 90 degrees in places, not only in smooth hills) has nine numbers [x, z, r, a, to, gx, gz, hard, mode]: mode 0 raises by a metres (to,
gx, gz are 0), mode 1 brings the ground a share a of the way to the surface through `to` (a flatten when gx and gz are 0, else a slope). `hard`
(0 to 1) is how sharp its edge is: the stamp works in full out to hard x r and falls off only past that, so at 0 it is the soft bump above and at 1
a sheer step at r, as steep as the ground's own samples allow (`weight`). The four, five and seven number stamps are hard 0.

WHAT IS WRITTEN: every tile of that scene the stamps reach, at every level of detail (a coarse tile and the fine ones under it get the same
change, so the ground looks the same near and far), as a TerrainArc/<scene>/<tile>.hght of its own in the mod: the game's TARB file with
BOTH its copies of the heights changed (`_block`, `packed`), zstd again. Ground that is not there (0: no tile data, the game's holes are in
.mate) stays not there; ground lowered to 0 or under stays just above it.
THE TWO COPIES (read from the files 2026-11-16; all 2,655 .hght of the game hold it exactly): the last block is the picture the GPU draws
(f32 heights / the height scale, block-linear, oot/terrain.py). The first block (260 x 260 x 4 bytes) is the SAME 260 x 260 heights packed
for the game's own code: each sample's float bits less the sample to its left in its row (the first of a row: less 0), plus 0x78, then cut
in five planes one after the other: the lowest 4 bits (two samples a byte, the first in the high half), the next 4 bits (the same), then
bytes 1, 2 and 3 (one a sample). Until 2026-11-16 the build changed only the drawn copy, and in the game pieces of the ground were
culled into transparency, close behind Link just off screen and on the adjusted hills, and it ran badly there: the game
drew the hill but chose what to draw from the old flat ground. Not seen in the game since.
SEEN IN THE GAME (2026-11-16, a hill in Hyrule Field): the hill draws, but Link walks through it on the old floor and the grass stays on
the old floor. So two more things follow the stamps, in every set that uses the scene (child, adult, the boss rooms that share it), each at its own
TerrainScenePosition (`scene_sets`):
  THE GRASS AND PLANTS (`plants`): the set's painted plants (Foliage/Placement/Scene/<area>/<set>.<scene>.<Kind>.flnt.zs, the kinds oot/foliage.py
    reads) each store their own place; a record on the old ground (within ABOVE of it) moves up or down with it. One sitting higher, on a rock or a
    wall, stays. A record whose height cell changes moves to the bucket of its new cell (the build puts every plant file in the game's own order:
    foliage.in_order).
  THE BUSHES AND TALL PLANTS (`_shoots`, in `plants`): <set>.LowTree.flnt.zs and <set>.Ornament.flnt.zs are another kind of file (below, THE SHOOT
    FILES): each plant a record with its place as three floats. One on the old ground moves with it, by the same rule.
  THE FLOOR (`floor`, oot/phive.py): the set's baked collision, a triangle mesh made from the .hght, one file per cell: its points under the
    stamps move up and down the same way (on the first hill tried: 1,988 points, 0.24 m apart, each on the new ground). Since 2026-11-19
    the mesh is MADE AGAIN where the stamps change the ground (phive THE NEW FLOOR: in testing Link fell through the floor where Colossus cliffs had
    stood, the game's mesh having no triangles under them, and floated where its 50 m triangles could not bend; `move` stays for a cell the
    new floor cannot be written for), and the same file's height grid, the sand's surface (phive THE HEIGHT GRID: Link and bombs floated
    on it up to 11 m over the lowered sand), moves by the same change.
SEEN IN THE GAME (2026-11-16, after the floor and grass): Link walks up the hill and the grass is on it, but parts of the hill go
see-through and flicker as the camera moves. THE TILES' HEIGHT BOXES (`bounds`): the scene's .tscb keeps each tile's lowest and highest
point (`tile_bounds`), and the game skips drawing a tile whose box is out of view. A hill above the old box blinks out when the camera looks
up at it. So the build writes the .tscb again with every changed tile's box, and every coarser tile around it, widened to hold the new
ground. Never narrowed: a box a little too big only draws a little more.
NOT CHANGED: enemies' paths (the navmesh) and the baked light stay as they were. tasks/GROUND.md has the research.
"""
import glob
import os
import struct

import numpy as np

from . import terrain

MAX_STAMPS = 20000      # (per scene: a level file stays small; a long drag is ~50)
MAX_DH = 200.0          # metres, one stamp
MAX_R = 400.0
MAX_TO = 5000.0         # metres, a flatten stamp's height (the scene's own)
MAX_SLOPE = 20.0        # m a metre, a slope stamp's rise (a wall is about 20: 87 degrees)


def weight(d, r, hard=0.0):
    """the stamp's share at distance d of radius r: 1 at the middle, 0 at r and beyond, smooth both ends. `hard` (0 to 1): 1 out to hard x r, the
    fall to 0 only between there and r (at 1, a step at r)"""
    inner = hard * r
    t = np.clip((np.asarray(d, np.float64) - inner) / max(r - inner, 1e-9), 0.0, 1.0)
    t = 1.0 - t * t
    return t * t


# NO SAW TEETH (a pit in Hyrule Field, 2026-11-18, dug at Hardness 100%: every wall a zigzag in the game). Read from the game's files: a
# coarse tile's heights are every other point of the finer tile's (equal to 1 mm at all 199,692 shared points of 12 tile pairs, three sizes), and the
# build keeps that: every tile takes the stamps at its own points. So a step cannot be smoothed per tile. Seen in the game: teeth of about 2 m on
# tiles whose squares are 0.49 m: it draws a tile with a coarser mesh than its heights. Measured: with an edge two drawn squares wide the wall's
# line wanders 0.18 m instead of 1.92 m. So a hard stamp works with no more hardness than leaves its edge EDGE_SQUARES of the ground's own
# squares wide where it stands (the finest tile there): the same number for every tile, the floor, the plants and the height picture. The editor
# draws by the same rule (web/js/edit/ground.js `capped`). Not seen in the game yet.
EDGE_SQUARES = 8


def capped(game, scene, stamps):
    """the level's stamps for `scene` as tuples of floats, a hard stamp's hardness capped (above)"""
    st = [tuple(map(float, s)) for s in stamps]
    if not any(len(s) == 9 and s[7] > 0 for s in st): return st
    tiles = [(x0, z0, size) for _, x0, z0, size in terrain.scene(game, scene)[2]]
    out = []
    for s in st:
        if len(s) == 9 and s[7] > 0:
            sizes = [size for x0, z0, size in tiles if x0 <= s[0] <= x0 + size and z0 <= s[1] <= z0 + size]
            if sizes:
                most = max(0.0, 1.0 - EDGE_SQUARES * (min(sizes) / terrain.CELLS) / s[2])
                if s[7] > most: s = s[:7] + (most,) + s[8:]
        out.append(s)
    return out


def parts(s):
    """a stamp of any of the level's forms as (x, z, r, hard, mode, a, to, gx, gz): mode 0 raises by a metres, mode 1 brings the ground a share a
    of the way to the surface to + gx (X - x) + gz (Z - z). None for the cut boxes' eight-number level stamps"""
    if len(s) == 4: return (s[0], s[1], s[2], 0.0, 0, s[3], 0.0, 0.0, 0.0)
    if len(s) == 5: return (s[0], s[1], s[2], 0.0, 1, s[3], s[4], 0.0, 0.0)
    if len(s) == 7: return (s[0], s[1], s[2], 0.0, 1, s[3], s[4], s[5], s[6])
    if len(s) == 9: return (s[0], s[1], s[2], s[7], int(s[8]), s[3], s[4], s[5], s[6])
    return None


def problems(ground):
    """[{"level", "code", "message"}] for the level's `ground`"""
    out = []
    bad = lambda m: out.append({"level": "error", "code": "ground", "message": m})
    if not isinstance(ground, dict): bad("ground must be {terrain scene: [[x, z, r, dh], [x, z, r, k, to], [x, z, r, k, to, gx, gz] or [x, z, r, a, to, gx, gz, hard, mode], ...]}"); return out
    for sc, st in ground.items():
        if not isinstance(sc, str) or not sc.replace("_", "").isalnum(): bad(f"ground: {sc!r} is not a terrain scene name"); continue
        if not isinstance(st, list): bad(f"ground {sc}: a list of stamps"); continue
        if len(st) > MAX_STAMPS: bad(f"ground {sc}: {len(st)} stamps, over {MAX_STAMPS}"); continue
        for s in st:
            if not (isinstance(s, list) and len(s) in (4, 5, 7, 9) and all(isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v) for v in s)):
                bad(f"ground {sc}: a stamp is [x, z, r, dh], a flatten stamp [x, z, r, k, to], a slope stamp [x, z, r, k, to, gx, gz] or a hard stamp [x, z, r, a, to, gx, gz, hard, mode] (numbers)"); break
            x, z, r, hard, mode, a, to, gx, gz = parts(s)
            if len(s) == 9 and not (0 <= hard <= 1 and mode in (0, 1) and s[8] == mode):
                bad(f"ground {sc}: a hard stamp's hardness is 0 to 1, its mode 0 (raise) or 1 (toward a height)"); break
            if not 0 < r <= MAX_R or (mode == 0 and abs(a) > MAX_DH):
                bad(f"ground {sc}: a stamp's size is over 0 and up to {MAX_R:g} m, its height up to {MAX_DH:g} m"); break
            if mode == 1 and not (0 < a <= 1 and abs(to) <= MAX_TO):
                bad(f"ground {sc}: a flatten stamp's share is over 0 and up to 1, its height up to {MAX_TO:g} m"); break
            if not (abs(gx) <= MAX_SLOPE and abs(gz) <= MAX_SLOPE):
                bad(f"ground {sc}: a slope stamp rises at most {MAX_SLOPE:g} m a metre"); break
    return out


def _addr(cols, rows, bpp, bh):
    """the byte offsets of each sample in a block-linear image (oot/bntx.py _deswizzle's), (rows, cols * bpp)"""
    width_gobs = (cols * bpp + 63) // 64
    y = np.arange(rows, dtype=np.int64)[:, None]
    xb = (np.arange(cols, dtype=np.int64) * bpp)[None, :]
    gob = ((y // (8 * bh)) * 512 * bh * width_gobs + (xb // 64) * 512 * bh + ((y % (8 * bh)) // 8) * 512)
    xo, yo = xb % 64, y % 8
    addr = gob + (xo // 32) * 256 + (yo // 4) * 128 + ((xo % 32) // 16) * 64 + ((yo % 4) // 2) * 32 + (yo % 2) * 16 + (xo % 16)
    return (addr[..., None] + np.arange(bpp)).reshape(rows, cols * bpp)


_ADDR = None


def _heights(block):
    """a .hght height block's 260 x 260 f32 (height / the scale)"""
    return np.frombuffer(terrain._deswizzle(block, terrain.N, terrain.N, 4, 16), "<f4").reshape(terrain.N, terrain.N).copy()


def _block(block, H):
    """the height block with H (260 x 260 f32) written back in, its padding as the game's"""
    global _ADDR
    if _ADDR is None: _ADDR = _addr(terrain.N, terrain.N, 4, 16)
    out = np.frombuffer(block, np.uint8).copy()
    out[_ADDR.ravel()] = np.frombuffer(H.astype("<f4").tobytes(), np.uint8)
    return out.tobytes()


def packed(H):
    """the .hght's first block for heights H (260 x 260 f32, as `_heights` gives them): the module's words, THE TWO COPIES"""
    U = np.ascontiguousarray(H, "<f4").view("<u4").reshape(terrain.N, terrain.N)
    v = U.copy()
    v[:, 1:] -= U[:, :-1]
    v = (v + np.uint32(0x78)).ravel()
    lo, hi = (v & 15).astype(np.uint8), ((v >> 4) & 15).astype(np.uint8)
    return b"".join([((lo[0::2] << 4) | lo[1::2]).tobytes(), ((hi[0::2] << 4) | hi[1::2]).tobytes(),
                     ((v >> 8) & 255).astype(np.uint8).tobytes(), ((v >> 16) & 255).astype(np.uint8).tobytes(), (v >> 24).astype(np.uint8).tobytes()])


def unpacked(b):
    """the heights (260 x 260 f32) a .hght's first block holds: `packed` backwards"""
    n = terrain.N * terrain.N
    a = np.frombuffer(b, np.uint8)
    nib = np.empty(2 * n, np.uint32)
    nib[0::2], nib[1::2] = a[:n] >> 4, a[:n] & 15
    v = nib[:n] | (nib[n:] << 4) | (a[n:2 * n].astype(np.uint32) << 8) | (a[2 * n:3 * n].astype(np.uint32) << 16) | (a[3 * n:].astype(np.uint32) << 24)
    v = (v - np.uint32(0x78)).reshape(terrain.N, terrain.N)
    return np.cumsum(v, axis=1, dtype=np.uint32).view("<f4")


def _blocks_at(d):
    """[(offset, size)] of the TARB payload's blocks, as terrain._blocks reads them"""
    out = []
    for at in (0x1C, 0x24, 0x2C):
        off, size = struct.unpack_from("<II", d, at)
        if size: out.append((at + off, size))
    return out


def tarb(orig, payload):
    """a TARB file as the game's `orig`, holding `payload` (zstd again)"""
    from compression import zstd
    hs = struct.unpack_from("<H", orig, 0x0A)[0]
    z = zstd.compress(payload, level=9)
    head = bytearray(orig[:hs])
    struct.pack_into("<II", head, 0x0C, len(payload), len(z))
    return bytes(head) + z


LEVEL_EDGE = 0.5      # (m: how far outside a levelled rectangle the ground comes back to its own height)


def level(x, z, half_x, half_z, yaw, to):
    """a LEVEL stamp (the Cut Boxes, oot/cut.py; 2026-11-16: a box through a hill should go right through): the ground inside a rectangle
    (centre x z, half sizes, turned yaw about up; the scene's metres) is brought DOWN to the height `to` where it stands higher; ground at or under
    `to` stays. A stamp of eight numbers: the first four are a plain stamp's (x, z, the radius that holds it, 0), so every reach test reads both."""
    return (float(x), float(z), float(np.hypot(half_x, half_z) + LEVEL_EDGE), 0.0, float(half_x), float(half_z), float(yaw), float(to))


def delta(stamps, X, Z, old=None):
    """the stamps' change in metres at points (X, Z) (arrays of one shape). `old`: the ground's own height at those points (the same shape, nan where
    there is none), which a LEVEL or FLATTEN stamp needs (or a function (X, Z) -> that, asked only when such a stamp reaches the points); without it
    they change nothing. Stamps add up in order: a level or flatten stamp levels what the stamps before it left."""
    X, Z = np.asarray(X, np.float64), np.asarray(Z, np.float64)
    D = np.zeros(X.shape, np.float64)
    if not D.size: return D
    x0, x1, z0, z1 = X.min(), X.max(), Z.min(), Z.max()
    for s in stamps:      # (a stamp whose circle misses the points' box adds exactly 0: skipped. The floor asks per small mesh section, 8,000 times on the test hills)
        x, z, r = s[0], s[1], s[2]
        if x + r <= x0 or x - r >= x1 or z + r <= z0 or z - r >= z1: continue
        p = parts(s)
        if p is not None and p[4] == 0:      # RAISE (or lower): a metres at the middle
            D += p[5] * weight(np.hypot(X - x, Z - z), r, p[3])
        elif p is not None:      # FLATTEN: a share a of the way to the height `to`, up or down; SLOPE: to a surface through it, rising gx a metre in x, gz in z
            if old is None: continue
            if callable(old): old = old(X, Z)
            cur = np.asarray(old, np.float64) + D
            goal = p[6] + p[7] * (X - x) + p[8] * (Z - z)
            D += np.where(np.isfinite(cur), p[5] * weight(np.hypot(X - x, Z - z), r, p[3]) * (goal - cur), 0.0)
        elif old is not None:
            if callable(old): old = old(X, Z)      # (asked only now: of the floor's 8,000 small mesh sections, a handful lie under a level stamp)
            hx, hz, yaw, to = s[4], s[5], s[6], s[7]
            c, sn = np.cos(yaw), np.sin(yaw)
            u, v = (X - x) * c - (Z - z) * sn, (X - x) * sn + (Z - z) * c      # (in the rectangle's own frame)
            out = np.maximum(np.maximum(np.abs(u) - hx, np.abs(v) - hz), 0.0)
            w = np.clip(1.0 - out / LEVEL_EDGE, 0.0, 1.0)
            cur = np.asarray(old, np.float64) + D
            D += np.where(np.isfinite(cur), w * np.minimum(0.0, to - cur), 0.0)
    return D


# ---------------------------------------------------------------------------------------------------------------- the sets that use a scene
_SETS = {}


def scene_sets(game, scene):
    """[(set name, area folder, TerrainScenePosition (x, y, z))] of every set whose GameBancParam (or a parent's) names this terrain scene"""
    key = (id(game), scene)
    if key in _SETS: return _SETS[key]
    from . import byml
    out = []
    for f in sorted(glob.glob(game.path("Banc/GameBancParam/*.game__banc__GameBancParam.bgyml"))):
        s = os.path.basename(f).split(".")[0]
        t = terrain_of(game, s)
        if t and t[0] == scene:
            area = _area_of(game, s)
            if area: out.append((s, area, t[1]))
    _SETS[key] = out
    return out


def terrain_of(game, s):
    """(the terrain scene, its TerrainScenePosition (x, y, z)) a set's GameBancParam (or a parent's) names, or None"""
    from . import byml
    path, pos = f"Banc/GameBancParam/{s}.game__banc__GameBancParam.bgyml", None
    for _ in range(8):
        if not os.path.exists(game.path(path)): break
        p = byml.read(game.read(path)[0])[1]
        if pos is None and p.get("TerrainScenePosition"): pos = p["TerrainScenePosition"]
        if p.get("TerrainSceneName"): return p["TerrainSceneName"], tuple(float((pos or {}).get(k, 0.0)) for k in "XYZ")
        if not p.get("$parent"): break
        path = p["$parent"].replace("Work/", "", 1).replace(".gyml", ".bgyml")
    return None


def _area_of(game, s):
    """the area folder a set's layout lives in (Banc/<area>/<set>_Static...), or None"""
    for f in glob.glob(game.path(f"Banc/*/{glob.escape(s)}_Static.bcett.byml.zs")):
        return os.path.basename(os.path.dirname(f))
    return None


_OLD = {}          # (the game's own files never change while the editor runs: a scene's tile list, and its tiles' heights, read once)
_OLD_TILES = 128   # (tiles' heights kept at most: 264 KB each)


def _old_scene(game, scene):
    """terrain.scene, kept (a reported bug, 2026-11-17: Play got stuck: a level with the Great Fairy Fountain asked old_ground 1,108 times, and each
    read the scene's .tscb again and decoded its tiles from the files again, 5,414 tiles: 52 s of a 3-minute build)"""
    k = ("scene", game.path(f"TerrainArc/{scene}.tscb"))
    if k not in _OLD: _OLD[k] = terrain.scene(game, scene)
    return _OLD[k]


def _old_heights(game, scene, tname, hscale):
    """a game tile's heights (257 x 257 f64 metres), as terrain._tile_maps reads them (its materials are not needed here), kept"""
    k = ("tile", game.path(f"TerrainArc/{scene}/{tname}.hght"), hscale)
    H = _OLD.pop(k, None)
    if H is None:
        with open(k[1], "rb") as f: raw = f.read()
        H = np.frombuffer(terrain._image(terrain._blocks(terrain._tarb(raw))[-1], 4), "<f4").reshape(terrain.N, terrain.N)
        H = (H[terrain.BORDER:terrain.BORDER + terrain.CELLS + 1, terrain.BORDER:terrain.BORDER + terrain.CELLS + 1] * hscale).astype("<f4").astype(np.float64)
        H.flags.writeable = False
        tiles = [key for key in list(_OLD) if key[0] == "tile"]      # (a copy, and pop: another thread may read the ground meanwhile)
        for old in tiles[:max(0, len(tiles) - _OLD_TILES + 1)]: _OLD.pop(old, None)      # (the oldest first: a dict keeps its order)
    _OLD[k] = H      # (put back last: the most recently used)
    return H


def old_paint(game, scene, X, Z):
    """the game's own terrain paint at scene points (X, Z): ((p, 4) material indices, (p, 4) weights), the finest tile with paint there, its
    nearest sample; weights 0 where none (terrain.py .mate)"""
    hscale, _, tiles = _old_scene(game, scene)
    X, Z = np.asarray(X, np.float64), np.asarray(Z, np.float64)
    ids, wts = np.full((len(X), 4), 127, np.uint8), np.zeros((len(X), 4), np.uint8)
    best = np.full(X.shape, np.inf)
    if not len(X): return ids, wts
    lo, hi = (X.min(), Z.min()), (X.max(), Z.max())
    for tname, x0, z0, size in sorted(tiles, key=lambda t: -t[3]):
        if x0 > hi[0] or z0 > hi[1] or x0 + size < lo[0] or z0 + size < lo[1]: continue
        inside = (X >= x0) & (X < x0 + size) & (Z >= z0) & (Z < z0 + size) & (size <= best)
        if not inside.any(): continue
        M = _old_mate(game, scene, tname)
        if M is None: continue
        r = np.minimum(np.round((Z[inside] - z0) / size * terrain.CELLS).astype(np.int64), terrain.CELLS)
        c = np.minimum(np.round((X[inside] - x0) / size * terrain.CELLS).astype(np.int64), terrain.CELLS)
        ids[inside], wts[inside] = M[r, c, :4], M[r, c, 4:]
        best[inside] = size
    return ids, wts


def _old_mate(game, scene, tname):
    """a game tile's paint (257 x 257 x 8 u8: 4 material indices, 4 weights), or None, kept as `_old_heights`"""
    k = ("mate", game.path(f"TerrainArc/{scene}/{tname}.mate"))
    if k in _OLD:
        M = _OLD.pop(k)
    elif not os.path.exists(k[1]):
        M = None
    else:
        with open(k[1], "rb") as f: b = terrain._blocks(terrain._tarb(f.read()))[-1]
        M = np.concatenate([terrain._image(b, 4, layer).reshape(terrain.N, terrain.N, 4) for layer in range(2)], 2)
        M = M[terrain.BORDER:terrain.BORDER + terrain.CELLS + 1, terrain.BORDER:terrain.BORDER + terrain.CELLS + 1].copy()
        M.flags.writeable = False
        tiles = [key for key in _OLD if key[0] == "mate"]
        for old in tiles[:max(0, len(tiles) - _OLD_TILES + 1)]: del _OLD[old]
    _OLD[k] = M
    return M


def old_ground(game, scene, X, Z):
    """the game's own ground height (m) at scene points (X, Z) (1-d arrays): the finest tile with ground there, bilinear; nan where none"""
    hscale, _, tiles = _old_scene(game, scene)
    X, Z = np.asarray(X, np.float64), np.asarray(Z, np.float64)
    out = np.full(X.shape, np.nan)
    best = np.full(X.shape, np.inf)
    if not len(X): return out
    lo, hi = (X.min(), Z.min()), (X.max(), Z.max())
    for tname, x0, z0, size in sorted(tiles, key=lambda t: -t[3]):
        if x0 > hi[0] or z0 > hi[1] or x0 + size < lo[0] or z0 + size < lo[1]: continue
        inside = (X >= x0) & (X < x0 + size) & (Z >= z0) & (Z < z0 + size) & (size <= best)
        if not inside.any(): continue
        H = _old_heights(game, scene, tname, hscale)
        fx, fz = (X[inside] - x0) / size * terrain.CELLS, (Z[inside] - z0) / size * terrain.CELLS
        c, r = np.minimum(fx.astype(int), terrain.CELLS - 1), np.minimum(fz.astype(int), terrain.CELLS - 1)
        tx, tz = fx - c, fz - r
        h = H[r, c] * (1 - tx) * (1 - tz) + H[r, c + 1] * tx * (1 - tz) + H[r + 1, c] * (1 - tx) * tz + H[r + 1, c + 1] * tx * tz
        ok = np.minimum.reduce([H[r, c], H[r, c + 1], H[r + 1, c], H[r + 1, c + 1]]) > 0
        idx = np.nonzero(inside)[0][ok]
        out[idx] = h[ok]
        best[idx] = size
    return out


def old_grid(game, scene, xs, zs):
    """old_ground on a grid: columns at scene x `xs`, rows at z `zs` (1-d) -> (len(zs), len(xs)), the same numbers bit for bit. old_ground
    tests every point against every tile (a ground-light tile's 783 x 783 grid: 0.3 s); here each tile works only on the grid's part
    inside it, finest first, and a tile whose part is all found already is passed. The finest tile with ground at a point gives it, as there
    (old_ground lets each finer tile overwrite; equal sizes never overlap, and if two did, the one later in the list would win in both)"""
    hscale, _, tiles = _old_scene(game, scene)
    xs, zs = np.asarray(xs, np.float64).ravel(), np.asarray(zs, np.float64).ravel()
    out = np.full((len(zs), len(xs)), np.nan)
    if not len(xs) or not len(zs): return out
    done = np.zeros(out.shape, bool)
    for tname, x0, z0, size in reversed(sorted(tiles, key=lambda t: -t[3])):
        ci = np.nonzero((xs >= x0) & (xs < x0 + size))[0]
        if not len(ci): continue
        ri = np.nonzero((zs >= z0) & (zs < z0 + size))[0]
        if not len(ri): continue
        sub = np.ix_(ri, ci)
        todo = ~done[sub]
        if not todo.any(): continue
        H = _old_heights(game, scene, tname, hscale)
        fx, fz = (xs[ci] - x0) / size * terrain.CELLS, (zs[ri] - z0) / size * terrain.CELLS
        c, r = np.minimum(fx.astype(int), terrain.CELLS - 1), np.minimum(fz.astype(int), terrain.CELLS - 1)
        tx, tz = (fx - c)[None, :], (fz - r)[:, None]
        r, c = r[:, None], c[None, :]
        a, b, cc, d = H[r, c], H[r, c + 1], H[r + 1, c], H[r + 1, c + 1]
        h = a * (1 - tx) * (1 - tz) + b * tx * (1 - tz) + cc * (1 - tx) * tz + d * tx * tz
        ok = todo & (np.minimum(np.minimum(a, b), np.minimum(cc, d)) > 0)
        o = out[sub]; o[ok] = h[ok]; out[sub] = o
        dn = done[sub]; dn |= ok; done[sub] = dn
    return out


# THE FRAME-RATE TEST SWITCH (2026-11-18, for finding what in a ground edit makes the game slow): runs\ground_test.on (not in git), each
# word in it leaves that part out of a build: "plants" (the painted plants stay where the game had them), "floor" (the baked collision stays),
# "picture" (the height picture stays). Read at every build, so no restart. Only for testing: the ground and what is on it disagree.
TEST_SWITCH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs", "ground_test.on")


def left_out(part):
    try:
        return part in open(TEST_SWITCH, encoding="utf-8", errors="replace").read().lower().split()
    except OSError:
        return False


ABOVE = 0.3      # m over the old ground: a plant higher than that sits on something (a rock, a wall) and stays put (as oot/foliage.py ABOVE)


def plants(game, ground, have=None):
    """{romfs path: (data, dict id, original size)} of the painted plant files the level's ground moves, and {set: records moved}. `have`: files the
    build already changed ({path: (data, dict id, original size)}: the plants taken off moved scenery), changed on top of"""
    from . import foliage
    have = have or {}
    out, counts = {}, {}
    if left_out("plants"): return out, counts      # (the frame-rate test switch, above)
    for scene, stamps in sorted((ground or {}).items()):
        if not stamps: continue
        st = capped(game, scene, stamps)
        reach = (min(s[0] - s[2] for s in st), min(s[1] - s[2] for s in st), max(s[0] + s[2] for s in st), max(s[1] + s[2] for s in st))
        for setname, area, pos in scene_sets(game, scene):
            n = 0
            for rel, kind, fscene in foliage._files(game, area, setname):
                if rel in out: d, did, orig = out[rel]
                elif rel in have: d, did, orig = have[rel]
                else:
                    d, did = game.read(rel)
                    orig = len(d)
                grid = foliage._grid(game, fscene)
                got = foliage.parse(d, grid)
                if got is None: continue
                head, keys, starts, rec, P = got
                sx, sz = P[:, 0] - pos[0], P[:, 2] - pos[2]
                near = np.nonzero((sx > reach[0]) & (sx < reach[2]) & (sz > reach[1]) & (sz < reach[3]))[0]
                if not len(near): continue
                D = delta(st, sx[near], sz[near], old=lambda A, B: old_ground(game, scene, A, B))
                moving = np.abs(D) > 0.005
                near, D = near[moving], D[moving]
                if not len(near): continue
                g0 = old_ground(game, scene, sx[near], sz[near]) + pos[1]
                on = np.isfinite(g0) & (P[near, 1] <= g0 + ABOVE)      # (on the old ground: it moves; higher, on something: it stays)
                near, D = near[on], D[on]
                if not len(near): continue
                rec = rec.copy()
                y = P[near, 1] + D
                q = y / grid + 127.0
                cell = np.floor(q).astype(np.int64)
                ok = (cell >= 0) & (cell < 256)
                near, q, cell = near[ok], q[ok], cell[ok]
                byte = np.clip(np.floor((q - cell) * 256), 0, 255).astype(np.uint8)
                kcell = np.repeat(np.arange(len(keys)), np.diff(starts))
                same = cell == ((keys[kcell[near]] >> 8) & 255)
                rec[near[same], 1] = byte[same]
                keep = np.ones(len(rec), bool)
                body = None
                go = near[~same]
                if len(go):
                    keep[go] = False
                    moved = rec[go].copy()
                    moved[:, 1] = byte[~same]
                    k = (keys[kcell[go]] & 0xFF00FF) | (cell[~same] << 8)
                    order = np.argsort(k, kind="stable")
                    k, moved = k[order], moved[order]
                    nk, nc = [], []
                    uk, cnt = np.unique(k, return_counts=True)
                    for key, m in zip(uk.tolist(), cnt.tolist()):
                        while m > 0:
                            nk.append(key); nc.append(min(m, foliage.BUCKET)); m -= foliage.BUCKET
                    body = foliage._append(foliage.write(head, keys, starts, rec, keep), nk, nc, moved)
                else:
                    body = foliage.write(head, keys, starts, rec, keep)
                out[rel] = (body, did, orig)
                n += len(near)
            n += _shoots(game, scene, st, reach, setname, area, pos, have, out)
            if n: counts[setname] = n
    return out, counts


# THE SHOOT FILES (seen in the game 2026-11-18, in a pit dug in Hyrule Field: some plants floated instead of following the ground: the tall wheat,
# Land_Hyrule_Plant_A_03, 862 of the 936 Ornament plants standing in that pit). Foliage/Placement/Scene/<area>/<set>.LowTree.flnt.zs and
# <set>.Ornament.flnt.zs, read from the files 2026-11-18 (all 35 and 37 of the game fit):
#   +0x00 u32 kinds, u32 plants, u32 2, u32 0, u32 A, u32 B, 8 bytes of 0
#   +0x20 the kinds: 256 bytes each, a length byte and a path (Work/Foliage/ResShootBranch/<model>... for LowTree, ResShootLeaf for Ornament)
#   then the plants, 64 bytes each: f32 x, y, z (the world's metres), f32 size, the facing, word 12's low 16 bits the kind's index
#   then a u32 for each plant (where its own data starts, rising), A bytes and B u32s of that data (per plant: its light, by the look of it).
# A plant's height is the one float: it is found nowhere else in the file, and the plants stand in no order that its height is part of. So a
# plant on the old ground (within ABOVE of it) has that float moved with the ground, as the painted plants are; one on a tree or a rock stays.
# Not known: what the data after the plants holds exactly (it is left as it is: the plant keeps the light of where it stood).
SHOOTS = ("LowTree", "Ornament")
SHOOT = 64      # bytes a plant


def shoot_layout(d):
    """(where the plants start, how many) of a LowTree or Ornament file `d`, or None when it is not laid out as THE SHOOT FILES say"""
    if len(d) < 0x20: return None
    kinds, n, two, zero, a, b = struct.unpack_from("<6I", d, 0)
    at = 0x20 + 256 * kinds
    if two != 2 or zero != 0 or at + n * (SHOOT + 4) + a + 4 * b != len(d): return None
    return at, n


def _shoots(game, scene, st, reach, setname, area, pos, have, out):
    """the set's LowTree and Ornament plants on the old ground under the stamps `st`, moved with it: their files into `out`; how many moved"""
    moved = 0
    for kind in SHOOTS:
        rel = f"Foliage/Placement/Scene/{area}/{setname}.{kind}.flnt.zs"
        if rel in out: d, did, orig = out[rel]
        elif rel in have: d, did, orig = have[rel]
        elif os.path.exists(game.path(rel)):
            d, did = game.read(rel)
            orig = len(d)
        else: continue
        lay = shoot_layout(d)
        if lay is None or not lay[1]: continue
        at, n = lay
        P = np.frombuffer(d, "<f4", n * (SHOOT // 4), at).reshape(n, SHOOT // 4)[:, 0:3].astype(np.float64)
        sx, sz = P[:, 0] - pos[0], P[:, 2] - pos[2]
        near = np.nonzero((sx > reach[0]) & (sx < reach[2]) & (sz > reach[1]) & (sz < reach[3]))[0]
        if not len(near): continue
        D = delta(st, sx[near], sz[near], old=lambda A, B: old_ground(game, scene, A, B))
        moving = np.abs(D) > 0.005
        near, D = near[moving], D[moving]
        if not len(near): continue
        g0 = old_ground(game, scene, sx[near], sz[near]) + pos[1]
        on = np.isfinite(g0) & (P[near, 1] <= g0 + ABOVE)      # (on the old ground: it moves; higher, on a tree or a rock: it stays)
        near, D = near[on], D[on]
        if not len(near): continue
        body = bytearray(d)
        y = np.frombuffer(body, "<f4", n * (SHOOT // 4), at).reshape(n, SHOOT // 4)      # (a view of `body`: written in place)
        y[near, 1] = (P[near, 1] + D).astype("<f4")
        out[rel] = (bytes(body), did, orig)
        moved += len(near)
    return moved


# ---------------------------------------------------------------------------------------------------------------- what hangs on the ground
# THE GAME'S HIDDEN PIECES FOLLOW THE GROUND (a reported bug, 2026-11-18, on ground lowered in Hyrule Field: on flat ground, for no visible
# reason, Link dropped dead and voided out). What it was: each of the field's hidden grottos has a void-out box in its shaft (an `Area`
# on the logic Gimmick_AreaContact_FallDown, 1 x 0.1 x 1 m, 4.6 m under the ground; a second for things that fall in, 7.2 m under). The grotto at
# (179.8, 190.5): the level's ground went from 156.3 m to 151.0 m, and the box, left at 151.8 m, stood 0.8 m OVER the new ground: Link walked
# into it. The plants and the floor went down with the ground; the game's pieces did not.
# So the game's own pieces that have nothing to see and no body in the area's bake (areas and their triggers, anchors, arrival points, effect
# spots) and stand on the old ground or under it are moved by what the ground under them moved, as the plants are. Left where they are, for now:
# pieces with a model (rocks, trees, a grotto's lid: the build would have to take their baked collision along, oot/baked.py), the invisible walls
# (baked too), a box wider than FOLLOW_WIDE (weather, culling, a place's name: an area of its own, not a thing on the ground), a piece higher
# than FOLLOW_OVER over the ground (it stands on something), and a piece the level itself moves or deletes.
FOLLOW_UNDER = 12.0     # m under the old ground: a hidden hole's boxes are 4.6 and 7.2 m down
FOLLOW_OVER = 2.5       # m over it: arrival points and anchors float up to 2.3 m over the ground they belong to
FOLLOW_WIDE = 12.0      # m across


def follow(game, cat, ground, own=()):
    """[{"set": "<area>/<set>", "hash", "type", "translate": [x, y, z] (where it goes), "by": metres}] of the game's hidden pieces the level's
    ground takes along (above). `own`: (set id, hash) pairs the level's own changes move or delete: left to them"""
    from . import byml, baked, markers
    out = []
    for scene, stamps in sorted((ground or {}).items()):
        if not stamps: continue
        st = capped(game, scene, stamps)
        reach = (min(s[0] - s[2] for s in st), min(s[1] - s[2] for s in st), max(s[0] + s[2] for s in st), max(s[1] + s[2] for s in st))
        for setname, area, pos in scene_sets(game, scene):
            sid = f"{area}/{setname}"
            cand = []
            for which in ("Static", "Dynamic"):
                rel = f"Banc/{area}/{setname}_{which}.bcett.byml.zs"
                if not os.path.exists(game.path(rel)): continue
                for a in byml.read(game.read(rel)[0])[1].get("Actors") or []:
                    if "Hash" not in a or "Translate" not in a: continue
                    t, h = str(a.get("Gyaml", "")), int(a["Hash"])
                    if (sid, h) in own or cat.model.get(t) or markers.kind(t) == "airwall": continue
                    sc = a.get("Scale") or [1.0, 1.0, 1.0]
                    if max(abs(float(sc[0])), abs(float(sc[2]))) > FOLLOW_WIDE: continue
                    x, y, z = (float(v) for v in a["Translate"])
                    if not (reach[0] < x - pos[0] < reach[2] and reach[1] < z - pos[2] < reach[3]): continue
                    cand.append((h, t, x, y, z))
            if not cand: continue
            SX, SZ = np.array([c[2] - pos[0] for c in cand]), np.array([c[4] - pos[2] for c in cand])
            g0 = old_ground(game, scene, SX, SZ)
            D = delta(st, SX, SZ, old=g0)
            for (h, t, x, y, z), g, d in zip(cand, g0, D):
                if not np.isfinite(g) or abs(d) <= 0.05: continue
                if not -FOLLOW_UNDER <= y - (g + pos[1]) <= FOLLOW_OVER: continue
                if baked.has_body(game, area, setname, h): continue
                out.append({"set": sid, "hash": h, "type": t, "translate": [x, round(y + float(d), 4), z], "by": float(d)})
    return out


# ---------------------------------------------------------------------------------------------------------------- the floor
_GRID = {}


def _cells(game, area, setname):
    """{(X, Z): romfs path} of a set's baked collision cells, and the grid (origin x, origin z, cell size) or None"""
    key = (id(game), area, setname)
    if key in _GRID: return _GRID[key]
    import re
    from . import phive
    cells = {}
    for f in glob.glob(game.path(f"Phive/StaticCompoundBody/{area}/{glob.escape(setname)}_X*_Z*.*.bphsc.zs")):
        m = re.fullmatch(re.escape(setname) + r"_X(\d+)_Z(\d+)\..*\.bphsc\.zs", os.path.basename(f))
        if m: cells[(int(m.group(1)), int(m.group(2)))] = os.path.relpath(f, game.path("")).replace(os.sep, "/")
    grid = None
    if len(cells) >= 2:      # (the grid from the first and last cells' own positions: Hyrule Field -2000 + 250 n, Kokiri Forest -500 + 250 n)
        a, b = min(cells), max(cells)
        pa, pb = phive.shapes(game.read(cells[a])[0]), phive.shapes(game.read(cells[b])[0])
        if pa and pb and a[0] != b[0] and a[1] != b[1]:
            size = (pb[0][1][0] - pa[0][1][0]) / (b[0] - a[0])
            if size > 0 and abs((pb[0][1][2] - pa[0][1][2]) / (b[1] - a[1]) - size) < 1e-3:
                grid = (pa[0][1][0] - size * a[0], pa[0][1][2] - size * a[1], size)
    _GRID[key] = (cells, grid)
    return _GRID[key]


def floor(game, ground):
    """[{path, data (unpacked), dict_id, original_size}] of the sets' baked collision cells the level's ground moves, and
    {set: [cells, points moved, points stopped short, height grid samples moved, new floor quads, squares filled the game left open,
    cells left to `move`]} (oot/phive.py)"""
    from . import phive
    out, counts = [], {}
    if left_out("floor"): return out, counts      # (the frame-rate test switch, above)
    for scene, stamps in sorted((ground or {}).items()):
        if not stamps: continue
        st = capped(game, scene, stamps)
        lo_x, hi_x = min(s[0] - s[2] for s in st), max(s[0] + s[2] for s in st)
        lo_z, hi_z = min(s[1] - s[2] for s in st), max(s[1] + s[2] for s in st)
        todo, ways = {}, {}      # (cell -> its file in each set; set place -> its height and change)
        for setname, area, pos in scene_sets(game, scene):
            cells, grid = _cells(game, area, setname)
            counts.setdefault(setname, [0, 0, 0, 0, 0, 0, 0])
            for (X, Z), rel in sorted(cells.items()):
                if grid is not None:
                    x0, z0 = grid[0] + grid[2] * X - pos[0], grid[1] + grid[2] * Z - pos[2]
                    if x0 > hi_x or z0 > hi_z or x0 + grid[2] < lo_x or z0 + grid[2] < lo_z: continue
                todo.setdefault((X, Z), []).append((setname, tuple(pos), rel))
                if tuple(pos) not in ways: ways[tuple(pos)] = _floor_ways(game, scene, st, pos)
        for xz in sorted(todo):
            memo = {}      # (a child cell and its adult one hold the same ground mesh and grid: made once, let go after the cell)
            for setname, pos, rel in todo[xz]:
                height, change, paint = ways[pos]
                mine, c = memo.setdefault(pos, {}), counts[setname]
                d, did = game.read(rel)
                try: new, info = phive.remake(d, height, change, mine, paint)
                except (ValueError, KeyError, IndexError, struct.error): new, info = None, None; c[6] += 1
                if new is not None:
                    buf, moved, short = bytearray(new), info["quads"], 0
                    c[4] += info["quads"]; c[5] += info["holes"]
                else:
                    buf = bytearray(d)
                    moved, short = phive.move(buf, change)
                samples, _top = phive.move_grid(buf, change, mine)      # (a grid is 0 to 800 m over the cell's bottom: no ground reaches its ends)
                if not moved and not samples: continue
                out.append({"path": rel, "data": bytes(buf), "dict_id": did, "original_size": len(d)})
                c[0] += 1; c[1] += moved if new is None else 0; c[2] += short; c[3] += samples
    return out, {k: c for k, c in counts.items() if c[0]}


def _floor_ways(game, scene, st, pos):
    """(height, change, paint) of a set placed at `pos`, at absolute x, z, as phive.remake, move and move_grid ask"""
    oldf = lambda X, Z: old_ground(game, scene, np.ravel(X), np.ravel(Z)).reshape(np.shape(X))
    change = lambda A, B: delta(st, A - pos[0], B - pos[2], old=oldf)

    def height(A, B, both=False):
        X, Z = A - pos[0], B - pos[2]
        g = oldf(X, Z)
        dy = delta(st, X, Z, old=g)
        return (g + dy + pos[1], dy) if both else g + dy + pos[1]
    return height, change, lambda A, B: old_paint(game, scene, A - pos[0], B - pos[2])


# ---------------------------------------------------------------------------------------------------------------- the tiles' height boxes
def tile_bounds(d):
    """{tile name: (offset of its lowest point f32, lowest, highest)} from a .tscb's bytes, heights / the height scale. Read from the files
    2026-11-16: a tile (terrain.py) has at +0x20 u32 its file count and at +0x64 -> an array of -> one 0x40-byte record per file; the height
    file's record (u32 0 at +0x00) holds f32 lowest at +0x20 and highest at +0x24, over the tile's 257 x 257 samples and every finer tile in it
    (holes, 0, count). The game's own are rounded: 209 of Hyrule Field's 216 hold their tile, the rest miss by under 4 cm"""
    u = lambda o: struct.unpack_from("<I", d, o)[0]
    rel = lambda o: o + u(o)
    out = {}
    for i in range(u(0x38)):
        a = rel(rel(0x78) + 4 * i)
        n = rel(a + 0x60)
        tname = d[n:d.index(b"\0", n)].decode()
        arr = rel(a + 0x64)
        for k in range(u(a + 0x20)):
            r = rel(arr + 4 * k)
            if u(r) == 0:
                out[tname] = (r + 0x20,) + struct.unpack_from("<2f", d, r + 0x20)
                break
    return out


def bounds(game, name, changed):
    """the scene's .tscb bytes with every tile's height box widened to hold `changed` {tile name: (x0, z0, size, lowest, highest)} (the new
    heights / the height scale): a tile's own, and every coarser tile it lies in. None when nothing widens"""
    d = bytearray(open(game.path(f"TerrainArc/{name}.tscb"), "rb").read())
    tb = tile_bounds(d)
    _, _, tiles = terrain.scene(game, name)
    widened = 0
    for tname, x0, z0, size in tiles:
        if tname not in tb: continue
        at, lo, hi = tb[tname]
        inside = [c for c in changed.values() if x0 <= c[0] and z0 <= c[1] and c[0] + c[2] <= x0 + size and c[1] + c[2] <= z0 + size]
        if not inside: continue
        nlo = min([lo] + [float(np.nextafter(np.float32(c[3]), np.float32(-1))) for c in inside])
        nhi = max([hi] + [float(np.nextafter(np.float32(c[4]), np.float32(2))) for c in inside])
        if (nlo, nhi) == (lo, hi): continue
        struct.pack_into("<2f", d, at, max(nlo, 0.0), nhi)
        widened += 1
    return bytes(d) if widened else None


# ---------------------------------------------------------------------------------------------------------------- the area's height picture
# THE HEIGHT PICTURE (a reported bug, 2026-11-17: the frame rate fell sharply where the ground was shaped; seen in the game with the graphics layer's own
# counts: a GPU-driven path of three draws, nearly idle over the game's own field (7 pixels a frame), took 8 to 16 ms a frame facing edited ground and
# drew nothing anyone could see; with those draws left out the game ran at 240 fps and looked the same). Each set's GameBancParam HeightMapParam names
# a texture, Tex/<FtxbName>.bntx.zs: a box (BoundingBoxMin/Max) seen from above at SizePerTexel metres a texel, 8 layers of 16 bits (Hyrule Field
# 1800 x 1380 at 0.5 m; Kokiri Forest 1360 x 1000). Layers 0 and 1 are the height of the top surface over each texel, from BoundingBoxMin.Y (0) to
# Max.Y (65535): on open ground the ground itself (within 6 cm on Hyrule Field), higher where a rock, a cliff or a tree stands (layer 1 a little more
# of those). Read 2026-11-17; what the other layers hold is not known (left as they are). The build left the picture as the game's, so over edited
# ground it was off by 1.75 m on average (over 1 m on 62% of it), and that mismatch is what the costly path answered. Now `pictures` writes it
# again: where the picture was the old ground (within PIC_ON of it) it becomes the new ground; where something stood higher, it stays, unless the new
# ground rises over it.
PIC_ON = 0.5      # m: a texel of the picture this close to the old ground is the ground's own
PIC_LAYERS = (0, 1)


def _banc_value(game, s, key):
    """a set's GameBancParam value `key`, from the set's own file or the nearest parent that has it; a table is the parents' merged under the
    set's own (Hyrule Field Adult's HeightMapParam names only its picture, the box comes from its parent)"""
    from . import byml
    path, found = f"Banc/GameBancParam/{s}.game__banc__GameBancParam.bgyml", []
    for _ in range(8):
        if not os.path.exists(game.path(path)): break
        p = byml.read(game.read(path)[0])[1]
        if p.get(key) is not None:
            found.append(p[key])
            if not hasattr(p[key], "items"): break
        if not p.get("$parent"): break
        path = p["$parent"].replace("Work/", "", 1).replace(".gyml", ".bgyml")
    if not found: return None
    if not hasattr(found[0], "items"): return found[0]
    out = {}
    for v in reversed(found): out.update(dict(v.items()))
    return out


def _gob_addr(rows, cols, width, bpp):
    """block-linear byte offsets (block height 1 GOB, as these pictures are) of the texels at rows x cols of an image `width` texels wide"""
    width_gobs = (width * bpp + 63) // 64
    y = np.asarray(rows, np.int64)[:, None]
    xb = (np.asarray(cols, np.int64) * bpp)[None, :]
    xo, yo = xb % 64, y % 8
    return ((y // 8) * 512 * width_gobs + (xb // 64) * 512 + (xo // 32) * 256 + (yo // 4) * 128 + ((xo % 32) // 16) * 64 + ((yo % 4) // 2) * 32
            + (yo % 2) * 16 + (xo % 16))


def pictures(game, scene, stamps):
    """[{path, data, dict_id, original_size}]: the height picture of every set that uses the terrain scene, with the stamps' ground in its layers 0 and 1
    (see above). Sets with no HeightMapParam or no picture are left out"""
    from . import bntx
    st = capped(game, scene, stamps)
    if not st: return []
    out, done = [], set()
    for sname, _area, pos in scene_sets(game, scene):
        hp = _banc_value(game, sname, "HeightMapParam")
        if not hp or not hp.get("FtxbName"): continue
        rel = f"Tex/{hp['FtxbName']}.bntx.zs"
        if rel in done or not os.path.exists(game.path(rel)): continue
        done.add(rel)
        lo, hi, cell = hp["BoundingBoxMin"], hp["BoundingBoxMax"], float(hp.get("SizePerTexel") or 0)
        x0, z0, y0, y1 = float(lo["X"]), float(lo["Z"]), float(lo["Y"]), float(hi["Y"])
        d, did = game.read(rel)
        info = bntx.info(d)
        if info["format"] >> 8 != 0x0A or info["layers"] < 2 or info["block_height_log2"] != 0 or cell <= 0 or y1 <= y0: continue      # (16-bit, linear blocks: as read)
        W, H = info["width"], info["height"]
        per = info["image_size"] // info["layers"]
        # the texels the stamps reach (the view's metres = the scene's + its TerrainScenePosition)
        ax0 = min(s[0] - s[2] for s in st) + pos[0]; ax1 = max(s[0] + s[2] for s in st) + pos[0]
        az0 = min(s[1] - s[2] for s in st) + pos[2]; az1 = max(s[1] + s[2] for s in st) + pos[2]
        c0, c1 = max(0, int((ax0 - x0) / cell) - 1), min(W, int((ax1 - x0) / cell) + 2)
        r0, r1 = max(0, int((az0 - z0) / cell) - 1), min(H, int((az1 - z0) / cell) + 2)
        if c0 >= c1 or r0 >= r1: continue
        cols, rows = np.arange(c0, c1), np.arange(r0, r1)
        X, Z = np.meshgrid(x0 + (cols + 0.5) * cell - pos[0], z0 + (rows + 0.5) * cell - pos[2])      # (the scene's metres)
        old = old_ground(game, scene, X.ravel(), Z.ravel()).reshape(X.shape)
        D = delta(st, X, Z, old=old)
        moved = np.isfinite(old) & (np.abs(D) > 0.001)
        if not moved.any(): continue
        old_v, new_v = old + pos[1], old + D + pos[1]      # (the view's heights)
        body = bytearray(d)
        addr = _gob_addr(rows, cols, W, 2)
        changed = 0
        for k in PIC_LAYERS:
            base = info["mips"][0] + k * per
            at = base + addr
            v = np.frombuffer(bytes(body), np.uint8)
            q = v[at].astype(np.uint16) | (v[at + 1].astype(np.uint16) << 8)
            pic = y0 + q / 65535.0 * (y1 - y0)
            have = q > 0      # (0: nothing under the texel, off the area)
            mine = moved & have & (np.abs(pic - old_v) <= PIC_ON)
            over = moved & have & ~mine
            nv = np.where(mine, new_v, np.where(over, np.maximum(pic, new_v), pic))
            nq = np.clip(np.round((nv - y0) / (y1 - y0) * 65535.0), 1, 65535).astype(np.uint16)
            w = (mine | over) & (nq != q)
            if not w.any(): continue
            a = at[w]
            arr = np.frombuffer(body, np.uint8)      # (a view on `body`: written in place)
            arr[a] = (nq[w] & 0xFF).astype(np.uint8)
            arr[a + 1] = (nq[w] >> 8).astype(np.uint8)
            changed += int(w.sum())
        if changed: out.append({"path": rel, "data": bytes(body), "dict_id": did, "original_size": len(d)})
    return out


# ---------------------------------------------------------------------------------------------------------------- the game's voxel sheet
def _voxel_ground(game, scene, st, pos):
    """(old(X, Z), change(X, Z)) at world points for a set that stands at `pos` in the terrain scene: the game's ground height, and what the
    capped stamps `st` add to it (oot/voxels.py plan). No scene: no ground (nan); no stamps: no change"""
    if scene is None or pos is None: return (lambda X, Z: np.full(np.shape(X), np.nan)), (lambda X, Z: np.zeros(np.shape(X)))
    old = lambda X, Z: old_ground(game, scene, X - pos[0], Z - pos[2]) + pos[1]
    if not st: return old, (lambda X, Z: np.zeros(np.shape(X)))
    change = lambda X, Z: delta(st, X - pos[0], Z - pos[2], old=lambda A, B: old_ground(game, scene, np.ravel(A), np.ravel(B)).reshape(np.shape(A)))
    return old, change


def voxel_files(game, area, setname, empty=False):
    """the romfs paths of a set's voxel cells that hold cubes (`empty`: and those that hold none): its own and the variants a flag swaps in
    (`_presence_`)"""
    import re
    pat = re.compile(re.escape(setname) + r"(_X\d+_Z\d+)?(_presence_\w+)?\.bpvsts\.zs")
    return sorted(f"Phive/VolumeStats/{area}/{os.path.basename(f)}" for f in glob.glob(game.path(f"Phive/VolumeStats/{area}/{glob.escape(setname)}*.bpvsts.zs"))
                  if pat.fullmatch(os.path.basename(f)) and (empty or os.path.getsize(f) >= 2000))      # (under 2,000 bytes: an empty cell)


def voxels(game, ground, gone=None, paint=None, grow=None, safe=None, liquid=None):
    """[{path, data (unpacked), dict_id, original_size}] of the sets' voxel cells whose cubes the level moves (and their box files, grown to
    them), and {set: [cells, cubes moved with the ground, cubes lost, cubes that came down, cubes laid, cubes painted (those in 4 m cubes),
    smallest cubes whose play-area marks changed, smallest columns of the level's ground out of the play area far enough for the abyss,
    [x, y, z] of one of those or None]} (oot/voxels.py: the game's own map of ground a player can be on, which Link reads every frame. Left where the
    game has it, it lies metres over lowered ground: tasks/RESEARCH.md 20). `gone` {(area, set): Hashes of the game's pieces the level removed
    or moved}: the cubes that lay on them come down, and the new ground gets cubes where none lie on it (oot/voxels.py settle). `paint`: the
    level's `cubes`, painted by hand ({"Area/Set": dabs}, oot/voxels.py _paint). The play area grows over the level's ground, its painted
    cubes and its Safe Boxes (`safe` {(area, set): [(x, z, yaw, half width, half length)]}, oot/bounds.py), whose ground gets cubes too (oot/
    voxels.py PlayArea, settle). `grow` {(area, set)}: the sets whose edge wall the level removed: there it grows over where removed pieces
    opened as well. `liquid` {(area, set): liquid box records (oot/lavabox.py liquid)}: a Safe Box's fill keeps out of them (oot/voxels.py
    _dry). (Before 2026-11-19 it grew only where the wall was removed: in a test level, ground shaped past a wall that stood
    said "outside" and Link voided out there)"""
    from . import voxels as vx
    out, counts = [], {}
    if left_out("voxels"): return out, counts      # (the test switch, above)
    jobs = {}       # (area, set) -> (terrain scene or None, its position, the capped stamps)
    for scene, stamps in sorted((ground or {}).items()):
        if not stamps: continue
        st = capped(game, scene, stamps)
        for setname, area, pos in scene_sets(game, scene): jobs[(area, setname)] = (scene, pos, st)
    paint = {tuple(k.split("/", 1)): v for k, v in (paint or {}).items() if v and isinstance(k, str) and k.count("/") == 1}
    safe = {k: [tuple(float(v) for v in b) for b in bs] for k, bs in (safe or {}).items() if bs}
    for key in sorted(set(k for k, v in (gone or {}).items() if v) | set(paint) | set(safe)):      # (removed pieces, painted cubes or Safe Boxes, with no stamps)
        if key not in jobs:
            t = terrain_of(game, key[1])
            jobs[key] = (t[0], t[1], []) if t and _area_of(game, key[1]) == key[0] else (None, None, [])
    for (area, setname), (scene, pos, st) in sorted(jobs.items()):
        files = voxel_files(game, area, setname, empty=True)
        hs = (gone or {}).get((area, setname))
        g = vx.Gone(game, area, setname, hs) if hs and files else None
        if g is not None and g.box is None: g = None      # (none of them has a baked mesh)
        lay = [(s[0] + pos[0], s[1] + pos[2], s[2]) for s in st]
        dabs = paint.get((area, setname)) or []
        sb = safe.get((area, setname)) or []
        gc = lay + [(float(d[1]), float(d[3]), float(d[4])) for d in dabs if len(d) == 5 and int(d[0]) == 1] + sb
        boxes = ([(x - r, x + r, z - r, z + r) for x, z, r in lay] + ([g.box] if g is not None else []) + [(d[1] - d[4], d[1] + d[4], d[3] - d[4], d[3] + d[4]) for d in dabs]
                 + [vx._reach(b) for b in sb])
        if not boxes: continue
        lo_x, hi_x = min(b[0] for b in boxes), max(b[1] for b in boxes)
        lo_z, hi_z = min(b[2] for b in boxes), max(b[3] for b in boxes)
        old, change = _voxel_ground(game, scene, st, pos)
        groups, grids = {}, []     # (cells together: the set's own whose records are one size; a variant a flag swaps in, alone)
        for rel in files:
            if not lay and not dabs and not sb and os.path.getsize(game.path(rel)) < 2000: continue      # (an empty cell gets cubes only where they are laid)
            d, did = game.read(rel)
            x0, _, z0 = struct.unpack_from("<3i", d, 0x14); nx, _, nz = struct.unpack_from("<3I", d, 0x20)
            grids.append((struct.unpack_from("<3i", d, 0x14), struct.unpack_from("<3I", d, 0x20)))
            w = vx.REACH
            if x0 > hi_x + w or z0 > hi_z + w or x0 + vx.BLOCK * nx < lo_x - w or z0 + vx.BLOCK * nz < lo_z - w: continue
            groups.setdefault(rel if "_presence_" in rel else bytes(d[0x34:0x37]), []).append((rel, d, did))
        c, boxes_ = [0, 0, 0, 0, 0, 0, 0, 0, None, 0, "", []], []      # (... then smallest cubes a filled Safe Box laid, and why none: "over" /
        # "none", then the Safe Boxes that reach past the set's cells, left out there)
        vfill, kind_none = 0, False
        for key, members in sorted(groups.items(), key=lambda kv: str(kv[0])):
            ws, i = (vx.NEAR, vx.REACH, None), 0
            mine = isinstance(key, bytes)
            # (new ground's cubes are made on it: oot/voxels.py. In a variant too, the file the game swaps in for the set's own by a flag
            # (`_presence_`: the Spirit Temple's lift on or off, Hyrule Field's drawbridge): it is one of those the game reads, and with none
            # laid in it Link voided out in a Safe Box on the temple's sand (seen in testing, 2026-11-19). A made cube needs no column of a
            # neighbour's, so a variant can get them alone; copied columns (a set with no facts) still go in the set's own only)
            md = vx.made_facts(game, area, setname, key if mine else bytes(members[0][1][0x34:0x37]), old) if scene is not None else None
            new = mine or md is not None
            # (with no made cubes (a map with no terrain; a variant whose set's own file has records of another size), its Safe Boxes are filled
            # from the game's own floor cubes of these files, as the variant's own: oot/voxels.py `_floor_src`. Its ground gets no laid cubes)
            fl = sb if md is None and sb else None
            while True:      # (the blocks a column's cubes may be laid from are taken apart too: near ones first; all of them for one with none within REACH)
                box = None if ws[i] is None else (lo_x - ws[i], hi_x + ws[i], lo_z - ws[i], hi_z + ws[i])
                cells = [vx.read(d, box) for _rel, d, _did in members]      # (only the columns the level reaches are taken apart)
                far = []
                done, n, moved_box = vx.settle_cells(cells, old, change, g, lay if new else None, far, dabs if mine else None, gc,
                                                     sb if new else None, (area, setname) in (grow or ()), md, (liquid or {}).get((area, setname)), fl)
                if max(far, default=0) <= i: break
                i = max(far)
            for (rel, d, did), cell in zip(members, done):
                if cell is None: continue
                out.append({"path": rel, "data": vx.write(cell), "dict_id": did, "original_size": len(d)})
                c[0] += 1
            if n:
                c[1] += n["moved"]; c[2] += n["lost"]; c[3] += n["fell"]; c[4] += n["laid"] if mine else 0; c[5] += n.get("painted", 0)
                c[6] += n.get("marked", 0); c[7] += n.get("outside", 0)
                if c[8] is None and n.get("outside_at"): c[8] = n["outside_at"]
                c[9] += n.get("filled", 0) if mine else 0
                vfill = max(vfill, 0 if mine else n.get("filled", 0))
                if n.get("fill_over"): c[10] = [list(b) for b in n["fill_over"]]      # (the boxes left out: too big)
                elif n.get("fill_none") and not c[10]:
                    if n.get("fill_kind"): kind_none = True
                    else: c[10] = "none"
            # (the game's box grows to the set's own files' cubes; with no made cubes, to a variant's filled ones too: the set's own file may
            # get none, the Forest Temple's of 208-bit records)
            if moved_box and (isinstance(key, bytes) or fl is not None): boxes_.append(moved_box)
        if not c[9]: c[9] = vfill      # (none in the set's own files: those of a file the game swaps in by a flag, which it reads instead)
        if kind_none and not c[9] and not c[10]: c[10] = "none"      # (a file whose records are of no kind in the program's table 0x3ee8840
        # gets no fill. Every such file with cubes has variants a flag swaps in for it, of the table's kinds (the Forest Temple's, the training
        # ground's, the Water Temple's, the Graveyard's): where those are filled, nothing is said. Seen in the Spirit Temple and the Graveyard: Link's
        # ground is read from the variant; that the Forest Temple, the training ground and the Water Temple read theirs so is not seen)
        c[11] = vx.fill_past(grids, sb, (liquid or {}).get((area, setname)))      # (past the set's cells: there no cubes, as its grid is not grown)
        if c[0] or c[10] or c[11]: counts[setname] = c
        if boxes_:      # (the game's box of the set's cubes, Game/VolumeStatsAABB: past it a player is out of bounds. It grows to the cubes moved and laid)
            from . import byml
            rel = f"Game/VolumeStatsAABB/{setname}.game__VolumeStatsAABB.bgyml"
            if os.path.exists(game.path(rel)):
                raw, did = game.read(rel)
                ver, root, be = byml.read(raw)
                lo, hi = root.get("Min") or {}, root.get("Max") or {}
                was = [float(lo.get(k, 0.0)) for k in "XYZ"] + [float(hi.get(k, 0.0)) for k in "XYZ"]
                now = [min([was[i]] + [b[i] for b in boxes_]) for i in range(3)] + [max([was[i + 3]] + [b[i + 3] for b in boxes_]) for i in range(3)]
                if now != was:
                    root = dict(root)
                    root["Min"] = {k: float(now[i]) for i, k in enumerate("XYZ")}      # (float: written as the game's 32-bit)
                    root["Max"] = {k: float(now[i + 3]) for i, k in enumerate("XYZ")}
                    out.append({"path": rel, "data": byml.write(root, ver, be), "dict_id": did, "original_size": len(raw)})
                    counts.setdefault(setname, c)
    return out, counts


def files(game, ground):
    """[{path, data (the TARB file to write as it is), dict_id None, original_size}] for the level's `ground`, and {scene: tiles changed}.
    With the tiles, the scene's .tscb when a tile's height box had to grow (`bounds`)"""
    out, counts = [], {}
    for name, stamps in sorted((ground or {}).items()):
        if not stamps: continue
        hscale, _, tiles = terrain.scene(game, name)
        st = capped(game, name, stamps)
        n, changed = 0, {}
        for tname, x0, z0, size in tiles:
            if not any(x0 - s[2] < s[0] < x0 + size + s[2] and z0 - s[2] < s[1] < z0 + size + s[2] for s in st): continue
            path = f"TerrainArc/{name}/{tname}.hght"
            orig = open(game.path(path), "rb").read()
            payload = bytearray(terrain._tarb(orig))
            off, sz = _blocks_at(payload)[-1]
            H = _heights(bytes(payload[off:off + sz]))
            i = (np.arange(terrain.N) - terrain.BORDER) * (size / terrain.CELLS)      # (a sample's place: samples 2..258 span the tile)
            X, Z = np.meshgrid(x0 + i, z0 + i)
            D = delta(st, X, Z, old=np.where(H > 0, H * hscale, np.nan)) / hscale
            ground_ = H > 0
            if not np.any(D[ground_]): continue
            H[ground_] = np.maximum(H[ground_] + D[ground_], 1e-5)      # (lowered to the bottom: still ground, just above it)
            payload[off:off + sz] = _block(bytes(payload[off:off + sz]), H)
            first = _blocks_at(payload)[0]
            if first[0] != off:      # (the game's own code reads this copy: what is in view, by the heights in it)
                if first[1] != terrain.N * terrain.N * 4: raise ValueError(f"{path}: the first block is {first[1]} bytes, not the packed heights")
                payload[first[0]:first[0] + first[1]] = packed(H)
            out.append({"path": path, "data": tarb(orig, bytes(payload)), "dict_id": None, "original_size": len(orig)})
            inner = H[terrain.BORDER:terrain.BORDER + terrain.CELLS + 1, terrain.BORDER:terrain.BORDER + terrain.CELLS + 1]
            changed[tname] = (x0, z0, size, float(inner.min()), float(inner.max()))
            n += 1
        counts[name] = n
        tscb = f"TerrainArc/{name}.tscb"
        if changed and os.path.exists(game.path(tscb)):
            data = bounds(game, name, changed)
            if data: out.append({"path": tscb, "data": data, "dict_id": None, "original_size": os.path.getsize(game.path(tscb))})
        if changed and not left_out("picture"): out.extend(pictures(game, name, stamps))      # (the sets' height pictures: the frame-rate fix, above)
    return out, counts

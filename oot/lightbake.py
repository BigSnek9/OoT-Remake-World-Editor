"""THE GAME'S BAKED LIGHT, MADE AGAIN THE WAY ITS MAKERS MADE IT (a design decision, 2026-11-23: no guessing, no
half measures: the makers' own method worked out and recreated, the game used as it is).

What the game bakes, read from its own ground shader and proven by baking it again against the game's files (tasks/atlas/look.md
"Ground light"; how each is known is said there):
  - Light is stored per point as three order-1 spherical-harmonic terms: SKY (one grey value: which directions reach the sky), LAMPS
    (rgb, the set's Bake/Light lights) and BOUNCE (rgb, sunlight reflected once off the nearest surface). Each is L0 and L1, L1 in the
    order (y, z, x) with y up; the ground stores L0 and d = L1 / (2 L0).
  - The point is sampled over the WHOLE sphere: open flat ground holds L0 = 2 pi Y00 = sqrt(pi) = 1.7725 (Hyrule Field, Gerudo, Kakariko).
    Every direction weighs the same (a cosine weight does not fit: band fit, tile 0300000027).
  - A ground texel's point is ON the ground's triangle mesh, 5 mm out along the triangle's normal, rays starting 0.5 mm along
    (ground_points; open ground then matches to 0.1 %). The ground is meshed on the game's own lattice: a tile's side / 256.
  - What blocks light: the terrain, pieces whose layout entry has `Bakeable: true`, and `Tree_` pieces (the billboard trees, which carry
    no Bakeable key: Kokiri tile 140000006C, correlation 0.999 with them, bakes()). Alpha-cut materials are holes where their picture's
    alpha is under the cut value (mask_of; the Kokiri billboard trees). NOT in the bake (each tested): pieces without the flag (far-view
    scenery, mushrooms, ...), Hyrule Field's Forest foliage trees.
  - Lost Woods' tree crowns (the LowTree "shoot" foliage records, procedural branches and leaves) ARE in the bake: the sky the rebake lets
    through between crowns is where it is too bright (96 % of it inside their bounding spheres). Their shapes are built by the game's
    foliage program; until that is read they are missing here (tasks/atlas/look.md "Ground light", open).
  - SKY L0 = sum over directions of visible * Y00 * dw.
  - The ground's AO green = the share of the SUN'S DISC that is open along the set's fixed main light (WorldParam MainLightAzimuth /
    MainLightElevation), the disc as wide as the sky draws the sun: radius atan((SunSize / 2) / SunMoonDist) = 4.04 degrees (sun();
    Lost Woods, every tile: 99.1 % agree at 0.5, mean error 0.011; a point sun 97.2 %, 0.052).

THE RAY TRACER is native (native/lightbake.cpp, built by native/build_lightbake.sh into oot/lightbake.dll, loaded with ctypes): a bounding
volume hierarchy over the scene's triangles and queries over many points on every core.

    Tracer(triangles, uvs=None, masks=None) -> one per scene (`close()` frees it); occluded / closest / sky
    directions(n)                         -> (unit directions (n, 3), solid angle each (n,))
    sun(game, set_name)                   -> (unit vector toward the set's fixed main light, the sun disc's radius in radians), or None
    sun_directions(light, radius, n)      -> n directions spread evenly over the sun's disc
    bakes(actor)                          -> whether a layout actor is in the bake
    scene(game, area, set_name, actors=None, heights=None, near=None)
                                          -> Scene: the terrain and the baked pieces as the game baked them (actors None) or as a level
                                             builds them (`actors`: the built layout's actors; `heights`: a height function (X, Z) for the
                                             level's ground); `near` (x0, x1, z0, z1): a ground tile, meshed on its lattice (side / 256)
    ground_points(scene, X, Z)            -> (points over the ground at the texel centres X, Z, their normals, found)
    Scene.sky(points, n=256, ao_radius=..., light=None, sun_radius=0) -> {"sh": (n, 4) L0, L1y, L1z, L1x, "ao", "shadow"}
"""
import ctypes
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DLL = os.path.join(HERE, "lightbake.dll")
Y00, Y1 = 0.28209479177387814, 0.4886025119029199
TMIN = 0.0005        # metres: a ray starts this far along (the point itself sits OFFSET out from its surface)
OFFSET = 0.005       # metres: a ground point sits this far out along its triangle's normal (open ground: ratio 1.000, look.md)
LATTICE = 256        # a ground tile's side in lattice steps: the game's terrain is meshed on side / 256 (0.244 m on a 62.5 m tile)
FINE, COARSE = 0.5, 4.0      # metres: the terrain mesh near the baked spot when it is not a ground tile, and everywhere else
MARGIN = 64.0        # metres: past the baked spot the terrain stays fine this far (more made no difference: look.md)
SUN_SAMPLES = 128    # directions over the sun's disc

_lib = None
_models = {}         # model file -> (triangles (t, 3, 3) float32 in the model's own space, UVs (t, 3, 2), mask per triangle (t,) int32) | None
_masks = []          # cut-out masks (h, w) uint8, 1 solid: a material's picture cut at its alpha value (mask_of)
_mask_ids = {}       # (picture, cut value) -> index in _masks, or -1 (the picture has no holes, or cannot be read)


def _load():
    global _lib
    if _lib is None:
        lib = ctypes.CDLL(DLL)
        f32p, u8p, i64p = ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(ctypes.c_int64)
        lib.lb_build.restype = ctypes.c_void_p; lib.lb_build.argtypes = [f32p, ctypes.c_int64]
        lib.lb_free.argtypes = [ctypes.c_void_p]
        lib.lb_cutouts.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int32), f32p, ctypes.c_int64, u8p, ctypes.c_int64, i64p,
                                   ctypes.POINTER(ctypes.c_int32), ctypes.c_int64]
        lib.lb_faces.argtypes = [ctypes.c_void_p, u8p, ctypes.c_int64]
        lib.lb_occluded.argtypes = [ctypes.c_void_p, f32p, f32p, ctypes.c_int64, ctypes.c_float, ctypes.c_float, u8p, ctypes.c_int]
        lib.lb_closest.argtypes = [ctypes.c_void_p, f32p, f32p, ctypes.c_int64, ctypes.c_float, ctypes.c_float, f32p, i64p, f32p, f32p, ctypes.c_int]
        lib.lb_sky.argtypes = [ctypes.c_void_p, f32p, f32p, ctypes.c_int64, f32p, f32p, ctypes.c_int64, ctypes.c_float, ctypes.c_float, f32p,
                               ctypes.c_int64, f32p, f32p, f32p, ctypes.c_int]
        vpp = ctypes.POINTER(ctypes.c_void_p)
        lib.lb_sky_n.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int64, f32p, f32p, ctypes.c_int64, f32p, f32p, ctypes.c_int64,
                                 ctypes.c_float, ctypes.c_float, f32p, ctypes.c_int64, f32p, f32p, f32p, ctypes.c_int]
        lib.lb_hf_build.restype = ctypes.c_void_p
        lib.lb_hf_build.argtypes = [f32p, f32p, ctypes.c_int64, ctypes.c_int64, ctypes.c_float, ctypes.c_float, ctypes.c_float]
        lib.lb_hf_free.argtypes = [ctypes.c_void_p]
        lib.lb_gl.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_void_p,
                              ctypes.c_void_p, ctypes.c_void_p, f32p, f32p, ctypes.POINTER(ctypes.c_int8), ctypes.c_int64, f32p, f32p, ctypes.c_int64,
                              f32p, ctypes.c_int64, f32p, ctypes.c_int64, ctypes.c_float, ctypes.c_float, ctypes.c_float, f32p, ctypes.c_int64, f32p, f32p, ctypes.c_int64,
                              ctypes.c_float, ctypes.c_float, ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_int32), ctypes.c_int64,
                              f32p, f32p, ctypes.POINTER(ctypes.c_int32), ctypes.c_int]
        _lib = lib
    return _lib


def _p(a, t=ctypes.c_float):
    return a.ctypes.data_as(ctypes.POINTER(t)) if a is not None else None


class Tracer:
    def __init__(self, triangles, uvs=None, masks=None, faces=None):
        """`uvs` (t, 3, 2) and `masks` (t,) int32 (an index in _masks, -1 solid): the triangles' cut-outs (mask_of), or None: all solid"""
        self.T = np.ascontiguousarray(np.asarray(triangles, np.float32).reshape(-1, 9))
        self.h = _load().lb_build(_p(self.T), len(self.T))
        if masks is not None and len(masks) and (np.asarray(masks) >= 0).any():
            M = np.ascontiguousarray(masks, np.int32); UV = np.ascontiguousarray(np.asarray(uvs, np.float32).reshape(-1, 6))
            used = np.unique(M[M >= 0])
            local = np.full(len(_masks), -1, np.int32); local[used] = np.arange(len(used), dtype=np.int32)
            M = np.ascontiguousarray(np.where(M >= 0, local[np.maximum(M, 0)], -1), np.int32)
            bits = np.ascontiguousarray(np.concatenate([_masks[k].ravel() for k in used]), np.uint8)
            at = np.ascontiguousarray(np.concatenate([[0], np.cumsum([_masks[k].size for k in used])[:-1]]), np.int64)
            wh = np.ascontiguousarray(np.array([[_masks[k].shape[1], _masks[k].shape[0]] for k in used], np.int32).ravel())
            _load().lb_cutouts(self.h, _p(M, ctypes.c_int32), _p(UV), len(M), _p(bits, ctypes.c_uint8), len(bits), _p(at, ctypes.c_int64),
                               _p(wh, ctypes.c_int32), len(used))
        if faces is not None and len(faces) and (np.asarray(faces) != 0).any():      # (0 both sides, 1 front only, 2 back only)
            F = np.ascontiguousarray(faces, np.uint8)
            _load().lb_faces(self.h, _p(F, ctypes.c_uint8), len(F))

    def close(self):
        if self.h: _load().lb_free(self.h); self.h = None

    def __del__(self):
        try: self.close()
        except Exception: pass

    def occluded(self, O, D, tmin=TMIN, tmax=np.inf, threads=0):
        O = np.ascontiguousarray(O, np.float32); D = np.ascontiguousarray(D, np.float32)
        out = np.zeros(len(O), np.uint8)
        _load().lb_occluded(self.h, _p(O), _p(D), len(O), tmin, float(min(tmax, 3e38)), _p(out, ctypes.c_uint8), threads)
        return out.astype(bool)

    def closest(self, O, D, tmin=TMIN, tmax=np.inf, threads=0):
        """(distance, triangle index as given, u, v) of the nearest hit per ray (inf and -1 for none)"""
        O = np.ascontiguousarray(O, np.float32); D = np.ascontiguousarray(D, np.float32)
        n = len(O)
        t, i, u, v = np.empty(n, np.float32), np.empty(n, np.int64), np.empty(n, np.float32), np.empty(n, np.float32)
        _load().lb_closest(self.h, _p(O), _p(D), n, tmin, float(min(tmax, 3e38)), _p(t), _p(i, ctypes.c_int64), _p(u), _p(v), threads)
        return t, i, u, v

    def sky(self, P, normals=None, n=256, ao_radius=4.0, light=None, sun_radius=0.0, tmin=TMIN, threads=0):
        """the sky (order-1 SH over n even directions), the occlusion within ao_radius over `normals`' hemisphere, and the open share of the
        sun's disc (`light` toward its centre, `sun_radius` radians; 0: one ray) per point"""
        P = np.ascontiguousarray(P, np.float32)
        N = np.ascontiguousarray(normals, np.float32) if normals is not None else None
        D, w = directions(n)
        L = np.ascontiguousarray(sun_directions(light, sun_radius) if sun_radius > 0 else np.reshape(light, (1, 3)), np.float32) if light is not None else None
        m = len(P)
        sh, ao, sd = np.zeros((m, 4), np.float32), np.ones(m, np.float32), np.ones(m, np.float32)
        _load().lb_sky(self.h, _p(P), _p(N), m, _p(D), _p(w), len(D), tmin, ao_radius, _p(L), len(L) if L is not None else 0, _p(sh), _p(ao),
                       _p(sd) if L is not None else None, threads)
        return {"sh": sh, "ao": ao, "shadow": sd if L is not None else None}


def sky_n(tracers, P, normals=None, n=256, ao_radius=4.0, light=None, sun_radius=0.0, tmin=TMIN, threads=0):
    """Tracer.sky over several tracers at once, as one scene (each ray's nearest hit over all of them): the pieces kept, those removed or added,
    and a tile's terrain, each built once and put together per bake (oot/groundlight.py). Empty tracers may be left out or given"""
    hs = [t.h for t in tracers if t is not None and t.h and len(t.T)]
    P = np.ascontiguousarray(P, np.float32)
    N = np.ascontiguousarray(normals, np.float32) if normals is not None else None
    D, w = directions(n)
    L = np.ascontiguousarray(sun_directions(light, sun_radius) if sun_radius > 0 else np.reshape(light, (1, 3)), np.float32) if light is not None else None
    m = len(P)
    sh, ao, sd = np.zeros((m, 4), np.float32), np.ones(m, np.float32), np.ones(m, np.float32)
    if not hs:      # (nothing in the scene: the whole sky is open)
        sh[:, 0] = float((0.28209479 * w).astype(np.float64).sum()); sh[:, 1:] = (0.48860251 * D[:, [1, 2, 0]] * w[:, None]).sum(0)
        return {"sh": sh, "ao": ao, "shadow": sd if L is not None else None}
    arr = (ctypes.c_void_p * len(hs))(*hs)
    if m:
        _load().lb_sky_n(arr, len(hs), _p(P), _p(N), m, _p(D), _p(w), len(D), tmin, ao_radius, _p(L), len(L) if L is not None else 0, _p(sh), _p(ao),
                         _p(sd) if L is not None else None, threads)
    return {"sh": sh, "ao": ao, "shadow": sd if L is not None else None}


class Heights:
    """the ground as a grid of heights for the tracer (native/lightbake.cpp HF): old heights `Ho` (nz, nx) and the level's `Hn` (None or the
    same where nothing moved) on the lattice from (x0, z0), `step` apart; each cell two triangles as _grid_tris makes them, nan: no ground"""
    def __init__(self, Ho, Hn, x0, z0, step):
        Ho = np.ascontiguousarray(Ho, np.float32)
        Hn = None if Hn is None else np.ascontiguousarray(Hn, np.float32)
        self.h = _load().lb_hf_build(_p(Ho), _p(Hn), Ho.shape[1], Ho.shape[0], float(x0), float(z0), float(step))
        self.box = (float(x0), float(x0 + (Ho.shape[1] - 1) * step), float(z0), float(z0 + (Ho.shape[0] - 1) * step))

    def close(self):
        if self.h: _load().lb_hf_free(self.h); self.h = None

    def __del__(self):
        try: self.close()
        except Exception: pass


KSH = Y00 + np.sqrt(3) * Y1      # (the most a blocked solid angle can change the lit ground, per steradian, over L0: lb_gl, groundlight.LIMIT)


def gl_tile(fine, coarse, kept, removed, added, P, mode, spheres, far, limit, n=4096, light=None, sun_radius=0.0, sun_spheres=None, tmin=TMIN,
            groups=None, P_old=None, threads=0, mark_spheres=None):
    """oot/groundlight.py's rays for one tile (native/lightbake.cpp lb_gl): `mode` per point, 1 the change of its sky and sun (ground that
    did not move), 2 the same for ground that moved: the level's scene baked whole from its point less the game's from its old point
    `P_old` (each over every direction), 0 none. `fine`, `coarse`: Heights (the fine grid round the tile, the coarse beyond it); `kept`,
    `removed`, `added`: Tracers or None. `spheres` (k, 4) round what changed (those that matter here), `far` the most the others can block,
    `limit` the least change kept. `groups`: a group number per point (points close together: a tile's 3 x 3 texels, tile_groups): the
    spheres are looked at once a group, the same answer as per point (the rays a group shares are a superset of each point's own, and the
    rest add nothing). `mark_spheres`: those of `spheres` that hold what these rays can meet (None: all), the only ones the directions are
    picked from; `spheres` still decide which points are traced, so the answer is the same. -> {"sh" (n, 4), "sun" (n,) or None, "hits" (n,)}"""
    D, w = directions(n)
    P = np.ascontiguousarray(P, np.float32); M = np.ascontiguousarray(mode, np.int8)
    if (M == 2).any() and P_old is None: raise ValueError("ground that moved needs its old points (P_old)")
    Po = np.ascontiguousarray(P_old if P_old is not None else P, np.float32)
    S = np.ascontiguousarray(spheres, np.float32).reshape(-1, 4)
    MS = S if mark_spheres is None else np.ascontiguousarray(mark_spheres, np.float32).reshape(-1, 4)
    SS = np.ascontiguousarray(sun_spheres if sun_spheres is not None else np.zeros((0, 4)), np.float32).reshape(-1, 4)
    L = sun_directions(light, sun_radius) if light is not None and sun_radius > 0 else (np.asarray(light, np.float32)[None] if light is not None else None)
    ax = np.ascontiguousarray(light, np.float32) if light is not None else None
    sh = np.zeros((len(P), 4), np.float32); sd = np.zeros(len(P), np.float32) if light is not None else None
    hits = np.zeros(len(P), np.int32)
    h = lambda t: t.h if t is not None else None
    order = gstart = None; ng = 0
    if groups is not None and len(P):
        g = np.asarray(groups, np.int64)
        order = np.ascontiguousarray(np.argsort(g, kind="stable"), np.int32)
        _, cnt = np.unique(g, return_counts=True)
        gstart = np.ascontiguousarray(np.r_[0, np.cumsum(cnt)], np.int32); ng = len(cnt)
    if len(P):
        _load().lb_gl(h(fine), h(coarse), *(fine.box if fine is not None else (0.0, 0.0, 0.0, 0.0)), h(kept), h(removed), h(added), _p(P), _p(Po),
                      _p(M, ctypes.c_int8), len(P), _p(D), _p(w), len(D), _p(S), len(S), _p(MS), len(MS), float(far), float(limit), float(KSH), _p(L),
                      len(L) if L is not None else 0, _p(ax), _p(SS), len(SS), float(sun_radius), tmin,
                      _p(order, ctypes.c_int32) if order is not None else None, _p(gstart, ctypes.c_int32) if gstart is not None else None, ng,
                      _p(sh), _p(sd), _p(hits, ctypes.c_int32), threads)
    return {"sh": sh, "sun": sd, "hits": hits}


def tile_groups(side, k=8):
    """a group number per texel of a side x side tile (row-major): k x k texels a group"""
    r = np.arange(side) // k
    return (r[:, None] * ((side + k - 1) // k) + r[None, :]).ravel()


def directions(n):
    """n unit directions spread evenly over the sphere (a Fibonacci spiral) and the solid angle each stands for"""
    i = np.arange(n) + 0.5
    y = 1 - 2 * i / n; r = np.sqrt(1 - y * y); a = np.pi * (3 - np.sqrt(5)) * i
    D = np.ascontiguousarray(np.stack([r * np.cos(a), y, r * np.sin(a)], 1), np.float32)
    return D, np.full(n, 4 * np.pi / n, np.float32)


def main_light(game, set_name):
    """the unit vector toward the set's fixed main light (WorldParam MainLightAzimuth / MainLightElevation, degrees), or None (a set with
    a day, as Hyrule Field: its ground has no baked sun, AO green 255 everywhere)"""
    from . import env
    try: w = env.area_env(game, set_name).get("world") or {}
    except Exception: return None
    if "MainLightAzimuth" not in w or "MainLightElevation" not in w: return None
    az, el = np.radians(float(w["MainLightAzimuth"])), np.radians(float(w["MainLightElevation"]))
    return np.array([np.cos(el) * np.sin(az), np.sin(el), np.cos(el) * np.cos(az)], np.float32)


def sun(game, set_name):
    """(main_light, the sun disc's radius in radians) or None. The radius is the disc the sky draws: atan(SunSize / 2 / SunMoonDist) of the
    WorldParam (1200 / 8500 in all 36 sets that have them: 4.04 degrees). Proven on the baked sun of every Lost Woods tile: the best fit of
    3.5 / 4 / 4.5 / 5 degrees is 4 (99.1 % agree); a set without SunSize keeps a point sun (none of them has a fixed main light and a bake)"""
    from . import env
    L = main_light(game, set_name)
    if L is None: return None
    try: w = env.area_env(game, set_name).get("world") or {}
    except Exception: w = {}
    size, dist = float(w.get("SunSize") or 0), float(w.get("SunMoonDist") or 0)
    return L, (float(np.arctan(size / 2 / dist)) if size > 0 and dist > 0 else 0.0)


def sun_directions(light, radius, n=SUN_SAMPLES):
    """n unit directions spread evenly over a disc of `radius` radians around `light` (a sunflower spiral over the disc's area)"""
    L = np.asarray(light, np.float64); L = L / np.linalg.norm(L)
    e1 = np.cross(L, [0.0, 1.0, 0.0] if abs(L[1]) < 0.9 else [1.0, 0.0, 0.0]); e1 /= np.linalg.norm(e1); e2 = np.cross(L, e1)
    k = np.arange(n) + 0.5
    r, a = np.tan(radius) * np.sqrt(k / n), k * np.pi * (3 - np.sqrt(5))
    D = L[None] + (r * np.cos(a))[:, None] * e1[None] + (r * np.sin(a))[:, None] * e2[None]
    return (D / np.linalg.norm(D, axis=1, keepdims=True)).astype(np.float32)


def bakes(actor):
    """whether a layout actor blocks light in the game's bake: `Bakeable: true`, or a `Tree_` type (the billboard trees carry no Bakeable
    key and are in the bake: Kokiri tile 140000006C, sky correlation 0.999 with them, 0.97 without; the Tree_ types are one family)"""
    return actor.get("Bakeable") is True or str(actor.get("Gyaml", "")).startswith("Tree_")


CUT = 0.5          # the game's alpha test value (gsys_alpha_test_ref_value 0.5, bfres.py "THE SPIDER WEBS"): under it a cut material is a hole
MASK_DIM = 512     # the largest mask side kept (the picture's mip no bigger)


def mask_of(game, picture, mode):
    """the index in _masks of a material's cut-out (its colour picture's alpha >= its cut value: solid), or -1 when it has none: a "keep"
    material (alpha test off: alpha is other data), a picture with no holes, or no picture. A "cut" or not-known ("") material is cut where
    its alpha is low, as the viewer draws it (web/js/materials.js withTexture); a web ("cut:<gain>") at CUT / gain."""
    from . import bntx
    if mode == "keep" or not picture or picture.startswith("@"): return -1
    gain = float(mode[4:]) if mode.startswith("cut:") else 1.0
    key = (picture, CUT / gain)
    if key not in _mask_ids:
        k = -1
        try:
            w, h, px = bntx.decode(game.read(f"Tex/{picture}.bntx.zs")[0], max_dim=MASK_DIM)
            a = np.frombuffer(px, np.uint8).reshape(h, w, 4)[..., 3]
            m = (a >= CUT / gain * 255).astype(np.uint8)
            if not m.all():
                _masks.append(np.ascontiguousarray(m)); k = len(_masks) - 1
        except Exception:
            k = -1
        _mask_ids[key] = k
    return _mask_ids[key]


def model_parts(game, cat, gyaml):
    """(triangles (t, 3, 3), UVs (t, 3, 2), cut-out mask per triangle (t,) int32 (mask_of)) of a piece type's model at its most detailed
    level, in its own space, or None (cached per model file). Helper-pass parts are left out, as the game draws them."""
    from . import bfres
    rel = cat.model.get(gyaml)
    if not rel: return None
    if rel not in _models:
        try: _models[rel] = parts_of(game, game.read(rel)[0])
        except Exception: _models[rel] = None
    return _models[rel]


def parts_of(game, data):
    """model_parts of a model file's bytes (unpacked .bfres): a model the level made, as a Cut Box's cut copy (oot/cut.py), or None"""
    from . import bfres
    ts, us, ms = [], [], []
    for s in bfres.read(data, lod=0):
        if s.get("helper") or not len(s["positions"]) or not len(s["indices"]): continue
        I = np.asarray(s["indices"], np.int64).reshape(-1, 3)
        ts.append(np.asarray(s["positions"], np.float32)[I])
        uv = np.asarray(s["uvs"], np.float32) if len(s.get("uvs") or []) == len(s["positions"]) else None
        us.append(uv[I] if uv is not None else np.zeros((len(I), 3, 2), np.float32))
        ms.append(np.full(len(I), mask_of(game, s.get("texture") or "", s.get("mode") or "") if uv is not None else -1, np.int32))
    return (np.concatenate(ts), np.concatenate(us), np.concatenate(ms)) if ts else None


def model_triangles(game, cat, gyaml):
    """the triangles (t, 3, 3) of a piece type's model at its most detailed level, in its own space, or None"""
    m = model_parts(game, cat, gyaml)
    return m[0] if m is not None else None


def placed(M, actor):
    """a model's triangles placed as the layout's actor places them (scale, then the X-Y-Z euler turn, then the move)"""
    from . import bfres
    s = actor.get("Scale", [1, 1, 1]); s = s if isinstance(s, list) else [s] * 3
    R = bfres._rot(np.array([float(v) for v in actor.get("Rotate", [0, 0, 0])]), True).astype(np.float32)
    return (M * np.array([float(v) for v in s], np.float32)) @ R.T + np.array([float(v) for v in actor.get("Translate", [0, 0, 0])], np.float32)


def layout_actors(game, area, set_name):
    """the set's actors as the game lays them out (its Static and Dynamic layouts)"""
    from . import byml
    out = []
    for lay in ("Static", "Dynamic"):
        rel = f"Banc/{area}/{set_name}_{lay}.bcett.byml.zs"
        if not os.path.exists(game.path(rel)): continue
        out += byml.read(game.read(rel)[0])[1].get("Actors", [])
    return out


def _grid_tris(X, Z, H):
    V = np.stack([X, H, Z], -1).astype(np.float32)
    a, b, c, d = V[:-1, :-1], V[:-1, 1:], V[1:, :-1], V[1:, 1:]
    T = np.concatenate([np.stack([a, c, b], -2).reshape(-1, 3, 3), np.stack([b, c, d], -2).reshape(-1, 3, 3)])
    return T[np.isfinite(T).all((1, 2))]


class Scene:
    def __init__(self, triangles, owners, uvs=None, masks=None, ground=None):
        self.tracer = Tracer(triangles, uvs, masks)
        self.owners = owners        # (per triangle: -1 terrain, else the index of its piece in the actors given)
        self.triangles = self.tracer.T.reshape(-1, 3, 3)
        self.ground = ground        # (the fine ground's lattice: (x0, z0, step, heights (rows, cols)) or None)

    def sky(self, *a, **k): return self.tracer.sky(*a, **k)

    def close(self): self.tracer.close()


def ground_points(sc, X, Z):
    """(points (n, 3), normals (n, 3), found (n,)) for ground texel centres X, Z: on the scene's fine ground mesh, OFFSET out along the
    triangle's normal, as the game samples its ground (look.md "Ground light"). A texel centre sits mid-cell on the lattice, on the cell's
    split; the two triangles' normals are averaged there. Points off the fine ground are not found."""
    X = np.asarray(X, np.float64).ravel(); Z = np.asarray(Z, np.float64).ravel()
    if sc.ground is None: raise ValueError("the scene has no fine ground (scene(..., near=tile))")
    x0, z0, step, H = sc.ground
    fx, fz = (X - x0) / step, (Z - z0) / step
    i, j = np.floor(fx).astype(np.int64), np.floor(fz).astype(np.int64)
    ok = (i >= 0) & (j >= 0) & (i + 1 < H.shape[1]) & (j + 1 < H.shape[0])
    i, j = np.where(ok, i, 0), np.where(ok, j, 0)
    u, v = fx - i, fz - j
    a, b, c, d = H[j, i], H[j, i + 1], H[j + 1, i], H[j + 1, i + 1]      # (corners: a (i, j), b (i+1, j), c (i, j+1), d (i+1, j+1))
    lower = u + v <= 1        # (triangle a c b, else b c d: _grid_tris' split)
    y = np.where(lower, a + (b - a) * u + (c - a) * v, d + (c - d) * (1 - u) + (b - d) * (1 - v))
    n1 = np.stack([-(b - a), np.full_like(a, step), -(c - a)], 1)       # (the normals of a c b and b c d, y up)
    n2 = np.stack([-(d - c), np.full_like(a, step), -(d - b)], 1)
    on = np.abs(u + v - 1) < 1e-6
    N = np.where(on[:, None], n1 / np.linalg.norm(n1, axis=1, keepdims=True) + n2 / np.linalg.norm(n2, axis=1, keepdims=True),
                 np.where(lower[:, None], n1, n2))
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    ok &= np.isfinite(y) & np.isfinite(N).all(1)
    P = np.stack([X, y, Z], 1) + N * OFFSET
    return P.astype(np.float32), N.astype(np.float32), ok


def scene(game, area, set_name, actors=None, heights=None, near=None):
    """the scene the set's light is baked against: its terrain (fine near `near`, coarse elsewhere) and its baked pieces (bakes()). A `near`
    square of a ground tile's size is meshed on the tile's lattice (side / LATTICE), as the game's ground is"""
    from . import terrain
    from .level import catalog
    cat = catalog(game)
    acts = layout_actors(game, area, set_name) if actors is None else actors
    tris, owners, uvs, cuts = [], [], [], []
    ground = None
    lo, hi = np.array([np.inf, np.inf]), np.array([-np.inf, -np.inf])
    for i, a in enumerate(acts):
        if not bakes(a): continue
        mp = model_parts(game, cat, a["Gyaml"])
        if mp is None: continue
        W = placed(mp[0], a)
        tris.append(W); owners.append(np.full(len(W), i, np.int64)); uvs.append(mp[1]); cuts.append(mp[2])
        lo = np.minimum(lo, W[:, :, [0, 2]].reshape(-1, 2).min(0)); hi = np.maximum(hi, W[:, :, [0, 2]].reshape(-1, 2).max(0))
    hfun = heights if heights is not None else (lambda X, Z: terrain.heights_at(game, set_name, X.ravel(), Z.ravel()).reshape(X.shape))
    name = terrain.scene_name(game, set_name)
    if name:      # (the whole ground the set stands on: far hills cut off the sky near the horizon)
        tl = terrain.scene(game, name)[2]
        if tl:
            lo = np.minimum(lo, [min(t[1] for t in tl), min(t[2] for t in tl)])
            hi = np.maximum(hi, [max(t[1] + t[3] for t in tl), max(t[2] + t[3] for t in tl)])
    if near is not None:
        x0, x1, z0, z1 = near
        lo = np.minimum(lo, [x0 - MARGIN, z0 - MARGIN]); hi = np.maximum(hi, [x1 + MARGIN, z1 + MARGIN])
    if np.isfinite(lo).all():
        X, Z = np.meshgrid(np.arange(lo[0], hi[0] + COARSE, COARSE), np.arange(lo[1], hi[1] + COARSE, COARSE))
        tt = _grid_tris(X, Z, hfun(X, Z))
        if near is not None:      # (the coarse mesh is cut out where the fine one lies)
            c = tt.mean(1)
            step = (x1 - x0) / LATTICE if abs((x1 - x0) - (z1 - z0)) < 1e-6 else FINE
            k = int(np.ceil(MARGIN / step))
            tt = tt[~((c[:, 0] > x0 - k * step) & (c[:, 0] < x1 + k * step) & (c[:, 2] > z0 - k * step) & (c[:, 2] < z1 + k * step))]
            n_x, n_z = int(round((x1 - x0) / step)) + 2 * k + 1, int(round((z1 - z0) / step)) + 2 * k + 1
            X, Z = np.meshgrid(x0 - k * step + step * np.arange(n_x), z0 - k * step + step * np.arange(n_z))
            Hf = hfun(X, Z)
            ground = (x0 - k * step, z0 - k * step, step, Hf)
            tt = np.concatenate([tt, _grid_tris(X, Z, Hf)])
        tris.append(tt); owners.append(np.full(len(tt), -1, np.int64))
        uvs.append(np.zeros((len(tt), 3, 2), np.float32)); cuts.append(np.full(len(tt), -1, np.int32))
    T = np.concatenate(tris) if tris else np.zeros((0, 3, 3), np.float32)
    return Scene(T, np.concatenate(owners) if owners else np.zeros(0, np.int64),
                 np.concatenate(uvs) if uvs else None, np.concatenate(cuts) if cuts else None, ground)

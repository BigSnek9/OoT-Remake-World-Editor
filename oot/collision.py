r"""IS A TILE SOLID ALL OVER? Checked from the game's files, with nothing booted (a design decision, 2026-11-18: every
tile tested for collision without the game; one badge, like the moon, says in short that a tile may not be solid,
lacks its collision file, or is not solid on all surfaces).

WHAT A PLACED TILE IS SOLID WITH (the kit's `solid`, oot/solid.py):
  "recipe"         the build's solid copy: the piece's own Physical shape, and its two stair shapes when it has them (solid.py STAIRS)
  "trunk"          the build's solid copy with a wooden cylinder for its trunk only (solid.py trunk): nothing else is solid
  "yes", "clone"   the game's own body for it (made with the piece, or cloned last): every body shape in its pack but the ones that never stop Link
  "unknown"        the same when that body moves (the game makes it with the piece); a FIXED body (no MotionType: solid.fixed_body) is baked into
                   each area by the game, so a new one has none
  "no"             not solid
The shapes come from the pack's ShapeParam files: a mesh (oot/phsh.py reads `Phive/Shape/Dcc/<name>.Nin_Ounce_NVN2.bphsh.zs`), or a Box, Sphere,
Capsule, Cylinder or Polytope (a convex hull of its points) given in the file itself. Left out: shapes whose name says they only sense or aim (Tgt, Atk,
Sensor, ObstacleChecker, NavMeshCut, Chemical, Check..., Indoor), invisible walls (AirWall), and gas (Material_Gas).

HOW MUCH OF IT IS SOLID: points are spread over the model's faces by area (STEP apart, at most SAMPLES), leaving out faces that look down (nobody
stands under a piece) and the shapes nobody sees close up (kitgen.HIDDEN). A point is solid when a collision shape is within NEAR of it, or round it, or a mesh's face is straight above it within ABOVE (it is
inside the collision).
A mesh's triangles are filled with points NEAR / 2 apart and kept as cells NEAR wide; a point is near the mesh when its cell or one next to it has one.
The other shapes are measured exactly. `cover` is the solid share of the faces that look up (TOP: where Link stands) and of the rest (the sides).
Not checked: whether the game takes our solid copy of each piece (seen for plain blocks: tasks/STATUS_D.md), sizes other than 1, adult Link.

THE MARK (web/js/maker/api.js marksOf, one badge): `say` is one short line, or None when the tile is solid all over:
  "No collision file."  no body shape at all (and not a trunk)          "May not be solid."  a fixed body the game bakes into each area, or under LOW
  "Trunk only, untested in game."  the build's added trunk               "Partly solid: about N% of it."  under PART_TOP on top or PART_SIDE on the sides
  "Not solid."  the kit's "no", on a piece one would expect to be (not a pick-up, a box of the Logic tab or a creature: `checked`)
Every kit piece's answer is shipped in kit/collision.json (python -X utf8 -m oot.collision writes it again, about a minute); a piece added
since is worked out on first use and kept in cache/collision.json. VERSION: both are read again when the rule changes."""
import json
import math
import os
import re

import numpy as np

from . import byml
from .files import sarc_read

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIPPED = os.path.join(HERE, "kit", "collision.json")      # (every kit piece's answer, written by `python -m oot.collision`: the Toolbox reads it at once)
CACHE = os.path.join(HERE, "cache", "collision.json")      # (a piece added since: worked out on first use, kept here)
VERSION = 1
NEAR = 0.25            # (metres: a face this close to a collision shape counts as solid. The game's shapes are simpler than its models)
STEP = 0.2             # (metres between the points spread over the model's faces)
SAMPLES = 6000         # (at most this many points on one model: a cliff gets them further apart)
TOP = 0.5              # (a face looks up when its normal's height is over this; down when under -this)
PART_TOP, PART_SIDE = 0.85, 0.6
LOW = 0.1               # (under this share solid: "May not be solid.")
SENSE = re.compile(r"Tgt|Atk|Sensor|Checker|NavMeshCut|Chemical|Check|Indoor|AirWall", re.I)
RECIPE = ("Physical", "StairStep", "StairSlope")
SKIP_TABS = ("enemies", "people", "logic", "scene")      # (creatures, the invisible boxes and the Game Scene's pieces: not asked)

_mem = None
_new = {}      # (the answers worked out here, not in SHIPPED: kept in CACHE)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f: r = json.load(f)
        return r.get("types", {}) if r.get("v") == VERSION else {}
    except (OSError, ValueError):
        return {}


def _load():
    global _mem, _new
    if _mem is None:
        _new = _read(CACHE)
        _mem = dict(_new, **_read(SHIPPED))
    return _mem


def _save():
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE + ".tmp", "w", encoding="utf-8") as f: json.dump({"v": VERSION, "types": _new}, f)
        os.replace(CACHE + ".tmp", CACHE)
    except OSError:
        pass


def _v(d, k, dflt=(0.0, 0.0, 0.0)):
    v = d.get(k)
    return np.array([float(v.get("X", 0)), float(v.get("Y", 0)), float(v.get("Z", 0))]) if isinstance(v, dict) else np.array(dflt, np.float64)


def _rot(e):
    """the rotation of Euler angles, X then Y then Z. The game's files give them in radians or in degrees (the Shadow Temple's guillotine -1.527,
    the Door of Time's 90): an angle past a full turn is read as degrees"""
    if not np.any(e): return None
    if np.max(np.abs(e)) > 2 * math.pi + 1e-3: e = np.radians(e)
    cx, cy, cz = np.cos(e)
    sx, sy, sz = np.sin(e)
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Z @ Y @ X


def _gas(s):
    return any("Gas" in str(m) for m in (s.get("MaterialPresets") or []))


def bone_matrices(model_bytes):
    """{bone name: 4x4 matrix in the model's frame} of the first model's skeleton at rest, as oot/bfres.py places a model's parts ({} without one)"""
    from . import bfres
    import struct
    try:
        names = [b["n"] for b in bfres.bones(model_bytes)]
        mdl = struct.unpack_from("<Q", model_bytes, 0x28)[0]
        world, _ = bfres.skeleton(model_bytes, mdl)
    except Exception:      # (a model this reader cannot open: no bones)
        return {}
    return dict(zip(names, world))


def _moved(kind, d, M):
    """a shape moved by the 4x4 matrix M (a bone's: the shape follows it, TrackingBoneName)"""
    R, t = M[:3, :3], M[:3, 3]
    if kind in ("mesh", "hull"): return d @ R.T + t
    if kind == "box": return (R @ d[0] + t, d[1], R if d[2] is None else R @ d[2])
    if kind == "sphere": return (R @ d[0] + t, d[1])
    return (R @ d[0] + t, R @ d[1] + t, d[2])


def shapes(game, base, recipe=False, bones=None):
    """[(kind, data)] of the type's body shapes, in its own frame: ("mesh", triangles (n, 3, 3)), ("box", (centre, half, R)), ("sphere", (centre, r)),
    ("capsule" | "cylinder", (a, b, r)), ("hull", points (n, 3)). `recipe`: the solid copy's shapes only (RECIPE). `bones`: {name: matrix} (bone_matrices),
    for a shape that follows a bone of the model. [] when it has no body shape; None when it has no pack"""
    from . import phsh
    try:
        files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % base)[0]))
    except (OSError, KeyError):
        return None
    out = []
    for n, d in files.items():
        if not n.startswith("Phive/ShapeParam/"): continue
        name = n.split("/")[-1].split(".phive__")[0]
        part = name.split("__", 1)[1] if "__" in name else ""
        if recipe and part not in RECIPE: continue
        if not recipe and SENSE.search(part): continue
        try:
            r = byml.read(d)[1]
        except Exception:      # (a file this reader cannot open: no shape from it)
            continue
        first = len(out)
        for m in r.get("PhshMesh") or []:
            p = str(m.get("PhshMeshPath", ""))
            if not p.endswith(".phsh"): continue
            try:
                tris = phsh.read(game.read("Phive/Shape/Dcc/%s.Nin_Ounce_NVN2.bphsh.zs" % p.rsplit("/", 1)[-1][:-5])[0]).triangles()[0]
            except Exception:      # (no such file, or not a plain mesh)
                continue
            if len(tris): out.append(("mesh", np.asarray(tris, np.float64)))
        for kind in ("Box", "Sphere", "Capsule", "Cylinder", "Polytope"):
            for s in r.get(kind) or []:
                if not isinstance(s, dict) or _gas(s): continue
                t, R = _v(s, "OffsetTranslation"), _rot(_v(s, "OffsetRotation"))
                at = lambda q: (R @ q if R is not None else q) + t
                if kind == "Box": out.append(("box", (at(_v(s, "Center")), np.abs(_v(s, "HalfExtents")), R)))
                elif kind == "Sphere": out.append(("sphere", (at(_v(s, "Center")), float(s.get("Radius", 0)))))
                elif kind in ("Capsule", "Cylinder"): out.append((kind.lower(), (at(_v(s, "CenterA")), at(_v(s, "CenterB")), float(s.get("Radius", 0)))))
                else:
                    pts = [at(_v({"p": q}, "p")) for q in s.get("Vertices") or [] if isinstance(q, dict)]
                    if len(pts) >= 4: out.append(("hull", np.array(pts)))
        bone = r.get("TrackingBoneName")
        M = (bones or {}).get(bone) if isinstance(bone, str) and bone else None
        if M is not None: out[first:] = [(k, _moved(k, d_, M)) for k, d_ in out[first:]]
    return out


# ---------------------------------------------------------------------------------------------------------------- how near
def _fill(tris, gap):
    """points over the triangles, `gap` apart at most (their corners included)"""
    out = [tris.reshape(-1, 3)]
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    edge = np.max(np.stack([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)]), axis=0)
    n = np.ceil(np.maximum(edge / gap, np.sqrt(2 * area) / gap)).astype(np.int64)      # (a grid of n by n steps over each triangle)
    for k in np.unique(n):
        if k < 1: continue
        sel = n == k
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing="ij")
        keep = (i + j) <= k
        u, v = (i[keep] / k)[None, :, None], (j[keep] / k)[None, :, None]
        A, B, C = a[sel][:, None], b[sel][:, None], c[sel][:, None]
        out.append((A + (B - A) * u + (C - A) * v).reshape(-1, 3))
    return np.concatenate(out)


def _cells(p):
    q = np.floor(p / NEAR).astype(np.int64) + (1 << 20)
    return (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]


_NEXT = np.array([(x << 42) + (y << 21) + z for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)], np.int64)
# (and the cells straight above, up to ABOVE: a face inside the collision, under its top, is hidden in it and not a hole: the brick arch's ledge)
ABOVE = 1.0
_UP = np.array([(k << 21) for k in range(2, int(round(ABOVE / NEAR)) + 1)], np.int64)


def _seg(p, a, b):
    """distance from each point to the segment a-b, and where along it (0..1)"""
    ab = b - a
    L = float(ab @ ab)
    t = np.clip(((p - a) @ ab) / L, 0, 1) if L > 1e-12 else np.zeros(len(p))
    return np.linalg.norm(p - (a + t[:, None] * ab), axis=1), t


def _hull_planes(P):
    """the outward planes (n, d) of the convex hull of P: every plane through three points with all the points behind it"""
    c = P.mean(0)
    planes = []
    m = len(P)
    if m > 60: P = P[np.linspace(0, m - 1, 60).astype(int)]      # (a hull of the game's: a few dozen points)
    for i in range(len(P)):
        for j in range(i + 1, len(P)):
            for k in range(j + 1, len(P)):
                n = np.cross(P[j] - P[i], P[k] - P[i])
                L = np.linalg.norm(n)
                if L < 1e-9: continue
                n = n / L
                d = float(n @ P[i])
                if n @ c > d: n, d = -n, -d
                if np.all(P @ n <= d + 1e-4): planes.append((n, d))
    return planes


def near(points, body):
    """for each point, whether a collision shape is within NEAR of it (or round it)"""
    hit = np.zeros(len(points), bool)
    mesh = [d for k, d in body if k == "mesh"]
    if mesh:
        have = np.unique(_cells(_fill(np.concatenate(mesh), NEAR / 2)))
        cell = _cells(points)
        for o in np.concatenate([_NEXT, _UP]):
            q = cell + o
            i = np.searchsorted(have, q)
            hit |= (i < len(have)) & (have[np.minimum(i, len(have) - 1)] == q)
    for kind, d in body:
        if kind == "box":
            c, h, R = d
            q = points - c
            if R is not None: q = q @ R      # (into the box's own axes)
            out = np.maximum(np.abs(q) - h, 0)
            hit |= np.linalg.norm(out, axis=1) <= NEAR
        elif kind == "sphere":
            hit |= np.linalg.norm(points - d[0], axis=1) <= d[1] + NEAR
        elif kind == "capsule":
            hit |= _seg(points, d[0], d[1])[0] <= d[2] + NEAR
        elif kind == "cylinder":
            dist, t = _seg(points, d[0], d[1])
            axis = d[1] - d[0]
            L = float(np.linalg.norm(axis)) or 1.0
            along = ((points - d[0]) @ axis) / L
            past = np.maximum(np.maximum(-along, along - L), 0)
            hit |= (dist <= d[2] + NEAR) & (past <= NEAR)
        elif kind == "hull":
            pl = _hull_planes(d)
            if pl:
                N = np.array([n for n, _ in pl]); D = np.array([x for _, x in pl])
                hit |= np.max(points @ N.T - D, axis=1) <= NEAR
    return hit


# ---------------------------------------------------------------------------------------------------------------- the model
def model_points(game, cat, t, raw=None):
    """(points, how much face each stands for, whether its face looks up) spread over the type's model, faces that look down left out; None with no model.
    `raw`: the model file's bytes, when already read"""
    from . import bfres, kitgen
    rel = cat.model.get(t)
    if not rel: return None
    try:
        got = bfres.read(raw if raw is not None else game.read(rel)[0])
    except (OSError, ValueError, KeyError, IndexError):
        return None
    got = [s for s in got if not any(h in s["name"] for h in kitgen.HIDDEN)] or got
    tris = []
    for s in got:
        p, i = np.array(s["positions"], np.float64), np.array(s["indices"], np.int64).reshape(-1, 3)
        if len(p) and len(i): tris.append(p[i])
    if not tris: return None
    T = np.concatenate(tris)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    area = 0.5 * np.linalg.norm(n, axis=1)
    ok = area > 1e-8
    T, n, area = T[ok], n[ok], area[ok]
    ny = n[:, 1] / (2 * area)
    keep = ny >= -TOP
    T, area, up = T[keep], area[keep], ny[keep] > TOP
    if not len(T): return None
    total = float(area.sum())
    count = int(min(SAMPLES, max(200, total / (STEP * STEP))))
    rng = np.random.default_rng(1)      # (the same points every time: the answer never wavers)
    pick = rng.choice(len(T), size=count, p=area / total)
    u, v = rng.random(count), rng.random(count)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    A, B, C = T[pick, 0], T[pick, 1], T[pick, 2]
    return A + (B - A) * u[:, None] + (C - A) * v[:, None], np.full(count, total / count), up[pick]


# ---------------------------------------------------------------------------------------------------------------- the answer
def check(game, cat, t, solid_kind):
    """{"say": the mark's line or None, "top", "side": the solid share (0..1, None when there is no such face), "body": what it is solid with}"""
    from . import solid as solid_
    if solid_kind == "no":      # (an invisible piece, with no model, is not solid by its nature: the Enemy Floor's box)
        return {"say": "Not solid." if cat.model.get(t) else None, "top": 0.0, "side": 0.0, "body": "none"}
    # (the game's own tree has no collision at all (Link walks through it in the game too); the build adds a wooden trunk measured from the model, never
    # seen working in the game: the line says so (a design decision, 2026-11-18))
    if solid_kind == solid_.TRUNK: return {"say": "Trunk solid only; not yet tried.", "top": None, "side": None, "body": "trunk"}
    rel = cat.model.get(t)
    try:
        raw = game.read(rel)[0] if rel else None
    except OSError:
        raw = None
    body = shapes(game, t, recipe=solid_kind == "recipe", bones=bone_matrices(raw) if raw else None)
    if not body: return {"say": "Has no solid shape.", "top": 0.0, "side": 0.0, "body": "none"}
    if solid_kind == "unknown" and solid_.fixed_body(game, t):
        return {"say": "May not be solid.", "top": None, "side": None, "body": "baked"}
    m = model_points(game, cat, t, raw)
    if m is None: return {"say": None, "top": None, "side": None, "body": "recipe" if solid_kind == "recipe" else "game"}
    P, w, up = m
    hit = near(P, body)
    share = lambda sel: round(float((w[sel] * hit[sel]).sum() / w[sel].sum()), 3) if sel.any() else None
    top, side = share(up), share(~up)
    say = None
    if (top is not None and top < PART_TOP) or (side is not None and side < PART_SIDE):
        whole = float((w * hit).sum() / w.sum())
        # (rounded down by 5s; under LOW its shapes are not where its model is (the Gerudo rolling rock's ball is 0.4 m smaller than the rock), so it
        # is not "partly" anything)
        say = "May not be solid." if whole < LOW else "Partly solid: about %d%% of it." % min(95, int(5 * math.floor(20 * whole)))
    return {"say": say, "top": top, "side": side, "body": "recipe" if solid_kind == "recipe" else "game"}


def checked(p):
    """whether the piece is asked about: not a creature, a Logic box, a Game Scene piece or a pick-up that is never solid"""
    if p.get("tab") in SKIP_TABS or p.get("scene"): return False
    if p.get("tab") == "treasure" and p.get("solid") == "no": return False
    return bool(p.get("type"))


def of(game, cat, p, save=True):
    """the answer for a kit piece (kept per type and solid kind), or None when it is not asked about"""
    if not checked(p): return None
    mem = _load()
    key = "%s|%s" % (p["type"], p.get("solid", "unknown"))
    if key not in mem:
        try:
            mem[key] = check(game, cat, p["type"], p.get("solid", "unknown"))
        except Exception as e:      # (a file this cannot read: says so, and the Toolbox still loads)
            mem[key] = {"say": None, "top": None, "side": None, "body": "error", "error": str(e)[:200]}
        _new[key] = mem[key]
        if save: _save()
    return mem[key]


def decorate(kit, game, cat):
    """the kit with `collide` (the mark's line) on the pieces that are not solid all over; the kit as it is when the files cannot be read.
    Runs after oot/toolbox.py decorate (it reads each piece's tab)"""
    _load()
    n0 = len(_mem)
    try:
        out = []
        for p in kit.get("pieces", []):
            r = of(game, cat, p, save=False)
            out.append(dict(p, collide=r["say"]) if r and r.get("say") else p)
    except Exception:
        return kit
    if len(_mem) != n0: _save()
    return dict(kit, pieces=out)


def ship(game, cat):
    """work out every kit piece's answer afresh and write SHIPPED (one line a type, sorted): {key: answer}"""
    from . import fullrooms, kit as kit_, tiers, toolbox
    global _mem, _new
    _mem, _new = {}, {}
    out = {}
    # (the Full Rooms' tiles too: the server adds them to the Objects list, fullrooms.decorate. Left out until 2026-12-01, every new copy worked
    # all 273 out on its first Objects list: 82 of that list's 119 s)
    for p in toolbox.decorate(tiers.decorate(fullrooms.decorate(kit_.load())))["pieces"]:
        r = of(game, cat, p, save=False)
        if r is not None: out["%s|%s" % (p["type"], p.get("solid", "unknown"))] = r
    lines = ['  "%s": %s' % (k, json.dumps(out[k], separators=(", ", ": "))) for k in sorted(out)]
    with open(SHIPPED, "w", encoding="utf-8", newline="\n") as f:
        f.write('{"v": %d, "types": {\n%s\n}}\n' % (VERSION, ",\n".join(lines)))
    _mem, _new = None, {}
    return out


if __name__ == "__main__":
    import time
    from . import level
    from .files import Game
    t0 = time.time()
    G = Game()
    got = ship(G, level.Catalog(G))
    print("%d types in %.1f s -> %s" % (len(got), time.time() - t0, SHIPPED))

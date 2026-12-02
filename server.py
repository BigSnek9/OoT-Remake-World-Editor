"""The map editor's local server: the viewer page (web\\) and the game's data as JSON. Only this PC can reach it.

    python -I server.py [--port 8765] [--no-browser]

    GET /api/areas                         the areas and their layout sets (the playground's area marked "playground")
    GET /api/layout?area=<a>&set=<s>       a set's objects (merged Static + Dynamic), with each type's model bounds
    GET /api/models?area=<a>&set=<s>       the real shapes of the set's object types (binary; see models())
    GET /api/terrain?set=<s>               the set's heightmap terrain, full resolution (binary; see terrain_data()); 204: none
    GET /api/env?set=<s>                   the set's sky, light and fog settings (oot/env.py area_env()); 204: none
    GET /api/tex?name=<texture>[&big=1]    a texture as PNG, at most TEX_DIM pixels (big: BIG_DIM, the Model Viewer's) (cached in cache/tex<dim>/);
                                           header X-Alpha-Cut: 1 when its alpha has holes (leaves, grass: cut them out)
    GET /api/bake?set=<s>                  the set's baked lighting: cells and each object's lightmap patch (oot/bake.py summary())
    GET /api/probes?area=<a>&set=<s>       per object, the baked light probes at its centre (oot/bake.py probes_at()): {hash: [28]}
    GET /api/baketex?name=<texture>        a light texture as GPU blocks, gzip (oot/bake.py texture_blocks(); cached in cache/bake/)

The editing routes (session, mods, validate, build, schema, catalogue: tasks/README.md 2.2) are in ROUTES, filled by
api_routes() below and by every oot/routes_*.py that has ROUTES = {("GET"|"POST", "/api/..."): fn}, where
fn(query: dict, body) -> (status, json-able); raise ApiError for a JSON error.

Safety (a local server with write routes is reachable from any page the user has open): every request's Host must be
127.0.0.1:<port> or localhost:<port>; every POST needs the X-Editor-Token header (GET /api/session), a JSON body
under 16 MB, and an Origin, if any, that is this server. Errors are JSON: {"error": code, "message": text}.
"""
import gzip
import hmac
import importlib
import io
import re
import json
import mimetypes
import os
import secrets
import struct
import subprocess
import sys
import time
import traceback
from array import array
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from oot import bake, bfres, bntx, cut, env, errlog, flight, level, markers, progress, terrain, variant  # noqa: E402
from oot.files import Game, zstd  # noqa: E402

API_VERSION = 1
TOKEN = secrets.token_urlsafe(32)   # (per run: GET /api/session hands it to the page)
MAX_BODY = 16 << 20
ROUTES = {}   # (method, path) -> fn(query, body) -> (status, json-able)


class ApiError(Exception):
    def __init__(self, status, code, message=""):
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message or code


def mount_routes(folder=None):
    """Every oot/routes_*.py's ROUTES into ROUTES. A module that fails to import is logged and skipped."""
    folder = folder or os.path.join(HERE, "oot")
    loaded = []
    for f in sorted(os.listdir(folder)):
        if not re.fullmatch(r"routes_\w+\.py", f): continue
        name = f"oot.{f[:-3]}"
        try:
            mod = importlib.import_module(name)
            table = getattr(mod, "ROUTES", {})
            for key, fn in table.items():
                if not (isinstance(key, tuple) and len(key) == 2 and key[0] in ("GET", "POST") and str(key[1]).startswith("/api/")
                        and callable(fn)):
                    sys.stderr.write(f"{name}: route {key!r} skipped (not (\"GET\"|\"POST\", \"/api/...\"))\n")
                    continue
                if key in ROUTES: sys.stderr.write(f"{name}: route {key} already mounted, replaced\n")
                ROUTES[key] = fn
            loaded.append(name)
        except Exception:
            sys.stderr.write(f"route module {name} skipped:\n{traceback.format_exc()}")
    return loaded

WEB = os.path.join(HERE, "web")
TEX_DIM = 256   # (small: the viewer runs beside the game, and VRAM is short)
TEX_CACHE = os.path.join(HERE, "cache", f"tex{TEX_DIM}")
# (a terrain layer, "MaterialAlb#<n>": one picture stretched over about 9 m of ground (the castle garden's grass; the heightmap's ground), 1365 px in
# the game. At TEX_DIM it came at 170 px and the grass looked smooth (a design decision, 2026-11-18): these at 341 px)
ARRAY_DIM = 512
game = Game()
# (False on a first run: no game chosen yet, so nothing can be read. Every module keeps the game it read first, so choosing one then starts this
# server again (restart_soon(), main()) rather than leaving each module on the missing one; until then the game's routes answer 503 "no-game")
GAME_OK = os.path.isfile(game.path("Pack/ZsDic.pack.zs"))
NO_GAME = "No game chosen yet: choose your game's folder with the game button beside Play."
RESTART = threading.Event()
_server = [None]      # (main()'s server: restart_soon() stops it)
lock = threading.RLock()   # (layout() calls catalog() while holding it)
_cat = None
_cache = {}


def catalog():
    global _cat
    with lock:
        if _cat is None: _cat = level.catalog(game)      # (the one kept per game folder, shared with the routes and Play: oot/level.py)
    return _cat


def layout(area, key):
    with lock:
        if (area, key) not in _cache:
            _cache[(area, key)] = json.dumps(level.load_set(game, catalog(), area, key)).encode()
        return _cache[(area, key)]


_meshes = {}   # model file -> its shapes as typed-array bytes (None: packed shapes that failed to decode, see bfres.Packed)


bfres.HAVE = lambda n: os.path.exists(game.path(f"Tex/{n.split('#')[0]}.bntx.zs"))      # (a material's colour is the first picture the game's files really hold: oot/bfres.py)


STAND_INS = {}      # missing picture name -> what is drawn in its place ("" grey, "@none" not drawn): for the log and GET /api/standins


def stand_ins(shapes, modes):
    """A shape whose material names colour pictures that are in NONE of the game's files ("@missing:<name>", oot/bfres.py) gets a STAND-IN, in this order:
    1. the same picture of another variant letter (`CmnTex_Metal_Graveyard_Iron_A_Alb` is in no file, `..._Iron_B_Alb` is);
    2. the colour picture most other shapes of the SAME model use (a cave floor's edge takes the floor's rock);
    3. none: a cut-out or see-through shape is not drawn ("@none": the Deku Tree's hanging vine strips are bare triangles without their cut-out picture); a solid one stays plain grey.
    These are stand-ins, not the game's look: what the game draws there is not known (2026-11-13)."""
    import collections
    import re as _re
    real = collections.Counter(s[2] for s in shapes if s[2] and not s[2].startswith("@"))
    out = []
    for s, mode in zip(shapes, modes):
        tex = s[2]
        if not tex.startswith("@missing:"):
            out.append(s); continue
        name, pick = tex[len("@missing:"):], None
        m = _re.match(r"^(.*_)([A-Z])((?:_\d+)?_Alb(?:\.\d+)?)$", name)
        if m:
            pick = next((m.group(1) + c + m.group(3) for c in "ABCDEFGH" if c != m.group(2) and bfres.HAVE(m.group(1) + c + m.group(3))), None)
        if pick is None and real: pick = real.most_common(1)[0][0]
        if pick is None: pick = "@none" if mode in ("mask", "translucent", "custom") else ""
        STAND_INS[name] = pick
        nmap = pick[:-4] + "_Nrm" if pick.endswith("_Alb") and bfres.HAVE(pick[:-4] + "_Nrm") else ""
        out.append((s[0], s[1], pick, nmap) + tuple(s[4:]))
    return out


# LEAVES THE GAME SCATTERS (seen in testing, 2026-11-18, at Hyrule Castle: the bushes were not green). The castle's hedges and the Market's low trees
# (22 models) are a solid branch core (Inner_*), a cut-out twig shell over it (Out_*), and a one-triangle placeholder per kind of leaf the game spreads
# over them while it runs (DummyLeaf*, DummyFlower*: the leaves' and the flowers' pictures; the actor's files hold nothing else that makes them). The
# editor drew the bare branches. Now the core and the shell are drawn with the leaves (then the flowers) laid over their own picture:
# "<own>^<leaves>^<flowers>" (web/js/materials.js layeredPicture), and the placeholders are not drawn. Not the game's look leaf by leaf: its pictures.
DUMMY = re.compile(r"^Dummy(Leaf|Flower)\d*__")
COVERED = re.compile(r"^(Inner|Out)_")


def leaves(shapes, names):
    tops = [s[2] for s, n in sorted(zip(shapes, names), key=lambda x: "Flower" in x[1]) if DUMMY.match(n) and s[2] and not s[2].startswith("@")]
    if not any(n.startswith("DummyLeaf") for n in names) or not tops: return shapes
    tops = list(dict.fromkeys(tops))
    out = []
    for s, n in zip(shapes, names):
        tex = s[2]
        if DUMMY.match(n): tex = "@none"
        elif COVERED.match(n) and tex and not tex.startswith("@") and not any(c in tex for c in "*^~#"): tex = "^".join([tex] + tops)
        out.append((s[0], s[1], tex) + tuple(s[3:]))
    return out


# A GROUND THAT BLENDS IN A TERRAIN LAYER (oot/bfres.py TERRA_BLEND; seen in testing, 2026-11-18, at Hyrule Castle's garden: the grass was missing in places).
# The game mixes its own picture and a layer of the terrain array per pixel, by each vertex's colour (the sum is there). Every view of the editor draws a
# shape with one picture, so each such shape is cut by its triangles into bands of that mix, the game's own sum at each triangle (its three vertices'
# mean), the pictures' heights taken as their means: its own picture (none of the layer), "<own>%<layer>%<amount>%<tiles>" (a quarter, half or three
# quarters of the layer over it: web/js/materials.js blendPicture), and the layer alone. Each band reads its pictures at the material's own UV scales.
# The shape keeps its place in the list with its first band; the others follow the model's shapes. Sharp at a triangle's edge where the game is smooth.
BANDS = (0.0, 0.25, 0.5, 0.75, 1.0)
_height = {}


def picture_height(name, channel, default=0.5):
    """a picture's mean of one channel (0..1): a height kept in it (a terrain layer's alpha, a RAH picture's blue), once per picture"""
    key = (name, channel)
    if key not in _height:
        try:
            from PIL import Image
            import numpy as np
            px = np.asarray(Image.open(io.BytesIO(texture(name)[0])).convert("RGBA"), dtype=np.float32) / 255.0
            _height[key] = float(px[..., channel].mean())
        except Exception:
            _height[key] = default
    return _height[key]


def terra_bands(shapes, terras):
    """the game's terrain blend (oot/bfres.py `terra_blend`: graph 1308668942, 176 materials, Hyrule Castle's garden among them): each
    point's red colour and the ground picture's height choose how much of a terrain layer (grass) shows over the material's own picture.
    The viewer has one picture per shape, so each triangle goes to the nearest of BANDS by its points' mean: none (the own picture),
    all (the layer, tinted as the game tints it) or "own%layer%amount%tiles" between (web/js/materials.js blendPicture). The edges
    between bands are a triangle's edge, not the game's smooth fade.
    Two layers (TERRA_PAIR_GRAPH, the castle's lower garden): the own picture is a layer too ("own" in the blend), its height that of
    the layer "own_height", and the parts that are all own picture carry its colour ("own_tint")."""
    import numpy as np
    out, extra = list(shapes), []
    for i, (s, (t, c)) in enumerate(zip(shapes, terras)):
        nv, tex = s[0], s[2]
        pair = bool(t) and "own" in t and tex == f"MaterialAlb#{t['own']}"
        if not t or len(c) != nv or not tex or tex.startswith("@") or (not pair and any(ch in tex for ch in "%^~#")): continue
        if pair: hg = picture_height(f"MaterialAlb#{t['own_height']}", 3)
        else:
            own = tex.split("*")[1] if "*" in tex else tex
            rah = own[:-4] + "_RAH" if own.endswith("_Alb") and bfres.HAVE and bfres.HAVE(own[:-4] + "_RAH") else None
            hg = picture_height(rah, 2) if rah else 0.5
        own_name = tex + (f"~{t['own_tint']}" if pair and t["own_tint"] else "")
        hl = picture_height(f"MaterialAlb#{t['height_layer']}", 3)
        x = (np.asarray(c, dtype=np.float32) - 0.5) * t["s3"] + (hg - 0.5) * t["s2"] + t["s0"]
        w = np.clip((hl - x) / min(max(t["s1"], 0.01), 1.0), 0.0, 1.0)
        idx = np.frombuffer(s[7], dtype=np.uint32).reshape(-1, 3)
        band = np.abs(w[idx].mean(axis=1)[:, None] - np.array(BANDS)[None, :]).argmin(axis=1)
        if (band == 0).all():
            if own_name != tex: out[i] = s[:2] + (own_name,) + s[3:]
            continue
        layer = f"MaterialAlb#{t['layer']}"
        tiles = max(1, round(t["k0"] / t["k1"]))
        pos, nrm = np.frombuffer(s[4], dtype=np.float32).reshape(-1, 3), np.frombuffer(s[5], dtype=np.int8).reshape(-1, 3)
        uv = np.frombuffer(s[6], dtype=np.float32).reshape(-1, 2)
        bk = np.frombuffer(s[8], dtype=np.float32).reshape(-1, 2) if s[8] else None
        made = []
        for b in range(len(BANDS)):
            tri = idx[band == b]
            if not len(tri): continue
            used, remap = np.unique(tri, return_inverse=True)
            if b == 0: name, k = own_name, t["k1"]
            elif b == len(BANDS) - 1: name, k = layer + (f"~{t['tint']}" if t["tint"] else ""), t["k0"]
            else: name, k = f"{tex}%{layer}%{BANDS[b]:g}%{tiles}", t["k1"]
            made.append((len(used), s[1], name, s[3], pos[used].tobytes(), nrm[used].tobytes(), (uv[used] * k).astype(np.float32).tobytes(),
                         remap.astype(np.uint32).tobytes(), bk[used].tobytes() if bk is not None else b""))
        out[i] = made[0]
        extra += made[1:]
    return out + extra


_grey = {}


def is_grey(name):
    """is this colour picture a grey one (a carving's light and dark, no colour of its own)? Its mean saturation is under 0.08.
    Worked out once per picture, from the picture itself."""
    if name not in _grey:
        try:
            from PIL import Image
            import numpy as np
            px = np.asarray(Image.open(io.BytesIO(texture(name)[0])).convert("RGB"), dtype=np.float32) / 255.0
            mx, mn = px.max(axis=2), px.min(axis=2)
            _grey[name] = bool((np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)).mean() < 0.08)
        except Exception:
            _grey[name] = False
    return _grey[name]


def mixed_colour(tex, mixed):
    """the colour of a shape whose material mixes several pictures (oot/bfres.py `mixed`): when the first is a grey carving, the
    last coloured one after it, laid over the piece `scale` times and darkened by the carving: "<colour>*<carving>*<scale>" (the
    viewer makes one picture of the two: web/js/materials.js). Else the first picture, as before. Not the game's exact formula,
    which is not decoded: the same pictures, the same scale, multiplied."""
    if not mixed or not tex or tex.startswith("@"): return tex
    albs, scale, amount = (tuple(mixed) + (None,))[:3]
    if albs[0] != tex: return tex
    # (the graph that multiplies, read from the game's shader (oot/bfres.py MULTIPLY_GRAPH): the last colour picture over the first, `amount` of it,
    # whether or not the first is grey: "<colour>*<first>*<scale>*<amount>", the amount left off at 1. The Spirit Temple's Wall Deco C 01, 2026-11-18)
    if amount is not None:
        if amount < 0.01: return tex
        k = f"{max(1.0, min(16.0, scale)):g}"
        return f"{albs[-1]}*{albs[0]}*{k}" + ("" if amount >= 0.995 else f"*{round(amount, 3):g}")
    if not is_grey(albs[0]): return tex
    colour = next((n for n in reversed(albs[1:]) if not is_grey(n)), None)
    return f"{colour}*{albs[0]}*{max(1.0, min(16.0, scale)):g}" if colour else tex


MESH_CACHE = os.path.join(HERE, "cache", "mesh")   # (decoded models kept between runs: reading one takes 10 to 100 ms in Python and a set has hundreds)
_mesh_dir = []


def mesh_dir():
    """the folder of kept models for THIS code and THIS game: its name is a stamp of everything a kept model depends on besides its own file (the
    readers oot/bfres.py, oot/packed.py and oot/bntx.py, the functions here that make it, the picture size, the game's folder and which pictures it has).
    Any of them changed: a new folder, and the old ones are taken away (they would never be read again)."""
    if not _mesh_dir:
        import hashlib
        import inspect
        import shutil
        h = hashlib.sha1(f"{os.path.normcase(game.romfs)}|{TEX_DIM}|{os.stat(game.path('Tex')).st_mtime_ns}".encode())
        for f in ("bfres.py", "packed.py", "bntx.py"):
            with open(os.path.join(HERE, "oot", f), "rb") as fh: h.update(fh.read())
        try:
            for fn in (model_shapes, stand_ins, leaves, terra_bands, picture_height, mixed_colour, is_grey, mesh_kept, mesh_keep): h.update(inspect.getsource(fn).encode())
        except (OSError, TypeError):      # (no source to read: this whole file)
            with open(os.path.abspath(__file__), "rb") as fh: h.update(fh.read())
        d = os.path.join(MESH_CACHE, h.hexdigest()[:16])
        try:
            for other in os.listdir(MESH_CACHE):
                if other != os.path.basename(d): shutil.rmtree(os.path.join(MESH_CACHE, other), ignore_errors=True)
        except OSError:
            pass
        os.makedirs(d, exist_ok=True)
        _mesh_dir.append(d)
    return _mesh_dir[0]


def _mesh_file(rel):
    import hashlib
    st = os.stat(game.path(rel))
    return os.path.join(mesh_dir(), hashlib.sha1(f"{rel}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest() + ".bin")


def mesh_kept(rel):
    """(shapes, stand-ins) of a model kept by mesh_keep, or None when there is none (or it cannot be read: it is made again)"""
    try:
        with open(_mesh_file(rel), "rb") as f: data = zstd.decompress(f.read())
        n = struct.unpack_from("<I", data, 0)[0]
        head = json.loads(data[4: 4 + n])
        if head["none"]: return None, head["subs"]
        at, shapes = 4 + n, []
        for nv, mat, tex, nmap, sizes in head["shapes"]:
            blobs = []
            for size in sizes:
                blobs.append(data[at: at + size])
                at += size
            shapes.append((nv, mat, tex, nmap) + tuple(blobs))
        return (shapes, head["subs"]) if at == len(data) else None
    except Exception:
        return None


def mesh_keep(rel, shapes, subs):
    """keeps a model's shapes (model_shapes' own tuples, or None: packed shapes that failed to decode) and the stand-ins it named, for the next run:
    u32 length of a JSON head, the head, then each shape's five byte strings one after another; zstd. Nothing is kept when the head would not come
    back the same (a material that is not a plain number or name)."""
    try:
        head = {"none": shapes is None, "subs": subs, "shapes": [[s[0], s[1], s[2], s[3], [len(b) for b in s[4:]]] for s in shapes or []]}
        js = json.dumps(head).encode()
        back = json.loads(js)
        if back != head or any(type(v) is not type(w) for a, b in zip(back["shapes"], head["shapes"]) for v, w in zip(a[:4], b[:4])): return
        path = _mesh_file(rel)
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
        with open(tmp, "wb") as f: f.write(zstd.compress(struct.pack("<I", len(js)) + js + b"".join(b for s in shapes or [] for b in s[4:]), level=1))
        os.replace(tmp, path)
    except Exception as e:      # (a full disk, a folder that cannot be written: the model is simply read again next time)
        sys.stderr.write(f"model {rel} not kept: {type(e).__name__} {e}\n")


CUT_REL, CUT_MODELS = "@cut/", {}      # (the cut copies' models the view asks for: the hole drawn where the build makes it, oot/cut.py view_names)


def model_shapes(rel):
    """A model's shapes (most detailed level): (vertices, material, texture name, then as typed-array bytes: float32
    positions, int8 normals, float32 UVs, uint32 indices). Read once per run, and kept on disk between runs (mesh_keep)."""
    with lock:
        if rel in _meshes: return _meshes[rel]
    kept = None if rel.startswith(CUT_REL) else mesh_kept(rel)      # (a cut copy's model: made by this run, never kept on disk)
    if kept is not None:
        STAND_INS.update(kept[1])
        with lock: _meshes[rel] = kept[0]
        return kept[0]
    shapes, modes_of, names_of, terras, missing, whole = [], [], [], [], [], False
    try:
        for s in bfres.read(CUT_MODELS[rel] if rel.startswith(CUT_REL) else game.read(rel)[0]):
            names_of.append(s["name"])
            terras.append((s.get("terra"), s.get("blend_c") or []))
            pos = array("f", [c for p in s["positions"] for c in p])
            nrm = array("b", [max(-127, min(127, round(c * 127))) for n in s["normals"] for c in n]) if s["normals"] \
                else array("b", [0, 127, 0] * len(s["positions"]))
            uv = array("f", [c for u in s["uvs"] for c in u]) if s["uvs"] else array("f", [0.0] * (2 * len(s["positions"])))
            bk = array("f", [c for u in s["bake_uvs"] for c in u]).tobytes() if len(s["bake_uvs"]) == len(s["positions"]) else b""
            shapes.append((len(s["positions"]), s["material"], mixed_colour(s["texture"], s.get("mixed")), s["normal_map"], pos.tobytes(), nrm.tobytes(), uv.tobytes(),
                           array("I", s["indices"]).tobytes(), bk))
            modes_of.append(s.get("mode") or "")
        missing = [s[2][len("@missing:"):] for s in shapes if s[2].startswith("@missing:")]
        shapes = stand_ins(shapes, modes_of)
        shapes = leaves(shapes, names_of)
        shapes = terra_bands(shapes, terras)
        whole = True
    except bfres.Packed:
        shapes, whole = None, True   # (a packed shape that failed to decode: the viewer draws its box and says why)
    except Exception as e:   # (a model this reader can't read: the viewer draws its box)
        sys.stderr.write(f"model {rel}: {type(e).__name__} {e}\n")
    if whole and not rel.startswith(CUT_REL): mesh_keep(rel, shapes, {n: STAND_INS[n] for n in missing if n in STAND_INS})   # (a model that failed is read again next run, and says so again)
    with lock:
        _meshes[rel] = shapes
    return shapes


_matnames = {}


def material_names_of(rel):
    """a model file's material names by index (cached)"""
    if rel not in _matnames:
        try: _matnames[rel] = bfres.material_names(game.read(rel)[0])
        except Exception: _matnames[rel] = []
    return _matnames[rel]


_tints = {}


def surface_tints_of(rel):
    """a model file's ice materials and their colour (bfres.surface_tints, cached)"""
    if rel not in _tints:
        try: _tints[rel] = bfres.surface_tints(game, game.read(rel)[0])
        except Exception: _tints[rel] = {}
    return _tints[rel]


def effect_shape(t, lk, index, chunks, size):
    """index[t]: one shape, the mesh an effect draws (oot/vfxmesh.py), with its glow picture ("@glow:<name>": web/js/materials.js); returns the new size"""
    m = lk["mesh"]
    n = len(m["pos"])
    pos = array("f", [c for p in m["pos"] for c in p]).tobytes()
    nrm = array("b", [max(-127, min(127, round(c * 127))) for v in m["nrm"] for c in v]).tobytes() if len(m.get("nrm") or []) == n \
        else array("b", [0, 0, 127] * n).tobytes()
    uv = array("f", [c for v in m["uv"] for c in v[:2]]).tobytes() if len(m.get("uv") or []) == n else array("f", [0.0] * (2 * n)).tobytes()
    idx = array("I", m["idx"]).tobytes()
    rec = {"v": n, "m": 0, "tex": lk["tex"], "nmap": "", "n": len(m["idx"])}
    for name, b in (("pos", pos), ("nrm", nrm), ("uv", uv), ("idx", idx)):
        rec[name] = size
        chunks.append(b)
        size += len(b)
        pad = -size % 4
        if pad: chunks.append(b"\0" * pad); size += pad
    index[t] = [rec]
    return size


def models(area, key, extra=()):
    """Every model the set's objects use, in one response: u32 length of a JSON index, the index, then the data.
    Index: {"shapes": {type: [{v, m, tex, nmap, pos, nrm, uv, idx, n, bk}]}, "packed": [type]}: vertex count, material,
    colour texture and normal map names ("" none), byte offsets, index count; packed: types whose packed shapes failed to decode (bfres.Packed).
    `extra`: more types (added objects not in the layout); with `area`/`set` empty, only those."""
    data = json.loads(layout(area, key)) if area or key else {"actors": []}
    cat = catalog()
    index, packed, chunks, size = {}, [], [], 0
    for t in sorted({a["type"] for a in data["actors"]} | set(extra)):
        rel, base_t = cat.model.get(t), t
        if rel is None and cut.base_of(t):      # (a cut copy this run made: its own model, the base's materials and looks)
            got = cut.model_of(t)
            if got is not None:
                rel, base_t = CUT_REL + t, cut.base_of(t)
                with lock:
                    if len(CUT_MODELS) > 64:      # (the oldest go, with their decoded shapes)
                        for k in list(CUT_MODELS)[:32]: CUT_MODELS.pop(k, None); _meshes.pop(k, None)
                    CUT_MODELS[rel] = got[0]
        if rel is None:
            lk = markers.look(game, t)      # (no model: a piece the game draws with its effect's mesh, a fairy note's marking. oot/markers.py LOOKS)
            if lk: size = effect_shape(t, lk, index, chunks, size)
            continue
        entry, shapes = [], model_shapes(rel)
        if shapes is None:
            packed.append(t)
            continue
        lk = variant.look(game, base_t)      # (the kind's own look: a White Wolfos's pictures, a Bubble's colour. oot/variant.py)
        ice = surface_tints_of(cat.model.get(base_t, rel))      # (an ice material: the game's two ice colours over its grey picture. bfres.ICE_GRAPH)
        mnames = material_names_of(cat.model.get(base_t, rel)) if lk["tex"] or lk["tint"] or lk["eye"] or ice else []
        for nv, mat, tex, nmap, pos, nrm, uv, idx, bk in shapes:
            mn = mnames[mat] if isinstance(mat, int) and 0 <= mat < len(mnames) else ""
            if mn in lk["tex"] and tex and not tex.startswith("@"):
                tex = lk["tex"][mn]
                n2 = tex.replace("_Alb", "_Nrm")
                if n2 != tex and os.path.exists(game.path(f"Tex/{n2}.bntx.zs")): nmap = n2
            if mn in lk["eye"] and tex.startswith("@eye:"): tex = bfres.eye_name(tex, **lk["eye"][mn])      # (the kind's own eye colour: four Kokiri girls share one model)
            if mn in lk["tint"] and tex and not tex.startswith("@"): tex = tex + "~" + lk["tint"][mn]      # ("picture~rrggbb": the viewer multiplies the picture by the colour)
            elif mn in ice and tex and not tex.startswith("@") and "~" not in tex and "*" not in tex: tex = tex + "~" + ice[mn]
            rec = {"v": nv, "m": mat, "tex": tex if tex.startswith("@") or tex and os.path.exists(game.path(f"Tex/{tex.split('~')[0].split('*')[0].split('^')[0].split('%')[0].split('#')[0]}.bntx.zs")) else "",      # ("a*b*scale": a mixed colour, mixed_colour above)
                   "nmap": nmap if nmap and os.path.exists(game.path(f"Tex/{nmap}.bntx.zs")) else "",
                   "n": len(idx) // 4}
            for name, b in (("pos", pos), ("nrm", nrm), ("uv", uv), ("idx", idx)) + ((("bk", bk),) if bk else ()):
                rec[name] = size
                chunks.append(b)
                size += len(b)
                pad = -size % 4
                if pad: chunks.append(b"\0" * pad); size += pad
            entry.append(rec)
        if entry: index[t] = entry
    head = json.dumps({"shapes": index, "packed": packed}).encode()
    head += b" " * (-len(head) % 4)
    return struct.pack("<I", len(head)) + head + b"".join(chunks)


_terrain = {}   # terrain scene -> its response body (b"": none)


def terrain_data(set_name):
    """The set's terrain at full resolution (oot.terrain.tiles): u32 length of a JSON header, the header, then the
    blobs, each 4-aligned; the header's "h" and "m" become byte offsets after the header. b"" when there is none."""
    name = terrain.scene_name(game, set_name)
    if not name: return b""
    with lock:
        if name in _terrain: return _terrain[name]
    head, blobs = terrain.tiles(game, name)
    body = b""
    if head["tiles"]:
        offsets, at = [], 0
        for b in blobs:
            offsets.append(at)
            at += len(b) + (-len(b) % 4)
        for tile in head["tiles"]: tile["h"], tile["m"] = offsets[tile["h"]], offsets[tile["m"]]
        js = json.dumps(head).encode()
        js += b" " * (-len(js) % 4)
        body = gzip.compress(struct.pack("<I", len(js)) + js + b"".join(b + bytes(-len(b) % 4) for b in blobs), 1)
    with lock: _terrain[name] = body   # (gzipped: Hyrule Field is 116 MB raw, 38 MB packed)
    return body


_tex_files = {}


def texture_file(name):
    """a texture file's bytes; the big array ones (MaterialAlb: 59 MB) kept, as their layers are asked for one by one"""
    with lock:
        if name in _tex_files: return _tex_files[name]
    d = game.read(f"Tex/{name}.bntx.zs")[0]
    if len(d) > 8 << 20:
        with lock: _tex_files[name] = d
    return d


BIG_DIM = 1024   # (the Model Viewer's: one model filling the screen, its pictures at the game's own size (a character's are 768); kept beside the small ones)


def texture(name, big=False):
    """(PNG bytes, alpha cut?) of Tex/<name>.bntx.zs, decoded once and kept in TEX_CACHE. big: up to BIG_DIM px, not TEX_DIM"""
    if not re.fullmatch(r"[\w.\-]+(#\d+)?", name): raise KeyError(name)
    dim = BIG_DIM if big else ARRAY_DIM if "#" in name else TEX_DIM
    safe = name.replace("#", "@") + (f".{dim}" if dim != TEX_DIM else "")
    png, cut = os.path.join(TEX_CACHE, safe + ".png"), os.path.join(TEX_CACHE, safe + ".cut")
    if not os.path.exists(png):
        from PIL import Image
        import numpy as np
        file, _, layer = name.partition("#")   # (<array texture>#<layer>)
        w, h, px = bntx.decode(texture_file(file), dim, int(layer or 0))
        if re.search(r"_Nrm(\.\d+)?$", file):   # (normal map: X and Y stored, Z rebuilt; ASTC keeps Y in alpha)
            px4 = np.frombuffer(px, np.uint8).reshape(h, w, 4).astype(np.float32) / 127.5 - 1
            x = px4[..., 0]
            y = px4[..., 1] if bntx.info(texture_file(file))["format"] >> 8 == 0x1E else px4[..., 3]
            z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
            px = (np.stack([x, y, z, np.ones_like(x)], -1) * 127.5 + 127.5).clip(0, 255).astype(np.uint8).tobytes()
        a = np.frombuffer(px, np.uint8)[3::4]
        holes = (a < 128).mean() > 0.02 and "#" not in name   # (an array layer's alpha is blend data)
        buf = io.BytesIO()
        Image.frombytes("RGBA", (w, h), px).save(buf, "PNG", compress_level=1)
        os.makedirs(TEX_CACHE, exist_ok=True)
        if holes: open(cut, "wb").close()
        tmp = png + f".{threading.get_ident()}.tmp"
        with open(tmp, "wb") as f: f.write(buf.getvalue())
        os.replace(tmp, png)
    with open(png, "rb") as f:
        return f.read(), os.path.exists(cut)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):   # (quiet: errors only)
        if args and str(args[1])[:1] in "45": sys.stderr.write("%s\n" % (fmt % args))

    def send(self, code, body, ctype, headers=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers: self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, obj):
        self.send(code, json.dumps(obj).encode(), "application/json")

    def error(self, status, code, message=""):
        self.send_json(status, {"error": code, "message": message or code})

    def host_ok(self):
        """the Host header names this server (127.0.0.1 or localhost, this port): no DNS rebinding"""
        port = self.server.server_address[1]
        if self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}"): return True
        self.error(403, "bad-host", "requests must be addressed to 127.0.0.1 or localhost on this port")
        return False

    def call(self, fn, q, body):
        try:
            status, obj = fn(q, body)
        except ApiError as e:   # (extra fields, e.g. a conflict's current rev or a refused build's problems)
            return self.send_json(e.status, {"error": e.code, "message": e.message, **getattr(e, "extra", {})})
        except Exception as e:
            if not GAME_OK: return self.error(503, "no-game", NO_GAME)
            sys.stderr.write(f"{self.command} {self.path}:\n{traceback.format_exc()}")
            errlog.note(f"{self.command} {self.path}", e)      # (kept for a bug report: Options > Report a Bug, oot/routes_report.py)
            return self.error(500, "internal", f"{type(e).__name__}: {e}")
        if isinstance(obj, (bytes, bytearray)): return self.send(status, bytes(obj), getattr(obj, "ctype", "application/octet-stream"), getattr(obj, "headers", ()))
        if isinstance(obj, progress.Stream): return self.stream(status, obj)
        body = json.dumps(obj).encode()
        if len(body) > 256 << 10 and "gzip" in self.headers.get("Accept-Encoding", ""):   # (the whole-game catalogue: 5 MB)
            return self.send(status, gzip.compress(body, 3), "application/json", [("Content-Encoding", "gzip")])
        return self.send(status, body, "application/json")

    def stream(self, status, s):
        """a route's live steps (oot/progress.py), a line each as they happen; no length, the answer ends when the connection closes"""
        self.send_response(status)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.close_connection = True

        def write(line):
            self.wfile.write(line.encode())
            self.wfile.flush()
        s.run(write)

    def do_POST(self):
        if not self.host_ok(): return
        port = self.server.server_address[1]
        origin = self.headers.get("Origin")
        if origin is not None and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return self.error(403, "bad-origin", "POSTs are only accepted from the editor's own page")
        if not hmac.compare_digest(self.headers.get("X-Editor-Token", ""), TOKEN):
            return self.error(403, "bad-token", "missing or wrong X-Editor-Token (GET /api/session)")
        url = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.error(400, "bad-length", "Content-Length is not a number")
        if n < 0: return self.error(400, "bad-length", "negative Content-Length")
        if n > MAX_BODY: return self.error(413, "too-large", f"the body is over {MAX_BODY >> 20} MB")
        raw = self.rfile.read(n) if n else b""
        body = None
        if raw:
            if (self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json"):
                return self.error(415, "not-json", "POST bodies must be application/json")
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as e:
                return self.error(400, "bad-json", f"the body is not valid JSON: {e}")
        fn = ROUTES.get(("POST", url.path))
        if fn is None: return self.error(404, "no-route", f"no POST route {url.path}")
        return self.call(fn, q, body)

    def do_GET(self):
        if not self.host_ok(): return
        url = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            if url.path == "/api/areas":
                return self.send(200, json.dumps(areas_list()).encode(), "application/json")
            if url.path == "/api/layout":
                return self.send(200, layout(q["area"], q["set"]), "application/json")
            if url.path == "/api/models":
                extra = [t for t in q.get("types", "").split(",") if t]
                if any(not re.fullmatch(r"[\w.\-]+", t) for t in extra): raise KeyError("types")
                area, key = (q.get("area", ""), q.get("set", "")) if extra else (q["area"], q["set"])
                return self.send(200, gzip.compress(models(area, key, extra), 1), "application/octet-stream",
                                 [("Content-Encoding", "gzip")])   # (65 MB raw for Kokiri Forest: too big for one read)
            if url.path == "/api/env":
                e = env.area_env(game, q["set"])
                return self.send(200, json.dumps(e).encode(), "application/json") if e else self.send(204, b"", "application/json")
            if url.path == "/api/terrain":
                body = terrain_data(q["set"])
                return self.send(200 if body else 204, body, "application/octet-stream", [("Content-Encoding", "gzip")] if body else ())
            if url.path == "/api/bake":
                return self.send(200, json.dumps(bake_summary(q["set"])).encode(), "application/json")
            if url.path == "/api/probes":
                return self.send(200, probes(q["area"], q["set"]), "application/json")
            if url.path == "/api/baketex":
                return self.send(200, bake_texture(q["name"]), "application/octet-stream", [("Content-Encoding", "gzip")])
            if url.path == "/api/tex":
                try:
                    png, cut = texture(q["name"], q.get("big") == "1")
                except (FileNotFoundError, ValueError) as e:
                    return self.send(404, str(e).encode(), "text/plain")
                return self.send(200, png, "image/png", [("X-Alpha-Cut", "1" if cut else "0")])
        except (KeyError, StopIteration) as e:
            return self.error(404, "not-found", f"not found: {e}")
        except Exception as e:      # (an answer, not a dropped connection: the page said only "Failed to fetch")
            if not GAME_OK: return self.error(503, "no-game", NO_GAME)
            sys.stderr.write(f"GET {self.path}:\n{traceback.format_exc()}")
            errlog.note(f"GET {self.path}", e)
            return self.error(500, "internal", f"{type(e).__name__}: {e}")
        fn = ROUTES.get(("GET", url.path))
        if fn is not None: return self.call(fn, q, None)
        if url.path.startswith("/api/"): return self.error(404, "no-route", f"no GET route {url.path}")
        rel = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        path = os.path.normpath(os.path.join(WEB, rel))
        if not path.startswith(WEB) or not os.path.isfile(path):
            return self.send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".js"): ctype = "text/javascript"
        with open(path, "rb") as f:
            self.send(200, f.read(), ctype)


_bake = {}


def bake_summary(set_name):
    with lock:
        if set_name in _bake: return _bake[set_name]
    s = bake.summary(game, set_name)
    s["inst"] = {f"0x{int(h):016x}": v for h, v in s["inst"].items()}   # (as the layout writes object IDs)
    with lock:
        _bake[set_name] = s
    return s


_probes = {}


def probes(area, key):
    """{hash: the 28 probe values at the object's centre} for the set's objects that have a model (characters and
    other things with no lightmap are lit by these); objects outside the probe grid are left out"""
    with lock:
        if (area, key) in _probes: return _probes[(area, key)]
    data = json.loads(layout(area, key))
    bounds = data.get("bounds", {})
    acts = [a for a in data["actors"] if a["type"] in bounds]
    # (the centre: the model box's middle height, scaled; at least 0.3 m up so a probe under the floor isn't picked)
    pts = []
    for a in acts:
        lo, hi = bounds[a["type"]]
        pts.append([a["p"][0], a["p"][1] + max(0.3, (lo[1] + hi[1]) / 2 * a["s"][1]), a["p"][2]])
    vals = bake.probes_at(game, key, pts)
    body = json.dumps({a["hash"]: [round(float(x), 4) for x in v] for a, v in zip(acts, vals) if v is not None}).encode()
    with lock:
        _probes[(area, key)] = body
    return body


BAKE_CACHE = os.path.join(HERE, "cache", "bake")


def bake_texture(name):
    """the light texture's GPU blocks, gzipped, made once and kept in BAKE_CACHE"""
    if not re.fullmatch(r"RBake_[\w]+", name): raise KeyError(name)
    path = os.path.join(BAKE_CACHE, name + ".bin.gz")
    if not os.path.exists(path):
        body = gzip.compress(bake.texture_blocks(game, name), 1)
        os.makedirs(BAKE_CACHE, exist_ok=True)
        with open(path + ".part", "wb") as f: f.write(body)
        os.replace(path + ".part", path)
    with open(path, "rb") as f: return f.read()


_running = [0.0, False]


PLAY_LAUNCHER = [None]   # (tests put a stand-in here before api_routes(): they never start the real game)


def game_running():
    """the chosen game (oot/runner.py: HeyListen.exe or hookshot.exe) is running (checked at most every 3 s): it may have the mod's files open"""
    with lock:
        if time.time() - _running[0] < 3: return _running[1]
    try:
        from oot import runner
        exe = runner.current()["process"] or "hookshot.exe"
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH", "/FO", "CSV"], capture_output=True,
                             text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        running = exe.lower() in out.lower()
    except (OSError, subprocess.SubprocessError):
        running = False
    with lock:
        _running[:] = [time.time(), running]
    return running


def areas_list():
    """level.areas(), with the playground's area marked {"playground": {"name", "set", "api"}}: the picker can offer
    it as "Playground" (opening that set; GET /api/playground has the rest)"""
    from oot import play
    out, pg = level.areas(game), play.PLAYGROUND
    for a in out:
        if a["name"] == pg["area"]: a["playground"] = {"name": pg["name"], "set": pg["set"], "api": "/api/playground"}
    return out


def api_routes(store=None):
    """the editor's core routes (tasks/README.md 2.2); `store`: an oot.project.Store (tests pass one in a temporary folder)"""
    from oot import catalog as catalogue, project, schema
    store = store or project.Store(game=game)
    know = schema.Knowledge(game).start()   # (the whole-game index: built or loaded in the background)
    for key, fn in {**schema.routes(ApiError, know), **catalogue.routes(ApiError, know)}.items(): ROUTES[key] = fn

    def session(q, body):
        return 200, {"token": TOKEN, "apiVersion": API_VERSION, "gameRunning": game_running(),
                     "installAllowed": project.install_allowed(store.root), "outFolder": store.out,
                     "playtest": store.playtest_state()}

    ROUTES[("GET", "/api/session")] = session
    for key, fn in project.routes(ApiError, lambda: game_running(), store).items(): ROUTES[key] = fn
    from oot import mymods as _mymods, savegame as _savegame      # (My mods: the mods folder as cards; the save editor: oot/savegame.py)
    for key, fn in _mymods.routes(ApiError, lambda: game_running(), store).items(): ROUTES[key] = fn
    for key, fn in _savegame.routes(ApiError, lambda: game_running()).items(): ROUTES[key] = fn
    # (changing the RUNNING game (its memory, the recomp's commands, Teleport) is not the editor's: a separate testing tool does that;
    # a design decision, 2026-11-18: the editor keeps only what can be edited in the save file)
    from oot import kit, play, native, level
    from oot import build as _build, where, appear, tiers, anim, trigger, capture, flags as _flags, multi as multi_, toolbox as _toolbox
    for key, fn in trigger.routes(ApiError).items(): ROUTES[key] = fn
    for key, fn in where.routes(ApiError).items(): ROUTES[key] = fn
    from oot import loadzone as _loadzone
    for key, fn in _loadzone.routes(ApiError, game).items(): ROUTES[key] = fn      # (GET /api/loadzones: where a Load Zone can lead)
    from oot import voxels as _voxels
    for key, fn in _voxels.routes(ApiError, game).items(): ROUTES[key] = fn        # (GET /api/voxels: the game's voxel cubes, for Hidden Boxes & Wires)
    from oot import changeable as _changeable
    for key, fn in _changeable.routes(ApiError, game).items(): ROUTES[key] = fn
    from oot import enemyset as _enemyset, options as _options, items as _items, area as _area, brain as _brain
    for key, fn in _brain.routes(ApiError, game).items(): ROUTES[key] = fn
    for key, fn in _area.routes(ApiError, game).items(): ROUTES[key] = fn
    from oot import chestmem as _chestmem
    for key, fn in _chestmem.routes(ApiError, game, lambda: _build.Builder(game)).items(): ROUTES[key] = fn
    from oot import objlight as _objlight      # (GET /api/objlight: what each object's Light choice can do)
    for key, fn in _objlight.routes(ApiError, game, lambda: _build.Builder(game).index).items(): ROUTES[key] = fn
    for key, fn in _items.routes(ApiError).items(): ROUTES[key] = fn
    for key, fn in _enemyset.routes(ApiError, game).items(): ROUTES[key] = fn
    from oot import water as _water
    for key, fn in _water.routes(ApiError).items(): ROUTES[key] = fn
    for key, fn in _flags.routes(ApiError, game).items(): ROUTES[key] = fn
    for key, fn in capture.routes(ApiError, game, lambda: _build.Builder(game).types).items(): ROUTES[key] = fn
    for key, fn in anim.routes(ApiError, game).items(): ROUTES[key] = fn
    from oot import people as _people   # (the People tab: one tile per character the builder can copy)
    from oot import story as _story     # (the story flags a character's speech can wait for)
    for key, fn in _story.routes(ApiError, game).items(): ROUTES[key] = fn
    from oot import lit as _lit         # (the dark-indoors mark: which pieces' models take their light from the baked pictures)
    from oot import collision as _collision      # (the collision mark: a piece that is not solid all over, checked from its files; after the toolbox's tabs)
    from oot import fullrooms as _fullrooms      # (Full Rooms: each room of the game with what is in it, kit/rooms_full.json; its parts when one is picked)
    for key, fn in _fullrooms.routes(ApiError).items(): ROUTES[key] = fn
    for key, fn in kit.routes(ApiError, decorate=lambda k: _collision.decorate(_lit.decorate(_people.decorate(_toolbox.decorate(tiers.decorate(multi_.decorate(_options.decorate(appear.decorate(_items.decorate(kit.decorate_drops(capture.decorate(where.decorate(_enemyset.decorate(_fullrooms.decorate(k), game), _build.Builder(game).index))))))))), game, catalog()), game, catalog()), game, catalog())).items(): ROUTES[key] = fn
    for key, fn in tiers.routes(ApiError, kit.load).items(): ROUTES[key] = fn
    for key, fn in native.routes(ApiError, game, kit.load, lambda: {a["name"] for a in level.areas(game)}).items(): ROUTES[key] = fn

    def sign(q, body):
        """GET /api/sign?type=: what the sign text box needs (MAKER.md 7): whether this type takes text, the game's
        limits for it (`msbt.SIGN_LIMITS`: lines per page, pages, perLine, chars), `writer` (always true now),
        and how proven it is"""
        t = q.get("type", "")
        if not kit.TYPE_RX.fullmatch(t): raise ApiError(400, "bad-type", "type= must be a game type name")
        from oot import build
        lim = build.sign_limits(store.game, t)
        return 200, {"type": t, "sign": lim is not None, "limits": lim, "writer": True, "proven": "no",
                     "change": {"op": "text", "set": "<Area>/<Set>", "hash": "0x...", "text": "..."}}
    ROUTES[("GET", "/api/sign")] = sign

    def shops_route(q, body):
        """GET /api/shops: every shop of the game and everything the game sells (kit/shops.json, oot/shops.py): {"goods": [{actor, name, price, board, placed}],
        "shops": [{area, set, keeper, hash, shop, name, age, version, p, items: [{hash, actor, index}]}]}"""
        from oot import shops as _shops
        return 200, _shops.load()
    ROUTES[("GET", "/api/shops")] = shops_route

    def saved_route(q, body):
        """GET /api/saved: what the save slots remember of the last Play build: {level, slots, rows, kept, done, fresh} (oot/savedstate.py).
        POST /api/saved {"fresh": true, "name": <level>}: Start fresh: every saved outcome of that level starts again from its next Play
        (its flags are renamed: oot/savedflags.start_fresh; no save file is written)."""
        import json as _json
        from oot import savedflags as _sf, savedstate as _ss
        built = os.path.join(store.out, project.PLAYTEST_OUT)
        try:
            with open(os.path.join(built, "build.json"), encoding="utf-8") as f: info = _json.load(f)
            name = info.get("level") or info.get("name")
        except (OSError, ValueError):
            name = None
        if body is not None:
            if not (isinstance(body, dict) and body.get("fresh") is True and isinstance(body.get("name"), str) and body["name"]):
                raise ApiError(400, "bad-request", 'expects {"fresh": true, "name": "<level>"}')
            return 200, {"name": body["name"], "fresh": _sf.start_fresh(body["name"])}
        out = _ss.report(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), _ss.flags_of(built), name)
        out["fresh"] = _sf.fresh_count(name) if name else 0
        out["built"] = os.path.isfile(os.path.join(built, "build.json"))
        return 200, out
    ROUTES[("GET", "/api/saved")] = saved_route
    ROUTES[("POST", "/api/saved")] = saved_route

    def words_route(q, body):
        """GET /api/words?q=<words>: every line of the game's text that holds them, grouped by who speaks (oot/words.py search).
        GET /api/words?file=<message file>: that speaker's lines and conversation tree (oot/words.py speaker).
        GET /api/words?line=<file>&label=<label>: the game's own text of one line.
        GET /api/words?speaker=<actor type>: the speech a placed piece of that type has (oot/words.py speech_of).
        GET /api/words?all=1: every speaker, A to Z ({"everyone": [...]}, oot/words.py everyone)."""
        from oot import words as _words
        if q.get("all"):
            return 200, {"everyone": _words.everyone(game)}
        if q.get("file"):
            out = _words.speaker(game, q["file"])
            if out is None: raise ApiError(404, "no-file", "the game has no such message file")
            return 200, out
        if q.get("line"):
            return 200, {"file": q["line"], "label": q.get("label", ""), "text": _words.line(game, q["line"], q.get("label", "")), "who": _words.who(game, q["line"])}
        if q.get("context"):      # (who says a file's lines, where they stand, and the way through the talk that leads to each line)
            return 200, _words.context(game, q["context"])
        if q.get("speaker"):
            return 200, _words.speech_of(game, q["speaker"])
        return 200, _words.search(game, q.get("q", ""))
    ROUTES[("GET", "/api/words")] = words_route

    def brain_route(q, body):
        """GET /api/brain?type=<actor>: an enemy's fight in plain words: its states and its lists of plans (oot/brainview.py view).
        POST /api/brain {"type": <the placed piece's actor>, "options"?: {<option id>: value}, "ai"?: {edits}}: the same for a placed piece: the game actor
        its answers make it, with its edits shown on its plans (the Brain panel, web/js/edit/brain.js). A wrong edit is a 400 with a plain sentence."""
        from oot import brainview as _bv
        src = body if isinstance(body, dict) else q
        t = src.get("type")
        if not isinstance(t, str) or not t: raise ApiError(400, "bad-request", "type= is the enemy's actor")
        try:
            return 200, _bv.of_piece(game, t, src.get("options") if isinstance(src.get("options"), dict) else None, src.get("ai") if isinstance(src.get("ai"), dict) else None)
        except ValueError as e:
            raise ApiError(400, "bad-edit", str(e))
    ROUTES[("GET", "/api/brain")] = brain_route
    ROUTES[("POST", "/api/brain")] = brain_route

    class _Blob(bytes):
        ctype = "application/octet-stream"
        headers = (("Cache-Control", "max-age=86400"),)
    _talk_png = {}

    def talkbox_route(q, body):
        """GET /api/talkbox: how much fits a speech box, measured from the game's own talk ({lines, longest, font}).
        GET /api/talkbox?font=<name>: one of the game's fonts as plain OpenType. GET /api/talkbox?picture=<name>: one picture of the talk window as PNG
        (oot/talkbox.py: the game's own window art and font, for the Words panel's preview)."""
        from oot import talkbox as _talk
        if q.get("font"):
            try: out = _Blob(_talk.font(game, q["font"]))
            except (KeyError, OSError, ValueError): raise ApiError(404, "no-font", "the game has no such font")
            out.ctype = "font/otf"
            return 200, out
        if q.get("picture"):
            name = q["picture"]
            if name not in _talk.PICTURES: raise ApiError(404, "no-picture", "not a picture of the talk window")
            if name not in _talk_png:
                import io as _io
                from PIL import Image
                w, h, px = _talk.picture(game, name)
                buf = _io.BytesIO()
                Image.frombytes("RGBA", (w, h), px).save(buf, "PNG")
                _talk_png[name] = buf.getvalue()
            out = _Blob(_talk_png[name])
            out.ctype = "image/png"
            return 200, out
        return 200, _talk.fit(game)
    ROUTES[("GET", "/api/talkbox")] = talkbox_route

    def converted(fn):   # (the store's refusals as the API's errors, as project.routes does)
        def run(q, body):
            try:
                return fn(q, body)
            except project.StoreError as e:
                err = ApiError(e.status, e.code, e.message)
                err.extra = e.extra
                raise err
        return run
    for key, fn in play.routes(ApiError, lambda: game_running(), store, launcher=PLAY_LAUNCHER[0]).items():
        ROUTES[key] = converted(fn)
    from oot import runner      # (which game: its mods folder and Play's start, chosen beside Play: oot/runner.py)
    def chosen(fn):
        """POST /api/runner: a game chosen while the one read at the start had no files (a first run) starts the server again to read it
        (restart_soon()); the answer says {"restart": true} and the page loads again once the new server answers"""
        def run(q, body):
            status, out = fn(q, body)
            if not GAME_OK and isinstance(out, dict) and (out.get("current") or {}).get("ok"):
                out["restart"] = restart_soon()
            return status, out
        return run
    for key, fn in runner.routes(ApiError, lambda: game_running()).items():
        ROUTES[key] = chosen(fn) if key[0] == "POST" else fn


def restart_soon():
    """stop main()'s server just after this answer is sent; main() then starts it again in a new process (restart()). False when there is
    no server to stop (the tests' routes)"""
    if _server[0] is None: return False
    RESTART.set()
    threading.Timer(0.3, _server[0].shutdown).start()
    return True


def restart(srv, port):
    """this server again, in a new process on the same port (its socket closed first), reading the game chosen since"""
    srv.server_close()
    print("the game was chosen: starting again to read its files", flush=True)
    return subprocess.Popen([sys.executable, "-X", "utf8", "-I", os.path.abspath(__file__), "--port", str(port), "--no-browser"])


def warm_play():
    """read ahead, in the background, what the first Play would otherwise read while the user waits (~10 s on a test level, 2026-11-16): the
    flag and event scan (oot/refs.py), the whole-game layout index, the actor database and the model shader's table. Each is read once per game folder and
    kept, so a Play started before this is done just waits for the part it needs. A failure here only means the first Play reads it itself."""
    def run():
        time.sleep(3)      # (the page loads first)
        from oot import build, level, probelit, refs
        for what, fn in (("index", lambda: build.Builder(game).index), ("types", lambda: build.Builder(game).types), ("catalog", lambda: level.catalog(game)),
                         ("shader", lambda: (probelit.table(game), probelit.names(game))), ("refs", lambda: refs.index(game))):
            try:
                fn()
            except Exception as e:
                sys.stderr.write(f"warm-up ({what}): {type(e).__name__}: {e}\n")
    threading.Thread(target=run, name="warm-play", daemon=True).start()


def main():
    flight.tee_stderr()      # (the flight recorder keeps the tail of this server's log: oot/flight.py)
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
    api_routes()
    if GAME_OK: warm_play()
    else: print(NO_GAME, flush=True)
    loaded = mount_routes()
    if loaded: print("routes from " + ", ".join(loaded), flush=True)
    ThreadingHTTPServer.allow_reuse_address = False   # (on Windows it lets a second copy share the port)
    # (the page asks for ~100 script files at once; the default backlog of 5 refused some on a busy PC and the page came up half-built)
    ThreadingHTTPServer.request_queue_size = 128
    for port in range(port, port + 10):   # (the next free port when one is taken, e.g. by another copy)
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    else:
        sys.exit("no free port")
    _server[0] = srv
    url = f"http://127.0.0.1:{port}/"
    print(f"map editor at {url} (Ctrl+C stops it)", flush=True)
    window = open_app_window(url) if "--app" in sys.argv else None
    if window is None and "--no-browser" not in sys.argv: webbrowser.open(url)
    if window is not None:   # (its own window: closing it stops the editor, and the one started again for a chosen game: restart_soon())
        again, held = [], threading.Lock()

        def serve():
            srv.serve_forever()
            with held:
                if RESTART.is_set() and window.poll() is None: again.append(restart(srv, port))
        threading.Thread(target=serve, daemon=True).start()
        try:
            window.wait()
        except KeyboardInterrupt:
            pass
        srv.shutdown()
        with held:
            for p in again: p.terminate()
        return
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    if RESTART.is_set():
        p = restart(srv, port)
        try:
            sys.exit(p.wait())
        except KeyboardInterrupt:
            p.terminate()


def open_app_window(url):
    """The editor in its own window (no tabs, no address bar): Chrome (else Edge) in app mode with a profile of its own,
    so it is a separate program on the taskbar and its process ends when the window closes. None when neither is found.
    Private (a design decision, 2026-11-12): never signed in, no sync, no background calls, no reports; Chrome first because Edge
    signs a new profile in to the Windows Microsoft account by itself. The profile holds only the editor's own
    localStorage (settings, recent pieces, the unsaved-work backup)."""
    roots = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    exes = [os.path.join(r, *p) for p in (("Google", "Chrome", "Application", "chrome.exe"),
                                          ("Microsoft", "Edge", "Application", "msedge.exe")) for r in roots if r]
    exe = next((e for e in exes if os.path.isfile(e)), None)
    if exe is None: return None
    profile = os.path.join(os.environ.get("LOCALAPPDATA", os.path.dirname(os.path.abspath(__file__))), "ZeldaMaker",
                           "window-" + os.path.basename(exe).split(".")[0])
    os.makedirs(profile, exist_ok=True)
    private = ["--disable-sync", "--disable-background-networking", "--disable-component-update",
               "--disable-domain-reliability", "--disable-client-side-phishing-detection", "--disable-breakpad",
               "--metrics-recording-only", "--no-pings", "--disable-default-apps", "--no-service-autorun",
               "--disable-features=Translate,OptimizationHints,MediaRouter,msImplicitSignin,msEdgeShoppingUI"]
    return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
                             "--no-default-browser-check", "--start-maximized", *private])


if __name__ == "__main__":
    main()

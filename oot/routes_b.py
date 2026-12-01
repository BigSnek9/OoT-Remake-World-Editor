"""Server routes for models and materials, mounted by server.py (every oot/routes_*.py's ROUTES).

    POST /api/matmodes  {"types": [type, ...]}  ->  {type: [alpha rule per material index]}
    POST /api/matnames  {"types": [type, ...]}  ->  {type: [material name per material index]} (the "m" of /api/models'
        shape records; the material clips, GET /api/anim?mat=1, name the materials they move)
    POST /api/coverage  {"types": [type, ...]}  ->  {type: share of its actor-database size its decoded shapes cover}
    POST /api/typeinfo  {"types": [type, ...]}  ->  {type: {"bounds": [lo, hi] | null, "role", "model": bool, "base", "file": its model file | null}}
        for objects placed in an area that has none of that type (its size, role and whether it has a model). A
        solid clone's name (<base>_MkS, oot.solid) answers for its base type.
    POST /api/skin      {"types": [type, ...]}  ->  binary: u32 length of a JSON index, the index, then 4-aligned blobs.
        Index {"skins": {type: {"bones": [{"n", "p", "t", "r", "s"}], "shapes": [{"v", "ix", "wt"} | null]}}}: the
        model's skeleton (oot.bfres.bones: rest pose local to the parent, rotation a quaternion x y z w) and, per shape
        record of /api/models for that type in the same order, byte offsets of uint16 x 4 bone indices and uint8 x 4
        weights (summing to 255) per vertex; null: not read (packed shapes). {"wide": true} in the body: 8 of each a vertex ("k": 8), all
        the file has (the Model Viewer; the level keeps the 4 largest). Types without a model or with fewer than
        two bones are left out. The viewer animates with world(bone, frame) x inverse(world(bone, rest)).
    POST /api/tangents  {"types": [type, ...]}  ->  binary, as /api/skin: index {"tangents": {type: [{"v", "at"} | null per shape record of
        /api/models]}}, then int8 x 4 per vertex: the model file's OWN tangents (x y z, and w +127 / -127: the bitangent's side). null: the
        shape has none. For the Model Viewer: a normal map is made for exactly these directions; worked out again from the UVs they were up
        to 20 degrees off where it corrects most (the sides of a nose, an armpit), which showed as dark creases.
    GET  /api/grass?area=&set=  ->  binary: u32 length of a JSON header, the header, then float32 x y z per turf record
        and uint8 x 4 per record (its ResTurf index, byte 7, byte 10, byte 3). Header {"count", "grid", "density",
        "minBlades", "roughness", "consts" (the file's six floats), "tex" (texture array), "turfs": [[{"layer", "color"
        [r g b a], "weight"}] per ResTurf in ResTurfList/Default order], "light" (m, when the set has light probes)};
        count 0 when the set has no turf file. With "light": then int32 per record (its light, -1 none) and float32 x 7
        per light (the baked light on level ground there: area lights RGB, sky share, sun bounce RGB; _grass_light).
        The game's ground grass (Foliage/Placement/Scene/<area>/<set>.<scene>.Turf.flnt.zs): see STATUS_B "Grass".
    GET  /api/terrain_parts?area=&set=  ->  binary, as GET /api/terrain (u32 header length, JSON header, 4-aligned
        blobs at the byte offsets "h" and "m"). Header {"base": {"name", "pos"} | null, "scenes": [{"name", "pos",
        "rot", "materials"}], "tiles": [{..., "scene"}]}. "base": the set's own terrain scene (GameBancParam
        TerrainSceneName, the one /api/terrain serves) and its TerrainScenePosition, an offset /api/terrain does not
        apply. "scenes": the terrain scenes the layout's TerrainSceneManual actors place (the Deku Tree's floors, the
        Fire Temple's upper floors...): the actor's pack carries the .tscb, TerrainArc/<type>/ the tiles; "pos" is the
        actor's Translate (tiles are local to it; heights add its y). Never 204: no parts is an empty list.

    GET  /api/icons  ->  {"names": [...]}: every icon under UI/Tex/Icon (the stem: "Item_Hammer", "Obj_Rupee_Green"...).
    GET  /api/icon?name=<stem>&size=64&trim=1  ->  PNG (image/png), size x size px (16 to 512): the game's icon
        (UI/Tex/Icon/<stem>.bntx.zs, decoded whole: oot.bntx's last-mip fix), resized. trim=1 (the default) crops to
        what is drawn (the alpha's bounds, as a square, a little margin), so a small tile shows the item and not the
        game's empty frame round it; trim=0 keeps the game's own frame. 404 {"error": "no-icon"} for an unknown stem.
        Also the quest pictures that are not in UI/Tex/Icon (LAYOUT_ICONS: medallions, spiritual stones, songs, heart
        pieces), from the layout archive's picture pack, under the save's item names ("Item_Medal_Forest"...).
    GET  /api/saveicons?size=64  ->  {"medals": {"Forest": url, ...}, "stones": {...}, "songs": {"ZeldaLullaby": url, ...},
        "quest": {"HeartPiece", "HeartContainer", "GoldSkulltula", "GerudoCard", "StoneOfAgony", "BossKey", "Compass", "Map",
        "SmallKey", ...}}: /api/icon URLs, only for pictures this game has (a missing one is left out).

A rule (oot.bfres.alpha_rule, from the material's render info) is "cut" (alpha test on, or translucent: holes where the
colour texture's alpha is low), "keep" (alpha test off: the alpha holds other data, draw it solid) or "" (not known:
the texture decides, as before). /api/models' shape records carry the material index "m" this list is indexed by. Types without a model are left out. Each model file is read once per run.
Handlers are fn(query, body) -> (status, json-able); errors {"error": code, "message": text}.
"""
import os
import re
import sys
import threading

_lock = threading.Lock()
_ctx = {}       # "game", "cat": built on first use
_modes = {}     # model file -> [mode per material] (None: unreadable)
_cover = {}     # type -> coverage (None: unreadable or no database size)
_names = {}     # model file -> [material name per index] (None: unreadable)
_skins = {}     # model file -> (bones, [(ix bytes, wt bytes, vertices) | None]) or None


def _context():
    with _lock:
        if not _ctx:
            from .files import Game
            from . import level
            _ctx["game"] = Game()
            _ctx["cat"] = level.catalog(_ctx["game"])      # (the one kept per game folder: the server's own, not a second reading)
        return _ctx["game"], _ctx["cat"]


def modes_of(type_):
    from . import bfres
    game, cat = _context()
    rel = cat.model.get(type_)
    if not rel: return None
    with _lock:
        if rel in _modes: return _modes[rel]
    try: m = bfres.material_modes(game.read(rel)[0])
    except Exception: m = None
    with _lock: _modes[rel] = m
    return m


def names_of(type_):
    from . import bfres
    game, cat = _context()
    rel = cat.model.get(type_) or cat.model.get(base_type(type_))
    if not rel: return None
    with _lock:
        if rel in _names: return _names[rel]
    try: m = bfres.material_names(game.read(rel)[0])
    except Exception: m = None
    with _lock: _names[rel] = m
    return m


def matnames(q, body):
    types = _types(body)
    if types is None: return 400, {"error": "bad-body", "message": "expected {\"types\": [type names]} (at most 4,000)"}
    out = {}
    for t in dict.fromkeys(types):
        m = names_of(t)
        if m is not None: out[t] = m
    return 200, out


def _types(body, cap=4000):
    types = body.get("types") if isinstance(body, dict) else None
    if not isinstance(types, list) or len(types) > cap or not all(isinstance(t, str) and re.fullmatch(r"[\w.\-]{1,128}", t) for t in types):
        return None
    return types


def coverage_of(type_):
    """the smallest share, over the axes the database gives more than 0.2 m, of the type's size (ActorInfo ModelAabb)
    that its decoded shapes span; below 0.75 the viewer marks it as partly drawn. Not measured (None) for a character
    with a skeleton (Npc_, Enemy_, Animal_, EnvironmentalAnimal_, 2+ bones): its ModelAabb holds its moving poses
    (wings spread, arms out), so its rest pose spans less although every shape is drawn (Keese 0.43, Guay 0.37 checked
    by eye: whole)"""
    from . import bfres
    with _lock:
        if type_ in _cover: return _cover[type_]
    game, cat = _context()
    rel, db, c = cat.model.get(type_), cat.bounds.get(type_), None
    if rel and db:
        try:
            d = game.read(rel)[0]
            if re.match(r"(Npc|Enemy|Animal|EnvironmentalAnimal)_", type_) and len(bfres.bones(d)) >= 2:
                with _lock: _cover[type_] = None
                return None
            shapes = bfres.read(d)
            pts = [p for s in shapes for p in s["positions"]]
            if pts:
                c = 1.0
                for i in range(3):
                    want = db[1][i] - db[0][i]
                    if want > 0.2: c = min(c, (max(p[i] for p in pts) - min(p[i] for p in pts)) / want)
            else: c = 0.0
        except Exception: c = None
    with _lock: _cover[type_] = c
    return c


def coverage(q, body):
    types = _types(body, 400)
    if types is None: return 400, {"error": "bad-body", "message": "expected {\"types\": [type names]} (at most 400)"}
    out = {}
    for t in dict.fromkeys(types):
        c = coverage_of(t)
        if c is not None: out[t] = round(c, 3)
    return 200, out


def matmodes(q, body):
    types = _types(body)
    if types is None: return 400, {"error": "bad-body", "message": "expected {\"types\": [type names]} (at most 4,000)"}
    out = {}
    for t in dict.fromkeys(types):
        m = modes_of(t)
        if m is not None: out[t] = m
    return 200, out


def base_type(t):
    """a solid clone (<base>_MkS, written by the build for kit pieces marked solid: recipe) draws as its base type"""
    return t[:-4] if t.endswith("_MkS") else t


LOOK_ZONES = ("EnvPaletteTimeTableChangeArea", "FixedEnvPaletteChangeArea", "WeatherPaletteChangeArea")


def typeinfo(q, body):
    from . import level
    types = _types(body, 400)
    if types is None: return 400, {"error": "bad-body", "message": "expected {\"types\": [type names]} (at most 400)"}
    game, cat = _context()
    out = {}
    for t in dict.fromkeys(types):
        b = base_type(t)
        from . import markers
        mk = markers.box(game, b) if b not in cat.bounds and b not in cat.model else None      # (a model-less effect piece: its shape's box, oot/markers.py)
        if b in ("AtHitPerceiveAreaActor", "OcarinaPoint_Base"):      # (the Hit Box, oot/hitbox.py, and the Song Spot, oot/ocarina.py: no model and no size in the catalog; a 2 m box at scale 1, a Logic helper like the Trigger Box)
            out[t] = {"bounds": [[-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]], "role": "Logic", "model": False, "base": b, "file": None}
            continue
        if b in LOOK_ZONES:      # (a look zone, the Light Zone's actor, oot/lightzone.py: the Sphere primitive, its Scale the radius; a Logic helper with no model)
            out[t] = {"bounds": [[-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]], "role": "Logic", "model": False, "base": b, "file": None, "sphere": True}
            continue
        if b not in cat.bounds and b not in cat.model and not mk: continue
        out[t] = {"bounds": cat.bounds.get(b) or mk, "role": level.role({"Gyaml": b, "Dynamic": {}}, cat), "model": b in cat.model or markers.drawn(b), "base": b, "file": cat.model.get(b)}      # (a fairy note: no model, drawn with its effect's mesh: /api/models has it)
        # (file: its model file, romfs-relative, or None: people with the same file are the same model, the Models page shows one: edit/models.js)
        if mk: out[t]["marker"] = markers.kind(b)
        if markers.is_wall(b) and out[t]["role"] == "Logic": out[t]["wallWho"] = markers.stops(game, b)      # (who it stops, for a wall the area has none of: walls.js)
    return 200, out


def _skin_kept(data):
    """skin_of's answer from its kept bytes: u32 length of a JSON head {"bones", "shapes": [[index bytes, weight bytes, vertices] | null]}, the head, the byte strings"""
    import json, struct
    n = struct.unpack_from("<I", data, 0)[0]
    head = json.loads(data[4: 4 + n])
    if head["bones"] is None: return None
    at, shapes = 4 + n, []
    for sh in head["shapes"]:
        if sh is None: shapes.append(None); continue
        shapes.append((data[at: at + sh[0]], data[at + sh[0]: at + sh[0] + sh[1]], sh[2]))
        at += sh[0] + sh[1]
    return head["bones"], shapes


def _skin_keep(out):
    import json, struct
    head = {"bones": out[0] if out else None, "shapes": [None if sh is None else [len(sh[0]), len(sh[1]), sh[2]] for sh in (out[1] if out else [])]}
    js = json.dumps(head).encode()
    return struct.pack("<I", len(js)) + js + b"".join(sh[0] + sh[1] for sh in (out[1] if out else []) if sh is not None)


def skin_of(rel, wide=False):
    """wide: 8 influences a vertex (the Model Viewer's: all the file has), not the level's 4"""
    from . import bfres, kept, packed
    memo = (rel, True) if wide else rel
    with _lock:
        if memo in _skins: return _skins[memo]
    game, cat = _context()
    # (kept between runs, oot/kept.py: a character's whole model was read again in Python for its bone numbers and weights, 0.1 s each. A model
    # that could not be read is not kept: it is tried again next run)
    name = None
    try:
        where = kept.folder("skin", os.path.normcase(game.romfs), bfres, packed, sys.modules[__name__])
        name = kept.key(game, "romfs:" + rel) + ("-8" if wide else "")
        have = kept.get(where, name)
        if have is not None:
            out = _skin_kept(have)
            with _lock: _skins[memo] = out
            return out
    except Exception:
        name = None      # (no folder to keep it in, or a kept file that makes no sense: read from the model, as before)
    out = None
    try:
        d = game.read(rel)[0]
        bones = bfres.bones(d)
        if len(bones) >= 2:
            shapes = []
            for sh in bfres.read(d, skin=8 if wide else True):
                k = sh.get("skin")
                shapes.append((k[0].astype("<u2").tobytes(), k[1].tobytes(), len(sh["positions"])) if k is not None else None)
            out = (bones, shapes)
    except Exception: out, name = None, None   # (bfres.Packed and unreadable models: /api/models has no shapes for them either)
    try:
        if name: kept.put(where, name, _skin_keep(out))
    except Exception:
        pass      # (not kept: read again next run)
    with _lock: _skins[memo] = out
    return out


def skin(q, body):
    import json, struct
    types = _types(body, 400)
    if types is None: return 400, {"error": "bad-body", "message": "expected {\"types\": [type names]} (at most 400)"}
    wide = isinstance(body, dict) and body.get("wide") is True      # (the Model Viewer: every influence the file has, 8 a vertex)
    game, cat = _context()
    index, chunks, size = {}, [], 0
    for t in dict.fromkeys(types):
        rel = cat.model.get(t) or cat.model.get(base_type(t))
        got = skin_of(rel, wide) if rel else None
        if not got: continue
        bones, shapes = got
        recs = []
        for sh in shapes:
            if sh is None: recs.append(None); continue
            ix, wt, nv = sh
            rec = {"v": nv, "k": len(wt) // max(1, nv)}      # (k: influences a vertex, 4 or 8)
            for name, b in (("ix", ix), ("wt", wt)):
                rec[name] = size
                chunks.append(b); size += len(b)
                pad = -size % 4
                if pad: chunks.append(b"\0" * pad); size += pad
            recs.append(rec)
        index[t] = {"bones": bones, "shapes": recs}
    head = json.dumps({"skins": index}).encode()
    head += b" " * (-len(head) % 4)
    return 200, struct.pack("<I", len(head)) + head + b"".join(chunks)


_tangents = {}   # model file -> [int8 x 4 bytes per shape | None] (the last few asked for: one model is looked at at a time)


def tangents_of(rel):
    from . import bfres
    import numpy as np
    with _lock:
        if rel in _tangents: return _tangents[rel]
    game, _ = _context()
    out = []
    try:
        for sh in bfres.read(game.read(rel)[0], tangents=True):
            t = sh.get("tangents")
            if t is None or not len(t): out.append(None); continue
            out.append((np.clip(np.rint(t * 127.0), -127, 127).astype(np.int8).tobytes(), len(t)))
    except Exception:
        out = None      # (a model that cannot be read: none)
    with _lock:
        while len(_tangents) >= 8: _tangents.pop(next(iter(_tangents)))
        _tangents[rel] = out
    return out


def tangents(q, body):
    import json, struct
    types = _types(body, 16)
    if types is None: return 400, {"error": "bad-body", "message": "expected {\"types\": [type names]} (at most 16)"}
    game, cat = _context()
    index, chunks, size = {}, [], 0
    for t in dict.fromkeys(types):
        rel = cat.model.get(t) or cat.model.get(base_type(t))
        got = tangents_of(rel) if rel else None
        if not got: continue
        recs = []
        for sh in got:
            if sh is None: recs.append(None); continue
            recs.append({"v": sh[1], "at": size})
            chunks.append(sh[0]); size += len(sh[0])      # (4 bytes a vertex: always 4-aligned)
        index[t] = recs
    head = json.dumps({"tangents": index}).encode()
    head += b" " * (-len(head) % 4)
    return 200, struct.pack("<I", len(head)) + head + b"".join(chunks)


_grass = {}   # "area/set" -> response body


def _foliage(game, folder, stem):
    """Foliage/<folder>/<stem>.*.bgyml (zstd or not) as a dict, or None"""
    import glob, os
    from . import byml
    fs = glob.glob(game.path(f"Foliage/{folder}/{glob.escape(stem)}.*"))
    if not fs: return None
    rel = os.path.relpath(fs[0], game.path("")).replace("\\", "/")
    raw = game.read(rel)[0] if rel.endswith(".zs") else open(fs[0], "rb").read()
    out = byml.read(raw)[1]
    return out if isinstance(out, dict) else None


def _stem(path):   # ("Work/Foliage/ResTurf/Default.game__foliage__ResTurf.gyml" -> "Default")
    return path.rsplit("/", 1)[-1].split(".")[0]


def grass_data(area, set_):
    """the set's turf records and the look the game's files give them (header, bytes); see GET /api/grass"""
    import glob, json, os, struct
    import numpy as np
    game, _ = _context()
    key = f"{area}/{set_}"
    with _lock:
        if key in _grass: return _grass[key]
    head = {"count": 0}
    blobs = b""
    if re.fullmatch(r"\w+", area or "") and re.fullmatch(r"\w+", set_ or ""):
        fs = sorted(glob.glob(game.path(f"Foliage/Placement/Scene/{area}/{set_}.*.Turf.flnt.zs")))
        fs.sort(key=lambda f: os.path.basename(f) != f"{set_}.{set_}.Turf.flnt.zs")   # (the set's own scene first)
        if fs:
            d = game.read(os.path.relpath(fs[0], game.path("")).replace("\\", "/"))[0]
            scene_name = os.path.basename(fs[0]).split(".")[1]
            sc = _foliage(game, "ResFoliageScene", scene_name) or {}
            grid = float(sc.get("GridSize") or 4.0)   # (only Hyrule Field states it; 4 m elsewhere is inferred)
            ver, n = struct.unpack_from("<II", d, 0)
            consts = [round(v, 5) for v in struct.unpack_from("<6f", d, 8)]
            keys = np.frombuffer(d, "<u4", n, 0x20).astype(np.int64)
            off = 0x20 + 4 * n
            starts = np.frombuffer(d, "<u4", n + 1, off).astype(np.int64)
            rec = np.frombuffer(d, np.uint8, int(starts[-1]) * 12, off + 4 * (n + 1)).reshape(-1, 12)
            cell = np.repeat(np.arange(n), np.diff(starts))
            k = keys[cell]
            xyz = np.stack([(k & 255) - 127 + rec[:, 0] / 256, ((k >> 8) & 255) - 127 + rec[:, 1] / 256,
                            ((k >> 16) & 255) - 127 + rec[:, 2] / 256], 1) * grid
            extra = np.stack([rec[:, 5], rec[:, 7], rec[:, 10], rec[:, 3]], 1).astype(np.uint8)
            layers = [_stem(t) for t in ((_foliage(game, "ResTexArray", "Turf") or {}).get("TexList") or [])]
            turfs = []
            for t in ((_foliage(game, "ResTurfList", "Default") or {}).get("TurfList") or []):
                rt = _foliage(game, "ResTurf", _stem(t)) or {}
                turfs.append([{"layer": layers.index(_stem(e.get("Tex", ""))) if _stem(e.get("Tex", "")) in layers else 0,
                               "color": [round(float((e.get("ColorScale") or {}).get(c, 1.0)), 4) for c in "RGBA"],
                               "weight": round(float(e.get("Weight", 1.0)), 4)} for e in rt.get("TexList") or []])
            head = {"count": int(len(rec)), "version": ver, "grid": grid, "gridStated": "GridSize" in sc,
                    "density": float(sc.get("TurfDensity") or 0), "minBlades": int(sc.get("TurfMinBlades") or 0),
                    "roughness": float(sc.get("TurfRoughness") or 0), "enabled": bool(sc.get("IsEnableTurf", True)),
                    "consts": consts, "tex": "Foliage_Turf_Alb", "turfs": turfs, "file": os.path.basename(fs[0])}
            blobs = xyz.astype("<f4").tobytes() + extra.tobytes()
            light = _grass_light(game, set_, xyz)
            if light is not None:
                ix, pal = light
                head["light"] = int(len(pal))
                blobs += ix.astype("<i4").tobytes() + pal.astype("<f4").tobytes()
    h = json.dumps(head).encode()
    h += b" " * (-len(h) % 4)
    body = struct.pack("<I", len(h)) + h + blobs
    with _lock: _grass[key] = body
    return body


def _grass_light(game, set_, xyz):
    """the baked light on each tuft, from the area's light probes (oot.bake.probes_at, the light the game's unbaked
    things get), as the irradiance on level ground: per light 7 numbers, A the area's own lights (RGB), B the sky's
    share (times the sky's radiance in the viewer), C the sun's bounce (RGB, times the sun). Probes are read on a 2 m
    grid (0.5 m in height), 0.3 m above the ground (as for objects): (index per tuft, -1 none; palette (m, 7)), or
    None (no probes)"""
    import numpy as np
    from . import bake
    if not len(xyz): return None
    step = np.array([2.0, 0.5, 2.0])   # (the probes' cells are 4 m; height finer, so no sample sinks under the floor)
    q = np.round(xyz / step).astype(np.int64)
    uniq, ix = np.unique(q, axis=0, return_inverse=True)
    pts = uniq.astype(np.float64) * step + (0.0, 0.3, 0.0)
    vals = bake.probes_at(game, set_, pts.tolist())
    if all(v is None for v in vals): return None
    pal, keep = [], np.full(len(uniq), -1, np.int64)
    for i, v in enumerate(vals):
        if v is None: continue
        v = np.asarray(v, np.float64)
        up = lambda c0, cy: np.maximum(0.0, 0.886227 * np.asarray(c0) + 1.023328 * np.asarray(cy))   # (order-1 SH, n = up)
        a, b, c = up(v[0:3], v[4:7]), up(v[3], v[7]), up(v[16:19], v[19:22])
        keep[i] = len(pal)
        pal.append(np.concatenate([a, [b], c]))
    return keep[np.ravel(ix)], np.array(pal, np.float32).reshape(-1, 7)


_tparts = {}    # "area/set" -> response body
_tscene_of = {}   # actor type -> its terrain scene's .tscb bytes (None: not a terrain actor)


def _terrain_actor(game, type_):
    """an actor type that places a terrain scene (a TerrainSceneManual actor: the Deku Tree's floors, the Fire Temple's
    upper floors...): the .tscb its pack carries (its tiles are TerrainArc/<type>/), else None"""
    import os
    from .files import sarc_read
    with _lock:
        if type_ in _tscene_of: return _tscene_of[type_]
    d = None
    if re.fullmatch(r"\w+", type_) and os.path.isdir(game.path(f"TerrainArc/{type_}")) \
            and os.path.exists(game.path(f"Pack/Actor/{type_}.pack.zs")):
        d = sarc_read(game.read(f"Pack/Actor/{type_}.pack.zs")[0]).get(f"TerrainArc/{type_}.tscb")
    with _lock: _tscene_of[type_] = d
    return d


def terrain_parts(area, set_):
    """the set's terrain beyond GET /api/terrain (header, bytes); see GET /api/terrain_parts"""
    import json, os, struct
    from . import byml, terrain
    game, _ = _context()
    key = f"{area}/{set_}"
    with _lock:
        if key in _tparts: return _tparts[key]
    head = {"base": None, "scenes": [], "tiles": []}
    blobs = []
    if re.fullmatch(r"\w+", area or "") and re.fullmatch(r"\w+", set_ or ""):
        # the set's own scene (GameBancParam TerrainSceneName) where its TerrainScenePosition puts it
        path = f"Banc/GameBancParam/{set_}.game__banc__GameBancParam.bgyml"
        for _ in range(8):
            if not os.path.exists(game.path(path)): break
            p = byml.read(game.read(path)[0])[1]
            if p.get("TerrainSceneName"):
                at = p.get("TerrainScenePosition") or {}
                head["base"] = {"name": p["TerrainSceneName"], "pos": [float(at.get(k, 0.0)) for k in "XYZ"]}
                break
            if not p.get("$parent"): break
            path = p["$parent"].replace("Work/", "", 1).replace(".gyml", ".bgyml")
        # the scenes the layout's TerrainSceneManual actors place, each at its actor's position
        for part in ("Static", "Dynamic"):
            rel = f"Banc/{area}/{set_}_{part}.bcett.byml.zs"
            if not os.path.exists(game.path(rel)): continue
            for a in byml.read(game.read(rel)[0])[1].get("Actors", []):
                name = a.get("Gyaml")
                if not isinstance(name, str) or name.startswith(("Obj_", "Enemy_", "Npc_")): continue
                tscb = _terrain_actor(game, name)
                if not tscb: continue

                class G:   # (the game, with the actor pack's .tscb where terrain.scene looks for it)
                    def __getattr__(s, k): return getattr(game, k)
                    def read(s, r, _d=tscb, _r=f"TerrainArc/{name}.tscb"): return (_d, 0) if r == _r else game.read(r)
                th, tb = terrain.tiles(G(), name)
                k = len(head["scenes"])
                head["scenes"].append({"name": name, "pos": [float(v) for v in (a.get("Translate") or [0, 0, 0])],
                                       "rot": [float(v) for v in (a.get("Rotate") or [0, 0, 0])],
                                       "materials": th["materials"]})
                for t in th["tiles"]:
                    head["tiles"].append({**t, "scene": k, "h": len(blobs) + t["h"], "m": len(blobs) + t["m"]})
                blobs += tb
    offsets, at = [], 0
    for b in blobs:
        offsets.append(at)
        at += len(b) + (-len(b) % 4)
    for t in head["tiles"]: t["h"], t["m"] = offsets[t["h"]], offsets[t["m"]]
    js = json.dumps(head).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<I", len(js)) + js + b"".join(b + bytes(-len(b) % 4) for b in blobs)
    with _lock: _tparts[key] = body
    return body


def terrain_parts_route(q, body):
    try: return 200, terrain_parts(q.get("area", ""), q.get("set", ""))
    except Exception as e: return 500, {"error": "terrain-unreadable", "message": f"{type(e).__name__}: {e}"}


def grass(q, body):
    try: return 200, grass_data(q.get("area", ""), q.get("set", ""))
    except Exception as e: return 500, {"error": "grass-unreadable", "message": f"{type(e).__name__}: {e}"}


# ---------- item icons (MAKER.md 26): UI/Tex/Icon, small PNGs for the item picker and the view's chest icons ----------
_ICON = re.compile(r"[A-Za-z0-9_]{1,80}")
_icons = {}        # (stem, size, trim) -> PNG bytes
_icon_names = []   # every stem under UI/Tex/Icon (read once)


class _Png(bytes):
    ctype = "image/png"


# (the save editor's quest pictures: not in UI/Tex/Icon but in the layout archive's picture pack (oot/talkbox.py
# LAYOUT_PICTURES). Named by the save's own item names, as savegame.model()'s "icon" fields name them. Checked by eye:
# DataFileImportantIcon_00..08 are the file select's stones and medallions; OcarinaMelodyIcon_00..12 the song buttons'
# symbols, white (the song button's layout colours them, PaOcarinaMelodyTypeBtn_00.buil, a format the editor does not
# read); CollectHeartPiece_00..02 a heart with 1, 2, 3 quarters, _03 an empty heart, CollectHeartBase_00 a whole one)
LAYOUT_ICONS = {
    "Item_Stone_Forest": "DataFileImportantIcon_00", "Item_Stone_Fire": "DataFileImportantIcon_01", "Item_Stone_Water": "DataFileImportantIcon_02",
    "Item_Medal_Light": "DataFileImportantIcon_03", "Item_Medal_Forest": "DataFileImportantIcon_04", "Item_Medal_Fire": "DataFileImportantIcon_05",
    "Item_Medal_Water": "DataFileImportantIcon_06", "Item_Medal_Spirit": "DataFileImportantIcon_07", "Item_Medal_Shadow": "DataFileImportantIcon_08",
    "Item_Melody_ZeldaLullaby": "OcarinaMelodyIcon_00", "Item_Melody_EponaSong": "OcarinaMelodyIcon_01", "Item_Melody_SariaSong": "OcarinaMelodyIcon_02",
    "Item_Melody_SunSong": "OcarinaMelodyIcon_03", "Item_Melody_TimeSong": "OcarinaMelodyIcon_04", "Item_Melody_StormSong": "OcarinaMelodyIcon_05",
    "Item_Melody_ScarecrowSong": "OcarinaMelodyIcon_06", "Item_Melody_ForestMinuet": "OcarinaMelodyIcon_07", "Item_Melody_FireBolero": "OcarinaMelodyIcon_08",
    "Item_Melody_WaterSerenade": "OcarinaMelodyIcon_09", "Item_Melody_SpiritRequiem": "OcarinaMelodyIcon_10",
    "Item_Melody_ShadowNocturne": "OcarinaMelodyIcon_11", "Item_Melody_LightPrelude": "OcarinaMelodyIcon_12",
    "Obj_Heart_Piece": "CollectHeartPiece_00", "HeartPiece_1": "CollectHeartPiece_00", "HeartPiece_2": "CollectHeartPiece_01",
    "HeartPiece_3": "CollectHeartPiece_02", "HeartPiece_0": "CollectHeartPiece_03", "HeartContainer": "CollectHeartBase_00",
}
# GET /api/saveicons: the save editor's Quest page, group -> {key: icon stem}
SAVE_ICONS = {
    "medals": {"Forest": "Item_Medal_Forest", "Fire": "Item_Medal_Fire", "Water": "Item_Medal_Water", "Shadow": "Item_Medal_Shadow",
               "Spirit": "Item_Medal_Spirit", "Light": "Item_Medal_Light"},
    "stones": {"Forest": "Item_Stone_Forest", "Fire": "Item_Stone_Fire", "Water": "Item_Stone_Water"},
    "songs": {k: "Item_Melody_" + k for k in ("ZeldaLullaby", "EponaSong", "SariaSong", "SunSong", "TimeSong", "StormSong", "ForestMinuet",
                                              "FireBolero", "WaterSerenade", "ShadowNocturne", "SpiritRequiem", "LightPrelude", "ScarecrowSong")},
    "quest": {"HeartPiece": "Obj_Heart_Piece", "HeartPiece1": "HeartPiece_1", "HeartPiece2": "HeartPiece_2", "HeartPiece3": "HeartPiece_3",
              "HeartEmpty": "HeartPiece_0", "HeartContainer": "HeartContainer", "GoldSkulltula": "Item_Token_Gold", "GerudoCard": "Item_Token_Gerudo",
              "StoneOfAgony": "Item_AgonyStone", "BossKey": "Item_Dungeon_BossKey", "Compass": "Item_Dungeon_Compass", "Map": "Item_Dungeon_Map",
              "SmallKey": "Item_Dungeon_SmallKey"},
}


def _layout_icons(game):
    """{stem: layout picture} of LAYOUT_ICONS whose picture is in this game's layout pack"""
    from . import talkbox
    try: _d, at = talkbox._index(game)
    except Exception: return {}
    return {k: v for k, v in LAYOUT_ICONS.items() if v in at}


def _icon_list():
    if not _icon_names:
        import glob, os
        game, _ = _context()
        names = {os.path.basename(f)[:-len(".bntx.zs")] for f in glob.glob(game.path("UI/Tex/Icon/*.bntx.zs"))}
        names |= set(_layout_icons(game))      # (an icon file of the same name wins: see icon())
        with _lock: _icon_names[:] = sorted(names)
    return _icon_names


def saveicons(q, body):
    """{medals, stones, songs, quest}: {key: icon URL}, only for pictures this game has (a missing one is left out, never a stand-in)"""
    try: size = max(16, min(512, int(q.get("size", 64))))
    except ValueError: return 400, {"error": "bad-size", "message": "size= is a number of pixels (16 to 512)"}
    have = set(_icon_list())
    return 200, {g: {k: f"/api/icon?name={stem}&size={size}" for k, stem in m.items() if stem in have} for g, m in SAVE_ICONS.items()}


def icons(q, body):
    return 200, {"names": list(_icon_list())}


def icon(q, body):
    name = q.get("name", "")
    if not _ICON.fullmatch(name) or name not in _icon_list():
        return 404, {"error": "no-icon", "message": f"no icon UI/Tex/Icon/{name}.bntx.zs"}
    try: size = max(16, min(512, int(q.get("size", 64))))
    except ValueError: return 400, {"error": "bad-size", "message": "size= is a number of pixels (16 to 512)"}
    trim = q.get("trim", "1") != "0"
    key = (name, size, trim)
    if key in _icons: return 200, _icons[key]
    try:
        import io
        from PIL import Image
        from . import bntx
        game, _ = _context()
        import os
        if os.path.isfile(game.path(f"UI/Tex/Icon/{name}.bntx.zs")) or name not in LAYOUT_ICONS:
            w, h, px = bntx.decode(game.read(f"UI/Tex/Icon/{name}.bntx.zs")[0], 1 << 14)   # (the whole image: icons have one mip)
        else:      # (a quest picture from the layout pack)
            from . import talkbox
            w, h, px = talkbox.picture(game, LAYOUT_ICONS[name], 1 << 14)
        im = Image.frombytes("RGBA", (w, h), px)
        if trim:
            bb = im.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
            if bb:
                cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
                half = max(bb[2] - bb[0], bb[3] - bb[1]) / 2 * 1.06 + 1
                im = im.crop((round(cx - half), round(cy - half), round(cx + half), round(cy + half)))
        im = im.resize((size, size), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
    except Exception as e: return 500, {"error": "icon-unreadable", "message": f"{type(e).__name__}: {e}"}
    out = _Png(buf.getvalue())
    with _lock:
        if len(_icons) > 2000: _icons.clear()
        _icons[key] = out
    return 200, out


ROUTES = {("GET", "/api/grass"): grass, ("GET", "/api/terrain_parts"): terrain_parts_route, ("POST", "/api/matmodes"): matmodes, ("POST", "/api/matnames"): matnames, ("POST", "/api/coverage"): coverage, ("POST", "/api/typeinfo"): typeinfo,
          ("POST", "/api/skin"): skin, ("POST", "/api/tangents"): tangents,
          ("GET", "/api/icons"): icons, ("GET", "/api/icon"): icon, ("GET", "/api/saveicons"): saveicons}

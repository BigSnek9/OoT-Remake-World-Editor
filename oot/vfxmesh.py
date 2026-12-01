"""The meshes an effect file draws (Effect/<user>.Nin_Ounce_NVN2.vsetb.byml.zs): for pieces the game draws with an effect, not a model.

The fairy notes (`HrlField_Note_*`, 25 of them: the marking on the wall in Zora's River is `HrlField_Note_13`) have no model: their actor's ModelInfo is
`None`. Their ELink user is `HrlField_Note_00`, and that effect draws the marking: a flat looping ribbon, `Shape_Line_FairyNote_00` (202 points, 200
triangles, in the X / Y plane facing +Z, about 2.2 m across), with the glow picture `Glow_Shape_FairyNote_00_Fi` along it.

The effect file is BYML; its `PtclBin` is Nintendo's Vfx3 binary ("BFFH"), where pointers are u64 offsets from the "BFFH" header. What this reads of it
(found from the files; nothing here is from a document):
  model table: u64 -> the models' id strings (u64 each, decimal text), u64, u64 -> their u64 ids, u32 count, u32 4,
               u64 -> the model records, u32 count, u32 record size (0x498)
  model record: +0x00 u64 -> name, +0x10 u32 points, u32 indices, +0x18 u64 -> attribute list, u32 attributes, u32 16,
               +0x28 u64 -> indices, u32 count, u32 4 (u32 each), +0x38 six streams of (u64 ->, u32 count, u32 4) floats, by slot
  attribute:   u64 -> name ("NnVfx3VertexAttrPosition0" ...), u32 format: low byte the stream slot, next byte the component count - 1
  an emitter that draws a model as its particles holds two pointers side by side: the model's id string, then the text "ParticleMesh". A model that is
  only an emitter's source shape (the spray of a waterfall comes out of one) has no such pair: it is not drawn.
  emitter header [files, 2026-11-25: Heathaze, FirePillar_FireWall, Fire_Burst_FireWall of the Fire Temple's fire wall]: +0x00 u64 -> its name,
               then arrays (u64 ->, u32 count, u32 8): +0x08 its value records (FirePillar 471), ... +0x48 its renderers (u64 -> each)
  renderer:    +0x20 u64 -> its kind ("Vfx2ParticleRenderer"), +0x28 u64 -> the emitter's name, then three tables (u64 -> names, u64 -> values,
               u64, u32 count, u32 8; names and values are text): +0x50 its pictures (NnVfx3SamplerTexture0, 1, 2 ... -> the picture's guid,
               decimal: the effect file's `Textures` list names it), +0x70 its meshes ("ParticleMesh" -> the model's id)
Not read: the emitter's own size, turn and colour of its particles (animated values stored under hashed names). The mesh is drawn at its own size."""
import struct

_cache = {}   # effect user -> {model name: mesh} (only the drawn ones)


def effect_path(user):
    return f"Effect/{user}.Nin_Ounce_NVN2.vsetb.byml.zs"


def ptcl(raw):
    """the PtclBin of an effect file's bytes (from its "BFFH" header; its size is the u32 two words before), or None"""
    i = raw.find(b"BFFH")
    if i < 8: return None
    size = struct.unpack_from("<I", raw, i - 8)[0]
    return raw[i:i + size] if 0 < size <= len(raw) - i else raw[i:]


def _text(pb, at):
    if not 0 < at < len(pb): return None
    end = pb.find(b"\0", at)
    try: s = pb[at:end].decode()
    except UnicodeDecodeError: return None
    return s if s and s.isprintable() else None


def _record(pb, o):
    """a model record at o: {name, pos, uv, nrm, idx} or None (not one)"""
    name_at, = struct.unpack_from("<Q", pb, o)
    nv, ni = struct.unpack_from("<II", pb, o + 0x10)
    attrs_at, nattr, astride = struct.unpack_from("<QII", pb, o + 0x18)
    idx_at, nidx, isz = struct.unpack_from("<QII", pb, o + 0x28)
    name = _text(pb, name_at)
    if not (name and 0 < nv < 1 << 20 and nidx == ni and isz == 4 and 0 < nattr <= 8 and astride == 16 and idx_at + 4 * ni <= len(pb)): return None
    streams = [struct.unpack_from("<QII", pb, o + 0x38 + 16 * k) for k in range(6)]
    out = {"name": name, "idx": list(struct.unpack_from("<%dI" % ni, pb, idx_at))}
    if max(out["idx"], default=0) >= nv: return None
    for k in range(nattr):
        a_name, fmt = struct.unpack_from("<QI", pb, attrs_at + 16 * k)
        an, slot, comps = _text(pb, a_name) or "", fmt & 0xFF, ((fmt >> 8) & 0xFF) + 1
        key = "pos" if an.endswith("Position0") else "uv" if an.endswith("Uv0") else "nrm" if an.endswith("Normal0") else None
        if not key or slot >= 6: continue
        at, n, sz = streams[slot]
        if sz != 4 or n != nv * comps or not at: continue
        vals = struct.unpack_from("<%df" % n, pb, at)
        out[key] = [tuple(vals[i:i + comps]) for i in range(0, n, comps)]
    return out if "pos" in out and len(out["pos"][0]) == 3 else None


def _models(pb):
    """(id text, model record offset) of every model of a PtclBin's model table"""
    q = lambda o: struct.unpack_from("<Q", pb, o)[0]
    for o in range(0, len(pb) - 0x30, 8):      # (the model table: a pointer to the records, then their count and size)
        recs = q(o)
        if not 0 < recs < len(pb): continue
        n, stride = struct.unpack_from("<II", pb, o + 8)
        if not (0 < n < 4096 and stride >= 0x98 and o >= 0x20): continue
        ids_at, = struct.unpack_from("<Q", pb, o - 0x20)
        cnt, w = struct.unpack_from("<II", pb, o - 0x08)
        if cnt != n or w != 4 or not 0 < ids_at < len(pb) - 8 * n: continue
        for i in range(n):
            if recs + stride * (i + 1) <= len(pb): yield q(ids_at + 8 * i), recs + stride * i


def _table(pb, at):
    """a renderer's table at `at` (see the module text): {name: value}, both text"""
    names, values = struct.unpack_from("<QQ", pb, at)
    n, w = struct.unpack_from("<II", pb, at + 24)
    if w != 8 or not (0 <= n < 64 and 0 < names < len(pb) - 8 * n and 0 < values < len(pb) - 8 * n): return {}
    q = lambda o: struct.unpack_from("<Q", pb, o)[0]
    return {_text(pb, q(names + 8 * i)): _text(pb, q(values + 8 * i)) for i in range(n)}


def emitter(pb, name):
    """what emitter `name` of a PtclBin draws, by its renderer (see the module text): {"pictures": [guid, ...] by sampler slot,
    "mesh": the drawn_meshes() name of the model it draws as its particles, or None}; None when the PtclBin has no such emitter"""
    if pb is None: return None
    at = pb.find(b"\0" + name.encode() + b"\0")
    if at < 0: return None
    at += 1
    q = lambda o: struct.unpack_from("<Q", pb, o)[0]
    for o in range(0, len(pb) - 0x58, 8):
        if q(o) != at or struct.unpack_from("<I", pb, o + 0x14)[0] != 8 or struct.unpack_from("<I", pb, o + 0x54)[0] != 8: continue
        arr, n = q(o + 0x48), struct.unpack_from("<I", pb, o + 0x50)[0]      # (the header: its renderers)
        if not (0 < n < 16 and 0 < arr < len(pb) - 8 * n): continue
        for i in range(n):
            r = q(arr + 8 * i)
            if not 0 < r < len(pb) - 0x90 or q(r + 0x28) != at: continue
            pics = _table(pb, r + 0x50)
            slots = sorted((int(k[len("NnVfx3SamplerTexture"):]), v) for k, v in pics.items()
                           if k and k.startswith("NnVfx3SamplerTexture") and k[len("NnVfx3SamplerTexture"):].isdigit())
            mid = _table(pb, r + 0x70).get("ParticleMesh")
            names = {_text(pb, i): _text(pb, struct.unpack_from("<Q", pb, rec)[0]) for i, rec in _models(pb)} if mid else {}
            if [k for k, _ in slots] != list(range(len(slots))): slots = []
            return {"pictures": [int(v) for _, v in slots if v and v.isdigit()], "mesh": names.get(mid)}
    return None


def drawn_meshes(pb):
    """{model name: {pos, uv, nrm, idx}} of the models some emitter of this PtclBin draws as its particles (see the module text)"""
    if pb is None: return {}
    pm = pb.find(b"\0ParticleMesh\0")
    if pm < 0: return {}
    pm += 1
    q = lambda o: struct.unpack_from("<Q", pb, o)[0]
    drawn_ids = {q(o - 8) for o in range(8, len(pb) - 8, 8) if q(o) == pm}
    out = {}
    for mid, rec in _models(pb):
        if mid not in drawn_ids: continue
        r = _record(pb, rec)
        if r: out[r["name"]] = r
    return out


def meshes(game, user):
    """the drawn meshes of effect user `user` (cached; {} when it has no effect file or none is drawn)"""
    if user not in _cache:
        try: _cache[user] = drawn_meshes(ptcl(game.read(effect_path(user))[0]))
        except (OSError, struct.error, ValueError): _cache[user] = {}
    return _cache[user]


def bounds(mesh):
    """[[x, y, z], [x, y, z]] of a mesh's points"""
    p = mesh["pos"]
    return [[round(min(v[i] for v in p), 3) for i in range(3)], [round(max(v[i] for v in p), 3) for i in range(3)]]

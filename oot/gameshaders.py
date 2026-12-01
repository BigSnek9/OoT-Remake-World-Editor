"""THE GAME'S OWN SHADERS FOR A MODEL, from the player's own recomp (a design decision, 2026-11-18: the real thing rendered,
as an option a user turns on, pulled from their own recomp and never shipped).

Nothing here ships anything of the game: every byte is read, on the player's PC, from their game's romfs and from the program cache their recomp
(Hookshot / HeyListen) keeps beside the game, `hookshot_programs.bin` + `.idx`. It holds each GPU program the game has drawn on that PC, already
translated to standard SPIR-V; oot/spvglsl.py turns those into WebGL2's GLSL. All read only.

    status()          -> {"ok": bool, "folder", "why"}: whether the chosen game folder has a program cache
    for_type(game, cat, type) -> {"materials": [per material index: {"program": key, "material": base64 block bytes, "samplers", ...} | {"why"}],
                                  "programs": {key: {"vs": {"source", "layout"}, "fs": {...}, "blocks": {...}, "storage": {...}}},
                                  "defaults": {block name: base64}, "vars": {block name: {variable name: byte offset}}}

The chain, per material (experiments/shaders/README.md has the long story):
  1. the material's shader options, from its model file (bfres.shader_options);
  2. the program those options pick in the game's model shader archive (Shader/Model.Product.110…bfsha, "FSHA"): options the engine sets from the
     material's render state are not in the model file, so the NEAREST programs are taken, then the one drawing the colour (gsys_assign_material);
  3. its two stages' keys (code_key) and the cache's record for the pair (graphics_key, trying the vertex input kinds a program may have);
  4. both stages through spvglsl; then what the page needs to feed them:
     - the program's own table of where each of the archive's blocks, storage buffers and textures sit (vertex, fragment location):
       the translator's buffer `c<3 + location>` is that block (c0 and c1 are the recomp's own: storage addresses and texture handles), `ssbo<n>` the
       storage buffer at location n, and texture `fs_tex2_<0x20 + 8 * location, hex>` the archive's sampler at that location;
     - the material block (gsys_material, 976 bytes): the archive's defaults with the material's own parameters written over them by name;
     - which of the material's textures each of the archive's samplers takes: the material's own table (_assigned_samplers: value i goes to the
       assign's key A[i], whatever the names; the material's ns_*_select options then pick roles by that slot); only when that table does not
       read, by name (`_a0` takes `_a0`), then by first letter, then what is left over. Scene samplers (gsys_*) are the page's to fill.
The archive is unpacked once into cache/shaders/model.fsha (~320 MB, the same working copy experiments/shaders uses) and read through a memory map."""
import base64
import itertools
import json
import mmap
import os
import struct
import sys
import threading

import numpy as np

from . import bfres, glslfold, runner, spvglsl

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FSHA_FILE = os.path.join(HERE, "cache", "shaders", "model.fsha")
FSHA_REL = "Shader/Model.Product.110.product.Nin_Ounce_NVN2.bfsha.zs"
FNV, M64 = 0x100000001b3, (1 << 64) - 1
PASS = "gsys_assign_material"
ATTRS = ("_p0", "_n0", "_t0", "_w0", "_w1", "_i0", "_i1", "_u0", "_u1", "_u2", "_u3", "_c0", "_c1", "_u254")
# bytes of a BFRES shader parameter by its type (bool..float4x4; 30 a texture matrix: mode + scale, rotation, translation)
PARAM_BYTES = {0: 4, 1: 8, 2: 12, 3: 16, 4: 4, 5: 8, 6: 12, 7: 16, 8: 4, 9: 8, 10: 12, 11: 16, 12: 4, 13: 8, 14: 12, 15: 16,
               17: 16, 18: 24, 19: 32, 21: 24, 22: 36, 23: 48, 25: 32, 26: 48, 27: 64, 28: 20, 29: 36, 30: 24, 31: 28}

_lock = threading.Lock()
_fsha = {}          # "map", "model"
_cache = {}         # "path", "stamp", "index"
_programs = {}      # cache key -> translated program (or {"why"})
_types = {}         # (model file, cache stamp) -> for_type's answer


# ---------- the recomp's program cache ----------
def _files():
    d = runner.current()
    folder = d.get("folder") or ""
    b, i = d.get("programs") or (os.path.join(folder, "hookshot_programs.bin"), os.path.join(folder, "hookshot_programs.idx"))      # (Longshot: cache\longshot_programs.*)
    return folder, b, i


def status():
    folder, b, i = _files()
    if not (os.path.isfile(b) and os.path.isfile(i)):
        return {"ok": False, "folder": folder, "why": "This game folder has no %s: play the game once with the recomp, then come back." % os.path.basename(b)}
    return {"ok": True, "folder": folder, "why": None}


def _index():
    """{key: (offset of the record's bytes, size)} of the cache now; re-read when the file changes"""
    folder, b, i = _files()
    stamp = (i, os.path.getmtime(i), os.path.getsize(i), os.path.getsize(b))
    if _cache.get("stamp") == stamp: return _cache["index"], b, stamp
    # (another recomp's cache, or this one grown: its programs are read again. A program's key is the game's, the same in every recomp, but each
    # recomp turns it into its own SPIR-V: Longshot and HeyListen 0.4.3 read an eye's textures from a table, Hookshot 2.0 by name)
    _programs.clear()
    raw = open(i, "rb").read()
    if raw[:4] != b"HPIX": raise ValueError("not a program cache index")
    out, at = {}, 16      # (the .bin's 16-byte header; a record is u64 key, u64 size, then `size` bytes: u32 kind and the rest)
    for o in range(16, len(raw) - 19, 20):
        key, size, kind = struct.unpack_from("<QQI", raw, o)
        out.setdefault(key, (at + 20, size - 4))
        at += size + 16
    _cache.update(stamp=stamp, index=out)
    return out, b, stamp


ZSTD = bytes((0x28, 0xB5, 0x2F, 0xFD))


def _unpacked(blob):
    """a record's bytes as written: HeyListen v0.4.3 and later keep each record zstd-packed (its kind's top bit set, the bytes a zstd frame), Hookshot
    and Longshot plain. Unpacked when they start with zstd's frame mark"""
    if blob[:4] != ZSTD: return blob
    from compression import zstd
    return zstd.decompress(blob)


def _modules(blob):
    """the SPIR-V modules in a record's bytes, as word lists (a u64 count of words goes before each)"""
    out, at = [], 0
    while True:
        at = blob.find(b"\x03\x02\x23\x07", at)
        if at < 0: break
        n = struct.unpack_from("<Q", blob, at - 8)[0] if at >= 8 else 0
        if 5 <= n <= (len(blob) - at) // 4:
            out.append(list(struct.unpack_from("<%dI" % n, blob, at)))
            at += 4 * n
        else: at += 4
    return out


def _stage_of(words):
    """0 vertex, 4 fragment (SPIR-V execution models), from the module's OpEntryPoint"""
    at = 5
    while at < len(words):
        n, op = words[at] >> 16, words[at] & 0xffff
        if n == 0: break
        if op == 15: return words[at + 1]
        at += n
    return None


def _fnv(b, h):
    for c in b: h = ((h ^ c) * FNV) & M64
    return h


def graphics_key(vs, fs, types=(0,) * 16):
    key = vs ^ ((fs * 31) & M64)
    for i in range(16): key = ((key * FNV) & M64) ^ (types[i] << i)
    return _fnv(bytes(8), key)


def _candidates(vs, fs, most=2):
    """every key two stages could have: up to `most` vertex inputs that are not floats (1 signed, 2 unsigned)"""
    for n in range(most + 1):
        for where in itertools.combinations(range(16), n):
            for kinds in itertools.product((1, 2), repeat=n):
                t = [0] * 16
                for w, k in zip(where, kinds): t[w] = k
                yield graphics_key(vs, fs, t)


# ---------- the game's model shader archive ----------
class _Fsha:
    def __init__(self, d):
        self.d = d
        self.models = [self.model(struct.unpack_from("<Q", d, 0x48)[0] + 0x100 * i) for i in range(struct.unpack_from("<H", d, 0x78)[0])]

    def q(self, o): return struct.unpack_from("<Q", self.d, o)[0]
    def u16(self, o): return struct.unpack_from("<H", self.d, o)[0]
    def u32(self, o): return struct.unpack_from("<I", self.d, o)[0]

    def s(self, o):
        if not 0 < o < len(self.d) - 2: return None
        n = self.u16(o)
        return bytes(self.d[o + 2:o + 2 + n]).decode("latin1")

    def names(self, o):
        if not o: return []
        return [self.s(self.q(o + 0x18 + 16 * i + 8)) for i in range(self.u32(o + 4))]

    def option(self, o):
        return {"name": self.s(self.q(o)), "choices": self.names(self.q(o + 8)), "default": self.u16(o + 0x1a), "mask": self.u32(o + 0x20),
                "word": self.d[o + 0x24], "shift": self.d[o + 0x25]}

    def model(self, at):
        q, d = self.q, self.d
        m = {"at": at, "name": self.s(q(at)), "n_static": self.u16(at + 0xe4), "n_dynamic": self.u16(at + 0xe6), "n_programs": self.u16(at + 0xe8),
             "static_words": d[at + 0xea], "dynamic_words": d[at + 0xeb]}
        m["static"] = [self.option(q(at + 0x08) + 0x28 * i) for i in range(m["n_static"])]
        m["dynamic"] = [self.option(q(at + 0x18) + 0x28 * i) for i in range(m["n_dynamic"])]
        m["samplers"] = self.names(q(at + 0x40))
        m["storage"] = self.names(q(at + 0x78))
        blocks, bn = [], self.names(q(at + 0x60))
        for i in range(d[at + 0xef]):
            b = q(at + 0x58) + 0x20 * i
            n, vn = self.u16(b + 0x1c), self.names(q(b + 8))
            vars_ = [{"name": vn[k] if k < len(vn) else None, "offset": self.u16(q(b) + 0x10 * k + 0x0c)} for k in range(n)]
            blocks.append({"name": bn[i] if i < len(bn) else "block%d" % i, "size": self.u16(b + 0x1a), "vars": vars_, "defaults": q(b + 0x10)})
        m["blocks"] = blocks
        m["programs"], m["bnsh"] = q(at + 0x88), q(at + 0xa8)
        w = m["static_words"] + m["dynamic_words"]
        m["keys"] = np.frombuffer(d, np.uint32, m["n_programs"] * w, q(at + 0x90)).reshape(m["n_programs"], w)
        table = np.zeros((m["n_programs"], m["n_static"]), np.int32)
        for k, o in enumerate(m["static"]):
            table[:, k] = (m["keys"][:, o["word"]] & np.uint32(o["mask"])) >> np.uint32(o["shift"])
        m["table"] = table
        return m

    def dynamic_of(self, m, row):
        out = {}
        for o in m["dynamic"]:
            c = (int(m["keys"][row, o["word"]]) & o["mask"]) >> o["shift"]
            out[o["name"]] = o["choices"][c] if c < len(o["choices"]) else c
        return out

    def nearest(self, m, opts):
        """the programs with the fewest static options different from these"""
        want = np.array([o["choices"].index(str(opts[o["name"]])) if o["name"] in opts and str(opts[o["name"]]) in o["choices"] else o["default"]
                         for o in m["static"]])
        diff = (m["table"] != want).sum(axis=1)
        return [int(r) for r in np.nonzero(diff == diff.min())[0]]

    def stages(self, m, row):
        """{0: vertex key, 1: fragment key} of a program (its variation in the BNSH; offsets inside a BNSH are its own)"""
        d, q = self.d, self.q
        var = q(m["programs"] + 0x40 * row + 0x20)
        prog = q(var + 16) if var else 0
        if not prog: return {}
        for base in (0, m["bnsh"]):
            got = {}
            for rel in (8, 16, 24, 32, 40, 48, 56, 64, 72):
                off = q(base + prog + rel) if base + prog + rel + 8 <= len(d) else 0
                if not off or base + off + 32 > len(d): continue
                c_off, x_off, x_size, c_size = struct.unpack_from("<QQII", d, base + off + 8)
                ctl = bytes(d[base + c_off:base + c_off + c_size])
                if ctl[:4] != b"\x34\x12\x76\x98": continue
                end = struct.unpack_from("<I", ctl, 0x44)[0]
                code = bytes(d[base + x_off:base + x_off + end])
                got[struct.unpack_from("<H", ctl, 0x56)[0]] = _fnv(code, _fnv(ctl[:0xd8], 0xcbf29ce484222325))
            if got: return got
        return {}

    def table(self, m, row, at, n):
        """a program's (vertex, fragment) locations of n things, from its record's table at +at"""
        p = self.q(m["programs"] + 0x40 * row + at)
        return [struct.unpack_from("<ii", self.d, p + 8 * i) for i in range(n)] if p else [(-1, -1)] * n


def _archive(game):
    with _lock:
        if "fsha" not in _fsha:
            if not os.path.isfile(FSHA_FILE):
                os.makedirs(os.path.dirname(FSHA_FILE), exist_ok=True)
                tmp = FSHA_FILE + ".part"
                with open(tmp, "wb") as f: f.write(game.read(FSHA_REL)[0])
                os.replace(tmp, FSHA_FILE)
            f = open(FSHA_FILE, "rb")
            _fsha["fsha"] = _Fsha(mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ))
        return _fsha["fsha"]


# ---------- one material ----------
def _b64(b): return base64.b64encode(bytes(b)).decode("ascii")


def _block_vars(block):
    """{name: (byte offset, bytes)} of a block's variables (a variable's stored offset is one more than its place)"""
    offs = sorted(v["offset"] - 1 for v in block["vars"])
    out = {}
    for v in block["vars"]:
        if not v["name"]: continue
        off = v["offset"] - 1
        nxt = min([o for o in offs if o > off] + [block["size"]])
        out[v["name"]] = (off, nxt - off)
    return out


def _tex_matrix(d, at):
    """a texture matrix parameter (u32 mode, scale u v, rotation, translate u v) as the 2x3 the shader reads: column 0, column 1, translation"""
    mode, su, sv, r, tu, tv = struct.unpack_from("<I5f", d, at)
    import math
    c, s = math.cos(r), math.sin(r)
    return struct.pack("<6f", su * c, su * s, -sv * s, sv * c, -tu, -tv) if (r or tu or tv) else struct.pack("<6f", su, 0, 0, sv, 0, 0)


def _material_block(fs, m, d, mat, names):
    block = next(b for b in m["blocks"] if b["name"] == "gsys_material")
    out = bytearray(fs.d[block["defaults"]:block["defaults"] + block["size"]]) if block["defaults"] else bytearray(block["size"])
    where = _block_vars(block)
    for h, typ, at in bfres.material_params(d, mat):
        name = names.get(h)
        if name not in where: continue
        off, room = where[name]
        if typ == 30: val = _tex_matrix(d, at)
        else: val = d[at:at + PARAM_BYTES.get(typ, 4)]
        val = val[:room]
        out[off:off + len(val)] = val
    return out


def _material_samplers(d, mat):
    """the shader's sampler names this material's shader assign lists (+0x38 of the assign, itself the first word of the shader info)"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    try:
        o = q(q(q(mat + 0x10)) + 0x38)
        if not o: return []
        return [bfres._str(d, q(o + 0x18 + 16 * i + 8)) for i in range(struct.unpack_from("<I", d, o + 4)[0])]
    except (struct.error, IndexError, OverflowError):
        return []


def _assigned_samplers(d, mat, shader, mine):
    """which of the material's samplers each of the shader's takes, as the material's own shader info says: its value names (+0x18 of the info)
    and, per value, which of the assign's keys it goes to (the bytes at +0x20): value i -> key shader[A[i]]. The names on the two sides need not
    match: the material's options pick roles by that slot (Nabooru's face: ns_metalness_select 6 is its _mt0, which goes to the program's _a1,
    and the thickness map _th0 to _ao0). None when the table does not read as one."""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    try:
        info = q(mat + 0x10)
        vals, idx = q(info + 0x18), q(info + 0x20)
        if not (vals and idx and shader): return None
        names = [bfres._str(d, q(vals + 8 * i)) for i in range(len(mine))]
        slots = list(d[idx:idx + len(mine)])
    except (struct.error, IndexError, OverflowError):
        return None
    if sorted(names) != sorted(mine) or len(set(slots)) != len(slots) or max(slots, default=0) >= len(shader): return None
    return {shader[a]: v for v, a in zip(names, slots)}


def _pair_samplers(shader, mine):
    """which of the material's samplers each of the shader's takes: the same name, then the same first letter, then what is left"""
    left, out = list(mine), {}
    for s in shader:
        if s in left: out[s] = s; left.remove(s)
    for s in shader:
        if s in out: continue
        k = next((x for x in left if x[:2] == s[:2] and x[-1:] == s[-1:]), None)
        if k: out[s] = k; left.remove(k)
    for s in shader:
        if s not in out and left and s.rstrip("0123456789") not in ("_a",): out[s] = left.pop(0)
    return out


def _program(fs, m, row, key, binfile, at, size):
    if key in _programs: return _programs[key]
    with open(binfile, "rb") as f:
        f.seek(at)
        blob = _unpacked(f.read(size))
    out = {}
    for w in _modules(blob):
        st = _stage_of(w)
        name = {0: "vs", 4: "fs"}.get(st)
        if not name: continue
        try: out[name] = spvglsl.translate(w, "vertex" if st == 0 else "fragment")
        except spvglsl.Unsupported as e: _programs[key] = {"why": "The game's program for it uses %s, which the page cannot run." % e}; return _programs[key]
        except Exception as e:      # (a program the translator misreads: that material keeps the viewer's own look, the rest still run)
            _programs[key] = {"why": "The game's program for it could not be read (%s: %s)." % (type(e).__name__, e)}; return _programs[key]
    if set(out) != {"vs", "fs"}: _programs[key] = {"why": "The cache's record has no vertex and fragment pair."}; return _programs[key]
    bt = fs.table(m, row, 0x10, len(m["blocks"]))
    sbt = fs.table(m, row, 0x18, len(m["storage"]))
    out["blocks"] = {"vs": {"c%d" % (3 + v): b["name"] for b, (v, f) in zip(m["blocks"], bt) if v >= 0},
                     "fs": {"c%d" % (3 + f): b["name"] for b, (v, f) in zip(m["blocks"], bt) if f >= 0}}
    out["storage"] = {"fs": {"ssbo%d" % f: n for n, (v, f) in zip(m["storage"], sbt) if f >= 0},
                      "vs": {"ssbo%d" % v: n for n, (v, f) in zip(m["storage"], sbt) if v >= 0}}
    smp = fs.table(m, row, 0x00, len(m["samplers"]))
    out["samplers"] = {"fs_tex2_%x" % (0x20 + 8 * f): n for n, (v, f) in zip(m["samplers"], smp) if f >= 0}
    out["samplers"].update({"vs_tex2_%x" % (0x20 + 8 * v): n for n, (v, f) in zip(m["samplers"], smp) if v >= 0})
    out["attributes"] = [a for i, a in enumerate(ATTRS) if fs.u32(m["programs"] + 0x40 * row + 0x30) >> i & 1]
    out["row"] = row
    _programs[key] = out
    return out


# THE STUDIO: what the Model Viewer gives the programs that never changes while a model is looked at. Kept HERE, and sent to the page as each
# block's starting bytes ("defaults"), because each material's programs are made smaller for exactly these numbers (oot/glslfold.py): the
# page writes only what is listed as live (the camera; the light card's light) and must write nothing else into these blocks.
#   byte offset: numbers. Environment: 1088.. scales on the ambient colours, 372 / 900 / 972 / 1300 / 1472.. as the first working picture had
#   them (their names are not in the game's files). Context: 2368.. the light grid says one cell and no lights; 1024 the cube map's scale and
#   power; 592 / 640 two unit quaternions. Shape: the part's own matrix (no further movement: the viewer's bones have placed it), 180 its fade.
STUDIO = {
    "gsys_environment": {"f": {1088: [1], 1104: [1], 1108: [1], 1300: [1], 1472: [1], 1476: [1], 1488: [1], 1492: [1], 900: [1], 972: [1e6], 372: [0.5]},
                         "live": [(112, 12), (128, 12), (1120, 12), (1168, 12), (1184, 12), (1376, 12), (1392, 12)]},      # (live: the light card's two lights, sky, ground)
    "gsys_context": {"f": {1024: [1, 1], 284: [1e-5], 592: [0, 0, 0, 1], 640: [0, 0, 0, 1]}, "u": {2368: 1, 2388: 1, 2392: 1},
                     "live": [(0, 48), (112, 112), (288, 16)]},      # (live: the camera's three matrices, the picture's size)
    "gsys_shape": {"f": {0: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0], 180: [1]}, "live": []},
    # (p_dynamic_exposure: the programs use it for one thing, a material's glow: emission x mix(the material's floor, 1, this). At 1 a Zora's
    # skin glowed all over and hid its wet highlights. 0: the glow at the material's own floor, as in a lit place)
    "gsys_scene_material": {"named": {"p_dynamic_exposure": 0, "p_dynamic_diffuse_ambient_intensity": 1, "p_dynamic_specular_ambient_intensity": 1,
                                      "p_dynamic_depth_shadow_scale": 1, "p_dynamic_vis_non_mask_color_scale": 1, "gsys_xlu_zprepass_alpha": 1}, "live": []},
}
LIVE = set(STUDIO) | {"gsys_skeleton", "gsys_material"}      # (every other block the page leaves at zero)
# a picture the studio has none of, as one value (web/js/gameshade.js standInKey / STAND_VALUE: the same table, for the ones left to the page)
STAND = {"lit": "1.0", "dim": "vec4(0.06, 0.06, 0.07, 1.0)", "white": "vec4(1.0)", "black": "vec4(0.0)", "grey": "vec4(0.50196, 0.50196, 0.50196, 1.0)",
         "flat": "vec4(0.50196, 0.50196, 1.0, 0.50196)", "vol": "vec4(0.0)", "arr": "vec4(0.0)"}


def _stand(slot, kind):
    import re
    if kind.endswith("Shadow"): return "lit"
    if kind == "sampler3D": return "vol"
    if kind == "sampler2DArray": return "arr"
    if re.match(r"_n\d", slot): return "flat"
    if re.match(r"_r\d", slot): return "grey"
    if "gsys_color_buffer" in slot: return "dim"
    if re.search(r"gbuffer_material_id|normal_modify|gsys_user|emission", slot): return "black"
    return "white"


def _studio(m):
    """{block name: (its starting bytes, the parts the page still writes)} for the model shader's blocks"""
    out = {}
    for b in m["blocks"]:
        st = STUDIO.get(b["name"])
        if not st: continue
        data = bytearray(max(b["size"], 16))
        where = _block_vars(b) if "named" in st else {}
        for at, v in (st.get("f") or {}).items():
            if at + 4 * len(v) <= len(data): struct.pack_into("<%df" % len(v), data, at, *v)
        for at, v in (st.get("u") or {}).items():
            if at + 4 <= len(data): struct.pack_into("<I", data, at, v)
        for n, v in (st.get("named") or {}).items():
            if n in where: struct.pack_into("<f", data, where[n][0], v)
        out[b["name"]] = (bytes(data), st["live"])
    return out


def _folded(prog, stage, mblock, textures, studio, sizes):
    """one stage of a program made smaller for this material in the studio (oot/glslfold.py); the source as it is when it cannot be"""
    part = prog[stage]
    lay, src = part["layout"], part["source"]
    known, zero, rows = {}, set(), {}
    for b in lay["buffers"]:
        arr = b["block"][:-1].lower()
        role = "driver" if b["name"] == "c0" else "handles" if b["name"] == "c1" else prog["blocks"][stage].get(b["name"]) or prog["storage"][stage].get(b["name"]) or "other"
        if role == "gsys_material": known[arr] = bytes(mblock)
        elif role in studio: known[arr] = studio[role]
        elif role not in LIVE: zero.add(arr)
        if role in sizes and role != "gsys_skeleton" and sizes[role]: rows[arr] = (sizes[role] + 15) // 16 + 1
    pictures = {}
    for s in lay["samplers"]:
        slot = prog["samplers"].get(s["name"]) or ""
        # (the material's own pictures, the sky to reflect and the picture already drawn behind (a crystal bends and tints it): the page's)
        if slot in textures or s["type"] == "samplerCube" or "gsys_color_buffer" in slot: continue
        pictures[s["uniform"]] = (s["type"], STAND[_stand(slot, s["type"])])
    try: return glslfold.fold(src, known, zero, pictures, rows)
    except Exception: return src


def for_type(game, cat, type_):
    st = status()
    if not st["ok"]: return {"ok": False, "why": st["why"]}
    rel = cat.model.get(type_)
    if not rel: return {"ok": False, "why": "No model."}
    index, binfile, stamp = _index()
    with _lock:
        if (rel, stamp) in _types: return _types[(rel, stamp)]
    # (kept between runs, oot/kept.py: reading a model's programs out of the recomp's cache, turning them into WebGL's language and making
    # each smaller for the studio takes 4 to 8 s of Python a model. The answer depends on the model's file, the recomp's cache as it stands
    # and the readers here; one that is not ok is never kept)
    where = name = None
    try:
        from . import kept
        where = kept.folder("gameshaders", os.path.normcase(game.romfs), sys.modules[__name__], glslfold, spvglsl, bfres)
        name = kept.key(game, "romfs:" + rel, str(stamp))
        have = kept.get(where, name)
        if have is not None:
            res = json.loads(have)
            with _lock: _types[(rel, stamp)] = res
            return res
    except Exception:
        where = name = None
    fs = _archive(game)
    m = next(x for x in fs.models if x["name"] == "model")
    names = bfres.hash_names(game)
    d = game.read(rel)[0]
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    mdl = q(0x28)
    mats, n_mat = q(mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    out_mats, used = [], {}
    studio = _studio(m)
    sizes = {b["name"]: b["size"] for b in m["blocks"]}
    ghost = _block_vars(next(b for b in m["blocks"] if b["name"] == "gsys_material")).get("p_gohst_efficiency_ratio")
    with _lock:
        for k in range(n_mat):
            mat = mats + k * 0xB0
            if d[mat:mat + 4] != b"FMAT": out_mats.append({"why": "Not a material."}); continue
            opts = {names.get(h, hex(h)): v for h, v in bfres.shader_options(d, mat).items()}
            rows = [r for r in fs.nearest(m, opts) if fs.dynamic_of(m, r).get("gsys_assign_type") == PASS]
            found = None
            for r in rows:
                sk = fs.stages(m, r)
                if 0 not in sk or 1 not in sk: continue
                key = next((c for c in _candidates(sk[0], sk[1]) if c in index), None)
                if key is not None: found = (r, key); break
            if not found:
                out_mats.append({"why": "The game has not drawn this one on this PC yet (it is not in the recomp's cache)."})
                continue
            r, key = found
            hexkey = "%016x" % key
            prog = _program(fs, m, r, hexkey, binfile, *index[key])
            if "why" in prog: out_mats.append({"why": prog["why"]}); continue
            used[hexkey] = prog
            tex_names = [bfres._str(d, q(q(mat + 0x20) + 8 * i)) for i in range(d[mat + 0xA3])] if q(mat + 0x20) else []
            mine = []      # (the material's sampler names, in texture order)
            sd = q(mat + 0x38)
            if sd: mine = [bfres._str(d, q(sd + 0x18 + 16 * i + 8)) for i in range(struct.unpack_from("<I", d, sd + 4)[0])]
            shader_s = _material_samplers(d, mat)
            pair = _assigned_samplers(d, mat, shader_s, mine) or _pair_samplers(shader_s, mine)
            textures = {}
            for s, msamp in pair.items():
                i = mine.index(msamp) if msamp in mine else -1
                if 0 <= i < len(tex_names): textures[s] = tex_names[i]
            # (state: how the game draws the material, its own render info by name: which faces, the depth test, the blend. The eye's
            # shadow is laid over it by alpha, its cornea added on top, a crystal blended over the stone inside it)
            state = {names.get(h, ""): v for h, v in bfres.render_info(d, mat).items()}
            state = {k: v for k, v in state.items() if k.startswith(("gsys_render_state_", "gsys_depth_test_", "gsys_alpha_test_", "gsys_color_blend_"))}
            mblock = _material_block(fs, m, d, mat, names)
            # ("ghost" light: a few models' materials (adult Ruto, Impa, Dampe's ring) are stored with it full on, the model lit by its own
            # blue ambient in place of the scene, as a spirit is. The game shows them without it in play: the ratio at the archive's default, 0)
            if ghost and ghost[0] + 4 <= len(mblock): struct.pack_into("<f", mblock, ghost[0], 0.0)
            # (vs, fs: this material's own two stages, made smaller for the studio. About half the text of the program as translated, and
            # 2 of its 12 blocks: what the browser has to build. oot/glslfold.py)
            out_mats.append({"program": hexkey, "name": bfres._str(d, q(mat + 0x08)), "material": _b64(mblock),
                             "textures": textures, "state": state,
                             "vs": _folded(prog, "vs", mblock, textures, studio, sizes), "fs": _folded(prog, "fs", mblock, textures, studio, sizes)})
        defaults, vars_ = {}, {}
        for b in m["blocks"]:
            if b["defaults"]: defaults[b["name"]] = _b64(fs.d[b["defaults"]:b["defaults"] + b["size"]])
            v = _block_vars(b)
            if v: vars_[b["name"]] = {n: o for n, (o, _) in v.items()}
        for name, (data, _live) in studio.items(): defaults[name] = _b64(data)      # (the studio's fixed numbers: the page starts each block from these)
        # (the programs go without their text: each material carries its own smaller one)
        used = {k: {**p, "vs": {"layout": p["vs"]["layout"]}, "fs": {"layout": p["fs"]["layout"]}} for k, p in used.items()}
        res = {"ok": True, "materials": out_mats, "programs": used, "defaults": defaults, "vars": vars_,
               "sizes": {b["name"]: b["size"] for b in m["blocks"]}}
        _types[(rel, stamp)] = res
    try:
        if where and name: kept.put(where, name, json.dumps(res, separators=(",", ":")).encode())
    except Exception:
        pass      # (not kept: made again next run)
    return res

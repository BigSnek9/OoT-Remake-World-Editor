"""Skeletal animation clips (FSKA) as sampled bone tracks, for the viewer's living view (MAKER.md 8).

What is read from the game's own files, and what is not (honest list):
  read      the clip's name, frame count, loop flag; every bone's base pose; every curve's frames and its key values
            (key value = Offset + Scale * the key's first quantised number (unsigned), exact at the key frames); Euler or quaternion
            rotation (the clip's flag) converted to the same quaternion convention as `bfres.bones`.
  Quaternion curves (a cutscene's rotations, four floats per key) are blended with a normalised linear blend between keys.
  NOT read  the second quantised number stored with every key (the game's tangent or easing data: its meaning is not
            decoded), so **between keys the value is interpolated linearly** (`"interp": "linear"` in the header). Exact at
            every key. Curves of a kind not met in the game's idle clips (a key or curve type other than the two seen) are
            skipped, their bones keep the clip's base pose, and the number is reported as `skipped`.

`GET /api/anim?type=<actor type>` -> {"type", "idle": clip name or null, "clips": [{name, frames, loop}]} (skeletal clips)
`GET /api/anim?type=&clip=` -> binary: u32 little-endian length of a JSON header, the header (padded to 4 bytes), then
    float32 data. Header: {"type", "clip", "fps": 30, "frames", "loop", "bones": [the model's bone names, in skeleton order],
    "stride": 10, "data": byte offset of the data, "byName": true, "interp": "linear", "skipped": n, "animated": [names]}.
    Data: frames x bones x 10 float32: translation (3), rotation quaternion x y z w (4), scale (3), each local to the bone's
    parent like the skeleton's rest pose. A bone the clip does not mention carries its rest pose. A loop clip's last sample
    equals its first when the viewer wraps.
`GET /api/anim?type=&clip=&compact=1` -> the same, but only the bones the clip really moves are sent. The header gains
    "compact": true, "moving": [bone indices into "bones" whose track changes over time], "held": [bone indices that keep one
    pose all clip long that is not the rest pose]. Data = frames x len(moving) x 10 float32 (in the order of "moving"), then
    len(held) x 10 float32 (one pose each). Every other bone keeps the skeleton's rest pose. "animated" is still the list of
    names the clip mentions. Without compact=1 nothing changes.

Material animations (FMAA: water, waterfalls, flowing textures, texture swaps) -- what is read and what is not:
  read      the clip's name, frame count, loop flag; its texture list; per material: the texture matrices it moves (scale
            u v, rotation, translate u v: the water and waterfall scrolls) and the textures it swaps (which texture is
            shown on each frame: colour variants, faces). Curves are sampled per frame (every few frames on a very long clip:
            "step"); key values are exact, the curve's before/after rules (hold, repeat, mirror) are applied.
  NOT read  the names of shader parameters (the game stores 64-bit hashes; they are not decoded). A parameter is taken
            for a texture matrix only if its hash is one of five that the game moves at byte 0x10 or 0x14 (the translate
            of a texture matrix); a parameter never moved there is passed on as "params" with "meaning": "unknown" (these
            are probably glow, flicker and colour values: sampled exactly, but nothing says what they do). Boolean curves
            (visibility) are not read. A float-keyed or cubic curve is read as its key values joined by straight lines.
            "mode" on each matrix is the number the clip stores for the matrix mode (0 in all 425 matrices the game animates;
            null if a clip did not store one); "modeName" is the BFRES format's name for that number (0 Maya, 1 3ds Max,
            2 Softimage), not something the game's files spell out. How a mode combines scale, turn and slide is not in the
            files (the game's shader does it).
            A matrix part the clip does not mention is 1, 1, 0, 0, 0 (scale 1, no turn, no slide), which is a guess.
            Which clip plays on which actor is not in these files (it is in the game's logic): every clip of the actor's
            anim files is listed, and the player chooses.
`GET /api/anim?type=&mat=1` -> {"type", "clips": [{name, frames, loop, file, kinds, materials, auto}]} (material clips; auto: the actor table
    names it to play by itself)
`GET /api/anim?type=&mat=1&clip=` -> JSON {"type", "clip", "file", "fps": 30, "frames", "loop", "step": n (one sample per n
    frames), "samples", "textures": [names], "skipped", "materials": [{"material", "srt": [{"param", "values": [[su, sv,
    rot, tu, tv] per sample], "moves", "mode", "modeName"}] or null (one entry per texture matrix), "pattern": [texture name per frame] or
    null (the first swap), "patterns": [{"sampler", "names": [per frame]}] or null, "params": [{"param", "meaning":
    "unknown", "tracks": {byte offset: [value per sample]}, "constants": {byte offset: value}}] or null}]}.
"""
import json
import math
import os
import re
import struct
import sys

import numpy as np

from . import asb, bfres

FPS = 30
TARGETS = ("sx", "sy", "sz", "rx", "ry", "rz", "rw", "tx", "ty", "tz")   # (curve flag bits 6 to 15, in this order)
QUAT_BONE = 0x00100000   # (a bone record's flag in a clip whose rotation mode is 0x2000: this bone's turn is a quaternion (base x y z w, one whole-quaternion curve); every other bone's
#   is Euler x y z, its base stored with w = 1.0. From the files: in 162 such clips of 82 anim files every bone with the bit has a unit quaternion base and only an "rw" curve,
#   and every bone without it an Euler base. Link's whole set is such clips (Player_Adult_01 to 04, Player_Dark): read all as quaternions, Dark Link lay on his side in every
#   clip (a reported bug, 2026-11-23). Mode 0x1000 is all Euler, 0x0000 all quaternion)
BONE_ANIM = 0x38   # (bytes per bone animation record)
CURVE = 0x30       # (bytes per curve record)


class AnimError(ValueError):
    pass


class Bin(bytes):
    ctype = "application/octet-stream"


def _str(d, o):
    n = struct.unpack_from("<H", d, o)[0]
    return d[o + 2: o + 2 + n].decode("utf-8", "replace")


def _clip_at(d, a):
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    flags = struct.unpack_from("<H", d, a + 4)[0]
    frames, = struct.unpack_from("<i", d, a + 0x40)
    n_bones, = struct.unpack_from("<H", d, a + 0x4C)
    return {"at": a, "name": _str(d, q(a + 8)), "flags": flags, "frames": frames, "loop": bool(flags & 4), "n_bones": n_bones,
            "bone_anims": q(a + 0x28)}


def clips(d):
    """every skeletal clip record in an anim BFRES: [{name, frames, loop, flags, at, n_bones, bone_anims}]"""
    if d[:4] != b"FRES": raise AnimError("not a BFRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    arr, n = q(0x58), struct.unpack_from("<H", d, 0xE2)[0]
    out = []
    for i in range(n if arr else 0):
        a = arr + i * 0x50
        if d[a: a + 4] != b"FSKA": break
        out.append(_clip_at(d, a))
    return out


def _frames(d, off, n, ftype, mult=0.0):
    """the key frame numbers of a curve: stored as floats, or as 16-bit or 8-bit counts times the curve's frame step
    (`mult`, the float at record +0x20; when it is 0 the 16-bit counts are 1/32 frames and the 8-bit ones whole frames)"""
    if ftype == 2: return [v * mult if mult > 0 else v for v in d[off: off + n]]
    if ftype == 1: return [v * mult if mult > 0 else v / 32.0 for v in struct.unpack_from("<%dH" % n, d, off)]
    return list(struct.unpack_from("<%df" % n, d, off))


def _curve(d, c):
    """(frames, values) of one curve record, or None when its kind is not one the decoder knows"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    fo, ko = q(c), q(c + 8)
    fl, nk = struct.unpack_from("<HH", d, c + 0x10)
    scale, offset = struct.unpack_from("<2f", d, c + 0x24)
    ftype, ktype, ctype = fl & 3, (fl >> 2) & 3, (fl >> 4) & 7
    if ctype != 0 or ktype not in (0, 1, 2) or ftype not in (0, 1, 2) or nk < 1: return None
    fr = _frames(d, fo, nk, ftype, struct.unpack_from("<f", d, c + 0x20)[0])
    if ktype == 0:   # (float keys: a whole rotation quaternion x y z w per key, no quantisation: the cutscene clips)
        f = struct.unpack_from("<%df" % (4 * nk), d, ko)
        return fr, [tuple(f[4 * j: 4 * j + 4]) for j in range(nk)], "q"
    nums = struct.unpack_from("<%d%s" % (2 * nk, "H" if ktype == 1 else "B"), d, ko + 8)
    return fr, [offset + scale * a for a in nums[0::2]], "v"


def read_clip(d, name):
    """{"name", "frames", "loop", "euler", "bones": {bone name: {"base": {"s", "r", "t"} (each None when not flagged),
    "curves": {target: (frames, values)}}}, "skipped"}"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    rec = next((c for c in clips(d) if c["name"] == name), None)
    if rec is None: raise AnimError(f"no clip {name}")
    euler = (rec["flags"] & 0x7000) == 0x1000
    mixed = (rec["flags"] & 0x7000) == 0x2000      # (each bone says: see QUAT_BONE)
    out = {"name": name, "frames": rec["frames"], "loop": rec["loop"], "euler": euler, "bones": {}, "skipped": 0}
    for i in range(rec["n_bones"]):
        e = rec["bone_anims"] + i * BONE_ANIM
        nm = _str(d, q(e))
        co, base = q(e + 8), q(e + 0x10)
        flags, = struct.unpack_from("<I", d, e + 0x28)
        n_curves = d[e + 0x2E]
        b = struct.unpack_from("<10f", d, base) if base else None
        out["bones"][nm] = {
            "euler": euler or (mixed and not flags & QUAT_BONE),
            "base": {"s": list(b[0:3]) if b and flags & 0x08 else None, "r": list(b[3:7]) if b and flags & 0x10 else None,
                     "t": list(b[7:10]) if b and flags & 0x20 else None},
            "curves": {}}
        k = 0
        for bit, tgt in enumerate(TARGETS):
            if not flags & (0x40 << bit): continue
            if k >= n_curves: break
            cv = _curve(d, co + k * CURVE)
            k += 1
            if cv is None: out["skipped"] += 1
            elif cv[2] == "q": out["bones"][nm]["curves"]["rq"] = cv[:2]
            else: out["bones"][nm]["curves"][tgt] = cv[:2]
    return out


def _segment(fr, f):
    """(index of the last key whose frame is <= f, blend 0..1 to the next key); a repeated frame is a jump"""
    if f <= fr[0]: return 0, 0.0
    if f >= fr[-1]: return len(fr) - 1, 0.0
    lo, hi = 0, len(fr) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if fr[mid] <= f: lo = mid
        else: hi = mid
    if fr[lo + 1] == fr[lo]: return lo + 1, 0.0
    return lo, (f - fr[lo]) / (fr[lo + 1] - fr[lo])


def _quat_at(curve, f):
    """a quaternion curve (4 floats per key) at frame f: normalised linear blend of the two keys (shortest way round)"""
    fr, keys = curve
    j, t = _segment(fr, f)
    a = np.array(keys[j])
    if t == 0.0: return a / max(np.linalg.norm(a), 1e-12)
    b = np.array(keys[j + 1])
    if float(np.dot(a, b)) < 0: b = -b
    r = a + (b - a) * t
    return r / max(np.linalg.norm(r), 1e-12)


def _value(curve, f):
    fr, vals = curve
    if f <= fr[0]: return vals[0]
    if f >= fr[-1]: return vals[-1]
    lo, hi = 0, len(fr) - 1
    while hi - lo > 1:   # (the last key whose frame is <= f: a repeated frame is a jump)
        mid = (lo + hi) // 2
        if fr[mid] <= f: lo = mid
        else: hi = mid
    if fr[lo + 1] == fr[lo]: return vals[lo + 1]
    t = (f - fr[lo]) / (fr[lo + 1] - fr[lo])
    return vals[lo] + (vals[lo + 1] - vals[lo]) * t


def sample(clip, skeleton):
    """(float32 array [frames, bones, 10] in the skeleton's bone order (`bfres.bones` list): t(3), quaternion(4), s(3); the
    names of the bones the clip animates)"""
    n_frames = max(int(clip["frames"]), 1)
    out = np.zeros((n_frames, len(skeleton), 10), dtype=np.float32)
    names = []
    for bi, bone in enumerate(skeleton):
        out[:, bi, 0:3] = bone["t"]
        out[:, bi, 3:7] = bone["r"]
        out[:, bi, 7:10] = bone["s"]
        a = clip["bones"].get(bone["n"])
        if a is None: continue
        names.append(bone["n"])
        base, cv = a["base"], a["curves"]
        euler = a.get("euler", clip["euler"])
        comps = ("rx", "ry", "rz") if euler else ("rx", "ry", "rz", "rw")
        t0, s0 = base["t"] or bone["t"], base["s"] or bone["s"]
        base_r = (list(base["r"][:3]) if euler else list(base["r"])) if base["r"] else None
        spins = any(k in cv for k in comps) or "rq" in cv
        quat0 = None
        if not spins:
            quat0 = bfres._quat(bfres._rot(np.array(base_r), euler)) if base_r else np.array(bone["r"])
        for f in range(n_frames):
            out[f, bi, 0:3] = [_value(cv[k], f) if k in cv else t0[i] for i, k in enumerate(("tx", "ty", "tz"))]
            out[f, bi, 7:10] = [_value(cv[k], f) if k in cv else s0[i] for i, k in enumerate(("sx", "sy", "sz"))]
            if "rq" in cv:
                out[f, bi, 3:7] = _quat_at(cv["rq"], f)
            elif spins:
                dflt = base_r or ([0.0, 0.0, 0.0] if euler else [0.0, 0.0, 0.0, 1.0])
                r = np.array([_value(cv[k], f) if k in cv else dflt[i] for i, k in enumerate(comps)])
                out[f, bi, 3:7] = bfres._quat(bfres._rot(r, True)) if euler else r / max(np.linalg.norm(r), 1e-12)
            else:
                out[f, bi, 3:7] = quat0
    return out, names


# ---- material animations (FMAA) ---------------------------------------------------------------------------------------

MAT_CLIP = 0x70    # (bytes per material clip record in the BFRES)
MAT_DATA = 0x40    # (per material in a clip)
PARAM_INFO = 0x18  # (per shader parameter a material animates)
TEX_INFO = 0x10    # (per texture slot a material swaps)


def material_clips(d):
    """[{"at", "name", "frames", "loop", "n_mat", "path"}] for the FMAA clips of an anim BFRES"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    arr, n = q(0x68), struct.unpack_from("<H", d, 0xE4)[0]
    out = []
    for i in range(n if arr else 0):
        a = arr + i * MAT_CLIP
        if d[a: a + 4] != b"FMAA": break
        flags = struct.unpack_from("<H", d, a + 4)[0]
        out.append({"at": a, "name": _str(d, q(a + 8)), "frames": struct.unpack_from("<i", d, a + 0x58)[0], "loop": bool(flags & 4),
                    "n_mat": struct.unpack_from("<H", d, a + 0x62)[0], "path": _str(d, q(a + 0x10)) if q(a + 0x10) else ""})
    return out


def _mcurve(d, c):
    """one material curve as {"frames", "values", "kind" (linear|step|baked), "start", "end", "pre", "post", "target"}, or
    None for a kind that is not read (boolean curves). Cubic curves are read as their key values, joined in straight lines."""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    fo, ko = q(c), q(c + 8)
    fl, nk, target = struct.unpack_from("<HHI", d, c + 0x10)
    start, end, step = struct.unpack_from("<3f", d, c + 0x18)
    scale, offset = struct.unpack_from("<2f", d, c + 0x24)
    ftype, ktype, ctype = fl & 3, (fl >> 2) & 3, (fl >> 4) & 7
    if nk < 1 or ftype == 3 or ktype == 3 or ctype in (6, 7): return None
    fr = _frames(d, fo, nk, ftype, step)
    fmt = {0: "i" if ctype in (4, 5) else "f", 1: "H", 2: "B"}[ktype]
    if ctype in (2, 3, 4, 5): nums = list(struct.unpack_from("<%d%s" % (nk, fmt), d, ko))
    elif ctype == 1 and ktype == 0: nums = list(struct.unpack_from("<%df" % (2 * nk), d, ko))[0::2]
    elif ctype == 1: nums = list(struct.unpack_from("<%d%s" % (nk, fmt), d, ko))   # (quantised linear: the key values, then a block of numbers that is 0 in most curves and not read)
    elif ktype == 0: nums = list(struct.unpack_from("<%df" % (2 * nk), d, ko))[0::2]
    else: nums = list(struct.unpack_from("<%d%s" % (2 * nk, fmt), d, ko + 8))[0::2]
    vals = [float(v) if ktype == 0 and ctype not in (4, 5) else offset + scale * v for v in nums]
    return {"frames": fr, "values": vals, "kind": "step" if ctype in (3, 4, 5) else "baked" if ctype == 2 else "linear",
            "start": start, "end": end, "pre": (fl >> 8) & 3, "post": (fl >> 10) & 3, "target": target}


def read_material_clip(d, name):
    """{"name", "frames", "loop", "textures": [names], "materials": [{"name", "params": [{"hash", "curves": {target byte
    offset: curve}, "constants": {target byte offset: value}}], "patterns": [{"sampler", "curve" or None, "constant" or None}]}],
    "skipped"}"""
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    rec = next((c for c in material_clips(d) if c["name"] == name), None)
    if rec is None: raise AnimError(f"no material clip {name}")
    a = rec["at"]
    tex_at, n_tex = q(a + 0x38), struct.unpack_from("<I", d, a + 0x6C)[0]
    textures = [_str(d, q(tex_at + 8 * j)) for j in range(n_tex)] if tex_at else []
    out = {"name": name, "frames": rec["frames"], "loop": rec["loop"], "textures": textures, "materials": [], "skipped": 0}
    mats = q(a + 0x28)
    for m in range(rec["n_mat"]):
        md = mats + m * MAT_DATA
        pi, ti, cu, co = q(md + 8), q(md + 0x10), q(md + 0x18), q(md + 0x20)
        n_par, n_tex_i, n_const, n_cur = struct.unpack_from("<4H", d, md + 0x32)
        curves = {}

        def curve(j):
            if j not in curves: curves[j] = _mcurve(d, cu + j * 0x30)
            return curves[j]
        consts = [struct.unpack_from("<If", d, co + 8 * j) for j in range(n_const)] if co else []
        raws = [struct.unpack_from("<I", d, co + 8 * j + 4)[0] for j in range(n_const)] if co else []   # (the same numbers as whole numbers: a mode is one)
        mat = {"name": _str(d, q(md)), "params": [], "patterns": []}
        for j in range(n_par):
            e = pi + j * PARAM_INFO
            begin, n_f, n_i, c_begin, c_n, _sub = struct.unpack_from("<6H", d, e + 8)
            p = {"hash": "%016x" % q(e), "curves": {}, "constants": {}, "raw": {}}
            for k in range(begin, begin + n_f + n_i):
                cv = curve(k) if k < n_cur else None
                if cv is None: out["skipped"] += 1
                else: p["curves"][cv["target"]] = cv
            for k in range(c_begin, c_begin + c_n):
                if k < len(consts): p["constants"][consts[k][0]], p["raw"][consts[k][0]] = consts[k][1], raws[k]
            mat["params"].append(p)
        for j in range(n_tex_i):
            e = ti + j * TEX_INFO
            c_idx, k_idx = struct.unpack_from("<HH", d, e + 8)
            sampler = _str(d, q(e)) if q(e) else ""
            cv = curve(c_idx) if c_idx != 0xFFFF and c_idx < n_cur else None
            if c_idx != 0xFFFF and cv is None: out["skipped"] += 1
            const = consts[k_idx][1] if k_idx != 0xFFFF and k_idx < len(consts) else None
            mat["patterns"].append({"sampler": sampler, "curve": cv, "constant": const})
        out["materials"].append(mat)
    return out


def _wrap(cv, f):
    """frame f inside the curve's own range, by its before/after rules (0 hold, 1 repeat, 2 mirror, 3 repeat and keep
    adding); returns (frame, whole turns added)"""
    s, e = cv["start"], cv["end"]
    if e <= s or s <= f <= e: return f, 0
    mode = cv["post"] if f > e else cv["pre"]
    if mode == 0: return (e if f > e else s), 0
    span = e - s
    turns, r = divmod(f - s, span)
    if mode == 2: return (s + r if int(turns) % 2 == 0 else e - r), 0
    return s + r, int(turns)


def _meval(cv, f):
    """the value of a material curve at frame f"""
    f, turns = _wrap(cv, f)
    fr, vals = cv["frames"], cv["values"]
    if f <= fr[0]: v = vals[0]
    elif f >= fr[-1]: v = vals[-1]
    else:
        lo, hi = 0, len(fr) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if fr[mid] <= f: lo = mid
            else: hi = mid
        if cv["kind"] == "step" or fr[lo + 1] == fr[lo]: v = vals[lo]
        else: v = vals[lo] + (vals[lo + 1] - vals[lo]) * (f - fr[lo]) / (fr[lo + 1] - fr[lo])
    return v + turns * (vals[-1] - vals[0]) if turns and cv["post"] == 3 else v


# Parameters whose animated bytes include 0x10 or 0x14 in some clip of the game are texture matrices (the UV transform of
# a texture layer: mode at 0, scale u at 4, scale v at 8, rotation at 0xC, translate u at 0x10, translate v at 0x14).
# The game stores parameter names as 64-bit hashes that are not decoded, so these are recognised by their bytes, not by name.
TEX_MATRIX = frozenset(("5e0f8e359deb7624", "50c1cd846e0ac918", "90b8a4f549d4833d", "6c1ce8c59b7933be", "1acfdd0d3cd77935"))
SRT_BYTES = (4, 8, 0xC, 0x10, 0x14)
SRT_DEFAULT = (1.0, 1.0, 0.0, 0.0, 0.0)
SRT_MODES = {0: "Maya", 1: "3ds Max", 2: "Softimage"}   # (the BFRES format's names for the number; the game stores the number)
MAX_SAMPLES = 1200   # (a long clip is sampled every few frames, the header says how many: "step")


def _r(v):
    return round(float(v), 5)


def _mode(p):
    """the texture matrix mode the clip stores for this parameter (byte 0 of the parameter): {"mode": number or None, "modeName"}"""
    m = p["raw"].get(0)
    return {"mode": m, "modeName": SRT_MODES.get(m)}


def sample_material(clip):
    """the JSON-able answer for one decoded material clip (see the module doc)"""
    frames = max(int(clip["frames"]), 1)
    step = max(1, -(-frames // MAX_SAMPLES))
    at = list(range(0, frames, step))
    mats, not_read = [], []
    for m in clip["materials"]:
        srt, other = [], []
        for p in m["params"]:
            offs = sorted(set(p["curves"]) | set(p["constants"]))
            if not any(o in p["curves"] for o in offs):
                if p["hash"] in TEX_MATRIX:
                    srt.append({"param": p["hash"], "values": [list(_r(p["constants"].get(o, SRT_DEFAULT[j])) for j, o in enumerate(SRT_BYTES))] * len(at),
                                "moves": False, **_mode(p)})
                continue   # (a parameter that is only set to a value: it does not change over time, nothing to play)
            if p["hash"] in TEX_MATRIX:
                rows = []
                for f in at:
                    rows.append([_r(_meval(p["curves"][o], f)) if o in p["curves"] else _r(p["constants"].get(o, SRT_DEFAULT[j]))
                                 for j, o in enumerate(SRT_BYTES)])
                srt.append({"param": p["hash"], "values": rows, "moves": True, **_mode(p)})
            else:
                other.append({"param": p["hash"], "meaning": "unknown",
                              "tracks": {str(o): [_r(_meval(cv, f)) for f in at] for o, cv in sorted(p["curves"].items())},
                              "constants": {str(o): _r(v) for o, v in sorted(p["constants"].items())}})
        pats = []
        for pt in m["patterns"]:
            names = clip["textures"]
            pick = lambda v: names[int(round(v))] if 0 <= int(round(v)) < len(names) else None
            if pt["curve"] is not None: seq = [pick(_meval(pt["curve"], f)) for f in range(frames)]
            elif pt["constant"] is not None: seq = [pick(pt["constant"])] * frames
            else: continue
            pats.append({"sampler": pt["sampler"], "names": seq})
        mats.append({"material": m["name"], "srt": srt or None, "pattern": pats[0]["names"] if pats else None,
                     "patterns": pats or None, "params": other or None})
    return {"clip": clip["name"], "fps": FPS, "frames": frames, "loop": clip["loop"], "step": step, "samples": len(at),
            "textures": clip["textures"], "materials": mats, "skipped": clip["skipped"]}


def material_files(game, actor):
    """the anim files an actor type's material clips can be in: the ones its animation set names, and Model/<type>.anim"""
    out = []
    try: out += list(info(game, actor).get("anim_files", []))
    except Exception: pass
    own = f"Model/{actor}.anim.bfres.zs"
    if own not in out: out.append(own)
    return out


def list_material_clips(game, actor):
    """{"type", "clips": [{name, frames, loop, materials, file, kinds, auto}]} for the material clips of a type. `auto`: the game plays it on this type by
    itself, its actor table naming it (RSDB ActorInfo `ASInfoAutoPlayMaterials`: the five poison bog planes share one anim file of five clips, each type
    names its own)"""
    from . import level
    auto = set(level.catalog(game).auto_materials.get(actor, ()))
    clips = []
    for rel in material_files(game, actor):
        try: d = game.read(rel)[0]
        except (OSError, KeyError, ValueError): continue
        if d[:4] != b"FRES": continue
        for c in material_clips(d):
            r = read_material_clip(d, c["name"])
            kinds = sorted({"texture matrix" if p["hash"] in TEX_MATRIX else "other values" for m in r["materials"] for p in m["params"] if p["curves"]}
                           | {"texture swap" for m in r["materials"] if any(x["curve"] or x["constant"] is not None for x in m["patterns"])})
            clips.append({"name": c["name"], "frames": c["frames"], "loop": c["loop"], "file": rel, "kinds": kinds,
                          "materials": [m["name"] for m in r["materials"]], "auto": c["name"] in auto})
    return {"type": actor, "clips": clips}


def material_clip_json(game, actor, clip):
    for rel in material_files(game, actor):
        try: d = game.read(rel)[0]
        except (OSError, KeyError, ValueError): continue
        if d[:4] == b"FRES" and any(c["name"] == clip for c in material_clips(d)):
            out = sample_material(read_material_clip(d, clip))
            out["type"], out["file"] = actor, rel
            return out
    raise AnimError(f"{actor} has no material clip {clip}")


# ---- per actor type ---------------------------------------------------------------------------------------------

def idle_clip(info):
    """the clip an actor's idle plays: the first clip of its Wait command (the idle rule of STATUS_D), else the first
    looping clip with Wait in its name, else a flyer's looping Fly clip, else a looping Walk_F, else None. `info` is `asb.actor_animations`' answer."""
    have = {c["name"]: c for c in info.get("clips", []) if c["kind"] == "skeletal"}
    # (a creature that plays another's whole set and has a Wait of its own name comes first: Dark Link carries Link's 485 commands, none of them a plain
    # Wait, and `DarkWait`, "(Dark_Wait (loop) + ...)". He stood in the first looping clip with Wait in its name, one of Link's scene poses (a reported
    # bug, 2026-11-14: the editor showed him as plain Link in a strange pose))
    actor, cmds = str(info.get("actor", "")), list(info.get("commands", []))
    own = [c for c in cmds if re.fullmatch(r"[A-Z][a-z]+Wait", c["name"]) and c["name"][:-4] in actor]
    for cmd in own + cmds:
        if cmd in own or cmd["name"] in ("Wait", "Act_Wait", "Def_Wait"):
            plays = str(cmd.get("plays") or "")
            first = plays.split(" (")[0].split(" ->")[0].strip()
            # (a Wait that picks at random, the frog's "random(Def_Wait (loop) | Def_Wait_Random_A | ...)": the clips in the order the command names them,
            # the looping one first. Its first word was "random", no clip, and the first of the command's whole clip list was taken: Big_Swing_R_Ed, the
            # end of a swing, so the frogs stood frozen mid-move (a reported bug, 2026-11-14))
            said = [n for n in re.findall(r"[A-Za-z0-9_]+", plays) if n in have]
            said.sort(key=lambda n: 0 if re.search(re.escape(n) + r" \(loop\)", plays) else 1)
            names = [n for n in [first] + said + list(cmd.get("clips", [])) if n in have]
            plain = [n for n in names if "Random" not in n]   # (the plain idle, not one of the random fidgets)
            if plain or names: return (plain or names)[0]
    for n, c in have.items():
        if "Wait" in n and c["loop"]: return n
    for n, c in have.items():       # (a flyer with no Wait, the Peahat Larva: its looping Fly clip is what it does while it waits)
        if n.startswith("Fly") and c["loop"] and "Burned" not in n: return n
    if "Walk_F" in have and have["Walk_F"]["loop"]: return "Walk_F"      # (the Biri, which floats along: no Wait or Fly clip, only walks and attack moves)
    return None


_cache = {}


def info(game, actor):
    """`asb.actor_animations` (cached per game folder and type)"""
    key = (game.romfs, actor)
    if key not in _cache: _cache[key] = asb.actor_animations(game, actor)
    return _cache[key]


def own_clips(i):
    """an actor's skeletal clips by name, one each: where two of its anim files have a clip of one name, the LATER file's (the actor's
    list names the shared set first, then its own: Nabooru's own Def_Wait and face idle, made on her skeleton, over the Gerudo's shared
    ones. The first was taken, the shared set's, and her face went out of shape as it played, seen 2026-11-18)"""
    out = {}
    for c in i["clips"]:
        if c["kind"] == "skeletal": out[c["name"]] = c
    return out


def list_clips(game, actor):
    """{"type", "idle", "clips": [{name, frames, loop}]} for the skeletal clips an actor has"""
    i = info(game, actor)
    return {"type": actor, "idle": idle_clip(i),
            "clips": [{"name": c["name"], "frames": c["frames"], "loop": c["loop"]} for c in own_clips(i).values()]}


def retarget(data, clip, skeleton):
    """a clip from a set the game marks IsRetarget, fitted to this skeleton, in place: each bone's place is the skeleton's own, moved by what
    the clip moves it from the clip's own base (the set's skeleton: the Gerudo's Nose bone is 3 cm from where Nabooru's is). Turns stay the
    clip's: against the clips Nabooru has in both sets that is right to about 5 degrees on the body (her walk), where carrying the turn over
    from rest to rest was 26 off. Not known from the files: how the game fits a face bone whose rest turn differs between the two."""
    for bi, bone in enumerate(skeleton):
        a = clip["bones"].get(bone["n"])
        base = a["base"]["t"] if a else None
        if base is None: continue
        data[:, bi, 0:3] += np.array(bone["t"], dtype=np.float32) - np.array(base, dtype=np.float32)
    return data


def compact(data, bones, tol=1e-5):
    """(moving, held, block): indices of the bones whose track changes over time, indices of the bones that hold one pose
    that is not the rest pose, and the float32 data of just those (moving: [frames, n, 10], then held: [n, 10]). The bones
    the clip leaves alone are not sent: the player keeps their rest pose."""
    rest = np.array([list(b["t"]) + list(b["r"]) + list(b["s"]) for b in bones], dtype=np.float32)
    moving, held = [], []
    for i in range(data.shape[1]):
        track = data[:, i, :]
        if float(np.abs(track - track[0]).max()) > tol: moving.append(i)
        elif float(np.abs(track[0] - rest[i]).max()) > tol: held.append(i)
    block = np.concatenate([data[:, moving, :].reshape(-1, 10), data[0, held, :].reshape(-1, 10)]) if (moving or held) else np.zeros((0, 10), np.float32)
    return moving, held, block


def clip_bytes(game, actor, clip, small=False):
    """the binary answer for one clip (see the module doc); AnimError when the actor or clip is unknown. `small` sends only
    the bones the clip really moves (header `moving`, `held`; see the module doc)"""
    from . import kept, level, packed
    i = info(game, actor)
    rec = own_clips(i).get(clip)
    if rec is None: raise AnimError(f"{actor} has no skeletal clip {clip}")
    cat = level.catalog(game)      # (the one kept per game folder: reading it again took a third of a second for every clip asked for)
    if actor not in cat.model: raise AnimError(f"{actor} has no model")
    # (kept between runs, oot/kept.py: sampling a clip takes about half a second and an area asks for dozens. The answer depends on the model's
    # file, the clip's file and the readers here; an answer that is an error is never kept)
    where = kept.folder("anim", os.path.normcase(game.romfs), sys.modules[__name__], bfres, packed)
    name = kept.key(game, actor, clip, "small" if small else "whole", "romfs:" + cat.model[actor], "romfs:" + rec["file"])
    have = kept.get(where, name)
    if have is not None: return Bin(have)
    skeleton = bfres.bones(game.read(cat.model[actor])[0])
    if not skeleton: raise AnimError(f"{actor}'s model has no skeleton")
    c = read_clip(game.read(rec["file"])[0], clip)
    data, animated = sample(c, skeleton)
    if rec["file"] in (i.get("retarget") or ()): retarget(data, c, skeleton)
    head = {"type": actor, "clip": clip, "fps": FPS, "frames": int(data.shape[0]), "loop": c["loop"],
            "bones": [b["n"] for b in skeleton], "stride": 10, "byName": True, "interp": "linear", "skipped": c["skipped"],
            "animated": animated}
    if small:
        moving, held, data = compact(data, skeleton)
        head["compact"] = True
        head["moving"], head["held"] = moving, held
    body = json.dumps(head, separators=(",", ":")).encode("utf-8")
    pad = (-len(body)) % 4
    off = 4 + len(body) + pad
    head["data"] = off
    body = json.dumps(head, separators=(",", ":")).encode("utf-8")
    pad = (-len(body)) % 4
    off2 = 4 + len(body) + pad
    if off2 != off:   # (the offset's own digits changed the length)
        head["data"] = off2
        body = json.dumps(head, separators=(",", ":")).encode("utf-8")
        pad = (-len(body)) % 4
    out = struct.pack("<I", len(body) + pad) + body + b" " * pad + data.astype("<f4").tobytes()
    kept.put(where, name, out)
    return Bin(out)


def routes(ApiError, game):
    """GET /api/anim"""
    def anim(q, body):
        t = q.get("type", "")
        if not t or not all(ch.isalnum() or ch in "_.-" for ch in t): raise ApiError(400, "bad-type", "type= must be a game type name")
        try:
            if q.get("mat"):   # (material animations: mat=1 lists them, with clip= one is answered in JSON)
                if not q.get("clip"): return 200, list_material_clips(game, t)
                return 200, material_clip_json(game, t, q["clip"])
            if not q.get("clip"): return 200, list_clips(game, t)
            return 200, clip_bytes(game, t, q["clip"], small=q.get("compact") in ("1", "true", "yes"))
        except (AnimError, OSError, KeyError, ValueError) as e:
            raise ApiError(404, "no-anim", str(e))
    return {("GET", "/api/anim"): anim}

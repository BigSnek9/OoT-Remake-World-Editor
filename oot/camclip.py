r"""The game's recorded camera clips: CameraAnimation/<name>.camera.bfres.zs (Switch BFRES v10: FSCN scenes with one FCAM camera each, and optional
embedded .recb key lists). Moved here from experiments/cutscenes/clip/camclip.py, where it reads and writes all 236 game files byte for byte [test].

Facts (tasks/refs/cutscenes/camera_clips.md; tasks/atlas/cutscenes.md "Recorded clips"):
  - a camera in aim mode (FCAM flags 0x0400) is its position and the point it looks at, metres in the clip's root space; fov in radians [files + test];
  - curves are cubic Hermite with a slope per frame (the NintendoWare cubic; it reproduces the game's recorded last frames, §6) [test, evaluator not
    found in the program];
  - a camera's base data is its curves' values at frame 0 [files: 5,238 of 5,279];
  - the size table's entry for a clip is round32(size) + 4968 + 256 per .recb + (168 + 32 per scene) [files: 236 of 236].

  read(data) -> {...}; write(f) -> bytes; pose(cam, frame) -> {field: value}; make(name, scenes) -> bytes, a new clip of the game's layout (newclip.py's
  recipe); hermite_keys(frames, values) -> [(frame, value, slope)]; table_entry(data) -> the size table's entry for it.
"""
import math
import struct

from .evfl import build_dic

TARGET = {0x00: "near", 0x04: "far", 0x08: "aspect", 0x0C: "fov", 0x10: "px", 0x14: "py", 0x18: "pz",
          0x1C: "rx", 0x20: "ry", 0x24: "rz", 0x28: "twist"}
BASE_FIELDS = ("near", "far", "aspect", "fov", "px", "py", "pz", "rx", "ry", "rz", "twist")


def _s(d, o):
    n = struct.unpack_from("<H", d, o)[0]
    return d[o + 2:o + 2 + n].decode()


class Curve:
    pass


def read_curve(d, r):
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    c = Curve()
    fo, ko = q(r), q(r + 8)
    c.flags, nk, c.target = struct.unpack_from("<HHI", d, r + 0x10)
    c.start, c.end, c.fscale, c.scale, c.offset, c.delta = struct.unpack_from("<6f", d, r + 0x18)
    c.pad = d[r + 0x2C:r + 0x30]
    ft, kt, ct = c.flags & 3, (c.flags >> 2) & 3, (c.flags >> 4) & 7
    c.ft, c.kt, c.ct = ft, kt, ct
    c.raw_frames = list(struct.unpack_from("<%d%s" % (nk, "fHB"[ft]), d, fo))
    if kt == 0:
        c.khead = None
        f = struct.unpack_from("<%df" % (2 * nk), d, ko)
    else:
        c.khead = struct.unpack_from("<2f", d, ko)          # (slope scale, slope offset)
        f = struct.unpack_from("<%d%s" % (2 * nk, "fHB"[kt]), d, ko + 8)
    c.raw_keys = [(f[2 * i], f[2 * i + 1]) for i in range(nk)]
    step = c.fscale if c.flags & 0x400 else (1.0, 1 / 32.0, 1.0)[ft]
    c.frames = [v * step for v in c.raw_frames]
    if kt == 0:
        c.values = [a for a, b in c.raw_keys]; c.slopes = [b for a, b in c.raw_keys]
    else:
        ss, so = c.khead
        c.values = [c.offset + c.scale * a for a, b in c.raw_keys]
        c.slopes = [so + ss * b for a, b in c.raw_keys]
    c.name = TARGET.get(c.target, hex(c.target))
    return c


def read(d):
    if d[:8] != b"FRES    ": raise ValueError("not FRES")
    q = lambda o: struct.unpack_from("<Q", d, o)[0]
    f = {"version": d[8:12], "align": d[0x0E], "name": _s(d, q(0x20)), "scenes": [], "externals": []}
    f["filename"] = _s(d, struct.unpack_from("<I", d, 0x10)[0] - 2)
    nsc, next_ = struct.unpack_from("<HH", d, 0xEA)
    arr = q(0x98)
    for i in range(nsc):
        a = arr + 0x60 * i
        sc = {"name": _s(d, q(a + 8)), "path": _s(d, q(a + 0x10)), "cameras": []}
        ncam = struct.unpack_from("<H", d, a + 0x5A)[0]
        for j in range(ncam):
            c = q(a + 0x18) + 0x40 * j
            cam = {"name": _s(d, q(c + 8)), "flags": struct.unpack_from("<H", d, c + 4)[0]}
            cam["frames"], cam["baked"] = struct.unpack_from("<iI", d, c + 0x30)
            nc = d[c + 0x3A]
            b = q(c + 0x18)
            cam["base"] = dict(zip(BASE_FIELDS, struct.unpack_from("<11f", d, b)))
            cam["base_tail"] = d[b + 0x2C:b + 0x38]
            cam["curves"] = [read_curve(d, q(c + 0x10) + 0x30 * k) for k in range(nc)]
            cam["loop"] = bool(cam["flags"] & 4)
            cam["euler"] = bool(cam["flags"] & 0x100)
            cam["perspective"] = bool(cam["flags"] & 0x400)
            sc["cameras"].append(cam)
        f["scenes"].append(sc)
    if next_:
        ea, ed = q(0xB8), q(0xC0)
        for i in range(next_):
            o, sz = struct.unpack_from("<QI", d, ea + 16 * i)
            f["externals"].append((_s(d, q(ed + 8 + 16 * (i + 1) + 8)), d[o:o + sz]))
    st = q(0xD0) - 0x14   # (the header's u16 at 0x16 holds only the low 16 bits of the _STR place)
    n = struct.unpack_from("<I", d, st + 0x10)[0]
    o, order = st + 0x14, []
    for _ in range(n + 1):
        s = _s(d, o); order.append(s); o += 2 + len(s.encode()) + 1; o += o & 1
    f["string_order"] = order
    return f


# ---------------- sampling ----------------

def eval_curve(c, fr):
    """cubic Hermite between keys: value and slope (per frame) at each key"""
    F, V, S = c.frames, c.values, c.slopes
    if fr <= F[0]: return V[0]
    if fr >= F[-1]: return V[-1]
    lo, hi = 0, len(F) - 1
    while hi - lo > 1:
        m = (lo + hi) // 2
        if F[m] <= fr: lo = m
        else: hi = m
    h = F[lo + 1] - F[lo]
    if h <= 0: return V[lo + 1]
    t = (fr - F[lo]) / h
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * V[lo] + (t3 - 2 * t2 + t) * h * S[lo]
            + (-2 * t3 + 3 * t2) * V[lo + 1] + (t3 - t2) * h * S[lo + 1])


def pose(cam, fr):
    v = dict(cam["base"])
    for c in cam["curves"]:
        v[c.name] = eval_curve(c, fr)
    return v


# ---------------- writer ----------------

class W:
    def __init__(s):
        s.b = bytearray(); s.ptrs = set(); s.sfix = []; s.ext_ptrs = set()

    def alloc(s, n, a=8):
        s.b += bytes(-len(s.b) % a); o = len(s.b); s.b += bytes(n); return o

    def put(s, fmt, o, *v): struct.pack_into("<" + fmt, s.b, o, *v)

    def ptr(s, o, target=0):
        s.ptrs.add(o)
        if target: s.put("Q", o, target)

    def sptr(s, o, text):
        s.ptrs.add(o); s.sfix.append((o, text))

    def dic(s, names):
        nodes = build_dic(names)
        p = s.alloc(8 + 16 * len(nodes))
        s.put("I", p + 4, len(names))
        for i, (bit, l, r, n) in enumerate(nodes):
            s.put("IHH", p + 8 + 16 * i, bit, l, r)
            s.sptr(p + 16 + 16 * i, n)
        return p


FRES_PTRS = (0x20, 0x28, 0x30) + tuple(range(0x58, 0xA8, 8)) + (0xB8, 0xC0, 0xD0)


def rlt_entries(ptrs):
    """grouping of pointer places: runs of adjacent pointers; a run joins later runs of the same length at a fixed stride"""
    ps = sorted(ptrs)
    runs, i = [], 0
    while i < len(ps):
        j = i
        while j + 1 < len(ps) and ps[j + 1] == ps[j] + 8 and j + 1 - i < 255: j += 1
        runs.append((ps[i], j - i + 1)); i = j + 1
    at = {p: k for k, (p, n) in enumerate(runs)}
    taken = [False] * len(runs)
    out = []
    for k, (p, n) in enumerate(runs):
        if taken[k]: continue
        taken[k] = True
        cnt, pad = 1, 0
        nxt = next((m for m in range(k + 1, len(runs)) if not taken[m] and runs[m][1] == n), None)
        if nxt is not None:
            stride = runs[nxt][0] - p
            if stride // 8 - n <= 255:
                pad = stride // 8 - n
                while True:
                    m = at.get(p + cnt * stride)
                    if m is None or taken[m] or runs[m][1] != n or cnt >= 0xFFFF: break
                    taken[m] = True; cnt += 1
                if cnt == 1: pad = 0
        out.append((p, cnt, n, pad))
    return out


def write(f):
    w = W()
    w.alloc(0xF0)
    w.b[0:8] = b"FRES    "; w.b[8:12] = f["version"]; w.put("H", 0x0C, 0xFEFF); w.b[0x0E] = f["align"]
    for o in FRES_PTRS: w.ptrs.add(o)
    w.sptr(0x20, f["name"])
    scenes, exts = f["scenes"], f["externals"]
    w.put("HH", 0xEA, len(scenes), len(exts))
    sarr = w.alloc(0x60 * len(scenes)) if scenes else 0
    for i, sc in enumerate(scenes):
        a = sarr + 0x60 * i
        w.b[a:a + 4] = b"FSCN"
        for k in range(8, 0x58, 8): w.ptrs.add(a + k)
        w.sptr(a + 8, sc["name"]); w.sptr(a + 0x10, sc["path"])
        w.put("H", a + 0x5A, len(sc["cameras"]))
    earr = w.alloc(16 * len(exts)) if exts else 0
    if scenes: w.ptr(0x98, sarr); w.ptr(0xA0, w.dic([s["name"] for s in scenes]))
    if exts: w.ptr(0xB8, earr); w.ptr(0xC0, w.dic([n for n, _ in exts]))
    for i, sc in enumerate(scenes):
        a = sarr + 0x60 * i
        carr = w.alloc(0x40 * len(sc["cameras"]))
        w.ptr(a + 0x18, carr)
        w.ptr(a + 0x20, w.dic([c["name"] for c in sc["cameras"]]))
        for j, cam in enumerate(sc["cameras"]):
            c = carr + 0x40 * j
            w.b[c:c + 4] = b"FCAM"; w.put("H", c + 4, cam["flags"])
            for k in range(8, 0x30, 8): w.ptrs.add(c + k)
            w.sptr(c + 8, cam["name"])
            w.put("iI", c + 0x30, cam["frames"], cam["baked"])
            w.b[c + 0x3A] = len(cam["curves"])
            cu = w.alloc(0x30 * len(cam["curves"])) if cam["curves"] else 0
            if cu: w.ptr(c + 0x10, cu)
            b = w.alloc(0x38)
            w.put("11f", b, *[cam["base"][k] for k in BASE_FIELDS]); w.b[b + 0x2C:b + 0x38] = cam["base_tail"]
            w.ptr(c + 0x18, b)
            for k, cv in enumerate(cam["curves"]):
                r = cu + 0x30 * k
                nk = len(cv.raw_frames)
                w.put("HHI6f", r + 0x10, cv.flags, nk, cv.target, cv.start, cv.end, cv.fscale, cv.scale, cv.offset, cv.delta)
                w.b[r + 0x2C:r + 0x30] = cv.pad
                fo = w.alloc(nk * (4, 2, 1)[cv.ft]); w.put("%d%s" % (nk, "fHB"[cv.ft]), fo, *cv.raw_frames)
                flat = [x for kv in cv.raw_keys for x in kv]
                if cv.kt == 0:
                    ko = w.alloc(8 * nk); w.put("%df" % (2 * nk), ko, *flat)
                else:
                    ko = w.alloc(8 + nk * 2 * (2, 1)[cv.kt - 1]); w.put("2f", ko, *cv.khead)
                    w.put("%d%s" % (2 * nk, "HB"[cv.kt - 1]), ko + 8, *flat)
                w.ptr(r, fo); w.ptr(r + 8, ko)
    # string table
    st = w.alloc(0x14)
    w.b[st:st + 4] = b"_STR"
    used = set(t for _, t in w.sfix) | {f["filename"], ""}
    order = [s for s in f.get("string_order", []) if s in used]
    if "" not in order: order.insert(0, "")
    order += [s for s in sorted(used) if s not in order]
    w.put("I", st + 0x10, len(order) - 1)
    where = {}
    for s in order:
        if len(w.b) % 2: w.b += b"\0"
        where[s] = len(w.b); e = s.encode(); w.b += struct.pack("<H", len(e)) + e + b"\0"
    if len(w.b) % 2: w.b += b"\0"
    strend = len(w.b)
    for o, t in w.sfix: w.put("Q", o, where[t])
    w.put("I", 0x10, where[f["filename"]] + 2)
    w.put("Q", 0xD0, where[""]); w.put("Q", 0xD8, strend - st)
    sec5 = None
    for i, (n, data) in enumerate(exts):
        w.b += bytes(-len(w.b) % 16)
        if sec5 is None: sec5 = len(w.b)
        w.put("QI", earr + 16 * i, len(w.b), len(data)); w.ext_ptrs.add(earr + 16 * i)
        w.b += data
    w.b += bytes(-len(w.b) % (1 << f["align"]))
    rlt = len(w.b)
    w.put("H", 0x16, st & 0xFFFF); w.put("I", 0x18, rlt)
    w.put("I", st + 8, rlt - st)
    main = rlt_entries(w.ptrs)
    ext = rlt_entries(w.ext_ptrs) if exts else []
    w.b += b"_RLT" + struct.pack("<III", rlt, 6, 0)
    secs = [(0, strend, 0, len(main))] + [(strend, 0, len(main), 0)] * 4
    secs.append((sec5, rlt - sec5, len(main), len(ext)) if exts else (strend, 0, len(main), 0))
    for p, sz, first, n in secs: w.b += struct.pack("<QIIII", 0, p, sz, first, n)
    for e in main + ext: w.b += struct.pack("<IHBB", *e)
    w.put("I", 0x1C, len(w.b))
    return bytes(w.b)


# ---------------- a new clip (a path recorded in the editor) ----------------
FPS = 60      # (clip frame = event frame, 60 a second: in timelines [test]; for a flowchart step the rate is not checked)
CAMERA = "DemoCamera0"      # (every game scene's camera is DemoCamera0, DemoCamera1 ... [files])
BASE = {"near": 0.001, "far": 250.0, "aspect": 16 / 9}      # (the game's commonest: 527 of 1,290 cameras [files])
FIELDS = (("px", 0x10), ("py", 0x14), ("pz", 0x18), ("rx", 0x1C), ("ry", 0x20), ("rz", 0x24))      # (aim mode: position, then the point it looks at)


def hermite_keys(frames, values):
    """[(frame, value, slope per frame)]: Catmull-Rom slopes (each key's from its neighbours, an end's from its one neighbour), the game's cubic between"""
    n, out = len(frames), []
    for i in range(n):
        a, b = max(i - 1, 0), min(i + 1, n - 1)
        out.append((frames[i], values[i], (values[b] - values[a]) / (frames[b] - frames[a]) if frames[b] != frames[a] else 0.0))
    return out


def _curve(target, keys, total):
    """a float-key cubic curve as the game stores them: u16 frames in 1/32 steps, the frame scale (flag 0x0400, 1/32) when the clip is longer than 1023
    frames, flags 0x4001 / 0x4401 [files: 120 + 29 curves]"""
    c = Curve()
    big = total > 1023
    c.flags = 0x4000 | (0x400 if big else 0) | 1
    c.ft, c.kt, c.ct = 1, 0, 0
    c.target = target
    c.start, c.end = 0.0, float(total)
    c.fscale = 1 / 32 if big else 0.0
    c.scale = c.offset = c.delta = 0.0
    c.pad = b"\0" * 4
    c.raw_frames = [int(round(fr * 32)) for fr, _, _ in keys]
    c.khead = None
    c.raw_keys = [(float(v), float(s)) for _, v, s in keys]
    return c


def camera(keys):
    """one FCAM in aim mode from keys [(frame, (px, py, pz), (ax, ay, az), fov degrees)], frames rising from 0: a curve per field that moves, the base the
    frame-0 values, the baked size the game's Σ align8(4·frames + 32) [files: 1,290 of 1,290]"""
    frames = [float(k[0]) for k in keys]
    total = int(math.ceil(frames[-1]))
    cols = {"px": [k[1][0] for k in keys], "py": [k[1][1] for k in keys], "pz": [k[1][2] for k in keys],
            "rx": [k[2][0] for k in keys], "ry": [k[2][1] for k in keys], "rz": [k[2][2] for k in keys], "fov": [math.radians(k[3]) for k in keys]}
    curves = []
    for name, target in FIELDS + (("fov", 0x0C),):
        v = cols[name]
        if max(v) - min(v) > 1e-6: curves.append(_curve(target, hermite_keys(frames, v), total))
    curves.sort(key=lambda c: c.target)
    base = dict(BASE, twist=0.0, **{k: cols[k][0] for k in cols})
    al8 = lambda x: (x + 7) // 8 * 8
    return {"name": CAMERA, "flags": 0x0400, "frames": total, "baked": sum(al8(4 * total + 32) for _ in curves), "base": base,
            "base_tail": b"\0" * 12, "curves": curves}


def make(name, scenes):
    """a new clip file (decompressed) named `name` (the row's model project folder: CameraAnimation/<name>.camera.bfres), one FSCN "<scene>.camera" per
    (scene, keys) in order; alignment 3 as every game file without .recb [files]"""
    return write({"version": bytes.fromhex("00040a00"), "align": 3, "name": name, "filename": name + ".camera.bfres.zs",
                  "scenes": [{"name": sc + ".camera", "path": "", "cameras": [camera(keys)]} for sc, keys in scenes], "externals": []})


def table_entry(data):
    """the size table's entry for a clip (decompressed `data`): round32(size) + 4968 + 256·recb + (168 + 32·scenes) [files: 236 of 236]"""
    f = read(data)
    return ((len(data) + 31) & ~31) + 4968 + 256 * sum(1 for n, _ in f["externals"] if n.endswith(".recb")) + ((168 + 32 * len(f["scenes"])) if f["scenes"] else 0)

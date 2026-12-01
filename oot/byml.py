"""BYML (versions 2 to 7, either byte order): read into Python values and write back.

Plain Python types stand for the common node types; the wrapper classes keep the rest, so a file read and written back
keeps every value's type:

    bool -> 0xD0   int -> 0xD1 (int32)   float -> 0xD2 (float32)   str -> 0xA0   list -> 0xC0   dict -> 0xC1   None -> 0xFF
    U32 -> 0xD3    I64 -> 0xD4           U64 -> 0xD5               F64 -> 0xD6   Binary -> 0xA1
    HashDict -> 0x20 (a dictionary keyed by u32 hashes, not strings: its keys are ints)    HashDict64 -> 0x21 (u64 hashes)

NODES 0x20 AND 0x21, THE HASH DICTIONARIES (read from the files 2026-11-23): [0x20][count u24], then count x (u32 key hash, u32 value), then
count type bytes, padded to 4; 0x21 the same with u64 key hashes (12-byte entries). The hashes are in rising order (the game looks them up by
binary search) and are not in the key table. Of the romfs's 151,500 BYML files (loose and in packs), 1,343 use 0x20, 1,330 of them in packs
(BSA/BrainVerbAttributesSetting 447, Life/DamageParameters 344: DamageRates, damage type -> multiplier; Component/DeathParam 186,
Phive/ControllerSetParam 43, ...; 18 hold an empty one); 2 use 0x21 (Voice/VoiceSettingInfo.Product.111, Bootup's
Sound/GroundControlActorSoundPlaySetting/SettingList). Every one reads and writes back byte for byte but VoiceSettingInfo, the one file
whose identical containers the game stored apart: it writes back with the same values, smaller (tests/test_byml_hashdict.py).

NODE 0xA2, ALIGNED BINARY DATA (read from the files 2026-11-25): u32 size, u32 alignment, then the data, placed so that it starts on a multiple
of the alignment from the file's start. The 1,432 effect files (Effect/*.vsetb.byml.zs) use it for their PtclBin (Nintendo's Vfx3 binary,
alignment 0x1000, oot/vfxmesh.py); read as AlignedBinary (bytes with its `align`), written back the same way (tests/test_byml_aligned.py).
No other node type is in the game's files.

The writer sorts the key and string tables (the game looks them up by binary search), writes dictionaries in key order,
and stores identical containers and 64-bit values once, as the game's own files do.

Containers are written depth first. The order of a dictionary's child containers is not a sort the data determines
(the game's tool kept its source's order: in StartPos.byml `RestartPos_Ganondorf_BossBattle` comes before
`RestartPos1`), so `read` returns dictionaries as `Node`s that remember it, and `write` follows it; a dictionary made in
Python (or a key added to a read one) falls back to case-insensitive key order, which is what the game's files use
wherever they are sorted (ActorInfo: `AnimationResources` before `ASInfoAutoPlayMaterials`).
"""
import struct


class U32(int):
    __slots__ = ()
    def __repr__(self): return f"U32({int(self)})"


class I64(int):
    __slots__ = ()
    def __repr__(self): return f"I64({int(self)})"


class U64(int):
    __slots__ = ()
    def __repr__(self): return f"U64({int(self)})"


class F64(float):
    __slots__ = ()
    def __repr__(self): return f"F64({float(self)})"


class Binary(bytes):
    __slots__ = ()


class AlignedBinary(bytes):
    """node 0xA2: binary data the file places on a multiple of `align` bytes (the effect files' PtclBin)"""
    def __new__(cls, data=b"", align=4):
        o = bytes.__new__(cls, data)
        o.align = int(align)
        return o

    def __reduce__(self): return (AlignedBinary, (bytes(self), self.align))


class Node(dict):
    """a dictionary read from a file; `order` = the keys of its child containers in the order the file stores them"""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.order = None


class HashDict(dict):
    """node 0x20: a dictionary keyed by u32 hashes (ints), not strings. `order` as a Node's"""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.order = None

    def __repr__(self): return f"{type(self).__name__}({dict.__repr__(self)})"


class HashDict64(HashDict):
    """node 0x21: a HashDict keyed by u64 hashes"""


def child_order(x):
    """the keys of x's container values in the order to write them: a Node's file order, then the rest ignoring case (a HashDict's: by hash)"""
    keys = [k for k, v in x.items() if isinstance(v, (dict, list, tuple))]
    known = [k for k in (getattr(x, "order", None) or ()) if k in x and isinstance(x[k], (dict, list, tuple))]
    seen = set(known)
    rest = (k for k in keys if k not in seen)
    return known + (sorted(rest) if isinstance(x, HashDict) else sorted(rest, key=lambda k: (k.lower(), k)))


STR, BIN, ARR, DIC, TAB, HSH, HSH64, ABIN = 0xA0, 0xA1, 0xC0, 0xC1, 0xC2, 0x20, 0x21, 0xA2
BOOL, I32, F32, UI32, I64T, U64T, F64T, NULL = 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xFF
_CONTAINERS = frozenset((ARR, DIC, HSH, HSH64))      # (one set: a tuple of four names was built again at each test, 2.5 % of a read)


class BymlError(Exception):
    pass


_memo, _seen, _memo_size = None, set(), [0]
MEMO_MAX = 128 << 20      # (bytes of pickled trees kept, least recently used dropped first; two Plays of a Kokiri Forest test level kept ~47 MB)


def read(data):
    """(version, root, big_endian): a fresh tree each call, the caller's to change.
    A file met a second time is kept as a pickled copy and loaded from that (~9x faster: one Play parsed the same tables and layouts ~2,700 times, ~40 s)"""
    global _memo
    import hashlib, pickle, threading
    from collections import OrderedDict
    if _memo is None: _memo = (OrderedDict(), threading.Lock())
    memo, lock = _memo
    b = bytes(data)
    key = hashlib.blake2b(b, digest_size=16).digest() + len(b).to_bytes(8, "little")
    with lock:
        p = memo.get(key)
        if p is not None: memo.move_to_end(key)
    if p is not None: return pickle.loads(p)
    r = _read(b)
    with lock:
        again = key in _seen
        _seen.add(key)
    if again:
        p = pickle.dumps(r, protocol=5)
        with lock:
            if key not in memo:
                memo[key] = p
                _memo_size[0] += len(p)
                while _memo_size[0] > MEMO_MAX and len(memo) > 1: _memo_size[0] -= len(memo.popitem(last=False)[1])
    return r


def _read(b):
    if b[:2] == b"YB": e = "<"
    elif b[:2] == b"BY": e = ">"
    else: raise BymlError(f"not BYML: {b[:4]!r}")
    ver, keys_at, strs_at, root_at = struct.unpack_from(e + "HIII", b, 2)

    def u32(o): return struct.unpack_from(e + "I", b, o)[0]

    def hdr(o):
        v = u32(o)
        return (b[o], v >> 8) if e == "<" else (v >> 24, v & 0xFFFFFF)

    def table(o):
        if not o: return []
        t, n = hdr(o)
        if t != TAB: raise BymlError(f"string table type {t:#x}")
        out = []
        for i in range(n):
            s = o + u32(o + 4 + 4 * i)
            out.append(b[s: b.index(b"\0", s)].decode("utf-8"))
        return out

    keys, strs = table(keys_at), table(strs_at)

    def value(t, v):
        if t == STR: return strs[v]
        if t == BOOL: return bool(v)
        if t == I32: return struct.unpack("<i", struct.pack("<I", v))[0]
        if t == F32: return struct.unpack("<f", struct.pack("<I", v))[0]
        if t == UI32: return U32(v)
        if t == I64T: return I64(struct.unpack_from(e + "q", b, v)[0])
        if t == U64T: return U64(struct.unpack_from(e + "Q", b, v)[0])
        if t == F64T: return F64(struct.unpack_from(e + "d", b, v)[0])
        if t == BIN: return Binary(b[v + 4: v + 4 + u32(v)])
        if t == ABIN: return AlignedBinary(b[v + 8: v + 8 + u32(v)], u32(v + 4))
        if t == NULL: return None
        if t in _CONTAINERS: return container(v)
        raise BymlError(f"node type {t:#x} not handled")

    def container(o):
        t, n = hdr(o)
        if t == DIC:
            out, kids = Node(), []
            for i in range(n):
                p = o + 4 + 8 * i
                w = u32(p)
                k, et = (w & 0xFFFFFF, w >> 24) if e == "<" else (w >> 8, w & 0xFF)
                out[keys[k]] = value(et, u32(p + 4))
                if et in _CONTAINERS: kids.append((u32(p + 4), keys[k]))
            out.order = tuple(k for _, k in sorted(kids))
            return out
        if t == ARR:
            types = b[o + 4: o + 4 + n]
            vals = o + 4 + ((n + 3) & ~3)
            return [value(types[i], u32(vals + 4 * i)) for i in range(n)]
        if t == HSH or t == HSH64:      # (count x (u32 or u64 hash, u32 value), then the count's type bytes)
            w, out, kids = (8, HashDict(), []) if t == HSH else (12, HashDict64(), [])
            types, kf = b[o + 4 + w * n: o + 4 + (w + 1) * n], e + ("I" if t == HSH else "Q")
            for i in range(n):
                p, et = o + 4 + w * i, types[i]
                h, at = struct.unpack_from(kf, b, p)[0], u32(p + w - 4)
                out[h] = value(et, at)
                if et in _CONTAINERS: kids.append((at, h))
            out.order = tuple(k for _, k in sorted(kids))
            return out
        raise BymlError(f"container type {t:#x} not handled")

    return ver, (container(root_at) if root_at else None), e == ">"


_EXACT = {bool: BOOL, U32: UI32, I64: I64T, U64: U64T, int: I32, F64: F64T, float: F32, str: STR, Binary: BIN, AlignedBinary: ABIN, bytes: BIN, bytearray: BIN,
          list: ARR, tuple: ARR, dict: DIC, Node: DIC, HashDict: HSH, HashDict64: HSH64,
          type(None): NULL}      # (the common exact types looked up at once; a subclass falls to the checks below)


def _type(x):
    t = _EXACT.get(type(x))
    if t is not None: return t
    if isinstance(x, bool): return BOOL
    if isinstance(x, U32): return UI32
    if isinstance(x, I64): return I64T
    if isinstance(x, U64): return U64T
    if isinstance(x, int): return I32
    if isinstance(x, F64): return F64T
    if isinstance(x, float): return F32
    if isinstance(x, str): return STR
    if isinstance(x, AlignedBinary): return ABIN
    if isinstance(x, (Binary, bytes, bytearray)): return BIN
    if isinstance(x, (list, tuple)): return ARR
    if isinstance(x, HashDict64): return HSH64
    if isinstance(x, HashDict): return HSH
    if isinstance(x, dict): return DIC
    if x is None: return NULL
    raise BymlError(f"can't store {type(x).__name__}")


def write(root, version=7, big_endian=False):
    e = ">" if big_endian else "<"
    keys, strs = set(), set()

    def collect(x):
        if isinstance(x, HashDict):      # (its keys are hashes written in place: not in the key table)
            top = 0xFFFFFFFFFFFFFFFF if isinstance(x, HashDict64) else 0xFFFFFFFF
            for k, v in x.items():
                if type(k) is bool or not isinstance(k, int) or not 0 <= k <= top: raise BymlError(f"hash key {k!r} is not a u{top.bit_length()}")
                collect(v)
        elif isinstance(x, dict):
            for k, v in x.items():
                if not isinstance(k, str): raise BymlError(f"dictionary key {k!r} is not a string")
                keys.add(k)
                collect(v)
        elif isinstance(x, (list, tuple)):
            for v in x: collect(v)
        elif isinstance(x, str):
            strs.add(x)
    collect(root)
    key_list = sorted(keys, key=lambda s: s.encode("utf-8"))
    str_list = sorted(strs, key=lambda s: s.encode("utf-8"))
    key_ix = {k: i for i, k in enumerate(key_list)}
    str_ix = {s: i for i, s in enumerate(str_list)}

    out = bytearray(16)

    def align(n):
        out.extend(bytes(-len(out) % n))

    def hdr(t, n):
        return struct.pack(e + "I", (n << 8 | t) if e == "<" else (t << 24 | n))

    def table(items):
        if not items: return 0
        align(4)
        at = len(out)
        enc = [s.encode("utf-8") + b"\0" for s in items]
        offs, pos = [], 4 + 4 * (len(items) + 1)
        for s in enc:
            offs.append(pos)
            pos += len(s)
        offs.append(pos)
        out.extend(hdr(TAB, len(items)))
        for o in offs: out.extend(struct.pack(e + "I", o))
        for s in enc: out.extend(s)
        return at

    keys_at = table(key_list)
    strs_at = table(str_list)
    memo = {}
    canon_cache = {}
    shapes = {}
    items_cache, kids_cache = {}, {}      # (per dictionary, by id, for this write: its items in key order, its child containers' keys in write order)

    def items_of(x):
        r = items_cache.get(id(x))
        if r is None:
            r = items_cache[id(x)] = sorted(x.items(), key=lambda kv: kv[0]) if isinstance(x, HashDict) else sorted(x.items(), key=lambda kv: key_ix[kv[0]])
        return r

    def kids_of(x):
        r = kids_cache.get(id(x))
        if r is None: r = kids_cache[id(x)] = child_order(x)
        return r

    def canon(x):
        """a hashable picture of x's content and types: identical subtrees are stored once. A container's picture is a number, one per distinct content
        (its own shape with its children's numbers), so a lookup hashes one level, not the whole subtree again at every level above it"""
        t = _EXACT.get(type(x))
        if t is None: t = _type(x)
        if t in _CONTAINERS:
            c = canon_cache.get(id(x))
            if c is None:
                if t != ARR:
                    shape = (t, tuple([(k, canon(v)) for k, v in items_of(x)]))
                else:
                    shape = (ARR, tuple([canon(v) for v in x]))
                c = shapes.setdefault(shape, len(shapes))
                canon_cache[id(x)] = c
            return c
        if t in (F32, F64T): return (t, struct.pack("<d", x))
        return (t, bytes(x) if t == BIN else (bytes(x), x.align) if t == ABIN else x)

    def scalar(x, t):
        if t == STR: return str_ix[x]
        if t == BOOL: return int(x)
        if t == I32:
            if not -2**31 <= x < 2**31: raise BymlError(f"{x} does not fit an int32: use I64")
            return x & 0xFFFFFFFF
        if t == F32: return struct.unpack("<I", struct.pack("<f", x))[0]
        if t == UI32: return int(x) & 0xFFFFFFFF
        return 0   # (NULL)

    def big(x, t):
        raw = (struct.pack(e + "q", x) if t == I64T else struct.pack(e + "Q", x) if t == U64T else
               struct.pack(e + "d", x) if t == F64T else struct.pack(e + "II", len(x), x.align) + bytes(x) if t == ABIN else
               struct.pack(e + "I", len(x)) + bytes(x))
        mk = (t, raw)
        if mk not in memo:
            if t == ABIN: out.extend(bytes(-(len(out) + 8) % max(4, x.align)))   # (its data on a multiple of its alignment; the header just before)
            elif t != BIN: align(4)   # (binary data follows binary data unpadded: RSDB/Tag)
            memo[mk] = len(out)
            out.extend(raw)
        return memo[mk]

    def emit(x):
        """x's container written (each container before its contents, as the game's files are); its offset"""
        mk = canon(x)
        if mk in memo: return memo[mk]
        align(4)
        at = len(out)
        memo[mk] = at
        if isinstance(x, HashDict):      # (NODES 0x20 AND 0x21: hash and value pairs, then their type bytes)
            items, wide = items_of(x), isinstance(x, HashDict64)
            out.extend(hdr(HSH64 if wide else HSH, len(items)))
            slots, kf = [], e + ("QI" if wide else "II")
            for k, v in items:
                slots.append((len(out) + (8 if wide else 4), v, _type(v), k))
                out.extend(struct.pack(kf, k, 0))
            out.extend(bytes([t for _, _, t, _ in slots]))
            align(4)
        elif isinstance(x, dict):
            items = items_of(x)
            out.extend(hdr(DIC, len(items)))
            slots = []
            for k, v in items:
                t = _type(v)
                slots.append((len(out) + 4, v, t, k))
                out.extend(struct.pack(e + "I", (t << 24 | key_ix[k]) if e == "<" else (key_ix[k] << 8 | t)))
                out.extend(struct.pack(e + "I", 0))
        else:
            out.extend(hdr(ARR, len(x)))
            types = [_type(v) for v in x]
            out.extend(bytes(types))
            align(4)
            slots = []
            for v, t in zip(x, types):
                slots.append((len(out), v, t, None))
                out.extend(struct.pack(e + "I", 0))
        for slot, v, t, _ in slots:   # (the values out of line: 64-bit ones and binary data first, then containers)
            if t in (I64T, U64T, F64T, BIN, ABIN): struct.pack_into(e + "I", out, slot, big(v, t))
            elif t not in (DIC, ARR): struct.pack_into(e + "I", out, slot, scalar(v, t))
        if isinstance(x, dict):   # (child containers in the dictionary's own order: see the module docstring)
            at_key = {k: (slot, v) for slot, v, t, k in slots if t in _CONTAINERS}
            for k in kids_of(x):
                slot, v = at_key[k]
                struct.pack_into(e + "I", out, slot, emit(v))
        else:
            for slot, v, t, _ in slots:
                if t in _CONTAINERS: struct.pack_into(e + "I", out, slot, emit(v))
        return at

    root_at = 0
    if root is not None:
        if _type(root) not in _CONTAINERS: raise BymlError("the root must be a list or a dictionary")
        # (the 64-bit values and binary data come first, before every container, in the order the containers meet
        # them; then the containers. Aligned data (0xA2) after all of those, as the effect files have it: their guids, met after
        # the PtclBin, sit before it)
        seen, aligned = set(), []

        def bigs(x):
            mk = canon(x)
            if mk in seen: return
            seen.add(mk)
            vals = [v for _, v in items_of(x)] if isinstance(x, dict) else list(x)
            for v in vals:
                t = _type(v)
                if t == ABIN: aligned.append(v)
                elif t in (I64T, U64T, F64T, BIN): big(v, t)
            for v in ([x[k] for k in kids_of(x)] if isinstance(x, dict) else vals):
                if _type(v) in _CONTAINERS: bigs(v)
        align(4)
        bigs(root)
        for v in aligned: big(v, ABIN)
        root_at = emit(root)
    align(4)
    struct.pack_into(e + "2sHIII", out, 0, b"BY" if big_endian else b"YB", version, keys_at, strs_at, root_at)
    return bytes(out)


def same(a, b, path=""):
    """None when a and b hold the same values with the same node types, else where they first differ"""
    if _type(a) != _type(b): return f"{path}: type {_type(a):#x} vs {_type(b):#x}"
    if isinstance(a, dict):
        if list(a.keys()) != list(b.keys()) and set(a.keys()) != set(b.keys()):
            return f"{path}: keys differ"
        for k in a:
            d = same(a[k], b[k], f"{path}/{k}")
            if d: return d
        return None
    if isinstance(a, (list, tuple)):
        if len(a) != len(b): return f"{path}: length {len(a)} vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = same(x, y, f"{path}[{i}]")
            if d: return d
        return None
    if isinstance(a, float):
        fmt = "<d" if isinstance(a, F64) else "<f"
        return None if struct.pack(fmt, a) == struct.pack(fmt, b) else f"{path}: {a} vs {b}"
    return None if a == b else f"{path}: {a!r} vs {b!r}"

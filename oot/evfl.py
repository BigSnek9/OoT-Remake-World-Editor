"""Event flow files (`Event/EventFlow/<Name>.bfevfl.zs`): a byte-exact reader and writer, plus a small builder.

The format is Breath of the Wild's BFEVFL with this game's changes (version 0x0400):
- event records are 0x30 bytes (BotW: 0x28); switch cases are 8 bytes (u32 value, u16 event, u16 0)
- event type 5 is a sub-flow call that switches on the label the sub flow returns (cases are (FNV-1a 32 of the
  label, event)); event type 6 ends a flow and returns a label (u32 FNV-1a 32 of it at +0x0C)
- parameter strings are stored inline after their container, not in the string pool
- an entry point's data is its sub-flow event list (the sub-flow events reachable from `main`, depth first), then
  its variables' DIC and array, or, when it has no variables, 0x18 zero bytes (an empty DIC's size, left blank)
- 653 files hold one flowchart (`EVFL`), 261 hold one cutscene timeline (`TLIN`)

`read(data)` gives an `EventFlowFile`; `write(file)` gives the bytes. One thing the original tool chose that the
data does not determine is kept as a layout hint so that read -> write is byte-exact: the string pool's order
(`EventFlowFile.string_order`; it looks like hash-table order). Without it (new files) strings are pooled in first-use
order; the game reaches every string by pointer, so the order cannot matter to it.

Parameter values (`params`, a dict, or None when the pointer is null):
  int -> int, float -> float, bool -> bool, str -> str, `Arg` -> argument reference (type 0),
  `ActorId(name, sub_name)` (type 12), `IntArray`/`BoolArray`/`FloatArray`/`StrArray` (types 7-10),
  dict -> nested container (type 1).
"""
import struct
from dataclasses import dataclass, field

MAGIC = b"BFEVFL\0\0"
VERSION = 0x0400

ACTION, SWITCH, FORK, JOIN, SUBFLOW, SUBFLOW_SWITCH, RETURN = range(7)
EVENT_TYPE_NAMES = {ACTION: "action", SWITCH: "switch", FORK: "fork", JOIN: "join", SUBFLOW: "subflow",
                    SUBFLOW_SWITCH: "subflow_switch", RETURN: "return"}
NONE = 0xFFFF          # "no event" (end of a branch)
BOOL_TRUE = 0x80000001  # how the game's files store `true`


def label_hash(label):
    """FNV-1a 32: how return labels (event type 6) and sub-flow switch cases (type 5) name a label"""
    h = 0x811C9DC5
    for c in label.encode(): h = ((h ^ c) * 0x01000193) & 0xFFFFFFFF
    return h


KNOWN_LABELS = {label_hash(s): s for s in (
    "0", "00", "01", "1", "2", "3", "4", "Available", "Complete", "Front", "Full", "Hit", "HitObj", "Info", "Left",
    "Mask_Talk", "Mask_Truth", "No", "NoTalk", "None", "OK", "Pay", "Rematch", "Right", "Yes", "back", "clear",
    "else", "false", "true")}   # the labels resolved so far (30 of the 127 in the game's files)


def murmur3(s, seed=0):
    """murmur3_32 (the game's hash for enum names in BYML params, e.g. AIScheduleParam)"""
    data = s.encode() if isinstance(s, str) else bytes(s)
    c1, c2, h, n = 0xCC9E2D51, 0x1B873593, seed, len(data)
    for i in range(0, n // 4 * 4, 4):
        k = (int.from_bytes(data[i:i + 4], "little") * c1) & 0xFFFFFFFF
        k = (((k << 15) | (k >> 17)) * c2) & 0xFFFFFFFF
        h ^= k
        h = ((((h << 13) | (h >> 19)) & 0xFFFFFFFF) * 5 + 0xE6546B64) & 0xFFFFFFFF
    k = 0
    for i, b in enumerate(data[n // 4 * 4:]): k |= b << (8 * i)
    if n & 3:
        k = (k * c1) & 0xFFFFFFFF
        h ^= (((k << 15) | (k >> 17)) * c2) & 0xFFFFFFFF
    h ^= n
    h ^= h >> 16; h = (h * 0x85EBCA6B) & 0xFFFFFFFF
    h ^= h >> 13; h = (h * 0xC2B2AE35) & 0xFFFFFFFF
    return h ^ (h >> 16)


# --- parameter value types ---------------------------------------------------------------------------------------

class Arg(str):
    """a parameter that refers to an entry point variable / sub-flow argument by name (container type 0)"""
    def __repr__(self): return "Arg(%s)" % str.__repr__(self)


@dataclass(frozen=True)
class ActorId:
    """an actor identifier (container type 12)"""
    name: str
    sub_name: str = ""


class IntArray(list): pass
class BoolArray(list): pass
class FloatArray(list): pass
class StrArray(list): pass


# --- model -------------------------------------------------------------------------------------------------------

@dataclass
class Actor:
    name: str
    sub_name: str = ""
    arg_name: str = ""
    actions: list = field(default_factory=list)
    queries: list = field(default_factory=list)
    params: dict = None
    entry_point: int = NONE     # index of an entry point (set in 54 files)
    cut: int = 1                # BotW's cut number; 1 for 97% of actors, up to 12


@dataclass
class Event:
    """One event. Which fields count depends on `type`:
    ACTION: next, actor, action, params        SWITCH: actor, query (index into the actor's queries), params, cases
    FORK: forks (list of event indices), join  JOIN: next
    SUBFLOW: next, params, flowchart ('' = this file), entry
    SUBFLOW_SWITCH: params, flowchart, entry, cases (value = label_hash() of the label the sub flow returns)
    RETURN: label_hash (label_hash() of the returned label, e.g. 'Yes', 'Left', '1')
    `cases` is a list of (value, event index)."""
    name: str
    type: int
    next: int = NONE
    actor: int = 0
    action: int = 0
    params: dict = None
    cases: list = field(default_factory=list)
    forks: list = field(default_factory=list)
    join: int = NONE
    flowchart: str = ""
    entry: str = ""
    label_hash: int = 0

    @property
    def query(self): return self.action

    @query.setter
    def query(self, v): self.action = v


@dataclass
class Variable:
    """an entry point variable: `value` is the raw u64 for scalar types; `type` is a container type number"""
    value: int = 0
    count: int = 1
    type: int = 2


@dataclass
class EntryPoint:
    main: int
    sub_flow_events: list = field(default_factory=list)   # indices of the sub-flow events reachable from main
    variables: dict = field(default_factory=dict)         # name -> Variable


@dataclass
class Flowchart:
    name: str
    actors: list = field(default_factory=list)
    events: list = field(default_factory=list)
    entry_points: dict = field(default_factory=dict)      # name -> EntryPoint (order kept)

    def actor_index(self, name, sub_name=""):
        for i, a in enumerate(self.actors):
            if a.name == name and a.sub_name == sub_name: return i
        raise KeyError(name)


@dataclass
class Clip:
    start: float
    duration: float
    actor: int
    action: int
    unknown: int = 0            # 0-10 (0 for 86% of clips); maybe a track index
    params: dict = None


@dataclass
class Oneshot:
    time: float
    actor: int
    action: int
    unknown: int = 0
    params: dict = None


@dataclass
class Cut:
    start: float
    unknown: int
    name: str
    params: dict = None


@dataclass
class Timeline:
    name: str
    duration: float = 0.0
    actors: list = field(default_factory=list)
    clips: list = field(default_factory=list)
    oneshots: list = field(default_factory=list)
    triggers: list = field(default_factory=list)          # (clip index, 1 = start / 2 = end), in time order
    subtimelines: list = field(default_factory=list)      # names
    cuts: list = field(default_factory=list)
    params: dict = None


@dataclass
class EventFlowFile:
    name: str
    flowcharts: list = field(default_factory=list)
    timelines: list = field(default_factory=list)
    string_order: list = None   # layout hint: the string pool's order as read (None: first-use order)

    @property
    def flowchart(self): return self.flowcharts[0] if self.flowcharts else None

    @property
    def timeline(self): return self.timelines[0] if self.timelines else None


# --- reader ------------------------------------------------------------------------------------------------------

class _R:
    def __init__(self, d): self.d = d

    def u8(self, o): return self.d[o]
    def u16(self, o): return struct.unpack_from("<H", self.d, o)[0]
    def u32(self, o): return struct.unpack_from("<I", self.d, o)[0]
    def i32(self, o): return struct.unpack_from("<i", self.d, o)[0]
    def f32(self, o): return struct.unpack_from("<f", self.d, o)[0]
    def u64(self, o): return struct.unpack_from("<Q", self.d, o)[0]

    def s(self, p):
        """a string pointer (to the u16 length): None when null"""
        if not p: return None
        n = self.u16(p)
        return self.d[p + 2:p + 2 + n].decode("utf-8", "surrogateescape")

    def sp(self, o): return self.s(self.u64(o))

    def dic(self, p):
        if not p: return []
        if self.d[p:p + 4] != b"DIC ": raise ValueError("no DIC at %#x" % p)
        return [self.sp(p + 0x18 + 0x10 * i + 8) for i in range(self.u32(p + 4))]

    def container(self, p):
        if not p: return None
        t, pad, n = struct.unpack_from("<BBH", self.d, p)
        b = p + 0x10
        if t == 1:
            names = self.dic(self.u64(p + 8))
            return {names[i]: self.container(self.u64(b + 8 * i)) for i in range(n)}
        if t == 0: return Arg(self.sp(b))
        if t == 2: return self.i32(b)
        if t == 3:
            v = self.u32(b)
            if v not in (0, BOOL_TRUE): raise ValueError("bool value %#x" % v)
            return v == BOOL_TRUE
        if t == 4: return self.f32(b)
        if t == 5: return self.sp(b)
        if t == 7: return IntArray(struct.unpack_from("<%di" % n, self.d, b))
        if t == 8: return BoolArray(v == BOOL_TRUE for v in struct.unpack_from("<%dI" % n, self.d, b))
        if t == 9: return FloatArray(struct.unpack_from("<%df" % n, self.d, b))
        if t == 10: return StrArray(self.sp(b + 8 * i) for i in range(n))
        if t == 12:
            if n != 2: raise ValueError("actor identifier with %d strings" % n)
            return ActorId(self.sp(b), self.sp(b + 8))
        raise ValueError("container type %d at %#x" % (t, p))

    def actor(self, a):
        u = self.u64
        return Actor(self.sp(a), self.sp(a + 8), self.sp(a + 0x10),
                     [self.sp(u(a + 0x18) + 8 * j) for j in range(self.u16(a + 0x30))],
                     [self.sp(u(a + 0x20) + 8 * j) for j in range(self.u16(a + 0x32))],
                     self.container(u(a + 0x28)), self.u16(a + 0x34), self.u16(a + 0x36))

    def cases(self, p, n): return [(self.u32(p + 8 * k), self.u16(p + 8 * k + 4)) for k in range(n)]

    def event(self, e):
        u, h = self.u64, self.u16
        name, t = self.sp(e), self.u8(e + 8)
        if t == ACTION: return Event(name, t, next=h(e + 0xA), actor=h(e + 0xC), action=h(e + 0xE),
                                     params=self.container(u(e + 0x10)))
        if t == SWITCH: return Event(name, t, actor=h(e + 0xC), action=h(e + 0xE), params=self.container(u(e + 0x10)),
                                     cases=self.cases(u(e + 0x18), h(e + 0xA)))
        if t == FORK: return Event(name, t, join=h(e + 0xC),
                                   forks=list(struct.unpack_from("<%dH" % h(e + 0xA), self.d, u(e + 0x10))))
        if t == JOIN: return Event(name, t, next=h(e + 0xA))
        if t == SUBFLOW: return Event(name, t, next=h(e + 0xA), params=self.container(u(e + 0x10)),
                                      flowchart=self.sp(e + 0x18), entry=self.sp(e + 0x20))
        if t == SUBFLOW_SWITCH: return Event(name, t, params=self.container(u(e + 0x10)),
                                             cases=self.cases(u(e + 0x18), h(e + 0xA)),
                                             flowchart=self.sp(e + 0x20), entry=self.sp(e + 0x28))
        if t == RETURN: return Event(name, t, label_hash=self.u32(e + 0xC))
        raise ValueError("event type %d at %#x" % (t, e))

    def flowchart(self, p):
        if self.d[p:p + 4] != b"EVFL": raise ValueError("no EVFL block at %#x" % p)
        na, _nac, _nq, ne, nep = struct.unpack_from("<5H", self.d, p + 0x10)
        u = self.u64
        fc = Flowchart(self.sp(p + 0x20),
                       [self.actor(u(p + 0x28) + 0x38 * i) for i in range(na)],
                       [self.event(u(p + 0x30) + 0x30 * i) for i in range(ne)])
        names = self.dic(u(p + 0x38))
        for i, n in enumerate(names):
            e = u(p + 0x40) + 0x20 * i
            nsub, nvar, main = struct.unpack_from("<3H", self.d, e + 0x18)
            sp, dp, vp = u(e), u(e + 8), u(e + 0x10)
            vnames = self.dic(dp)
            variables = {}
            for j, vn in enumerate(vnames):
                val, cnt, typ = struct.unpack_from("<QHH", self.d, vp + 0x10 * j)
                variables[vn] = Variable(val, cnt, typ)
            fc.entry_points[n] = EntryPoint(main, list(struct.unpack_from("<%dH" % nsub, self.d, sp)) if sp else [],
                                            variables)
        return fc

    def str_off(self, p): return p + self.u32(p + 4)

    def timeline(self, p):
        if self.d[p:p + 4] != b"TLIN": raise ValueError("no TLIN block at %#x" % p)
        dur = self.f32(p + 0x10)
        na, _nac, ncl, nos, nst, ncut = struct.unpack_from("<6H", self.d, p + 0x14)
        u = self.u64
        tl = Timeline(self.sp(p + 0x20), dur, [self.actor(u(p + 0x28) + 0x38 * i) for i in range(na)])
        for i in range(ncl):
            c = u(p + 0x30) + 0x18 * i
            tl.clips.append(Clip(self.f32(c), self.f32(c + 4), self.u16(c + 8), self.u16(c + 0xA), self.u32(c + 0xC),
                                 self.container(u(c + 0x10))))
        for i in range(nos):
            c = u(p + 0x38) + 0x18 * i
            tl.oneshots.append(Oneshot(self.f32(c), self.u16(c + 4), self.u16(c + 6), u(c + 8),
                                       self.container(u(c + 0x10))))
        tp = u(p + 0x40)
        tl.triggers = [(self.u16(tp + 4 * i), self.u16(tp + 4 * i + 2)) for i in range(2 * ncl)] if tp else []
        tl.subtimelines = [self.sp(u(p + 0x48) + 8 * i) for i in range(nst)]
        for i in range(ncut):
            c = u(p + 0x50) + 0x18 * i
            tl.cuts.append(Cut(self.f32(c), self.u32(c + 4), self.sp(c + 8), self.container(u(c + 0x10))))
        tl.params = self.container(u(p + 0x58))
        return tl

    def string_pool(self, sp):
        if self.d[sp:sp + 4] != b"STR ": raise ValueError("no STR block at %#x" % sp)
        n = self.u32(sp + 0x10) + 1
        o, out = sp + 0x14, []
        for _ in range(n):
            out.append(self.s(o))
            o += 2 + self.u16(o) + 1
            o += o & 1
        return out


def _al(x, a): return (x + a - 1) // a * a


def read(data):
    """bytes (decompressed) -> EventFlowFile"""
    if data[:8] != MAGIC: raise ValueError("not a BFEVFL file")
    r = _R(data)
    if r.u32(8) != VERSION: raise ValueError("BFEVFL version %#x" % r.u32(8))
    nfc, ntl = struct.unpack_from("<HH", data, 0x20)
    no = r.u32(0x10)
    f = EventFlowFile(r.s(no - 2) if no else None)
    f.flowcharts = [r.flowchart(r.u64(r.u64(0x28) + 8 * i)) for i in range(nfc)]
    f.timelines = [r.timeline(r.u64(r.u64(0x38) + 8 * i)) for i in range(ntl)]
    first = r.u64(r.u64(0x28)) if nfc else r.u64(r.u64(0x38))
    f.string_order = r.string_pool(r.str_off(first))
    return f


# --- writer ------------------------------------------------------------------------------------------------------

def _bit(s, i):
    b = i >> 3
    return (s[len(s) - 1 - b] >> (i & 7)) & 1 if b < len(s) else 0


def build_dic(names):
    """Nintendo's ResDic radix tree over `names` (in order): [(bit, left, right, name)], root first"""
    nodes = [[-1, 0, 0, b""]]
    for nm in names:
        key = nm.encode()
        par, cur = 0, nodes[0][1]
        while nodes[cur][0] > nodes[par][0]:
            par, cur = cur, (nodes[cur][2] if _bit(key, nodes[cur][0]) else nodes[cur][1])
        other = nodes[cur][3]
        b = next((i for i in range(max(len(key), len(other)) * 8) if _bit(key, i) != _bit(other, i)), None)
        if b is None: raise ValueError("duplicate DIC name %r" % nm)
        par, cur = 0, nodes[0][1]
        while nodes[cur][0] > nodes[par][0] and nodes[cur][0] < b:
            par, cur = cur, (nodes[cur][2] if _bit(key, nodes[cur][0]) else nodes[cur][1])
        new = len(nodes)
        nodes.append([b, cur, new, key] if _bit(key, b) else [b, new, cur, key])
        if par == 0: nodes[0][1] = new
        elif _bit(key, nodes[par][0]): nodes[par][2] = new
        else: nodes[par][1] = new
    return [(n[0] & 0xFFFFFFFF, n[1], n[2], n[3].decode()) for n in nodes]


class _W:
    def __init__(self, string_order=None):
        self.b = bytearray()
        self.relocs = set()     # offsets of pointer fields listed in the relocation table
        self.sfix = []          # (offset, string, extra): string pointers, resolved once the pool is placed
        self.used = {}          # strings in first-use order
        self.order = string_order

    def tell(self): return len(self.b)

    def align(self, a=8): self.b += bytes(-len(self.b) % a)

    def alloc(self, n, a=8):
        self.align(a)
        o = len(self.b)
        self.b += bytes(n)
        return o

    def put(self, fmt, o, *v): struct.pack_into("<" + fmt, self.b, o, *v)

    def ptr(self, o, target, always=False):
        if target or always: self.relocs.add(o)
        if target: self.put("Q", o, target)

    def sptr(self, o, s, always=True):
        """a pointer to a pooled string (None: null)"""
        if s is None:
            if always: self.relocs.add(o)
            return
        self.used.setdefault(s, None)
        self.relocs.add(o)
        self.sfix.append((o, s, 0))

    def inline_str(self, s):
        e = s.encode("utf-8", "surrogateescape")
        self.align(2)
        o = len(self.b)
        self.b += struct.pack("<H", len(e)) + e + b"\0"
        return o

    def dic(self, names):
        nodes = build_dic(names)
        p = self.alloc(8 + 0x10 * len(nodes))
        self.b[p:p + 4] = b"DIC "
        self.put("I", p + 4, len(names))
        for i, (bit, l, r, n) in enumerate(nodes):
            self.put("IHH", p + 8 + 0x10 * i, bit, l, r)
            self.sptr(p + 0x10 + 0x10 * i, n)
        return p

    def container(self, v):
        if v is None: return 0
        if not isinstance(v, dict): raise TypeError("params must be a dict")
        p = self.alloc(0x10 + 8 * len(v))
        self.put("BBH", p, 1, 0, len(v))
        self.ptr(p + 8, self.dic(list(v)))
        for i, item in enumerate(v.values()):
            self.ptr(p + 0x10 + 8 * i, self.value(item))
        return p

    def value(self, v):
        if isinstance(v, dict): return self.container(v)
        if isinstance(v, bool): t, raw = 3, [BOOL_TRUE if v else 0]
        elif isinstance(v, Arg): t, raw = 0, [str(v)]
        elif isinstance(v, str): t, raw = 5, [v]
        elif isinstance(v, int): t, raw = 2, [v]
        elif isinstance(v, float): t, raw = 4, [v]
        elif isinstance(v, ActorId): t, raw = 12, [v.name, v.sub_name]
        elif isinstance(v, (list, tuple)):
            kinds = {IntArray: 7, BoolArray: 8, FloatArray: 9, StrArray: 10}
            t = kinds.get(type(v))
            if t is None:
                if not v: raise ValueError("an empty plain list has no type: use IntArray([]) etc.")
                e = v[0]
                t = 8 if isinstance(e, bool) else 10 if isinstance(e, str) else 7 if isinstance(e, int) else 9
            raw = [BOOL_TRUE if x else 0 for x in v] if t == 8 else list(v)
        else: raise TypeError("parameter value %r" % (v,))
        n = len(raw)
        if t in (0, 5, 10, 12):
            p = self.alloc(0x10 + 8 * n)
            self.put("BBH", p, t, 0, n)
            for i, s in enumerate(raw): self.ptr(p + 0x10 + 8 * i, self.inline_str(s))
        else:
            p = self.alloc(0x10 + 4 * n)
            self.put("BBH", p, t, 0, n)
            fmt = {2: "i", 3: "I", 4: "f", 7: "i", 8: "I", 9: "f"}[t]
            self.put("%d%s" % (n, fmt), p + 0x10, *raw)
        self.align(8)
        return p

    # actors: the array is filled by actor_rows, their data by actor_data (order differs between EVFL and TLIN)
    def actor_rows(self, p, actors):
        for i, a in enumerate(actors):
            o = p + 0x38 * i
            self.sptr(o, a.name); self.sptr(o + 8, a.sub_name); self.sptr(o + 0x10, a.arg_name)
            self.put("HHHH", o + 0x30, len(a.actions), len(a.queries), a.entry_point, a.cut)

    def actor_data(self, actors):
        """each actor's params, action and query lists; returns their offsets for actor_link"""
        out = []
        for a in actors:
            par = self.container(a.params)
            act = qry = 0
            if a.actions:
                act = self.alloc(8 * len(a.actions))
                for j, s in enumerate(a.actions): self.sptr(act + 8 * j, s)
            if a.queries:
                qry = self.alloc(8 * len(a.queries))
                for j, s in enumerate(a.queries): self.sptr(qry + 8 * j, s)
            out.append((par, act, qry))
        return out

    def actor_link(self, ap, targets):
        for i, (par, act, qry) in enumerate(targets):
            o = ap + 0x38 * i
            self.ptr(o + 0x18, act, True); self.ptr(o + 0x20, qry, True); self.ptr(o + 0x28, par)

    def cases(self, cases):
        if not cases: return 0
        q = self.alloc(8 * len(cases))
        for k, (v, ev) in enumerate(cases): self.put("IH", q + 8 * k, v, ev)
        return q

    def flowchart(self, fc):
        p = self.alloc(0x48)
        self.b[p:p + 4] = b"EVFL"
        self.put("5H", p + 0x10, len(fc.actors), sum(len(a.actions) for a in fc.actors),
                 sum(len(a.queries) for a in fc.actors), len(fc.events), len(fc.entry_points))
        self.sptr(p + 0x20, fc.name)
        ap = self.alloc(0x38 * len(fc.actors)) if fc.actors else 0
        self.ptr(p + 0x28, ap, True)
        self.actor_rows(ap, fc.actors)
        ep = self.alloc(0x30 * len(fc.events)) if fc.events else 0
        self.ptr(p + 0x30, ep, True)
        self.ptr(p + 0x38, self.dic(list(fc.entry_points)), True)
        epp = self.alloc(0x20 * len(fc.entry_points)) if fc.entry_points else 0
        self.ptr(p + 0x40, epp, True)
        for i, e in enumerate(fc.events):
            o = ep + 0x30 * i
            self.sptr(o, e.name)
            self.put("BB", o + 8, e.type, 0)
            t = e.type
            if t == ACTION:
                self.put("3H", o + 0xA, e.next, e.actor, e.action)
                self.ptr(o + 0x10, self.container(e.params))
            elif t == SWITCH:
                self.put("3H", o + 0xA, len(e.cases), e.actor, e.action)
                self.ptr(o + 0x18, self.cases(e.cases), True)
                self.ptr(o + 0x10, self.container(e.params))
            elif t == FORK:
                self.put("2H", o + 0xA, len(e.forks), e.join)
                if e.forks:
                    q = self.alloc(2 * len(e.forks))
                    self.put("%dH" % len(e.forks), q, *e.forks)
                    self.ptr(o + 0x10, q)
            elif t == JOIN:
                self.put("H", o + 0xA, e.next)
            elif t == SUBFLOW:
                self.put("H", o + 0xA, e.next)
                self.ptr(o + 0x10, self.container(e.params))
                self.sptr(o + 0x18, e.flowchart); self.sptr(o + 0x20, e.entry)
            elif t == SUBFLOW_SWITCH:
                self.put("H", o + 0xA, len(e.cases))
                self.ptr(o + 0x18, self.cases(e.cases), True)
                self.ptr(o + 0x10, self.container(e.params))
                self.sptr(o + 0x20, e.flowchart); self.sptr(o + 0x28, e.entry)
            elif t == RETURN:
                self.put("I", o + 0xC, e.label_hash)
            else: raise ValueError("event type %d" % t)
        self.actor_link(ap, self.actor_data(fc.actors))
        for i, e in enumerate(fc.entry_points.values()):
            o = epp + 0x20 * i
            self.put("3H", o + 0x18, len(e.sub_flow_events), len(e.variables), e.main)
            q = 0
            if e.sub_flow_events:
                q = self.alloc(2 * len(e.sub_flow_events))
                self.put("%dH" % len(e.sub_flow_events), q, *e.sub_flow_events)
            self.ptr(o, q, True)
            q = 0
            if e.variables:
                self.ptr(o + 8, self.dic(list(e.variables)))
                q = self.alloc(0x10 * len(e.variables))
                for j, v in enumerate(e.variables.values()): self.put("QHH", q + 0x10 * j, v.value, v.count, v.type)
            self.ptr(o + 0x10, q, True)
            if not e.variables: self.alloc(0x18)   # blank space the size of an empty DIC
        return p

    def timeline(self, tl):
        self.align(8)
        targets = self.actor_data(tl.actors)   # the actors' data comes before the TLIN block
        p = self.alloc(0x60)
        self.b[p:p + 4] = b"TLIN"
        self.put("f6H", p + 0x10, tl.duration, len(tl.actors), sum(len(a.actions) for a in tl.actors),
                 len(tl.clips), len(tl.oneshots), len(tl.subtimelines), len(tl.cuts))
        self.sptr(p + 0x20, tl.name)
        ap = self.alloc(0x38 * len(tl.actors)) if tl.actors else 0
        self.ptr(p + 0x28, ap, True)
        self.actor_rows(ap, tl.actors)
        self.actor_link(ap, targets)
        cp = self.alloc(0x18 * len(tl.clips)) if tl.clips else 0
        self.ptr(p + 0x30, cp, True)
        for i, c in enumerate(tl.clips): self.put("ffHHI", cp + 0x18 * i, c.start, c.duration, c.actor, c.action, c.unknown)
        if tl.oneshots:
            op = self.alloc(0x18 * len(tl.oneshots))
            self.ptr(p + 0x38, op, True)
            for i, c in enumerate(tl.oneshots): self.put("fHHQ", op + 0x18 * i, c.time, c.actor, c.action, c.unknown)
        else: self.ptr(p + 0x38, 0, True)
        if tl.subtimelines:
            sp = self.alloc(8 * len(tl.subtimelines))
            for i, s in enumerate(tl.subtimelines): self.sptr(sp + 8 * i, s)
            self.ptr(p + 0x48, sp, True)
        else: self.ptr(p + 0x48, 0, True)
        if tl.triggers:
            tp = self.alloc(4 * len(tl.triggers))
            for i, (c, k) in enumerate(tl.triggers): self.put("HH", tp + 4 * i, c, k)
            self.ptr(p + 0x40, tp, True)
        else: self.ptr(p + 0x40, 0, True)
        if tl.cuts:
            cu = self.alloc(0x18 * len(tl.cuts))
            for i, c in enumerate(tl.cuts):
                self.put("fI", cu + 0x18 * i, c.start, c.unknown)
                self.sptr(cu + 0x18 * i + 8, c.name)
            self.ptr(p + 0x50, cu, True)
        else: self.ptr(p + 0x50, 0, True)
        for i, c in enumerate(tl.clips): self.ptr(cp + 0x18 * i + 0x10, self.container(c.params))
        for i, c in enumerate(tl.oneshots): self.ptr(op + 0x18 * i + 0x10, self.container(c.params))
        for i, c in enumerate(tl.cuts): self.ptr(cu + 0x18 * i + 0x10, self.container(c.params))
        self.ptr(p + 0x58, self.container(tl.params))
        return p

    def pool(self, block_offsets):
        """place the string pool, resolve string pointers; returns its end"""
        self.align(8)
        sp = len(self.b)
        for bo in block_offsets: self.put("I", bo + 4, sp - bo)
        order = [s for s in (self.order or []) if s in self.used]
        seen = set(order)
        if "" not in seen: order.insert(0, ""); seen.add("")
        order += [s for s in self.used if s not in seen]
        self.b += b"STR " + bytes(12) + struct.pack("<I", len(order) - 1)
        where = {}
        for s in order:
            where[s] = len(self.b)
            e = s.encode("utf-8", "surrogateescape")
            self.b += struct.pack("<H", len(e)) + e + b"\0"
            self.align(2)
        end = len(self.b)
        for o, s, extra in self.sfix:
            if o < 0: self.put("I", -o, where[s] + 2)   # the file header's name (u32, to the characters)
            else: self.put("Q", o, where[s])
        return end

    def relt(self, section_end):
        self.align(8)
        p = len(self.b)
        ptrs = sorted(self.relocs)
        entries = []
        i = 0
        while i < len(ptrs):
            base, mask = ptrs[i], 0
            while i < len(ptrs) and ptrs[i] < base + 0x100 and (ptrs[i] - base) % 8 == 0:
                mask |= 1 << ((ptrs[i] - base) // 8)
                i += 1
            entries.append((base, mask))
        self.b += b"RELT" + struct.pack("<III", p, 1, 0)
        self.b += struct.pack("<QIIII", 0, 0, section_end, 0, len(entries))
        for base, mask in entries: self.b += struct.pack("<II", base, mask)
        return p


def write(f):
    """EventFlowFile -> bytes (decompressed)"""
    w = _W(f.string_order)
    w.alloc(0x48)
    w.b[0:8] = MAGIC
    w.put("IHBB", 8, VERSION, 0xFEFF, 3, 0)
    nfc, ntl = len(f.flowcharts), len(f.timelines)
    w.put("HH", 0x20, nfc, ntl)
    fcarr = w.alloc(8 * nfc) if nfc else 0
    w.ptr(0x28, fcarr, True)
    w.ptr(0x30, w.dic([x.name for x in f.flowcharts]), True)
    tlarr = w.alloc(8 * ntl) if ntl else 0
    w.ptr(0x38, tlarr, True)
    w.ptr(0x40, w.dic([x.name for x in f.timelines]), True)
    w.align(8)
    first = w.tell()
    blocks = []
    for i, fc in enumerate(f.flowcharts):
        b = w.flowchart(fc)
        w.ptr(fcarr + 8 * i, b, True)
        blocks.append(b)
    for i, tl in enumerate(f.timelines):
        b = w.timeline(tl)
        w.ptr(tlarr + 8 * i, b, True)
        blocks.append(b)
    if f.name is not None:
        w.used.setdefault(f.name, None)
        w.sfix.append((-0x10, f.name, 0))
    end = w.pool(blocks)
    relt = w.relt(end)
    w.put("HH", 0x14, 0, blocks[0] if blocks else first)
    w.put("II", 0x18, relt, len(w.b))
    return bytes(w.b)


# --- builder: new minimal talk flows ----------------------------------------------------------------------------
#
#   from oot import evfl
#   f = evfl.talk_flow("Npc_MyNpc", [
#           evfl.Talk("Talk_00", anim="Act_Interest"),
#           evfl.Choice("Talk_01", options=("0000", "0001"),
#                       branches=([evfl.Talk("Talk_02")], [evfl.Talk("Talk_03"), evfl.SetFlag("MyFlag")])),
#       ], init_talk=evfl.INIT_TALK_KOKIRI)
#   data = evfl.write(f)        # -> Event/EventFlow/Npc_MyNpc.bfevfl.zs (compress with dictionary 1)
#
# Message IDs are "EventFlowMsg/<msbt>:<label>" (msbt defaults to the flow's name). Choice options are messages in
# the same .msbt labelled with 4 digits ("0000", "0001", ...); EventTalk names them by number (ChoiceLabel1/2) and
# GameSystemActor.EventQueryTalkChoice2 then branches 0 / 1, as Saria's flow does.

@dataclass
class Talk:
    label: str              # message label in the flow's .msbt
    anim: str = ""          # ASName: an AS command of the speaker played while talking ("" = none)
    close: bool = True      # IsCloseDialog


@dataclass
class Choice:
    label: str                          # the question's message label
    options: tuple = ("0000", "0001")   # the answers' labels (4 digits each), 2 to 4 of them
    branches: tuple = ((), ())          # steps for each answer; all then continue with the steps after the choice
    anim: str = ""


@dataclass
class SetFlag:
    name: str               # GameData bool flag
    value: bool = True


@dataclass
class PlayAS:
    name: str               # AS command, e.g. "Wait", "Act_Joy_Wait"
    wait: bool = False


@dataclass
class SubFlow:
    flowchart: str          # "" = this file
    entry: str
    params: dict = None


@dataclass
class IfFlag:
    """two ways on, by a GameData bool flag, then on together: the game's own check (GameDataActor EventQueryIsGameDataBool, params
    {GameDataName, Index: -1}; 3017 of them in the game's flows). It answers 0 when the flag is set and 1 when it is not (read off the flows: a
    case-1 branch then sets the same flag on 916 times, a case-0 branch 4 times; tasks/DIALOGUE.md)"""
    name: str
    then: tuple = ()        # steps while the flag is set
    else_: tuple = ()       # steps while it is not
    exp: bool = False       # (a BoolExp flag, the story's "..._IsCompleted_Exp": the game asks those with EventQueryIsGameDataBoolExp, params {GameDataName}
                            # (692 of them in its flows, every one with that one parameter). The plain check on such a flag never matched)


@dataclass
class End:
    """the talk ends here: the box closes and Link can move again (the event's own end, as every one of the game's talk branches that
    runs out). Steps after it in the same list are never reached"""


@dataclass
class Give:
    """the speaker hands Link an item, with the game's own get animation: the call the game's people make (about 30 of them, e.g.
    SubEvent_FindRichard Event73, Npc_Hylia_045_Adult Event26) into NpcCommon's hand-over, which runs Dm_SY_GetInEvent (show it, the get
    animation, into the pouch). `item` is a row of RSDB PouchActorInfo (Item_X, Obj_X, Weapon_X). The game's own key is spelled ReveiveItem."""
    item: str
    anim: str = "Wait"      # the speaker's AS while it hands it over


INIT_TALK_KOKIRI = SubFlow("InitTalk", "InitTalk_KokiriOnly",
                           {"Arg_Turn": 4, "Arg_Greeting": 4, "NpcFairy_MovingFlag": True})   # as Saria's flow
INIT_TALK = SubFlow("InitTalk", "InitTalk", None)
GIVE = ("NpcCommon", "NpcCommon_HandOver_NpcToPlayer_NoDisplay")

_UNUSED = "使用しない"   # "not used": the default of UseEventModelAnime / UseEventAS


def _actor_params(extra=None):
    p = {"EventMemberCreateMethod": 0, "IsBindNearestActor": False, "IsGrounding": False, "IsWorld": False,
         "UseEventModelAnime": _UNUSED, "UseEventAS": _UNUSED}
    p.update(extra or {})
    return p


def _talk_params(message_id, anim="", close=True, choices=None):
    """EventTalk's parameters, in the order Saria's flow has them"""
    c = list(choices or []) + [0, 0, 0, 0]
    return {"IsCloseDialog": close, "EndDialogOption": 0, "ASName": anim, "IsAnimeDriven": False,
            "IsPlayASAllSlot": False, "ChoiceNumber": len(choices or []),
            "ChoiceLabel1": c[0], "ChoiceLabel2": c[1], "ChoiceLabel3": c[2], "ChoiceLabel4": c[3],
            "ChoiceDefaultNo": 0, "ChoiceCancelNo": 0, "IsNotBecomeSpeaker": False, "IsAnonymous": False,
            "NotPlayLipSyncAnim": False, "IsOverrideStyle": False, "OverrideStyle": 0,
            "IsNotOpenIfSkipedMostRecent": False, "ChangeMstxtForActor": False, "IsWaitEnd": True,
            "MessageId": message_id, "MaintainPerformanceState": 0}


class _Builder:
    def __init__(self, name, msbt):
        self.fc = Flowchart(name)
        self.msbt = msbt
        self.end = NONE      # (where every end of the talk goes: NONE, or the `last` steps of talk_flow)

    def actor(self, name, action=None, query=None, extra=None):
        for i, a in enumerate(self.fc.actors):
            if a.name == name: break
        else:
            self.fc.actors.append(Actor(name, params=_actor_params(extra)))
            i = len(self.fc.actors) - 1
        a = self.fc.actors[i]
        lst, nm = (a.actions, action) if action else (a.queries, query)
        if nm not in lst: lst.append(nm)
        return i, lst.index(nm)

    def event(self, e):
        self.fc.events.append(e)
        return len(self.fc.events) - 1

    def msg(self, label): return "EventFlowMsg/%s:%s" % (self.msbt, label)

    def talker(self, action): return self.actor("Npc_EventStarter", action, extra={"ExceptionalBindType": 1})

    def steps(self, steps, nxt):
        """events for `steps`, the last one continuing at `nxt`; returns the first event (nxt when empty)"""
        for st in reversed(list(steps)):
            nxt = self.step(st, nxt)
        return nxt

    def step(self, st, nxt):
        if isinstance(st, Talk):
            a, act = self.talker("EventTalk")
            return self.event(Event("", ACTION, next=nxt, actor=a, action=act,
                                    params=_talk_params(self.msg(st.label), st.anim, st.close)))
        if isinstance(st, Choice):
            n = len(st.options)
            if not 2 <= n <= 4 or len(st.branches) != n or any(len(o) != 4 or not o.isdigit() for o in st.options):
                raise ValueError("a choice needs 2 to 4 four-digit option labels, e.g. ('0000', '0001'), and as many branches")
            starts = [self.steps(br, nxt) for br in reversed(st.branches)][::-1]   # (made back to front, as above)
            a, q = self.actor("GameSystemActor", query="EventQueryTalkChoice%d" % n)   # (as the game's 3- and 4-way choices)
            sw = self.event(Event("", SWITCH, actor=a, action=q, cases=list(enumerate(starts))))
            a, act = self.talker("EventTalk")
            return self.event(Event("", ACTION, next=sw, actor=a, action=act,
                                    params=_talk_params(self.msg(st.label), st.anim, True,
                                                        [int(o) for o in st.options])))
        if isinstance(st, SetFlag):
            a, act = self.actor("GameDataActor", "EventTriggerSetGameDataBool")
            return self.event(Event("", ACTION, next=nxt, actor=a, action=act,
                                    params={"GameDataName": st.name, "Value": bool(st.value), "Index": -1}))
        if isinstance(st, PlayAS):
            a, act = self.talker("EventPlayAS")
            return self.event(Event("", ACTION, next=nxt, actor=a, action=act,
                                    params={"IsAnimeDriven": False, "ASName": st.name, "IsWaitEnd": st.wait,
                                            "Partial": "", "IsAllSlot": False, "ForceFadeInFrame": -1.0}))
        if isinstance(st, End):
            return self.end
        if isinstance(st, SubFlow):
            return self.event(Event("", SUBFLOW, next=nxt, params=st.params, flowchart=st.flowchart, entry=st.entry))
        if isinstance(st, IfFlag):
            no = self.steps(st.else_, nxt)
            yes = self.steps(st.then, nxt)
            if st.exp:
                a, q = self.actor("GameDataActor", query="EventQueryIsGameDataBoolExp")
                return self.event(Event("", SWITCH, actor=a, action=q, params={"GameDataName": st.name}, cases=[(0, yes), (1, no)]))
            a, q = self.actor("GameDataActor", query="EventQueryIsGameDataBool")
            return self.event(Event("", SWITCH, actor=a, action=q, params={"GameDataName": st.name, "Index": -1}, cases=[(0, yes), (1, no)]))
        if isinstance(st, Give):
            who = ActorId("Npc_EventStarter", "")
            return self.event(Event("", SUBFLOW, next=nxt, flowchart=GIVE[0], entry=GIVE[1],
                                    params={"NpcActor": who, "ReveiveItem": st.item, "NpcActorName": "Npc_EventStarter", "ASName": st.anim or "Wait",
                                            "NpcInstanceName": ""}))
        raise TypeError("unknown step %r" % (st,))


def _successors(e):
    if e.type in (ACTION, JOIN, SUBFLOW): return [e.next]
    if e.type in (SWITCH, SUBFLOW_SWITCH): return [c[1] for c in e.cases]
    if e.type == FORK: return list(e.forks) + [e.join]
    return []


def sub_flows_reachable(fc, main):
    """the sub-flow events (types 4 and 5) reachable from an event, in depth-first order"""
    out, seen, stack = [], set(), [main]
    while stack:
        x = stack.pop()
        if x == NONE or x in seen or x >= len(fc.events): continue
        seen.add(x)
        if fc.events[x].type in (SUBFLOW, SUBFLOW_SWITCH): out.append(x)
        stack.extend(reversed(_successors(fc.events[x])))
    return out


def add_entry_point(fc, name, main):
    """add (or replace) an entry point, filling in its sub-flow list"""
    subs = sub_flows_reachable(fc, main)
    fc.entry_points[name] = EntryPoint(main, subs)


def talk_flow(name, steps, init_talk=None, entry="Talk", msbt=None, parts=None, last=None):
    """A new event flow file with one entry point (`entry`, default "Talk") running `steps` (Talk / Choice /
    SetFlag / PlayAS / SubFlow / IfFlag / Give / End), optionally starting with an InitTalk sub-flow call (e.g. INIT_TALK_KOKIRI).
    Messages come from EventFlowMsg/<msbt or name>.msbt. `parts`: {entry name: steps}, more entry points of the same file, which a
    SubFlow("", name) goes on to: the game's own "goes on to" (Npc_Hylia_045's GetZeldaLullaby, AfterDekuClear ...).
    `last`: steps done at every end of the talk (an End, a list running out, a part's end), e.g. [SetFlag(the talk ended)] for the Logic's "talk ends"."""
    b = _Builder(name, msbt or name)
    if last: b.end = b.steps(list(last), NONE)
    main = b.steps(([init_talk] if init_talk else []) + list(steps), b.end)
    if main == NONE: raise ValueError("no steps")
    heads = {}
    for pn, ps in (parts or {}).items():
        heads[pn] = b.steps(list(ps), b.end)
        if heads[pn] in (NONE, b.end): raise ValueError("part %s has no steps" % pn)
    # number the events in flow order (they were made back to front)
    order, seen, stack = [], set(), list(reversed(list(heads.values()))) + [main]     # (main popped first: event 0)
    while stack:
        x = stack.pop()
        if x == NONE or x in seen: continue
        seen.add(x)
        order.append(x)
        stack.extend(reversed(_successors(b.fc.events[x])))
    remap = {old: new for new, old in enumerate(order)}
    remap[NONE] = NONE
    events = []
    for new, old in enumerate(order):
        e = b.fc.events[old]
        e.name = "Event%d" % new
        e.next, e.join = remap[e.next], remap[e.join]
        e.cases = [(v, remap[t]) for v, t in e.cases]
        e.forks = [remap[t] for t in e.forks]
        events.append(e)
    b.fc.events = events
    add_entry_point(b.fc, entry, 0)
    for pn, x in heads.items(): add_entry_point(b.fc, pn, remap[x])
    return EventFlowFile(name, [b.fc])

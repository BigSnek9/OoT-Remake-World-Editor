"""Editing helpers for oot.ainb: take a module's elements apart, change them, put them together again, wire them.

2026-11-12. Element ids in a spec list are positions in the list. `decompose` then `compose` gives back the same
bytes for all 1,822 game modules (experiments/ainb_check.py).

Facts the helpers rely on (found on the game's modules, tasks/STATUS_D.md "AINB"):
- an input entry is [name u32][source element s16][source plug s16][flags u32][immediate]; a constant has source -1,
  flags 0x01800000 (bool / s32) or 0x00800000 (string) and the value in the immediate; a pointer input has the class name
  at +4 and the source at +8 / +10;
- a source element below -100 means "the element's multi inputs": base = -100 - id, and the plug field is the count;
  a multi input is [element u16][plug u16][flags u32];
- the source plug is the index of the output among the source's outputs of that type;
- query ids list the source element of every input in input order (multi inputs: every source);
- plug type 0 lists (source element, input name offset) for the bool and float inputs that have a source, in pool order.
"""
import copy
import struct

from .ainb import AinbError, Element, U32

TYPE_NAMES = ("s32", "bool", "float", "string", "vec3", "pointer")


def _src_at(k):
    return (8, 10) if k == 5 else (4, 6)


class Spec:
    """one element with everything it owns: its entries in the global arrays, its plugs and its multi input entries"""

    def __init__(self):
        self.head = bytearray(0x3c)
        self.props = [[] for _ in range(6)]
        self.ins = [[] for _ in range(6)]       # bytearrays (edited in place)
        self.outs = [[] for _ in range(6)]
        self.plugs = [[] for _ in range(10)]    # per plug type: list of bytes
        self.multi = []                         # 8 byte entries owned by this element's multi inputs
        self.q = []                             # query element ids (sources), in input order
        self.qrank = None                       # position of this element's ids in the query array when taken apart
        self.mrank = None

    def copy(self):
        return copy.deepcopy(self)


def decompose(a):
    """-> list of Spec, one per element, element ids unchanged"""
    specs = []
    for e in a.elements:
        s = Spec()
        s.head = bytearray(e.head)
        for k, (bs, c) in enumerate(e.prop): s.props[k] = [bytes(x) for x in a.props[k][bs:bs + c]]
        for k, (ib, ic, ob, oc) in enumerate(e.io):
            s.ins[k] = [bytearray(x) for x in a.inputs[k][ib:ib + ic]]
            s.outs[k] = [bytearray(x) for x in a.outputs[k][ob:ob + oc]]
        for t, (c, bs) in enumerate(e.plug_types): s.plugs[t] = [bytes(x) for x in e.plugs[bs:bs + c]]
        bases = []
        for k in range(6):
            for ent in s.ins[k]:
                eid = struct.unpack_from("<h", ent, _src_at(k)[0])[0]
                if eid <= -100: bases.append(-100 - eid)
        if bases:
            lo = min(bases)
            s.multi = [bytes(x) for x in a.multi[lo: lo + e.multi_count]]
            for k in range(6):
                for ent in s.ins[k]:
                    off = _src_at(k)[0]
                    eid = struct.unpack_from("<h", ent, off)[0]
                    if eid <= -100: struct.pack_into("<h", ent, off, -100 - ((-100 - eid) - lo))
        s.q = list(a.qid[e.query_base:e.query_base + e.query_count])
        s.qrank = e.query_base
        s.mrank = lo if bases else None
        specs.append(s)
    return specs


def compose(a, specs):
    """rebuild a's elements and global arrays from specs (in place); the string pool is untouched"""
    a.elements = []
    a.props = [[] for _ in range(6)]
    a.inputs = [[] for _ in range(6)]
    a.outputs = [[] for _ in range(6)]
    a.multi, a.qid = [], []
    # query ids and multi inputs are laid out in the order the elements had when they were taken apart (qrank, mrank);
    # new elements go last (the game reads explicit bases, so any order works)
    qbase = {}
    pos = 0
    for i in sorted(range(len(specs)), key=lambda i: (specs[i].qrank is None, specs[i].qrank or 0, i)):
        qbase[i] = pos; pos += len(specs[i].q)
    a.qid = [0] * pos
    mbases, mpos = {}, 0
    for i in sorted(range(len(specs)), key=lambda i: (specs[i].mrank is None, specs[i].mrank or 0, i)):
        mbases[i] = mpos; mpos += len(specs[i].multi)
    a.multi = [b""] * mpos
    for i, s in enumerate(specs):
        a.qid[qbase[i]:qbase[i] + len(s.q)] = s.q
    for i, s in enumerate(specs):
        head = bytearray(s.head)
        prop = [(len(a.props[k]), len(s.props[k])) for k in range(6)]
        io = [(len(a.inputs[k]), len(s.ins[k]), len(a.outputs[k]), len(s.outs[k])) for k in range(6)]
        mbase = mbases[i]
        for k in range(6):
            a.props[k] += s.props[k]
            for ent in s.ins[k]:
                ent = bytearray(ent)
                off = _src_at(k)[0]
                eid = struct.unpack_from("<h", ent, off)[0]
                if eid <= -100: struct.pack_into("<h", ent, off, -100 - ((-100 - eid) + mbase))
                a.inputs[k].append(bytes(ent))
            a.outputs[k] += [bytes(x) for x in s.outs[k]]
        a.multi[mbase:mbase + len(s.multi)] = s.multi
        struct.pack_into("<H", head, 2, i)
        struct.pack_into("<H", head, 0x1c, len(s.multi))
        struct.pack_into("<H", head, 0x24, qbase[i] if s.q else 0)
        struct.pack_into("<H", head, 0x26, len(s.q))
        plug_types, plugs, pos = [], [], 0
        for t in range(10):
            plug_types.append((len(s.plugs[t]), pos)); pos += len(s.plugs[t]); plugs += s.plugs[t]
        a.elements.append(Element(head, prop, io, plug_types, plugs))
    module_callers(a, specs)
    return a


CALLED = ("OperateORFixInputTrueWithReset.module",)      # (nested modules our builders call: the latch)


def _helper_file(f):
    """a small module file that nodes call by name (`<name>.module.ainb`: the latch, InvBool, Common_FrameTimer, the CorrectSound ones), not a level's prefab module (`.logic.module.ainb`)"""
    return f.endswith(".module.ainb") and not f.endswith(".logic.module.ainb")


def module_callers(a, specs):
    """A module that CALLS another module file (an element named `<file>.module`, the latch `OperateORFixInputTrueWithReset.module`) lists the called file in its module-caller table:
    {count, then per called file: (pool offset of "<element name>.ainb", header word 0x60, N)}. Read from the game's 750 caller entries [files, 2026-11-24]: the word is
    header word 0x60 in all 750; for a small helper file (`_helper_file`) N is the number of nodes in the module that call it, in all 159 entries (48 latch entries, among them
    modules with 2, 3 and 4 latches: GerudoFortress CarpenterSet_04 2, CarpenterSet_Balloon 3, MiniGame_BombchuBowling 4); a level's prefab module (`.logic.module`) is listed with
    1 however many nodes call it (520 of 591, the rest 1 too). Each latch node is one instance of the called file: a table that says 1 for a module with two latches left the second one
    never turning on (a Trigger Box that appears later: its arming latch beside the box's own, seen in the game 2026-11-24, experiments/logic_ingame.py box_on_gate). And a node with
    no entry at all pointed at nothing: the latch never turned on (MAKER 36: c0f3 diff, ft_bisect g1/g4). So: every helper entry gets its node count, a helper no node calls
    any more is dropped, a helper node with no entry gets one; prefab entries stay as they are. A table already right is left byte for byte."""
    count = {}
    for s in specs:
        f = element_name(a, s) + ".ainb"
        if _helper_file(f): count[f] = count.get(f, 0) + 1
    mc = a.raw.get("modcaller") or struct.pack("<I", 0)
    n = struct.unpack_from("<I", mc, 0)[0]
    ents = [struct.unpack_from("<III", mc, 4 + 12 * i) for i in range(n)]
    tail = bytes(mc[4 + 12 * n:])
    out, listed = [], set()
    for so, word, k in ents:
        f = a.s(so)
        if _helper_file(f):
            listed.add(f)
            if not count.get(f): continue
            k = count[f]
        out.append((so, word, k))
    out += [(a.add_string(f), a.words[23], count[f]) for f in sorted(count) if f not in listed]
    if out == ents: return
    a.raw["modcaller"] = struct.pack("<I", len(out)) + b"".join(struct.pack("<III", *e) for e in out) + tail


def input_index(a, spec, name, k=1):
    for j, ent in enumerate(spec.ins[k]):
        if a.s(U32.unpack_from(ent, 0)[0]) == name: return j
    raise AinbError("no %s input %s" % (TYPE_NAMES[k], name))


def output_index(a, spec, name, k=1):
    for j, ent in enumerate(spec.outs[k]):
        if a.s(U32.unpack_from(ent, 0)[0] & 0x7fffffff) == name: return j
    raise AinbError("no %s output %s" % (TYPE_NAMES[k], name))


def element_name(a, spec):
    return a.s(U32.unpack_from(spec.head, 8)[0])


def set_const(a, spec, name, value, k=1):
    """make an input a constant (no source), bool or s32 `value`"""
    j = input_index(a, spec, name, k)
    ent = spec.ins[k][j]
    off, poff = _src_at(k)
    struct.pack_into("<h", ent, off, -1); struct.pack_into("<h", ent, poff, 0)
    struct.pack_into("<I", ent, 8 if k != 5 else 12, 0x01800000 if k in (0, 1) else 0x00800000)
    struct.pack_into("<I", ent, 12, value & 0xffffffff)


def set_prop_string(a, spec, name, text):
    """set a string property (InstanceName, ...) to `text`"""
    for j, ent in enumerate(spec.props[3]):
        if a.s(U32.unpack_from(ent, 0)[0]) == name:
            e2 = bytearray(ent); U32.pack_into(e2, 8, a.add_string(text)); spec.props[3][j] = bytes(e2); return
    raise AinbError("no string property %s" % name)


def set_input_string(a, spec, name, text):
    j = input_index(a, spec, name, 3)
    U32.pack_into(spec.ins[3][j], 12, a.add_string(text))


def connect(a, specs, dst, in_name, src, out_name, k_in=1, k_out=1):
    """wire specs[dst].<in_name> to specs[src].<out_name>"""
    d, s = specs[dst], specs[src]
    j = input_index(a, d, in_name, k_in)
    ent = d.ins[k_in][j]
    off, poff = _src_at(k_in)
    struct.pack_into("<h", ent, off, src)
    struct.pack_into("<h", ent, poff, output_index(a, s, out_name, k_out))
    if k_in != 5: struct.pack_into("<I", ent, 8, 0)      # (a pointer input keeps its source and port at 8 and 10: clearing them pointed every area sensor at element 0, so a Trigger Box in a module with a target slot BEFORE it never fired: MAKER 36, ambush_ft)
    struct.pack_into("<I", ent, 12, 0)
    refresh_links(a, specs, dst)


def set_multi(a, specs, dst, in_name, sources, k_in=1):
    """wire a multi input (BoolMulti of an OperateAND ...) to [(source element, output name)]"""
    d = specs[dst]
    j = input_index(a, d, in_name, k_in)
    ent = d.ins[k_in][j]
    off, poff = _src_at(k_in)
    d.multi = []
    for src, out in sources:
        d.multi.append(struct.pack("<HHI", src, output_index(a, specs[src], out), 0))
    struct.pack_into("<h", ent, off, -100)
    struct.pack_into("<h", ent, poff, len(sources))
    struct.pack_into("<I", ent, 8, 0)
    struct.pack_into("<I", ent, 12, 0)
    refresh_links(a, specs, dst)


def refresh_links(a, specs, i):
    """the plug list of type 0 and the query ids of element i from its inputs"""
    s = specs[i]
    q, p0 = [], []
    for k in range(6):
        for ent in s.ins[k]:
            nm = U32.unpack_from(ent, 0)[0]
            off, poff = _src_at(k)
            eid = struct.unpack_from("<h", ent, off)[0]
            if eid >= 0:
                q.append(eid)
                if k in (1, 2): p0.append((nm, eid))
            elif eid <= -100:
                n = struct.unpack_from("<h", ent, poff)[0]
                base = -100 - eid
                for m in range(n): q.append(struct.unpack_from("<H", s.multi[base + m], 0)[0])
                if n and k in (1, 2): p0.append((nm, struct.unpack_from("<H", s.multi[base], 0)[0]))
    s.q = q
    p0.sort()
    s.plugs[0] = [U32.pack(eid) + U32.pack(nm) for nm, eid in p0]


def relink(a, specs, i):
    """the three link lists of element i from its inputs, the way the game's AI files hold them (2026-11-25; checked on the
    shared AI pack's 4,000 files, experiments: query ids 9,880 of 9,927 elements):
    - query ids (`q`): for each input with a source, in input order (s32, bool, float, string, vec3, pointer; a multi input's sources in turn),
      the source's RANK among the file's query elements (head flag bit 0), sources that are not queries left out. In most Logic modules a
      source's rank and its element number are the same, which is why `refresh_links` (element numbers) holds there; in AI files they differ;
    - plug type 0: (source element, input name) of every bool and float input with a source, by name; plug type 5 the same for s32 inputs
      On a Bool selector (type 7) and an S32 selector (type 1) each entry is 16 bytes, the last 8 zero (all 3,099 and 369 checked).
      A query's plug type 0 also lists the consumers of its pointer and vector outputs; that is not made here (none of ours has them).
    Use it after wiring an element that will live in an AI file."""
    s = specs[i]
    rank, r = {}, 0
    for j, x in enumerate(specs):
        if x.head[6] & 1: rank[j] = r; r += 1
    q, p0, p5 = [], [], []
    for k in range(6):
        for ent in s.ins[k]:
            nm = U32.unpack_from(ent, 0)[0]
            off, poff = _src_at(k)
            eid = struct.unpack_from("<h", ent, off)[0]
            if eid >= 0:
                srcs = [eid]
                if k in (1, 2): p0.append((nm, eid))
                if k == 0: p5.append((nm, eid))
            elif eid <= -100:
                n = struct.unpack_from("<h", ent, poff)[0]
                base = -100 - eid
                srcs = [struct.unpack_from("<H", s.multi[base + m], 0)[0] for m in range(n)]
                if n and k in (1, 2): p0.append((nm, srcs[0]))
            else: srcs = []
            q += [rank[e] for e in srcs if e in rank]
    s.q = q
    p0.sort(); p5.sort()
    pad = bytes(8) if struct.unpack_from("<H", s.head, 0)[0] in (1, 7) else b""
    s.plugs[0] = [U32.pack(eid) + U32.pack(nm) + pad for nm, eid in p0]
    s.plugs[5] = [U32.pack(eid) + U32.pack(nm) + pad for nm, eid in p5]

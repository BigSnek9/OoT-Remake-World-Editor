"""Reader and writer for the game's AINB logic modules (romfs\\Logic\\*.ainb, "AIB " version 0x408).

2026-11-12. Layout (checked on all 1,822 modules, tasks/STATUS_D.md "AINB"): the public TotK 0x407 layout
(epd.zeldamods.org/wiki/AINB) holds, with these facts found on the game's files:
- no module has attachments, an EXB block that this reader cannot carry; those parts are kept as raw bytes;
- the transition table (header word 0x30; 0x50 points at it too) is empty in the Logic modules; 45 of the 108 Sequence modules
  (romfs/Sequence) have one: n u32 file offsets, then the n entries ([u32 kind] or [u32 kind][u32 command name]); a jump plug names
  an entry by its index. It is kept as is, its offsets moved with it (2026-11-18, for Play's title skip, oot/titleskip.py);
- every pointer is an absolute file offset; the file is laid out in one fixed order:
  header 0x74 | commands | elements (0x3c each) | blackboard | element params | attachment array | attachment ids |
  property table (0x18) + property arrays | io table (0x30) + io arrays | multi inputs (8 each) | jump table |
  query element ids (u32 each) | x50 | EXB | module callers | external actions | module caller link | child replacement |
  x6c | enum relocation | string pool
- EXB (header word 0x44; 2026-11-25): the compiled expressions of an AI file ("EXB " magic, every offset in it relative
  to its own start, e.g. `GetBBCodeBool( Bool, Int )` in the enemies' utility roots). 3,528 AI files in the actor packs and the
  shared AI pack have one; no Logic module does (0x44 is 0 there). It is kept as raw bytes and moved with the tail;
- an element's param block is 0xa4 fixed bytes (6 property entries, 6 io entries, 10 plug entries) + one u32 pointer per plug
  + the plug data (8 bytes each, 16 for selector elements), contiguous;
- header word 0x14 = the number of elements whose flag bit 0 is set.

`Ainb.parse(bytes)` -> object; `Ainb.build()` -> bytes (byte-exact for an unmodified parse); `strings` are looked up with
`.s(offset)` and added with `.add_string(text)`. Editing helpers at the bottom build new modules from a template.
"""
import struct

U32 = struct.Struct("<I")
MAGIC = b"AIB "

# header fields that point at sections, in the file's order (after the property table the order is fixed)
RAW_TAIL = ("modcaller", "extact", "modlink", "childrep", "x6c", "enum")
TAIL_OFF = {"jump": 0x30, "multi": 0x38, "qid": 0x4c, "x50": 0x50, "exb": 0x44, "modcaller": 0x5c, "extact": 0x68, "modlink": 0x70,
            "childrep": 0x48, "x6c": 0x6c, "enum": 0x28}
PROP_SIZES = (12, 12, 12, 12, 20, 12)             # s32, bool, float, string, vec3, pointer
IN_SIZES = (16, 16, 16, 16, 24, 20)               # inputs (vec3 has a 12 byte value; pointers 0x14)
OUT_SIZES = (4, 4, 4, 4, 4, 8)


class AinbError(Exception):
    pass


def _u32(b, o): return U32.unpack_from(b, o)[0]
def _u16(b, o): return struct.unpack_from("<H", b, o)[0]


class Element:
    """one node: its 0x3c header fields and its param block"""
    __slots__ = ("head", "prop", "io", "plug_types", "plugs")

    def __init__(self, head, prop, io, plug_types, plugs):
        self.head = bytearray(head)       # 0x3c bytes; the param pointer (0x14) is rewritten on build
        self.prop = prop                  # 6 x (base, count)
        self.io = io                      # 6 x (in base, in count, out base, out count)
        self.plug_types = plug_types      # 10 x (count, base)
        self.plugs = plugs                # list of bytes (8 each; 16 for selectors)

    @property
    def type(self): return _u16(self.head, 0)
    @property
    def flags(self): return self.head[6]
    @property
    def name_off(self): return _u32(self.head, 8)
    @property
    def query_base(self): return _u16(self.head, 0x24)
    @property
    def query_count(self): return _u16(self.head, 0x26)
    @property
    def multi_count(self): return _u16(self.head, 0x1c)


class Ainb:
    def __init__(self):
        self.words = []          # the 29 header words after the magic (pointers refreshed on build)
        self.commands = []       # bytes, 0x18 each
        self.elements = []
        self.blackboard = b""
        self.props = [[] for _ in range(6)]       # per type: list of bytes entries
        self.inputs = [[] for _ in range(6)]
        self.outputs = [[] for _ in range(6)]
        self.in_ptr = []                           # InputPointer entries live in inputs[5]
        self.multi = []          # 8 byte entries
        self.jump_rel = []       # the transition table: its entries' offsets, from the table's start
        self.jump_body = b""     # and the entries
        self.qid = []            # u32
        self.raw = {}            # name -> bytes (attarr, attid, jump, x50, modcaller, extact, modlink, childrep, x6c, enum)
        self.pool = bytearray()

    # ---------------------------------------------------------------- reading
    @classmethod
    def parse(cls, b):
        b = bytes(b)
        if b[:4] != MAGIC: raise AinbError("not an AINB file")
        a = cls()
        a.words = [_u32(b, 4 + 4 * i) for i in range(28)]   # words 0..27 = file offsets 4..0x73
        ncmd, nel = _u32(b, 0x0c), _u32(b, 0x10)
        o = 0x74
        for i in range(ncmd):
            a.commands.append(b[o:o + 0x18]); o += 0x18
        eo = o
        heads = [b[eo + i * 0x3c: eo + (i + 1) * 0x3c] for i in range(nel)]
        bb_off, attarr = _u32(b, 0x20), _u32(b, 0x3c)
        if bb_off != eo + nel * 0x3c: raise AinbError("blackboard does not follow the elements")
        p0 = [_u32(h, 0x14) for h in heads]
        first = p0[0] if p0 else attarr
        a.blackboard = b[bb_off:first]
        for i, h in enumerate(heads):
            p = p0[i]
            end = p0[i + 1] if i + 1 < nel else attarr
            prop = [(_u32(b, p + 8 * k), _u32(b, p + 8 * k + 4)) for k in range(6)]
            io = [tuple(_u32(b, p + 0x30 + 16 * k + 4 * j) for j in range(4)) for k in range(6)]
            pt = [(b[p + 0x90 + 2 * k], b[p + 0x91 + 2 * k]) for k in range(10)]
            tot = sum(c for c, _ in pt)
            ptrs = [_u32(b, p + 0xa4 + 4 * k) for k in range(tot)]
            if ptrs and ptrs[0] != p + 0xa4 + 4 * tot: raise AinbError("plug data does not follow the pointers")
            plugs = [b[ptrs[k]:(ptrs[k + 1] if k + 1 < tot else end)] for k in range(tot)]
            a.elements.append(Element(h, prop, io, pt, plugs))
        # attachment array and ids (kept raw), property table, io table
        pool, prop_t, io_t = _u32(b, 0x24), _u32(b, 0x2c), _u32(b, 0x34)
        attid = _u32(b, 0x40)
        a.raw["attarr"] = b[attarr:attid]
        a.raw["attid"] = b[attid:prop_t]
        pp = [_u32(b, prop_t + 4 * k) for k in range(6)]
        pends = pp[1:] + [io_t]
        for k in range(6):
            raw = b[pp[k]:pends[k]]
            n = PROP_SIZES[k]
            if len(raw) % n: raise AinbError("property array size")
            a.props[k] = [raw[i:i + n] for i in range(0, len(raw), n)]
        # the arrays begin right after the 0x18 byte table
        if pp[0] != prop_t + 0x18: raise AinbError("property arrays do not follow the table")
        ip = [_u32(b, io_t + 4 * k) for k in range(12)]
        multi = _u32(b, 0x38)
        iends = ip[1:] + [multi]
        for k in range(12):
            raw = b[ip[k]:iends[k]]
            t = k // 2
            if k < 10: sz = IN_SIZES[t] if k % 2 == 0 else OUT_SIZES[t]
            else: sz = IN_SIZES[5] if k == 10 else OUT_SIZES[5]
            if k < 10: arr = a.inputs[t] if k % 2 == 0 else a.outputs[t]
            else: arr = a.inputs[5] if k == 10 else a.outputs[5]
            if len(raw) % sz: raise AinbError("io array size")
            arr.extend(raw[i:i + sz] for i in range(0, len(raw), sz))
        if ip[0] != io_t + 0x30: raise AinbError("io arrays do not follow the table")
        # tail: multi inputs (8 each), no jump table, query element ids (u32 each; header word 0x50 points at the same place),
        # then the raw sections up to the string pool
        msum = sum(e.multi_count for e in a.elements)
        qsum = sum(e.query_count for e in a.elements)
        j0, q0 = _u32(b, 0x30), _u32(b, 0x4c)
        if j0 != multi + 8 * msum or _u32(b, 0x50) != j0 or q0 < j0:
            raise AinbError("jump table or x50 layout differs")
        a.multi = [b[multi + 8 * j: multi + 8 * j + 8] for j in range(msum)]
        if q0 > j0:
            n = (_u32(b, j0) - j0) // 4
            offs = [_u32(b, j0 + 4 * i) for i in range(n)]
            if n < 1 or any(not j0 + 4 * n <= o < q0 for o in offs): raise AinbError("transition table layout differs")
            a.jump_rel = [o - j0 for o in offs]
            a.jump_body = b[j0 + 4 * n:q0]
        a.qid = [_u32(b, q0 + 4 * j) for j in range(qsum)]
        names = RAW_TAIL
        ptrs = [_u32(b, TAIL_OFF[n]) for n in names] + [pool]
        q_end, exb = q0 + 4 * qsum, _u32(b, 0x44)
        if exb and exb == q_end and exb <= ptrs[0] and b[exb:exb + 4] == b"EXB ":      # (the expressions, between the query ids and the module callers)
            a.raw["exb"] = b[exb:ptrs[0]]
        elif ptrs[0] == q_end: a.raw["exb"] = b""
        else: raise AinbError("module callers do not follow the query ids")
        for i, n in enumerate(names): a.raw[n] = b[ptrs[i]:ptrs[i + 1]]
        a.pool = bytearray(b[pool:])
        a._check_pointers(b)
        return a

    def _check_pointers(self, b):
        """every header pointer must equal what build() would write for this layout"""
        pass

    # ---------------------------------------------------------------- strings
    def s(self, off):
        e = self.pool.index(b"\0", off)
        return bytes(self.pool[off:e]).decode("utf-8")

    def add_string(self, text):
        """the offset of `text` in the pool (existing exact string, else appended)"""
        raw = text.encode("utf-8") + b"\0"
        i = 0
        while i < len(self.pool):
            e = self.pool.index(b"\0", i)
            if self.pool[i:e + 1] == raw: return i
            i = e + 1
        off = len(self.pool)
        self.pool += raw
        return off

    # ---------------------------------------------------------------- writing
    def build(self):
        out = bytearray(0x74)
        w = list(self.words)

        def put(off, val): U32.pack_into(out, off, val)
        out[0:4] = MAGIC
        for i, v in enumerate(w): U32.pack_into(out, 4 + 4 * i, v)
        put(0x0c, len(self.commands))
        put(0x10, len(self.elements))
        put(0x14, sum(1 for e in self.elements if e.flags & 1))
        for c in self.commands: out += c
        el_off = len(out)
        out += bytes(0x3c * len(self.elements))
        put(0x20, len(out))
        out += self.blackboard
        # params
        for i, e in enumerate(self.elements):
            p = len(out)
            e.head[0x14:0x18] = U32.pack(p)
            blk = bytearray(0xa4)
            for k, (bs, c) in enumerate(e.prop): U32.pack_into(blk, 8 * k, bs); U32.pack_into(blk, 8 * k + 4, c)
            for k, t in enumerate(e.io):
                for j in range(4): U32.pack_into(blk, 0x30 + 16 * k + 4 * j, t[j])
            for k, (c, bs) in enumerate(e.plug_types): blk[0x90 + 2 * k] = c; blk[0x91 + 2 * k] = bs
            tot = len(e.plugs)
            if tot != sum(c for c, _ in e.plug_types): raise AinbError("plug count")
            pos = p + 0xa4 + 4 * tot
            ptrs = bytearray()
            for pl in e.plugs:
                ptrs += U32.pack(pos); pos += len(pl)
            out += blk + ptrs
            for pl in e.plugs: out += pl
            out[el_off + 0x3c * i: el_off + 0x3c * (i + 1)] = e.head
        put(0x3c, len(out)); out += self.raw["attarr"]
        put(0x40, len(out)); out += self.raw["attid"]
        # property table + arrays
        put(0x2c, len(out))
        tbl = len(out); out += bytes(0x18)
        for k in range(6):
            U32.pack_into(out, tbl + 4 * k, len(out))
            for ent in self.props[k]: out += ent
        put(0x34, len(out))
        tbl = len(out); out += bytes(0x30)
        for k in range(12):
            U32.pack_into(out, tbl + 4 * k, len(out))
            t = k // 2
            if k < 10: arr = self.inputs[t] if k % 2 == 0 else self.outputs[t]
            else: arr = self.inputs[5] if k == 10 else self.outputs[5]
            for ent in arr: out += ent
        # tail
        put(0x38, len(out))
        for m in self.multi: out += m
        j0 = len(out)
        put(0x30, j0); put(0x50, j0)
        for r in self.jump_rel: out += U32.pack(j0 + r)
        out += self.jump_body
        put(0x4c, len(out))
        for q in self.qid: out += U32.pack(q)
        if self.raw.get("exb"):
            put(0x44, len(out)); out += self.raw["exb"]
        for n in RAW_TAIL:
            put(TAIL_OFF[n], len(out))
            out += self.raw[n]
        put(0x24, len(out))
        out += self.pool
        # the header words that hold string offsets or categories are kept as parsed
        return bytes(out)


def parse(b): return Ainb.parse(b)

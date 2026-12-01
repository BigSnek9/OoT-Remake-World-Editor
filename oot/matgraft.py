r"""A model dressed in another model's materials, under its own name: how the makers made Dark Link's model (Player_Adult_Dark) from the adult
player's, done again for another body (young Link: oot/youngdark.py). Files only; SEEN IN THE GAME: not yet.

WHAT THE MAKERS DID [files: Player_Adult vs Player_Adult_Dark, same 327 bones, shapes and pictures]. The dark model is the adult player's
model with 20 of its 23 materials swapped for a "dark" setup: shader options `ns_overwrite_surface_graph` 1741618860 and
`ns_overwrite_vertex_data_graph` 3326775871, emission 1000, samplers `_a0 _n0 _mt0 (_ao0) _ec0`, the part's own colour, normal and AO pictures
plus two shared ones (`Body_Player_Adult_Dark_Mtl`, a picture the romfs does not have, and `Mt_Player_Adult_Dark_Emc`, a sphere look-up: bright
rim, dark middle, read by view direction, so it fits any body). The eyes get red pictures (`Eye_Player_Adult_Dark_*`). The eye shadow is kept.
The sword and shield copies also got new dark colour pictures; the body did not.

THE GAME CANNOT MAKE NEW SHADERS. Each material picks a compiled program from Shader/Model...bfsha by its options AND by the skin count of the
shape drawing it (`gsys_weight`, a dynamic option: oot/gameshaders.py `_Fsha.dynamic_of`). The archive holds 153 programs with the dark graph, in 11
option sets, each only at the skin counts the makers' four dark models use [files]:
    no AO (Angin, Boots_Far, Boots_Metal, Glove_Metal, Leather_Upper_Metal)  3 5 8      | AO (Vest, Inner, Glove, Boots, Angin_Acs, Leater_Upper)  4 7 8
    alpha mask (Angin_Acs_AlphaMask)                                         6          | hair, eyebrow (alpha, back-face normals)                 4 5
    eyelashes 4 | face 4 | face soft edge, teeth 2 4 | feather 2 | hand 3 | sword and sheath (Master) 1 | shield (Hylian) 2
So another body's part takes the dark set of its kind AT ITS SKIN COUNT, or its skin count is moved to one the archive has where that is exact
(a 3-weight shape stores 3 weights summing to 255 and a filler byte 255: as 4 weights with that byte 0 it is the same skin [files]). Where neither
is exact, `reweigh` keeps a vertex's largest weights (say so in the plan: it changes the skin a little). The plan is the caller's; this module
writes it.

HOW IT IS WRITTEN. The model keeps its shapes, skeleton, buffers and material names (material animations and the game find parts by name). Each
re-dressed material record (FMAT, 0xB0) keeps its first 16 bytes (magic, flags, name) and its index; every other field is taken from the source
material: its pointers point at copies of what the source's point at, copied block by block (a block runs from one pointer target of the source to
the next, so arrays and tables come whole without knowing every layout), pointers inside rebased through the source's relocation table. The
texture name list is new (the caller's pictures, in the source's sampler order). Strings go into the file's own string pool when it already has
that text, else after its last string (the pool's count raised) while the room before the data block lasts, else into the new room.
The new room (a multiple of 0x1000) goes just before the data block: the block, the memory pool record and the relocation table move up, and
every pointer, place and size the table and header give past that point moves with them (as oot/bfresgrow.py moves what follows the block).
The new pointers are added to the table's first section (whose size grows to cover the room). The FRES name (`<project>.<fmdb>`, header
+0x10 and +0x20), the model's name (FMDL +0x08) and its key in the model dictionary are renamed: the dictionary is rebuilt as the game's
tools build one (`_dict`, checked against the game's own files in `check_dicts`).

FMAT FIELDS (Switch BFRES v10, +0x00 .. +0xAF): +0x08 name, +0x10 shader info, +0x18 texture slots (run time), +0x20 texture names,
+0x28 sampler slots, +0x30 sampler values, +0x38 sampler dictionary, +0x40 render info values, +0x48 render info counts, +0x50 render info
offsets, +0x58 shader parameter values, +0x60 parameter offsets, +0x70/+0x78 user data, +0x80 volatile flags, +0x88 user pointer,
+0x90/+0x98 sampler / texture slot arrays; +0xA0 u16 index, +0xA2 u8 samplers, +0xA3 u8 textures, +0xA6 u16 user data, +0xA8 u16 render info
size, +0xAA u16 parameter block size."""
import struct

import numpy as np

from . import bfres


class GraftError(ValueError):
    pass


def _q(d, o): return struct.unpack_from("<Q", d, o)[0]


def _relocs(d):
    """(table place, [sections {pos, size, first, count, at}], [entries (pos, structs, ptrs, pad)]) of the file's relocation table"""
    rlt = struct.unpack_from("<I", d, 0x18)[0]
    if bytes(d[rlt:rlt + 4]) != b"_RLT": raise GraftError("no relocation table")
    nsec = struct.unpack_from("<I", d, rlt + 8)[0]
    secs, n_ent = [], 0
    for k in range(nsec):
        o = rlt + 0x10 + k * 0x18
        _p, pos, size, first, cnt = struct.unpack_from("<QIIII", d, o)
        secs.append({"pos": pos, "size": size, "first": first, "count": cnt, "at": o})
        n_ent = max(n_ent, first + cnt)
    at = rlt + 0x10 + nsec * 0x18
    ents = [struct.unpack_from("<IHBB", d, at + 8 * e) for e in range(n_ent)]
    return rlt, secs, ents


def pointer_slots(d):
    """every place in the file that holds a pointer, from its relocation table"""
    out = set()
    for pos, structs, ptrs, pad in _relocs(d)[2]:
        for _s in range(structs):
            for j in range(ptrs): out.add(pos + 8 * j)
            pos += (ptrs + pad) * 8
    return out


def _pool(d):
    """(place of "_STR", its string count, [(place, text)] in order, end of the last string)"""
    s = struct.unpack_from("<I", d, 0x10)[0]
    s = bytes(d).rfind(b"_STR", 0, s)
    if s < 0: raise GraftError("no string pool")
    n = struct.unpack_from("<I", d, s + 0x10)[0]
    out, p = [], s + 0x18
    for _i in range(n):
        ln = struct.unpack_from("<H", d, p)[0]
        out.append((p, bytes(d[p + 2:p + 2 + ln]).decode("utf-8")))
        p += 2 + ln + 1
        p += p & 1
    return s, n, out, p


# ---------- the game's dictionaries (ResDic: a radix tree over the keys' bits) ----------
def _bit(key, b):
    """bit b of a key, counted from its last byte's lowest bit (the game's order)"""
    i = b >> 3
    return (key[-1 - i] >> (b & 7)) & 1 if i < len(key) else 0


def _first_diff(a, b):
    for i in range(max(len(a), len(b)) * 8):
        if _bit(a, i) != _bit(b, i): return i
    return -1


def _dict(keys):
    """[(ref bit, left, right)] for the root and each key, as the game's tools write a dictionary of these keys (in this order): a radix
    tree; the root's ref is -1 (0xFFFFFFFF) and its left is the top; each node tests one bit; an edge to a node whose ref is not larger
    than its parent's ends the search there"""
    ks = [k.encode("utf-8") for k in keys]
    ref, kid, key = [-1], [[0, 0]], [b""]

    def search(k):
        prev, cur = 0, kid[0][0]
        while ref[prev] < ref[cur]:
            prev, cur = cur, kid[cur][_bit(k, ref[cur])]
        return cur

    for k in ks:
        bit = _first_diff(k, key[search(k)])
        if bit < 0: raise GraftError(f"the key {k!r} twice")
        prev, cur = 0, kid[0][0]
        while ref[prev] < ref[cur] and ref[cur] < bit:
            prev, cur = cur, kid[cur][_bit(k, ref[cur])]
        new = len(ref)
        ref.append(bit)
        key.append(k)
        side = _bit(k, bit)
        kid.append([0, 0])
        kid[new][side], kid[new][1 - side] = new, cur
        kid[prev][_bit(k, ref[prev]) if ref[prev] >= 0 else 0] = new
    return [(r & 0xFFFFFFFF, l, rr) for r, (l, rr) in zip(ref, kid)]


def read_dict(d, at):
    """[(ref, left, right, key)] of the dictionary at `at`, the root first"""
    n = struct.unpack_from("<i", d, at + 4)[0]
    out = []
    for e in range(n + 1):
        ref, l, r, name = struct.unpack_from("<IHHQ", d, at + 8 + 16 * e)
        out.append((ref, l, r, bfres._str(d, name) if name else ""))
    return out


def check_dicts(d):
    """(dictionaries checked, ones `_dict` does not rebuild exactly) over every material sampler dictionary of a file: the proof of `_dict`"""
    mdl = _q(d, 0x28)
    mats, n = _q(d, mdl + 0x38), struct.unpack_from("<H", d, mdl + 0x6C)[0]
    seen, bad = 0, []
    for k in range(n):
        at = _q(d, mats + k * 0xB0 + 0x38)
        if not at: continue
        got = read_dict(d, at)
        want = _dict([x[3] for x in got[1:]])
        seen += 1
        if [(x[0], x[1], x[2]) for x in got] != want: bad.append((k, got, want))
    return seen, bad


# ---------- the shader assign: one per model, shared by every material ----------
# [files: 314 game models, every 25th of the romfs; program: fn 0x42d470] A model lists ONE shader assign (FMDL +0x48, its count u16 +0x6E is 1)
# and every material's shader info (FMAT +0x10) points at it. On disk its dictionaries' keys are 64-bit name hashes; the game names the
# listed assign's keys when it loads the model, and the per-material setup (0x42d470) then walks its parameter dictionary (+0x28) by name
# ("gsys_material_id") and reads the key it ends on as a string. A material pointing at any other assign crashes the game there (2026-11-26:
# the young Dark Link, its materials on copies of their sources' assigns: a read of a hash as a pointer).
# Every model's assign has the same names (+0x00 "Model", +0x08 "model"), render info list (+0x10, its dictionary +0x18), parameter list
# (+0x20, +0x28) and counts (+0x48: 35, 129, 0x390). What differs is three dictionaries: vertex attributes (+0x30), samplers (+0x38) and
# options (+0x40). Each holds what the model's materials use, in order of first use, material by material, each material in its own order;
# the options the on/off ones first, then the rest (each part in first use) [files: 8 models checked entry by entry].
# A material's shader info names its entries by index into them: +0x10 (u8 each, +0x44 many) vertex attributes, +0x20 (u8, +0x45) samplers,
# +0x38 (s16, +0x48 many, of which the first +0x46 are the on/off options) options. An index list that is every entry of its dictionary in
# order is left out (a null pointer, not in the relocation table) and only then [files: 2,511 of 2,511 lists].
# EACH LISTED INDEX BLOCK IS FORWARD AND INVERSE [files, 2026-11-27: the same 314 models, 837 materials; `index_block` writes it]: the
# material's list (its +0x44 / +0x45 / +0x48 entries), then straight after it an inverse table of the dictionary's size (for each key of the
# assign's dictionary, its place in the material's list, or none: 0xFF for the u8 lists, -1 for the s16 one), then zeros to the next 8 bytes:
# 442 of 442 attribute blocks, 535 of 535 sampler blocks, 664 of 664 option blocks (each 8-aligned, the next block right after the zeros).
# No two materials share a block (1,641 of 1,641). So a block's length follows the ASSIGN's dictionary size: when the rebuilt dictionaries
# differ in size from the ones a block was made for, the block is written anew, repointed (`_unify`). (2026-11-27: the young Dark Link, his
# blocks renumbered in place with their inverse tables stale and of the old length: the game walked an option's inverse past its end into
# other bytes and crashed (dressed Mt_Skin alone) or drew none of the re-dressed body (all dressed) [seen in the game; the fix: not yet])
# What else in the shader info: +0x08, +0x18, +0x30 arrays of 8-byte pointers, one per material entry (attributes; samplers; the options
# past the on/off ones: 836, 829, 837 of 837, null where the count is 0: 1, 8, 0), +0x28 the on/off values as bits, ceil(+0x46 / 64)
# 8-byte words with no bit past +0x46 (837 of 837: sized by the material's own count, so in its own order, as bfres.shader_options reads them); +0x40..+0x43 and +0x4A..+0x4F zero (837 of 837). None of these depend on
# the assign's dictionaries, and `dress` copies them whole with the material's own order.
# Dictionaries: the attribute and sampler ones are keyed by pool strings (the root by ""); the option one stores hashes (the root 0) but
# its tree is built over the option NAMES, as `_dict` builds any [files: 725 of 725 dictionaries rebuilt exactly; names from
# Shader/ExternalBinaryString (bfres.hash_names) and OPTION_NAMES].
# (option hashes the game's name file does not name. 0xffe71cc79d99f6b0, in Player_Child's and Player_Adult's option dictionaries (49 of the
# 314 models): of 39,328 names (every option of the shader archive and every word in it), only "ns_texture0_texcoord" rebuilds both trees
# exactly [files])
OPTION_NAMES = {0xffe71cc79d99f6b0: "ns_texture0_texcoord"}


def option_names(game):
    """{option hash: option name}: the game's own (bfres.hash_names) and OPTION_NAMES"""
    from . import bfres as _b
    return {**_b.hash_names(game), **OPTION_NAMES}


def _keys(d, at, texts):
    """the keys of the dictionary at `at`, in order: pool strings (texts) or the 64-bit values stored there"""
    n = struct.unpack_from("<i", d, at + 4)[0]
    ks = [_q(d, at + 8 + 16 * e + 8) for e in range(1, n + 1)]
    return [bfres._str(d, k) for k in ks] if texts else ks


def uses(d, m):
    """what the material at m uses of its shader assign, by name: (vertex attributes, samplers, on/off option hashes, other option hashes),
    each in the material's own order"""
    si = _q(d, m + 0x10)
    a = _q(d, si)
    out = []
    for dic, arr, cnt, fmt, texts in ((0x30, 0x10, 0x44, "B", True), (0x38, 0x20, 0x45, "B", True), (0x40, 0x38, 0x48, "h", False)):
        keys = _keys(d, _q(d, a + dic), texts) if _q(d, a + dic) else []
        n = struct.unpack_from("<H", d, si + cnt)[0] if fmt == "h" else d[si + cnt]
        idx = struct.unpack_from("<%d%s" % (n, fmt), d, _q(d, si + arr)) if _q(d, si + arr) else range(n)
        if any(not 0 <= i < len(keys) for i in idx): raise GraftError(f"material at {m:#x}: an index past its shader assign's list")
        out.append([keys[i] for i in idx])
    nb = struct.unpack_from("<H", d, si + 0x46)[0]
    return out[0], out[1], out[2][:nb], out[2][nb:]


def _assign_sizes(d, a):
    """(attributes, samplers, options): the sizes of the shader assign's three dictionaries at a"""
    return tuple(struct.unpack_from("<i", d, _q(d, a + off) + 4)[0] if _q(d, a + off) else 0 for off in (0x30, 0x38, 0x40))


def index_block(ix, size, es):
    """a material's index block as the makers write it (see the notes above `option_names`): its forward list `ix` (its entries' places in
    a dictionary of `size` keys), then the inverse table (for each key, its place in ix, or none: 0xFF / -1), zeros to the next 8 bytes.
    es: 1 (u8: vertex attributes, samplers) or 2 (s16: options)"""
    inv = [-1] * size
    for pos, e in enumerate(ix): inv[e] = pos
    fmt = "B" if es == 1 else "h"
    raw = struct.pack("<%d%s" % (len(ix) + size, fmt), *ix, *[0xFF if (v < 0 and es == 1) else v for v in inv])
    return raw + b"\0" * (-len(raw) % 8)


def _assign_fixed(d, a):
    """what every model's shader assign has the same: its names, render info and parameter lists with their dictionaries, its counts"""
    ri, pa = struct.unpack_from("<HH", d, a + 0x48)

    def nodes(at): return bytes(d[at:at + 8 + 16 * (struct.unpack_from("<i", d, at + 4)[0] + 1)])
    return (bfres._str(d, _q(d, a)), bfres._str(d, _q(d, a + 8)), bytes(d[_q(d, a + 0x10):_q(d, a + 0x10) + 16 * ri]), nodes(_q(d, a + 0x18)),
            bytes(d[_q(d, a + 0x20):_q(d, a + 0x20) + 24 * pa]), nodes(_q(d, a + 0x28)), bytes(d[a + 0x48:a + 0x50]))


def _unlisted(ents, drop):
    """relocation entries without the pointers at `drop` (an entry holding one is split into runs of the pointers it keeps)"""
    out, gone = [], set()
    for pos, structs, ptrs, pad in ents:
        span = structs * (ptrs + pad) * 8
        if not any(pos <= p < pos + span for p in drop):
            out.append((pos, structs, ptrs, pad))
            continue
        for s in range(structs):
            base, run = pos + s * (ptrs + pad) * 8, []
            for j in range(ptrs + 1):
                p = base + 8 * j
                if j < ptrs and p not in drop:
                    run.append(p)
                    continue
                if j < ptrs: gone.add(p)
                if run: out.append((run[0], 1, len(run), 0))
                run = []
    if gone != set(drop): raise GraftError("a pointer to leave out is not in the table")
    return out


# ---------- the writer ----------
class Graft:
    """A model file being re-dressed: `dress` materials from source files, `reweigh` / `widen` shapes, `rename`, then `bytes()`."""

    def __init__(self, d, room=0x20000, names=None):
        """names: {option hash: option name} (`option_names(game)`), needed when a material is dressed (the shader assign is rebuilt)"""
        d = bytearray(d)
        if d[:4] != b"FRES": raise GraftError("not a BFRES")
        bi = _q(d, 0xB0)
        # (a file with no data block, a skeleton file (Model/<set>.Skeleton.bfres.zs: header +0xB0 is 0), takes its room before the
        # relocation table instead, and its new strings run on from the pool's last into it, counted)
        self.has_data = bool(bi)
        self.data_at = _q(d, bi + 8) if bi else struct.unpack_from("<I", d, 0x18)[0]
        if self.data_at % (0x1000 if bi else 8): raise GraftError("data block not on 0x1000")
        room = (room + 0xFFF) // 0x1000 * 0x1000
        if not bi and not room: room = 0x1000
        self.d = self._open(d, room)
        self.room, self.room_end, self.used = self.data_at, self.data_at + room, self.data_at
        self.new_ptrs = []
        s, n, strs, end = _pool(self.d)
        self.pool_at, self.pool_n, self.gap, self.gap_end = s, n, end, self.data_at if bi else self.room_end
        self.strings = {}
        for p, t in strs: self.strings.setdefault(t, p)
        self.src_memo = {}
        self.mine = pointer_slots(self.d)
        self.names = names
        self.dropped = set()
        mdl = _q(self.d, 0x28)
        self.assign = _q(self.d, mdl + 0x48) if self.has_data else 0
        n = struct.unpack_from("<H", self.d, mdl + 0x6C)[0] if self.assign else 0
        self.own = [uses(self.d, _q(self.d, mdl + 0x38) + k * 0xB0) for k in range(n)]     # (what each material uses, before any is dressed)
        self.uses = {}
        self.sizes = {k: _assign_sizes(self.d, self.assign) for k in range(n)}      # (the dictionary sizes each material's index blocks were made for)

    def _open(self, d, n):
        """the file with n zero bytes before its data block, everything after moved up"""
        at = self.data_at
        rlt, secs, ents = _relocs(d)
        out = bytearray(d[:at]) + bytearray(n) + bytearray(d[at:])
        for pos in sorted(pointer_slots(d)):
            p = pos + n if pos >= at else pos
            v = _q(out, p)
            if v >= at: struct.pack_into("<Q", out, p, v + n)
        if self.has_data: struct.pack_into("<Q", out, _q(out, 0xB0) + 8, at + n)      # (the data block's place)
        rlt2 = rlt + n
        struct.pack_into("<I", out, 0x18, rlt2)
        struct.pack_into("<I", out, rlt2 + 4, rlt2)
        for k, s in enumerate(secs):
            o = s["at"] + n
            if s["pos"] >= at: struct.pack_into("<I", out, o + 8, s["pos"] + n)
        e_at = rlt2 + 0x10 + len(secs) * 0x18
        for e, (pos, structs, ptrs, pad) in enumerate(ents):
            if pos >= at: struct.pack_into("<I", out, e_at + 8 * e, pos + n)
        s = bytes(out).rfind(b"_STR", 0, struct.unpack_from("<I", out, 0x10)[0])
        struct.pack_into("<Q", out, s + 8, _q(out, s + 8) + n)      # (the string block's size reaches to what follows the data block)
        struct.pack_into("<I", out, 0x1C, len(out))
        return out

    # (room)
    def alloc(self, size, align=8):
        if not self.has_data: raise GraftError("a file with no data block takes new strings only")
        self.used = (self.used + align - 1) // align * align
        at = self.used
        self.used += size
        if self.used > self.room_end: raise GraftError("out of room: open the file with more")
        return at

    def put(self, data, align=8):
        at = self.alloc(len(data), align)
        self.d[at:at + len(data)] = data
        return at

    def ptr(self, at, value):
        """a pointer the game relocates: written and added to the table"""
        struct.pack_into("<Q", self.d, at, value)
        self.new_ptrs.append(at)

    def string(self, text):
        """the place of a pool string with this text (an existing one, or a new one)"""
        if text in self.strings: return self.strings[text]
        raw = text.encode("utf-8")
        size = 2 + len(raw) + 1
        size += size & 1
        if self.gap + size <= self.gap_end:
            at = self.gap
            self.gap += size
            self.pool_n += 1
            struct.pack_into("<I", self.d, self.pool_at + 0x10, self.pool_n)
        else:
            at = self.alloc(size, 2)
        struct.pack_into("<H", self.d, at, len(raw))
        self.d[at + 2:at + 2 + len(raw)] = raw
        self.d[at + 2 + len(raw)] = 0
        self.strings[text] = at
        return at

    # (copying from a source file)
    def _source(self, src):
        key = id(src)
        if key not in self.src_memo:
            slots = pointer_slots(src)
            targets = sorted({_q(src, p) for p in slots} - {0})
            s, _n, strs, _e = _pool(src)
            sbytes = bytes(src)
            data_at = _q(src, _q(src, 0xB0) + 8)
            self.src_memo[key] = {"slots": slots, "targets": targets, "strings": {p: t for p, t in strs}, "copied": {}, "data_at": data_at,
                                  "bytes": sbytes, "pool": s, "src": src}
        return self.src_memo[key]

    def copy(self, src, t):
        """the place in this file of a copy of the source's block at t (and of everything it points at)"""
        S = self._source(src)
        if t in S["copied"]: return S["copied"][t]
        if t in S["strings"]:
            at = self.string(S["strings"][t])
            S["copied"][t] = at
            return at
        if t >= S["data_at"]: raise GraftError(f"a material points into the data block ({t:#x})")
        import bisect
        i = bisect.bisect_right(S["targets"], t)
        end = S["targets"][i] if i < len(S["targets"]) else S["data_at"]
        if t < S["pool"]: end = min(end, S["pool"])
        block = S["bytes"][t:end]
        at = self.put(block, 8)
        S["copied"][t] = at
        for p in range(t, end, 8):
            if p in S["slots"]:
                v = _q(src, p)
                self.ptr(at + p - t, self.copy(src, v) if v else 0)
        return at

    def materials(self):
        mdl = _q(self.d, 0x28)
        return _q(self.d, mdl + 0x38), struct.unpack_from("<H", self.d, mdl + 0x6C)[0], bfres.material_names(self.d)

    def dress(self, k, src, src_k, textures):
        """material k of this file takes material src_k of `src` (its shader setup, samplers, render info and values), with these pictures
        (one name per source sampler, in its order)"""
        mats, n, _names = self.materials()
        if not 0 <= k < n: raise GraftError(f"no material {k}")
        smdl = _q(src, 0x28)
        sm = _q(src, smdl + 0x38) + src_k * 0xB0
        m = mats + k * 0xB0
        S = self._source(src)
        # (what the game's files share between materials, shared here too: a sampler dictionary (+0x38) among materials with the same
        # samplers [files: every material of Player_Adult_Dark, Player_Child, Weapon_Sword_Master]. The rest is each material's own: the
        # run-time slots (+0x18, +0x28, +0x80 ...) are filled per material at load. The shader assign is not copied: every material uses
        # the model's own one (FMDL +0x48), which `bytes` rebuilds to hold what each uses (see `_unify`))
        sa = _q(src, _q(src, sm + 0x10))
        if _assign_fixed(src, sa) != _assign_fixed(self.d, self.assign): raise GraftError("the source's shader assign is not this model's kind")
        shared = S.setdefault("shared", set())
        shared.update({sa, _q(src, sm + 0x38)})
        S["copied"] = {a: v for a, v in S["copied"].items() if a in shared}
        S["copied"][sa] = self.assign
        self.uses[k] = uses(src, sm)
        self.sizes[k] = _assign_sizes(src, sa)
        mine = self.mine
        if src[sm + 0xA3] != len(textures): raise GraftError(f"{len(textures)} pictures for {src[sm + 0xA3]} samplers")
        for off in range(0x10, 0xA0, 8):
            if off == 0x20: continue
            if (sm + off) in S["slots"]:
                if (m + off) not in mine: raise GraftError(f"field {off:#x} is a pointer in the source only")
                v = _q(src, sm + off)
                struct.pack_into("<Q", self.d, m + off, self.copy(src, v) if v else 0)
            else:
                if (m + off) in mine and _q(src, sm + off): raise GraftError(f"field {off:#x} is a pointer here only")
                if (m + off) in mine: raise GraftError(f"field {off:#x}: a listed pointer would be null")
                self.d[m + off:m + off + 8] = src[sm + off:sm + off + 8]
        self.d[m + 0xA2:m + 0xB0] = src[sm + 0xA2:sm + 0xB0]
        arr = self.alloc(8 * len(textures))
        for i, t in enumerate(textures): self.ptr(arr + 8 * i, self.string(t))
        struct.pack_into("<Q", self.d, m + 0x20, arr)

    # (shapes)
    def _shape(self, s):
        mdl = _q(self.d, 0x28)
        so = _q(self.d, mdl + 0x28) + s * 0x60
        if bytes(self.d[so:so + 4]) != b"FSHP": raise GraftError(f"no shape {s}")
        vbi = struct.unpack_from("<H", self.d, so + 0x56)[0]
        v = _q(self.d, mdl + 0x20) + vbi * 0x58
        data_at = _q(self.d, _q(self.d, 0xB0) + 8)
        nb, nv = self.d[v + 0x4D], struct.unpack_from("<I", self.d, v + 0x50)[0]
        sizes, strides, off = _q(self.d, v + 0x30), _q(self.d, v + 0x38), struct.unpack_from("<I", self.d, v + 0x48)[0]
        starts, a = [], data_at + off
        for b in range(nb):
            starts.append(a)
            sz = struct.unpack_from("<I", self.d, sizes + b * 0x10)[0]
            a += sz + (-sz % 8)
        attrs = {}
        at = _q(self.d, v + 8)
        for i in range(self.d[v + 0x4C]):
            ao = at + i * 0x10
            fmt, o, b = struct.unpack_from("<IHH", self.d, ao + 8)
            attrs[bfres._str(self.d, _q(self.d, ao))] = (starts[b] + o, fmt, struct.unpack_from("<I", self.d, strides + b * 0x10)[0])
        return so, nv, attrs

    _WIDTH = {0x0B01: 4, 0x0901: 2, 0x0201: 1, 0x0B03: 4, 0x0903: 2, 0x0203: 1, 0x1503: 4, 0x1303: 2, 0x0D03: 2}
    _ISIZE = {0x0B03: 1, 0x0903: 1, 0x0203: 1, 0x1503: 2, 0x1303: 2, 0x0D03: 2}

    def _slots(self, attrs, kind):
        out = []
        for nm in (f"_{kind}0", f"_{kind}1"):
            if nm in attrs:
                at, fmt, stride = attrs[nm]
                if fmt not in self._WIDTH: raise GraftError(f"{nm}: format {fmt:#x} not known")
                out += [(at, stride, j, fmt) for j in range(self._WIDTH[fmt])]
        return out

    def widen(self, s, to):
        """shape s drawn with `to` weights instead of its own fewer, where that is exact: the slots past its own hold filler, set to weight 0"""
        so, nv, attrs = self._shape(s)
        have = self.d[so + 0x5A]
        ws = self._slots(attrs, "w")
        if not have < to <= len(ws): raise GraftError(f"shape {s}: {have} weights to {to} with {len(ws)} slots")
        for at, stride, j, fmt in ws[have:to]:
            if fmt not in (0x0B01, 0x0901, 0x0201): raise GraftError("weights not unorm8")
            if any(self.d[at + i * stride + j] not in (0, 255) for i in range(nv)): raise GraftError(f"shape {s}: a slot past its weights holds a weight")
            for i in range(nv): self.d[at + i * stride + j] = 0
        self.d[so + 0x5A] = to

    def reweigh(self, s, to):
        """shape s with at most `to` weights a vertex: its largest kept, rescaled to 255 (changes the skin where a vertex had more: returns
        (vertices changed, largest weight share dropped))"""
        so, nv, attrs = self._shape(s)
        have = self.d[so + 0x5A]
        ws, ix = self._slots(attrs, "w")[:have], self._slots(attrs, "i")[:have]
        if to >= have or len(ix) < have: raise GraftError(f"shape {s}: {have} weights to {to}")
        W = np.array([[self.d[a + i * st + j] for (a, st, j, _f) in ws] for i in range(nv)], np.int64)
        I = np.array([[int.from_bytes(self.d[a + i * st + j * self._ISIZE[f]: a + i * st + (j + 1) * self._ISIZE[f]], "little") for (a, st, j, f) in ix]
                      for i in range(nv)], np.int64)
        order = np.argsort(-W, axis=1, kind="stable")
        W, I = np.take_along_axis(W, order, 1), np.take_along_axis(I, order, 1)
        tot = np.maximum(W.sum(1, keepdims=True), 1)
        drop = W[:, to:].sum(1) / tot[:, 0]
        keep = W[:, :to].astype(np.float64)
        q = np.floor(keep / np.maximum(keep.sum(1, keepdims=True), 1) * 255 + 0.5).astype(np.int64)
        q[:, 0] += 255 - q.sum(1)
        W2 = np.concatenate([q, np.zeros((nv, have - to), np.int64)], 1)
        I2 = np.concatenate([I[:, :to], np.zeros((nv, have - to), np.int64)], 1)
        for i in range(nv):
            for c, (a, st, j, f) in enumerate(ws): self.d[a + i * st + j] = int(W2[i, c])
            for c, (a, st, j, f) in enumerate(ix):
                sz = self._ISIZE[f]
                self.d[a + i * st + j * sz:a + i * st + (j + 1) * sz] = int(I2[i, c]).to_bytes(sz, "little")
        self.d[so + 0x5A] = to
        return int((drop > 0).sum()), float(drop.max()) if nv else 0.0

    # (names)
    def rename(self, project, fmdb):
        """the file's own name `<project>.<fmdb>` (as every game model file is named) and its model's name fmdb"""
        full = self.string(f"{project}.{fmdb}")
        struct.pack_into("<I", self.d, 0x10, full + 2)
        self.ptr(0x20, full)
        self.new_ptrs.remove(0x20)          # (already a listed pointer)
        mdl = _q(self.d, 0x28)
        name = self.string(fmdb)
        struct.pack_into("<Q", self.d, mdl + 8, name)
        md = _q(self.d, 0x30)               # (the model dictionary)
        n = struct.unpack_from("<i", self.d, md + 4)[0]
        if n != 1: raise GraftError("more than one model")
        nodes = _dict([fmdb])
        for e, (ref, l, r) in enumerate(nodes):
            struct.pack_into("<IHH", self.d, md + 8 + 16 * e, ref, l, r)
        struct.pack_into("<Q", self.d, md + 8 + 16 + 8, name)

    # (the shader assign)
    def _text_dict(self, keys):
        nodes = _dict(keys)
        at = self.alloc(8 + 16 * len(nodes))
        struct.pack_into("<Ii", self.d, at, 0, len(keys))
        for e, ((ref, l, r), k) in enumerate(zip(nodes, [""] + keys)):
            struct.pack_into("<IHH", self.d, at + 8 + 16 * e, ref, l, r)
            self.ptr(at + 16 + 16 * e, self.string(k))
        return at

    def _hash_dict(self, hashes):
        missing = [h for h in hashes if h not in (self.names or {})]
        if missing: raise GraftError("option hashes with no name: " + ", ".join(f"{h:#x}" for h in missing))
        nodes = _dict([self.names[h] for h in hashes])
        at = self.alloc(8 + 16 * len(nodes))
        struct.pack_into("<Ii", self.d, at, 0, len(hashes))
        for e, ((ref, l, r), h) in enumerate(zip(nodes, [0] + hashes)):
            struct.pack_into("<IHHQ", self.d, at + 8 + 16 * e, ref, l, r, h)
        return at

    def _unify(self):
        """the model's one shader assign rebuilt to hold what every material uses (in the makers' order), and every material on it with its
        index lists renumbered (see the notes above `option_names`)"""
        d, a = self.d, self.assign
        mats, n, _names = self.materials()
        if struct.unpack_from("<H", d, _q(d, 0x28) + 0x6E)[0] != 1: raise GraftError("a model with more than one shader assign")
        use = [self.uses.get(k, self.own[k]) for k in range(n)]
        lists = ([], [], [], [])
        for u in use:
            for L, xs in zip(lists, u):
                for x in xs:
                    if x not in L: L.append(x)
        attr, samp, onoff, rest = lists
        if set(onoff) & set(rest): raise GraftError("an option both on/off and not")
        opts = onoff + rest
        for off, at in ((0x30, self._text_dict(attr)), (0x38, self._text_dict(samp)), (0x40, self._hash_dict(opts))):
            if (a + off) not in self.mine: raise GraftError(f"the shader assign's {off:#x} is not a listed pointer")
            struct.pack_into("<Q", d, a + off, at)
        want, old = {}, {}       # (index block place -> its bytes, or None for left out; -> the length of the block there now)
        for k in range(n):
            si = _q(d, mats + k * 0xB0 + 0x10)
            struct.pack_into("<Q", d, si, a)        # (a listed pointer: the material's own or a copied shader info's)
            u = use[k]
            for j, (arr, ix, full) in enumerate(((0x10, [attr.index(x) for x in u[0]], attr), (0x20, [samp.index(x) for x in u[1]], samp),
                                                 (0x38, [opts.index(h) for h in u[2] + u[3]], opts))):
                want[si + arr] = None if ix == list(range(len(full))) else index_block(ix, len(full), 2 if arr == 0x38 else 1)
                es = 2 if arr == 0x38 else 1
                ln = es * (len(ix) + self.sizes[k][j])
                old[si + arr] = ln + (-ln % 8) if _q(d, si + arr) else 0
        holders = {}
        for slot in want: holders.setdefault(_q(d, slot), []).append(slot)
        for slot, raw in want.items():
            cur = _q(d, slot)
            if raw is None:
                if cur:
                    struct.pack_into("<Q", d, slot, 0)
                    if slot in self.new_ptrs: self.new_ptrs = [p for p in self.new_ptrs if p != slot]
                    else: self.dropped.add(slot)
            elif cur and old[slot] == len(raw) and all(want[s] == raw for s in holders[cur]):
                d[cur:cur + len(raw)] = raw          # (the block there is this long: written in place)
            else:      # (a block of another length (the dictionaries grew or shrank) or none: a new one in the room, repointed)
                at = self.put(raw, 8)
                if slot in self.mine or slot in self.new_ptrs: struct.pack_into("<Q", d, slot, at)
                else: self.ptr(slot, at)
                if slot in self.dropped: self.dropped.discard(slot)

    def bytes(self):
        """the finished file: the shader assign rebuilt if a material was dressed; the new pointers added to the table's first section, which
        grows to cover the room"""
        if self.uses: self._unify()
        d = self.d
        rlt, secs, ents = _relocs(d)
        news = sorted(set(self.new_ptrs))
        first = secs[0]
        if any(not (first["pos"] <= p < self.room_end) for p in news): raise GraftError("a new pointer outside the first section")
        n_before = first["first"] + first["count"]
        if any(not (first["pos"] <= p < first["pos"] + first["size"]) for p in self.dropped): raise GraftError("a pointer to leave out past the first section")
        before = _unlisted(ents[:n_before], self.dropped) if self.dropped else ents[:n_before]
        after = ents[n_before:]
        if news and before and before[-1][0] >= news[0]: raise GraftError("new pointers before the table's last")
        add = [(p, 1, 1, 0) for p in news]
        grow = len(before) - n_before + len(add)
        allents = before + add + after
        head = bytearray(d[rlt:rlt + 0x10 + len(secs) * 0x18])
        old_end = first["pos"] + first["size"]
        # (a skeleton file as the game's are laid out [files: 12 of 12 checked]: the table straight after the last string, on 8; the first
        # section ends at the last string and the empty sections sit there)
        cut = rlt if self.has_data else self.gap + (-self.gap % 8)
        end = self.used if self.has_data else self.gap
        for k, s in enumerate(secs):
            o = 0x10 + k * 0x18
            if k == 0:
                struct.pack_into("<II", head, o + 16, s["first"], s["count"] + grow)
                struct.pack_into("<I", head, o + 12, max(s["size"], end - s["pos"]) if self.has_data else end - s["pos"])
            else:
                if s["first"] >= n_before: struct.pack_into("<I", head, o + 16, s["first"] + grow)
                if not self.has_data and not s["size"] and s["pos"] == old_end: struct.pack_into("<I", head, o + 8, end)
        out = bytearray(d[:cut]) + head + b"".join(struct.pack("<IHBB", *e) for e in allents)
        struct.pack_into("<I", out, 0x18, cut)
        struct.pack_into("<I", out, cut + 4, cut)
        if not self.has_data: struct.pack_into("<Q", out, self.pool_at + 8, cut - self.pool_at)    # (the string block reaches the table)
        out += b"\0" * (-len(out) % 8)
        struct.pack_into("<I", out, 0x1C, len(out))
        return bytes(out)

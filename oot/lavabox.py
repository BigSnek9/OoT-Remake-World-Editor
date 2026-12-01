"""THE LAVA THAT BURNS: the box the game bakes for each lava sheet (2026-11-24; a reported bug: Link could walk in placed lava unharmed, and the
room did not sound hot as it does in the game).

WHAT THE GAME HAS (files, read 2026-11-24; tests/test_lavabox.py proves each line against the game's own cells):
- The lava sheet `MinusObj_EldinHardLavaPlane_A_01` is NOT lava. Its one surface is 7 / 1 / 0x40000 = Stone / Soft / DisableImpulse (Material_Stone_Soft):
  the solid floor under the lava. Only the seven lava falls carry Material_Lava as a shape (every pack scanned).
- The burn is a LIQUID BOX in the area's baked cell (`.bphsc`), one for each placed sheet: a 72-byte record of the cell's liquid boxes (the reader takes them
  right after the compounds: oot/groupbake.py MEMORY, tasks/atlas/physics.md). The record: u16 0, u16 0; f32 0 (the crater's water falls have 10 here: their
  flow, a guess from where), f32 1; the box's sizes x y z (whole, metres); its Rotate x y z; its place x y z; u32 the material (31 Lava; water 28, the
  Graveyard's poison bogs 43); u32 0; u64 the sheet's own Hash (water and bog boxes: 0); 8 bytes 0.
- THE RULE (21 of the game's 23 sheets: the Fire Temple's 19, Gerudo Training Ground's, the crater's): sizes x and z 10 x the sheet's scale, size y 2, the
  sheet's Rotate (x, z its own; y through its sine and back in 32-bit floats: record), the place its Translate raised 0.7 m. Places bit for bit in all 21;
  5 sizes are a float step or two off 10 x scale (7.5000005 for 0.75): the tool's own arithmetic, which no formula from the sheet gives (tests). Inside Ganon's Castle (2 high 9.106) and Dodongo's Cavern (11.886 x 0.475 x 11.886, turned 1.214)
  were set by hand. Every game sheet has scale y 1.3, so whether the 0.7 and the 2 follow the y scale is not known: they are taken as fixed (both are round
  numbers; 0.7 / 1.3 and 2 / 1.3 are not). Our Lava piece is 1 high (oot/water.py LAVA_BLOCK).
- THE PART: the records back to back, padded to 16 bytes (69 cells), at part 11 + the compounds (part 0's COUNTS [2] + [3]); their count at part 0 +0xCAA0.
  A cell with none has no such part: the parts after it move up one.
- THE CELL: the one under the sheet (oot/movegroup.py cell_for; the game's own boxes all lie in theirs).
- MEMORY: a cell's size table entry grows 312 bytes a box (files: every pair of the game's cells that differ by one box, 7 pairs, 312 each), so each box added
  gets 312 in size_extra.json (oot/build.py), as a compound gets its 320 (oot/groupbake.py).

WHAT THIS DOES, for each set of a level: a sheet the level placed gets its box by the rule; a game sheet the level moved or sized takes its own box along (the
hand-set ones keep their shape); a game sheet the level removed takes its box away. Dodongo's Cavern's sheet has no box in this part (its lava is another of
the cell's records, the 112-byte ones, not read): moved or removed, that lava stays where the game has it. Not seen in the game yet: that Link is burned."""
import math
import struct

import numpy as np

from . import byml
from .groupbake import COUNTS, FIRST_COMPOUND, NPARTS, parts, _assemble, _chunks

TYPE = "MinusObj_EldinHardLavaPlane_A_01"
TYPES = (TYPE, TYPE + "_MkS")       # (the sheet, and its solid copy the build places: oot/solid.py)
LAVA = 31
COUNT = 0xCAA0                      # (part 0: how many liquid boxes)
REC = struct.Struct("<HHff3f3f3fIIQ8s")
UNIT = 10.0                         # (the sheet's side at scale 1)
HEIGHT = 2.0
RAISE = 0.7
BOX_MEMORY = 312


def boxes(d):
    """(the part index the cell's liquid boxes sit in or would, [records as tuples]) of a cell's bytes"""
    st, sz = parts(d)
    cnt = struct.unpack_from("<18I", d, st[0] + COUNTS)
    k = FIRST_COMPOUND + cnt[2] + cnt[3]
    n = struct.unpack_from("<I", d, st[0] + COUNT)[0]
    if not n: return k, []
    if sz[k] != -(-REC.size * n // 16) * 16: raise ValueError("the cell's liquid boxes are not as read")
    return k, [REC.unpack_from(d, st[k] + REC.size * i) for i in range(n)]


def put(d, recs):
    """the cell `d` holding exactly the liquid boxes `recs` (records as tuples), in that order"""
    k, old = boxes(d)
    ch = _chunks(d)
    body = b"".join(REC.pack(*r) for r in recs)
    body += bytes(-len(body) % 16)
    if old and recs: ch[k] = body
    elif old: ch = ch[:k] + ch[k + 1:] + [None]
    elif recs:
        if ch[NPARTS - 1] is not None: raise ValueError("the cell has no room for another part")
        ch = ch[:k] + [body] + ch[k:NPARTS - 1]
    else: return d
    p0 = bytearray(ch[0])
    struct.pack_into("<I", p0, COUNT, len(recs))
    ch[0] = bytes(p0)
    return _assemble(d, ch)


def _f(v, n=3, default=0.0):
    if v is None: return [default] * n
    return [float(x) for x in v]


def _rot(r):
    from .cut import rot
    return rot(r)


def _euler(R):
    y = math.asin(max(-1.0, min(1.0, -float(R[2, 0]))))
    return [math.atan2(float(R[2, 1]), float(R[2, 2])), y, math.atan2(float(R[1, 0]), float(R[0, 0]))]


def record(h, translate, rotate, scale):
    """the game's lava box for a sheet at (translate, rotate, scale) with Hash `h` (the rule above)"""
    t, r, s = _f(translate), _f(rotate), _f(scale, default=1.0)
    p = np.array(t) + _rot(r) @ np.array([0.0, RAISE, 0.0])
    return (0, 0, 0.0, 1.0, UNIT * s[0], HEIGHT, UNIT * s[2], *_turn32(r), *[float(v) for v in p], LAVA, 0, int(h), bytes(8))


def _turn32(r):
    """the box's Rotate as the makers' tool wrote it (files, the 21 game boxes): x and z the sheet's own, bit for bit (the Fire Temple's flipped one keeps its
    +pi); y the sheet's taken through its sine and back in 32-bit floats, as a matrix's -(0 - sin y) gives it: an unturned sheet's box has y -0.0, and five
    turned ones are a float step off the sheet's own (19 of 21 bit for bit here: this C library's 32-bit arcsine can differ from the tool's by a step)"""
    f = np.float32
    return [float(f(r[0])), float(np.arcsin(-(f(0) - np.sin(f(r[1]))))), float(f(r[2]))]


def carried(rec, h, was, now):
    """a game sheet's own box `rec` taken along as its sheet went from `was` to `now` ((translate, rotate, scale) each), with Hash `h`"""
    t0, r0, s0 = (np.array(_f(v, default=d)) for v, d in zip(was, (0.0, 0.0, 1.0)))
    t1, r1, s1 = (np.array(_f(v, default=d)) for v, d in zip(now, (0.0, 0.0, 1.0)))
    R0, R1 = _rot(r0), _rot(r1)
    k = np.divide(s1, s0, out=np.ones(3), where=s0 != 0)
    local = R0.T @ (np.array(rec[10:13]) - t0)
    p = t1 + R1 @ (local * k)
    rb = list(rec[7:10]) if np.allclose(R0, R1) else _euler(R1 @ R0.T @ _rot(rec[7:10]))
    size = [rec[4] * k[0], rec[5] * k[1], rec[6] * k[2]]
    return (rec[0], rec[1], rec[2], rec[3], *size, *rb, *[float(v) for v in p], rec[13], rec[14], int(h), rec[16])


def _place(a):
    return (a.get("Translate"), a.get("Rotate"), a.get("Scale"))


def _same(a, b):
    return all(np.allclose(_f(x, default=d), _f(y, default=d), atol=1e-6) for x, y, d in zip(a, b, (0.0, 0.0, 1.0)))


def cells(b, lay, have=None, memory=None):
    """the set's cells with the lava boxes of its sheets as the level has them (see the module doc). `have`: {cell path: (data, dict id, original size)} other steps
    already wrote; `memory`: a dict given, for each cell that gained boxes, the memory they need beyond the file's bytes ({size table key: bytes}).
    -> ({cell path: (data, dict id, original size)} of the cells changed, [log lines])"""
    p = _plan(b, lay, have)
    if p is None: return {}, []
    names, files, recs, want, log = p
    out = {}
    for rel in names:
        if want[rel] == recs[rel]: continue
        d, did, osz = files[rel]
        out[rel] = (put(d, want[rel]), did, osz)
        grew = len(want[rel]) - len(recs[rel])
        if grew > 0 and memory is not None:
            key = rel[:-3] if rel.endswith(".zs") else rel
            memory[key] = memory.get(key, 0) + BOX_MEMORY * grew
    return out, log


def liquid(b, lay, have=None, near=None):
    """every liquid box (lava, water, poison bog: any material) the set's cells hold once the level is built, as `cells` leaves them: [records as tuples].
    `near` [(x0, x1, z0, z1)]: only the cells under these (and LIQUID_PAD m round them) are read. For the Safe Box fill, which keeps out of them (oot/voxels.py
    _fill): it runs before `cells` writes them"""
    from .movegroup import cell_for, set_cells
    names = set_cells(b.game, lay)
    pick = None
    if near is not None and names:
        pick = set()
        for x0, x1, z0, z1 in near:
            xs = list(np.arange(x0 - LIQUID_PAD, x1 + LIQUID_PAD, 125.0)) + [x1 + LIQUID_PAD]
            zs = list(np.arange(z0 - LIQUID_PAD, z1 + LIQUID_PAD, 125.0)) + [z1 + LIQUID_PAD]
            pick |= {cell_for(names, x, z) for x in xs for z in zs}
    p = _plan(b, lay, have, pick, every=True)
    return [] if p is None else [r for rs in p[3].values() for r in rs]


LIQUID_PAD = 100.0          # (m: a liquid box stands in the cell under its middle: the game's biggest sheet pool is 50 m across)


def _plan(b, lay, have=None, read=None, every=False):
    """(cell paths, {path: (data, dict id, original size)}, {path: its records now}, {path: the records the level wants}, [log lines]) for `cells`, or None
    when there is nothing to do; `every`: the cells' records even where the set has no lava sheet (`liquid`); `read`: only these cells are read (the
    grid is still the whole set's: a box going to a cell not read is in the wants alone)"""
    import collections
    from .movegroup import cell_for, set_cells
    every_name = set_cells(b.game, lay)
    if not every_name: return None
    names = every_name if read is None else [n for n in every_name if n in read]
    sheets = {int(a["Hash"]): a for _w, a in lay.actors() if str(a.get("Gyaml")) in TYPES and "Hash" in a}
    orig = {}
    for w in lay.rel:
        for a in byml.read(lay.orig[w])[1].get("Actors") or []:
            if str(a.get("Gyaml")) == TYPE and "Hash" in a: orig[int(a["Hash"])] = a
    if not sheets and not orig and not every: return None
    have = have or {}
    files, recs = {}, {}
    for rel in names:
        if rel in have: files[rel] = have[rel]
        else:
            d, did = b.game.read(rel)
            files[rel] = (d, did, len(d))
        recs[rel] = boxes(files[rel][0])[1]
    own = {}        # (Hash -> (cell, record) of the game's own lava boxes in the set)
    for rel in names:
        for r in recs[rel]:
            if r[13] == LAVA and r[15]: own[r[15]] = (rel, r)
    twins = {h: h2 for (s, h), h2 in (getattr(b, "twins", None) or {}).items() if s == lay.id}
    kept = {h for (s, h) in (getattr(b, "kept", None) or ()) if s == lay.id}
    want = collections.defaultdict(list, {rel: list(rs) for rel, rs in recs.items()})
    done, log = set(), []
    cell_for_ = cell_for
    cell_for = lambda _n, x, z: cell_for_(every_name, x, z)      # (the whole set's grid)
    for h, (rel, r) in sorted(own.items()):
        o = orig.get(h)
        now = sheets.get(h)
        if h in twins and o is not None and twins[h] in sheets:       # (moved: kept shrunk where it stood, its solid copy where it went)
            want[rel].remove(r)
            a = sheets[twins[h]]
            nr = carried(r, twins[h], _place(o), _place(a))
            to = cell_for(names, nr[10], nr[12]) or rel
            want[to].append(nr)
            done.add(twins[h])
            log.append("lava: %s's box moved with it" % hex(h))
        elif h in kept or now is None:        # (removed)
            want[rel].remove(r)
            log.append("lava: %s's box removed with it" % hex(h))
        elif o is not None and not _same(_place(o), _place(now)):       # (moved or sized in place)
            nr = carried(r, h, _place(o), _place(now))
            want[rel].remove(r)
            want[cell_for(names, nr[10], nr[12]) or rel].append(nr)
            log.append("lava: %s's box moved with it" % hex(h))
        done.add(h)
    for h, a in sorted(sheets.items()):
        if h in done or h in own: continue
        t = _f(a.get("Translate"))
        rel = cell_for(names, t[0], t[2])
        if rel is None:
            log.append("lava: %s stands outside the area's cells: no box" % hex(h))
            continue
        want[rel].append(record(h, a.get("Translate"), a.get("Rotate"), a.get("Scale")))
        log.append("lava: %s given its box in %s" % (hex(h), rel.rsplit("/", 1)[-1]))
    return names, files, recs, want, log

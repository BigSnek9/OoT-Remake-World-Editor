"""Which of the game's pieces have a baked body: the collision the game builds ahead, per area, into
Phive/StaticCompoundBody/<area>/<set>_X<n>_Z<n>.<platform>.bphsc.zs (FINDINGS test 1).

Read from the files (nothing run). A tile starts "Phive", then a table of section offsets (u32 at 0x0C on). The second
section is the tile's list of pieces, sorted by Hash, one 32-byte row each (oot/movegroup.py, 2026-11-23):
    i32 first shape, i32 last shape (-1, -1: none), u64 Hash, u32 SRTHash, u32 GroupID, u32 its group's slot from 1 (0: none), u32 0
Part 0's count at +0xC010 is the number of rows: the section's bytes / 32 in all 1,772 cells of the game. Until 2026-11-23 the rows were read
from 8 bytes in, so each row's shape range was the next row's and every cell's last row went unread (122 of the game's 244 cells with pieces
have a baked body there, 143 instances). Every row's Hash is a piece of that set's layout (Lost Woods child: 2,576 of 2,576). A piece whose
row names shapes has a baked body; the rest (areas, anchors, enemies) are only listed.

How the game uses it, seen in the game: a piece moved as itself loses its baked body (no collision at all, and
its old place is open too: FINDINGS test 1). A piece whose own actor is gone keeps it: in testing, 2026-11-16, a
Lost Woods cliff (Land_Kokiri_Cliff_E_06) and a tree moved far away, built then as solid copies of another type under the same
Hash, left their collision, invisible, where they stood. So the game switches a baked body off
through the piece's own actor; with that actor gone, nothing does (oot/build.py: the moved piece stays itself)."""
import os
import struct

_cache = {}
_linked = {}
NONE = 0xFFFFFFFF


def _rows(d):
    """{hash: (srt, first, last)} of one tile's bytes"""
    if d[:5] != b"Phive": return {}
    start, end = struct.unpack_from("<2I", d, 0x10)
    out = {}
    for o in range(start, end - 31, 32):
        a, b, h, srt = struct.unpack_from("<IIQI", d, o)
        out[h] = (srt, a, b)
    return out


def _row_hashes(d):
    """the Hash of each row of one tile's piece list, in its order"""
    start, end = struct.unpack_from("<2I", d, 0x10)
    return (struct.unpack_from("<Q", d, o + 8)[0] for o in range(start, end - 31, 32))


def rows(game, area, setname):
    """{hash: (srt, first shape, last shape)} over every tile of the set, or {} when it has none"""
    key = (area, setname)
    if key not in _cache:
        base = f"Phive/StaticCompoundBody/{area}/"
        folder = game.path(base)
        out, linked = {}, set()
        if os.path.isdir(folder):
            for fn in sorted(os.listdir(folder)):
                if not (fn.startswith(setname + "_X") or fn.startswith(setname + ".")): continue
                d = game.read(base + fn)[0]
                out.update(_rows(d))
                links = owned(d)
                if links:
                    hs = list(_row_hashes(d))
                    linked.update(hs[j] for j in links)
        _cache[key] = out
        _linked[key] = linked
    return _cache[key]


def has_body(game, area, setname, h):
    """True when the set's bake has collision for the piece with this Hash: its row names shapes, or an instance is linked to it (owned, below).
    In the game's files the two always go together (every row that names shapes owns as many instances, none that names none owns any: 82,510
    rows of all 1,772 cells, 2026-11-23)"""
    r = rows(game, area, setname).get(int(h))
    return r is not None and (r[1] != NONE or int(h) in _linked[(area, setname)])


# ---------------------------------------------------------------------------------------------------------------- keeping a piece for its bake
# A piece the game draws by a stand-in (ActorInfo IsNotTurnToActor: 4,839 Land_ types, the forest's trees, cliffs and vines) never becomes an actor, so a
# copy of it kept in the level does nothing but what test 1 saw: being somewhere else than its bake, it switches its baked body off. So a moved one whose
# solid copy takes its place, and a removed one, stay in the level as themselves, shrunk out of sight (KEEP) where they are (a removed one also DROP m
# lower, a move as test 1's). Not seen in the game.
KEEP = 0.001
DROP = 1.0
_standin = {}


def standin(game, t):
    """True when the game draws `t` by a stand-in that never becomes an actor (its ActorInfo row's IsNotTurnToActor)"""
    if not _standin:
        from . import npc_pack
        for r in npc_pack.read_table(game, "ActorInfo")[0]:
            _standin[str(r.get("__RowId"))] = r.get("IsNotTurnToActor") is True
    return _standin.get(str(t), False)


def keeps_bake(game, lay, a):
    """True when `a` (a piece of the loaded build.Layout `lay`) has a baked body and is drawn by a stand-in: taken away, it would leave its collision behind"""
    return standin(game, a["Gyaml"]) and has_body(game, lay.area, lay.name, a["Hash"])


def shrink(a, like=None, drop=0.0):
    """`a` shrunk out of sight: at `like`'s place, turn and size (its solid copy), else its own, `drop` m lower"""
    src = like if like is not None else a
    if "Translate" in src:
        p = [float(v) for v in src["Translate"]]
        p[1] -= drop
        a["Translate"] = p
    if like is not None:
        if "Rotate" in like: a["Rotate"] = [float(v) for v in like["Rotate"]]
        else: a.pop("Rotate", None)
    s = [float(v) for v in (src.get("Scale") or [1.0, 1.0, 1.0])]
    a["Scale"] = [v * KEEP for v in s]


# ---------------------------------------------------------------------------------------------------------------- taking a baked body out, in the file
# WHAT A CELL HOLDS FOR ITS PIECES (read 2026-11-16 from Kokiri Forest's four cells with pieces; nothing booted): hknpCompoundShape tag files (five in
# KokiriForest_Adult_X2_Z1: 610, 134, 134, 3 and 2 instances; 883 in all, the count of the rows' shape numbers). A compound's instances are its item
# "hkFreeListArrayElement": 64 bytes each: +0x00 rotation (a quaternion, 4 f32), +0x10 its place (3 f32), +0x20 its size (3 f32), then what shape it is.
# The shapes themselves (hknpMeshShape, hknpBoxShape, hknpConvexShape) are items of the same tag file; a piece's mesh is the very bytes of its own
# .bphsh, ONE copy a cell however many pieces share it (Land_Kokiri_Cliff_E_06: placed 15 times, its mesh once in each of 3 cells).
# An instance stands at its piece's Translate: of the adult forest's 2,850 pieces with a body, 2,317 have one shape in their row and exactly one instance
# at their place, 217 two and two.
# WHOSE AN INSTANCE IS, as the cell itself says (read 2026-11-18 from all 244 cells of the game; nothing booted): the instance's u16 at +0x2C (0xFFFF in
# the u16 after it) is its entry k in the cell's link table (the header's fifth section, u32 at 0x1C; one entry an instance, 20 bytes each). The two
# u16 at 8 + 20 k into it are the row of the piece list the instance is part of (never past the last row), and its own number in its compound
# (which matches on all 104,343 instances of the game). Where a piece's place says for sure which instances are its own (as many at its place,
# with its size, as its own row names, and no other piece of the layout on that spot), the link says the same for all 63,905 such pieces of the
# game; of the 67,816 rows that name shapes and whose piece is in the set's layout, 67,793 have every linked instance exactly at the piece's place
# (2026-11-23, test_bakedbody's check run on every cell; the count of 2026-11-18, 73,959 of 74,069, took each row's range from the next row).
# Two pieces on the very same spot (a Deku Scrub and its leaves, two grass tufts) the link tells apart and the place cannot.
# The row's own first and last shape numbers say how many: on all 82,510 rows of the game that name shapes, as many instances are linked to the
# row, and no row that names none has any (2026-11-23, read as the rows really lie; read 8 bytes late, as before, they seemed not to match on a
# fifth of the cells). The link picks the instances; has_body reads both.
#
# WHY (seen in testing, 2026-11-16, three plays in a row at a cut Kokiri cliff: Link still could not walk through): a cut, moved or removed game piece was kept in
# the level shrunk out of sight so that the game would switch its baked body off. That it does was never seen, and the game's own files speak against a
# check by the stored SRTHash (119 of those 2,850 pieces carry another SRTHash than their row and are solid all the same). So the body is taken out
# where it is kept: every instance linked to the piece's row is put FAR (m) below the world. The compound's box tree still has a box where it stood,
# which only costs a look. Not done in a cell whose links do not read (never seen): said, not guessed.
# (It was found by the piece's place at first. A reported bug, 2026-11-18, in a test level of Desert Colossus: an invisible wall in the same shape
# as the removed cliffs. By place, 20 of its 268 removed pieces were missed: the map's edge wall has no Translate, four cliff and sand pieces stand on one
# spot, some rocks have parts away from their place.)
FAR = 30000.0
NUM = 0x2C      # (where an instance keeps its link entry: u16, then 0xFFFF)
LINK = 0x1C     # (the header's word with the link table's start, its end after it)


def _compounds(d):
    """[(file offset of the first instance record, count)] of every compound of a cell's bytes, in the file's order"""
    from . import phive
    out, pos = [], 0
    while True:
        i = d.find(b"TAG0", pos)
        if i < 0: break
        pos = i + 4
        try: D, items, _it = phive.tagfile(d, i - 4)
        except (ValueError, KeyError, struct.error, IndexError): continue
        if not items or items[0][0] != "hknpCompoundShape": continue
        for name, off, cnt in items:
            if "FreeListArrayElement" in name:
                out.append((D + off, cnt))
                break
    return out


def _instances(d):
    """the file offsets of every compound instance record (64 bytes) in a cell's bytes"""
    return [o + k * 64 for o, cnt in _compounds(d) for k in range(cnt)]


def owned(d):
    """{row of the cell's piece list: [file offsets of the instances linked to it]} of a cell's bytes, or None when a link does not read"""
    if d[:5] != b"Phive": return None
    start, end = struct.unpack_from("<2I", d, 0x10)
    nrows = (end - start) // 32
    if not nrows: return {}      # (no piece to link to: the ground's own cells)
    tab, tab_end = struct.unpack_from("<2I", d, LINK)
    out = {}
    for o0, cnt in _compounds(d):
        for i in range(cnt):
            o = o0 + 64 * i
            k, tag = struct.unpack_from("<HH", d, o + NUM)
            if tag != 0xFFFF or tab + 20 * k + 12 > tab_end: return None
            row, own_i = struct.unpack_from("<HH", d, tab + 8 + 20 * k)
            if own_i != i or row >= nrows: return None
            out.setdefault(row, []).append(o)
    return out


def drop_bodies(game, area, setname, pieces, have=None):
    """the set's cell files with the baked bodies of `pieces` {hash: the piece as the game's own layout has it (its Hash is what counts)} put out of the world.
    `have`: {romfs path: (data, dict id, original size)} the build already changed (the ground's floor): changed on top of.
    → ({path: (data, dict id, original size)}, {hash: instances put away}, [hashes in a cell whose links do not read])"""
    have = have or {}
    out, done, unsure = {}, {}, []
    base = f"Phive/StaticCompoundBody/{area}/"
    folder = game.path(base)
    if not pieces or not os.path.isdir(folder): return out, done, unsure
    want = {int(h) for h in pieces}
    for fn in sorted(os.listdir(folder)):
        if not (fn.startswith(setname + "_X") or fn.startswith(setname + ".")): continue
        rel = base + fn
        if rel in have: d, did, orig = have[rel]
        else:
            d, did = game.read(rel)
            orig = len(d)
        if d[:5] != b"Phive": continue
        mine = [(j, h) for j, h in enumerate(_row_hashes(d)) if h in want]
        if not mine: continue
        links = owned(d)
        if links is None:
            unsure += [h for _j, h in mine]
            continue
        buf = None
        for j, h in mine:
            for o in links.get(j, ()):
                if buf is None: buf = bytearray(d)
                struct.pack_into("<f", buf, o + 0x14, struct.unpack_from("<f", d, o + 0x14)[0] - FAR)
                done[h] = done.get(h, 0) + 1
        if buf is not None: out[rel] = (bytes(buf), did, orig)
    return out, done, sorted(set(unsure) - set(done))


# ------------------------------------------------------------------------------------------------- the baked pieces' own surfaces
# Where a cell's pieces' bodies are (oot/voxels.py: the game's voxel cubes that lay on a piece the level removed come down with it).
# An instance's shape: a 64-bit offset at +0x30, counted from there, to an item of the cell's own tag-file data (hknpMeshShape, hknpBoxShape,
# hknpCylinderShape, hknpConvexShape, a compound). A mesh (type byte 7 at +0x18; oot/phsh.py has its layout) is read where it lies, nothing
# copied: its inverse scale at +0x50, its sections at +0x88, 64 bytes each: corners at +0x08 (4 bytes: a b c d, a quad when c != d), points at
# +0x10 (u16 x y z), offset at +0x20 (i32 x 3). The instance places it: quaternion x y z w at +0, translate at +0x10, scale at +0x20, so a
# world point is R (S p) + T. Checked against the pieces' own .bphsh: Colossus child 80 of 80 within 0.02 m, Hyrule Field child 74 of 80 (the
# other 6 are pieces whose own file has other triangles than the bake). Colossus child: 1,122 mesh instances, 464,331 triangles, 0.36 s
# (1,119 and 462,757 before each cell's last row was read, 2026-11-23).
def _view(d, at):
    off, n = struct.unpack_from("<ii", d, at)
    return at + off, n


def _mesh(d, s):
    """a baked mesh's triangles (n, 3, 3) float64 in its own metres, or None when the shape at `s` is not a mesh"""
    import numpy as np
    if d[s + 0x18] != 7: return None
    inv = np.array(struct.unpack_from("<3f", d, s + 0x50), np.float64)
    at, n = _view(d, s + 0x88)
    out = []
    for i in range(n):
        g = at + 64 * i
        pr, npr = _view(d, g + 0x08)
        vb, nvb = _view(d, g + 0x10)
        off = struct.unpack_from("<3i", d, g + 0x20)
        if 0x7FFFFFFF in off: continue      # (a section with no place: the Colossus's outer air wall has one, its points 4,000 km out)
        V = (np.frombuffer(d, "<u2", nvb // 6 * 3, vb).reshape(-1, 3) + np.array(off, np.float64)) * inv
        a, b, c, e = np.frombuffer(d, np.uint8, npr * 4, pr).reshape(-1, 4).astype(np.intp).T
        ok = (a != b) & (b != c) & (a != c)
        quad = ok & (c != e) & (a != e)
        out += [V[np.stack([a[ok], b[ok], c[ok]], 1)], V[np.stack([a[quad], c[quad], e[quad]], 1)]]
    return np.concatenate(out) if out else np.zeros((0, 3, 3))


def _rot(q):
    import numpy as np
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def others(d):
    """[(the piece's Hash, where its body's middle is (3,) float64, world metres)] of a cell's baked pieces whose bodies are not meshes (boxes,
    cylinders and the like: `surfaces` leaves them out); [] when the cell's links do not read"""
    import numpy as np
    links = owned(d)
    if not links: return []
    hs, out = list(_row_hashes(d)), []
    for j, insts in sorted(links.items()):
        for o in insts:
            s = o + 0x30 + struct.unpack_from("<q", d, o + 0x30)[0]
            if 0 <= s < len(d) - 0x90 and d[s + 0x18] != 7: out.append((hs[j], np.array(struct.unpack_from("<3f", d, o + 0x10), np.float64)))
    return out


def surfaces(d):
    """[(the piece's Hash, its triangles (n, 3, 3) float32 in world metres)] of a cell's baked pieces whose bodies are meshes, one per
    instance; None when the cell's links do not read (`owned`). Boxes, cylinders and the like are left out (241 of Colossus child's 1,363)"""
    import numpy as np
    links = owned(d)
    if links is None: return None
    hs = list(_row_hashes(d)) if links else []
    shapes, out = {}, []
    for j, insts in sorted(links.items()):
        for o in insts:
            s = o + 0x30 + struct.unpack_from("<q", d, o + 0x30)[0]
            if s not in shapes: shapes[s] = _mesh(d, s) if 0 <= s < len(d) - 0x90 else None
            m = shapes[s]
            if m is None or not len(m): continue
            q = struct.unpack_from("<4f", d, o)
            T = np.array(struct.unpack_from("<3f", d, o + 0x10))
            S = np.array(struct.unpack_from("<3f", d, o + 0x20))
            out.append((hs[j], ((m * S) @ _rot(q).T + T).astype(np.float32)))
    return out

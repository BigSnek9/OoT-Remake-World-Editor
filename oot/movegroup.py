"""MOVER GROUPS: how the game moves a set of pieces from one place to another and keeps them there (2026-11-23, read from the files). A group of ours SEEN in the
game since 2026-11-25 (runs/logic/near_ladder_fall), each member a stand-in that never turns into an actor (oot/standin.py). Used by the Falling Ladder (oot/falls.py): any ladder falls as far as the user sets (its landing spot is the user's to choose).

THE LAYOUT (read from all 59 of the game's groups, every one in a `_Static` layout):
- The Static root's `PhiveHeader.PlacementGroups` holds one entry a group: {GroupGUID U64, GroupID int (8929, 8930, ... in each layout), ParentGroupGUID U64 0,
  ParentLocalID -1, Rot, Trans, Type, TypeData}. Type "ResidentMoveTo" (46 groups; 2 more are "ResidentMoveToMultipleVelocity" and 11 "Default", 34 flags drive
  them [files], read 2026-11-26): TypeData {MoveSpeed m/s (the game's 1.75 to 10), RotateBasedMoving false,
  Transforms [{Rot, Trans} start, {Rot, Trans} end]}; the entry's own Rot and Trans are the start (the group's pivot: the Forest Temple's boss-key chest, the Spirit
  Temple's lift floor). Rot in radians, as the actors'.
- The Static root's `PlgGdTable` binds the group to a saved flag: {GameDataPath "Work/GameData/Entity/<flag>.gmdentity.json?<flag>", GameDataType "Bool", PlgGuid}.
  Flag on: the group glides to Transforms[1] at MoveSpeed, and is there again after a load (resident). Flag off again: it glides back to Transforms[0] from where
  it is, at the same speed [program: the PlgGd update fn 0x407320 calls the group's MoveTo (fn 0x3af35a0) with the flag's value every frame, no memory of the old
  one; at a load the group is placed where the flag points, fn 0x3af3ad0]. The game relies on it: Water Temple rooms 6 and 14, Jabu room 14, Fire Temple room 14
  and the Deku Tree's boss shutter clear their groups' flags [files] (the falling ladder's Go back up, oot/multi.py "ladder_up"). All 33 Bool flags of these groups
  have ResetTypeValue 8, the editor's saved flags' own (oot/savedflags.py RESET).
- Each member (and one `GroundControlActor_ResidentMoveTo`, the group's mover) carries `Phive.Placement {GroupGUID, GroupID, ID: its own Hash}`. The mover's logic
  slot (`ActorLogicGroundControlResidentMoveTo`) has every input a constant in all 31 of the game's uses: what moves the group is the flag, which the room's module
  writes with a `TriggerGameDataSetBoolTrue` (the Fire Temple's Goron cages, rooms 2, 4, 5, 10, 11, 17, 20, 22, 23: element 2 of each; the Water Temple, Jabu-Jabu,
  Ganon's Castle's extending platform).

THE BAKED CELLS (`Phive/StaticCompoundBody/<area>/<set>[_X<n>_Z<n>].Nin_Ounce_NVN2.bphsc.zs`; all 59 groups of the game are baked there). The file's head
holds 160 u32 part starts at 0x0C (absolute offsets) and 160 u32 part sizes at 0x28C (oot/phive.py THE SIZE TABLE); the parts lie back to back. Read from all 1,772
cells of the game:
- Part 0 is 51,888 bytes in every cell. At +0xC000, 18 u32 counts; the fifth (+0xC010) is the number of rows of part 1. At +0xC048, 63 group slots of 40 bytes
  (`<6fHHIQ`: Trans[3], Rot[3] (the layout entry's own, as f32: 605 of 605), u16 GroupID, u16 0 (1, 3 or 8 on a few water groups), u32 0, u64 GroupGUID), in the
  layout's order, the same list in every cell of a set; an empty slot is zeros with GroupID 0xFFFF. The 64th slot's place holds the cell's name.
- Part 1: a 32-byte row a piece (`<iiQIIII>`: first and last shape of its baked body (-1, -1: none), u64 Hash, u32 SRTHash (the layout's in 64 % of rows),
  u32 GroupID, u32 its group's slot number from 1 (0: none), u32 0). A group's members and its mover each have a row in the cell under them, even with no baked
  shape (the Forest Temple's `Obj_TBox_A_03_NoBake`). Pieces the editor adds have no row and need none (seen in the game: every placed piece stands).
- Part 2: 2 x rows u64 slots, the row hashes placed by linear probing from slot hash % (2 x rows), in row order. Part 3: the row number (u16) of each slot, 0 for
  an empty one, padded to 16 bytes. Both rebuild byte for byte from part 1 in every cell of the game (tests/test_movegroup.py).
- Part 0's two 6-byte tables list (group, layer) batches of baked shapes. EVERY SOLID MEMBER of all 59 groups has its collision baked in a compound of its
  group's own (table A); until 2026-11-24 ours had a row and no shape, and a placed falling ladder did not move at all in testing. Since then
  each new member's collision is baked so, the makers' way (oot/groupbake.py: 17 of the game's group batches rebuild byte for byte).
- Which cell holds a row: a set of n x m cells is centred on 0, 250 m a cell; X = the number of inner borders (-125 n + 250 k) below x (a piece on a border goes to
  the lower cell, a hair past it to the upper): all 57,481 rows of the game's multi-cell sets; a set of one file has one cell.

So a group of ours is: the layout's entry, the flag's entry, the members' and the mover's Placement, and in the baked cells its slot (every cell of the set), a row
for each member and the mover (the cell under it), and each member's collision under the group (oot/groupbake.py). `cells` writes the cells from the layout, after every other step that writes them (oot/build.py, the Collision stage)."""
import hashlib
import os
import re
import struct

from . import byml

TYPE = "ResidentMoveTo"
MOVER = "GroundControlActor_ResidentMoveTo"
FIRST_ID = 8929          # (the first GroupID of every layout's groups)
FLAG_PATH = "Work/GameData/Entity/{0}.gmdentity.json?{0}"

STARTS, SIZES = 0x0C, 0x28C
PART0 = 51888
COUNTS = 0xC000
ROWS_COUNT = COUNTS + 16     # (the fifth count: rows of part 1)
GROUPS = 0xC048
GROUP = struct.Struct("<6fHHIQ")
SLOTS = 63
ROW = struct.Struct("<iiQIIII")
EMPTY = GROUP.pack(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0xFFFF, 0, 0, 0)
CELL = 250.0
M64 = (1 << 64) - 1


# ---------------------------------------------------------------------------------------------------------------- the baked cells
def parts(d):
    """([160 part starts], [160 part sizes]) of a .bphsc's bytes"""
    return list(struct.unpack_from("<160I", d, STARTS)), list(struct.unpack_from("<160I", d, SIZES))


def groups(d):
    """the cell's group slots in order: [(trans[3], rot[3], group id, flags, guid)]"""
    st, sz = parts(d)
    if sz[0] != PART0: raise ValueError("not a baked cell as read (part 0 is %d bytes)" % sz[0])
    out = []
    for k in range(SLOTS):
        t = GROUP.unpack_from(d, st[0] + GROUPS + GROUP.size * k)
        if t[6] == 0xFFFF: break
        out.append((t[0:3], t[3:6], t[6], t[7], t[9]))
    return out


def rows(d):
    """part 1: [(first shape, last shape, hash, srt hash, group id, group number, 0)]"""
    st, sz = parts(d)
    return [ROW.unpack_from(d, st[1] + ROW.size * j) for j in range(sz[1] // ROW.size)]


def lookup(hashes):
    """(part 2, part 3) for rows with these hashes, in row order: 2n u64 slots by linear probing from hash % 2n; the u16 row of each slot, padded to 16 bytes"""
    if not hashes: return b"", b""
    n = 2 * len(hashes)
    slots, at = [0] * n, [0] * n
    for i, h in enumerate(hashes):
        j = h % n
        while slots[j]: j = j + 1 if j + 1 < n else 0
        slots[j], at[j] = h, i
    p3 = struct.pack("<%dH" % n, *at)
    return struct.pack("<%dQ" % n, *slots), p3 + bytes(-len(p3) % 16)


def write(d, new_groups=(), new_rows=(), set_rows=None):
    """the cell `d` with group slots added after its own (each (trans, rot, group id, guid)), rows added after its own (each (hash, srt hash, group id, group number):
    no baked shape) and rows of its own given a group ({row index: (group id, group number)}). Part 1 to 3 rebuilt, the row count, the starts of the parts after them
    moved and their sizes set (oot/phive.py THE SIZE TABLE)"""
    st, sz = parts(d)
    have = groups(d)
    if len(have) + len(new_groups) > SLOTS: raise ValueError("the cell has room for %d placement groups" % SLOTS)
    out = bytearray(d)
    for k, (trans, rot, gid, guid) in enumerate(new_groups, len(have)):
        GROUP.pack_into(out, st[0] + GROUPS + GROUP.size * k, *[float(v) for v in trans], *[float(v) for v in rot], int(gid), 0, 0, int(guid) & M64)
    rs = rows(d)
    for i, (gid, gnum) in (set_rows or {}).items():
        r = rs[i]
        rs[i] = (r[0], r[1], r[2], r[3], int(gid), int(gnum), r[6])
    rs += [(-1, -1, int(h) & M64, int(srt) & 0xFFFFFFFF, int(gid), int(gnum), 0) for h, srt, gid, gnum in new_rows]
    if len(rs) > 0xFFFF: raise ValueError("a cell holds at most 65,535 rows")
    p1 = b"".join(ROW.pack(*r) for r in rs)
    p2, p3 = lookup([r[2] for r in rs])
    end3 = st[3] + sz[3]
    if st[2] != st[1] + sz[1] or st[3] != st[2] + sz[2]: raise ValueError("the cell's parts 1 to 3 are not back to back")
    grow = len(p1) + len(p2) + len(p3) - (end3 - st[1])
    out = out[:st[1]] + p1 + p2 + p3 + out[end3:]
    for i in range(len(st)):
        if i in (1, 2, 3) or not (st[i] or sz[i]): continue
        if st[i] >= end3: struct.pack_into("<I", out, STARTS + 4 * i, st[i] + grow)
    for i, (s, p) in enumerate(((st[1], p1), (st[1] + len(p1), p2), (st[1] + len(p1) + len(p2), p3)), 1):
        struct.pack_into("<I", out, STARTS + 4 * i, s)
        struct.pack_into("<I", out, SIZES + 4 * i, len(p))
    struct.pack_into("<I", out, st[0] + ROWS_COUNT, len(rs))
    return bytes(out)


_CELL_NAME = re.compile(r"_X(\d+)_Z(\d+)\.")


def cell_for(names, x, z):
    """the file of `names` (one set's cells) that holds the row of a piece at (x, z): the set's one file, or the grid cell under it (see the module doc)"""
    grid = {}
    for n in names:
        m = _CELL_NAME.search(n)
        if m: grid[(int(m.group(1)), int(m.group(2)))] = n
    if not grid: return names[0] if len(names) == 1 else None
    nx, nz = max(k[0] for k in grid) + 1, max(k[1] for k in grid) + 1
    return grid.get((_past(float(x), nx), _past(float(z), nz)))


def _past(v, n):
    """how many of the n cells' inner borders (-125 n + 250 k) lie below v: v ON a border is in the lower cell, a hair past it in the upper (the Spirit Temple's gate
    0xa4dfeb78b0d5171e at x = 8e-15 is in X1; the border is compared, not divided, so no rounding loses it)"""
    o = -125.0 * n
    return sum(1 for k in range(1, n) if v > o + CELL * k)


def set_cells(game, lay):
    """the cell files of the layout's set, as paths under the game ([] when the area has none)"""
    base = f"Phive/StaticCompoundBody/{lay.area}/"
    folder = game.path(base)
    if not os.path.isdir(folder): return []
    return [base + fn for fn in sorted(os.listdir(folder)) if fn.startswith(lay.name + "_X") or fn.startswith(lay.name + ".")]


# ---------------------------------------------------------------------------------------------------------------- the layout
def _guid(lay, h):
    v = int.from_bytes(hashlib.blake2b(f"movegroup/{lay.id}/{int(h):016x}".encode(), digest_size=8).digest(), "little")
    return v or 1


def _ids(lay):
    """the GroupIDs the layout has, and had as the game made it (a group the build took away keeps its slot in the cells)"""
    st = lay.root.get("Static") or {}
    ids = {int(e.get("GroupID", 0)) for e in ((st.get("PhiveHeader") or {}).get("PlacementGroups") or [])}
    old = lay.__dict__.get("_group_ids_orig")
    if old is None:
        old = set()
        if "Static" in getattr(lay, "orig", {}):
            r = byml.read(lay.orig["Static"])[1]
            old = {int(e.get("GroupID", 0)) for e in ((r.get("PhiveHeader") or {}).get("PlacementGroups") or [])}
        lay._group_ids_orig = old
    return ids | old


def make(lay, members, mover, pivot, rot, end, speed, flag):
    """a ResidentMoveTo group in the layout's Static file: `members` (hashes of pieces already in the Static file) and the `mover` (a GroundControlActor_ResidentMoveTo
    already added there) move together from (`pivot`, `rot`) to (`end`, `rot`) at `speed` m/s when the saved Bool `flag` turns on. -> (guid, group id)"""
    st = lay.root["Static"]
    ph = st.get("PhiveHeader")
    if not isinstance(ph, dict): ph = st["PhiveHeader"] = {}
    pg = ph.setdefault("PlacementGroups", [])
    guid, gid = _guid(lay, members[0]), max(_ids(lay) | {FIRST_ID - 1}) + 1
    have = {int(e.get("GroupGUID", -1)) & M64 for e in pg}
    while guid in have: guid = (guid * 6364136223846793005 + 1) & M64 or 1
    p, r, e = [float(v) for v in pivot], [float(v) for v in rot], [float(v) for v in end]
    pg.append({"GroupGUID": byml.U64(guid), "GroupID": gid, "ParentGroupGUID": byml.U64(0), "ParentLocalID": -1, "Rot": list(r), "Trans": list(p), "Type": TYPE,
               "TypeData": {"MoveSpeed": float(speed), "RotateBasedMoving": False, "Transforms": [{"Rot": list(r), "Trans": list(p)}, {"Rot": list(r), "Trans": e}]}})
    st.setdefault("PlgGdTable", []).append({"GameDataPath": FLAG_PATH.format(flag), "GameDataType": "Bool", "PlgGuid": byml.U64(guid)})
    for h in list(members) + [mover]:
        w, a = lay.find(h)
        if a is None or w != "Static": raise ValueError("a member of a placement group must be in the Static layout")
        a["Phive"] = {"Placement": {"GroupGUID": byml.U64(guid), "GroupID": gid, "ID": byml.U64(int(a["Hash"]))}}
    lay.__dict__.setdefault("made_groups", []).append(guid)      # (`cells` bakes the layouts that made one: no cell is read for the others)
    return guid, gid


# ---------------------------------------------------------------------------------------------------------------- the build step
def cells(b, lay, have=None, problems=None, memory=None):
    """the layout's groups that its baked cells do not list yet, baked: each one's slot in every cell of the set, a row for each of its members (the cell
    under it; a row the piece already has is given the group), and each new member's collision in a compound of its group (oot/groupbake.py, as the game
    bakes its own groups' members). `have`: {cell path: (data, dict id, original size)} other steps already wrote; `problems`: a list for the members whose
    collision could not be baked [(hash, type, why)]; `memory`: a dict given, for each cell that gained compounds, the memory they need beyond the
    file's bytes ({size table key: bytes}, oot/groupbake.py MEMORY). -> {cell path: (data, dict id, original size)}"""
    if not lay.__dict__.get("made_groups"): return {}
    st = lay.root.get("Static") or {}
    pg = (st.get("PhiveHeader") or {}).get("PlacementGroups") or []
    if not pg: return {}
    names = set_cells(b.game, lay)
    if not names: return {}
    have = have or {}
    files = {}
    for rel in names:
        if rel in have: files[rel] = have[rel]
        else:
            d, did = b.game.read(rel)
            files[rel] = (d, did, len(d))
    slots0 = groups(files[names[0]][0])
    known = {g[4] for g in slots0}
    new = [e for e in pg if int(e["GroupGUID"]) & M64 not in known]
    if not new: return {}
    number = {int(e["GroupGUID"]) & M64: len(slots0) + 1 + i for i, e in enumerate(new)}
    members = []
    for _w, a in lay.actors():
        g = int(((a.get("Phive") or {}).get("Placement") or {}).get("GroupGUID", -1)) & M64
        if g in number: members.append((a, g))
    gid_of = {int(e["GroupGUID"]) & M64: int(e["GroupID"]) for e in new}
    where = {}
    for rel in names:
        for j, r in enumerate(rows(files[rel][0])):
            where.setdefault(r[2], []).append((rel, j))
    add_rows, set_rows = {}, {}
    for a, g in members:
        h = int(a["Hash"]) & M64
        if h in where:
            for rel, j in where[h]: set_rows.setdefault(rel, {})[j] = (gid_of[g], number[g])
            continue
        x, _y, z = [float(v) for v in a.get("Translate") or (0.0, 0.0, 0.0)]
        rel = cell_for(names, x, z)
        if rel is None: continue
        add_rows.setdefault(rel, []).append((h, int(a.get("SRTHash", 0)), gid_of[g], number[g]))
    out = {}
    slots = [([float(v) for v in e["Trans"]], [float(v) for v in e["Rot"]], int(e["GroupID"]), int(e["GroupGUID"]) & M64) for e in new]
    pivot = {int(e["GroupGUID"]) & M64: ([float(v) for v in e["Trans"]], [float(v) for v in e["Rot"]]) for e in new}
    member = {int(a["Hash"]) & M64: (a, g) for a, g in members}
    for rel in names:
        d, did, osz = files[rel]
        if [g[4] for g in groups(d)] != [g[4] for g in slots0]: raise ValueError(f"{rel}: the cells of {lay.id} do not list the same placement groups")
        nd = write(d, slots, add_rows.get(rel, ()), set_rows.get(rel))
        if add_rows.get(rel):
            nd, n = _bake(b, lay, nd, len(rows(d)), add_rows[rel], member, pivot, problems)
            if n and memory is not None:
                from .groupbake import COMPOUND_MEMORY
                key = rel[:-3] if rel.endswith(".zs") else rel
                memory[key] = memory.get(key, 0) + COMPOUND_MEMORY * n
        out[rel] = (nd, did, osz)
    return out


def _bake(b, lay, d, first_row, added, member, pivot, problems):
    """the cell `d` with the collision of each member it was given a row for (rows `first_row` on, in `added`'s order) baked under its group, as the game bakes
    its own groups' members (oot/groupbake.py). A member the bake cannot take goes to `problems` [(hash, type, why)]; the group's mover has no collision.
    -> (the cell, how many compounds it gained)"""
    from . import groupbake
    types, n = None, 0
    for i, (h, _srt, gid, gnum) in enumerate(added):
        a, g = member[h]
        t = str(a.get("Gyaml"))
        if t == MOVER: continue
        try: body = groupbake.body(b.game, t)
        except groupbake.Unbakeable as e:
            if problems is not None: problems.append((h, t, str(e)))
            continue
        q, tr, s = groupbake.relative(*pivot[g], a.get("Translate") or (0.0, 0.0, 0.0), a.get("Rotate") or (0.0, 0.0, 0.0), a.get("Scale"))
        if types is None:
            by_hash = {int(x["Hash"]) & M64: str(x.get("Gyaml")) for _w, x in lay.actors() if "Hash" in x}
            types = {j: by_hash[r[2]] for j, r in enumerate(rows(d)) if r[2] in by_hash}
        d = groupbake.add(b.game, d, first_row + i, gid, gnum, body, q, tr, s, groupbake.share_of(d, body, types))
        n += 1
    return d, n

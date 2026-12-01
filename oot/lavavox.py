"""THE LAVA IN THE CUBES: the voxel sheet's marks over a lava sheet's liquid box, as the game's own pools have them (2026-11-27).
OFF unless ZMAKER_LAVA_VOXELS=1, and it stays off: the burn does NOT need these marks. Nor do they bring it back where a Safe
Box's fill put cubes over the lava (seen 2026-11-27 in a placed Room 06: oot/voxels.py `_dry`, which keeps the fill out of liquid instead).

Seen in the game 2026-11-27 (MAKER_DAMAGE=1): a placed sheet's liquid box (oot/lavabox.py, written exactly as the game's)
burns Link on its own, with no voxel marks (experiments/lava_ingame.py `lava_walk_in`: life 16 -> 0 in about 5 s; `lava_arrive` 16 -> 1). The
earlier "it does not burn" (`lava_sand`) was heart protection, on in every run unless MAKER_DAMAGE=1. The game's own pools are ALSO marked in
the area's voxel sheet (.bpvsts, oot/voxels.py), as written below; what the marks do for the hero, if anything, is unknown.

THE RECORDS [program: the table of record kinds at 0x3ee8840, 0x74 bytes each: u32 bits, a byte per field (22) saying it is there, at +0x1C a
u32 bit offset per field; field names: PhiveConfig VolumeStatsAttributeCollection, tasks/atlas/physics.md "Cubes"]. Bit offsets:
  1 m dungeon (227): Intersect 0, InWater 6, IsWaterSurface 7, DungeonRoomId 8, OnGroundRoomArea 16, GlobalWindFlow 17, IntersectForAir 113,
                     SixDirMaterials 119, buffer 215, IntersectWater 221
  1 m outdoor (249): Intersect 0, InWater 6, IsWaterSurface 7, InDoor 8, InHidingHole 9, GlobalWindFlow 10, GlobalWaterFlow 106, IntersectForAir 130,
                     SixDirMaterials 136, buffer 232, IntersectWater 238, OutsideOuterBoundary 244, OuterBoundaryDist 245
  1 m (219):         Intersect 0, InWater 6, WaterMat_ 7, GlobalWindFlow 15, IntersectForAir 111, SixDirMaterials 117, IntersectWater 213
  2 m (18):          Intersect 0, IntersectForAir 6, IntersectWater 12
  4 m dungeon (155): Intersect 0, WaterDepth_ 6, WaterDist 14, WaterArea_ 22, IsWaterSurface 30, WaterMat_ 31, WaterFlow_ 39, IntersectForAir 47,
                     SixDirMaterials 53, IntersectWater 149
  4 m outdoor (164): as 155, then InHidingHole 47, HoleIndex 48, IntersectForAir 56, SixDirMaterials 62, IntersectWater 158
SixDirMaterials: six sides' material kinds (8 bits each), then their six sub-kinds; side 2 is the one below (oot/voxels.py FLOOR 152 = 136 + 16).
Intersect, IntersectForAir and IntersectWater are six-side masks (bit 2: the side below).

THE RULE, read from the game's 22 lava pools that follow the sheet rule (the Fire Temple's 19, the crater's 2 (child and adult files),
Gerudo Training Ground's 1, in its two flag variants) [files; tests/test_lavavox.py]. P is the box's height (the sheet's + 0.7: oot/lavabox.py),
the cubes those whose middle lies in the box's footprint:
  - a smallest cube whose middle lies under P and over the box's bottom: InWater 1 (all 58,120 of the cubes in the pools' footprints agree);
  - the smallest cube whose middle lies in (P, P + 1], when no box's liquid holds it: IsWaterSurface 1, IntersectWater's bit below, side 2's
    material the box's (31) and its sub-kind 0 (99.3 % of them; the rest: ground standing over the lava in that cube, which the cubes alone
    cannot tell (the ground's height is not in them): see `mark`);
  - a 2 m or 4 m cube: IntersectWater the OR of the smallest cubes it holds, a 4 m one IsWaterSurface when one of them is (every cube of the
    crater's and the temple's files);
  - a 4 m cube holding a surface cube: WaterMat_ the box's material, WaterDist 0 [files, NOT a rule: the commonest values on the pools' surface
    4 m cubes (WaterMat_ 31 on all 728 of the temple's, WaterDist 0 on 631 of 728 and 513 of 561 in the crater)]. WaterDepth_ and WaterArea_
    are left as the file has them: how the makers' tool computed them is not known (they vary over a pool: a depth and some measure of the
    pool round the cube). The 4 m cubes' sides are left as they are (37 % of them follow the 1 m rule: another rule).
Only cubes that are there are marked: the game's pools mark the cubes its sheet has, which is sparse (Gerudo Training Ground: 605 surface cubes
over a 50 x 50 m pool; the Desert Colossus sand at lava_sand: 338 of the 625 columns have a smallest cube).

A set swapped by a flag (`_presence_` variants) reads the variant [seen in the game: the Spirit Temple's lift, tasks/GROUND.md]; its own file
then has records of a size the program's table has not (Gerudo Training Ground 245/12/221, the Graveyard 254/12/207 and 248/6/201): those
files are left as they are (their layout is not known)."""
import os
import struct

import numpy as np

from . import voxels as V

ENV = "ZMAKER_LAVA_VOXELS"
LAVA = 31

# (bit offsets of the fields used here, by record size: program table 0x3ee8840, above)
ONE = {   # (smallest: InWater, IsWaterSurface or None, SixDirMaterials, IntersectWater)
    227: (6, 7, 119, 221),
    249: (6, 7, 136, 238),
}
TWO = {18: 12}               # (2 m: IntersectWater)
FOUR = {   # (4 m: WaterDist, IsWaterSurface, WaterMat_, IntersectWater)
    155: (14, 30, 31, 149),
    164: (14, 30, 31, 158),
}
ROOM = {227: 8}              # (DungeonRoomId, 8 bits)
NO_ROOM = 255
DOWN = 4                     # (a six-side mask's bit for the side below)
SIDES = 6


def enabled():
    return os.environ.get(ENV, "0") == "1"


def _get(rec, o, w):
    r = rec[:, o:o + w].astype(np.int64)
    return (r << np.arange(w, dtype=np.int64)).sum(1)


def _put(rec, rows, o, w, v):
    """field (o, w) of records `rows` set to v (one number or one per row)"""
    v = np.broadcast_to(np.asarray(v, np.int64), (len(rows),))
    rec[np.ix_(rows, np.arange(o, o + w))] = ((v[:, None] >> np.arange(w)) & 1).astype(rec.dtype)


def _rot(r):
    from .cut import rot
    return rot(r)


def box_of(r):
    """(size, matrix, place, material) of a liquid box record (oot/lavabox.py REC)"""
    return np.array(r[4:7], float), _rot(list(r[7:10])), np.array(r[10:13], float), int(r[13])


def footprint(box):
    """(lo_x, hi_x, lo_z, hi_z) metres round a box's footprint"""
    size, R, pl, _m = box
    c = np.array([[sx * size[0] / 2, 0.0, sz * size[2] / 2] for sx in (-1, 1) for sz in (-1, 1)]) @ R.T + pl
    return c[:, 0].min(), c[:, 0].max(), c[:, 2].min(), c[:, 2].max()


def _inside(w, s, box):
    size, R, pl, _m = box
    loc = (w + s / 2.0 - pl) @ R
    return (np.abs(loc[:, 0]) <= size[0] / 2) & (np.abs(loc[:, 2]) <= size[2] / 2)


def mark(cell, boxes):
    """mark the cubes of a voxel file (`V.Cell`, its blocks taken apart where the boxes are) over liquid boxes `boxes` [(size, matrix, place,
    material)] by THE RULE above. -> {"in": smallest cubes made InWater, "surface": made surface cubes, "parents": 2 m and 4 m cubes changed} or
    None when the file's records are not of a kind the rule knows"""
    if cell.bits[8] not in ONE or cell.bits[7] not in TWO or cell.bits[6] not in FOUR: return None
    o_in, o_sf, o_side, o_iw = ONE[cell.bits[8]]
    o2 = TWO[cell.bits[7]]
    o_dist, o_sf4, o_mat4, o_iw4 = FOUR[cell.bits[6]]
    down_kind, down_sub = o_side + 8 * 2, o_side + 8 * (SIDES + 2)
    n = {"in": 0, "surface": 0, "parents": 0}
    for i, blk in enumerate(cell.blocks):
        if not blk: continue
        org = np.asarray(cell.block_origin(i), float)
        co1, r1 = blk[8]
        w1 = org + V._flat(co1)      # (the copies past a block's side too: each is the next block's cube at the same metre, so the same rule gives the same marks)
        mid = w1[:, 1] + 0.5
        inw = np.zeros(len(w1), bool); surf = np.zeros(len(w1), bool); mat = np.zeros(len(w1), np.int64)
        for b in boxes:
            size, _R, pl, m = b
            P, bot = pl[1], pl[1] - size[1] / 2
            near = (mid > bot - 1) & (mid < P + 1.5)
            if not near.any(): continue
            ins = np.zeros(len(w1), bool)
            ins[near] = _inside(w1[near], 1, b)
            inw |= ins & (mid < P) & (mid > bot)
            sf = ins & (mid > P) & (mid <= P + 1)
            surf |= sf; mat[sf] = m
        surf &= ~inw                    # (under another box's liquid: not its surface)
        if not (inw.any() or surf.any()): continue
        rows = np.nonzero(inw)[0]
        if len(rows): _put(r1, rows, o_in, 1, 1)
        rows = np.nonzero(surf)[0]
        if len(rows):
            _put(r1, rows, down_kind, 8, mat[rows])
            _put(r1, rows, down_sub, 8, 0)
            if cell.bits[8] in ROOM:      # (a dungeon's cube in no room (255) keeps its side below but is no surface: the module doc)
                surf &= _get(r1, ROOM[cell.bits[8]], 8) != NO_ROOM
                rows = np.nonzero(surf)[0]
            _put(r1, rows, o_sf, 1, 1)
            _put(r1, rows, o_iw, SIDES, _get(r1[rows], o_iw, SIDES) | DOWN)
        n["in"] += int(inw.sum()); n["surface"] += int(surf.sum())
        # (the 2 m and 4 m cubes holding a changed smallest cube: IntersectWater the OR of theirs, IsWaterSurface any of theirs)
        iw1 = _get(r1, o_iw, SIDES)
        sf1 = _get(r1, o_sf, 1)
        changed = inw | surf
        for lv, s in ((7, 2), (6, 4)):
            co, rp = blk[lv]
            k1 = co1 // s
            key = lambda c: (c[:, 0] * 1024 + c[:, 1]) * 1024 + c[:, 2]
            kp, kc = key(co.astype(np.int64)), key(k1.astype(np.int64))
            order = np.argsort(kp)
            pos = np.searchsorted(kp[order], kc)
            pos = np.minimum(pos, len(kp) - 1)
            par = order[pos]
            ok = kp[par] == kc
            hit = np.unique(par[ok & changed])
            if not len(hit): continue
            orw = np.zeros(len(co), np.int64); anys = np.zeros(len(co), bool)
            np.bitwise_or.at(orw, par[ok], iw1[ok])
            np.logical_or.at(anys, par[ok], sf1[ok] == 1)
            if lv == 7:
                _put(rp, hit, o2, SIDES, orw[hit])
            else:
                _put(rp, hit, o_iw4, SIDES, orw[hit])
                _put(rp, hit, o_sf4, 1, anys[hit].astype(np.int64))
                top = hit[anys[hit]]
                if len(top):
                    # (the commonest values on the game's pools' surface 4 m cubes, not a rule: the module doc)
                    m4 = np.zeros(len(co), np.int64)
                    np.maximum.at(m4, par[ok & surf], mat[ok & surf])
                    _put(rp, top, o_mat4, 8, np.where(m4[top] > 0, m4[top], LAVA))
                    _put(rp, top, o_dist, 8, 0)
            n["parents"] += len(hit)
    return n


def _boxes_new(game, cells):
    """the lava boxes the build's cells `cells` {path: (data, ...)} have and the game's same cells have not: [(path, record)]"""
    from .lavabox import boxes
    out = []
    for rel, v in sorted(cells.items()):
        try: mine = boxes(v[0])[1]
        except ValueError: continue
        try: theirs = boxes(game.read(rel)[0])[1]
        except (OSError, ValueError, KeyError): theirs = []
        out += [(rel, r) for r in mine if r[13] == LAVA and r not in theirs]
    return out


def files(game, lay, cells, have):
    """the set's voxel files with the cubes over the lava boxes the build added marked (THE RULE above). `cells`: the cell files the lava step
    changed {path: (data, dict id, original size)}; `have`: every file the build wrote so far (a voxel file another step changed is marked on top
    of its change). -> ({voxel path: (data, dict id, original size)}, [log lines])"""
    from .ground import voxel_files
    new = _boxes_new(game, cells)
    if not new: return {}, []
    boxes = [box_of(r) for _rel, r in new]
    fps = [footprint(b) for b in boxes]
    lo_x, hi_x = min(f[0] for f in fps), max(f[1] for f in fps)
    lo_z, hi_z = min(f[2] for f in fps), max(f[3] for f in fps)
    out, log = {}, []
    for rel in voxel_files(game, lay.area, lay.name):
        if rel in have: d, did, osz = have[rel]
        else:
            d, did = game.read(rel)
            osz = len(d)
        x0, _y0, z0 = struct.unpack_from("<3i", d, 0x14); nx, _ny, nz = struct.unpack_from("<3I", d, 0x20)
        if x0 > hi_x or z0 > hi_z or x0 + V.BLOCK * nx < lo_x or z0 + V.BLOCK * nz < lo_z: continue
        name = rel.rsplit("/", 1)[-1]
        if d[0x36] not in ONE or d[0x35] not in TWO or d[0x34] not in FOUR:
            log.append("lava cubes: %s left as it is (records %d/%d/%d: a layout the program's table has not)" % (name, d[0x34], d[0x35], d[0x36]))
            continue
        pad = V.MARGIN + 1      # (the blocks whose copies past their side reach the lava too)
        cell = V.read(d, (lo_x - pad, hi_x + pad, lo_z - pad, hi_z + pad))
        n = mark(cell, boxes)
        if not n or not (n["in"] or n["surface"]):
            log.append("lava cubes: %s has no cubes over the lava" % name)
            continue
        out[rel] = (V.write(cell), did, osz)
        log.append("lava cubes: %s, %d in the lava, %d its surface, %d bigger cubes over them (ZMAKER_LAVA_VOXELS)" % (name, n["in"], n["surface"], n["parents"]))
    return out, log

r"""A ROOM KEEPS ITS OWN BAKED LIGHT WHEREVER IT IS PLACED (a design decision, 2026-11-24: two Forest Temple rooms set down in Kakariko were
lit super bright inside, not like an interior. With a room's own light kept, rooms can be stuck together into a dungeon of one's own and keep
their lighting).

HOW THE GAME LIGHTS A ROOM (files and program, 2026-11-24; tasks/atlas/look.md "Baked light", "Grottos and caves"): a dungeon room's model takes its
light from the set's baked light pictures (`Tex/RBake_Scene_<cell>_*`), made by the game's makers with the temple's own lamps; an entry in a bake cell
(`Bake/Scene/<set>_G_<x>_<z>.bkres`, oot/bake.py) says where in the pictures each placed piece's light is, by the piece's Hash (`Guid "<Hash>_<i>"`).
Set down in another set, the piece has no entry there, so the build used to light it from that set's light probes (oot/probelit.py): open sky in
Kakariko, hence the bright inside.

WHAT THE PROGRAM ALLOWS (program, read 2026-11-24; scratch notes bkre/NOTES.txt):
  - `Game/BakeSceneLayerConfig/<set>` (`game__bake__SceneLayerConfig`) has, besides `Grid`, a list `Extra` of {X, Z, Name, LoadDistance}
    (`SceneExtraSubareaInfo`). The bake manager's update (fn 0x81fba0, 0x820cfc-0x821580) reads it and loads, for each, the file
    `Bake/Scene/<set>_<Name>_<X>_<Z>.bkres` (pattern at 0x8213c4-0x821424) at level of detail 0 only. No game set uses it.
  - X, Z: 125 m cells; a cell's centre is X*125 + 62.5 - (WorldAabbMax - WorldAabbMin)/2 (0x8203e0, 0x820dc0); a centre outside the set's
    WorldAabb is skipped. LoadDistance > 0: loaded while a point (camera or player: not known) is that near the centre across (x, z) (0x820e5c);
    0: only inside a 3x3 (or 4x4) block of cells round the point. Extra entries get +2 priority against the cap of 16 cells (0x82155c, 0x821080).
    Two Extra entries at the same X, Z are one cell to the loader (0x8211a8: the Name is not compared): each gets its own.
  - The Name is kept in a 4-byte text of the loader's own (0x8200fc: capacity 4, inline at +0x1c of each 0x28-byte request; copied at
    0x820f14-0x820f30): 3 letters at most, the rest cut off. The game's own names, G and G1, fit. Proven in the game (2026-11-24, the runner's
    file trace HOS_FS_TRACE=1): rows named "ForestTemple_G_1_1" made it ask for `KakarikoVillage_Child_For_6_8.bkres`, not found, so the
    room had no light at all (lit only by Navi).
  - A model finds its entry by its placed Hash in EVERY loaded cell, first match (0x3b18c68-0x3b18cc4, binding 0xa95790), at creation and again
    when a cell loads (0x68ca40); OriginalMaterialCount must equal the model's material count, materials matched by name (0xa95d64). No check
    of which set a cell or its pictures belong to (0x67c900, 0x5ad570, 0xa95870); pictures are named, not held (ExternalTexture).
  - The texture is looked up by name in `Tex/` (shaft texture manager, `Tex/%s.bntx`, fn 0x3618e0: strong guess, not traced to the end).

WHAT THE BUILD DOES, per set the level adds pieces to:
  1. MATCH: each placed Full Room (oot/fullrooms.py, kit/rooms_full.json) is found by its room model's type among the added pieces; its parts are
     the added pieces of their types standing where the room puts them (within MATCH m, the room turned and moved as its model was), so a room the
     user placed before this existed is found too, and a part moved away on its own is not (it keeps the area's own light: oot/bakeentry.py).
     A room counts as placed when its main piece and at least one other part stand in place, however many of its parts the user has deleted
     or moved; of the kit rooms with that main piece, the one with the most parts in place.
     BORROWED LIGHT (borrow): a piece the level adds inside a placed room's box, of the type of one of the room's parts with a home entry, and
     Baked by its Light choice (Auto or Baked), takes the entry of the nearest such part, its directions turned from that part's home orientation
     to its own; it is then a room piece like the parts (below). It is borrowed light, made for where the lender stood at home, not for the
     borrower's own place: right as far as it stands and faces like the lender.
  2. SQUARES (the makers' way, files 2026-11-24): the game puts each piece's level-0 entry in the cell of the 125 m square its position stands in,
     X = floor((x + (WorldAabbMax - WorldAabbMin) / 2) / 125), Z alike (Forest Temple 2,136 of 2,137 entries, Water 2,293/2,297, Shadow 715/715,
     Kokiri 2,586/2,586, Hyrule Field 3,083/3,092). So each matched piece's entries
     (all its `<home Hash>_<i>`, both data elements, the Guid made `<new Hash>_<i>`) go into the set's own cell of the square it stands in, and
     their light into that cell's pictures, packed in: the cell's own pictures stay at the top left, every piece's
     rectangles keep their light (no new cells against the 16 the game loads at once, so a whole dungeon of rooms fits).
       - Patches: per home cell and turn of the room, the 4x4 blocks round each needed rectangle (MARGIN more each side; the game's rectangles
         keep a 1-pixel border: files, 411 cells), boxes that overlap made one, shelf-packed below the cell's own picture. The blocks are copied
         as they are (BC5 AO, BC6H L0 colours: no picture decoded or encoded again), so every texel is the home's, bit for bit
         (tests/test_roomlight.py); so are a room's direction blocks when it stands as at home (its turn within TURN_EPS of none). A data
         element's pictures are a whole multiple of the smallest's (d0 twice d1 in all 411 cells with pictures), so one layout serves both: d0's
         boxes are twice d1's.
       - TURNED ROOMS (seen in the game, 2026-11-26: a room turned 90 degrees dimmer, 180 nearly black; tasks/atlas/look.md): the direction
         picture (`_d1_shgi0_un3`, data element DataType 5, BC7, 3 layers) holds each light component's order-1 direction in WORLD axes, R, G, B
         = y, z, x (SH_AXES), 0.5 + 0.5 d. Proven on the game's files, 2026-11-26: over 20,443 Forest Temple and 25,438 Fire Temple vertices
         (their bake uv through their entries), R follows the world normal's y (correlation 0.28 / 0.55 in layer 0), G its z (0.38 / 0.43), B
         its x (0.43 / 0.48), every other pair under 0.06; against the turned pieces' own (unturned) normals x and z go (0.008, 0.04): world,
         not the piece's. The same order as the probes' order-1 terms (L1, +y +z +x), the standard real SH order. So a turned room's direction
         patches have every texel turned as its probes are (probe_files: M v): d -> M d, all 3 layers alike, clipped to 0..1, and encoded
         again as BC7 (turn_directions, oot/texcodec.py); each distinct block once, a turn's blocks at once, and a patch turned once a build
         for all the sets that take it (an area's child and adult sets); turned patches are KEPT ON DISK between builds (cache/roomturn,
         keyed by the home blocks' own bytes, the turn and the versions TURN_KEPT and texcodec BC7_ENCODER; capped at TURN_KEPT_MB, least
         recently used dropped; ZMAKER_ROOMTURN_KEEP=0 turns it off: _turn_patches). Two rooms from one home cell turned apart get patches apart. The
         turned texels are the exact turn within 0.3 of an 8-bit step on average, 99.9 % within 5.7; a few (0.03 %) are further off, the
         worst 39: a home block of BC7 mode 4 or 5 holds one channel on indices of its own, and a turn that mixes that axis with another
         leaves texels on a plane no BC7 mode holds exactly (the encoder's widest search gives the same: tests/test_roomlight.py RoomTurns).
       - Entries: the cell's own (and any another part of the build put in, oot/bakeentry.py) keep their texels, offsets and scales times
         old size / new size; a room piece's offset moves by its box's shift, its scale by home size / new size. Text order, as the game keeps them.
       - Pictures: `Tex/RBake_Scene_<set>_Rm_<X>_<Z>_<kind>` (new names: the game's own stay as they are), written by oot/bntxw.py as the game's
         tool writes them; the cell's TextureNames name them. Size-table rows like the cell's own pictures (or the home's), plus what they grew.
       - A square the set lists no cell for: a new `<set>_G_<X>_<Z>` cell (its fields the home cell's, LevelOfDetail 0) and a Grid row
         {LoadDistance 0, X, Z} as the game's own, in X, Z order (80 bytes of memory more each: SIZE below). A piece outside the set's squares
         goes in the nearest one.
     A picture a cell names but the game does not ship under that name is the one System/Gfx/UnifyTex names for it (tex below).
  3. FALLBACK, a square whose pictures are not of the home's kind (none in the game: every cell's are BC5, BC6H and BC7 in the same sizes
     to each other) or would grow past MAX_SIDE: its pieces' entries go into a cell of their own
     per home cell and turn, `<set>_Rm_<X>_<Z>` (it names the home's pictures, but a turned room's direction picture is its own, the home's
     with the blocks round its pieces turned), listed as an `Extra` row at the 125 m cell holding the middle of its pieces (the next free one when taken),
     LoadDistance = the farthest piece from that centre + VIEW (seen working in the game, 2026-11-24: a test mod's room).
  4. The matched pieces are placed Bakeable true (as every game piece with an entry is: oot/bakeentry.py BAKEABLE), are left out of the area-light
     entries (oot/bakeentry.py) and their types are not turned to probe light (oot/probelit.py): those would take the room's light away. A type
     with some pieces matched and some not keeps its baked materials; the others get the area's entry as before.
  5. LIGHT PROBES (what lights Link, enemies, pots and the probe-lit parts inside it: Bake/Probe/Scene/<set>/X_Y_Z_<level>.bkprb, oot/bake.py):
     each of the set's probes at levels 0-2 inside a placed room's box takes its home set's probe light at the same place in the room
     (interpolated from the home cell's corners, as oot/bake.py `probes_at`; the flags of its nearest corner), its direction terms turned with the
     room. The order-1 terms are stored along +y, +z, +x of the world (files: open sky gives B1y 1.48 of B0 1.69 in Kakariko, a full upper half
     sky 1.53 of 1.77; B1x and B1z follow the downhill side, correlation 0.18 to 0.50 over 500 probes, 0.01 to 0.03 across axes), so turning a
     room turns each term's (x, y, z) by the same matrix. Bricks another part of the build wrote are written on (oot/probes.py).
LIMITS: only level of detail 0: the room's pieces have no entry in the set's far (G1, 1,000 m) cells, which only big sets have, so past the
window of squares the game keeps loaded round the player (3 or 4 a side) they are not lit from a cell (the far cells' pictures are an eighth of the
size: their patches need the light shrunk and encoded again, BC6H and BC7: oot/texcodec.py encodes both, not done here yet). The light is the
room's light as it stood in its own set (its own lamps, through its own doors), not what stands round it now; probes in the room's box but
outside its walls take the home set's light there too. The far probes (level 3, resident.bkprcb) stay the set's. Not seen in the game yet."""
import collections
import copy
import json
import math
import os
import re

import numpy as np

from . import byml
from .bakeentry import _read
from .files import sarc_read, sarc_write

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOMS = os.path.join(HERE, "kit", "rooms_full.json")
CONFIG = "Game/BakeSceneLayerConfig/{}.game__bake__SceneLayerConfig.bgyml"
CELL = 125.0       # metres: the bake manager's cell (program 0x8203e0)
NAME = "Rm"        # an Extra row's Name: at most 3 letters (the loader keeps 3: WHAT THE PROGRAM ALLOWS), never a game cell's G or G1
TEX = "Tex/{}.bntx.zs"
MARGIN = 1         # 4x4 blocks kept round each patch (the game's own keep a border of 1 pixel round each piece's rectangle: files, 411 cells)
MAX_SIDE = 16384   # pixels: the largest side a picture may have (guess: the Switch GPU's limit; the game's largest is 6,144 x 5,072,
                   # RBake_Scene_WaterTemple_G_2_2_d0_t0: files)
MATCH = 0.05       # metres: a part stands where its room puts it within this
FIT = 1.0          # metres: the farthest a room's main piece may sit from where its parts put it (match)
VIEW = 500.0       # metres: past its farthest piece, how far off the new cell stays loaded (the game's own LoadDistances: 250 to 1,000 m)
# SIZE (the first test, 2026-11-24: the game crashed loading Kakariko). The game reads the list into objects made in the file's own memory,
# whose size is the file's entry in the resource size table (crash: guest 0x82d01608 = fn 0x2ce15e0, which makes one SceneExtraSubareaInfo of 0x50
# bytes with the allocator 0x3ebe0 and got nothing back). The game's entries for these files are the file's size + 80 per Grid row + about 5,150
# (all 80 files, within 17 bytes): a Grid row's object is 0x48 bytes (program: class size), so 8 more go with each. The size table script raised the
# entry only by the bytes the file grew; `extra` asks it for the objects too (install/zz_SizeTable/size_table.py, ZeldaMaker/size_extra.json):
ROW_MEMORY = 0x50 + 8      # bytes: an Extra row's object (0x50, program: class size) and, as for a Grid row, 8 more (guess by that likeness)
GRID_MEMORY = 80           # bytes: a Grid row's object and its 8 more (the game's entries: SIZE above)
# A bake cell's entry in the size table is its bytes + CELL_BASE + ENTRY_MEMORY per piece entry + MATERIAL_MEMORY per material element (data element
# 0's counts; files: all 2,037 cells' rows within 18 bytes). The size table script raises an entry only by the bytes a file grew, so a cell given more
# entries needs the rest named (cell_memory): without it the game could not make the cell, and every piece listed in it went unlit (seen in
# testing, 2026-11-24: placed rooms pitch black again with their light packed into Kakariko's squares; the runner's file trace: the cell opened, its
# pictures never asked for).
CELL_BASE, ENTRY_MEMORY, MATERIAL_MEMORY = 8778, 168, 112
LIST_MEMORY = 0x400        # bytes: the Extra list's own (not measured: no game file has one; the size table script's own margin for an unknown)
_rooms = [None, None]      # [mtime, {room model type: [room]}]
_home = {}                 # (romfs, set) -> {home Hash: (cell rel, [[entries of data element 0], [of 1]])}
_unify = {}                # romfs -> {picture name: the picture the game ships for it}
UNIFY = "System/Gfx/UnifyTex.Product.100.byml.zs"


def tex(game, name):
    """the picture the game loads for a name a cell gives, or None: the file of that name, else the one System/Gfx/UnifyTex names for it (the
    makers shipped each picture once: 5,186 names point at 333 pictures, none of those names shipped itself. Files and the runner's file trace,
    2026-11-24: Kakariko child G_7_9 names `..._Child_G_7_9_d0_t0`, the game opens `..._Adult_Alternative_G_7_9_d0_t0`, as the table says.
    Every name in all 2,037 cells is one or the other)"""
    if os.path.exists(game.path(TEX.format(name))): return name
    key = game.path("")
    if key not in _unify:
        _unify[key] = dict(byml.read(game.read(UNIFY)[0])[1]) if os.path.exists(game.path(UNIFY)) else {}
    to = _unify[key].get(name)
    return str(to) if to is not None and os.path.exists(game.path(TEX.format(to))) else None


def _counts(raw):
    d = byml.read(sarc_read(raw)["bkdat.byaml"])[1]
    mes = (d.get("DataElements") or [{}])[0].get("ModelElements") or []
    return len(mes), sum(len(me.get("MaterialElements") or []) for me in mes)


def cell_memory(game, rel, data, like=None):
    """bytes of memory a bake cell this build writes needs beyond what the size table script gives it (above CELL_BASE): the growth of its
    entries and materials over the game file its row is taken from (the cell itself, else `like`, the file named for it in size_hints)"""
    base = rel if os.path.exists(game.path(rel)) else (like + ".zs" if like and os.path.exists(game.path(like + ".zs")) else None)
    n, m = _counts(data)
    if base is None: return max(0, CELL_BASE - 0x400 + ENTRY_MEMORY * n + MATERIAL_MEMORY * m)      # (a new row: its bytes + 0x400)
    n0, m0 = _counts(game.read(base)[0])
    more = ENTRY_MEMORY * (n - n0) + MATERIAL_MEMORY * (m - m0)
    return more + 32 if more > 0 else 0      # (32: the rule is within 18 bytes either way)


def rooms():
    """{room model type: [room]} of kit/rooms_full.json (read again when the file changes)"""
    try: m = os.path.getmtime(ROOMS)
    except OSError: return {}
    if _rooms[0] != m:
        with open(ROOMS, encoding="utf-8") as f: rs = json.load(f).get("rooms") or []
        by = collections.defaultdict(list)
        for r in rs:
            if isinstance(r.get("anchor"), dict) and r.get("type"): by[r["type"]].append(r)
        _rooms[:] = [m, dict(by)]
    return _rooms[1]


def rot(r):
    from .cut import rot as _rot
    return _rot([float(v) for v in (r or [0, 0, 0])])


def home_entries(game, set_name):
    """{home Hash: (cell rel, [its entries in each data element])} of a set's level-0 cells whose pictures are all in the game (tex)"""
    key = (game.path(""), set_name)
    if key not in _home:
        from .bakeentry import cells, _read
        out = {}
        for rel in cells(game, set_name).get("0", []):
            d = _read(game, rel)[1][1]
            des = d.get("DataElements") or []
            if not all(tex(game, n) for de in des for n in de.get("TextureNames") or []): continue
            for k, de in enumerate(des):
                for me in de.get("ModelElements") or []:
                    h = int(str(me["Guid"]).rsplit("_", 1)[0])
                    c = out.setdefault(h, (rel, [[] for _ in des]))
                    if c[0] == rel: c[1][k].append(me)
        _home[key] = out
        while len(_home) > 8: _home.pop(next(iter(_home)))
    return _home[key]


def match(game, b, layouts):
    """{(set id, new Hash): (home set, home Hash, home cell rel)} of the added pieces that are parts of a placed Full Room (above, 1)"""
    from .lightbake import layout_actors
    by_type = rooms()
    out = {}
    b.room_places = []      # [{set, home, origin, box, M, T}] each placed room: a home point x goes to T + M (x - origin) (probe_files)
    b.room_parts = {}       # (set id, new Hash) -> (home area, home set, the home piece {Hash, Translate, Rotate, Scale, Gyaml}): every matched part (oot/build.py plants)
    b.room_turn = {}        # (set id, new Hash) -> M, its room's turn from home (3 x 3), for each key of what this returns (files: its light directions)
    b.room_borrowed = {}    # (set id, Hash) -> (set id, the lender's Hash): pieces given BORROWED LIGHT (borrow), also keys of what this returns
    if not by_type: return out
    homes = {}
    lenders = collections.defaultdict(lambda: collections.defaultdict(list))      # room index -> type -> [lender]
    for lay in layouts.values():
        adds = [h for h, what in (getattr(b, "touched_all", {}) or {}).get(lay.id, {}).items() if what == "add"]
        if not adds: continue
        placed = collections.defaultdict(list)      # type -> [(hash, position)]
        acts = {}
        for h in adds:
            a = lay.find(h)[1]
            if a is None or not isinstance(a.get("Translate"), list): continue
            t = getattr(b, "clones", {}).get((lay.id, h)) or str(a.get("Gyaml", ""))      # (a solid copy: its base's type and model)
            acts[h] = t
            placed[t].append((h, np.array([float(v) for v in a["Translate"]])))
        for h, t in acts.items():
            a = lay.find(h)[1]
            pick = None      # (matched parts, room, home key, src, entries, origin, S, M, T): the kit room that has the most of its parts in place
            for r in by_type.get(t, ()):
                hs = (r.get("area") or r["set"], r["set"])
                if hs not in homes:
                    homes[hs] = {int(x["Hash"]): x for x in layout_actors(game, *hs) if "Hash" in x}
                src = homes[hs]
                anc = r["anchor"]
                sa = src.get(int(str(anc.get("hash")), 16)) if anc.get("hash") else None
                if sa is None: continue
                origin = np.array(r["origin"], np.float64)
                S = origin + np.array(anc["p"], np.float64)
                M = rot(a.get("Rotate")) @ rot(sa.get("Rotate")).T
                T = np.array([float(v) for v in a["Translate"]])
                if np.abs(M @ (np.array([float(v) for v in sa["Translate"]]) - S)).max() > MATCH: continue      # (the kit's anchor is this home piece)
                entries = home_entries(game, r["set"])
                parts_ = [(q, origin + np.array(q["p"], np.float64) - S) for q in r.get("parts") or [] if q.get("hash")]
                # (where the room stands, from all its parts: its main piece can sit a little off them. Seen in testing, 2026-11-24: Forest
                # Temple Room A 11 turned 1 degree, its shell 15 cm from where its 391 parts put it, so none kept the temple's light. The shift is the
                # median of each part's offset from the nearest placed piece of its type, those within FIT; kept only when it matches more parts)
                near_ = []
                for q, d in parts_:
                    want = T + M @ d
                    c = min((p - want for _hh, p in placed.get(q["type"], ())), key=lambda v: float(np.abs(v).max()), default=None)
                    if c is not None and np.abs(c).max() <= FIT: near_.append(c)
                def matched_(T_):
                    g = {h: int(str(anc["hash"]), 16)}
                    for q, d in parts_:
                        want = T_ + M @ d
                        best = min(((float(np.abs(p - want).max()), hh) for hh, p in placed.get(q["type"], ())), default=None)
                        if best and best[0] <= MATCH: g.setdefault(best[1], int(str(q["hash"]), 16))
                    return g
                got = matched_(T)
                if len(near_) >= 3:
                    T2 = T + np.median(np.array(near_), 0)
                    got2 = matched_(T2)
                    if len(got2) > len(got): got, T = got2, T2
                # (placed: the main piece and at least one other part each within MATCH of where the room puts it; a room with no other part, its
                # main piece alone. Not "most of the room": a user deletes and moves a room's switches, chests and enemies and keeps its shell.
                # Seen in testing, 2026-11-26: Gerudo Training Room 06 had 16 of its 45 parts in place, floor, walls, stairs and gutters
                # exact, and the old rule of half of them left the whole room unlit: its types turned to probe light. Each part still gets the
                # home's light only when it is itself in place)
                if len(got) < min(2, 1 + len(parts_)): continue
                if pick is None or len(got) > len(pick[0]): pick = (got, r, hs, src, entries, origin, S, M, T)
            if pick is None: continue
            got, r, hs, src, entries, origin, S, M, T = pick
            ri = len(b.room_places)
            for nh, oh in got.items():
                if oh in entries and (lay.id, nh) not in out:
                    out[(lay.id, nh)] = (r["set"], oh, entries[oh][0])
                    b.room_turn[(lay.id, nh)] = M
                    if oh in src:      # (a lender for BORROWED LIGHT: its type, where it stands, its home orientation)
                        q = lay.find(nh)[1]
                        lenders[ri][acts[nh] if nh in acts else str(q.get("Gyaml", ""))].append(
                            (np.array([float(v) for v in q["Translate"]]), nh, oh, r["set"], entries[oh][0], rot(src[oh].get("Rotate")), M))
                if oh in src: b.room_parts.setdefault((lay.id, nh), (hs[0], hs[1], src[oh]))
            b.room_places.append({"set": lay.id, "home": r["set"], "area": hs[0], "origin": origin, "box": np.array(r["box"], np.float64), "M": M,
                                  "T": T + M @ (origin - S)})
    borrow(b, layouts, out, lenders)
    return out


BORROW_MARGIN = 1.0      # metres past a placed room's box a borrower may stand. The box is the room's shell's bounds; the kit rooms' own parts stand up to
                         # 0.48 m outside it in the median room (doors and frames set in its outer walls; files, kit/rooms_full.json, 336 rooms), so a
                         # piece set against the shell's outer face still counts; one standing clear of the room does not


def borrow(b, layouts, out, lenders):
    """BORROWED LIGHT (seen in testing, 2026-11-27: an extra copy of Fire Temple room 24's own wall type covering part of its wall, near-black in
    the game). A type a placed room's part keeps baked-lit (its model stays baked: oot/objlight.py ONE MODEL, ONE WAY) leaves every other piece of that type
    reading the baked light pictures too; one that is no part of the kit room got the area's entry (oot/bakeentry.py: one spot of the nearest game piece,
    scale 0), the area's light, not the room's. So each piece the level adds that
      - is no matched part (out, b.room_parts),
      - stands inside a placed room's box (in the room's own frame, BORROW_MARGIN more each side),
      - is of the type (a solid copy: its base's, as match) of one or more of that room's matched parts with a home entry (a lender),
      - and ends up Baked: its Light choice Auto or "baked" (oot/objlight.py; "live" and "none" are left as they are),
    takes the entry of the nearest lender (by distance from where the lender stands; over every room whose box it is in; ties by the lender's Hash), its
    light directions turned by R_piece R_homepart^T (its own orientation from the lender's at home; for a part in place that is the room's M). It is
    BORROWED light: made by the makers for where the lender stood at home, so it is right only as far as the borrower stands and faces like it; it is not
    the light of where the borrower is. A borrower whose Scale differs from the home part's still borrows: the entry maps the model's own bake UVs, which
    a scale does not change. Adds to `out` (so the rest of the build treats it as a room piece: no area entry, model kept baked, Bakeable, lit)."""
    choice = getattr(b, "light_choice", None) or {}
    clones = getattr(b, "clones", {}) or {}
    for lay in layouts.values():
        rooms_here = [(ri, pl) for ri, pl in enumerate(b.room_places) if pl["set"] == lay.id and lenders.get(ri)]
        if not rooms_here: continue
        for h, what in (getattr(b, "touched_all", {}) or {}).get(lay.id, {}).items():
            key = (lay.id, h)
            if what != "add" or key in out or key in b.room_parts or choice.get(key) in ("live", "none"): continue
            a = lay.find(h)[1]
            if a is None or not isinstance(a.get("Translate"), list): continue
            t = clones.get(key) or str(a.get("Gyaml", ""))
            P = np.array([float(v) for v in a["Translate"]])
            best = None
            for ri, pl in rooms_here:
                ls = lenders[ri].get(t)
                if not ls: continue
                L = (P - pl["T"]) @ pl["M"]
                if not ((L >= pl["box"][0] - BORROW_MARGIN) & (L <= pl["box"][1] + BORROW_MARGIN)).all(): continue
                for ld in ls:
                    k_ = (float(np.linalg.norm(ld[0] - P)), ld[1])
                    if best is None or k_ < best[0]: best = (k_, ld)
            if best is None: continue
            _q, nh, oh, hset, rel, Rh, M = best[1]
            turn = rot(a.get("Rotate")) @ Rh.T
            if np.abs(turn - M).max() <= TURN_EPS: turn = M      # (as its lender stands: the same turn, so the lender's patch: no new pixels)
            out[key] = (hset, oh, rel)
            b.room_turn[key] = turn
            b.room_borrowed[key] = (lay.id, nh)


def _free_cell(want, taken, n):
    """the free (X, Z) nearest `want` within 0..n-1"""
    best = None
    for X in range(n[0]):
        for Z in range(n[1]):
            if (X, Z) in taken: continue
            d = (X - want[0]) ** 2 + (Z - want[1]) ** 2
            if best is None or d < best[0]: best = (d, (X, Z))
    return best[1] if best else None


def _pic(game, name, wanted, pics):
    """(bntxw.parse of the picture a cell's name loads, dictionary ID) or None when the game has none (tex); parsed once a build (`pics`)"""
    if name not in pics:
        from . import bntxw
        rel = TEX.format(name)
        if rel in wanted: d, did = wanted[rel][0], wanted[rel][1]
        elif tex(game, name): d, did = game.read(TEX.format(tex(game, name)))
        else: d = None
        pics[name] = (bntxw.parse(d), did) if d is not None else None
    return pics[name]


def _boxes(rects, cols, rows):
    """the 4x4-block boxes [x0, y0, x1, y1) covering the rectangles (picture pixels), MARGIN blocks round each, overlapping ones made one"""
    bs = sorted([max(0, int(x0 // 4) - MARGIN), max(0, int(y0 // 4) - MARGIN), min(cols, -int(-x1 // 4) + MARGIN), min(rows, -int(-y1 // 4) + MARGIN)]
                for x0, y0, x1, y1 in rects)
    out = []
    while bs:
        cur = bs.pop(0)
        grew = True
        while grew:
            grew = False
            keep = []
            for o in bs:
                if o[0] < cur[2] and cur[0] < o[2] and o[1] < cur[3] and cur[1] < o[3]:
                    cur = [min(cur[0], o[0]), min(cur[1], o[1]), max(cur[2], o[2]), max(cur[3], o[3])]
                    grew = True
                else: keep.append(o)
            bs = keep
        out.append(cur)
    return out


def _pack(items, cols, rows):
    """{key: (x, y)} in blocks for the (key, width, height) items, on shelves below a picture of cols x rows blocks -> (places, width, height)"""
    area = cols * rows + sum(w * h for _, w, h in items)
    width = max([cols, int(math.ceil(math.sqrt(area)))] + [w for _, w, _ in items])
    at, x, y, shelf = {}, 0, rows, 0
    for key, w, h in sorted(items, key=lambda it: (-it[2], -it[1], str(it[0]))):
        if x + w > width: x, y, shelf = 0, y + shelf, 0
        at[key] = (x, y)
        x += w
        shelf = max(shelf, h)
    return at, width, max(rows, y + shelf)


def _sizes(ps):
    """(each data element's size against the smallest's, the smallest's width, height) of a cell's pictures, or None when they are not in
    whole steps of it (2 to 1 in every game cell: files) or not in whole 4x4 blocks (all 411: files)"""
    ref = min(range(len(ps)), key=lambda k: ps[k][0][0]["width"])
    w, h = ps[ref][0][0]["width"], ps[ref][0][0]["height"]
    f = [qs[0][0]["width"] // w for qs in ps]
    for qs, fk in zip(ps, f):
        for q in qs:
            if q[0]["width"] != fk * w or q[0]["height"] != fk * h or q[0]["width"] % 4 or q[0]["height"] % 4: return None
    return f, w, h


TURN_EPS = 1e-6    # a room whose turn from home is within this of none (each matrix entry) keeps its light pictures' blocks as they are
DIR_TYPE = 5       # the data element whose BC7 pictures are light directions (`..._d1_shgi0_un3`: oot/bake.py)
BC7 = 0x20         # a picture format's kind (format >> 8: oot/bntx.py BC)
SH_AXES = [1, 2, 0]      # the world axis (x 0, y 1, z 2) in each of a direction picture's R, G, B: (y, z, x), as the probes' order-1 terms (L1 below)


def _turn_key(M):
    """() for a room as it stood at home, else its turn (a hashable key: patches are made per home cell and turn)"""
    if M is None: return ()
    M = np.asarray(M, np.float64)
    return () if np.abs(M - np.eye(3)).max() <= TURN_EPS else tuple(float(v) for v in M.ravel())


def turn_directions(blocks, M):
    """BC7 blocks (n, 16) of a light direction picture (each texel's R, G, B = 0.5 + 0.5 d, d in world axes in the order SH_AXES) with every
    direction turned by M (a home direction d goes to M d, as a home point x goes to T + M (x - origin): match; probe_files turns the probes'
    order-1 terms the same way) -> (n, 16) uint8. Each distinct block decoded and encoded once (oot/texcodec.py BC7)."""
    from . import texcodec
    b = np.ascontiguousarray(np.asarray(blocks, np.uint8).reshape(-1, 16))
    if not len(b): return b.copy()
    u, inv = np.unique(b.view(np.dtype((np.void, 16))).ravel(), return_inverse=True)
    t = texcodec.bc7_decode(u.tobytes())
    s = t[..., :3].astype(np.float64) * (2.0 / 255.0) - 1.0
    d = np.empty_like(s)
    d[..., SH_AXES] = s      # (stored order -> x, y, z)
    d = d @ np.asarray(M, np.float64).T
    v = np.clip(np.rint((0.5 + 0.5 * d[..., SH_AXES]) * 255.0), 0, 255).astype(np.uint8)
    enc = np.frombuffer(texcodec.bc7_encode(v), np.uint8).reshape(-1, 16)
    return enc[inv.ravel()]


TURN_KEPT = 1      # this code's version for turned patches kept on disk (turn_directions above and _turn_patches below): BUMP IT when what they make
                   # from the same blocks and turn can change. The encoder has its own (oot/texcodec.py BC7_ENCODER)
TURN_KEPT_MB = 256      # the kept patches' cap on disk (cache/roomturn), least recently used dropped first: see _kept_trim
_TURN_KEPT_AGE = 3600.0      # (a .part file older than this (seconds) is a write that died: taken away by _kept_trim)


def _kept_on():
    """turned patches kept between builds (cache/roomturn): ZMAKER_ROOMTURN_KEEP=0 makes every one again (the same bytes: the encoder is deterministic)"""
    return os.environ.get("ZMAKER_ROOMTURN_KEEP", "1") != "0"


def _kept_folder():
    """cache/roomturn/<stamp>. A kept patch is keyed by its own home blocks' bytes (a hash: the very input, whichever game folder, file or edit of
    the build it came from, so two game folders cannot be confused and an edited picture cannot be served an old patch), its shape and the turn's
    nine numbers exactly (the (home cell, turn) key's own floats). The stamp: TURN_KEPT, the encoder's version and the search it is set to."""
    from . import kept, texcodec
    return kept.folder("roomturn", f"v{TURN_KEPT}", f"bc7 v{texcodec.BC7_ENCODER} {texcodec.BC7_TUNE}")


def _kept_key(a, tk):
    import hashlib
    h = hashlib.sha1(np.ascontiguousarray(a).tobytes())
    h.update(repr((a.shape, tk)).encode())      # (repr of a float gives it back exactly)
    return h.hexdigest() + ".bin"


def _kept_trim(folder, cap=None):
    """the folder under `cap` bytes (TURN_KEPT_MB): the least recently used dropped first (a kept patch's time is set when it is used), to 90 % of the
    cap. Safe with another build at work in it: a file gone or in use is passed by, and a reader finding none makes it again."""
    import time
    cap = TURN_KEPT_MB << 20 if cap is None else cap
    files, total, now = [], 0, time.time()
    try:
        with os.scandir(folder) as it:
            for e in it:
                try: st = e.stat()
                except OSError: continue
                if e.name.endswith(".part"):
                    if now - st.st_mtime > _TURN_KEPT_AGE:
                        try: os.remove(e.path)
                        except OSError: pass
                    continue
                files.append((st.st_mtime, e.path, st.st_size))
                total += st.st_size
    except OSError:
        return
    if total <= cap: return
    for _t, path, size in sorted(files):
        if total <= cap * 0.9: break
        try: os.remove(path)
        except OSError: continue
        total -= size


def _turn_patches(lst, cache=None, kept_=None):
    """{key: turned blocks} of [(key, turn key, blocks (rows, cols, 16) of a direction picture, what they are)]: one decode and encode per
    turn. cache: {(what they are, turn key): turned blocks} kept for a build (files): the child and adult sets of an area take the same patches.
    kept_: the folder of patches kept between builds (_kept_folder; None: none), read before turning and written after"""
    cache = {} if cache is None else cache
    by = collections.defaultdict(list)
    out = {}
    from . import kept
    for key, tk, a, what in lst:
        if (what, tk) in cache:
            out[key] = cache[(what, tk)]
            continue
        k_ = None
        if kept_ is not None:
            k_ = _kept_key(a, tk)
            raw = kept.get(kept_, k_)
            if raw is not None and len(raw) == a.size:      # (a short or broken one: made again, and written again below)
                try: os.utime(os.path.join(kept_, k_))      # (its use: least recently used is dropped first)
                except OSError: pass
                out[key] = cache[(what, tk)] = np.frombuffer(raw, np.uint8).reshape(a.shape)
                continue
        by[tk].append((key, a, what, k_))
    for tk, items in by.items():
        new = turn_directions(np.concatenate([a.reshape(-1, 16) for _, a, _, _ in items]), np.array(tk).reshape(3, 3))
        o = 0
        for key, a, what, k_ in items:
            n = a.shape[0] * a.shape[1]
            out[key] = cache[(what, tk)] = new[o:o + n].reshape(a.shape)
            if k_ is not None: kept.put(kept_, k_, np.ascontiguousarray(out[key]).tobytes())
            o += n
    return out


def _is_dir(de, pic):
    return int(de.get("DataType", -1)) == DIR_TYPE and pic["format"] >> 8 == BC7


def _square(game, lay, xz, pcs, wanted, pics, turns=None, turned_cache=None, kept_=None):
    """a host 125 m square's cell with the placed rooms' entries put in, and its pictures with their patches packed in (SQUARES above)
    -> ([files], report), or None when it cannot take them (its cell lists pieces whose pictures are not in the game).
    pcs: [(new Hash, home Hash, home set)]; turns: {new Hash: its room's turn M} (match: b.room_turn)"""
    from . import bntxw
    rel = f"Bake/Scene/{lay.name}_G_{xz[0]}_{xz[1]}.bkres.zs"
    in_game = os.path.exists(game.path(rel))
    if rel in wanted: raw, did = wanted[rel][0], wanted[rel][1]
    elif in_game: raw, did = game.read(rel)
    else: raw, did = None, None
    homes = collections.defaultdict(list)      # (home cell rel, turn key) -> [(new hash, home hash, home set)]: rooms turned apart get patches apart
    for nh, oh, hset in pcs:
        homes[(home_entries(game, hset)[oh][0], _turn_key((turns or {}).get(nh)))].append((nh, oh, hset))
    first = sorted(homes)[0][0]
    home_rels = sorted({hk[0] for hk in homes})
    if raw is not None:
        arc = sarc_read(raw)
        v, d, be = byml.read(arc["bkdat.byaml"])
    else:      # (a square the set has no cell for: a new one, its fields as the home cell has them)
        arc = {}
        v, hd, be = _read(game, first)[1]
        d = {k: copy.deepcopy(x) for k, x in hd.items() if k != "DataElements"}
        if "LevelOfDetail" in d: d["LevelOfDetail"] = type(d["LevelOfDetail"])(0)
        d["DataElements"] = [dict({k: copy.deepcopy(x) for k, x in de.items() if k != "ModelElements"}, ModelElements=[]) for de in hd["DataElements"]]
        did = game.read(first)[1]
    des = d["DataElements"]
    has = any(de.get("ModelElements") for de in des)
    host = [[_pic(game, n, wanted, pics) for n in de.get("TextureNames") or []] for de in des] if has else None
    if has and any(p is None for ps in host for p in ps): return None
    hpics, got = {}, {}
    for hrel in home_rels:
        hd = _read(game, hrel)[1][1]
        if len(hd["DataElements"]) != len(des) or any(int(a.get("DataType", -1)) != int(b_.get("DataType", -1)) for a, b_ in zip(hd["DataElements"], des)):
            return None
        hpics[hrel] = [[_pic(game, n, wanted, pics) for n in de.get("TextureNames") or []] for de in hd["DataElements"]]
        got[hrel] = _sizes(hpics[hrel])
        if got[hrel] is None: return None
    f = got[first][0]
    fmts = [[(q[0]["format"], q[0]["layers"], q[0]["channels"]) for q in qs] for qs in hpics[first]]
    if any(g_[0] != f for g_ in got.values()) or any([[(q[0]["format"], q[0]["layers"], q[0]["channels"]) for q in qs] for qs in ps] != fmts
                                                    for ps in hpics.values()): return None
    if has:
        hs = _sizes(host)
        if hs is None or hs[0] != f or [[(q[0]["format"], q[0]["layers"], q[0]["channels"]) for q in qs] for qs in host] != fmts: return None
        hw, hh = hs[1], hs[2]
    else: hw = hh = 0
    # the patches: per home cell and turn, the blocks round each needed piece's rectangles (in the smallest pictures' pixels)
    items, where = [], {}      # ((home rel, turn key), box index) -> box
    for hk, pl in sorted(homes.items()):
        hrel = hk[0]
        W, H = got[hrel][1], got[hrel][2]
        ents = home_entries(game, pl[0][2])
        rects = set()
        for _, oh, _ in pl:
            for k in range(len(des)):
                for me in ents[oh][1][k]:
                    for m in me["MaterialElements"]:
                        o, sc = m["TexcoordOffset"], m["TexcoordScale"]
                        xs = sorted((float(o["X"]) * W, (float(o["X"]) + float(sc["X"])) * W))
                        ys = sorted((float(o["Y"]) * H, (float(o["Y"]) + float(sc["Y"])) * H))
                        rects.add((xs[0], ys[0], xs[1], ys[1]))
        for i, bx in enumerate(_boxes(rects, W // 4, H // 4)):
            where[(hk, i)] = bx
            items.append(((hk, i), bx[2] - bx[0], bx[3] - bx[1]))
    at, cols, rows = _pack(items, hw // 4, hh // 4)
    nw, nh_ = cols * 4, rows * 4
    if max(nw, nh_) * max(f) > MAX_SIDE: return None
    # a turned room's patches of the direction pictures: their directions turned with the room (turn_directions), all of one turn at once
    turned = _turn_patches([((hk, i, k, t, li), hk[1], sb[bx[1] * f[k]:bx[3] * f[k], bx[0] * f[k]:bx[2] * f[k]],
                             (src[0]["name"], li, f[k], tuple(bx)))
                            for (hk, i), bx in where.items() if hk[1]
                            for k, de in enumerate(des) for t, src in enumerate(hpics[hk[0]][k]) if _is_dir(de, src[0])
                            for li, sb in enumerate(src[0]["blocks"])], turned_cache, kept_)
    # the new pictures: the host's at the corner, each patch's blocks copied as they are (a turned room's direction patches: as turned)
    m_ = re.compile(r"^RBake_Scene_.*_G1?_\d+_\d+_(.+)$")
    names, out = [], []
    for k, de in enumerate(des):
        ns = []
        for t, src in enumerate(hpics[first][k]):
            p0 = src[0]
            mm = m_.match(p0["name"])
            name = f"RBake_Scene_{lay.name}_{NAME}_{xz[0]}_{xz[1]}_{mm.group(1) if mm else f'{k}_{t}'}"
            fk, bp = f[k], p0["blocks"][0].shape[2]
            layers = []
            for li in range(p0["layers"]):
                a = np.zeros((rows * fk, cols * fk, bp), np.uint8)
                if has:
                    hb = host[k][t][0]["blocks"][li]
                    a[:hb.shape[0], :hb.shape[1]] = hb
                for (hk, i), (x, y) in at.items():
                    bx = where[(hk, i)]
                    piece = turned.get((hk, i, k, t, li))
                    if piece is None: piece = hpics[hk[0]][k][t][0]["blocks"][li][bx[1] * fk:bx[3] * fk, bx[0] * fk:bx[2] * fk]
                    a[y * fk:(y + bx[3] - bx[1]) * fk, x * fk:(x + bx[2] - bx[0]) * fk] = piece
                layers.append(a)
            like = host[k][t] if has else src
            out.append({"path": TEX.format(name), "data": bntxw.build(name, p0["format"], nw * fk, nh_ * fk, layers, p0["channels"], p0["dim"]),
                        "dict_id": like[1], "original_size": None, "like": TEX.format(like[0]["name"])[:-3]})
            ns.append(name)
        names.append(ns)
    # the entries: the host's own, their rectangles where they now are in the larger pictures; the rooms' pieces', where their patches went
    have = {str(me["Guid"]) for de in des for me in de.get("ModelElements") or []}
    for k, de in enumerate(des):
        mes = []
        for me in de.get("ModelElements") or []:
            for m in me["MaterialElements"]:
                for ax, full, new in (("X", hw, nw), ("Y", hh, nh_)):
                    m["TexcoordOffset"][ax] = _fl(m["TexcoordOffset"][ax], float(m["TexcoordOffset"][ax]) * full / new)
                    m["TexcoordScale"][ax] = _fl(m["TexcoordScale"][ax], float(m["TexcoordScale"][ax]) * full / new)
            mes.append(me)
        for hk, pl in sorted(homes.items()):
            hrel = hk[0]
            W, H = got[hrel][1], got[hrel][2]
            ents = home_entries(game, pl[0][2])
            boxes = [(key[1], bx) for key, bx in where.items() if key[0] == hk]
            for nh, oh, _ in pl:
                for me in ents[oh][1][k]:
                    me = copy.deepcopy(me)
                    me["Guid"] = f"{nh}_{str(me['Guid']).rsplit('_', 1)[1]}"
                    if me["Guid"] in have: continue
                    for m in me["MaterialElements"]:
                        o, sc = m["TexcoordOffset"], m["TexcoordScale"]
                        px, py, sx, sy = float(o["X"]) * W, float(o["Y"]) * H, float(sc["X"]) * W, float(sc["Y"]) * H
                        i, bx = next((i, bx) for i, bx in boxes if bx[0] * 4 <= min(px, px + sx) + 1e-3 and bx[1] * 4 <= min(py, py + sy) + 1e-3
                                     and max(px, px + sx) <= bx[2] * 4 + 1e-3 and max(py, py + sy) <= bx[3] * 4 + 1e-3)
                        x, y = at[(hk, i)]
                        o["X"] = _fl(o["X"], (px + 4 * (x - bx[0])) / nw)
                        o["Y"] = _fl(o["Y"], (py + 4 * (y - bx[1])) / nh_)
                        sc["X"] = _fl(sc["X"], sx / nw)
                        sc["Y"] = _fl(sc["Y"], sy / nh_)
                    mes.append(me)
        de["ModelElements"] = sorted(mes, key=lambda me: str(me["Guid"]))      # (text order, as the game keeps them)
        tn = de.get("TextureNames")
        de["TextureNames"] = type(tn)(names[k]) if isinstance(tn, list) else names[k]
    arc = dict(arc)
    arc["bkdat.byaml"] = byml.write(d, v, be)
    cell = {"path": rel, "data": sarc_write(arc), "dict_id": did, "original_size": len(game.read(rel)[0]) if in_game else None}
    if not in_game: cell["like"] = first[:-3]
    return [cell] + out, {"cell": rel, "square": list(xz), "new": not in_game, "pieces": len(pcs), "patches": len(items),
                          "picture": [nw, nh_], "was": [hw, hh], "homes": sorted({h.split("/")[-1][:-9] for h in home_rels}),
                          "turnedBlocks": sum(a.shape[0] * a.shape[1] for a in turned.values())}


def _fl(template, x):
    return type(template)(x) if isinstance(template, float) else x


def _extra_cells(game, lay, cells_, taken, n, half, wanted=None, pics=None, turned_cache=None, kept_=None):
    """the fallback: a cell of its own per (set, home cell, turn), listed as an Extra row -> ([files], [rows], [report], [done keys]).
    cells_: {(home cell rel, turn key): [pieces]}. The cell names the home's pictures; a turned room's direction pictures are its own: the home's
    with the blocks round its pieces' rectangles turned (turn_directions), the rest as they are."""
    from . import bntxw
    out, rows, report, done = [], [], [], []
    wanted = wanted if wanted is not None else {}
    pics = pics if pics is not None else {}
    for (rel, tk), pcs in sorted(cells_.items()):
        entries = home_entries(game, pcs[0][2])
        hv, hd, hbe = _read(game, rel)[1]
        P = np.array([[float(x) for x in lay.find(nh)[1]["Translate"]] for nh, _, _ in pcs])
        mid = P.mean(0)
        want = (int((mid[0] + half["X"]) // CELL), int((mid[2] + half["Z"]) // CELL))
        xz = _free_cell(want, taken, n)
        if xz is None: continue
        taken.add(xz)
        cx, cz = xz[0] * CELL + CELL / 2 - half["X"], xz[1] * CELL + CELL / 2 - half["Z"]
        reach = float(np.sqrt((P[:, 0] - cx) ** 2 + (P[:, 2] - cz) ** 2).max())
        new = {k: copy.deepcopy(v_) for k, v_ in hd.items() if k != "DataElements"}
        if "LevelOfDetail" in new: new["LevelOfDetail"] = type(new["LevelOfDetail"])(0)
        des = []
        for k, de in enumerate(hd["DataElements"]):
            nde = {kk: copy.deepcopy(vv) for kk, vv in de.items() if kk != "ModelElements"}
            mes = []
            for nh, oh, _ in pcs:
                for me in entries[oh][1][k]:
                    me = copy.deepcopy(me)
                    me["Guid"] = f"{nh}_{str(me['Guid']).rsplit('_', 1)[1]}"
                    mes.append(me)
            nde["ModelElements"] = sorted(mes, key=lambda me: str(me["Guid"]))      # (text order, as the game keeps them)
            des.append(nde)
        new["DataElements"] = des
        texs, nturned = [], 0
        if tk:      # (a turned room: its direction pictures its own, turned round its pieces)
            m_ = re.compile(r"^RBake_Scene_.*_G1?_\d+_\d+_(.+)$")
            for k, de in enumerate(des):
                names_ = list(de.get("TextureNames") or [])
                for t, nm in enumerate(names_):
                    p = _pic(game, nm, wanted, pics)
                    if p is None or not _is_dir(de, p[0]): continue
                    p0 = p[0]
                    W, H = p0["width"], p0["height"]
                    rects = set()
                    for me in de["ModelElements"]:
                        for m in me["MaterialElements"]:
                            o, sc = m["TexcoordOffset"], m["TexcoordScale"]
                            xs = sorted((float(o["X"]) * W, (float(o["X"]) + float(sc["X"])) * W))
                            ys = sorted((float(o["Y"]) * H, (float(o["Y"]) + float(sc["Y"])) * H))
                            rects.add((xs[0], ys[0], xs[1], ys[1]))
                    bxs = _boxes(rects, W // 4, H // 4)
                    layers = [bl.copy() for bl in p0["blocks"]]
                    tb = _turn_patches([((i, li), tk, layers[li][bx[1]:bx[3], bx[0]:bx[2]], (p0["name"], li, 1, tuple(bx)))
                                        for i, bx in enumerate(bxs) for li in range(len(layers))], turned_cache, kept_)
                    for (i, li), a in tb.items():
                        bx = bxs[i]
                        layers[li][bx[1]:bx[3], bx[0]:bx[2]] = a
                        nturned += a.shape[0] * a.shape[1]
                    mm = m_.match(p0["name"])
                    name = f"RBake_Scene_{lay.name}_{NAME}_{xz[0]}_{xz[1]}_{mm.group(1) if mm else f'{k}_{t}'}"
                    texs.append({"path": TEX.format(name), "data": bntxw.build(name, p0["format"], W, H, layers, p0["channels"], p0["dim"]),
                                 "dict_id": p[1], "original_size": None, "like": TEX.format(p0["name"])[:-3]})
                    names_[t] = name
                tn = de.get("TextureNames")
                if names_ != list(tn or []): de["TextureNames"] = type(tn)(names_) if isinstance(tn, list) else names_
        path = f"Bake/Scene/{lay.name}_{NAME}_{xz[0]}_{xz[1]}.bkres.zs"
        out.append({"path": path, "data": sarc_write({"bkdat.byaml": byml.write(new, hv, hbe)}), "dict_id": game.read(rel)[1], "original_size": None,
                    "like": rel[:-3]})
        out += texs
        rows.append({"LoadDistance": float(math.ceil(reach + VIEW)), "Name": NAME, "X": int(xz[0]), "Z": int(xz[1])})
        report.append({"cell": path, "extra": True, "home": rel.split("/")[-1][:-9], "pieces": len(pcs), "X": xz[0], "Z": xz[1],
                       "loadDistance": rows[-1]["LoadDistance"], "turnedBlocks": nturned})
        done.append((rel, tk))
    return out, rows, report, done


def files(game, b, layouts, matched, wanted):
    """each placed room's pieces' light put in the set's own 125 m squares (SQUARES above), else in a cell of its own listed as an Extra row ->
    ([{path, data, dict_id, original_size, like?, extra?}], report, relaid set ids, the (set id, Hash) of the pieces given their room's light).
    Run after every other part of the build that writes the set's bake cells (oot/bakeentry.py): their entries are kept (`wanted`)."""
    from . import env
    out, report, relaid, lit = [], [], set(), set()
    pics, mine, turned_cache = {}, {}, {}
    kept_ = None
    if _kept_on():      # (turned patches kept between builds: a Play build again turns none of them again)
        try: kept_ = _kept_folder()
        except OSError: kept_ = None
    borrowed = getattr(b, "room_borrowed", None) or {}
    seen = dict(wanted)      # (what is built so far, with this step's own files over it: two sets of rooms in one square pack onto each other)
    by_set = collections.defaultdict(list)      # set id -> [(new hash, home hash, home set)]
    for (sid, nh), (hset, oh, rel) in sorted(matched.items()):
        by_set[sid].append((nh, oh, hset))
    for sid, pcs in sorted(by_set.items()):
        lay = layouts[sid]
        banc = env.read(game, f"Banc/GameBancParam/{lay.name}.game__banc__GameBancParam.bgyml") or {}
        lo, hi = banc.get("WorldAabbMin") or {}, banc.get("WorldAabbMax") or {}
        if not all(k in lo and k in hi for k in ("X", "Z")): continue
        half = {k: (float(hi[k]) - float(lo[k])) / 2 for k in ("X", "Z")}
        n = (int((float(hi["X"]) - float(lo["X"])) // CELL), int((float(hi["Z"]) - float(lo["Z"])) // CELL))
        if n[0] < 1 or n[1] < 1: continue
        crel = CONFIG.format(lay.name)
        if crel in seen: craw = seen[crel][0]
        elif os.path.exists(game.path(crel)): craw = game.read(crel)[0]
        else: continue
        v, conf, be = byml.read(craw)
        grid = list(conf.get("Grid") or [])
        extra = list(conf.get("Extra") or [])
        squares = collections.defaultdict(list)      # (X, Z) -> [pieces]: the 125 m square each piece stands in (as the game's own: SQUARES)
        for p in pcs:
            t = lay.find(p[0])[1]["Translate"]
            squares[tuple(min(max(int((float(t[i]) + half[ax]) // CELL), 0), n[j] - 1) for j, (i, ax) in enumerate(((0, "X"), (2, "Z"))))].append(p)
        turns = {nh: M for (s_, nh), M in (getattr(b, "room_turn", None) or {}).items() if s_ == sid}      # (new Hash -> its room's turn)
        rest = collections.defaultdict(list)      # (home cell rel, turn key) -> [pieces] no square could take
        new_rows, done = [], []
        listed = {(int(r["X"]), int(r["Z"])) for r in grid}
        for xz, sp in sorted(squares.items()):
            got = _square(game, lay, xz, sp, seen, pics, turns, turned_cache, kept_)
            if got is None:
                for p in sp: rest[(home_entries(game, p[2])[p[1]][0], _turn_key(turns.get(p[0])))].append(p)
                continue
            fs, rep = got
            rep["borrowed"] = sum(1 for p in sp if (sid, p[0]) in borrowed)      # (pieces with BORROWED LIGHT: borrow)
            for f_ in fs:
                mine[f_["path"]] = f_
                seen[f_["path"]] = (f_["data"], f_["dict_id"], f_["original_size"])
                pics.pop(f_["path"][4:-8], None)
            if xz not in listed:
                row = copy.deepcopy(grid[0]) if grid else {"LoadDistance": 0.0, "X": 0, "Z": 0}
                row["LoadDistance"], row["X"], row["Z"] = type(row["LoadDistance"])(0), type(row["X"])(xz[0]), type(row["Z"])(xz[1])
                new_rows.append(row)
                listed.add(xz)
                rep["gridRow"] = True
            report.append(dict(rep, set=sid))
            done += sp
        if rest:
            fs, rows, rep, keys = _extra_cells(game, lay, rest, {(int(e["X"]), int(e["Z"])) for e in extra}, n, half, seen, pics, turned_cache, kept_)
            for f_ in fs: mine[f_["path"]] = f_
            extra += rows
            for r, key in zip(rep, keys): r["borrowed"] = sum(1 for p in rest[key] if (sid, p[0]) in borrowed)
            report += [dict(r, set=sid) for r in rep]
            done += [p for key in keys for p in rest[key]]
        for nh, _, _ in done:
            lit.add((sid, nh))
            a = lay.find(nh)[1]
            if a.get("Bakeable") is not True:
                a["Bakeable"] = True
                relaid.add(sid)
        if not new_rows and len(extra) == len(conf.get("Extra") or []): continue
        conf = dict(conf)
        if new_rows:
            keys = [(int(r["X"]), int(r["Z"])) for r in grid]
            grid = grid + new_rows
            if keys == sorted(keys): grid.sort(key=lambda r: (int(r["X"]), int(r["Z"])))      # (the game's lists are in X, Z order)
            conf["Grid"] = grid
        if len(extra) != len(conf.get("Extra") or []): conf["Extra"] = extra
        more = GRID_MEMORY * len(new_rows) + ((ROW_MEMORY * len(extra) + LIST_MEMORY) if extra else 0)
        mine[crel] = {"path": crel, "data": byml.write(conf, v, be), "dict_id": None,
                      "original_size": len(game.read(crel)[0]) if os.path.exists(game.path(crel)) else None, "extra": more}
    if kept_ is not None: _kept_trim(kept_)
    return list(mine.values()), report, relaid, lit


L1 = ((12, 4, 8), (13, 5, 9), (14, 6, 10), (15, 7, 11), (25, 19, 22), (26, 20, 23), (27, 21, 24))      # (x, y, z) of each order-1 term (oot/bake.py layout)


def _home_probe(game, home, pt, level, bricks):
    """(28 values, flags of the corner with the most weight) of the home set's probes at pt, or None; as oot/bake.py probes_at"""
    from . import bake
    meta = bricks.setdefault((home, "meta"), bake._probe_meta(game, home))
    if meta is None: return None
    rel = (np.asarray(pt, np.float64) - meta["origin"]) / meta["size"]
    bi = np.floor(rel).astype(int)
    if (bi < 0).any() or (bi >= meta["bricks"]).any(): return None
    key = (home, level) + tuple(bi)
    if key not in bricks: bricks[key] = bake._brick(game, home, *bi, level)
    br = bricks[key]
    if br is None: return None
    n = br["n"]
    t = (rel - bi) * n
    c = np.minimum(np.floor(t).astype(int), n - 1)
    ci = c[0] + c[1] * n + c[2] * n * n
    bx, by_, bz, bs = br["box"][ci]
    f = np.clip(np.array([bx, by_, bz]) + (t - c) * bs, 0, 1)      # (the cell's place in its leaf: oot/bake.py LEAVES)
    acc, wsum, top = np.zeros(28), 0.0, (-1.0, 0)
    for k in range(8):
        w = (f[0] if k & 1 else 1 - f[0]) * (f[1] if k & 2 else 1 - f[1]) * (f[2] if k & 4 else 1 - f[2])
        pi = br["corners"][ci][k]
        if w <= 0 or pi >= len(br["sh"]) or br["flags"][pi] & 2: continue
        acc += w * br["sh"][pi]
        wsum += w
        if w > top[0]: top = (w, int(br["flags"][pi]))
    return (acc / wsum, top[1]) if wsum > 1e-4 else None


def probe_files(game, b, layouts, wanted):
    """the set's probe bricks with each placed room's probes from its home (above, 5) -> ([{path, data, dict_id, original_size}], probes changed)"""
    import struct
    from . import bake
    from .probes import _records
    places = getattr(b, "room_places", None) or []
    out, changed, home_bricks = {}, 0, {}
    for pl in places:
        lay = layouts[pl["set"]]
        meta = bake._probe_meta(game, lay.name)
        if meta is None: continue
        lo, hi = pl["box"]
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        W = pl["T"] + corners @ pl["M"].T      # (the box's corners where the room stands)
        b0 = np.floor((W.min(0) - meta["origin"]) / meta["size"]).astype(int)
        b1 = np.floor((W.max(0) - meta["origin"]) / meta["size"]).astype(int)
        Mi = pl["M"].T
        for level in (0, 1, 2):
            for i in range(max(b0[0], 0), min(b1[0], meta["bricks"][0] - 1) + 1):
                for j in range(max(b0[1], 0), min(b1[1], meta["bricks"][1] - 1) + 1):
                    for k in range(max(b0[2], 0), min(b1[2], meta["bricks"][2] - 1) + 1):
                        rel = f"Bake/Probe/Scene/{lay.name}/X{i}_Y{j}_Z{k}_{level}.bkprb.zs"
                        if rel in out: d, did = out[rel]
                        elif rel in wanted: d, did = bytearray(wanted[rel][0]), wanted[rel][1]
                        elif os.path.exists(game.path(rel)): d, did = game.read(rel); d = bytearray(d)
                        else: continue
                        at, cnt = _records(d)
                        R = np.frombuffer(bytes(d[at:at + 72 * cnt]), np.uint8).reshape(cnt, 72)
                        P = R[:, :12].copy().view(np.float32).astype(np.float64)
                        L = (P - pl["T"]) @ Mi.T      # (each probe in the room's own frame, from its middle)
                        inside = np.nonzero(((L >= lo) & (L <= hi)).all(1))[0]
                        hit = False
                        for p in inside:
                            got = _home_probe(game, pl["home"], pl["origin"] + L[p], level, home_bricks)
                            if got is None: continue
                            v, flags = got
                            v = v.copy()
                            for tx, ty, tz in L1:
                                v[[tx, ty, tz]] = pl["M"] @ v[[tx, ty, tz]]
                            o = at + 72 * int(p)
                            struct.pack_into("<I", d, o + 12, flags)
                            d[o + 16:o + 72] = v.astype("<f2").tobytes()
                            changed += 1
                            hit = True
                        if hit or rel in out: out[rel] = (d, did)
    files_ = [{"path": rel, "data": bytes(d), "dict_id": did, "original_size": len(game.read(rel)[0])} for rel, (d, did) in out.items()
              if bytes(d) != (wanted[rel][0] if rel in wanted else game.read(rel)[0])]
    return files_, changed


def room_value(game, pl, P, level, home_bricks):
    """(sh m x 28, flags m) of a placed room's home light at world points P (oot/probegrid.py 2): each point in the room's own frame, kept inside
    its box, read from its home set's probes at that level or the next coarser one the place has (codes 1, 2), the order-1 terms turned with the room.
    A point whose home has no probe there takes the mean of those that have (none: 0, the game's own unlit value)."""
    lo, hi = pl["box"]
    L = np.clip((np.asarray(P, np.float64) - pl["T"]) @ pl["M"], lo, hi)
    sh, fl, got_ = np.zeros((len(L), 28), np.float32), np.zeros(len(L), np.uint32), np.zeros(len(L), bool)
    for i, q in enumerate(L):
        for lev in range(min(level, 2), 3):
            g = _home_probe(game, pl["home"], pl["origin"] + q, lev, home_bricks)
            if g is None: continue
            v = g[0].copy()
            for tx, ty, tz in L1:
                v[[tx, ty, tz]] = pl["M"] @ v[[tx, ty, tz]]
            sh[i], fl[i], got_[i] = v, g[1] & ~2, True
            break
    if got_.any() and not got_.all(): sh[~got_] = sh[got_].mean(0)
    return sh, fl


def grow_probes(game, b, layouts, wanted):
    """oot/probegrid.py: each set's probe grid grown over the placed rooms outside it -> ([files], [reports], [paths to drop from wanted])"""
    from . import probegrid
    places = getattr(b, "room_places", None) or []
    by_set = collections.defaultdict(list)
    for pl in places: by_set[pl["set"]].append(pl)
    out, reps, drop, home_bricks = [], [], [], {}
    for sid, pls in by_set.items():
        name = layouts[sid].name
        fs, rep = probegrid.grow(game, name, pls, wanted, lambda pl, P, lev: room_value(game, pl, P, lev, home_bricks), None)
        if rep is None: continue
        out += fs
        reps.append(rep)
        drop += rep.pop("drop")
    return out, reps, drop

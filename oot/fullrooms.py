r"""FULL ROOMS: each of the game's room models (Room A 02 of the Forest Temple...) as one object with everything the game puts in it: its doors and
door frames, windows, enemies, chests, pots, switches, torches and scenery. A design decision, 2026-11-23: every room again, this time with
everything it comes with by default (all doors, enemies and objects in one piece), leaving out its scripts and other scene data that would be complex to
carry over; while it is lined up in the editor, the middle of the room is where the cursor is.

WHICH ROOMS (files): every placement of a room model (`Land_<Dungeon>_Room<n>_<L>_<nn>`) in every set of every area. A model with words after its
number (`_Wall`, `_Corridor`, `_ceilSpiderWeb`) is a part of the room of the same name, when that room is placed in the set; else a room of its own.
The same room at the same place in a Child and an Adult set is one object when both hold the same things, else one each, named for its age.
The other dungeons name their rooms otherwise (files, 2026-11-24; `room_of`, NUMBERED, SINGLE). A model's number there is its room prefab's
(`<Dungeon>_Level_Room_NN_Prefab`, the game's room with its DungeonRoomID, anchor and doorway boxes): the Fire Temple's `05_Floor_A_07`, Dodongo's
Cavern's `05_Floor_A_01` and `Room_05_Wall_A_01`, the Spirit Temple's and the Training Ground's `RoomFloor_A_05`, the Water Temple's `Room_12_A_01`.
The makers reused parts of one room in others (the Fire Temple's `00_Pillar_A_09`, 104 times; the Spirit Temple's `RoomBorder_A_01`, 33), so the
models of one number that touch are that room only where the game's own room is (`_proven`: its anchor, a doorway box or a piece numbered for it
stands inside them); the rest are plain pieces where they stand. In a boss stage (no room data) a group with a floor of its own is a room. Every
room of Jabu-Jabu (`Ceiling_A_08`: the skin of room 1), of the Ice Cavern (`Floor_A_02`) and of the Thieves' Hideout (`Gerudo_FortressRoom_A_01`,
the office, the pot room) is one model; the Forest Temple's twisted corridors are working objects (`Obj_ForestTemple_TwistedCorridor_A_01`). A
one-model room round one Room-named room is that room (Jabu-Jabu's `Room_A_05`, its floor, inside `Ceiling_A_39`: both the game's room 5).

WHAT IS IN A ROOM (files: the game's own collision): what stands inside the room, on its floor. Each room's collision triangles are read from the
area's baked bodies (Phive/StaticCompoundBody/<area>/<set>_X*_Z*.bphsc, oot/baked.py `surfaces`, by the room's Hash). A piece is only ever in a room
whose own collision box holds it (INSIDE: 1 m out at most, a door frame on its wall). Among those, it belongs to the room whose floor a ray straight
down from it meets first (from 0.3 m above its origin: a pot stands on the floor; a floor faces up, so the back of a ceiling below does not count);
one with nothing below (a lamp hung from the ceiling) to the room whose ceiling it meets first straight up. A doorway piece (a door, its frame, a
shutter, bars, a window, stained glass) belongs to every room it opens onto: the same rule 1.5 m out from it along its own X and Z (a door faces
along its X: `_axes`). A piece no ray finds a room for goes where what it stands on went (a barnacle on a pillar), else to the smallest room whose
box holds it, else to none (counted in `left`). A room whose own collision has no ceiling over its floor (the Ice Cavern's floors, 1 m tall)
reaches up to the first surface facing down over its floor, 2 m up at least, of any collision (`roof`): its icicles, snow and walls come in.
The game's own rooms are not these boxes (files, 2026-11-24): a dungeon room is an AiGroup `<Dungeon>_Level_Room_NN_Prefab` with `DungeonRoomID`,
its `DungeonRoomCenterAnchor` (the room's middle: the map, an enemy's home) and its `DungeonRoomArea` boxes, which are small boxes (1 to 8 m,
Scale = half size, oot/area.py) in its doorways: they tell the game which room Link has walked into. The working pieces carry the room's number
(`DefaultDungeonRoomIndex`: pots, enemies, switches, chests, doors; not scenery). One numbered room often spans several room models (the Shadow
Temple's room 17 is Rooms A 26 to A 30) and one model several numbered rooms (the Deku Tree's tower, rooms 0 to 4), so a model's pieces are found
by its own collision. Checked against those numbers (tests/test_fullrooms.py): no piece numbered for another room stands outside its room's box.

AS THE GAME FIRST SHOWS IT (files: GameData): a piece the game shows only while a story flag is set or clear (`Presence`) comes as a new game
shows the room (oot/flags.py `for_set`, the flag's start value in its set): Pierre, who comes when called with his song (`Appear_SCARECROW_...`),
is left out; the Water Temple's water is at its first level only, not at all three; a Shadow Temple pillar stands, not also lies broken.

WHAT IS LEFT OUT (the scripts and the scene's own data, which a room placed somewhere else can't carry): what has no model to draw (the logic
objects: enemy counters, event and camera points, item-reset systems, area boxes: level.Catalog `model`), the markers and logic objects every capture
leaves out (oot/capture.py HELPER), cutscene actors (Dm_), far-away stand-ins (_FarModel, _LOD), and the other rooms' models. A type the
game draws with its grey stand-in (InterestSpotActor: a camera point) has no model (level.Catalog) and is left out too. Each piece's Dynamic
block is cleaned as a capture's is (capture._plain: no room numbers, story events or references). The wires kept are a piece's own working part
(KEEP_LINKS): a door's link to its PushAirWall_DoorFront (the game's door opens through it; oot/capture.py), and a Forest Temple painting's link
to its Poe (`GhostPicturePerfomer`: the Poe the painting shows, posed above the room, `Pct_Wait`, its own program aiming a snapshot camera at it).
Switches, torches and enemy counts come over unwired; moving things without their paths.

WHERE THE CURSOR HOLDS IT: the room's middle. The object's origin is the centre of the room's collision box across (x, z), at the height of its main
floor (the height with the most upward-facing collision: what Link walks on most). The room model's own place is `anchor.p` from there; every
part's `p` is from there too. The editor places the anchor at the cursor + `anchor.p` (edit/index.js anchorOf), so the room's middle is under the
cursor while it is lined up, and stays there when it turns.

DOOR TO DOOR (a design decision, 2026-11-24: rooms line up and join door to door seamlessly, since lining them up by hand is very hard; a
joined doorway keeps only one door, so one is removed): each room has its doorways (`_doorways`: a door's
pieces and frames, or an opening the game's doorway boxes mark), each with its middle at its sill, the way out across it, its width and its own
pieces (`drop`). Two rooms next to each other in the game share a doorway: one point, facing opposite ways (474 of 569 doorways, 2026-11-24). The
editor pulls a held room's doorway onto a placed room's, face to face (edit/snap/doors.js), so the game's own neighbours land where the game has
them; the room placed or moved there leaves out its own pieces of that doorway while the other's door stands there.

Written by `python -X utf8 -I experiments\rooms_full_1123.py` to kit/rooms_full.json (the whole file again; a few minutes). GET /api/kit adds the rooms,
without their parts, on the Full Rooms tab (routes below); GET /api/fullroom?id= gives one room's parts when it is picked."""
import collections
import json
import math
import os
import re
import threading

from . import level

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "kit", "rooms_full.json")
TAB = "fullrooms"
ROOM = re.compile(r"^(Land_\w+?_Room\d*_[A-Z]_\d+)(_\w+)?$")
ROOM_NAME = re.compile(r"^Land_(\w+?)_Room(\d*)_([A-Z])_(\d+)(_\w+)?$")      # (word, number, letter, model, words after)
TOUCH = 1.0     # (m: two models of one room meet when their boxes come this near)
DOORWAY = re.compile(r"Door|Shutter|Gate|Window|StainedGlass|Hinge|ChainLock|Bars|Grate")
SKIP_PREFIX = ("Dm_",)
SKIP_WORDS = re.compile(r"(FarModel|_LOD(_|$)|_Lod(_|$))")
ABOVE = 0.3     # (m: a ray down starts this far above a piece's origin: a pot's origin is on the floor it stands on)
INSIDE = 1.0    # (m: a piece is in a room only inside the room's own collision box, this far out at most: a door frame on its wall)
# The dungeons that name their rooms otherwise [files: the names; each checked against the game's own rooms, `_proven`]. A model's number is its
# room prefab's (`<Dungeon>_Level_Room_NN_Prefab`, the AiGroup with the room's DungeonRoomID, anchor and doorway boxes): Fire Temple 05_Floor_A_01
# is prefab 05's; the Spirit Temple's RoomFloor_A_03 is prefab 03's, which is room ID 2; the Fire Temple's boss room is prefab 26, room ID 33.
NUMBERED = (re.compile(r"^Land_(FireTemple)_(\d\d)_[A-Za-z]"), re.compile(r"^Land_(DodongoCave)_(?:Room_)?(\d\d)_[A-Za-z]"),
            re.compile(r"^Land_(SpiritTemple|GerudoTraining)_Room(?:Floor|Wall|Ceiling)_A_(\d\d)$"), re.compile(r"^Land_(WaterTemple)_Room_(\d\d)_[A-Z]_\d+$"))
# ... and the ones whose every room is one model: Jabu-Jabu's (Ceiling_A_08 is room 1's whole skin: its anchor and pieces), the Ice Cavern's
# (Floor_A_02 is room 1's floor), the Thieves' Hideout's rooms in the Gerudo Fortress (no room data there: by name only), and the Forest
# Temple's twisted corridor, which the game builds as an object that turns
SINGLE = ((re.compile(r"^Land_(InsideJabu_Jabu)_Ceiling_A_(\d+)$"), "Room {}"), (re.compile(r"^Land_(InsideJabu_Jabu)_RoomBoss_A_(\d+)$"), "Boss Room"),
          (re.compile(r"^Land_(IceCave)_Floor_A_(\d+)$"), "Room {}"), (re.compile(r"^Land_(WaterTemple)_MainHall1FRoom_A_(\d+)$"), "Main Hall"),
          (re.compile(r"^Land_(Gerudo)_FortressRoom_A_(\d+)$"), "Room {}"), (re.compile(r"^Land_(Gerudo)_FortressOfficeRoom_A_(\d+)$"), "Office"),
          (re.compile(r"^Land_(Gerudo)_FortressPotRoom_A_(\d+)$"), "Pot Room"),
          (re.compile(r"^Obj_(ForestTemple)_TwistedCorridor_A_(\d+)$"), "Twisted Corridor {}"))     # (a working object: the game's rooms 19 and 20, prefab 26)
SHELL = re.compile(r"Floor|_Base_|_Bace_|_Center_|Room")    # (a numbered model a room stands on: in a set with no room data, a room has one)
PROBE = 1.5     # (m: a doorway is looked at this far either side)
# a room's doorways (where it joins the room next to it, door to door: `_doorways`): a door's working pieces and the frames round them
DOOR_PIECE = re.compile(r"^Obj_\w*(Door|Shutter|Gate|Hinge|ChainLock)")
DOOR_FRAME = re.compile(r"^Land_\w*(DoorFrame|DoorSurround|ShutterFrame|ShutterGate|Gate)")
DOOR_JOIN = 1.5    # (m: the pieces of one doorway stand this near each other: a door, its chain locks and frames 0.1 to 0.9 m apart)
OPEN_PAIR = 4.0    # (m: an opening's two doorway boxes, one per game room, stand this near: 1.3 to 3.8 m apart in Dodongo's Cavern and the Well)
OPEN_DOOR = 3.0    # (m: a pair of doorway boxes this near a door is that door's)
STEP_REACH = 2.0   # (m: a room's floor by a doorway is this far under its sill at most: not a room under it (Dodongo's Room 02, 16 m below Room 14))
BOX_REACH = 4.0    # (m: a doorway box stands on its floor: its middle 1 to 2 m over it, its half height)
FLOOR_BIN = 0.5    # (m: the main floor's height is found to this, then averaged within it)
HEADROOM = 2.0     # (m: a ceiling is a surface facing down this far over a room's floor at least: not the underside of a block standing on it)
ROOF_SAMPLES = 64  # (points of a room's floor looked up from)
# the links kept, (type of the piece, link name, type it leads to): a piece's own working part, brought with it into each room it is in
KEEP_LINKS = ((re.compile(r"Door"), "Reference", re.compile(r"^PushAirWall_DoorFront")),
              (re.compile(r"GhostPicture_"), "GhostPicturePerfomer", re.compile(r"GhostPicturePerformer")))


# ------------------------------------------------------------------------------------------------ the rule, on a set's collision
class Floors:
    """collision triangles by owner (a room, or a placed piece's Hash), for the vertical ray: hit(x, y, z) -> the room or piece under or over the point"""

    def __init__(self, tris_by_room):
        import numpy as np
        self.keys = list(tris_by_room)
        if not self.keys:
            self.n = 0
            return
        A = np.concatenate([tris_by_room[k] for k in self.keys]).astype(np.float64)
        self.owner = np.concatenate([np.full(len(tris_by_room[k]), i) for i, k in enumerate(self.keys)])
        self.index = {k: i for i, k in enumerate(self.keys)}
        a, b, c = A[:, 0], A[:, 1], A[:, 2]
        self.a, self.b, self.c = a, b, c
        self.v0 = c[:, [0, 2]] - a[:, [0, 2]]
        self.v1 = b[:, [0, 2]] - a[:, [0, 2]]
        self.d00 = (self.v0 * self.v0).sum(1)
        self.d01 = (self.v0 * self.v1).sum(1)
        self.d11 = (self.v1 * self.v1).sum(1)
        den = self.d00 * self.d11 - self.d01 * self.d01
        self.ok = np.abs(den) > 1e-12      # (an upright triangle: no area across, the ray runs along it)
        self.den = np.where(self.ok, den, 1.0)
        # (a box round each triangle across: only those whose box holds the point are tested)
        self.xlo, self.xhi = A[:, :, 0].min(1), A[:, :, 0].max(1)
        self.zlo, self.zhi = A[:, :, 2].min(1), A[:, :, 2].max(1)
        # (which way each triangle faces: the bake winds a floor up and a ceiling down, main_floor)
        self.up = np.cross(b - a, c - a)[:, 1] > 0
        self.n = len(A)

    def _hits(self, x, z):
        import numpy as np
        near = np.nonzero(self.ok & (self.xlo <= x) & (x <= self.xhi) & (self.zlo <= z) & (z <= self.zhi))[0]
        if not len(near): return near, near
        a = self.a[near]
        v2x, v2z = x - a[:, 0], z - a[:, 2]
        v0, v1 = self.v0[near], self.v1[near]
        d20 = v2x * v0[:, 0] + v2z * v0[:, 1]
        d21 = v2x * v1[:, 0] + v2z * v1[:, 1]
        den = self.den[near]
        u = (self.d11[near] * d20 - self.d01[near] * d21) / den
        v = (self.d00[near] * d21 - self.d01[near] * d20) / den
        m = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        near, u, v, a = near[m], u[m], v[m], a[m]
        y = a[:, 1] + u * (self.c[near, 1] - a[:, 1]) + v * (self.b[near, 1] - a[:, 1])
        return near, y

    def hit(self, x, y, z, skip=None, faced=False):
        """(owner, how: "below" | "above") or (None, None); `skip`: an owner not to count (the piece's own body). `faced`: the ray down meets
        only a surface facing up (a floor, not a ceiling's back), the ray up only one facing down"""
        if not self.n: return None, None
        idx, ys = self._hits(x, z)
        if skip is not None and skip in self.index and len(idx):
            m = self.owner[idx] != self.index[skip]
            idx, ys = idx[m], ys[m]
        if not len(idx): return None, None
        below = ys <= y + ABOVE
        if faced: below &= self.up[idx]
        if below.any():
            i = idx[below][ys[below].argmax()]
            return self.keys[self.owner[i]], "below"
        over = ~(ys <= y + ABOVE)
        if faced: over &= ~self.up[idx]
        if not over.any(): return None, None
        i = idx[over][ys[over].argmin()]
        return self.keys[self.owner[i]], "above"

    def floor_y(self, x, y, z, reach=math.inf):
        """the height of the first surface facing up under (x, y + ABOVE, z), `reach` down at most, or None"""
        if not self.n: return None
        idx, ys = self._hits(x, z)
        m = (ys <= y + ABOVE) & (ys >= y - reach) & self.up[idx] if len(idx) else None
        return float(ys[m].max()) if m is not None and m.any() else None

    def floor_of(self, x, y, z, reach):
        """whose is the first surface facing up under (x, y + ABOVE, z), `reach` down at most: an owner, or None"""
        if not self.n: return None
        idx, ys = self._hits(x, z)
        if not len(idx): return None
        m = (ys <= y + ABOVE) & (ys >= y - reach) & self.up[idx]
        if not m.any(): return None
        return self.keys[self.owner[idx[m][ys[m].argmax()]]]

    def ceiling(self, x, y, z):
        """the height of the first surface facing down over (x, y, z), or None"""
        if not self.n: return None
        idx, ys = self._hits(x, z)
        m = (ys > y) & ~self.up[idx] if len(idx) else None
        return float(ys[m].min()) if m is not None and m.any() else None


def roof(tris, everything):
    """how high a room reaches: over its floor (its own triangles facing up, ROOF_SAMPLES of them), the first surface facing down, of any
    collision, HEADROOM over it at least; the highest found. Only for a room whose own collision has no ceiling over its floor (the Ice
    Cavern's Floor_A: the floor alone); None for the rest (its box reaches its ceiling), with no floor, or nothing over it"""
    import numpy as np
    if tris is None or not len(tris): return None
    T = tris.astype(np.float64)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(n, axis=1)
    up = np.nonzero((ln > 1e-9) & (n[:, 1] > 0.7 * np.where(ln > 1e-9, ln, 1)))[0]
    if not len(up): return None
    up = up[np.argsort(-ln[up], kind="stable")][:ROOF_SAMPLES]      # (the largest: where the floor is)
    own = Floors({0: tris})
    pts = T[up].mean(1)
    if any(own.ceiling(c[0], c[1] + HEADROOM, c[2]) is not None for c in pts): return None    # (its own ceiling: its box already reaches it)
    best = None
    for c in pts:
        h = everything.ceiling(c[0], c[1] + HEADROOM, c[2])
        if h is not None and (best is None or h > best): best = h
    return best


def main_floor(tris):
    """the height Link walks on most in a room: of its upward-facing triangles (normal y > 0.7), the FLOOR_BIN band with the most area, its
    area-weighted mean height. None when it has none."""
    import numpy as np
    if tris is None or not len(tris): return None
    T = tris.astype(np.float64)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-9
    ny = np.where(ok, n[:, 1] / np.where(ok, ln, 1), 0)     # (the bake winds a floor up and a ceiling down: Forest Temple Room A 01, floor 103 m up, ceiling 110 m down)
    up = ok & (ny > 0.7)
    if not up.any(): return None
    area = ln[up] / 2
    cy = T[up][:, :, 1].mean(1)
    bins = np.floor(cy / FLOOR_BIN).astype(np.int64)
    tot = collections.Counter()
    for b_, a_ in zip(bins.tolist(), area.tolist()): tot[b_] += a_
    best = max(tot.items(), key=lambda kv: (kv[1], -kv[0]))[0]
    m = bins == best
    return float((cy[m] * area[m]).sum() / area[m].sum())


# ------------------------------------------------------------------------------------------------ the generator
def _axes(r):
    """the piece's own X and Z in the world, from its Rotate (the game's order: oot/doorset.py _mat). A hinged door's PushAirWall_DoorFront
    stands on its -X (files: 13 of 13 linked doors in the Forest Temple, 10 of 10 in the Shadow Temple), in the doorway's middle: the door is
    1.4 m across its X from its hinge, and thin along its Z, the way it faces (`_doorways`); a frame, a window or bars may face either way, so
    both are looked along"""
    from .doorset import _mat
    m = _mat(r)
    return [m[0][0], m[1][0], m[2][0]], [m[0][2], m[1][2], m[2][2]]


# the places inside an area that hold rooms of their own, by the room models' word (the Graveyard holds two): the names a player knows (oot/kitwords.py
# REGION names the tomb so)
WORD_PLACES = {"DampeGrave": "Dampé's Grave", "RoyalFamilyTomb": "Royal Family's Tomb"}


def shown(a, start):
    """is the placement there in a new game: no Presence, or its flag at its start value (`start`: {flag name: bool}, oot/flags.py; a flag not
    worked out counts as false, as there) is what the Presence asks for (IsNegation: shown while the flag is false)"""
    pr = a.get("Presence")
    if not isinstance(pr, dict) or not pr.get("FlagName"): return True
    return bool(start.get(str(pr["FlagName"]), False)) != bool(pr.get("IsNegation", False))


def group_of(area, set_name, word):
    """(id, label) of the heading a room is listed under: its area; a place inside it (WORD_PLACES); a set that is a place of its own (a boss
    stage, the castle's escape: level.set_kind "Set")"""
    from . import where
    if level.set_kind(area, set_name) == "Set": return f"{area}/{set_name}", where.scene_title(area, set_name)[0]
    if word in WORD_PLACES: return f"{area}/{word}", WORD_PLACES[word]
    return area, where.info(area)[0]


def _age(set_name):
    return "child" if set_name.endswith("_Child") else "adult" if set_name.endswith("_Adult") else None


def set_rooms(game, area, set_name, cat=None, solid_cache=None, log=None, trace=None):
    """the full rooms of one set: [room], each with its anchor and parts (see the module's text), and {"left": n, "rooms": n}. `trace`: a dict
    filled with how each piece was placed (hash -> "below" | "above" | "support" | "box"), for the tests and for looking into a room"""
    trace = {} if trace is None else trace
    import numpy as np
    from . import baked, build, capture, solid
    cat = cat or level.catalog(game)
    solid_cache = {} if solid_cache is None else solid_cache
    lay = build.Layout(game, area, set_name)
    acts = list(lay.actors())
    # the room models and their collision: the area's baked bodies (every static piece's, by its Hash); a model the bake does not hold (most of
    # Dampe's grave: placed in the Dynamic file) its own collision mesh from its pack where it stands (oot/navbake.py piece_triangles), if it has one
    from .navbake import piece_triangles
    # the start value of each story flag the set's pieces use (Presence): a piece, a room's model too, comes only as a new game shows it
    from . import flags
    try: start = {k: v["value"] for k, v in flags.for_set(game, area, set_name)["flags"].items()}
    except flags.FlagError: start = {}
    models = [(w, a, room_of(str(a["Gyaml"]))) for w, a in acts if shown(a, start)]
    models = [(w, a, k) for w, a, k in models if k]
    if not models: return [], {"left": 0, "rooms": 0}
    model_hashes = {int(a["Hash"]) for _, a, _ in models}
    bodies = collections.defaultdict(list)
    base = f"Phive/StaticCompoundBody/{area}/"
    folder = game.path(base)
    for fn in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not (fn.startswith(set_name + "_X") or fn.startswith(set_name + ".")): continue
        for h, T in baked.surfaces(game.read(base + fn)[0]) or []: bodies[h].append(T)
    for _, x, _ in models:
        h = int(x["Hash"])
        if h in bodies: continue
        T = piece_triangles(game, str(x["Gyaml"]), x.get("Translate"), x.get("Rotate"), x.get("Scale"))
        if T is not None and len(T): bodies[h].append(T.astype(np.float32))
    own = {}
    for _, x, _ in models:
        h = int(x["Hash"])
        T = np.concatenate(bodies[h]) if bodies.get(h) else None
        lo, hi = (T.reshape(-1, 3).min(0).tolist(), T.reshape(-1, 3).max(0).tolist()) if T is not None else _model_box(game, cat, [x])
        own[h] = (T, lo, hi)
    # the rooms: the models of one room (one name: Room_A_02 and its _Wall; or one number: Room04_A_01 ... Room04_A_20) that touch
    named = collections.defaultdict(list)
    checked = {}
    for w, a, k in models:
        named[k[:3]].append((w, a))
        checked[k[:3]] = k[3]
    game_rooms = _game_rooms(lay, [a for _, a in acts])
    rooms = []
    for key, ms in sorted(named.items()):
        groups = _touching(ms, own)
        if checked[key]:      # (parts reused elsewhere are plain pieces there; one room prefab is one room: the group holding most of it)
            score = [_proven(key, g, own, game_rooms) for g in groups]
            groups = [g for g, n in zip(groups, score) if n]
            if key[1] and game_rooms["prefab"] and len(groups) > 1: groups = [max(zip(groups, score), key=lambda x: (x[1], len(x[0])))[0]]
        for group in groups:
            group.sort(key=lambda wa: (-(len(own[int(wa[1]["Hash"])][0]) if own[int(wa[1]["Hash"])][0] is not None else 0),
                                       -_vol({"lo": own[int(wa[1]["Hash"])][1], "hi": own[int(wa[1]["Hash"])][2]}), str(wa[1]["Gyaml"]), int(wa[1]["Hash"])))
            (w, a), rest = group[0], group[1:]
            rooms.append({"w": w, "a": a, "main": key[2], "word": key[0], "subs": rest, "checked": checked[key], "single": checked[key] and not key[1]})
    # a one-model room (Jabu-Jabu's Ceiling_A_39) round one room named of old (its floor, Room_A_05, at the same place: the game's room 5 in both)
    # is that room: its skin comes in as a part of it, under its name
    def _box(r): return [[min(own[int(x["Hash"])][1][j] for _, x in [(r["w"], r["a"])] + r["subs"]) for j in range(3)],
                         [max(own[int(x["Hash"])][2][j] for _, x in [(r["w"], r["a"])] + r["subs"]) for j in range(3)]]
    gone = set()
    for ci, c in enumerate(rooms):
        if not c["single"]: continue
        cl, ch = _box(c)
        inner = [ui for ui, u in enumerate(rooms) if not u["checked"] and ui not in gone and
                 all(cl[j] - INSIDE <= _box(u)[0][j] and _box(u)[1][j] <= ch[j] + INSIDE for j in range(3))]
        if len(inner) == 1:
            rooms[inner[0]]["subs"] += [(c["w"], c["a"])] + c["subs"]
            gone.add(ci)
    rooms = [r for i, r in enumerate(rooms) if i not in gone]
    if not rooms: return [], {"left": 0, "rooms": 0}     # (every candidate turned down: the crater's Fire Temple parts)
    key_of = {}
    for i, r in enumerate(rooms):
        key_of[int(r["a"]["Hash"])] = i
        for _, x in r["subs"]: key_of[int(x["Hash"])] = i
    tris = {}
    for i, r in enumerate(rooms):
        Ts = [own[int(x["Hash"])][0] for _, x in [(r["w"], r["a"])] + r["subs"] if own[int(x["Hash"])][0] is not None]
        if Ts: tris[i] = np.concatenate(Ts)
    floors = Floors(tris)
    # each room's box (its models' collision; a model with none: its model's box where it stands) and its middle
    for i, r in enumerate(rooms):
        boxes = [own[int(x["Hash"])] for _, x in [(r["w"], r["a"])] + r["subs"]]
        lo = [min(b[1][j] for b in boxes) for j in range(3)]
        hi = [max(b[2][j] for b in boxes) for j in range(3)]
        fy = main_floor(tris.get(i))
        r["collision"] = int(len(tris[i])) if i in tris else 0
        r["lo"], r["hi"] = lo, hi
        r["origin"] = [(lo[0] + hi[0]) / 2, fy if fy is not None else lo[1], (lo[2] + hi[2]) / 2]
        r["members"] = []
    # how high each room reaches (its own ceiling, or the one over its floor: `roof`)
    everything = Floors({h: np.concatenate(v) for h, v in bodies.items()})
    for i, r in enumerate(rooms):
        top = roof(tris.get(i), everything)
        if top is not None and top > r["hi"][1]: r["hi"] = [r["hi"][0], top, r["hi"][2]]
    # who goes where
    keep = {}      # hash -> [(the part it brings, link name)] (KEEP_LINKS)
    by_hash = {int(a["Hash"]): (w, a) for w, a in acts}
    for w, a in acts:
        typ = str(a["Gyaml"])
        if capture.HELPER.match(typ): continue
        for l in a.get("Links") or []:
            d = by_hash.get(int(l["Dst"]))
            name = l.get("Name", "Reference")
            if d is not None and any(f.search(typ) and name == n and t.search(str(d[1]["Gyaml"])) for f, n, t in KEEP_LINKS):
                keep.setdefault(int(a["Hash"]), []).append((int(l["Dst"]), name))
    left = collections.Counter()
    placed = {}     # hash -> set of room indexes
    todo = []

    def holds(i, c):     # (a piece whose middle is `c` is inside room i: its own collision box, INSIDE of margin)
        r = rooms[i]
        return all(r["lo"][j] - INSIDE <= c[j] <= r["hi"][j] + INSIDE for j in range(3))
    # 1. the room under it (a doorway: the rooms either side too)
    for w, a in acts:
        typ = str(a["Gyaml"])
        h = int(a["Hash"])
        if h in key_of or ROOM.match(typ) or (h in model_hashes and not checked[room_of(typ)[:3]]): continue
        if capture.HELPER.match(typ) or typ.startswith(SKIP_PREFIX) or SKIP_WORDS.search(typ): continue
        if typ not in cat.model: continue     # (no model: a logic object, or the game's grey stand-in)
        if not shown(a, start): continue      # (not there in a new game)
        p = [float(v) for v in a.get("Translate") or [0, 0, 0]]
        c = _middle(cat, a, p)      # (its middle: a cliff's origin may be at its foot, under the room)
        got = set()
        k, how = floors.hit(p[0], p[1], p[2], faced=True)
        if k is not None and holds(k, c): got.add(k); trace[h] = how
        if DOORWAY.search(typ):
            for f in _axes(a.get("Rotate")):
                for sgn in (1, -1):
                    k2, _ = floors.hit(p[0] + sgn * PROBE * f[0], p[1] + 0.5, p[2] + sgn * PROBE * f[2], faced=True)
                    if k2 is not None and holds(k2, c): got.add(k2)
        if got: placed[h] = got
        else: todo.append((w, a, p, c))
    # 2. what it stands on (or hangs from) that is not a room: a barnacle on the Water Temple's pillar, a plant on Jabu-Jabu's wall. It goes where
    # that piece went (again while that brings more in: a lamp on a bracket on a pillar)
    if todo:
        support = {}
        for w, a, p, c in todo:
            hs, _ = everything.hit(p[0], p[1], p[2], skip=int(a["Hash"]))
            if hs is not None: support[int(a["Hash"])] = hs
        for _ in range(8):
            more = False
            for w, a, p, c in todo:
                h = int(a["Hash"])
                if h in placed or h not in support: continue
                hs = support[h]
                got = {i for i in ({key_of[hs]} if hs in key_of else placed.get(hs) or ()) if holds(i, c)}
                if got: placed[h] = got; more = True; trace[h] = "support"
            if not more: break
    # 3. the smallest room whose box holds it; else none
    for w, a, p, c in todo:
        h = int(a["Hash"])
        if h in placed: continue
        inside = [i for i in range(len(rooms)) if holds(i, c)]
        if inside: placed[h] = {min(inside, key=lambda i: _vol(rooms[i]))}; trace[h] = "box"
        else: left[str(a["Gyaml"])] += 1
    for w, a in acts:
        for i in sorted(placed.get(int(a["Hash"]), ())): rooms[i]["members"].append((w, a))
    # a piece's own working part goes with it, into each room it is in (a door's air wall, a painting's Poe)
    for kh, parts in keep.items():
        for i in placed.get(kh, ()):
            for wh, _ in parts:
                if wh in by_hash and shown(by_hash[wh][1], start): rooms[i]["members"].append(by_hash[wh])
    _doorways(rooms, floors, cat, game_rooms["areas"], everything)
    out = [_room_piece(game, cat, area, set_name, r, keep, solid_cache) for r in rooms]
    if log: log(f"{area}/{set_name}: {len(rooms)} rooms, {sum(len(r['members']) for r in rooms)} parts, {sum(left.values())} left out of every room")
    return out, {"left": sum(left.values()), "leftTypes": dict(left.most_common(10)), "rooms": len(rooms)}


def _doorways(rooms, floors, cat, areas=(), everything=None):
    """each room's doorways, r["doorways"] = [{p, n, w, h, door, drop}] in the world: where it joins the room next to it [files]. A doorway is a
    door's pieces and the frames round it (DOOR_PIECE, DOOR_FRAME: the pieces within DOOR_JOIN of each other), with every piece of the room
    next door that stands there too (a piece in two rooms: the door, its PushAirWall, its chain locks, the frame on the wall between them; Forest
    Temple: 56 of 64 doors are in the two rooms either side, 3 in three). p: its middle at its sill (the door piece's origin is on the floor);
    n: across it, out of this room (the thin side of the door's own box; which way is out: this room's floor on one side, PROBE from it, and not
    on the other; else the other room's of this doorway on one side; else away from the room's middle); w, h: the door's own size (its model
    box, ActorInfo, as placed); door: it has a door piece; drop: this room's pieces of it (the hashes), which a room joined to another's doorway
    leaves out, so one door stands there, not two.
    A doorway only inside a room (its floor both sides) is none.
    An opening with no door (Dodongo's Cavern's Room 14 to 15, the Well's) is where the game's two doorway boxes, one per game room, stand
    within OPEN_PAIR of each other, side by side (more across than up: not a hole in a floor), with no door within OPEN_DOOR [files]: p their
    middle on the floor; n from one box to the other; w 0 (not known); no pieces to leave out."""
    pieces, where = {}, collections.defaultdict(set)
    for i, r in enumerate(rooms):
        r["doorways"] = []
        for _, a in r["members"]:
            pieces[int(a["Hash"])] = a
            where[int(a["Hash"])].add(i)
    T = lambda h: str(pieces[h]["Gyaml"])      # noqa: E731

    def whose(pt, ax, sgn, boxes=False):
        """the room PROBE from a doorway's middle along sgn * ax: whose floor is there at the sill's height (STEP_REACH: not a room's far below);
        `boxes`, for an opening: no room's floor (a passage on a piece that is no room's: Dodongo's Cavern's Room 14 to 15), the smallest room
        whose box holds it (not for a door: a door is inside its own room's box, its wall's thickness out); or None"""
        x, y, z = pt[0] + sgn * PROBE * ax[0], pt[1] + 0.5, pt[2] + sgn * PROBE * ax[2]
        k = floors.floor_of(x, y, z, STEP_REACH)
        if k is not None or not boxes: return k
        inside = [i for i, r in enumerate(rooms) if all(r["lo"][j] <= v <= r["hi"][j] for j, v in enumerate((x, y, z)))]
        return min(inside, key=lambda i: _vol(rooms[i])) if inside else None

    def size_of(h):      # (its model's box as placed, unturned: ActorInfo ModelAabb, level.Catalog bounds)
        b = cat.bounds.get(T(h))
        S = pieces[h].get("Scale") or [1, 1, 1]
        if isinstance(S, (int, float)): S = [S, S, S]
        return [abs(b[1][j] - b[0][j]) * float(S[j]) for j in range(3)] if b else [0.0, 0.0, 0.0]
    P = {h: [float(v) for v in a.get("Translate") or [0, 0, 0]] for h, a in pieces.items()}
    near = lambda h, k: math.dist(P[h], P[k]) <= DOOR_JOIN      # noqa: E731
    doorish = sorted(h for h in pieces if DOOR_PIECE.search(T(h)) or DOOR_FRAME.search(T(h)))
    up = {h: h for h in doorish}

    def find(h):
        while up[h] != h: up[h] = up[up[h]]; h = up[h]
        return h
    for i, h in enumerate(doorish):
        for k in doorish[i + 1:]:
            if near(h, k): up[find(h)] = find(k)
    groups = collections.defaultdict(list)
    for h in doorish: groups[find(h)].append(h)
    groups = sorted(groups.values(), key=min)
    # (a piece in two rooms by a doorway goes with it: the door's PushAirWall, a frame of another name; the nearest doorway, never a chain of them)
    for h in sorted(pieces):
        if len(where[h]) < 2 or h in up: continue
        best = min(((min(math.dist(P[h], P[k]) for k in g), gi) for gi, g in enumerate(groups)), default=(math.inf, -1))
        if best[0] <= DOOR_JOIN: groups[best[1]].append(h)
    for g in groups:
        # (the door itself: a door piece, not its chain lock or its hinge (Obj_Door_Hinge_A_01 is the pin, 0.06 by 0.17 m), the widest)
        main = min((h for h in g if h in up), key=lambda h: (not DOOR_PIECE.search(T(h)), "ChainLock" in T(h), -max(size_of(h)[0], size_of(h)[2]), T(h), h))
        size = size_of(main)
        # (across it: the thin side of the door's own box; a door is thin along its Z (Obj_Door_Hinge_A_01: 1.4 m across its X, 0.17 along
        # its Z; a shutter 0.42), and wide along the wall)
        x, z = _axes(pieces[main].get("Rotate"))
        thin, wide = (z, size[0]) if size[2] <= size[0] else (x, size[2])
        ln = math.hypot(thin[0], thin[2])
        if ln < 0.5: continue      # (lying down: a hatch in a floor, no doorway in a wall)
        ax = [thin[0] / ln, 0.0, thin[2] / ln]
        kind = [h for h in g if h in up and bool(DOOR_PIECE.search(T(h))) == bool(DOOR_PIECE.search(T(main)))]
        mids = [_middle(cat, pieces[h], P[h]) for h in g if h in up]
        pt = [sum(m[0] for m in mids) / len(mids), min(P[h][1] for h in kind), sum(m[2] for m in mids) / len(mids)]
        w, ht = wide, size[1]
        door = any(DOOR_PIECE.search(T(h)) for h in g)
        holders = sorted(set().union(*(where[h] for h in g)))
        floor = [whose(pt, ax, sgn) for sgn in (1, -1)]
        for i in holders:
            if floor[0] == i and floor[1] == i: continue      # (its floor both sides: a door inside the room)
            how = "floor"
            if (floor[0] == i) != (floor[1] == i): out = -1 if floor[0] == i else 1
            # (else toward the other room of this doorway, where its floor is: the Fire Temple's entrance hall holds Rooms 15 and 17 in its box,
            # and no floor of its own by their doors)
            elif any(f is not None and f != i and f in holders for f in floor) and floor[0] != floor[1]:
                out = 1 if floor[0] is not None and floor[0] in holders else -1
                how = "other"
            else:      # (no floor either side found: away from the room's middle)
                o = rooms[i]["origin"]
                out = 1 if (pt[0] - o[0]) * ax[0] + (pt[2] - o[2]) * ax[2] >= 0 else -1
                how = "middle"
            rooms[i]["doorways"].append({"p": pt, "n": [out * ax[0], 0.0, out * ax[2]], "w": w, "h": ht, "door": door,
                                         "drop": sorted(h for h in g if i in where[h]), "how": how})
    # openings with no door: the game's doorway boxes either side
    doors = [d["p"] for r in rooms for d in r["doorways"]]
    seen = []
    for ia, (ra, pa, rot) in enumerate(areas):
        for rb, pb, _ in areas[ia + 1:]:
            if ra == rb or math.dist(pa, pb) > OPEN_PAIR: continue
            d = [pb[j] - pa[j] for j in range(3)]
            across = math.hypot(d[0], d[2])
            if across < 0.5 or across < abs(d[1]): continue      # (one over the other: a hole in a floor, a drop)
            mid = [(pa[j] + pb[j]) / 2 for j in range(3)]
            if any(math.dist(mid, q) <= OPEN_DOOR for q in doors + seen): continue
            # (across it: the box's own side (X or Z, as it is turned) nearest the way from one box to the other; the boxes are not always
            # straight across from each other: Dodongo's Cavern's Rooms 06 and 08, 15 degrees off)
            ax = max((v for v in _axes(rot)), key=lambda v: abs(v[0] * d[0] + v[2] * d[2]))
            ln = math.hypot(ax[0], ax[2])
            sg = 1 if ax[0] * d[0] + ax[2] * d[2] >= 0 else -1
            ax = [sg * ax[0] / ln, 0.0, sg * ax[2] / ln]
            # (its floor: of any collision (a passage's floor may be no room's), under the boxes (a box stands on the floor, BOX_REACH at most))
            y = (everything or floors).floor_y(mid[0], max(pa[1], pb[1]), mid[2], BOX_REACH)
            if y is None: continue
            pt = [mid[0], y, mid[2]]
            side = [whose(pt, ax, sgn, boxes=True) for sgn in (1, -1)]      # (toward b (+), toward a (-))
            if side[0] == side[1]: continue      # (one room both sides, or none)
            seen.append(pt)
            for k, out in ((side[0], -1), (side[1], 1)):
                if k is not None:
                    rooms[k]["doorways"].append({"p": pt, "n": [out * ax[0], 0.0, out * ax[2]], "w": 0.0, "h": 0.0, "door": False, "drop": [], "how": "open"})


def room_of(typ):
    """(word, number or "", name, checked) of a room model's type, or None. `checked`: kept as a room only where the game's own rooms show it is
    one (`_proven`); the Room<NN>_<L>_<mm> names are rooms by name"""
    m = ROOM_NAME.match(typ)
    if m: return room_key(m) + (False,)
    for rx in NUMBERED:
        m = rx.match(typ)
        if m: return (m.group(1), m.group(2), f"Room {m.group(2)}", True)
    for rx, say in SINGLE:
        m = rx.match(typ)
        if m: return (m.group(1), "", say.format(m.group(2)), True)
    return None


def _game_rooms(lay, acts):
    """the set's own rooms [files]: {"prefab": {prefab number: {"ids": {room ID}, "marks": [its anchor and doorway boxes' places]}},
    "pieces": {room ID: [places of the pieces numbered for it (DefaultDungeonRoomIndex)]}, "areas": [(room ID, a doorway box's place, its Rotate)]}; empty in a
    set with none (a boss stage)"""
    by = {int(a["Hash"]): a for a in acts}
    prefab = collections.defaultdict(lambda: {"ids": set(), "marks": []})
    areas = []
    for part in ("Static", "Dynamic"):
        root = lay.root.get(part)
        for g in (root.get("AiGroups") or []) if isinstance(root, dict) else []:
            d = g.get("Dynamic") or {}
            m = re.search(r"_Level_Room_(\d+)", str(g.get("Logic", "")))
            if "DungeonRoomID" not in d or not m: continue
            e = prefab["%02d" % int(m.group(1))]
            e["ids"].add(int(d["DungeonRoomID"]))
            for ref in g.get("References") or []:
                a = by.get(int(ref["Reference"]))
                if a is not None and str(a["Gyaml"]) in ("DungeonRoomCenterAnchor", "DungeonRoomArea") and a.get("Translate"):
                    e["marks"].append([float(v) for v in a["Translate"]])
                    if str(a["Gyaml"]) == "DungeonRoomArea": areas.append((int(d["DungeonRoomID"]), [float(v) for v in a["Translate"]], a.get("Rotate")))
    pieces = collections.defaultdict(list)
    for a in acts:
        i = (a.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")
        if i is not None and a.get("Translate"): pieces[int(i)].append([float(v) for v in a["Translate"]])
    return {"prefab": dict(prefab), "pieces": dict(pieces), "areas": areas}


def _proven(key, group, own, game_rooms):
    """how much of the game's own rooms this group of models holds (0: it is not one of its rooms) [files]: a numbered group holds its prefab's anchor or a doorway box, or a piece numbered for
    that room; a number with no prefab of its name (Fire Temple 00, the entrance; the Spirit Temple's 13 and 26, whose prefabs the makers named
    Room_12 and Room_25 again) and a one-model room hold any room's anchor, doorway or numbered piece. Where the set has no room data (a boss stage, the Gerudo Fortress), a numbered group needs a floor of its own (SHELL)"""
    lo = [min(own[int(a["Hash"])][1][j] for _, a in group) - INSIDE for j in range(3)]
    hi = [max(own[int(a["Hash"])][2][j] for _, a in group) + INSIDE for j in range(3)]

    def holds(p): return all(lo[j] <= p[j] <= hi[j] for j in range(3))
    pre, pcs = game_rooms["prefab"], game_rooms["pieces"]
    if not pre and not pcs: return int(not key[1] or any(SHELL.search(str(a["Gyaml"])) for _, a in group))
    if key[1] and key[1] in pre:
        ids, marks = pre[key[1]]["ids"], pre[key[1]]["marks"]
    else:
        ids = set(pcs)
        marks = [p for e in pre.values() for p in e["marks"]]
    return sum(holds(p) for p in marks) + sum(holds(p) for i in ids for p in pcs.get(i, ()))


def room_key(m):
    """(word, number or "", name) of a room model's match: Room04_A_07 -> (DampeGrave, "04", "Room 04"); Room_A_02 and Room_A_02_Wall ->
    (ForestTemple, "", "Room A 02"). A number names one room made of several models (files: Ganon's Castle's Room01_A_01 is the hall, its ten
    Room01_A_06 its pillars; Dampe's grave's Room04_A_02 ... A_20 are 1-10 m panels round Room04_A_01); without one, each letter and model is a
    room (the Forest Temple's Room_A_01 is a hall, Room_A_02 the main hall)"""
    word, num, letter, model = m.group(1), m.group(2), m.group(3), m.group(4)
    if num: return (word, num, f"Room {num}")
    return (word, "", f"Room {letter} {model}")


def _touching(ms, own):
    """the models of one room name in groups that touch (boxes within TOUCH): copies of a room placed apart are rooms of their own (Ganon's
    Castle places Room04 five times)"""
    n = len(ms)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    box = [own[int(a["Hash"])][1:] for _, a in ms]
    for i in range(n):
        for j in range(i + 1, n):
            (l1, h1), (l2, h2) = box[i], box[j]
            if all(l1[k] - TOUCH <= h2[k] and l2[k] - TOUCH <= h1[k] for k in range(3)): par[find(i)] = find(j)
    out = collections.defaultdict(list)
    for i in range(n): out[find(i)].append(ms[i])
    return list(out.values())


def _vol(r):
    return max(1e-6, (r["hi"][0] - r["lo"][0]) * (r["hi"][1] - r["lo"][1]) * (r["hi"][2] - r["lo"][2]))


def _middle(cat, a, p):
    """the world middle of a placement's model: the centre of the game's own model box (ActorInfo ModelAabbMin/Max, level.Catalog bounds),
    turned and sized as placed; its origin `p` when the catalogue has no box"""
    from .doorset import _mat
    b = cat.bounds.get(str(a["Gyaml"]))
    if not b: return p
    S = a.get("Scale") or [1, 1, 1]
    if isinstance(S, (int, float)): S = [S, S, S]
    v = [(b[0][k] + b[1][k]) / 2 * float(S[k]) for k in range(3)]
    m = _mat(a.get("Rotate"))
    return [sum(m[i][k] * v[k] for k in range(3)) + p[i] for i in range(3)]


def _model_box(game, cat, actors):
    """the world box of these placements' models (turns applied to the box's corners)"""
    from . import kitgen
    from .doorset import _mat
    lo, hi = [math.inf] * 3, [-math.inf] * 3
    for a in actors:
        b = kitgen.measure(game, cat, str(a["Gyaml"]))
        T = [float(v) for v in a.get("Translate") or [0, 0, 0]]
        if not b:
            for j in range(3): lo[j] = min(lo[j], T[j]); hi[j] = max(hi[j], T[j])
            continue
        S = a.get("Scale") or [1, 1, 1]
        if isinstance(S, (int, float)): S = [S, S, S]
        m = _mat(a.get("Rotate"))
        for cx in (b[0][0], b[1][0]):
            for cy in (b[0][1], b[1][1]):
                for cz in (b[0][2], b[1][2]):
                    v = [cx * float(S[0]), cy * float(S[1]), cz * float(S[2])]
                    w = [sum(m[i][k] * v[k] for k in range(3)) + T[i] for i in range(3)]
                    for j in range(3): lo[j] = min(lo[j], w[j]); hi[j] = max(hi[j], w[j])
    return lo, hi


KINDS = (("doors", re.compile(r"Door|Shutter|Gate|Hinge|ChainLock|Bars|Grate|PushAirWall")), ("enemies", re.compile(r"^Enemy_")),
         ("treasure", re.compile(r"TBox|Rupee|Heart|Key|Chest")), ("windows", re.compile(r"Window|StainedGlass")))


def _kind(typ):
    for k, rx in KINDS:
        if rx.search(typ): return k
    return "scenery" if typ.startswith("Land_") else "objects"


def _room_piece(game, cat, area, set_name, r, keep, solid_cache):
    from . import capture, solid, where
    o = r["origin"]

    def solid_ok(typ):
        if typ not in solid_cache: solid_cache[typ] = typ.startswith("Land_") and solid.problem(game, typ) is None
        return solid_cache[typ]

    def rel(a):
        t = [float(v) for v in a.get("Translate") or [0, 0, 0]]
        return [round(t[j] - o[j], 4) + 0.0 for j in range(3)]

    member_hashes = {int(a["Hash"]) for _, a in r["members"]}

    def common(w, a):
        typ = str(a["Gyaml"])
        d = {"type": typ, "p": rel(a), "file": w, "hash": "0x%016x" % int(a["Hash"])}
        rr = a.get("Rotate")
        if isinstance(rr, list) and len(rr) == 3 and any(abs(float(x)) > 1e-9 for x in rr):
            d["rotate"] = [round(float(x), 6) + 0.0 for x in rr]
        s = a.get("Scale")
        if isinstance(s, (int, float)): s = [s, s, s]
        if isinstance(s, list) and len(s) == 3 and any(abs(float(x) - 1.0) > 1e-9 for x in s): d["scale"] = [round(float(x), 6) for x in s]
        dyn = capture._plain(a.get("Dynamic"))
        if dyn: d["dynamic"] = dyn
        if typ.startswith("Land_"): d["solid"] = solid_ok(typ)
        kept = [(wh, n) for wh, n in keep.get(int(a["Hash"]), []) if wh in member_hashes]
        if kept: d["links"] = [{"to": "0x%016x" % wh, "name": n} for wh, n in kept]
        return d

    seen, parts = set(), []
    for w, a in [x for x in r["subs"]] + r["members"]:
        h = int(a["Hash"])
        if h in seen: continue
        seen.add(h)
        parts.append(common(w, a))
    anchor = common(r["w"], r["a"])
    anchor.pop("type")
    lo = [round(r["lo"][j] - o[j], 3) for j in range(3)]
    hi = [round(r["hi"][j] - o[j], 3) for j in range(3)]
    box = [lo[:], hi[:]]     # (the room's own collision box: every part stands in it, INSIDE out at most)
    for q in parts:      # (pieces past the room's own box: a door frame on its outside, a lamp above it)
        for j in range(3): lo[j] = min(lo[j], q["p"][j]); hi[j] = max(hi[j], q["p"][j])
    kinds = collections.Counter(_kind(q["type"]) for q in parts)
    movers = sum(1 for _, a in r["members"] if a.get("Rails"))
    wired = any(re.search(r"Switch|CandleStick|EnemyCounter", q["type"]) for q in parts)
    name, dungeon, region = where.info(area)
    age = _age(set_name)
    gid, glabel = group_of(area, set_name, r["word"])
    return {"type": str(r["a"]["Gyaml"]), "main": r["main"], "area": area, "set": set_name, "age": age, "dungeon": dungeon, "areaName": name,
            "group": gid, "groupLabel": glabel, "models": 1 + len(r["subs"]),
            "hash": "0x%016x" % int(r["a"]["Hash"]), "anchorAt": [round(float(v), 4) for v in r["a"].get("Translate") or [0, 0, 0]],
            "origin": [round(v, 4) for v in o], "size": [round(hi[j] - lo[j], 3) for j in range(3)], "bounds": [lo, hi], "box": box,
            "collision": r["collision"], "kinds": dict(sorted(kinds.items())), "movers": movers, "wired": wired,
            "doorways": [{"p": [round(d["p"][j] - o[j], 4) + 0.0 for j in range(3)], "n": [round(v, 5) + 0.0 for v in d["n"]],
                          "w": round(d["w"], 3), "h": round(d["h"], 3), "door": d["door"], "drop": ["0x%016x" % h for h in d["drop"]]}
                         for d in sorted(r.get("doorways", ()), key=lambda d: (round(d["p"][0], 2), round(d["p"][2], 2), round(d["p"][1], 2)))],
            "anchor": anchor, "parts": parts}


def generate(game, areas=None, log=print):
    """{"rooms": [...], "skipped": {...}} for every set with a room model (or only `areas`)"""
    cat = level.catalog(game)
    solid_cache = {}
    rooms, report = [], {}
    for a in level.areas(game):
        if areas and a["name"] not in areas: continue
        for row in sorted(a["sets"], key=lambda x: x["name"]):
            s = row["name"]
            if not any(room_of(str(x)) for x in _types_in(game, row["files"])): continue
            got, rep = set_rooms(game, a["name"], s, cat, solid_cache, log)
            rooms += got
            report[f"{a['name']}/{s}"] = rep
    kept, empty = _finish(rooms)
    report["empty"] = sorted({f"{r['groupLabel']}: {r['main']}" for r in empty})
    return kept, report


def _types_in(game, files):
    from . import byml
    out = set()
    for rel in files:
        _, root, _ = byml.read(game.read(rel)[0])
        for x in root.get("Actors", []): out.add(str(x["Gyaml"]))
    return out


def _sig(r):
    return sorted((q["type"], tuple(round(v, 2) for v in q["p"])) for q in r["parts"])


def _finish(rooms):
    """one object per room: a room the same in a Child and an Adult set once; ids and names"""
    by_place = collections.defaultdict(list)
    for r in rooms: by_place[(r["area"], r["type"], tuple(round(v, 2) for v in r["anchorAt"]))].append(r)
    kept = []
    for _, rs in by_place.items():
        groups = []
        for r in rs:
            g = next((g for g in groups if _sig(g[0]) == _sig(r)), None)
            if g: g.append(r)
            else: groups.append([r])
        for g in groups:      # (the same in every set it is in: no age in its name; else each its own)
            kept.append(dict(g[0], sets=[x["set"] for x in g], age=g[0]["age"] if len(groups) > 1 else None))
    # (a room with nothing in it is its Game Scene tile already: not listed again)
    empty = [r for r in kept if not r["parts"]]
    kept = [r for r in kept if r["parts"]]
    # names: Room A 02, Room 04; the same room placed again under one heading: (2), (3); a room that differs by age: (child), (adult)
    count = collections.Counter((r["group"], r["main"], r["age"]) for r in kept)
    seen = collections.Counter()
    kept.sort(key=lambda r: (r["group"], _num_key(r["main"]), r["age"] or "", r["anchorAt"]))
    for r in kept:
        k = (r["group"], r["main"], r["age"])
        seen[k] += 1
        nm = r["main"] + (f" ({r['age']})" if r["age"] else "") + (f" ({seen[k]})" if count[k] > 1 else "")
        r["name"] = nm
        r["id"] = "fr_" + re.sub(r"[^a-z0-9]+", "_", f"{r['group']}_{nm}".lower()).strip("_")
    return kept, empty


def _num_key(name):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def write(rooms, report, path=OUT):
    # (the headings in the Game Scene's order, the order Link meets the areas: kit/scene.json `groups`; a place inside an area after it)
    from . import kit
    order = {g["id"]: i for i, g in enumerate(kit.load_scene()["groups"])}
    rooms = sorted(rooms, key=lambda r: (order.get(r["area"], len(order)), r["group"], _num_key(r["main"]), r["age"] or "", r["anchorAt"]))
    groups = collections.OrderedDict()
    for r in rooms: groups.setdefault(r["group"], {"id": r["group"], "label": r["groupLabel"], "count": 0})["count"] += 1
    doc = {"note": "Full Rooms: each room model of the game with everything placed in it. Written by experiments/rooms_full_1123.py (oot/fullrooms.py "
                   "says how); GET /api/kit adds them without parts, GET /api/fullroom?id= gives one room's parts.",
           "groups": list(groups.values()), "report": report, "rooms": rooms}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf8", newline="\n") as f:
        f.write("{")
        f.write(",\n".join(f"{json.dumps(k)}: {json.dumps(doc[k], separators=(',', ':'))}" for k in ("note", "groups", "report")))
        f.write(',\n"rooms": [\n')
        f.write(",\n".join(json.dumps(r, separators=(",", ":")) for r in rooms))
        f.write("\n]}\n")
    os.replace(tmp, path)
    return path


# ------------------------------------------------------------------------------------------------ serving
_lock = threading.Lock()
_cache = {"mtime": None, "doc": None, "tiles": None, "by_id": None}


def load(path=OUT):
    """(the file's tiles (no parts), {id: room}), read again only when the file changed; ([], {}) when there is none"""
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return [], {}, []
    with _lock:
        if _cache["mtime"] != mt or _cache.get("path") != path:
            with open(path, encoding="utf8") as f: doc = json.load(f)
            rooms = doc.get("rooms") or []
            _cache.update(mtime=mt, path=path, doc=doc, by_id={r["id"]: r for r in rooms},
                          tiles=[_tile(r) for r in rooms], groups=doc.get("groups") or [])
        return _cache["tiles"], _cache["by_id"], _cache["groups"]


def _say(kinds):
    words = [("doors", "door", "doors"), ("windows", "window", "windows"), ("enemies", "enemy", "enemies"), ("treasure", "treasure", "treasure"),
             ("objects", "object", "objects"), ("scenery", "piece of scenery", "pieces of scenery")]
    out = [f"{kinds[k]} {one if kinds[k] == 1 else many}" for k, one, many in words if kinds.get(k)]
    return ", ".join(out[:-1]) + (" and " if len(out) > 1 else "") + out[-1] if out else "nothing else"


def _tile(r):
    n = len(r["parts"])
    kinds = r.get("kinds") or {}
    notes = []
    if r.get("wired"): notes.append("switches, torches and enemy counts come unwired")
    if r.get("movers"): notes.append(f"{r['movers']} moving object{'s come without their paths' if r['movers'] != 1 else ' comes without its path'}")
    left = ("Not carried: the room's scripts, events, cameras and area boxes" + ("; " + "; ".join(notes) if notes else "") + ".")
    return {"id": r["id"], "type": r["type"], "name": r["name"], "fullRoom": True, "tab": TAB, "fullRoomGroup": r["group"],
            "hint": f"{r['name']} of {r['areaName']} with everything in it: {_say(kinds)}.",
            "category": "Rooms", "section": "Full Rooms", "dynamic": {}, "size": r["size"], "bounds": r["bounds"], "boundsApprox": True,
            # (its doorways without their pieces, and its model's own turn: a placed room's doorways are found before its parts are asked for,
            # edit/snap/doors.js)
            "doorways": [{k: d[k] for k in ("p", "n", "w", "h", "door")} for d in r.get("doorways") or ()],
            **({"anchorRotate": r["anchor"]["rotate"]} if r["anchor"].get("rotate") else {}),
            "pivot": "centre", "grid": 0.5, "turn": 90, "solid": "recipe", "proven": "files", "partsCount": n, "kinds": kinds,
            **({"age": r["age"]} if r.get("age") else {}),
            "areaId": r["area"], "area": r["areaName"], "dungeon": r.get("dungeon"), "common": False,
            "note": f"{n} game object{'s' if n != 1 else ''} from {r['areaName']} ({r['set']}), each at its own place, turn and size; the room's middle "
                    f"is where the cursor holds it. {left} Not run in game."}


def decorate(kit, path=OUT):
    """the kit with the Full Rooms tiles (no parts) and their groups (`fullRoomGroups`, in the file's order)"""
    tiles, _, groups = load(path)
    if not tiles: return kit
    ids = {p["id"] for p in kit.get("pieces", [])}
    return dict(kit, pieces=list(kit.get("pieces", [])) + [t for t in tiles if t["id"] not in ids], fullRoomGroups=groups)


def parts_of(rid, path=OUT):
    """{"id", "anchor", "parts"} of one room, or None"""
    _, by_id, _ = load(path)
    r = by_id.get(rid)
    if r is None: return None
    return {"id": r["id"], "anchor": r["anchor"], "parts": r["parts"], "doorways": r.get("doorways") or []}


def expand(room, at, yaw=0.0):
    """the `add` changes of a room (with its `anchor` and `parts`) placed with its middle at `at`, turned `yaw` about the vertical: the room
    model at `at` + its `anchor.p` turned, each part at `at` + its `p` turned (as the editor places it: edit/index.js anchorOf, partSpecs).
    capture.expand does the rest (links, order, ids)"""
    from . import capture
    at = capture._vec(at, "at")
    ap = [float(v) for v in room["anchor"].get("p") or [0.0, 0.0, 0.0]]
    c, s = math.cos(yaw), math.sin(yaw)
    w = [ap[0] * c + ap[2] * s, ap[1], -ap[0] * s + ap[2] * c]
    piece = dict(room, parts=[dict(q, p=[q["p"][i] - ap[i] for i in range(3)]) for q in room["parts"]])
    return capture.expand(piece, [at[i] + w[i] for i in range(3)], yaw, prefix="fr")


def routes(ApiError):
    def get_room(q, body):
        rid = str(q.get("id") or "")
        got = parts_of(rid)
        if got is None: raise ApiError(404, "no-room", f"there is no full room {rid!r}")
        return 200, got
    return {("GET", "/api/fullroom"): get_room}

r"""The mod builder: a mod is a list of changes against the original game, built into edited copies of its layouts.

A mod is never stored as edited files. The editor keeps a change list (below); building it reads each touched set's
original layouts from romfs, applies the changes in order, writes the BYML back (version 7, as the game's) and
recompresses it with the original zstd dictionary into <out>\romfs\Banc\<area>\<set>_Static|_Dynamic.bcett.byml.zs.
Hookshot loads <out> as a mod only when the game is started with it, so the originals stay as they are.

It writes no resource size table (RESTBL): one shared table covers all enabled mods (mods\zz_SizeTable\size_table.py),
so the build reports which files it would raise instead (`size_report`).

The change list (JSON, UTF-8):

    {"format": "oot-mod-changes", "version": 2, "name": "MyMod", "base": {...}, "characters": [...],
     "changes": [ {"id": "c1", "set": "KokiriForest/KokiriForest_Child", "op": "move", ...}, ... ]}

Every change has a unique `id` (any string), the `set` it applies to ("<Area>/<Set>", or just "<Set>" when the name is
unique) and an `op`. Objects are named by their `Hash`: "0x" + 16 hex digits (as the viewer shows them), a plain
integer, or "@<id>" for the object an earlier `add` change created. Changes apply in list order.

  move    {"hash": h, "translate": [x,y,z], "rotate": [x,y,z], "scale": [x,y,z] | s}   (any of the three; radians)
  empty   {"keep"?: [Gyaml, ...]}   (MAKER 31: the proving ground, oot/pens.py) every object of the set goes except the types in `keep` (default StartPos),
          with all its AI groups, rails, links and FarDelete / Simultaneous groups. The terrain and sky are not objects and stay.
  delete  {"hash": h}
          Also drops links pointing at it and its entries in FarDeleteGroups / SimultaneousGroups (a group left
          empty is dropped). AI group references (AiGroups) are left alone and reported.
  add     {"type": Gyaml, "translate": [...], "rotate"?, "scale"?, "from"?: h, "file"?: "Static"|"Dynamic",
           "hash"?: h, "dynamic"?: {key: value}, "replace_dynamic"?: bool, "links"?: [{"to": h, "name"?, "type"?}],
           "name"?: str}
          The new object copies an existing placement of its type (`from`: that object in this set; else the first
          placement of the type in this set, else in any set). Kept from the copy: Dynamic, Presence, Bakeable,
          IsPhysicsStable and the other plain fields. Not kept: Hash, SRTHash, Name, Links, and the Phive placement
          group / constraint fields (Phive becomes {"Placement": {"ID": hash}}, as in every placement). `dynamic` is
          merged over the copy's Dynamic (or replaces it with `replace_dynamic`); a null value removes a key.
          The file: `file`, else the copy's file when it is from this set, else the file the type is placed in most.
          `hash`: the new Hash. Without it, one is derived from the mod name and the change id (the same on every
          build, so saved state that follows the hash stays put) and reported, so the editor can store it.
          SRTHash: derived from the hash. The game's own SRTHash is a function of the transform at ~1e-3 precision
          (identical transforms share it) whose algorithm is unknown; test 1's new pots had random ones and worked.
          A copy `from` an object in the same set also joins that object's FarDeleteGroups/SimultaneousGroups.
  set     {"hash": h, "key": k, "value": v}            Dynamic[k] = v (null: remove the key)
          {"hash": h, "key": k, "value": v, "in": ""}  a top-level field instead (Bakeable, Name, Presence, ...);
          Gyaml, Hash, SRTHash, Phive, Links, Translate, Rotate, Scale can't be set this way.
  link    {"hash": src, "to": dst, "name"?: n, "type"?: t}   adds {"Src", "Dst", "Name": n, "Gyaml": t} to src's Links
          (type defaults to "Reference", name to the type; the game's links: Reference 93%, EventProxyRequestLink,
          ForSale, Scaffold, BreakTarget, ...; links never cross sets)
  unlink  {"hash": src, "to": dst, "name"?: n}         removes src's links to dst (with that name, if given)
  rail    {"hash": mover, "points": [[x, y, z], ...], "closed"?, "wait"?, "speed"?}   a platform on a drawn rail (oot/rail.py:
          only Obj_FireTemple_MoveFloor_A_01 and Obj_ShadowTemple_MoveFloor_A_03; untested in game)
  orbit   {"hash": spike, "center": [x, y, z], "reverse"?: bool, "speed"?: m/s}   a circling spike (Obj_MoveSpike_A_02) round a centre: a
          DestinationAnchor its Reference link names, as the game's (oot/movespike.py; untested in game)
  trigger {"when": {"kind", "on": [h]}, "then": {"kind", "target": h, "how"?}}   "When ... then ...": built through the condition
          presets where one matches, `needs-logic` otherwise (oot/trigger.py)
  condition {"chest": h, "on": [switch h]}               a chest that appears when a hit switch or an eye switch is hit
          (oot/appear.py: the game's own logic-module group is copied; untested in game). No `on`: an ordinary chest.
          Enemies and several conditions are refused (condition-unavailable) until a logic-module writer exists.
  text    {"hash": h, "text": str}                     a sign's own text (MAKER.md 7): a new message for that sign only.
          Only on a sign (`msbt.SIGN_TYPES`); checked by `msbt.sign_problems` (errors block, warnings are shown).
          The sign gets its own label as its Name (`msbt.sign_label`; an event it started is turned off), applied
          here so every apply has it, and the message is written at build by `msbt.sign_messages` into all 16 Mals
          archives. A later text change for the same sign wins.

Values (`set` and `dynamic`): JSON true/false, numbers, strings, lists, objects. A whole number becomes an int32 and a
fraction a float32, unless the key already holds another type, which is kept (U32, I64, U64, F64; a "0x..." string
for a U64/I64 key). Explicit types: {"u32": n}, {"i64": n}, {"u64": n or "0x.."}, {"f64": x}, {"binary": "hex"}.

    python -X utf8 -I oot\build.py build <changes.json> <out folder>     (writes <out>\romfs\..., prints the report)
    python -X utf8 -I oot\build.py check <changes.json>                  (warnings only, writes nothing)
"""
import copy
import hashlib
import json
import math
import os
import struct
import sys
import threading
import zlib

if __package__ in (None, ""):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    __package__ = "oot"
from . import byml, level, msbt
from .files import Game

FORMAT, VERSION = "oot-mod-changes", 2   # (2: adds "base" and "characters", tasks/README.md 2.1; 1 still reads)
WHICH = ("Static", "Dynamic")
OPS = ("move", "delete", "add", "set", "link", "unlink", "text", "condition", "rail", "trigger", "lock", "tune", "empty", "copy_group", "orbit")
CLEAN_TOP = ("Presence", "Name", "Links", "Rails")   # (story and wiring a clean add never takes from its template)
ROOM_KEYS = ("DefaultDungeonRoomIndex",)


def mod_key(b):
    """what names a level in the names we make (module files, new hashes): its name, and its mod ID when it has one (MAKER 30 A4: two levels with one name never clash, and a
    shared level imported under a new ID gets its own); a level with no ID keeps the names it always had"""
    n, i = getattr(b, "mod_name", ""), getattr(b, "mod_id", "")
    return f"{n}#{i}" if i else n


def tunes_first(changes):
    """each `tune` right after the `add` it names (or first, for a game piece): a piece's options change its type, which the changes after it (a trigger,
    a rail) read, so they run before them wherever the document lists them"""
    tunes = [c for c in changes if c.get("op") == "tune"]
    if not tunes: return changes
    placed = {}
    for c in tunes:
        h = c.get("hash")
        placed.setdefault(h[1:] if isinstance(h, str) and h.startswith("@") else None, []).append(c)
    out = list(placed.pop(None, []))
    for c in changes:
        if c.get("op") == "tune": continue
        out.append(c)
        if c.get("op") == "add" and str(c.get("id")) in placed: out.extend(placed.pop(str(c.get("id"))))
    for rest in placed.values(): out.extend(rest)   # (a tune naming an id no add makes: the build says so)
    return out


# the camera moment the Focus cutscene plays (oot/multi.py CAMERA_EVENT: Dodongo's Cavern's look at a gimmick from a placed camera; no story)
CAMERA_MOMENTS = ("DodongoCavern_Gimmick_SwitchShutter_Room12", "ZMaker_FocusCamera")      # (the second: our own copy of the first that pauses nothing, oot/camerarow.py)


def story_key(k, v):
    """a key that runs a story event: its name has "Event" and its value is not one of the shared "Common_..." events
    (a dungeon door's own opening, for example) or the generic camera moment of MAKER 33 ("FocusOnGimmick_..." or CAMERA_MOMENTS: a short look at a gimmick, no story)
    or the level's own cutscene ("ZMk_Cut_...", oot/cutscene.py: camera shots, waits and sounds the maker chose)"""
    return "event" in str(k).lower() and not (isinstance(v, str) and (v.startswith(("Common_", "FocusOnGimmick_", "ZMk_Cut_")) or v in CAMERA_MOMENTS))


def clean_dynamic(dyn):
    return {k: v for k, v in (dyn or {}).items() if k not in ROOM_KEYS and not story_key(k, v)}
NO_SET = {"Gyaml", "Hash", "SRTHash", "Phive", "Links", "Translate", "Rotate", "Scale"}
# pieces the game places standing up from a model that lies flat (the ivy: 16 of 27 placements have Rotate [1.571, yaw, 0]; a props walk in the game saw it flat on the sand): an `add` of the type with no
# tilt of its own gets the x rotation (`"flat": true` leaves it as it is). The kit says the same as `baseRotate`.
BASE_ROTATE = {"Land_IvyClimbable_A_02": 1.5708}
FAR = 50.0   # (metres outside the set's original extent before a moved or new object is reported)
RSDB = "RSDB/ActorInfo.Product.111.rstbl.byml.zs"
START_POS_TABLE = "Banc/BancBasedResource/StartPos.byml.zs"   # (where the game takes arrival points from)
START_POS_TYPE = "StartPos"


class ChangeError(Exception):
    pass


class ClashError(ChangeError):
    """two changes want the same piece to react: `clash` [{change, when, on, sentence}] describes both in plain words, `plain` is the user-facing sentence (oot/multi.py `clash`)"""

    def __init__(self, technical, clash, plain):
        super().__init__(technical)
        self.clash, self.plain = clash, plain


def hexh(h):
    return f"0x{int(h):016x}"


def parse_hash(v, made=None):
    """a change's object name as an integer Hash ("0x..", int, or "@<change id>" for an object an add change made)"""
    if isinstance(v, bool): raise ChangeError(f"not a hash: {v!r}")
    if isinstance(v, int): return v
    if isinstance(v, str):
        if v.startswith("@"):
            if made is None or v[1:] not in made: raise ChangeError(f"{v}: no earlier add change with that id")
            return made[v[1:]]
        try: return int(v, 16) if v.lower().startswith("0x") else int(v)
        except ValueError: pass
    raise ChangeError(f"not a hash: {v!r}")


def to_byml(v, like=None):
    """a JSON value from a change list as a BYML value; `like`: the value it replaces, whose node type is kept"""
    if isinstance(v, dict) and len(v) == 1:
        (t, x), = v.items()
        if t == "u32": return byml.U32(int(x))
        if t == "i64": return byml.I64(int(x, 0) if isinstance(x, str) else int(x))
        if t == "u64": return byml.U64(int(x, 0) if isinstance(x, str) else int(x))
        if t == "f64": return byml.F64(float(x))
        if t == "binary": return byml.Binary(bytes.fromhex(x))
    if isinstance(v, dict): return {k: to_byml(x, like.get(k) if isinstance(like, dict) else None) for k, x in v.items()}
    if isinstance(v, list):
        return [to_byml(x, like[i] if isinstance(like, list) and i < len(like) else None) for i, x in enumerate(v)]
    if isinstance(v, bool) or v is None: return v
    if like is not None and not isinstance(like, bool):
        for cls in (byml.U32, byml.I64, byml.U64):
            if isinstance(like, cls) and isinstance(v, (int, str)):
                return cls(int(v, 0) if isinstance(v, str) else v)
        if isinstance(like, byml.F64) and isinstance(v, (int, float)): return byml.F64(v)
        if isinstance(like, float) and isinstance(v, (int, float)): return float(v)
    if isinstance(v, (int, str)): return v
    if isinstance(v, float): return v
    raise ChangeError(f"can't store {v!r}")


def dyn_byml(game, t, key, v, like=None):
    """an object setting (a Dynamic value) of a `t` as the game reads it: in the type its object's files declare (oot/dyntypes.py: a whole number the page sent for a
    float is written as a float, or the game would not read it), else as to_byml keeps `like`'s"""
    from . import dyntypes
    kind = None if isinstance(v, dict) else dyntypes.kind_of(game, t, key)
    try: x = dyntypes.typed(kind, key, v)
    except dyntypes.TypeProblem as e: raise ChangeError(str(e)) from None
    return to_byml(x, None if kind else like)


def vec3(v, what):
    if isinstance(v, (int, float)) and not isinstance(v, bool) and what == "scale": return float(v)
    if not (isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                      and math.isfinite(x) for x in v)):
        raise ChangeError(f"{what}: expected [x, y, z], got {v!r}")
    return [float(x) for x in v]


def game_group(game, area, name, want, n=0):
    """(the game's layout `area`/`name`, its n-th AI group whose module name has the text `want`) - (layout, None) when there is none"""
    src = Layout(game, area, name)
    for gw in WHICH:
        for ag in (src.root.get(gw) or {}).get("AiGroups", []) or []:
            if want in str(ag.get("Logic", "")):
                if n == 0: return src, ag
                n -= 1
    return src, None


class Layout:
    """One set: its two layout files (Static, Dynamic) as read, and the objects in them by Hash."""

    def __init__(self, game, area, name):
        self.area, self.name = area, name
        self.id = f"{area}/{name}"
        self.rel, self.orig, self.dict_id, self.ver, self.be, self.root = {}, {}, {}, {}, {}, {}
        for w in WHICH:
            rel = f"Banc/{area}/{name}_{w}{level.SUFFIX}"
            if not os.path.exists(game.path(rel)): continue
            data, did = game.read(rel)
            self.rel[w], self.orig[w], self.dict_id[w] = rel, data, did
            self.ver[w], self.root[w], self.be[w] = byml.read(data)
        if not self.rel: raise ChangeError(f"{self.id}: no layout files")
        pts = [a["Translate"] for _, a in self.actors() if isinstance(a.get("Translate"), list)]
        self.extent = ([min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]) if pts else None

    def actors(self):
        for w in WHICH:
            if w in self.root:
                for a in self.root[w].get("Actors", []): yield w, a

    def find(self, h):
        # (an index of where each Hash sat when last looked over; a hit is used only if that place still holds that object with that Hash, so the many places that
        # add, remove or move objects need not tell it. A miss looks over the whole set again, as before. One Play called this ~15,000 times: ~20 s of scanning)
        at = getattr(self, "_at", None)
        c = at.get(h) if at else None
        if c is not None:
            w, i, a = c
            lst = (self.root.get(w) or {}).get("Actors")
            if lst is not None and i < len(lst) and lst[i] is a and int(a.get("Hash", -1)) == h: return w, a
        self._at, hit = {}, (None, None)
        for w in WHICH:
            if w not in self.root: continue
            for i, a in enumerate(self.root[w].get("Actors", [])):
                k = int(a.get("Hash", -1))
                if k not in self._at: self._at[k] = (w, i, a)
                if k == h and hit[1] is None: hit = (w, a)
        return hit

    def groups(self):
        """the hash lists objects are grouped in (FarDeleteGroups, SimultaneousGroups), with their file and key"""
        for w in WHICH:
            for k in ("FarDeleteGroups", "SimultaneousGroups"):
                for g in (self.root.get(w) or {}).get(k, []) or []: yield w, k, g

    def encode(self, w):
        return byml.write(self.root[w], self.ver[w], self.be[w])


class Index:
    """The whole game's layouts, read once when needed: every Hash, and each type's placements by set and file."""

    def __init__(self, game):
        self.hashes = set()
        self.first = {}    # type -> (set id, file, actor)
        self.count = {}    # type -> {"Static": n, "Dynamic": n}
        self.areas = {}    # type -> {area: placements}: where the game itself places each type (oot.native)
        self.rooms = {}    # type -> {(area, room index): placements}: the dungeon rooms (DefaultDungeonRoomIndex) it sits in (oot.where)
        self.open_air = {} # type -> placements in the open overworld: in an overworld area, with no room index and in no grotto's group (`place_in_rooms`)
        for a in level.areas(game):
            for s in a["sets"]:
                roots = [(rel, byml.read(game.read(rel)[0])[1]) for rel in s["files"]]
                holes = {int(r["Reference"]) for _rel, root in roots for g in root.get("AiGroups", []) if "HidingHole" in str(g.get("Logic"))
                         for r in g.get("References", []) if r.get("Reference") is not None}
                for rel, root in roots:
                    w = "Static" if rel.endswith("_Static" + level.SUFFIX) else "Dynamic"
                    for act in root.get("Actors", []):
                        self.hashes.add(int(act["Hash"]))
                        t = act["Gyaml"]
                        self.first.setdefault(t, (f"{a['name']}/{s['name']}", w, act))
                        c = self.count.setdefault(t, {"Static": 0, "Dynamic": 0})
                        c[w] += 1
                        by = self.areas.setdefault(t, {})
                        by[a["name"]] = by.get(a["name"], 0) + 1
                        room = (act.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")
                        if isinstance(room, int) and not isinstance(room, bool):
                            rr = self.rooms.setdefault(t, {})
                            rr[(a["name"], int(room))] = rr.get((a["name"], int(room)), 0) + 1
                        elif a["group"] == "Overworld" and int(act["Hash"]) not in holes and not (act.get("Dynamic") or {}).get("IsCheckHidingHoleAsDungeonRoom"):
                            self.open_air[t] = self.open_air.get(t, 0) + 1


_shared, _shared_lock = {}, threading.Lock()


def shared(game, what, make):
    """one `what` per game folder, made once under a lock (so no request sees half of it)"""
    key = (game.romfs, what)
    with _shared_lock:
        if key not in _shared: _shared[key] = make()
        return _shared[key]


def _plants_on(game, t):
    from .foliage import bears
    return bears(game, t)


PARTS = {      # (the build's parts on Play's card, under these headings in this order, whatever order they run in: web/js/playcard.js)
    "objects": (1, "Objects"), "ground": (2, "Ground"), "events": (3, "Events"), "light": (4, "Light"), "groundlight": (5, "Ground light"),
    "files": (6, "Files"),
}


class Builder:
    """Reads sets on demand, applies change lists, validates, writes."""

    def __init__(self, game=None):
        self.game = game or Game()
        self._areas = None

    @property
    def index(self):
        """the whole-game index, read once per game folder and shared by every Builder (thread-safe)"""
        return shared(self.game, "index", lambda: Index(self.game))

    @property
    def types(self):
        """the actor database's type names (RSDB ActorInfo), shared like the index"""
        return shared(self.game, "types", lambda: {r["__RowId"] for r in byml.read(self.game.read(RSDB)[0])[1]})

    def set_id(self, s):
        if self._areas is None: self._areas = level.areas(self.game)
        if not isinstance(s, str) or not s: raise ChangeError(f"no set: {s!r}")
        area, _, name = s.rpartition("/")
        hits = [(a["name"], x["name"]) for a in self._areas for x in a["sets"]
                if x["name"] == name and (not area or a["name"] == area)]
        if len(hits) != 1: raise ChangeError(f"set {s!r}: {'not found' if not hits else 'ambiguous, give <Area>/<Set>'}")
        return hits[0]

    # ----------------------------------------------------------------------------------------------- applying
    def apply(self, doc, layouts=None):
        """Apply a change list to fresh copies of its sets. (layouts by set id, log lines, warnings, new hashes)"""
        from . import ages
        if self._areas is None: self._areas = level.areas(self.game)
        self.characters = [c for c in (doc.get("characters") or []) if isinstance(c, dict)] if isinstance(doc, dict) else []      # (your people: who talks and acts in a studio cutscene, oot/cutstudio.py)
        from . import cutscene as _cut
        self.cut_flags = _cut.doc_flags(doc)      # (the flags your cutscenes set: a flag Trigger on one has something that sets it, oot/signals.py no_piece_read)
        changes = tunes_first(ages.expand(check_doc(doc), ages.sibling_of(self._areas)))      # (a Both ages piece, and what names only such pieces, in the Child and the Adult map: oot/ages.py)
        from . import chestmem
        changes, self.chest_memory = chestmem.plan(self, changes)      # (a chest that should stay opened takes over the hash of a spare game chest: oot/chestmem.py)
        from . import units
        unit_warn = []
        changes = units.expand(changes, warn=unit_warn)      # (a piece the game never places alone gets its parts, their links and its appear wires: oot/units.py, kit/units.json)
        from . import partners
        changes = partners.expand(changes, warn=unit_warn)      # (two Dinolfos, Lizalfos or Stalfos placed near each other link each other, as the game's pairs do: oot/partners.py, kit/partners.json)
        # THE GAME'S HIDDEN PIECES FOLLOW SHAPED GROUND (oot/ground.py follow: a hidden grotto's void-out box left over lowered ground voided Link
        # where he walked). Each is one more move of a game piece, ahead of the level's own changes; a piece the level moves or deletes is its own.
        self.ground_followed = []
        if isinstance(doc, dict) and doc.get("ground"):
            from . import ground as _gr
            own_ = set()
            for c in changes:
                if c.get("op") in ("move", "delete") and isinstance(c.get("set"), str):
                    try: own_.add((c["set"], parse_hash(c.get("hash"))))
                    except (ChangeError, TypeError, ValueError): pass
            try: self.ground_followed = _gr.follow(self.game, level.catalog(self.game), doc["ground"], own_)
            except (OSError, ValueError, KeyError, struct.error): self.ground_followed = []      # (a ground the build will refuse further on: said there)
            changes = [{"id": f"ground-follow-{i}", "set": f["set"], "op": "move", "hash": hexh(f["hash"]), "translate": f["translate"]}
                       for i, f in enumerate(self.ground_followed)] + changes
        layouts = {} if layouts is None else layouts
        log, warn, made = [], [], {}
        warn.extend(unit_warn)      # (a Dead Hand with the wrong number of hands: oot/units.py _count_problem)
        touched = {}   # set id -> {hash: what happened}
        from . import cut as _cut
        from . import navfloor as _navfloor
        self.enemy_floors = {}      # set id -> [(centre, yaw, width, length)]: the Enemy Floors, never placed (oot/navfloor.py)
        from . import bounds as _bounds
        self.safe_boxes = {}        # (area, set) -> [(x, z, yaw, half width, half length, y, half height)]: the Safe Boxes, never placed (oot/bounds.py)
        self.walk_boxes = {}        # set id -> [(lo, hi)]: the Walk Map Boxes, never placed; the walk map is made again inside each (oot/navbake.py box_meshes)
        self.cut_boxes, kept_changes = {}, []      # set id -> [(centre, half sizes, axes)]: the Cut Boxes, never placed (oot/cut.py)
        self.room_changes = []      # the Room Change boxes (add changes), never placed: oot/roomdoors.py
        idle_ = 0      # (Cut Boxes of the level while the cut is put away, oot/cut.py ON: never placed, cutting nothing)
        erases_ = []      # (the Cut Boxes read: (set id, change))
        for c in changes:
            if c.get("op") == "add" and c.get(_cut.MARK) is True:
                if not _cut.ON:
                    idle_ += 1
                    continue
                try:
                    area_, name_ = self.set_id(c.get("set"))
                    self.cut_boxes.setdefault(f"{area_}/{name_}", []).extend(_cut.world_boxes(c))      # (a Wall Eraser brush stroke is many round cuts)
                    erases_.append((f"{area_}/{name_}", c))
                    if f"{area_}/{name_}" not in layouts: layouts[f"{area_}/{name_}"] = Layout(self.game, area_, name_)      # (a box alone still cuts the game's own scenery)
                except (ChangeError, TypeError, ValueError) as e: warn.append(W("warning", "cut-box", f"A Cut Box could not be read ({e}): it cuts nothing.", change=str(c.get("id"))))
            elif _bounds.kind(c) == _bounds.SAFE:      # (a Safe Box: never placed; its outline goes into the play area, the cube step below)
                try:
                    self.safe_boxes.setdefault(self.set_id(c.get("set")), []).append(_bounds.outline(c))
                except (ChangeError, TypeError, ValueError) as e: warn.append(W("warning", "safe-box", f"A Safe Box could not be read ({e}): it keeps nothing safe.", change=str(c.get("id"))))
            elif c.get("op") == "add" and c.get("roomChange") is True:      # (a Room Change box: never placed; its two halves are the game's doorway boxes, oot/roomdoors.py)
                self.room_changes.append(c)
                try:
                    area_, name_ = self.set_id(c.get("set"))
                    if f"{area_}/{name_}" not in layouts: layouts[f"{area_}/{name_}"] = Layout(self.game, area_, name_)
                except ChangeError as e: warn.append(W("warning", "room-change", f"A Room Change box could not be read ({e}): it sets no room.", change=str(c.get("id"))))
            elif c.get("op") == "add" and c.get("walkBox") is True:      # (a Walk Map Box: never placed; the walk map is made again inside it, oot/navbake.py)
                try:
                    area_, name_ = self.set_id(c.get("set"))
                    from . import navbake as _nb
                    self.walk_boxes.setdefault(f"{area_}/{name_}", []).append(_nb.box_of(c))
                    if f"{area_}/{name_}" not in layouts: layouts[f"{area_}/{name_}"] = Layout(self.game, area_, name_)
                except (ChangeError, TypeError, ValueError) as e: warn.append(W("warning", "walk-box", f"A Walk Map Box could not be read ({e}): it makes nothing.", change=str(c.get("id"))))
            elif c.get("op") == "add" and _navfloor.is_floor(c.get("type")):      # (an Enemy Floor: never placed; its rectangle goes into the walk map, oot/navbake.py)
                try:
                    area_, name_ = self.set_id(c.get("set"))
                    self.enemy_floors.setdefault(f"{area_}/{name_}", []).append(_navfloor.rect(c))
                    if f"{area_}/{name_}" not in layouts: layouts[f"{area_}/{name_}"] = Layout(self.game, area_, name_)
                except (ChangeError, TypeError, ValueError) as e: warn.append(W("warning", "enemy-floor", f"An Enemy Floor could not be read ({e}): it adds nothing.", change=str(c.get("id"))))
            else: kept_changes.append(c)
        changes = kept_changes
        if erases_: warn.extend(_cut.opening_hints(self, erases_, list(changes) + list(self.room_changes), layouts))      # (the Room Change boxes are set aside above)
        for sid_ in list(self.cut_boxes):      # (a door's Cut Box grows through every layer of the wall it is on: oot/cut.py through)
            self.cut_boxes[sid_] = _cut.through(self.game, layouts[sid_], self.cut_boxes[sid_])      # (an opening in a map with rooms and nothing there to change Link's room)
        if idle_: warn.append(W("info", "cut-off", "The Cut Box is put away for now: the %d Cut Box%s in this level cut%s nothing." % (idle_, "" if idle_ == 1 else "es", "s" if idle_ == 1 else "")))
        # (the space inside the level's tunnel pieces: boxes of their own, which cut the game's scenery, ground, plants and unseen walls and never
        # a piece the level placed. oot/hollow.py; a design decision, 2026-11-16: fitted inside the game's tunnels, never cutting a tunnel the level placed)
        self.cut_auto, self.cut_inside = {}, {}      # set id -> [(centre, half sizes, axes)]; set id -> {type: pieces}
        self.cut_pieces, self.cut_floors = {}, {}    # set id -> [each piece's boxes]; set id -> [the boxes of the tunnels whose ground is dug] (build, below)
        from . import hollow as _hollow
        cat_ = None
        for c in (changes if _cut.ON else ()):      # (put away with the Cut Box: oot/cut.py ON)
            try:
                if not _hollow.wanted(c): continue
                if cat_ is None: cat_ = level.catalog(self.game)
                area_, name_ = self.set_id(c.get("set"))
                found_ = _hollow.world_boxes(self.game, cat_, c)
                if not found_:
                    warn.append(W("info", "cut-inside-none", f"{c.get('type')} has no inside the editor can find: it cuts nothing.", change=str(c.get("id"))))
                    continue
                self.cut_auto.setdefault(f"{area_}/{name_}", []).extend(found_)
                self.cut_pieces.setdefault(f"{area_}/{name_}", []).append(found_)
                n_ = self.cut_inside.setdefault(f"{area_}/{name_}", {})
                n_[str(c.get("type"))] = n_.get(str(c.get("type")), 0) + 1
            except (ChangeError, TypeError, ValueError) as e: warn.append(W("warning", "cut-inside-none", f"The inside of {c.get('type')} could not be read ({e}): it cuts nothing.", change=str(c.get("id"))))
        for sid_, d_ in sorted(self.cut_inside.items()):      # (said here, so the editor shows it before Play)
            warn.append(W("info", "cut-inside", "Tunnel objects cut the game's own cliffs, ground, plants and unseen walls out of their inside: %s. The objects you "
                          "placed are left whole. Not seen in the game yet." % ", ".join(sorted(d_)), set=sid_, types=sorted(d_)))
        self.cuts = {}     # (set id, hash) -> (base type, [Box] in the piece's frame, its size): adds placed as cut copies
        self.clones = {}   # (set id, hash) -> base type: adds placed as solid clones (oot.solid)
        self.still = {}    # (set id, hash) -> type: solid pieces that stand still, placed as the game's own scenery with their collision baked (oot/stillbake.py)
        self.still_cells = {}   # set id -> {cell path: (hashes, the cell baked, batches added)}: what oot/stillbake.py place baked, for the Collision stage
        self.twins = {}    # (set id, hash) -> the Hash of its solid copy: a moved game piece kept, shrunk, for its bake (`move`, oot/baked.py)
        self.kept = set()  # (set id, hash): a removed game piece kept, shrunk, for its bake (`delete`)
        self.grown_on = {}  # (set id, hash) -> (type, its place as the game had it): moved or removed game pieces, whose plants go too (oot/foliage.py)
        self._room_match = None      # (the placed Full Rooms, found once a build: room_match)
        self.light_choice = {}      # (set id, hash) -> "live" | "baked" | "none": the object's Light choice (its tune's "light": oot/objlight.py)
        self.grow = {}      # (set id, hash) -> type: added pieces that take the plants the game grew on their type along (oot/foliage.py)
        self.texts = {}    # (set id, hash) -> {"set", "hash", "type", "text", "id"}: sign texts (op text)
        self.appears = {}  # (set id, chest hash or switch type) -> change id: appearing chests (op condition, oot.appear)
        self.extra_files = {}   # romfs path -> (data, dict id or None, original size or None): files a logic provider adds (oot.trigger)
        self.look_pack = None   # (the look pack, Pack/EnvPalette.pack.zs, as Light Zones add to it: oot/lightzone.py)
        self.size_inside = {}   # pack member -> [game file of its kind, bytes it is bigger]: its own size-table row (install/zz_SizeTable/size_table.py INSIDE)
        self.variants = {}      # variant actor name -> (base enemy type, {stat: value}): enemies placed with their own stats (oot.enemyset)
        self.enemy_done = {}    # (set id, hash) -> change id: one `tune` change per piece
        from . import multi
        self.multi_plan, self.near_defer = multi.analyse(changes)           # (trigger changes built together in one module per linked group; the `near` tunes that join them: oot/multi.py)
        self.multi_pending, self.near_zone, self.near_used = [], {}, set()
        self.touched_all = touched      # (set id -> {hash: what happened}: oot/remember.py asks which pieces the document added)
        self.change_index = {str(c.get("id")): c for c in changes}       # (to say both sides of a clash in plain words)
        self.piece_state = {}        # (set id, hash) -> the editor's own settings of a piece ("starts", "fires": oot/options.py `maker`)
        self.patrol_wanted = []      # (set id, hash, change id): enemies set to patrol; the ones still without a path at the end get the info line (oot/enemyset.no_path_left)
        self.no_controller = set()   # (set id, hash): enemies added with "controller": false (oot/brain.py)
        self.flag_reset = {}    # {saved flag name: ResetTypeValue} for the signals that reset (oot/signals.py); a name not here gets the table's default
        self.saved_flags = []   # names of the saved Bools a build uses (oot/savedflags.py, ZMAKER_SAVED_FLAGS=1): the GameDataList that carries them is written with the files
        self.plates = {}        # generated floor switch name -> its skin: a plate an Armos can press, on any look (oot.platevariant)
        ids = set()
        for c in changes:
            cid = c.get("id")
            if not isinstance(cid, (str, int)) or str(cid) in ids:      # (its id and kind only, not the whole change: one wire's change printed whole ran to a page)
                what = " ".join(str(x) for x in (c.get("op"), c.get("type")) if x)
                raise ChangeError(f"change {cid!r} ({what or 'no op'}): needs a unique id" + (": an earlier change has the same one" if str(cid) in ids else ""))
            cid = str(cid)
            ids.add(cid)
            try:
                area, name = self.set_id(c.get("set"))
                sid = f"{area}/{name}"
                if sid not in layouts: layouts[sid] = Layout(self.game, area, name)
                lay = layouts[sid]
                line = self._one(lay, c, cid, made, warn, touched.setdefault(sid, {}))
                log.append(f"[{cid}] {sid}: {line}")
            except ClashError as e:
                warn.append(W("error", "trigger-clash", e.plain, change=cid, set=c.get("set"), clash=e.clash))
            except ChangeError as e:
                warn.append(W("error", "bad-change", f"{e}", change=cid, set=c.get("set")))
            except Exception as e:   # (a malformed change never stops the others; it blocks the build)
                warn.append(W("error", "bad-change", f"{c.get('op')}: {type(e).__name__}: {e}", change=cid, set=c.get("set")))
        multi.build_all(self, layouts, made, warn, log, touched)
        for sid, r in self.chest_memory.items():
            for cid in r["refill"]:
                warn.append(W("info", "chest-refills", chestmem.words(len(r["spare"]), len(r["wanting"]), len(r["refill"])), change=cid, set=sid))
            for cid, h in r["given"].items():
                log.append(f"[{cid}] {sid}: this chest stays opened: it took over the memory of the game chest {hexh(h)}")
        from . import remember
        log.extend(remember.apply_all(self, changes, layouts, made, warn, touched))      # ("When Link comes back" on an enemy)
        from . import enemyreport
        log.extend(enemyreport.finish(self, layouts))      # (an enemy a Logic wire listens to: its own copy whose hit reaction sets the wire's saved flags. After every change)
        from . import lightzone as _lz      # (each placed Full Room in a look box of its home's look, after every change: oot/lightzone.py room_zones)
        log.extend(_lz.room_zones(self, layouts, made, warn))
        log.extend(_lz.room_fog(self, layouts, made, warn))      # (and its home's fog boxes)
        from . import roomstest      # (TEST BUILDS ONLY: ZMAKER_ROOMS_TEST=1 and a document roomsTest entry; nothing otherwise. oot/roomstest.py)
        log.extend(roomstest.apply(self, doc, layouts, made, warn))
        from . import roomdoors      # (a door's two sides and a Room Change box: the game's doorway boxes, their room groups, the map's DungeonParam row. Nothing when no side is set: oot/roomdoors.py)
        log.extend(roomdoors.apply(self, doc, changes, layouts, made, warn))
        for sid, lay in layouts.items():
            log.extend(f"{sid}: {x}" for x in multi.control_fire(self, lay, touched.setdefault(sid, {}), made, warn))
            from . import signals
            log.extend(f"{sid}: {x}" for x in signals.lone_seals(self, lay, touched.setdefault(sid, {}), made, warn))      # (Seal Bars no wire runs: always there)
            log.extend(f"{sid}: {x}" for x in signals.lone_barred_doors(self, lay, touched.setdefault(sid, {}), made, warn))      # (a Barred hinged door no wire runs: shut)
            log.extend(f"{sid}: {x}" for x in signals.rupee_gates(self, lay, touched.setdefault(sid, {}), made, warn))     # (a Silver Rupee Gate and the rupees nearest to it)
            from . import spoutlift
            log.extend(f"{sid}: {x}" for x in spoutlift.lone_lifts(self, lay, touched.setdefault(sid, {}), made, warn))      # (a Lava Spout Lift no wire runs: the game's module, switched on)
            from . import timeblock
            log.extend(f"{sid}: {x}" for x in timeblock.lone_signs(self, lay, touched.setdefault(sid, {}), made, warn))      # (Song of Time signs no group drives: room 16's module)
            from . import loadzone
            log.extend(f"{sid}: {x}" for x in loadzone.build_all(self, lay, layouts, touched.setdefault(sid, {}), made, warn))      # (a Load Zone: the game's own exit set around its box, oot/loadzone.py)
            log.extend(f"{sid}: {x}" for x in _bounds.build_all(self, lay, touched.setdefault(sid, {}), made, warn))      # (a Kill Box: the game's void-out module on its box, oot/bounds.py)
            from . import lightzone
            log.extend(f"{sid}: {x}" for x in lightzone.build_all(self, lay, touched.setdefault(sid, {}), made, warn))      # (a Light Zone: the game's own look zone, its module and any new look file, oot/lightzone.py)
            from . import enemyset
            warn.extend(enemyset.no_path_left(self, lay))
            from . import shops as shops_
            log.extend(f"{sid}: {x}" for x in shops_.fix_boards(self, lay, touched.setdefault(sid, {}), made, warn))      # (a shelf that sells something else: the board under it follows)
            from . import lock as lock_
            log.extend(f"{sid}: {x}" for x in lock_.keyed_doors(self, lay, touched.setdefault(sid, {}), made, warn))      # (a sliding door that needs a small key: the game's chain-lock set. Before the plain door set)
            log.extend(f"{sid}: {x}" for x in lock_.boss_doors(self, lay, touched.setdefault(sid, {}), made, warn))      # (a boss door with its Boss lock on: the game's boss chain-lock set. Before the plain door set)
            from . import doorset
            log.extend(f"{sid}: {x}" for x in doorset.build_rest(self, lay, touched.setdefault(sid, {}), made, warn))      # (a sliding door no wire runs: its door set, no bars. oot/doorset.py)
            if getattr(self, "tp_doors", None):      # (a door's TP Channel: its own opening events, once every door's strings are set. Only maps with one: oot/tpdoor.py)
                from . import tpdoor
                log.extend(f"{sid}: {x}" for x in tpdoor.apply(self, lay, touched.setdefault(sid, {}), made, warn))
            from . import dodongo
            log.extend(f"{sid}: {x}" for x in dodongo.travel(self, lay, warn))      # (Dodongo's lava pillar: Rise, Speed; the octagon floor's Bob)
            from . import movespike
            log.extend(f"{sid}: {x}" for x in movespike.follow(self, lay, touched.get(sid, {}), made, layouts))      # (a moved or copied game spike, or a placed Full Room's, takes its game path along)
            from . import gamedoor
            log.extend(f"{sid}: {x}" for x in gamedoor.finish(self, lay, warn))      # (a door of the level's own a Door opened wire waits for: its room's module copied with the read. After every pass that writes a group's module)
            from . import gameslot
            log.extend(f"{sid}: {x}" for x in gameslot.finish(self, lay, warn))      # (an object of the level's own as a Then or a When: its room's module copied with the join; after gamedoor's, adding to its copies)
            warn.extend(self.progressive_chests(lay, touched.get(sid, {})))
            warn.extend(self.place_in_rooms(lay, touched.get(sid, {})))
            log.extend(f"{sid}: {x}" for x in units.finish(self, lay, made, warn))      # (a unit's parts in its body's room)
            doorset.finish(self, lay)      # (a door's bars and push wall in the door's room)
            from . import solid as solid_
            log.extend(f"{sid}: {x}" for x in solid_.finish(self, lay, touched.get(sid, {}), warn))      # (a wired piece with a fixed body, the Torch: its solid clone, last of all)
            from . import cut as cut_
            log.extend(f"{sid}: {x}" for x in cut_.scenery(self, lay, touched.setdefault(sid, {}), made, warn))      # (the game's own scenery a Cut Box reaches into: its cut copy, oot/cut.py)
            from . import stillbake
            log.extend(f"{sid}: {x}" for x in stillbake.place(self, lay, touched.get(sid, {}), warn))      # (a solid piece that stands still: the game's own still scenery, its collision baked. After every pass that wires or cuts a piece)
            warn.extend(multi.other_room_warnings(self, lay))      # (a wire across dungeon rooms: an enemy only wakes in its own room)
            warn.extend(multi.shared_piece_errors(self, lay))      # (an actor in two AI groups: the game never does it)
            from . import scrubs as scrubs_
            log.extend(f"{sid}: {x}" for x in scrubs_.pair_the_rest(self, lay, touched.setdefault(sid, {}), made, warn))      # (a scrub comes with its leaf and the game's own set: before the controller)
            from . import scrubtalk
            log.extend(f"{sid}: {x}" for x in scrubtalk.finish(self, lay))      # (a scrub with its own words names its own talk: after his default goods are filled in)
            from . import brain   # (every enemy added and not already in a group gets the Maker controller: oot/brain.py)
            skip = {h for (s_, h) in getattr(self, "no_controller", set()) if s_ == sid}
            log.extend(f"{sid}: {x}" for x in brain.control_the_rest(self, lay, touched.setdefault(sid, {}), skip, made))
            log.extend(f"{sid}: {x}" for x in self.link_group_lists(lay))
            from . import actorcount
            warn.extend(actorcount.check(self, lay))      # (more full actors near one spot than the game ever has: a test level froze so)
            warn.extend(self.validate(lay, touched.get(sid, {})))
        log.extend(roomstest.finish(self, doc, layouts, made))      # (test builds only, as above)
        log.extend(roomdoors.finish(self, doc, changes, layouts, made))      # (objects' own room numbers: PREPARED, off unless ZMAKER_ROOM_KEYS=1; oot/roomdoors.py)
        warn.extend(self.start_pos(layouts)[1])
        return layouts, log, warn, {k: hexh(v) for k, v in made.items()}

    def link_group_lists(self, lay):
        """The game lists the members of every AI group of two or more objects in a `SimultaneousGroups` entry and a `FarDeleteGroups` entry (the same members; 1,775 of the 2,413 groups
        have all their members in ONE such entry, 2,383 some; the other groups share members, so their entries are the union; the game's single-member groups have none). Our generated
        groups (`Logic/Module/Mk...`) and the game's own copied by `copy_group` never did: MAKER 36, found while looking for why an enemy that a group creates never appears (all 88
        enemies of the game's groups with a wired `Logic_Create` are in such an entry). Added here, merged with an entry that already holds a member. Off with ZMAKER_NO_GROUP_LISTS=1
        (to compare). (log lines)"""
        if os.environ.get("ZMAKER_NO_GROUP_LISTS") == "1" or "Static" not in lay.root: return []
        st = lay.root["Static"]
        out = []
        for gw in WHICH:
            for ag in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
                ours = "/Module/Mk" in str(ag.get("Logic", "")) or int(ag.get("Hash", 0)) in getattr(self, "copied_groups", set())
                if not ours: continue
                hs = [int(r["Reference"]) for r in ag.get("References", []) if "Reference" in r and r.get("Id") != "AiGroup"]
                if any(h in getattr(self, "no_lists", set()) for h in hs): continue      # (a trigger change with "nolists": true: that group is built the old way, for a side-by-side pen)
                hs = [h for h in dict.fromkeys(hs) if lay.find(h)[1] is not None]
                if len(hs) < 2: continue
                for key in ("FarDeleteGroups", "SimultaneousGroups"):
                    lists = st.setdefault(key, [])
                    hit = [g for g in lists if any(int(x) in hs for x in g)]
                    merged = list(dict.fromkeys([int(x) for g in hit for x in g] + hs))
                    for g in hit: lists.remove(g)
                    lists.append([byml.U64(x) for x in merged])
                out.append(f"group {str(ag.get('Logic')).rsplit('/', 1)[-1]}: its {len(hs)} objects listed together (SimultaneousGroups, FarDeleteGroups), as the game does")
        return out

    def progressive_chests(self, lay, touched):
        """A chest the document gives a once-only item (a shield: oot/items.py `CHECKED`) gets the game's pair: it becomes the check chest (`Obj_TBox_A_06`, keeping `_NoBake`) with
        `Drop__CheckActor` = the item and `Drop__DropActor_Substitute` = what it gives if Link already has it. A chest that has a check already is left as it is. (info lines)"""
        from . import items
        out = []
        for h, what in list(touched.items()):
            if what == "delete": continue
            w, a = lay.find(h)
            if a is None: continue
            t = str(a["Gyaml"])
            d = a.get("Dynamic") or {}
            if not t.startswith("Obj_TBox_A_0") or t.startswith(items.CHECK_KIND) or "Drop__CheckActor" in d: continue
            c = items.checked(str(d.get("Drop__DropActor")))
            if c is None: continue
            a["Gyaml"] = items.CHECK_KIND + ("_NoBake" if t.endswith("_NoBake") else "")
            d = a.setdefault("Dynamic", {})
            d["Drop__CheckActor"] = to_byml(c["check"], d.get("Drop__CheckActor"))
            d["Drop__DropActor_Substitute"] = to_byml(c["substitute"], d.get("Drop__DropActor_Substitute"))
            out.append(W("info", "chest-once-only", items.CHECKED_NOTE, set=lay.id, hash=h, item=str(d["Drop__DropActor"]), substitute=c["substitute"]))
        return out

    ROOM_DONORS = 5     # (the game's pieces nearest to a new one that vote for its room)
    ROOM_CHECK_OFF = ("Enemy_Dodongo", "Enemy_BabyDodongo")   # (their brains check the room in the wait, wander and attack: the check is off for them)
    MIN_ROOMS = 8       # (a set with fewer pieces that have a room index is not a dungeon)

    def place_in_rooms(self, lay, touched):
        """Every piece added to a dungeon gets the room of the spot it stands in, as the game's own pieces have (`Dynamic.DefaultDungeonRoomIndex`, which a clean add
        drops from its template; the editor shows "No room" for one without it): the room most of the five game pieces nearest to it (in 3D) are in. Only for the types the
        game itself places with a room, and never over an index the change set itself. Also: a Moblin always walks a path in the game (its brain is the patrol: without a
        rail it stays on patrol and never fights, seen 2026-11-12), so an added Moblin with no path is an error in plain words. (warnings)"""
        out, later = [], []
        donors = []
        for _, a in lay.actors():
            r = (a.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")
            if isinstance(r, int) and not isinstance(r, bool) and isinstance(a.get("Translate"), list) and int(a["Hash"]) not in touched: donors.append((a["Translate"], r, a))
        for h, what in list(touched.items()):
            if what != "add": continue
            w, a = lay.find(h)
            if a is None: continue
            t = str(a["Gyaml"])
            if t.startswith("Enemy_Moblin") and not t.startswith("Enemy_Moblin_Club") and not a.get("Rails"):
                out.append(W("error", "enemy-needs-path", "A Moblin walks a path in the game and fights from it: without a path it stays on patrol and never attacks. Draw a path for it, "
                             "or use the Club Moblin.", set=lay.id, hash=h))
            from . import enemyset, platevariant
            base = enemyset.base_of(t) or platevariant.base_of(t) or t
            if len(donors) < self.MIN_ROOMS:
                # A map with no rooms (a field: the Desert Colossus). An enemy the game keeps in rooms brings its room check with it ("Link is not
                # in my room": tasks/ENEMIES.md, Rooms), and out here there is no room for Link to be in: it never comes out. Seen in
                # testing, 2026-11-19, in the Desert Colossus: every added enemy was gone but the Like Like and Jabu-Jabu's Biri, while
                # three Lizalfos on the Spirit Temple's sand, which the lines below give the key, stood there. So here too the check is
                # switched off, unless the change itself says to keep it: for a ROOM KIND, one the game places in a dungeon's rooms and never in
                # the open overworld (only in rooms and in grottos: Lizalfos, Dinolfos, Wolfos, Baby Dodongo, Iron Knuckle, Amos, Gibdo ...). A
                # field kind (Tektite, Skulltula, Deku Baba, Octorok: the game has them in the open with no room key) gets none, as the game's
                # (tasks/GROUND.md 15)
                if (t.startswith("Enemy_") and base in self.index.rooms and not self.index.open_air.get(base)
                        and (a.get("Dynamic") or {}).get("IsDungeonRoomCheckDisable") is not False):
                    dyn = a.setdefault("Dynamic", {})
                    dyn["IsDungeonRoomCheckDisable"] = to_byml(True, dyn.get("IsDungeonRoomCheckDisable"))
                continue
            p = a.get("Translate")
            if not isinstance(p, list): continue
            has_room_key = "DefaultDungeonRoomIndex" in (a.get("Dynamic") or {})
            dist = lambda d: sum((d[0][i] - p[i]) ** 2 for i in range(3))
            near = sorted(donors, key=dist)[:self.ROOM_DONORS]
            votes = {}
            for d in near: votes[d[1]] = votes.get(d[1], 0) + 1
            if base in self.index.rooms and not has_room_key:   # (a type the game never places with a room gets no index)
                room = max(votes, key=lambda r: (votes[r], -min(dist(d) for d in near if d[1] == r)))
                dyn = a.setdefault("Dynamic", {})
                dyn["DefaultDungeonRoomIndex"] = type(near[0][2]["Dynamic"]["DefaultDungeonRoomIndex"])(room)
            # A dungeon "room" is a baked volume (VolumeStats), not a piece's index: the five-neighbour vote is only an approximation (the brain reader, 2026-11-12). Until the
            # volumes can be read, an enemy's room check is switched off (`IsDungeonRoomCheckDisable`) wherever the room is not certain: the Dodongo and Baby Dodongo always (their brains
            # check it in the wait, wander and attack), any enemy whose five nearest game pieces do not agree, and any enemy on a spot the game's own pieces do not surround (a new space:
            # none of them within SURROUND_M, or fewer than three of the four quarters round it holding one). The index above is still given where the game has one for the type.
            if t.startswith("Enemy_") and not (a.get("Dynamic") or {}).get("IsDungeonRoomCheckDisable") is False:
                if base in self.ROOM_CHECK_OFF or len(votes) > 1 or not self.surrounded(donors, p):
                    keep = getattr(self, "room_keep", {}).get((lay.id, h))      # (signal layer: an enemy that feeds a signal keeps its room check ON when its room key agrees with the pieces of its group, as the game's own fire-wall groups do; decided below, once every piece has its key)
                    if keep is not None and base not in self.ROOM_CHECK_OFF: later.append((h, a, keep))
                    else:
                        dyn = a.setdefault("Dynamic", {})
                        dyn["IsDungeonRoomCheckDisable"] = to_byml(True, dyn.get("IsDungeonRoomCheckDisable"))
        for h, a, keep in later:
            own = (a.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")
            keys = {(lay.find(x)[1].get("Dynamic") or {}).get("DefaultDungeonRoomIndex") for x in keep if lay.find(x)[1] is not None}
            keys.discard(None)
            if own is not None and (not keys or keys == {own}): continue      # (they agree: the check stays on)
            dyn = a.setdefault("Dynamic", {})
            dyn["IsDungeonRoomCheckDisable"] = to_byml(True, dyn.get("IsDungeonRoomCheckDisable"))
        return out

    SURROUND_M = 12.0   # (a spot is "surrounded" when game pieces within this many metres (flat) lie in at least three of the four quarters round it)

    def surrounded(self, donors, p):
        quarters = set()
        for t_, r_, _ in donors:
            dx, dz = t_[0] - p[0], t_[2] - p[2]
            if dx * dx + dz * dz <= self.SURROUND_M ** 2: quarters.add((dx >= 0, dz >= 0))
        return len(quarters) >= 3

    def start_pos(self, layouts):
        """The game takes arrival points from Banc/BancBasedResource/StartPos.byml ({set: {StartPos Name: {Trans,
        Rot}}}, a copy of the layouts' StartPos objects; D1), not from the layouts. (the table with the moved StartPos
        objects written in, or None when none moved; warnings)"""
        warn, table, changed = [], None, False
        for lay in layouts.values():
            sname = lay.id.split("/", 1)[1]
            orig = {}
            for w in lay.rel:
                for a in byml.read(lay.orig[w])[1].get("Actors") or []:
                    if a.get("Gyaml") == START_POS_TYPE: orig[int(a["Hash"])] = a
            now = {int(a["Hash"]): a for _, a in lay.actors() if a.get("Gyaml") == START_POS_TYPE}
            for h in sorted(set(now) - set(orig)):
                name, a = str(now[h].get("Name", "") or ""), now[h]
                if table is None: table = byml.read(self.game.read(START_POS_TABLE)[0])[1]
                entries = table.get(sname)
                if not name or not isinstance(entries, dict):
                    warn.append(W("warning", "start-pos-new", f"a new arrival point ({name!r}) is not in the game's "
                                  "arrival table: " + ("it has no Name for an entrance to give" if not name else
                                                       f"the table has no section for {sname}") + ", so nothing will "
                                  "arrive there", set=lay.id, hash=h))
                    continue
                if name in entries:
                    warn.append(W("warning", "start-pos-name-taken", f"{sname} already has an arrival point named "
                                  f"{name!r} in the game's arrival table: an entrance naming it arrives there, not "
                                  "here (give this one its own Name)", set=lay.id, hash=h))
                    continue
                entries[name] = {"Rot": [float(x) for x in a.get("Rotate", [0, 0, 0])],
                                 "Trans": [float(x) for x in a.get("Translate", [0, 0, 0])]}
                changed = True
                warn.append(W("info", "start-pos-table-new", f"the new arrival point {name!r} is added to the game's "
                              f"arrival table ({START_POS_TABLE}): an entrance naming it in {sname} arrives here. A "
                              "new arrival has not been run in game yet", set=lay.id, hash=h))
            for h in sorted(set(orig) - set(now)):
                warn.append(W("warning", "start-pos-deleted", f"the arrival point {orig[h].get('Name', '')!r} stays in "
                              "the game's arrival table: arriving there still works, at its old place",
                              set=lay.id, hash=h))
            for h in sorted(set(orig) & set(now)):
                o, a = orig[h], now[h]
                if o.get("Translate") == a.get("Translate") and o.get("Rotate") == a.get("Rotate"): continue
                if table is None: table = byml.read(self.game.read(START_POS_TABLE)[0])[1]
                name = a.get("Name", "")
                e = (table.get(sname) or {}).get(name)
                f32 = lambda v: [struct.unpack("<f", struct.pack("<f", float(x)))[0] for x in v]
                if e is None or f32(e.get("Trans", [])) != f32(o.get("Translate", [0, 0, 0])):
                    warn.append(W("warning", "start-pos-other", f"the game's arrival table takes {name!r} in {sname} "
                                  "from another StartPos of that name, not this one: moving this one moves no "
                                  "arrival", set=lay.id, hash=h))
                    continue
                e["Trans"] = [float(x) for x in a.get("Translate", [0, 0, 0])]
                if "Rot" in e or any(float(x) for x in a.get("Rotate", [0, 0, 0])):
                    e["Rot"] = [float(x) for x in a.get("Rotate", [0, 0, 0])]
                changed = True
                warn.append(W("info", "start-pos-table", f"the arrival point {name!r} moves: the game's arrival table "
                              f"({START_POS_TABLE}) is written too. Seen working in Kokiri Forest; one moved onto the "
                              "Desert Colossus statue's hand left the screen black (not explained): try it in game",
                              set=lay.id, hash=h))
        return (table if changed else None), warn

    def _enemy_change(self, lay, c, made):
        """an add / tune / set of an Enemy_ piece (its "Stays gone" is built in oot/multi.py `stays_gone_enemies`)"""
        from . import savedflags
        if not savedflags.enabled(): return False
        if c.get("op") == "add": return str(c.get("type", "")).startswith("Enemy_")
        if c.get("op") in ("tune", "set") and "hash" in c:
            try:
                a = lay.find(parse_hash(c["hash"], made))[1]
            except Exception:
                return False
            return a is not None and str(a["Gyaml"]).startswith("Enemy_")
        return False

    def _one(self, lay, c, cid, made, warn, touched):
        op = c.get("op")
        if op not in OPS: raise ChangeError(f"unknown op {op!r} (one of {', '.join(OPS)})")
        if c.get("remember") not in (None, "back", "done"): raise ChangeError("remember is 'back' (comes back each visit) or 'done' (stays done)")
        if c.get("remember") == "done" and not any(cid in r["given"] for r in getattr(self, "chest_memory", {}).values()) and not self._enemy_change(lay, c, made):
            warn.append(W("info", "remember-not-built", "'Stays done' is not built yet: nothing is saved between visits, so it comes back when the area loads again.", change=cid, set=lay.id))

        def target(key="hash"):
            if key not in c: raise ChangeError(f"{op}: no {key!r}")
            h = parse_hash(c[key], made)
            w, a = lay.find(h)
            if a is None: raise ChangeError(f"{op}: no object {hexh(h)} in {lay.id}")
            if touched.get(h) == "delete" and (lay.id, h) in self.kept:      # (a removed piece kept, shrunk, only for its baked collision: removed all the same,
                raise ChangeError(f"{op}: no object {hexh(h)} in {lay.id}: an earlier step removed it")      # so a later step on it is refused as for one taken out. tests/test_delete_twice.py)
            return h, w, a

        if op == "move":
            h, w, a = target()
            if not any(k in c for k in ("translate", "rotate", "scale")): raise ChangeError("move: nothing to change")
            self._grown(lay, h, a, made)
            for k, key, default in (("translate", "Translate", None), ("rotate", "Rotate", [0.0, 0.0, 0.0]),
                                    ("scale", "Scale", [1.0, 1.0, 1.0])):
                if k not in c: continue
                v = vec3(c[k], k)
                if key == "Scale" and isinstance(v, float): v = [v, v, v]
                if key not in a and v == default: continue   # (keep simple objects simple: no default written)
                a[key] = v
            touched[h] = "move"
            # THE GAME'S OWN SCENERY, MOVED (a design decision, 2026-11-14).
            # A scenery piece's collision is baked into the area at its original place, and the game switches that off when the piece
            # is moved (FINDINGS test 1: "no collision at all ... and its old place is open too"): moved as it is, a ladder could not
            # be climbed. So a moved scenery piece whose type can take the solid recipe (oot/solid.py: its own shape, the clone with
            # a moving body) becomes that solid clone where it stands, as a new piece of that type would be: its collision goes with it.
            # A type that can't keeps the "no-collision" warning below.
            # THE BAKED BODY IS SWITCHED OFF BY THE PIECE ITSELF (seen in testing, 2026-11-16: a cliff and a tree rebuilt that way, moved far off, left their collision,
            # invisible, where they stood): the game turns a moved piece's baked body off only through that piece (test 1); a copy of another type
            # under its Hash does not. So a piece with a baked body (oot/baked.py, from the area's bake files) drawn by a stand-in stays in the level as itself,
            # shrunk out of sight inside its solid copy, which is a piece of its own (a new Hash). A piece with no baked body is the copy itself, as before.
            # A solid copy keeps its size: the game places the very kind of body the copies use (Land_Kakariko_OuterSet_A_10, Ptm_ObjKinematicLarge_01) at
            # 1.2 to 1.43 times (a design decision, 2026-11-16).
            t0 = str(a["Gyaml"])
            from . import baked, solid, markers
            # (THE GAME'S OWN INVISIBLE WALLS, MOVED OR RESIZED: a design decision, 2026-11-16: they can be moved and removed. The game
            # builds every one of them into the area ahead, as scenery (oot/baked.py), so moved as itself one stops nothing where it goes, as a new one stopped
            # nothing before it was a solid copy (the Invisible Wall tile). The same rule as scenery: its solid copy, which keeps who it stops (solid.py OWN_BODY))
            wall = markers.kind(t0) == "airwall"
            twin = self.twins.get((lay.id, h))
            if twin is not None:      # (moved again: the solid copy takes the move, the piece itself follows it shrunk)
                b = lay.find(twin)[1]
                for k, key in (("translate", "Translate"), ("rotate", "Rotate"), ("scale", "Scale")):
                    if k not in c: continue
                    v = vec3(c[k], k)
                    if key == "Scale" and isinstance(v, float): v = [v, v, v]
                    b[key] = v
                baked.shrink(a, like=b)
            elif (t0.startswith(("Land_", "Tree_")) or a.get("Bakeable") is True or wall) and solid.base_of(t0) is None and (lay.id, h) not in self.clones \
                    and any(k in c for k in ("translate", "rotate", "scale")) and solid.problem(self.game, t0) is None:
                if baked.keeps_bake(self.game, lay, a):
                    b = copy.deepcopy(a)
                    h2 = self.fresh_hash(lay, f"{cid}/solid", made)
                    for k in ("Name", "Links", "Presence"): b.pop(k, None)
                    b["Hash"] = byml.U64(h2)
                    b["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(h2.to_bytes(8, "little"), digest_size=4).digest(), "little"))
                    b["Phive"] = {"Placement": {"ID": byml.U64(h2)}}
                    b["Gyaml"] = solid.clone_name(t0)
                    b["Bakeable"] = False
                    bw = "Dynamic" if "Dynamic" in lay.root else w      # (the recipe: the Dynamic layout)
                    lay.root[bw].setdefault("Actors", []).append(b)
                    self.clones[(lay.id, h2)] = t0
                    self.twins[(lay.id, h)] = h2
                    touched[h2] = "add"
                    baked.shrink(a, like=b)
                    warn.append(W("info", "moved-solid", f"{t0} is the game's own scenery: moved, its solid copy {b['Gyaml']} ({hexh(h2)}) stands in its "
                                  "place, so its collision goes with it; the object itself stays, shrunk out of sight inside it, so the game switches "
                                  "its baked collision off (as when an object is moved). Not seen in the game", change=cid, set=lay.id, hash=h))
                else:
                    a["Gyaml"] = solid.clone_name(t0)
                    a["Bakeable"] = False
                    self.clones[(lay.id, h)] = t0
                    warn.append(W("info", "moved-solid", f"{t0} is the game's own scenery: moved, it is placed as its solid copy "
                                  f"{a['Gyaml']} so it is solid where it stands (it has no baked collision to leave behind); "
                                  "not seen in the game for a moved object", change=cid, set=lay.id, hash=h))
            if "Phive" in a and "GroupGUID" in a["Phive"].get("Placement", {}):
                warn.append(W("warning", "moving-group", "it belongs to a physics placement group (it moves with a "
                              "platform or similar); moving it alone is untested", change=cid, set=lay.id, hash=h))
            return f"moved {a['Gyaml']} {hexh(h)} ({w})"

        if op == "empty":
            keep = c.get("keep", ["StartPos"])
            if not isinstance(keep, list) or not all(isinstance(k, str) for k in keep): raise ChangeError("empty: keep is a list of actor types")
            n = 0
            kept_h = {int(a["Hash"]) for w in WHICH for a in (lay.root.get(w) or {}).get("Actors") or [] if str(a.get("Gyaml")) in keep}
            guids = set()      # (the physics placement groups of the objects that go: Static `PhiveHeader.PlacementGroups`, `PlgGdTable`)
            for w in WHICH:
                r = lay.root.get(w)
                if not r: continue
                gone = [a for a in r.get("Actors") or [] if str(a.get("Gyaml")) not in keep]
                for a in gone:
                    touched[int(a["Hash"])] = "delete"
                    g = ((a.get("Phive") or {}).get("Placement") or {}).get("GroupGUID")
                    if g is not None: guids.add(int(g))
                n += len(gone)
                r["Actors"] = [a for a in r.get("Actors") or [] if str(a.get("Gyaml")) in keep]
            for w in WHICH:
                r = lay.root.get(w)
                if not r: continue
                # (what the kept objects are part of stays: a group whose every object is kept, a list entry pruned to the kept members - not wiped, MAKER 36)
                if "AiGroups" in r:
                    r["AiGroups"] = [g for g in r["AiGroups"] if g.get("References") and all("Reference" in x and int(x["Reference"]) in kept_h for x in g["References"] if x.get("Id") != "AiGroup")
                                     and not any(x.get("Id") == "AiGroup" for x in g["References"])]
                for key in ("FarDeleteGroups", "SimultaneousGroups"):
                    if key in r:
                        pruned = [[x for x in g if int(x) in kept_h] for g in r[key]]
                        r[key] = [g for g in pruned if len(g) >= 2]
                if "Rails" in r: r["Rails"] = []
                for a in r.get("Actors") or []:
                    if a.get("Links"):
                        ln = [l for l in a["Links"] if int(l.get("Dst", -1)) in kept_h]
                        if ln: a["Links"] = ln
                        else: a.pop("Links")
                    a.pop("Rails", None)
            st = lay.root.get("Static") or {}
            guids -= {int(((a.get("Phive") or {}).get("Placement") or {}).get("GroupGUID", -1)) for w in WHICH for a in (lay.root.get(w) or {}).get("Actors") or []}      # (a group a kept object still belongs to stays)
            if guids:
                ph = st.get("PhiveHeader")
                if isinstance(ph, dict) and "PlacementGroups" in ph:
                    ph["PlacementGroups"] = [g for g in ph["PlacementGroups"] if int(g.get("GroupGUID", -1)) not in guids]
                if isinstance(st.get("PlgGdTable"), list):
                    st["PlgGdTable"] = [g for g in st["PlgGdTable"] if int(g.get("PlgGuid", -1)) not in guids]
            return f"emptied the set: {n} objects, their groups, rails, links and physics placement groups removed (kept: {', '.join(keep) or 'nothing'}, with whatever of the game's own groups, lists and links is made only of them)"

        if op == "copy_group":
            return self._copy_group(lay, c, cid, made, warn, touched)

        if op == "delete":
            # (a piece an earlier delete of the level already took away: gone is what both asked for, so the second does nothing;
            # a reported bug, 2026-11-16: blocked by "A piece you removed: it isn't in this part of the level any more" for pieces removed once)
            h0 = parse_hash(c["hash"], made) if "hash" in c else None
            if h0 is not None and touched.get(h0) == "delete" and (lay.find(h0)[1] is None or (lay.id, h0) in self.kept):
                return f"delete {hexh(h0)}: already removed by an earlier step, nothing more to do"
            h, w, a = target()
            self._grown(lay, h, a, made)
            # (a map's own invisible walls, one mesh each: <map>_Airwall_Outer_Boundary round the part you play in, <map>_Airwall_Inner_Placed inside it.
            # Gone, Link and the camera can leave for what the game never finished. Allowed, but said (a design decision,
            # 2026-11-18: removing the boundary wall has side effects, so the user is told))
            g_ = str(a.get("Gyaml", ""))
            if "_Airwall_Outer_Boundary" in g_ or "_Airwall_Inner_Placed" in g_:
                outer = "_Airwall_Outer_Boundary" in g_
                warn.append(W("warning", "edge-wall-removed", "%s is %s: one invisible wall that stops Link and the camera%s. Without it they can leave for "
                              "places the game never finished (no ground cubes, no void-out, the backs of cliffs)" % (g_,
                              "the map's edge wall" if outer else "one of the map's own invisible walls", " all round the part you play in" if outer else ""),
                              change=cid, set=lay.id, hash=h))
            # (a piece with a baked body, drawn by a stand-in: gone, its collision would stay as an invisible wall, as a moved one's did in testing, 2026-11-16.
            # So it stays, shrunk out of sight a little below its place, and the game switches its baked body off as for a moved piece: oot/baked.py)
            from . import baked
            twin = self.twins.pop((lay.id, h), None)
            if twin is not None:      # (its solid copy goes with it)
                tw, b = lay.find(twin)
                if b is not None: lay.root[tw]["Actors"].remove(b)
                self.clones.pop((lay.id, twin), None)
                touched.pop(twin, None)
            if baked.keeps_bake(self.game, lay, a):
                if twin is None: baked.shrink(a, drop=baked.DROP)      # (a moved one is shrunk already, away from its bake)
                touched[h] = "delete"
                self.kept.add((lay.id, h))
                warn.append(W("info", "removed-kept", f"{a['Gyaml']} has baked collision: it stays, shrunk out of sight, so the game switches that "
                              "collision off instead of leaving an invisible wall. Not seen in the game", change=cid, set=lay.id, hash=h))
                return f"removed {a['Gyaml']} {hexh(h)} ({w}): kept shrunk out of sight for its baked collision"
            lay.root[w]["Actors"].remove(a)
            n_links = 0
            for _, o in lay.actors():
                if "Links" in o:
                    keep = [l for l in o["Links"] if int(l.get("Dst", -1)) != h]
                    n_links += len(o["Links"]) - len(keep)
                    if keep: o["Links"] = keep
                    else: del o["Links"]
            n_groups = 0
            for gw, k, g in list(lay.groups()):
                if any(int(x) == h for x in g):
                    g[:] = [x for x in g if int(x) != h]
                    n_groups += 1
                    if not g: lay.root[gw][k].remove(g)
            for gw in WHICH:
                for ag in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
                    for r in ag.get("References", []):
                        if int(r.get("Reference", -1)) == h:   # (seen in game: the area stays black, D1 test 1)
                            logic = str(ag.get("Logic", "?"))
                            warn.append(W("error", "ai-reference", f"the logic module {logic.rsplit('/', 1)[-1]} "
                                          f"(AI group {hexh(ag.get('Hash', 0))}) refers to this {a['Gyaml']} as "
                                          f"{r.get('Id', '?')}: deleting it leaves the area black when it loads "
                                          "(seen in game). Keep it; moving it is the alternative (untested for an object a logic module names)", change=cid,
                                          set=lay.id, hash=h, logic=logic, id=r.get("Id")))
            touched[h] = "delete"
            extra = []
            if n_links: extra.append(f"{n_links} links to it dropped")
            if n_groups: extra.append(f"left {n_groups} object groups")
            return f"deleted {a['Gyaml']} {hexh(h)} ({w})" + (f"; {', '.join(extra)}" if extra else "")

        if op == "add":
            t = c.get("type")
            if not isinstance(t, str) or not t: raise ChangeError("add: no type")
            src, src_file, how = None, None, ""
            if "from" in c:
                sh = parse_hash(c["from"], made)
                src_file, src = lay.find(sh)
                if src is None: raise ChangeError(f"add: no object {hexh(sh)} to copy in {lay.id}")
                if src["Gyaml"] != t and not src["Gyaml"].startswith(t + "_Mk"): raise ChangeError(f"add: {hexh(sh)} is a {src['Gyaml']}, not a {t}")      # (a piece the build itself renamed, a solid clone `_MkS` or a tuned enemy `_Mk<h>`, is still a `t`: a reported bug, 2026-11-13, a copied Wooden Ladder)
                how = f"copy of {hexh(sh)}"
            else:
                for w, a in lay.actors():
                    if a["Gyaml"] == t: src_file, src, how = w, a, f"conventions from {hexh(a['Hash'])}"; break
                if src is None and t in self.index.first:
                    sid, _, src = self.index.first[t]
                    how = f"conventions from {hexh(src['Hash'])} in {sid}"
            from . import native
            if native.is_enemy(t):   # (an enemy the game never places in this area may not fight there: a reported bug, 2026-11-12)
                st = native.status(self.index.areas, lay.id.split("/")[0], t)
                if st["fights"] == "unproven":
                    warn.append(W("warning", "enemy-not-native", f"{t} is not placed in {st['area']} by the game itself "
                                  f"(only in {', '.join(st['elsewhere']) or 'no layout'}): it may not fight here; "
                                  "not seen fighting here in a game run", change=cid, set=lay.id, area=st["area"]))
            from . import solid
            make_solid = solid.wanted(c, t)
            if make_solid:
                why = solid.problem(self.game, t)
                if why: raise ChangeError(f"add: can't be made solid: {why}")
            if make_solid and "Dynamic" in lay.root: w = "Dynamic"   # (the recipe: the Dynamic layout)
            elif "file" in c:
                if c["file"] not in WHICH: raise ChangeError(f"add: file must be Static or Dynamic")
                w = c["file"]
            elif native.is_enemy(t) and "from" not in c and "Dynamic" in lay.root: w = "Dynamic"   # (the game keeps its free enemies in Dynamic and its grouped ones in Static: 372 / 0 against
            #   102 / 795; a piece copied from a grouped enemy's file would stand in Static with no group. A patrol's rail and a trigger's group move it to Static themselves)
            elif src_file: w = src_file
            else:
                cnt = self.index.count.get(t, {"Static": 0, "Dynamic": 0})
                w = "Static" if cnt["Static"] > cnt["Dynamic"] else "Dynamic"
            if w not in lay.root: raise ChangeError(f"add: {lay.id} has no {w} layout")
            if src is None:
                from . import ocarina as _ocarina
                if t != _ocarina.TYPE:      # (a Song Spot: the game places none of its editor type [files: 0], and the build makes each one its own actor from the
                    #   game's invisible song point, oot/ocarina.py TEMPLATE, its rows and client included: it has its template)
                    warn.append(W("warning", "no-template", f"no placement of {t} in the game to copy conventions "
                                  "from: written with only the basic fields", change=cid, set=lay.id))
                new = {"Gyaml": t}
            else:
                new = copy.deepcopy(src)
                new["Gyaml"] = t      # (never the build's own clone name of the copied piece: the copy is made solid or tuned by its own change)
                for k in ("Hash", "SRTHash", "Name", "Links", "Translate", "Rotate", "Scale"): new.pop(k, None)
            # (clean, the default unless the change copies a named object with "from": nothing story-related comes
            # along from the template: event keys, Presence conditions, Name, links, rails, room index)
            clean = c.get("clean", "from" not in c) is not False
            if clean:
                for k in list(new):
                    if k in CLEAN_TOP or story_key(k, new[k]): new.pop(k)
                if native.is_enemy(t):      # (the placement flags only 9 of the game's 1,503 enemies carry, none of the 88 whose Logic_Create a group drives: MAKER 36)
                    for k in ("IsPhysicsStable", "IsForceActive"): new.pop(k, None)
                if "Dynamic" in new:
                    d = clean_dynamic(new["Dynamic"])
                    if d: new["Dynamic"] = type(new["Dynamic"])(d) if isinstance(new["Dynamic"], dict) else d
                    else: new.pop("Dynamic")
            if "hash" in c: h = parse_hash(c["hash"], made)
            else: h = self.fresh_hash(lay, cid, made)
            if h <= 0 or h >= 1 << 64: raise ChangeError(f"add: hash {h} is not a 64-bit value")
            made[cid] = h
            new["Hash"] = byml.U64(h)
            new["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(h.to_bytes(8, "little"), digest_size=4).digest(), "little") if c.get("srt") is None else int(c["srt"]))      # ("srt": a game object's own SRTHash, for the borrowed-identity control: tasks/specs/near_control.json)
            new["Phive"] = {"Placement": {"ID": byml.U64(h)}}
            new["Translate"] = vec3(c.get("translate"), "translate")
            for k, key, default in (("rotate", "Rotate", [0.0, 0.0, 0.0]), ("scale", "Scale", [1.0, 1.0, 1.0])):
                v = c.get(k)
                if v is None: continue
                v = vec3(v, k)
                if isinstance(v, float): v = [v, v, v]
                if v != default: new[key] = v
            if c.get("floorBox") and t == "Area" and not c.get("oob"):      # (a Trigger Box drawn from the floor up: the game wants its centre at the floor, oot/area.py FLOOR_REACH. Not a Kill Box: where it is drawn)
                from . import area as _area
                tr = list(new["Translate"]); tr[1] = _area.build_y(tr[1], (new.get("Scale") or [1.0, 1.0, 1.0])[1]); new["Translate"] = vec3(tr, "translate")
            if t in BASE_ROTATE and not c.get("flat"):
                r = list(new.get("Rotate", [0.0, 0.0, 0.0]))
                if r[0] == 0.0 and r[2] == 0.0: new["Rotate"] = [BASE_ROTATE[t], r[1], 0.0]
            if "name" in c: new["Name"] = str(c["name"])
            if "dynamic" in c:
                if not isinstance(c["dynamic"], dict): raise ChangeError("add: dynamic must be an object")
                dyn = {} if (c.get("replace_dynamic") or (clean and c.get("replace_dynamic") is not False))                     else new.get("Dynamic", {})
                for k, v in c["dynamic"].items():
                    if v is None: dyn.pop(k, None)
                    else: dyn[k] = dyn_byml(self.game, t, k, v, dyn.get(k))
                if dyn: new["Dynamic"] = dyn
                else: new.pop("Dynamic", None)
            if make_solid:   # (the clone in place of the base: Bakeable false, no Presence; its size kept, as `move` says why)
                new.pop("Presence", None)
                new["Gyaml"] = solid.clone_name(t)
                new["Bakeable"] = False
                self.clones[(lay.id, h)] = t
                if self.cut_boxes.get(lay.id):      # (a Cut Box reaches into it: its own cut copy in place of the solid copy, oot/cut.py)
                    from . import cut as _cut
                    size = _cut._vec(new.get("Scale"), [1, 1, 1])
                    boxes = _cut.touching(self.game, t, _cut.local_boxes(_cut.for_piece(self.cut_boxes[lay.id], t, added=True), new.get("Translate"), new.get("Rotate"), size), size)      # (a door's Cut Box cuts the game's walls only: never what the level placed)
                    if boxes:      # (its Cutting list in the editor, by the add's own name; unticked there, it stays whole)
                        _cut.note_reach(self, lay.id, "@" + str(cid), t, boxes, True)
                        boxes = _cut.for_ref(boxes, "@" + str(cid))
                    if boxes:
                        why_not = _cut.solid_of(self.game, t)[1]
                        if not why_not:
                            try:
                                if not _cut.changed(_cut.report(self.game, t, boxes, tuple(float(x) for x in size))): boxes = []      # (made here, kept for the files; a box that only grazes it changes nothing: the plain solid copy)
                            except _cut.CutError as e: why_not = str(e)
                        if not boxes: pass
                        elif why_not: warn.append(W("warning", "cut-not-possible", f"{t} is crossed by a Cut Box but can't be cut: {why_not}. It is placed whole.", change=cid, set=lay.id))
                        else:
                            new["Gyaml"] = _cut.clone_name(t, _cut.key(t, boxes, size))
                            self.cuts[(lay.id, h)] = (t, boxes, tuple(float(x) for x in size))
                            del self.clones[(lay.id, h)]
            if c.get("controller") is False: self.no_controller.add((lay.id, h))
            from . import water as _water
            wbase = _water.copy_of(c, t)
            if wbase:   # (a Water or Poison Water piece: a copy of the game's plane that becomes a real actor with a water body, same model and look; oot/water.py)
                new["Gyaml"] = _water.clone_name(wbase)
                self.__dict__.setdefault("water_copies", set()).add(wbase)
                warn.append(W("info", "water-swim" if wbase == _water.SWIM_TYPE else "poison-water", _water.NOTES[wbase], change=cid, set=lay.id))
            lay.root[w].setdefault("Actors", []).append(new)
            for l in c.get("links", []) or []:
                self._link(lay, new, h, l, made)
            joined = 0
            if "from" in c:
                for _, _, g in list(lay.groups()):
                    if any(int(x) == int(src["Hash"]) for x in g):
                        g.append(byml.U64(h))
                        joined += 1
            touched[h] = "add"
            if src is not None and "from" in c and t.startswith("Obj_MoveSpike_"): self.__dict__.setdefault("spike_from", {})[(lay.id, h)] = int(src["Hash"])      # (a copied spike takes its game path along: oot/movespike.py follow)
            if c.get("plants") is not False and _plants_on(self.game, t): self.grow[(lay.id, h)] = t      # (the moss and ferns the game grew on this kind of piece come with it; only on the still world: oot/foliage.py bears)
            return (f"added {t} {hexh(h)} ({w}, {how or 'no template'})" + (", as the solid clone " + new["Gyaml"] if make_solid else "") + (f", in {joined} object groups" if joined else ""))

        if op == "set":
            h, w, a = target()
            key = c.get("key")
            if not isinstance(key, str) or not key: raise ChangeError("set: no key")
            where = c.get("in", "Dynamic")
            if where == "Dynamic":
                d = a.setdefault("Dynamic", {})
                old = d.get(key)
                if c.get("value") is None: d.pop(key, None)
                else: d[key] = dyn_byml(self.game, str(a.get("Gyaml")), key, c["value"], old)
                if not d: del a["Dynamic"]
            elif where == "":
                if key in NO_SET: raise ChangeError(f"set: {key} can't be set (use move, link or unlink)")
                old = a.get(key)
                if c.get("value") is None: a.pop(key, None)
                else: a[key] = to_byml(c["value"], old)
            else: raise ChangeError(f"set: in must be \"Dynamic\" or \"\"")
            touched.setdefault(h, "set")
            return f"{a['Gyaml']} {hexh(h)}: {(where + '.') if where else ''}{key} = {c.get('value')!r} (was {level.jsonable(old)!r})"

        if op == "trigger" and c.get("nolists") is True and isinstance(c.get("then"), dict):      # (side-by-side control: this trigger's group gets no Simultaneous/FarDelete entry)
            try: self.__dict__.setdefault("no_lists", set()).add(parse_hash(c["then"].get("target"), made))
            except Exception: pass
        if op == "trigger":   # ("When ... then ...": a preset, or a logic provider: oot.trigger)
            from . import multi, trigger
            waiting = multi.defer(self, lay, c, cid)
            if waiting: return waiting
            return trigger.apply(self, lay, c, cid, made, warn, touched)

        if op == "lock":   # (a door that opens with the level's own small key: oot.lock; not offered in the editor yet)
            from . import lock
            return lock.apply(self, lay, c, cid, made, warn, touched)

        if op == "tune":   # (a piece's settings: an enemy's behaviour, size and stats: oot.enemyset)
            if c.get("tp") is not None:      # (a door's TP Channel: oot/tpdoor.py builds it once every door is set; the rest of the tune as before)
                from . import tpdoor
                line = tpdoor.take(self, lay, c, cid, made)
                c = {k: v for k, v in c.items() if k != "tp"}
                if not (c.get("values") or c.get("remember") or c.get("light") is not None): return line
            if c.get("light") is not None:      # (the object's Light choice: oot/objlight.py; the rest of the tune as before)
                from . import objlight
                h = parse_hash(c.get("hash"), made) if "hash" in c else None
                a = lay.find(h)[1] if h is not None else None
                if a is None: raise ChangeError(f"tune: no object {c.get('hash')} in {lay.id}")
                bad = objlight.check(c["light"], touched.get(h) == "add")
                if bad: raise ChangeError(f"tune: {bad}")
                self.light_choice[(lay.id, h)] = c["light"]
                c = {k: v for k, v in c.items() if k != "light"}
                if not (c.get("values") or c.get("remember")): return f"light {objlight.WORDS[self.light_choice[(lay.id, h)]]}: {a['Gyaml']} {hexh(h)}"
            from . import enemyset
            return enemyset.apply(self, lay, c, cid, made, warn, touched)

        if op == "rail":   # (a platform that moves along a drawn rail: oot.rail)
            from . import rail
            return rail.apply(self, lay, c, cid, made, warn, touched)

        if op == "orbit":   # (a circling spike round a centre: oot.movespike)
            from . import movespike
            return movespike.apply(self, lay, c, cid, made, warn, touched)

        if op == "condition":   # (a chest that appears when a switch is hit: oot.appear)
            from . import appear
            return appear.apply(self, lay, c, cid, made, warn, touched)

        if op == "text":
            h, w, a = target()
            t = a["Gyaml"]
            if sign_limits(self.game, t) is None: raise ChangeError(f"text: {t} {hexh(h)} is not a sign that can take text")
            from . import scrubtalk
            talker = scrubtalk.kind_of(self.game, t)      # (a Business Scrub: its own words when caught, its own talk row: oot/scrubtalk.py)
            probs = text_problems(c.get("text"))
            bad = [p["message"] for p in probs if p["level"] == "error"]
            if bad: raise ChangeError(f"text: {'; '.join(bad)}")
            for p in probs:
                warn.append(W("warning", p["code"], p["message"], change=cid, set=lay.id, hash=h))
            key = (lay.id, h)
            if key in self.texts:
                warn.append(W("info", "text-again", f"this sign's text was set by change {self.texts[key]['id']} too: "
                              "the later one wins", change=cid, set=lay.id, hash=h))
            if talker:
                label = scrubtalk.label(h)
                self.texts[key] = {"set": lay.id, "hash": h, "type": t, "text": c["text"], "id": cid, "label": label, "talk": talker}
                touched.setdefault(h, "text")
                return f"{t} {hexh(h)}: its own words under {label} ({len(c['text'])} characters)"
            label = msbt.sign_label(h)   # (the sign's own message label: its Name; an event it started is turned off)
            a["Name"] = label
            d = a.get("Dynamic")
            if t in msbt.CHECK_TYPES:     # (a plaque, a skull: no sign of its own, so it is given the sign's scene, which shows the message under its Name)
                d = a.setdefault("Dynamic", {})
                d["IsUseEventNameInstanceParam"], d["EventNameFromInstanceParam"] = True, msbt.CHECK_EVENT
            elif d and d.get("IsUseEventNameInstanceParam"): d["IsUseEventNameInstanceParam"] = to_byml(False, d["IsUseEventNameInstanceParam"])
            self.texts[key] = {"set": lay.id, "hash": h, "type": t, "text": c["text"], "id": cid, "label": label}
            touched.setdefault(h, "text")
            return f"{t} {hexh(h)}: its text set under {label} ({len(c['text'])} characters)"

        if op == "link":
            h, w, a = target()
            self._link(lay, a, h, c, made)
            touched.setdefault(h, "link")
            return f"{a['Gyaml']} {hexh(h)} linked to {hexh(parse_hash(c.get('to'), made))}"

        if op == "unlink":
            h, w, a = target()
            dst = parse_hash(c.get("to"), made)
            before = a.get("Links", [])
            keep = [l for l in before if not (int(l["Dst"]) == dst and ("name" not in c or l.get("Name") == c["name"]))]
            if len(keep) == len(before): raise ChangeError(f"unlink: {hexh(h)} has no such link to {hexh(dst)}")
            if keep: a["Links"] = keep
            else: a.pop("Links", None)
            touched.setdefault(h, "link")
            return f"{a['Gyaml']} {hexh(h)}: {len(before) - len(keep)} links to {hexh(dst)} removed"

    def _link(self, lay, a, h, l, made):
        if not isinstance(l, dict) or "to" not in l: raise ChangeError(f"link: needs \"to\": {l!r}")
        dst = parse_hash(l["to"], made)
        typ = l.get("type", "Reference")
        a.setdefault("Links", []).append({"Dst": byml.U64(dst), "Gyaml": str(typ), "Name": str(l.get("name", typ)),
                                          "Src": byml.U64(h)})

    def _copy_group(self, lay, c, cid, made, warn, touched):
        """A game AI group copied as it is (MAKER 36: the control for 'near'): the game's own logic module, the References' Ids and Paths, and every object it names with every
        field of its placement (Phive block, Rotate, Scale, SRTHash, Dynamic); only the Hashes (so the Phive IDs, which equal them) are new. The group moves by one offset so that its
        first Area stands at `translate` [x, y, z]. {"from": {"set": "Area/Set", "group": "<text of the module's name>", "n": 0}, "translate": [x, y, z]}"""
        fr = c.get("from")
        if not isinstance(fr, dict) or not fr.get("set") or not isinstance(fr.get("group"), str): raise ChangeError("copy_group: from is {set, group: <part of the module's name>}")
        src, found = game_group(self.game, *self.set_id(fr["set"]), fr["group"], int(fr.get("n", 0)))
        if found is None: raise ChangeError(f"copy_group: {fr['set']} has no group whose module name has {fr['group']!r}")
        refs = [r for r in found.get("References", []) if "Reference" in r and r.get("Id") != "AiGroup"]
        if not refs: raise ChangeError("copy_group: that group names no objects")
        pairs = []
        for r in refs:
            w, a = src.find(int(r["Reference"]))
            if a is None: raise ChangeError(f"copy_group: the group names {hexh(int(r['Reference']))}, which {fr['set']} does not have")
            if w not in lay.root: raise ChangeError(f"copy_group: {lay.id} has no {w} layout")
            pairs.append((r, w, a))
        anchor = next((a for _, _, a in pairs if str(a["Gyaml"]) == "Area"), pairs[0][2])
        delta = [0.0, 0.0, 0.0]
        if c.get("translate") is not None:
            t = vec3(c["translate"], "translate")
            delta = [t[i] - float(anchor["Translate"][i]) for i in range(3)]
        replace, keep = c.get("replace") is True, c.get("keep_hashes") is True
        if keep and not replace: raise ChangeError("copy_group: keep_hashes needs replace (two objects can't share a hash)")
        if replace:        # (the original group and its objects go first, from THIS set: the copy takes their place, with new hashes or with the same ones)
            if lay.id != src.id: raise ChangeError("copy_group: replace works inside the set the group is from")
            gone = {int(r["Reference"]) for r in refs}
            for w_ in WHICH:
                rr = lay.root.get(w_)
                if not rr: continue
                rr["Actors"] = [x for x in rr.get("Actors") or [] if int(x["Hash"]) not in gone]
                rr["AiGroups"] = [g for g in rr.get("AiGroups") or [] if int(g.get("Hash", 0)) != int(found["Hash"])] if "AiGroups" in rr else []
                for key in ("FarDeleteGroups", "SimultaneousGroups"):
                    if key in rr: rr[key] = [[x for x in g if int(x) not in gone] for g in rr[key]]; rr[key] = [g for g in rr[key] if len(g) >= 2]
            for _, o in lay.actors():
                if o.get("Links"):
                    ln = [l for l in o["Links"] if int(l.get("Dst", -1)) not in gone]
                    if ln: o["Links"] = ln
                    else: o.pop("Links")
            for h_ in gone: touched[h_] = "delete"
        new_group = copy.deepcopy(found)
        new_group["Hash"] = byml.U64(int(found["Hash"]) if keep else self.fresh_hash(lay, f"{cid}/group", made))
        self.__dict__.setdefault("copied_groups", set()).add(int(new_group["Hash"]))
        made[f"{cid}:group"] = int(new_group["Hash"])
        names = []
        ours = c.get("ours") or []      # (reference Ids built the EDITOR's way instead of copied: a clean `add` of the same type at the same place, size and turn, put in the Static file; the bisect of tasks/specs/ft_bisect.json)
        if not isinstance(ours, list) or not all(isinstance(x, str) for x in ours): raise ChangeError("copy_group: ours is a list of reference Ids")
        for (r, w, a), nr in zip(pairs, [x for x in new_group["References"] if "Reference" in x and x.get("Id") != "AiGroup"]):
            if r["Id"] in ours:
                if keep: raise ChangeError("copy_group: ours can't keep the original hashes")
                ach = {"id": f"{cid}:{r['Id']}:ours", "set": lay.id, "op": "add", "type": str(a["Gyaml"]), "file": "Static",
                       "translate": [float(a["Translate"][i]) + delta[i] for i in range(3)]}
                if a.get("Rotate"): ach["rotate"] = [float(x) for x in a["Rotate"]]
                if a.get("Scale"): ach["scale"] = [float(x) for x in a["Scale"]]
                if isinstance(c.get("place"), dict) and r["Id"] in c["place"]: ach["translate"] = vec3(c["place"][r["Id"]], "place")
                self._one(lay, ach, ach["id"], made, warn, touched)
                h = made[ach["id"]]
                made[f"{cid}:{r['Id']}"] = h
                nr["Reference"] = byml.U64(h)
                if str(a["Gyaml"]) == "Area" and cid not in made: made[cid] = h
                names.append(f"{r['Id']} -> {hexh(h)} (built the editor's way)")
                continue
            new = copy.deepcopy(a)
            h = int(a["Hash"]) if keep else self.fresh_hash(lay, f"{cid}/{r['Id']}", made)
            made[f"{cid}:{r['Id']}"] = h
            new["Hash"] = byml.U64(h)
            if isinstance(new.get("Phive"), dict) and isinstance(new["Phive"].get("Placement"), dict) and "ID" in new["Phive"]["Placement"]:
                new["Phive"]["Placement"]["ID"] = byml.U64(h)
            new.pop("Links", None)
            new["Translate"] = [float(a["Translate"][i]) + delta[i] for i in range(3)]
            if isinstance(c.get("place"), dict) and r["Id"] in c["place"]: new["Translate"] = vec3(c["place"][r["Id"]], "place")      # (an object put at its own point: the Leever where Link can see it)
            lay.root[w].setdefault("Actors", []).append(new)
            nr["Reference"] = byml.U64(h)
            touched[h] = "add"
            if str(a["Gyaml"]) == "Area" and cid not in made: made[cid] = h
            names.append(f"{r['Id']} -> {hexh(h)}")
        ag_list = lay.root["Static"].setdefault("AiGroups", []) if "Static" in lay.root else None
        if ag_list is None: raise ChangeError(f"copy_group: {lay.id} has no Static layout")
        if c.get("no_group") is not True: ag_list.append(new_group)      # (no_group: the objects only; a trigger change can wire them with OUR module)
        else: self.__dict__.setdefault("copied_groups", set()).discard(int(new_group["Hash"]))
        return f"copied the game's group {str(found.get('Logic')).rsplit('/', 1)[-1]} from {fr['set']} as it is ({', '.join(names)}); moved by [{delta[0]:.2f}, {delta[1]:.2f}, {delta[2]:.2f}]"

    def fresh_hash(self, lay, cid, made):
        """a new object's Hash: from the mod and change id (the same every build), unused anywhere in the game"""
        game, here, mine = self.index.hashes, None, set(made.values())      # (looked up one after the other: a set of every hash in the game was made again for each new piece)
        n = 0
        while True:
            seed = f"{mod_key(self)}/{lay.id}/{cid}/{n}".encode()
            h = int.from_bytes(hashlib.blake2b(seed, digest_size=8).digest(), "little")
            if h and h not in game and h not in mine:
                if here is None: here = {int(a["Hash"]) for _, a in lay.actors()}
                if h not in here: return h
            n += 1

    # ---------------------------------------------------------------------------------------------- validating
    def validate(self, lay, touched=None):
        """Warnings for one set as it now is: duplicate hashes, links to missing objects, types not in the actor
        database, objects moved or added far outside the set's original extent, scenery that loses collision."""
        touched = touched or {}
        out = []
        seen = {}
        for w, a in lay.actors():
            h = int(a.get("Hash", -1))
            if h in seen: out.append(W("error", "duplicate-hash", f"two objects share this Hash ({a['Gyaml']}, "
                                       f"{seen[h]})", set=lay.id, hash=h))
            seen[h] = a["Gyaml"]
            pid = a.get("Phive", {}).get("Placement", {}).get("ID")
            if pid is not None and int(pid) != h:
                out.append(W("warning", "phive-id", "Phive.Placement.ID differs from Hash (every game object has them "
                             "equal)", set=lay.id, hash=h))
        for w, a in lay.actors():
            h = int(a.get("Hash", -1))
            for l in a.get("Links", []):
                if int(l.get("Dst", -1)) not in seen:
                    out.append(W("error", "missing-link", f"{a['Gyaml']} links ({l.get('Name')}) to "
                                 f"{hexh(l.get('Dst', 0))}, which is not in this set", set=lay.id, hash=h))
                if int(l.get("Src", -1)) != h:
                    out.append(W("warning", "link-src", "a link's Src is not its owner", set=lay.id, hash=h))
        ais = [ag for gw in WHICH for ag in (lay.root.get(gw) or {}).get("AiGroups", []) or []]
        known = set(seen) | {int(ag["Hash"]) for ag in ais if "Hash" in ag}   # (AI groups also refer to AI groups)
        for ag in ais:
            for r in ag.get("References", []):
                # (Id "AiGroup": a nested logic module's instance, in no layout: 1,125 such in the game)
                if ("Reference" in r and r.get("Id") != "AiGroup" and int(r["Reference"]) not in known
                        and (touched or {}).get(int(r["Reference"])) != "delete"):   # (a delete reports its own)
                    out.append(W("error", "ai-reference", f"the logic module {str(ag.get('Logic', '?')).rsplit('/', 1)[-1]} "
                                 f"(AI group {hexh(ag.get('Hash', 0))}) refers to {hexh(r['Reference'])} "
                                 f"({r.get('Id', '?')}), which is not in this set: the area may stay black",
                                 set=lay.id, hash=int(r["Reference"])))
        for h, what in touched.items():
            if what == "delete": continue
            w, a = lay.find(h)
            if a is None: continue
            t = a["Gyaml"]
            if (lay.id, h) in getattr(self, "twins", {}): continue      # (the game's piece kept shrunk inside its solid copy: the copy says it all)
            base = getattr(self, "clones", {}).get((lay.id, h))
            if base is None and (lay.id, h) in getattr(self, "cuts", {}):      # (a cut copy is a solid copy, cut: oot/cut.py. What the cut did, said here so the editor shows it before Play)
                from . import cut as _cut
                base, boxes_, size_ = self.cuts[(lay.id, h)]
                try:
                    rc = _cut.report(self.game, base, boxes_, size_)
                    m_, c_ = rc["model"], rc["collision"]
                    if m_["removed"] or m_["left"] > 0.05:      # (a model the true cut can't write: whole triangles taken away)
                        out.append(W("warning", "cut-rough", f"{base} is cut by a Cut Box, but its shape is too coarse there: {m_['removed']} triangle(s) taken away (a hole), "
                                     f"{m_['left']:.2f} m still reaching into the box. Not seen in the game", set=lay.id, hash=h))
                    elif c_["removed"]:      # (the picture is cut at the box exactly; the collision can't add faces yet, so a face that reaches in goes whole)
                        out.append(W("info", "cut-collision", f"{base} is cut by a Cut Box: its picture exactly at the box ({m_.get('clipped', 0)} triangles cut into "
                                     f"{m_.get('added', 0)} new corners). Its collision is coarser there: {c_['removed']} face(s) that reached into the box taken away "
                                     "whole, so Link can pass, and the opening is wider than the box", set=lay.id, hash=h))
                    else:
                        out.append(W("info", "cut", f"{base} is cut by a Cut Box: {m_['moved']} corners of its model pressed onto the box, {m_.get('clipped', 0)} triangles cut "
                                     f"at it; {c_['moved']} corners of its collision pressed. Not seen in the game", set=lay.id, hash=h))
                except _cut.CutError as e:
                    out.append(W("error", "bad-change", f"{base} can't be cut: {e}", set=lay.id, hash=h))
            if (lay.id, h) in getattr(self, "still", {}):      # (a solid piece baked as the game's own still scenery: oot/stillbake.py)
                out.append(W("info", "solid-baked", f"{t} is solid as the game's own scenery is: drawn only, its collision baked into the area's "
                             "collision cell (no actor of its own)", set=lay.id, hash=h))
                continue
            if base is not None:
                out.append(W("info", "solid-clone", f"{base} is placed as {t}, a solid copy (solid "
                             "from the side, walkable, steps of 0.46 m; seen working in the game)", set=lay.id, hash=h))
                s = [round(float(v), 4) for v in (a.get("Scale") or [1.0, 1.0, 1.0])]
                if len(set(s)) > 1:
                    out.append(W("info", "solid-stretch", f"{base} is stretched unevenly ({s}): the game sizes this kind of solid body evenly only "
                                 "(1.2 to 1.43 times), so whether its collision stretches with it is not known", set=lay.id, hash=h))
                continue
            if what == "add" and (lay.id, h) not in getattr(self, "group_events", ()):     # (not a copied game group's own event: what the group is for, oot/appear.py)
                from . import options as _options
                g_ = _options.group_of(t)
                own_ = {(k_, str(v_)) for o_ in (g_ or {}).get("options", []) for x_ in o_["values"] for k_, v_ in (x_.get("dyn") or {}).items()}
                for k, v in (a.get("Dynamic") or {}).items():
                    # (not an answer of the piece's own Properties: a Business Scrub's Talk, one of the game's own scrub talks, which oot/scrubs.py fills in
                    # with its first answer when none is chosen. The only option key that names an event, 2026-12-01)
                    if story_key(k, v) and (k, str(v)) not in own_:
                        out.append(W("warning", "add-event", f"the new {t} also runs the event {v} ({k}): a story scene "
                                     "may play or Link may be moved. Remove the key unless you want that",
                                     set=lay.id, hash=h, key=k, event=v))
            if what == "add" and t not in self.types and t not in getattr(self, "variants", {}) and t not in getattr(self, "plates", {}) \
                    and not any(t == t_ + "_MkW" for t_ in getattr(self, "water_copies", ())) and (lay.id, h) not in getattr(self, "cuts", {}) \
                    and not any(t == t_ + "_MkG" for t_ in getattr(self, "standins", ())):   # (a generated actor gets its rows at build)
                out.append(W("error", "unknown-type", f"{t} is not in the actor database (RSDB ActorInfo)",
                             set=lay.id, hash=h))
            p = a.get("Translate")
            if what in ("add", "move") and lay.extent and isinstance(p, list):
                lo, hi = lay.extent
                d = max(max(lo[i] - p[i], p[i] - hi[i]) for i in range(3))
                if d > FAR:
                    out.append(W("warning", "far", f"{t} is {d:.0f} m outside the set's original extent "
                                 f"({[round(v) for v in lo]} to {[round(v) for v in hi]})", set=lay.id, hash=h))
            gg = ((a.get("Phive") or {}).get("Placement") or {}).get("GroupGUID")      # (a member of a group the level made: its collision is baked under the group, oot/groupbake.py)
            if what in ("add", "move") and (t.startswith(("Land_", "Tree_")) or a.get("Bakeable") is True) \
                    and not (gg is not None and int(gg) in (lay.__dict__.get("made_groups") or ())):
                out.append(W("warning", "no-collision", f"{t} is scenery: its collision is baked per area at the "
                             "original places, so a moved or new object has none in game (FINDINGS tests 1-3)",
                             set=lay.id, hash=h))
        return out

    # ------------------------------------------------------------------------------------------------ building
    def _grown(self, lay, h, a, made):
        """note where a game piece stood before a level first moves or removes it: the plants the game grew on it go with it (oot/foliage.py)"""
        if (lay.id, h) in self.grown_on or h in set(made.values()) or (lay.id, h) in self.clones or h not in self.index.hashes: return
        if not _plants_on(self.game, str(a["Gyaml"])): return      # (a real actor carries none: what lies by it is the still world's, oot/foliage.py bears)
        self.grown_on[(lay.id, h)] = (str(a["Gyaml"]), {k: copy.deepcopy(a[k]) for k in ("Translate", "Rotate", "Scale") if k in a})

    def room_match(self, layouts, warn=None):
        """the placed Full Rooms, found once a build (oot/roomlight.py match): {"lit": {(set id, hash): home entry}, "parts": {(set id, hash): home piece}}"""
        if getattr(self, "_room_match", None) is None:
            from . import roomlight
            try:
                lit = roomlight.match(self.game, self, layouts)
            except Exception as e:      # (a file not as read: the rooms are lit as before, said once)
                lit, self.room_places, self.room_parts = {}, [], {}
                if warn is not None:
                    warn.append(W("warning", "room-light", f"Placed rooms are lit by the area's light, not their own: {type(e).__name__}: {e}."))
            self._room_match = {"lit": lit, "parts": getattr(self, "room_parts", {}) or {}}
        return self._room_match

    def plants(self, layouts, warn=None):
        """{romfs path: (data, dict id, original size)}: the sets' foliage files without the plants that grew on moved or removed game pieces and with those
        of added pieces of a kind the game grew plants on; {set id: {kind: records taken}}; {set id: {kind: records added}} (oot/foliage.py)"""
        from . import foliage
        cat = level.catalog(self.game)
        by, grown = {}, {}
        for (sid, h), p in sorted(self.grown_on.items()): by.setdefault(sid, []).append(p)
        parts = self.room_match(layouts, warn).get("parts", {})      # (a placed Full Room's parts: the plants of the very piece at home, oot/foliage.py home_source)
        for (sid, h), t in sorted(self.grow.items()):
            lay = layouts.get(sid)
            a = lay.find(h)[1] if lay is not None else None
            if a is None or "Translate" not in a: continue
            if (sid, h) in parts: src = foliage.home_source(self.game, cat, *parts[(sid, h)])
            else: src = foliage.source(self.game, cat, self.index, t)
            if src is None: continue
            g = foliage.grow(src, a)
            if g is None:
                if warn is not None: warn.append(W("info", "plants-tilted", f"{t} is tilted against the game's own: the moss and plants the game grew on it are "
                                                   "left off (they lie by how steep the surface is, not which way it faces)", set=sid, hash=h))
                continue
            grown.setdefault(sid, []).append(g)
        files, taken_n, added_n = {}, {}, {}
        boxes = {}      # (the painted plants inside a Cut Box go with what it cut away; in a tunnel piece's inside the ground's own grass goes too)
        for sid, bs in getattr(self, "cut_boxes", {}).items(): boxes.setdefault(sid, []).extend(bs)
        for sid, bs in getattr(self, "cut_auto", {}).items(): boxes.setdefault(sid, []).extend(bs)
        for sid, bs in getattr(self, "cut_floors", {}).items(): boxes.setdefault(sid, []).extend((c_, h_, a_, True) for c_, h_, a_ in bs)      # (a dug tunnel: oot/cut.py tunnel_ground)
        for sid in sorted(set(by) | set(grown) | set(boxes)):
            lay = layouts.get(sid)
            if lay is None: continue
            f, n, m = foliage.changed(self.game, cat, lay.area, lay.name, by.get(sid, []), grown.get(sid, []), clear=boxes.get(sid))
            files.update(f)
            if n: taken_n[sid] = n
            if m: added_n[sid] = m
        return files, taken_n, added_n

    def build(self, doc, out, clean=True):
        """Apply `doc` and write the changed layouts under <out>\\romfs. Writes nothing when a change has an error.
        Returns the report: log, warnings, new hashes, files written, size table entries."""
        self.mod_name = str(doc.get("name", "")) if isinstance(doc, dict) else ""
        self.mod_id = str(doc.get("modId") or "") if isinstance(doc, dict) else ""
        from .progress import say      # (Play's card: what the build is doing, oot/progress.py)
        part = lambda g, text, sub=None: say("build", "stage", text, group=PARTS[g][1], order=PARTS[g][0], **({"sub": sub} if sub else {}))      # (a part, under its heading on the card; sub: a heading under that)
        self.build_part = part
        part("objects", "Placing")
        layouts, log, warn, made = self.apply(doc)
        from . import ocarina as _ocarina      # (each Song Spot becomes its own listener actor at scale 1, its box in its attention client: oot/ocarina.py)
        if _ocarina.finish(self, layouts, warn): log.append("song spots: %d" % len(self.song_spots))
        edits = doc.get("words") if isinstance(doc, dict) else None      # (the level's changed lines of the game's own text: oot/words.py)
        if edits:
            from . import words as words_
            for p in words_.problems(self.game, edits):
                warn.append(W(p["level"], p["code"], p["message"], **{k: p[k] for k in ("file", "label") if k in p}))
        talk = doc.get("talkSteps") if isinstance(doc, dict) else None      # (steps of the level's own in game people's talk: oot/gametalk.py)
        if talk:
            from . import gametalk
            for p in gametalk.problems(self.game, talk):
                warn.append(W("error" if p["level"] == "blocks" else "warning" if p["level"] == "warns" else "info", p["code"], p["message"], **{k: p[k] for k in ("flow", "path") if k in p}))
        gd = doc.get("ground") if isinstance(doc, dict) else None      # (the level's own raised and lowered ground: oot/ground.py)
        gd_levels = {}      # (the ground inside the Cut Boxes, brought down to their floors after the level's own stamps: oot/cut.py ground_levels)
        if getattr(self, "cut_boxes", None):
            from . import cut as _cutg
            for sid_, boxes_ in sorted(self.cut_boxes.items()):
                scene_, stamps_, drops_ = _cutg.ground_levels(self.game, boxes_, sid_.split("/", 1)[1])
                if not stamps_: continue
                have_ = gd_levels.setdefault(scene_, [])
                for st_, dr_ in zip(stamps_, drops_):
                    if not any(all(abs(a_ - b_) < 1e-6 for a_, b_ in zip(st_, o_)) for o_ in have_):      # (a Both-ages box is one box: the child's and the adult's map share the ground)
                        have_.append(st_)
                        log.append("cut: the ground in a Cut Box of %s comes down by up to %.1f m, to the box's floor" % (sid_, dr_))
        if getattr(self, "cut_pieces", None):
            from . import cut as _cutg
            for sid_, pieces_ in sorted(self.cut_pieces.items()):
                scene_, stamps_, drops_, dug_ = _cutg.tunnel_ground(self.game, pieces_, sid_.split("/", 1)[1])
                if dug_: self.cut_floors[sid_] = dug_
                if not stamps_: continue
                have_, new_ = gd_levels.setdefault(scene_, []), 0
                for st_ in stamps_:
                    if not any(all(abs(a_ - b_) < 1e-6 for a_, b_ in zip(st_, o_)) for o_ in have_):
                        have_.append(st_)
                        new_ += 1
                if new_: log.append("cut: the ground inside the tunnel objects of %s comes down by up to %.1f m, to their floors" % (sid_, max(drops_)))
        if gd:
            from . import ground as ground_
            for p in ground_.problems(gd): warn.append(W(p["level"], p["code"], p["message"]))
        if gd_levels:      # (after the level's own stamps, so a box levels the ground as the stamps left it)
            from . import ground as ground_
            gd = {k: list(v) for k, v in (gd or {}).items()}
            for sc_, st_ in gd_levels.items(): gd.setdefault(sc_, []).extend(st_)
        report = {"name": self.mod_name, "log": log, "warnings": warn, "new_hashes": made, "files": [],
                  "removed": [], "size_table": [], "ok": not any(x["level"] == "error" for x in warn)}
        if not report["ok"]: return report
        wanted = {}
        self.sign_messages = {}
        if self.texts:   # (oot/msbt.py: the signs' messages for the mod; their Names are in the layouts already)
            self.sign_messages = msbt.sign_messages(self.game, {t["label"]: t["text"] for t in self.texts.values()})
            report["signs"] = {"texts": len(self.texts), "labels": sorted(t["label"] for t in self.texts.values()),
                               "messages": sorted(self.sign_messages)}
        talk_files = []
        ends = getattr(self, "talk_ends", None) or {}      # (the Logic's "Talked to" on the game's people: a flag set at every end of their talks, oot/signals.py no_piece_read)
        if talk or ends:      # (a game person's talk file with the level's steps and the Logic's end flags in it, one file; their new lines in every language, under the word edits)
            from . import gametalk
            talk_files, lines = gametalk.files(self.game, talk or [], ends)
            self.sign_messages = dict(self.sign_messages)
            self.sign_messages.update(gametalk.messages(self.game, lines, self.sign_messages))
            report["talkSteps"] = {"flows": [f["path"] for f in talk_files], "lines": sum(len(v) for v in lines.values()), "ends": sum(len(v) for v in ends.values())}
            if talk:
                log.append("talk: steps of your own in %d game talk%s, %d new line%s" % (len(talk_files), "" if len(talk_files) == 1 else "s",
                                                                                          report["talkSteps"]["lines"], "" if report["talkSteps"]["lines"] == 1 else "s"))
            if ends:
                n_ = report["talkSteps"]["ends"]
                log.append("talk: a flag at every end of %d game talk%s, for the Logic's 'Talked to'" % (n_, "" if n_ == 1 else "s"))
        if edits:      # (on top of the signs' file when both change it; English only, the other languages keep their own)
            self.sign_messages = dict(self.sign_messages)
            self.sign_messages.update(words_.messages(self.game, edits, self.sign_messages))
            report["words"] = {"lines": len(edits), "files": sorted({e["file"] for e in edits})}
            log.append("words: %d line%s changed in %d file%s" % (len(edits), "" if len(edits) == 1 else "s", len(report["words"]["files"]), "" if len(report["words"]["files"]) == 1 else "s"))
        for lay in layouts.values():
            for w in lay.rel:
                data = lay.encode(w)
                back = byml.read(data)[1]
                if byml.same(lay.root[w], back) is not None: raise ChangeError(f"{lay.rel[w]}: did not read back")
                if data == lay.orig[w]: continue   # (unchanged: not shipped)
                wanted[lay.rel[w]] = (data, lay.dict_id[w], len(lay.orig[w]))
        table = self.start_pos(layouts)[0]
        if table is not None:
            raw0 = self.game.read(START_POS_TABLE)
            ver, _, be = byml.read(raw0[0])
            wanted[START_POS_TABLE] = (byml.write(table, ver, be), raw0[1], len(raw0[0]))
        for f in talk_files: wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
        for rel, (data, did, orig) in getattr(self, "extra_files", {}).items():   # (files a logic provider added)
            wanted[rel] = (data, did, orig)
        if gd: part("ground", "Raising and lowering")
        if gd:      # (the terrain tiles the level's stamps reach, every level of detail: TARB files written as they are, oot/ground.py)
            g_files, g_counts = ground_.files(self.game, gd)
            for f in g_files: wanted[f["path"]] = (f["data"], None, f["original_size"])
            report["ground"] = {"tiles": g_counts}
            fol = getattr(self, "ground_followed", [])
            if fol:
                import collections as _co
                report["ground"]["followed"] = dict(_co.Counter(f["type"] for f in fol))
                log.append("ground: %d of the game's hidden objects moved with it (%s)" % (len(fol), ", ".join("%d %s" % (n, t) for t, n in _co.Counter(f["type"] for f in fol).most_common(6))))
            nt = sum(g_counts.values())
            log.append("ground: %d terrain tile%s raised or lowered (%s)%s" % (nt, "" if nt == 1 else "s", ", ".join(sorted(g_counts)),
                       ", their height boxes widened" if any(f["path"].endswith(".tscb") for f in g_files) else ""))
        if self.grown_on or self.grow or getattr(self, "cut_boxes", None) or getattr(self, "cut_auto", None):      # (the grass, moss and ferns the game grew on moved or removed scenery, which would float where it stood, and
            # those that come with a new piece of a kind the game grew them on: oot/foliage.py)
            plant_files, plant_counts, plant_added = self.plants(layouts, warn)
            wanted.update(plant_files)
            if plant_counts:
                report["plants"] = plant_counts
                log.append("plants: %d taken off moved or removed scenery" % sum(sum(v.values()) for v in plant_counts.values()))
            if plant_added:
                report["plants_added"] = plant_added
                log.append("plants: %d grown on new objects, as the game grew them" % sum(sum(v.values()) for v in plant_added.values()))
        if gd:      # (the floor Link stands on and the plants on the ground follow the raised and lowered ground: seen in testing: Link walked through a hill
            # and the grass stayed on the old floor. The sets' baked collision cells and painted plants, after the plants taken off moved scenery: oot/ground.py)
            f_files, f_counts = ground_.floor(self.game, gd)
            for f in f_files: wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            p_files, p_counts = ground_.plants(self.game, gd, {k: v for k, v in wanted.items() if "/Foliage/" in "/" + k})
            wanted.update(p_files)
            report.setdefault("ground", {})["floor"] = {s: {"cells": c[0], "points": c[1], "stopped": c[2], "grid": c[3], "quads": c[4], "holes": c[5], "moved_only": c[6]}
                                               for s, c in f_counts.items()}
            report["ground"]["plants"] = p_counts
            log.append("ground: the floor made again in %d collision cell%s (%s: %d quads, %d m² of holes filled), the sand's surface moved, %d plants moved with it" % (
                len(f_files), "" if len(f_files) == 1 else "s", ", ".join(sorted(f_counts)) or "none", sum(c[4] for c in f_counts.values()),
                4 * sum(c[5] for c in f_counts.values()), sum(p_counts.values())))
            old_way = sum(c[6] for c in f_counts.values())
            if old_way: warn.append(W("warning", "ground-floor-old", "%d collision cell%s could not have the floor made again (too many parts, or a file "
                                      "not as read), so its floor's points only moved: Link may float or sink a little there" % (old_way, "" if old_way == 1 else "s")))
            short = sum(c[2] for c in f_counts.values())
            if short: warn.append(W("warning", "ground-floor-short", "%d point%s of the floor could not go as high as your ground: the game keeps each small "
                                    "part of its floor within 128 m of height, and a cliff there already reaches that" % (short, "" if short == 1 else "s")))
            warn.append(W("info", "ground-untested", "Your raised and lowered ground is built into the area's terrain, its floor (baked collision) and its grass. "
                          "Seen in the game: Link walks on it and the grass follows. Not seen yet: the floor made again from your ground (no holes where objects "
                          "stood) and the sand's surface following it. Its light is still the old ground's."))
        # THE GAME'S VOXEL SHEET, its own map of ground a player can be on, which Link reads every frame (oot/voxels.py). Left where the game has it, it
        # lay six cubes over lowered ground in a test level where Link dropped dead, and over the sand where deleted Colossus cliffs had stood, where
        # Link walked in the air in a cloud of dust. Its ground cubes go with the ground, whole (follow); those that lay on a game piece the level
        # removed or moved come down to what is under it now (Gone). Last, the cubes painted by hand in the Ground panel's Cubes brush (the level's
        # `cubes`, for testing: a design decision, 2026-11-19, cubes painted by hand are quicker to test with)
        gone_ = {}
        for (s_, h_) in list(self.twins) + list(self.kept):
            if s_ in layouts: gone_.setdefault((layouts[s_].area, layouts[s_].name), set()).add(int(h_))
        cubes_ = {k: v for k, v in doc.get("cubes").items() if v} if isinstance(doc, dict) and isinstance(doc.get("cubes"), dict) else {}
        # (only with the Ground panel's test switch on, which Play sends as `testCubes`: the cube brush is a hidden test tool since 2026-11-19, and a
        # level's old dabs cut holes in the cubes laid on its new ground: a test level, 214 Erase dabs, Link voided out on the sand there.
        # Export builds from the saved level: never with them)
        if cubes_ and not (isinstance(doc, dict) and doc.get("testCubes") is True):
            n_ = sum(len(v) for v in cubes_.values())
            warn.append(W("info", "test-cubes-off", "%d cube dab%s painted by hand %s left out: the cube brush is a test tool. Put back (Ground panel) removes "
                          "them." % (n_, "" if n_ == 1 else "s", "is" if n_ == 1 else "are")))
            cubes_ = {}
        safe_ = getattr(self, "safe_boxes", None) or {}      # (the Safe Boxes: the play area grows over them and their ground gets cubes, oot/bounds.py)
        self.ground_doc, self.ground_gone = gd, gone_      # (the enemies' walk map follows the same ground: oot/navbake.py, the Enemy walk map stage)
        if gd or gone_ or cubes_ or safe_:
            from . import ground as ground_, voxels as vx_
            part("ground", "Ground cubes")
            # (the sets whose edge wall the level removed or moved: their play area grows over the level's ground, oot/voxels.py PlayArea.
            # Found 2026-11-19: Link voided out on a test level's new sand in the Desert Colossus because its cubes still said "outside the play area")
            walls_ = set()
            for sid_, t_ in (getattr(self, "touched_all", None) or {}).items():
                lay_ = layouts.get(sid_)
                if lay_ is None: continue
                hs_ = {int(h) for h, op in t_.items() if op in ("delete", "move") and isinstance(h, int)}
                if hs_ and hs_ & vx_.edge_walls(self.game, lay_.area, lay_.name): walls_.add((lay_.area, lay_.name))
            # (the liquid boxes the set's cells will hold, lava, water and bog: a Safe Box's fill keeps out of them, oot/voxels.py _dry. Found
            # 2026-11-27: a test room's lava did not burn under a Safe Box)
            from . import lavabox as _lavabox_
            liquid_ = {}
            for sid_, bs_ in safe_.items():      # (Safe Boxes by (area, set); the layouts by "area/set")
                lyt_ = layouts.get("%s/%s" % sid_)
                if lyt_ is not None and any(len(b_) == 7 for b_ in bs_):
                    liquid_[sid_] = _lavabox_.liquid(self, lyt_, {k: v for k, v in wanted.items() if k.startswith("Phive/StaticCompoundBody/")},
                                                     [vx_._reach(b_) for b_ in bs_ if len(b_) == 7])
                    if liquid_[sid_]:
                        log.append("ground: %s's Safe Box fill keeps out of %d liquid box%s (lava, water, bog: oot/voxels.py _dry)" % (
                            sid_[1], len(liquid_[sid_]), "" if len(liquid_[sid_]) == 1 else "es"))
            v_files, v_counts = ground_.voxels(self.game, gd, gone_, cubes_, walls_, safe_, liquid_)
            for f in v_files: wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            if v_counts:
                report.setdefault("ground", {})["voxels"] = {s: {"cells": c[0], "cubes": c[1], "lost": c[2], "fell": c[3], "laid": c[4], "painted": c[5],
                                                                 "marked": c[6], "outside": c[7], "filled": c[9]} for s, c in v_counts.items()}
                for s_, c_ in sorted(v_counts.items()):      # (a Safe Box filled whole with cubes: oot/voxels.py _fill)
                    for b_ in (c_[10] if isinstance(c_[10], list) else []):
                        warn.append(W("warning", "safe-box-too-big", "%s: the Safe Box at x %.0f, y %.0f, z %.0f is too big to fill with safe cubes (the area's "
                                      "boxes hold %d m³ at most together). Only the ground in it is safe. Make it smaller." % (
                                          s_, b_[0], b_[5], b_[1], round(vx_.FILL_MAX * vx_.CUBE ** 3)), set=s_, at=[b_[0], b_[5], b_[1]]))
                    if c_[10] == "none":
                        warn.append(W("warning", "safe-box-no-fill", "%s: the game's files there have no floor cubes to copy, so your Safe Boxes there are "
                                      "safe only on the ground in them." % s_, set=s_))
                    for b_ in (c_[11] if len(c_) > 11 else []):      # (past the map's cube grid, which the build does not grow: oot/voxels.py _floor_src)
                        warn.append(W("warning", "safe-box-past-cubes", "%s: part of the Safe Box at x %.0f, y %.0f, z %.0f lies past the map's grid of safe "
                                      "cubes, so that part gets none and Link can void out there. Keep the box inside the map's grid." % (
                                          s_, b_[0], b_[5], b_[1]), set=s_, at=[b_[0], b_[5], b_[1]]))
                for s_, c_ in sorted(v_counts.items()):
                    if not c_[7]: continue
                    at_ = c_[8] or [0, 0, 0]
                    warn.append(W("warning", "ground-outside", "%s: some of your ground (about %d m\u00b2, near x %.0f, z %.0f) is outside the map's play "
                                  "area, far enough that Link voids out there, as he would past the game's own edge. Put a Safe Box over it (Toolbox, "
                                  "Logic Boxes)." % (s_, max(1, round(c_[7] * vx_.CUBE * vx_.CUBE)), at_[0], at_[2]), set=s_, at=at_))
                log.append("ground: the game's voxel cubes changed in %d file%s (%s): of 3.9 m, %d moved with the ground, %d came down with removed objects, %d laid on new ground, %d painted by hand; "
                           "of 0.98 m, %d marked again for the play area%s" % (
                    len(v_files), "" if len(v_files) == 1 else "s", ", ".join(sorted(v_counts)), sum(c[1] for c in v_counts.values()), sum(c[3] for c in v_counts.values()),
                    sum(c[4] for c in v_counts.values()), sum(c[5] for c in v_counts.values()), sum(c[6] for c in v_counts.values()),
                    " (grown over where removed objects opened too: %s)" % ", ".join(sorted(k[1] for k in walls_)) if walls_ else ""))
            for (a_, s_), bs_ in sorted(safe_.items()):
                log.append("ground: %d Safe Box%s in %s: the play area grows over %s, the ground in %s gets cubes and %s filled with them (%d)" % (
                    len(bs_), "" if len(bs_) == 1 else "es", s_, "it" if len(bs_) == 1 else "them", "it" if len(bs_) == 1 else "them",
                    "it is" if len(bs_) == 1 else "they are", (v_counts.get(s_) or [0] * 10)[9]))
            if cubes_:
                n_ = sum(len(v) for v in cubes_.values())
                warn.append(W("info", "cubes-painted", "Cubes you painted by hand in the Ground panel are built in (%d dab%s, in %s). They are for testing: "
                              "the Ground panel's Put back clears them." % (n_, "" if n_ == 1 else "s", ", ".join(sorted(cubes_)))))
        # EVERY PLANT FILE IN THE GAME'S OWN ORDER (oot/foliage.py in_order: cells sorted, none empty, full buckets, a cell's buckets together), whichever
        # step above changed it: the plants taken off moved scenery, those grown on new pieces, a Cut Box's, the shaped ground's
        from . import foliage as _fol
        for k_ in [k for k in wanted if k.startswith("Foliage/Placement/") and k.endswith(".flnt.zs") and k.rsplit("/", 1)[-1].count(".") == 4]:      # (<set>.<scene>.<Kind>.flnt.zs: not the LowTree and Ornament files, another layout)
            d_, did_, osz_ = wanted[k_]
            wanted[k_] = (_fol.in_order(d_), did_, osz_)
        # THE BAKED COLLISION OF WHAT THE LEVEL CUT, MOVED OR REMOVED (oot/baked.py drop_bodies; oot/cut.py open_walls), on top of the ground's floor
        # above: a game piece kept shrunk for its bake has its baked body put out of the world in the cell file itself, and a wall nobody sees is
        # opened where a Cut Box crosses it. Seen in the game 2026-11-16: three plays in a row Link could not walk through a cut Kokiri cliff.
        part("ground", "Collision")
        from . import baked as _baked, cut as _cutw, lavabox as _lavabox, movegroup as _movegroup, stillbake as _stillbake
        gone_bodies, unsure_bodies, walls_open = 0, [], []
        self.cells_memory = {}      # (size table key -> memory the cells the group step gave compounds need beyond their bytes: oot/groupbake.py MEMORY)
        for sid_, lay_ in sorted(layouts.items()):
            # (the solid pieces that stand still, baked into the cells as the game bakes its own still scenery: first, so the steps after work on top; oot/stillbake.py)
            files_ = _stillbake.cells(self, lay_, {k: v for k, v in wanted.items() if k.startswith("Phive/StaticCompoundBody/")}, self.cells_memory)
            if files_:
                wanted.update(files_)
                n_ = sum(1 for (s_, _h) in self.still if s_ == sid_)
                log.append("baked collision: %s, %d solid object%s baked into %d cell%s" % (sid_, n_, "" if n_ == 1 else "s", len(files_), "" if len(files_) == 1 else "s"))
            cells_have = {k: v for k, v in wanted.items() if k.startswith("Phive/StaticCompoundBody/")}
            hs = {h_ for (s_, h_) in list(self.twins) + list(self.kept) if s_ == sid_}
            if hs:
                own = {}
                for w_ in lay_.rel:      # (the pieces as the game's own layout has them: where their baked bodies stand)
                    for a_ in byml.read(lay_.orig[w_])[1].get("Actors") or []:
                        if "Hash" in a_ and int(a_["Hash"]) in hs: own[int(a_["Hash"])] = a_
                files_, done_, unsure_ = _baked.drop_bodies(self.game, lay_.area, lay_.name, own, cells_have)
                wanted.update(files_)
                cells_have.update(files_)
                gone_bodies += len(done_)
                unsure_bodies += [(sid_, h_) for h_ in unsure_]
            if _cutw.boxes_of(self, sid_):
                files_, did_ = _cutw.open_walls(self, lay_, cells_have)
                wanted.update(files_)
                walls_open += did_
            # (the placement groups the level made, a Falling Ladder's: each one's slot in every cell of the set and its members' rows, as the game bakes its own; oot/movegroup.py)
            unbaked_ = []
            files_ = _movegroup.cells(self, lay_, {k: v for k, v in wanted.items() if k.startswith("Phive/StaticCompoundBody/")}, unbaked_, self.cells_memory)
            if files_:
                wanted.update(files_)
                log.append("baked collision: %s, %d cell%s given the level's placement groups" % (sid_, len(files_), "" if len(files_) == 1 else "s"))
            # (the lava that burns: each lava sheet's Lava box in the cell under it, as the game bakes its own; a moved or removed game sheet's goes with it; oot/lavabox.py)
            files_, lines_ = _lavabox.cells(self, lay_, {k: v for k, v in wanted.items() if k.startswith("Phive/StaticCompoundBody/")}, self.cells_memory)
            if files_: wanted.update(files_)
            log.extend(lines_)
            from . import lavavox as _lavavox
            if files_ and _lavavox.enabled():      # (a test, off by default: the voxel cubes over a new lava box marked as the game's pools are; oot/lavavox.py)
                vfiles_, lines_ = _lavavox.files(self.game, lay_, files_, wanted)
                wanted.update(vfiles_)
                log.extend(lines_)
            for h_, t_, why_ in unbaked_:      # (a member whose collision is not baked under its group stays where it is when the group moves: oot/groupbake.py)
                from .project import piece_name as _pname
                from .solid import base_of as _sbase
                from .standin import base_of as _gbase
                warn.append(W("warning", "group-unbaked", "This %s cannot move with its group: %s." % (_pname(_sbase(t_) or _gbase(t_) or t_), why_), set=sid_, hash=h_))
        if gone_bodies: log.append("baked collision: %d cut, moved or removed game object%s taken out of the area's baked collision" % (gone_bodies, "" if gone_bodies == 1 else "s"))
        for t_, n_ in walls_open: log.append("cut: %s, a wall nobody sees, opened in a Cut Box (%d face%s)" % (t_, n_, "" if n_ == 1 else "s"))
        if walls_open:
            warn.append(W("info", "cut-wall", "A Cut Box crosses a wall of the game that nobody sees (%s): the wall is opened there, so Link can pass. The faces go whole, "
                          "so the opening is wider than the box. Not seen in the game" % ", ".join(sorted({t_ for t_, _n in walls_open})), types=sorted({t_ for t_, _n in walls_open})))
        if unsure_bodies:
            warn.append(W("warning", "baked-body-left", "%d cut, moved or removed game object%s may still stop Link where %s stood: its baked collision could not be told "
                          "apart from another object's at the same spot" % (len(unsure_bodies), "" if len(unsure_bodies) == 1 else "s", "it" if len(unsure_bodies) == 1 else "they")))
        if isinstance(doc, dict) and doc.get("characters"):      # (the flags your people's talk keeps, of your own and Only once: oot/npc.py talk_flags; in the same table)
            from . import savedflags
            if savedflags.enabled():
                from . import npc
                tf = npc.talk_flags(doc, self.game)
                for typed, nm in sorted(tf["own"].items()):
                    if nm not in self.saved_flags: self.saved_flags.append(nm)
                    savedflags.note(self, nm, "talk", "talk/" + typed, "Talk flag %s" % typed)
                for (cid, sec), nm in sorted(tf["once"].items()):
                    if nm not in self.saved_flags: self.saved_flags.append(nm)
                    savedflags.note(self, nm, "once", "once/%s/%s" % (cid, sec), "%s: %s was said (Only once)" % (cid, sec))
        if getattr(self, "saved_flags", None):      # (the game's flag table with our named Bools added: oot/savedflags.py)
            from . import savedflags
            for f in savedflags.files(self.game, self.saved_flags, getattr(self, "flag_reset", None)):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
        bases = sorted(set(getattr(self, "clones", {}).values()))
        if bases:
            from . import solid
            for f in solid.files(self.game, bases):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report["solid"] = {"bases": bases, "types": [solid.clone_name(b) for b in bases]}
        if getattr(self, "still", None):      # (solid pieces baked as the game's own still scenery: oot/stillbake.py)
            report["still"] = {"pieces": len(self.still), "types": sorted(set(self.still.values())),
                               "cells": sorted(rel for d_ in self.still_cells.values() for rel in d_)}
        if getattr(self, "water_copies", None):   # (Water pieces: the swimmable plane's copy that becomes a real actor; its rows join the solid clones', oot/water.py)
            from . import water as _water
            wb = sorted(self.water_copies)
            for f in _water.files(self.game, wb, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report["water"] = {"bases": wb, "types": [_water.clone_name(b) for b in wb]}
        if getattr(self, "standins", None):   # (a moving group's members the game would turn into an actor near Link: their stand-in copies, which never turn; oot/standin.py)
            from . import standin as _standin
            sb = sorted(self.standins)
            for f in _standin.files(self.game, sb, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report["standin"] = {"bases": sb, "types": [_standin.clone_name(b) for b in sb]}
        part("ground", "Enemy walk map")
        from . import navbake as _navbake      # (the ground you build in the enemies' walk map: every solid piece's walkable top and every Enemy Floor)
        # (Play's option Remake enemy walk map: every changed area's map made again whole, the makers' way, oot/navgen.py; else the quick patch)
        for f in (_navbake.files_generated(self, layouts, warn, wanted) if getattr(self, "walk_map", False) else _navbake.files(self, layouts, warn, wanted)):
            wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report.setdefault("walk_maps", []).append({k: v for k, v in f.items() if k not in ("data", "dict_id", "original_size")})
        part("light", "Light probes")
        from . import probes as _probes      # (the light probes over ground the level cleared or lowered, lit as open ground: oot/probes.py)
        for f in _probes.files(self, layouts, warn):
            wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report.setdefault("probes", {}).setdefault(f["set"], []).append(f["path"])
        if getattr(self, "cut_inside", None):      # (tunnel pieces that cut what is inside them: oot/hollow.py)
            types_ = sorted({t_ for d_ in self.cut_inside.values() for t_ in d_})
            report["cut_inside"] = {sid_: dict(d_) for sid_, d_ in sorted(self.cut_inside.items())}
            log.append("cut: the inside of %d tunnel object%s cuts the game's own scenery (%s)" % (sum(sum(d_.values()) for d_ in self.cut_inside.values()),
                       "" if sum(sum(d_.values()) for d_ in self.cut_inside.values()) == 1 else "s", ", ".join(types_)))
        self.size_hints = {}
        self.size_extra = {}      # (table key -> memory a file needs beyond its bytes: the size table script adds it, install/zz_SizeTable/size_table.py EXTRA)
        for k_, v_ in sorted((getattr(self, "cells_memory", None) or {}).items()):      # (the baked cells given compounds by the Collision stage: oot/groupbake.py MEMORY)
            if getattr(self, "size_extra", None) is None: self.size_extra = {}
            self.size_extra[k_] = max(int(v_), int(self.size_extra.get(k_) or 0))
        if getattr(self, "cuts", None): part("objects", "Cutting")
        if getattr(self, "cuts", None):   # (pieces a Cut Box reaches into: a cut copy each, its model and collision changed in place; oot/cut.py)
            from . import cut as _cut
            todo = [v for _k, v in sorted(self.cuts.items(), key=lambda kv: (kv[0][0], kv[0][1]))]
            try:
                fs, reports = _cut.files(self.game, todo, wanted)
            except _cut.CutError as e:
                raise ChangeError(f"a cut could not be made: {e}")
            for f in fs:
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                if f.get("like"): self.size_hints[f["path"][:-3] if f["path"].endswith(".zs") else f["path"]] = f["like"]
            report["cut"] = reports
            log.append("cut: %d cop%s (%s)" % (len(reports), "y" if len(reports) == 1 else "ies", ", ".join(sorted(reports))))
            worst = max((r["model"]["left"] for r in reports.values()), default=0.0)
            holes = sum(r["model"]["removed"] for r in reports.values())
            warn.append(W("info", "cut", "Objects a Cut Box reaches into are cut: %s. Not seen in the game yet." % ", ".join(sorted({r["base"] for r in reports.values()}))
                          + (" %d triangle%s had to be taken away where the object's shape is too coarse for the box: look there for a hole." % (holes, "" if holes == 1 else "s") if holes else "")
                          + (" Part of an object still reaches %.2f m into a box (a triangle bigger than the box)." % worst if worst > 0.05 else ""), types=sorted(reports)))
        if self.variants: part("objects", "Enemy copies")
        if self.variants:   # (enemies with their own numbers: a renamed copy of the enemy each; their rows join the solid clones')
            from . import enemyset
            for f in enemyset.files(self.game, self.variants, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                if f.get("like"): self.size_hints[f["path"][:-3]] = f["like"]      # (young Dark Link's files: oot/youngdark.py size_like)
            report["enemies"] = {"variants": {n: {"base": b_, "settings": k} for n, (b_, k) in sorted(self.variants.items())}}
        if getattr(self, "camera_row", False): part("events", "Focus camera")
        if getattr(self, "camera_row", False):   # (a Focus cutscene: our own event row, the game's camera moment with the world still running: oot/camerarow.py)
            from . import camerarow
            for f in camerarow.files(self.game, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report["camera_row"] = camerarow.ROW
        if getattr(self, "cutscenes", None): part("events", "Cutscenes")
        if getattr(self, "cutscenes", None):   # (your own cutscenes: the level's event file and their rows, after the Focus cutscene's: oot/cutscene.py)
            from . import cutscene
            for f in cutscene.files(self.game, self, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                if f.get("like"): self.size_hints[f["path"][:-3] if f["path"].endswith(".zs") else f["path"]] = f["like"]      # (a Fly path's clip: oot/cutstudio.py FLY_LIKE)
            report["cutscenes"] = cutscene.report(self)
            if getattr(self, "cut_messages", None):      # (the studio cutscenes' words: a message file of the level's own, every language: oot/cutstudio.py)
                from . import cutstudio
                self.sign_messages = dict(self.sign_messages)
                self.sign_messages.update(cutstudio.messages(self))
        if getattr(self, "song_spots", None):   # (the Song Spots: a pack each, their actor rows, the level's song event file and its rows: oot/ocarina.py)
            part("events", "Song spots")
            for f in _ocarina.files(self.game, self, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                if f.get("like"): self.size_hints[f["path"][:-3]] = f["like"]
            report["songSpots"] = _ocarina.report(self)
        talks = sorted((t["talk"], h) for (_, h), t in self.texts.items() if t.get("talk"))
        if talks: part("events", "Talks")
        if talks:   # (a scrub with its own words: his talk file and his event rows, oot/scrubtalk.py; his line is in the signs' message file)
            from . import scrubtalk
            for f in scrubtalk.files(self.game, talks, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report["talks"] = [[k, hexh(h)] for k, h in talks]
        if self.plates: part("objects", "Floor switches")
        if self.plates:   # (floor switches an Armos can press, on a look the game has no such plate for)
            from . import platevariant
            for f in platevariant.files(self.game, self.plates, wanted):
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report["plates"] = {n: {"skin": s_} for n, s_ in sorted(self.plates.items())}
        from . import probelit
        part("light", "Object light")
        from . import roomlight      # (a placed Full Room keeps its own baked light: its home cell's entries and picture patches put in the set's own
                                     # 125 m squares, after every other part that writes them. oot/roomlight.py)
        self.room_lit = dict(self.room_match(layouts, warn)["lit"])
        try:      # (the light probes inside each placed room: its home's, turned with it. oot/roomlight.py 5)
            rp_files, rp_n = roomlight.probe_files(self.game, self, layouts, wanted)
        except Exception as e:
            rp_files, rp_n = [], 0
            warn.append(W("warning", "room-light", f"Inside placed rooms, things are lit by the area's light probes, not their room's: {type(e).__name__}: {e}."))
        for f in rp_files: wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
        if rp_n:
            report["roomprobes"] = {"probes": rp_n, "bricks": len(rp_files)}
            log.append("room light: %d light probe%s inside placed rooms from their own rooms" % (rp_n, "" if rp_n == 1 else "s"))
        from . import probegrid
        if probegrid.enabled() and getattr(self, "room_places", None):      # (rooms outside the set's probe grid: the grid made larger over them,
            try:                                                          # ZMAKER_ROOMPROBES_GROW=0 leaves it as the game has it. oot/probegrid.py)
                pg_files, pg_rep, pg_drop = roomlight.grow_probes(self.game, self, layouts, wanted)
            except Exception as e:
                pg_files, pg_rep, pg_drop = [], [], []
                warn.append(W("warning", "room-light", f"Placed rooms outside the area's light probes stay unlit by them (Link looks dark there): {type(e).__name__}: {e}."))
            for rel_ in pg_drop: wanted.pop(rel_, None)
            for f in pg_files:
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                if f.get("like"): self.size_hints[f["path"][:-3]] = f["like"]
                if f.get("extra"): self.size_extra[f["path"][:-3]] = max(int(f["extra"]), int(self.size_extra.get(f["path"][:-3]) or 0))
            if pg_rep:
                report["probegrid"] = pg_rep
                log.append("light probes: grid made larger over placed rooms in %s (%d new brick%s)" % (", ".join(r_["set"] for r_ in pg_rep),
                           sum(r_["bricks"] for r_ in pg_rep), "" if sum(r_["bricks"] for r_ in pg_rep) == 1 else "s"))
        if os.environ.get("ZMAKER_LIGHTRIGS", "1") != "0":      # (copies and placed rooms' parts keep the live lights the game binds to their base type or home piece: oot/lightrig.py)
            from . import lightrig
            try:
                lr_files, lr_rep = lightrig.files(self.game, self, layouts, wanted)
            except Exception as e:
                lr_files, lr_rep = [], None
                warn.append(W("warning", "light-rigs", f"Copied lamps and candles have none of their own live light: {type(e).__name__}: {e}."))
            for f in lr_files:
                wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                if f.get("extra"): self.size_extra[f["path"]] = max(int(f["extra"]), int(self.size_extra.get(f["path"]) or 0))      # (each new entry's memory: oot/lightrig.py MEMORY)
            if lr_rep and (lr_rep["types"] or lr_rep["pieces"]):
                report["lightrigs"] = lr_rep
                log.append("live lights: %d copied type%s and %d room piece%s keep the game's light on them" % (
                    lr_rep["types"], "" if lr_rep["types"] == 1 else "s", lr_rep["pieces"], "" if lr_rep["pieces"] == 1 else "s"))
        from . import objlight      # (each object's Light choice: which models are turned, which pieces get no entry or cast no baked shadow. oot/objlight.py)
        self.light_plan = objlight.plan(self, layouts, probelit.catalog(self.game))
        for t_, ch_ in sorted(self.light_plan["mixed"].items()):
            warn.append(W("warning", "light-mixed", f"Some {t_} are set to Live light and others to {' or '.join(objlight.WORDS[x] for x in ch_ if x != 'live')}: they "
                          "share one model, so all of them are lit Live.", types=[t_]))
        if self.light_plan["follow"]:
            warn.append(W("info", "light-follow", "Objects on Auto light take baked light like the others of their kind set to Baked or None: "
                          + ", ".join(sorted(self.light_plan["follow"])) + ".", types=sorted(self.light_plan["follow"])))
        if probelit.enabled():   # (pieces that go dark indoors: their models lit from the area's light probes, every material the game's shaders allow. oot/probelit.py)
            types = set(self.light_plan["turn"])
            if self.room_lit:      # (a type a placed room's piece keeps its own baked light with: its model stays baked-lit, oot/roomlight.py)
                types -= {self.clones.get(k) or str(layouts[k[0]].find(k[1])[1].get("Gyaml", "")) for k in self.room_lit}
            if types:
                fs, lit_ = probelit.files(self.game, types, probelit.catalog(self.game))
                for f in fs:
                    if f["path"] not in wanted: wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                if lit_["types"]:
                    report["probelit"] = lit_
                    lit_ok = sorted(t for t, v in lit_["types"].items() if v["lit"])
                    dark = sorted(t for t, v in lit_["types"].items() if v["dark"])
                    if lit_ok:
                        log.append("lit from the probes: %d type%s (%s)" % (len(lit_ok), "" if len(lit_ok) == 1 else "s", ", ".join(lit_ok)))
                        warn.append(W("info", "probe-lit", "Objects that would be dark indoors are lit from the area's light probes now: " + ", ".join(lit_ok)
                                      + ". The game's own objects of these types are lit the same way while this level is installed. Not seen in the game yet.", types=lit_ok))
                    if dark:
                        warn.append(W("warning", "dark-indoors", "Part of these objects stays dark indoors: the game has no probe-lit shader for "
                                      + "; ".join("%s (%s)" % (t, ", ".join(lit_["types"][t]["dark"])) for t in dark) + ".", types=dark))
        from . import bakeentry
        if bakeentry.enabled():   # (what the probes cannot light: an entry in the area's bake table for each added piece, after the models above. oot/bakeentry.py)
            fs, be_ = bakeentry.files(self.game, self, layouts, wanted)
            for f in fs: wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            for lay in layouts.values():      # (the solid copies given an entry are Bakeable now, as the game's baked-lit pieces are: their layouts again)
                if lay.id not in be_["relaid"]: continue
                for w in lay.rel:
                    data = lay.encode(w)
                    if byml.same(lay.root[w], byml.read(data)[1]) is not None: raise ChangeError(f"{lay.rel[w]}: did not read back")
                    if data != lay.orig[w]: wanted[lay.rel[w]] = (data, lay.dict_id[w], len(lay.orig[w]))
            if be_["pieces"]:
                report["bakeentry"] = be_
                log.append("baked light entries: %d object%s" % (len(be_["pieces"]), "" if len(be_["pieces"]) == 1 else "s"))
                given = sorted({p["type"] for p in be_["pieces"]})
                warn.append(W("info", "baked-light", "Objects the light probes cannot light are given the area's baked light (an entry in its bake table): "
                              + ", ".join(given) + ". Not seen in the game yet.", types=given))
                for w_ in [w_ for w_ in warn if w_.get("code") == "dark-indoors"]:      # (those are no longer left dark: off that list)
                    w_["types"] = [t for t in w_.get("types") or [] if t not in given]
                    if not w_["types"]: warn.remove(w_)
                    else: w_["message"] = ("Part of these objects stays dark indoors: the game has no probe-lit shader for "
                                           + "; ".join("%s (%s)" % (t, ", ".join(report["probelit"]["types"][t]["dark"])) for t in w_["types"]) + ".")
        if self.room_lit:      # (the placed rooms' own light, now that the area-light entries are in the cells: oot/roomlight.py)
            try:
                rl_files, rl_rep, rl_relaid, rl_lit = roomlight.files(self.game, self, layouts, self.room_lit, wanted)
            except Exception as e:
                rl_files, rl_rep, rl_relaid, rl_lit = [], [], set(), set()
                warn.append(W("warning", "room-light", f"Placed rooms have no baked light of their own: {type(e).__name__}: {e}."))
            self.room_lit = {k: v for k, v in self.room_lit.items() if k in rl_lit}
            if rl_rep:
                for f in rl_files:
                    wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
                    if f.get("like"): self.size_hints[f["path"][:-3]] = f["like"]
                    if f.get("extra"): self.size_extra[f["path"][:-3] if f["path"].endswith(".zs") else f["path"]] = int(f["extra"])
                for lay in layouts.values():      # (the room's pieces are Bakeable now, as every piece with an entry is: their layouts again)
                    if lay.id not in rl_relaid: continue
                    for w in lay.rel:
                        data = lay.encode(w)
                        if byml.same(lay.root[w], byml.read(data)[1]) is not None: raise ChangeError(f"{lay.rel[w]}: did not read back")
                        if data != lay.orig[w]: wanted[lay.rel[w]] = (data, lay.dict_id[w], len(lay.orig[w]))
                report["roomlight"] = rl_rep
                n_ = sum(c["pieces"] for c in rl_rep)
                homes_ = sorted({h for c in rl_rep for h in (c.get("homes") or [c.get("home")]) if h})
                log.append("room light: %d piece%s keep their own room's baked light (%d light square%s)" % (n_, "" if n_ == 1 else "s", len(rl_rep), "" if len(rl_rep) == 1 else "s"))
                by_set_ = {}      # (pieces the level adds inside a placed room, of one of its parts' types: that part's light, borrowed. oot/roomlight.py borrow)
                for c in rl_rep: by_set_[c["set"]] = by_set_.get(c["set"], 0) + int(c.get("borrowed") or 0)
                if any(by_set_.values()):
                    log.append("room light: borrowed by added pieces inside placed rooms: " + ", ".join("%s %d" % (s_, k_) for s_, k_ in sorted(by_set_.items()) if k_))
                warn.append(W("info", "room-light", "Placed rooms keep the baked light of the place they come from (%s): %d object%s. Seen in the game for a placed room at its "
                              "home angle and turned; not every room has been tried."
                              % (", ".join(homes_), n_, "" if n_ == 1 else "s")))
        for rel in [r for r in wanted if r.startswith("Bake/Scene/") and r.endswith(".bkres.zs")]:      # (a cell given more entries needs memory for them beyond its bytes: oot/roomlight.py CELL_BASE)
            try: more = roomlight.cell_memory(self.game, rel, wanted[rel][0], self.size_hints.get(rel[:-3]))
            except Exception as e:
                warn.append(W("warning", "bake-memory", f"{rel}: its memory could not be counted ({type(e).__name__}: {e}); the game may not load it."))
                continue
            if more: self.size_extra[rel[:-3]] = max(int(more), int(self.size_extra.get(rel[:-3]) or 0))
        from . import groundlight as _groundlight      # (the ground's baked sky light and sun shadow made again where the level changed what shades it: oot/groundlight.py)
        bake_gl = getattr(self, "ground_light", True) is not False
        if not bake_gl:      # (Play's option off: the game's ground light stays, said once)
            warn.append(W("info", "ground-light", "Ground light was not baked (Play options: Bake ground light is off): the ground keeps the game's baked "
                          "light and shadows, also where your level changed them."))
        for f in (_groundlight.files(self, layouts, warn, wanted) if bake_gl else ()):
            wanted[f["path"]] = (f["data"], f["dict_id"], f["original_size"])
            report.setdefault("ground_light", {}).setdefault(f["set"], []).append(f["path"])
        romfs = os.path.join(out, "romfs")
        old_table = os.path.join(romfs, *START_POS_TABLE.split("/"))
        if clean and START_POS_TABLE not in wanted and os.path.isfile(old_table):
            os.remove(old_table)
            report["removed"].append(START_POS_TABLE)
        if clean and os.path.isdir(os.path.join(romfs, "TerrainArc")):   # (terrain tiles an earlier build raised or lowered, no longer changed)
            for dp, _, fs in os.walk(os.path.join(romfs, "TerrainArc")):
                for f in fs:
                    rel = os.path.relpath(os.path.join(dp, f), romfs).replace(os.sep, "/")
                    if f.endswith((".hght", ".tscb", ".extm")) and rel not in wanted:      # (.tscb: the tiles' height boxes, ground.bounds; .extm: their baked light, oot/groundlight.py)
                        os.remove(os.path.join(dp, f))
                        report["removed"].append(rel)
        # (collision cells and painted plant files an earlier build changed, no longer changed: a hill taken out again leaves no floor or grass up
        # in the air. Only builds write these: the ground's floor, plants and voxel cells, the plants taken off moved scenery, oot/ground.py, oot/foliage.py)
        for top, end in (("Phive/StaticCompoundBody", ".bphsc.zs"), ("Foliage/Placement", ".flnt.zs"), ("Phive/VolumeStats", ".bpvsts.zs")):
            folder = os.path.join(romfs, *top.split("/"))
            if not (clean and os.path.isdir(folder)): continue
            for dp, _, fs in os.walk(folder):
                for f in fs:
                    rel = os.path.relpath(os.path.join(dp, f), romfs).replace(os.sep, "/")
                    if f.endswith(end) and rel not in wanted:
                        os.remove(os.path.join(dp, f))
                        report["removed"].append(rel)
        if clean and os.path.isdir(os.path.join(romfs, "Banc")):   # (layouts an earlier build wrote, no longer changed)
            for dp, _, fs in os.walk(os.path.join(romfs, "Banc")):
                for f in fs:
                    rel = os.path.relpath(os.path.join(dp, f), romfs).replace(os.sep, "/")
                    if f.endswith(level.SUFFIX) and rel not in wanted:
                        os.remove(os.path.join(dp, f))
                        report["removed"].append(rel)
        part("files", f"Writing {len(wanted)} file{'' if len(wanted) == 1 else 's'}")
        for rel, (data, did, orig_size) in wanted.items():
            path = os.path.join(romfs, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            # (packed only when the name ends in .zs, as the game reads it (oot/files.py read): its Logic files are plain .ainb, its boxes of voxel
            # cubes plain .bgyml; terrain tiles come packed as TARB. A plain name packed is garbage to the game: the voxel boxes written so,
            # 2026-11-19, Link died everywhere on a test level)
            raw = data if not rel.endswith(".zs") or rel.startswith("TerrainArc/") else self.game.compress(data, did)
            with open(path, "wb") as f: f.write(raw)
            report["files"].append({"path": rel, "size": len(data), "original_size": orig_size,
                                    "compressed": len(raw), "dict_id": did})
        from . import cut as _cut      # (the size-table entries of new files that are same-size copies of the game's: read by the size table script, mods/zz_SizeTable)
        hints = os.path.join(romfs, *_cut.HINTS.split("/"))
        if getattr(self, "size_hints", None):
            import json as _json
            os.makedirs(os.path.dirname(hints), exist_ok=True)
            with open(hints, "w", encoding="utf-8", newline="\n") as f: _json.dump(self.size_hints, f, indent=1, sort_keys=True)
            report["files"].append({"path": _cut.HINTS, "size": None, "original_size": None, "compressed": os.path.getsize(hints), "dict_id": None})
        elif clean and os.path.isfile(hints):
            os.remove(hints)
            report["removed"].append(_cut.HINTS)
        extra_p = os.path.join(romfs, "ZeldaMaker", "size_extra.json")      # (memory a changed file needs beyond its bytes, by table key: the size table script reads it)
        if getattr(self, "size_extra", None):
            import json as _json
            os.makedirs(os.path.dirname(extra_p), exist_ok=True)
            with open(extra_p, "w", encoding="utf-8", newline="\n") as f: _json.dump(self.size_extra, f, indent=1, sort_keys=True)
            report["files"].append({"path": "ZeldaMaker/size_extra.json", "size": None, "original_size": None, "compressed": os.path.getsize(extra_p), "dict_id": None})
        elif clean and os.path.isfile(extra_p):
            os.remove(extra_p)
            report["removed"].append("ZeldaMaker/size_extra.json")
        inside_p = os.path.join(romfs, "ZeldaMaker", "size_inside.json")      # (new files inside a pack, each with its own size-table row as the game's have: the size table script reads it)
        if getattr(self, "size_inside", None):
            import json as _json
            os.makedirs(os.path.dirname(inside_p), exist_ok=True)
            with open(inside_p, "w", encoding="utf-8", newline="\n") as f: _json.dump(self.size_inside, f, indent=1, sort_keys=True)
            report["files"].append({"path": "ZeldaMaker/size_inside.json", "size": None, "original_size": None, "compressed": os.path.getsize(inside_p), "dict_id": None})
        elif clean and os.path.isfile(inside_p):
            os.remove(inside_p)
            report["removed"].append("ZeldaMaker/size_inside.json")
        mals = os.path.join(romfs, "Mals")
        if clean and os.path.isdir(mals):   # (message archives an earlier build wrote: from the game again, or gone)
            for f in os.listdir(mals):
                if f.endswith(".sarc.zs"):
                    os.remove(os.path.join(mals, f))
                    if not self.sign_messages: report["removed"].append("Mals/" + f)
        if self.sign_messages:
            for path in write_messages(self.game, self.sign_messages, romfs):
                rel = os.path.relpath(path, romfs).replace(os.sep, "/")
                report["files"].append({"path": rel, "size": None, "original_size": None, "compressed": os.path.getsize(path),
                                        "dict_id": None})
        report["size_table"] = size_report(self.game, [f for f in report["files"] if f["size"] is not None])
        # the areas this mod changes (one mod can change several): every changed set is written above
        areas = {}
        for f in report["files"]:
            parts = f["path"].split("/")
            if len(parts) == 3 and parts[0] == "Banc" and parts[2].endswith(level.SUFFIX):
                setname = parts[2].rsplit("_", 1)[0]
                areas.setdefault(f"{parts[1]}/{setname}", []).append(parts[2])
        report["areas"] = [{"set": s, "area": s.split("/")[0], "files": sorted(fs)} for s, fs in sorted(areas.items())]
        return report


def write_messages(game, messages, romfs):
    """Add message files to every language's Mals archive under `romfs` (<out>\\romfs): an archive already written
    there (another writer's, e.g. the characters') is added to, else the game's. `messages`: {"<path in the archive>":
    bytes or {lang: bytes}} (a missing language takes USen's). Replaces a file of the same path. Returns the paths."""
    from . import msbt
    from .files import sarc_read, sarc_write, frame_dict_id
    written = []
    for lang in msbt.LANGUAGES:
        rel = msbt.mals_path(lang)
        path = os.path.join(romfs, *rel.split("/"))
        if os.path.isfile(path):
            with open(path, "rb") as f: raw = f.read()
            data, did = game.decompress(raw), frame_dict_id(raw)
        else:
            data, did = game.read(rel)
        arc = sarc_read(data)
        for name, v in messages.items():
            if isinstance(v, dict): v = v.get(lang) or v.get("USen") or next(iter(v.values()))
            arc[name] = v
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f: f.write(game.compress(sarc_write(arc), did))
        os.replace(tmp, path)
        written.append(path)
    return written


def sign_limits(game, typ):
    """what a sign of this type takes (`msbt.SIGN_LIMITS`: lines per page, pages, characters on a line and in
    all), or None when the type is not a sign that can take text. Same shape for every sign type."""
    from . import scrubtalk
    talker = scrubtalk.kind_of(game, typ)      # (a Business Scrub takes his own words the same way: oot/scrubtalk.py)
    if typ not in msbt.SIGN_TYPES and typ not in msbt.CHECK_TYPES and not talker: return None
    lim = msbt.SIGN_LIMITS
    out = {"lines": lim["lines"], "pages": lim["pages"], "perLine": lim["line_chars"], "chars": lim["chars"]}
    if talker: out["talk"] = scrubtalk.TALKERS[talker]["say"]      # (the box says what the words are for)
    return out


def text_problems(text):
    """a sign's text checked by `msbt.sign_problems`: [{"level": "error"|"warning", "code", "message"}]"""
    if not isinstance(text, str): return [{"level": "error", "code": "sign.type", "message": "the text must be a string"}]
    return msbt.sign_problems(text)


def W(lvl, code, msg, change=None, set=None, hash=None, **extra):
    """a warning as the editor shows it (extra fields kept as they are)"""
    w = {"level": lvl, "code": code, "message": msg, **extra}
    if change is not None: w["change"] = change
    if set is not None: w["set"] = set
    if hash is not None: w["hash"] = hexh(hash)
    return w


def check_doc(doc):
    if not isinstance(doc, dict): raise ChangeError("a change list is a JSON object")
    if doc.get("format", FORMAT) != FORMAT: raise ChangeError(f"format is {doc.get('format')!r}, not {FORMAT!r}")
    if int(doc.get("version", VERSION)) > VERSION: raise ChangeError(f"version {doc['version']} is newer than {VERSION}")
    ch = doc.get("changes", [])
    if not isinstance(ch, list) or not all(isinstance(c, dict) for c in ch): raise ChangeError("changes: a list of objects")
    return ch


# -------------------------------------------------------------------------------------------- the size table
def _restbl(game):
    """the game's resource size table: (by CRC32 of the name, by name)"""
    from compression import zstd
    folder = game.path("System/Resource")
    name = next(f for f in os.listdir(folder) if f.endswith(".rsizetable.zs"))
    with open(os.path.join(folder, name), "rb") as f: b = zstd.decompress(f.read())
    _, slen, ncrc, nname = struct.unpack_from("<IIII", b, 6)
    crc = dict(struct.unpack_from("<II", b, 0x16 + i * 8) for i in range(ncrc))
    at, names = 0x16 + ncrc * 8, {}
    for i in range(nname):
        p = at + i * (slen + 4)
        names[b[p: p + slen].split(b"\0")[0].decode()] = struct.unpack_from("<I", b, p + slen)[0]
    return crc, names


def size_report(game, files):
    """What mods\\zz_SizeTable\\size_table.py would do for these files once they are in an enabled mod: per file its
    table key, the game's entry and the raised one (its rule: entry + round32(new) - round32(original), never lower;
    a file the table doesn't list is sized by the game itself)."""
    crc, names = _restbl(game)
    r32 = lambda n: (n + 31) & ~31
    out = []
    for f in files:
        key = f["path"][:-3] if f["path"].endswith(".zs") else f["path"]
        old = names.get(key, crc.get(zlib.crc32(key.encode())))
        e = {"key": key, "listed": old is not None, "entry": old, "size": f["size"], "original_size": f["original_size"]}
        if old is not None and f["original_size"] is not None:   # (a new file: the game sizes it itself, D4)
            want = old + max(0, r32(f["size"]) - r32(f["original_size"]))
            e["raised_to"] = want if want > old else None
        out.append(e)
    return out


# -------------------------------------------------------------------------------------------------------- CLI
def main(argv):
    if len(argv) < 2 or argv[0] not in ("build", "check") or (argv[0] == "build" and len(argv) < 3):
        sys.exit(__doc__.rsplit("\n\n", 1)[-1])
    doc = json.load(open(argv[1], encoding="utf-8"))
    b = Builder()
    if argv[0] == "check":
        b.mod_name = str(doc.get("name", ""))
        _, log, warn, made = b.apply(doc)
        report = {"log": log, "warnings": warn, "new_hashes": made}
    else:
        report = b.build(doc, argv[2])
    for line in report["log"]: print(line)
    for w in report["warnings"]: print(f"{w['level'].upper()} {w['code']}: {w.get('set', '')} {w.get('hash', '')} {w['message']}")
    for f in report.get("files", []): print(f"wrote {f['path']}: {f['original_size']} -> {f['size']} bytes")
    for s in report.get("size_table", []):
        print(f"size table {s['key']}: " + ("not listed (the game sizes it)" if not s["listed"] else
              f"{s['entry']} -> {s['raised_to']}" if s.get("raised_to") else f"{s['entry']}, no raise needed"))
    if argv[0] == "build" and report.get("ok") is False: sys.exit("not built: the change list has errors")


if __name__ == "__main__":
    main(sys.argv[1:])

"""A DOOR HAS TWO SIDES, AND EACH SIDE SETS LINK'S ROOM (tasks/ROOMS_PLAN.md Step C; a design decision, 2026-11-27: each side of the door sets the room
number to its own value, with an indicator of which side is which. All the rooms are loaded at once, so wherever Link was before (even out of
bounds), passing through the door sets his room correctly again).

HOW THE GAME DOES IT [files, tasks/ROOMS_FILES_NOTES.md; seen, ROOMS_PLAN Step B b1/b6]: at a doorway stand two thin `DungeonRoomArea` boxes, one
on each side, each in the AI group of the room on its side (`Blackboards: [DungeonRoom]`, `Dynamic: {DungeonRoomID: n}`; room 0's group has no
DungeonRoomID: Death Mountain Crater's "Field"). Link touching a box sets his room to its group's room (the box's AINB runs ExecuteDungeonRoom). The
map's DungeonParam row must list the room (RoomParam[0..n]), else the room is "none" [program]. Seen in the Desert Colossus: boxes set 1, 2, 1, 0.

WHAT THE EDITOR KEEPS (web/js/edit/changes.js DOOR SIDES): on a door you placed (an `add` of a type in `door_types()`) or a Room Change box
(`roomChange: true`), `roomSides: [front, back]`: each the editor's room number (1..63) or 0 for Outside. FRONT is the door's own +z side (its
local forward), BACK its -z side. A door of an older level with only `roomNo` n reads as [n, n] (both sides its room). No `roomSides` and no
`roomNo`: no boxes.

THE BOXES [files: every dungeon door with a box on each side, measured by `scan`]: the game sizes and places the boxes by hand per door, and its
doors of one type mostly agree. `scan` takes, for each door type, the real pair of boxes of one of the game's own doors of that type: the door whose
two boxes are nearest to the type's middle (median) place and size, both in the door's own frame (Translate against the door, Rotate against the
door's turn, Scale as it is). A type the game never boxes (the Royal Tomb's, the Shop Door) takes the pair of the boxed door type nearest its size
(`like`, as oot/doorset.py builds an unbarred door like the barred one nearest its size). Written to kit/roomdoors.json by
    python -X utf8 -I -c "from oot import roomdoors; from oot.files import Game; roomdoors.write(Game())"
A Room Change box (a passage with no door) is split along its own z: its front half is the front box, its back half the back box; the game's Area
box rises from its Translate (x and z reach Scale either side, y from Translate up 2 Scale: oot/lightzone.py), and so are these.

NUMBERING (the editor's room n -> the game's room index): Outside = 0, the map's room 0 (an outdoor map's field; a dungeon's entrance room). The
editor's rooms come AFTER the rooms the map's own row has: index = (rooms in the game's row, at least 1) - 1 + n. A map with no row (the Graveyard)
or a one-room row (the Colossus) gives n itself; Death Mountain Crater (4 rooms) gives 3 + n; a dungeon's own rooms are left as they are and keep
working (the Forest Temple's 31: 30 + n). An index of 64 or more is an error (the joined-room masks are 64 bits [program]).

THE ROW (merged, never replaced): the map's DungeonParam (the one its GameBancParam names, or its parent's) keeps every room it has; the editor's
rooms are added after them, each with room 0's look (EnvParamFile, EnvConditionParam: walking through a door changes no look or heat, as with no
rooms), its name as the Label, no hints. A map whose GameBancParam names no DungeonParam gets one named after its Child map (both ages share it, as
the Colossus does) and a new row with a room 0 "Field" as the crater's [NOT SEEN in the game: a map without a row]. The RSDB table, the loose
DungeonParam file and the GameBancParam are read from what the build already wrote when another part wrote them first (oot/roomstest.py).

A level with no door sides builds byte for byte as before (tests/test_roomdoors.py)."""
import collections
import hashlib
import json
import math
import os
import statistics

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(HERE, "kit", "roomdoors.json")
ROOM_MAX = 63          # (the editor's rooms: oot/project.py)
INDEX_MAX = 63         # (the game's highest room index: per-room u64 masks of joined rooms [program])
# What a game run has shown [seen 2026-11-28, tasks/ROOMS_PLAN.md Step C "c1_doors", "c1_change"]: in the Desert Colossus (outdoors, a map with its own
# room row) two Deku Tree Doors, and a Room Change box in place of one, set Link's room 1, 2, 1, 0, 1 walking through both ways. Not run: the other
# door types (their boxes are measured from the files the same way), a map with no row (the Graveyard), a dungeon host.
SEEN_DOORS = {"Obj_SwitchShutter_A_01"}
UNSEEN_WORDS = (("door", "other kinds of door"), ("no-rooms", "an area with no room table"), ("more-rooms", "an area that already has rooms of its own"),
                ("dungeon", "inside a dungeon"))
NEAR_M = 4.0           # (a box within this of a door is that door's)
TABLE = "RSDB/DungeonParam.Product.111.rstbl.byml.zs"
PARAM = "Scene/Component/DungeonParam/%s.game__scene__DungeonParam.bgyml"
PARAM_REF = "Work/Scene/Component/DungeonParam/%s.game__scene__DungeonParam.gyml"
BANC = "Banc/GameBancParam/%s.game__banc__GameBancParam.bgyml"
BLACKBOARD = "Component/Blackboard/BlackboardInfo/DungeonRoom.engine__component__BlackboardInfo.gyml"
BOX = "DungeonRoomArea"
_cache = None


# ------------------------------------------------------------------------------------------------ which doors
def door_types():
    """the editor's doors: every type whose settings offer Barred (oot/options.py: the sliding doors, the boss doors, the hinged doors)"""
    from . import options
    return sorted(t for t, g in options.GROUPS.items()
                  if any(o.get("id") == "starts" and any(v.get("label") == "Barred" for v in o.get("values", [])) for o in g.get("options", [])))


# ------------------------------------------------------------------------------------------------ the game's doorway boxes
def _ext(part):
    """a box's reach along the door's x, y, z (its Scale turned into the door's frame)"""
    from .doorset import _mat
    m, s = _mat(part["rot"]), part.get("scale") or [1.0, 1.0, 1.0]
    return [sum(abs(m[i][k]) * float(s[k]) for k in range(3)) for i in range(3)]


def scan(game):
    from . import byml, level, kitgen
    from .doorset import _part
    want = set(door_types())
    pairs = collections.defaultdict(list)      # door type -> [(front part, back part, where)]
    boxes = collections.defaultdict(list)      # door type -> [part] (every box near a door of the type)
    for a in level.areas(game):
        for s in a["sets"]:
            acts, groups = {}, []
            for rel in s["files"]:
                _, root, _ = byml.read(game.read(rel)[0])
                for act in root.get("Actors", []): acts[int(act["Hash"])] = act
                groups += root.get("AiGroups", []) or []
            areas = [x for x in acts.values() if str(x["Gyaml"]) == BOX and "Translate" in x]
            if not areas: continue
            room = {}
            for gr in groups:
                if not any("DungeonRoom" in str(x) for x in gr.get("Blackboards", []) or []): continue
                for r in gr.get("References", []) or []: room[int(r["Reference"])] = int((gr.get("Dynamic") or {}).get("DungeonRoomID", 0))
            doors = [x for x in acts.values() if str(x["Gyaml"]) in want and "Translate" in x]
            near = collections.defaultdict(list)
            for ar in areas:
                p = [float(v) for v in ar["Translate"]]
                d = min(doors, key=lambda x: math.dist([float(v) for v in x["Translate"]], p), default=None)
                if d is None or math.dist([float(v) for v in d["Translate"]], p) > NEAR_M: continue
                part = _part(d, ar)
                part["room"] = room.get(int(ar["Hash"]))
                near[int(d["Hash"])].append(part)
                boxes[str(d["Gyaml"])].append(part)
            for dh, parts in near.items():
                f = [x for x in parts if x["at"][2] > 0]
                k = [x for x in parts if x["at"][2] < 0]
                if len(f) == 1 and len(k) == 1 and f[0]["room"] is not None and k[0]["room"] is not None and f[0]["room"] != k[0]["room"]:
                    pairs[str(acts[dh]["Gyaml"])].append((f[0], k[0], "%s/%s 0x%016x" % (a["name"], s["name"], dh)))
    doors = {}
    for t in sorted(want):
        ps = pairs.get(t) or []
        if not ps: continue
        allb = [x for p in ps for x in p[:2]]
        mid = {"z": statistics.median(abs(x["at"][2]) for x in allb), "x": statistics.median(x["at"][0] for x in allb),
               "y": statistics.median(x["at"][1] for x in allb), "ext": [statistics.median(_ext(x)[i] for x in allb) for i in range(3)]}

        def off(x):
            e = _ext(x)
            return abs(abs(x["at"][2]) - mid["z"]) + abs(x["at"][0] - mid["x"]) + abs(x["at"][1] - mid["y"]) + sum(abs(e[i] - mid["ext"][i]) for i in range(3))
        f, k, where = min(ps, key=lambda p: (off(p[0]) + off(p[1]), p[2]))
        clean = lambda x: {kk: x[kk] for kk in ("at", "rot", "scale") if kk in x}
        doors[t] = {"front": clean(f), "back": clean(k), "from": where, "doors": len(ps),
                    "middle": {"z": round(mid["z"], 3), "x": round(mid["x"], 3), "y": round(mid["y"], 3), "reach": [round(v, 3) for v in mid["ext"]]}}
    cat, size = level.catalog(game), {}
    for t in want:
        try:
            m = kitgen.measure(game, cat, t)
            if m: size[t] = (m[1][0] - m[0][0], m[1][1] - m[0][1])
        except Exception:
            pass
    boxed = [t for t in doors if t in size]
    for t in sorted(want - set(doors)):
        if not boxed: break
        like = min(boxed, key=lambda x: (abs(size[x][0] - size.get(t, size[x])[0]) + abs(size[x][1] - size.get(t, size[x])[1]), x)) if t in size else None
        if like is None: continue
        doors[t] = {"like": like, "front": doors[like]["front"], "back": doors[like]["back"], "from": doors[like]["from"], "doors": 0}
    return {"format": "zelmk-roomdoors", "version": 1, "note": "made by oot.roomdoors.write from the game's own doorway boxes: do not edit by hand",
            "doors": doors, "missing": sorted(want - set(doors))}


def write(game):
    data = scan(game)
    with open(FILE, "w", encoding="utf-8", newline="\n") as f: json.dump(data, f, indent=1, sort_keys=True)
    global _cache
    _cache = data
    return data


def load():
    global _cache
    if _cache is None:
        try: _cache = json.load(open(FILE, encoding="utf-8"))
        except (OSError, ValueError): _cache = {"doors": {}}
    return _cache


# ------------------------------------------------------------------------------------------------ which types the game gives a room number
# (a design decision, 2026-11-27: room numbers are changed and added only on types that have them in vanilla) [files] Over every placement of the 12 dungeons and
# Death Mountain Crater (the only maps with rooms, besides the boss stages' one room), per actor type: how many placements, how many carry
# DefaultDungeonRoomIndex, how many IsDungeonRoomCheckDisable (and its values). "always": every placement has the index; "sometimes": some do;
# "never": none. Written to kit/roomtypes.json by
#     python -X utf8 -I -c "from oot import roomdoors; from oot.files import Game; roomdoors.write_types(Game())"
TYPES_FILE = os.path.join(HERE, "kit", "roomtypes.json")
ROOM_KEY, CHECK_KEY = "DefaultDungeonRoomIndex", "IsDungeonRoomCheckDisable"
_types = None


def scan_types(game):
    from . import byml, level
    rows = collections.defaultdict(lambda: {"placed": 0, "index": 0, "check": {}, "maps": set()})
    for a in level.areas(game):
        if a["name"] not in level.DUNGEONS and a["name"] != "DeathMountainCrater": continue
        for s in a["sets"]:
            for rel in s["files"]:
                _, root, _ = byml.read(game.read(rel)[0])
                for act in root.get("Actors", []) or []:
                    r = rows[str(act["Gyaml"])]
                    r["placed"] += 1
                    r["maps"].add(a["name"])
                    d = act.get("Dynamic") or {}
                    if ROOM_KEY in d: r["index"] += 1
                    if CHECK_KEY in d: r["check"][str(bool(d[CHECK_KEY])).lower()] = r["check"].get(str(bool(d[CHECK_KEY])).lower(), 0) + 1
    out = {}
    for t, r in sorted(rows.items()):
        kind = "always" if r["index"] == r["placed"] else "sometimes" if r["index"] else "never"
        out[t] = {"kind": kind, "placed": r["placed"], "index": r["index"], **({"check": r["check"]} if r["check"] else {}), "maps": sorted(r["maps"])}
    return {"format": "zelmk-roomtypes", "version": 1, "note": "made by oot.roomdoors.write_types from the game's dungeons and Death Mountain Crater: do not edit by hand",
            "types": out, "count": {k: sum(1 for v in out.values() if v["kind"] == k) for k in ("always", "sometimes", "never")}}


def write_types(game):
    data = scan_types(game)
    with open(TYPES_FILE, "w", encoding="utf-8", newline="\n") as f: json.dump(data, f, indent=1, sort_keys=True)
    global _types
    _types = data
    return data


def room_types():
    global _types
    if _types is None:
        try: _types = json.load(open(TYPES_FILE, encoding="utf-8"))
        except (OSError, ValueError): _types = {"types": {}}
    return _types["types"]


# ------------------------------------------------------------------------------------------------ the document's sides
def sides_of(c):
    """[front, back] (editor room numbers, 0 = Outside) of an add change, or None when it sets no room (no boxes)"""
    s = c.get("roomSides")
    if isinstance(s, list) and len(s) == 2 and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= ROOM_MAX for v in s):
        return None if s == [0, 0] else list(s)
    n = c.get("roomNo")
    if c.get("roomChange") is not True and isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= ROOM_MAX and str(c.get("type")) in set(load()["doors"]):
        return [n, n]      # (an older level's door: its one room on both sides)
    return None


def problems(changes):
    """what is wrong with the `roomSides` of a document's changes: [message]"""
    out = []
    for c in changes or []:
        if not isinstance(c, dict) or "roomSides" not in c: continue
        s = c["roomSides"]
        if not (isinstance(s, list) and len(s) == 2 and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= ROOM_MAX for v in s)):
            out.append(f"{c.get('id', '?')}: roomSides is [front, back], each 0 (Outside) to {ROOM_MAX}")
    return out


# ------------------------------------------------------------------------------------------------ geometry
def door_boxes(t, translate, rotate, scale=None):
    """the two boxes {front, back} of a door of type t standing at translate / rotate: each {Translate, Rotate, Scale} as the layout writes it, or None"""
    from .doorset import _mat, _mul, _vec, _euler
    m = load()["doors"].get(str(t))
    if not m: return None
    rd = _mat(rotate)
    ds = [float(v) for v in (scale or [1.0, 1.0, 1.0])]
    out = {}
    for side in ("front", "back"):
        g = m[side]
        at = _vec(rd, [g["at"][i] * ds[i] for i in range(3)])
        rel = _mat(g["rot"])
        s = [float(v) for v in (g.get("scale") or [1.0, 1.0, 1.0])]
        if ds != [1.0, 1.0, 1.0]:      # (a scaled door: its boxes reach as far along its own axes as the door grew)
            s = [s[k] * sum(abs(rel[i][k]) * ds[i] for i in range(3)) for k in range(3)]
        out[side] = {"Translate": [float(translate[i]) + at[i] for i in range(3)], "Rotate": _clean(_euler(_mul(rd, rel))), "Scale": s}
    return out


def marker_boxes(translate, rotate, scale):
    """a Room Change box (centre `translate`, half sizes `scale` along its own axes, as the editor draws it) -> its two halves along z, each a game box
    rising from its Translate"""
    from .doorset import _mat, _vec
    rd = _mat(rotate)
    hx, hy, hz = (abs(float(v)) for v in (scale or [1.0, 1.0, 1.0]))
    out = {}
    for side, sz in (("front", 1.0), ("back", -1.0)):
        at = _vec(rd, [0.0, -hy, sz * hz / 2])
        out[side] = {"Translate": [float(translate[i]) + at[i] for i in range(3)], "Rotate": _clean([float(v) for v in (rotate or [0.0, 0.0, 0.0])]),
                     "Scale": [hx, hy, hz / 2]}
    return out


def _clean(r):
    return [0.0 if abs(v) < 1e-6 else v for v in r]


# ------------------------------------------------------------------------------------------------ the build
def _read(b, rel):
    """(root, version, big endian, dict id, the game's size or None) of a file as the build has it so far (what another part wrote first), else the game's"""
    from . import byml
    if rel in b.extra_files:
        data, did, orig = b.extra_files[rel]
        raw = data
    else:
        try: raw, did = b.game.read(rel)
        except Exception: return None
        orig = len(raw)
    ver, root, be = byml.read(raw)
    return root, ver, be, did, orig


def _banc(b, scene):
    """(the DungeonParam name a set's GameBancParam names, own or a parent's, or None; its own file's root)"""
    from . import byml
    rel = BANC % scene
    got = _read(b, rel)
    if got is None: return None, None
    root, seen, cur = got[0], set(), got[0]
    while isinstance(cur, dict):
        p = str(cur.get("DungeonParam") or "")
        if p: return p.rsplit("/", 1)[-1].split(".")[0] or None, root
        par = str(cur.get("$parent") or "")
        if not par or par in seen: break
        seen.add(par)
        if par.startswith("Work/") and par.endswith(".gyml"): par = par[len("Work/"):-len(".gyml")] + ".bgyml"
        try: cur = byml.read(b.game.read(par)[0])[1]
        except Exception: break
    return None, root


def apply(b, doc, changes, layouts, made, warn):
    """after every change, before the per-set passes: the doorway boxes of every door side and Room Change box, their room groups and the maps'
    DungeonParam rows -> log lines. Nothing at all when no change sets a side."""
    from . import byml, level
    from .build import W, hexh, mod_key
    from .roomstest import _module
    rooms = (doc or {}).get("rooms") if isinstance((doc or {}).get("rooms"), dict) else {}
    want = []      # (change, sid, sides)
    for c in changes:
        if not isinstance(c, dict) or c.get("op") != "add": continue
        s = sides_of(c)
        if s is None: continue
        try: sid = "/".join(b.set_id(c.get("set")))
        except Exception: continue
        want.append((c, sid, s))
    for c in getattr(b, "room_changes", []):      # (Room Change boxes: never placed, oot/build.py)
        s = sides_of(c)
        if s is None: continue
        try: sid = "/".join(b.set_id(c.get("set")))
        except Exception: continue
        want.append((c, sid, s))
    if not want: return []
    from .ages import sibling_of
    sib = sibling_of(b._areas or level.areas(b.game))
    names = {}      # sid -> {editor n: name}
    for key, lst in rooms.items():
        try: k = "/".join(b.set_id(key))
        except Exception: continue
        named = {int(r["n"]): str(r.get("name") or "Room %d" % r["n"]) for r in lst if isinstance(r, dict) and isinstance(r.get("n"), int)}
        for s_ in (k, sib(k)):
            if s_: names[s_] = named
    # the rows: one per DungeonParam name (both ages of the Colossus share one)
    log, rows, set_row = [], {}, {}      # name -> {"base", "add": {editor n: label}, "sets": [sid], "new": bool}; sid -> name
    for _, sid, _ in want:
        if sid in set_row: continue
        scene = sid.split("/")[1]
        name, _root = _banc(b, scene)
        new = False
        if not name:
            child = sid if sib.kind.get(sid) != "Adult" else (sib(sid) or sid)
            name, new = child.split("/")[1], True
        set_row[sid] = name
        r = rows.setdefault(name, {"sets": [], "new": new, "add": {}})
        r["sets"].append(sid)
        r["new"] = r["new"] or new
    tab = _read(b, TABLE)
    if tab is None:
        warn.append(W("error", "rooms-table", "The game's room table (RSDB DungeonParam) could not be read: no door sets a room."))
        return []
    table, tver, tbe, tdid, torig = tab
    for name, r in rows.items():
        row = next((x for x in table if str(x.get("__RowId")) == name), None)
        r["row"] = row
        r["base"] = max(1, len((row or {}).get("RoomParam") or []))
    idx = lambda sid, n: 0 if n == 0 else rows[set_row[sid]]["base"] - 1 + n
    # the boxes, by set and game room
    groups = collections.defaultdict(lambda: collections.defaultdict(list))      # sid -> index -> [(inst, hash)]
    dungeon = set(level.DUNGEONS)
    unseen = set()      # (what of this build no game run covered: SEEN_DOORS)
    for c, sid, s in want:
        cid = str(c.get("id"))
        lay = layouts.get(sid)
        if lay is None or "Static" not in lay.root:
            warn.append(W("error", "room-sides", "This map has no Static layout to hold doorway boxes.", change=cid, set=sid)); continue
        if c.get("roomChange") is True:
            bx = marker_boxes(c.get("translate"), c.get("rotate"), c.get("scale"))
            what = "Room Change box"
        else:
            h = made.get(cid)
            a = lay.find(h)[1] if h is not None else None
            if a is None:
                warn.append(W("error", "room-sides", "This door was not placed, so its sides set no room.", change=cid, set=sid)); continue
            bx = door_boxes(a["Gyaml"], a["Translate"], a.get("Rotate"), a.get("Scale"))
            what = "%s %s" % (a["Gyaml"], hexh(h))
            if a["Gyaml"] not in SEEN_DOORS: unseen.add("door")
            if bx is None:
                warn.append(W("error", "room-sides", "The game has no doorway boxes for this kind of door, so its sides set no room.", change=cid, set=sid, hash=h)); continue
        if sid.split("/")[0] in dungeon: unseen.add("dungeon")
        if rows[set_row[sid]]["new"]: unseen.add("no-rooms")
        elif rows[set_row[sid]]["base"] > 1 and sid.split("/")[0] not in dungeon: unseen.add("more-rooms")      # (the Colossus's row has room 0 only)
        bad = [n for n in s if n and n not in names.get(sid, {})]
        if bad:
            warn.append(W("error", "room-sides", "A side of this door names room %s, which this map does not have." % bad[0], change=cid, set=sid)); continue
        ix = [idx(sid, n) for n in s]
        if max(ix) > INDEX_MAX:
            warn.append(W("error", "room-sides", "This map's own rooms and yours together pass the game's %d: room %d would be the game's room %d." % (INDEX_MAX + 1, max(s), max(ix)),
                          change=cid, set=sid)); continue
        for side, n, i in (("front", s[0], ix[0]), ("back", s[1], ix[1])):
            g = bx[side]
            hh = b.fresh_hash(lay, f"{cid}#room{side}", made)
            made[f"{cid}#room{side}"] = hh
            act = {"Gyaml": BOX, "Hash": byml.U64(hh), "Phive": {"Placement": {"ID": byml.U64(hh)}}}
            if any(g["Rotate"]): act["Rotate"] = g["Rotate"]
            act["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(hh.to_bytes(8, "little"), digest_size=4).digest(), "little"))
            act["Scale"] = [float(v) for v in g["Scale"]]
            act["Translate"] = [float(v) for v in g["Translate"]]
            if sid.split("/")[0] not in dungeon: act = {"Dynamic": {"IsRoomArea": True}, **act}      # (outdoors, as all 20 of Death Mountain Crater's; never in a dungeon)
            lay.root["Static"].setdefault("Actors", []).append(act)
            b.touched_all.setdefault(sid, {})[hh] = "add"
            groups[sid][i].append(hh)
            if n: rows[set_row[sid]]["add"][n] = names[sid].get(n, "Room %d" % n)
        log.append("%s: [%s] %s: front room %s (game %d), back room %s (game %d)" % (sid, cid, what, s[0] or "Outside", ix[0], s[1] or "Outside", ix[1]))
    # the groups: one per game room per map, its boxes named as the game's (Area_<last 4>) and an AreaActor slot each (the crater's module form)
    for sid, by in groups.items():
        lay = layouts[sid]
        for i in sorted(by):
            insts, used = [], set()
            for hh in by[i]:
                tail = 4
                while "Area_" + hexh(hh)[-tail:] in used: tail += 1
                inst = "Area_" + hexh(hh)[-tail:]
                used.add(inst)
                insts.append((inst, hh))
            mod = "MkRoom_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/room{i}".encode(), digest_size=4).hexdigest()
            data, rel = _module(b, mod, [x for x, _ in insts], None)
            b.extra_files[rel] = (data, None, None)
            gh = b.fresh_hash(lay, "roomdoors#room%d" % i, made)
            made["roomdoors#room%d" % i] = gh
            grp = {"Blackboards": [BLACKBOARD]}
            if i: grp["Dynamic"] = {"DungeonRoomID": i}
            grp.update({"Hash": byml.U64(gh), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mod, mod),
                        "References": [{"Id": x, "Path": x, "Reference": byml.U64(hh)} for x, hh in insts]})
            lay.root["Static"].setdefault("AiGroups", []).append(grp)
            log.append("%s: room %d's group: %d doorway box%s (module %s)" % (sid, i, len(insts), "" if len(insts) == 1 else "es", mod))
    # the rows, merged
    for name, r in rows.items():
        if not any(groups.get(s_) for s_ in r["sets"]): continue
        row = r["row"]
        if row is None:
            row = {"IsFieldData": True, "RoomParam": [_room("Field", None)], "__RowId": name}
            table.append(row)
        params = row.setdefault("RoomParam", [])
        if not params: params.append(_room("Field", None))
        zero = params[0]
        top = max(r["add"]) if r["add"] else 0
        for n in range(1, max(top, max(names.get(r["sets"][0], {}) or {0: 0})) + 1):
            i = r["base"] - 1 + n
            if i > INDEX_MAX: break
            while len(params) <= i: params.append(_room("", zero))
            nm = names.get(r["sets"][0], {}).get(n)
            if nm: params[i]["Label"] = nm
        _write_loose(b, name, params, r["base"], row)
        if r["new"]:
            for s_ in r["sets"]: _name_in_banc(b, s_.split("/")[1], name)
        log.append("rooms: %s's row: %d game rooms, then the level's rooms %s" % (name, r["base"], ", ".join("%d %s" % (n, l) for n, l in sorted(r["add"].items()))))
    b.extra_files[TABLE] = (byml.write(table, tver, tbe), tdid, torig)
    b.room_base = {s_: r["base"] for r in rows.values() for s_ in r["sets"] if any(groups.get(x) for x in r["sets"])}      # (for `finish`)
    if unseen:      # (only what is not seen yet is said: the seen case builds with no note)
        warn.append(W("info", "room-doors", "Doors set Link's room as he walks through, as the game's doorways do. Seen working in the game outdoors, in an area "
                      "whose only room is its outside, with the Deku Tree Door and the Room Change box. Not seen yet: " + ", ".join(
                          w for k, w in UNSEEN_WORDS if k in unseen) + "."))
    return log


def _room(label, zero):
    """a RoomParam as the game's tables write one: room 0's look (no change of look or heat at a door), no hints"""
    z = zero or {}
    return {"EnvConditionParam": list(z.get("EnvConditionParam") or []), "EnvParamFile": str(z.get("EnvParamFile") or ""), "IsBossRoom": False, "IsHintEmpty": True,
            "Label": str(label), "LoopEvent": "", "RoomStep": []}


def _write_loose(b, name, params, base, row):
    """the loose DungeonParam file: the game's own (or what the build wrote) with the added rooms in its sparse form"""
    from . import byml
    rel = PARAM % name
    got = _read(b, rel)
    if got is not None:
        root, ver, be, did, orig = got
    else:
        root, ver, be, did, orig = {"IsFieldData": True}, 7, False, None, None
        if row.get("IsFieldData") is not True: root = {}
    loose = list(root.get("RoomParam") or [])
    if not loose and params:
        loose = [_sparse(params[0])]
    for i in range(len(loose), len(params)): loose.append(_sparse(params[i]))
    for i in range(base, len(params)): loose[i] = _sparse(params[i])
    root = dict(root)
    root["RoomParam"] = loose
    b.extra_files[rel] = (byml.write(root, ver, be), did, orig)


def _sparse(p):
    out = {}
    for k in ("EnvConditionParam", "EnvParamFile"):
        if p.get(k): out[k] = p[k]
    out["IsHintEmpty"] = True
    if p.get("Label"): out["Label"] = p["Label"]
    return out


def _name_in_banc(b, scene, name):
    """a map with no DungeonParam: its own GameBancParam names the new one"""
    from . import byml
    rel = BANC % scene
    got = _read(b, rel)
    if got is None: return
    root, ver, be, did, orig = got
    if root.get("DungeonParam"): return
    root = dict(root)
    root["DungeonParam"] = PARAM_REF % name
    root = dict(sorted(root.items()))
    b.extra_files[rel] = (byml.write(root, ver, be), did, orig)


# ------------------------------------------------------------------------------------------------ objects' own room numbers: PREPARED, OFF
# Behind ZMAKER_ROOM_KEYS=1 (never on in a normal build: tests/test_roomdoors.py). In a map whose rooms this build wrote (`apply`), each object you
# placed in a room (`roomNo` n) gets the game's room keys IN THE GAME'S OWN FORM, and only where the game's own placements of its type have them
# (kit/roomtypes.json: room numbers only on the types that have them in vanilla):
#   - DefaultDungeonRoomIndex = the room's game index (`apply`'s numbering), when the type is "always", or "sometimes" and the object is a copy
#     (`from`) of a game placement that has it;
#   - IsDungeonRoomCheckDisable as the game has it: a copy of a game placement keeps that placement's own; else true only where every one of the
#     type's placements has it true (Gohma Egg 3 of 3; Freezard 3 of 5 and Shell Blade 9 of 12 have it only on some, so a fresh one gets none),
#     else taken away (the switch-off oot/build.py place_in_rooms gives a room kind in a map with no rooms: with rooms, the check is the game's).
# A type the game never gives a room keeps none. Objects Outside keep what they have (b5: no-room enemies are unaffected by rooms [seen]).
# NOT SEEN IN THE GAME: experiments/rooms_ingame.py c3_keys (an enemy in room 2 while Link is in room 1).
KEYS_ENV = "ZMAKER_ROOM_KEYS"


def finish(b, doc, changes, layouts, made):
    """after the per-set passes (place_in_rooms has run) -> log lines. Nothing unless ZMAKER_ROOM_KEYS=1 and `apply` wrote rooms"""
    if os.environ.get(KEYS_ENV) != "1": return []
    base = getattr(b, "room_base", None) or {}
    if not base: return []
    from . import enemyset, platevariant
    types = room_types()
    out = []
    for c in changes:
        if not isinstance(c, dict) or c.get("op") != "add": continue
        n = c.get("roomNo")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= ROOM_MAX: continue
        try: sid = "/".join(b.set_id(c.get("set")))
        except Exception: continue
        if sid not in base: continue
        lay, h = layouts.get(sid), made.get(str(c.get("id")))
        a = lay.find(h)[1] if lay is not None and h is not None else None
        if a is None: continue
        t = str(a["Gyaml"])
        bt = enemyset.base_of(t) or platevariant.base_of(t) or (t[:-4] if t.endswith("_MkS") else t)
        v = types.get(bt)
        if not v or v["kind"] == "never": continue
        if v["kind"] == "sometimes":
            src = _source(b, c)
            if src is None or ROOM_KEY not in (src.get("Dynamic") or {}): continue
        d = a.setdefault("Dynamic", {})
        d[ROOM_KEY] = int(base[sid] - 1 + n)      # (an int: the game's S32, 4,148 of 4,148 [files])
        src = _source(b, c) if v.get("check") else None
        sd = (src or {}).get("Dynamic") or {}
        chk = v.get("check") or {}
        if CHECK_KEY in sd: d[CHECK_KEY] = bool(sd[CHECK_KEY])      # (a copy of a game placement: its own)
        elif chk.get("true") == v["placed"]: d[CHECK_KEY] = True     # (every one of the type's placements has it: Gohma Egg, 3 of 3)
        else: d.pop(CHECK_KEY, None)
        out.append("%s: %s %s: room %d (game %d)" % (sid, t, "0x%016x" % h, n, base[sid] - 1 + n))
    return out


def _source(b, c):
    """the game placement an add copies (`from` a game hash), or None"""
    fr = c.get("from")
    if not isinstance(fr, str) or fr.startswith("@"): return None
    try:
        h = int(fr, 16)
        from .build import Layout
        area, name = b.set_id(c.get("set"))
        return Layout(b.game, area, name).find(h)[1]
    except Exception:
        return None

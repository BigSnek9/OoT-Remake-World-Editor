"""THE GAME'S OWN ROOMS OF A MAP, for the Room picker (web/js/edit/roompick.js) and the Rooms panel (web/js/rooms.js).

Where the game keeps them [files: every row read 2026-12-02; program: tasks/ROOMS_PROGRAM_NOTES.md]:
- THE ROOM TABLE. A map's GameBancParam (its own, else a parent's) names a DungeonParam; that row of RSDB/DungeonParam.Product.111.rstbl has one
  RoomParam per room, the room's number its place in the list (look, heat, Navi hints, IsBossRoom). The DungeonMgr runs only when the row has
  rooms, and a room number past the list is "no room" [program]. Each RoomParam has a `Label`, but it is the makers' own note (Japanese words,
  "RoomA", "Room00", "unused"), never shown to a player, so it is not shown here.
- WHAT CARRIES A ROOM NUMBER: the dungeon's 1 m ground cubes (an 8-bit DungeonRoomId, 255 none), the placed pieces
  (Dynamic.DefaultDungeonRoomIndex) and the doorway boxes' room groups (an AiGroup's Dynamic.DungeonRoomID; room 0's group carries none). In
  every dungeon the numbers on the pieces and groups are exactly the cubes' numbers within the table (tests/test_gamerooms.py), so the
  layout alone tells which rooms are used, with no cube file read. A row nothing carries is not a room in the game: the Fire Temple's eight rows
  its makers marked unused (20, 23, 26, 28 to 32), the Forest Temple's 13 and 28, the Deku Tree's 12 and others are left out.
- THE MAP SCREEN: Banc/BancBasedResource/MapParam.byml `Room[i].Floor` (signed, 0 = 1F) names each room's floors with the map screen's own
  floor names, B5 to 8F (the program's table 0x4be8660, tasks/atlas/dungeon_maps.md).
- FIELD MAPS (IsFieldData: Death Mountain Crater, Desert Colossus, the boss stages of DreamWorld, Kokiri Forest, Zora's Domain and Fountain):
  their rooms are doorway boxes over the outdoors and no object carries their number, so no game room is listed there (a design decision,
  2026-12-02: picking one would give new objects a room number the game's own objects there never have).

A room's name: "Boss Room" for the row the table marks IsBossRoom (the map screen's MapParam BossRoomId names the same room in every dungeon),
else "Room <its number>", the number the game uses, as the Rooms panel shows it.

  rooms(game, scene, used) -> [{"id", "name", "boss", "floors": ["B1", "1F"]}] in the game's order; [] for a map with no dungeon rooms
  used_in(root) -> the room numbers a layout file's pieces and room groups carry
"""
import threading

from . import byml

TABLE = "RSDB/DungeonParam.Product.111.rstbl.byml.zs"
BANC = "Banc/GameBancParam/%s.game__banc__GameBancParam.bgyml"
MAPPARAM = "Banc/BancBasedResource/MapParam.byml.zs"
FLOORS = ("B5", "B4", "B3", "B2", "B1", "1F", "2F", "3F", "4F", "5F", "6F", "7F", "8F")      # (the map screen's floor names; index = floor + 5)
_lock = threading.Lock()
_tables = {}      # game folder -> ({row id: row}, MapParam root)
_names = {}       # (game folder, scene) -> its DungeonParam name or None


def _read(game, rel):
    try: return byml.read(game.read(rel)[0])[1]
    except Exception: return None


def _of(game):
    """the room table and the map screen's data, read once per game folder (the game's files do not change)"""
    key = getattr(game, "folder", None)
    with _lock:
        if key in _tables: return _tables[key]
    t = _read(game, TABLE)
    rows = {str(r.get("__RowId")): r for r in (t or []) if isinstance(r, dict)}
    out = (rows, _read(game, MAPPARAM))
    with _lock: _tables[key] = out
    return out


def param_name(game, scene):
    """the DungeonParam a map's GameBancParam names (its own, else its parent's), or None"""
    key = (getattr(game, "folder", None), scene)
    with _lock:
        if key in _names: return _names[key]
    name, cur, seen = None, _read(game, BANC % scene), set()
    while isinstance(cur, dict):
        p = str(cur.get("DungeonParam") or "")
        if p:
            name = p.rsplit("/", 1)[-1].split(".")[0] or None
            break
        par = str(cur.get("$parent") or "")
        if not par or par in seen: break
        seen.add(par)
        if par.startswith("Work/") and par.endswith(".gyml"): par = par[len("Work/"):-len(".gyml")] + ".bgyml"
        cur = _read(game, par)
    with _lock: _names[key] = name
    return name


def used_in(root):
    """the room numbers one layout file's pieces (Dynamic.DefaultDungeonRoomIndex) and doorway room groups (AiGroup Dynamic.DungeonRoomID) carry"""
    out = set()
    for a in (root.get("Actors") or []):
        d = a.get("Dynamic") if isinstance(a, dict) else None
        v = d.get("DefaultDungeonRoomIndex") if isinstance(d, dict) else None
        if isinstance(v, int) and not isinstance(v, bool): out.add(int(v))
    for g in (root.get("AiGroups") or []):
        d = g.get("Dynamic") if isinstance(g, dict) else None
        v = d.get("DungeonRoomID") if isinstance(d, dict) else None
        if isinstance(v, int) and not isinstance(v, bool): out.add(int(v))
    return out


def _floors(f):
    if not isinstance(f, list): return []
    return [FLOORS[int(v) + 5] for v in f if isinstance(v, int) and 0 <= int(v) + 5 < len(FLOORS)]


def rooms(game, scene, used):
    """the game's rooms of map `scene` that something in it carries (`used`, used_in over its files), in the game's order"""
    name = param_name(game, scene)
    if not name: return []
    rows, mp = _of(game)
    row = rows.get(name)
    if not isinstance(row, dict) or row.get("IsFieldData") is True: return []
    params = row.get("RoomParam") or []
    m = mp.get(scene) if isinstance(mp, dict) else None
    mrooms = (m.get("Room") or []) if isinstance(m, dict) else []
    out = []
    for i, p in enumerate(params):
        if i not in used: continue
        boss = bool(isinstance(p, dict) and p.get("IsBossRoom") is True)
        mr = mrooms[i] if i < len(mrooms) and isinstance(mrooms[i], dict) else {}
        out.append({"id": i, "name": "Boss Room" if boss else "Room %d" % i, "boss": boss, "floors": _floors(mr.get("Floor"))})
    return out

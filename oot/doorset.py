"""DOOR SETS: a sliding dungeon door, its bars and its push wall (a design decision, 2026-11-13: shutters that lock the
door so Link can't go through until it is unlocked, for the Deku Tree's, Dodongo's and Jabu-Jabu's doors).

HOW THE GAME DOES IT, EVERYWHERE (read from all its layouts and modules): a sliding door (`Obj_SwitchShutter_A_01`, `Obj_InsideJabu_Jabu_SwitchShutter_A_01`,
`Obj_DodongoCave_SwitchShutter_A_01` ... one type per dungeon) never stands alone. Its AI group holds
  ShutterLocator_Door_*      the door (`ActorLogicSwitchShutter`: it slides open when Link pushes it, unless `LockMinusZ` / `LockPlusZ`)
  ShutterLocator_Lattice_* x2 the bars, one each side (`Obj_SwitchShutter_A_02`, `..._A_06` for the big doors, Jabu-Jabu's own)
  PushAirWall_DoorFront_*    an invisible wall that keeps Link out of the doorway while the door moves
and ONE shared module runs them: `DungeonSwitchShutterWithLockSet_3b94` (inputs `LockPlusZ`, `LockMinusZ`: bars down on that side; `InvalidLatticePlusZ` /
`MinusZ`: that side has no bars). A room that locks a door calls that module as a sub-module and feeds a flag to the lock inputs (Inside the Deku Tree room B:
`LockPlusZ` <- NOT `InsideTheDekuTree_RoomB_Cleared`). The door also links (`Reference`) to its two bars and its push wall.

`python -X utf8 -I -c "from oot import doorset; from oot.files import Game; doorset.write(Game())"` reads every layout once and writes `kit/doorsets.json`:
  {"doors": {"<door type>": {"bars": "<bar type>", "from": "<set>", "group": "0x<hash>", "module": "<file>", "writes": n} | {"bars": ...}}, "default": "<door type>"}
for every sliding door type: its bar type, the lock set its own rooms call, and `use`: the door type whose room is the SIMPLEST one calling that same set
(fewest elements, no flag writes). A door is built from that room with its own door and bar types; a type with no lock-set room of its own from the default's.

`apply` (a door the level placed): the room's helper actors are copied round the door (turned with it), the door gets its links, the group is copied with a
module of OURS made from the room's (oot/ainb_gen.make_doorset_module): the lock inputs <- the wires' signals, every game flag in it renamed to the level's
own. ONE DOOR, ONE SETTING, TWO WIRES (a design decision, 2026-11-13): the Door's `Starts` (Unlocked / Locked, oot/options.py) and its wires "Lock when" / "Unlock when".
It follows its LATEST Lock or Unlock (oot/ainb_gen.lock_state; it was Unlock beats Lock until 2026-11-24, so a door can be locked, unlocked and locked again):
Starts Locked: locked <- NOT unlock OR (lock AND a Lock came last). Starts Unlocked: locked <- lock AND (NOT unlock OR a Lock came last) (the room that shuts
behind Link until its enemies are beaten, and shuts again later; the lock is never read from the save). A door that starts Unlocked with no lock wire has no bars and opens when pushed. NOT SEEN IN THE GAME."""
import collections
import copy
import hashlib
import json
import math
import os
import re
import struct

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(HERE, "kit", "doorsets.json")
SET = re.compile(r"SwitchShutter\w*WithLockSet\w*\.logic\.module$")      # (the lock set's call in a room's module; never a chain-lock (small key) set)
ROOM_KEYS = ("DefaultDungeonRoomIndex", "IsDungeonRoomCheckDisable")
_cache = None


def load():
    global _cache
    if _cache is None:
        try: _cache = json.load(open(FILE, encoding="utf-8"))
        except (OSError, ValueError): _cache = {"doors": {}, "default": None}
    return _cache


def types():
    """the sliding door types (a door of a door set)"""
    return tuple(load()["doors"])


def is_door(t):
    t = str(t)
    return t in load()["doors"]


def scan(game):
    from . import ainb, ainb_edit as ed, byml, level
    logic = game.path("Logic")
    mods = {}

    def module(fn):
        if fn not in mods:
            try:
                a = ainb.parse(open(os.path.join(logic, fn), "rb").read())
                names = [ed.element_name(a, s) for s in ed.decompose(a)]
                mods[fn] = (len(names), sum(1 for n in names if n.startswith("Trigger")), next((n for n in names if SET.search(n) and "Chain" not in n), None))
            except Exception:
                mods[fn] = None
        return mods[fn]
    bars, best = collections.defaultdict(collections.Counter), {}
    named = set()      # (every placed type called a "SwitchShutter": a boss door is one, and its room runs it with a chain-lock set this table does not copy)
    geo, dyn = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)      # (door type, lock set) -> its helpers' placement; door type -> its own settings
    for a in level.areas(game):
        for s in a["sets"]:
            acts, groups = {}, []
            for rel in s["files"]:
                _, root, _ = byml.read(game.read(rel)[0])
                for act in root.get("Actors", []):
                    acts[int(act["Hash"])] = act
                    if "SwitchShutter" in str(act["Gyaml"]): named.add(str(act["Gyaml"]))
                groups += root.get("AiGroups", []) or []
            for gr in groups:
                refs = gr.get("References", []) or []
                door = next((acts.get(int(r["Reference"])) for r in refs if str(r["Id"]).startswith("ShutterLocator_Door")), None)
                lat = [acts.get(int(r["Reference"])) for r in refs if str(r["Id"]).startswith("ShutterLocator_Lattice")]
                if door is None: continue
                t = door["Gyaml"]
                for x in lat:
                    if x is not None: bars[t][x["Gyaml"]] += 1
                bars.setdefault(t, collections.Counter())
                if len(lat) != 2 or None in lat or not any(r["Id"] == "AiGroup" for r in refs): continue      # (a room that calls the set: the nested instance's marker)
                if sum(1 for r in refs if str(r["Id"]).startswith("ShutterLocator_Door")) != 1: continue
                fn = gr["Logic"].rsplit("/", 1)[-1][:-len(".ain")] + ".ainb"
                m = module(fn)
                if not m or not m[2]: continue
                parts = {str(r["Id"]): _part(door, acts[int(r["Reference"])]) for r in refs if str(r["Id"]).startswith(HELPERS) and int(r["Reference"]) in acts}
                geo[(t, m[2])][json.dumps(parts, sort_keys=True)] += 1
                dyn[t][json.dumps({k: v for k, v in (door.get("Dynamic") or {}).items() if k not in ROOM_KEYS and isinstance(v, (str, bool, int))}, sort_keys=True)] += 1
                key = (m[1], m[0], len(refs))      # (no flag writes first, then the fewest elements and members)
                if t not in best or key < best[t][0]:
                    best[t] = (key, {"from": f"{a['name']}/{s['name']}", "group": f"0x{int(gr['Hash']):016x}", "module": fn, "set": m[2], "writes": m[1], "elements": m[0]})
    # A SLIDING DOOR IS WHAT THE GAME RUNS AS ONE (`ActorLogicSwitchShutter` in its pack), whatever room it stands in: Ganon's boss door (picked
    # 2026-11-14) is only ever placed behind a chain lock and the Boss Key. As a piece it is a door like the others, built like the barred door nearest its size.
    for t in sorted(named - set(bars)):
        if _logic_node(game, t) == DOOR_NODE: bars.setdefault(t, collections.Counter())
    doors = {}
    for t in sorted(bars):
        e = dict(best[t][1]) if t in best else {}
        e["bars"] = bars[t].most_common(1)[0][0] if bars[t] else None
        # (ONE TO ONE, a design decision, 2026-11-13: Jabu-Jabu's set was far too big as first built. Where this type's bars and push wall stand round its door, and the settings
        # its door carries, as MOST of its own rooms have them: Jabu-Jabu's bars are 2 m lower and its door names its own opening scenes)
        if e.get("set") and geo.get((t, e["set"])): e["parts"] = json.loads(geo[(t, e["set"])].most_common(1)[0][0])
        if dyn.get(t):
            d = json.loads(dyn[t].most_common(1)[0][0])
            if d: e["dynamic"] = d
        doors[t] = e
    simple = [t for t in doors if doors[t].get("module") and doors[t]["writes"] == 0]
    default = min(simple, key=lambda t: (doors[t]["elements"], t)) if simple else None
    # (the room a door of each type is built from: the SIMPLEST room, of any door type, that calls the same lock set as this type's own rooms do and writes no
    # flag. A room with a fight in it (Jabu-Jabu room 05: 18 elements, its enemies in the group) is never copied: only the door, the bars and the push wall are wanted)
    # (a door the game never bars, Ganon's tower door: it is built like the barred door NEAREST ITS SIZE (`like`): that door's lock set, bars and helper places. A
    # 3 x 4.5 m door given the small doors' set would stand behind bars half its height)
    from . import kitgen
    cat, size = level.catalog(game), {}
    for t in doors:
        try:
            b = kitgen.measure(game, cat, t)
            if b: size[t] = (b[1][0] - b[0][0], b[1][1] - b[0][1])
        except Exception:
            pass
    barred = [t for t in doors if doors[t].get("set") and doors[t].get("parts") and doors[t].get("bars") and t in size]
    for t, e in doors.items():
        if e.get("set") or t not in size or not barred: continue
        like = min(barred, key=lambda x: (abs(size[x][0] - size[t][0]) + abs(size[x][1] - size[t][1]), x))
        e["like"] = like
        e["set"], e["parts"] = doors[like]["set"], doors[like]["parts"]
        e["bars"] = e.get("bars") or doors[like]["bars"]
    for t, e in doors.items():
        same = [x for x in simple if doors[x]["set"] == e.get("set")] if e.get("set") else []
        e["use"] = min(same, key=lambda x: (doors[x]["elements"], x)) if same else default
    return {"format": "zelmk-doorsets", "version": 1, "note": "made by oot.doorset.write from the game's own rooms: do not edit by hand", "default": default, "doors": doors}


def write(game):
    data = scan(game)
    with open(FILE, "w", encoding="utf-8", newline="\n") as f: json.dump(data, f, indent=1, sort_keys=True)
    global _cache
    _cache = data
    return data


HELPERS = ("ShutterLocator_Lattice", "PushAirWall_DoorFront")
DOOR_NODE = "ActorLogicSwitchShutter"


def _logic_node(game, t):
    """the logic class the game runs an actor type as (its pack's ActorLogicNodeRef, its own or its nearest parent's), or None"""
    from . import byml
    from .files import sarc_read
    try: files = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % t)[0]))
    except (OSError, KeyError, ValueError): return None
    name, seen = "Actor/%s.engine__actor__ActorParam.bgyml" % t, set()
    while name in files and name not in seen:
        seen.add(name)
        ap = byml.read(files[name])[1]
        n = (ap.get("Components") or {}).get("ActorLogicNodeRef")
        if n: return str(n).rsplit("/", 1)[-1].split(".")[0]
        p = str(ap.get("$parent") or "")
        name = p[len("Work/"):-len(".gyml")] + ".bgyml" if p.startswith("Work/") and p.endswith(".gyml") else ""
    return None


# The game's Rotate is radians about x, y, z applied as Euler "ZYX" (web/js/scene.js): R = Rz * Ry * Rx. A door's helpers are placed by the whole rotation,
# not by the yaw alone: the game writes the same turn as [3.14, 0.35, 3.14] as readily as [0, 2.79, 0].
def _mat(r):
    a, b, c = (float(v) for v in (r or [0.0, 0.0, 0.0]))
    sa, ca, sb, cb, sc, cc = math.sin(a), math.cos(a), math.sin(b), math.cos(b), math.sin(c), math.cos(c)
    return [[cb * cc, sa * sb * cc - ca * sc, ca * sb * cc + sa * sc], [cb * sc, sa * sb * sc + ca * cc, ca * sb * sc - sa * cc], [-sb, sa * cb, ca * cb]]


def _mul(m, n):
    return [[sum(m[i][k] * n[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _tr(m):
    return [[m[j][i] for j in range(3)] for i in range(3)]


def _vec(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def _euler(m):
    sb = -m[2][0]
    if abs(sb) > 0.999999: return [math.atan2(-m[1][2], m[1][1]), math.copysign(math.pi / 2, sb), 0.0]
    return [math.atan2(m[2][1], m[2][2]), math.asin(sb), math.atan2(m[1][0], m[0][0])]


def _part(door, x):
    """where the helper `x` stands as its door sees it: {"at": [x, y, z] in the door's own frame, "rot": its turn against the door's, "scale"?}"""
    inv = _tr(_mat(door.get("Rotate")))
    d = [float(x["Translate"][k]) - float(door["Translate"][k]) for k in range(3)]
    out = {"at": [round(v, 3) + 0.0 for v in _vec(inv, d)], "rot": [round(v, 3) + 0.0 for v in _euler(_mul(inv, _mat(x.get("Rotate"))))]}
    if x.get("Scale"): out["scale"] = [round(float(v), 3) for v in x["Scale"]]
    return out


def apply(b, lay, door_h, cid, made, warn, touched, trig=None):
    """the door set of the door `door_h` (see the module's text). `trig`: the wires' flags as the chest and the platform get them (oot/signals.py), or None: no bars. (a log line)"""
    from . import ainb_gen, byml
    from .build import ChangeError, Layout, hexh, mod_key, W
    from . import logic_general as lg
    data = load()
    dw, door = lay.find(door_h)
    if door is None: raise ChangeError(f"door: no object {hexh(door_h)} in {lay.id}")
    t = str(door["Gyaml"])
    if t not in data["doors"]: raise ChangeError(f"door: a {t} is not a sliding door")
    own = data["doors"][t]
    tpl = data["doors"].get(own.get("use") or data.get("default") or "", {})      # (the simplest room that calls this door's lock set)
    if not tpl.get("module"): raise ChangeError("door: the game has no simple room with a door set to copy (kit/doorsets.json)")
    if "Static" not in lay.root: raise ChangeError(f"door: {lay.id} has no Static layout to put the group in")
    area, name = tpl["from"].split("/")
    tlay = Layout(b.game, area, name)
    ag = next(g for g in tlay.root["Static"]["AiGroups"] if int(g["Hash"]) == int(tpl["group"], 16))
    role = {}      # reference id -> template actor
    for r in ag["References"]:
        if r["Id"] == "AiGroup": continue
        x = tlay.find(int(r["Reference"]))[1]
        if x is None: raise ChangeError(f"door: the game's group names {hexh(int(r['Reference']))}, which is not in {tlay.id}")
        role[r["Id"]] = x
    tdoor = next(x for i, x in role.items() if i.startswith("ShutterLocator_Door"))
    if dw != "Static":      # (the game keeps the whole group in the Static layout)
        lay.root[dw]["Actors"] = [x for x in lay.root[dw]["Actors"] if x is not door]
        lay.root["Static"].setdefault("Actors", []).append(door)
    rd, q0 = _mat(door.get("Rotate")), [float(v) for v in door["Translate"]]
    geo = own.get("parts") or {}      # (this door type's own bars and push wall, as its own rooms place them; a type with no room of its own: as the copied room has them)
    from .build import to_byml
    for k, v in (own.get("dynamic") or {}).items():      # (the settings this type's doors carry in the game: Jabu-Jabu's own opening scenes)
        d = door.setdefault("Dynamic", {})
        if k not in d: d[k] = to_byml(v, None)
    new_of, helpers = {int(tdoor["Hash"]): door_h}, []
    for i, (rid, x) in enumerate(sorted(role.items())):
        if x is tdoor: continue
        h = b.fresh_hash(lay, f"{cid}#door{i}", made)
        made[f"{cid}#door{i}"] = h
        n = copy.deepcopy(x)
        for k in ("Name", "Links", "Presence"): n.pop(k, None)
        if rid.startswith("ShutterLocator_Lattice") and own.get("bars"): n["Gyaml"] = own["bars"]      # (this door's own bars)
        g = geo.get(rid) or _part(tdoor, x)
        at = _vec(rd, g["at"])
        n["Translate"] = [q0[k] + at[k] for k in range(3)]
        r = [0.0 if abs(v) < 1e-6 else v for v in _euler(_mul(rd, _mat(g["rot"])))]
        if any(r): n["Rotate"] = r
        else: n.pop("Rotate", None)
        if g.get("scale"): n["Scale"] = [float(v) for v in g["scale"]]
        else: n.pop("Scale", None)
        n["Hash"] = byml.U64(h)
        n["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(h.to_bytes(8, "little"), digest_size=4).digest(), "little"))
        n["Phive"] = {"Placement": {"ID": byml.U64(h)}}
        if isinstance(n.get("Dynamic"), dict):
            for k in ROOM_KEYS: n["Dynamic"].pop(k, None)
            if not n["Dynamic"]: n.pop("Dynamic")
        lay.root["Static"].setdefault("Actors", []).append(n)
        touched[h] = "add"
        new_of[int(x["Hash"])] = h
        helpers.append((rid, h, n))
    for rid, h, n in helpers:      # (the door points at its bars and its push wall, as every door of the game does)
        if rid.startswith(("ShutterLocator_Lattice", "PushAirWall_DoorFront")):
            door.setdefault("Links", []).append({"Dst": byml.U64(h), "Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(door_h)})
    mname = "MkDoor_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{door_h}".encode(), digest_size=4).hexdigest()
    from . import multi
    locked = multi.state(b, lay, door_h, "starts", "unlocked") == "locked"      # (the Door's own setting: oot/options.py)
    sources = lg._flag_sources(trig) if trig else []
    lock = (trig or {}).get("lock") or {}      # (the "Lock when" wires: {"flags", "flag_groups", "join"})
    lock_sources = [(k_, "Lock" + i_[4:]) for k_, i_ in lg._flag_sources(lock)]      # (each read as the signal layer reads it: a flag, the always-on node, a story flag, one turned round)
    stay = (trig or {}).get("stay_flag")
    if locked and lock_sources and not sources:      # (it is locked already and nothing unlocks it: as a fire wall that starts On with a "turns on" wire. With an Unlock wire, a later Lock bars it again)
        warn.append(W("info", "door-starts-locked", "This door starts Locked and nothing unlocks it, so 'Locks when' changes nothing: set it to start Unlocked if it should wait for that.", change=cid, set=lay.id, hash=door_h))
        lock_sources = []
    if not locked and sources and not lock_sources:
        warn.append(W("info", "door-starts-unlocked", "This door starts Unlocked and nothing locks it, so 'Unlocks when' changes nothing: set it to start Locked.", change=cid, set=lay.id, hash=door_h))
        sources, stay = [], None
    game_logic = lg._logic(b)
    through = (getattr(b, "door_through", None) or {}).get((lay.id, door_h))      # (a Door opened Trigger waits for it: the flag Link going through sets, oot/signals.py)
    cam = (trig or {}).get("camera") if sources else None      # (the wire's "Focus cutscene": {"hash": the event requester the build placed at the door, "hold": its flag})
    lcam = lock.get("camera") if lock_sources else None      # (and on the lock wires: the camera, then the bars drop)
    cam_id, lcam_id = "Cam_" + hexh(door_h)[-6:], "CamLock_" + hexh(door_h)[-6:]
    for c_ in (cam, lcam):
        if c_: lg._to_static(lay, [(c_["hash"],) + lay.find(c_["hash"])], touched)
    module, rel = ainb_gen.make_doorset_module(game_logic, mname, tpl["module"], sources, groups=(trig or {}).get("flag_groups") if sources else None, join=(trig or {}).get("join", "or"),
                                             stay_flag=stay, rename=lambda old: lg._own_flag(b, lay, cid, old),
                                             lock_sources=lock_sources, lock_groups=lock.get("flag_groups") if lock_sources else None, lock_join=lock.get("join", "or"), starts_locked=locked,
                                             camera={"id": cam_id, "hold": cam["hold"], **({"lead": cam["lead"]} if "lead" in cam else {})} if cam else None,
                                             lock_camera={"id": lcam_id, **({"lead": lcam["lead"]} if "lead" in lcam else {})} if lcam else None,      # (a wire's Wait: in its flag group)
                                             through=through)
    b.extra_files[rel] = (module, None, None)
    group = b.fresh_hash(lay, f"{cid}#doorgroup", made)
    made[f"{cid}#doorgroup"] = group
    refs = []
    for r in ag["References"]:
        nr = copy.deepcopy(r)
        if r["Id"] == "AiGroup":
            marker = b.fresh_hash(lay, f"{cid}#doorai", made)
            made[f"{cid}#doorai"] = marker
            nr["Reference"] = byml.U64(marker)
        else:
            nr["Reference"] = byml.U64(new_of[int(r["Reference"])])
        refs.append(nr)
    if cam: refs.append({"Id": cam_id, "Path": cam_id, "Reference": byml.U64(cam["hash"])})
    if lcam: refs.append({"Id": lcam_id, "Path": lcam_id, "Reference": byml.U64(lcam["hash"])})
    entry = type(ag)({k: v for k, v in ag.items() if k not in ("Hash", "References", "Logic")})
    entry["Hash"] = byml.U64(group)
    entry["Logic"] = "Logic/Module/%s/%s.logic.module.ain" % (mname, mname)
    entry["References"] = refs
    lay.root["Static"].setdefault("AiGroups", []).append(entry)
    b.__dict__.setdefault("door_sets", {})[(lay.id, door_h)] = [h for _, h, _ in helpers]
    touched.setdefault(door_h, "set")
    warn.append(W("info", "door-set", "This door comes with its bars and its push wall, as every sliding door of the game does. Not yet seen in the game.", change=cid, set=lay.id, hash=door_h))
    return (f"{t} {hexh(door_h)}: a door set ({len(helpers)} helper objects, module {mname}, from {tpl['from']} {tpl['module'].split('.')[0]})"
            + ("; it starts locked" if locked else "") + ("; the camera shows it unlock" if cam else "")
            + (f"; its bars drop when {len(lock_sources)} flag(s) say so" if lock_sources else "")
            + (f"; its bars lift when {len(sources)} flag(s) say so" if sources else "" if lock_sources or locked else "; unlocked and nothing locks it: no bars, it opens when pushed")
            + (f"; going through it sets {through}" if through else ""))


def build_rest(b, lay, touched, made, warn):
    """after the wires: every sliding door the document added that no group runs yet gets its door set, with no bars. (log lines)"""
    from .logic_general import _in_group
    out = []
    for h, what in list(touched.items()):
        if what != "add": continue
        w, a = lay.find(h)
        if a is None or not is_door(a["Gyaml"]) or _in_group(lay, h): continue
        cid = next((k for k, v in made.items() if "#" not in str(k) and (int(v, 16) if isinstance(v, str) else int(v)) == h), f"door{h:x}")
        out.append(apply(b, lay, h, cid, made, warn, touched))
    return out


def finish(b, lay):
    """after the rooms are given: a door's helper pieces are in the door's room"""
    for (sid, door_h), hs in getattr(b, "door_sets", {}).items():
        if sid != lay.id: continue
        door = lay.find(door_h)[1]
        if door is None: continue
        room = {k: (door.get("Dynamic") or {}).get(k) for k in ROOM_KEYS}
        for h in hs:
            x = lay.find(h)[1]
            if x is None: continue
            d = x.get("Dynamic")
            if d is None:
                if all(v is None for v in room.values()): continue
                d = x["Dynamic"] = {}
            for k, v in room.items():
                if v is None: d.pop(k, None)
                else: d[k] = v

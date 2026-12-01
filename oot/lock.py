"""A door that opens with the level's own small key (MAKER.md 21; recipe 2, game test 25): the Market shop's
lock set. NOT offered in the editor yet: the game test has not shown that `Obj_MiniGame_SmallKey` can be picked up outside the shop. This is the
build side that test needs.

Document change:
  {"op": "lock", "set": "<Area>/<Set>", "hash": <door hash or "@id">}      (a door of the kit: Obj_ForestTemple_Door_A_01, Obj_FireTemple_Door_A_01,
                                                                           Obj_HrlCity_Shop_Door_A_01; the game test used the shop door)
It adds the shop lock `Obj_HrlCity_Shop_DoorChainLock_A_01` beside the door (0.725 m to the left of its hinge side, 0.1 m in front: the Market's own
offset, turned with the door), links the door to it (`Reference`), sets the door's `NomralEvent` / `OpenChainEvent` as the Market does, and writes one
`AiGroups` entry whose Logic is the game's own module `MiniGame_ChainLockedDoor_cce0` (door slot `ActorLogicDungeonDoor`, lock slot
`ActorLogicDoorChainLock`; the lock reacts only while the key counter `MiniGame_SmallKeyNum` is above 0). No new module file is needed. The counter is
not saved: it is 0 every time the game loads, and it is not a dungeon's. The key is `Obj_MiniGame_SmallKey` (a chest's contents or an enemy's drop).
One lock per door; a door can't also wait for a trigger."""
import copy
import hashlib
import math

from . import byml
from .build import ChangeError, W, hexh, parse_hash

LOCK_TYPE = "Obj_HrlCity_Shop_DoorChainLock_A_01"
DOORS = ("Obj_ForestTemple_Door_A_01", "Obj_FireTemple_Door_A_01", "Obj_HrlCity_Shop_Door_A_01")
MODULE = "Logic/Module/MiniGame_ChainLockedDoor/MiniGame_ChainLockedDoor_cce0.logic.module.ain"
DOOR_ID, LOCK_ID = "MiniGame_ChainLockedDoor_19a2", "MiniGame_ChainLock_2e5e"
OFFSET = (-0.725, 0.0, -0.099)   # (the lock's place in the door's own frame, from the Market's group)
DOOR_EVENTS = {"NomralEvent": "Common_Dungeon_OpenDungeonDoorSingleMoveToPlusZ", "OpenChainEvent": "Common_Dungeon_OpenDungeonDoorSingleChainLockMoveToPlusZ"}
NOTE = ("the door opens when Link holds a Small Key (the level's own: a chest's contents or an enemy's drop) and presses A at the lock; the key counter is not "
        "saved, so every load starts with none. Not seen in the game: the shop lock outside the Market, the key as a pick-up")


def apply(b, lay, c, cid, made, warn, touched):
    if "hash" not in c: raise ChangeError("lock: no 'hash' (the door)")
    h = parse_hash(c["hash"], made)
    w, door = lay.find(h)
    if door is None: raise ChangeError(f"lock: no door {hexh(h)} in {lay.id}")
    dt = str(door["Gyaml"])
    if dt not in DOORS: raise ChangeError(f"lock: a {dt} can't be locked (the doors: {', '.join(DOORS)})")
    used = b.appears
    if (lay.id, "trigger", h) in used or (lay.id, "lock", h) in used:
        from . import multi
        raise multi.clash(b, cid, used.get((lay.id, "lock", h)) or used.get((lay.id, "trigger", h)), "door")
    if "Static" not in lay.root: raise ChangeError(f"lock: {lay.id} has no Static layout to put the group in")
    used[(lay.id, "lock", h)] = cid
    # the lock: a copy of one the game places (conventions), cleaned, at the door's own offset turned with it
    tmpl = None
    for ww, a in lay.actors():
        if a["Gyaml"] == LOCK_TYPE: tmpl = a; break
    if tmpl is None and LOCK_TYPE in b.index.first: tmpl = b.index.first[LOCK_TYPE][2]
    yaw = float((door.get("Rotate") or [0.0, 0.0, 0.0])[1])
    dp = [float(v) for v in door["Translate"]]
    cs, sn = math.cos(yaw), math.sin(yaw)
    pos = [dp[0] + OFFSET[0] * cs + OFFSET[2] * sn, dp[1] + OFFSET[1], dp[2] - OFFSET[0] * sn + OFFSET[2] * cs]
    lh = b.fresh_hash(lay, f"{cid}#lock", made)
    made[f"{cid}#lock"] = lh
    lock = copy.deepcopy(tmpl) if tmpl is not None else {"Gyaml": LOCK_TYPE}
    for k in ("Hash", "SRTHash", "Name", "Links", "Rails", "Presence", "Dynamic", "Translate", "Rotate", "Scale"): lock.pop(k, None)
    lock["Hash"] = byml.U64(lh)
    lock["SRTHash"] = byml.U32(int.from_bytes(hashlib.blake2b(lh.to_bytes(8, "little"), digest_size=4).digest(), "little"))
    lock["Phive"] = {"Placement": {"ID": byml.U64(lh)}}
    lock["Translate"] = pos
    if abs(yaw) > 1e-9: lock["Rotate"] = [0.0, yaw, 0.0]
    statics = lay.root["Static"].setdefault("Actors", [])
    statics.append(lock)
    touched[lh] = "add"
    moved = []
    if w != "Static":
        lay.root[w]["Actors"] = [x for x in lay.root[w]["Actors"] if x is not door]
        statics.append(door)
        moved.append(hexh(h))
    d = door.setdefault("Dynamic", {})
    for k, v in DOOR_EVENTS.items(): d[k] = v
    door.setdefault("Links", []).append({"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h), "Dst": byml.U64(lh)})
    touched.setdefault(h, "set")
    group = b.fresh_hash(lay, f"{cid}#group", made)
    made[f"{cid}#group"] = group
    refs = [{"Id": DOOR_ID, "Path": DOOR_ID, "Reference": byml.U64(h)}, {"Id": LOCK_ID, "Path": LOCK_ID, "Reference": byml.U64(lh)}]
    lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": MODULE, "References": refs})
    warn.append(W("info", "lock-key", NOTE, change=cid, set=lay.id, hash=h))
    return f"{dt} {hexh(h)} locked with the level's small key (lock {hexh(lh)}, group {hexh(group)}" + (f"; moved to the Static layout: {', '.join(moved)}" if moved else "") + ")"


# ---------------------------------------------------------------------------------------------------------------- a sliding door that needs a small key
# A KEY-LOCKED DOOR (a design decision, 2026-11-15: as simple as a tick box, like the bars one). The Small Key is the dungeon's own since
# 2026-11-14 (oot/items.py), so the lock is the dungeon's own too, not the Market shop's above.
# HOW THE GAME DOES IT (read from every layout): a sliding door with chains is four pieces in one AI group run by the game's OWN module
# `DungeonSwitchShutterWithChainLockSet_ba9f` (the Bottom of the Well x2, the Water Temple x2, Ganon's Castle x1): the door, a chain lock on each face
# (`Obj_DoorChainLock_A_01`, at the door's own place, one turned as the door and one turned half round), and the push wall (`PushAirWall_DoorFront`, at the door's place,
# MoveTime 20, StartPosRate [0, 0, -1]). The door links (`Reference`) to the three and is named "SwitchShutterWithChainLock". Nothing of it is generated here: the group
# names the game's module as it is. The hinged doors have their own set (`DungeonDoorSingleWithChainLockSet_de9c`): HINGED_KEY below.
# THE KEY COUNT is the dungeon's: the saved Int `DungeonInfo.<area>.SmallKeyNum`, one per dungeon area (tasks/STATUS_D.md): a key counts for the dungeon it is picked up
# in, and an area that is not a dungeon has no count, so a lock there has nothing to open it. Inferred from the names; NOT SEEN IN THE GAME, like the rest of this.
CHAIN_TYPE, WALL_TYPE = "Obj_DoorChainLock_A_01", "PushAirWall_DoorFront"
SHUTTER_SET = "Logic/Module/DungeonSwitchShutterWithChainLockSet/DungeonSwitchShutterWithChainLockSet_ba9f.logic.module.ain"
SHUTTER_DOOR, SHUTTER_LOCK_FRONT, SHUTTER_LOCK_BACK, SHUTTER_WALL = "ShutterLocator_Door_632b", "ChainLockLocator_Door_688b", "ChainLockLocator_Door_1cee", "PushAirWall_DoorFront_7b80"
WALL_DYNAMIC = {"MoveTime": 20.0, "StartPosRate": [0.0, 0.0, -1.0]}
# (the big doors, whose bar set is the game's "Large" one (kit/doorsets.json): the game's big chain set, 1 in the game, the Spirit Temple's, with that temple's chain lock)
LARGE_SET = "Logic/Module/DungeonSwitchShutterLargeWithChainLockSet/DungeonSwitchShutterLargeWithChainLockSet_82bf.logic.module.ain"
LARGE_CHAIN = "Obj_SpiritTemple_DoorChainLock_A_01"
LARGE_IDS = ("ShutterLocator_Door_02_a157", "ChainLockLocator_Door_1575", "ChainLockLocator_Door_ab62", "PushAirWall_DoorFront_c290")
KEY_AREAS = ("BottomOfTheWell", "DodongoCavern", "FireTemple", "ForestTemple", "GerudoFortress", "GerudoTrainingGround", "IceCavern", "InsideGanonCastle", "InsideJabuJabuBelly",
             "InsideTheDekuTree", "ShadowTemple", "SpiritTemple", "WaterTemple")      # (the areas the game keeps a small-key count for)
KEY_WIRED = "This door needs a small key and also has a wire that bars or unbars it. A door can be one or the other: the key lock was left off."
KEY_NO_COUNT = ("This door needs a small key, but this area is not a dungeon: the game keeps a key count only for its dungeons, so nothing here can open it. "
                "Build the level in a dungeon area, or untick the key.")
KEY_NOTE = ("This door has chains on both sides and opens with a Small Key (a chest's contents, an enemy's drop or the Small Key object). Keys count for the dungeon they are "
            "picked up in. Not seen in the game.")


# A HINGED DOOR THAT NEEDS A SMALL KEY (a design decision, 2026-11-24). HOW THE GAME DOES IT [files] (every layout read: tasks/atlas/
# areas/logic.md "Door settings"): a hinged dungeon door with chains is four pieces in one AI group run by the game's OWN module: the door (named "DungeonDoor", its
# `NomralEvent` / `OpenChainEvent` the dungeon door scenes), a chain lock on each face, and its push wall at the door's middle; the door links (`Reference`) to the two locks
# and the wall. Nothing is generated: the group names the game's module as it is.
#   `DungeonDoorSingleWithChainLockSet_de9c` (the Forest Temple x1, the Shadow Temple x4): `Obj_DoorChainLock_A_01`, 0.1 m in front of and behind the wall's spot
#   `DungeonDoorSingleWithChainLockSetLarge_f25d` (the Fire Temple x4, its big door): `Obj_DoorChainLock_A_04`, 0.15 m in front and behind, the wall 1 m from the hinge
# Which lock is which: with the wall on the hinge's -x side (all four large, four of five small) the first lock stands at the z below; the fifth small door has its wall
# at +x and its locks the other way round, so the z turns with the wall's side (seen for the small set only; the large one is taken to do the same). Both locks are
# turned as the door (four of five small; the large are two and two). Each lock gets the room on its own side from where it stands, as the game's do (the Forest
# Temple's: room 0 in front, the door's room 1 behind). NOT SEEN IN THE GAME
HINGED_SET = "Logic/Module/DungeonDoorSingleWithChainLockSet/DungeonDoorSingleWithChainLockSet_de9c.logic.module.ain"
HINGED_LARGE_SET = "Logic/Module/DungeonDoorSingleWithChainLockSetLarge/DungeonDoorSingleWithChainLockSetLarge_f25d.logic.module.ain"
HINGED_KEY = {      # door type -> (the set, its chain lock, its ids (the first lock, the door, the second lock, the wall), the first lock's z with the wall at -x, the wall's x)
    "Obj_ForestTemple_Door_A_01": (HINGED_SET, CHAIN_TYPE, ("ChainLockLocator_Door_48e3", "DoorLocator_Dungeon_2733", "ChainLockLocator_Door_d579", "PushAirWall_DoorFront_f87c"), 0.1, -0.725),
    "Obj_FireTemple_Door_A_01": (HINGED_LARGE_SET, "Obj_DoorChainLock_A_04", ("ChainLockLocator_Door_2acc", "DoorLocator_Dungeon_02_9210", "ChainLockLocator_Door_a31b",
                                                                             "PushAirWall_DoorFront_fc70"), -0.15, -1.0),
}
HINGED_NAME = "DungeonDoor"


def _keyed_hinged(b, lay, h, door, touched, made, warn):
    """a hinged door whose card says "Needs a small key": the game's hinged chain-lock set round it (its own push wall kept). The log line, or None"""
    from .logic_general import _in_group, _to_static
    if _in_group(lay, h):
        warn.append(W("warning", "key-door-wired", KEY_WIRED, set=lay.id, hash=h))
        return None
    if "Static" not in lay.root: raise ChangeError(f"lock: {lay.id} has no Static layout to put the group in")
    module, chain, (id_a, id_door, id_b, id_wall), za, wx = HINGED_KEY[str(door["Gyaml"])]
    cid = f"keydoor{h:x}"
    pos = [float(v) for v in door["Translate"]]
    rot = [float(v) for v in (door.get("Rotate") or [0.0, 0.0, 0.0])]
    cs, sn = math.cos(rot[1]), math.sin(rot[1])
    def world(x, z): return [pos[0] + x * cs + z * sn, pos[1], pos[2] - x * sn + z * cs]
    wh = next((int(l["Dst"]) for l in door.get("Links") or [] if str((lay.find(int(l["Dst"]))[1] or {}).get("Gyaml", "")) == WALL_TYPE and not _in_group(lay, int(l["Dst"]))), None)
    if wh is None:      # (a door placed without its push wall: one at its middle, as the game has with every hinged door)
        b._one(lay, {"op": "add", "type": WALL_TYPE, "translate": world(wx, 0.0), "rotate": rot, "dynamic": dict(WALL_DYNAMIC), "file": "Static"}, f"{cid}#wall", made, warn, touched)
        wh = parse_hash(made[f"{cid}#wall"], made)
        door.setdefault("Links", []).append({"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h), "Dst": byml.U64(wh)})
    wp = [float(v) for v in lay.find(wh)[1]["Translate"]]
    x = (wp[0] - pos[0]) * cs - (wp[2] - pos[2]) * sn      # (where the wall stands across the door, in the door's frame: its middle)
    z_a = za if x < 0 else -za
    locks = []
    for key, z in (("lock_a", z_a), ("lock_b", -z_a)):
        b._one(lay, {"op": "add", "type": chain, "translate": world(x, z), "rotate": rot, "file": "Static"}, f"{cid}#{key}", made, warn, touched)
        locks.append(parse_hash(made[f"{cid}#{key}"], made))
    moved = _to_static(lay, [(h,) + lay.find(h), (wh,) + lay.find(wh)], touched)      # (the game's sets are all in the fixed file)
    door["Name"] = HINGED_NAME
    dyn = door.setdefault("Dynamic", {})
    for k, v in DOOR_EVENTS.items(): dyn.setdefault(k, v)
    door["Links"] = [{"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h), "Dst": byml.U64(x_)} for x_ in locks] + list(door.get("Links") or [])
    touched.setdefault(h, "set")
    group = b.fresh_hash(lay, f"{cid}#group", made)
    made[f"{cid}#group"] = group
    refs = [{"Id": i, "Path": i, "Reference": byml.U64(x_)} for i, x_ in ((id_a, locks[0]), (id_door, h), (id_b, locks[1]), (id_wall, wh))]
    lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": module, "References": refs})
    if lay.id.split("/")[0] in KEY_AREAS: warn.append(W("info", "key-door", KEY_NOTE, set=lay.id, hash=h))
    else: warn.append(W("warning", "key-door-no-count", KEY_NO_COUNT, set=lay.id, hash=h))
    return (f"{door['Gyaml']} {hexh(h)} needs a small key: the game's hinged chain-lock set {module.rsplit('/', 1)[-1].split('.')[0]} (locks {hexh(locks[0])} and {hexh(locks[1])}, "
            f"its wall {hexh(wh)}, group {hexh(group)})" + (f"; moved to Static: {', '.join(moved)}" if moved else ""))


def keyed(b, lay, h, door):
    """does `keyed_doors` put the game's chain-lock set round the door `h` (its card says "Needs a small key" and the game has a set for its kind)? A door that is
    also barred or unbarred by a wire is still keyed here: keyed_doors warns KEY_WIRED for it"""
    from . import doorset, multi
    if door is None or multi.state(b, lay, h, "needs_key", None) != "yes": return False
    return str(door["Gyaml"]) in HINGED_KEY or doorset.is_door(door["Gyaml"])


def keyed_doors(b, lay, touched, made, warn):
    """the doors whose card says "Needs a small key" (the editor's own setting `needs_key`, oot/options.py): each gets the game's chain-lock set, a sliding door's or a
    hinged door's (HINGED_KEY). (log lines)"""
    from . import doorset, multi
    from .logic_general import _in_group
    out = []
    for h in list(touched):
        w, door = lay.find(h)
        if not keyed(b, lay, h, door): continue      # (one rule with oot/signals.py: a key door read as a Door opened When is one this puts the set round)
        if str(door["Gyaml"]) in HINGED_KEY:
            line = _keyed_hinged(b, lay, h, door, touched, made, warn)
            if line: out.append(line)
            continue
        if _in_group(lay, h):
            warn.append(W("warning", "key-door-wired", KEY_WIRED, set=lay.id, hash=h))
            continue
        if "Static" not in lay.root: raise ChangeError(f"lock: {lay.id} has no Static layout to put the group in")
        cid = f"keydoor{h:x}"
        large = "Large" in str((doorset.load()["doors"].get(str(door["Gyaml"])) or {}).get("set", ""))
        module, chain = (LARGE_SET, LARGE_CHAIN) if large else (SHUTTER_SET, CHAIN_TYPE)
        id_door, id_front, id_back, id_wall = LARGE_IDS if large else (SHUTTER_DOOR, SHUTTER_LOCK_FRONT, SHUTTER_LOCK_BACK, SHUTTER_WALL)
        pos = [float(v) for v in door["Translate"]]
        rot = [float(v) for v in (door.get("Rotate") or [0.0, 0.0, 0.0])]
        back = [rot[0], rot[1] + math.pi, rot[2]]      # (the other face: half a turn about the door's upright)
        parts = []
        for key, typ, r, dyn in (("front", chain, rot, None), ("back", chain, back, None), ("wall", WALL_TYPE, rot, WALL_DYNAMIC)):
            add = {"op": "add", "type": typ, "translate": pos, "rotate": r, "file": "Static"}
            if dyn: add["dynamic"] = dict(dyn)
            b._one(lay, add, f"{cid}#{key}", made, warn, touched)
            parts.append(parse_hash(made[f"{cid}#{key}"], made))
        w, door = lay.find(h)
        if w != "Static":      # (the game's sets are all in the fixed file)
            lay.root[w]["Actors"] = [x for x in lay.root[w]["Actors"] if x is not door]
            lay.root["Static"].setdefault("Actors", []).append(door)
        door["Name"] = "SwitchShutterWithChainLock"
        links = door.setdefault("Links", [])
        for ph in (parts[1], parts[0], parts[2]): links.append({"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h), "Dst": byml.U64(ph)})
        touched.setdefault(h, "set")
        group = b.fresh_hash(lay, f"{cid}#group", made)
        made[f"{cid}#group"] = group
        refs = [{"Id": i, "Path": i, "Reference": byml.U64(x)} for i, x in ((id_front, parts[0]), (id_door, h), (id_back, parts[1]), (id_wall, parts[2]))]
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": module, "References": refs})
        if not hasattr(b, "door_sets"): b.door_sets = {}
        b.door_sets[(lay.id, h)] = list(parts)      # (doorset.finish: the helpers go in the door's room)
        area = lay.id.split("/")[0]
        if area in KEY_AREAS: warn.append(W("info", "key-door", KEY_NOTE, set=lay.id, hash=h))
        else: warn.append(W("warning", "key-door-no-count", KEY_NO_COUNT, set=lay.id, hash=h))
        out.append(f"{door['Gyaml']} {hexh(h)} needs a small key: the game's chain-lock set (locks {hexh(parts[0])} and {hexh(parts[1])}, group {hexh(group)})")
    return out


# ---------------------------------------------------------------------------------------------------------------- a boss door's lock
# EVERY BOSS DOOR TYPE (a design decision, 2026-11-20: each with its surrounding frame and a working boss lock that can be switched off). The editor's own setting
# `boss_lock` (oot/options.py _boss_lock: on unless the card says off).
# HOW THE GAME DOES IT (read from every layout): every boss door is three pieces and a camera point in one AI group run by the game's OWN module
# `DungeonSwitchShutterBossWithChainLockSet_15e6`: the door, the big chain lock (`Obj_DoorChainLock_A_02`; the Fire Temple's own `Dm_Obj_DoorChainLock_A_01`) at the
# door's place turned half round, the bars on the boss room's side (0.35 m behind it), and a `DestinationAnchor` named "CameraPlusZ" 2 m behind it. The door links
# (`Reference`) to the lock, the bars and the anchor, and carries the boss opening scenes. The DreamWorld boss stages name that module as the group's Logic with nothing
# fed to its inputs (the bars stay up, the lock waits for the key); the dungeons call it from their rooms' modules. Ours is the boss stages' way: nothing generated.
# THE KEY is the dungeon's: a boss key counts for the dungeon it is found in (inferred from the names, as the small key), so a boss lock outside those six areas has
# nothing to open it. NOT SEEN IN THE GAME.
BOSS_SET = "Logic/Module/DungeonSwitchShutterBossWithChainLockSet/DungeonSwitchShutterBossWithChainLockSet_15e6.logic.module.ain"
BOSS_LOCK_ID, BOSS_DOOR_ID, BOSS_BARS_ID = "ChainLockLocator_BossDoor_fabe", "ShutterLocator_BossDoor_362a", "ChainLockLocator_BossLattice_6223"
_BOSS_EVENTS = {"NomralEvent": "Common_Dungeon_OpenShutterMoveToPlusZ_Boss", "OpenChainEvent": "Common_Dungeon_OpenDoorChainLockMoveToPlusZ_Boss",
                "OpenChainShutterEvent": "Common_Dungeon_OpenDoorChainLockMoveToPlusZ_Boss", "ShutterEvent": "Common_Dungeon_OpenShutterMoveToPlusZ_Boss"}
_GANON_EVENTS = {"NomralEvent": "Common_Dungeon_OpenDoorChainLock_UnlockGanonBossRoomMoveTo0", "OpenChainEvent": "Common_Dungeon_OpenDoorChainLock_UnlockGanonBossRoomMoveTo0",
                 "OpenChainShutterEvent": "Common_Dungeon_OpenDoorChainLock_UnlockGanonBossRoomMoveTo0", "ShutterEvent": "Common_Dungeon_OpenShutterMoveToPlusZ_Boss"}
# door type -> (its lock, its bars, its opening scenes, where its camera point stands in the door's frame, its dungeon). Each from its dungeon's own boss door.
BOSS_DOORS = {
    "Obj_ForestTemple_SwitchShutter_A_04": ("Obj_DoorChainLock_A_02", "Obj_SwitchShutter_A_06", _BOSS_EVENTS, (0.0, 0.0, 2.0), "ForestTemple"),
    "Obj_FireTemple_SwitchShutter_A_02": ("Dm_Obj_DoorChainLock_A_01", "Obj_FireTemple_SwitchShutter_A_03", _BOSS_EVENTS, (0.0, 0.0, 2.0), "FireTemple"),
    "Obj_WaterTemple_SwitchShutter_A_04": ("Obj_DoorChainLock_A_02", "Obj_SwitchShutter_A_06", _BOSS_EVENTS, (0.0, 0.0, 2.0), "WaterTemple"),
    "Obj_ShadowTemple_SwitchShutter_A_01": ("Obj_DoorChainLock_A_02", "Obj_SwitchShutter_A_06", _BOSS_EVENTS, (0.0, 0.0, 2.0), "ShadowTemple"),
    "Obj_SpiritTemple_SwitchShutter_A_03": ("Obj_DoorChainLock_A_02", "Obj_SwitchShutter_A_06", _BOSS_EVENTS, (0.0, 0.0, 2.0), "SpiritTemple"),
    "Obj_InsideGanonCastle_SwitchShutter_A_03": ("Obj_DoorChainLock_A_02", "Obj_SwitchShutter_A_06", _GANON_EVENTS, (0.063, 0.0, 4.3), "InsideGanonCastle"),
}
BOSS_KEY_AREAS = tuple(v[4] for v in BOSS_DOORS.values())
BOSS_BARS_AT = (0.0, 0.0, 0.35)
BOSS_STATE = "boss_lock"
BOSS_WIRED = "This boss door has a wire that bars or unbars it, so its boss lock was left off: a door is barred by wires or locked for the Boss Key, not both."
BOSS_NO_KEY = ("This boss door is locked for the Boss Key, but this area is not one of the dungeons with a boss key: the game counts a boss key only for the dungeon it "
               "is found in, so nothing here can open it. Build the level in a temple or Ganon's Castle, or untick Boss lock.")
BOSS_NOTE = ("This boss door has the big chain lock that the Boss Key opens. Its bars and camera point come with it, as the game places them. Not seen in the game.")


def is_boss_door(t):
    return str(t) in BOSS_DOORS


def boss_doors(b, lay, touched, made, warn):
    """the boss doors whose Boss lock is on (the default; the editor's own setting `boss_lock`, oot/options.py): each gets the game's boss chain-lock set. (log lines)"""
    from . import doorset, multi
    from .logic_general import _in_group
    out = []
    for h in list(touched):
        w, door = lay.find(h)
        if door is None or str(door["Gyaml"]) not in BOSS_DOORS or multi.state(b, lay, h, BOSS_STATE, "on") == "off": continue
        if multi.state(b, lay, h, "starts", "unlocked") == "locked": continue      # (Barred: the card takes the lock off; a level saved before the lock was there keeps its bars)
        if _in_group(lay, h):
            warn.append(W("warning", "boss-door-wired", BOSS_WIRED, set=lay.id, hash=h))
            continue
        if "Static" not in lay.root: raise ChangeError(f"boss lock: {lay.id} has no Static layout to put the group in")
        lock_t, bars_t, events, cam_at, home = BOSS_DOORS[str(door["Gyaml"])]
        cid = f"bossdoor{h:x}"
        q0 = [float(v) for v in door["Translate"]]
        rd = doorset._mat(door.get("Rotate"))
        parts = []
        for key, typ, at, turn, name in (("lock", lock_t, (0.0, 0.0, 0.0), [math.pi, 0.0, math.pi], None), ("bars", bars_t, BOSS_BARS_AT, [0.0, 0.0, 0.0], None),
                                         ("camera", "DestinationAnchor", cam_at, [0.0, 0.0, 0.0], "CameraPlusZ")):
            off = doorset._vec(rd, list(at))
            r = [0.0 if abs(v) < 1e-6 else v for v in doorset._euler(doorset._mul(rd, doorset._mat(turn)))]
            add = {"op": "add", "type": typ, "translate": [q0[k] + off[k] for k in range(3)], "rotate": r, "file": "Static"}
            if name: add["name"] = name
            b._one(lay, add, f"{cid}#{key}", made, warn, touched)
            parts.append(parse_hash(made[f"{cid}#{key}"], made))
        w, door = lay.find(h)
        if w != "Static":      # (the game's sets are all in the fixed file)
            lay.root[w]["Actors"] = [x for x in lay.root[w]["Actors"] if x is not door]
            lay.root["Static"].setdefault("Actors", []).append(door)
        d = door.setdefault("Dynamic", {})
        for k, v in events.items(): d[k] = v
        links = door.setdefault("Links", [])
        for ph in parts: links.append({"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h), "Dst": byml.U64(ph)})
        touched.setdefault(h, "set")
        group = b.fresh_hash(lay, f"{cid}#group", made)
        made[f"{cid}#group"] = group
        refs = [{"Id": i, "Path": i, "Reference": byml.U64(x)} for i, x in ((BOSS_LOCK_ID, parts[0]), (BOSS_DOOR_ID, h), (BOSS_BARS_ID, parts[1]))]
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": BOSS_SET, "References": refs})
        if not hasattr(b, "door_sets"): b.door_sets = {}
        b.door_sets[(lay.id, h)] = list(parts)      # (doorset.finish: the helpers go in the door's room)
        if lay.id.split("/")[0] in BOSS_KEY_AREAS: warn.append(W("info", "boss-door", BOSS_NOTE, set=lay.id, hash=h))
        else: warn.append(W("warning", "boss-door-no-key", BOSS_NO_KEY, set=lay.id, hash=h))
        out.append(f"{door['Gyaml']} {hexh(h)} has its boss lock: the game's boss chain-lock set (lock {hexh(parts[0])}, bars {hexh(parts[1])}, group {hexh(group)})")
    return out

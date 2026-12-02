"""One When can set off many Thens; every thing that can change is wired the same way (MAKER 33, a design decision,
2026-11-13: simple functional pieces that work on most things). UNTESTED in the game (files only); a pen run in the game proves it (tasks/specs/ambush_room.md section 6).

The document is the same `trigger` change as ever: {"op": "trigger", "when": {"kind", "on": [...], "needs"?}, "then": {"kind", "target", "stays"?, "camera"?}}. New Thens:

    firewall_on   "Turns on"       a fire wall / pillar (Obj_FireWallPlane_A_*, Obj_FireWall_A_*) or a Fire Temple fire-wall segment (Obj_FireTemple_FireWallTrap_A_*,
                                   and every segment of a Fire Wall Row): `Logic_Create`
    firewall_off  "Turns off"      the same wall: `Logic_Delete`
    enemy_disappear "Disappears"   an enemy: `Logic_Delete`
    gate_close    "Closes"         a gate: its `Open` input follows the LATEST of its open and close sources (ainb_gen.lock_state, as a door; it was open AND NOT close)
    door_lock     "Locks"          a hinged door: `DoSendAttention` (Link can open it) follows its LATEST Lock or Unlock (ainb_gen.lock_state)
and the older enemy_appear, gate_open and door_unlock now join them. `then.camera: true` ("Show it with the camera") makes the moment play the game's own `FocusOnGimmick_Basic`
camera event through an `EventRequestActor` placed at the thing, and the thing follows the requester's `EventBool` (the camera arrives first).

THE MODULE. The old providers write one module and one AI group per trigger change. Here the trigger changes of a document are grouped into connected components (changes that share a
piece, as a When or as a Then); a component with two or more changes, or with a new Then or a camera, gets ONE module (`ainb_gen.make_multi_module`) and ONE AI group, built after all
the changes are applied: a thing's "on" and "off" sources therefore live in the module that owns it (a slot takes one driver per input and an actor sits in one group), and a When that sets
off many Things is one set of source elements feeding many slots. A component of one old-style change is built by the old provider as before (so existing projects build the same).
An enemy that a trigger creates and another counts as defeated is one slot (the game's own grotto module does the same). The latch (`OperateORFixInputTrueWithReset.module`) holds
"entered" / "cleared" inside the module: nothing is saved, so the room re-arms when the area reloads (the game keeps such state in saved flags a mod cannot add).

Lone fire walls (no trigger) get their module too: `control_fire`, "starts On" (created, burning) or "starts Off" (never created).
"""
import hashlib
import math

from . import byml, savedflags, signals, trigger
from .build import ChangeError, ClashError, W, hexh, mod_key, parse_hash

FIRE_PREFIXES = ("Obj_FireWallPlane_A_", "Obj_FireWall_A_", "Obj_FireTemple_FireWallTrap_A_")
# THE FIRE TEMPLE'S FIRE-WALL TRAP SEGMENT (Obj_FireTemple_FireWallTrap_A_01: the kit's Fire Wall Segment, and the Fire Wall Row of them, web/js/edit/firerow.js). [files] Each
# of the game's 40 (Fire Temple room 10) is in a group of its own, `Gimmick_FireTemple_FireWallTrap_*`: its slot ActorLogicBurnControlActor with `Burn` 0 and `ForceControl` 0
# (its own AI warns, then flares as Link comes near: FireWallTrapParam BurnSignDistance 7, BurnDistance 1.8), `Logic_Create` 1, and `Logic_Delete` <- the saved flag
# FireTemple_ClearFlameWllGimmick_01. The room's Stone Floor Switch sets that flag from its cutscene (FireTemple_Level_Room_10_Prefab_a5f8: the EventRequestActor's EventBool ->
# TriggerGameDataSetBoolTrue) and clears it when the switch goes off (OffState -> TriggerGameDataSetBoolFalse). So the game turns them off by deleting them, and the room's fire
# pillars with them. Here a segment is a fire wall like the others (Turns on / Turns off), built the segment's own way: `Logic_Delete` <- off, `Logic_Create` <- on (Starts Off:
# not there until a wire), `Burn` and `ForceControl` left 0 as the game's (ainb_gen "firetrap"): never forced to burn, so it stays a trap
FIRE_TRAP = "Obj_FireTemple_FireWallTrap_A_"
# SEAL BARS (a design decision, 2026-11-14): the game's
# `Obj_EnemyCounter_A_*`, a barrier of its own with two inputs (`ActorLogicEnemyCounter`: `Logic_Create` brings the bars up, `Finish` takes them away; 71 in 47 of
# the game's rooms, linked in the layout to the enemies of the room). Thens `seal_on` ("Appears") and `seal_off` ("Goes away"). Built by the signal layer only
# (oot/signals.py). NOT SEEN IN THE GAME: whether the bars block Link away from a door set, and whether they need the links to show.
SEAL_PREFIX = "Obj_EnemyCounter_A_"
SEAL_THENS = ("seal_on", "seal_off")
# THE FOCUS CUTSCENE'S CAMERA (a design decision, 2026-11-15). From the files:
# - `FocusOnGimmick_Basic` (FocusOnGimmick.bfevfl, entry Basic -> Basic_Focus) moves the camera with ONE event, `EventCamera.EventBasedOnLookAtCamera`: TargetActorName
#   `DestinationAnchor`, IdealDistance 5.0, ToleranceXZAngle 10, CameraCollisionMode 1. It only says WHAT to look at and from how far (5 m, along the way the player's camera
#   already looks); nothing in it reads the requester's place. So our requester "out at the camera's spot" did nothing, and with the anchor at the thing's middle the camera
#   stopped 5 m from that middle: inside anything wider than that, or pushed through it by its collision. The game only uses it on small things (its 5 placements).
# - Dodongo's Cavern places its camera exactly, the same way every time: the requester is linked to a DestinationAnchor NAMED as the camera's place and one named as what it
#   looks at, and the flow finds them by `Name` among the requester's links (the cavern has 10 anchors named `Point1`, one per requester). Entry
#   `DodongoCavern_Gimmick_SwitchShutter_Room12` (DodongoCavern_FocusOnGimmick.bfevfl; its own EventSetting row): Link turns to `Point1`, then
#   `EventMoveToTargetPosCamera` PosVectorSetType 3 on anchor `room12_campos01` with PosVector [0, 0, 0] (the camera ON that anchor), AtVectorSetType 4 on anchor `Point1` with
#   AtVector [0, 0, 0] (looking AT that anchor), 60 frames, FOV 50, collision mode 2; then the requester's bool, Link turns and looks, 45 frames, the puzzle jingle
#   (`EventTriggerSoundReadRiddle`, as Basic), 30 frames. Its row differs from Basic's only in the component list (`FlowchartEvent`, not `FlowchartWithIgnoreDissentPlay`).
# Ours plays that entry: the camera stands at CAM_POS_NAME and looks at CAM_AT_NAME (`_camera_actor`). NOT SEEN IN THE GAME.
CAMERA_EVENT = "DodongoCavern_Gimmick_SwitchShutter_Room12"      # (build.CAMERA_MOMENTS: not a story scene)
# THE WORLD KEEPS RUNNING DURING IT (a design decision, 2026-11-15): the CAMERA_EVENT row pauses every actor not in the
# event (its list `FlowchartEvent`: NonEventMemberSetting `AllPause`), so what the wire does waited for the shot to end. The requesters ask for CAMERA_ROW instead: the
# build's own copy of that row with the game's `NoPauseEvent` list (oot/camerarow.py, which writes it). Not seen in the game.
CAMERA_ROW = "ZMaker_FocusCamera"      # (build.CAMERA_MOMENTS too)
CAM_POS_NAME, CAM_AT_NAME = "room12_campos01", "Point1"
# A TRIGGER BOX THAT APPEARS LATER (a design decision, 2026-11-15): Then
# `box_on`, on a Trigger Box. The box is "there" only once its Appear wires are satisfied: its own signal is its hit AND that (oot/signals.py). The signal layer only.
# GOES AWAY (`box_off`, a design decision, 2026-11-25: anything can open it, as for every thing): the box is there until its Go away wires say otherwise;
# with both kinds of wire it follows the LATEST (ainb_gen.lock_state, as a door): its signal is its hit AND that state. Our own box, no slot of the game's
BOX_THENS = ("box_on", "box_off")
# A SILVER RUPEE GATE THAT APPEARS FROM A WIRE (a design decision, 2026-11-15: e.g. the gate appears once a Deku Baba is defeated). Then `rupeegate_on` ("Appears"). Read from the
# game: all 9 of its modules that run a gate drive the gate's `Start` from something (a box Link walks into, an AND, a latched OR), never a constant; the common prefab
# `Obj_SilverToken_Group_Prefab` has an `ExternalTrigger` input ORed into that latched `Start`. So the wire is the gate's `Start`, latched (once up it stays up). The build
# is oot/signals.py `rupee_gates` (the gate's own module, with its rupees); the signal layer only. Not seen in the game.
# GOES AWAY (`rupeegate_off`): the gate's own `Vanish`, as every gate of the game's goes once its rupees are in (`Vanish` <- its latched OR, Ice Cavern room 5 [files]):
# a wire ORed into it (ainb_gen "rupeegate": Vanish <- OR(the rupees' AllGet, off)). Gone for good, as the game's
RUPEE_THENS = ("rupeegate_on", "rupeegate_off")
# THINGS THAT FALL (a design decision, 2026-11-20): Thens `ladder_fall` (the Deku Tree's Falling Ladder) and `log_fall`
# (its Falling Log), oot/falls.py. No scene and Link is never moved; a Focus cutscene and a jingle are the user's own wires. The signal layer only. Not seen in the game.
FALL_THENS = ("ladder_fall", "log_fall")
# A LADDER THAT GOES BACK UP (`ladder_up`): the Off of a falling ladder. Its group moves on its saved flag both ways [program: the PlgGd update fn 0x407320 calls MoveTo
# with the flag's value every frame; MoveTo fn 0x3af35a0 glides from where the group is at MoveSpeed, either way], and the game clears its own groups' flags to send
# them back [files: Water Temple rooms 6 and 14, Jabu room 14, Fire Temple room 14, the Deku Tree's boss shutter]. Ours clears the ladder's flag: the latest of Fall
# and Go up winning (ainb_gen.follow_latest), kept in the save as the flag is. Not the Deku Tree's own ladder (its room's latch, gameslot NO_SIDE)
# A TORCH THAT LIGHTS (a design decision, 2026-11-20: the game itself lights a torch so in the Deku Tree's room E): Then `torch_light`. Read from the
# game (InsideTheDekuTree_Level_Room_E_Prefab_e259, element 35): the torch's slot `ActorLogicBurnControlActor` has `Burn` AND `ForceControl` driven from the one signal
# (a floor switch's scene, OR what the room already had). Ours: both from the wire's signal (oot/signals.py, oot/ainb_gen.py). The signal layer only. Not seen in the game.
# A TORCH THAT GOES OUT (`torch_out`): the game forces a fire out with `ForceControl` 1 and `Burn` 0 [files: Water Temple room 17's `Obj_CandleStick_A_02`, ForceControl a
# constant 1 and Burn from an AND; the Fire Temple's room 10 plane, Burn <- NOT its flag]. Ours: ForceControl <- light OR out, Burn <- light AND NOT out-in-force, the LATEST
# of the two winning (ainb_gen.lock_state, as a door); nothing wired: ForceControl 0, the torch is Link's to light. A torch Link lit is kept lit by its saved flag (the
# game's loop), and going out clears that flag. Not seen in the game
TORCH_THENS = ("torch_light", "torch_out")
ON_THENS = {"enemy_appear": "enemy", "firewall_on": "firewall", "gate_open": "shutter", "door_unlock": "door", "seal_on": "seal", "box_on": "box", "rupeegate_on": "rupeegate",
            "ladder_fall": "ladder", "log_fall": "log", "torch_light": "torch"}
# A LIFT THAT STOPS (`platform_stop`, a lift the game runs as an elevator, oot/lift.py TYPES): the game switches its lifts on by ANDing a flag into both of their inputs,
# `IsInPlayer` (Link in the shaft) and `IsTargetFloor` (Link in the call area) [files: Forest Temple room 11, Jabu room 1]; before that flag the lift sits at its
# home stop, nothing moving it. Stopped is that again: the wire ANDed out, the latest of Start and Stop winning (ainb_gen.lock_state, as a door), so it goes back
# to its home stop by its own motor and stays. A lift with only Stop wires runs from the load, as the game's lifts with no flag do (Forest Temple room 2, Ganon's
# Castle room 1). Not the Jabu-Jabu Cave Platform or Dodongo's lava pillar: their rooms set their flag once and never clear it (oot/logic_general.py
# platform_general, oot/dodongo.py). Not seen in the game
# A CHEST THAT DISAPPEARS (`chest_disappear`): the game takes a whole prefab away by its `PrefabAllDelete` input, driven from a saved flag in 59 of its calls [files];
# the chest-appear prefab we copy has it (ainb_gen.make_chest_module: our opened chest goes the same way). The wire is ORed into it. A chest with no Appear wire is
# made from the load through that same group, at once and with no scene (its `Clear`, as a chest whose scene is off: runs/logic load_chest_wait). Gone for the
# visit; with "Stays done" for good. Not its slot's `Logic_Delete`: const 0 in all 655 of the game's ActorLogicTreasureBox slots, never seen to act
OFF_THENS = {"ladder_up": "ladder", "chest_disappear": "chest", "platform_stop": "platform", "enemy_disappear": "enemy", "firewall_off": "firewall", "gate_close": "shutter", "door_lock": "door", "seal_off": "seal", "box_off": "box", "rupeegate_off": "rupeegate", "torch_out": "torch"}
NEW_THENS = ("firewall_on", "firewall_off", "enemy_disappear", "gate_close", "door_lock") + SEAL_THENS + BOX_THENS + RUPEE_THENS + FALL_THENS + ("ladder_up",) + TORCH_THENS
MULTI_THENS = tuple(ON_THENS) + tuple(OFF_THENS)
CAMERA_THENS = tuple(t for t in ON_THENS if t not in BOX_THENS) + ("firewall_off", "door_lock", "seal_off", "torch_out", "platform_start", "platform_stop", "ladder_up")      # (a lift: one the game runs as an elevator, oot/signals.py; the Jabu-Jabu platform's copied group has its own)      # (the Focus cutscene: also on a wall that goes out and on bars that drop, a design decision, 2026-11-14: e.g. when the last required enemy is defeated and the fire goes down)
# Seal bars that go away (`seal_off`) get a Focus cutscene too (a design decision, 2026-11-16). From the files: the game frames its own room-cleared
# moments, when its enemy counters (`Obj_EnemyCounter_A_*`) take their bars away, with an `EventRequestActor` linked to the counter (FlowchartEvent list): e.g.
# InsideGanonCastle_DefeatEnemy, ShadowTemple_03/04/07_EnemyAnnihilation_Clear, IceCavern_Room01_DefeatEnemy, WaterTempleRoom22Clear, BottomOfTheWell_08_Enemy_WipedOut,
# RoyalFamilyTomb_00_EnemyAnnihilation_Clear. Their flows are the shape of ours: the camera to a named anchor, the requester's bool, Link looks, the jingle. Not seen in the game
# Seal bars that come up (`seal_on`, e.g. from a Trigger Box that brings a Seal Fence up) get it too (a reported bug, 2026-11-17: only
# the going-away had it). The build makes the look the same way for what turns a piece on as for what turns it off (signals.py, the loop over both),
# so the bars' Appear takes it as an enemy's or a fire wall's does: the camera at the signal, the bars 2 seconds later. Not seen in the game
# Thens per kind of thing, in plain words (GET /api/triggers `things`, the kit's `reacts`)
THING_WORDS = {
    "enemy": {"on": ("enemy_appear", "Appears"), "off": ("enemy_disappear", "Disappears")},
    "firewall": {"on": ("firewall_on", "Turns on"), "off": ("firewall_off", "Turns off")},
    "shutter": {"on": ("gate_open", "Opens"), "off": ("gate_close", "Closes")},
    "door": {"on": ("door_unlock", "Unlocks"), "off": ("door_lock", "Locks")},
    "seal": {"on": ("seal_on", "Appears"), "off": ("seal_off", "Opens")},
    "box": {"on": ("box_on", "Appears"), "off": ("box_off", "Goes away")},
    "rupeegate": {"on": ("rupeegate_on", "Appears"), "off": ("rupeegate_off", "Goes away")},
    "chest": {"on": ("chest_appear", "Appears"), "off": ("chest_disappear", "Disappears")},
    "platform": {"on": ("platform_start", "Starts"), "off": ("platform_stop", "Stops")},
    "ladder": {"on": ("ladder_fall", "Falls"), "off": ("ladder_up", "Goes back up")},
    "log": {"on": ("log_fall", "Falls"), "off": None},
    "torch": {"on": ("torch_light", "Lights"), "off": ("torch_out", "Goes out")},
}
WHY_NOT = {
    ("log", "off"): "A log that has fallen is gone: it breaks as it falls.",
}
THEN_LABELS = {"ladder_up": "A ladder goes back up", "chest_disappear": "A chest disappears", "platform_stop": "A lift stops", "box_off": "A Trigger Box goes away", "rupeegate_off": "A Silver Rupee Gate goes away", "torch_out": "A torch goes out", "ladder_fall": "A ladder falls", "log_fall": "A log falls", "torch_light": "A torch lights", "rupeegate_on": "A Silver Rupee Gate appears", "box_on": "A Trigger Box appears", "seal_on": "Seal bars appear", "seal_off": "Seal bars open", "firewall_on": "A fire wall turns on", "firewall_off": "A fire wall turns off", "enemy_disappear": "An enemy disappears", "gate_close": "A gate closes", "door_lock": "A door locks"}
UNTESTED = ("multi-untested", "One module drives these things together: built from the game's own parts, but not yet seen working in the game")


def is_fire(typ): return str(typ).startswith(FIRE_PREFIXES)
def is_fire_trap(typ): return str(typ).startswith(FIRE_TRAP)


def _rows(b):
    """{anchor change id: [part change ids]} of the document's merged pieces (an add whose `editor.group` is another add's "@<id>": edit/index.js partSpecs), once a build"""
    idx = b.__dict__.get("_merged_rows")
    if idx is None:
        idx = {}
        for cid, c in (getattr(b, "change_index", None) or {}).items():
            g = (c.get("editor") or {}).get("group") if c.get("op") == "add" and isinstance(c.get("editor"), dict) else None
            if isinstance(g, str) and g.startswith("@") and g[1:] != cid: idx.setdefault(g[1:], []).append(cid)
        b._merged_rows = idx
    return idx


def fire_row(b, lay, h, made):
    """the other segments of a Fire Wall Row whose anchor is `h` (the kit's tr_fire_wall_row: one merged piece, the anchor and its parts, web/js/edit/firerow.js), as
    [(hash, file, actor)] in this layout, the anchor left out; [] for anything else (a lone segment, a row broken apart). The user places and wires the row as ONE thing,
    so a wire into it drives every segment: their slots follow the anchor's (ainb_gen "firetrap" `row`)"""
    a = lay.find(h)[1]
    if a is None or not is_fire_trap(a["Gyaml"]): return []
    out = []
    for aid, parts in _rows(b).items():
        if aid not in made or parse_hash(made[aid], made) != h: continue
        for pid in parts:
            if pid not in made: continue
            ph = parse_hash(made[pid], made)
            pw, pa = lay.find(ph)
            if pa is not None and is_fire_trap(pa["Gyaml"]): out.append((ph, pw, pa))
        break
    return out


def in_fire_row(b, lay, h, made):
    """True for a segment that is a part (not the anchor) of a Fire Wall Row in this layout: its anchor's module drives it"""
    for aid, parts in _rows(b).items():
        for pid in parts:
            if pid in made and parse_hash(made[pid], made) == h:
                a = lay.find(h)[1]
                return a is not None and is_fire_trap(a["Gyaml"])
    return False


GAME_TRAP_GROUP = "Gimmick_FireTemple_FireWallTrap"      # (the game's own group of one fire-wall segment: its 40 in Fire Temple room 10, FIRE_TRAP)


def game_trap(b, lay, h):
    """for one of the game's own fire-wall segments in its own one-segment group (FIRE_TRAP: `Logic_Delete` <- a saved flag, `Burn` and `ForceControl` 0, nothing else):
    (that group, the flag) -> a wire can take the segment over, the group going and the flag kept as one more Turn off (the room's floor switch still puts it out).
    None for any other piece or group (read from the group's own module file, once a module)"""
    import struct
    from . import ainb, ainb_edit as ed
    from .logic_general import _logic
    a = lay.find(h)[1]
    if a is None or not is_fire_trap(a["Gyaml"]): return None
    found = []
    for gw in ("Static", "Dynamic"):
        for g in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            if any("Reference" in r and r.get("Id") != "AiGroup" and int(r["Reference"]) == h for r in g.get("References", [])): found.append(g)
    if len(found) != 1: return None
    g = found[0]
    name = str(g.get("Logic", "")).rsplit("/", 1)[-1]
    if not name.startswith(GAME_TRAP_GROUP + "_") or [r for r in g.get("References", []) if r.get("Id") != "AiGroup"] != [r for r in g.get("References", []) if "Reference" in r and r.get("Id") != "AiGroup" and int(r["Reference"]) == h]: return None
    gh = int(g.get("Hash", 0))
    for gw in ("Static", "Dynamic"):      # (a group another group names (Id "AiGroup") is part of something bigger: left to the game)
        for g2 in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            if any(r.get("Id") == "AiGroup" and "Reference" in r and int(r["Reference"]) == gh for r in g2.get("References", [])): return None
    cache = b.__dict__.setdefault("_game_trap_flags", {})
    if name not in cache:
        cache[name] = None
        try:
            m = ainb.parse(open(__import__("os").path.join(_logic(b), name + "b"), "rb").read())
            sp = ed.decompose(m)
            names = [ed.element_name(m, x) for x in sp]
            if sorted(names) == ["ActorLogicBurnControlActor", "HoldGameDataGetBoolSimple"]:
                si, fi = names.index("ActorLogicBurnControlActor"), names.index("HoldGameDataGetBoolSimple")
                ok, flag = True, None
                for k in range(6):
                    for e in sp[si].ins[k]:
                        n = m.s(struct.unpack_from("<I", e, 0)[0]); src = struct.unpack_from("<h", e, 8 if k == 5 else 4)[0]
                        if n in ("Burn", "ForceControl") and (src != -1 or struct.unpack_from("<i", e, 12)[0] != 0): ok = False
                        if n == "Logic_Delete" and src != fi: ok = False
                for e in sp[fi].ins[3]:
                    if m.s(struct.unpack_from("<I", e, 0)[0]) == "GameDataNameBool": flag = m.s(struct.unpack_from("<I", e, 12)[0])
                if ok and flag: cache[name] = flag
        except (OSError, ainb.AinbError, ValueError, struct.error):
            cache[name] = None
    return (g, cache[name]) if cache[name] else None


def drop_group(lay, g):
    """take the game's group `g` out of its layout (a piece a wire has taken over: game_trap)"""
    for gw in ("Static", "Dynamic"):
        r = lay.root.get(gw)
        if r and "AiGroups" in r: r["AiGroups"] = [x for x in r["AiGroups"] if x is not g]


ROW_OWN = "This segment of a Fire Wall Row has wires of its own, so it follows them, not the row's."


def row_slots(b, lay, h, made, targets, used, by, pieces, refs, warn):
    """the slot ids of the other segments of the Fire Wall Row whose anchor is `h` (fire_row), for the anchor's module: each added to `pieces` / `refs` and marked in `used`
    (b.appears) for the change `by`. A segment wired on its own (a target here, or in a group already) keeps its own wires, and that is said"""
    from .logic_general import _in_group
    ids, own = [], set()
    for c in (getattr(b, "change_index", None) or {}).values():      # (a segment any wire of the document changes, in this setup or another one: its own)
        if c.get("op") == "trigger" and isinstance(c.get("then"), dict) and c["then"].get("target") is not None:
            try: own.add(parse_hash(c["then"]["target"], made))
            except ChangeError: pass
    for sh, sw, sa in fire_row(b, lay, h, made):
        if sh in targets or sh in own or _in_group(lay, sh) or (lay.id, "trigger", sh) in used:
            warn.append(W("info", "fire-row-own", ROW_OWN, set=lay.id, hash=sh))
            continue
        sid = f"Seg_{hexh(sh)[-6:]}"
        used[(lay.id, "trigger", sh)] = by
        pieces.append((sh, sw, sa)); refs.append((sid, sh)); ids.append(sid)
    return ids
def is_seal(typ): return str(typ).startswith(SEAL_PREFIX)


# SEAL BARS WITH NO ENEMY (a design decision, 2026-11-17 and 2026-11-25: the bars need not wait for enemies to be killed; anything
# can open them). The bars' own AI (`AI/Obj_EnemyCounter_A_01.root.ainb` in its actor pack) [files]: on Enter, an S32Selector on
# `QueryEnemyCounterDstActorCount` deletes the bars at once when the count is 0 (`OneShotGenericDeleteThisActor`, unless debug-made); each Update sets `EnemyRemain` and
# `AllDestroyed` from the count, and either `Finish` (the logic's: an Open wire) plays `EnemyCount_UpperEffect_Ed` and deletes them, or `ExecuteEnemyCounterControl`
# runs them on the count (its Enter starts them closing, rising, unless `IsSkipClose`, fn 0x269e2b0). [program] The count (fn 0x29ecd80) walks the bars' placement
# links and counts each one whose actor EXISTS (a Gibdo or ReDead in one state left out). So the holder must be a real actor: a DestinationAnchor never is (RSDB ActorInfo
# `IsNotTurnToActor` True, heap 0 [files]), and the bars linked to one deleted themselves on load (seen in the game 2026-11-25, experiments/logic_ingame.py
# seal_box_open). The holder is an `EventRequestActor` with no event: a real actor (no `IsNotTurnToActor`; the game has 4 with no `RequestEventName`, the adult
# Graveyard's), no model, no body, its AI run only in an event (`AI/EventRequestActor.event.root.ainb`), LOD NoJob; at the bars, with their radii (80 / 180 m), so
# the two are made and dropped together. The count stays 1 and only `Finish` (an Open wire) takes the bars away.
SEAL_HOLD_NAME = "SealHold"
SEAL_HOLD_TYPE = "EventRequestActor"


def seal_holder(b, lay, h, a, made, warn, touched):
    """the hidden actor that holds Seal Bars `a` (hash `h`) up when no enemy is linked to them (SEAL_HOLD_TYPE): added once at the bars, in the Static file, and linked
    as the game links an enemy (`Reference`). Its hash"""
    key = f"seal{h:x}#hold@{lay.id}"      # (per area set: the same bars stand in the Child and the Adult layouts, each held by its own anchor. A reported bug, Play, 2026-11-17: KeyError: None)
    if key not in made or lay.find(parse_hash(made[key], made))[1] is None:
        p = [float(v) for v in a.get("Translate") or (0.0, 0.0, 0.0)]
        b._one(lay, {"op": "add", "type": SEAL_HOLD_TYPE, "translate": p, "rotate": [0.0, 0.0, 0.0], "dynamic": {}, "file": "Static", "name": SEAL_HOLD_NAME}, key, made, warn, touched)
    hh = parse_hash(made[key], made)
    if hh not in {int(l.get("Dst", -1)) for l in a.get("Links", [])}:
        a.setdefault("Links", []).append({"Dst": byml.U64(hh), "Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h)})
    return hh


def thing_kind(typ):
    """'enemy' | 'firewall' | 'shutter' | 'door' | 'chest' | 'platform' | None: what kind of changeable thing a piece type is"""
    from . import logic_general
    t = str(typ)
    if t.startswith("Enemy_"): return "enemy"
    if is_fire(t): return "firewall"
    if is_seal(t): return "seal"
    if t == "Area": return "box"      # (a Trigger Box: it can be made to appear later, oot/signals.py)
    if signals.is_rupee_gate(t): return "rupeegate"      # (a Silver Rupee Gate: it can be made to appear later, oot/signals.py rupee_gates)
    if t in logic_general.GATES: return "shutter"
    if t in logic_general.DOORS: return "door"
    from . import doorset
    if doorset.is_door(t): return "door"      # (a sliding door of a door set: oot/doorset.py)
    if t.startswith("Obj_TBox_") and not t.startswith("Obj_TBoxPedestal"): return "chest"
    if t in (logic_general.LIFT, "Obj_DodongoCave_MoveFloor_A_02"): return "platform"      # (and Dodongo's lava pillar: oot/dodongo.py)
    from . import lift
    if lift.is_lift(t): return "platform"      # (the game's other lifts of its class ActorLogicElevatorLift_A_00: the Forest Temple's, Ganon's Castle's, the Fire Temple's. oot/lift.py)
    if logic_general.SOURCE_KIND.get(t) == "candle": return "torch"      # (a torch a wire can light: the ones a When can wait for, one slot class)
    from . import falls
    return falls.thing(t)      # (the Falling Ladder, the Falling Log: oot/falls.py)


def thens_of(kind):
    """[{kind, label, available, why?}] the Thens a thing of this kind can do (plain words): the same shape for every thing"""
    w = THING_WORDS.get(kind)
    if not w: return []
    out = [{"kind": w["on"][0], "label": w["on"][1], "available": True}]
    if w["off"]: out.append({"kind": w["off"][0], "label": w["off"][1], "available": True})
    else:
        pair = {"chest": ("Disappears", "chest_disappear"), "platform": ("Stops", "platform_stop"), "box": ("Goes away", "box_off"), "rupeegate": ("Goes away", "rupeegate_off"),
                "ladder": ("Goes back up", "ladder_up"), "log": ("Comes back", "log_back"), "torch": ("Goes out", "torch_out")}[kind]
        out.append({"kind": pair[1], "label": pair[0], "available": False, "why": WHY_NOT[(kind, "off")]})
    return out


CAMERA = {"label": "Show it with the camera", "explain": "A short camera moment looks at the thing as it happens, with the puzzle jingle. Turning it on puts a Camera object in front of the thing: move and turn it, and the camera stands there and looks that way.",
          "thens": list(CAMERA_THENS), "proven": "no",
          # (a chest that appears is the game's own chest group, copied whole with its scene: the camera always shows it, there is nothing to tick.
          # A design decision, 2026-11-14: there is no separate Focus tick for it)
          "own": ["chest_appear"], "ownExplain": "a chest that appears plays its own short scene: the camera shows it dropping in. Turn it off and the chest is simply there, with no scene (the game's own way, as when the room is loaded)."}
KIND_WORDS = {"enemy": "An enemy", "firewall": "A fire wall or pillar", "shutter": "A gate", "door": "A door", "chest": "A chest", "platform": "A platform", "seal": "Seal bars", "box": "A Trigger Box",
              "rupeegate": "A Silver Rupee Gate", "ladder": "A falling ladder", "log": "A falling log", "torch": "A torch"}


def then_entry(kind, label):
    """an entry of /api/triggers `then`: the kind and its label, the kind of thing it acts on, its short verb and whether it can show itself with the camera"""
    thing, verb = next(((k, v[1]) for k, w in THING_WORDS.items() for v in (w["on"], w["off"]) if v and v[0] == kind), (None, None))
    return {"kind": kind, "label": label, "thing": thing, "verb": verb, "camera": kind in CAMERA_THENS, "staysDone": kind in savedflags.COVERS and savedflags.enabled()}


def things():
    """/api/triggers `things`: for each kind of thing that can change, the Thens it lists (the same shape for all of them) and whether it can show itself with the camera"""
    return {k: {"label": KIND_WORDS[k], "thens": thens_of(k), "camera": {"available": any(t["kind"] in CAMERA_THENS and t["available"] for t in thens_of(k)),
                                                                  **({} if any(t["kind"] in CAMERA_THENS and t["available"] for t in thens_of(k)) else {"why": "The camera can look at a thing that appears, turns on or off, opens, locks or unlocks."})}}
            for k in THING_WORDS}


REMEMBER = {"available": False, "values": [{"value": "back", "label": "Comes back", "explain": "It is there again every time Link comes back to the area."},
                                            {"value": "done", "label": "Stays done", "explain": "Once it has happened it stays that way when Link comes back."}],
            "why": "This can't be kept between visits, so it comes back each time Link returns.", "label": "When Link comes back"}


def remember_of(p):
    """a piece's 'When Link comes back' choice (MAKER 33 point 6): the default follows the game (chests, Heart Pieces and tokens stay done; enemies, pots, grass and crates come back); not built yet"""
    t = str(p.get("type", ""))
    done = t.startswith("Obj_TBox_") or "HeartPiece" in t or "Token" in t or "SkulltulaGold" in t
    r = dict(REMEMBER, default="done" if done else "back")
    if thing_kind(t) in ("firewall", "shutter", "door") and savedflags.enabled():       # (a gate, door or fire wall that a wired When opens or lights: "Stays done" is the saved flag on that wire, proven in the game)
        r["available"] = True
        r["values"] = [dict(REMEMBER["values"][0], available=True), dict(REMEMBER["values"][1], available=True, needsWire=True,
                                                                         why="Set on the wire: it stays done once a When has opened or lit it.")]
        r.pop("why", None)
        return r
    if t.startswith("Enemy_"):       # (MAKER 34: on every enemy "comes back" works; "stays beaten" is the saved flag, not built)
        from . import remember
        r["available"] = True
        r["values"] = [dict(REMEMBER["values"][0], available=True, explain="It is there again every time Link comes back to the area."
                            + ("" if remember.actor_for(t) else " (An enemy you add always does; one the game placed keeps the game's own rule for this kind.)")),
                       dict(REMEMBER["values"][1], label="Stays gone", available=savedflags.enabled(), proven="game", explain="Once Link has beaten it, it is not there when he comes back (kept with a saved flag, for an enemy you add). Seen working in the game.",
                            **({} if savedflags.enabled() else {"why": REMEMBER["why"]}))]
        r.pop("why", None)
        r["gameActor"] = remember.actor_for(t)
    return r


def decorate(kit):
    """the kit with, on every piece that can change, `reacts` (the Thens it can do: [{kind, label, available, why?}]) and `thing`, and on every piece a When can wait for, `sets` (its When kind)"""
    from . import logic_general
    out = []
    for p in kit.get("pieces", []):
        t = p.get("type", "")
        k = thing_kind(t)
        extra = {}
        if k:
            extra["thing"] = k
            extra["reacts"] = thens_of(k)
        if logic_general.source_kind(t) or logic_general.door_source_kind(t): extra["sets"] = trigger.kind_of_piece(t)
        extra["remember"] = remember_of(p)
        if k: extra["slots"] = slots_of(k)
        if k == "ladder":      # (THE FALLING LADDER's landing ghost: how far by default (None: its own height, the size the editor draws), how fast, the limits; oot/falls.py)
            from . import falls
            extra["fall"] = {"drop": falls.DROPS.get(falls._base(t)), "speed": falls.SPEED, "drops": list(falls.DROP_RANGE), "speeds": list(falls.SPEED_RANGE)}
        if logic_general.source_kind(t): extra["staysDefault"] = "resets" if trigger.source_resets(t) else "solved"
        from . import lift
        if lift.is_lift(t): extra["lift"] = lift.kit_info()      # (ITS PATH: the game's defaults and the editor's limits, web/js/edit/lifts.js; oot/lift.py)
        out.append(dict(p, **extra) if extra else p)
    return dict(kit, pieces=out)


# ---------------------------------------------------------------------------------------------------------------- action slots (MAKER 36 rule 1)
# A target has one or two plain slots; a wire goes INTO a slot, and a second wire into the same slot JOINS it (Needs ALL / ANY), never a clash. "Off / Clear" beats "On / Trap".
SLOT_WORDS = {
    "firewall": [("on", "firewall_on", "Turn on when", "Turns on when"), ("off", "firewall_off", "Turn off when", "Turns off when")],
    "shutter": [("on", "gate_open", "Open when", "Opens when"), ("off", "gate_close", "Close while", "Closes while")],
    "door": [("on", "door_unlock", "Unlock when", "Unlocks when"), ("off", "door_lock", "Lock when", "Locks when")],
    "seal": [("on", "seal_on", "Appear when", "Appears when"), ("off", "seal_off", "Open when", "Opens when")],
    "box": [("on", "box_on", "Appear when", "Appears when"), ("off", "box_off", "Go away when", "Goes away when")],
    "rupeegate": [("on", "rupeegate_on", "Appear when", "Appears when"), ("off", "rupeegate_off", "Go away when", "Goes away when")],
    "enemy": [("on", "enemy_appear", "Appear when", "Appears when"), ("off", "enemy_disappear", "Vanish when", "Vanishes when")],
    "chest": [("on", "chest_appear", "Appear when", "Appears when"), ("off", "chest_disappear", "Disappear when", "Disappears when")],
    "platform": [("on", "platform_start", "Start when", "Starts when"), ("off", "platform_stop", "Stop when", "Stops when")],
    "ladder": [("on", "ladder_fall", "Fall when", "Falls when"), ("off", "ladder_up", "Go back up when", "Goes back up when")],
    "log": [("on", "log_fall", "Fall when", "Falls when")],
    "torch": [("on", "torch_light", "Light when", "Lights when"), ("off", "torch_out", "Go out when", "Goes out when")],
}
JOIN = {"values": [{"value": "all", "label": "ALL of them", "explain": "It happens when every wire into this slot is on."},
                   {"value": "any", "label": "ANY one", "explain": "It happens as soon as one wire into this slot is on."}],
        "default": "any", "defaultOffSlotFromEnemies": "all"}
FOLD_THENS = ("chest_appear", "platform_start")      # (built by the game's own chest and lift groups: two wires are folded into one group, `fold_build`)
JOINED = tuple(ON_THENS) + tuple(OFF_THENS) + FOLD_THENS      # (the Thens the multi builder takes: a second wire into one of these slots joins it)


def slot_needs(slot, ns):
    """how the wires into one slot join: 'all' | 'any'. The wire that says (then.needs) decides; else an Off slot that only enemies-defeated wires feed is ALL ('Turns off when ALL of Lizalfos 1, 2 are defeated'), else ANY"""
    for n in ns:
        if n["then"].get("needs"): return n["then"]["needs"]
    return "all" if slot == "off" and ns and all(n["when"]["kind"] == "enemies" for n in ns) else "any"


def slots_of(kind):
    """the slots of a kind of thing ('firewall' ...) for /api/triggers and the kit: [{slot, then, label, sentence, joins, joinsHow?, beats?, staysDone}]"""
    out = []
    for slot, then, label, sentence in SLOT_WORDS.get(kind, []):
        joins = then in JOINED
        e = {"slot": slot, "then": then, "label": label, "sentence": sentence, "joins": joins, "staysDone": then in savedflags.COVERS and savedflags.enabled(),
             "staysLabel": "Stays gone" if slot == "off" or then == "enemy_disappear" else "Stays done",
             "needs": {"default": "all" if slot == "off" else "any", "values": JOIN["values"], "note": "'all' by itself when only enemies-defeated wires feed an Off slot"} if joins else None}
        if slot == "off": e["beats"] = "on"
        out.append(e)
    return out


# ---------------------------------------------------------------------------------------------------------------- planning
def _tok(x):
    return str(x).strip().lower()


WHEN_PHRASE = {"switch": "a switch is pressed or hit", "torch": "a torch is lit", "enemies": "enemies are defeated", "chest": "a chest is opened", "near": "Link comes near"}
THING_WORD = {"enemy": "enemy", "gate": "gate", "door": "door", "chest": "chest", "platform": "platform", "firewall": "fire wall", "shutter": "gate"}


def describe(b, cid):
    """one change in plain words: {change, when, on, sentence} ("Appears when a switch is pressed or hit"); what it can of a change that is not a trigger"""
    c = (getattr(b, "change_index", None) or {}).get(str(cid)) or {}
    if c.get("op") == "condition": c = trigger.from_condition(c)
    if c.get("op") == "tune" and (c.get("values") or {}).get("near") is not None:
        return {"change": cid, "when": "near", "on": [], "sentence": "Appears when Link comes near"}
    if c.get("op") == "lock": return {"change": cid, "when": "key", "on": [], "sentence": "Unlocks with a key"}
    try:
        n = trigger.normalize(c)
    except ChangeError:
        return {"change": cid, "when": None, "on": [], "sentence": "Does something else already"}
    verb = then_entry(n["then"]["kind"], "")["verb"] or "Happens"
    w = n["when"]["kind"]
    s = f"{verb} when {WHEN_PHRASE.get(w, w)}"
    if n["when"].get("needs") == "any" and len(n["when"]["on"]) > 1: s += " (any one of them)"
    if n["then"].get("camera"): s += ", with the camera"
    return {"change": cid, "when": w, "on": list(n["when"]["on"]), "sentence": s}


def clash(b, new, old, what="object"):
    """the error for two changes that both want one piece to react: both said in plain words (`clash`), so the editor can offer to keep both, or either"""
    a, z = describe(b, old), describe(b, new)
    word = THING_WORD.get(what, what)
    plain = f"This {word} is set up two ways: \u201c{a['sentence']}\u201d and \u201c{z['sentence']}\u201d. Keep both, or keep one of them."
    return ClashError(f"trigger: this {word} is already set up by change {old}; change {new} sets it up again", [a, z], plain)


def analyse(changes):
    """(plan, near_defer): `plan` {change id: component key} for the trigger changes the multi builder takes (the others are built by their old providers as before); `near_defer` the
    ids of the `tune ... near` changes whose zone joins the enemy's other Whens (a wired `enemy_appear` for the same enemy)"""
    near = {}
    for c in changes:
        if c.get("op") == "tune" and isinstance(c.get("values"), dict) and c["values"].get("near") is not None and "hash" in c:
            near[(c.get("set"), _tok(c["hash"]))] = str(c.get("id"))
    p = plan(changes, near)
    joined = set()
    for c in changes:
        if c.get("op") == "trigger" and str(c.get("id")) in p and isinstance(c.get("then"), dict) and c["then"].get("kind") == "enemy_appear":
            tid = near.get((c.get("set"), _tok(c["then"].get("target"))))
            if tid: joined.add(tid)
    return p, joined


def load_targets(changes):
    """{(set, target token)} of the wires with no piece (Link enters the area, a talk, a flag: trigger.NO_PIECE) into a piece"""
    out = set()
    for c in changes:
        wk = (c.get("when") or {}).get("kind")
        if c.get("op") != "trigger" or wk not in trigger.NO_PIECE or (c.get("then") or {}).get("kind") not in trigger.no_piece_thens(wk): continue
        if (c.get("then") or {}).get("target") is not None: out.add((c.get("set"), _tok(c["then"]["target"])))
    return out


def plan(changes, near=None):
    """{change id: component key}: see `analyse`. `near`: {(set, target token): tune id} of the enemies with a near zone (their wired enemy_appear changes are always built here)"""
    near = near or {}
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    items, sig_ids = [], set()
    for c in changes:
        if c.get("op") != "trigger": continue
        try:
            n = trigger.normalize(c)
        except ChangeError:
            continue
        sound = n["then"]["kind"] in trigger.SOUND_THENS + trigger.EVENT_THENS + trigger.ORDER_THENS + (trigger.DOOR_CHANNEL,)      # (WR-11: a sound has no target piece; it joins the component of its first source. Teleport Link too: its Link Spot is driven by nothing. And an enemy's order: the enemy's own copy does it)
        if n["then"]["kind"] not in MULTI_THENS and not (n["then"]["kind"] in ("chest_appear", "platform_start") and signals.enabled(c)) and not (sound and signals.enabled(c)): continue      # (the layer builds a chest wire itself, lone or not)
        load = n["when"]["kind"] in trigger.NO_PIECE and n["then"]["kind"] in trigger.no_piece_thens(n["when"]["kind"]) and signals.enabled(c)      # (Link enters the area, a talk, a flag: no piece, the target alone)
        if not n["when"]["on"] and not load and not (n["then"]["kind"] == "enemy_appear" and (c.get("set"), _tok(n["then"]["target"])) in near): continue
        event = n["then"]["kind"] in trigger.EVENT_THENS + trigger.ORDER_THENS + (trigger.DOOR_CHANNEL,) and n["then"].get("target") is not None      # (Teleport Link: the wires into one Teleport Spot are one component, so "All of them" can join them: oot/signals.py 5b. An enemy's orders: the wires into one enemy)
        if load and sound:      # (a cutscene or Teleport Link with no piece: none of its own; a cutscene joins the no-piece wires into the pieces its shots show, whose timing it sets: oot/signals.py 1b)
            lt = load_targets(changes)      # (the shots' pieces AND a Focus node's: its Actions' pieces are under `acts`, timed by the shot as cutscene.leads says. Only looks joined
            #  before: a Focus on a load / talk / flag When left its Actions acting at once, the sweep of 2026-11-24)
            toks = [(c.get("set"), "\0loadcut/" + str(c.get("id")))] + [(c.get("set"), _tok(x)) for st in n["then"].get("steps") or () if "look" in st
                                                                        for x in [st["look"], *(st.get("acts") or ())] if (c.get("set"), _tok(x)) in lt]
            if event: toks.append((c.get("set"), _tok(n["then"]["target"])))
        else: toks = [(c.get("set"), _tok(n["when"]["on"][0] if sound and not event else n["then"]["target"]))] + [(c.get("set"), _tok(x)) for x in n["when"]["on"]]
        toks += [(c.get("set"), _tok(x)) for a in n["then"].get("also") or () for x in a["on"]]      # (a cutscene's more Triggers, the AND / OR node: their pieces join its component)
        for t in toks[1:]: parent[find(t)] = find(toks[0])
        find(toks[0])
        items.append((str(c.get("id")), toks[0], n))
        if signals.enabled(c): sig_ids.add(str(c.get("id")))
    multi_toks = {t_ for t_ in parent}      # (every piece a multi wire touches, as source or target)
    fold_wires = []
    taken = {cid for cid, _, _ in items}
    for c in changes:       # a chest or platform wired from a piece a multi group already uses: the game never puts an actor in two AI groups (0 of 13,709 memberships), so that chest or platform is driven from
        if c.get("op") != "trigger": continue      # THIS component through a saved flag (the game's own way between groups) and its other wires come along
        try:
            n = trigger.normalize(c)
        except ChangeError:
            continue
        if n["then"]["kind"] in FOLD_THENS and n["when"]["on"] and str(c.get("id")) not in taken: fold_wires.append((c, n, (c.get("set"), _tok(n["then"]["target"])), [(c.get("set"), _tok(x)) for x in n["when"]["on"]]))
    bridged = {tt for c, n, tt, st in fold_wires if any(s in multi_toks for s in st)}
    for c, n, tt, st in fold_wires:
        if tt not in bridged: continue
        for t in st[1:]: parent[find(t)] = find(st[0])
        find(st[0])
        items.append((str(c.get("id")), st[0], n))
    forced = {cid for cid, tok, n in items if tok in near and n["then"]["kind"] == "enemy_appear"}      # (an enemy with a near zone and a wired trigger: always built here, together)
    comps = {}
    for cid, tok, n in items: comps.setdefault(find(tok), []).append((cid, n))
    out = {}
    for key, lst in comps.items():
        if len(lst) >= 2 or any(cid in sig_ids for cid, _ in lst) or any(n["then"]["kind"] in NEW_THENS or n["then"].get("camera") or cid in forced or (n["then"].get("remember") == "done" and savedflags.enabled()) for cid, n in lst):
            for cid, _ in lst: out[cid] = key
    folds = {}
    for c in changes:       # (a chest or a platform that two or more wires lead to: they are folded into ONE group, the wires JOINING, MAKER 36 rule 1; a lone wire is built as before)
        if c.get("op") != "trigger": continue
        try:
            n = trigger.normalize(c)
        except ChangeError:
            continue
        if n["then"]["kind"] in FOLD_THENS and n["when"]["on"] and str(c.get("id")) not in out: folds.setdefault((c.get("set"), _tok(n["then"]["target"]), n["then"]["kind"]), []).append(str(c.get("id")))
    for key, ids in folds.items():
        if len(ids) >= 2:
            for i in ids: out[i] = ("fold",) + key
    return out


def fold_build(b, lay, lst, made, warn, touched):
    """two or more wires into one chest (or platform): ONE group; each wire is combined on its own (its Needs, its Stays), and the wires join by the slot's Needs (ALL / ANY, `then.needs`)"""
    from . import logic_general as lg
    ns = [(cid, trigger.normalize(c)) for c, cid in lst]
    thens = {n["then"]["kind"] for _, n in ns}
    if len(thens) != 1: raise ChangeError("trigger: wires into one chest or platform must all be the same Then")
    flat, groups = [], []
    for cid, n in ns:
        hs = []
        for x in n["when"]["on"]:
            h = parse_hash(x, made)
            a = lay.find(h)[1]
            if a is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to wait for")
            if trigger.kind_of_piece(a["Gyaml"]) != n["when"]["kind"]:
                warn.append(W("error", "trigger-kind", f"a {a['Gyaml']} is not a {n['when']['kind']} object: it does not fit its When", change=cid, set=lay.id))
                raise ChangeError("trigger: an object does not fit its When")
            hs.append(h)
            if h not in flat: flat.append(h)
        combine, latch = trigger.options_of(n)
        groups.append((hs, combine, latch))
    needs = slot_needs("on", [n for _, n in ns])
    trig = {"when": {"kind": ns[0][1]["when"]["kind"], "on": [hexh(h) for h in flat]}, "then": dict(ns[0][1]["then"]), "groups": groups, "join": "and" if needs == "all" else "or"}
    trig["then"].pop("needs", None)
    fn = lg.chest_general if trig["then"]["kind"] == "chest_appear" else lg.platform_general
    return fn(b, lay, trig, ns[0][0], made, warn, touched) + f" (folded: {len(ns)} wires join with {needs.upper()})"


def defer(b, lay, c, cid):
    """called by the builder for a `trigger` change: the log line when the change is built with its component (at the end), else None"""
    if cid not in getattr(b, "multi_plan", {}): return None
    b.multi_pending.append((lay, c, cid))
    return "built together with the other things it is linked with, at the end"


def state(b, lay, h, key, default):
    """the editor's own setting of a placed piece ('starts' of a fire wall, 'fires' of a trigger box): what a `tune` options change picked, else `default`"""
    return getattr(b, "piece_state", {}).get((lay.id, h), {}).get(key, default)


def hit_box_warnings(b, warn):
    """a warning per map with more Hit Boxes than oot/hitbox.py MANY (each watches for hits while loaded). Counted from the level's own `add` changes, not by
    looking over the map: the game places only one"""
    from . import hitbox
    n = {}
    for c in (getattr(b, "change_index", None) or {}).values():
        if c.get("op") == "add" and c.get("type") == hitbox.TYPE: n[c.get("set")] = n.get(c.get("set"), 0) + 1
    for s, k in n.items():
        msg = hitbox.too_many(k)
        if msg: warn.append(W("warning", "hit-box-many", msg, set=s))


def latched(b, lay, h, kind):
    """whether a source is kept on once it has fired: a Trigger Box set to fire once, and always a Hit Box (a hit is one moment: oot/hitbox.py) and a door
    Link has gone through (its opening is one moment: the Door opened Trigger, trigger.py DOOR)"""
    if kind in ("athit", "slidedoor", "doorpass"): return True
    return kind == "area" and state(b, lay, h, "fires", "once") != "every"


# ---------------------------------------------------------------------------------------------------------------- building
def _name(b, lay, key):
    return "MkMulti_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{key}".encode(), digest_size=4).hexdigest()


def stays_gone_enemies(b, layouts, made):
    """{(set id, hash)} of the editor-added enemies whose change says remember "done" ("When Link comes back: Stays gone"): an `add`, `tune` or `set` of an Enemy_ piece. Built here: the enemy's Dead is
    latched into a saved flag, and the flag (NOT) is what the enemy's Logic_Create reads, so a defeated enemy is not created again after leaving or a reboot. Not seen in the game."""
    out = set()
    for cid, c in (getattr(b, "change_index", None) or {}).items():
        if c.get("remember") != "done" or c.get("op") not in ("add", "tune", "set") or not savedflags.enabled(): continue
        try:
            area, name = b.set_id(c.get("set"))
            lay = layouts.get(f"{area}/{name}")
            h = parse_hash(made[str(c["id"])], made) if c["op"] == "add" else parse_hash(c.get("hash"), made)
        except Exception:
            continue
        a = lay.find(h)[1] if lay is not None else None
        if a is not None and str(a["Gyaml"]).startswith("Enemy_") and not lg_in_group(lay, h): out.add((lay.id, h))
    return out


def lg_in_group(lay, h):
    from . import logic_general
    return logic_general._in_group(lay, h)


def is_report(c):
    """does a trigger change wait for an enemy Trigger (oot/enemywhen.py), as its When or one of a cutscene's more Triggers?"""
    ws = [c.get("when")] + list((c.get("then") or {}).get("also") or []) if isinstance(c.get("then"), dict) else [c.get("when")]
    return any(isinstance(w, dict) and w.get("kind") in trigger.REPORT_KINDS for w in ws)


def is_door_when(c):
    """does a trigger change wait for a door Link goes through (trigger.DOOR), as its When or one of a cutscene's more Triggers?"""
    ws = [c.get("when")] + list((c.get("then") or {}).get("also") or []) if isinstance(c.get("then"), dict) else [c.get("when")]
    return any(isinstance(w, dict) and w.get("kind") == trigger.DOOR for w in ws)


def present(lay, lst, made, warn):
    """the wires of a component whose objects are all in the set; each other one refused on its own, in plain words, with its own change. Before (the sweep's S8),
    one missing object (deleted, or never added) raised out of the whole component: its good wires were dropped too, and the error named its first wire, not the bad one"""
    out = []
    for l, c, cid in lst:
        try:
            n = trigger.normalize(c)
            if n["then"].get("target") is not None:
                h = parse_hash(n["then"]["target"], made)
                if lay.find(h)[1] is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to change")
            for x in list(n["when"]["on"]) + [y for a in n["then"].get("also") or () for y in a["on"]]:
                h = parse_hash(x, made)
                if lay.find(h)[1] is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to wait for")
        except ChangeError as e:
            warn.append(W("error", "bad-change", str(e), change=cid, set=lay.id))
            continue
        out.append((l, c, cid))
    return out


def build_all(b, layouts, made, warn, log, touched):
    """after every change is applied: one module and one AI group per component of linked triggers"""
    b.stays_gone, b.stays_done = stays_gone_enemies(b, layouts, made), set()
    hit_box_warnings(b, warn)
    comps = {}
    for lay, c, cid in getattr(b, "multi_pending", []):
        comps.setdefault(b.multi_plan[cid], []).append((lay, c, cid))
    for key, lst in comps.items():
        lay = lst[0][0]
        try:
            if any(l is not lay for l, _, _ in lst): raise ChangeError("trigger: linked things must all be in one set")
            lst = present(lay, lst, made, warn)      # (a wire whose object is gone is refused alone; the rest of its component is built)
            if not lst: continue
            if isinstance(key, tuple) and key[0] == "fold":
                log.append(f"[{lst[0][2]}] {lay.id}: " + fold_build(b, lay, [(c, cid) for _, c, cid in lst], made, warn, touched.setdefault(lay.id, {})))
                continue
            if all(signals.enabled(c_) for _, c_, _ in lst):      # (the signal layer, ZMAKER_SIGNALS=1: one flag per source, one module per piece; a component it does not build yet goes the old way)
                try:
                    log.append(f"[{lst[0][2]}] {lay.id}: " + signals.build_component(b, lay, [(c, cid) for _, c, cid in lst], made, warn, touched.setdefault(lay.id, {}), _name(b, lay, sorted(cid for _, _, cid in lst)[0])))
                    continue
                except signals.Unsupported as e:
                    warn.append(W("info", "signal-layer-fallback", f"The newer wiring can't build {e}, so these wires were built the older way.", change=lst[0][2], set=lay.id))
            rep_ = [x for x in lst if is_report(x[1])]      # (an enemy Trigger: the signal layer only. The rest of the component is built the old way without it)
            for _, c_, cid_ in rep_: warn.append(W("error", "enemy-trigger-old", trigger.REPORT_OLD, change=cid_, set=lay.id))
            lst = [x for x in lst if not is_report(x[1])]
            for _, c_, cid_ in [x for x in lst if is_door_when(x[1])]: warn.append(W("error", "condition-source", trigger.DOOR_OLD, change=cid_, set=lay.id))      # (a door Trigger: the same)
            lst = [x for x in lst if not is_door_when(x[1])]
            gone_ = [x for x in lst if (x[1].get("then") or {}).get("kind") == "chest_disappear"]      # (a chest that disappears: its prefab's PrefabAllDelete, the signal layer's chest step only)
            for _, c_, cid_ in gone_: warn.append(W("error", "condition-source", "A chest that disappears is built by the signal layer only.", change=cid_, set=lay.id))
            lst = [x for x in lst if x not in gone_]
            if not lst: continue
            for _, c_, cid_ in lst:      # (the old way has no waits: the Logic graph's Wait node is built by the signal layer only)
                if isinstance(c_.get("then"), dict) and c_["then"].get("wait"): warn.append(W("warning", "wait-not-built", trigger.WAIT_OLD, change=cid_, set=lay.id))
            log.append(f"[{lst[0][2]}] {lay.id}: " + build_component(b, lay, [(c, cid) for _, c, cid in lst], made, warn, touched.setdefault(lay.id, {}), [], _name(b, lay, sorted(cid for _, _, cid in lst)[0])))
        except ClashError as e:
            warn.append(W("error", "trigger-clash", e.plain, change=lst[0][2], set=lay.id, clash=e.clash))
        except ChangeError as e:
            if not getattr(e, "said", False): warn.append(W("error", "bad-change", str(e), change=lst[0][2], set=lay.id))
    b.multi_pending = []
    for lid, h in sorted(b.stays_gone - b.stays_done):      # (a Stays-gone enemy no wire took: a small module of its own)
        lay = layouts[lid]
        w_, a_ = lay.find(h)
        if signals.enabled(): b.__dict__.setdefault("room_keep", {})[(lid, h)] = []      # (a lone Stays-gone enemy: its group is itself, so its room check stays on when it has a room key, as for the layer's enemies)
        try:
            log.append(f"{lid}: " + build_component(b, lay, [], made, warn, touched.setdefault(lid, {}), [(h, w_, a_)], _name(b, lay, "gone" + hexh(h))))
        except ChangeError as e:
            warn.append(W("error", "bad-change", str(e), set=lid, hash=h))
    for (lid, ts), (zid, tcid) in list(getattr(b, "near_zone", {}).items()):      # (a near zone no wired trigger took after all: it works alone, as it always did)
        if (lid, ts) in b.near_used: continue
        lay = layouts[lid]
        from . import logic_general
        try:
            log.append(f"[{tcid}] {lid}: " + logic_general.enemy_general(b, lay, {"when": {"kind": "near", "on": [hexh(zid)]}, "then": {"kind": "enemy_appear", "target": hexh(ts)}}, tcid, made, warn, touched.setdefault(lid, {})))
        except ClashError as e:
            warn.append(W("error", "trigger-clash", e.plain, change=tcid, set=lid, clash=e.clash))
        except ChangeError as e:
            warn.append(W("error", "bad-change", str(e), change=tcid, set=lid))


def control_fire(b, lay, touched, made, warn):
    """after all changes: every fire wall the document added that no trigger or group drives gets its own module (starts On: burning from the start; starts Off: never there). log lines"""
    from .logic_general import _in_group
    out = []
    for h, what in list(touched.items()):
        if what != "add": continue
        w, a = lay.find(h)
        if a is None or not is_fire(a["Gyaml"]) or "Static" not in lay.root or _in_group(lay, h): continue
        if is_fire_trap(a["Gyaml"]):      # (a segment burning from the start needs no module: the game's own AI runs it, a module would hold Logic_Create 1 and nothing else.
            # Starts Off: never there, its row with it. A part of a row goes with its anchor's module)
            if state(b, lay, h, "starts", "on") != "off" or in_fire_row(b, lay, h, made): continue
        out.append(f"{a['Gyaml']} {hexh(h)}: " + build_component(b, lay, [], dict(made), warn, touched, [(h, w, a)], _name(b, lay, f"fire{h:x}")))
    return out


def _plain(lay, h):
    """a piece in plain words for the save readout: its kit name when it has one, else its type tidied"""
    try:
        t = str(lay.find(h)[1]["Gyaml"])
    except Exception:
        return "An object"
    try:
        from . import kit as _kit
        for p in _kit.load()["pieces"]:
            if p.get("type") == t and p.get("name"): return str(p["name"])
    except Exception:
        pass
    return t.split("_", 1)[-1].replace("_", " ") if "_" in t else t


def _did(kind):
    return {"enemy_appear": "appeared", "enemy_disappear": "went away", "firewall_on": "turned on", "firewall_off": "turned off", "gate_open": "opened", "gate_close": "closed",
            "door_unlock": "unlocked", "door_lock": "locked", "seal_on": "appeared", "seal_off": "went away", "chest_appear": "appeared", "platform_start": "started",
            "ladder_fall": "fell", "ladder_up": "went back up", "log_fall": "fell", "torch_light": "lit", "torch_out": "went out", "box_off": "went away", "rupeegate_off": "went away", "platform_stop": "stopped", "chest_disappear": "disappeared"}.get(kind, "happened")


def _expr(n, ids, save=None, types=None):
    combine, latch = trigger.options_of(n, types)
    e = {"members": list(ids), "combine": combine, "latch": latch}
    if save:
        e["save"], e["latch"] = save, True
        mode = n["then"].get("savemode")
        if mode: e["save_mode"] = mode
    return e


def shared_piece_errors(b, lay):
    """the game puts an actor in ONE AI group (0 of its 13,709 group memberships is a second one): a piece that two of OUR groups (or ours and the level's) both name is refused at Play, never silently.
    Error `piece-in-two-groups`, with the piece and the two modules"""
    out, seen = [], {}
    for gw in ("Static", "Dynamic"):
        for ag in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            logic = str(ag.get("Logic", ""))
            mine = "/Mk" in logic
            for h in {int(r["Reference"]) for r in ag.get("References", []) or [] if "Reference" in r and r.get("Id") != "AiGroup"}:
                seen.setdefault(h, []).append((logic.rsplit("/", 1)[-1].split(".")[0], mine))
    for h, gs in seen.items():
        if len(gs) > 1 and any(m for _, m in gs):
            a = lay.find(h)[1]
            out.append(W("error", "piece-in-two-groups", f"This {a['Gyaml'] if a is not None else 'object'} is used by two separate setups ({', '.join(n for n, _ in gs)}): the game can only run an object from one. "
                         "Wire it once, or use a different object for the other setup.", set=lay.id, hash=h))
    return out


def note_wire(b, lay, cid, h, source_hashes):
    """remember a wire to enemy `h` (from the pieces `source_hashes`) for `other_room_warnings`, which looks at it once the build has decided each enemy's room check (Builder.place_in_rooms)"""
    if source_hashes: b.__dict__.setdefault("room_wires", []).append((lay.id, cid, h, list(source_hashes)))


def other_room_warnings(b, lay):
    """a wire across dungeon rooms: the game does it itself (110 of its 665 room-keyed groups span two or three rooms, 40 with an enemy), but an enemy checks its room (unless `IsDungeonRoomCheckDisable`,
    which the build sets where the room is not certain): it is only awake while Link is in it. The info line `wire-other-room`, once per enemy"""
    added = {h for h, what in (getattr(b, "touched_all", {}).get(lay.id) or {}).items() if what == "add"}
    donors = [(a["Translate"], int(a["Dynamic"]["DefaultDungeonRoomIndex"])) for _, a in lay.actors()
              if isinstance((a.get("Dynamic") or {}).get("DefaultDungeonRoomIndex"), int) and isinstance(a.get("Translate"), list) and int(a["Hash"]) not in added]

    def room(act):
        """the piece's own room index; one without (a Trigger Box: the game never gives an Area one) gets the room most of the five game pieces nearest to it are in, the same vote as Builder.place_in_rooms (an estimate)"""
        r = (act.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")
        if r is not None or len(donors) < 8 or not isinstance(act.get("Translate"), list): return r
        p = act["Translate"]
        near = sorted(donors, key=lambda d: sum((d[0][i] - p[i]) ** 2 for i in range(3)))[:5]
        votes = {}
        for _, rr in near: votes[rr] = votes.get(rr, 0) + 1
        return max(votes, key=votes.get)
    out, seen = [], set()
    for sid, cid, h, srcs in getattr(b, "room_wires", []):
        if sid != lay.id or h in seen: continue
        target = lay.find(h)[1]
        if target is None: continue
        rt = (target.get("Dynamic") or {}).get("DefaultDungeonRoomIndex")
        if rt is None or (target.get("Dynamic") or {}).get("IsDungeonRoomCheckDisable") is True or not str(target["Gyaml"]).startswith("Enemy_"): continue
        far = [a for a in (lay.find(x)[1] for x in srcs) if a is not None and room(a) is not None and int(room(a)) != int(rt)]
        others = sorted({int(room(a)) for a in far})
        if others:
            seen.add(h)
            estimated = any((a.get("Dynamic") or {}).get("DefaultDungeonRoomIndex") is None for a in far)      # (a source with no room key of its own: its room is the vote of its neighbours)
            out.append(W("info", "wire-other-room", f"This enemy is in room {int(rt)}, and the object that starts it is in room {', '.join(str(o) for o in others)}{' (worked out from the objects near it)' if estimated else ''}: an enemy only wakes while Link is in its own room.",
                         change=cid, set=lay.id, hash=h, estimated=estimated))
    return out


def build_component(b, lay, changes, made, warn, touched, lone, name):
    """one component: `changes` [(change, id)] of trigger changes (all in `lay`), `lone` [(hash, file, actor)] things with no trigger. -> the log line"""
    from . import brain, logic_general as lg
    from .ainb_gen import make_multi_module
    if "Static" not in lay.root: raise ChangeError(f"trigger: {lay.id} has no Static layout to put the group in")
    if any(trigger.normalize(c)["then"]["kind"] in SEAL_THENS for c, _ in changes):      # (this older builder has no seal bars: say so, never build them as something else)
        raise ChangeError("trigger: Seal Bars are built by the signal layer only, and this setup has a wire the layer does not build yet. Wire the bars from a switch, a Trigger Box, a torch, a chest or enemies")
    if any(trigger.normalize(c)["then"]["kind"] in RUPEE_THENS for c, _ in changes):      # (nor a Silver Rupee Gate that appears: the same)
        raise ChangeError("trigger: a Silver Rupee Gate that appears is built by the signal layer only, and this setup has a wire the layer does not build yet. Wire it from a switch, a Trigger Box, a torch, a chest or enemies")
    if any(trigger.normalize(c)["then"]["kind"] in FALL_THENS + TORCH_THENS for c, _ in changes):      # (nor a ladder or a log that falls, nor a torch that lights)
        raise ChangeError("trigger: a ladder or a log that falls, and a torch that lights, are built by the signal layer only, and this setup has a wire the layer does not build yet. Wire it from a switch, a Trigger Box, a torch, a chest or enemies")
    srcs, targets, joined = {}, {}, set()      # hash -> (hash, kind, file, actor) | target info; enemies whose near zone joined a trigger here
    off_flags = set()                           # the saved flags of Off slots that stay done: they veto every "on" of the component (a cleared ambush does not start again)
    saved_here = []                             # the saved flags this component uses (oot/savedflags.py; off unless ZMAKER_SAVED_FLAGS=1)
    gone = {}                                   # enemy hash -> how "defeated" is read when not by the Dead output: "alive" (was alive and is not any more) or "delay" (Dead through the game's delay node)
    notice = set()                              # enemies waited for until they SEE Link (their IsBattle output), not until they are defeated: Plan B for 'near' (experimental)
    for h, w, a in lone: targets[h] = {"h": h, "w": w, "a": a, "on": [], "off": [], "camera": None}
    bridged = {}                                # chest / platform hash -> [(change id, normalized wire, [source hashes])]: driven from this module through a saved flag each
    for c, cid in changes:
        n = trigger.normalize(c)
        t, tk = n["then"], n["then"]["kind"]
        if tk in trigger.SOUND_THENS + trigger.EVENT_THENS + trigger.ORDER_THENS + (trigger.DOOR_CHANNEL,):      # (this older builder has no sounds: a component the signal layer gave back is built without its jingle, and says so)
            warn.append(W("warning", "sound-old-path", "This setup was built the older way (the newer wiring can't build all of it), which has no sounds, cutscenes, teleports or enemy orders: the " + {"cutscene": "cutscene", trigger.TELEPORT: "teleport", **{k: "enemy's order" for k in trigger.ORDER_THENS}, trigger.DOOR_CHANNEL: "door's channel change"}.get(tk, "jingle") + " was left out.", change=cid, set=lay.id))
            continue
        ts = parse_hash(t["target"], made)
        tw, ta = lay.find(ts)
        if ta is None: raise ChangeError(f"trigger: no object {hexh(ts)} in {lay.id} to change")
        if tk in FOLD_THENS:
            if not savedflags.enabled(): raise ChangeError("trigger: a chest or platform that waits for an object another setup also uses needs saved flags (switched off)")
            hs = []
            for x in n["when"]["on"]:
                h = parse_hash(x, made)
                a = lay.find(h)[1]
                if a is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to wait for")
                if trigger.kind_of_piece(a["Gyaml"]) != n["when"]["kind"]:
                    warn.append(W("error", "trigger-kind", f"a {a['Gyaml']} is not a {n['when']['kind']} object: it does not fit its When", change=cid, set=lay.id, hash=ts))
                    hs = None
                    break
                hs.append(h)
                if n["when"].get("defeat") in ("alive", "delay"): gone[h] = n["when"]["defeat"]
            if hs: bridged.setdefault(ts, []).append((cid, n, hs))
            continue
        want = (ON_THENS.get(tk) or OFF_THENS.get(tk))
        have = thing_kind(ta["Gyaml"])
        if have != want:
            word = {"enemy": "an enemy", "firewall": "a fire wall or pillar", "shutter": "a gate", "door": "a door", "seal": "Seal Bars", "box": "a Trigger Box"}[want]
            warn.append(W("error", "condition-source", f"A {ta['Gyaml']} is not {word}: '{trigger.LABELS.get(tk) or THEN_LABELS.get(tk, tk)}' needs {word}.", change=cid, set=lay.id, hash=ts))
            continue
        if want == "box":      # (only the signal layer makes a Trigger Box that appears later: oot/signals.py)
            warn.append(W("error", "box-later-layer", "A Trigger Box that appears later could not be built with the rest of this encounter (the encounter fell back to the older wiring, which has no such box). Take the wire into the Trigger Box's Appear away, or tell the maker of the editor.", change=cid, set=lay.id, hash=ts))
            continue
        from . import doorset
        if have == "door" and doorset.is_door(ta["Gyaml"]):      # (a sliding door is run by its door set (oot/doorset.py), which this older builder does not make: only 'Unlocks when' is built for it, by the signal layer)
            say = "This sliding door's wire could not be built together with another wire in this level."
            warn.append(W("error", "door-set-wire", say, change=cid, set=lay.id, hash=ts))
            continue
        zone = b.near_zone.get((lay.id, ts)) if tk == "enemy_appear" else None       # (the enemy's own "comes near" zone is one more source of this trigger)
        if not n["when"]["on"] and not zone: continue
        ons = []
        for x in n["when"]["on"]:
            h = parse_hash(x, made)
            a = lay.find(h)[1]
            if a is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to wait for")
            if trigger.kind_of_piece(a["Gyaml"]) != n["when"]["kind"]:
                warn.append(W("error", "trigger-kind", f"a {a['Gyaml']} is not a {n['when']['kind']} object: '{trigger.LABELS[n['when']['kind']].lower()}'", change=cid, set=lay.id, hash=ts))
                ons = None
                break
            ons.append(h)
            if n["when"].get("notices"): notice.add(h)
            if n["when"].get("defeat") in ("alive", "delay"): gone[h] = n["when"]["defeat"]
        if ons is None: continue
        if zone and zone[0] not in ons:
            ons.append(zone[0])
            joined.add((lay.id, ts))
        if ts in ons: raise ChangeError("trigger: a thing can't wait for itself")
        row = targets.setdefault(ts, {"h": ts, "w": tw, "a": ta, "on": [], "off": [], "camera": None})
        row["on" if tk in ON_THENS else "off"].append((cid, n, ons))
        if t.get("camera") and tk in ON_THENS and not row["camera"]: row["camera"] = cid      # (this older builder has the camera on what comes on only; the signal layer has both)
    stays_here = {h_ for (lid_, h_) in getattr(b, "stays_gone", ()) if lid_ == lay.id}
    all_ons = {h_ for row_ in list(targets.values()) + [{"on": [(c_, n_, hs_) for ws in bridged.values() for c_, n_, hs_ in ws], "off": []}] for lst_ in (row_["on"], row_["off"]) for _, _, ons_ in lst_ for h_ in ons_}
    for h_ in stays_here:      # an enemy that stays gone is a TARGET of this module (its Create reads its own flag), also when it is only a source of the wires
        if h_ in all_ons or h_ in targets:
            if h_ not in targets:
                w_, a_ = lay.find(h_)
                targets[h_] = {"h": h_, "w": w_, "a": a_, "on": [], "off": [], "camera": None}
            b.stays_done.add((lay.id, h_))
    if not targets: return "nothing to build (the changes were refused)"
    # sources: every piece waited for (a source that is also a target in this component is ONE slot)
    for row in list(targets.values()) + [{"on": [(c_, n_, hs_) for ws in bridged.values() for c_, n_, hs_ in ws], "off": []}]:
        for lst in (row["on"], row["off"]):
            for _, _, ons in lst:
                for h in ons:
                    if h in srcs: continue
                    w, a = lay.find(h)
                    k = lg.source_kind(a["Gyaml"])
                    if k is None and lg.door_source_kind(a["Gyaml"]):      # (the Door opened Trigger: the signal layer's only, trigger.py DOOR)
                        warn.append(W("error", "condition-source", trigger.DOOR_OLD, change=row["on"][0][0] if row["on"] else None, set=lay.id, hash=h))
                        raise ChangeError(f"trigger: a {a['Gyaml']} can't be waited for here")
                    if k is None:
                        from .project import piece_name
                        warn.append(W("error", "condition-source", lg.NO_SOURCE.format(name=piece_name(a["Gyaml"])), change=row["on"][0][0] if row["on"] else None, set=lay.id, hash=h))
                        e_ = ChangeError(f"trigger: a {a['Gyaml']} can't be waited for")
                        e_.said = True      # (its error is above, in plain words: build_all adds no second one)
                        raise e_
                    if k == "enemy": k = "enemy@" + brain.logic_class(b.game, a["Gyaml"]) + ("!IsBattle" if h in notice else "!Gone" if gone.get(h) == "alive" else "!Delay" if gone.get(h) == "delay" else "")
                    srcs[h] = (h, k, w, a)
                    if h in notice and h in targets: raise ChangeError("trigger: an enemy that is also changed by a trigger can't be waited for until it sees Link")
    used = b.appears
    pieces, spec_s, spec_t, refs, info = [], [], [], [], []
    tid = {h: f"Target_{hexh(h)[-6:]}" for h in targets}
    sid = {h: (tid[h] if h in targets else f"Src{i:02d}_{hexh(h)[-6:]}") for i, h in enumerate(srcs)}
    exports, bridge_flags = [], {}              # the bridged chests / platforms: each of their wires is exported as a saved flag the chest's own group reads (oot/ainb_gen.make_multi_module `exports`)
    for ts_, ws_ in bridged.items():
        bridge_flags[ts_] = []
        for cid_, n_, hs_ in ws_:
            combine_, _ = trigger.options_of(n_, [str(srcs[h_][3]["Gyaml"]) for h_ in hs_])
            fl_ = savedflags.flag_name(savedflags.key(b), lay.id, f"bridge/{hexh(ts_)}/{cid_}", 0)
            savedflags.note(b, fl_, "bridge", f"bridge/{hexh(ts_)}/{cid_}", "%s: what it waits for has happened" % _plain(lay, ts_), lay, ts_)
            if fl_ not in getattr(b, "saved_flags", []):
                b.__dict__.setdefault("saved_flags", []).append(fl_)
                saved_here.append(fl_)
            exports.append({"members": [sid[h_] for h_ in hs_], "combine": combine_, "latch": True, "save": fl_})
            bridge_flags[ts_].append(fl_)
    for h, (_, k, w, a) in srcs.items():
        once = latched(b, lay, h, k)
        spec_s.append({"id": sid[h], "kind": k, "once": once, **({"as_target": tid[h]} if h in targets else {})})
        if h not in targets: pieces.append((h, w, a)); refs.append((sid[h], h))
    for h, row in targets.items():
        a, tk = row["a"], thing_kind(row["a"]["Gyaml"])
        if lg._in_group(lay, h):
            warn.append(W("error", "condition-source", "The level's own logic already controls this object, so it can't also wait for something. Use one from the object list.", change=(row["on"] + row["off"] or [(None,)])[0][0], set=lay.id, hash=h))
            continue
        if (lay.id, "trigger", h) in used:
            raise clash(b, (row["on"] + row["off"] or [(name,)])[0][0], used[(lay.id, "trigger", h)], "enemy" if tk == "enemy" else tk)
        used[(lay.id, "trigger", h)] = (row["on"] + row["off"] or [(name,)])[0][0]
        pieces.append((h, row["w"], a)); refs.append((tid[h], h))
        t = {"id": tid[h], "kind": tk if tk != "enemy" else "enemy@" + brain.logic_class(b.game, a["Gyaml"]), "on": [], "off": []}
        for key in ("on", "off"):
            for cid, n, ons in row[key]:
                save = None
                if key == "on" and n["then"].get("remember") == "done" and savedflags.enabled():       # ("cleared stays cleared": a saved Bool, oot/savedflags.py; off unless ZMAKER_SAVED_FLAGS=0)
                    # (named by WHAT it is: the piece it acts on, what it does there and what it waits for. It was named by its place in the build's list of flags,
                    # so adding or removing another wire renamed it and the save forgot it: found 2026-11-15 while testing how these are kept per save)
                    save = savedflags.flag_name(savedflags.key(b), lay.id, f"on/{hexh(h)}/{n['then'].get('kind')}/" + ",".join(sorted(hexh(x) for x in ons)), 0)
                    if save not in getattr(b, "saved_flags", []):
                        b.__dict__.setdefault("saved_flags", []).append(save)
                        saved_here.append(save)
                    savedflags.note(b, save, "stay", f"on/{hexh(h)}", "%s: %s, and stays so" % (_plain(lay, h), _did(n["then"].get("kind"))), lay, h)
                elif key == "off" and n["then"].get("remember") == "done" and savedflags.enabled():    # (an Off slot that stays done: "the ambush is cleared" survives leaving and a reboot. The flag is named by WHAT it waits for, so every wire that waits for the same pieces shares it)
                    save = savedflags.flag_name(savedflags.key(b), lay.id, "off/" + ",".join(sorted(hexh(x) for x in ons)), 0)
                    savedflags.note(b, save, "stay", "off/" + ",".join(sorted(hexh(x) for x in ons)), "%s: %s, and stays so" % (_plain(lay, h), _did(n["then"].get("kind"))), lay, h)
                    if save not in getattr(b, "saved_flags", []):
                        b.__dict__.setdefault("saved_flags", []).append(save)
                        saved_here.append(save)
                    off_flags.add(save)
                t[key].append(_expr(n, [sid[x] for x in ons], save, [str(lay.find(x)[1]["Gyaml"]) for x in ons]))
            t[key + "_needs"] = slot_needs(key, [n for _, n, _ in row[key]])
        t["lit"] = next((n["then"]["lit"] for _, n, _ in row["on"] if n["then"].get("lit")), None)       # (a fire wall turned on by Burn instead of by creating it)
        t["off_mode"] = next((n["then"]["mode"] for _, n, _ in row["off"] if n["then"].get("mode")), None)       # (a fire wall's Off: delete / burn / both, oot/ainb_gen.FIRE_OFF)
        if tk == "enemy" and t["on"]:
            from . import spawn
            style = spawn.apply_style(b, lay, h, a)      # (its own appear animation, MAKER 35)
            if style: t["drives"] = getattr(b, "extra_drives", {}).get((lay.id, h)); info.append(style)
        if tk == "firewall":
            starts = state(b, lay, h, "starts", "on")
            if starts == "on":
                if t["on"]:
                    warn.append(W("info", "firewall-starts-on", "This fire wall starts On, so 'turns on' changes nothing: set it to start Off if it should wait.", change=row["on"][0][0], set=lay.id, hash=h))
                    t["on"] = []
            elif not t["on"]: t["create"] = "never"
            if any(not e.get("latch", True) for e in t["on"]): t["on_resets"] = True      # (Resets: trigger.STAYS_KEPT, oot/ainb_gen.py "firetrap")
            if any(not e.get("latch", True) for e in t["off"]): t["off_resets"] = True
            if is_fire_trap(a["Gyaml"]):
                t["kind"] = "firetrap"
                t.pop("lit", None); t.pop("off_mode", None)
                t["row"] = row_slots(b, lay, h, made, targets, used, (row["on"] + row["off"] or [(name,)])[0][0], pieces, refs, warn)
        if t["kind"].startswith("enemy@") and not t["on"] and not t["off"] and not t.get("create"): t["create"] = "always"
        if h in stays_here and t["kind"].startswith("enemy@"):
            fl_ = savedflags.flag_name(savedflags.key(b), lay.id, f"gone/{hexh(h)}", 0)
            savedflags.note(b, fl_, "gone", f"gone/{hexh(h)}", "%s: beaten, and stays gone" % _plain(lay, h), lay, h)
            if fl_ not in getattr(b, "saved_flags", []):
                b.__dict__.setdefault("saved_flags", []).append(fl_)
                saved_here.append(fl_)
            t["stays_gone"] = fl_
        if tk == "door":
            for l in a.get("Links") or []:
                d = lay.find(int(l["Dst"]))[1]
                if d is not None and str(d["Gyaml"]).startswith("PushAirWall_DoorFront"):
                    t["wall"] = f"Wall_{hexh(int(l['Dst']))[-6:]}"
                    pieces.append((int(l["Dst"]),) + lay.find(int(l["Dst"])))
                    refs.append((t["wall"], int(l["Dst"])))
        if row["camera"]:
            ts = h
            cam_h = _camera_actor(b, lay, row["camera"], ts, a, made, warn, touched)
            t["camera"] = {"id": f"Cam_{hexh(ts)[-6:]}"}
            pieces.append((cam_h,) + lay.find(cam_h))
            refs.append((t["camera"]["id"], cam_h))
        spec_t.append(t)
        info.append(f"{a['Gyaml']} {hexh(h)}")
    if off_flags:
        for t in spec_t:
            for ex in t["on"]: ex["veto"] = sorted(off_flags)
    for h, row in targets.items():
        if row["on"] or row["off"]: note_wire(b, lay, (row["on"] + row["off"])[0][0], h, [x for lst in (row["on"], row["off"]) for _, _, ons in lst for x in ons])
    if not spec_t: return "nothing to build (the objects are driven by the level's own logic)"
    moved = lg._to_static(lay, pieces, touched)
    data, rel = make_multi_module(lg._logic(b), name, {"sources": spec_s, "targets": spec_t, "exports": exports})
    b.extra_files[rel] = (data, None, None)
    group = b.fresh_hash(lay, f"{name}#group", made)
    made[f"{name}#group"] = group
    lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (name, name),
                                                       "References": [{"Id": i, "Path": i, "Reference": byml.U64(h)} for i, h in refs]})
    b.near_used |= joined      # (only now: a component that failed leaves the near zone to work alone)
    for ts_, ws_ in bridged.items():      # the chests / platforms driven through the flags this module writes (their own group reads them: an actor is in one group only)
        needs_ = slot_needs("on", [n_ for _, n_, _ in ws_])
        trig_ = {"when": {"kind": ws_[0][1]["when"]["kind"], "on": []}, "then": dict(ws_[0][1]["then"]), "flags": bridge_flags[ts_],
                 "flag_groups": [([i_], "and", True) for i_ in range(len(bridge_flags[ts_]))], "join": "and" if needs_ == "all" else "or"}
        trig_["then"].pop("needs", None)
        fn_ = lg.chest_general if trig_["then"]["kind"] == "chest_appear" else lg.platform_general
        info.append(fn_(b, lay, trig_, ws_[0][0], made, warn, touched) + f" (driven by {len(ws_)} flag(s) this module writes)")
    cid0 = changes[0][1] if changes else name
    warn.append(W("info", UNTESTED[0], UNTESTED[1], change=cid0, set=lay.id))
    if saved_here:
        info.append("stays done through the saved flag(s) " + ", ".join(saved_here))        # (seen working in the game, game test batch 45: no warning)
    elif any(n["then"].get("remember") == "done" for c, _ in changes for n in [trigger.normalize(c)]):
        warn.append(W("info", "remember-not-built", "'Cleared stays cleared' is not built yet: nothing is saved between visits, so the group resets when the area loads again.", change=cid0, set=lay.id))
    if any(t.get("camera") for t in spec_t):
        warn.append(W("info", "camera-untested", "The camera moment plays the game's own 'focus on a gimmick' event at the thing: built from the game's parts, not yet seen working in the game", change=cid0, set=lay.id))
    return (f"{len(spec_t)} thing(s) driven by {len(spec_s)} source(s) in one module {name}, group {hexh(group)}: " + "; ".join(info)
            + (f"; moved to the Static layout: {', '.join(moved)}" if moved else ""))


_sizes = {}


def _size_of(typ):
    """a piece type's (width, height, depth) from the kit (its solid clone or its own-numbers copy counts as the type), else a guess of 2 x 2 x 2 m"""
    if not _sizes:
        from . import kit
        try:
            for p in kit.load()["pieces"]: _sizes.setdefault(p["type"], tuple(float(v) for v in p["size"]))
        except Exception:
            pass
        _sizes[""] = (2.0, 2.0, 2.0)
    t = str(typ)
    for cut in ("", "_MkS"):
        if cut and t.endswith(cut): t = t[:-len(cut)]
        if t in _sizes: return _sizes[t]
    t = t.split("_Mk")[0]
    return _sizes.get(t, _sizes[""])


def camera_spot(target, toward=None):
    """WHERE THE CAMERA STANDS for a Focus cutscene on `target` (a placed actor): ([x, y, z], yaw facing the target). It is where the event requester is put
    (`_camera_actor`: the requester is the camera's place, its `DestinationAnchor` what the camera looks at). A requester with no anchor only turns the camera toward the
    thing: seen in testing, 2026-11-14, the camera looked toward it but never moved over to it.
    Ours: out from the thing by 1.5 x its larger side (3 m at least, 12 at most), 1 m above its middle. A flat thing (a wall, a gate, a door) is seen from its face,
    on the side `toward` is ([x, y, z]: where what set it off stands, so where Link probably is); anything else from the direction of `toward`."""
    import math
    p = [float(v) for v in target["Translate"]]
    w, h, d = _size_of(target["Gyaml"])
    yaw = float((target.get("Rotate") or [0.0, 0.0, 0.0])[1])
    fx, fz = math.sin(yaw), math.cos(yaw)      # (the piece's own +z, in the world)
    dx, dz = ((float(toward[0]) - p[0], float(toward[2]) - p[2]) if toward else (fx, fz))
    far = math.hypot(dx, dz)
    if d < 0.5 * w or far < 0.5:      # (flat, or nothing to go by: its face, the side nearer `toward`)
        side = 1.0 if dx * fx + dz * fz >= 0 else -1.0
        ux, uz = side * fx, side * fz
    else:
        ux, uz = dx / far, dz / far
    out = min(12.0, max(3.0, 1.5 * max(w, h)))
    return [round(p[0] + ux * out, 3), round(p[1] + h * 0.5 + 1.0, 3), round(p[2] + uz * out, 3)], round(math.atan2(-ux, -uz), 4)


def camera_forward(rotate):
    """where a piece turned by `rotate` ([x, y, z] radians, the game's and the editor's order: Z then Y then X, three.js "ZYX") looks: its own +z in the world, a unit
    [x, y, z]. A Camera piece looks along it: y turns it round, a positive x tips it down (web/js/edit/camerapiece.js draws its cone the same way)."""
    import math
    a, bb, c = (float(v) for v in (list(rotate or []) + [0.0, 0.0, 0.0])[:3])
    return [math.cos(a) * math.sin(bb) * math.cos(c) + math.sin(a) * math.sin(c),
            math.cos(a) * math.sin(bb) * math.sin(c) - math.sin(a) * math.cos(c),
            math.cos(a) * math.cos(bb)]


def _as_int(x):
    return int(x, 16) if isinstance(x, str) else int(x)


def camera_piece(b, lay, ts, slot, made):
    """the CAMERA PIECE placed for the moment `slot` ("on", "off", or "open": a Silver Rupee Gate opening) of the thing `ts`: the editor's Camera piece is an added
    `DestinationAnchor` whose add change says what it films, `"camera": {"for": <the thing>, "slot": <the moment>}` (web/js/edit/camerapiece.js). (hash, actor) or None"""
    for c in (getattr(b, "change_index", None) or {}).values():
        cam = c.get("camera") if isinstance(c, dict) and c.get("op") == "add" else None
        if not isinstance(cam, dict) or str(cam.get("slot") or "on") != slot or str(c.get("id")) not in made: continue
        try:
            if parse_hash(cam.get("for"), made) != ts: continue
        except ChangeError:
            continue
        h = _as_int(made[str(c.get("id"))])
        a = lay.find(h)[1]
        if a is not None and str(a.get("Gyaml")) == "DestinationAnchor": return h, a
    return None


def camera_shot(target, toward=None, cam=None):
    """(where the camera stands, what it looks at) for a Focus cutscene on `target`: with a Camera piece (`cam`, its placed actor), on that piece, looking the way it
    is turned, at a point as far ahead as the thing's middle is (so Link turns to the thing when the piece faces it); with none, out at `camera_spot`, looking at the
    thing's middle"""
    import math
    p = [float(v) for v in target["Translate"]]
    mid = [p[0], round(p[1] + _size_of(target["Gyaml"])[1] * 0.5, 3), p[2]]      # (the thing's middle)
    if cam is None: return camera_spot(target, toward)[0], mid
    at = [float(v) for v in cam["Translate"]]
    f, far = camera_forward(cam.get("Rotate")), max(1.0, math.dist(at, mid))
    return at, [round(at[i] + f[i] * far, 3) for i in range(3)]


def _camera_actor(b, lay, cid, ts, target, made, warn, touched, toward=None, slot="on"):
    """the `EventRequestActor` that plays the camera moment (`CAMERA_EVENT`), linked as Dodongo's Cavern links its own: to a DestinationAnchor named CAM_POS_NAME where
    the camera stands, one named CAM_AT_NAME that it looks at, and the thing. Its hash. Where it stands: the Camera piece placed for this moment (`camera_piece`;
    a design decision, 2026-11-15: a camera object the user positions, the camera goes there and looks that way), else `camera_spot`.
    (Before: `FocusOnGimmick_Basic` with one anchor at the thing's middle, which only turns the camera 5 m from it: see CAMERA_EVENT.) Not seen in the game."""
    n0 = len(warn)
    piece = camera_piece(b, lay, ts, slot, made)
    stand, look = camera_shot(target, toward, piece[1] if piece else None)
    yaw = round(math.atan2(look[0] - stand[0], look[2] - stand[2]), 4) if (look[0], look[2]) != (stand[0], stand[2]) else 0.0
    if piece:
        piece[1]["Name"] = CAM_POS_NAME      # (the piece itself is the camera's anchor: the flow finds it by this name among the requester's links)
        made[f"{cid}#campos"] = piece[0]
    else:
        b._one(lay, {"op": "add", "type": "DestinationAnchor", "translate": stand, "rotate": [0.0, yaw, 0.0], "file": "Static", "name": CAM_POS_NAME}, f"{cid}#campos", made, warn, touched)
    b._one(lay, {"op": "add", "type": "DestinationAnchor", "translate": look, "rotate": [0.0, yaw, 0.0], "file": "Static", "name": CAM_AT_NAME}, f"{cid}#camspot", made, warn, touched)
    b.camera_row = True      # (build.py writes CAMERA_ROW into the event tables: oot/camerarow.py)
    from . import cutscene
    add = {"op": "add", "type": "EventRequestActor", "translate": cutscene.stand_at(b.game, look, toward), "rotate": [0.0, yaw, 0.0], "dynamic": {"RequestEventName": CAMERA_ROW},      # (by the thing, as Dodongo's; by what sets it off when the thing is out of its reach from there: cutscene.stand_at)
           "links": [{"to": made[f"{cid}#campos"], "name": "Reference"}, {"to": made[f"{cid}#camspot"], "name": "Reference"}, {"to": hexh(ts), "name": "Reference"}]}
    b._one(lay, add, f"{cid}#camera", made, warn, touched)
    warn[n0:] = [w for w in warn[n0:] if w.get("code") != "add-event"]      # (the camera event is the point: no "a story scene may play" warning for it)
    return made[f"{cid}#camera"]


# ---------------------------------------------------------------------------------------------------------------- wiring data for the UI
def wiring(doc):
    """{"things": {token: {"reactsTo": [...], "setsOff": [...]}}}: for the editor panel's "Reacts to" (When -> Then rows on a thing) and "Sets off" (the things a trigger drives), from the document's
    trigger changes alone; a token is a piece as the change names it ("@id" or a hash)"""
    things = {}

    def row(tok): return things.setdefault(str(tok), {"reactsTo": [], "setsOff": []})

    for c in (doc.get("changes") if isinstance(doc, dict) else None) or []:
        if not isinstance(c, dict) or c.get("op") != "trigger": continue
        try:
            n = trigger.normalize(c)
        except ChangeError:
            continue
        w, t = n["when"], n["then"]
        label = THEN_LABELS.get(t["kind"]) or trigger.LABELS.get(t["kind"], t["kind"])
        verb = next((v[1] for k in THING_WORDS.values() for v in (k["on"], k["off"]) if v and v[0] == t["kind"]), label)
        combine, latch = trigger.options_of(n)
        base = {"change": c.get("id"), "when": w["kind"], "whenLabel": trigger.LABELS.get(w["kind"], w["kind"]), "on": list(w["on"]), "then": t["kind"], "thenLabel": verb,
                "needs": "any" if combine == "or" else "all", "stays": "solved" if latch else "resets", "camera": bool(t.get("camera"))}
        if t["kind"] in trigger.SOUND_THENS:      # (WR-11: a sound has no target piece: it is listed on its sources only)
            for x in w["on"]: row(x)["setsOff"].append(dict(base, target=None, jingle=t.get("jingle", 0), stays="resets"))
            continue
        row(t["target"])["reactsTo"].append(dict(base, target=t["target"]))
        for x in w["on"]: row(x)["setsOff"].append(dict(base, target=t["target"]))
        slot = "on" if t["kind"] in ON_THENS or t["kind"] not in OFF_THENS else "off"
        s = row(t["target"]).setdefault("slots", {}).setdefault(slot, {"then": t["kind"], "wires": [], "_n": [], "needs": "any", "stays": "resets", "staysDone": False})
        s["wires"].append(c.get("id"))
        s["_n"].append(n)
        if t.get("remember") == "done": s["staysDone"] = True
    for r in things.values():       # (the slots the document wires: which wires joined each, how they join, whether it stays done)
        for slot, s in (r.get("slots") or {}).items():
            ns = s.pop("_n")
            s["needs"] = slot_needs(slot, ns)
            s["joined"] = len(ns) > 1
            s["stays"] = "solved" if all(trigger.options_of(n)[1] for n in ns) else "resets"
    return {"things": things}

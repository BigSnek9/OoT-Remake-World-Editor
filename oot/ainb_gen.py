"""New AINB logic modules, made from the game's own pieces (2026-11-12; tasks/STATUS_D.md "AINB").

`make_defeat_module(game, name, enemies, style)`: a module that makes a chest appear when ALL of the named enemy slots are
dead: one `ActorLogicSimpleEnemy` slot per enemy (its output `Dead`), an `OperateAND` over them (a single enemy is wired
straight), and the game's own nested appear module (the drop-in `Gimmick_TreasureBoxAppear_Fall_c6e5` of Spirit Temple room 7,
or the magic `Gimmick_TreasureBoxAppear_Magic_03_40d1` of Ganon's Castle room 8), with its `Clear` input held false and its
`EventRequestTrigger` fed by the AND. There is no saved flag (so no new GameData name is needed): the chest is gone again
when the area is reloaded and the enemies are back.

The layout side (the AiGroups entry that binds the actors to the slot names) is built by oot/appear.py's group copy: the
nested part keeps the template group's ids and path prefix, the enemy slots take the `Id` strings given here.
"""
import os
import re
import struct

from . import ainb, ainb_edit as ed
from .ainb import U32

SLOT_FROM = "Enemy_Scrub_Business_Set_01_d7f2.logic.module.ainb"          # element 0: ActorLogicSimpleEnemy, constants only
ACTOR_FROM = ("BossRushIntervalRoom_1413.logic.root.ainb", 0)             # ActorLogicSimpleActor, constants only
AND_FROM = ("GerudoTrainingGround_Level_Room_01_Prefab_dd8b.logic.module.ainb", 0)   # OperateAND with BoolMulti
STYLES = {
    "drop": ("SpiritTemple_Level_Room_07_Prefab_30f0.logic.module.ainb", "Gimmick_TreasureBoxAppear_Fall_c6e5"),
    "materialize": ("InsideGanonCastle_Level_Room_08_Prefab_2137.logic.module.ainb", "Gimmick_TreasureBoxAppear_Magic_03_40d1"),
}


def _read(game_logic, name):
    with open(os.path.join(game_logic, name), "rb") as f: return ainb.parse(f.read())


def import_spec(dst, src, spec):
    """a copy of `spec` (from module `src`) whose string offsets point into `dst`'s pool"""
    s = spec.copy()
    def m(off): return dst.add_string(src.s(off))
    if U32.unpack_from(s.head, 0)[0] & 0xffff == 0 or True:
        if struct.unpack_from("<H", s.head, 0)[0] == 0:
            U32.pack_into(s.head, 8, m(U32.unpack_from(s.head, 8)[0]))
    for k in range(6):
        for j, ent in enumerate(s.props[k]):
            e = bytearray(ent)
            U32.pack_into(e, 0, m(U32.unpack_from(e, 0)[0]))
            if k == 3: U32.pack_into(e, 8, m(U32.unpack_from(e, 8)[0]))
            if k == 5: U32.pack_into(e, 4, m(U32.unpack_from(e, 4)[0]))
            s.props[k][j] = bytes(e)
        for ent in s.ins[k]:
            U32.pack_into(ent, 0, m(U32.unpack_from(ent, 0)[0]))
            if k == 3: U32.pack_into(ent, 12, m(U32.unpack_from(ent, 12)[0]))
            if k == 5: U32.pack_into(ent, 4, m(U32.unpack_from(ent, 4)[0]))
        for ent in s.outs[k]:
            v = U32.unpack_from(ent, 0)[0]
            U32.pack_into(ent, 0, (v & 0x80000000) | m(v & 0x7fffffff))
            if k == 5: U32.pack_into(ent, 4, m(U32.unpack_from(ent, 4)[0]))
    for t in (0, 4, 5):
        s.plugs[t] = [pl[:4] + U32.pack(m(U32.unpack_from(pl, 4)[0])) + pl[8:] for pl in s.plugs[t]]
    return s


def make_defeat_module(game_logic, name, enemies, style="drop", slot="enemy", keep=True, template=None):
    """-> (module bytes, file name 'Logic/<name>.logic.module.ainb' relative path)
    keep=True (default, the only shape seen to survive in game): every element of the template module stays (the saved-flag
    chain and the force-control actor of the switch) and only the nested module's EventRequestTrigger is rewired to the new
    AND; keep=False builds the reduced module (slots, AND, nested only), which crashed the game as soon as the nested module
    fired (tasks/STATUS_D.md "AINB").
    game_logic: the folder holding the game's Logic files (romfs\\Logic); enemies: slot ids (strings, unique)"""
    if style not in STYLES: raise ainb.AinbError("style must be drop or materialize")
    if not enemies and slot != "const": raise ainb.AinbError("no enemies")
    tfile, nested_name = STYLES[style]
    if template: tfile = template          # the Logic file of the group the layout was copied from (e.g. "X.logic.module.ainb")
    new = _read(game_logic, tfile)
    tspecs = ed.decompose(new)
    nested = [s for s in tspecs if s.head[6] & 2]
    if len(nested) != 1: raise ainb.AinbError("template has no single nested module")
    nested = nested[0]
    sfile, sidx = ACTOR_FROM if slot == "actor" else (SLOT_FROM, 0)
    slot_src = _read(game_logic, sfile)
    slot_proto = ed.decompose(slot_src)[sidx]
    and_src = _read(game_logic, AND_FROM[0])
    and_proto = ed.decompose(and_src)[AND_FROM[1]]
    specs = []
    if keep:                       # keep every template element (flag chain, force-control actor); only the trigger is rewired
        specs = tspecs
        nested = next(x for x in specs if x.head[6] & 2)
    base = len(specs)
    for eid in (enemies if slot != "const" else []):
        s = import_spec(new, slot_src, slot_proto)
        ed.set_prop_string(new, s, "InstanceName", eid)
        specs.append(s)
    n = len(enemies)
    if slot == "const":
        src = out = None                  # test shape: no enemies, the trigger is a constant true
    elif n > 1:
        a = import_spec(new, and_src, and_proto)
        specs.append(a)
        ed.set_multi(new, specs, len(specs) - 1, "BoolMulti", [(base + i, "Dead") for i in range(n)])
        src, out = len(specs) - 1, "True"
    else:
        src, out = base, "Dead"
    if keep:
        last = specs.index(nested)
    else:
        nested.qrank = nested.mrank = None
        nested.plugs = [[] for _ in range(10)]
        specs.append(nested)
        last = len(specs) - 1
        ed.set_const(new, nested, "Clear", 0)
    if slot == "const": ed.set_const(new, nested, "EventRequestTrigger", 1); ed.refresh_links(new, specs, last)
    else: ed.connect(new, specs, last, "EventRequestTrigger", src, out)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)       # header offset 8: the file's own name
    data = new.build()
    return data, "Logic/%s.logic.module.ainb" % name


def describe(data):
    """a readable dump of a module (for checks): one line per element"""
    a = ainb.parse(data)
    lines = [a.s(a.words[1])]
    for i, e in enumerate(a.elements):
        lines.append("E%d %s q=%s multi=%d" % (i, a.s(e.name_off), a.qid[e.query_base:e.query_base + e.query_count], e.multi_count))
    return "\n".join(lines)


JABU_LIFT = "InsideJabuJabuBelly_Level_Room_01_Prefab_fc5c.logic.module.ainb"


def make_lift_down_module(game_logic, name):
    """A copy of the Jabu-Jabu room 1 module (the hit switch -> event -> saved flag LiftMoveDown chain) whose lift goes down as
    soon as the flag is set. In the game's module the lift's `IsTargetFloor` input is an AND of the flag and Link standing in the
    big area 26 m under the lift's start (and `IsInPlayer` the flag and a small area at the bottom): it only moves when Link is
    down there. Here `IsTargetFloor` is the flag itself (element 2 `Bool`), so the lift needs no Link below."""
    a = _read(game_logic, JABU_LIFT)
    specs = ed.decompose(a)
    lift = next(i for i, s in enumerate(specs) if ed.element_name(a, s) == "ActorLogicElevatorLift_A_00")
    flag = next(i for i, s in enumerate(specs) if ed.element_name(a, s) == "HoldGameDataGetBoolSimple"
                and a.s(U32.unpack_from(s.ins[3][0], 12)[0]) == "InsideJabuJabuBelly_Room01_LiftMoveDown")
    ed.connect(a, specs, lift, "IsTargetFloor", flag, "Bool")
    ed.compose(a, specs)
    a.words[1] = a.add_string("%s.logic.module" % name)
    return a.build(), "Logic/%s.logic.module.ainb" % name


# ---------------------------------------------------------------------------------------------------------------- general triggers
# Any source (a switch, a torch, enemies) -> any target (a gate, a chest, a platform): 2026-11-12, tasks/STATUS_D.md
# "ANY SWITCH OPENS ANYTHING". A source is a logic slot of the class the game uses for that actor type (taken from a game module,
# every input that had a source made a constant) and the output that says "on"; a target is a slot with the input that opens it.
SLOT_PROTOS = {
    # kind: (element class, module file, element index, {input: const override}, "on" output or "open" input)
    "hit": ("ActorLogicBootUpForceControlActor", "SpiritTemple_Level_Room_07_Prefab_30f0.logic.module.ainb", 3, {}, "OnState"),
    "floor": ("ActorLogicBootUpActorIsFirstOn", "ForestTemple_Level_Room_14_Prefab_f8c5.logic.module.ainb", 0, {}, "OnState"),
    "eye": ("ActorLogicBootUpActorIsFirstOnEventTrigger", "ForestTemple_Level_Room_11_Prefab_599e.logic.module.ainb", 0, {}, "OnState"),
    "candle": ("ActorLogicBurnControlActor", "ForestTemple_Level_Room_14_Prefab_f8c5.logic.module.ainb", 1, {"ForceControl": 0}, "Burning"),
    "enemy": ("ActorLogicSimpleEnemy", SLOT_FROM, 0, {}, "Dead"),
    # the Armos switch (Obj_Stepswitch_A_03_Amos; Spirit Temple room 23): a pressure plate, on only while something stands on it
    "stepon": ("ActorLogicStepSwitchSteppingOn", "SpiritTemple_Level_Room_23_Prefab_b55c.logic.module.ainb", 7, {}, "OnState"),
    "shutter": ("ActorLogicShutter", "ForestTemple_Level_Room_02_Prefab_f080.logic.module.ainb", 4, {}, "Open"),
    "gatedoor": ("ActorLogicGateDoor", "GerudoFortress_Common_c105.logic.module.ainb", 1, {}, "isOpen"),
    "onoff": ("ActorLogicOnOffActor", "WaterTemple_HookShotDragonStatue3_Prefab_8c53.logic.module.ainb", 0, {}, "IsOn"),
    # "Lock it" (MAKER 21): a chest that has been opened is a source (the game's treasure box slot, output OpenState); a dungeon door is
    # a target whose OpenKey input opens it (the door slot of the game's door-with-chain-lock module, every input that had a source made a
    # constant: no "press A" prompt, nothing opens it but our sources), with its PushAirWall_DoorFront slot wired as the game wires it
    # more switches (MAKER 21): each slot class the game uses for that actor, from the smallest module that has one; "on" = its output
    "hammer": ("ActorLogicBootUpForceControlIsFirstOn", "InsideGanonCastle_Level_Room_06_Prefab_b3f6.logic.module.ainb", 4, {}, "OnState"),
    "stepoff": ("ActorLogicBootUpAndForceTrunOffControlActor", "GerudoTrainingGround_Level_Room_06_Prefab_c7c0.logic.module.ainb", 3, {}, "OnState"),
    "jabustep": ("ActorLogicStepSwitchSteppingOn", "Gimmick_DodongoCavern_SwitchShutter_b14e.logic.module.ainb", 2, {}, "OnState"),
    "silvereye": ("ActorLogicEyeSwitchSilver", "ForestTemple_Level_Room_26_Prefab_2a87.logic.module.ainb", 17, {}, "OnState"),
    "solar": ("ActorLogicSolarSwitch", "SpiritTemple_Level_Room_32_Prefab_a8f7.logic.module.ainb", 2, {}, "isLightMax"),
    "chest": ("ActorLogicTreasureBox", "BottomOfTheWell_Level_Room_02_Prefab_1d0a.logic.module.ainb", 15, {}, "OpenState"),
    # A HINGED DUNGEON DOOR (Obj_ForestTemple_Door_A_01, Obj_FireTemple_Door_A_01: logic_general.DOORS) is locked the game's way, on `DoSendAttention`: on, Link can
    # open it. [files] the small-key set turns it on once a chain lock is Dead (DungeonDoorSingleWithChainLockSet_de9c: OR(chain Dead)), Fire Temple room 27 once its
    # hammer pillar breaks (DungeonDoorSingleSetLarge `DoorAttention` <- isDead), the plain set from its room (Shadow Temple: 1). `OpenKey` stays 0: in the game only a
    # chain lock drives it (a small key used: the door plays its `OpenChainEvent` and Link walks through), never an unlock. Its outputs `IsPlayingEvent` /
    # `IsFinishEvent`: Link is going through it / has. Not seen in the game
    "door": ("ActorLogicDungeonDoor", "DungeonDoorSingleWithChainLockSet_de9c.logic.module.ainb", 4, {}, "DoSendAttention"),
    "doorwall": ("ActorLogicPushAirWall_DoorFront", "DungeonDoorSingleWithChainLockSet_de9c.logic.module.ainb", 7, {}, ""),
    # A HINGED DOOR LINK GOES THROUGH (the Door opened Trigger, trigger.py DOOR): the same slot, Link can open it (`DoSendAttention` 1, as the game's plain door set
    # has it in the Shadow Temple), "on" while the door's opening plays (`IsPlayingEvent`: the output the game's rooms read off their doors, oot/doorset.py)
    "doorpass": ("ActorLogicDungeonDoor", "DungeonDoorSingleWithChainLockSet_de9c.logic.module.ainb", 4, {"DoSendAttention": 1}, "IsPlayingEvent"),
    # MAKER 24: an enemy that is created only when its sources are on (the slot's `Logic_Create` input; the proto has it constant true,
    # `Logic_Delete` constant false: the same slot the earlier constants-only enemies used to appear)
    "enemycreate": ("ActorLogicSimpleEnemy", SLOT_FROM, 0, {}, "Logic_Create"),
    # "Link comes near": an `Area` actor's slot; add_source adds the observer that says Link is inside it
    "area": ("ActorLogicAreaActor", "Enemy_Poe_Hyrule_PopupSet_Prefab_b4ac.logic.module.ainb", 1, {}, "IsHit"),
    # MAKER 33: a fire wall / pillar is the candle's slot class used as a target: created on `Logic_Create`, deleted on `Logic_Delete`, burning (`Burn` 1, `ForceControl` 0: the
    # Fire Temple's own pattern, tasks/specs/ambush_room.md section 1); and the game's event requester, whose `EventBool` says the camera moment has arrived
    "firewall": ("ActorLogicBurnControlActor", "ForestTemple_Level_Room_14_Prefab_f8c5.logic.module.ainb", 1, {"Burn": 1, "ForceControl": 0}, "Logic_Create"),
    # the Fire Temple's fire-wall trap segment (oot/multi.py FIRE_TRAP): the game's own slot of one of its 40, element 0 of its group's module, as it is (`Burn` 0, `ForceControl` 0:
    # its own AI flares it as Link comes near; `Logic_Create` 1), its `Logic_Delete` (the room's flag there) left to the wires
    "firetrap": ("ActorLogicBurnControlActor", "Gimmick_FireTemple_FireWallTrap_5a9c.logic.module.ainb", 0, {}, "Logic_Create"),
    "eventreq": ("ActorLogicEventRequestActor", "BottomOfTheWell_Level_Room_10_Prefab_e580.logic.module.ainb", 2, {}, "EventBool"),
    # seal bars (oot/multi.py SEAL_PREFIX): the game's enemy counter, from Ganon's Castle room 24 (the two Iron Knuckles). `Logic_Create` brings the bars up, `Finish` takes them
    # away; `MaxNum` 0, `Logic_Delete` 0 and `RespawnTrigger` 0 as in every one of the game's 71
    "seal": ("ActorLogicEnemyCounter", "InsideGanonCastle_Level_Room_24_Prefab_6066.logic.module.ainb", 22, {"Logic_Create": 1, "Finish": 0, "Logic_Delete": 0, "RespawnTrigger": 0}, "Logic_Create"),
    # THE SILVER RUPEE GATE (a design decision, 2026-11-14).
    # The game's `ActorLogicRupeeCounter`, from the Ice Cavern's room 5: `Start` brings the gate up (there: Link walks into a box), `TokenVisible` shows its rupees (there: 70 frames
    # after Start), `Vanish` takes the gate away (there: the end of the camera look that `AllGet` starts, or the room's saved "unlocked" flag). `Effect` 1 and `FirstTime` 1 as in the
    # game. Outputs: `AllGet` (every linked rupee collected), `FirstGet`, `RupeeRemain`. All 17 of the game's gates are driven this way. Not seen in the game on a gate of ours.
    "rupeegate": ("ActorLogicRupeeCounter", "IceCavern_Level_Room_05_Prefab_b7b3.logic.module.ainb", 18,
                  {"Effect": 1, "FirstTime": 1, "Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0, "Start": 1, "TokenVisible": 1, "Vanish": 0}, "Start"),
    # a gate's own silver rupee, as the game has each one: a plain member of the gate's module (the Ice Cavern's room 5, elements 6 to 10; in the two-gate room of the Gerudo
    # Training Ground each gate's five are members of that gate's own nested module). Seen in testing, 2026-11-14: two gates whose rupees were in NO module opened together
    "rupee": ("ActorLogicSimpleActor", "IceCavern_Level_Room_05_Prefab_b7b3.logic.module.ainb", 6, {"Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "Logic_Create"),
    # A LIFT THE GAME RUNS AS AN ELEVATOR (oot/lift.py): the Forest Temple room 2 lift's slot (the module's only element, every input a constant); `IsLightReverse` 0 as 7 of the
    # game's 8 (it turns its lamp's look round); "on" = `IsTargetFloor`, the game's switch input (Forest Temple room 11, Jabu room 1)
    "lift": ("ActorLogicElevatorLift_A_00", "ForestTemple_Level_Room_02_Prefab_a664.logic.module.ainb", 0,
             {"IsLightReverse": 0, "IsInPlayer": 0, "IsTargetFloor": 0, "IisForceWarp": 0, "Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "IsTargetFloor"),
    # a piece that breaks (a cracked wall or floor, a breakable rock: oot/breaks.py): the game's slot of every one it wires, from the Desert Colossus wall; "on" once breaking is over
    "bombed": ("ActorLogicDeathProcComplete", "Gimmick_Bomb_Destruction_02_71ee.logic.module.ainb", 7, {"Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "IsDeathProcedureComplete"),
    # the Hit Box (oot/hitbox.py): the game's one, at Hyrule Castle; "on" the moment an attack hits inside it (the build latches it)
    "athit": ("ActorLogicAtHitPerceiveArea", "HyruleCastle_Prefab_66df.logic.module.ainb", 1, {"Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "IsAtHit"),
    # THE FALLING LADDER (oot/falls.py): the Deku Tree's room C, its ladder (element 11, `IsOn`: the fall plays once) and the stopper beside it (element 7, `BootUp`)
    "ladder": ("ActorLogicOnOffActor", "InsideTheDekuTree_Level_Room_C_Prefab_efa7.logic.module.ainb", 11, {"Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "IsOn"),
    "stopper": ("ActorLogicBootUpControlActor", "InsideTheDekuTree_Level_Room_C_Prefab_efa7.logic.module.ainb", 7, {"Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "BootUp"),
    # A PLACEMENT GROUP'S MOVER (oot/movegroup.py; since 2026-11-23 every Falling Ladder): `ActorLogicGroundControlResidentMoveTo`, every input a constant in all 31 of the game's
    # uses (here the Bottom of the Well's room 1, element 2); the group moves on its saved flag, which the module writes (`move_flag`)
    "mover": ("ActorLogicGroundControlResidentMoveTo", "BottomOfTheWell_Level_Room_01_Prefab_c8ac.logic.module.ainb", 2,
              {"ForceWarp": 0, "Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "Logic_Create"),
    # THE FALLING LOG (oot/falls.py): the stub's class, the game's one use of it (the Shadow Temple's falling floor, element 16); `StartFallImmediate` drops it (by its name)
    "torch": ("ActorLogicBurnControlActor", "InsideTheDekuTree_Level_Room_E_Prefab_e259.logic.module.ainb", 35, {"Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0}, "Burning"),      # (a torch a wire lights: the Deku Tree's room E, Burn and ForceControl <- the signal)
    "fallfloor": ("ActorLogicFallFloor", "ShadowTemple_Level_Room_B1F_B_Prefab_e203.logic.module.ainb", 16,
                  {"BootUp": 0, "Logic_Create": 1, "Logic_Delete": 0, "RespawnTrigger": 0, "StartFallImmediate": 0}, "StartFallImmediate"),
}
RUPEE_GATE_OPENS_AFTER = 30      # (frames between the last rupee and the gate going when there is no camera look: its own `HoldGeneralDelayBool`)
# THE GATE'S MARKS (seen in testing, 2026-11-14: each rupee mark on the gate was missing until that rupee was collected). `TokenVisible` was a constant 1; the game never holds it on from
# the start: in the Ice Cavern it turns on 70 frames AFTER `Start` (a `HoldGeneralDelayBool`, Frame 70.0), which is when the gate's five marks show. So ours turns on the same
# 70 frames after the gate is alive (its own `Logic_Alive`), or after the wire that starts it. Not seen in the game.
RUPEE_GATE_MARKS_AFTER = 70
SOURCE_KINDS = ("hit", "floor", "eye", "candle", "enemy", "chest", "hammer", "stepoff", "jabustep", "silvereye", "solar", "stepon", "area", "bombed", "athit", "doorpass")
TARGET_KINDS = ("shutter", "gatedoor", "onoff", "door", "enemycreate")
OR_FROM = ("KokiriForest_Common_Level_All_01_6a0e.logic.module.ainb", 2)
INVERT_FROM = ("CrumblingGanonCastle_Prefab_235a.logic.module.ainb", 17)      # OperateInvertBool: Bool in, Bool out
BASE_FROM = "ForestTemple_Level_Room_02_Prefab_f080.logic.module.ainb"        # a module with no nested module: the empty frame


def _strip(a, s, consts=None):
    """every bool / s32 input with a source becomes a constant (0), then the overrides; no multi inputs, no links left"""
    for k in (0, 1):
        for ent in s.ins[k]:
            if struct.unpack_from("<h", ent, 4)[0] != -1:
                struct.pack_into("<h", ent, 4, -1); struct.pack_into("<h", ent, 6, 0)
                U32.pack_into(ent, 8, 0x01800000); U32.pack_into(ent, 12, 0)
    s.multi = []
    for name, v in (consts or {}).items():
        ed.set_const(a, s, name, v)
    s.q = []
    s.plugs[0] = []
    s.qrank = s.mrank = None


def slot(game_logic, new, kind, inst_id):
    """a fresh slot spec for `kind` (SLOT_PROTOS) in module `new`, its InstanceName = inst_id"""
    cls, fn, idx, consts, _ = SLOT_PROTOS[kind]
    src = _read(game_logic, fn)
    s = import_spec(new, src, ed.decompose(src)[idx])
    if ed.element_name(new, s) != cls: raise ainb.AinbError("proto of %s is %s" % (kind, ed.element_name(new, s)))
    _strip(new, s, consts)
    ed.set_prop_string(new, s, "InstanceName", inst_id)
    return s


AREA_FROM = "Enemy_Poe_Hyrule_PopupSet_Prefab_b4ac.logic.module.ainb"   # the game's "Link is in this area" pattern: element 1 the area slot, 2 the observer


def add_source(game_logic, new, specs, kind, inst_id):
    """append the element(s) of one source to `specs` -> (element index, its "on" output). Most are one slot; **"area" (Link is inside an `Area` actor) is two**, as in the
    game's own Poe pop-up module (`Enemy_Poe_Hyrule_PopupSet_Prefab`): an `ActorLogicAreaActor` slot (Layer Player) whose `SensorHitInfo` feeds a
    `HoldActorObserverBySensorHitInfo` watching 'Player', whose `IsHit` is on while Link is inside."""
    if kind == "load":      # (Link enters the area: on from the load, the game's always-on node; oot/trigger.py LOAD)
        return const_true(game_logic, new, specs)
    if kind.startswith("flag:"):    # (a saved flag another module of the same room writes: the game's own way between AI groups, an actor is in one group only)
        return flag_read(game_logic, new, specs, kind[5:])
    if kind.startswith("flagexp:"):      # (a story flag of the game's table: its own reader of those. A flag Trigger, oot/trigger.py FLAG)
        return flag_read_exp(game_logic, new, specs, kind[8:])
    if kind.startswith("check:"):      # (Link's state: the game's own nodes for his hearts, age, ammo ..., oot/checks.py; a check Trigger, oot/trigger.py CHECK)
        from . import checks
        return checks.read(game_logic, new, specs, kind[6:])
    if kind.startswith("not:"):      # (a flag Trigger turned round: on while the flag is NOT set, the game's OperateInvertBool on the reader)
        return invert(game_logic, new, specs, add_source(game_logic, new, specs, kind[4:], inst_id))
    if kind.startswith("enemy@"):   # (an enemy defeated, read from the enemy's OWN slot class (ActorLogicEnemyKeese ...), not a plain SimpleEnemy: oot/brain.py)
        from . import brain
        cls, _, out = kind.split("@", 1)[1].partition("!")      # ("enemy@Class!IsBattle": read another output than Dead, here "it sees Link": Plan B for 'near', experimental; "!Gone": was alive, is not)
        specs.append(class_slot(game_logic, new, cls, brain.CLASS_PROTOS[cls], inst_id, brain.DRIVES.get(cls, {})))
        if out == "Gone": return gone_of(game_logic, new, specs, len(specs) - 1)
        if out == "Delay": return delay_of(game_logic, new, specs, (len(specs) - 1, "Dead"))
        return len(specs) - 1, out or "Dead"
    specs.append(slot(game_logic, new, kind, inst_id))
    if kind != "area": return len(specs) - 1, SLOT_PROTOS[kind][4]
    src = _read(game_logic, AREA_FROM)
    obs = import_spec(new, src, ed.decompose(src)[2])
    if ed.element_name(new, obs) != "HoldActorObserverBySensorHitInfo": raise ainb.AinbError("proto of the area observer is %s" % ed.element_name(new, obs))
    obs.q, obs.multi = [], []
    obs.plugs[0] = []
    obs.qrank = obs.mrank = None
    specs.append(obs)
    ed.connect(new, specs, len(specs) - 1, "SensorHitInfoMulti", len(specs) - 2, "SensorHitInfo", 5, 5)
    return len(specs) - 1, "IsHit"


def add_sources(game_logic, new, specs, sources):
    """[(element, output)] of the sources [(kind, id)], appended to `specs`"""
    return [add_source(game_logic, new, specs, k, i) for k, i in sources]


def latch_of(game_logic, new, specs, member):
    """(element, output) that turns on when `member` (element, output) does and **stays on**: the game's own latch, `OperateORFixInputTrueWithReset.module` of the Poe pop-up module
    (Bool in, Reset in, True out), with its Reset held false. Used for "stays solved"."""
    src = _read(game_logic, AREA_FROM)
    s = import_spec(new, src, ed.decompose(src)[4])
    if ed.element_name(new, s) != "OperateORFixInputTrueWithReset.module": raise ainb.AinbError("proto of the latch is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "Bool", member[0], member[1])
    return len(specs) - 1, "True"


def reset_latch(game_logic, new, specs, set_, reset):
    """(element, output): the game's latch with BOTH inputs wired, as the Hyrule Field Poe's module resets its own (`Reset` <- an `OperateANDPulse`). [files] Inside
    `OperateORFixInputTrueWithReset.module`: True = Bool OR (True AND NOT Reset) (its elements 0-2). So it turns on in a frame `set_` is on, and off in a frame `reset`
    is on and `set_` is not: Set wins a tie (a caller that wants Reset to win ANDs its set with NOT reset)"""
    i, out = latch_of(game_logic, new, specs, set_)
    ed.connect(new, specs, i, "Reset", reset[0], reset[1])
    return i, out


# THE GAME'S PULSE: Fire Temple room 04 sets one of its fire flags and clears the other each time its switch turns on, and the other way round each time it turns off
# (elements 15-20: TriggerGameDataSetBoolTrue / False <- OperateAND [the stair flag, an `OperateORPulse`]; 25, 26: the pulses of NOT the switch and of the switch).
PULSE_FROM = ("FireTemple_Level_Room_04_Prefab_ddd1.logic.module.ainb", 26)


def pulse_of(game_logic, new, specs, member):
    """(element, output) on for ONE frame when `member` (element, output) turns on: the game's own `OperateORPulse` (PULSE_FROM). [program] its update (vtable 0x4b96188
    slot 40, fn 0x31eef70) keeps a state at +0x60: the input on in state 0 -> True on, state 1; at the end of that frame (the update's flag at +4) state 2, True off while
    the input stays on; the input off -> state 3, and state 0 again at the next frame's end. So True is on in the frame its input turns on and again only after the input
    has been off. `OperateANDPulse` (fn 0x31ec910) is the same over AND. Whether a fresh node starts in state 0 (a pulse at the load for an input on then) is not read:
    lock_state gives the same door either way"""
    src = _read(game_logic, PULSE_FROM[0])
    s = import_spec(new, src, ed.decompose(src)[PULSE_FROM[1]])
    if ed.element_name(new, s) != "OperateORPulse": raise ainb.AinbError("proto of the pulse is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "BoolMulti", member[0], member[1])      # (one input, a plain link: as the game's room 04 feeds its two)
    return len(specs) - 1, "True"


def lock_state(game_logic, new, specs, unlock, lock, unlock_parts=(), lock_parts=(), starts_locked=False, want="locked"):
    """A DOOR FOLLOWS ITS LATEST LOCK OR UNLOCK (a design decision, 2026-11-24: a door that stayed unlocked for good once unlocked was a limit, taken away). It was Unlock
    beats Lock, so lock, unlock, lock again left it open. -> (element, output) on while the door is locked (`want` "locked") or can be opened ("open"), or a constant 0 / 1.
    `unlock` / `lock`: the slot's whole signal (element, output), or None; `*_parts`: each wire's own signal (after its Wait), so a second wire into a slot that is already
    on still counts as a new Unlock / Lock.
      last  = "a Lock came last": the game's latch (reset_latch), Set <- a Lock's pulse AND NOT an Unlock's, Reset <- an Unlock's pulse (pulse_of, the game's room 04 way)
      starts locked (Barred):  locked = NOT unlock OR (lock AND last)
      starts unlocked (Open):  locked = lock AND (NOT unlock OR last)
    With one of the two on, it decides; with both on, the later one does, and an Unlock wins the same frame. At a load the latch is off and a Lock's pulse can't set it
    while an Unlock is on, so a door loads as it always did (the Unlock wins), never barred by a Lock (a Lock is never kept in the save: oot/signals.py). Files and program:
    not seen in the game"""
    def done(x):
        if isinstance(x, int): return x if want == "locked" else 1 - x
        return x if want == "locked" else invert(game_logic, new, specs, x)
    if lock is None:
        if unlock is None or not starts_locked: return done(1 if starts_locked else 0)      # (open: nothing locks it, so an Unlock changes nothing)
        return unlock if want == "open" else invert(game_logic, new, specs, unlock)
    if unlock is None:
        if starts_locked: return done(1)      # (barred, and nothing unlocks it: a Lock changes nothing)
        return lock if want == "locked" else invert(game_logic, new, specs, lock)

    def pulses(whole, parts):
        ms = [whole] + [p for p in dict.fromkeys(parts) if p != whole]
        return combiner(game_logic, new, specs, [pulse_of(game_logic, new, specs, m) for m in ms], "or")
    up, lp = pulses(unlock, unlock_parts), pulses(lock, lock_parts)
    last = reset_latch(game_logic, new, specs, combiner(game_logic, new, specs, [lp, invert(game_logic, new, specs, up)], "and"), up)
    free = invert(game_logic, new, specs, unlock)
    if starts_locked: locked = combiner(game_logic, new, specs, [free, combiner(game_logic, new, specs, [lock, last], "and")], "or")
    else: locked = combiner(game_logic, new, specs, [lock, combiner(game_logic, new, specs, [free, last], "or")], "and")
    return done(locked)


def follow_latest(game_logic, new, specs, on, off, on_parts=(), off_parts=(), name=None):
    """A SAVED FLAG THAT FOLLOWS THE LATEST OF TWO WIRES (a ladder that falls and goes back up: the group moves on its flag both ways, oot/multi.py "ladder_up").
    The flag is the memory: the game places the group where its saved flag points at a load [program: fn 0x3af3ad0] and moves it there every frame after
    [program: fn 0x407320], so nothing of the wires is kept in the save. `on` / `off`: the slot's whole signal (element, output) or None; `*_parts`: each wire's own
    signal, so a second wire into a slot that is already on still counts as a new Fall / Go up (pulse_of, as lock_state).
      set   <- (on AND NOT off) OR (a new On AND NOT a new Off)
      clear <- (off AND NOT on) OR a new Off
    The two never write at once: a new On means On is on, and a new Off means Off is on. With one of the two on it decides (a Fall from Link entering the area falls at
    each entry); with both on, the later one has; a Go up wins the same frame. At a load the flag stands as it was saved unless one side alone is on then (or both, if
    the game's pulse fires at a load: not read, pulse_of; a Go up then). The writers are the game's own (flag_write, flag_clear), as Jabu room 14's two step
    switches set and clear its water's flags [files]. Not seen in the game"""
    def pulses(whole, parts):
        ms = [whole] + [p for p in dict.fromkeys(parts) if p != whole]
        return combiner(game_logic, new, specs, [pulse_of(game_logic, new, specs, m) for m in ms], "or")
    if on is None:
        if off is not None: flag_clear(game_logic, new, specs, off, name)
        return
    if off is None:
        flag_write(game_logic, new, specs, on, name)
        return
    new_on, new_off = pulses(on, on_parts), pulses(off, off_parts)
    set_ = combiner(game_logic, new, specs, [combiner(game_logic, new, specs, [on, invert(game_logic, new, specs, off)], "and"),
                                             combiner(game_logic, new, specs, [new_on, invert(game_logic, new, specs, new_off)], "and")], "or")
    clear = combiner(game_logic, new, specs, [combiner(game_logic, new, specs, [off, invert(game_logic, new, specs, on)], "and"), new_off], "or")
    flag_write(game_logic, new, specs, set_, name)
    flag_clear(game_logic, new, specs, clear, name)


DELAY_FROM ="GerudoTrainingGround_Level_Room_07_Prefab_13f4.logic.module.ainb"      # the game's room where six fire walls go out after a fight: AND(Dead...) -> HoldGeneralDelayBool (300 frames) -> the cleared flag


def delay_of(game_logic, new, specs, member, frames=30):
    """(element, output) that turns on `frames` frames after `member` (element, output) does: the game's own `HoldGeneralDelayBool` as Gerudo Training Ground room 7 uses it between the enemies' Dead
    and its "cleared" flag (its Frame is 300 there). Game tests, batches 53-57: our straight latch of Dead never put the wall out for an enemy a trigger created later"""
    src = _read(game_logic, DELAY_FROM)
    sp = ed.decompose(src)
    s = import_spec(new, src, next(x for x in sp if ed.element_name(src, x) == "HoldGeneralDelayBool"))
    _strip(new, s, None)      # (DelayBoolValue stays the game's 1: delay the rising edge)
    j = ed.input_index(new, s, "Frame", 2)
    struct.pack_into("<I", s.ins[2][j], 12, struct.unpack("<I", struct.pack("<f", float(frames)))[0])
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "Bool", member[0], member[1])
    return len(specs) - 1, "Bool"


def gone_of(game_logic, new, specs, slot):
    """(element, output) that turns on once the enemy slot `slot` WAS alive (its Logic_Alive was on, latched) and is not any more: "defeated" read without the slot's Dead output, which the game tests saw
    not fire for an enemy a trigger created later (batches 53-57). Also on if the enemy is taken away some other way (deleted, far-deleted)"""
    seen = latch_of(game_logic, new, specs, (slot, "Logic_Alive"))
    now = invert(game_logic, new, specs, (slot, "Logic_Alive"))
    return combiner(game_logic, new, specs, [seen, now], "and")


def combiner(game_logic, new, specs, members, mode, latch=False):
    """(element, output) that is on when all (mode 'and') or any ('or') of members (element, output) are on; one member: itself"""
    if len(members) == 1: return latch_of(game_logic, new, specs, members[0]) if latch else members[0]
    fn, idx = (AND_FROM if mode == "and" else OR_FROM)
    src = _read(game_logic, fn)
    s = import_spec(new, src, ed.decompose(src)[idx])
    s.qrank = s.mrank = None
    specs.append(s)
    ed.set_multi(new, specs, len(specs) - 1, "BoolMulti", members)
    on = (len(specs) - 1, "True")
    return latch_of(game_logic, new, specs, on) if latch else on


FLAG_FROM = "FireTemple_Level_Room_02_Prefab_3004.logic.module.ainb"        # the game's own saved-flag pair: element 1 TriggerGameDataSetBoolTrue (IsDrive in), element 2 HoldGameDataGetBoolSimple (Bool out)


def flag_read(game_logic, new, specs, name):
    """(element, output) that is on once the game's saved Bool `name` is true (the game's own `HoldGameDataGetBoolSimple`: a constant GameDataArrayIndex -1, the string GameDataNameBool)"""
    src = _read(game_logic, FLAG_FROM)
    s = import_spec(new, src, ed.decompose(src)[2])
    if ed.element_name(new, s) != "HoldGameDataGetBoolSimple": raise ainb.AinbError("proto of the flag reader is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    ed.set_input_string(new, s, "GameDataNameBool", name)
    specs.append(s)
    return len(specs) - 1, "Bool"


FLAG_EXP_FROM = ("DeathMountainTrail_Adult_Prefab_a3cd.logic.module.ainb", 1)      # the game's own `HoldGameDataGetBoolExpSimple` on `SageOfFire_IsCompleted_Exp` (a story flag, a BoolExp: 173 of the game's readers are this node, one string input)


def flag_read_exp(game_logic, new, specs, name):
    """(element, output) that is on while the game's story flag `name` (a BoolExp of its table, worked out from other flags) is true: the game's own
    `HoldGameDataGetBoolExpSimple`, the string GameDataNameBoolExp (a flag Trigger on a story flag: oot/trigger.py FLAG). Not seen in the game"""
    src = _read(game_logic, FLAG_EXP_FROM[0])
    s = import_spec(new, src, ed.decompose(src)[FLAG_EXP_FROM[1]])
    if ed.element_name(new, s) != "HoldGameDataGetBoolExpSimple": raise ainb.AinbError("proto of the story flag reader is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    ed.set_input_string(new, s, "GameDataNameBoolExp", name)
    specs.append(s)
    return len(specs) - 1, "Bool"


def flag_write(game_logic, new, specs, member, name):
    """a `TriggerGameDataSetBoolTrue` whose IsDrive reads `member` (element, output): the saved Bool `name` becomes true when it does, and the game keeps it in the save"""
    src = _read(game_logic, FLAG_FROM)
    s = import_spec(new, src, ed.decompose(src)[1])
    if ed.element_name(new, s) != "TriggerGameDataSetBoolTrue": raise ainb.AinbError("proto of the flag writer is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    ed.set_input_string(new, s, "GameDataNameBool", name)
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "IsDrive", member[0], member[1])
    return len(specs) - 1


FLAG_CLEAR_FROM = ("ForestTemple_Level_Room_00_Prefab_6f65.logic.module.ainb", 10)      # the game's own `TriggerGameDataSetBoolFalse` (Forest Temple room 00: `AppearWolfos` is set True by one node and False by this one)


def flag_clear(game_logic, new, specs, member, name):
    """a `TriggerGameDataSetBoolFalse` whose IsDrive reads `member` (element, output): the saved Bool `name` becomes false while it is on. With `flag_write` on the same name: a signal that RESETS (the game's
    own pair, Forest Temple room 00 el 9/10, 16/23: set True by the area being hit, False by it not being hit). Signal layer, not seen in the game"""
    src = _read(game_logic, FLAG_CLEAR_FROM[0])
    s = import_spec(new, src, ed.decompose(src)[FLAG_CLEAR_FROM[1]])
    if ed.element_name(new, s) != "TriggerGameDataSetBoolFalse": raise ainb.AinbError("proto of the flag clearer is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    ed.set_input_string(new, s, "GameDataNameBool", name)
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "IsDrive", member[0], member[1])
    return len(specs) - 1


AUTOSAVE_FROM = ("BottomOfTheWell_Level_Room_01_Prefab_5da2.logic.module.ainb", 26)      # the game's own `TriggerRequestAutoSave` (38 uses in its modules; one bool input, `IsDrive`)


def const_true(game_logic, new, specs):
    """(element, output) that is ALWAYS on: the game's `OperateInvertBool` with its input left a constant 0. The "Link enters the area" When (source kind "load"),
    and in TEST BUILDS (ZMAKER_TEST=1) a source said to be on at load"""
    src = _read(game_logic, INVERT_FROM[0])
    s = import_spec(new, src, ed.decompose(src)[INVERT_FROM[1]])
    if ed.element_name(new, s) != "OperateInvertBool": raise ainb.AinbError("proto of the inverter is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    specs.append(s)
    return len(specs) - 1, "Bool"


def autosave_after(game_logic, new, specs, frames):
    """TEST BUILDS ONLY (ZMAKER_TEST_AUTOSAVE=<frames>): a constant true through the game's delay node into the game's own `TriggerRequestAutoSave`: the game saves about `frames` frames after the module loads. Not seen in our builds"""
    on = delay_of(game_logic, new, specs, const_true(game_logic, new, specs), float(frames))
    src = _read(game_logic, AUTOSAVE_FROM[0])
    s = import_spec(new, src, ed.decompose(src)[AUTOSAVE_FROM[1]])
    if ed.element_name(new, s) != "TriggerRequestAutoSave": raise ainb.AinbError("proto of the autosave request is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "IsDrive", on[0], on[1])
    return len(specs) - 1


# THE PUZZLE JINGLE (WR-11; a design decision, 2026-11-15: a 'Play SFX' action, so a trigger can play the puzzle jingle). Read from the game, all 49 uses in its
# 46 logic files: `TriggerGeneralStartReadRiddle` is the ONLY node in the logic that plays a sound (no node plays a sound by name). One bool input `IsDrive`, one s32
# setting `BgmReadRiddleType` (the game's kind `game::sound::BgmReadRiddleType`): 0 in 32 uses (puzzle rooms, the hidden holes' "you found it", the Deku Tree, the
# Spirit Temple), 1 in 17 (most of them a cracked wall bombed open, a web burnt, a rock broken). Which tune each value is has not been heard by us. The game always
# plays it a moment after the event (a `HoldGeneralDelayBool`, or a 60-frame `Common_FrameTimer`); the hidden holes' shape is copied here: signal -> 30 frames ->
# `OperateANDPulse` -> the node (CorrectSound_TheHiddenHole_CrackedFloor, elements 2, 3, 5).
JINGLE_FROM = "CorrectSound_TheHiddenHole_CrackedFloor.module.ainb"
JINGLE_EL, PULSE_EL = 5, 3          # (TriggerGeneralStartReadRiddle, OperateANDPulse)
JINGLE_TYPES = (0, 1)               # (the two values of BgmReadRiddleType the game uses; oot/trigger.py JINGLES says which is which)
JINGLE_DELAY = 30.0                 # (the hidden holes' HoldGeneralDelayBool)


def play_jingle(game_logic, new, specs, sig, kind=0, delay=JINGLE_DELAY):
    """the game's puzzle jingle each time the signal `sig` (element, output) turns on AFTER the area has loaded. Never for a signal that is already on at the load (a wire
    that stays done, a switch kept pressed, a cleared flag): the signal must have been seen off first (a latch of NOT sig). The game's own jingles hang off the moment
    itself (a wall's death procedure, not a saved flag), so they do not replay either. -> the node's element index. Not heard in the game."""
    if kind not in JINGLE_TYPES: raise ainb.AinbError("BgmReadRiddleType %r: the game uses %s" % (kind, JINGLE_TYPES))
    seen_off = latch_of(game_logic, new, specs, invert(game_logic, new, specs, sig))
    go = combiner(game_logic, new, specs, [sig, seen_off], "and")
    if delay: go = delay_of(game_logic, new, specs, go, float(delay))
    src = _read(game_logic, JINGLE_FROM)
    sp = ed.decompose(src)
    p = import_spec(new, src, sp[PULSE_EL])
    if ed.element_name(new, p) != "OperateANDPulse": raise ainb.AinbError("proto of the pulse is %s" % ed.element_name(new, p))
    p.qrank = p.mrank = None
    specs.append(p)
    ed.set_multi(new, specs, len(specs) - 1, "BoolMulti", [go])
    s = import_spec(new, src, sp[JINGLE_EL])
    if ed.element_name(new, s) != "TriggerGeneralStartReadRiddle": raise ainb.AinbError("proto of the jingle is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    ed.set_const(new, s, "BgmReadRiddleType", int(kind), k=0)
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "IsDrive", len(specs) - 2, "True")
    return len(specs) - 1


def invert(game_logic, new, specs, member):
    """(element, output) that is on when `member` (element, output) is off: the game's own `OperateInvertBool`"""
    src = _read(game_logic, INVERT_FROM[0])
    s = import_spec(new, src, ed.decompose(src)[INVERT_FROM[1]])
    if ed.element_name(new, s) != "OperateInvertBool": raise ainb.AinbError("proto of the inverter is %s" % ed.element_name(new, s))
    _strip(new, s, None)
    specs.append(s)
    ed.connect(new, specs, len(specs) - 1, "Bool", member[0], member[1])
    return len(specs) - 1, "Bool"


def make_trigger_module(game_logic, name, sources, target, combine="and", latch=False):
    """A new module: sources [(kind, id)] (kinds in SOURCE_KINDS) on -> target (kind, id) (kinds in TARGET_KINDS) opens.
    `combine`: 'and' (every source) or 'or' (any). -> (bytes, 'Logic/<name>.logic.module.ainb'). No saved flag: the target
    follows the sources while the area is loaded (a gate closes again on reload; a hit switch and a floor switch stay on)."""
    if not sources: raise ainb.AinbError("no sources")
    if any(k.split("@")[0] not in SOURCE_KINDS for k, _ in sources) or target[0] not in TARGET_KINDS: raise ainb.AinbError("unknown kind")
    new = _read(game_logic, BASE_FROM)
    specs = []
    on = combiner(game_logic, new, specs, add_sources(game_logic, new, specs, sources), combine, latch)
    specs.append(slot(game_logic, new, target[0], target[1]))
    ed.connect(new, specs, len(specs) - 1, SLOT_PROTOS[target[0]][4], on[0], on[1])
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def class_slot(game_logic, new, cls, proto, inst_id, drives=None):
    """a fresh slot of an enemy's own logic class (`proto`: (a game module, the element's index)) for module `new`: every input that was wired there is a constant, then created
    (`Logic_Create` 1), not deleted, no respawn trigger, and `drives` {input: value} (oot/brain.py)"""
    fn, idx = proto
    src = _read(game_logic, fn)
    s = import_spec(new, src, ed.decompose(src)[idx])
    if ed.element_name(new, s) != cls: raise ainb.AinbError("proto of %s is %s" % (cls, ed.element_name(new, s)))
    _strip(new, s, None)
    ed.set_prop_string(new, s, "InstanceName", inst_id)
    for n, v in (("Logic_Create", 1), ("Logic_Delete", 0), ("RespawnTrigger", 0)):
        try: ed.set_const(new, s, n, v)
        except ainb.AinbError: pass
    for n, v in (drives or {}).items(): ed.set_const(new, s, n, v)
    return s


def make_enemy_module(game_logic, name, cls, proto, enemy_id, sources=(), drives=None, combine="and", latch=False):
    """The controller module of one placed enemy (oot/brain.py): its own class slot with the class inputs driven, created always (no sources) or once the AND of the sources is on
    (its `Logic_Create` fed by it). -> (bytes, 'Logic/<name>.logic.module.ainb')"""
    new = _read(game_logic, BASE_FROM)
    specs = []
    members = add_sources(game_logic, new, specs, list(sources))
    specs.append(class_slot(game_logic, new, cls, proto, enemy_id, drives))
    slot_i = len(specs) - 1
    if members:
        on = combiner(game_logic, new, specs, members, combine, latch)
        ed.connect(new, specs, slot_i, "Logic_Create", on[0], on[1])
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def make_door_module(game_logic, name, sources, door, wall=None, combine="and", latch=False):
    """Sources [(kind, id)] on -> the door `door` (an id) can be opened, and not before: a locked door (`DoSendAttention`, SLOT_PROTOS "door"). `wall`: the id of its
    PushAirWall_DoorFront (booted from the door's IsPushMinusZ / IsPushPlusZ as in the game's own door module), when it has one.
    -> (bytes, 'Logic/<name>.logic.module.ainb'). MAKER 21; not run in game."""
    if not sources: raise ainb.AinbError("no sources")
    if any(k.split("@")[0] not in SOURCE_KINDS for k, _ in sources): raise ainb.AinbError("unknown kind")
    new = _read(game_logic, BASE_FROM)
    specs = []
    on = combiner(game_logic, new, specs, add_sources(game_logic, new, specs, sources), combine, latch)
    specs.append(slot(game_logic, new, "door", door))
    d = len(specs) - 1
    ed.connect(new, specs, d, "DoSendAttention", on[0], on[1])
    if wall:
        specs.append(slot(game_logic, new, "doorwall", wall))
        ed.connect(new, specs, len(specs) - 1, "BootUpMinusZ", d, "IsPushMinusZ")
        ed.connect(new, specs, len(specs) - 1, "BootUpPlusZ", d, "IsPushPlusZ")
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


FIRE_OFF = os.environ.get("ZMAKER_FIRE_OFF") or "delete"      # (how a fire wall's Off slot switches it off. DEFAULT "delete" = Logic_Delete only: the build the game tests SAW work (o2: a wall lit from the start, always-there enemies defeated -> wall out). "burn" = ForceControl 1 and Burn <- NOT off (GTG room 7's way) and "both" are EXPERIMENTS (ZMAKER_EXPERIMENTAL), never the default)


def make_multi_module(game_logic, name, spec):
    """ONE module for a connected group of linked things (MAKER 33; tasks/specs/ambush_room.md sections 3 and 4): one When can set off many Thens, and a thing's "on" and "off"
    sources live in the module that owns it. `spec`:
      sources: [{"id": slot id, "kind": a source kind (SOURCE_KINDS, "enemy@<class>"), "once": latch it (a Trigger Box that fires once), "as_target": the id of the target that IS this
                 actor (an enemy that is both created by a trigger and counted as defeated is ONE slot, as in the game's grotto module)}]
      targets: [{"id", "kind": "firewall" | "shutter" | "door" | "enemy@<class>", "on": [expr], "off": [expr], "create": "always" | "never" (create/delete kinds with no "on" expr),
                 "camera": {"id": slot id of the event requester} | None, "wall": slot id of a door's air wall | None}]
      expr: {"members": [source ids], "combine": "and" | "or", "latch": bool}
      sounds (optional): [{"members": [source ids], "combine", "jingle": 0 | 1, "delay"?: frames}]: the game's puzzle jingle when they turn on (play_jingle; WR-11)
    A create/delete target (a fire wall, an enemy): `Logic_Create` <- OR of its "on" exprs, `Logic_Delete` <- OR of its "off" exprs. An open/close target (a gate, a door): the open input <-
    on AND NOT off. With a camera, the "on" moment starts the event requester and the target follows its `EventBool` (the camera arrives first). -> (bytes, 'Logic/<name>.logic.module.ainb')"""
    from . import brain
    new = _read(game_logic, BASE_FROM)
    specs, slot_of = [], {}
    for t in spec["targets"]:       # (the targets' slots first: a source that is one of them reads its `Dead`)
        k = t["kind"]
        if k.startswith("enemy@"):
            cls = k.split("@", 1)[1]
            specs.append(class_slot(game_logic, new, cls, brain.CLASS_PROTOS[cls], t["id"], {**brain.DRIVES.get(cls, {}), **(t.get("drives") or {})}))
        elif k in ("firewall", "firetrap", "shutter", "door", "seal", "rupeegate", "mover", "fallfloor", "torch", "lift"): specs.append(slot(game_logic, new, k, t["id"]))
        else: raise ainb.AinbError("unknown target kind %s" % k)
        slot_of[t["id"]] = len(specs) - 1
    out = {}
    def leaves(es):      # (an expression, or a group of them with its own ALL / ANY: {"join": [...], "needs"}, signals.py step 4)
        for e in es:
            if "join" in e: yield from leaves(e["join"])
            else: yield e
    raw = {m for t in spec["targets"] for e in leaves((t.get("on") or []) + (t.get("off") or [])) if not e.get("latch") for m in e["members"]}     # (sources some expression reads as they are)
    for s in spec["sources"]:
        if s.get("as_target"):
            el = (slot_of[s["as_target"]], s.get("out") or "Dead")      # (a torch that is also lit by a wire: its `Burning`)
            if s["kind"].endswith("!Gone"): el = gone_of(game_logic, new, specs, slot_of[s["as_target"]])
            elif s["kind"].endswith("!Delay"): el = delay_of(game_logic, new, specs, el)
        else: el = add_source(game_logic, new, specs, s["kind"], s["id"])
        if s.get("wall") and not s.get("as_target"):      # (a hinged door waited for: its push wall booted from it, as the target door's: below)
            specs.append(slot(game_logic, new, "doorwall", s["wall"]))
            ed.connect(new, specs, len(specs) - 1, "BootUpMinusZ", el[0], "IsPushMinusZ")
            ed.connect(new, specs, len(specs) - 1, "BootUpPlusZ", el[0], "IsPushPlusZ")
        if s.get("boot"):
            # "Stays done" for a switch (signal layer): the game's own way to keep a switch pressed, `BootUp` <- a saved flag (22 of the game's 25 floor plates, 11 of 17 crystals, 14 of 18 eye switches read one),
            # written here from the switch's own OnState: the switch comes back pressed, and stays pressed
            fl = flag_read(game_logic, new, specs, s["boot"])
            ed.connect(new, specs, el[0], "BootUp", fl[0], fl[1])
            flag_write(game_logic, new, specs, el, s["boot"])
        if s.get("burn"):
            # A torch that has been lit KEEPS BURNING, the game's own loop (Spirit Temple room 08's torch and chest, Goron City's torch: `Burning` writes a saved flag, and the
            # flag is read into `Burn` and `ForceControl`). Without it a torch could count as lit and show no flame (seen in testing, 2026-11-14, with Din's Fire)
            fl = flag_read(game_logic, new, specs, s["burn"])
            for k_ in ("Burn", "ForceControl"): ed.connect(new, specs, el[0], k_, fl[0], fl[1])
            flag_write(game_logic, new, specs, el, s["burn"])
        if s.get("broke"):
            # A piece that has broken STAYS BROKEN, the game's own loop (the Desert Colossus wall: what breaking it sets off writes a saved flag, the flag is read back into
            # its `Logic_Delete` and ORed into what it sets off): after a load it is gone and its wire stays on. oot/breaks.py
            fl = flag_read(game_logic, new, specs, s["broke"])
            ed.connect(new, specs, el[0], "Logic_Delete", fl[0], fl[1])
            flag_write(game_logic, new, specs, el, s["broke"])
            el = combiner(game_logic, new, specs, [el, fl], "or")
        if s.get("onload"): el = const_true(game_logic, new, specs)      # (TEST BUILDS ONLY: this source is ON AT LOAD with no input from Link; its slot stays in the module so the group's references resolve)
        out[s["id"]] = latch_of(game_logic, new, specs, el) if s.get("once") and s["id"] in raw else el      # ("once" is the latch of the expressions that already have one)
    cache, vetoed = {}, {}
    exports = spec.get("exports") or []

    def expr(e):
        if "join" in e: return either(e["join"], e.get("needs") or "any")      # (a group of wires with its own ALL / ANY, beside the slot's other expressions)
        key = (tuple(e["members"]), e["combine"], bool(e.get("latch")), e.get("save"), tuple(e.get("veto") or ()), e.get("delay"), e.get("save_mode"), tuple(e.get("or_flags") or ()), e.get("held"))
        if key not in cache:
            cache[key] = combiner(game_logic, new, specs, [out[m] for m in e["members"]], e["combine"], bool(e.get("latch")))
            now = cache[key]
            if e.get("delay"): cache[key] = delay_of(game_logic, new, specs, cache[key], float(e["delay"]))      # (signal layer: the game's 300 frames between the Dead AND and the cleared flag, Gerudo Training Ground room 7)
            if e.get("held") and e.get("delay"):      # (a piece your cutscene shows: it waits for its shot, `delay`, until the cutscene has played (the flag `held`); then it acts at once. oot/cutscene.py)
                cache[key] = combiner(game_logic, new, specs, [cache[key], combiner(game_logic, new, specs, [now, flag_read(game_logic, new, specs, e["held"])], "and")], "or")
            if e.get("or_flags"):      # (GTG room 7: the cleared flag is driven by OR(the chest's EventFinish, the delay): flags another module writes, ORed in after the delay)
                cache[key] = combiner(game_logic, new, specs, [cache[key]] + [flag_read(game_logic, new, specs, f) for f in e["or_flags"]], "or")
            if e.get("save"):      # ("stays done" for good: the result is written to a saved Bool, and the Bool is read back, so it is on again after the area reloads or the game restarts)
                mode = e.get("save_mode") or "both"      # ("write" / "read" alone: to find which of the two nodes stops a gate, a game test; "level" (signal layer): the flag follows the result, True while it is on and False while it is not)
                if mode == "level":
                    flag_write(game_logic, new, specs, cache[key], e["save"])
                    flag_clear(game_logic, new, specs, invert(game_logic, new, specs, cache[key]), e["save"])
                if mode in ("both", "write"): flag_write(game_logic, new, specs, cache[key], e["save"])
                if mode in ("both", "read"): cache[key] = combiner(game_logic, new, specs, [cache[key], flag_read(game_logic, new, specs, e["save"])], "or")
            for v in e.get("veto") or ():      # (a flag that says the puzzle is already done: this "on" is vetoed once it is set, so a cleared ambush does not start again. Off beats On, across a leave and a reboot)
                if v not in vetoed: vetoed[v] = invert(game_logic, new, specs, flag_read(game_logic, new, specs, v))
                cache[key] = combiner(game_logic, new, specs, [cache[key], vetoed[v]], "and")
        return cache[key]

    def either(exprs, needs="any"):
        """one slot's wires: a lone wire as it is; several JOIN: 'any' = OR (the default), 'all' = AND of the wires (each wire has its own latch, so 'all' means each has happened)"""
        if not exprs: return None
        outs = [expr(e) for e in exprs]
        return outs[0] if len(outs) == 1 else combiner(game_logic, new, specs, outs, "and" if needs == "all" else "or")

    for t in spec["targets"]:
        ti, k = slot_of[t["id"]], t["kind"]
        on, off = either(t.get("on") or [], t.get("on_needs")), either(t.get("off") or [], t.get("off_needs"))
        if t.get("stays_gone") and k.startswith("enemy@"):
            # "Stays gone" for an enemy: its Dead is latched into a saved flag, and the flag (NOT) is what its Logic_Create reads, so a defeated enemy is not created again after leaving or a reboot
            flag_write(game_logic, new, specs, latch_of(game_logic, new, specs, (ti, "Dead")), t["stays_gone"])
            alive = invert(game_logic, new, specs, flag_read(game_logic, new, specs, t["stays_gone"]))
            on = alive if not on else combiner(game_logic, new, specs, [on, alive], "and")
        cam = t.get("camera")
        if cam and on: on = camera_first(game_logic, new, specs, cam["id"], on, t.get("hold") or (), cam.get("lead"))      # (the Focus cutscene: the camera first, the action CAMERA_LEAD later)
        cam_off = t.get("camera_off")
        if cam_off and off: off = camera_first(game_logic, new, specs, cam_off["id"], off, t.get("hold_off") or (), cam_off.get("lead"))      # (and on what turns it off: a wall that goes out when the last enemy falls)
        if k == "shutter" or k == "door":
            inp = SLOT_PROTOS[k][4]
            val = on
            if k == "door":
                # (a hinged door: on = Link can open it. It follows its LATEST Lock or Unlock, as a door set's (lock_state): Barred, shut until an Unlock, shut again by a
                # later Lock; Open, shut by a Lock, open again from a later Unlock. SLOT_PROTOS "door". Its camera's hold is in camera_first alone: ORed in here as a
                # gate's is, a door would stay open for good once its Unlock had been shown)
                parts = lambda key: [expr(e) for e in (t.get(key) or [])] if (t.get(key + "_needs") or "any") != "all" else []
                val = lock_state(game_logic, new, specs, on, off, parts("on"), parts("off"), t.get("starts") == "locked", want="open")
            elif on and off:
                # (A GATE FOLLOWS ITS LATEST OPEN OR CLOSE, as a door does (lock_state; a design decision, 2026-11-25: any wire can open it, as for everything else).
                # It was open AND NOT close: once a Close had come, no later Open could open it again. Shut from the load until an Open, shut again by a later Close,
                # open again by a later Open; the game's shutter has the one `Open` input, so the state is ours, from the game's own latch and pulse nodes)
                parts = lambda key: [expr(e) for e in (t.get(key) or [])] if (t.get(key + "_needs") or "any") != "all" else []
                val = lock_state(game_logic, new, specs, on, off, parts("on"), parts("off"), True, want="open")
            elif off: val = invert(game_logic, new, specs, off)      # (a gate with only Close wires: open until they come)
            if t.get("hold") and k != "door" and not off:      # (signal layer, a gate with the camera: its Stays-done flag is only WRITTEN by the expression and READ here, so the camera moment does not play again when Link comes back. Not with a Close wire: ORed in, the gate would stay open for good once its Open had been shown; camera_first keeps the moment from playing again, as for a door)
                hv = [flag_read(game_logic, new, specs, f_) for f_ in t["hold"]]
                val = combiner(game_logic, new, specs, ([val] if val else []) + hv, "or")
            if isinstance(val, int): ed.set_const(new, specs[ti], inp, val)      # (a door nothing drives: Barred, shut; Open, Link opens it)
            elif val: ed.connect(new, specs, ti, inp, val[0], val[1])
            if k == "door" and t.get("wall"):
                specs.append(slot(game_logic, new, "doorwall", t["wall"]))
                ed.connect(new, specs, len(specs) - 1, "BootUpMinusZ", ti, "IsPushMinusZ")
                ed.connect(new, specs, len(specs) - 1, "BootUpPlusZ", ti, "IsPushPlusZ")
        elif k == "seal":
            # seal bars, as the game drives its enemy counters (Ganon's Castle room 24): the bars come up on `Logic_Create` (there from the load when nothing wires it, as 25 of
            # the game's are; never there when its tile says so and nothing brings it) and go away on `Finish` (the cleared signal: read from a saved flag, so bars that went
            # away are away again after a load). No "NOT off" on the Create: the game has none. Not seen in the game
            if on: ed.connect(new, specs, ti, "Logic_Create", on[0], on[1])
            else: ed.set_const(new, specs[ti], "Logic_Create", 0 if t.get("create") == "never" else 1)
            if off: ed.connect(new, specs, ti, "Finish", off[0], off[1])
        elif k == "rupeegate":
            # the silver rupee gate, as the game drives its own (SLOT_PROTOS "rupeegate"): up and its rupees shown from the load unless something wires `Start` (then the rupees
            # show with it); gone once every rupee is collected (`Vanish` <- its own `AllGet`, a second later), or when an "off" wire says so. Not seen in the game
            if on: ed.connect(new, specs, ti, "Start", on[0], on[1])
            elif t.get("create") == "never": ed.set_const(new, specs[ti], "Start", 0)
            if on or t.get("create") != "never":
                marks = delay_of(game_logic, new, specs, on or (ti, "Logic_Alive"), RUPEE_GATE_MARKS_AFTER)
                ed.connect(new, specs, ti, "TokenVisible", marks[0], marks[1])
            else: ed.set_const(new, specs[ti], "TokenVisible", 0)
            for m in t.get("members") or (): specs.append(slot(game_logic, new, "rupee", m))      # (its rupees: members of its module, as in the game)
            # the camera look when the last rupee is collected, as the game's own gates have (the Ice Cavern: `AllGet` starts the event requester, and the gate goes while the
            # camera is on it): the editor's Focus cutscene, the gate following CAMERA_LEAD later; played once (its `hold` flag)
            cam = t.get("camera_open")
            if cam: got = camera_first(game_logic, new, specs, cam["id"], (ti, "AllGet"), t.get("hold_open") or ())
            else: got = delay_of(game_logic, new, specs, (ti, "AllGet"), RUPEE_GATE_OPENS_AFTER)
            gone = combiner(game_logic, new, specs, [got, off], "or") if off else got
            ed.connect(new, specs, ti, "Vanish", gone[0], gone[1])
        elif k == "mover":
            # THE FALLING LADDER (oot/falls.py, oot/movegroup.py): the signal writes the group's saved flag (`TriggerGameDataSetBoolTrue`, IsDrive <- the signal: the Fire Temple's
            # cage rooms, element 2), and the group glides down and stays (the flag is saved: trigger.STAYS_FORCED). A stopper beside it: its `BootUp` from the same signal
            # (the Deku Tree's room C, element 7). No event requester: the game's scene moves Link; the placed ladder only falls
            if off:
                # GOES BACK UP (multi.OFF_THENS "ladder_up"): the group's flag cleared, as the game clears its own groups' flags to send them back (Jabu room 14's two
                # step switches, set and clear [files]); it glides back from where it is [program: MoveTo fn 0x3af35a0]. The latest of Fall and Go up wins, and the
                # flag is the memory (follow_latest). The stopper follows the flag: open while the ladder is down (what its BootUp does when it goes off is not read)
                parts = lambda key: [expr(e) for e in (t.get(key) or [])] if (t.get(key + "_needs") or "any") != "all" else []
                follow_latest(game_logic, new, specs, on, off, parts("on"), parts("off"), t["move_flag"])
                if t.get("stopper"):
                    down = flag_read(game_logic, new, specs, t["move_flag"])
                    specs.append(slot(game_logic, new, "stopper", t["stopper"]))
                    ed.connect(new, specs, len(specs) - 1, "BootUp", down[0], down[1])
            elif on:
                flag_write(game_logic, new, specs, on, t["move_flag"])
                if t.get("stopper"):
                    specs.append(slot(game_logic, new, "stopper", t["stopper"]))
                    ed.connect(new, specs, len(specs) - 1, "BootUp", on[0], on[1])
        elif k == "torch":
            # A TORCH A WIRE LIGHTS, as the game lights the Deku Tree's room E torch (element 35): `Burn` AND `ForceControl` <- the one signal. A torch Link can also light
            # keeps burning once lit (`keep_lit`, the game's own loop: `Burning` -> a saved flag -> ORed in). Not seen in the game
            if t.get("keep_lit"):
                fl = flag_read(game_logic, new, specs, t["keep_lit"])
                flag_write(game_logic, new, specs, (ti, "Burning"), t["keep_lit"])
                on = combiner(game_logic, new, specs, [on, fl], "or") if on else fl
            if off:
                # GOES OUT (multi.TORCH_THENS): forced out as the game forces its fires out, `ForceControl` 1 and `Burn` 0 (Water Temple room 17's candlestick: ForceControl a
                # constant 1, Burn from an AND). `out` is "the Out is in force": the latest of light and out (lock_state, as a door: an Out after a Light puts it out, a
                # Light after an Out relights it). ForceControl <- light OR out (neither: 0, Link's to light), Burn <- light AND NOT out. Going out clears the torch's
                # kept-lit flag, so it is not lit again at the next load
                parts = lambda key: [expr(e) for e in (t.get(key) or [])] if (t.get(key + "_needs") or "any") != "all" else []
                out_ = lock_state(game_logic, new, specs, on, off, parts("on"), parts("off"), False, want="locked")
                force = combiner(game_logic, new, specs, [on, off], "or") if on else off
                ed.connect(new, specs, ti, "ForceControl", force[0], force[1])
                if on:
                    burn = combiner(game_logic, new, specs, [on, invert(game_logic, new, specs, out_)], "and")
                    ed.connect(new, specs, ti, "Burn", burn[0], burn[1])
                else: ed.set_const(new, specs[ti], "Burn", 0)
                if t.get("keep_lit"): flag_clear(game_logic, new, specs, out_, t["keep_lit"])
            elif on:
                for k_ in ("Burn", "ForceControl"): ed.connect(new, specs, ti, k_, on[0], on[1])
        elif k == "fallfloor":
            # THE FALLING LOG (oot/falls.py): the stub's `StartFallImmediate` <- the signal; the log falls with it through its own Reference link. Not seen in the game
            if on: ed.connect(new, specs, ti, "StartFallImmediate", on[0], on[1])
        elif k == "lift":
            if off:
                # STOPS (multi.OFF_THENS "platform_stop"): switched off again, the latest of Start and Stop winning (lock_state, as a door); with Stop wires alone it runs
                # from the load until they come, as the game's lifts with no flag run (Forest Temple room 2, Ganon's Castle room 1)
                parts = lambda key: [expr(e) for e in (t.get(key) or [])] if (t.get(key + "_needs") or "any") != "all" else []
                on = lock_state(game_logic, new, specs, on, off, parts("on"), parts("off"), bool(on), want="open")
            # A LIFT (oot/lift.py), as the game drives its Forest Temple room 11 switch lift: `IsInPlayer` <- AND(Link in its shaft, the signal), `IsTargetFloor` <- AND(Link
            # in its call area, the signal); the signal latched by the signal layer, as the game's switch flag stays set. A lift with no zones (no path): the signal alone
            if on and t.get("shaft") and t.get("call"):
                for inp, zone in (("IsInPlayer", t["shaft"]), ("IsTargetFloor", t["call"])):
                    v = combiner(game_logic, new, specs, [out[zone], on], "and")
                    ed.connect(new, specs, ti, inp, v[0], v[1])
            elif on: ed.connect(new, specs, ti, SLOT_PROTOS["lift"][4], on[0], on[1])
        elif k == "firetrap":
            # A FIRE TEMPLE FIRE-WALL SEGMENT, as the game turns its own off (Fire Temple room 10: each segment's `Logic_Delete` <- the flag its floor switch sets, and cleared
            # again when the switch goes off): Turns off = `Logic_Delete` <- off; Turns on = `Logic_Create` <- on (Off beats On, as the other create / delete targets); Starts
            # Off with nothing to light it: never there. `Burn` and `ForceControl` stay 0, the game's: a segment that is there is a trap, its own AI flares it.
            # A FIRE WALL ROW (`row`: the other segments' slots, which the build put in this module): every segment's slot is driven by the same values as this one
            if t.get("game_off"):      # (one of the game's own segments taken over: the flag its group deleted it on, ORed in after any camera of ours. oot/multi.py game_trap)
                fo = flag_read(game_logic, new, specs, t["game_off"])
                off = combiner(game_logic, new, specs, [off, fo], "or") if off else fo
            cv = (combiner(game_logic, new, specs, [on, invert(game_logic, new, specs, off)], "and") if off else on) if on else (0 if t.get("create") == "never" else 1)
            # RESETS (trigger.STAYS_KEPT): an Off wire that resets is the game's own (the room's plate clears the flag as Link steps off, and the segment comes back:
            # `Logic_Delete` lets go). An On wire that resets is deleted again as its Whens let go: `Logic_Delete` <- off OR NOT on
            dl = off
            if on and t.get("on_resets"):
                no = invert(game_logic, new, specs, on)
                dl = combiner(game_logic, new, specs, [off, no], "or") if off else no
            row = [ti]
            for sid_ in t.get("row") or ():
                specs.append(slot(game_logic, new, "firetrap", sid_))
                row.append(len(specs) - 1)
            for si in row:
                if isinstance(cv, int): ed.set_const(new, specs[si], "Logic_Create", cv)
                else: ed.connect(new, specs, si, "Logic_Create", cv[0], cv[1])
                if dl: ed.connect(new, specs, si, "Logic_Delete", dl[0], dl[1])
        elif k == "firewall" and t.get("whole"):
            # signal layer, the game's wall WHOLE (Gerudo Training Ground room 7 el 12-17): present from the load (`Logic_Create` 1), `ForceControl` 1, `Burn` <- the signal (on AND NOT off; NOT off when it is lit from
            # the start), `Logic_Delete` <- the cleared signal. Not seen in the game
            never = not on and t.get("create") == "never"      # (Starts Off and nothing lights it: never there, whatever would put it out. Seen in testing 2026-11-13: such a wall burned from the load, its Burn was NOT off)
            ed.set_const(new, specs[ti], "Logic_Create", 0 if never else 1)
            if never: off = None
            ed.set_const(new, specs[ti], "ForceControl", 1)
            burn = combiner(game_logic, new, specs, [on, invert(game_logic, new, specs, off)], "and") if on and off else on if on else invert(game_logic, new, specs, off) if off else None
            if burn: ed.connect(new, specs, ti, "Burn", burn[0], burn[1])
            if off and not on and not t.get("off_resets"): ed.connect(new, specs, ti, "Logic_Delete", off[0], off[1])
            # (an Off that RESETS follows Burn alone, as the Fire Temple's own plane in room 10: `Burn` <- NOT its plate's flag, ForceControl 1, `Logic_Delete` const 0,
            # and it relights when Link steps off. trigger.STAYS_KEPT)
            # (Logic_Delete only for a wall that burns FROM THE LOAD and goes out: GTG room 7. A wall LIT LATER follows Burn alone, Delete const 0: the game's every wall that a switch lights
            # (Fire Temple rooms 04, 10, 12: Obj_FireWallPlane_A_01..07, Spirit Temple's Anubis walls). Seen in testing (Gerudo Training Ground), 2026-11-13: lit by a crystal, Burn + Delete, it never went out)
        elif k == "firewall" and t.get("lit") == "burn" and on:
            # the wall EXISTS from the start (Logic_Create 1, as the game's walls do) and is LIT by Burn: Burn <- on AND NOT off, ForceControl 1 (the wall follows Burn). No late creation, no Logic_Delete:
            # game tests (batches 53-57) saw a late-created wall (Logic_Create from the box) not go out when its enemies died, while a wall created at load did
            ed.set_const(new, specs[ti], "Logic_Create", 1)
            ed.set_const(new, specs[ti], "ForceControl", 1)
            val = combiner(game_logic, new, specs, [on, invert(game_logic, new, specs, off)], "and") if off else on
            ed.connect(new, specs, ti, "Burn", val[0], val[1])
        else:
            ons = on if k == "firewall" and t.get("on_resets") else None      # (an On that RESETS, the older wiring: deleted again as its Whens let go, the "firetrap" way above)
            if on and off and not t.get("whole"):      # ("whole" (signal layer, GTG room 7's enemy): Create <- the appear signals only, Delete <- the cleared signal: no "NOT off" on the Create)
                # "Off beats On" in the signal, as for a gate (on AND NOT off): a Logic_Create that stays true after the cleared signal fired would have the slot create the actor again at once. Game tests saw every
                # wall a trigger lit stay lit after the kills (o4, o8, x1-x6, pb) and only a wall created at load (Create const 1) go out: not proven to be the cause, but it is the rule the design states
                on = combiner(game_logic, new, specs, [on, invert(game_logic, new, specs, off)], "and")
            if on: ed.connect(new, specs, ti, "Logic_Create", on[0], on[1])
            elif t.get("create") == "never": ed.set_const(new, specs[ti], "Logic_Create", 0)
            if off:
                mode = t.get("off_mode") or FIRE_OFF
                if k != "firewall": mode = "delete"
                dl = off if mode in ("delete", "both") else None
                if ons: dl = combiner(game_logic, new, specs, [dl, invert(game_logic, new, specs, ons)], "or") if dl else invert(game_logic, new, specs, ons)
                if dl: ed.connect(new, specs, ti, "Logic_Delete", dl[0], dl[1])
                if mode in ("burn", "both"):      # (the way the game switches a wall off after a fight, Gerudo Training Ground room 7: ForceControl 1 and Burn <- NOT cleared, the wall follows Burn)
                    ed.set_const(new, specs[ti], "ForceControl", 1)
                    inv = invert(game_logic, new, specs, off)
                    ed.connect(new, specs, ti, "Burn", inv[0], inv[1])
            elif ons:
                no = invert(game_logic, new, specs, ons)
                ed.connect(new, specs, ti, "Logic_Delete", no[0], no[1])
    def state_export(ex_):
        # (A TRIGGER BOX THAT APPEARS AND GOES AWAY, oot/signals.py step 3: {"state": {"on"?, "off"?: {"members", "combine"}}, "starts_off", "save"}: the LATEST of its
        # Appear and Go away wires (lock_state, as a door), written as a level flag: on while the box is there)
        side = {key: expr(dict(ex_["state"][key], latch=False)) if ex_["state"].get(key) else None for key in ("on", "off")}
        parts = {key: [out[m] for m in ex_["state"][key]["members"]] if ex_["state"].get(key) and ex_["state"][key]["combine"] != "and" else [] for key in ("on", "off")}
        there = lock_state(game_logic, new, specs, side["on"], side["off"], parts["on"], parts["off"], bool(ex_.get("starts_off")), want="open")
        if isinstance(there, int):
            one = const_true(game_logic, new, specs)
            there = one if there else invert(game_logic, new, specs, one)
        flag_write(game_logic, new, specs, there, ex_["save"])
        flag_clear(game_logic, new, specs, invert(game_logic, new, specs, there), ex_["save"])
    for ex_ in exports:      # (a wire exported as a saved flag for a chest or platform in its own group: expr() writes the flag)
        if ex_.get("state"): state_export(ex_)
        else: expr(ex_)
    for snd in spec.get("sounds") or ():      # (WR-11: {"members", "combine", "jingle", "delay"?, "pre"?}: the puzzle jingle when they turn on, play_jingle)
        sig = expr({"members": snd["members"], "combine": snd["combine"], "latch": False})
        if snd.get("pre"): sig = delay_of(game_logic, new, specs, sig, float(snd["pre"]))      # (Link entering the area: seen off first, so it rises as he arrives, oot/signals.py LOAD_RISE)
        play_jingle(game_logic, new, specs, sig, snd.get("jingle", 0), snd.get("delay", JINGLE_DELAY))
    gates = arrival_gates(game_logic, new, specs, out, spec["arrivals"]) if spec.get("arrivals") else None
    for cs in spec.get("cutscenes") or ():      # (YOUR OWN CUTSCENE, oot/cutscene.py: {"members", "combine", "id": the event requester's slot, "hold": the flag it writes when it has played,
        # "requesters"?: [{"id", "groups"?: the Triggers it asks for, "arrival"?: the group of arrival points it asks for Link arriving in}], oot/signals.py arrival_zones)
        made_ = {}
        for rq in cs.get("requesters") or [{"id": cs["id"]}]:
            sub = tuple(rq["groups"]) if rq.get("groups") is not None else None
            if sub not in made_:
                if cs.get("groups"):      # (more Triggers, the AND / OR node: each combined on its own (after its own Wait, frames: Teleport Link's wires), then joined)
                    outs = []
                    for k, g in enumerate(cs["groups"]):
                        if sub is not None and k not in sub: continue
                        o = expr({"members": [cs["members"][i] for i in g[0]], "combine": g[1], "latch": False})
                        outs.append(delay_of(game_logic, new, specs, o, float(g[2])) if len(g) > 2 and g[2] else o)
                    sig = outs[0] if len(outs) == 1 else combiner(game_logic, new, specs, outs, cs.get("join") or "and")
                else: sig = expr({"members": cs["members"], "combine": cs["combine"], "latch": False})
                if cs.get("delay"): sig = delay_of(game_logic, new, specs, sig, float(cs["delay"]))      # (a Wait before Teleport Link: the game's HoldGeneralDelayBool, then the rise)
                if cs.get("rise"):      # (TELEPORT LINK: each time the signal turns on after the load, never for one already on at the load; play_jingle's rule)
                    sig = combiner(game_logic, new, specs, [sig, latch_of(game_logic, new, specs, invert(game_logic, new, specs, sig))], "and")
                made_[sub] = sig
            sig = made_[sub]
            if rq.get("arrival") is not None: sig = combiner(game_logic, new, specs, [sig, gates[rq["arrival"]]], "and")      # (only for Link arriving by its own way in)
            play_event(game_logic, new, specs, rq["id"], sig, (cs["hold"],) if cs.get("hold") else ())
    for o in spec.get("orders") or ():      # (AN ENEMY ORDER, oot/signals.py: {"members", "combine", "flag", "delay"?}: the order's saved flag set as the wire turns on (the flag writer
        # fires on its input's rise, slot 30 fn 0x31ec120 [program]); the enemy's copy does it once and turns it off, so the next rise tells it again)
        if o.get("groups"):      # (several wires joined with ALL: each combined on its own, after its own Wait, then joined, as a cutscene's)
            outs = []
            for g in o["groups"]:
                x = expr({"members": [o["members"][i] for i in g[0]], "combine": g[1], "latch": False})
                outs.append(delay_of(game_logic, new, specs, x, float(g[2])) if len(g) > 2 and g[2] else x)
            sig = outs[0] if len(outs) == 1 else combiner(game_logic, new, specs, outs, o.get("join") or "and")
        else: sig = expr({"members": o["members"], "combine": o["combine"], "latch": False})
        if o.get("delay"): sig = delay_of(game_logic, new, specs, sig, float(o["delay"]))      # (a Wait before it: the game's HoldGeneralDelayBool)
        if o.get("flag"): flag_write(game_logic, new, specs, sig, o["flag"])
        if o.get("clears"):      # (A DOOR'S TP CHANNEL, oot/tpdoor.py: the door's other channel flags cleared on the same rise, one frame: the game's pulse, as Fire Temple room 04
            p_ = pulse_of(game_logic, new, specs, sig)      #  clears its other fire flag each time its switch turns on (PULSE_FROM))
            for nm_ in o["clears"]: flag_clear(game_logic, new, specs, p_, nm_)
    for hid in spec.get("holders") or ():      # (A MODULE'S HOLDER, oot/signals.py module_holder: the game's EventRequestActor slot that never requests, as Graveyard_Adult's
        # UnderTheGrave_Prefab_6971 holds four: `EventRequestTrigger` a constant 0, Logic_Create 1)
        specs.append(slot(game_logic, new, "eventreq", hid))
        ed.set_const(new, specs[-1], "EventRequestTrigger", 0)
    if spec.get("autosave"): autosave_after(game_logic, new, specs, spec["autosave"])      # (test builds only)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def wait_of(game_logic, new, specs, sig, wait):
    """(element, output) of `sig` held back by one wire's wait `wait` {"frames", "held"}: the Logic graph's Wait node, and / or the shot of your cutscene that shows
    the target. The game's own HoldGeneralDelayBool (delay_of, as Gerudo Training Ground room 7 waits between its enemies' Dead and its cleared flag); once the saved
    flag `held` says the cutscene has played, at once. None, or under one frame: `sig` itself"""
    if not wait or float(wait["frames"]) < 1.0: return sig
    out = delay_of(game_logic, new, specs, sig, float(wait["frames"]))
    if wait.get("held"): out = combiner(game_logic, new, specs, [out, combiner(game_logic, new, specs, [sig, flag_read(game_logic, new, specs, wait["held"])], "and")], "or")
    return out


def join_sources(game_logic, new, specs, members, combine, latch, groups=None, join="or", parts=None):
    """the "on" of a chest, platform or door module: the sources `members` [(element, output)] combined (`combine`, `latch`); with `groups` [(indices into members,
    combine, latch[, wait])] each wire is combined on its own, held back by its own wait (wait_of: a Wait node, a shot of your cutscene), and the wires then JOIN
    (`join` "and" = ALL of them, "or" = ANY one), the way two wires into one slot do (MAKER 36 rule 1). The wait is the wire's, so a second wire with none acts at once.
    `parts`: a list that gets each wire's own signal when they join as ANY (a door's latest Lock or Unlock: lock_state)"""
    if not groups: return combiner(game_logic, new, specs, members, combine, latch)
    outs = [wait_of(game_logic, new, specs, combiner(game_logic, new, specs, [members[i] for i in g[0]], g[1], g[2]), g[3] if len(g) > 3 else None) for g in groups]
    if parts is not None and join != "and": parts.extend(outs)
    return outs[0] if len(outs) == 1 else combiner(game_logic, new, specs, outs, join, latch)


def _rename_game_flags(new, specs, rename):
    """the signal layer's LOAD RULE for a copied game group: every saved flag the group reads or writes under the GAME's name (Spirit Temple room 7's `TBox_On`, Jabu room 1's `LiftMoveDown` ...) becomes a flag of OUR piece, so another copy, an earlier play or the real game's own state can never decide how it starts"""
    for s_ in specs:
        if ed.element_name(new, s_) not in ("HoldGameDataGetBoolSimple", "TriggerGameDataSetBoolTrue", "TriggerGameDataSetBoolFalse"): continue
        for e_ in s_.ins[3]:
            if new.s(U32.unpack_from(e_, 0)[0]) == "GameDataNameBool":
                old_ = new.s(U32.unpack_from(e_, 12)[0])
                if not old_.startswith("ZelMk_"): ed.set_input_string(new, s_, "GameDataNameBool", rename(old_))


def _source(new, specs, i, name, k=1):
    """(element, output name) that the input `name` of specs[i] reads, or None (a constant, or a multi input)"""
    ent = specs[i].ins[k][ed.input_index(new, specs[i], name, k)]
    off, poff = ed._src_at(k)
    src = struct.unpack_from("<h", ent, off)[0]
    if src < 0: return None
    return src, new.s(U32.unpack_from(specs[src].outs[k][struct.unpack_from("<h", ent, poff)[0]], 0)[0] & 0x7fffffff)


def _readers(new, specs, src, out, upto, k=1):
    """[(element, input name)] among specs[:upto] whose own (not multi) input reads specs[src].<out>"""
    pl, off, poff, res = ed.output_index(new, specs[src], out, k), *ed._src_at(k), []
    for i, s in enumerate(specs[:upto]):
        for ent in s.ins[k]:
            if struct.unpack_from("<h", ent, off)[0] == src and struct.unpack_from("<h", ent, poff)[0] == pl: res.append((i, new.s(U32.unpack_from(ent, 0)[0])))
    return res


def make_chest_module(game_logic, name, sources, style="drop", combine="and", template=None, latch=False, groups=None, join="or", finish_flag=None, stay_flag=None, opened_flag=None, rename=None,
                      scene=True, opened_signal=None, gone_groups=None, gone_join="or", gone_flag=None):
    """Sources -> the game's chest-appear module (as make_defeat_module(keep=True), with any kind of source).
    `scene` False: THE CHEST'S OWN SCENE OFF (a design decision, 2026-11-23). The game's chest module
    has two ways in (read from Gimmick_TreasureBoxAppear_Fall_c6e5, _Any_Fall_5b35, _Magic_03_40d1): `EventRequestTrigger` plays the event, whose EventBool makes the chest
    (Logic_Create, latched by OperateORFixInputTrue) and plays its drop (isSpawnAct); `Clear` (the room's saved flag, read at load) makes the chest at once with no event and
    no drop, and takes the requester away. Here the signal goes into `Clear` beside the room's own flag, and what the room did on the event's EventFinish (write its flag,
    `finish_flag`) it does when the chest is made. A wire's Wait (and, with the scene off, the shot of your cutscene that shows the chest) is in its group
    (join_sources): the chest's event, or with no scene the chest itself, comes that long after the signal, and "Stays done" keeps it from then on"""
    tfile = template or STYLES[style][0]
    new = _read(game_logic, tfile)
    specs = ed.decompose(new)
    if rename: _rename_game_flags(new, specs, rename)      # (the game's own `TBox_On` was shared by every copy: one chest done anywhere, or in an earlier play, made every copy "cleared", i.e. there from the start)
    nested = next(s for s in specs if s.head[6] & 2)
    ni = specs.index(nested)
    base = len(specs)
    members = add_sources(game_logic, new, specs, sources)
    on = join_sources(game_logic, new, specs, members, combine, latch, groups, join)
    gone = None
    if gone_groups:      # (A CHEST THAT DISAPPEARS (oot/multi.py OFF_THENS "chest_disappear"): `gone_groups` index `members` as `groups` do; joined the same way, ANY or ALL. It goes
        # into the prefab's `PrefabAllDelete` below, the input the game drives from a saved flag in 59 of its calls. `gone_flag`: "Stays done", gone for good)
        gone = join_sources(game_logic, new, specs, members, "or", False, gone_groups, gone_join)
        if gone_flag:
            flag_write(game_logic, new, specs, gone, gone_flag)
            gone = combiner(game_logic, new, specs, [gone, flag_read(game_logic, new, specs, gone_flag)], "or")
    if stay_flag:      # ("Stays done", signal layer: the chest's cause is written to a saved flag and read back, so the chest is there again after leaving and after a reboot)
        flag_write(game_logic, new, specs, on, stay_flag)
        on = combiner(game_logic, new, specs, [on, flag_read(game_logic, new, specs, stay_flag)], "or")
    finished = (ni, "EventFinish")
    if scene: ed.connect(new, specs, ni, "EventRequestTrigger", on[0], on[1])
    else:
        ed.set_const(new, nested, "EventRequestTrigger", 0)
        ed.refresh_links(new, specs, ni)
        finished = combiner(game_logic, new, specs, [finished, on], "or")
        for ri, nm in _readers(new, specs, ni, "EventFinish", base): ed.connect(new, specs, ri, nm, finished[0], finished[1])      # (the room's flag writers: Spirit room 7's TBox_On, Ganon room 8's two)
        cur = _source(new, specs, ni, "Clear")
        clear = combiner(game_logic, new, specs, [cur, on], "or") if cur else on
        ed.connect(new, specs, ni, "Clear", clear[0], clear[1])
    if opened_flag or opened_signal:
        outs = [new.s(U32.unpack_from(e, 0)[0] & 0x7fffffff) for e in nested.outs[1]]
        opened = next((o for o in ("TBoxOpen", "BoxIsOpne", "BoxIsOpen") if o in outs), None)      # (the game's own spelling: `BoxIsOpne` in the Spirit Temple room 7 module, `TBoxOpen` in Gerudo Training Ground room 7's)
        if opened is None: raise ainb.AinbError("the chest module has no 'opened' output (%s)" % outs)
        op, rd = (specs.index(nested), opened), None
    if opened_flag:      # (an opened chest is gone when Link comes back: its TBoxOpen, ten seconds later (the item is long taken), raises a flag that deletes the prefab (`PrefabAllDelete`). Not seen in the game)
        late = delay_of(game_logic, new, specs, op, 300.0)
        flag_write(game_logic, new, specs, late, opened_flag)
        rd = flag_read(game_logic, new, specs, opened_flag)
        dl = combiner(game_logic, new, specs, [rd, gone], "or") if gone else rd      # (and taken away by a wire: chest_disappear)
        ed.connect(new, specs, specs.index(nested), "PrefabAllDelete", dl[0], dl[1])
    elif gone: ed.connect(new, specs, specs.index(nested), "PrefabAllDelete", gone[0], gone[1])
    if opened_signal:      # (THE CHEST IS ALSO A WHEN, signal layer: the chest prefab's "opened" output is its ActorLogicTreasureBox's OpenState, passed out
        # (Gimmick_TreasureBoxAppear_Fall_c6e5 el 8, _Magic_03_40d1 el 10 [files]), the output a placed chest's source reads. Written as a level signal, as step 3
        # writes one: on while the chest is open, or once it has been opened (the opened flag: the chest is gone after a load, its opening is not)
        sig = combiner(game_logic, new, specs, [op, rd], "or") if rd else op
        flag_write(game_logic, new, specs, sig, opened_signal)
        flag_clear(game_logic, new, specs, invert(game_logic, new, specs, sig), opened_signal)
    if finish_flag: flag_write(game_logic, new, specs, finished, finish_flag)      # (signal layer: the chest's own EventFinish raises a flag, GTG room 7's order: the walls wait for it; no scene: when it is made)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


DOOR_SET = re.compile(r"SwitchShutter\w*WithLockSet\w*\.logic\.module$")


LOGIC_FPS = 60.0      # (the logic modules' frames per second. [program] HoldGeneralDelayBool's update (vtable 0x4b8ef10 slot 40, fn 0x5f1660) compares a float counter with its Frame input and, while short, calls 0x5ed3d0, which adds the engine's frame-time block's delta (the object at 0x4e94b20, built by 0xf91d40 with delta 1.0, 1/60 s, 60.0 fps): 1.0 a frame at 60 a second. The Wait node and your cutscene's shots count it too (signals.py; oot/cutscene.py FPS 60 for the event flow). Not timed in the game yet: card WT1)
CAMERA_LEAD = 120.0      # (frames, 2 seconds. THE FOCUS CUTSCENE RULE, a design decision 2026-11-14: the camera always gets 2 seconds to arrive,
#                           then the shutters drop or the action plays. The signal starts the camera moment; what the wire does happens CAMERA_LEAD later, whether or not the moment played: the camera is
#                           decoration, never a condition. Once the moment has finished (its `hold` flag) the action follows its signal at once: no wait, no replay on return)


def arrival_gates(game_logic, new, specs, out, arr):
    """[(element, output)] for each group of arrival points (`arr` {"groups": [[zone source ids]], "window": frames}, oot/signals.py arrival_zones): on from the
    first frame Link is seen in one of the group's zones within `window` frames of the load, and kept; only the group he is seen in first, so of the requesters
    of one event, one by each group, one asks. Made of the game's own nodes: its area observers (`IsHit`), its delay (HoldGeneralDelayBool from the always-on node:
    the window) and its OR latch (latch_of). Groups never overlap (13.8 m apart at the nearest, zones 6 m round), so two are never first together"""
    win = invert(game_logic, new, specs, delay_of(game_logic, new, specs, const_true(game_logic, new, specs), float(arr["window"])))
    seen = []
    for g in arr["groups"]:
        hit = out[g[0]] if len(g) == 1 else combiner(game_logic, new, specs, [out[z] for z in g], "or")
        seen.append(combiner(game_logic, new, specs, [hit, win], "and"))
    if len(seen) == 1: return [latch_of(game_logic, new, specs, seen[0])]
    any_ = latch_of(game_logic, new, specs, combiner(game_logic, new, specs, seen, "or"))
    first = invert(game_logic, new, specs, delay_of(game_logic, new, specs, any_, 1.0))      # (on until the frame after Link is first seen: the first frame only)
    return [latch_of(game_logic, new, specs, combiner(game_logic, new, specs, [s, first], "and")) for s in seen]


def play_event(game_logic, new, specs, req_id, sig, hold=()):
    """the game's event requester `req_id` started by the signal `sig`, not again once a `hold` flag says it has played (its `EventFinish` writes them): camera_first's
    start, with nothing waiting on it. -> the requester's element index"""
    specs.append(slot(game_logic, new, "eventreq", req_id))
    ri = len(specs) - 1
    start = sig
    if hold:
        held = combiner(game_logic, new, specs, [flag_read(game_logic, new, specs, f_) for f_ in hold], "or")
        start = combiner(game_logic, new, specs, [sig, invert(game_logic, new, specs, held)], "and")
    ed.connect(new, specs, ri, "EventRequestTrigger", start[0], start[1])
    for f_ in hold: flag_write(game_logic, new, specs, (ri, "EventFinish"), f_)
    return ri


def camera_first(game_logic, new, specs, cam_id, sig, hold=(), lead=None):
    """(element, output) of the signal `sig` AFTER the camera moment: the game's event requester `cam_id` is started by `sig` (not again once a `hold` flag says it has
    played; its `EventFinish` writes those flags), and the result turns on CAMERA_LEAD frames after `sig` (at once when a hold flag is already set)."""
    specs.append(slot(game_logic, new, "eventreq", cam_id))
    ri = len(specs) - 1
    start, held = sig, None
    if hold:
        reads = [flag_read(game_logic, new, specs, f_) for f_ in hold]
        held = combiner(game_logic, new, specs, reads, "or")
        start = combiner(game_logic, new, specs, [sig, invert(game_logic, new, specs, held)], "and")
    ed.connect(new, specs, ri, "EventRequestTrigger", start[0], start[1])
    for f_ in hold: flag_write(game_logic, new, specs, (ri, "EventFinish"), f_)
    # (`lead`: frames from the wire's own Focus setting, trigger.CAMERA_LEAD; None: the 2 seconds seen in testing; under one frame: at the same moment as the camera)
    lead = CAMERA_LEAD if lead is None else float(lead)
    late = delay_of(game_logic, new, specs, sig, lead) if lead >= 1.0 else sig
    if held is None: return late
    return combiner(game_logic, new, specs, [late, combiner(game_logic, new, specs, [sig, held], "and")], "or")


def make_doorset_module(game_logic, name, template, sources=(), combine="and", latch=False, groups=None, join="or", stay_flag=None, rename=None, lock_sources=(), lock_groups=None, lock_join="or",
                        starts_locked=False, camera=None, lock_camera=None, through=None):
    """A door set's module (oot/doorset.py): a copy of the game room's module `template`, whose one call of the game's lock set (`DungeonSwitchShutter...WithLockSet`)
    gets its lock inputs `LockPlusZ` and `LockMinusZ` (the bars, on both sides) from how the door STARTS and its two kinds of wire (`sources`: "Unlock when";
    `lock_sources`: "Lock when"). The door follows its LATEST Lock or Unlock (lock_state; it was Unlock beats Lock until 2026-11-24):
      starts locked                     locked <- NOT unlock OR (lock AND a Lock came last) (a constant 1 with no unlock wire: a lock wire alone has nothing to add,
                                        the caller leaves it out): barred, open at the unlock, barred again by a later lock
      starts unlocked, lock wires       locked <- lock AND (NOT unlock OR a Lock came last) (lock alone with no unlock wire): open, barred once the lock signal
                                        comes, open at the unlock signal, barred again by a later lock (a room that shuts behind Link until its enemies are beaten)
      starts unlocked, no lock wire     both locks a constant 0 and both sides WITHOUT bars (`InvalidLatticePlusZ` / `MinusZ` 1): a plain sliding door (the
                                        caller leaves an unlock wire out: there is nothing to unlock)
    Every game flag the room's module names is renamed (`rename`). The lock signal is never saved: at a load the door is as it starts and its kept Unlocks say.
    `camera` / `lock_camera` {"id": the event requester's reference id, "hold": a saved flag}: the Focus cutscene on the unlock / the lock wires (`camera_first`: the
    game's camera moment starts at the signal, the bars lift or drop CAMERA_LEAD frames later; as the game's Dodongo's Cavern room 01 starts its
    `Gimmick_FocusOnGimmick_Basic` from its switch).
    A wire's Wait node, or a Focus node's (your cutscene's) shot of the door, is in that wire's group (`groups` / `lock_groups`, join_sources' wait_of): the door
    unlocks / locks that long after the signal, at once when the saved flag `held` says the cutscene has played (the same `HoldGeneralDelayBool` the other objects
    wait on: make_multi_module's `delay` / `held`).
    `through`: a flag the module sets once Link goes through the door (the Door opened Trigger, trigger.py DOOR): the lock set's `IsPlayingEvent`, which the game's own
    rooms read off it (Ice Cavern room 04: the White Wolfos appear; Dodongo's Cavern's mini-boss rooms: the Lizalfos; Jabu-Jabu room 09: a flag 160 frames later; Forest
    Temple room 08: its `_IN` flag), written with the game's `TriggerGameDataSetBoolTrue`: it stays set until the signal is reset."""
    new = _read(game_logic, template)
    specs = ed.decompose(new)
    door = [i for i in range(len(specs)) if DOOR_SET.search(ed.element_name(new, specs[i]))]
    if len(door) != 1: raise ainb.AinbError("%s calls the lock set %d times" % (template, len(door)))
    door = door[0]
    if rename: _rename_game_flags(new, specs, rename)
    if starts_locked or lock_sources:
        on = lk = None
        on_parts, lk_parts = [], []      # (each wire's own signal: a second wire into a slot that is on already is still a new Unlock / Lock, lock_state)
        if sources:
            on = join_sources(game_logic, new, specs, add_sources(game_logic, new, specs, list(sources)), combine, latch, groups, join, parts=on_parts)
            if stay_flag:      # ("Stays done": the cause is written to a saved flag and read back, as a gate's and a lift's is)
                flag_write(game_logic, new, specs, on, stay_flag)
                on = combiner(game_logic, new, specs, [on, flag_read(game_logic, new, specs, stay_flag)], "or")
        if camera and on is not None: on = camera_first(game_logic, new, specs, camera["id"], on, (camera["hold"],), camera.get("lead"))
        if lock_sources: lk = join_sources(game_logic, new, specs, add_sources(game_logic, new, specs, list(lock_sources)), "and", False, lock_groups, lock_join, parts=lk_parts)
        if lock_camera and lk is not None: lk = camera_first(game_logic, new, specs, lock_camera["id"], lk, (), lock_camera.get("lead"))      # (no hold: the lock is never kept, and the bars drop again every time)
        lock = lock_state(game_logic, new, specs, on, lk, on_parts, lk_parts, starts_locked)      # (its LATEST Lock or Unlock: Unlock wins a tie and the load)
        for k in ("LockPlusZ", "LockMinusZ"):
            if isinstance(lock, int): ed.set_const(new, specs[door], k, lock)      # (1: locked, and nothing unlocks it)
            else: ed.connect(new, specs, door, k, lock[0], lock[1])
        for k in ("InvalidLatticePlusZ", "InvalidLatticeMinusZ"): ed.set_const(new, specs[door], k, 0)
    else:
        for k in ("LockPlusZ", "LockMinusZ"): ed.set_const(new, specs[door], k, 0)
        for k in ("InvalidLatticePlusZ", "InvalidLatticeMinusZ"): ed.set_const(new, specs[door], k, 1)
    if through: flag_write(game_logic, new, specs, (door, "IsPlayingEvent"), through)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def make_platform_module(game_logic, name, sources, combine="and", latch=False, groups=None, join="or", stay_flag=None, rename=None, camera=False):
    """Sources -> the Jabu-Jabu lift going down (make_lift_down_module, its trigger rewired to the sources). `camera` False (the default): the game's event
    `FocusOnGimmick_JabujabuLift` is NOT played (its camera is made for Jabu-Jabu's room: in the Forest Temple it flew out of the level, seen in testing 2026-11-13);
    the sources write the lift's two flags (LiftMoveDown, which the event's EventBool wrote, and _GimmickClear, which its EventFinish wrote) at once."""
    new = _read(game_logic, JABU_LIFT)
    specs = ed.decompose(new)
    nm = lambda i: ed.element_name(new, specs[i])
    lift = next(i for i in range(len(specs)) if nm(i) == "ActorLogicElevatorLift_A_00")
    flag = next(i for i in range(len(specs)) if nm(i) == "HoldGameDataGetBoolSimple"
                and new.s(U32.unpack_from(specs[i].ins[3][0], 12)[0]) == "InsideJabuJabuBelly_Room01_LiftMoveDown")
    era = next(i for i in range(len(specs)) if nm(i) == "ActorLogicEventRequestActor")
    by_event = [i for i in range(len(specs)) if nm(i) == "TriggerGameDataSetBoolTrue" and struct.unpack_from("<h", specs[i].ins[1][ed.input_index(new, specs[i], "IsDrive")], ed._src_at(1)[0])[0] == era]      # (the flag writes the event drove)
    base = len(specs)
    if rename: _rename_game_flags(new, specs, rename)      # (after the elements were found by their game names)
    on = join_sources(game_logic, new, specs, add_sources(game_logic, new, specs, sources), combine, latch, groups, join)
    if stay_flag:      # ("Stays done", signal layer: the cause is written to a saved flag and read back)
        flag_write(game_logic, new, specs, on, stay_flag)
        on = combiner(game_logic, new, specs, [on, flag_read(game_logic, new, specs, stay_flag)], "or")
    if camera: ed.connect(new, specs, era, "EventRequestTrigger", on[0], on[1])
    else:
        ed.set_const(new, specs[era], "EventRequestTrigger", 0)
        for i in by_event: ed.connect(new, specs, i, "IsDrive", on[0], on[1])
    ed.connect(new, specs, lift, "IsTargetFloor", flag, "Bool")
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name

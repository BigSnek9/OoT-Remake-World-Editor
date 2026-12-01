"""Pieces that break (a design decision, 2026-11-19).

FROM THE FILES (not seen in the game): every cracked wall and floor and every breakable rock the game wires into its logic is read through the slot class
`ActorLogicDeathProcComplete`: `Dead` when it breaks, `IsDeathProcedureComplete` once breaking is over. The game keeps one broken with a saved flag: the Desert
Colossus wall writes `WallCrack_Broke_DesertColossus_FairyFountain` from its slot and reads it back into the wall's `Logic_Delete`, so it is gone after a load.

What the editor makes of it:
- the When kind "broken" (oot/trigger.py), source kind "bombed" (oot/ainb_gen.py SLOT_PROTOS), set off once breaking is over;
- a piece the level does not already run (every one you place): the source module keeps it broken with a saved flag of ours, as the Colossus wall (signals.py);
- a piece the game's own logic runs: our wire reads the flag the game's module writes when it breaks (`game_flag`), the game's memory kept; one whose module
  writes none is refused, plainly.
"""
import os
import struct

TYPES = ("WallCrack", "Obj_BrokenRock_A_01", "Obj_BrokenRock_A_02", "Obj_Goron_BrokenRock_A_01", "Obj_DeathMtTrail_BrokenRock_A_01",
         "Obj_DodongoCave_CrackWall_A_01", "Obj_DodongoCave_CrackWall_A_02", "Obj_DodongoCave_CrackFloor_A_01", "Obj_FireTemple_CrackWall_A_01",
         "Obj_FireTemple_CrackFloor_A_01", "Obj_WaterTemple_CrackWall_A_01", "Obj_ShadowTemple_CrackWall_A_02", "Obj_ShadowTemple_CrackWall_A_03",
         "Obj_SpiritTemple_CrackWall_A_01", "Obj_SpiritTemple_CrackWall_A_02", "Obj_DesertColossus_CrackWall_A_01", "Obj_GerudoTrainingGround_CrackWall_A_01",
         "Obj_CrumblingGanonCastle_CrackWall_A_01")

_mods = {}      # module file name -> (ainb, specs) or None: the game's modules do not change, read once


def _module(game, name):
    if name not in _mods:
        _mods[name] = None
        p = os.path.join(game.folder, "romfs", "Logic", name)
        if os.path.exists(p):
            from . import ainb, ainb_edit as ed
            with open(p, "rb") as f: a = ainb.parse(f.read())
            _mods[name] = (a, ed.decompose(a))
    return _mods[name]


def _reaches(sp, j, target, depth=0):
    """does element j's value come from element `target` (through up to 3 operators, multi inputs too)"""
    if j == target: return True
    if depth > 3 or j < 0: return False
    s = sp[j]
    for e in s.ins[1]:
        x = struct.unpack_from("<h", e, 4)[0]
        if x >= 0 and _reaches(sp, x, target, depth + 1): return True
        if x <= -100:
            base, cnt = -100 - x, struct.unpack_from("<h", e, 6)[0]
            if any(_reaches(sp, struct.unpack_from("<H", m, 0)[0], target, depth + 1) for m in s.multi[base:base + cnt]): return True
    return False


def game_flag(game, lay, h):
    """the saved Bool the level's own module writes when piece `h` breaks, or None"""
    from . import ainb_edit as ed
    from .ainb import U32
    for gw in ("Static", "Dynamic"):
        for g in (lay.root.get(gw) or {}).get("AiGroups", []) or []:
            for r in g.get("References", []) or []:
                if r.get("Id") == "AiGroup" or r.get("Reference") is None or int(r["Reference"]) != h: continue
                m = _module(game, str(g.get("Logic", "")).rsplit("/", 1)[-1][:-len(".ain")] + ".ainb")
                if m is None: return None
                a, sp = m
                slot = next((i for i, s in enumerate(sp) if any(a.s(U32.unpack_from(p, 0)[0]) == "InstanceName" and a.s(U32.unpack_from(p, 8)[0]) == r.get("Id") for p in s.props[3])), None)
                if slot is None: return None      # (its slot is in a nested module: not followed)
                for s in sp:
                    if ed.element_name(a, s) != "TriggerGameDataSetBoolTrue": continue
                    for e in s.ins[1]:
                        if a.s(U32.unpack_from(e, 0)[0]) == "IsDrive":
                            x = struct.unpack_from("<h", e, 4)[0]
                            if x >= 0 and _reaches(sp, x, slot):
                                return next(a.s(U32.unpack_from(q, 12)[0]) for q in s.ins[3] if a.s(U32.unpack_from(q, 0)[0]) == "GameDataNameBool")
                return None
    return None

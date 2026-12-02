"""The signal layer (MAKER 38; tasks/SIGNAL_LAYER.md). OFF unless ZMAKER_SIGNALS=1: the old path (oot/multi.py `build_component`, oot/logic_general.py) stays the default until the golden boot passes on this one.
NOTHING HERE HAS BEEN SEEN IN THE GAME: every mark of the layer starts as "not seen".

The rule: no piece is wired to another piece. A SOURCE module (one per source piece, in its own AI group) writes ONE saved flag, its signal; a TARGET module (one per target piece, its own group) reads signals.
Groups talk only through flags, the game's own way (an actor sits in ONE group; GTG room 7 does it all through flags). ALL / ANY / Off beats On / the latch are computed in the TARGET module over the flag reads.

  source (not an enemy)  module: the source slot (a hit switch, a plate, a Trigger Box ...) -> [latched when a Trigger Box fires "once"] -> `TriggerGameDataSetBoolTrue` AND `TriggerGameDataSetBoolFalse` (NOT it):
                         a LEVEL signal, the flag follows the source (the game's own pair, Forest Temple room 00 `AppearWolfos`; the flag row copies that one: ResetTypeValue 9, progress.sav)
  enemy (target + source) ONE module holding every enemy of the component, the shape of Gerudo Training Ground room 7 WHOLE: `Logic_Create` <- OR of the appear signals' flag reads (1 when nothing wires it),
                         `Logic_Delete` <- the cleared flag read, `RespawnTrigger` 0; the enemies' `Dead` -> AND -> `HoldGeneralDelayBool` 300 frames -> `TriggerGameDataSetBoolTrue` of the wire's cleared flag
  fire wall (target)     module: present from the load (`Logic_Create` 1), `ForceControl` 1, `Burn` <- (on AND NOT off) of the flag reads, `Logic_Delete` <- the off flag read (GTG room 7 el 12-17)
  gate (target)          module: `Open` <- (on AND NOT off) of the flag reads (+ the saved memory of the wire when "Stays done")

LEFT OUT of the game's shape, each with its reason (SIGNAL_LAYER.md): the `ActorLogicEnemyCounter` + its placement Links (its Finish / Logic_Create come from the door locks this build has none of, and nothing reads its
outputs); `RespawnTrigger` as a pulse (Forest Temple room 00 only: a wave that comes back when Link re-enters; the encounter must stay defeated); the chest's `EventFinish` into the delay OR and the door `LockMinusZ`
(no chest, no doors in these scenes).

Supported (what the five scenes of tasks/specs/signal_sheet.json need): When = hit switch / floor plate / pressure plate / Trigger Box (near) / enemies defeated; Then = gate opens, fire wall turns on / off, enemy appears.
A SOUND (WR-11, `play_jingle`): a Then with no target piece; the game's puzzle jingle is added to the module of the wire's first source (step 5b, ainb_gen.play_jingle).
Anything else raises `Unsupported` BEFORE anything is changed and the caller builds the component the old way (info `signal-layer-fallback`).
"Stays gone" on an enemy (its own Dead kept in a saved flag) is built here since 2026-11-14: refusing it sent a whole encounter the old way, and its wall never went out."""
import os

from . import byml, lift, savedflags, trigger
from .build import ChangeError, ClashError, W, hexh, mod_key, parse_hash

# (an enemy that vanishes and a gate that closes since 2026-11-24, a design decision: every node and object type takes such links. They were left to
# the older wiring, so a chain with one of them lost its Waits, its Focus shots and anything else only this layer builds. Built as the older wiring builds them, in the
# same module maker: the enemy's `Logic_Delete`, the gate's `Open` <- (open) AND NOT (close))
SUPPORTED_THENS = ("gate_open", "enemy_appear", "firewall_on", "firewall_off", "chest_appear", "platform_start", "door_unlock", "door_lock", "seal_on", "seal_off", "box_on", "rupeegate_on",
                   "enemy_disappear", "gate_close",
                   "ladder_fall", "ladder_up", "log_fall", "torch_light", "torch_out", "box_off", "rupeegate_off", "platform_stop", "chest_disappear")      # (ladder_up: a fallen ladder sent back up, multi.OFF_THENS. chest_disappear: the chest's prefab taken away, oot/multi.py OFF_THENS. platform_stop: a lift switched off again, oot/lift.py. torch_out, box_off, rupeegate_off: the Off of each, multi.OFF_THENS. ladder_fall / log_fall: oot/falls.py, torch_light: a torch lit from a wire, multi.TORCH_THENS. rupeegate_on: a Silver Rupee Gate that appears from a wire, rupee_gates. box_on: a Trigger Box that appears later, below. door_unlock / door_lock: a sliding door's bars, oot/doorset.py; a hinged door stays on the old path)
# SEEN through the layer (game test batch 67, 971e0a9: a crystal -> signal -> a gate; the play test of 2026-11-13, PlayNext_Encounter_Signals: the Forest Temple fire wall out when both enemies are defeated, enemies with the room check on, a
# floor plate -> a gate that stays done, defeated enemies that stay gone): a wire is seen when its When is one of these and its Then is one of these
# + the play test of 2026-11-13, PlayNext_Encounter_Signals passed every step (the chest from the defeated pair, the wall out, the plate -> gate, the switch stays pressed, the gate stays open, the enemies stay gone, the opened chest gone on return) and
# PlayNext_Corridor_Scenes steps 1-4 (a Trigger Box lights a wall and makes a Wolfos spring out, a crystal puts the wall out, the kill gives the chest with its own cutscene)
SEEN_WIRES = {("hit", "gate_open"), ("floor", "gate_open"), ("enemy", "firewall_off"), ("enemy", "chest_appear"), ("area", "enemy_appear"), ("area", "firewall_on"), ("hit", "firewall_off")}
SUPPORTED_SOURCES = ("hit", "floor", "eye", "candle", "hammer", "stepoff", "jabustep", "silvereye", "solar", "stepon", "area", "enemy", "chest", "bombed", "athit",
                     "slidedoor", "doorpass")      # (a door Link goes through, trigger.py DOOR: logic_general.door_source_kind)
DELAY_FRAMES = 300.0          # (GTG room 7's `Frame` between the Dead AND and the cleared flag; kept whole until a scene shows it can go)
DELAY_SHORT = 30.0            # (no chest waits on the same enemies: nothing to wait for, so the cleared flag follows the kill by about half a second. Seen in testing 2026-11-13: gates opened very late after a kill)
UNTESTED = ("signal-untested", "Made with the signal layer (one flag per source, one module per object): built from the game's own parts and the shape of Gerudo Training Ground room 7, not yet seen working in the game")


# SEAL BARS WITH NO ENEMY (seen in testing, 2026-11-14: bars wired to a floor switch and a crystal switch did not appear). Read from the game: all 71 of its counters are linked
# (`Reference`) to at least one enemy (1 to 9), none to anything else, and a counter needs no logic at all to work (the Wolfos stage has one in no group): it counts its own
# enemies, and deletes itself when none is left. Since 2026-11-17 (a design decision: bars need not wait for enemies to be killed) such bars are held up by a hidden actor of their own
# (multi.seal_holder) and go when an Open wire says so. Seen in the game 2026-11-25 (experiments/logic_ingame.py seal_box_open: they stood and stopped Link, and a
# Trigger Box alone opened them); said in the build log as information
SEAL_NO_ENEMY = ("These Seal Bars have no enemy, so a hidden actor holds them up until a wire opens them.")


def _door_wall(lay, a):
    """the push wall (PushAirWall_DoorFront) a hinged door links to and no group of the level runs yet, or None: it is booted from the door's `IsPushMinusZ` /
    `IsPushPlusZ` in the door's module, as every door set of the game does"""
    from . import logic_general as lg
    for l in a.get("Links") or []:
        dh = int(l["Dst"])
        d = lay.find(dh)[1]
        if d is not None and str(d["Gyaml"]).startswith("PushAirWall_DoorFront") and not lg._in_group(lay, dh): return dh
    return None


def _lead(w):
    """{"lead": frames} when a wire's Focus cutscene says how long after the camera starts the thing acts (then.camera_lead), else {} (the default 2 s: ainb_gen.CAMERA_LEAD)"""
    return {} if w.get("cam_lead") is None else {"lead": w["cam_lead"]}


class Unsupported(Exception):
    """this component has something the layer does not build yet: the old path takes it"""


CAMERA_AT = {"shutter": "gate", "firewall": "fire wall", "seal": "seal bars", "door": "door", "enemy": "enemy", "ladder": "ladder", "fallfloor": "log", "torch": "torch"}      # (the build log's words for what a Focus cutscene looks at)

def lone_seals(b, lay, touched, made, warn):
    """after all changes: every Seal Bars piece the document added that no wire or group drives gets its own module, so it is driven as the game drives its own (a
    counter with `Logic_Create` 1 and no `Finish`: bars that are always there). The log lines. Not seen in the game."""
    from . import logic_general as lg, multi
    from .ainb_gen import make_multi_module
    out = []
    for h, what in list(touched.items()):
        if what != "add": continue
        w, a = lay.find(h)
        if a is None or not multi.is_seal(a["Gyaml"]) or "Static" not in lay.root or lg._in_group(lay, h): continue
        tid = f"Target_{hexh(h)[-6:]}"
        mname = multi._name(b, lay, f"seal{h:x}")
        hold = multi.seal_holder(b, lay, h, a, made, warn, touched)      # (no enemy: held up by its own hidden anchor)
        moved = lg._to_static(lay, [(h, w, a), (hold,) + lay.find(hold)], touched)
        data, rel = make_multi_module(lg._logic(b), mname, {"sources": [], "targets": [{"id": tid, "kind": "seal", "on": [], "off": [], "create": "always"}], "exports": []})
        b.extra_files[rel] = (data, None, None)
        group = b.fresh_hash(lay, f"{mname}#group", made)
        made[f"{mname}#group"] = group
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mname, mname),
                                                           "References": [{"Id": tid, "Path": tid, "Reference": byml.U64(h)}]})
        warn.append(W("info", "seal-held", SEAL_NO_ENEMY, set=lay.id, hash=h))
        out.append(f"{a['Gyaml']} {hexh(h)}: seal bars with no wires and no enemy, held by anchor {hexh(hold)} (module {mname})" + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
    return out


def lone_barred_doors(b, lay, touched, made, warn):
    """after all changes: every hinged door the document added that is Barred (its `starts` setting, oot/options.py) and that no wire runs gets its own module: Link
    can't open it (`DoSendAttention` 0, ainb_gen.SLOT_PROTOS "door"), its push wall booted from it as every door set of the game does. The log lines. Not seen in the game"""
    from . import logic_general as lg, multi
    from .ainb_gen import make_multi_module
    out = []
    for h, what in list(touched.items()):
        if what != "add": continue
        w, a = lay.find(h)
        if a is None or str(a["Gyaml"]) not in lg.DOORS or "Static" not in lay.root or lg._in_group(lay, h): continue
        if multi.state(b, lay, h, "starts", "unlocked") != "locked": continue
        tid = f"Target_{hexh(h)[-6:]}"
        target, pieces, refs = {"id": tid, "kind": "door", "on": [], "off": [], "starts": "locked"}, [(h, w, a)], [(tid, h)]
        wh = _door_wall(lay, a)
        if wh is not None:
            target["wall"] = f"Wall_{hexh(wh)[-6:]}"
            pieces.append((wh,) + lay.find(wh)); refs.append((target["wall"], wh))
        mname = multi._name(b, lay, f"barred{h:x}")
        moved = lg._to_static(lay, pieces, touched)
        data, rel = make_multi_module(lg._logic(b), mname, {"sources": [], "targets": [target], "exports": []})
        b.extra_files[rel] = (data, None, None)
        group = b.fresh_hash(lay, f"{mname}#group", made)
        made[f"{mname}#group"] = group
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mname, mname),
                                                           "References": [{"Id": i, "Path": i, "Reference": byml.U64(x)} for i, x in refs]})
        warn.append(W("info", "door-barred", "This door is Barred and nothing opens it: Link can't go through it. Wire something to open it.", set=lay.id, hash=h))
        out.append(f"{a['Gyaml']} {hexh(h)}: barred, nothing opens it (module {mname})" + (" with its push wall" if wh is not None else "") + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
    return out


# THE SILVER RUPEE GATE (a design decision, 2026-11-14: a gate that appears and locks, with silver rupees; each one picked up fills one of the
# marks on the gate, and when all are collected the gate opens). Read from the game, all 17 of its gates (`Obj_silverRupeeCounter`, `_02` to `_06`; four models): each is
# linked (`Reference`) to exactly 5 `Obj_RupeeToken_Silver` and to nothing else, each sits in the Static file with its rupees, and each is in a logic group whose
# `ActorLogicRupeeCounter` is fed `Start`, `TokenVisible` and `Vanish` (oot/ainb_gen.py SLOT_PROTOS "rupeegate"). So a gate of the user's gets the same three things from the
# build, with no wire: its links, its place in the Static file, and a module of its own. WHICH rupees are a gate's: the silver rupees the document added that are nearer to it
# than to any other gate the document added (the game says it with the link; the editor has no wire for it yet). Not seen in the game.
RUPEE_GATE_PREFIX, SILVER_RUPEE, RUPEE_GATE_GAME_COUNT = "Obj_silverRupeeCounter", "Obj_RupeeToken_Silver", 5
RUPEE_GATE_TYPES = ("Obj_silverRupeeCounter", "Obj_silverRupeeCounter_02", "Obj_silverRupeeCounter_03", "Obj_silverRupeeCounter_04", "Obj_silverRupeeCounter_05", "Obj_silverRupeeCounter_06")      # (the game's six; the kit's four tiles are the four models)
# THE LOOK WHEN IT OPENS, A TICK ON EVERY GATE (a design decision, 2026-11-15: a toggle on every Silver Rupee Gate: when it opens, the Focus
# cutscene plays and the camera moves over to the gate). Every one of the game's gates has it (its `AllGet` starts an event requester), so it is on unless the gate's card says "off" (`open_camera`, the
# editor's own setting, oot/options.py). Off: the gate goes RUPEE_GATE_OPENS_AFTER frames after the last rupee, with no camera.
RUPEE_OPEN_CAMERA = "open_camera"
RUPEE_GATE_NONE = ("This Silver Rupee Gate has no Silver Rupee of its own, so it will not show in the game (a gate with no rupees was seen not to appear). "
                   "Place Silver Rupees near it, or give some of them its Set.")
# A SET ON THE RUPEES ALONE (a play test of 2026-11-15, read from its saved level: rupees in Sets A to D, a Set on only two of the four gates; the two gates with no
# Set got no rupee and did not spawn). A Set keeps its rupees together: the gate with that Set takes them; when no gate has it, they go, all of them, to the nearest gate
# that has no Set and no other Set's rupees. So giving each gate's five rupees a Set of their own is enough.
RUPEE_SET_NEAREST = "No Silver Rupee Gate has Set %s, so its rupees went together to the nearest gate with no Set."
RUPEE_GATE_COUNT = "This Silver Rupee Gate has %d silver rupees. Every one of the game's own has five (the gate has five marks): another count was never seen."
RUPEE_NO_GATE = "This Silver Rupee has no Silver Rupee Gate in its area: it is only a rupee to pick up."
RUPEE_SET_NO_GATE = "This Silver Rupee is in Set %s, and no Silver Rupee Gate in its area has that set: it is only a rupee to pick up."
RUPEE_SET_TWICE = "Two Silver Rupee Gates here have Set %s. The set's rupees go to the nearer of the two."
# TWO GATES (seen in testing, 2026-11-14: all gates were tied together and opened once all silver rupees were collected, whichever gate they belonged to). The first build linked a
# gate to its rupees and left the rupees in no module. The game never does that: each of its gates has its five rupees as members of the gate's own module (`ActorLogicSimpleActor`,
# `Logic_Create` 1), and the one room with two gates (the Gerudo Training Ground's room 2) has a nested module per gate, each with its own five. So a gate's rupees are members
# of its module here too. Whether that is what keeps two gates apart is not seen in the game: card G3.


def is_rupee_gate(typ): return str(typ).startswith(RUPEE_GATE_PREFIX)


def rupee_gates(b, lay, touched, made, warn):
    """after all changes: every Silver Rupee Gate the document added gets its rupees (the added Silver Rupees nearest to it), as the game ties its own: a `Reference` link from the gate
    to each, gate and rupees in the Static file, and a module of its own (up from the load, its rupees shown, gone when all are collected). The log lines. Not seen in the game."""
    from . import logic_general as lg, multi
    from .ainb_gen import make_multi_module
    gates, rupees, out = [], [], []
    b._sig_lay = lay      # (the saved flags of this layout: _flag)
    for h, what in sorted(touched.items()):
        if what != "add": continue
        w, a = lay.find(h)
        if a is None: continue
        if is_rupee_gate(a["Gyaml"]) and "Static" in lay.root and not lg._in_group(lay, h): gates.append((h, w, a))
        elif str(a["Gyaml"]) == SILVER_RUPEE: rupees.append((h, w, a))
    at = lambda a: [float(v) for v in (a.get("Translate") or [0.0, 0.0, 0.0])]
    far = lambda p, q: sum((x - y) ** 2 for x, y in zip(p, q))
    of = lambda h: multi.state(b, lay, h, "rupee_set", None)      # (a Set picked by hand on the piece's card: oot/options.py RUPEE_SETS)
    mine = {h: [] for h, _, _ in gates}
    by_set = {}
    for g in gates:
        if of(g[0]): by_set.setdefault(of(g[0]), []).append(g)
    for s, gs in sorted(by_set.items()):
        if len(gs) > 1: warn.append(W("info", "rupee-set-twice", RUPEE_SET_TWICE % s.upper(), set=lay.id, hash=gs[0][0]))
    free = [g for g in gates if not of(g[0])]      # (a gate with a set takes that set's rupees only)
    groups, loose, taken = {}, [], set()
    for r in rupees: (groups.setdefault(of(r[0]), []) if of(r[0]) else loose).append(r)
    for s, rs in sorted(groups.items()):
        if s in by_set:
            for r in rs: mine[min(by_set[s], key=lambda g: far(at(g[2]), at(r[2])))[0]].append(r)
            continue
        pool = [g for g in free if g[0] not in taken]      # (a Set no gate has: its rupees stay together, at the nearest gate with no Set that no other Set took)
        if not pool:
            for r in rs: warn.append(W("warning", "rupee-set-no-gate", RUPEE_SET_NO_GATE % s.upper(), set=lay.id, hash=r[0]))
            continue
        mid = [sum(at(r[2])[i] for r in rs) / len(rs) for i in range(3)]
        g = min(pool, key=lambda g: far(at(g[2]), mid))
        taken.add(g[0])
        mine[g[0]].extend(rs)
        warn.append(W("info", "rupee-set-nearest", RUPEE_SET_NEAREST % s.upper(), set=lay.id, hash=g[0]))
    for r in loose:
        pool = [g for g in free if g[0] not in taken]
        if not pool:
            warn.append(W("info", "rupee-no-gate", RUPEE_NO_GATE, set=lay.id, hash=r[0]))
            continue
        mine[min(pool, key=lambda g: far(at(g[2]), at(r[2])))[0]].append(r)
    for h, w, a in gates:
        mineh = mine[h]
        have = {int(l.get("Dst", -1)) for l in a.get("Links", [])}
        for rh, _, _ in mineh:
            if rh not in have: a.setdefault("Links", []).append({"Dst": byml.U64(rh), "Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h)})
        tid, cam_id, up_id = f"Target_{hexh(h)[-6:]}", f"Cam_{hexh(h)[-6:]}", f"CamUp_{hexh(h)[-6:]}"
        mname = multi._name(b, lay, f"rupeegate{h:x}")
        as_int = lambda x: int(x, 16) if isinstance(x, str) else x
        target = {"id": tid, "kind": "rupeegate", "on": [], "off": [], "create": "always", "members": [f"Rupee_{hexh(rh)[-6:]}" for rh, _, _ in mineh]}
        cams = []      # ((slot id, hash)) of its event requesters
        # THE CAMERA LOOK AS THE GATE OPENS (a design decision, 2026-11-14: the same cutscene camera as the game's own gates): every one of the game's gates has an event
        # requester linked to it that its `AllGet` starts. Ours is the editor's Focus cutscene (multi._camera_actor: from the gate's Camera piece for "open", if it has one), played once.
        # A tick on the gate's card turns it off (RUPEE_OPEN_CAMERA)
        if multi.state(b, lay, h, RUPEE_OPEN_CAMERA, "on") != "off":
            cams.append((cam_id, as_int(multi._camera_actor(b, lay, f"rupeegate{h:x}", h, a, made, warn, touched, slot="open"))))
            target["camera_open"], target["hold_open"] = {"id": cam_id}, [_flag(b, f"rupeecam/{hexh(h)}")]
        # A GATE THAT APPEARS FROM A WIRE (multi.RUPEE_THENS; build_component handed its wires over): its `Start` is the wires' signal, the game's ExternalTrigger
        wired = getattr(b, "rupee_wired", {}).get((lay.id, h))
        if wired:
            target["on"] = wired["on"]
            if wired.get("on_needs"): target["on_needs"] = wired["on_needs"]
            if wired.get("off"):      # (GOES AWAY, rupeegate_off: its `Vanish` <- OR(the rupees' AllGet, the wire), as the game's gates vanish on their latched OR)
                target["off"] = wired["off"]
                if wired.get("off_needs"): target["off_needs"] = wired["off_needs"]
            if wired["camera"]:      # (the Focus cutscene as it appears: the camera first, the gate CAMERA_LEAD later; played once)
                cams.append((up_id, as_int(multi._camera_actor(b, lay, wired["camera"], h, a, made, warn, touched, wired["toward"]))))
                target["camera"], target["hold"] = {"id": up_id, **wired["lead"]}, [_flag(b, f"camdone/{hexh(h)}")]
        moved = lg._to_static(lay, [(h, w, a)] + mineh + [(ch,) + lay.find(ch) for _, ch in cams], touched)
        rids = [(f"Rupee_{hexh(rh)[-6:]}", rh) for rh, _, _ in mineh]
        data, rel = make_multi_module(lg._logic(b), mname, {"sources": list(wired["sources"]) if wired else [], "targets": [target], "exports": []})
        b.extra_files[rel] = (data, None, None)
        group = b.fresh_hash(lay, f"{mname}#group", made)
        made[f"{mname}#group"] = group
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mname, mname),
                                                           "References": [{"Id": tid, "Path": tid, "Reference": byml.U64(h)}] + [{"Id": i, "Path": i, "Reference": byml.U64(ch)} for i, ch in cams]
                                                                         + [{"Id": i, "Path": i, "Reference": byml.U64(rh)} for i, rh in rids]})
        if not mineh: warn.append(W("warning", "rupee-gate-no-rupee", RUPEE_GATE_NONE, set=lay.id, hash=h))
        elif len(mineh) != RUPEE_GATE_GAME_COUNT: warn.append(W("info", "rupee-gate-count", RUPEE_GATE_COUNT % len(mineh), set=lay.id, hash=h))
        out.append(f"{a['Gyaml']} {hexh(h)}: silver rupee gate linked to {len(mineh)} silver rupees (module {mname})" + ("; appears from a wire" if wired else "")
                   + ("" if target.get("camera_open") else "; no camera when it opens") + (f"; moved to Static: {', '.join(moved)}" if moved else ""))
    return out


def enabled(c=None):
    """THE LAYER IS THE DEFAULT (MAKER 38, after the play test of 2026-11-13). The old path stays behind a switch: ZMAKER_SIGNALS=0 in the environment (everything) or `"layer": "old"` on a trigger change (one wire); a
    component takes the layer only when EVERY wire of it does. A component the layer does not build yet (`Unsupported`) goes the old way with the info `signal-layer-fallback`"""
    if isinstance(c, dict) and c.get("layer") == "old": return False
    return os.environ.get("ZMAKER_SIGNALS") != "0"


def test_mode():
    """ZMAKER_TEST=1: the test-only sources (`test_onload` on a piece's add change) and the forced autosave (ZMAKER_TEST_AUTOSAVE=<frames>) are built. Never in a level a player plays"""
    return os.environ.get("ZMAKER_TEST") == "1"


def _flag(b, key, reset=None):
    """the saved Bool of `key` (named the same every build); `reset` the game's ResetTypeValue for a signal that resets (9, the `AppearWolfos` row), else the table's default (8)"""
    fl = savedflags.flag_name(savedflags.key(b), b._sig_lay.id, key, 0)
    if fl not in b.saved_flags: b.saved_flags.append(fl)
    if reset: b.__dict__.setdefault("flag_reset", {})[fl] = reset
    b.__dict__.setdefault("flag_info", {})[fl] = {"role": key.split("/")[0], "key": key, "reset": bool(reset)}      # (what the readout judges: oot/signals.py, experiments/signal_readout.py)
    return fl


LADDER_UP_ALONE = "This ladder only has a wire that sends it back up, and it is up from the load: nothing makes it fall, so nothing is built. Wire what makes it fall too."
LOAD_READ = "\0load"      # (what a "Link enters the area" wire reads in place of a flag: the game's always-on node, ainb_gen source kind "load")
# LINK ENTERS THE AREA AS A RISE: a jingle, Teleport Link and a repeating cutscene start when their signal turns on AFTER the load (ainb_gen.play_jingle, a cutscene's
# "rise": the signal AND a latch of NOT the signal), never for one already on then. The always-on node is on from the first frame, so a wire from Link entering the area goes
# through the game's delay node (HoldGeneralDelayBool, ainb_gen.delay_of) for LOAD_RISE frames first: off while its counter is short of Frame [program: its update,
# ainb_gen LOGIC_FPS], then on, so it rises once as Link arrives, each time he does. Not seen in the game
LOAD_RISE = 1.0
# A MODULE WITH NO PIECE (a jingle, an order or a cutscene's more Triggers from Link entering the area, a talk, a flag, Link's state or an enemy Trigger, with no
# requester of its own): the game runs a logic group only with a piece in it (0 of its 3,803 AiGroups has none). Its piece is a HOLDER, an `EventRequestActor` with no
# event whose slot never requests: the game's own [files: Graveyard_Adult UnderTheGrave_Prefab_6971, four `EventRequestActor`s with no `RequestEventName`, each a slot
# of the group's module with `EventRequestTrigger` a constant 0, Logic_Create 1], the actor that holds Seal Bars up (oot/multi.py seal_holder, seen in the game 2026-11-25)
HOLD_NAME = "LogicHold"


def module_holder(b, lay, key, at, made, warn, touched):
    """the holder of the module `key` (HOLD_NAME): added once per module and area set, in the Static file, at `at` (where Link arrives, or the told enemy). Its hash"""
    from . import multi
    k = f"{key}#hold@{lay.id}"
    if k not in made or lay.find(parse_hash(made[k], made))[1] is None:
        b._one(lay, {"op": "add", "type": multi.SEAL_HOLD_TYPE, "translate": [float(v) for v in at], "rotate": [0.0, 0.0, 0.0], "dynamic": {}, "file": "Static",
                     "name": HOLD_NAME}, k, made, warn, touched)
    return parse_hash(made[k], made)


def _at(a):
    """a piece's place; none written is the origin (the game's default: DreamWorld/EnemyMuseum has a StartPos with no Translate) [files]"""
    return [float(v) for v in a.get("Translate") or (0.0, 0.0, 0.0)]


def arrival(lay, touched):
    """(where Link arrives, its name) for something set off by Link entering the area: the set's arrival point (StartPos) nearest the middle of the pieces this level
    placed (a level is usually built where Link arrives), else the first one; with none, (the middle of the placed pieces or None, None)"""
    from .build import START_POS_TYPE
    mine = [_at(a) for h, how in touched.items() if how == "add" for a in [lay.find(h)[1]] if a is not None and a.get("Gyaml") != START_POS_TYPE]
    mid = [sum(p[i] for p in mine) / len(mine) for i in range(3)] if mine else None
    starts = [a for _, a in lay.actors() if a.get("Gyaml") == START_POS_TYPE]
    if not starts: return mid, None
    if mid: starts.sort(key=lambda a: sum((_at(a)[i] - mid[i]) ** 2 for i in range(3)))
    return _at(starts[0]), str(starts[0].get("Name") or hexh(int(starts[0]["Hash"])))


# LINK ENTERS THE AREA, BY ANY WAY IN (2026-11-26). What Link entering the area sets off is asked for by an `EventRequestActor`, and one runs only within its CalcRadius
# of Link, 80 m [files: RSDB ActorInfo]: one requester at one arrival point never plays for Link coming in by a far entrance [game: runs/logic load_cutscene_once,
# 123 m off]. The game's own arrival events are one per way in, each exit piece with its own (`InitEventName`, tasks/MAPS_AND_EXITS.md) [files]. So: a requester
# by each GROUP of the set's arrival points (StartPos within ARRIVAL_LINK of each other, joined in a chain), and each asks only if Link arrived in ITS group: a zone
# (an Area, ARRIVAL_REACH round) at each arrival point, read by the game's own area observer (ainb_gen add_source "area"), and the group he was first seen in within
# ARRIVED_WINDOW of the load is the one (ainb_gen.arrival_gates): the event plays once, whichever way he came. Over the game's 79 sets with arrival points the widest
# group reaches 12.9 m from its middle (ZoraRiver) and two groups are never nearer than 13.8 m (TwinrovaStage); Hyrule Field child has 29 in 16 groups [files:
# a scan of every Banc set]. An arrival by none of them (a spot of its own) asks for nothing: not known to happen, as every way in is a StartPos [files: the warp
# table, the exits' StartPos names, tasks/MAPS_AND_EXITS.md]
ARRIVAL_LINK = 13.0      # (m)
ARRIVAL_REACH = 6.0      # (m: the round zone's radius, Scale.x; 3 m tall from 1 m under the point, Scale.y 3 [oot/lift.py: a round Area's Translate is its bottom's middle])
ARRIVED_WINDOW = 600.0   # (frames at ainb_gen.LOGIC_FPS 60: 10 s after the load, for an arrival that walks in or falls a while first)


def arrival_groups(lay):
    """the set's arrival points (StartPos, one for each place: two at the same spot are one) in groups, ARRIVAL_LINK apart in a chain -> [[x, y, z]...] for each group,
    in the order the set lists them"""
    import math
    from .build import START_POS_TYPE
    pts = []
    for _, a in lay.actors():
        if a.get("Gyaml") != START_POS_TYPE: continue
        p = _at(a)
        if not any(math.dist(p, q) < 0.5 for q in pts): pts.append(p)
    up = list(range(len(pts)))
    def top(i):
        while up[i] != i: i = up[i]
        return i
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if math.dist(pts[i], pts[j]) <= ARRIVAL_LINK: up[top(j)] = top(i)
    out = {}
    for i, p in enumerate(pts): out.setdefault(top(i), []).append(p)
    return list(out.values())


def group_middle(g):
    return [sum(p[i] for p in g) / len(g) for i in range(3)]


def arrival_zones(b, lay, mod, name, made, warn, touched):
    """the zones of `mod` (a module (key, spec, pieces, refs)) that say by which group of arrival points Link came in: a round Area at each arrival point, its source
    kind "area" (made once per module). spec["arrivals"] = {"groups": [[zone source ids] for each group], "window": ARRIVED_WINDOW}. -> the groups' middles"""
    groups = arrival_groups(lay)
    spec = mod[1]
    if "arrivals" not in spec:
        ids = []
        for j, g in enumerate(groups):
            row = []
            for k, p in enumerate(g):
                key_ = f"{name}/{mod[0]}/arrive{j}_{k}@{lay.id}#zone"
                b._one(lay, {"op": "add", "type": "Area", "translate": [p[0], p[1] - 1.0, p[2]], "scale": [ARRIVAL_REACH, 3.0, ARRIVAL_REACH], "rotate": [0.0, 0.0, 0.0],
                             "file": "Static", "dynamic": {"RigidBodyShapeType": 3}, "replace_dynamic": True}, key_, made, warn, touched)
                zh = parse_hash(made[key_], made)
                row.append(f"Arrive_{j:02d}_{k:02d}")
                spec["sources"].append({"id": row[-1], "kind": "area"})
                mod[2].append((zh,) + lay.find(zh)); mod[3].append((row[-1], zh))
            ids.append(row)
        spec["arrivals"] = {"groups": ids, "window": ARRIVED_WINDOW}
    return [group_middle(g) for g in groups]


EXP_READ, NOT_READ = "\0exp:", "\0not:"      # (a read of a story flag, a BoolExp of the game's table; a read turned round: on while the flag is NOT set)
CHECK_READ = "\0check:"      # (a read of Link's state, a check of oot/checks.py: the game's own nodes, ainb_gen source kind "check:<check>")


def game_out(k):
    """the output of a source's slot that says it is on (ainb_gen.SLOT_PROTOS: the class the game uses for that actor), for one the level's own logic runs
    (oot/gameslot.py want_when). An Area: "IsHit", its observer's; an enemy: "Dead".
    """
    from .ainb_gen import SLOT_PROTOS
    return SLOT_PROTOS[k][4] if k in SLOT_PROTOS else None


def read_kind(f):
    """the module source kind that reads `f`: a saved flag, LOAD_READ (on from the load), a story flag (EXP_READ + name), or one of those turned round (NOT_READ + it)"""
    if f == LOAD_READ: return "load"
    if f.startswith(NOT_READ): return "not:" + read_kind(f[len(NOT_READ):])
    if f.startswith(EXP_READ): return "flagexp:" + f[len(EXP_READ):]
    if f.startswith(CHECK_READ): return "check:" + f[len(CHECK_READ):]
    return "flag:" + f


def _keep(b, f, key, label):
    """a saved Bool the level reads but names elsewhere (a talk's flag): in the game's table, and said in the readout of a save"""
    if f not in b.saved_flags: b.saved_flags.append(f)
    savedflags.note(b, f, "talk", key, label)
    return f


def no_piece_read(b, lay, when, cid, warn):
    """what a When with no piece (trigger.NO_PIECE) reads, or None when it is refused (said in `warn`): LOAD_READ for Link entering the area; for a talk, the
    talk-ended flag of that person (savedflags.talk_end_flag, set by oot/npc.py at every end of their talk; for one of the game's people, by oot/gametalk.py at every
    end of every talk of that kind, b.talk_ends); for a flag, the flag: one of your talks' (named as
    oot/npc.py talk_flags names it), a Bool of the game's table as it is, a story flag (BoolExp) through the game's own reader of those; with `not`, turned round"""
    k = when["kind"]
    if k == trigger.LOAD: return LOAD_READ
    if k == trigger.CHECK: return (NOT_READ if when.get("not") else "") + CHECK_READ + when["flag"]      # (Link's state: oot/checks.py, checked by trigger.normalize)
    if k == trigger.TALK and when["who"].startswith(trigger.GAME_WHO):      # (one of the game's people, by kind: the flag set at every end of every talk of theirs)
        from . import gametalk, npc
        who = when["who"]
        actor = who[len(trigger.GAME_WHO):]
        name = next((c.get("name") for c in npc.cast(b.game) if c["type"] == actor), None) or actor
        ents = gametalk.talk_entries(b.game, actor)
        if not ents:
            warn.append(W("error", "talk-who", f"'Link has talked to someone' waits for the game's {name}, who has no talk of their own in the game's files.", change=cid, set=lay.id))
            return None
        f = savedflags.talk_end_flag(savedflags.key(b), who)
        ends = b.__dict__.setdefault("talk_ends", {})      # ({flow: {entry: [flag]}}: oot/build.py writes them into the talk files with the level's own steps, gametalk.files)
        for flow, entry in ents:
            got = ends.setdefault(flow, {}).setdefault(entry, [])
            if f not in got: got.append(f)
        return _keep(b, f, f"talk/{who}/ended", f"Link has talked to {name}")
    if k == trigger.TALK:
        who = when["who"]
        people = {str(c.get("id")): c for c in getattr(b, "characters", None) or [] if isinstance(c, dict) and c.get("id") is not None}
        if who not in people:
            warn.append(W("error", "talk-who", f"'Link has talked to someone' waits for {who}, who is not one of your people in this mod (the Dialogue tab).", change=cid, set=lay.id))
            return None
        return _keep(b, savedflags.talk_end_flag(savedflags.key(b), who), f"talk/{who}/ended", f"Link has talked to {people[who].get('name') or who}")
    from . import npc
    name = when["flag"]
    kind = npc.flag_kind(name, b.game)
    if kind is None:      # (a flag of yours: named as your talks' Set a flag and Check a flag steps name it, oot/npc.py talk_flags)
        if name not in npc.talk_flags({"characters": getattr(b, "characters", None) or []}, b.game)["own"] and name not in (getattr(b, "cut_flags", None) or ()):      # (or a cutscene's Set a flag step, oot/cutscene.py)
            warn.append(W("warning", "flag-unset", f"No talk of yours sets the flag {name}, and the game has none of that name: nothing sets it, so this Trigger stays "
                          + ("on." if when.get("not") else "off."), change=cid, set=lay.id))
        f = _keep(b, savedflags.flag_name(savedflags.key(b), "talk", name, 0), "talk/" + name, "Talk flag " + name)
    elif kind == "Bool": f = name
    elif kind == "BoolExp": f = EXP_READ + name
    else:
        warn.append(W("error", "flag-kind", f"The game's {name} is a {kind}, not a yes-or-no flag: a flag Trigger reads a Bool or a story flag.", change=cid, set=lay.id))
        return None
    return NOT_READ + f if when.get("not") else f


def when_id(n, ons):
    """what tells two wires' Whens apart: the kind, the pieces, and for a talk or a flag who or which flag"""
    w = n["when"]
    return (w["kind"], frozenset(ons), w.get("who"), w.get("flag"), bool(w.get("not")), tuple(str(x) for x in w["on"]) if w["kind"] == trigger.SONG else ())      # (a Song Spot: read through its flag, not an on piece)


def song_read(b, lay, when, made, cid, warn):
    """what a "Link plays a song here" When reads: the saved flag its Song Spot's event sets (oot/ocarina.py spot_flag), or None when refused (said in `warn`)"""
    from . import ocarina
    try: h = parse_hash(when["on"][0], made)
    except ChangeError as e:
        warn.append(W("error", "condition-source", str(e), change=cid, set=lay.id))
        return None
    _w, a = lay.find(h)
    if a is None or str(a.get("Gyaml")) != ocarina.TYPE:
        warn.append(W("error", "trigger-kind", "'Link plays a song here' waits for a Song Spot.", change=cid, set=lay.id, hash=h))
        return None
    return ocarina.keep_flag(b, lay.id, h)


def build_component(b, lay, changes, made, warn, touched, name):
    """one component of linked trigger changes -> the log line. See the module doc."""
    from . import brain, enemyreport, enemywhen, lock as lock_, logic_general as lg, multi
    from .ainb_gen import make_multi_module, LOGIC_FPS
    if "Static" not in lay.root: raise ChangeError(f"trigger: {lay.id} has no Static layout to put the group in")
    if not savedflags.enabled(): raise Unsupported("saved flags are off")
    b._sig_lay = lay
    # ---- 1. read the wires (nothing is changed here)
    targets, wires, srcinfo = {}, [], {}      # target hash -> row; wires; source hash -> (kind, w, a)
    reported = {}                             # (ENEMY TRIGGERS, oot/enemywhen.py: an enemy a wire listens to -> (w, a). It is no source of ours: its own copy sets the flags)
    game_doors = set()                        # (a door of the level's own a Door opened wire waits for: its room's module writes the signal, oot/gamedoor.py)
    door_targets = set()                      # (doors this component bars or unbars: a door with a key can't also be one, oot/lock.py KEY_WIRED)
    game_src = set()                          # (a source the level's own logic runs: its slot writes the signal, oot/gameslot.py want_when)
    for c, _cid in changes:
        th_ = c.get("then") or {}
        if th_.get("kind") in ("door_lock", "door_unlock") and th_.get("target") is not None:
            try: door_targets.add(parse_hash(th_["target"], made))
            except Exception: pass      # (a target that is not there is refused below, with its wire)
    arms = {}                                 # a Trigger Box that appears later -> the wires into its Appear
    # (a cutscene with more Triggers, then.also, the AND / OR node: each more When is read as a wire of its own, `part_of` the cutscene's, never an event itself;
    # step 5b reads them all into the one event, joined as then.join says)
    parts, expanded = {}, []
    for c, cid in changes:
        expanded.append((c, cid))
        th = c.get("then") or {}
        if th.get("kind") == "cutscene" and isinstance(th.get("also"), list):
            for i, a in enumerate(th["also"]):
                parts[f"{cid}#or{i}"] = cid
                expanded.append(({**c, "when": a, "then": {k: v for k, v in th.items() if k not in ("also", "join")}}, f"{cid}#or{i}"))
    for c, cid in expanded:
        n = trigger.normalize(c)
        t, tk = n["then"], n["then"]["kind"]
        sound = tk in trigger.SOUND_THENS + trigger.EVENT_THENS + trigger.ORDER_THENS + (trigger.DOOR_CHANNEL,)      # (WR-11: the puzzle jingle, a Then with no target piece: step 5b. Teleport Link too: its Link Spot is no target module's. And an enemy's order: the enemy's own copy does it)
        if tk not in SUPPORTED_THENS and not sound: raise Unsupported(f"'{tk}'")
        cam = (c.get("then") or {}).get("camera")      # (None: not said; False: no camera; True: the camera. A gate defaults to the camera)
        game_ = False      # (the target is run by the level's own logic: its wires join its slot, oot/gameslot.py)
        if cam and (tk in ("chest_appear", "chest_disappear") or (tk == "platform_start" and not lift.is_lift(str((lay.find(parse_hash(t["target"], made))[1] or {}).get("Gyaml"))))):      # (a chest's and the Jabu-Jabu platform's copied groups have their own scenes; a lift the game runs as an elevator takes the Focus cutscene as a gate does)
            raise Unsupported(f"the camera moment on '{tk}'")
        if n["when"].get("defeat") in ("alive", "delay") or n["when"].get("notices"): raise Unsupported("an experimental When")
        if tk in trigger.EVENT_THENS:      # (TELEPORT LINK: the Link Spot, a DestinationAnchor in this area; the event is placed in step 5b)
            ts = parse_hash(t["target"], made)
            tw, ta = lay.find(ts)
            if ta is None: raise ChangeError(f"trigger: no Teleport Spot {hexh(ts)} in {lay.id}")
            if str(ta["Gyaml"]) != "DestinationAnchor":
                warn.append(W("error", "condition-source", f"A {ta['Gyaml']} is not a Teleport Spot: Teleport Link puts Link on a Teleport Spot (Objects, Logic Boxes).", change=cid, set=lay.id, hash=ts))
                continue
        elif tk in trigger.ORDER_THENS:      # (AN ENEMY ORDER, oot/enemywhen.py ORDERS: the enemy, of a kind whose own AI can be told it (enemyreport.can); the flag is set in step 5b)
            ts = parse_hash(t["target"], made)
            tw, ta = lay.find(ts)
            if ta is None: raise ChangeError(f"trigger: no enemy {hexh(ts)} in {lay.id} to tell")
            try:
                cmd = enemywhen.order_of(t)
                if not str(ta["Gyaml"]).startswith("Enemy_"):
                    from .project import piece_name
                    raise ValueError(f"The {piece_name(str(ta['Gyaml']))} is not an enemy: only an enemy can be told to do this.")
                got = enemyreport.can(ta["Gyaml"])
                head = cmd.partition(":")[0]
                if head not in got["orders"]: raise ValueError(got["why"].get(head) or got["why"].get("*") or "This enemy can't be told to do this.")
            except ValueError as e:
                warn.append(W("error", "enemy-order", str(e), change=cid, set=lay.id, hash=ts))
                continue
        elif tk == trigger.DOOR_CHANNEL:      # (A DOOR'S TP CHANNEL, oot/tpdoor.py: the door, one that can have a channel; its flags are written in step 5b)
            ts = parse_hash(t["target"], made)
            tw, ta = lay.find(ts)
            from . import roomdoors
            if ta is None: raise ChangeError(f"trigger: no door {hexh(ts)} in {lay.id} to switch")
            if str(ta["Gyaml"]) not in roomdoors.door_types():
                from .project import piece_name
                warn.append(W("error", "condition-source", f"The {piece_name(str(ta['Gyaml']))} is not a door that can have a TP Channel.", change=cid, set=lay.id, hash=ts))
                continue
        elif sound: ts = tw = ta = None
        else:
            ts = parse_hash(t["target"], made)
            tw, ta = lay.find(ts)
            if ta is None: raise ChangeError(f"trigger: no object {hexh(ts)} in {lay.id} to change")
            from . import doorset
            want = "chest" if tk in ("chest_appear", "chest_disappear") else "platform" if tk in ("platform_start", "platform_stop") else (multi.ON_THENS.get(tk) or multi.OFF_THENS.get(tk))
            if tk == "platform_stop" and not lift.is_lift(ta["Gyaml"]):      # (the Jabu-Jabu Cave Platform, Dodongo's lava pillar: their rooms' flag is set once and never cleared)
                from .project import piece_name
                warn.append(W("error", "condition-source", f"The {piece_name(str(ta['Gyaml']))} only goes one way: the game sets its room's flag once and never clears it. Only a lift the game runs as an elevator can be stopped.", change=cid, set=lay.id, hash=ts))
                continue
            if tk in ("ladder_fall", "ladder_up"):      # (ANY LADDER: the kit's, or one the game's collision marks as a ladder, read here so `thing_kind` knows it: oot/falls.py)
                from . import falls
                falls.is_ladder(b.game, ta["Gyaml"])
            if multi.thing_kind(ta["Gyaml"]) != want:
                word = {"enemy": "an enemy", "firewall": "a fire wall or pillar", "shutter": "a gate", "door": "a door", "chest": "a chest", "platform": "a platform", "seal": "Seal Bars", "box": "a Trigger Box", "rupeegate": "a Silver Rupee Gate",
                        "ladder": "a ladder", "log": "the Falling Log", "torch": "a torch that can be lit"}[want]
                warn.append(W("error", "condition-source", f"A {ta['Gyaml']} is not {word}: '{trigger.LABELS.get(tk) or multi.THEN_LABELS.get(tk, tk)}' needs {word}.", change=cid, set=lay.id, hash=ts))
                continue
            if tk in ("ladder_fall", "ladder_up") and not lg._in_group(lay, ts):      # (THE FALLING LADDER moves in a placement group of its own: not one baked into the area or in a group of the game's; saved flags on; its fall in range. The Deku Tree's own falls its own way: gameslot)
                why = falls.refuse(b, lay, ts, ta, touched, made)
                if why:
                    warn.append(W("error", "condition-source", why, change=cid, set=lay.id, hash=ts))
                    continue
            if tk == "log_fall":      # (THE FALLING LOG: its module drives the stub, the piece the log rests on, found through the log's own link; oot/falls.py)
                from . import falls
                stub = falls.stub_of(lay, ts)
                if stub is None:
                    warn.append(W("error", "condition-source", falls.NO_STUB, change=cid, set=lay.id, hash=ts))
                    continue
                shown_, ts = ts, stub      # (the piece the user wired, the log: what a Focus node shows, 1b)
                tw, ta = lay.find(ts)
            from . import dodongo
            if lg._in_group(lay, ts) and not (tk == "platform_start" and dodongo.owns(lay, ts)) and not (tk in ("firewall_on", "firewall_off") and multi.game_trap(b, lay, ts)):      # (Dodongo's lava pillar: its room group is rebuilt for the wire, oot/dodongo.py; one of the Fire Temple's own fire-wall segments is taken over, its flag kept: step 5)
                # AN OBJECT THE LEVEL'S OWN LOGIC RUNS (a design decision, 2026-11-25): its room's module, copied,
                # takes the wire into the slot's own input beside the game's (oot/gameslot.py: the game's wiring kept). Refused only where its slot has no way in
                from . import gameslot
                why_ = gameslot.then_why_not(b, lay, ts, want, ("on",) if tk in multi.ON_THENS or tk in ("chest_appear", "platform_start") else ("off",))
                if why_:
                    warn.append(W("error", "condition-source", why_, change=cid, set=lay.id, hash=ts))
                    continue
                game_ = True
            if tk == "enemy_appear" and b.near_zone.get((lay.id, ts)): raise Unsupported("an enemy's own near zone")
            if tk in ("rupeegate_on", "rupeegate_off") and touched.get(ts) != "add" and not game_:      # (the gate's module is made with its rupees, and only a gate the level added gets them: rupee_gates. The level's own: its own module, gameslot)
                warn.append(W("error", "condition-source", "Only a Silver Rupee Gate you placed can be made to appear or go away.", change=cid, set=lay.id, hash=ts))
                continue
        wk = n["when"]["kind"]
        load = wk in trigger.NO_PIECE or wk == trigger.SONG      # (no piece: Link enters the area, a talk, a flag. The target reads the game's always-on node or the flag: no_piece_read. A Song Spot: the flag its event sets)
        if load and tk not in trigger.no_piece_thens(wk):      # (a cutscene, a jingle, Teleport Link, an order: step 5b, in a module of its own when it has no piece)
            say = ("'Link enters the area'" if wk == trigger.LOAD else f"'{trigger.LABELS[wk]}'") + (" can't set this off yet." if wk == trigger.SONG else " can't set this off yet: wire it from an object.")
            warn.append(W("error", "trigger-kind", say, change=cid, set=lay.id, **({"hash": ts} if ts else {})))
            continue
        nread = (song_read(b, lay, n["when"], made, cid, warn) if wk == trigger.SONG else no_piece_read(b, lay, n["when"], cid, warn)) if load else None
        if load and nread is None: continue
        nreads = {"reads": [nread]} if load and wk != trigger.LOAD else {}      # (a talk or a flag: what reads_of gives; Link entering the area reads LOAD_READ there)
        rep = n["when"]["kind"] in trigger.REPORT_KINDS      # (an enemy Trigger: the wire reads the flags the enemy's own copy sets, oot/enemyreport.py)
        ons, bad, chk = [], False, []
        for x in ([] if wk == trigger.SONG else n["when"]["on"]):      # (a Song Spot is read through its flag: song_read)
            h = parse_hash(x, made)
            w, a = lay.find(h)
            if a is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to wait for")
            if trigger.kind_of_piece(a["Gyaml"]) != ("enemies" if rep else n["when"]["kind"]):
                warn.append(W("error", "trigger-kind", f"a {a['Gyaml']} is not a {n['when']['kind']} object: '{trigger.LABELS[n['when']['kind']].lower()}'", change=cid, set=lay.id, hash=ts))
                bad = True
                break
            if rep:
                if h == ts and tk not in trigger.ORDER_THENS: raise ChangeError("trigger: a thing can't wait for itself")      # (an enemy may tell itself: hit, then heal it)
                try:
                    c_ = enemywhen.check(b, lay, h, n["when"]["kind"], n["when"].get("flag"))      # (the When's detail, else the enemy card's choice)
                    head_ = c_.partition(":")[0]
                    if head_ not in enemyreport.UTIL_CHECKS:      # (noticing Link and giving up are read from its always-running file, not its hit reaction)
                        why = enemyreport.why_not(a["Gyaml"])
                        if why: raise ValueError(why)
                    got_ = enemyreport.can(a["Gyaml"])
                    if head_ not in got_["checks"]: raise ValueError(got_["why"].get(head_) or got_["why"].get("*") or enemyreport.NOT_YET)
                    chk.append((h, c_))
                except ValueError as e:
                    warn.append(W("error", "enemy-trigger", str(e), change=cid, set=lay.id, hash=h))
                    bad = True
                    break
                reported[h] = (w, a)
                ons.append(h)
                continue
            k = lg.source_kind(a["Gyaml"]) or lg.door_source_kind(a["Gyaml"])
            if k is None:      # (a piece the game never tells when it is used (a wall, an effect, an always-lit candle): refused here, once. The old way only refused it
                from .project import piece_name      #  again, twice over, and dropped its Wait: four lines for one problem, the sweep's S9)
                warn.append(W("error", "condition-source", lg.NO_SOURCE.format(name=piece_name(a["Gyaml"])), change=cid, set=lay.id, hash=h))
                bad = True
                break
            if k not in SUPPORTED_SOURCES: raise Unsupported(f"a {a['Gyaml']} as a When")
            if k not in ("slidedoor", "doorpass", "bombed") and lg._in_group(lay, h):
                # (AN OBJECT THE LEVEL'S OWN LOGIC RUNS, as a When: no module of ours (an actor is in one group); its room's module, copied, writes the signal off the
                # slot's own output where it can be read, oot/gameslot.py. An enemy's Dead: a flag the enemies module reads, step 4)
                from . import gameslot
                why_ = gameslot.when_why_not(b, lay, h, game_out(k))
                if why_:
                    warn.append(W("error", "condition-source", why_, change=cid, set=lay.id, hash=h))
                    bad = True
                    break
                game_src.add(h)
            elif k in ("slidedoor", "doorpass") and lg._in_group(lay, h):
                # (A DOOR OF THE LEVEL'S OWN, a design decision, 2026-11-24. Its room's module runs it: a copy of that module, and of the ones under it down to where this
                # door's IsPlayingEvent can be read, writes the signal; the room runs as it did. oot/gamedoor.py. One whose logic can't be read is refused in plain words)
                from . import gamedoor
                why_ = gamedoor.why_not(b, lay, h)
                if why_:
                    warn.append(W("error", "condition-source", why_, change=cid, set=lay.id, hash=h))
                    bad = True
                    break
                game_doors.add(h)
            elif k in ("slidedoor", "doorpass") and h not in door_targets and lock_.keyed(b, lay, h, a):
                # (A DOOR THAT NEEDS A SMALL KEY, the sweep's S7: the game's chain-lock set runs it (oot/lock.py keyed_doors, later in the build), so it is read as a
                # door the level's own logic runs: a copy of the set's module writes the signal off the door's own slot, which all four key sets have at their top
                # level with its IsPlayingEvent (oot/gamedoor.py finish, after keyed_doors). Before, the door went into a module of ours and the key lock was left off)
                game_doors.add(h)
            if h == ts and not (k in ("slidedoor", "doorpass") and tk in ("door_lock", trigger.DOOR_CHANNEL)):      # (a door that locks once Link has gone through it: the room that shuts behind him)
                raise ChangeError("trigger: a thing can't wait for itself")
            srcinfo[h] = (k, w, a)
            ons.append(h)
        if bad or not (ons or load): continue
        combine, latch = trigger.options_of(n, [str((reported[h][1] if rep else srcinfo[h][2])["Gyaml"]) for h in ons])
        if load: latch = False      # (it never turns off: nothing to keep)
        if sound:      # (no latch and nothing remembered: the jingle plays on each rise of its Whens after the load, play_jingle. A Trigger Box that fires once rises once)
            wires.append({"cid": cid, "n": n, "tk": tk, "ts": ts if tk in trigger.EVENT_THENS + trigger.ORDER_THENS + (trigger.DOOR_CHANNEL,) else None, **({"order": cmd} if tk in trigger.ORDER_THENS else {}), "ons": ons, "combine": combine, "latch": False, "slot": None, "remember": False, "camera": False, "sound": True,
                          **({"part_of": parts[cid]} if cid in parts else {}), **({"report": chk} if rep else {}), **nreads,
                          **({"lead": float(t["wait"]) * LOGIC_FPS, "lead_hold": None, "wait_s": float(t["wait"])} if tk in trigger.EVENT_THENS + trigger.ORDER_THENS + (trigger.DOOR_CHANNEL,) and t.get("wait") else {})})      # (a Wait before Teleport Link: step 5b)
            continue
        # THE LOAD RULE (MAKER 40: "at load, read my signal and start in that state"): a wire that "stays solved" remembers, whatever its When is (a crystal that put a wall out came back unhit and the wall lit again; a chest reset; an enemy came back), unless it says remember "back" or stays "resets"
        remember = t.get("remember") == "done" or (t.get("remember") is None and latch)
        if tk == "door_lock":      # (a door's bars are never locked from the save: Link would load outside a room barred on both sides. The lock lives until the area is loaded again)
            if t.get("remember") == "done": warn.append(W("info", "door-lock-not-saved", "A door's bars are not kept down in the save: after a load the door is open again until its lock wire fires.", change=cid, set=lay.id, hash=ts))
            remember = False
        if tk == "log_fall":      # (a fallen log is not kept in the save: read back at the load it would drop the stub again at once. The game keeps its own stub gone, NoRespawn)
            if t.get("remember") == "done": warn.append(W("info", "log-not-saved", "A Falling Log is not kept in the save: the game's own log stays gone once it has fallen.", change=cid, set=lay.id, hash=ts))
            remember = False
        wire = {"cid": cid, "n": n, "tk": tk, "ts": ts, "ons": ons, "combine": combine, "latch": latch, "slot": "on" if tk in multi.ON_THENS or tk in ("chest_appear", "platform_start") else "off", "remember": remember, "camera": bool(cam), "cam_lead": (float(t["camera_lead"]) * LOGIC_FPS if cam and t.get("camera_lead") is not None else None)}      # (cam_lead: frames, the Focus cutscene's own timing; None: the default. the gate camera is OPT-IN: as a default it made every gate wait for the requester's EventBool, and when that moment did not run no gate opened (seen in testing, 2026-11-13: the gate did not open). It has never been seen working)
        if tk == "log_fall" and shown_ != ts: wire["shown"] = shown_
        wire.update(nreads)
        if rep: wire["report"] = chk      # [(enemy, its check)]: the flags are named once nothing can be refused any more (below)
        if t.get("wait"):      # (the Logic graph's Wait node, 2026-11-16: the wire acts `wait` seconds after its Whens turn on: the game's HoldGeneralDelayBool, as the enemies' 300 frames)
            # (frames: LOGIC_FPS, 60 a second. [program] the game's delay node adds the engine's frame delta each update, 1.0 a frame of the 60-a-second loop
            # (ainb_gen.LOGIC_FPS has the addresses), the same count as your cutscene's shots (oot/cutscene.py FPS). It was 30, which made a Wait half as long as set
            # (found 2026-11-23). Not timed in the game yet: card WT1)
            wire["lead"], wire["lead_hold"], wire["wait_s"] = float(t["wait"]) * LOGIC_FPS, None, float(t["wait"])
            # (every Then waits, a design decision, 2026-11-24: anything can be chained, waits especially. A copied game group (a chest, a lift, a door, Dodongo's
            # pillar) gets the delay in the wire's own flag group (ainb_gen.join_sources); a Trigger Box that appears later, in its arming (step 3))
        if tk in ("box_on", "box_off") and not game_:      # (and one that GOES AWAY, box_off: its wires disarm it, the latest of the two winning, step 3. The level's own Area: its slot's Logic_Create / Delete, gameslot)
            # A TRIGGER BOX THAT APPEARS LATER (a design decision, 2026-11-15: e.g. bars that lock Link in only when he enters a trigger box AND the
            # Iron Knuckle has been spawned; so trigger boxes can appear later and not exist by default). The box is not one of the
            # component's targets (it has no slot of the game's to drive): its wires ARM it. In its own source module (step 3) its signal is its hit AND its arming,
            # so stepping into it before it "appears" does nothing, and nothing is latched. Not seen in the game.
            arms.setdefault(ts, []).append(wire)
            wires.append(wire)
            continue
        row = targets.setdefault(ts, {"h": ts, "w": tw, "a": ta, "kind": "slidedoor" if tk in ("door_unlock", "door_lock") and doorset.is_door(ta["Gyaml"]) else "lift" if tk in ("platform_start", "platform_stop") and lift.is_lift(ta["Gyaml"]) else multi.thing_kind(ta["Gyaml"]), "on": [], "off": [],
                                      **({"game": want} if game_ else {})})      # (the level's own object: `want` its kind for gameslot.MERGE)
        row[wire["slot"]].append(wire)
        wires.append(wire)
    if not wires: return "nothing to build (the changes were refused)"
    onload = set()      # (pieces whose add change says `test_onload`: TEST BUILDS ONLY)
    for cid_, c_ in (getattr(b, "change_index", None) or {}).items():
        if c_.get("test_onload") and cid_ in made:
            try: onload.add(parse_hash(made[cid_], made))
            except Exception: pass
    if onload and not test_mode():
        warn.append(W("info", "test-source-ignored", "An object says it is ON AT LOAD (a test-only source): ignored, because this is not a test build.", set=lay.id))
        onload = set()
    b.__dict__.setdefault("onload_pieces", set()).update((lay.id, h) for h in onload)
    enemy_t = {h for h, r in targets.items() if r["kind"] == "enemy" and not r.get("game")}
    enemy_s = {h for h, (k, _, _) in srcinfo.items() if k == "enemy"}
    other_s = set(srcinfo) - enemy_s - game_src
    # A PIECE THAT BREAKS THE LEVEL'S OWN LOGIC RUNS (a game wall in its room's group): no module of ours (a piece is in one group only); the wire reads the flag the
    # game's module writes when it breaks, the game's own memory (oot/breaks.py). One whose module writes none is refused
    game_read = {}
    for h in sorted(x for x in other_s if srcinfo[x][0] == "bombed" and lg._in_group(lay, x)):
        from . import breaks
        fl = breaks.game_flag(b.game, lay, h)
        if fl is None: raise ChangeError(f"trigger: the level's own logic runs this {srcinfo[h][2]['Gyaml']} and keeps no flag for it breaking, so nothing can wait for it yet")
        game_read[h] = fl
    other_s -= set(game_read)
    # A SLIDING DOOR LINK GOES THROUGH (the Door opened Trigger, trigger.py DOOR): no module of ours either. Its own door set's module writes the signal from the lock
    # set's `IsPlayingEvent` (oot/doorset.py apply, as its target or after the wires); the wire reads the flag
    through_s = {h for h in other_s if srcinfo[h][0] == "slidedoor" and h not in game_doors}
    other_s -= through_s
    # A DOOR OF THE LEVEL'S OWN (the same Trigger): no module of ours either. Its room's module, copied, writes the signal (oot/gamedoor.py finish, after the build)
    game_s = other_s & game_doors
    other_s -= game_s
    # A TORCH THAT IS BOTH (a wire lights it, and something waits for it to be lit): one module, its own. The torch's slot is the target's, and what it sets off is read
    # from that slot's `Burning` (as an enemy's Dead is read from its own slot): step 5. A CHEST THAT IS BOTH (it appears, and its opening sets something off: seen
    # in testing, 2026-11-24): its slot is in the game's chest group we copy, so that module writes the signal from the chest prefab's own "opened"
    # output (the prefab passes its ActorLogicTreasureBox's OpenState out, the same output a placed chest's source reads [files]): the chest step, below.
    # Any other piece that is both is not built yet
    both = {h for h in other_s & set(targets) if targets[h]["kind"] in ("torch", "door") or (targets[h]["kind"] == "chest" and srcinfo[h][0] == "chest")}      # (and a hinged door that is locked and gone through: its `IsPlayingEvent`)
    if (other_s & set(targets)) - both: raise Unsupported("an object that is both a When and a Then")
    # ENEMY TRIGGERS: each wire's flags, which the enemy's own copy sets (built at enemyreport.finish). Nothing raises Unsupported past here, so no copy is asked for
    # a wire the old way would build. A flag only turns on: the wire's own `remember` keeps it in the save (reset 8), else it clears when Link leaves the map
    for wire in wires:
        if wire.get("report") is not None:
            wire["reads"] = [enemyreport.want(b, lay, h, c, stays=wire["remember"]) for h, c in wire["report"]]
    for h in sorted(arms):      # (a box nothing waits for: armed or not, it does nothing. And a box cannot arm itself, straight or round a ring of boxes)
        if h not in srcinfo: warn.append(W("warning", "box-later-idle", "This Trigger Box is made to appear or go away, but nothing is wired FROM it: it sets nothing off.", change=arms[h][0]["cid"], set=lay.id, hash=h))
        seen_, todo = set(), [x for w_ in arms[h] for x in w_["ons"]]
        while todo:
            x = todo.pop()
            if x == h: raise ChangeError("trigger: a Trigger Box can't wait for itself to appear (it is in the chain of boxes that make it appear)")
            if x in seen_: continue
            seen_.add(x)
            todo.extend(y for w_ in arms.get(x, []) for y in w_["ons"])
    for h in targets:
        if (lay.id, "trigger", h) in b.appears: raise multi.clash(b, wires[0]["cid"], b.appears[(lay.id, "trigger", h)], targets[h]["kind"])
    # ---- 1b. YOUR OWN CUTSCENE (oot/cutscene.py; a design decision, 2026-11-16: pan to one gate, show it lock, then another, then show the Wolfos appear):
    # a wire with the cutscene's When (the same Trigger: the same kind, the same pieces) into a piece one of its shots shows waits until that shot has arrived, and
    # once the cutscene has played (its saved flag) it acts at once. The wire's own Focus cutscene gives way to it
    from . import cutscene as cut_
    for cw_ in [w_ for w_ in wires if w_["tk"] == cut_.KIND and not w_.get("part_of")]:
        cw_["cut_hold"] = None if cw_["n"]["then"].get("repeat") else _flag(b, f"cutdone/{cw_['cid']}")      # (repeat: no "has played" flag; each shot waits every time)
        lead = cut_.leads(cw_["n"]["then"]["steps"], made)
        for w_ in wires:
            at_ = w_.get("ts") if w_.get("ts") in lead else w_.get("shown")      # (a Falling Log's wire drives its stub; the shot shows the log)
            if w_ is cw_ or w_.get("sound") or at_ not in lead or w_.get("cut_lead"): continue      # (a wire's own Wait: after its shot arrives, below)
            whens = [when_id(x["n"], x["ons"]) for x in wires if x is cw_ or x.get("part_of") == cw_["cid"]]      # (its own When and its more Triggers': a talk's person, a flag, too)
            if when_id(w_["n"], w_["ons"]) not in whens: continue
            # (A WAIT AFTER A FOCUS, a design decision, 2026-11-17: e.g. the Wolfos appears x seconds after the camera arrives: the wire's own wait counts from its shot's arrival)
            w_["lead"], w_["lead_hold"], w_["cut_lead"] = float(lead[at_]) + (w_.get("wait_s") or 0.0) * LOGIC_FPS, cw_["cut_hold"], True      # (the shot's frame and the Wait's: one count)
            if w_["camera"]:
                w_["camera"] = False
                warn.append(W("info", "cutscene-camera", "This wire's own Focus cutscene is left out: your cutscene shows the object.", change=w_["cid"], set=lay.id, hash=w_["ts"]))
    # ---- 2. the signals (flags). A wire's cleared flag is written by the enemy module; every other source writes a LEVEL signal of its own
    def src_flag(h): return game_read.get(h) or _flag(b, f"sig/{hexh(h)}", savedflags.RESET_SIGNAL)
    # A Trigger Box set to "Sets off: Once" (the default) latches its signal in its own module (multi.latched), so a wire from it set to Resets never
    # went off: seen in the game 2026-11-24 (experiments/logic_ingame.py near_resets: the gate stayed open after Link left). Such a box also writes
    # its signal as it is now, a flag of its own, and a wire that resets reads that one; the box's other wires keep the latched one.
    # (Only a wire that follows its Whens: a jingle, a cutscene or Teleport Link rises once from such a box, as it should, so they keep the latched one. A box all of whose
    # wires reset is simply not latched: no flag nobody reads.)
    def follows(w_): return not w_["latch"] and not w_.get("sound") and w_["n"]["when"]["kind"] != "enemies"
    live = {h for h, (k_, _w, _a) in srcinfo.items() if k_ == "area" and h not in game_read and h not in game_src and multi.latched(b, lay, h, k_) and any(h in w_["ons"] and follows(w_) for w_ in wires)}
    unlatched = {h for h in live if h not in arms and all(follows(w_) for w_ in wires if h in w_["ons"])}
    live -= unlatched
    def live_flag(h): return _flag(b, f"live/{hexh(h)}", savedflags.RESET_SIGNAL)
    def read_src(h, wire): return live_flag(h) if h in live and follows(wire) else src_flag(h)
    for h in sorted(through_s): b.__dict__.setdefault("door_through", {})[(lay.id, h)] = src_flag(h)      # (its door set writes it: oot/doorset.py apply)
    game_dead = {}      # (an enemy of the level's own a wire waits for: its slot's Dead, written by its room's module, read by the enemies module)
    if game_src:
        from . import gameslot
        for h in sorted(game_src):
            k_ = srcinfo[h][0]
            if k_ == "enemy": game_dead[h] = fl_ = _flag(b, f"dead/{hexh(h)}", savedflags.RESET_SIGNAL)
            else: fl_ = src_flag(h)
            gameslot.want_when(b, lay, h, game_out(k_), fl_)
    if game_s:
        from . import gamedoor
        for h in sorted(game_s): gamedoor.want(b, lay, h, src_flag(h))      # (its room's module, copied, writes it: oot/gamedoor.py finish)
    def def_flag(w):
        w["def_flag"] = _flag(b, f"def/{w['cid']}")
        return w["def_flag"]
    def now_flag(w):
        w["now_flag"] = _flag(b, f"now/{w['cid']}")
        return w["now_flag"]
    def reads_of(wire):
        """the flag names a wire's target reads: one per source piece (level signal), or, when the sources are enemies, the wire's cleared flag (after the delay), or for a chest the flag raised AT ONCE (GTG room 7: the chest module's trigger is the AND of Dead, the delay only feeds the cleared flag)"""
        if wire["n"]["when"]["kind"] == trigger.LOAD: return [LOAD_READ]
        if wire.get("reads") is not None: return list(wire["reads"])      # (an enemy Trigger: the enemies' report flags)
        if wire["n"]["when"]["kind"] != "enemies": return [read_src(h, wire) for h in wire["ons"]]
        return [now_flag(wire)] if wire["tk"] in ("chest_appear", "platform_start") else [def_flag(wire)]
    finish = {ts: _flag(b, f"chestdone/{hexh(ts)}") for ts, r in targets.items() if r["kind"] == "chest"}      # (the flag a chest's own EventFinish raises)
    def wait_(wire, shot=True):
        """the wait in a copied group's flag group of the wire (ainb_gen.join_sources): {"frames", "held"} from its Wait node and / or the shot of your cutscene that
        shows the target, None when it acts at once. `shot` False: the Wait alone (a chest with its own scene: the shot is not waited for, as before)"""
        fr = wire.get("lead") if shot else (wire.get("wait_s") or 0.0) * LOGIC_FPS
        if fr is None or float(fr) < 1.0: return None
        return {"frames": float(fr), "held": wire.get("lead_hold") if shot else None}
    def keeps(wire):
        """the wire's own latch, unless the signal already carries the memory (a Trigger Box that fires once latches in its own module; a cleared flag is written once and stays): then the target reads the flag as it is, as GTG room 7 does"""
        if not wire["latch"]: return False
        if wire["n"]["when"]["kind"] == "enemies": return False
        if wire.get("report") is not None: return False      # (an enemy's report flag never turns off by itself)
        return not all(multi.latched(b, lay, h, srcinfo[h][0]) and h not in game_src for h in wire["ons"])      # (the level's own source writes its slot as it is: the wire keeps it)
    modules, notes = [], []      # (key, spec, pieces [(h, w, a)], refs [(slot id, h)]); notes: the appear animations
    def from_(wire):
        """where what sets a wire off stands (the middle of its pieces): the side a Focus cutscene's camera comes from (multi.camera_spot)"""
        ps = [[float(v) for v in (srcinfo[h_][2] if h_ in srcinfo else reported[h_][1])["Translate"]] for h_ in wire["ons"] if h_ in srcinfo or h_ in reported]
        return [sum(p[i] for p in ps) / len(ps) for i in range(3)] if ps else None
    comp = [x for x in list(targets) + list(srcinfo)]
    for h in sorted((enemy_t | enemy_s) - game_src): b.__dict__.setdefault("room_keep", {})[(lay.id, h)] = [x for x in comp if x != h]      # (the room check of an enemy that feeds a signal stays ON when its room agrees with the group's pieces: Builder.place_in_rooms)
    # ---- 3. source modules: one per non-enemy source piece
    for h in sorted(other_s - both):
        k, w, a = srcinfo[h]
        once = multi.latched(b, lay, h, k) and h not in unlatched
        sid = f"Src_{hexh(h)[-6:]}"
        held = k in ("hit", "floor", "eye") and any(w_["remember"] for w_ in wires if h in w_["ons"])      # (a wire that stays done: the switch stays pressed down, BootUp <- its saved flag)
        lit = k == "candle" and not trigger.source_resets(a["Gyaml"])      # (a torch that stays lit: the game's loop keeps it burning once lit. Not the timed torch, which goes out by itself)
        broke = k == "bombed"      # (a piece that has broken stays broken, the game's own loop: oot/breaks.py)
        spec = {"sources": [{"id": sid, "kind": k, **({"onload": True} if h in onload else {}), **({"boot": _flag(b, f"held/{hexh(h)}")} if held else {}), **({"burn": _flag(b, f"lit/{hexh(h)}")} if lit else {}), **({"broke": _flag(b, f"broke/{hexh(h)}")} if broke else {})}], "targets": [], "exports": [{"members": [sid], "combine": "or", "latch": once, "save": src_flag(h), "save_mode": "level"}]}
        if h in arms:
            # armed = its Appear wires, each a flag of its own (what the wire waits for, joined as the wire says; kept once it has happened unless the wire resets),
            # the wires joined ALL or ANY as the slot says. The box's signal = its hit AND armed: read in the same module, so one group holds the whole of it
            # GOES AWAY (box_off): its wires are flags the same way; with any, the box's state is the LATEST of Appear and Go away (ainb_gen.lock_state, as a door),
            # written to a flag of its own: there from the load unless it has Appear wires
            reads, side = [], {"on": [], "off": []}
            for i, wire in enumerate(arms[h]):
                fl = wire["arm_flag"] = _flag(b, f"{'arm' if wire['slot'] == 'on' else 'disarm'}/{wire['cid']}", None if wire["remember"] else savedflags.RESET_SIGNAL)
                ids = []
                for f in reads_of(wire):
                    rid_ = f"Arm_{i:02d}_{len(ids):02d}"
                    spec["sources"].append({"id": rid_, "kind": read_kind(f)})
                    ids.append(rid_)
                spec["exports"].append({"members": ids, "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "latch": bool(wire["latch"]), "save": fl, "save_mode": "level",
                                        **({"delay": wire["lead"], "held": wire["lead_hold"]} if (wire.get("lead") or 0.0) >= 1.0 else {})})      # (its Wait: armed that long after)
                side[wire["slot"]].append(fl)
            reads = side["on"]
            if side["off"]:
                st = _flag(b, f"boxstate/{hexh(h)}", savedflags.RESET_SIGNAL)
                ex_st = {"state": {}, "starts_off": bool(side["on"]), "save": st}
                for key in ("on", "off"):
                    ids = []
                    for i, f in enumerate(side[key]):
                        spec["sources"].append({"id": f"{key.title()}St_{i:02d}", "kind": read_kind(f)}); ids.append(f"{key.title()}St_{i:02d}")
                    if ids: ex_st["state"][key] = {"members": ids, "combine": "and" if multi.slot_needs(key, [w_["n"] for w_ in arms[h] if w_["slot"] == key]) == "all" else "or"}
                spec["exports"].append(ex_st)
                reads = [st]
            elif len(reads) > 1 and multi.slot_needs("on", [w_["n"] for w_ in arms[h]]) != "all":
                any_fl = _flag(b, f"armany/{hexh(h)}", savedflags.RESET_SIGNAL)
                ids = []
                for i, f in enumerate(reads):
                    spec["sources"].append({"id": f"Any_{i:02d}", "kind": read_kind(f)}); ids.append(f"Any_{i:02d}")
                spec["exports"].append({"members": ids, "combine": "or", "latch": False, "save": any_fl, "save_mode": "level"})
                reads = [any_fl]
            gate = []
            for i, f in enumerate(reads):
                spec["sources"].append({"id": f"Armed_{i:02d}", "kind": read_kind(f)}); gate.append(f"Armed_{i:02d}")
            spec["exports"][0] = {"members": [sid] + gate, "combine": "and", "latch": once, "save": src_flag(h), "save_mode": "level"}
            notes.append(f"Trigger Box {hexh(h)} " + ("appears later and goes away" if side["on"] and side["off"] else "goes away" if side["off"] else "appears later") + f" ({len(arms[h])} wire(s))")
        if h in live:      # (as it is now, beside the latched signal: for the wires from it that reset)
            spec["exports"].append(dict(spec["exports"][0], latch=False, save=live_flag(h)))
            notes.append(f"Trigger Box {hexh(h)}: its wires that reset read it as it is now ({live_flag(h)})")
        pieces_s, refs_s = [(h, w, a)], [(sid, h)]
        if k == "doorpass":      # (a hinged door Link goes through: Link can open it, and its push wall goes with it, as a door that is locked: step 5)
            wh = _door_wall(lay, a)
            if wh is not None:
                spec["sources"][0]["wall"] = f"Wall_{hexh(wh)[-6:]}"
                pieces_s.append((wh,) + lay.find(wh)); refs_s.append((spec["sources"][0]["wall"], wh))
            notes.append(f"hinged door {hexh(h)}: going through it sets {src_flag(h)}" + (" (its push wall too)" if wh is not None else ""))
        modules.append((f"src/{hexh(h)}", spec, pieces_s, refs_s))
    # ---- 4. the enemy module: every enemy of the component (created by a signal and / or waited for), the GTG room 7 shape whole
    enemies = sorted((enemy_t | enemy_s) - game_src)
    if enemies or game_dead:
        spec_s, spec_t, refs, pieces, exports, rid = [], [], [], [], [], {}
        tid = {h: f"Target_{hexh(h)[-6:]}" for h in enemies}
        for h in enemies:
            w, a = lay.find(h)
            if lg._in_group(lay, h): raise ChangeError(f"trigger: the level's own logic already controls this {a['Gyaml']}")
            pieces.append((h, w, a)); refs.append((tid[h], h))
        def rd(fl):
            if fl not in rid:
                rid[fl] = f"Read_{len(rid):02d}"
                spec_s.append({"id": rid[fl], "kind": read_kind(fl)})
            return rid[fl]
        for h in enemies:
            a = lay.find(h)[1]
            cls = brain.logic_class(b.game, a["Gyaml"])
            t = {"id": tid[h], "kind": "enemy@" + cls, "on": [], "off": [], "whole": True}
            for wire in targets.get(h, {}).get("on", []):
                ex_ = {"members": [rd(f) for f in reads_of(wire)], "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "latch": keeps(wire)}
                if wire.get("lead") is not None: ex_["delay"], ex_["held"] = wire["lead"], wire["lead_hold"]      # (shown in a cutscene: when its shot arrives, 1b)
                if wire["remember"]:
                    ex_["save"] = wire["stay_flag"] = _flag(b, f"stay/{wire['cid']}")
                t["on"].append(ex_)
            for wire in wires:      # (the cleared flag of every wire that waits for this enemy: its Logic_Delete, as in GTG room 7)
                if h in wire["ons"] and wire["n"]["when"]["kind"] == "enemies" and (wire["tk"] not in ("chest_appear", "platform_start") or wire["remember"]): t["off"].append({"members": [rd(def_flag(wire))], "combine": "or", "latch": False})
            t["on_needs"] = multi.slot_needs("on", [x["n"] for x in targets.get(h, {}).get("on", [])])
            t["off_needs"] = "any"
            vanish = targets.get(h, {}).get("off", [])
            if vanish:
                # AN ENEMY THAT VANISHES (Then enemy_disappear): its `Logic_Delete` from its wires, as the older wiring did (oot/multi.py). With the cleared flags of the
                # wires that wait for it (GTG room 7's Delete), either one deletes it: its wires are then one group of their own, joined as their slot says
                exs = []
                for wire in vanish:
                    ex_ = {"members": [rd(f) for f in reads_of(wire)], "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "latch": keeps(wire)}
                    if wire.get("lead") is not None: ex_["delay"], ex_["held"] = wire["lead"], wire["lead_hold"]      # (a Wait, or the shot of your cutscene that shows it)
                    if wire["remember"]: ex_["save"] = wire["stay_flag"] = _flag(b, f"stay/{wire['cid']}")
                    exs.append(ex_)
                needs = multi.slot_needs("off", [x["n"] for x in vanish])
                if t["off"]: t["off"].append({"join": exs, "needs": needs})
                else: t["off"], t["off_needs"] = exs, needs
                cwo = [x for x in vanish if x["camera"]]
                if cwo:      # ("Show it with the camera" on its vanishing: the moment as on a gate's, step 5)
                    cam_h = multi._camera_actor(b, lay, cwo[0]["cid"], h, a, made, warn, touched, from_(cwo[0]), slot="off")
                    t["camera_off"], t["hold_off"] = {"id": f"CamOff_{hexh(h)[-6:]}", **_lead(cwo[0])}, [_flag(b, f"camdoneoff/{hexh(h)}")]
                    pieces.append((cam_h,) + lay.find(cam_h)); refs.append((t["camera_off"]["id"], cam_h))
                notes.append(f"enemy {hexh(h)} vanishes from {len(vanish)} wire(s)")
            if (lay.id, h) in getattr(b, "stays_gone", ()):
                # "STAYS BEATEN" on an enemy of an encounter (seen in testing, 2026-11-14: a box lit a wall and brought a Stalfos and an Iron Knuckle, both set to stay beaten; the wall
                # never went out. This layer refused the setting, so the whole encounter was built the OLD way, where a wall does not hear of enemies that appeared later).
                # Built here as the old way builds it in the same module maker: the enemy's own Dead is kept in a saved flag, and it is only created while that flag is unset
                t["stays_gone"] = _flag(b, f"gone/{hexh(h)}")
                b.stays_done.add((lay.id, h))      # (no second module of its own: oot/multi.py `control_stays_gone`)
            cw_ = [x for x in targets.get(h, {}).get("on", []) if x["camera"]]
            if cw_ and t["on"]:      # (the Focus cutscene on "appears": the camera looks at the spot, the enemy comes 2 seconds later)
                cam_h = multi._camera_actor(b, lay, cw_[0]["cid"], h, a, made, warn, touched, from_(cw_[0]))
                t["camera"], t["hold"] = {"id": f"Cam_{hexh(h)[-6:]}", **_lead(cw_[0])}, [_flag(b, f"camdone/{hexh(h)}")]
                pieces.append((cam_h,) + lay.find(cam_h)); refs.append((t["camera"]["id"], cam_h))
                notes.append(f"camera at an enemy ({multi.CAMERA_EVENT})")
            if not t["on"]: t["create"] = "always"
            else:
                from . import spawn
                style = spawn.apply_style(b, lay, h, a)      # (its own appear animation, as the old path gives it: s3 of the sheet showed no purple flame without it)
                if style:
                    t["drives"] = getattr(b, "extra_drives", {}).get((lay.id, h))
                    notes.append(style)
            spec_t.append(t)
        for wire in wires:      # (Dead of the waited-for enemies -> AND -> the game's 300-frame delay -> the cleared flag)
            if wire["n"]["when"]["kind"] != "enemies": continue
            ids = []
            for h in wire["ons"]:
                sid = f"Dead_{hexh(h)[-6:]}"
                if not any(s["id"] == sid for s in spec_s):
                    if h in game_dead: spec_s.append({"id": sid, "kind": "flag:" + game_dead[h]})      # (the level's own enemy: its Dead as its room's module writes it)
                    else: spec_s.append({"id": sid, "kind": "enemy@" + brain.logic_class(b.game, lay.find(h)[1]["Gyaml"]), "as_target": tid[h], **({"onload": True} if h in onload else {})})
                ids.append(sid)
            if wire["tk"] in ("chest_appear", "platform_start"):      # (the chest / the platform: AND(Dead) -> the flag at once)
                exports.append({"members": ids, "combine": wire["combine"], "latch": False, "save": now_flag(wire), "save_mode": "write"})
                if not wire["remember"]: continue      # (a chest wire that stays done also raises the cleared flag: the enemies stay gone, GTG room 7's `Logic_Delete` <- cleared)
            fin = [finish[w2["ts"]] for w2 in wires if w2["tk"] == "chest_appear" and set(w2["ons"]) == set(wire["ons"])]      # (the chest's EventFinish of the same enemies is ORed in after the delay: GTG room 7's order)
            exports.append({"members": ids, "combine": wire["combine"], "latch": False, "save": def_flag(wire), "save_mode": "write", "delay": DELAY_FRAMES if fin else DELAY_SHORT, **({"or_flags": fin} if fin else {})})      # (GTG room 7: AND(Dead) -> delay -> OR(chest finish) -> the flag; no latch of ours: the flag is the memory)
        modules.append(("enemies", {"sources": spec_s, "targets": spec_t, "exports": exports}, pieces, refs))
    # ---- 5. target modules: one per fire wall and gate
    for h in sorted(set(targets) - enemy_t):
        row = targets[h]
        if row["kind"] in ("chest", "platform", "slidedoor") or row.get("game"): continue      # (the chest, the platform and the sliding door are the game's copied groups, made below; the level's own objects too)
        tk, a = row["kind"], row["a"]
        rid, spec_s = {}, []
        def rd(fl, rid=rid, spec_s=spec_s):
            if fl not in rid:
                rid[fl] = f"Read_{len(rid):02d}"
                spec_s.append({"id": rid[fl], "kind": read_kind(fl)})
            return rid[fl]
        t = {"id": f"Target_{hexh(h)[-6:]}", "kind": tk, "on": [], "off": []}
        for key in ("on", "off"):
            for wire in row[key]:
                ex = {"members": [rd(f) for f in reads_of(wire)], "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or",
                      "latch": keeps(wire) or (tk == "lift" and wire["n"]["when"]["kind"] != "enemies" and wire.get("report") is None)}      # (A LIFT goes once and stays: oot/lift.py)
                if wire.get("lead") is not None: ex["delay"], ex["held"] = wire["lead"], wire["lead_hold"]      # (shown in a cutscene: when its shot arrives, 1b)
                if wire["remember"] and not (tk == "ladder" and row["off"]):      # ("Stays done": the wire's own memory lives in THIS module, a second flag only this module writes and reads)
                    ex["save"] = wire["stay_flag"] = _flag(b, f"stay/{wire['cid']}")      # (not a ladder that can go back up: its group's saved flag is where it last went, ainb_gen.follow_latest)
                t[key].append(ex)
            t[key + "_needs"] = multi.slot_needs(key, [x["n"] for x in row[key]])
        if tk == "rupeegate":
            # A SILVER RUPEE GATE THAT APPEARS (multi.RUPEE_THENS). Its module is the gate's own, made by rupee_gates after every change (with its rupees and its look
            # when it opens); what the wires say is handed over to it: the flag reads and the `Start` expressions, and the Focus cutscene as it appears when a wire asks
            # for it (the game has that moment too: `ShadowTemple_Room09_SilverToken_Appear`, the Ice Cavern's pair). Not seen in the game
            cw = [w_ for w_ in row["on"] if w_["camera"]]
            b.__dict__.setdefault("rupee_wired", {})[(lay.id, h)] = {"sources": spec_s, "on": t["on"], "on_needs": t.get("on_needs"), "off": t["off"], "off_needs": t.get("off_needs"),
                                                                     "camera": cw[0]["cid"] if cw else None, "toward": from_(cw[0]) if cw else None, "lead": _lead(cw[0]) if cw else {}}
            notes.append(f"silver rupee gate {hexh(h)}" + (f" appears from {len(row['on'])} wire(s)" if row["on"] else "") + (" with the camera" if cw else "")
                         + (f"{',' if row['on'] else ''} goes away from {len(row['off'])} wire(s)" if row["off"] else "") + " (its module: with its rupees)")
            continue
        if tk == "firewall":
            # (a Fire Temple fire-wall segment is driven as the game drives its own, multi.FIRE_TRAP: created and deleted, never forced to burn; the planes and pillars WHOLE)
            if multi.is_fire_trap(a["Gyaml"]): t["kind"] = "firetrap"
            else: t["whole"] = True
            starts = multi.state(b, lay, h, "starts", "on")
            if starts == "on":
                if t["on"]:
                    warn.append(W("info", "firewall-starts-on", "This fire wall starts On, so 'turns on' changes nothing: set it to start Off if it should wait.", change=row["on"][0]["cid"], set=lay.id, hash=h))
                    t["on"] = []
            elif not t["on"]: t["create"] = "never"
            # (Resets, trigger.STAYS_KEPT: a wire that neither stays solved nor is kept in the save follows its Whens. ainb_gen: a segment's Delete, a plane's Burn alone)
            follow = lambda ws: any(not w_["latch"] and not w_["remember"] for w_ in ws)
            if t["on"] and follow(row["on"]): t["on_resets"] = True
            if t["off"] and follow(row["off"]): t["off_resets"] = True
        if tk == "seal":
            # SEAL BARS (the game's enemy counter, oot/multi.py SEAL_PREFIX): up from the load unless a wire brings them, away on the cleared signal. And the game's own
            # placement shape: the counter is linked (`Reference`) to each enemy of the room; ours to each enemy its "goes away" wires wait for (the build moves them all
            # into the Static file with the bars, where the game keeps every one of its counters and their enemies)
            if not t["on"]: t["create"] = "always"
            foes = sorted({h_ for w_ in row["off"] if w_["n"]["when"]["kind"] == "enemies" for h_ in w_["ons"]})
            have = {int(l.get("Dst", -1)) for l in a.get("Links", [])}
            for eh in foes:
                if eh not in have: a.setdefault("Links", []).append({"Dst": byml.U64(eh), "Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h)})
            hold = None if foes else multi.seal_holder(b, lay, h, a, made, warn, touched)      # (no enemy: its own hidden anchor holds it up until an Open wire)
            if hold: warn.append(W("info", "seal-held", SEAL_NO_ENEMY, set=lay.id, hash=h))
            notes.append(f"seal bars {hexh(h)}" + (f" linked to {len(foes)} enemies" if foes else f" with no enemy, held by anchor {hexh(hold)}"))
        pieces_t, refs_t = [(h, row["w"], a)], [(t["id"], h)]
        gt = multi.game_trap(b, lay, h) if t["kind"] == "firetrap" else None
        if gt:      # (ONE OF THE FIRE TEMPLE'S OWN SEGMENTS: its one-segment group goes, and the flag it was deleted on is one more Turn off here, so the room's floor switch still puts it out)
            multi.drop_group(lay, gt[0])
            t["game_off"] = gt[1]
            notes.append(f"the game's fire-wall segment {hexh(h)} taken over from its own group; still out on {gt[1]}")
        if t["kind"] == "firetrap":      # (A FIRE WALL ROW: its other segments in this module, following the anchor's slot. The game's 40 each have a group reading one flag)
            t["row"] = multi.row_slots(b, lay, h, made, targets, b.appears, (row["on"] + row["off"])[0]["cid"], pieces_t, refs_t, warn)
            if t["row"]: notes.append(f"fire wall row {hexh(h)}: {len(t['row']) + 1} segments")
        if tk == "seal" and hold: pieces_t.append((hold,) + lay.find(hold))      # (moved to Static with the bars)
        if tk == "door":
            # A HINGED DUNGEON DOOR (a reported bug, 2026-11-24: a Focus -> Wait -> Lock on one could not be chained): it was left to the older wiring, which
            # builds no Wait. Here it is a target like a gate, locked the game's way (`DoSendAttention`: ainb_gen.SLOT_PROTOS "door"), with the push wall it links
            # booted from its `IsPushMinusZ` / `IsPushPlusZ`, as every door set of the game does. Not seen in the game
            # BARRED OR OPEN (its `starts` setting, oot/options.py; the sliding door's rule, oot/doorset.py): Barred, Link can open it once its Unlock wires say so;
            # Open, its Lock wires shut it and an Unlock opens it again. Either way it follows its LATEST Lock or Unlock (ainb_gen.lock_state, a design decision, 2026-11-24:
            # lock, unlock, lock again), so a Lock wire on a Barred door counts once something has unlocked it, and only Unlock wires on an Open door change nothing.
            # A door saved before the setting (no answer) keeps what its wires said: Unlock wires alone, shut until they come (what wiring an Unlock sets now, triggers.js)
            st_ = multi.state(b, lay, h, "starts", None)
            if st_ is None and t["on"] and not t["off"]: st_ = "locked"
            if st_ == "locked":
                t["starts"] = "locked"
                if t["off"] and not t["on"]:
                    warn.append(W("info", "door-starts-locked", "This door starts Barred and nothing unlocks it, so 'Locks when' changes nothing: set it to start Open if it should wait for that.", change=row["off"][0]["cid"], set=lay.id, hash=h))
                    t["off"] = []
            elif t["on"] and not t["off"]:
                warn.append(W("info", "door-starts-unlocked", "This door starts Open and nothing shuts it, so 'Unlocks when' changes nothing: set it to start Barred.", change=row["on"][0]["cid"], set=lay.id, hash=h))
                t["on"] = []
            dh = _door_wall(lay, a)
            if dh is not None:
                t["wall"] = f"Wall_{hexh(dh)[-6:]}"
                pieces_t.append((dh,) + lay.find(dh)); refs_t.append((t["wall"], dh))
            if h in both:      # (a Door opened Trigger waits for it too: the slot's `IsPlayingEvent`, the source's own flag, written here as step 3 would)
                sid = f"Src_{hexh(h)[-6:]}"
                spec_s.append({"id": sid, "kind": "doorpass", "as_target": t["id"], "out": "IsPlayingEvent"})
                t["exports"] = [{"members": [sid], "combine": "or", "latch": True, "save": src_flag(h), "save_mode": "level"}]
            notes.append(f"hinged door {hexh(h)}: " + ("barred, shut until " if t.get("starts") == "locked" else "can be opened until ") + f"its wire(s)" + (" (its push wall too)" if t.get("wall") else "")
                         + (f", and going through it sets {src_flag(h)}" if h in both else ""))
        if tk == "ladder":
            # THE FALLING LADDER (oot/falls.py, oot/movegroup.py): the ladder and a mover (`GroundControlActor_ResidentMoveTo`) in a ResidentMoveTo group of their own in the
            # Static file, down `drop` m at `speed` m/s when the group's saved flag turns on; the module holds the mover's slot (every input a constant, as the game's 31) and
            # writes the flag from the wire's signal (`TriggerGameDataSetBoolTrue`, as the Fire Temple's cage rooms). The ladder itself is in no module (as the Spirit
            # Temple's lift floor). A stopper beside it (the Deku Tree's room C) is a member, opened with it; one stopper serves one ladder. The cells: movegroup.cells
            from . import falls, movegroup
            if not row["on"]:      # (GOES BACK UP alone: the ladder is up from the load and nothing makes it fall, so nothing is built)
                warn.append(W("info", "ladder-up-alone", LADDER_UP_ALONE, change=row["off"][0]["cid"], set=lay.id, hash=h))
                continue
            drop, speed, said = falls.fall_of(b, lay, h, made)
            lg._to_static(lay, [(h, row["w"], a)], touched)
            p = [float(v) for v in a["Translate"]]
            r = [float(v) for v in a.get("Rotate") or (0.0, 0.0, 0.0)]
            key_ = f"{row['on'][0]['cid']}#mover" if row["on"] else f"fall/{hexh(h)}#mover"
            b._one(lay, {"op": "add", "type": movegroup.MOVER, "translate": p, "rotate": r, "file": "Static"}, key_, made, warn, touched)
            mh = parse_hash(made[key_], made)
            fl = _flag(b, f"move/{hexh(h)}")
            guid, gid = movegroup.make(lay, [h], mh, p, r, [p[0], p[1] - drop, p[2]], speed, fl)
            # (an actor near Link stands still in its group, live and after a load: the Deku Tree's ladder, and the solid copies of the Metal and Wooden Ladders.
            # It is placed as the game places the scenery its groups move, a stand-in that never turns into an actor: the solid copy's base, or a stand-in copy;
            # its collision is baked under the group, oot/standin.py)
            from . import solid, standin
            cur_t = str(a.get("Gyaml"))
            sb = solid.base_of(cur_t) if (lay.id, h) in b.clones else None
            new_t = standin.member_type(b.game, cur_t, sb)
            if new_t:
                a["Gyaml"] = new_t
                if sb: del b.clones[(lay.id, h)]
                else: b.__dict__.setdefault("standins", set()).add(cur_t)
            from . import cut as cutbox_      # (not cut_: that name is the cutscene module in this function, line 607)
            if cutbox_.base_of(cur_t):      # (a Cut Box crosses it: its cut copy is an actor as the solid copy is, which stood still in its group)
                warn.append(W("warning", "ladder-cut", falls.CUT, change=row["on"][0]["cid"] if row["on"] else None, set=lay.id, hash=h))
            t["kind"], t["move_flag"] = "mover", fl
            pieces_t, refs_t = [(h, "Static", a), (mh,) + lay.find(mh)], [(t["id"], mh)]
            st = falls.stopper_of(b, lay, h, made)
            used = b.__dict__.setdefault("stoppers_used", set())
            if st is not None and ((lay.id, st) in used or lg._in_group(lay, st)): st = None
            if st is not None:
                used.add((lay.id, st))
                t["stopper"] = f"Stop_{hexh(st)[-6:]}"
                pieces_t.append((st,) + lay.find(st)); refs_t.append((t["stopper"], st))
            notes.append(f"falling ladder {hexh(h)}: down {drop:g} m at {speed:g} m/s" + ("" if said else " (its own height)") + f", placement group {gid} with mover {hexh(mh)}, flag {fl}"
                         + (f", its stopper {hexh(st)}" if st is not None else "") + (f", back up from {len(row['off'])} wire(s), the latest of the two winning" if row["off"] else ""))
        if tk == "lift":
            # A LIFT THE GAME RUNS AS AN ELEVATOR (oot/lift.py), switched on as the game switches on its Forest Temple room 11 lift: two Areas placed here from its stops,
            # the shaft (Link is on it) and the call area (Link is at its far stop), each ANDed with the wire (latched): `IsInPlayer`, `IsTargetFloor`. Then it carries Link
            # and comes to his floor, by its own motor and speeds, along its own path (Dynamic MoveDirection x MoveDistance, or its rail)
            why = lift.why_not(a)
            if why: warn.append(W("warning", "lift-path", why, change=(row["on"] or row["off"])[0]["cid"], set=lay.id, hash=h))
            zs = None if why else lift.zones(a, lay)
            for role in ("shaft", "call") if zs else ():
                z = zs[role]
                key_ = f"lift/{hexh(h)}#{role}"
                b._one(lay, {"op": "add", "type": "Area", "translate": z["translate"], "scale": z["scale"], "rotate": z["rotate"], "file": row["w"],
                             "dynamic": {"RigidBodyShapeType": 3} if z["round"] else {}, "replace_dynamic": True}, key_, made, warn, touched)
                zh = parse_hash(made[key_], made)
                t[role] = f"{role.capitalize()}_{hexh(h)[-6:]}"
                spec_s.append({"id": t[role], "kind": "area"})
                pieces_t.append((zh,) + lay.find(zh)); refs_t.append((t[role], zh))
            notes.append(f"lift {hexh(h)}: goes {lift.words(a)} at {lift.path_of(a)['speed']:g} m/s" + (f" from {len(row['on'])} wire(s)" if row["on"] else " from the load") + (f", stops from {len(row['off'])}" if row["off"] else "")
                         + (", carries Link and comes to him (its shaft and call area)" if zs else ""))
        if tk == "log":
            t["kind"] = "fallfloor"      # (the stub's slot, ActorLogicFallFloor: ainb_gen.SLOT_PROTOS)
            notes.append(f"falling log: its stub {hexh(h)} falls from the wire")
        if tk == "torch":
            sk, _w, _a = srcinfo.get(h, (None, None, None))
            if h in both:      # (what waits for this torch reads the slot's `Burning`: the source's own flag, written here, as step 3 would)
                sid = f"Src_{hexh(h)[-6:]}"
                spec_s.append({"id": sid, "kind": "candle", "as_target": t["id"], "out": "Burning", **({"onload": True} if h in onload else {})})
                t["exports"] = [{"members": [sid], "combine": "or", "latch": multi.latched(b, lay, h, sk), "save": src_flag(h), "save_mode": "level"}]
                if not trigger.source_resets(a["Gyaml"]): t["keep_lit"] = _flag(b, f"lit/{hexh(h)}")      # (lit by Link, it keeps burning: step 3's loop, here with the wire's)
            notes.append(f"torch {hexh(h)}" + (f" lit from {len(row['on'])} wire(s)" if row["on"] else "") + (f"{',' if row['on'] else ''} put out from {len(row['off'])} wire(s)" if row["off"] else "")
                         + (", and waited for" if h in both else ""))
        # THE FOCUS CUTSCENE (the game's own short look at a gimmick: an `EventRequestActor` linked to the piece and two named anchors, multi.CAMERA_EVENT; it was `FocusOnGimmick_Basic`, the event the game's Jabu and Water
        # Temple shutters use), on what turns the piece on AND on what turns it off: the camera starts at the signal and the piece follows 2 seconds later (ainb_gen.camera_first)
        for key, name_, word in (("on", "camera", "Cam"), ("off", "camera_off", "CamOff")):
            cw = [w_ for w_ in row[key] if w_["camera"]]
            if not cw or not t[key]: continue
            cam_h = multi._camera_actor(b, lay, cw[0]["cid"], h, a, made, warn, touched, from_(cw[0]), slot=key)
            t[name_] = {"id": f"{word}_{hexh(h)[-6:]}", **_lead(cw[0])}
            pieces_t.append((cam_h,) + lay.find(cam_h)); refs_t.append((t[name_]["id"], cam_h))
            t["hold" if key == "on" else "hold_off"] = [_flag(b, f"camdone{'' if key == 'on' else 'off'}/{hexh(h)}")]      # (written when the moment has finished: no replay when Link comes back)
            notes.append(f"camera at the {CAMERA_AT.get(tk, tk)} ({multi.CAMERA_ROW})")
        spec = {"sources": spec_s, "targets": [t], "exports": t.pop("exports", [])}
        modules.append((f"tgt/{hexh(h)}", spec, pieces_t, refs_t))
    # ---- 5b. the sounds (WR-11): a sound wire has no target piece, so its jingle lives in the module of its first source (that source's own module, or the enemy module),
    # reading the wire's signals as a target would. The game puts its jingle in the module of the thing that sets it off (a cracked wall's own module)
    # TELEPORT LINK FROM SEVERAL WHENS SET TO "ALL OF THEM" (then.needs "all" on the wires into one Teleport Spot, as into any slot: multi.slot_needs): ONE event, the AND of the
    # wires (each with its own Wait), in the module of the first. "Any one" stays one event per wire, either sets it off. (It was one event per wire whatever they said: the
    # sweep of 2026-11-24 found ALL built the same bytes as ANY)
    tp_all = {}
    for w_ in wires:
        if w_.get("sound") and not w_.get("part_of") and w_["tk"] == trigger.TELEPORT: tp_all.setdefault(w_["ts"], []).append(w_)
    tp_joined = {}
    for w_ in wires:      # (an enemy's order the same way: the wires into one order of one enemy, of one amount, joined with ALL are one order, told when all are on)
        if w_.get("sound") and not w_.get("part_of") and w_["tk"] in trigger.ORDER_THENS: tp_all.setdefault((w_["ts"], w_["order"]), []).append(w_)
    for ws_ in tp_all.values():
        if len(ws_) > 1 and multi.slot_needs("on", [w_["n"] for w_ in ws_]) == "all":
            tp_joined[ws_[0]["cid"]] = ws_
            for w_ in ws_[1:]: w_["tp_with"] = ws_[0]["cid"]
    def src_module(wire):
        """the module of the wire's first source, or None (Link entering the area, a talk, a flag, Link's state, an enemy Trigger, a sliding door: none of ours)"""
        if not wire["ons"] or wire.get("report") is not None: return None
        first = wire["ons"][0]
        key = "enemies" if srcinfo[first][0] == "enemy" else f"src/{hexh(first)}" if first not in both else f"tgt/{hexh(first)}"      # (a torch that is both: its one module)
        return next((m for m in modules if m[0] == key), None)

    def foe_holder(wire):
        """AN ORDER WHOSE SOURCE HAS NO MODULE OF OURS: the game runs a logic group only with a piece in it (0 of its 3,803 AiGroups has none), and an order has no
        piece of its own (a cutscene brings its requester). Seen 2026-11-25 [game]: an order in such a group was never given, its flag never changed through the
        area's load (runs/logic/foe_kill_load_seen, foe_kill_load_wait; the same order from a floor switch, in the switch's module: given and done, foe_kill_switch).
        So it goes in the module that has the told enemy: one of ours that already names it (an actor is in ONE group: multi.shared_piece_errors), else one of
        its own naming it as the enemies module names each enemy it reads, a slot of its class with no wires (Logic_Create as the class has it: the enemy is
        there from the load, as in enemies_gate). When the level's own logic runs that enemy (its group names it), a module of its own with no piece: step 6 gives
        it a holder at the enemy (module_holder), and the enemy's group stays the game's. The order is read by the enemy's own copy (enemyreport.finish), not its group"""
        h = wire["ts"]
        for m in modules:
            if any(int(r[1]) == h for r in m[3]): return m
        w, a = lay.find(h)
        if lg._in_group(lay, h):
            m = (f"tell/{hexh(h)}", {"sources": [], "targets": [], "exports": []}, [], [])
            modules.append(m)
            return m
        tid = f"Target_{hexh(h)[-6:]}"
        t = {"id": tid, "kind": "enemy@" + brain.logic_class(b.game, a["Gyaml"]), "on": [], "off": [], "whole": True, "create": "always", "on_needs": multi.slot_needs("on", []), "off_needs": "any"}
        m = (f"tell/{hexh(h)}", {"sources": [], "targets": [t], "exports": []}, [(h, w, a)], [(tid, h)])
        modules.append(m)
        return m

    for wire in wires:
        if not wire.get("sound") or wire.get("part_of") or wire.get("tp_with"): continue      # (a more Trigger of a cutscene: read with it, below; a Teleport wire joined to another's event)
        if wire["tk"] in trigger.ORDER_THENS and src_module(wire) is None:      # (an order with no source module of ours: the told enemy's, foe_holder)
            mod = foe_holder(wire)
            if mod is None: continue
        elif not wire["ons"]:      # (LINK ENTERS THE AREA: no source module to put it in. A module of its own, its only piece the cutscene's EventRequestActor, as the game's own lone requester in Hyrule Field)
            mod = next((m for m in modules if m[0] == "load"), None)
            if mod is None:
                mod = ("load", {"sources": [], "targets": [], "exports": []}, [], [])
                modules.append(mod)
        elif wire.get("report") is not None:      # (an enemy Trigger: no module of ours for the enemy. A module of its own, as for Link entering the area)
            mod = next((m for m in modules if m[0] == "report"), None)
            if mod is None:
                mod = ("report", {"sources": [], "targets": [], "exports": []}, [], [])
                modules.append(mod)
        else:
            first = wire["ons"][0]
            key = "enemies" if srcinfo[first][0] == "enemy" else f"src/{hexh(first)}" if first not in both else f"tgt/{hexh(first)}"      # (a torch that is both: its one module)
            mod = next((m for m in modules if m[0] == key), None)
            if mod is None:      # (no module of ours for it: a sliding door's own door set, a game wall read through its flag. A module of its own, as for an enemy Trigger)
                mod = next((m for m in modules if m[0] == "reads"), None)
                if mod is None:
                    mod = ("reads", {"sources": [], "targets": [], "exports": []}, [], [])
                    modules.append(mod)
        spec = mod[1]
        if wire["tk"] == cut_.KIND:      # (YOUR OWN CUTSCENE: its event requester in the module of what sets it off, started by the wire's signals, played once)
            n_ = len(spec.setdefault("cutscenes", []))
            ids, groups = [], []
            for x in [wire] + [w_ for w_ in wires if w_.get("part_of") == wire["cid"]]:      # (its When, then its more Triggers: each combined on its own, then joined)
                at = len(ids)
                for f in reads_of(x):
                    ids.append(f"CutIn_{n_:02d}_{len(ids):02d}")
                    spec["sources"].append({"id": ids[-1], "kind": read_kind(f)})
                groups.append((list(range(at, len(ids))), x["combine"] if x["n"]["when"]["kind"] != "enemies" else "or"))
            xs_ = [wire] + [w_ for w_ in wires if w_.get("part_of") == wire["cid"]]
            joined = "or" if wire["n"]["then"].get("join") == "any" else "and"
            load_g = [k for k, x in enumerate(xs_) if x["n"]["when"]["kind"] == trigger.LOAD]
            by_way = len(load_g) == len(xs_) or (load_g and joined == "or")      # (Link entering sets it off alone, or as ANY one of its Triggers: by each way in)
            groups_ = arrival_groups(lay) if by_way else []
            toward = from_(wire)
            if not wire["ons"]:      # (Link enters the area, a talk, a flag: no piece. The requester and the camera's side: the arrival point nearest the pieces this level placed)
                toward, spot = arrival(lay, touched)
                wk_ = wire["n"]["when"]["kind"]
                if len(groups_) < 2: notes.append(("cutscene as Link enters the area, " if wk_ == trigger.LOAD else f"cutscene on '{trigger.LABELS[wk_]}', ") + (f"its requester at the arrival {spot}" if spot else "no arrival point in this set: its requester at the area's middle"))
                if wk_ == trigger.LOAD: warn.append(W("info", "load-cutscene", "This cutscene plays as Link enters the area, " + ("every time he arrives" if wire["n"]["then"].get("repeat") else "once (the first time)") + (", whichever way he comes in." if len(groups_) > 1 else "."), change=wire["cid"], set=lay.id))
            spots, reqs = [], None
            if len(groups_) > 1:      # (BY EACH WAY IN: a requester by each group of arrival points, each asking only for Link arriving there; arrival_zones)
                mids = arrival_zones(b, lay, mod, name, made, warn, touched)
                if len(load_g) == len(xs_): toward, spots = mids[0], mids[1:]
                else:      # (ANY of Link entering and other Triggers: the first requester by the others, as for them alone)
                    toward = next((from_(x) for k, x in enumerate(xs_) if k not in load_g and x["ons"]), toward)
                    spots = mids
                notes.append(f"cutscene as Link enters the area: a requester by each of its {len(mids)} groups of arrival points, each only for Link arriving there")
            req, shots = cut_.place(b, lay, wire["cid"], wire["n"]["then"]["steps"], made, warn, touched, toward, spots)
            rid = f"Cut_{n_:02d}"
            mod[2].append((req,) + lay.find(req)); mod[3].append((rid, req))
            if spots:
                others = [k for k in range(len(xs_)) if k not in load_g]
                reqs = [{"id": rid, "arrival": 0}] if not others else [{"id": rid, "groups": others}]
                for k in range(1, len(spots) + 1):
                    h_ = parse_hash(made[f"{wire['cid']}#cutscene{k}"], made)
                    mod[2].append((h_,) + lay.find(h_)); mod[3].append((f"{rid}_{k}", h_))
                    reqs.append({"id": f"{rid}_{k}", "arrival": k if not others else k - 1, **({"groups": load_g} if others else {})})
            from_load = bool(load_g)
            spec["cutscenes"].append({"members": ids, "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "id": rid, "hold": wire["cut_hold"],
                                      **({"requesters": reqs} if reqs else {}),
                                      **({"rise": True} if wire["n"]["then"].get("repeat") else {}),      # (repeat: each time the signal turns on, as Teleport Link)
                                      **({"delay": LOAD_RISE} if wire["n"]["then"].get("repeat") and from_load else {}),      # (repeat from Link entering the area: each time he arrives)
                                      **({"groups": groups, "join": joined} if len(groups) > 1 else {})})
            if len(groups) > 1: notes.append(f"cutscene set off by {len(groups)} Triggers joined with {joined.upper()} (not seen in the game)")
            notes.append(f"cutscene of {len(wire['n']['then']['steps'])} step(s), {len(shots)} shot(s) ({cut_.row_name(b, lay.id, wire['cid'])})")
            continue
        if wire["tk"] == trigger.TELEPORT:      # (TELEPORT LINK: its event requester in the module of what sets it off, linked to the Link Spot; each rise after the load, nothing kept)
            n_ = len(spec.setdefault("cutscenes", []))
            ws_ = tp_joined.get(wire["cid"], [wire])
            ids, groups = [], []
            for x in ws_:      # (each wire combined on its own, after its own Wait; several are joined with AND)
                at = len(ids)
                for f in reads_of(x):
                    ids.append(f"CutIn_{n_:02d}_{len(ids):02d}")
                    spec["sources"].append({"id": ids[-1], "kind": read_kind(f)})
                groups.append([list(range(at, len(ids))), x["combine"] if x["n"]["when"]["kind"] != "enemies" else "or", x.get("lead")])
            all_load = all(x["n"]["when"]["kind"] == trigger.LOAD for x in ws_)
            groups_ = arrival_groups(lay) if all_load else []
            toward, spots, reqs = from_(wire) if wire["ons"] else arrival(lay, touched)[0], [], None      # (the requester by what sets it off when the spot is out of its reach)
            if len(groups_) > 1:      # (from Link entering the area: by each way in, as a cutscene's)
                mids = arrival_zones(b, lay, mod, name, made, warn, touched)
                toward, spots = mids[0], mids[1:]
                notes.append(f"teleport as Link enters the area: a requester by each of its {len(mids)} groups of arrival points, each only for Link arriving there")
            req = cut_.place_warp(b, lay, wire["cid"], wire["ts"], made, warn, touched, toward, spots)
            rid = f"Cut_{n_:02d}"
            mod[2].append((req,) + lay.find(req)); mod[3].append((rid, req))
            if spots:
                reqs = [{"id": rid, "arrival": 0}]
                for k in range(1, len(spots) + 1):
                    h_ = parse_hash(made[f"{wire['cid']}#teleport{k}"], made)
                    mod[2].append((h_,) + lay.find(h_)); mod[3].append((f"{rid}_{k}", h_))
                    reqs.append({"id": f"{rid}_{k}", "arrival": k})
            spec["cutscenes"].append({"members": ids, "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "id": rid, "hold": None, "rise": True,
                                      **({"requesters": reqs} if reqs else {}),
                                      **({"groups": groups, "join": "and"} if len(ws_) > 1 else {"delay": wire["lead"]} if wire.get("lead") else {})})      # (a Wait before it: the game's delay, then its rise)
            if any(x["n"]["when"]["kind"] == trigger.LOAD for x in ws_):      # (from Link entering the area: it rises as he arrives, LOAD_RISE)
                spec["cutscenes"][-1]["delay"] = max(float(spec["cutscenes"][-1].get("delay") or 0.0), LOAD_RISE)
            notes.append(f"teleport Link to the Teleport Spot {hexh(wire['ts'])} ({cut_.row_name(b, lay.id, wire['cid'])})" + (f", {wire['wait_s']:g} s after" if wire.get("wait_s") else "")
                         + (f", when ALL of its {len(ws_)} Triggers are on" if len(ws_) > 1 else ""))
            continue
        if wire["tk"] in trigger.ORDER_THENS:      # (AN ENEMY ORDER: its saved flag set in the module of what sets it off, once each time the wire turns on (the game's flag writer fires as its
            # input turns on [program]); the enemy's own copy does it and turns the flag off (enemyreport.order, built at enemyreport.finish). At a load too, when the wire is on then)
            n_ = len(spec.setdefault("orders", []))
            ws_ = tp_joined.get(wire["cid"], [wire])
            ids, groups = [], []
            for x in ws_:      # (each wire combined on its own, after its own Wait; several are joined with AND, as Teleport Link's)
                at = len(ids)
                for f in reads_of(x):
                    ids.append(f"Do_{n_:02d}_{len(ids):02d}")
                    spec["sources"].append({"id": ids[-1], "kind": read_kind(f)})
                groups.append([list(range(at, len(ids))), x["combine"] if x["n"]["when"]["kind"] != "enemies" else "or", x.get("lead")])
            try: fl = enemyreport.order(b, lay, wire["ts"], wire["order"])
            except ValueError as e:      # (checked as the wire was read: only a saved flags switch turned off between can get here)
                warn.append(W("error", "enemy-order", str(e), change=wire["cid"], set=lay.id, hash=wire["ts"]))
                continue
            spec["orders"].append({"members": ids, "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "flag": fl,
                                   **({"groups": groups, "join": "and"} if len(ws_) > 1 else {"delay": wire["lead"]} if wire.get("lead") else {})})
            notes.append(f"tell the enemy {hexh(wire['ts'])}: {wire['order']} ({cut_.row_name(b, lay.id, wire['cid'])})" + (f", {wire['wait_s']:g} s after" if wire.get("wait_s") else "")
                         + (f", when ALL of its {len(ws_)} Triggers are on" if len(ws_) > 1 else ""))
            continue
        if wire["tk"] == trigger.DOOR_CHANNEL:      # (A DOOR'S TP CHANNEL, oot/tpdoor.py: the channel's saved flag set and the door's other channel flags cleared, as the wire turns on
            # (the game's pulse, Fire Temple room 04: one flag set and the other cleared each time its switch turns on); the door's own event reads them)
            from . import tpdoor
            n_ = len(spec.setdefault("orders", []))
            ids = []
            for f in reads_of(wire):
                ids.append(f"Ch_{n_:02d}_{len(ids):02d}")
                spec["sources"].append({"id": ids[-1], "kind": read_kind(f)})
            fl, clears = tpdoor.switch_flags(b, lay, wire["ts"], wire["n"]["then"]["amount"], made)
            spec["orders"].append({"members": ids, "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "flag": fl, "clears": clears,
                                   **({"delay": wire["lead"]} if wire.get("lead") else {})})
            notes.append(f"door {hexh(wire['ts'])} leads to TP Channel {wire['n']['then']['amount']}" + (f", {wire['wait_s']:g} s after" if wire.get("wait_s") else ""))
            continue
        n_ = len(spec.setdefault("sounds", []))
        ids = []
        for f in reads_of(wire):
            ids.append(f"Snd_{n_:02d}_{len(ids):02d}")
            spec["sources"].append({"id": ids[-1], "kind": read_kind(f)})
        spec["sounds"].append({"members": ids, "combine": wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", "jingle": wire["n"]["then"].get("jingle", 0),
                               **({"pre": LOAD_RISE} if wire["n"]["when"]["kind"] == trigger.LOAD else {})})      # (from Link entering the area: as he arrives, LOAD_RISE)
        notes.append(f"jingle {wire['n']['then'].get('jingle', 0)} from {len(wire['ons'])} object(s)")
    if test_mode() and os.environ.get("ZMAKER_TEST_AUTOSAVE") and modules and not getattr(b, "autosave_added", False):
        modules[0][1]["autosave"] = int(os.environ["ZMAKER_TEST_AUTOSAVE"])      # (a forced autosave: once per build, in the first module)
        b.autosave_added = True
        b.autosave_frames = int(os.environ["ZMAKER_TEST_AUTOSAVE"])
    # ---- 6. write the modules and their groups
    info = []
    for key, spec, pieces, refs in modules:
        if not pieces:      # (no piece: a holder, the game's requester that never requests. At the told enemy, else where Link arrives, else the middle of the pieces placed;
            # for Link entering the area, one by each group of arrival points, so one is near him whichever way he came in: whether a group runs with all its pieces out of
            # their CalcRadius is not known [unknown])
            ats = ([lay.find(parse_hash(key.split("/", 1)[1], made))[1]["Translate"]] if key.startswith("tell/") else [group_middle(g) for g in arrival_groups(lay)] if key == "load" else [])
            ats = ats or [arrival(lay, touched)[0] or [0.0, 0.0, 0.0]]
            spec["holders"] = []
            for k, at in enumerate(ats):
                hh = module_holder(b, lay, name + "/" + key + (f"/{k}" if k else ""), at, made, warn, touched)
                pieces.append((hh,) + lay.find(hh))
                refs.append(("Hold" + (f"_{k}" if k else ""), hh))
                spec["holders"].append(refs[-1][0])
            notes.append(f"{key.split('/')[0]}: no piece of its own, held by a hidden requester (the game's own, Graveyard_Adult; not seen in the game)")
        mname = multi._name(b, lay, name + "/" + key)
        moved = lg._to_static(lay, pieces, touched)
        data, rel = make_multi_module(lg._logic(b), mname, spec)
        b.extra_files[rel] = (data, None, None)
        group = b.fresh_hash(lay, f"{mname}#group", made)
        made[f"{mname}#group"] = group
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mname, mname),
                                                           "References": [{"Id": i, "Path": i, "Reference": byml.U64(h)} for i, h in refs]})
        info.append(f"{key.split('/')[0]} {mname}" + (f" (moved to Static: {', '.join(moved)})" if moved else ""))
    for h, row in targets.items():      # (a platform: the game's lift group copied, its module made for the flags, its own flags renamed)
        if row["kind"] != "platform" or row.get("game"): continue
        ws, flags, groups = row["on"], [], []
        for wire in ws:
            idx = []
            for f in reads_of(wire):
                if f not in flags: flags.append(f)
                idx.append(flags.index(f))
            groups.append((idx, wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", keeps(wire), wait_(wire)))
        needs = multi.slot_needs("on", [w_["n"] for w_ in ws])
        trig_ = {"when": {"kind": ws[0]["n"]["when"]["kind"], "on": []}, "then": {k: v for k, v in ws[0]["n"]["then"].items() if k != "needs"}, "flags": flags, "flag_groups": groups, "join": "and" if needs == "all" else "or", "own_flags": True}
        if any(w_["remember"] for w_ in ws): trig_["stay_flag"] = _flag(b, f"stay/{ws[0]['cid']}")
        info.append("platform: " + lg.platform_general(b, lay, trig_, ws[0]["cid"], made, warn, touched))
    for h, row in targets.items():      # (a sliding door: the game's door set copied, its lock inputs <- the wires' flags: locked = lock AND NOT unlock. oot/doorset.py)
        if row["kind"] != "slidedoor" or row.get("game"): continue
        from . import doorset
        def slot_(ws):
            flags, groups = [], []
            for wire in ws:
                idx = []
                for f in reads_of(wire):
                    if f not in flags: flags.append(f)
                    idx.append(flags.index(f))
                groups.append((idx, wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", keeps(wire), wait_(wire)))
            return {"flags": flags, "flag_groups": groups, "join": "and" if multi.slot_needs("on", [w_["n"] for w_ in ws]) == "all" else "or"}      # (a second wire into either slot joins as ANY unless it says ALL)
        ws = row["on"]
        trig_ = slot_(ws)
        if row["off"]: trig_["lock"] = slot_(row["off"])
        cw = [w_ for w_ in ws if w_["camera"]]
        if cw:      # (the wire's "Focus cutscene": the game's own short look at a gimmick, an `EventRequestActor` at the door linked to it)
            trig_["camera"] = {"hash": multi._camera_actor(b, lay, cw[0]["cid"], h, row["a"], made, warn, touched, from_(cw[0])), "hold": _flag(b, f"camdone/{hexh(h)}"), **_lead(cw[0])}
        cl = [w_ for w_ in row["off"] if w_["camera"]]
        # (a door a Focus node or your cutscene shows unlocks / locks when the shot arrives (1b's `lead`), at once once the cutscene has played; a design decision, 2026-11-17:
        # e.g. the camera turns to show a door, which locks a second or so later. A Wait node too. Each in its own wire's flag group: slot_ `wait_`)
        if cl: trig_["lock"]["camera"] = {"hash": multi._camera_actor(b, lay, cl[0]["cid"], h, row["a"], made, warn, touched, from_(cl[0]), slot="off"), **_lead(cl[0])}
        if any(w_["remember"] for w_ in ws):
            trig_["stay_flag"] = _flag(b, f"stay/{ws[0]['cid']}")
            for w_ in ws: w_["stay_flag"] = trig_["stay_flag"]
        info.append("door: " + doorset.apply(b, lay, h, (ws + row["off"])[0]["cid"], made, warn, touched, trig_))
    for h, row in targets.items():      # (a chest: the game's chest-appear group copied, its module made for the flags; its own EventFinish raises `finish`)
        if row["kind"] != "chest" or row.get("game"): continue
        ws, flags, groups, gws = row["on"], [], [], row["off"]
        no_scene = all(w_["n"]["then"].get("scene") is False for w_ in ws)

        def group_of(wire, shot):
            idx = []
            for f in reads_of(wire):
                if f not in flags: flags.append(f)
                idx.append(flags.index(f))
            # (its wait: a Wait node always; your cutscene's shot of it only with its own scene off, as before: with the scene on its own event shows it)
            return (idx, wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", keeps(wire), wait_(wire, shot=shot))
        for wire in ws: groups.append(group_of(wire, no_scene))
        if not ws:      # (A CHEST WITH ONLY DISAPPEAR WIRES (multi.OFF_THENS "chest_disappear"): there from the load, made through the game's chest group at once and with no
            # scene (its `Clear`, as a chest whose scene is off: runs/logic load_chest_wait), so that its prefab can be taken away
            flags.append(LOAD_READ)
            groups.append(([len(flags) - 1], "or", False, None))
            no_scene = True
        gone = [group_of(wire, True) for wire in gws]      # (A CHEST THAT DISAPPEARS: its wires join as its Appear wires do, into the prefab's `PrefabAllDelete`, ainb_gen.make_chest_module)
        needs = multi.slot_needs("on", [w_["n"] for w_ in ws]) if ws else "any"
        first = (ws or gws)[0]
        then_ = {k: v for k, v in first["n"]["then"].items() if k != "needs"} if ws else {"kind": "chest_appear", "target": first["n"]["then"]["target"]}
        trig_ = {"when": {"kind": first["n"]["when"]["kind"] if ws else trigger.LOAD, "on": []}, "then": then_, "flags": flags, "flag_groups": groups, "join": "and" if needs == "all" else "or", "finish_flag": finish[h]}
        if gone:
            trig_["gone_groups"], trig_["gone_join"] = gone, "and" if multi.slot_needs("off", [w_["n"] for w_ in gws]) == "all" else "or"
            if any(w_["remember"] for w_ in gws): trig_["gone_flag"] = _flag(b, f"gone/{hexh(h)}")      # ("Stays done": gone for good, kept in a saved flag)
        trig_["own_flags"] = True      # (the copied group's flags are OURS: nothing from the game's save, or from an earlier chest, can make it "cleared" at load)
        trig_["opened_flag"] = _flag(b, f"opened/{hexh(h)}")      # (an opened chest is gone when Link comes back, in every case)
        if h in both: trig_["opened_signal"] = src_flag(h)      # (a chest that is also a When: its opening, written here as step 3 writes a placed chest's)
        # (THE CHEST'S OWN SCENE: on unless every wire into it turns it off (the Action's Focus cutscene tool). Off, it is made with no scene; shown in your cutscene, when the shot arrives)
        if no_scene: trig_["then"]["scene"] = False
        else: trig_["then"].pop("scene", None)
        if any(w_["remember"] for w_ in ws):      # (the chest stays done: its cause is remembered)
            trig_["stay_flag"] = _flag(b, f"stay/{ws[0]['cid']}")
            for w_ in ws: w_["stay_flag"] = trig_["stay_flag"]
        info.append("chest: " + lg.chest_general(b, lay, trig_, first["cid"], made, warn, touched) + (f"; disappears from {len(gws)} wire(s)" + ("" if ws else ", there from the load") if gws else ""))
    for h, row in targets.items():
        # AN OBJECT THE LEVEL'S OWN LOGIC RUNS (oot/gameslot.py): each side's wires joined as a slot of ours joins them (their Waits, ALL or ANY, "Stays done", the
        # Focus cutscene), the latest of on and off winning, built into its room's module, copied, and merged into the slot's own input beside the game's own wiring
        if not row.get("game"): continue
        from . import gameslot
        sides = [k_ for k_ in ("on", "off") if row[k_]]
        try: pl_ = gameslot.plan(b, lay, h, row["game"], sides)
        except ValueError as e:
            warn.append(W("error", "condition-source", str(e), change=(row["on"] + row["off"])[0]["cid"], set=lay.id, hash=h))
            continue

        def side_(ws, key, row=row):
            if not ws: return None
            flags, groups = [], []
            for wire in ws:
                idx = []
                for f in reads_of(wire):
                    if f not in flags: flags.append(f)
                    idx.append(flags.index(f))
                once = keeps(wire) or (row["game"] == "platform" and key == "on" and wire["n"]["when"]["kind"] != "enemies" and wire.get("report") is None)      # (A LIFT goes once and stays: as step 5's)
                groups.append((idx, wire["combine"] if wire["n"]["when"]["kind"] != "enemies" else "or", once, wait_(wire)))
            sd = {"kinds": [read_kind(f) for f in flags], "flag_groups": groups, "join": "and" if multi.slot_needs(key, [w_["n"] for w_ in ws]) == "all" else "or"}
            if any(w_["remember"] for w_ in ws):      # ("Stays done": kept in a saved flag of the wire, as a copied group keeps it)
                sd["stay"] = _flag(b, f"stay/{ws[0]['cid']}")
                for w_ in ws: w_["stay_flag"] = sd["stay"]
            cw = [w_ for w_ in ws if w_["camera"]]
            if cw:      # (the Focus cutscene first: its requester a reference of the level's own group, gameslot._ours)
                ch_ = multi._camera_actor(b, lay, cw[0]["cid"], h, row["a"], made, warn, touched, from_(cw[0]), slot=key)
                sd["camera"] = {"id": f"{'Cam' if key == 'on' else 'CamOff'}_{hexh(h)[-6:]}", "hash": ch_, "hold": _flag(b, f"camdone{'' if key == 'on' else 'off'}/{hexh(h)}"), **_lead(cw[0])}
            return sd
        job = {"kind": row["game"], "on": side_(row["on"], "on"), "off": side_(row["off"], "off"), "flags": {k_: _flag(b, f"g{k_}/{hexh(h)}", savedflags.RESET_SIGNAL) for k_ in sorted(pl_["deep"])}, "zones": {}}
        if pl_["done"]:      # (a chest prefab's EventFinish: made at once at a load, through its Clear. Kept in the save only when the wire stays done)
            job["done"] = _flag(b, f"chestdone/{hexh(h)}", None if (job["on"] or {}).get("stay") else savedflags.RESET_SIGNAL)
        if pl_["zones"]:      # (A LIFT WHOSE INPUTS ARE CONSTANTS (Meg's stage): its shaft and call area placed from its stops, as a lift of ours, read in its own module)
            why = lift.why_not(row["a"])
            if why:
                warn.append(W("error", "lift-path", why, change=(row["on"] + row["off"])[0]["cid"], set=lay.id, hash=h))
                continue
            zs = lift.zones(row["a"], lay)
            for role in pl_["zones"]:
                z = zs[role]
                key_ = f"gslift/{hexh(h)}#{role}"
                b._one(lay, {"op": "add", "type": "Area", "translate": z["translate"], "scale": z["scale"], "rotate": z["rotate"], "file": "Static",
                             "dynamic": {"RigidBodyShapeType": 3} if z["round"] else {}, "replace_dynamic": True}, key_, made, warn, touched)
                job["zones"][role] = parse_hash(made[key_], made)
        gameslot.want_then(b, lay, h, job)
        info.append(f"the level's own {row['game']} {hexh(h)} ({pl_['cls']}, {pl_['depth']} module(s) in): " + ", ".join(f"{p_['input']} {p_['rule']}" for p_ in pl_["points"]) + " (its room's logic, copied at the build's end)")
    for h, row in targets.items():
        b.appears[(lay.id, "trigger", h)] = (row["on"] + row["off"])[0]["cid"]
        multi.note_wire(b, lay, (row["on"] + row["off"])[0]["cid"], h, [x for w_ in row["on"] + row["off"] for x in w_["ons"]])
    for w_ in wires:      # (for the readout: which flags a wire raises and what it needs)
        rec = {"cid": w_["cid"], "when": w_["n"]["when"]["kind"], "then": w_["tk"], "kind": w_["n"]["then"].get("kind"), "ons": [(lay.id, h) for h in w_["ons"]], "combine": w_["combine"], "remember": w_["remember"], "target": (lay.id, (w_["ons"][0] if w_["ons"] else None) if w_.get("sound") else w_["ts"]),
               "flags": {"def": w_.get("def_flag"), "now": w_.get("now_flag"), "stay": w_.get("stay_flag") or w_.get("arm_flag")}, "sources": {h: "report" if w_.get("report") is not None else srcinfo[h][0] for h in w_["ons"]}}
        b.__dict__.setdefault("signal_wires", []).append(rec)
    seen = all(w_.get("report") is None and (srcinfo[h][0], w_["tk"]) in SEEN_WIRES for w_ in wires for h in w_["ons"]) and not any(w_["n"]["when"]["kind"] in trigger.NO_PIECE + (trigger.SONG,) for w_ in wires)      # (Link enters the area, a talk, a flag, a Song Spot: never seen)
    if not seen: warn.append(W("info", UNTESTED[0], UNTESTED[1], change=wires[0]["cid"], set=lay.id))
    return f"signal layer: {len(wires)} wire(s) -> {len(modules)} module(s), {len(b.saved_flags)} flag(s) so far: " + "; ".join(info + notes)

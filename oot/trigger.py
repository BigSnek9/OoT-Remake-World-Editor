"""General triggers, "When ... then ..." (MAKER.md 15 C): the backend. One document change for every chest that appears, gate that
opens or platform that starts, built through the game's own presets wherever one matches and reported as `needs-logic` where none
does. The generated logic modules (oot/ainb.py) plug in through `register_logic`.

Document change:
  {"op": "trigger", "id", "set": "<Area>/<Set>",
   "when": {"kind": "switch" | "torch" | "enemies", "on": [<piece hash or "@id">, ...]},
   "then": {"kind": "chest_appear" | "gate_open" | "platform_start", "target": <piece hash or "@id">, "how"?: "drop" | "magic"}}
  kind "switch": floor, hit, eye... switches; "torch": a candle to light (Obj_CandleStick_*); "enemies": enemy pieces (every one
  must be defeated). `how` only for chest_appear: "drop" (the chest drops in) or "magic" (it materializes); left out, the style the
  switch's preset has.

Built by a preset today (the same groups the `condition` change copies, so they are as proven as they are there):
  one switch  -> chest_appear (drop: hit or eye switch; magic: floor switch or candle)   (oot.appear)
  one torch   -> chest_appear (magic, the candle)
  one switch  -> gate_open (floor switch with the Forest Temple wide gate, eye switch with the shutter)
  one switch  -> platform_start (the Jabu-Jabu hit switch with the Jabu-Jabu lift: Jabu room 1's group; one-way, untested)
Everything else (enemies, several switches or torches, any other platform, a style or a switch with no group) is `needs-logic`
(blocks) with the reason, unless a provider is registered for that pair of kinds.

The old `condition` change still works and maps onto this: `from_condition(c)` gives the trigger, `as_condition(c)` the other way.

A logic provider is `provider(b, lay, trig, cid, made, warn, touched) -> log line`, registered with
`register_logic(when_kind, then_kind, provider, multi=False, note="")`. It runs on the layout `lay` of the change like
`appear.apply` does (add the helper objects, the `AiGroups` entry, set the target's keys) and may add files to the mod through
`b.extra_files[romfs path] = (data, dict_id or None, original size or None)` (the build writes them, compressed, and counts them
in the size table). `trig` is the normalised change (`normalize`). Providers are looked up in `oot.logic_triggers` when that module
exists (it registers itself on import)."""
import importlib
import re
import os

from . import appear, savedflags
from .build import ChangeError, W, hexh, parse_hash

from . import enemywhen as _enemywhen
# ENEMY TRIGGERS (a design decision, 2026-11-19): an enemy that is hit, hurt, stunned, low on health or hit by an attack. The enemy's own copy sets a saved flag
# (oot/enemyreport.py); the signal layer reads it (oot/signals.py). The choices are on the enemy's card: oot/enemywhen.py
REPORT_KINDS = tuple(_enemywhen.KINDS)
# ENEMY ORDERS (a design decision, 2026-11-25): a Then whose target is an enemy; oot/enemywhen.py ORDERS. Built by the signal layer as
# the order's saved flag, set once each time the wire turns on (the game's TriggerGameDataSetBoolTrue fires as its input turns on [program, atlas]); the enemy's
# own copy does it and clears the flag (oot/enemyreport.py order)
ORDER_THENS = tuple(_enemywhen.ORDERS)
ORDER_NOTE = ("The wire turns on a saved flag each time its Whens turn on; the enemy's own copy reads it, does it once and turns it off. "
              "Seen in the game on the AI side (defeat, hurt, set, fill, can't be hurt); the rest is built from the files.")
REPORT_NOTE = ("The enemy's own copy sets a saved flag when it happens, and the wire reads it. Once set off it stays set off until Link leaves the map "
               "(or for good, if it stays done). Built from the files; not seen in the game.")
REPORT_OLD = ("An enemy Trigger needs the newer wiring, and these wires were built the older way (something else wired here can't be built "
              "the newer way), so this one is left out.")
# A DOOR IS OPENED (a design decision, 2026-11-24): on once Link has gone
# through a door, until the signal resets as he leaves the area. [files] the game's rooms read it off their doors: the sliding door set's `IsPlayingEvent` (Ice Cavern
# room 04: the White Wolfos appear; Dodongo's Cavern's mini-boss rooms: the Lizalfos; Jabu-Jabu room 09: a flag 160 frames later; Forest Temple room 08 and the Gerudo
# Training Ground's room 02 write flags), which the hinged `ActorLogicDungeonDoor` has too. Built by the signal layer only (oot/signals.py). A door the level placed:
# a sliding door's own door set writes the signal (oot/doorset.py), a hinged one gets a slot. A door of the level's own (since 2026-11-24): its
# room's module is copied with the read in it (oot/gamedoor.py). Either way through. Not seen in the game
DOOR = "door"
DOOR_NOTE = ("On once Link has gone through the door (either way), until he leaves the area: read off the door as the game's own rooms do (the Ice Cavern's White "
             "Wolfos appear when Link comes in). A door you placed, or one of the level's own: its room's logic is copied with that read added. Built from the files; "
             "not seen in the game.")
DOOR_OLD = ("A door Trigger needs the newer wiring, and this wire was built the older way (something else wired here can't be built the newer way), "
            "so it is left out.")
WHEN_KINDS = ("switch", "torch", "enemies", "chest", "near", "broken", "struck", DOOR, "song") + REPORT_KINDS + ("load", "talk", "flag", "check")      # (the Whens of an object first, as web/js/edit/changes.js TRIGGER_WHEN; the ones with no object, NO_PIECE, last)
# LINK PLAYS A SONG HERE (a design decision, 2026-11-28): "song" {"on": [one Song Spot]}: on once Link has played the spot's
# song (its card's choice) standing in its box. The spot's own event sets a saved flag (oot/ocarina.py, the game's Triforce marks' way) and the target reads it,
# as a flag When does (oot/signals.py); so the spot is not a source module of its own. Built by the signal layer only. Not seen in the game
SONG = "song"
# LINK ENTERS THE AREA (a design decision, 2026-11-16): a When
# with NO piece (`on` is empty), on from the moment the area loads. Built by the signal layer only (oot/signals.py): the target's own module reads the game's
# always-on node (ainb_gen.const_true: OperateInvertBool with its input a constant 0) in place of a source's flag. The game makes things there from the load the
# same way, a constant Logic_Create 1. A chest or a lift too: their copied groups read the always-on node as they read a flag (oot/logic_general.py _flag_sources), so the
# chest's appear event plays as Link arrives (with its scene off, the game's own `Clear` makes it at once, as a room's saved flag read at load does) and the lift goes
# down; with a Wait, that long after. Not seen in the game
# A CUTSCENE AS THE AREA LOADS (2026-11-16: a cutscene on a lone When never played; it was refused): its event requester is started by the
# always-on node, held by its own "has played" flag, in a module of its own (oot/signals.py step 5b). The game starts events on entry that way: a level signal read straight
# into `EventRequestTrigger` (Land_Kokiri_House_A_Prefab el 7-9: a saved flag already on as the area loads; GoronCity_Child_Prefab el 30-32), and puts a lone
# EventRequestActor in a group of its own (LonLonRanch_Adult_NoTerrain_Prefab_3de2, Hyrule Field). A jingle on its own too: the game never has a logic group with no
# piece in it (0 of 3,803 AiGroups), so a module that would have none is given a holder, the hidden EventRequestActor with no event that holds Seal Bars up (oot/multi.py
# seal_holder: a real actor, seen in the game 2026-11-25), as the lone requester groups above hold theirs. What turns on at the load (Link entering the area, a flag
# already set) is seen off for one frame first (oot/signals.py LOAD_RISE), so a jingle, Teleport Link and a repeating cutscene, which start when their Whens turn on,
# start as Link arrives
LOAD_SOUNDS = ("cutscene", "play_jingle")
LOAD = "load"
# TALKED TO and A FLAG (a design decision, 2026-11-23): two more Whens with NO piece. Each is one saved Bool, read
# in the target's module by the game's own reader, where Link entering the area reads the always-on node (oot/signals.py `no_piece_read`).
#   "talk" {"who": a character id of the document}: on once that person's talk has ended. The flag is savedflags.talk_end_flag; oot/npc.py sets it at every end of
#       their talk (talk_people below says whose). It stays set and is saved, as the game's own "has talked" flags (HaveTalked_Special.*) are.
#       {"who": GAME_WHO + an actor type}: one of the game's people, by kind (as the game's talk files and its HaveTalked flags are): oot/gametalk.py puts the
#       SetFlag at every end of every talk Link can start with that kind (talk_entries, end_arrows; a design decision, 2026-11-23)
#   "flag" {"flag": a name, "not"?: true}: on while the flag is set (with not: while it is not). A name a talk of yours sets or checks (oot/npc.py talk_flags "own"),
#       or a flag of the game's table: a Bool is read with `HoldGameDataGetBoolSimple` (1,815 uses in the game's modules), a story flag (BoolExp) with
#       `HoldGameDataGetBoolExpSimple` (173 uses, e.g. Death Mountain Trail's on `SageOfFire_IsCompleted_Exp`). Joined with other Triggers by the AND node it is
#       the Logic's check of a flag. Read from the files; not seen in the game
TALK, FLAG = "talk", "flag"
# LINK'S STATE (a design decision, 2026-11-25): "check" {"flag": a check of oot/checks.py, "not"?: true}, on while it is so:
# Link's hearts, rupees or Gold Skulltula tokens, his ammo, his age, day or night, the Iron Boots. The check rides in `flag`, as a flag When's name does. The game's own
# nodes (oot/checks.py has each one's module); built by the signal layer only, read in the target's module as a flag is. Not seen in the game
CHECK = "check"
GAME_WHO = "game:"      # (a talk When's who for one of the game's people: GAME_WHO + its actor type, e.g. "game:Npc_Kokiri_Saria_Child")
GAME_TYPE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,79}$")
NO_PIECE = (LOAD, TALK, FLAG, CHECK)      # (the Whens with no piece: `on` is empty)
FLAG_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.]{0,79}$")      # (a flag's name: the rule of a talk's flags, oot/npc.py FLAG_NAME)
NO_PIECE_OLD = ("A talk or flag Trigger needs the newer wiring, and this wire was built the older way (something else here can't be built the newer way), "
                "so it is left out.")
MAX_ALSO = 7      # (a cutscene's more Whens: the AND / OR node's Triggers after the first)
LOAD_THENS = ("gate_open", "door_unlock", "enemy_appear", "firewall_on", "firewall_off", "enemy_disappear", "gate_close", "door_lock", "seal_on", "seal_off", "box_on", "rupeegate_on",
              "ladder_fall", "ladder_up", "log_fall", "torch_light", "torch_out", "box_off", "rupeegate_off", "platform_stop", "chest_disappear")      # (a torch lit from the load; a ladder down, or back up, from the load)
THEN_KINDS = ("chest_appear", "gate_open", "platform_start", "door_unlock", "enemy_appear", "firewall_on", "firewall_off", "enemy_disappear", "gate_close", "door_lock", "seal_on", "seal_off", "box_on", "rupeegate_on", "ladder_fall", "ladder_up", "log_fall", "torch_light",
              "torch_out", "box_off", "rupeegate_off", "platform_stop", "chest_disappear", "teleport") + ORDER_THENS + ("door_channel",)
# TELEPORT LINK (a design decision, 2026-11-16: an Action that fades to black, warps Link to a preset spot and fades back in, as a fall
# and void-out does): `{"kind": "teleport", "target": <a Link Spot>}`, the target a DestinationAnchor the maker placed (its add says `"spot": "link"`, the Toolbox's
# Link Spot). Read from the game (tasks/RESEARCH.md section 12): the void-out itself (DmF_SY_FallDown) puts Link back on the game's own last safe ground
# (`EventPlayerPostAbyss`, no place to give it), so a spot of ours is reached the way the game resets Link inside one area, Jabu-Jabu's GetoutRuto: fade out,
# `EventPlayerWarpToStarterLinkAnchor` onto a named DestinationAnchor, 60 frames, fade in (oot/cutscene.py place_warp). Built by the signal layer only, as an event
# in the module of what sets it off (as a cutscene); it happens each time its Whens turn on after the load, never at the load. Not seen in the game
TELEPORT = "teleport"
WAIT = (0.1, 30.0)      # (then.wait, seconds: the Logic graph's Wait node; the wire acts that long after its Whens turn on. oot/signals.py builds it, the game's HoldGeneralDelayBool)
CAMERA_LEAD = (0.0, 8.0, 2.0)      # (then.camera_lead, seconds: least, most, the default. How long after the Focus cutscene's camera starts the thing acts: oot/ainb_gen.py camera_first. 2 s was seen in the game, card G12)
EVENT_THENS = (TELEPORT,)      # (a Then whose target is not driven by logic: built as an event in the source's module, oot/signals.py step 5b)
# A DOOR'S TP CHANNEL CHANGES (a design decision, 2026-12-02; oot/tpdoor.py): `{"kind": "door_channel", "target": <a door>, "amount": <the channel, 1..99>}`. From then
# on the door leads to the other door of that channel; its own channel again takes it back. The number rides in `amount`, the numbered Then's own key (an enemy's
# hurt 3): one shape for a Then with a number. Built by the signal layer as an enemy's order is: saved flags written in the module of what sets it off (the
# channel's flag set, the door's other channel flags cleared, on the wire's rise: the game's pulse, Fire Temple room 04), read by the door's own event
# (`EventQueryIsGameDataBool`, oot/tpdoor.py). Kept in the save, as the door's other settings. Not seen in the game
DOOR_CHANNEL = "door_channel"
CHANNELS = (1, 99)
CHANNEL_NOTE = ("The wire sets a saved flag each time its Whens turn on, and the door's own opening event reads it: from then on the door leads to that channel's other door. "
                "Kept in the save. Built from the files; not seen in the game.")


def channel_ok(v):
    """a TP Channel: a whole number CHANNELS[0]..CHANNELS[1] -> it, or ValueError"""
    if isinstance(v, bool) or not isinstance(v, int) or not CHANNELS[0] <= v <= CHANNELS[1]: raise ValueError(f"a TP Channel is a whole number from {CHANNELS[0]} to {CHANNELS[1]}")
    return v


def no_piece_thens(kind):
    """what a When with no piece can set off (Link entering the area, a talk, a flag, Link's state): LOAD_THENS, a cutscene, a jingle, an enemy's order, a chest, a lift
    (their copied groups read the flag, or the always-on node, as they read an enemy wire's) and Teleport Link. The same for every kind: `kind` is kept for the callers"""
    return LOAD_THENS + LOAD_SOUNDS + ORDER_THENS + ("chest_appear", "platform_start", TELEPORT, DOOR_CHANNEL)


def _no_piece_keys(w):
    """the keys of a talk or a flag When, checked: {"who"} / {"flag", "not"?}; {} for any other When"""
    if w.get("kind") == TALK:
        who = w.get("who")
        if not isinstance(who, str) or not who.strip() or len(who) > 90: raise ChangeError("trigger: 'Link has talked to someone' needs who: one of your people (a character id) or one of the game's (game:<actor type>)")
        if who.startswith(GAME_WHO) and not GAME_TYPE.match(who[len(GAME_WHO):]): raise ChangeError("trigger: 'Link has talked to someone' on one of the game's people needs its actor type after game:")
        return {"who": who}
    if w.get("kind") == FLAG:
        f = w.get("flag")
        if not isinstance(f, str) or not FLAG_NAME.match(f): raise ChangeError("trigger: a flag Trigger needs flag: a flag's name (a letter, then letters, digits, _ or ., at most 80)")
        if w.get("not") not in (None, False, True): raise ChangeError("trigger: a flag Trigger's not is true or false")
        return {"flag": f, **({"not": True} if w.get("not") else {})}
    if w.get("kind") == CHECK:
        from . import checks
        try: checks.parse(w.get("flag"))
        except ValueError as e: raise ChangeError(f"trigger: Link's state: {e}")
        if w.get("not") not in (None, False, True): raise ChangeError("trigger: a Link's state Trigger's not is true or false")
        return {"flag": w["flag"], **({"not": True} if w.get("not") else {})}
    return {}


def _foe_keys(w):
    """the detail of an enemy When (oot/enemywhen.py DETAIL, in `flag`), checked: {"flag"} or {}"""
    if w.get("kind") not in REPORT_KINDS: return {}
    try: d = _enemywhen.detail_ok(w["kind"], w.get("flag"))
    except ValueError as e: raise ChangeError(f"trigger: {e}")
    return {"flag": d} if d is not None else {}


def talk_people(changes):
    """{character id} of every person of yours a "talk" When of `changes` waits for (as the When of a wire, or one of a cutscene's more Triggers): oot/npc.py sets
    the talk-ended flag (savedflags.talk_end_flag) at every end of these people's talk. The game's people (GAME_WHO) are left out: oot/gametalk.py does theirs"""
    out = set()
    for c in changes or ():
        if not isinstance(c, dict) or c.get("op") != "trigger": continue
        for w in [c.get("when")] + list((c.get("then") or {}).get("also") or ()):
            if isinstance(w, dict) and w.get("kind") == TALK and isinstance(w.get("who"), str) and w["who"].strip() and not w["who"].startswith(GAME_WHO): out.add(w["who"])
    return out
LABELS = {"switch": "A switch is pressed or hit", "torch": "A torch is lit", "broken": "Something is broken", "struck": "A Hit Box is hit", DOOR: "A door is opened", **{k: v[0] for k, v in _enemywhen.KINDS.items()}, "enemies": "Enemies are defeated", "chest": "A chest is opened", "near": "Link comes near", "load": "Link enters the area",
          "talk": "Link has talked to someone", "flag": "A flag is set", "check": "Link's state", "song": "Link plays a song here",
          "chest_appear": "A chest appears", "gate_open": "A gate opens", "platform_start": "A platform starts moving",
          "door_unlock": "A door unlocks", "enemy_appear": "An enemy appears", "firewall_on": "A fire wall turns on", "firewall_off": "A fire wall turns off",
          "enemy_disappear": "An enemy disappears", "gate_close": "A gate closes", "door_lock": "A door locks", "seal_on": "Seal bars appear", "seal_off": "Seal bars open",
          "box_on": "A Trigger Box appears", "rupeegate_on": "A Silver Rupee Gate appears", "ladder_fall": "A ladder falls", "ladder_up": "A ladder goes back up", "log_fall": "A log falls", "torch_light": "A torch lights", "torch_out": "A torch goes out", "platform_stop": "A lift stops", "chest_disappear": "A chest disappears", "box_off": "A Trigger Box goes away", "rupeegate_off": "A Silver Rupee Gate goes away", "play_jingle": "The puzzle jingle plays", "cutscene": "A cutscene plays", "teleport": "Link is teleported", **{k: v[0] for k, v in _enemywhen.ORDERS.items()},
          DOOR_CHANNEL: "A door's TP Channel changes"}
# A SOUND (WR-11): a Then with NO target piece, `{"kind": "play_jingle", "jingle": 0 | 1}`. Kept out of THEN_KINDS (the lists the editor shows) until the wiring screen is
# redone; built by the signal layer only (oot/signals.py, oot/ainb_gen.py `play_jingle`). The values are the game's `BgmReadRiddleType`, both used by the game, counted in
# its 46 logic files; which tune each one is has not been heard by us yet.
SOUND_THENS = ("play_jingle", "cutscene")      # (no target piece. `cutscene`: your own camera shots, waits, jingles and music, oot/cutscene.py; 2026-11-16)
JINGLES = {0: {"label": "Puzzle jingle", "uses": 32, "where": "puzzle rooms, the hidden holes' 'you found it', the Deku Tree, the Spirit Temple"},
           1: {"label": "Jingle 2", "uses": 17, "where": "most of them a cracked wall bombed open, a web burnt, a rock broken"}}
NEEDS = "needs-logic"
# A WIRE WITH NOTHING TO WAIT FOR (the sweep's S8, 2026-11-24): a When of objects with none picked. The editor never makes one (graph.js `wholeWhen`; deleting a When's last
# object deletes its wire, changes.js), so it comes from a hand-made document: it was left out without a word
WHEN_EMPTY = ("when-empty", "This wire's When has no object picked, so nothing can set it off: it was left out. Pick the object it watches, or delete the wire.")
WAIT_OLD = "The signal layer did not build this wire, so its wait is left out: it acts at once."      # (the old way has no Wait: the Logic graph's Wait node is the layer's)
# "Needs: all of them / any one" and "stays solved / resets if turned off" (MAKER 30): `when.needs` and `then.stays` of a trigger change, in plain words for the card
NEEDS_VALUES = {"all": ("All of them", "It happens when every one of them is on."), "any": ("Any one", "It happens as soon as one of them is on.")}
STAYS_VALUES = {"solved": ("Stays solved", "Once it has happened it stays that way, even if a switch turns off again."),
                "resets": ("Resets if turned off", "It follows the switches: if they turn off again, it goes back.")}
STAYS_DEFAULT = {"chest_appear": "solved", "enemy_appear": "solved", "firewall_on": "solved", "firewall_off": "solved", "enemy_disappear": "solved", "gate_close": "solved", "door_lock": "solved", "seal_on": "solved", "seal_off": "solved", "box_on": "solved", "rupeegate_on": "solved",
                 "ladder_fall": "solved", "ladder_up": "solved", "log_fall": "solved", "torch_light": "solved", "torch_out": "solved", "box_off": "solved", "rupeegate_off": "solved", "platform_stop": "solved", "chest_disappear": "solved"}   # (a chest that has appeared stays; an enemy that has appeared is not taken away again)
STAYS_FORCED = {"chest_appear": "A chest that has appeared stays.",
                "enemy_disappear": "An enemy that has gone does not come back.",
                "rupeegate_on": "A Silver Rupee Gate that has appeared stays until its rupees are collected (the game latches its Start).",
                "ladder_fall": "A ladder that has fallen stays down until a wire sends it back up: its moving group's flag is kept in the save.",
                "ladder_up": "A ladder that has gone back up stays up until a wire makes it fall again: its moving group's flag is kept in the save.", "log_fall": "A log that has fallen is gone: it breaks as it falls.",
                "torch_light": "A torch that a wire has lit stays lit (the game holds it lit, as the Deku Tree's does)."}
# FIRE WALLS STAY BY DEFAULT, AND CAN RESET (a design decision, 2026-11-25). Until then a fire wall's wires were forced to stay ("a wall that has gone out
# stays out": the older wiring made and deleted it once). The game resets its own [files: FireTemple_Level_Room_10_Prefab_a5f8]: the room's pressure plate
# (Obj_Stepswitch_A_03, on only while pressed) sets FireTemple_ClearFlameWllGimmick_01 and _02 as it goes down and clears both with its `OffState` as Link steps off;
# its 40 segments are deleted on _01 (`Logic_Delete`, `Logic_Create` 1), its fire-wall plane is put out on _02 through `Burn` (InvBool, ForceControl 1, `Logic_Delete`
# const 0). So: a segment comes back when its Delete lets go, a plane relights when its Burn does (oot/ainb_gen.py "firetrap", "firewall" whole). They still default
# to staying, whatever their sources, as every level made before this expects; Resets is a choice where a source lets go (a plate, a Trigger Box that sets off
# every time, the On/Off Switch, the timed torch)
STAYS_KEPT = ("firewall_on", "firewall_off")


RESET_KINDS = ("stepoff", "jabustep")      # (logic_general.SOURCE_KIND: the timed floor switch, the pressure plates (ActorLogicStepSwitchSteppingOn): on only while pressed.
# NOT "floor" (Obj_StepSwitch_A_01/04/05, the dive switch): its slot is the game's ActorLogicBootUpActorIsFirstOn, a switch that stays down once pressed, and seen so
# in the game 2026-11-24 (experiments/logic_ingame.py switch_gate_resets: Link stepped off and the gate stayed open). Its wires stay solved, and the switch comes back
# pressed as the game's own do (Forest Temple room 11: BootUp <- the saved flag)
# THE ON/OFF SWITCH (2026-11-15: it acted as a one-time hit; it should be on/off as its name says, two states that cycle).
# Read from the game: `Obj_SwitchHit_A_04` is placed twice (Fire Temple rooms 4 and 12) and both rooms read BOTH of its outputs: `OnState` sets their
# flag, `OffState` clears it, and the fire follows the flag. No other hit switch has its `OffState` read. So it is a source that follows the world, like a plate:
# a wire from it resets unless it is told to stay done (the gate opens on one hit and closes on the next).
RESET_TYPES = ("Obj_CandleStick_TimeExtinguish_A_01",          # (the timed torch goes out again)
               "Obj_SwitchHit_A_04")                           # (the On/Off Switch: two states)


def source_resets(typ):
    """does a source piece of this type follow the world (a plate, a timed torch: 'while active', resets) rather than stay solved (a switch, an enemy clear, a chest)? Carbon's latch defaults, MAKER 36"""
    from . import logic_general
    t = str(typ)
    return t in RESET_TYPES or logic_general.source_kind(t) in RESET_KINDS


def stays_default(then_kind, types):
    """'solved' | 'resets': what a wire stays as when it says nothing: a forced Then is solved; a wire from plates or timed torches resets; switches, enemy clears and chests stay solved"""
    if then_kind in STAYS_FORCED or then_kind in STAYS_KEPT: return "solved"
    return "resets" if any(source_resets(x) for x in types or ()) else "solved"


EXPERIMENTAL = os.environ.get("ZMAKER_EXPERIMENTAL") == "1"


def _experiment(key, value, plain):
    """a wall-family setting that is not the proven default (then.mode burn / both, then.lit burn, when.defeat alive / delay) is refused unless ZMAKER_EXPERIMENTAL=1: the editor cannot reach them
    (decision 2026-11-14: stop the 'a trigger lights the wall, then defeat puts it out' family; the default is the build seen working in the game, o2)"""
    if plain or EXPERIMENTAL or os.environ.get("ZMAKER_EXPERIMENTAL") == "1": return value
    raise ChangeError(f"trigger: {key} {value!r} is an experiment that is switched off (it has not worked in the game)")


def options_of(trig, types=None):
    """(combine, latch) of a normalized trigger for the module builders: 'and' / 'or', and whether the result stays on. `types`: the Gyaml types of the pieces it waits for; with them
    a wire that says nothing gets the default of its sources (stays_default), without them the old default of its Then"""
    then = trig["then"]["kind"]
    combine = "or" if trig["when"].get("needs") == "any" else "and"
    if then in STAYS_FORCED: stays = "solved"
    elif trig["then"].get("stays"): stays = trig["then"]["stays"]
    elif types is not None: stays = stays_default(then, types)
    else: stays = STAYS_DEFAULT.get(then, "resets")
    return combine, stays == "solved"


def choices(w, t, several):
    """what the card may offer for a pair: {"needs": ..., "stays": ...}; a choice that makes no sense is `available: false` with a `why`"""
    needs = {"available": bool(several), "default": "all", "values": [{"value": k, "label": v[0], "explain": v[1]} for k, v in NEEDS_VALUES.items()]}
    if not several: needs["why"] = "Only one thing can make this happen."
    forced = STAYS_FORCED.get(t)
    stays = {"available": forced is None, "default": STAYS_DEFAULT.get(t, "resets"), "values": [{"value": k, "label": v[0], "explain": v[1], "proven": STAYS_PROVEN.get((t, k), "no")} for k, v in STAYS_VALUES.items()]}
    if forced:
        stays["default"], stays["forced"], stays["why"] = "solved", "solved", forced
    covered = t in savedflags.COVERS and savedflags.enabled()
    seen = covered and t in savedflags.PROVEN_THENS      # (the On Thens were seen in the game; the Off ones are built and not seen)
    remember = {"available": covered, "proven": "game" if seen else "no", "label": "When Link comes back", "default": "back",
                "values": [{"value": "back", "label": "Comes back", "explain": "It is as it was every time Link comes back to the area.", "available": True},
                           {"value": "done", "label": "Stays gone" if t in savedflags.OFF_THENS else "Stays done", "explain": savedflags.status()["explain"], "available": covered, "proven": "game" if seen else "no"}]}
    if not covered: remember["why"] = "Stays done is built for what turns on, off, opens, closes, locks, unlocks or appears (an enemy). Chests and platforms are not built yet."
    return {"needs": needs, "stays": stays, "remember": remember}
LOGIC = {}   # (when kind, then kind) -> {"provider", "multi", "note"}


def register_logic(when_kind, then_kind, provider, multi=False, note="", pieces=None, targets=None):
    """a generated module for a pair of kinds (see the module doc); `multi`: it takes several `on` pieces; `pieces`: the types of the When
    pieces it adds (none: every piece of that kind), `targets`: the types of the Then pieces it can act on"""
    if when_kind not in WHEN_KINDS or then_kind not in THEN_KINDS: raise ValueError("unknown kind")
    LOGIC[(when_kind, then_kind)] = {"provider": provider, "multi": bool(multi), "note": note, "pieces": list(pieces or []), "targets": list(targets or [])}


def unregister_logic(when_kind, then_kind):
    LOGIC.pop((when_kind, then_kind), None)


_LOADED = []


def load_providers():
    """import the modules that register providers (once): the enemies -> chest ones, the general ones"""
    if _LOADED: return
    _LOADED.append(True)
    for mod in ("oot.logic_triggers", "oot.logic_general"):   # (enemies -> chest; gates and doors)
        try:
            importlib.import_module(mod)
        except ImportError:
            pass


# ---------------------------------------------------------------------------------------------------- shape

def logic_general_gates():
    from . import logic_general
    return logic_general.GATES


def kind_of_piece(typ):
    """the `when` kind a piece type belongs to"""
    t = str(typ)
    if t.startswith("Enemy_"): return "enemies"
    if "CandleStick" in t: return "torch"
    if t.startswith("Obj_TBox_") and not t.startswith("Obj_TBoxPedestal"): return "chest"
    if t == "Area": return "near"   # (an invisible zone that is on while Link is inside it: oot/area.py)
    from . import breaks
    if t in breaks.TYPES: return "broken"      # (a cracked wall or floor, a breakable rock: oot/breaks.py)
    from . import hitbox
    if t == hitbox.TYPE: return "struck"      # (the Hit Box: an attack hit inside it, oot/hitbox.py)
    from . import ocarina
    if t == ocarina.TYPE: return SONG      # (a Song Spot: Link plays its song in it, oot/ocarina.py)
    from . import logic_general
    if logic_general.door_source_kind(t): return DOOR      # (a door Link goes through: DOOR)
    return "switch"


def normalize(c):
    """the change as {"when": {"kind", "on": [..]}, "then": {"kind", "target", "how"?}} or ChangeError"""
    w, t = c.get("when"), c.get("then")
    if not isinstance(w, dict) or not isinstance(t, dict): raise ChangeError("trigger: needs 'when' and 'then'")
    if w.get("kind") not in WHEN_KINDS: raise ChangeError(f"trigger: when.kind must be one of {', '.join(WHEN_KINDS)}")
    sound = t.get("kind") in SOUND_THENS      # (a sound has no target piece: WR-11)
    if t.get("kind") not in THEN_KINDS and not sound: raise ChangeError(f"trigger: then.kind must be one of {', '.join(THEN_KINDS + SOUND_THENS)}")
    on = w.get("on")
    if not isinstance(on, list): raise ChangeError("trigger: when.on must be a list of objects")
    if w["kind"] == LOAD and on: raise ChangeError("trigger: 'Link enters the area' waits for no object (when.on is empty)")
    if w["kind"] in (TALK, FLAG, CHECK) and on: raise ChangeError(f"trigger: '{LABELS[w['kind']]}' waits for no object (when.on is empty)")
    if w["kind"] == SONG and len(on) != 1: raise ChangeError("trigger: 'Link plays a song here' waits for one Song Spot (wire a second spot as a Trigger of its own)")
    if "target" not in t and not sound: raise ChangeError("trigger: then needs a 'target' object")
    how = t.get("how")
    if how is not None and (t["kind"] != "chest_appear" or how not in ("drop", "magic")):
        raise ChangeError("trigger: how is 'drop' or 'magic', and only for chest_appear")
    out = {"when": {"kind": w["kind"], "on": list(on), **_no_piece_keys(w), **_foe_keys(w)}, "then": {"kind": t["kind"], "target": None if sound else t["target"]}}
    if t.get("kind") == "cutscene":
        from . import cutscene
        out["then"]["steps"] = cutscene.normalize(t)
        # REPEAT (a design decision, 2026-11-17): `repeat: true` plays it each time its Whens turn on after
        # the load (Teleport Link's rule), with no "has played" flag; left out, it plays once, as the game's own looks at a puzzle do. Not seen in the game
        rep = t.get("repeat", False)
        if not isinstance(rep, bool): raise ChangeError("trigger: a cutscene's repeat is true or false")
        if rep: out["then"]["repeat"] = True
        # MORE TRIGGERS (the Logic graph's AND / OR node, 2026-11-17: for example kill an enemy OR hit a switch): `also` [{kind, on, needs?}], more Whens of any kind, joined with
        # the first by `join` ("all", the default, or "any"). Built by the signal layer (signals.py: each a wire of its own, read together into the event). Not seen in the game
        also = t.get("also", [])
        if not isinstance(also, list) or len(also) > MAX_ALSO: raise ChangeError(f"trigger: a cutscene's also is a list of at most {MAX_ALSO} Whens")
        more = []
        for a in also:
            if not isinstance(a, dict) or a.get("kind") not in WHEN_KINDS: raise ChangeError("trigger: each of also is a When: of an object, a talk, a flag, a check or Link entering the area")
            if a["kind"] in NO_PIECE:      # (no piece: who, the flag, the check; Link entering the area reads the always-on node)
                if a.get("on"): raise ChangeError(f"trigger: '{LABELS[a['kind']]}' waits for no object (its on is empty)")
                more.append({"kind": a["kind"], "on": [], **_no_piece_keys(a)})
                continue
            if not isinstance(a.get("on"), list) or not a["on"]: raise ChangeError("trigger: each of also waits for one or more objects (or is a talk or a flag)")
            if a.get("needs") not in (None, "all", "any"): raise ChangeError("trigger: also's needs is 'all' or 'any'")
            more.append({"kind": a["kind"], "on": list(a["on"]), **_foe_keys(a), **({"needs": "any"} if a.get("needs") == "any" and len(a["on"]) > 1 else {})})
        if t.get("join") not in (None, "all", "any"): raise ChangeError("trigger: join is 'all' or 'any'")
        if more:
            out["then"]["also"] = more
            if t.get("join") == "any": out["then"]["join"] = "any"
    if t.get("kind") == TELEPORT:      # (Link is put on a spot: nothing to choose but the spot)
        bad = [k for k in ("how", "camera", "mode", "lit") if t.get(k) not in (None, False)]
        if bad: raise ChangeError(f"trigger: Teleport Link takes no {bad[0]}")      # (stays and remember are left as they are and not used: it happens each time its Whens turn on)
    elif t.get("kind") == DOOR_CHANNEL:      # (a door's TP Channel: the channel it leads to from then on, in amount)
        bad = [k for k in ("how", "camera", "mode", "lit") if t.get(k) not in (None, False)]
        if bad: raise ChangeError(f"trigger: '{LABELS[DOOR_CHANNEL]}' takes no {bad[0]}")
        try: out["then"]["amount"] = channel_ok(t.get("amount"))
        except ValueError as e: raise ChangeError(f"trigger: {e}")
    elif t.get("kind") in ORDER_THENS:      # (an enemy is told to do something: the amount of a numbered one)
        bad = [k for k in ("how", "camera", "mode", "lit") if t.get(k) not in (None, False)]
        if bad: raise ChangeError(f"trigger: '{LABELS[t['kind']]}' takes no {bad[0]}")
        try: n = _enemywhen.amount_ok(t["kind"], t.get("amount"))
        except ValueError as e: raise ChangeError(f"trigger: {e}")
        if n is not None: out["then"]["amount"] = n
    elif sound:
        j = t.get("jingle", 0)
        if isinstance(j, bool) or j not in JINGLES: raise ChangeError(f"trigger: jingle is one of {', '.join(str(k) for k in JINGLES)} (the game's BgmReadRiddleType)")
        out["then"]["jingle"] = j
    if how: out["then"]["how"] = how
    if t.get("remember") not in (None, "back", "done"): raise ChangeError("trigger: remember is 'back' or 'done'")
    if t.get("remember"): out["then"]["remember"] = t["remember"]
    if t.get("mode") not in (None, "delete", "burn", "both"): raise ChangeError("trigger: then.mode is delete, burn or both (how a fire wall is switched off)")
    if t.get("mode"): out["then"]["mode"] = _experiment("then.mode", t["mode"], t["mode"] == "delete")
    if t.get("lit") not in (None, "create", "burn"): raise ChangeError("trigger: then.lit is create or burn (how a fire wall is turned on)")
    if t.get("lit"): out["then"]["lit"] = _experiment("then.lit", t["lit"], t["lit"] == "create")
    if t.get("needs") not in (None, "all", "any"): raise ChangeError("trigger: then.needs is 'all' or 'any' (how the wires into one slot join)")
    if t.get("needs"): out["then"]["needs"] = t["needs"]
    if t.get("savemode") is not None:      # (a test bisect of the saved-flag nodes: "write" = only the writer, "read" = only the reader ORed in, "both"; nothing in the API)
        if t["savemode"] not in ("write", "read", "both"): raise ChangeError("trigger: savemode is write, read or both")
        out["then"]["savemode"] = t["savemode"]
    sc = t.get("scene")      # (a chest's own short scene, its drop-in or sparkle: on unless false, so it can be turned off, 2026-11-23. ainb_gen.make_chest_module)
    if sc not in (None, False, True): raise ChangeError("trigger: scene is true or false")
    if sc is False:
        if t["kind"] != "chest_appear": raise ChangeError("trigger: scene (a chest's own drop-in or sparkle) is only for chest_appear")
        out["then"]["scene"] = False
    cam = t.get("camera")
    if cam not in (None, False, True):
        raise ChangeError("trigger: camera is true or false")
    if cam:
        from . import multi
        if t["kind"] not in multi.CAMERA_THENS: raise ChangeError("trigger: 'show it with the camera' is for a thing that appears, turns on or off, opens, locks or unlocks")
        out["then"]["camera"] = True
    cl = t.get("camera_lead")
    if cl is not None:      # (the Focus cutscene's own timing, 2026-11-17: so a thing, such as Wolfos appearing, happens as the camera passes by: how long after the camera starts the thing acts)
        if not cam: raise ChangeError("trigger: camera_lead goes with the camera (then.camera true)")
        if isinstance(cl, bool) or not isinstance(cl, (int, float)) or not CAMERA_LEAD[0] <= cl <= CAMERA_LEAD[1]:
            raise ChangeError(f"trigger: camera_lead is seconds, {CAMERA_LEAD[0]:g} to {CAMERA_LEAD[1]:g}")
        out["then"]["camera_lead"] = round(float(cl), 1)
    needs, stays = w.get("needs"), t.get("stays")
    if w.get("notices") is not None:     # (Plan B for 'comes near', MAKER 36, experimental: the enemies' own "I see Link" output (IsBattle) in place of "defeated")
        if w["kind"] != "enemies" or w["notices"] is not True: raise ChangeError("trigger: notices is true, and only for enemies")
        out["when"]["notices"] = True
    if w.get("defeat") is not None:      # (how "defeated" is read: "dead" = the enemy slot's Dead output (the default); "alive" = it WAS alive and is not any more (Logic_Alive): the Dead of a late-created enemy was seen not to fire in the game)
        if w["kind"] != "enemies" or w["defeat"] not in ("dead", "alive", "delay"): raise ChangeError("trigger: when.defeat is 'dead', 'alive' or 'delay', and only for enemies")
        if w["defeat"] != "dead": out["when"]["defeat"] = _experiment("when.defeat", w["defeat"], False)
    if needs is not None:
        if needs not in NEEDS_VALUES: raise ChangeError("trigger: when.needs is 'all' or 'any'")
        out["when"]["needs"] = needs
    if stays is not None:
        if stays not in STAYS_VALUES: raise ChangeError("trigger: then.stays is 'solved' or 'resets'")
        out["then"]["stays"] = stays
    wt = t.get("wait")
    if wt is not None:      # (the Logic graph's Wait node, 2026-11-16: the wire acts this many seconds after its Whens turn on)
        if sound: raise ChangeError("trigger: a sound or a cutscene takes no then.wait (a cutscene has wait steps of its own)")      # (Teleport Link takes one since 2026-11-24: signals.py, its event's delay)
        if isinstance(wt, bool) or not isinstance(wt, (int, float)) or not WAIT[0] <= wt <= WAIT[1]: raise ChangeError(f"trigger: then.wait is seconds, {WAIT[0]:g} to {WAIT[1]:g}")
        out["then"]["wait"] = float(wt)
    return out


def from_condition(c):
    """the trigger an old `condition` change stands for ({"op": "trigger", ...} with the same id and set)"""
    gate = "gate" in c
    on = list(c.get("on") or [])
    out = {"op": "trigger", "id": c.get("id"), "set": c.get("set"),
           "when": {"kind": "switch", "on": on},
           "then": {"kind": "gate_open" if gate else "chest_appear", "target": c.get("gate" if gate else "chest")}}
    how = c.get("how") or {"materialize": "magic", "drop": "drop"}.get(c.get("style"))
    if not gate and how: out["then"]["how"] = how
    return out


def as_condition(c):
    """the `condition` change a trigger maps onto (the id and set kept), or None when no preset matches. For a change that is
    already a `condition`, itself."""
    if c.get("op") == "condition": return c
    if c.get("op") != "trigger": return None
    try:
        n = normalize(c)
    except ChangeError:
        return None
    w, t = n["when"], n["then"]
    from . import multi
    if len(w["on"]) != 1 or w["kind"] in ("enemies", "chest", "near") or t["kind"] in ("door_unlock", "enemy_appear") or t["kind"] in multi.NEW_THENS or t["kind"] in SOUND_THENS or t["kind"] in EVENT_THENS or t["kind"] in ORDER_THENS or t.get("camera"): return None
    cond = {"op": "condition", "id": c.get("id"), "set": c.get("set"), "on": list(w["on"])}
    if t["kind"] == "gate_open": cond["gate"] = t["target"]
    elif t["kind"] == "platform_start": cond["platform"] = t["target"]
    else:
        cond["chest"] = t["target"]
        if t.get("how"): cond["how"] = t["how"]
    return cond


# ---------------------------------------------------------------------------------------------------- what is buildable

def _styles_for(switch_type):
    sw = appear.chest_switches()
    return [("drop" if s == "drop" else "magic") for s in ("drop", "materialize") if switch_type in sw[s]]


def preset_for(when_kind, then_kind, on_types, how=None, target_type=None):
    """(how, None) when a preset builds this, else (None, why). `on_types`: the types of the `on` pieces"""
    if len(on_types) != 1:
        return None, "several objects need a new logic module" if len(on_types) > 1 else "pick the object to wait for"
    t = on_types[0]
    if when_kind == "enemies": return None, appear.UNAVAILABLE["enemies"]
    if when_kind in ("chest", "near") or then_kind in ("door_unlock", "enemy_appear"): return None, "this pair has no ready-made group in the game: it needs a generated module"
    if then_kind == "platform_start":
        if t not in appear.PLATFORM_PRESETS: return None, appear.UNAVAILABLE["platform"] + " (" + appear.PLATFORM_ONLY + ")"
        if target_type is not None and target_type != appear.PLATFORM_PRESETS[t][2]:
            return None, f"a {t} starts an {appear.PLATFORM_PRESETS[t][2]} (the game's pair), not a {target_type}"
        return "platform", None
    if then_kind == "gate_open":
        if t not in appear.GATE_PRESETS: return None, f"the game has no gate that opens for a {t}"
        if target_type is not None and target_type != appear.GATE_PRESETS[t][2]:
            return None, f"a {t} opens an {appear.GATE_PRESETS[t][2]} (the game's pair), not a {target_type}"
        return "gate", None
    styles = _styles_for(t)
    if not styles:
        for style in ("drop", "materialize"):
            if (style, t) in appear.BROKEN: return None, appear.BROKEN[(style, t)]
        return None, f"the game has no chest group for a {t}"
    if how and how not in styles: return None, f"a {t} can make a chest {'drop in' if styles[0] == 'drop' else 'materialize'}, not the other way"
    return how or styles[0], None


# pairs built with a generated module that have been seen working in the game (STATUS_D "LEAD ORDER", test 26): a hit switch opens a Forest gate
# and (batch 34/35, k1b, a9a691f; Forest Temple room 01) a hit switch A_05 makes a new Skulltula appear
# batch 45 (0349841): the floor switch (Obj_StepSwitch_A_01, Link walks onto it) makes a Skulltula appear; a Trigger Box with its centre at the floor makes one appear (box_ft2 e2/e3/h3, ft_box b1/b3/b4)
LOGIC_PROVEN = {("switch", "platform_start"): ("Obj_SwitchHit_A_05",), ("switch", "gate_open"): ("Obj_SwitchHit_A_05",), ("switch", "enemy_appear"): ("Obj_SwitchHit_A_05", "Obj_StepSwitch_A_01"), ("near", "enemy_appear"): ("Area",)}
# every switch can open EITHER gate through a generated module (`pieces` x `targets`); `gates` is only the game's ready-made presets. Seen: a hit switch opening a Forest gate (run 32), a crystal opening the shutter (batch 45)
GATE_PAIRS_PROVEN = {("Obj_SwitchHit_A_05", "Obj_ForestTemple_SwitchShutter_A_02"): "game", ("Obj_SwitchHit_A_05", "Obj_SwitchShutter_A_05"): "game"}
# rest_ft (fddc99d): our crystal hit switch -> the Jabu lift goes down: PROVEN (platform_start above)
# the "Stays solved / Resets" choice and the saved flag, as seen in the game (batch 45): a latched "stays solved" gate opens (gs), a resetting gate opens (gr), the flag keeps a gate open after leaving and after a reboot (gf)
STAYS_PROVEN = {("gate_open", "solved"): "game", ("gate_open", "resets"): "game", ("enemy_appear", "solved"): "game",
                ("firewall_off", "solved"): "game", ("firewall_off", "resets"): "game", ("firewall_on", "solved"): "game", ("firewall_on", "resets"): "game"}      # (fire walls, 2026-11-26: experiments/logic_ingame.py near_trap_off, near_trap_on, trap_off_resets, wall_off_resets, trap_on_resets)


def _proven():
    """{(how or 'gate'): {piece type: "game" | "no"}} from the kit's blocks (what has been seen working in the game)"""
    try:
        from . import kit
        k = kit.load()
        return {"drop": dict(k["appears"]["styles"]["drop"]["proven"]), "magic": dict(k["appears"]["styles"]["materialize"]["proven"]),
                "gate": dict(k["opens"]["proven"])}
    except (OSError, ValueError, KeyError):
        return {}


# WHICH ENEMIES (since 2026-11-25): what each enemy kind of the kit can tell the Logic and be told, read from its files once (oot/enemyreport.py can, kept per
# kind: about half a second for the kit's enemies, the first time). The When's check, or its first reaction (foe_react)
FOE_CHECK = {"foe_hit": "hit", "foe_hurt": "damaged", "foe_stun": "stunned", "foe_low": "hp%", "foe_by": "ty", "foe_aware": "aware", "foe_calm": "calm", "foe_guard": "guard"}
_FOE = {}


def foe_can():
    """{enemy type of the kit: enemyreport.can(type)}; {} when the game's files can't be read (then the kinds of enemyreport.KINDS are offered, as before)"""
    if "can" not in _FOE:
        from . import enemyreport
        try: _FOE["can"] = {t: enemyreport.can(t) for t in sorted(_when_types("foe_hit", _kit_pieces()))}
        except Exception: _FOE["can"] = {}
    return _FOE["can"]


def foe_pieces(w):
    """(the enemy types that can tell the When `w`, {type: why another can't}, {type: [the reactions it has]} for foe_react)"""
    if w in _FOE: return _FOE[w]
    from . import enemyreport
    can = foe_can()
    if not can: return sorted(enemyreport.KINDS), {}, {}
    ok, why, reacts = [], {}, {}
    for t, c in can.items():
        if w == "foe_react":
            got = [r for r in _enemywhen.REACTS if r in c["checks"]]
            if got: ok.append(t); reacts[t] = got
            else: why[t] = c["why"].get("*") or enemyreport.why_not(t) or "This enemy has none of these reactions."
        elif FOE_CHECK[w] in c["checks"]: ok.append(t)
        else: why[t] = c["why"].get(FOE_CHECK[w]) or c["why"].get("*") or enemyreport.why_not(t) or enemyreport.NOT_YET
    _FOE[w] = (ok, why, reacts)
    return _FOE[w]


def enemies():
    """/api/triggers `enemies`: for each enemy When, why the kit's other enemies can't tell it ({type: plain why}) and, for foe_react, each one's reactions;
    each enemy's full life (the orders' amounts are of it); the words of the details and the orders (oot/enemywhen.py)"""
    whens = {}
    for w in REPORT_KINDS:
        _ok, why, reacts = foe_pieces(w)
        whens[w] = {"refused": why, **({"reacts": reacts} if w == "foe_react" else {})}
    return {"whens": whens, "life": {t: c["life"] for t, c in foe_can().items() if c.get("life")},
            "reacts": _enemywhen.REACTS, "by": {k: v[0] for k, v in _enemywhen.BY.items()}, "pct": list(_enemywhen.PCT), "amount": list(_enemywhen.AMOUNT),
            "orders": {k: {"label": v[0], "order": v[1], "amount": v[2]} for k, v in _enemywhen.ORDERS.items()}}


def foe_targets(t):
    """the enemy types that can be given the order Then `t` (oot/enemywhen.py ORDERS)"""
    head = _enemywhen.ORDERS[t][1]
    return [k for k, c in foe_can().items() if head in c["orders"]]


def _kit_pieces():
    try:
        from . import kit
        return kit.load()["pieces"]
    except (OSError, ValueError, KeyError):
        return []


def _door_kind(t):
    from . import logic_general
    return logic_general.door_source_kind(t)


def door_types():
    """the door types a Door opened Trigger can wait for: the sliding doors with a door set (oot/doorset.py) and the hinged dungeon doors (logic_general.DOORS)"""
    from . import doorset, logic_general
    return sorted(set(doorset.types()) | set(logic_general.DOORS))


def _when_types(kind, pieces):
    """{type: player name} of the kit pieces that can be a "When" of this kind"""
    from . import breaks
    out = {}
    for p in pieces:
        t = p["type"]
        if kind == "enemies" and p.get("category") == "Enemies": out.setdefault(t, p["name"])
        elif kind == "torch" and "CandleStick" in t and not t.startswith("Enemy_"): out.setdefault(t, p["name"])
        elif kind == "switch" and "Switch" in t and "Shutter" not in t and not t.startswith("Enemy_"): out.setdefault(t, p["name"])
        elif kind == "chest" and t.startswith("Obj_TBox_") and not t.startswith("Obj_TBoxPedestal"): out.setdefault(t, p["name"])
        elif kind == "near" and t == "Area": out.setdefault(t, p["name"])
        elif kind == "broken" and t in breaks.TYPES: out.setdefault(t, p["name"])
        elif kind == "struck" and t == "AtHitPerceiveAreaActor": out.setdefault(t, p["name"])      # (oot/hitbox.py TYPE)
        elif kind == SONG and t == "OcarinaPoint_Base": out.setdefault(t, p["name"])      # (oot/ocarina.py TYPE)
        elif kind == DOOR and _door_kind(t): out.setdefault(t, p["name"])
        elif kind in REPORT_KINDS and p.get("category") == "Enemies": out.setdefault(t, p["name"])      # (the enemy Triggers: which can report, combos `pieces`)
    return out


def _refusals(w, t, e, pieces):
    """{piece type: a plain reason it can't be picked} for the pieces of kind `w` that this pair does not build (tooltips)"""
    ok = set(e.get("pieces") or [])
    if e["buildable"] and w in ("enemies", "chest", "near"): return {}   # (a registered module takes any enemy, chest or zone)
    out = {}
    for typ, name in _when_types(w, pieces).items():
        if typ in ok: continue
        if w == "torch": why = f"The {name} doesn't tell the game when it is lit (or it is always lit), so nothing can wait for it."
        else: why = f"The {name} doesn't tell the game when it is used, so nothing can wait for it."
        out[typ] = why
    return out


def _targets(t, pieces):
    """(types the pair can act on (None: any chest), why other pieces are refused)"""
    if t == "chest_appear": return None, "Only a chest can appear: a Small, Large, Special or Boss Key Chest."
    if t == "chest_disappear": return None, "Only a chest can disappear: a Small, Large, Special or Boss Key Chest."
    if t == "enemy_appear": return None, "Any enemy can be made to appear (not the bosses, which aren't in the editor)."
    if t == "platform_start":
        from . import logic_general
        from . import lift
        return [logic_general.LIFT, "Obj_DodongoCave_MoveFloor_A_02", *lift.TYPES], "Only a lift can be started: the Cave Platform, Dodongo's lava pillar, and the lifts the game runs as its elevators (the Forest Temple's, Ganon's Castle's, the Fire Temple's rising floor)."
    if t == "gate_open":
        from . import logic_general
        gates = sorted({v[2] for v in appear.GATE_PRESETS.values()} | set(logic_general.GATES))
        return gates, "The two gates in the kit (the wide gate and the shutter) can be opened."
    if t in ("door_unlock", "door_lock"):
        from . import logic_general
        from . import doorset
        if t == "door_unlock": return sorted(set(logic_general.DOORS) | set(doorset.types())), "A door can be unlocked: a sliding door's bars lift, a hinged door's lock opens."
        return sorted(set(logic_general.DOORS) | set(doorset.types())), "A door can be locked: a sliding door's bars drop, a hinged door's lock closes."
    if t in ("firewall_on", "firewall_off"): return None, "A Fire Wall, a Fire Pillar, a Fire Wall Segment or a Fire Wall Row can be turned on or off."
    if t in ("seal_on", "seal_off"): return None, "Only Seal Bars can be made to appear and open this way."
    if t == "box_on": return ["Area"], "Only a Trigger Box can be made to appear this way."
    if t == "box_off": return ["Area"], "Only a Trigger Box can be made to go away this way."
    if t == "platform_stop":
        from . import lift
        return list(lift.TYPES), "A lift the game runs as an elevator can be stopped (Forest Temple, Ganon's Castle, Fire Temple). The Jabu-Jabu Cave Platform and Dodongo's lava pillar only go one way: their rooms set their flag once and never clear it."
    if t == "rupeegate_on":
        from . import signals
        return list(signals.RUPEE_GATE_TYPES), "Only a Silver Rupee Gate can be made to appear this way."
    if t == "rupeegate_off":
        from . import signals
        return list(signals.RUPEE_GATE_TYPES), "Only a Silver Rupee Gate can be made to go away this way."
    if t == "enemy_disappear": return None, "Any enemy can be made to disappear (not the bosses, which aren't in the editor)."
    if t in ("ladder_fall", "ladder_up", "log_fall"):
        from . import falls
        if t == "ladder_fall": return list(falls.LADDERS), "Only a ladder can fall this way: the Toolbox's Metal, Wooden and Falling Ladders."
        if t == "ladder_up": return list(falls.LADDERS), "Only a ladder that falls from a wire can go back up: the Toolbox's Metal, Wooden and Falling Ladders."
        return [falls.LOG, falls.STUB], "Only the Falling Log (Toolbox, Traps) can fall this way."
    if t == "torch_light":
        from . import logic_general
        return logic_general.source_types()["torch"], "Only a torch that can be lit can be lit this way (the torches a When can wait for)."
    if t == "torch_out":
        from . import logic_general
        return logic_general.source_types()["torch"], "Only a torch that can be lit can be put out this way (the torches a When can wait for)."
    if t == TELEPORT: return ["DestinationAnchor"], "Link can only be teleported onto a Teleport Spot (Objects, Logic Boxes)."
    if t in ORDER_THENS: return foe_targets(t), "Only an enemy whose own AI can be told to do this (oot/enemyreport.py: its files say which)."
    if t == DOOR_CHANNEL:
        from . import roomdoors
        return roomdoors.door_types(), "Only a door that can have a TP Channel (the sliding, boss and hinged dungeon doors) can be switched to another channel."
    if t == "gate_close":
        from . import logic_general
        return sorted(logic_general.GATES), "The two gates in the kit (the wide gate and the shutter) can be closed again."
    return sorted({v[2] for v in appear.PLATFORM_PRESETS.values()}), "Only the Jabu-Jabu platform can be started by a switch."


def combos():
    """every when/then pair with what builds it now (GET /api/triggers)"""
    load_providers()
    sw = appear.chest_switches()
    proven = _proven()
    pieces = _kit_pieces()
    out = []
    for w in WHEN_KINDS:
        for t in THEN_KINDS:
            lg = LOGIC.get((w, t))
            e = {"when": w, "then": t, "buildable": False, "via": None, "how": [], "pieces": [], "byHow": {}, "several": False,
                 "reason": None, "proven": {}}
            if w in REPORT_KINDS:      # (an enemy Trigger: the signal layer reads the enemy's report flag, any Then it builds; never the old way)
                from . import enemyreport, signals
                e["buildable"] = (t in signals.SUPPORTED_THENS or t in EVENT_THENS or t in ORDER_THENS or t == DOOR_CHANNEL) and savedflags.enabled()
                e["via"], e["several"] = ("signals", True) if e["buildable"] else (None, False)
                ok_, why_, reacts_ = foe_pieces(w)      # (each kind's files read once: which can tell this one, why the others can't)
                e["pieces"], e["refused"] = list(ok_), {}      # (none proven: the enemy side was seen in the game, these wires not yet. Why the others can't, and each one's reactions: once, in
                e["note"] = REPORT_NOTE      #  the catalogue's `enemies`, not in each of the When's 29 pairs: 1.3 MB of the 3.4 MB answer, 2026-11-25)
                if not e["buildable"]: e["reason"] = "the saved flags are off" if not savedflags.enabled() else "an enemy Trigger can't set this off yet"
                e["targets"], e["targetReason"] = _targets(t, pieces)
                e["choices"] = choices(w, t, e["several"])
                if t in ORDER_THENS:
                    for k_ in ("stays", "remember"): e["choices"][k_].update(available=False, why="The enemy is told each time it is set off; nothing is kept.")
                if t == TELEPORT:
                    for k_ in ("stays", "remember"): e["choices"][k_].update(available=False, why="Link is teleported each time it is set off; nothing is kept.")
                out.append(e)
                continue
            if w == SONG:      # (a Song Spot: the target reads the flag the spot's event sets, as a flag When; the signal layer only. oot/ocarina.py)
                from . import ocarina
                e["buildable"] = t in no_piece_thens(w) and savedflags.enabled()
                e["via"], e["several"] = ("signals" if e["buildable"] else None), False
                e["pieces"], e["proven"], e["note"] = [ocarina.TYPE], {ocarina.TYPE: "no"}, ocarina.WIRE_NOTE
                if not e["buildable"]: e["reason"] = "the saved flags are off" if not savedflags.enabled() else "a Song Spot can't set this off yet"
                e["refused"], (e["targets"], e["targetReason"]), e["choices"] = {}, _targets(t, pieces), choices(w, t, False)
                if t in ORDER_THENS: e["note"] = ORDER_NOTE
                for k_ in ("stays", "remember"):
                    if k_ in e["choices"]: e["choices"][k_].update(available=False, why="A Song Spot answers its song once and stays done (the game's own song spots do).")
                out.append(e)
                continue
            if w == DOOR:      # (a door Link goes through: the signal layer reads the flag its door set or its slot writes, any Then it builds; never the old way)
                from . import signals
                e["buildable"] = (t in signals.SUPPORTED_THENS or t in EVENT_THENS or t in ORDER_THENS or t == DOOR_CHANNEL) and savedflags.enabled()      # (an enemy told as Link goes through: built as Teleport Link is)
                e["via"], e["several"] = ("signals", True) if e["buildable"] else (None, False)
                e["pieces"] = door_types()
                e["proven"] = {x: "no" for x in e["pieces"]}
                e["note"] = DOOR_NOTE
                if not e["buildable"]: e["reason"] = "the saved flags are off" if not savedflags.enabled() else "a door Trigger can't set this off yet"
                e["refused"], (e["targets"], e["targetReason"]), e["choices"] = {}, _targets(t, pieces), choices(w, t, e["several"])
                if t in ORDER_THENS:
                    e["note"] = ORDER_NOTE
                    for k_ in ("stays", "remember"): e["choices"][k_].update(available=False, why="The enemy is told each time it is set off; nothing is kept.")
                if t == TELEPORT:
                    for k_ in ("stays", "remember"): e["choices"][k_].update(available=False, why="Link is teleported each time it is set off; nothing is kept.")
                out.append(e)
                continue
            if t == TELEPORT:      # (built by the signal layer for any When: an event in the module of what sets it off, or of its own)
                e["buildable"] = savedflags.enabled()
                e["via"], e["several"] = ("signals", True) if e["buildable"] else (None, False)
                e["noPiece"] = w in NO_PIECE
                e["note"] = "Fades to black, puts Link on the Teleport Spot facing its way, fades back in: the game's own reset inside one area (Jabu-Jabu). It happens each time it is set off. Not tried in the game yet."
                if not e["buildable"]: e["reason"] = "the saved flags are off"
                e["refused"], (e["targets"], e["targetReason"]), e["choices"] = {}, _targets(t, pieces), choices(w, t, e["several"])
                for k_ in ("stays", "remember"): e["choices"][k_].update(available=False, why="Link is teleported each time it is set off; nothing is kept.")
                out.append(e)
                continue
            if t == DOOR_CHANNEL:      # (a door's TP Channel: the signal layer, any When it builds, its flags written in the module of what sets it off, as an order's)
                e["buildable"] = savedflags.enabled()
                e["via"], e["several"], e["noPiece"] = ("signals" if e["buildable"] else None), w not in NO_PIECE and e["buildable"], w in NO_PIECE
                e["note"] = CHANNEL_NOTE
                if not e["buildable"]: e["reason"] = "the saved flags are off"
                e["refused"], (e["targets"], e["targetReason"]), e["choices"] = {}, _targets(t, pieces), choices(w, t, e["several"])
                for k_ in ("stays", "remember"):
                    if k_ in e["choices"]: e["choices"][k_].update(available=False, why="The door's channel is kept in the save once changed; set it back with another rule.")
                out.append(e)
                continue
            if t in ORDER_THENS:      # (an enemy is told to do something: the signal layer, any When it builds, the order set in the module of what sets it off)
                e["buildable"] = savedflags.enabled()
                e["via"], e["several"], e["noPiece"] = ("signals" if e["buildable"] else None), w not in NO_PIECE and e["buildable"], w in NO_PIECE
                e["note"] = ORDER_NOTE
                if not e["buildable"]: e["reason"] = "the saved flags are off"
                e["refused"], (e["targets"], e["targetReason"]), e["choices"] = {}, _targets(t, pieces), choices(w, t, e["several"])
                for k_ in ("stays", "remember"): e["choices"][k_].update(available=False, why="The enemy is told each time it is set off; nothing is kept.")
                out.append(e)
                continue
            if w in NO_PIECE:
                e["buildable"] = t in no_piece_thens(w) and savedflags.enabled()
                e["via"], e["noPiece"] = ("signals" if e["buildable"] else None), True
                e["note"] = {LOAD: "No object to pick: it is on from the moment Link enters the area. Built from the game's always-on node; not tried in the game yet.",
                             TALK: "Pick one of your people: on once Link has talked to them (the end of their talk sets a saved flag, the game's own way to remember a talk). It stays on. Not tried in the game yet.",
                             FLAG: "Pick a flag: on while it is set (or, turned round, while it is not). With an AND node it is a check: the rest counts only while the flag is so. Not tried in the game yet.",
                             CHECK: "Pick something about Link or the world (his hearts, rupees, tokens or ammo, his age, day or night, the Iron Boots): on while it is so. These are the game's own checks. Not tried in the game yet."}[w]
                if not e["buildable"]: e["reason"] = "the saved flags are off"
                e["refused"], (e["targets"], e["targetReason"]), e["choices"] = {}, _targets(t, pieces), choices(w, t, False)
                out.append(e)
                continue
            if t == "chest_appear" and w in ("switch", "torch"):
                for style, key in (("drop", "drop"), ("magic", "materialize")):
                    ts = [x for x in sw[key] if kind_of_piece(x) == w]
                    if ts:
                        e["how"].append(style)
                        e["byHow"][style] = ts
                        e["proven"].update({x: proven.get(style, {}).get(x, "no") for x in ts})
                        e["pieces"] += ts
                e["pieces"] = sorted(set(e["pieces"]))
                e["buildable"] = bool(e["pieces"])
                e["via"] = "preset" if e["buildable"] else None
            elif t == "gate_open" and w == "switch":
                e["pieces"] = sorted(appear.GATE_PRESETS)
                e["gates"] = {k: v[2] for k, v in appear.GATE_PRESETS.items()}
                e["proven"] = {x: proven.get("gate", {}).get(x, "no") for x in e["pieces"]}
                e["buildable"], e["via"] = True, "preset"
            elif t == "platform_start" and w == "switch":
                e["pieces"] = sorted(appear.PLATFORM_PRESETS)
                e["platforms"] = {k: v[2] for k, v in appear.PLATFORM_PRESETS.items()}
                e["proven"] = {x: "game" for x in e["pieces"]}
                e["buildable"], e["via"] = True, "preset"
                e["note"] = ("Seen working in the game: the lift drops when the switch is hit. Riding it down was not tried. "
                             "One-way: it goes down once and stays there.")
            if lg is not None:
                if lg.get("pieces"): e["pieces"] = sorted(set(e["pieces"]) | set(lg["pieces"]))
                e["proven"].update({x: e["proven"].get(x, "no") for x in e["pieces"]})
                was_preset = e["buildable"]
                e["buildable"], e["via"], e["several"] = True, "logic" if not e["buildable"] else e["via"] + "+logic", lg["multi"]
                e["note"] = lg["note"] + ("; the pairs the game has ready-made are the proven ones" if was_preset else "")
                for x in LOGIC_PROVEN.get((w, t), ()):
                    if x in e["proven"]: e["proven"][x] = "game"
                if (w, t) == ("switch", "gate_open"):      # (which switch with which gate: all of them, the proven ones marked)
                    e["gatePairs"] = [{"switch": s_, "gate": g_, "proven": GATE_PAIRS_PROVEN.get((s_, g_), "no")} for s_ in e["pieces"] for g_ in sorted(logic_general_gates())]
                if t == "chest_appear":   # (a generated module makes a chest drop in or materialize for any When)
                    e["how"] = ["drop", "magic"]
                    for style in ("drop", "magic"):
                        e["byHow"][style] = sorted(set(e["byHow"].get(style, [])) | set(e["pieces"]))
            if not e["buildable"]:
                e["reason"] = "the editor has no way to build this pair yet"
            e["refused"] = _refusals(w, t, e, pieces)   # {piece type: why it can't be picked}, for the tooltip
            e["targets"], e["targetReason"] = _targets(t, pieces)
            e["choices"] = choices(w, t, e["several"])   # (needs: all / any, stays: solved / resets)
            if t == "enemy_appear": e["nearToo"] = True   # (an enemy's own "When Link comes near" joins this trigger as one more source: oot/multi.py)
            out.append(e)
    return out


def catalogue():
    """GET /api/triggers"""
    from . import multi
    return {"when": [{"kind": k, "label": LABELS[k]} for k in WHEN_KINDS], "then": [multi.then_entry(k, LABELS[k]) for k in THEN_KINDS],
            "things": multi.things(), "camera": multi.CAMERA, "saved": savedflags.status(),
            "slots": {k: multi.slots_of(k) for k in multi.SLOT_WORDS},
            "join": {"explain": "A second wire into a slot joins it (Needs ALL or ANY on the target's slot); it never clashes. 'Off / Clear' beats 'On / Trap'.", **multi.JOIN},
            "latchDefaults": {"explain": "A wire that says nothing about Stays solved / Resets takes its sources' default: plates and timed torches reset ('while active'); switches, enemy clears and chests stay solved.",
                              "resets": {"kinds": list(RESET_KINDS), "types": list(RESET_TYPES)}, "default": "solved"},
            "near": {"joinsOtherWhens": True, "needs": ["all", "any"], "default": "all",
                     "explain": "An enemy's 'When Link comes near' is one more thing the enemy waits for, together with the Whens you wired to it: with 'All of them' it appears when Link is near and the rest has happened; with 'Any one' as soon as one of them has. Needs and stays are the wired trigger's own."},
            "sounds": {"thens": list(SOUND_THENS), "label": LABELS["play_jingle"], "noTarget": True, "default": 0, "seen": False,
                       "jingles": [{"value": k, **v} for k, v in JINGLES.items()],
                       "explain": "A Then with no target object: the game's puzzle jingle plays when the wire's Whens turn on (never again at a load). Built by the signal layer; not heard in the game yet.",
                       "fromLoad": list(LOAD_SOUNDS)},      # (Link enters the area: a cutscene and a jingle, its module held by a hidden requester)
            "combos": combos(), "enemies": enemies(), "choices": {"needs": [{"value": k, "label": v[0], "explain": v[1]} for k, v in NEEDS_VALUES.items()],
                                            "stays": [{"value": k, "label": v[0], "explain": v[1]} for k, v in STAYS_VALUES.items()]}, "limits": {"preset": "one object to wait for; one chest or gate per kind and area",
                                           "logic": "every When with every Then, with a generated module where the game has no ready-made group"},
            "needs": NEEDS}


def game_people(game=None):
    """[{type, name}] of the game's people Link can talk to, by kind: every NPC kind (oot/npc.py cast) with a talk of its own in its schedule or a story step's
    (oot/gametalk.py talk_entries; 5 kinds talk in story steps only, Nabooru as a child, three shopkeepers, a fisherman). The Logic's Talked to offers the ones
    placed in the area (web/js/edit/graph.js gamePeople). `name`: the game's own, None when it has none. Read once (both readers keep what they read)"""
    from . import gametalk, npc
    g = npc._game(game)
    return [{"type": c["type"], "name": c.get("name")} for c in npc.cast(g) if gametalk.talk_entries(g, c["type"])]


def routes(ApiError):
    load_providers()
    from . import multi

    def wiring(q, body):
        d = body.get("doc") if isinstance(body, dict) else None
        if not isinstance(d, dict): raise ApiError(400, "bad-body", "send {\"doc\": the mod document}")
        return 200, multi.wiring(d)
    return {("GET", "/api/triggers"): lambda q, body: (200, catalogue()), ("POST", "/api/wiring"): wiring,
            ("GET", "/api/triggers/people"): lambda q, body: (200, game_people())}


# ---------------------------------------------------------------------------------------------------- building

def apply(b, lay, c, cid, made, warn, touched):
    """one `trigger` change: through a preset (the `condition` change's code) or a registered provider; else `needs-logic`"""
    load_providers()   # (the build path too, not only the server routes)
    n = normalize(c)
    w, t = n["when"], n["then"]
    if w["kind"] in (TALK, FLAG, CHECK, SONG):      # (a talk, a flag, a check or a Song Spot When: built by the signal layer only, and it did not take this wire)
        warn.append(W("error", NEEDS, NO_PIECE_OLD, change=cid, set=lay.id))
        return f"{LABELS[w['kind']]}: not built"
    if t["kind"] in SOUND_THENS:      # (a sound wire the signal layer did not take: it has nothing to wait for, or the layer is switched off)
        if w["kind"] == LOAD:
            warn.append(W("error", NEEDS, "A cutscene or a jingle as Link enters the area needs the newer wiring, and these wires were built the older way.", change=cid, set=lay.id))
            return "a sound on Link entering the area: not built"
        if not w["on"]:
            warn.append(W("error", WHEN_EMPTY[0], WHEN_EMPTY[1], change=cid, set=lay.id))
            return "a sound with nothing to wait for: not built"
        warn.append(W("error", NEEDS, "A sound needs the newer wiring, and these wires were built the older way.", change=cid, set=lay.id))
        return "a sound: not built (the signal layer is off)"
    if t["kind"] in EVENT_THENS:      # (Teleport Link: the signal layer only)
        warn.append(W("error", NEEDS, "Teleport Link needs the newer wiring and saved flags, and these wires were built the older way.", change=cid, set=lay.id))
        return "Teleport Link: not built (the signal layer is off)"
    if w["kind"] in REPORT_KINDS:      # (an enemy Trigger: the signal layer only)
        warn.append(W("error", "enemy-trigger-old", REPORT_OLD, change=cid, set=lay.id))
        return "an enemy Trigger: not built (the signal layer is off)"
    if w["kind"] == DOOR:      # (a door Link goes through: the signal layer only)
        warn.append(W("error", "condition-source", DOOR_OLD, change=cid, set=lay.id))
        return "a door Trigger: not built (the signal layer is off)"
    if w["kind"] == LOAD:      # (the signal layer builds it; here it was not taken: a chest, a lift, or the layer is off)
        warn.append(W("error", NEEDS, "'Link enters the area' is built with saved flags, which are off here.", change=cid, set=lay.id))
        return "Link enters the area: not built"
    ids = [parse_hash(x, made) for x in w["on"]]
    ts = parse_hash(t["target"], made)
    ons = []
    for h in ids:
        a = lay.find(h)[1]
        if a is None: raise ChangeError(f"trigger: no object {hexh(h)} in {lay.id} to wait for")
        ons.append(a["Gyaml"])
    tgt = lay.find(ts)[1]
    if tgt is None: raise ChangeError(f"trigger: no {t['kind'].split('_')[0]} {hexh(ts)} in {lay.id}")
    for typ in ons:   # (the kind of `when` fits the pieces)
        if kind_of_piece(typ) != w["kind"]:
            warn.append(W("error", "trigger-kind", f"a {typ} is not a {w['kind']} object: '{LABELS[w['kind']].lower()}'", change=cid, set=lay.id, hash=ts))
            return f"trigger: {typ} does not fit {w['kind']}"
    if not w["on"]:   # (nothing to wait for: the target stays as it is. Said since the sweep's S8: before, the wire was dropped without a word)
        warn.append(W("error", WHEN_EMPTY[0], WHEN_EMPTY[1], change=cid, set=lay.id, hash=ts))
        return f"{tgt['Gyaml']} {hexh(ts)}: no condition, not built"
    how, why = preset_for(w["kind"], t["kind"], ons, t.get("how"), tgt["Gyaml"])
    lg = LOGIC.get((w["kind"], t["kind"]))
    if (how is not None or (lg is not None and (len(ons) == 1 or lg["multi"]))) and (c.get("then") or {}).get("wait"):
        # (a lone wire the signal layer did not take (layer 'old', ZMAKER_SIGNALS=0, or a Then it does not build) is built the old way, with no Wait: said, as
        #  multi.build_all says it for a component. Before, the Wait went without a word: the sweep's S8)
        warn.append(W("warning", "wait-not-built", WAIT_OLD, change=cid, set=lay.id, hash=ts))
    if how is not None:
        cond = as_condition(c)
        if cond is not None and t["kind"] == "chest_appear": cond["how"] = how
        return appear.apply(b, lay, cond, cid, made, warn, touched)
    if lg is not None and (len(ons) == 1 or lg["multi"]):
        return lg["provider"](b, lay, n, cid, made, warn, touched)
    warn.append(W("error", NEEDS, why or "this needs a new logic module", change=cid, set=lay.id, hash=ts, when=w["kind"], then=t["kind"]))
    return f"{tgt['Gyaml']} {hexh(ts)}: needs a new logic module ({why})"

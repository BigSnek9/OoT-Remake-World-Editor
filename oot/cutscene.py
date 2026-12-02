"""YOUR OWN CUTSCENE: a chain of camera shots, waits, jingles and music, set off by a wire (a design decision, 2026-11-16):
camera focus steps chained with timers of your own, e.g. the camera pans to one gate as it locks, then another, then an enemy as it appears, then
control goes back to Link; with steps that play a sound effect or start AND stop music (a miniboss or boss tune).

The document: a trigger change with no target piece (as the puzzle jingle, trigger.SOUND_THENS):
    {"op": "trigger", "when": {...}, "then": {"kind": "cutscene", "steps": [step, ...]}}
    step: {"look": <piece>, "move": seconds, "hold": seconds}   the camera goes to the piece (`move`) and stays on it (`hold`)
          {"wait": seconds}
          {"sound": "riddle" | "riddle2" | "appear" | "item" | "item_big"}   a jingle (SOUNDS)
          {"music": "miniboss" | "stop" | "area"}                          MUSIC
When the last step is over the event ends and the camera goes back to Link, as the game's short camera moments do. (Some of the game's events move it back
themselves: `EventTriggerCameraSavePoint` then `EventMoveCameraToSavePoint`, e.g. ShadowTemple_Gimmick Event191, 75 frames; read 2026-11-17, not used here yet.)
A shot whose `look` is a Focus camera (the Logic graph's Focus node) stands the camera on it (FOCUS_FAR, focus_shot) and its `acts` pieces act when it arrives.

What the game does, read from its 914 event files (tasks/RESEARCH.md section 10): every step here is one of the game's own, its settings copied from a step of
the game's (TEMPLATES, read when the build runs):
  - a shot is `EventCamera.EventMoveToTargetPosCamera` the way Dodongo's Cavern places its camera (oot/multi.py CAMERA_EVENT): the camera ON a DestinationAnchor
    named among the event requester's links (Actor1InstanceName), looking AT another (Actor2InstanceName), in MoveTime frames; then `GameSystemActor.EventWait`.
  - the miniboss music: `SoundSystemActor.EventTriggerSoundStartBossBgm` `BGM_MiddleBoss`, which the game plays when its miniboss rooms lock (12 entries: the
    Forest Temple Stalfos, the Fire Temple Flare Dancer, Dodongo's Lizalfos, and `Common_Dungeon_OpenShutterWithLockMoveToPlusZ_FocusWhiteWolfos`).
  - the area's music back: `EventTriggerStartInGameBgm`, as the game's unlock moments after a fight do (`FireTemple_OpenShutterPlusZ_FocusOnEnemy_02`). No event
    file of the game stops BGM_MiddleBoss itself: the area's music coming back is how its rooms end it.
  - stop the music: `EventTriggerStopInGameBgm` (149 uses).
  - a jingle: `EventTriggerSoundReadRiddle` (BgmReadRiddleType 0 / 1, 175 uses) or `EventTriggerStartBgmSimple` with a short tune of the game's. The event's info
    row lists the tunes it plays (GameAnalyzedEventInfo `BgmNameList`, as the game's own rows do: BGM_ReadRiddle for both puzzle jingles).
  Sound effects by name (`EventSoundStartSound` `SLinkKey`, the gate's `ShutterClose`) are not offered: each belongs to the sound set of its own event, which
  this build cannot name yet.

THE TIMING. The pieces a shot looks at do what their own wires say WHEN THE CAMERA GETS THERE: a wire with the same When (the same Trigger in the Logic graph)
into a piece that a shot shows waits until that shot has arrived (`leads`, oot/signals.py adds the wait to the wire). So "lock the gate, show it" is the gate's
own wire and a shot of it. The cutscene plays once (a saved flag its requester's EventFinish writes, as the Focus cutscene); once it has played, the pieces act at
once, with no wait. The world keeps running while it plays (oot/camerarow.py's `NoPauseEvent` row).

The build: one event file of the level's own, Event/EventFlow/<FLOW>.bfevfl.zs, an entry per cutscene; an EventSetting row and a GameAnalyzedEventInfo row per
cutscene (camerarow.py's row copied); per cutscene an `EventRequestActor` and two DestinationAnchors per shot. NOT SEEN IN THE GAME."""
import hashlib
import re

from .build import ChangeError, W, hexh, mod_key, parse_hash

FPS = 60      # (an event flow's frames per second, 2026-11-23: [program] the engine's frame-time block starts at fps 60.0, 1/60 s (ctor 0xf91d40),
              # and the event wait's update (0x28888a0) adds 1 a frame and compares with Frames; [files] in 87 game flows a fork waits beside a camera
              # clip (60 a second), and four waits equal their clip exactly: Dm_HrlCastle_0000 C01-1 650 = 650, Dm_InsideGanonCastle_0003 C03-4 520,
              # Dm_InsideGanonCastle_0180 C05-0 186, Dm_InsideJabu_Jabu_0030 C10-0 100. It was 30, which made every wait and move half as long as set)
KIND = "cutscene"
SOUNDS = {      # value: (label, how: ("riddle", BgmReadRiddleType) | ("bgm", name), what the info row lists)
    "riddle": ("Puzzle jingle", ("riddle", 0), "BGM_ReadRiddle"),
    "riddle2": ("Jingle 2", ("riddle", 1), "BGM_ReadRiddle"),
    "appear": ("Something appears", ("bgm", "BGM_Appear"), "BGM_Appear"),
    "item": ("Item get", ("bgm", "BGM_ItemGet_Medium"), "BGM_ItemGet_Medium"),
    "item_big": ("Big item get", ("bgm", "BGM_ItemGet_Large"), "BGM_ItemGet_Large"),
}
MUSIC = {"miniboss": "Miniboss music", "stop": "Stop the music", "area": "The area's music again"}
LIMITS = {"move": (0.0, 10.0, 1.0), "hold": (0.0, 30.0, 1.5), "wait": (0.1, 30.0, 1.0)}      # (seconds: least, most, the default)
# THINGS DONE FOR LINK (a design decision, 2026-11-25). Steps of
# the event that take no time, each one of the game's own event actions with its settings copied from a step of the game's (TEMPLATES "act_*", read 2026-11-25 with
# scratchpad probe_steps.py; uses counted in the game's 914 flows). No logic node gives Link anything: these are event-only in the game (tasks/atlas/areas/logic.md).
#   {"rupees": N}       PouchSystemActor.EventTriggerIncreaseRupee Value N (29 uses: +20 Dm_LonLon_0030 Event40, -20 Get_Epona Event179; -5 / -10 / -20 to pay)
#   {"heal": hearts}    Player_Event.EventTriggerHealLife Value = hearts x 4 (12 uses: 32 by a fairy, FairySpirit_AppearPoint Event59). The unit is a quarter heart:
#                       [files] the save's PlayerStatus.Life is 4 a heart (oot/savegame.py, read off real saves), and a fairy's 32 is OoT's fairy, 8 hearts
#   {"heal": "full"}    Player_Event.EventTriggerHealLifeMax (8 uses: DoorOfTime Event70)
#   {"magic": "full"}   Player_Event.EventTriggerPlayerHealMPMax (11 uses: FairySpirit_AppearPoint Event58)
#   {"save": True}      GameSystemActor.EventTriggerRequestAutoSave (73 uses: Dm_DodongoCave_0020 Event26)
#   {"flag": name, "on": bool}   GameDataActor.EventTriggerSetGameDataBool (3,058 uses), the Cut Studio's step (oot/cutstudio.py "s_flag"): one of your flags (the
#                       name a flag Trigger reads, savedflags "talk" names, as your talks' Set a flag) or a Bool of the game's table; a story flag (BoolExp) is
#                       worked out, never set
#   {"time": "HH:MM"}   EventWorldManagerController.EventTrigger_SetTime TimeHour, TimeMin (31 uses: Dm_HrlField_0000 Event52, 7:00)
#   {"shake": k}        EventCamera.EventTriggerRequestCameraShake: the Cut Studio's four strengths, each a game event's settings (oot/cutstudio.py SHAKES)
#   {"rumble": k, "length"?: s}   GameSystemActor.EventTriggerControllerRumble: the Cut Studio's RumbleCall names (oot/cutstudio.py RUMBLES); a long one (rattle,
#                       quake) runs `length` seconds (its LIMITS "rumble"), a bump is over at once (Length 0 in every game use)
# (one vocabulary: the shakes, rumbles and flags are the Studio's own tables and steps, so both say and build the same thing)
#   {"weather": k}      EventWorldManagerController.Event_SetWeatherForFlowchart Weather (3 uses): Thunderstorm (Dm_Kakariko_0050 Event26), GanonCloudy
#                       (DoorOfTime Event44); "reset" Event_ResetWeatherForFlowchart (Dm_Kakariko_0050 Event28). Both of the game's flows reset it before they end,
#                       so it is held after the event [guess from that]; how long, not seen
# NONE OF THESE IS SEEN IN THE GAME YET.
RUPEES = (-999, 999)
HEAL = (0.25, 20.0)      # (hearts, in quarters)
WEATHERS = {"Thunderstorm": "A thunderstorm", "GanonCloudy": "Ganon's dark clouds", "reset": "The weather as it was"}
ACT_KEYS = ("rupees", "heal", "magic", "save", "flag", "time", "shake", "rumble", "weather")
MAX_STEPS = 24
MAX_ACTS = 32      # (a shot's `acts`: the pieces that act when it arrives)
# A FOCUS CAMERA (a design decision, 2026-11-17: the placeable Camera piece is the focus step itself, the camera moves to it when its turn comes): a shot whose `look` is a DestinationAnchor (the editor's Camera piece, `camera: {focus: true}`) puts the camera ON it, looking the way it is turned, FOCUS_FAR
# metres ahead (or as far as the first piece it `acts` on), instead of standing out in front of a thing and looking at it. Its `acts` pieces act when it arrives (`leads`).
FOCUS_FAR = 8.0
# A Focus camera's shot stands exactly where the user put it: no camera collision. The Dodongo step copied for every shot has CameraCollisionMode 2, which
# (we think) pulls the camera in front of walls between it and what it looks at; seen in testing, 2026-11-17: the last camera would snap down or back at random and
# get stuck, on a camera set among trees and rock. The game's own anchor-to-anchor shots mostly use 0 (114 of 192, e.g. Defeat_Ganon Event418, ForestTemple_Gimmick
# Event501), 1 in 48, 2 in 30 (Dodongo). Read from the files; that 0 means "no collision" is a guess until card FN2 is played again.
FREE_COLLISION = 0
# the game's own steps whose settings are copied: (flow, event name, actor, action)
TEMPLATES = {
    "start": ("DodongoCavern_FocusOnGimmick", "Event139", "Player_Event", "EventTriggerPlayerEventStartWithDrawn"),
    "wait": ("DodongoCavern_FocusOnGimmick", "Event309", "GameSystemActor", "EventWait"),
    "shot": ("DodongoCavern_FocusOnGimmick", "Event251", "EventCamera", "EventMoveToTargetPosCamera"),
    "riddle": ("DodongoCavern_FocusOnGimmick", "Event149", "SoundSystemActor", "EventTriggerSoundReadRiddle"),
    "done": ("DodongoCavern_FocusOnGimmick", "Event248", "EventRequestActor", "EventTriggerSetEventBool"),
    "miniboss": ("Common_Dungeon_OpenShutterMove", "Event32", "SoundSystemActor", "EventTriggerSoundStartBossBgm"),
    "stop": ("Common_Dungeon_OpenShutterMove", "Event9", "SoundSystemActor", "EventTriggerStopInGameBgm"),
    "area": ("FireTemple_Gimmick", None, "SoundSystemActor", "EventTriggerStartInGameBgm"),
    "bgm": ("DmF_SY_GameOver", "Event38", "SoundSystemActor", "EventTriggerStartBgmSimple"),
    # TELEPORT LINK (oot/trigger.py TELEPORT): the game's own fade, warp and fade back inside one area, Jabu-Jabu's "Link is stuck carrying Ruto" reset
    # (Gimmick_InsideJabujabu_GetoutRuto: Event50 -> Event13 -> Event53 -> Event52, read 2026-11-16; tasks/RESEARCH.md section 12)
    "fadeout": ("Gimmick_InsideJabujabu_GetoutRuto", "Event50", "UISystemActor", "EventEventFadeOut"),
    "warp": ("Gimmick_InsideJabujabu_GetoutRuto", "Event13", "Player_Event", "EventPlayerWarpToStarterLinkAnchor"),
    "black": ("Gimmick_InsideJabujabu_GetoutRuto", "Event53", "EventSystemActor", "EventWait"),
    "fadein": ("Gimmick_InsideJabujabu_GetoutRuto", "Event52", "UISystemActor", "EventEventFadeIn"),
    # ...AND WAITS FOR THE GROUND (a design decision, 2026-11-23). Read
    # from the event files 2026-11-23 (tasks/RESEARCH.md section 12): the game's one far warp inside a field, Dm_LakeHrl_0011 "Ready", puts Link down and, beside
    # it, centres the terrain streaming on where he lands (Event42, SceneName HyruleField_02, Position = his warp spot) and waits for it to load (Event4), then
    # joins; the void-out (DmF_SY_FallDown Event24, every area) puts Link back and waits for the pieces round him to be made (IsFastLoad true) before he moves.
    "terrain_center": ("Dm_LakeHrl_0011", "Event42", "TerrainSystemActor", "EventTerrainCalcCenter"),
    "terrain_wait": ("Dm_LakeHrl_0011", "Event4", "TerrainSystemActor", "EventTerrainWaitForLoading"),
    "load_wait": ("DmF_SY_FallDown", "Event24", "GameSystemActor", "EventTraverseAroundAndWaitCreateActor"),
    # THINGS DONE FOR LINK (ACT_KEYS above)
    "act_rupees": ("Dm_LonLon_0030", "Event40", "PouchSystemActor", "EventTriggerIncreaseRupee"),
    "act_heal": ("FairySpirit_AppearPoint", "Event59", "Player_Event", "EventTriggerHealLife"),
    "act_heal_full": ("DoorOfTime", "Event70", "Player_Event", "EventTriggerHealLifeMax"),
    "act_magic": ("FairySpirit_AppearPoint", "Event58", "Player_Event", "EventTriggerPlayerHealMPMax"),
    "act_save": ("Dm_DodongoCave_0020", "Event26", "GameSystemActor", "EventTriggerRequestAutoSave"),
    "act_time": ("Dm_HrlField_0000", "Event52", "EventWorldManagerController", "EventTrigger_SetTime"),
    # (a shake, a rumble and a flag: the Cut Studio's steps, oot/cutstudio.py TEMPLATES "s_shake_*", "s_rumble", "s_flag", found by _tpl)
    "act_weather": ("Dm_Kakariko_0050", "Event26", "EventWorldManagerController", "Event_SetWeatherForFlowchart"),
    "act_weather_reset": ("Dm_Kakariko_0050", "Event28", "EventWorldManagerController", "Event_ResetWeatherForFlowchart"),
    # A DOOR'S TP CHANNEL (oot/tpdoor.py; a design decision, 2026-12-02): the door's own walk-through, then the game's steps after a door, a warp and a camera
    "tp_wait_player": ("SageOfFire", "Event197", "Player_Event", "EventPlayerWait"),      # (FireTemple_DaruniaDemo: after the full door walk-through, before its fade)
    "tp_fadeout": ("SageOfFire", "Event109", "UISystemActor", "EventEventFadeOut"),
    "tp_warp": ("MiniGame_DampeRace", "Event304", "Player_Event", "EventPlayerWarpToTargetPosAndRot"),      # (a warp inside one map: Position, YAngle in degrees, UseDemoWait)
    "tp_wait3": ("MiniGame_DampeRace", "Event254", "GameSystemActor", "EventWait"),      # (Dampe's: 3 frames, then the camera already in place for the fade back in)
    "tp_cam": ("Dm_SY_GetInEvent", "Event269", "EventCamera", "EventMoveToTargetPosCamera"),      # (the camera on a point, looking at Link: AtVectorSetType 4 on Player_Event)
    "tp_keep": ("MiniGame_DampeRace", "Event256", "EventCamera", "EventTriggerSendKeepStateMessageToPlayerCamera"),      # (120 frames kept, then back to Link)
    "tp_wait30": ("MiniGame_DampeRace", "Event244", "GameSystemActor", "EventWait"),
    "tp_fadein": ("MiniGame_DampeRace", "Event238", "UISystemActor", "EventEventFadeIn"),
    "tp_playercam": ("DmF_SY_GameOver", "Event69", "EventCamera", "EventChangeTemporarilyToPlayerCamera"),      # (no exit camera: the void-out's own, the camera behind Link)
    "tp_reset": ("DmF_SY_GameOver", "Event70", "EventCamera", "EventTriggerSendReserveCameraResetMessageToPlayerCamera"),
    "tp_wait1": ("DmF_SY_GameOver", "Event71", "EventSystemActor", "EventWait"),
    "tp_fadein_reset": ("DmF_SY_GameOver", "Event59", "UISystemActor", "EventEventFadeIn"),
    "tp_door_keep": ("ForestTemple_OpenDoor_Room01To02", "Event11", "EventCamera", "EventTriggerSendKeepStateMessageToPlayerCamera"),      # (a door event's own end, after MoveTo_NoEndCamera)
}
# TELEPORT LINK's own event: the screen goes black, Link is put on the Link Spot (a DestinationAnchor named WARP_NAME among the requester's links; he takes its turn,
# NotChangeRot false), the screen stays black for the game's 60 frames and comes back. An internal step {"warp": anchor name, "at": the spot [x, y, z], "terrain": the
# set's terrain scene or None}, never one the maker writes (normalize). While black: in a set with a terrain scene (oot/ground.py terrain_of; Hyrule Field, Lake
# Hylia, ...) the terrain is centred on the spot and loaded first, then (every set) the game waits for the pieces round Link to be made, so he lands on loaded ground.
WARP_NAME = "MkLinkSpot"
ACTORS_FROM = "DodongoCavern_FocusOnGimmick"      # (the actors' own settings: the flow the shots are copied from)


def _num(st, k, where):
    lo, hi, d = LIMITS[k]
    v = st.get(k, d)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ChangeError(f"cutscene: {where}: {k} is seconds, {lo:g} to {hi:g}")
    return float(v)


def normalize(t):
    """then.steps checked and filled in -> [step] or ChangeError"""
    if "studio" in t:      # (THE CUTSCENE STUDIO, oot/cutstudio.py: lanes side by side, made on the track strip; one step that holds it all)
        from . import cutstudio
        if "steps" in t: raise ChangeError("cutscene: a studio cutscene has no steps of its own (its lanes are in studio)")
        return [{"studio": cutstudio.normalize(t["studio"])}]
    steps = t.get("steps")
    if not isinstance(steps, list) or not steps: raise ChangeError("cutscene: needs steps (a list)")
    if len(steps) > MAX_STEPS: raise ChangeError(f"cutscene: at most {MAX_STEPS} steps")
    out = []
    for i, st in enumerate(steps):
        where = f"step {i + 1}"
        if not isinstance(st, dict): raise ChangeError(f"cutscene: {where} is not a step")
        if "look" in st:
            if not isinstance(st["look"], (str, int)) or isinstance(st["look"], bool): raise ChangeError(f"cutscene: {where}: look names an object")
            one = {"look": st["look"], "move": _num(st, "move", where), "hold": _num(st, "hold", where)}
            if "acts" in st:      # (the Logic graph's FOCUS node: the pieces its Actions are done to act when this shot arrives)
                acts = st["acts"]
                if not isinstance(acts, list) or len(acts) > MAX_ACTS or any(isinstance(x, bool) or not isinstance(x, (str, int)) for x in acts):
                    raise ChangeError(f"cutscene: {where}: acts is a list of objects (at most {MAX_ACTS})")
                acts = list(dict.fromkeys(acts))
                if acts: one["acts"] = acts
            out.append(one)
        elif "wait" in st:
            out.append({"wait": _num(dict(wait=st["wait"]), "wait", where)})
        elif "sound" in st:
            if st["sound"] not in SOUNDS: raise ChangeError(f"cutscene: {where}: sound is one of {', '.join(SOUNDS)}")
            out.append({"sound": st["sound"]})
        elif "music" in st:
            if st["music"] not in MUSIC: raise ChangeError(f"cutscene: {where}: music is one of {', '.join(MUSIC)}")
            out.append({"music": st["music"]})
        elif any(k in st for k in ACT_KEYS): out.append(act_step(st, where))
        else: raise ChangeError(f"cutscene: {where}: a step is look, wait, sound, music, or one of {', '.join(ACT_KEYS)}")
    return out


def act_step(st, where="step"):
    """a step done for Link (ACT_KEYS) checked -> the step as kept, or ChangeError"""
    keys = [k for k in ACT_KEYS if k in st]
    if len(keys) != 1: raise ChangeError(f"cutscene: {where}: one thing to do a step")
    k, v = keys[0], st[keys[0]]
    if k == "rupees":
        if isinstance(v, bool) or not isinstance(v, int) or not v or not RUPEES[0] <= v <= RUPEES[1]: raise ChangeError(f"cutscene: {where}: rupees is a whole number, {RUPEES[0]} to {RUPEES[1]}, not 0")
        return {"rupees": v}
    if k == "heal":
        if v == "full": return {"heal": "full"}
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not HEAL[0] <= v <= HEAL[1] or round(v * 4) != v * 4:
            raise ChangeError(f"cutscene: {where}: heal is hearts, {HEAL[0]:g} to {HEAL[1]:g} in quarters, or 'full'")
        return {"heal": float(v)}
    if k == "magic":
        if v != "full": raise ChangeError(f"cutscene: {where}: magic is 'full' (the game refills it, it never gives a part)")
        return {"magic": "full"}
    if k == "save":
        if v is not True: raise ChangeError(f"cutscene: {where}: save is true")
        return {"save": True}
    if k == "flag":
        from .trigger import FLAG_NAME
        if not isinstance(v, str) or not FLAG_NAME.match(v): raise ChangeError(f"cutscene: {where}: flag is a flag's name (a letter, then letters, digits, _ or ., at most 80)")
        on = st.get("on", True)
        if not isinstance(on, bool): raise ChangeError(f"cutscene: {where}: a flag step's on is true or false")      # (not 1 or 0: true or false only, as the editor)
        return {"flag": v, "on": on}
    if k == "time":
        m = isinstance(v, str) and re.match(r"^(\d{1,2}):(\d{2})$", v)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59: raise ChangeError(f"cutscene: {where}: time is HH:MM, 00:00 to 23:59")
        return {"time": f"{int(m.group(1)):02d}:{m.group(2)}"}
    from . import cutstudio
    if k == "shake":
        if v not in cutstudio.SHAKES: raise ChangeError(f"cutscene: {where}: shake is one of {', '.join(cutstudio.SHAKES)}")
        return {"shake": v}
    if k == "rumble":
        if v not in cutstudio.RUMBLES: raise ChangeError(f"cutscene: {where}: rumble is one of {', '.join(cutstudio.RUMBLES)}")
        if not cutstudio.RUMBLES[v][2]:
            if st.get("length") is not None: raise ChangeError(f"cutscene: {where}: a {cutstudio.RUMBLES[v][0]} rumble is over at once: it takes no length")
            return {"rumble": v}
        lo, hi, d = cutstudio.LIMITS["rumble"]
        n = st.get("length", d)
        if isinstance(n, bool) or not isinstance(n, (int, float)) or not lo <= n <= hi: raise ChangeError(f"cutscene: {where}: a rumble's length is seconds, {lo:g} to {hi:g}")
        return {"rumble": v, "length": float(n)}
    if v not in WEATHERS: raise ChangeError(f"cutscene: {where}: weather is one of {', '.join(WEATHERS)}")
    return {"weather": v}


def act_label(st):
    """a step done for Link in the player's words (the build log, the readout)"""
    from . import cutstudio
    many = lambda n, one, more: f"{n:g} {one if n == 1 else more}"
    if "rupees" in st: return f"Link gets {many(st['rupees'], 'rupee', 'rupees')}" if st["rupees"] > 0 else f"Link pays {many(-st['rupees'], 'rupee', 'rupees')}"
    if "heal" in st: return "Link's hearts fill up" if st["heal"] == "full" else f"Link heals {many(st['heal'], 'heart', 'hearts')}"
    if "magic" in st: return "Link's magic fills up"
    if "save" in st: return "The game saves"
    if "flag" in st: return f"Flag {st['flag']} is {'set' if st['on'] else 'cleared'}"
    if "time" in st: return f"The time becomes {st['time']}"
    if "shake" in st: return f"{cutstudio.SHAKES[st['shake']][0]} screen shake"
    if "rumble" in st: return f"Pad rumble: {cutstudio.RUMBLES[st['rumble']][0]}" + (f" for {st['length']:g} s" if st.get("length") else "")
    if "weather" in st: return WEATHERS[st["weather"]]
    return ""


def act_event(mk, st):
    """the game's event for a step done for Link (ACT_KEYS). `mk(what, **params)` is flow_file's maker: the TEMPLATES step copied, these params set"""
    if "rupees" in st: return mk("act_rupees", Value=int(st["rupees"]))
    if "heal" in st: return mk("act_heal_full") if st["heal"] == "full" else mk("act_heal", Value=int(round(st["heal"] * 4)))
    if "magic" in st: return mk("act_magic")
    if "save" in st: return mk("act_save")
    if "flag" in st: return mk("s_flag", GameDataName=st.get("gd") or st["flag"], Value=bool(st["on"]))
    if "time" in st:
        hh, mm = st["time"].split(":")
        return mk("act_time", TimeHour=int(hh), TimeMin=int(mm))
    if "shake" in st: return mk("s_shake_" + st["shake"])
    if "rumble" in st:
        from . import cutstudio
        return mk("s_rumble", RumbleCall=cutstudio.RUMBLES[st["rumble"]][1], Length=float(st.get("length") or 0.0))
    if st.get("weather") == "reset": return mk("act_weather_reset")
    return mk("act_weather", Weather=st["weather"])


def flag_steps(steps):
    """the flags a cutscene's steps set or clear: [(name, on)]"""
    return [(st["flag"], st.get("on", True)) for st in steps or () if isinstance(st, dict) and isinstance(st.get("flag"), str)]


def doc_flags(doc):
    """{name}: every flag a cutscene of the document sets or clears (as typed). A flag Trigger on one of them has something that sets it (oot/signals.py no_piece_read)"""
    out = set()
    for c in (doc or {}).get("changes") or () if isinstance(doc, dict) else ():
        if isinstance(c, dict) and c.get("op") == "trigger" and isinstance(c.get("then"), dict) and c["then"].get("kind") == KIND:
            out.update(f for f, _ in flag_steps(c["then"].get("steps") if isinstance(c["then"].get("steps"), list) else ()))
            studio = c["then"].get("studio")      # (a Cut Studio cutscene's Screen lane sets flags too, oot/cutstudio.py)
            if isinstance(studio, dict) and isinstance(studio.get("screen"), list): out.update(f for f, _ in flag_steps(studio["screen"]))
    return out


def frames(sec): return max(0, int(round(float(sec) * FPS)))


def timeline(steps):
    """([(step index, the frame its shot arrives)], the last frame): from the event's start, a shot's move then its hold, a wait, the rest take no time"""
    t, out = 0, []
    for i, st in enumerate(steps):
        if "look" in st:
            t += frames(st["move"])
            out.append((i, t))
            t += frames(st["hold"])
        elif "wait" in st: t += frames(st["wait"])
    return out, t


def leads(steps, made):
    """{piece hash: the frame its first shot arrives} for the pieces the shots look at, and the pieces a shot `acts` on (a Focus node's Actions)"""
    out = {}
    arr, _ = timeline(steps)
    for i, f in arr:
        for x in [steps[i]["look"], *steps[i].get("acts", [])]:
            try: h = parse_hash(x, made)
            except ChangeError: continue
            out.setdefault(h, f)
    return out


def _first(lay, refs, made):
    """the first of `refs` placed in this area (its actor), or None"""
    for x in refs:
        try: a = lay.find(parse_hash(x, made))[1]
        except ChangeError: continue
        if a is not None: return a
    return None


def focus_shot(cam, toward=None):
    """(where the camera stands, what it looks at) for a shot from a Focus camera `cam` (a placed DestinationAnchor): on it, looking along its turn, as far ahead as
    `toward` (a placed actor, the first piece it acts on) is, else FOCUS_FAR"""
    import math
    from . import multi
    at = [float(v) for v in cam["Translate"]]
    far = math.dist(at, [float(v) for v in toward["Translate"]]) if toward is not None else FOCUS_FAR
    f = multi.camera_forward(cam.get("Rotate"))
    far = max(1.0, far)
    return at, [round(at[i] + f[i] * far, 3) for i in range(3)]


def flow_name(b):
    return "ZMk_Cut_" + hashlib.sha1(mod_key(b).encode("utf8")).hexdigest()[:8]


def row_name(b, lay_id, cid):
    return "ZMk_Cut_" + hashlib.sha1(f"{mod_key(b)}|{lay_id}|{cid}".encode("utf8")).hexdigest()[:12]


# WHERE AN EVENT REQUESTER STANDS (2026-11-26). The game's `EventRequestActor` runs only within its CalcRadius of Link (RSDB ActorInfo: 80 m; LoadRadius 180)
# [files]; one further off never asks for its event. Seen: a cutscene set off by Link entering the area, its requester 123 m from where he came in, never played;
# at his arrival it did [game: runs/logic load_cutscene_once, load_cutscene_once_near]. So every requester the build makes stands where Link will be when it
# should ask: by what sets it off (`stand_at`), or, for Link entering the area, one at each group of the area's arrival points (oot/signals.py arrival_groups;
# the extra ones are `spots`). The anchors it is linked to are not actors (DestinationAnchor: IsNotTurnToActor) [files]: the event finds them wherever they are.
REACH_MARGIN = 10.0      # (m: Link stands somewhere round what sets it off, not on its middle)
_reach = {}


def request_reach(game):
    """how far from Link an `EventRequestActor` still runs, so can ask for its event: its CalcRadius in RSDB ActorInfo (80 m) [files]"""
    if game.romfs not in _reach:
        from . import npc_pack
        row = next((r for r in npc_pack.read_table(game, "ActorInfo")[0] if str(r.get("__RowId")) == "EventRequestActor"), None)
        _reach[game.romfs] = float(row["CalcRadius"]) if row and row.get("CalcRadius") is not None else 80.0
    return _reach[game.romfs]


def stand_at(game, first, toward):
    """where a requester stands: at `first` (the first shot's subject, a Teleport Spot: as before, and as the game stands its own Focus requesters by the gimmick)
    unless that is out of its reach from `toward`, where what sets it off stands (then there)"""
    if first is None: return list(toward) if toward else [0.0, 0.0, 0.0]
    if toward is None: return list(first)
    d = sum((float(first[i]) - float(toward[i])) ** 2 for i in range(3)) ** 0.5
    return list(first) if d <= request_reach(game) - REACH_MARGIN else [float(v) for v in toward]


def add_requester(b, lay, key, at, row, links, made, warn, touched, extra=()):
    """the `EventRequestActor` asking for the event row `row`, linked to `links`, at `at` (made[key]); and one more at each of `extra` (made[key + str(k)], k from 1),
    the same in all else: for Link entering the area, one per group of arrival points. -> [their hashes]"""
    n0 = len(warn)
    out = []
    for k, p in enumerate([at] + list(extra)):
        k_ = key if k == 0 else f"{key}{k}"
        b._one(lay, {"op": "add", "type": "EventRequestActor", "translate": [float(v) for v in p], "rotate": [0.0, 0.0, 0.0], "dynamic": {"RequestEventName": row},
                     "links": list(links)}, k_, made, warn, touched)
        out.append(made[k_])
    warn[n0:] = [w for w in warn[n0:] if w.get("code") != "add-event"]      # (the event is the point: no "a story scene may play" warning)
    return out


def place(b, lay, cid, steps, made, warn, touched, toward=None, spots=None):
    """the cutscene's pieces in the area: two DestinationAnchors per shot (where the camera stands, what it looks at) and the `EventRequestActor` that plays it,
    linked to them and to what the shots show (`stand_at` `toward`; with `spots`, one more for each, standing by it: made[f"{cid}#cutscene1"]...). The
    shots whose piece is not here are left out, with a warning. -> (the requester's hash, the shots kept [(step index, pos name, at name)])"""
    from . import multi
    steps = game_flags(b, lay, cid, steps, warn)
    if steps and "studio" in steps[0]:      # (a studio cutscene: its own pieces and plan, oot/cutstudio.py)
        from . import cutstudio
        req, plan = cutstudio.place(b, lay, cid, steps[0]["studio"], made, warn, touched, toward, spots)
        b.__dict__.setdefault("cutscenes", []).append({"row": row_name(b, lay.id, cid), "steps": steps, "shots": [], "plan": plan, "change": cid, "set": lay.id})
        return req, plan["shots"]
    n0, shots, links, first, free = len(warn), [], [], None, []
    for i, st in enumerate(steps):
        if "look" not in st: continue
        try:
            th = parse_hash(st["look"], made)
            a = lay.find(th)[1]
        except ChangeError:
            a = None
        if a is None:
            warn.append(W("warning", "cutscene-look", f"Shot {len(shots) + 1}: the object it looks at isn't in this area, so the shot is left out.", change=cid, set=lay.id))
            continue
        if str(a.get("Gyaml")) == "DestinationAnchor":      # (a Focus camera: the camera on it, looking the way it is turned)
            stand, look = focus_shot(a, _first(lay, st.get("acts", []), made))
            free.append(i)
        else:
            piece = multi.camera_piece(b, lay, th, "on", made) or multi.camera_piece(b, lay, th, "off", made)
            stand, look = multi.camera_shot(a, toward, piece[1] if piece else None)
        k = len(shots)
        pos, at = f"MkCutPos{k:02d}", f"MkCutAt{k:02d}"
        for key, p, nm in ((f"{cid}#cutpos{k}", stand, pos), (f"{cid}#cutat{k}", look, at)):
            b._one(lay, {"op": "add", "type": "DestinationAnchor", "translate": p, "rotate": [0.0, 0.0, 0.0], "file": "Static", "name": nm}, key, made, warn, touched)
            links.append({"to": made[key], "name": "Reference"})
        links.append({"to": hexh(th), "name": "Reference"})
        shots.append((i, pos, at))
        if first is None: first = look
    add_requester(b, lay, f"{cid}#cutscene", stand_at(b.game, first, toward), row_name(b, lay.id, cid), links, made, warn, touched,      # (no shot: where what sets it off is)
                  [stand_at(b.game, first, s) for s in spots or ()])
    b.__dict__.setdefault("cutscenes", []).append({"row": row_name(b, lay.id, cid), "steps": steps, "shots": shots, "free": free, "change": cid, "set": lay.id})
    return made[f"{cid}#cutscene"], shots


def own_flag(b, name):
    """the saved Bool in the game's table of a flag of yours: the name a flag Trigger reads (oot/signals.py no_piece_read) and your talks' Set a flag writes (oot/npc.py
    talk_flags "own"), added to the build's flags, said in the readout of a save"""
    from . import savedflags
    f = savedflags.flag_name(savedflags.key(b), "talk", name, 0)
    if savedflags.enabled():      # (as the Cut Studio's flag step: a flag of yours is in the game's table only with the saved flags on)
        if f not in b.saved_flags: b.saved_flags.append(f)
        savedflags.note(b, f, "talk", "talk/" + name, "Flag " + name)
    return f


def game_flags(b, lay, cid, steps, warn):
    """the steps with each flag step's name in the game's table (`gd`): a flag of yours (own_flag), a Bool of the game's as it is. A story flag (BoolExp) or a
    number is refused, said in `warn`, and its step left out"""
    if not any("flag" in st for st in steps or ()): return steps
    from . import npc
    out = []
    for st in steps:
        if "flag" not in st:
            out.append(st)
            continue
        kind = npc.flag_kind(st["flag"], b.game)
        if kind is None: out.append({**st, "gd": own_flag(b, st["flag"])})
        elif kind == "Bool": out.append({**st, "gd": st["flag"]})
        else: warn.append(W("error", "flag-kind", f"The game's {st['flag']} is a {kind}, not a yes-or-no flag a cutscene can set: that step is left out.", change=cid, set=lay.id))
    return out


def place_warp(b, lay, cid, spot, made, warn, touched, toward=None, spots=None):
    """TELEPORT LINK (oot/trigger.py TELEPORT): the `EventRequestActor` whose event puts Link on the Link Spot `spot` (its hash), linked to it, the spot named WARP_NAME
    (the game finds the anchor by its name among the requester's links, as the shots' anchors). It stands at the spot, or by what sets it off (`toward`) when the
    spot is out of its reach from there (`stand_at`); with `spots`, one more for each, standing by it (made[f"{cid}#teleport1"]...). A spot that is not a
    DestinationAnchor in this area: ChangeError. -> the requester's hash"""
    a = lay.find(spot)[1]
    if a is None: raise ChangeError(f"teleport: no Teleport Spot {hexh(spot)} in {lay.id}")
    if str(a.get("Gyaml")) != "DestinationAnchor": raise ChangeError(f"teleport: a {a.get('Gyaml')} is not a Teleport Spot (a DestinationAnchor)")
    a["Name"] = WARP_NAME
    sp = [float(v) for v in a["Translate"]]
    add_requester(b, lay, f"{cid}#teleport", stand_at(b.game, sp, toward), row_name(b, lay.id, cid), [{"to": hexh(spot), "name": "Reference"}], made, warn, touched,
                  [stand_at(b.game, sp, s) for s in spots or ()])
    from . import ground
    t = ground.terrain_of(b.game, lay.name)      # (a set with no terrain scene (Ganon's Castle, the Market, most dungeons): only the pieces are waited for)
    step = {"warp": WARP_NAME, "at": [float(v) for v in a["Translate"]], "terrain": t[0] if t else None}
    b.__dict__.setdefault("cutscenes", []).append({"row": row_name(b, lay.id, cid), "steps": [step], "shots": [], "change": cid, "set": lay.id})
    return made[f"{cid}#teleport"]


# ---------------------------------------------------------------------------------------------------------------- the event file and the rows
_tcache = {}


def _flow(game, name):
    from . import evfl
    key = (game.romfs, name)
    if key not in _tcache: _tcache[key] = evfl.read(game.read(f"Event/EventFlow/{name}.bfevfl.zs")[0])
    return _tcache[key]


def _tpl(what):
    """TEMPLATES[what], or the studio's own (oot/cutstudio.py TEMPLATES)"""
    if what in TEMPLATES: return TEMPLATES[what]
    from . import cutstudio
    return cutstudio.TEMPLATES[what]


def template(game, what):
    """(actor, params) of the game's step TEMPLATES[what] (or the studio's), its params copied"""
    import copy
    from . import evfl
    fl, ev, actor, action = _tpl(what)
    fc = _flow(game, fl).flowchart
    for e in fc.events:
        if e.type != evfl.ACTION or (ev and e.name != ev): continue
        a = fc.actors[e.actor]
        if a.name == actor and a.actions[e.action] == action: return actor, copy.deepcopy(e.params)
    raise ValueError(f"the game's {fl} has no {actor}.{action} {ev or ''}")


def flow_file(game, b, cutscenes):
    """the event file of the build's cutscenes: one entry per cutscene, named as its row. -> EventFlowFile"""
    import copy
    from . import evfl
    src = _flow(game, ACTORS_FROM)
    fc = evfl.Flowchart(flow_name(b))
    have = {a.name: a for a in src.flowchart.actors}

    def act(what, **set_):
        actor, params = template(game, what)
        action = _tpl(what)[3]
        i = next((k for k, a in enumerate(fc.actors) if a.name == actor), None)
        if i is None:
            base = have.get(actor) or next((x for x in _flow(game, _tpl(what)[0]).flowchart.actors if x.name == actor), None)
            a = copy.deepcopy(base) if base else evfl.Actor(actor, params=evfl._actor_params())
            a.actions, a.queries, a.entry_point = [], [], evfl.NONE
            fc.actors.append(a)
            i = len(fc.actors) - 1
        a = fc.actors[i]
        if action not in a.actions: a.actions.append(action)
        if params is not None: params.update(set_)
        return evfl.Event("", evfl.ACTION, actor=i, action=a.actions.index(action), params=params)

    for cs in cutscenes:
        if cs.get("tp") is not None:      # (a door's TP Channel: its opening event, oot/tpdoor.py)
            from . import tpdoor
            evfl.add_entry_point(fc, cs["row"], tpdoor.entry(game, fc, act, cs))
            continue
        if cs.get("plan") is not None:      # (a studio cutscene: lanes side by side, oot/cutstudio.py)
            from . import cutstudio
            evfl.add_entry_point(fc, cs["row"], cutstudio.entry(game, fc, act, cs, fc.name))
            continue
        chain = [act("start")]
        shots = {i: (pos, at) for i, pos, at in cs["shots"]}
        for i, st in enumerate(cs["steps"]):
            if "look" in st:
                if i not in shots: continue
                pos, at = shots[i]
                free = {"CameraCollisionMode": FREE_COLLISION} if i in cs.get("free", ()) else {}
                chain.append(act("shot", Actor1ActorName="DestinationAnchor", Actor1InstanceName=pos, Actor2ActorName="DestinationAnchor", Actor2InstanceName=at,
                                 MoveTime=frames(st["move"]), **free))
                if frames(st["hold"]): chain.append(act("wait", Frames=frames(st["hold"])))
            elif "wait" in st: chain.append(act("wait", Frames=frames(st["wait"])))
            elif "sound" in st:
                how = SOUNDS[st["sound"]][1]
                chain.append(act("riddle", BgmReadRiddleType=how[1]) if how[0] == "riddle" else act("bgm", BGMName=how[1]))
            elif "music" in st: chain.append(act(st["music"]))
            elif "warp" in st:      # (TELEPORT LINK: the game's steps, its settings kept, the anchor's name ours; the loading waits while the screen is black)
                chain += [act("fadeout"), act("warp", ActorName="DestinationAnchor", InstanceName=st["warp"])]
                if st.get("terrain") and st.get("at"):      # (the game runs these beside the warp and joins; one after the other ends at the same place)
                    chain += [act("terrain_center", SceneName=st["terrain"], Position=evfl.FloatArray(float(v) for v in st["at"])), act("terrain_wait")]
                chain += [act("load_wait"), act("black"), act("fadein")]
            elif any(k in st for k in ACT_KEYS): chain.append(act_event(act, st))
        chain.append(act("done"))
        first = len(fc.events)
        for k, e in enumerate(chain):
            e.name = f"MkCut{first + k}"
            e.next = first + k + 1 if k + 1 < len(chain) else evfl.NONE
            fc.events.append(e)
        evfl.add_entry_point(fc, cs["row"], first)
    return evfl.EventFlowFile(fc.name, [fc])


def bgm_names(steps):
    out = []
    for st in steps:
        for x in (st["studio"]["sound"] if "studio" in st else [st]):      # (a studio cutscene: its Sound lane)
            if "sound" in x and SOUNDS[x["sound"]][2] not in out: out.append(SOUNDS[x["sound"]][2])
    return out


TABLES = ("EventSetting", "GameAnalyzedEventInfo")


def rows(game, table, b_flow, cutscenes, base_rows=None):
    """the rows of `table` for the cutscenes: camerarow.py's row (the game's camera moment with the world running) copied, its event this file's entry"""
    from . import camerarow, npc_pack
    base = camerarow.row(game, table, base_rows)
    out = []
    for cs in cutscenes:
        if cs.get("tp") is not None:      # (a door's TP Channel: the door's own row copied, its event this file's entry: oot/tpdoor.py)
            from . import tpdoor
            out.append(tpdoor.row(game, table, cs, b_flow))
            continue
        if cs["steps"] and "studio" in cs["steps"][0]:      # (a studio cutscene: its world paused or running, the flows it calls: oot/cutstudio.py row)
            from . import cutstudio
            out.append(cutstudio.row(game, table, cs, b_flow, base_rows))
            continue
        if table == "EventSetting":
            out.append(npc_pack._copy(base, cs["row"], FlowchartFileName=f"Work/Event/EventFlow/{b_flow}.evfc", EntryPointName=cs["row"]))
        else:
            out.append(npc_pack._copy(base, cs["row"], BgmNameList=bgm_names(cs["steps"]) or list(base.get("BgmNameList") or [])))
    return out


def add_rows(game, table, data, b_flow, cutscenes):
    """a table's decompressed bytes with the cutscenes' rows added when missing"""
    from . import byml, npc_pack
    v, cur, be = byml.read(data)
    have = {r.get("__RowId") for r in cur}
    new = [r for r in rows(game, table, b_flow, cutscenes) if r["__RowId"] not in have]
    if not new: return data
    return byml.write(npc_pack.insert_rows(cur, new), v, be)


def files(game, b, wanted=None):
    """[{path, data (decompressed), dict_id, original_size}]: the event file and both tables with the rows, on top of what `wanted` already has for them"""
    from . import evfl, npc_pack
    cs = getattr(b, "cutscenes", None) or []
    if not cs: return []
    name = flow_name(b)
    data = evfl.write(flow_file(game, b, cs))
    out = [{"path": f"Event/EventFlow/{name}.bfevfl.zs", "data": data, "dict_id": _flow_dict(game), "original_size": None}]
    for t in TABLES:
        _, info = npc_pack.read_table(game, t)
        rel = info["path"]
        have = (wanted or {}).get(rel)
        tdata = have[0] if have else game.read(rel)[0]
        out.append({"path": rel, "data": add_rows(game, t, tdata, name, cs), "dict_id": info["dictId"], "original_size": info["size"]})
    from . import cutstudio
    out += cutstudio.clip_files(game, b)      # (the studio's Fly paths: a camera clip per row, with the game file whose size-table entry it follows)
    return out


def _flow_dict(game):
    return game.read(f"Event/EventFlow/{ACTORS_FROM}.bfevfl.zs")[1]


def report(b):
    """what the build report keeps: enough to write the rows again (oot/project.py, after the characters' writer rewrote the tables)"""
    cs = getattr(b, "cutscenes", None) or []
    return {"flow": flow_name(b), "rows": [c["row"] for c in cs], "list": [{"row": c["row"], "steps": c["steps"], "shots": [list(x) for x in c["shots"]]} for c in cs]} if cs else None

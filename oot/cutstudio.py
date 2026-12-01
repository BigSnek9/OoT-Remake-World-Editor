"""THE CUTSCENE STUDIO: a cutscene of your own made on a track strip, lanes side by side (a design decision, 2026-11-23: a whole cutscene
studio in a simple, contained form, using the 3D view too; the plan:
shots set from the 3D view as a Cut or a Glide, lanes for Words, Link, People, Sound and Screen, an ending, started by a wire, a box, a talk's end or the
first visit).

How the game does it, from its files and program (tasks/atlas/cutscenes.md; tags as there):
  - A scripted scene is an event flowchart started by an EventSetting row. Its branches run side by side with a FORK whose branches each end (next NONE)
    and a JOIN that goes on when all have [files: Dm_Kokiri_0045, the door out of Link's house: 13 branches].
  - Its camera: EventTriggerCameraSavePoint first (saves the player camera), shots with EventMoveToTargetPosCamera, then one of three hand-backs:
    EventMoveCameraToSavePoint (glide back over MoveFrame), EventTriggerSendKeepStateMessageToPlayerCamera (the player camera keeps the last view for
    KeepManualModeFrame, then blends) or EventTriggerSendReserveCameraResetMessageToPlayerCamera (snap behind Link) [program + files].
  - A move's progress x(t) = 3(1-t)^2 t SA + 3(1-t) t^2 ER + t^3 (SA StartAccelerateRate, ER EndRecelerateRate); IsLinearMove a steady speed;
    MoveTotargetPosType 0 orbits round the look point, 1 goes in a straight line; FovySetType 0 with TargetFovy is the field of view in degrees [program + files].
  - 60 frames a second (oot/cutscene.py FPS) [program + files].
  - A speaker or a person who acts is an actor of the flow, (type, sub_name), the sub_name the placement's layout Name (DodongoCavern_FocusOnGimmick names
    Lizalfos_A..D, placed with those Names) [files]. Navi is the flow's Npc_Navi, ExceptionalBindType 3 [files].
  - Scenes with talking and camera moves mostly use the row list FlowchartEvent (40 rows; NPCTalkNoPause 27), which pauses every actor that is not in the
    event; NoPauseEvent keeps the world running [files, survey 2026-11-23].

THE DOCUMENT: the Logic's own trigger change (oot/trigger.py), so its When is the start (a wire, a box, Link entering the area, a talk's end) and its
repeat / also / join stay as they are:
    {"op": "trigger", "when": {...}, "then": {"kind": "cutscene", "studio": STUDIO}}
    STUDIO = {
      "name": str,                                   the editor's own label
      "world": "pause" | "run",                      FlowchartEvent (the game's scenes) or NoPauseEvent; default pause
      "shots": [{"pos": [x,y,z], "at": [x,y,z],      the camera stands at pos and looks at at (two DestinationAnchors)
                 "fov": deg, "move": "cut" | "glide", "time": s, "ease": "smooth" | "steady" | "speedup",
                 "way": "around" | "straight", "hold": s}
              | {"move": "fly", "path": [[t, x,y,z, ax,ay,az, fov], ...], "hold": s}],   a Fly path: a camera clip of the level's own (below)
      "words":  [{"at": s, "who": "navi" | <character id>, "text": markup}],       one message box each
      "link":   [{"at": s, "walk": [x,y,z], "speed": n} | {"at": s, "anim": LINK_ANIMS}],
      "people": [{"at": s, "who": <character id>, "anim": an AS name of its base} | {"at": s, "who": <character id>, "give": an item}],
      "sound":  [{"at": s, "sound": cutscene.SOUNDS} | {"at": s, "music": cutscene.MUSIC}],
      "screen": [{"at": s, "fade": "out" | "in"} | {"at": s, "place": a Location name} | {"at": s, "flag": name, "value": bool}],
      "end":    {"how": "glide" | "keep" | "reset", "time": s},
    }
The camera lane runs its shots one after the other (a shot's move, then its hold). In each other lane, a step starts `at` seconds from the start, or when the
step before it in the same lane is over if that is later (words wait for the player's button; a walk until Link is there; a fade until it is done). The lanes
are joined: the ending comes when the last lane is over.
A FLY PATH is the 3D view's flight recorded in the editor: keys `t` seconds from the shot's start, where the camera stood, the point it looked at, its fov. It
is built as the game's own recorded clips are (oot/camclip.py): CameraAnimation/<row>.camera.bfres, one scene C<shot>-0 per Fly path, its camera in aim mode
with the game's cubic between keys, played by EventMoveCameraAnimationInstructionsForFlowchart (Dm_Goron_0045 Event12: RootType 3, IsIgnoreRootRot) on a
Dm_Locator the event makes at the first point (IsWorld, Position: Dm_Kokiri_0045's "Door", which joins the event with EventTriggerParticipateEvent), the
row's ExtraResources.CameraAnimation naming the file [files]. NOT SEEN IN THE GAME: no studio cutscene has been played yet (cards CS2.. in tasks/PLAY_EASY.md)."""
import hashlib
import math
import re

from .build import ChangeError, W

KEY = "studio"
WORLDS = ("pause", "run")
MOVES = ("cut", "glide", "fly")
MAX_KEYS = 600      # (a Fly path's keys: 30 s at 20 a second)
EASES = {      # (StartAccelerateRate, EndRecelerateRate, IsLinearMove): the game's own cubic, [program] node 0x296ac20
    "smooth": (0.0, 1.0, False),      # 3t^2 - 2t^3: eases in and out, the game's own glides back (EventMoveCameraToSavePoint)
    "steady": (0.0, 0.0, True),       # IsLinearMove: the same speed all the way
    "speedup": (0.0, 0.0, False),     # t^3: the game's default (SA 0, ER 0): starts at rest, arrives at speed
}
WAYS = {"around": 0, "straight": 1}      # MoveTotargetPosType: 0 orbits the look point (1,555 game uses), 1 a straight line (525)
ENDS = ("glide", "keep", "reset")
LANES = ("words", "link", "people", "sound", "screen")
LIMITS = {"time": (0.0, 30.0, 1.5), "hold": (0.0, 60.0, 1.0), "at": (0.0, 600.0, 0.0), "fov": (10.0, 120.0, 50.0), "end": (0.0, 10.0, 1.0),
          "speed": (0.2, 3.0, 1.0), "face": (-180.0, 180.0, 0.0), "rumble": (0.1, 10.0, 2.0)}      # (seconds, degrees, MoveSpeed: least, most, the default)
MAX_SHOTS, MAX_LANE, NAME_MAX, TEXT_MAX = 24, 32, 40, 400
FAR = 100000.0      # (a coordinate further than this is a typing slip)
# Link's animations: the ASCommands the game's flows play on Player_Event most (EventPlayerPlayASForFlowchart, 1,493 uses; experiments/cutscenes/timelines/
# actions_flow.txt). Only these: an AS command the player does not have is not known to be safe
LINK_ANIMS = ("EvtWait", "EvtTalk", "EvtTalkYes", "EvtTalkNo", "EvtTalkWonder", "EvtCaution", "EvtTalkingL", "EvtTalkingS", "LockOnWait", "EvtSurprise",
              "DemoWaitHalf", "EvtLookAround", "EvtNotice", "EvtLookAroundAttention", "DemoGet_Smile", "EvtGet", "EvtTalkHandOver", "EvtShowItemSuccess")
# A CAMERA SHAKE (EventCamera.EventTriggerRequestCameraShake, 100 game uses): four strengths, each one game event's settings copied whole (Pattern, Power,
# LoopEndCount, ApplyType; IsRumbleController false in all four: the pad's rumble is its own step). What Pattern and ApplyType mean: [unknown]; the four are the
# game's commonest sets without the pad (experiments/cutscenes/timelines/actions_flow.txt, the event files read 2026-11-23)
SHAKES = {"small": ("Small", ("Defeat_Ganon", "Event542")),                       # (Pattern 1, Power 0.1)
          "medium": ("Medium", ("Dm_DodongoCave_0010.110", "Event6")),            # (Pattern 2, Power 0.4)
          "big": ("Big", ("Dm_DeathMtTrail_0010", "Event0")),                     # (Pattern 1, Power 1)
          "huge": ("Huge", ("Dm_InsideGanonCastle_0035", "Event23"))}             # (Pattern 2, Power 3, ApplyType 1)
# THE PAD RUMBLES (GameSystemActor.EventTriggerControllerRumble, 344 game uses): the game's own RumbleCall names, the commonest. A one-off bump has Length 0 in
# every game use; a long shake (GataGata, GoroGoro) is given its Length in seconds (the game's: 1.5 to 8) [files]
RUMBLES = {"light": ("Light", "Demo_Small", False), "tap": ("Tap", "Demo_Middle_Piton", False), "thud": ("Thud", "Demo_Middle_Don", False),
           "boom": ("Boom", "Demo_Middle_Dohoon", False), "big": ("Big thud", "Demo_Large_Don", False), "big_boom": ("Big boom", "Demo_Large_Dohoon", False),
           "rattle": ("Rattle", "Demo_Middle_GataGata", True), "quake": ("Quake", "Demo_Middle_GoroGoro", True)}
NAVI = "navi"
LOCATION = "Work/Location/%s.game__location__Location.gyml"
LOCATIONS = "RSDB/Location.Product.111.rstbl.byml.zs"
WORLD_LIST = {"pause": "Work/Event/EventSetting/EventSettingComponentList/FlowchartEvent.engine__event__EventSettingComponentList.gyml",
              "run": "Work/Event/EventSetting/EventSettingComponentList/NoPauseEvent.engine__event__EventSettingComponentList.gyml"}
# the game's own steps whose settings are copied (flow, event, actor, action), read 2026-11-23 (experiments/cutscenes; tasks/atlas/cutscenes.md)
TEMPLATES = {
    "s_save": ("AppearPierre_ByScarecrowSong", "Event69", "EventCamera", "EventTriggerCameraSavePoint"),             # (231 uses, every one with no settings)
    "s_back": ("Enemy_Dictionary_Common", "Event23", "EventCamera", "EventMoveCameraToSavePoint"),                   # (MoveFrame 30; ours from end.time)
    "s_keep": ("Common_Camera_Pln", "Event24", "EventCamera", "EventTriggerSendKeepStateMessageToPlayerCamera"),     # (KeepManualModeFrame 120, 134 of 230 uses)
    "s_reset": ("AppearPierre_ByScarecrowSong", "Event101", "EventCamera", "EventTriggerSendReserveCameraResetMessageToPlayerCamera"),      # (190 of 274)
    "s_talk": ("Dm_InsideGanonCastle_0005", "Event10", "Npc_Navi", "EventTalk"),
    "s_walk": ("GerudoTrainingGround_Gimmick", "Event346", "Player_Event", "EventPlayerMoveToAnchor"),
    "s_link": ("DoorOfTime", "Event154", "Player_Event", "EventPlayerPlayASForFlowchart"),
    "s_anim": ("Animal_Dog", "Event17", "Npc_EventStarter", "EventPlayAS"),
    "s_place": ("Dm_Kokiri_0045", "Event7", "UISystemActor", "EventTriggerOpenLocationUI"),
    "s_flag": ("Dm_Kokiri_0045", "Event67", "GameDataActor", "EventTriggerSetGameDataBool"),
    "s_fly": ("Dm_Goron_0045", "Event12", "EventCamera", "EventMoveCameraAnimationInstructionsForFlowchart"),      # (RootType 3 on Dm_Locator, IsIgnoreRootRot)
    "s_join": ("Dm_Kokiri_0045", "Event51", "Dm_Locator", "EventTriggerParticipateEvent"),
    # (Link turns to face a point: a DestinationAnchor among the requester's links, Target 5, as 200 of the game's 465 uses; this one turns at once (SlowTurn false,
    # 336 of 465), Navi stays put (IsDoNavi false), and waits until turned)
    "s_turn": ("BottomOfTheWell_Gimmick", "Event98", "Player_Event", "EventPlayerTurnAndLook"),
    "s_rumble": ("Dm_DeathMtCrater_0000", "Event25", "GameSystemActor", "EventTriggerControllerRumble"),
    **{"s_shake_" + k: (fl, ev, "EventCamera", "EventTriggerRequestCameraShake") for k, (_, (fl, ev)) in SHAKES.items()},      # (the "Door" locator, world placed, joins the event)
}
FLY_LIKE = "CameraAnimation/Dm_Gerudo_0010.camera.bfres"      # (the game's smallest one-scene clip: its size-table entry raised by what ours is bigger gives
                                                              #  the game's own rule for a one-scene clip, round32 + 5168: oot/sizerows.py hints)


# ---------------------------------------------------------------------------------------------------------------- the document
def _num(v, k, where, lo=None, hi=None):
    lo_, hi_, d = LIMITS[k]
    lo, hi = lo_ if lo is None else lo, hi_ if hi is None else hi
    if v is None: return d
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ChangeError(f"cutscene studio: {where}: {k} is {lo:g} to {hi:g}")
    return round(float(v), 3)


def _point(v, where, k):
    if not isinstance(v, (list, tuple)) or len(v) != 3 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or abs(x) > FAR for x in v):
        raise ChangeError(f"cutscene studio: {where}: {k} is a point [x, y, z]")
    return [round(float(x), 3) for x in v]


def _fly(sh, where):
    """a Fly path checked: 2 to MAX_KEYS keys [t, x,y,z, ax,ay,az, fov], t from 0 rising by at least a frame, at most 30 s; pos, at and fov are its first key's"""
    path = sh.get("path")
    if not isinstance(path, list) or not 2 <= len(path) <= MAX_KEYS:
        raise ChangeError(f"cutscene studio: {where}: a Fly path has 2 to {MAX_KEYS} points")
    keys, last = [], None
    for j, k in enumerate(path):
        if not isinstance(k, (list, tuple)) or len(k) != 8 or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in k):
            raise ChangeError(f"cutscene studio: {where}: Fly path point {j + 1} is [t, x, y, z, look x, y, z, fov]")
        t = round(float(k[0]), 3)
        if (j == 0 and t != 0) or (last is not None and t < last + 1 / FPS - 1e-6) or t > LIMITS["time"][1]:
            raise ChangeError(f"cutscene studio: {where}: a Fly path's times start at 0 and rise, at most {LIMITS['time'][1]:g} s")
        pos, at = _point(k[1:4], where, "a Fly path point"), _point(k[4:7], where, "a Fly path point")
        if pos == at: raise ChangeError(f"cutscene studio: {where}: the camera can't look at where it stands")
        keys.append([t] + pos + at + [_num(k[7], "fov", where)])
        last = t
    return {"pos": keys[0][1:4], "at": keys[0][4:7], "fov": keys[0][7], "move": "fly", "path": keys, "time": keys[-1][0], "hold": _num(sh.get("hold"), "hold", where)}


FPS = 60


def _who(v, where, navi=True):
    if navi and v == NAVI: return NAVI
    if not isinstance(v, str) or not v.strip() or len(v) > 64: raise ChangeError(f"cutscene studio: {where}: who is {'navi or ' if navi else ''}one of your people (its id)")
    return v


def normalize(s):
    """then.studio checked and filled in -> the studio dict, or ChangeError"""
    from . import cutscene, msbt
    if not isinstance(s, dict): raise ChangeError("cutscene studio: studio is an object")
    out = {"name": str(s.get("name") or "Cutscene")[:NAME_MAX]}
    w = s.get("world", "pause")
    if w not in WORLDS: raise ChangeError("cutscene studio: world is pause or run")
    out["world"] = w
    shots = s.get("shots", [])
    if not isinstance(shots, list) or len(shots) > MAX_SHOTS: raise ChangeError(f"cutscene studio: shots is a list of at most {MAX_SHOTS}")
    out["shots"] = []
    for i, sh in enumerate(shots):
        where = f"shot {i + 1}"
        if not isinstance(sh, dict): raise ChangeError(f"cutscene studio: {where} is not a shot")
        mv = sh.get("move", "glide" if i else "cut")
        if mv not in MOVES: raise ChangeError(f"cutscene studio: {where}: move is cut, glide or fly")
        if mv == "fly":
            out["shots"].append(_fly(sh, where))
            continue
        one = {"pos": _point(sh.get("pos"), where, "pos"), "at": _point(sh.get("at"), where, "at"), "fov": _num(sh.get("fov"), "fov", where), "move": mv,
               "hold": _num(sh.get("hold"), "hold", where)}
        if one["pos"] == one["at"]: raise ChangeError(f"cutscene studio: {where}: the camera can't look at where it stands")
        if mv == "glide":
            one["time"] = _num(sh.get("time"), "time", where, lo=0.05)
            e, wy = sh.get("ease", "smooth"), sh.get("way", "straight")
            if e not in EASES: raise ChangeError(f"cutscene studio: {where}: ease is {', '.join(EASES)}")
            if wy not in WAYS: raise ChangeError(f"cutscene studio: {where}: way is around or straight")
            one["ease"], one["way"] = e, wy
        out["shots"].append(one)
    for lane in LANES:
        L = s.get(lane, [])
        if not isinstance(L, list) or len(L) > MAX_LANE: raise ChangeError(f"cutscene studio: {lane} is a list of at most {MAX_LANE}")
        got = []
        for i, st in enumerate(L):
            where = f"{lane} {i + 1}"
            if not isinstance(st, dict): raise ChangeError(f"cutscene studio: {where} is not a step")
            one = {"at": _num(st.get("at"), "at", where)}
            if lane == "words":
                t = st.get("text")
                if not isinstance(t, str) or not t.strip() or len(t) > TEXT_MAX: raise ChangeError(f"cutscene studio: {where}: text is words, at most {TEXT_MAX} characters")
                try: msbt.from_markup(t)
                except ValueError as e: raise ChangeError(f"cutscene studio: {where}: {e}")
                one.update(who=_who(st.get("who", NAVI), where), text=t)
            elif lane == "link":
                if "walk" in st: one.update(walk=_point(st["walk"], where, "walk"), speed=_num(st.get("speed"), "speed", where))
                elif "turn" in st:
                    if not isinstance(st.get("slow", False), bool): raise ChangeError(f"cutscene studio: {where}: slow is true or false")
                    one.update(turn=_point(st["turn"], where, "turn"), slow=st.get("slow", False))
                elif "put" in st: one.update(put=_point(st["put"], where, "put"), face=_num(st.get("face"), "face", where))
                elif "anim" in st:
                    if st["anim"] not in LINK_ANIMS: raise ChangeError(f"cutscene studio: {where}: anim is one of Link's ({', '.join(LINK_ANIMS)})")
                    one["anim"] = st["anim"]
                else: raise ChangeError(f"cutscene studio: {where}: Link walks, turns, is put somewhere or plays an animation")
            elif lane == "people":
                one["who"] = _who(st.get("who"), where, navi=False)
                if isinstance(st.get("anim"), str) and st["anim"].strip() and len(st["anim"]) <= 64: one["anim"] = st["anim"]
                elif isinstance(st.get("give"), str) and st["give"].strip() and len(st["give"]) <= 64: one["give"] = st["give"]
                else: raise ChangeError(f"cutscene studio: {where}: a person plays an animation or gives an item")
            elif lane == "sound":
                if st.get("sound") in cutscene.SOUNDS: one["sound"] = st["sound"]
                elif st.get("music") in cutscene.MUSIC: one["music"] = st["music"]
                else: raise ChangeError(f"cutscene studio: {where}: sound is one of {', '.join(cutscene.SOUNDS)}, or music one of {', '.join(cutscene.MUSIC)}")
            else:      # screen
                if st.get("fade") in ("out", "in"): one["fade"] = st["fade"]
                elif isinstance(st.get("place"), str) and re.fullmatch(r"[A-Za-z0-9_]{1,64}", st["place"]): one["place"] = st["place"]
                elif isinstance(st.get("flag"), str) and re.fullmatch(r"[A-Za-z0-9_.\-]{1,96}", st["flag"]):
                    v = st.get("value", True)
                    if not isinstance(v, bool): raise ChangeError(f"cutscene studio: {where}: value is true or false")
                    one.update(flag=st["flag"], value=v)
                elif "shake" in st:
                    if st["shake"] not in SHAKES: raise ChangeError(f"cutscene studio: {where}: shake is {', '.join(SHAKES)}")
                    one["shake"] = st["shake"]
                elif "rumble" in st:
                    if st["rumble"] not in RUMBLES: raise ChangeError(f"cutscene studio: {where}: rumble is {', '.join(RUMBLES)}")
                    one["rumble"] = st["rumble"]
                    if RUMBLES[st["rumble"]][2]: one["length"] = _num(st.get("length"), "rumble", where)
                else: raise ChangeError(f"cutscene studio: {where}: the screen fades out or in, shows a place's name, sets a flag, shakes or rumbles the pad")
            got.append(one)
        got.sort(key=lambda x: x["at"])      # (a lane in time order; the same time keeps its order)
        out[lane] = got
    fades = [st["fade"] for st in out["screen"] if "fade" in st]
    if fades and fades[-1] == "out": raise ChangeError("cutscene studio: the screen is still black at the end: add a Fade in after the last Fade out")
    if not out["shots"] and not any(out[l] for l in LANES): raise ChangeError("cutscene studio: an empty cutscene: add a shot or a step")
    e = s.get("end") or {}
    if not isinstance(e, dict) or e.get("how", "glide") not in ENDS: raise ChangeError("cutscene studio: end.how is glide, keep or reset")
    out["end"] = {"how": e.get("how", "glide"), **({"time": _num(e.get("time"), "end", "the ending")} if e.get("how", "glide") == "glide" else {})}
    return out


def frames(sec):
    from . import cutscene
    return cutscene.frames(sec)


def camera_frames(s):
    """the camera lane's length in frames: each shot's move then its hold"""
    return sum(frames(sh.get("time", 0)) + frames(sh["hold"]) for sh in s["shots"])


def speaker_name(cid):
    """the layout Name a person of yours gets when a cutscene names it (the flow's actor sub_name binds it, as Dodongo's Lizalfos_A..D)"""
    return "MkWho_" + hashlib.sha1(str(cid).encode("utf8")).hexdigest()[:10]


def speakers(doc):
    """the ids of your people some studio cutscene of `doc` makes talk or act (oot/npc.py build names their placements speaker_name)"""
    out = set()
    for c in (doc or {}).get("changes") or []:
        s = ((c or {}).get("then") or {}).get(KEY) if isinstance(c, dict) and isinstance(c.get("then"), dict) else None
        if not isinstance(s, dict): continue
        for lane in ("words", "people"):
            for st in s.get(lane) or []:
                if isinstance(st, dict) and isinstance(st.get("who"), str) and st["who"] != NAVI: out.add(st["who"])
    return out


# ---------------------------------------------------------------------------------------------------------------- the pieces in the area
def _character(b, cid):
    for ch in getattr(b, "characters", None) or []:
        if isinstance(ch, dict) and str(ch.get("id")) == str(cid): return ch
    return None


def _char_type(b, ch):
    from . import npc
    return npc.names({"name": getattr(b, "mod_name", "")}, ch)["type"]


def _locations(game):
    from . import byml
    key = ("loc", game.romfs)
    if key not in _cache:
        rows = byml.read(game.read(LOCATIONS)[0])[1]
        _cache[key] = {str(r["__RowId"]).split("/")[-1].split(".")[0] for r in rows}
    return _cache[key]


_cache = {}


def _set_of(b, ch):
    try: return "/".join(b.set_id(ch.get("set"))[:2])
    except (ChangeError, TypeError, ValueError): return None


def own_flag(b, name):
    """the table name of a flag of your own typed in a Screen step: the same name your people's talks give it (oot/npc.py talk_flags), so a talk can ask it"""
    from . import savedflags
    return savedflags.flag_name(savedflags.key(b), "talk", name, 0)


def place(b, lay, cid, s, made, warn, touched, toward=None, spots=None):
    """the studio cutscene's pieces in the area: two DestinationAnchors per shot, one per walk of Link's, and the EventRequestActor that plays it, linked to
    them. Steps that can't be built here (a person not in this area, an animation the person does not have, an unknown place or item) are left out with a
    warning. -> (the requester's hash, the plan the event file is built from)"""
    from . import cutscene, npc
    from .build import hexh
    from . import savedflags
    links, plan = [], {"shots": [], "lanes": {l: [] for l in LANES}}
    first = None

    def anchor(key, p, nm):
        b._one(lay, {"op": "add", "type": "DestinationAnchor", "translate": p, "rotate": [0.0, 0.0, 0.0], "file": "Static", "name": nm}, key, made, warn, touched)
        links.append({"to": made[key], "name": "Reference"})

    row_ = cutscene.row_name(b, lay.id, cid)
    for k, sh in enumerate(s["shots"]):
        if sh["move"] == "fly":      # (a recorded clip: no anchors; its points relative to the locator the event makes at the first Fly path's start)
            if "root" not in plan: plan["root"] = ("MkFly_" + row_[8:], list(sh["path"][0][1:4]))
            o = plan["root"][1]
            scene = f"C{k + 1:02d}-0"
            keys = [(k_[0] * FPS, tuple(k_[1 + i] - o[i] for i in range(3)), tuple(k_[4 + i] - o[i] for i in range(3)), k_[7]) for k_ in sh["path"]]
            b.__dict__.setdefault("cut_clips", {}).setdefault(row_, []).append((scene, keys))
            plan["shots"].append((k, "fly", scene))
            if first is None: first = sh["at"]
            continue
        pos, at = f"MkCutPos{k:02d}", f"MkCutAt{k:02d}"
        anchor(f"{cid}#cutpos{k}", sh["pos"], pos)
        anchor(f"{cid}#cutat{k}", sh["at"], at)
        plan["shots"].append((k, pos, at))
        if first is None: first = sh["at"]
    for i, st in enumerate(s["link"]):
        if "walk" in st:
            nm = f"MkCutWalk{i:02d}"
            anchor(f"{cid}#cutwalk{i}", st["walk"], nm)
            plan["lanes"]["link"].append(dict(st, anchor=nm))
        elif "turn" in st:
            nm = f"MkCutTurn{i:02d}"
            anchor(f"{cid}#cutturn{i}", st["turn"], nm)
            plan["lanes"]["link"].append(dict(st, anchor=nm))
        elif "put" in st:      # (TELEPORT LINK's own warp: Link takes the spot's turn, its +Z his facing as the editor's Link Spot arrow; the ground loads first)
            nm = f"MkCutPut{i:02d}"
            b._one(lay, {"op": "add", "type": "DestinationAnchor", "translate": st["put"], "rotate": [0.0, math.radians(st["face"]), 0.0], "file": "Static", "name": nm},
                   f"{cid}#cutput{i}", made, warn, touched)
            links.append({"to": made[f"{cid}#cutput{i}"], "name": "Reference"})
            from . import ground
            t = ground.terrain_of(b.game, lay.name)
            plan["lanes"]["link"].append(dict(st, anchor=nm, terrain=t[0] if t else None))
        else: plan["lanes"]["link"].append(st)
    who = {}      # character id -> (type, Name) or None when it can't act here

    def person(c, where):
        if c in who: return who[c]
        ch = _character(b, c)
        if ch is None:
            warn.append(W("warning", "cutscene-who", f"{where}: no person of yours is called {c!r}, so the step is left out.", change=cid, set=lay.id))
            who[c] = None
        elif _set_of(b, ch) != lay.id:
            warn.append(W("warning", "cutscene-who", f"{where}: {c} stands in another area, so the step is left out (a person acts only in a cutscene of its own area).", change=cid, set=lay.id))
            who[c] = None
        else: who[c] = (_char_type(b, ch), speaker_name(c), ch)
        return who[c]

    for i, st in enumerate(s["words"]):
        if st["who"] == NAVI: plan["lanes"]["words"].append(dict(st, actor=("Npc_Navi", "")))
        else:
            p = person(st["who"], f"Words {i + 1}")
            if p: plan["lanes"]["words"].append(dict(st, actor=p[:2]))
    for i, st in enumerate(s["people"]):
        p = person(st["who"], f"People {i + 1}")
        if not p: continue
        if "anim" in st:
            an = npc.animations(str(p[2].get("base") or ""), b.game)      # (the base's animation graph: a command it can't play, "no" or null, is not offered)
            ok = {c["command"] for c in (an or {}).get("commands", []) if c.get("usable") in ("yes", "partly")}
            if st["anim"] not in ok:
                warn.append(W("warning", "cutscene-anim", f"People {i + 1}: {st['who']} has no animation {st['anim']!r}, so the step is left out.", change=cid, set=lay.id))
                continue
        if "give" in st and st["give"] not in npc.givable(b.game):
            warn.append(W("warning", "cutscene-give", f"People {i + 1}: {st['give']!r} is not an item a person can hand over, so the step is left out.", change=cid, set=lay.id))
            continue
        plan["lanes"]["people"].append(dict(st, actor=p[:2]))
    plan["lanes"]["sound"] = list(s["sound"])
    for i, st in enumerate(s["screen"]):
        if "place" in st and st["place"] not in _locations(b.game):
            warn.append(W("warning", "cutscene-place", f"Screen {i + 1}: the game has no place name {st['place']!r}, so the step is left out.", change=cid, set=lay.id))
            continue
        if "flag" in st:
            kind = npc.flag_kind(st["flag"], b.game)
            if kind not in (None, "Bool"):
                warn.append(W("warning", "cutscene-flag", f"Screen {i + 1}: {st['flag']} is a {kind} flag of the game; a cutscene sets only on/off (Bool) flags, so the step is left out.", change=cid, set=lay.id))
                continue
            name = st["flag"] if kind == "Bool" else own_flag(b, st["flag"])
            if kind is None and savedflags.enabled():
                sf = b.__dict__.setdefault("saved_flags", [])
                if name not in sf: sf.append(name)
                savedflags.note(b, name, "talk", "talk/" + st["flag"], "Talk flag %s" % st["flag"])
            plan["lanes"]["screen"].append(dict(st, name=name))
            continue
        plan["lanes"]["screen"].append(st)
    for c, p in who.items():      # (the person's placement gets the Name the flow's actor binds to: oot/npc.py build)
        if p: b.__dict__.setdefault("cut_speakers", {})[c] = p[1]
    row = cutscene.row_name(b, lay.id, cid)
    cutscene.add_requester(b, lay, f"{cid}#cutscene", cutscene.stand_at(b.game, first, toward), row, links, made, warn, touched,      # (where Link will be when it should ask:
                           [cutscene.stand_at(b.game, first, s) for s in spots or ()])      # oot/cutscene.py stand_at; one more by each of `spots`, Link entering by another way)
    msgs = b.__dict__.setdefault("cut_messages", {})
    for k, st in enumerate(plan["lanes"]["words"]):
        st["label"] = f"{row}_{k:02d}"
        msgs[st["label"]] = st["text"]
    return made[f"{cid}#cutscene"], plan


# ---------------------------------------------------------------------------------------------------------------- the event
def _on(fc, name, sub, action, params, like=None):
    """an ACTION event of actor (name, sub) doing `action`; the actor added when missing (its settings copied from `like`, else the game's plain ones)"""
    import copy
    from . import evfl
    i = next((k for k, a in enumerate(fc.actors) if a.name == name and a.sub_name == sub), None)
    if i is None:
        a = copy.deepcopy(like) if like is not None else evfl.Actor(name, sub_name=sub, params=evfl._actor_params())
        a.name, a.sub_name, a.actions, a.queries, a.entry_point = name, sub, [], [], evfl.NONE
        fc.actors.append(a)
        i = len(fc.actors) - 1
    a = fc.actors[i]
    if action not in a.actions: a.actions.append(action)
    return evfl.Event("", evfl.ACTION, actor=i, action=a.actions.index(action), params=params)


def _like(game, what):
    """the template's own actor (Navi with her ExceptionalBindType)"""
    from . import cutscene
    fl, _, actor, _ = TEMPLATES[what]
    return next((a for a in cutscene._flow(game, fl).flowchart.actors if a.name == actor), None)


def _locator(game, fc, sub, pos):
    """the Fly paths' root: a Dm_Locator the event makes in the world at `pos` (Dm_Kokiri_0045's "Door": EventMemberCreateMethod 1, IsWorld, Position) -> the
    step that has it join the event (its EventTriggerParticipateEvent)"""
    from . import cutscene
    door = next((a for a in cutscene._flow(game, TEMPLATES["s_join"][0]).flowchart.actors if a.name == "Dm_Locator" and a.sub_name == "Door"), None)
    if door is None: raise ValueError("the game's Dm_Kokiri_0045 has no Dm_Locator Door")
    ev = _on(fc, "Dm_Locator", sub, "EventTriggerParticipateEvent", cutscene.template(game, "s_join")[1], door)
    a = fc.actors[ev.actor]
    from .evfl import FloatArray
    a.params = dict(a.params, IsWorld=True, Position=FloatArray(float(x) for x in pos))
    return ev


def clip_files(game, b):
    """[{path, data, dict_id, original_size, like}]: each studio cutscene's Fly paths, one clip file per row (oot/camclip.py)"""
    from . import camclip
    clips = getattr(b, "cut_clips", None) or {}
    if not clips: return []
    dict_id = game.read(FLY_LIKE + ".zs")[1]
    return [{"path": f"CameraAnimation/{row_}.camera.bfres.zs", "data": camclip.make(row_, scenes), "dict_id": dict_id, "original_size": None, "like": FLY_LIKE}
            for row_, scenes in sorted(clips.items())]


def _actor(fc, name, sub):
    """actor (name, sub) of the flow, added with the game's plain settings when missing"""
    from . import evfl
    if not any(a.name == name and a.sub_name == sub for a in fc.actors): fc.actors.append(evfl.Actor(name, sub_name=sub, params=evfl._actor_params()))


def lanes(game, fc, act, s, plan, flow):
    """{lane: [events in order]} for one studio cutscene (`s` the studio, `plan` what place() made); `act` is oot/cutscene.py flow_file's"""
    from . import cutscene, evfl
    out = {}
    cam = []
    for k, pos, at in plan["shots"]:
        sh = s["shots"][k]
        if pos == "fly":      # (the recorded clip, played to its end; RootType 3 on our locator, its rotation ignored: Dm_Goron_0045 Event12)
            cam.append(act("s_fly", SceneName=at, TargetActorName="Dm_Locator", TargetActorInstanceName=plan["root"][0], RootType=3, IsIgnoreRootRot=True,
                           InterpolateFrame=0.0, IsWaitEnd=True))
            if frames(sh["hold"]): cam.append(act("wait", Frames=frames(sh["hold"])))
            continue
        sa, er, lin = EASES[sh.get("ease", "smooth")]
        glide = sh["move"] == "glide"
        cam.append(act("shot", Actor1ActorName="DestinationAnchor", Actor1InstanceName=pos, Actor2ActorName="DestinationAnchor", Actor2InstanceName=at,
                       MoveTime=frames(sh["time"]) if glide else 0, MoveTotargetPosType=WAYS[sh.get("way", "straight")], StartAccelerateRate=sa,
                       EndRecelerateRate=er, IsLinearMove=lin, FovySetType=0, TargetFovy=float(sh["fov"]), CameraCollisionMode=cutscene.FREE_COLLISION))
        if frames(sh["hold"]): cam.append(act("wait", Frames=frames(sh["hold"])))
    if cam: out["camera"] = cam
    for lane in LANES:
        evs, t = [], 0.0
        for st in plan["lanes"][lane]:
            gap = frames(st["at"] - t)
            if gap > 0: evs.append(act("wait", Frames=gap))
            t = max(t, st["at"])
            if lane == "words":
                _, params = cutscene.template(game, "s_talk")
                params.update(MessageId=f"EventFlowMsg/{flow}:{st['label']}", ASName="")
                name, sub = st["actor"]
                evs.append(_on(fc, name, sub, "EventTalk", params, _like(game, "s_talk") if name == "Npc_Navi" else None))
            elif lane == "link":
                if "walk" in st: evs.append(act("s_walk", AnchorActorName="DestinationAnchor", AnchorInstanceName=st["anchor"], MoveSpeed=float(st["speed"])))
                elif "turn" in st: evs.append(act("s_turn", ActorName="DestinationAnchor", InstanceName=st["anchor"], Target=5, SlowTurn=bool(st["slow"])))
                elif "put" in st:      # (TELEPORT LINK's steps without its fades (the Screen lane has those): the warp, the terrain centred and loaded, the pieces made)
                    evs.append(act("warp", ActorName="DestinationAnchor", InstanceName=st["anchor"]))
                    if st.get("terrain"):
                        evs += [act("terrain_center", SceneName=st["terrain"], Position=evfl.FloatArray(float(v) for v in st["put"])), act("terrain_wait")]
                    evs.append(act("load_wait"))
                else: evs.append(act("s_link", ASCommand=st["anim"]))
            elif lane == "people":
                name, sub = st["actor"]
                if "anim" in st:
                    _, params = cutscene.template(game, "s_anim")
                    params.update(ASName=st["anim"])
                    evs.append(_on(fc, name, sub, "EventPlayAS", params))
                else:      # (the game's people's hand-over: a call into NpcCommon, as oot/evfl.py Give; the giver named by its actor)
                    from .evfl import GIVE, ActorId
                    _actor(fc, name, sub)      # (the giver is an actor of the flow, so the event binds it)
                    evs.append(evfl.Event("", evfl.SUBFLOW, flowchart=GIVE[0], entry=GIVE[1],
                                          params={"NpcActor": ActorId(name, sub), "ReveiveItem": st["give"], "NpcActorName": name, "ASName": "Wait", "NpcInstanceName": sub}))
            elif lane == "sound":
                if "sound" in st:
                    how = cutscene.SOUNDS[st["sound"]][1]
                    evs.append(act("riddle", BgmReadRiddleType=how[1]) if how[0] == "riddle" else act("bgm", BGMName=how[1]))
                else: evs.append(act(st["music"]))
            else:
                if "fade" in st: evs.append(act("fadeout" if st["fade"] == "out" else "fadein"))
                elif "place" in st: evs.append(act("s_place", LocationName=LOCATION % st["place"]))
                elif "shake" in st: evs.append(act("s_shake_" + st["shake"]))
                elif "rumble" in st:
                    r = RUMBLES[st["rumble"]]
                    evs.append(act("s_rumble", RumbleCall=r[1], Length=float(st["length"]) if r[2] else 0.0))
                else: evs.append(act("s_flag", GameDataName=st["name"], Value=bool(st["value"])))
        if evs: out[lane] = evs
    return out


def entry(game, fc, act, cs, flow):
    """the studio cutscene's events added to `fc` (`cs`: the build's cutscene, its steps [{"studio": STUDIO}] and the `plan` place() made): start, the camera
    saved, the lanes side by side (FORK ... JOIN), the ending, done. -> its first event"""
    from . import evfl
    s = cs["steps"][0][KEY]
    L = lanes(game, fc, act, s, cs["plan"], flow)
    head = [act("start"), act("s_save")]
    if cs["plan"].get("root"): head.append(_locator(game, fc, *cs["plan"]["root"]))
    end = s["end"]
    if end["how"] == "glide": tail = [act("s_back", MoveFrame=frames(end["time"]))]
    elif end["how"] == "keep": tail = [act("s_keep")]
    else: tail = [act("s_reset")]
    tail.append(act("done"))
    first = len(fc.events)

    def put(chain):
        """append a chain, each event on to the next, the last one ending (next NONE) -> its first index"""
        at = len(fc.events)
        for k, e in enumerate(chain):
            e.name = f"MkCut{at + k}"
            if e.type != evfl.FORK: e.next = at + k + 1 if k + 1 < len(chain) else evfl.NONE
            fc.events.append(e)
        return at

    branches = [L[k] for k in ("camera",) + LANES if k in L]
    if len(branches) <= 1:
        put(head + (branches[0] if branches else []) + tail)
        return first
    fork = evfl.Event("", evfl.FORK)
    join = evfl.Event("", evfl.JOIN)
    put(head + [fork])
    fork.join = put([join])
    fork.forks = [put(br) for br in branches]
    join.next = put(tail)
    fork.next = evfl.NONE
    return first


# ---------------------------------------------------------------------------------------------------------------- rows and messages
def subflows(game, s):
    """the flowcharts the cutscene calls (GameAnalyzedEventInfo SubFlowList, the game's rule: oot/npc.py subflow_list): NpcCommon's hand-over when someone gives"""
    if not any("give" in st for st in s.get("people") or []): return []
    from . import evfl, npc
    from .evfl import GIVE
    fc = evfl.Flowchart("_studio")
    fc.events.append(evfl.Event("e", evfl.SUBFLOW, flowchart=GIVE[0], entry=GIVE[1]))
    evfl.add_entry_point(fc, "e", 0)
    return npc.subflow_list(fc, "e", npc._flows(game))


def row(game, table, cs, flow, base_rows=None):
    """the cutscene's row of `table`: the Focus cutscene's own game row (DodongoCavern_Gimmick_SwitchShutter_Room12) copied, its list FlowchartEvent (the world
    paused, the game's own for scenes) or NoPauseEvent, its event this file's entry; GameAnalyzedEventInfo with the tunes it plays and the flows it calls"""
    from . import cutscene, multi, npc_pack
    rows = base_rows if base_rows is not None else npc_pack.read_table(game, table)[0]
    src = npc_pack.find_row(rows, multi.CAMERA_EVENT)
    if src is None: raise ValueError(f"RSDB {table} has no row {multi.CAMERA_EVENT}")
    s = cs["steps"][0][KEY]
    if table == "EventSetting":
        more = {}
        if any(sh["move"] == "fly" for sh in s["shots"]):      # (its clip: the program finds CameraAnimation/<folder>.camera.bfres from this path, 0x3b453c0)
            more["ExtraResources"] = npc_pack._copy(src["ExtraResources"], None, CameraAnimation=f"Work/Model/Event/{cs['row']}/{cs['row']}/workspace.pp__ModelProject.gyml")
            del more["ExtraResources"]["__RowId"]
        return npc_pack._copy(src, cs["row"], EventSettingComponentList=WORLD_LIST[s["world"]], FlowchartFileName=f"Work/Event/EventFlow/{flow}.evfc",
                              EntryPointName=cs["row"], **more)
    bgm = []
    for st in s["sound"]:
        if "sound" in st and cutscene.SOUNDS[st["sound"]][2] not in bgm: bgm.append(cutscene.SOUNDS[st["sound"]][2])
    return npc_pack._copy(src, cs["row"], BgmNameList=bgm or list(src.get("BgmNameList") or []), SubFlowList=subflows(game, s))


def messages(b):
    """{message file: bytes}: the words of the level's studio cutscenes, one file EventFlowMsg/<the level's cutscene flow>.msbt (every language the same)"""
    from . import cutscene, msbt
    m = getattr(b, "cut_messages", None)
    if not m: return {}
    return {f"EventFlowMsg/{cutscene.flow_name(b)}.msbt": msbt.write(msbt.new(m))}

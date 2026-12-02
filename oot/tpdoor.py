"""A DOOR'S TP CHANNEL (a design decision, 2026-12-02): any placeable door can be given a channel, 1..99, off unless set. Two doors of one map on the same
channel are a pair: when Link opens one and its own opening event plays, right as he walks through, the screen fades to black and he comes out at the other
door. Each door can have an ENTRANCE camera (while Link opens it and walks in, the camera glides to that spot keeping its eye on him) and an EXIT camera (already
in place when the picture fades back in at that door, watching him, then handing back to the player camera). A Logic rule can switch a door to another channel
(oot/trigger.py DOOR_CHANNEL).

THE DOCUMENT: a key beside the door's settings on its `tune` change (as `light` and `remember`), so the game's own doors take it too, keyed by their hash:
    {"op": "tune", "set", "hash", "values": {...}, "tp": {"ch": 1..99, "out"?: "back", "enter"?: {"pos": [x,y,z], "at": [x,y,z]}, "exit"?: {...}}}
`out` "back": Link comes out on that door's back (-z) side, else its front (+z). A camera's `at` is where the view was looking when it was set; the build
looks at Link instead (the cameras watch him).

HOW THE GAME DOES IT [files, tasks/atlas/doors.md]:
  - A door starts its own event: which one is a per-door string, `NomralEvent` (the game's spelling), `ShutterEvent`, `OpenChainEvent`, `OpenChainShutterEvent`, the
    placement's Dynamic over the pack's default (Component/Blackboard/BlackboardParamTable/DoorShutter, IsInstanceParam). Each names an EventSetting row, which
    names the flow and entry. The program fills the entry's Args (PreOpenPos, LastPos, PostOpenPos, CameraAnchorName) [files: the entries use them undeclared].
  - The game gives one door its own event by pointing a string at a row of its own whose entry calls the common one (ForestTemple_OpenDoor_Room01To02: SUB
    Common_Dungeon_OpenDungeonDoorSingleMove:PreMoveCommon, SUB :MoveTo_NoEndCamera, then its own steps). After a whole door walk-through the game goes on with
    a fade (SageOfFire FireTemple_DaruniaDemo: SUB ...:MoveToPlusZ, EventPlayerWait, EventEventFadeOut) or a transition (InsideGanonCastle_CommonGimmick, Defeat_Ganon).
  - A warp inside one map: Get_StoneOfWater_BossAppear (the Jabu-Jabu door into Barinade's room: walk through, fade out, EventPlayerWarpToTargetPosAndRot, a camera
    at absolute points) and MiniGame_DampeRace Event304 (warp, wait 3, the camera on a DestinationAnchor watching Link, KeepState 120, wait 30, fade in).
  - The camera on a point looking at Link: EventMoveToTargetPosCamera, PosVectorSetType 3 on the point's actor, AtVectorSetType 4 on Player_Event (Get_StoneOfWater
    Event222, Dm_SY_GetInEvent's 16). A door event finds a DestinationAnchor by its Name among the door's links (the Jabu-Jabu boss door's CameraMinusZ).
THE BUILD, per door with a way to warp, per event string it uses (deduplicated by the row it names): an EventSetting row of ours, a copy of that row with its
event this level's own flow file's entry (oot/cutscene.py), a GameAnalyzedEventInfo row copied with the flows it calls, the door's string pointing at it. The entry:
the door's own walk-through (SUB into the game's entry with its Args passed through; the `_NoEndCamera` form where the game has one; with an entrance camera, a copy
of the walk-through with every door camera (`DoorCamera`, `EventChasePlayerCameraForDoor`) our camera and the end hand-back left out, as the game's NoEndCamera does),
then for each channel a Logic rule can switch it to, `EventQueryIsGameDataBool` on that channel's saved flag (`flag_of`); then the warp: PlayerWait, fade out,
the warp (Position, YAngle), the loading waits of Teleport Link (terrain centred and loaded on a map with terrain, the actors round Link made), then the exit camera
and fade in (Dampe's), or with none the void-out's (the camera behind Link, fade in).
WHERE LINK COMES OUT: inside the other door's doorway box on its "Comes out" side (kit/roomdoors.json: the game's own box for that door type, measured from its
doors), its middle on the floor, facing away from the door. Where the game's walk-through ends (`LastPos`) is filled by the program (not read: the pack's
`OverwriteMoveDistAfterOpenValue` 2.3 m applies only to doors that overwrite it); inside the box the box sets Link's room as walking through does [guess: a game run].
NOT DONE: the other door does not open (only the door that starts an event is ever opened, EventDoorOpen [files]); Ganon's boss door (its event ends in the boss
scene's transition) is refused; a camera spot inside a wall is not checked; whether the ground under the exit is safe is not checked (no cheap source).
NOTHING HERE IS SEEN IN THE GAME."""
import copy
import hashlib
import math

from .build import ChangeError, W, hexh, mod_key, parse_hash

STRINGS = ("NomralEvent", "ShutterEvent", "OpenChainEvent", "OpenChainShutterEvent")      # (the door's own event strings, the game's spelling)
GANON = "Obj_InsideGanonCastle_SwitchShutter_A_03"      # (its strings end in the boss scene's transition: UnlockGanonBossRoomMoveTo0)
CAMERA_KEYS = ("enter", "exit")
GLIDE = 60      # (frames: the entrance camera's glide, the Jabu-Jabu boss door's camera move)
AT_LINK = (0.0, 1.2, 0.0)      # (the look point on Link: Dm_SY_GetInEvent's)
SMOOTH = (0.0, 1.0)      # (StartAccelerateRate, EndRecelerateRate: the game's ease in and out, oot/cutstudio.py EASES "smooth")
CHASE = "EventChasePlayerCameraForDoor"
KEEP = "EventTriggerSendKeepStateMessageToPlayerCamera"
FLAG_FROM = ("SageOfFire", "Event201")      # (the game's EventQueryIsGameDataBool: GameDataName, Index -1)
FALLBACK_INFO = "Common_Dungeon_OpenShutterMoveToPlusZ"      # (a row with no GameAnalyzedEventInfo of its own: the plain door's)
NOTE = "This door's TP Channel is built from the game's own door events, but it has not been tried in the game yet."
ALONE = "This door's TP Channel has no other door, so it works as a normal door."


# ------------------------------------------------------------------------------------------------ the setting
def door_types():
    from . import roomdoors
    return roomdoors.door_types()


def _vec3(v, what):
    if not (isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)):
        raise ValueError(f"a TP door's {what} is three numbers")
    return [float(x) for x in v]


def check(tp):
    """the `tp` of a tune checked -> its clean copy, or ValueError in plain words"""
    from .trigger import channel_ok
    if not isinstance(tp, dict): raise ValueError("a door's TP setting is an object")
    bad = [k for k in tp if k not in ("ch", "out") + CAMERA_KEYS]
    if bad: raise ValueError(f"a door's TP setting has no {bad[0]}")
    out = {"ch": channel_ok(tp.get("ch"))}
    if tp.get("out") not in (None, "front", "back"): raise ValueError("a TP door's Comes out is front or back")
    if tp.get("out") == "back": out["out"] = "back"
    for k in CAMERA_KEYS:
        if tp.get(k) is None: continue
        c = tp[k]
        if not isinstance(c, dict): raise ValueError(f"a TP door's {k} camera is an object")
        out[k] = {"pos": _vec3(c.get("pos"), k + " camera's place"), **({"at": _vec3(c["at"], k + " camera's look")} if c.get("at") is not None else {})}
    return out


def take(b, lay, c, cid, made):
    """a tune's `tp`: checked and kept for apply (the door is not touched here). -> the log line"""
    h = parse_hash(c.get("hash"), made) if "hash" in c else None
    a = lay.find(h)[1] if h is not None else None
    if a is None: raise ChangeError(f"tune: no door {c.get('hash')} in {lay.id}")
    t = str(a["Gyaml"])
    if t not in door_types():
        from .project import piece_name
        raise ChangeError(f"tune: a {piece_name(t)} can't have a TP Channel (only the sliding, boss and hinged dungeon doors)")
    try: tp = check(c["tp"])
    except ValueError as e: raise ChangeError(f"tune: {e}")
    b.__dict__.setdefault("tp_doors", {})[(lay.id, h)] = {"tp": tp, "cid": cid}
    return f"TP Channel {tp['ch']}: {t} {hexh(h)}"


# ------------------------------------------------------------------------------------------------ the pack's strings, the rows
_packs, _tables = {}, {}


def pack_strings(game, t):
    """{string: its default row} of a door type: its pack's DoorShutter blackboard table (InitValConverted of the IsInstanceParam strings) [files]"""
    key = (game.romfs, t)
    if key not in _packs:
        from . import byml
        from .files import sarc_read
        out = {}
        for n, d in sarc_read(game.read(f"Pack/Actor/{t}.pack.zs")[0]).items():
            if "BlackboardParamTable" not in n: continue
            for r in byml.read(d)[1].get("BlackboardParamStringArray") or ():
                if r.get("BBKey") in STRINGS and r.get("IsInstanceParam"): out[str(r["BBKey"])] = str(r.get("InitValConverted") or "")
        _packs[key] = out
    return _packs[key]


def _table(game, table):
    key = (game.romfs, table)
    if key not in _tables:
        from . import npc_pack
        _tables[key] = {str(r.get("__RowId")): r for r in npc_pack.read_table(game, table)[0]}
    return _tables[key]


def vanilla_entry(game, row):
    """(flow, entry) the EventSetting row `row` names, or None"""
    r = _table(game, "EventSetting").get(row)
    if r is None: return None
    f = str(r.get("FlowchartFileName") or "")
    if not f.startswith("Work/Event/EventFlow/") or not f.endswith(".evfc"): return None
    return f[len("Work/Event/EventFlow/"):-len(".evfc")], str(r.get("EntryPointName") or "")


def row_name(b, lay_id, h, row):
    return "ZMk_Cut_Tp" + hashlib.sha1(f"{mod_key(b)}|{lay_id}|{hexh(h)}|{row}".encode("utf8")).hexdigest()[:10]


def row(game, table, cs, b_flow):
    """our row of `table` for one door string (cutscene.rows): the game's row it replaces, copied; its event our flow's entry, its info the flows it calls"""
    from . import npc_pack
    tp = cs["tp"]
    if table == "EventSetting":
        return npc_pack._copy(_table(game, table)[tp["vanilla"]], cs["row"], FlowchartFileName=f"Work/Event/EventFlow/{b_flow}.evfc", EntryPointName=cs["row"])
    src = _table(game, table).get(tp["vanilla"]) or _table(game, table)[FALLBACK_INFO]
    subs = [str(x) for x in src.get("SubFlowList") or ()]
    for f in tp.get("calls") or [tp["flow"]]:
        if f not in subs: subs.append(f)
    return npc_pack._copy(src, cs["row"], SubFlowList=subs)


# ------------------------------------------------------------------------------------------------ the pairs and the rules
def flag_of(b, lay_id, h, ch):
    """the saved Bool "door h leads to channel ch" (named as oot/signals.py names its flags; kept in the save)"""
    from . import savedflags
    fl = savedflags.flag_name(savedflags.key(b), lay_id, f"tpch/{hexh(h)}/{ch}", 0)
    if fl not in b.saved_flags: b.saved_flags.append(fl)
    b.__dict__.setdefault("flag_info", {})[fl] = {"role": "tpch", "key": f"tpch/{hexh(h)}/{ch}", "reset": False}
    return fl


def rules(b, lay_id, made):
    """{door hash: {channels a Logic rule can switch it to}} in this set"""
    from .trigger import DOOR_CHANNEL, channel_ok
    out = {}
    for c in (getattr(b, "change_index", None) or {}).values():
        t = c.get("then") if c.get("op") == "trigger" else None
        if not isinstance(t, dict) or t.get("kind") != DOOR_CHANNEL or c.get("set") != lay_id: continue
        try: out.setdefault(parse_hash(t.get("target"), made), set()).add(channel_ok(t.get("amount")))
        except (ChangeError, ValueError): continue      # (refused with its wire by the signal layer)
    return out


def switch_flags(b, lay, h, ch, made=None):
    """(the flag a rule switching door h to channel ch sets, or None for its own channel; the flags it clears: the door's other channels')"""
    own = ((getattr(b, "tp_doors", None) or {}).get((lay.id, h)) or {}).get("tp", {}).get("ch")
    alts = sorted(rules(b, lay.id, made or {}).get(h, set()) - {own})
    flags = {c: flag_of(b, lay.id, h, c) for c in alts}
    return flags.get(ch), [flags[c] for c in alts if c != ch]


def _exit(b, lay, a, tp):
    """where Link comes out at door `a` (its "Comes out" side): (position, YAngle in degrees)"""
    from . import doorset, roomdoors
    back = tp.get("out") == "back"
    fwd = doorset._vec(doorset._mat(a.get("Rotate")), [0.0, 0.0, -1.0 if back else 1.0])
    p = [float(v) for v in a.get("Translate") or (0.0, 0.0, 0.0)]
    boxes = roomdoors.door_boxes(a["Gyaml"], p, a.get("Rotate") or [0.0, 0.0, 0.0], a.get("Scale"))
    pos = [round(float(v), 4) for v in boxes["back" if back else "front"]["Translate"]] if boxes else [round(p[i] + fwd[i], 4) for i in range(3)]
    return pos, round(math.degrees(math.atan2(fwd[0], fwd[2])), 3)


def apply(b, lay, touched, made, warn):
    """every TP door of this set whose channel or a rule gives it a door to lead to: its own events (rows, entries, its strings). -> log lines"""
    from . import cutscene, ground
    from .project import piece_name
    tps = {h: v for (s, h), v in (getattr(b, "tp_doors", None) or {}).items() if s == lay.id}
    rl = rules(b, lay.id, made)
    if not tps and not rl: return []
    members, doors = {}, {}
    for h, v in sorted(tps.items()):
        a = lay.find(h)[1]
        if a is None: continue
        if str(a["Gyaml"]) == GANON:
            warn.append(W("error", "tp-ganon", "Ganon's boss door can't have a TP Channel: its own opening event ends in the boss scene. It is left a normal door.", change=v["cid"], set=lay.id, hash=h))
            continue
        doors[h] = a
        members.setdefault(v["tp"]["ch"], []).append(h)
    for ch, hs in sorted(members.items()):
        if len(hs) == 1: warn.append(W("warning", "tp-alone", ALONE, change=tps[hs[0]]["cid"], set=lay.id, hash=hs[0]))
        elif len(hs) > 2: warn.append(W("error", "tp-crowd", f"{len(hs)} doors share TP Channel {ch} in this map, so none of them leads anywhere: a channel joins two doors.", change=tps[hs[0]]["cid"], set=lay.id, hash=hs[0]))

    def other(h, ch):
        hs = members.get(ch) or []
        o = [x for x in hs if x != h]
        return o[0] if len(o) == 1 and len(hs) <= 2 else None

    terrain = ground.terrain_of(b.game, lay.name)
    terrain = terrain[0] if terrain else None
    out = []
    for h in sorted(set(doors) | set(rl)):
        a = doors.get(h) or lay.find(h)[1]
        if a is None or str(a["Gyaml"]) not in door_types() or str(a["Gyaml"]) == GANON: continue
        own_ch = tps[h]["tp"]["ch"] if h in doors else None
        cid = tps[h]["cid"] if h in tps else None
        own = other(h, own_ch) if own_ch is not None else None
        alts = []
        for c in sorted(rl.get(h, set()) - {own_ch}):
            t_ = other(h, c) if len([x for x in members.get(c) or [] if x != h]) == 1 else None
            if t_ is None:
                warn.append(W("error", "tp-switch-none", f"A Logic rule switches this door to TP Channel {c}, which has no one other door to lead to, so that rule leads nowhere.", change=cid, set=lay.id, hash=h))
                continue
            alts.append((c, t_))
        if own is None and not alts: continue
        w = lay.find(h)[0]
        file_ = w if w in ("Static", "Dynamic") else "Static"
        anchors = {}

        def anchor(key, name, pos):
            b._one(lay, {"op": "add", "type": "DestinationAnchor", "translate": [float(v) for v in pos], "rotate": [0.0, 0.0, 0.0], "file": file_, "name": name},
                   f"tp{h:x}#{key}", made, warn, touched)
            ah = parse_hash(made[f"tp{h:x}#{key}"], made)
            from . import byml
            a.setdefault("Links", []).append({"Gyaml": "Reference", "Name": "Reference", "Src": byml.U64(h), "Dst": byml.U64(ah)})
            anchors[key] = ah
            return name
        me = (tps.get(h) or {}).get("tp") or {}
        enter = anchor("in", f"MkTpIn_{h:016x}", me["enter"]["pos"]) if me.get("enter") else None

        def target(t_):
            ttp = tps[t_]["tp"]
            pos, yaw = _exit(b, lay, doors[t_], ttp)
            cam = anchor(f"out{t_:x}", f"MkTpOut_{h & 0xffffffff:08x}_{t_ & 0xffffffff:08x}", ttp["exit"]["pos"]) if ttp.get("exit") else None
            return {"pos": pos, "yaw": yaw, "terrain": terrain, "cam": cam, "door": hexh(t_)}
        tgt = {}
        for t_ in [x for x in [own] + [y for _, y in alts] if x is not None]:
            if t_ not in tgt: tgt[t_] = target(t_)
        dyn = a.setdefault("Dynamic", {})
        pack = pack_strings(b.game, str(a["Gyaml"]))
        rows_ = {}
        for k in STRINGS:
            v = str(dyn.get(k) or pack.get(k) or "")
            if not v: continue
            if v.startswith("ZMk_Cut_Tp"): continue      # (already ours)
            ve = vanilla_entry(b.game, v)
            if ve is None:
                warn.append(W("warning", "tp-row", f"This door's {k} names an event the game's table does not have, so that way through it stays as it is.", change=cid, set=lay.id, hash=h))
                continue
            if v not in rows_:
                rid = row_name(b, lay.id, h, v)
                rows_[v] = rid
                plan = {"vanilla": v, "flow": ve[0], "entry": ve[1], "enter": enter, "own": tgt.get(own) if own is not None else None,
                        "alts": [(flag_of(b, lay.id, h, c), tgt[t_]) for c, t_ in alts], "door": hexh(h)}
                b.__dict__.setdefault("cutscenes", []).append({"row": rid, "tp": plan, "steps": [], "shots": [], "change": cid, "set": lay.id})
            dyn[k] = rows_[v]
        if not rows_: continue
        touched.setdefault(h, "set")
        if cid: warn.append(W("info", "tp-untested", NOTE, change=cid, set=lay.id, hash=h))
        out.append(f"{a['Gyaml']} {hexh(h)}: TP door" + (f" to {hexh(own)}" if own is not None else "") + "".join(f"; channel {c} to {hexh(t_)}" for c, t_ in alts)
                   + f" ({len(rows_)} event row(s){', entrance camera' if enter else ''})")
    return out


# ------------------------------------------------------------------------------------------------ the entry (oot/cutscene.py flow_file)
def _reach(fc, main):
    from . import evfl
    out, seen, st = [], set(), [main]
    while st:
        i = st.pop()
        if i == evfl.NONE or i in seen: continue
        seen.add(i)
        out.append(i)
        st.extend(reversed(evfl._successors(fc.events[i])))
    return sorted(out)


def _actor(fc, src):
    from . import evfl
    for i, x in enumerate(fc.actors):
        if x.name == src.name and x.sub_name == src.sub_name: return i
    a = copy.deepcopy(src)
    a.actions, a.queries, a.entry_point = [], [], evfl.NONE
    fc.actors.append(a)
    return len(fc.actors) - 1


def _args(src, main):
    """{name: Arg(name)}: every Arg an entry's own events read (passed through to it)"""
    from . import evfl
    out = {}
    for i in _reach(src, main):
        for v in (src.events[i].params or {}).values():
            if isinstance(v, evfl.Arg): out[str(v)] = evfl.Arg(str(v))
    return out


def _has_cam(game, flow, entry, seen=None):
    """does the entry `entry` of `flow` (or an entry it calls, in its file or another) move the door camera"""
    from . import cutscene, evfl
    seen = seen if seen is not None else set()
    src = cutscene._flow(game, flow).flowchart
    if (flow, entry) in seen or entry not in src.entry_points: return False
    seen.add((flow, entry))
    for i in _reach(src, src.entry_points[entry].main):
        e = src.events[i]
        if e.type == evfl.ACTION and src.actors[e.actor].actions[e.action] == CHASE: return True
        if e.type in (evfl.SUBFLOW, evfl.SUBFLOW_SWITCH):
            if e.entry == "DoorCamera" or _has_cam(game, e.flowchart or flow, e.entry, seen): return True
    return False


def _put(fc, e):
    e.name = f"MkTp{len(fc.events)}"
    fc.events.append(e)
    return len(fc.events) - 1


def _chain(fc, evs, nxt):
    """the events one after another, the last going on to `nxt`. -> the first's index (`nxt` when there are none)"""
    idx = [_put(fc, e) for e in evs]
    for k, i in enumerate(idx): fc.events[i].next = idx[k + 1] if k + 1 < len(idx) else nxt
    return idx[0] if idx else nxt


def _copy_entry(game, fc, flow, entry, name, cam, memo, calls):
    """a copy of the game's entry `entry` of `flow` into our file as entry `name`: every door camera our camera (`cam()` -> a new event), the camera hand-back
    left out (the game's own NoEndCamera form), a same-file entry that moves the door camera copied the same way, the others called in the game's file. -> name"""
    from . import cutscene, evfl
    if (flow, entry) in memo: return memo[(flow, entry)]
    memo[(flow, entry)] = name
    src = cutscene._flow(game, flow).flowchart
    order = _reach(src, src.entry_points[entry].main)
    act_ = lambda e: src.actors[e.actor].actions[e.action] if e.type == evfl.ACTION else None
    skip = {i for i in order if act_(src.events[i]) == KEEP}
    new = {}
    for i in order:
        if i not in skip:
            new[i] = len(fc.events)
            fc.events.append(None)

    def m(i):
        while i != evfl.NONE and i in skip: i = src.events[i].next
        return evfl.NONE if i == evfl.NONE else new[i]
    for i in order:
        if i in skip: continue
        e = src.events[i]
        if act_(e) == CHASE or (e.type == evfl.SUBFLOW and e.entry == "DoorCamera"):
            ne = cam()
            ne.next = m(e.next)
        elif e.type in (evfl.ACTION, evfl.SWITCH):
            ne = copy.deepcopy(e)
            a = src.actors[e.actor]
            ne.actor = _actor(fc, a)
            lst, nm = (fc.actors[ne.actor].actions, a.actions[e.action]) if e.type == evfl.ACTION else (fc.actors[ne.actor].queries, a.queries[e.action])
            if nm not in lst: lst.append(nm)
            ne.action = lst.index(nm)
            ne.next, ne.cases = m(e.next), [(v, m(t)) for v, t in e.cases]
        elif e.type in (evfl.SUBFLOW, evfl.SUBFLOW_SWITCH):
            ne = copy.deepcopy(e)
            tf = e.flowchart or flow
            if _has_cam(game, tf, e.entry):      # (a called entry that moves the door camera, in this file or another: copied the same way)
                ne.flowchart, ne.entry = "", _copy_entry(game, fc, tf, e.entry, f"{name}_{e.entry}", cam, memo, calls)
            else:
                ne.flowchart = tf
                if tf not in calls: calls.append(tf)
            ne.next, ne.cases = m(e.next), [(v, m(t)) for v, t in e.cases]
        elif e.type == evfl.FORK:
            ne = copy.deepcopy(e)
            ne.forks, ne.join = [m(t) for t in e.forks], m(e.join)
        else:
            ne = copy.deepcopy(e)
            ne.next = m(e.next)
        ne.name = f"MkTp{new[i]}"
        fc.events[new[i]] = ne
    evfl.add_entry_point(fc, name, m(src.entry_points[entry].main))
    return name


def _flag_switch(game, fc, name):
    """the game's EventQueryIsGameDataBool on `name` (FLAG_FROM's settings); its cases are set by the caller: 0 when the flag is set, 1 when not"""
    from . import cutscene, evfl
    src = cutscene._flow(game, FLAG_FROM[0]).flowchart
    e = next(x for x in src.events if x.name == FLAG_FROM[1])
    a = src.actors[e.actor]
    i = _actor(fc, a)
    q = a.queries[e.action]
    if q not in fc.actors[i].queries: fc.actors[i].queries.append(q)
    p = copy.deepcopy(e.params)
    p["GameDataName"] = name
    return evfl.Event("", evfl.SWITCH, actor=i, action=fc.actors[i].queries.index(q), params=p)


def entry(game, fc, act, cs):
    """the entry of one door string (cutscene.flow_file; `act` its step maker). -> its first event"""
    from . import cutscene, evfl
    tp = cs["tp"]
    flow, ent = tp["flow"], tp["entry"]
    calls = tp.setdefault("calls", [])
    calls.clear()
    src = cutscene._flow(game, flow).flowchart
    if ent not in src.entry_points: raise ValueError(f"the game's {flow} has no entry {ent}")
    keep = False      # (the walk-through's own camera hand-back is left out: one is sent where no warp follows)

    def warp(t):
        evs = [act("tp_wait_player"), act("tp_fadeout"), act("tp_warp", Position=evfl.FloatArray(t["pos"]), YAngle=float(t["yaw"]))]
        if t.get("terrain"):
            evs += [act("terrain_center", SceneName=t["terrain"], Position=evfl.FloatArray(t["pos"])), act("terrain_wait")]
        evs.append(act("load_wait"))
        if t.get("cam"):
            evs += [act("tp_wait3"), act("tp_cam", Actor1ActorName="DestinationAnchor", Actor1InstanceName=t["cam"], PosVector=evfl.FloatArray([0.0, 0.0, 0.0]),
                                                  AtVector=evfl.FloatArray(AT_LINK), MoveTime=0, IsWaitEnd=True),
                    act("tp_keep"), act("tp_wait30"), act("tp_fadein")]
        else: evs += [act("tp_playercam"), act("tp_reset"), act("tp_wait1"), act("tp_fadein_reset")]
        return evs
    # the walk-through
    main_evs = []
    if tp.get("enter"):
        def cam():
            sa, er = SMOOTH
            return act("tp_cam", Actor1ActorName="DestinationAnchor", Actor1InstanceName=tp["enter"], PosVector=evfl.FloatArray([0.0, 0.0, 0.0]), AtVector=evfl.FloatArray(AT_LINK),
                       MoveTime=GLIDE, IsWaitEnd=False, StartAccelerateRate=sa, EndRecelerateRate=er)
        walk = _copy_entry(game, fc, flow, ent, cs["row"] + "_Walk", cam, {}, calls)
        main_evs.append(evfl.Event("", evfl.SUBFLOW, params=_args(src, src.entry_points[ent].main) or None, flowchart="", entry=walk))
        keep = True
    else:
        top = [src.events[i] for i in _reach(src, src.entry_points[ent].main)]
        nec = [e for e in top if e.type == evfl.SUBFLOW and (e.flowchart or flow) == flow and e.entry + "_NoEndCamera" in src.entry_points]
        straight = all(e.type == evfl.SUBFLOW and (e.flowchart or flow) == flow for e in top)
        if nec and straight:      # (the game's own NoEndCamera form: the entry's calls one by one, the walk-through's without its hand-back, as ForestTemple_OpenDoor_Room01To02)
            i = src.entry_points[ent].main
            while i != evfl.NONE:
                e = src.events[i]
                ne = copy.deepcopy(e)
                ne.flowchart = flow
                if any(e is x for x in nec): ne.entry, keep = e.entry + "_NoEndCamera", True
                main_evs.append(ne)
                i = e.next
        else: main_evs.append(evfl.Event("", evfl.SUBFLOW, params=_args(src, src.entry_points[ent].main) or None, flowchart=flow, entry=ent))
        if flow not in calls: calls.append(flow)
    # after it: each channel a rule can switch the door to, then its own
    nxt = _chain(fc, warp(tp["own"]), evfl.NONE) if tp.get("own") else _chain(fc, [act("tp_door_keep")], evfl.NONE) if keep else evfl.NONE
    for fl, t in reversed(tp.get("alts") or ()):
        sw = _flag_switch(game, fc, fl)
        go = _chain(fc, warp(t), evfl.NONE)
        sw.cases = [(0, go), (1, nxt)] if nxt != evfl.NONE else [(0, go)]
        nxt = _put(fc, sw)
    return _chain(fc, main_evs, nxt)


# ------------------------------------------------------------------------------------------------ the checks before Play
def _sibling(s):
    if not isinstance(s, str): return None
    if s.endswith("_Child"): return s[:-6] + "_Adult"
    if s.endswith("_Adult"): return s[:-6] + "_Child"
    return None


def problems(doc):
    """what would not work with the document's TP doors, in plain words (oot/friendly.py): [{level, code, message, change, set}]. Read from the document alone:
        tp-alone        likely   a channel with one door: it works as a normal door (the build leaves it the game's own)
        tp-crowd        blocks   three or more doors on one channel in a map (named)
        tp-other-map    blocks   a channel's doors in different maps
        tp-ages         blocks   a channel's doors not for the same ages
        tp-switch-none  blocks   a rule switches a door to a channel with no one other door
        tp-ganon        blocks   Ganon's boss door with a channel
    Not checked: a camera spot inside a wall; whether there is safe ground where Link comes out."""
    from .project import piece_name
    from .trigger import DOOR_CHANNEL
    changes = [c for c in (doc or {}).get("changes") or [] if isinstance(c, dict)]
    labels = (doc or {}).get("labels") if isinstance((doc or {}).get("labels"), dict) else {}
    adds = {"@" + str(c.get("id")): c for c in changes if c.get("op") == "add"}
    doors, out = [], []

    def at(p, c):
        p["change"], p["set"] = str(c.get("id")), c.get("set")
        return p

    def age(c):
        a = (adds.get(c.get("hash")) or {}) if isinstance(c.get("hash"), str) else {}
        if a.get("ages") in ("both", "Child", "Adult"): return a["ages"] if a["ages"] != "both" or _sibling(c.get("set")) else None
        s = c.get("set")
        return "Child" if isinstance(s, str) and s.endswith("_Child") else "Adult" if isinstance(s, str) and s.endswith("_Adult") else None

    def name(c):
        h = c.get("hash")
        own = labels.get(h) if isinstance(h, str) else None
        if isinstance(own, str) and own.strip(): return own.strip()
        a = adds.get(h) if isinstance(h, str) else None
        return piece_name(str(a.get("type"))) if a else f"the map's door {h}"
    for c in changes:
        if c.get("op") != "tune" or not isinstance(c.get("tp"), dict): continue
        ch = c["tp"].get("ch")
        if isinstance(ch, bool) or not isinstance(ch, int): continue      # (a bad value: refused by the build in its own words)
        a = adds.get(c.get("hash")) if isinstance(c.get("hash"), str) else None
        if a and str(a.get("type")) == GANON:
            out.append(at({"level": "blocks", "code": "tp-ganon", "message": "Ganon's boss door can't have a TP Channel: its opening event ends in the boss scene."}, c))
            continue
        doors.append((ch, c))
    by = {}
    for ch, c in doors: by.setdefault(ch, []).append(c)
    per = {}      # ((set, ch) -> doors), for the rules
    for ch, cs in sorted(by.items()):
        sets = {c.get("set") for c in cs}
        if len(sets) > 1 and not (len(sets) == 2 and _sibling(min(sets)) == max(sets) and all(age(c) == "both" for c in cs)):
            for c in cs: out.append(at({"level": "blocks", "code": "tp-other-map", "message": f"TP Channel {ch} has doors in different maps. A channel joins two doors of one map."}, c))
            continue
        if len({age(c) for c in cs}) > 1:
            for c in cs: out.append(at({"level": "blocks", "code": "tp-ages", "message": f"The doors on TP Channel {ch} are not for the same ages."}, c))
            continue
        for c in cs: per.setdefault((c.get("set"), ch), []).append(c)
        if len(cs) == 1: out.append(at({"level": "likely", "code": "tp-alone", "message": ALONE}, cs[0]))
        elif len(cs) > 2:
            names = ", ".join(name(c) for c in cs[:6]) + (f" and {len(cs) - 6} more" if len(cs) > 6 else "")
            for c in cs: out.append(at({"level": "blocks", "code": "tp-crowd", "message": f"{len(cs)} doors share TP Channel {ch}: {names}. A channel joins two doors."}, c))
    for c in changes:
        t = c.get("then") if c.get("op") == "trigger" else None
        if not isinstance(t, dict) or t.get("kind") != DOOR_CHANNEL: continue
        ch = t.get("amount")
        if isinstance(ch, bool) or not isinstance(ch, int): continue
        others = [x for x in per.get((c.get("set"), ch), []) if x.get("hash") != t.get("target")]
        if len(others) != 1:
            out.append(at({"level": "blocks", "code": "tp-switch-none", "message": f"A rule switches a door to TP Channel {ch}, which has " + ("no other door." if not others else f"{len(others)} other doors: it can only lead to one.")}, c))
    return out

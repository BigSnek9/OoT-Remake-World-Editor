"""The Song Spot (a design decision, 2026-11-28): a box where Link playing one song sets things off.
The game's own way, read from its files (tasks/atlas/areas/logic.md "Ocarina spots" has the whole table of the game's 369 listeners).

HOW THE GAME DOES IT [files]
- The listener is an attention actor. An actor made from `OcarinaPoint_Base` carries an attention client of type ReplaceEvent (AttentionType 411929588; the names
  of the hashes come from the program's own hash table, cache/research/at_program/hashnames.json [program]) with an AreaBox check (CheckType 2864827629): while
  Link stands inside that box and plays the ocarina, the game plays the spot's event instead of plain free play. The box is in the client's own file:
  AttentionMax / AttentionMin are how far it reaches each way from the actor (Goron City's Saria's Song point: 2.8 / 2.0 / 1.8 both ways; the Triforce marks
  2.5 / 3.0 / 2.5 up and 0 down). It does not turn with the actor (IsEnableYRotation false in every game client). No game listener is placed scaled.
- The event is named by the spot's `game::ocarina::ReplaceEventParam` (EventName, EventNameForReplaceEvent; the Song of Time blocks and the signs set both to
  the same row). `UseInvalidCondition` + `InvalidGameData` (+ its murmur3 hash, InvalidGameDataHash) make the spot stop answering once that saved flag is set:
  the Spirit Temple's Triforce marks name the flag their own event sets (SpiritTemple_Room15_TBox_On), so they answer once.
- The event (an RSDB EventSetting row -> an event flow) plays the ocarina and asks whether it was the spot's song: `Dm_SY_Ocarina:PlayOcarinaFree`
  {MelodyType n, HasRecommendedMelody True} (the signs, Kakariko's windmill), then `GameSystemActor.EventQueryIsRecommendedMelody`, case 0 = it was. The
  spot's effect follows: a saved flag the room's logic reads (`GameDataActor.EventTriggerSetGameDataBool`: the Spirit Temple, the Water Temple tablets,
  the Royal Tomb), or the linked EventProxyRequestActor's EventBool (the Door of Time).
- Inside PlayOcarinaFree a warp song goes to the warp (OcarinaWarp) whether or not it was the spot's song, and a song that was not the spot's has its normal
  effect (Sun's Song turns the time, Epona's Song calls Epona) [files: Dm_SY_Ocarina]. So a warp song can't be listened for: Link is gone first.

HOW OURS IS BUILT (the same parts)
- A placed Song Spot is `TYPE` in the editor, drawn as a box (Scale = the box's half size, as the Hit Box). The build turns each into an actor of its own
  (`actor_name`): a pack made from Goron City's Saria's Song point (`OcarinaPoint_GoronCity_SariaSong`, the game's invisible song point made from
  OcarinaPoint_Base), with its own ReplaceEvent client (the box), its own ReplaceEventParam (our row; the spot's flag as InvalidGameData) and the game's
  ActorInfo / GameActorInfo / Tag rows of that point. The placement keeps scale 1 (the box is in the client, as in every game spot).
- One event file for the level (`flow_name`), an entry per spot: PlayOcarinaFree with the spot's song -> IsRecommendedMelody -> case 0: set the spot's
  saved flag (`spot_flag`). Its EventSetting row is a copy of Kakariko's windmill row (PlayStormSong_InWindmill: a song point's ReplaceEvent, FlowchartEvent).
- The Logic's When "Link plays a song here" (trigger.SONG) reads that flag (oot/signals.py), as "A flag is set" reads one. So the spot sets things off once
  and stays done, as the game's own spots that open something do.

Not seen in the game yet (experiments/logic_ingame.py song_* scenes are prepared, not run).
"""
import copy
import hashlib

TYPE = "OcarinaPoint_Base"      # (the editor's piece; the game places none of it [files: 0 placements], every one in a level is a Song Spot)
TEMPLATE = "OcarinaPoint_GoronCity_SariaSong"      # (the game's invisible song point: OcarinaPoint_Base + its own ReplaceEvent client and param [files])
ROW_FROM = "PlayStormSong_InWindmill"      # (a song point's ReplaceEvent row: StarterPos, FlowchartEvent [files])
TABLES = ("EventSetting", "GameAnalyzedEventInfo")
DEFAULT = "zelda"
MANY = 24      # (more Song Spots than this in one map: a warning. Not a measured limit; each spot is one more actor of the game's kind and one more pack)

# song -> (MelodyType, player name, plain note) [program enum table entries 30-43 + files: Dm_SY_Ocarina events 26-38, 77]
SONGS = {
    "zelda": (0, "Zelda's Lullaby", "The song of the Triforce marks, the Royal Tomb and the signs."),
    "epona": (1, "Epona's Song", "Played anywhere else it calls Epona; here it sets the spot off instead."),
    "saria": (2, "Saria's Song", "Played anywhere else Saria may talk; here it sets the spot off instead."),
    "sun": (3, "Sun's Song", "Here it sets the spot off and the time does not change."),
    "time": (4, "Song of Time", "The song of the Song of Time blocks and the Door of Time."),
    "storm": (5, "Song of Storms", "The song of the windmill and the hidden holes."),
    "scarecrow": (12, "Scarecrow's Song", "The song the player made up for the scarecrow. Only once Link has taught it to him."),
}
# the six warp songs: inside the game's ocarina event a warp song always warps Link (Dm_SY_Ocarina PlayOcarinaFree -> OcarinaWarp) [files]
WARP = {"minuet": (6, "Minuet of Forest"), "bolero": (7, "Bolero of Fire"), "serenade": (8, "Serenade of Water"), "requiem": (9, "Requiem of Spirit"),
        "nocturne": (10, "Nocturne of Shadow"), "prelude": (11, "Prelude of Light")}
WARP_WHY = "A warp song always warps Link away, wherever he plays it (the game's own ocarina event), so a Song Spot can't listen for it."

# the box: Scale = half the box, as the Hit Box (a 2 m box at scale 1)
BLOCK = {
    "floorAnchored": False, "turnAxes": "y", "type": TYPE, "unit": 2.0,
    "default": {"width": 5.0, "length": 5.0, "height": 3.0},
    "limits": {"width": [1.0, 40.0], "length": [1.0, 40.0], "height": [1.0, 20.0]},
    "scale": "scale = [width / 2, height / 2, length / 2]: the box is 2 m at scale 1; the build moves the size into the spot's own attention box and places it at scale 1",
    "origin": "the box's centre is its origin, as the game's song boxes reach each way from their point",
    "fires": "it fires once Link plays its song inside it; then it stays done",
    "proven": "files", "provenNote": "the game's own song points (Goron City, the Triforce marks) are built the same way; ours have not been tried in the game yet",
}
WIRE_NOTE = ("Pick a Song Spot: on once Link has played its song while standing in its box. It stays on (the spot's event sets a saved flag, as the game's "
             "Triforce marks do). Not tried in the game yet.")


def _h(*parts):
    return hashlib.blake2b("|".join(str(p) for p in parts).encode("utf8"), digest_size=5).hexdigest()


def actor_name(b, lay_id, h):
    """the spot's own actor (pack, rows, event row): the same every build of the same level"""
    from .build import mod_key
    return "ZMk_Song_" + _h(mod_key(b), lay_id, "%016x" % int(h))


def flow_name(b):
    from .build import mod_key
    return "ZMk_SongFlow_" + _h(mod_key(b))[:8]


def spot_flag(b, lay_id, h):
    """the saved Bool the spot's event sets and the Logic reads; also the spot's InvalidGameData. One function for both sides"""
    from . import savedflags
    return savedflags.flag_name(savedflags.key(b), "song/" + str(lay_id), "%016x" % int(h), 0)


def keep_flag(b, lay_id, h):
    """spot_flag, put in the game's table this build and said in the readout of a save"""
    from . import savedflags
    f = spot_flag(b, lay_id, h)
    if f not in b.saved_flags: b.saved_flags.append(f)
    savedflags.note(b, f, "song", f"song/{lay_id}/{int(h):016x}", "A Song Spot heard its song")
    return f


def song_of(b, lay_id, h):
    """the spot's song: what its card picked (oot/options.py `maker`, read as oot/multi.py state reads it), else DEFAULT"""
    return (getattr(b, "piece_state", None) or {}).get((lay_id, int(h)), {}).get("song", DEFAULT)


def box(scale, rotate=None):
    """(AttentionMax, AttentionMin) of a spot placed at `scale`: the half size each way, as Goron City's point has it [files]. The game's song box does not
    turn with its actor (IsEnableYRotation false in every game client), so a spot turned about the vertical gets the square box its turned box reaches"""
    import math
    s = [abs(float(v)) for v in (scale or [1.0, 1.0, 1.0])]
    ry = float((rotate or [0.0, 0.0, 0.0])[1])
    c, si = abs(math.cos(ry)), abs(math.sin(ry))
    half = {"X": round(c * s[0] + si * s[2], 4), "Y": s[1], "Z": round(si * s[0] + c * s[2], 4)}
    return dict(half), dict(half)


def finish(b, layouts, warn):
    """before the maps are written: each placed Song Spot becomes its own actor at scale 1, its box and song kept for `files` (b.song_spots)"""
    from .build import W
    from . import savedflags
    spots, per = [], {}
    for lay in layouts.values():
        for w in lay.rel:
            for a in lay.root[w].get("Actors", []) or []:
                if str(a.get("Gyaml")) != TYPE: continue
                h = int(a["Hash"])
                song = song_of(b, lay.id, h)
                if song not in SONGS:
                    why = WARP_WHY if song in WARP else f"'{song}' is not a song a Song Spot knows."
                    warn.append(W("error", "song-spot", why, set=lay.id, hash=h))
                    continue
                if not savedflags.enabled():
                    warn.append(W("error", "song-spot", "A Song Spot remembers its song with a saved flag, and saved flags are switched off.", set=lay.id, hash=h))
                    continue
                mx, mn = box(a.get("Scale"), a.get("Rotate"))
                name = actor_name(b, lay.id, h)
                spots.append({"set": lay.id, "hash": h, "actor": name, "song": song, "max": mx, "min": mn, "flag": keep_flag(b, lay.id, h)})
                a["Gyaml"] = name
                a.pop("Scale", None)
                per[lay.id] = per.get(lay.id, 0) + 1
    for s, n in per.items():
        if n > MANY: warn.append(W("warning", "song-spot-many", f"This map has {n} Song Spots. Each one is a live object of its own; up to {MANY} is fine.", set=s))
    b.song_spots = spots
    return spots


# ---------------------------------------------------------------------------------------------------- the files
_cache = {}


def _flow(game, name):
    from . import evfl
    key = (game.romfs, name)
    if key not in _cache: _cache[key] = evfl.read(game.read(f"Event/EventFlow/{name}.bfevfl.zs")[0])
    return _cache[key]


def _bymls(game):
    """{inner name: (version, root, bigEndian)} of the template's pack, and its dict id (read once a game)"""
    from .files import sarc_read
    key = (game.romfs, "pack")
    if key not in _cache:
        raw, did = game.read(f"Pack/Actor/{TEMPLATE}.pack.zs")
        files = dict(sarc_read(raw))
        _cache[key] = (files, did)
    return _cache[key]


OWN = {      # (the template's files that are Goron City's own: each is replaced by the spot's)
    "actor": f"Actor/{TEMPLATE}.engine__actor__ActorParam.bgyml",
    "sender": "Component/AttentionSenderParam/OcarinaPoint_GoronCity_Darunia.game__component__AttentionSenderParam.bgyml",
    "client": "Attention/ClientParam/Npc_Goron_Darunia_Child_Carpet_ReplaceEvent.game__attention__ClientParam.bgyml",
    "table": "GameParameter/GameParameterTable/OcarinaPoint_Darunia.engine__actor__GameParameterTable.bgyml",
    "param": "GameParameter/ReplaceEventParam/Npc_Goron_Darunia_Child.game__ocarina__ReplaceEventParam.bgyml",
}


def pack_files(game, spot):
    """{inner name: bytes} of a spot's pack: the template's, its Goron City files replaced by the spot's own"""
    from . import byml
    from .savegame import murmur3_32
    files, _ = _bymls(game)
    out = {k: v for k, v in files.items() if k not in OWN.values()}
    n = spot["actor"]
    paths = {"actor": f"Actor/{n}.engine__actor__ActorParam.bgyml",
             "sender": f"Component/AttentionSenderParam/{n}.game__component__AttentionSenderParam.bgyml",
             "client": f"Attention/ClientParam/{n}.game__attention__ClientParam.bgyml",
             "table": f"GameParameter/GameParameterTable/{n}.engine__actor__GameParameterTable.bgyml",
             "param": f"GameParameter/ReplaceEventParam/{n}.game__ocarina__ReplaceEventParam.bgyml"}

    def edit(key, fn):
        ver, root, be = byml.read(files[OWN[key]])
        root = copy.deepcopy(root)
        fn(root)
        out[paths[key]] = byml.write(root, ver, be)

    def actor(r):
        r["Components"]["AttentionSenderRef"] = "?" + paths["sender"]
        r["Components"]["GameParameterTableRef"] = "?" + paths["table"]

    def sender(r): r["ClientList"] = ["Work/" + paths["client"][:-len(".bgyml")] + ".gyml"]

    def client(r):
        c = r["CheckList"][0]["CheckTypeAreaBox"]
        for k, v in (("AttentionMax", spot["max"]), ("AttentionMin", spot["min"])):
            for ax in ("X", "Y", "Z"): c[k][ax] = float(v[ax])

    def table(r): r["Components"]["ReplaceEventParam"] = "?" + paths["param"]

    def param(r):
        ev = f"Work/Event/EventSetting/{n}.engine__event__EventSettingParam.gyml"
        r.clear()
        r.update({"EventName": ev, "EventNameForReplaceEvent": ev, "InvalidGameData": spot["flag"],
                  "InvalidGameDataHash": byml.U32(murmur3_32(spot["flag"])), "UseInvalidCondition": True})

    for key, fn in (("actor", actor), ("sender", sender), ("client", client), ("table", table), ("param", param)): edit(key, fn)
    return out


def flow_file(game, b, spots):
    """the level's song event file: one entry per spot, named as its actor -> EventFlowFile"""
    from . import evfl
    fc = evfl.Flowchart(flow_name(b))
    sign = _flow(game, "RepairCuttableSignboard").flowchart      # (event 0: SUB Dm_SY_Ocarina:PlayOcarinaFree; event 1: SW IsRecommendedMelody [files])
    spirit = _flow(game, "SageOfSpirit_FocusOnGimmick").flowchart      # (event 123: GameDataActor.EventTriggerSetGameDataBool [files])
    sub, sw, setf = sign.events[0], sign.events[1], spirit.events[123]
    assert sub.type == evfl.SUBFLOW and sub.entry == "PlayOcarinaFree" and sw.type == evfl.SWITCH, "the game's signboard flow changed"
    for a_from, ev in ((sign, sw), (spirit, setf)):
        a = copy.deepcopy(a_from.actors[ev.actor])
        a.actions, a.queries, a.entry_point = [], [], evfl.NONE
        fc.actors.append(a)
    gs, gd = fc.actors
    gs.queries.append(sign.actors[sw.actor].queries[sw.action])
    gd.actions.append(spirit.actors[setf.actor].actions[setf.action])
    assert gs.queries[0] == "EventQueryIsRecommendedMelody" and gd.actions[0] == "EventTriggerSetGameDataBool", "the game's song events changed"
    for sp in spots:
        first = len(fc.events)
        e1 = copy.deepcopy(sub)
        e1.name, e1.next = f"MkSong{first}", first + 1
        e1.params["MelodyType"] = SONGS[sp["song"]][0]
        e2 = evfl.Event(f"MkSong{first + 1}", evfl.SWITCH, actor=0, action=0, params=copy.deepcopy(sw.params), cases=[(0, first + 2)])
        p3 = copy.deepcopy(setf.params)
        p3["GameDataName"] = sp["flag"]
        e3 = evfl.Event(f"MkSong{first + 2}", evfl.ACTION, actor=1, action=0, params=p3)
        fc.events += [e1, e2, e3]
        evfl.add_entry_point(fc, sp["actor"], first)
    return evfl.EventFlowFile(fc.name, [fc])


def rows(game, table, b_flow, spots, base_rows=None):
    """the spots' rows of `table` (EventSetting, GameAnalyzedEventInfo): the windmill's row copied, its event the spot's entry; [] when the table has no such row"""
    from . import npc_pack
    rows_ = base_rows if base_rows is not None else npc_pack.read_table(game, table)[0]
    base = npc_pack.find_row(rows_, ROW_FROM)
    if base is None: return []
    if table == "EventSetting":
        return [npc_pack._copy(base, s["actor"], FlowchartFileName=f"Work/Event/EventFlow/{b_flow}.evfc", EntryPointName=s["actor"]) for s in spots]
    return [npc_pack._copy(base, s["actor"]) for s in spots]


def files(game, b, wanted=None):
    """[{path, data (decompressed), dict_id, original_size}]: each spot's pack, the actor tables with their rows, the event file and its rows, merged into
    what `wanted` already has for a table"""
    from . import byml, evfl, npc_pack, tags
    from .files import sarc_write
    spots = getattr(b, "song_spots", None) or []
    if not spots: return []
    _, did = _bymls(game)
    out = [{"path": f"Pack/Actor/{s['actor']}.pack.zs", "data": sarc_write(pack_files(game, s)), "dict_id": did, "original_size": None,
            "like": f"Pack/Actor/{TEMPLATE}.pack"} for s in spots]      # (its size-table entry: the template's, raised by what it grew, as young Dark Link's packs)
    have = dict(wanted or {})

    def merge(table, new):
        _, info = npc_pack.read_table(game, table)
        cur = have.get(info["path"])
        data = cur[0] if cur else game.read(info["path"])[0]
        ver, rows_, be = byml.read(data)
        ids = {str(r.get("__RowId")) for r in rows_}
        new = [r for r in new if r["__RowId"] not in ids]
        f = {"path": info["path"], "data": byml.write(npc_pack.insert_rows(rows_, new), ver, be) if new else data,
             "dict_id": cur[1] if cur else info["dictId"], "original_size": cur[2] if cur else info["size"], "rows": [r["__RowId"] for r in new]}
        have[info["path"]] = (f["data"], f["dict_id"], f["original_size"])
        out.append(f)

    ai_rows = npc_pack.read_table(game, "ActorInfo")[0]
    gai_rows = npc_pack.read_table(game, "GameActorInfo")[0]
    merge("ActorInfo", [npc_pack.actor_info_row(game, TEMPLATE, s["actor"], ai_rows) for s in spots])
    merge("GameActorInfo", [npc_pack.game_actor_info_row(game, TEMPLATE, s["actor"], gai_rows) for s in spots])
    out += tags.files(game, [(s["actor"], TEMPLATE) for s in spots], have)
    name = flow_name(b)
    out.append({"path": f"Event/EventFlow/{name}.bfevfl.zs", "data": evfl.write(flow_file(game, b, spots)),
                "dict_id": game.read("Event/EventFlow/RepairCuttableSignboard.bfevfl.zs")[1], "original_size": None})
    for t in TABLES:
        new = rows(game, t, name, spots)
        if new: merge(t, new)
    return out


def report(b):
    spots = getattr(b, "song_spots", None) or []
    return {"flow": flow_name(b), "spots": [{k: s[k] for k in ("set", "actor", "song", "flag")} | {"hash": f"0x{s['hash']:016x}"} for s in spots]} if spots else None

"""THE FOCUS CUTSCENE'S OWN EVENT ROW: the game's camera moment, with the world still running.

Seen in the game, 2026-11-15: the camera panned to the right thing and the jingle played, but the enemy did not appear until the camera
cutscene was over. The aim (a design decision): the enemy appears during the camera cutscene, so the camera watches it appear.

Why it waited, from the files:
  - our requester asks for the EventSetting row `DodongoCavern_Gimmick_SwitchShutter_Room12` (oot/multi.py CAMERA_EVENT). Its EventSettingComponentList is
    `FlowchartEvent`, whose one component is NonEventMemberSetting `AllPause`: every actor that is not in the event is paused until it ends. 662 of the game's rows use
    that list; `FocusOnGimmick_Basic`'s list (FlowchartWithIgnoreDissentPlay) inherits it. So what a wire does under a Focus cutscene (an enemy brought in, a gate)
    was held still until the shot was over, whatever our timer said (oot/ainb_gen.py CAMERA_LEAD: the signal starts the camera, the action follows 2 seconds later).
  - the game's own appear-in-shot moments get round it from inside their flow: the same flow file's `DodongoCavern_Gimmick_AppearLizalfos02_*` entries call
    `EventTriggerRequestCancelPause` on each Lizalfos they name. Our things are not named in the game's flow, so that way is not open to us.
  - the game's list `NoPauseEvent` (103 rows: the areas' arrival looks, Dm_DeathMtTrail_0000 ...) pauses nothing: NonEventMemberSetting `None`, and GameFunctionSetting
    `KeepWorldTimeRunning`.
So the build adds one row of its own, ROW: a copy of the Dodongo row (same flowchart, same entry: the camera on the Camera piece, Link turns, the jingle) with the
`NoPauseEvent` list, and a copy of its GameAnalyzedEventInfo row (the jingle's BGM name) under the same id. The requesters ask for ROW. Rows are only added (as the
characters' are, oot/npc_pack.py); the rest of each table stays byte-exact (tests/test_camera_row.py).

The shot from the flow: 15 frames, Link looks, 15, the camera moves for 60 (there at about 90), the requester's bool, 15, Link turns, 45, the jingle (waited out), 30.
The action comes CAMERA_LEAD (120) frames after the signal: about 30 frames after the camera is there, with the rest of the shot still to come.
Not seen in the game. While the shot plays, everything else moves too (an enemy near Link can still act)."""
from . import byml, multi, npc_pack

ROW = multi.CAMERA_ROW      # (build.CAMERA_MOMENTS: a camera moment, not a story scene)
SOURCE = multi.CAMERA_EVENT
NO_PAUSE_LIST = "Work/Event/EventSetting/EventSettingComponentList/NoPauseEvent.engine__event__EventSettingComponentList.gyml"
TABLES = ("EventSetting", "GameAnalyzedEventInfo")


def row(game, table, rows=None):
    """ROW for `table`: the Dodongo row copied, the EventSetting one with the `NoPauseEvent` list"""
    rows = rows if rows is not None else npc_pack.read_table(game, table)[0]
    src = npc_pack.find_row(rows, SOURCE)
    if src is None: raise ValueError(f"RSDB {table} has no row {SOURCE}")
    return npc_pack._copy(src, ROW, **({"EventSettingComponentList": NO_PAUSE_LIST} if table == "EventSetting" else {}))


def add_row(game, table, data):
    """a table's decompressed bytes (the game's, or as another writer left them: the characters') with ROW added when missing"""
    v, cur, be = byml.read(data)
    if any(r.get("__RowId") == ROW for r in cur): return data
    return byml.write(npc_pack.insert_rows(cur, [row(game, table)]), v, be)


def files(game, wanted=None):
    """[{path, data (decompressed), dict_id, original_size}]: both tables with ROW, on top of what `wanted` (build.py's {rel: (data, dict_id, original size)}) already
    has for them"""
    out = []
    for t in TABLES:
        _, info = npc_pack.read_table(game, t)
        rel = info["path"]
        have = (wanted or {}).get(rel)
        data = have[0] if have else game.read(rel)[0]
        out.append({"path": rel, "data": add_row(game, t, data), "dict_id": info["dictId"], "original_size": info["size"]})
    return out

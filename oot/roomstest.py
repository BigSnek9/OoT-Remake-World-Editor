"""TEST BUILDS ONLY: the dungeon room system in an outdoor map, for the room proof scenes of tasks/ROOMS_PLAN.md Step B
(experiments/rooms_ingame.py). OFF unless the environment says ZMAKER_ROOMS_TEST=1 AND the document has a `roomsTest` entry;
a normal build never reaches this file (tests/test_roomstest.py checks the default build is unchanged). Not an editor feature:
Step C builds the real one from what these scenes prove.

What it writes, each the game's own shape [files]:
  - the map's DungeonParam row (RSDB/DungeonParam.Product.111.rstbl) and its loose file (Scene/Component/DungeonParam/<name>), with the
    rooms asked for. <name> is the one the map's GameBancParam names (the child Desert Colossus names "DesertColossus_Adult": the two
    ages share one row, so a test build changes both);
  - Game/AdjacentRoomsInfo/<name>.game__AdjacentRoomsInfo.bgyml when rooms are joined: AdjacentRoomsInfo (the others) and
    ConnectedRoomInfo (with itself), as BottomOfTheWell's. [lead] the game loads it by the field ID, which the start sequence sets from
    the DungeonParam name (Sequence/OnLoadBancParam: SeqOneShotSetFieldID);
  - a room's group, as Death Mountain Crater's: an AiGroup in Static with Blackboards [DungeonRoom BlackboardInfo], Dynamic
    {DungeonRoomID: N} (none for room 0, as the crater's "Field" group), naming its DungeonRoomArea boxes. Its module: an
    ActorLogicAreaActor slot per box (the crater's own element, DeathMountainCrater_Common_aa0e), and for the test a
    HoldDungeonRoomQueryIsInCurrentRoom (InsideGanonCastle room 19's element) into a saved flag pair: the flag is on while
    Link's room is this group's room (TriggerGameDataSetBoolTrue on it, ...False on its inverse);
  - an "alive" group per listed enemy: its own logic-class slot (oot/brain.py), Logic_Alive into a saved flag pair: on while the
    enemy exists. Not the game's (a test readout);
  - "plain": the listed pieces lose DefaultDungeonRoomIndex and IsDungeonRoomCheckDisable after the build's room pass, so they stand
    as the game's own outdoor enemies do (no room keys at all: every enemy of Death Mountain Crater, a map with 4 rooms).

The document's entry (change ids are the document's own; boxes are plain `add` changes of DungeonRoomArea in Static):
  "roomsTest": {"set": "Area/Set", "rooms": [{"label": "Field", "env": "HotSpotRoom"}, ...],
                "joined": {"1": [1, 2], "2": [1, 2]}, "groups": [{"room": 1, "areas": ["a1", "a2"]}],
                "alive": ["s1"], "plain": ["k1"]}
"""
import os

from . import byml, savedflags
from .build import W, hexh, mod_key

ENV = "ZMAKER_ROOMS_TEST"
TABLE = "RSDB/DungeonParam.Product.111.rstbl.byml.zs"
PARAM = "Scene/Component/DungeonParam/%s.game__scene__DungeonParam.bgyml"
ADJACENT = "Game/AdjacentRoomsInfo/%s.game__AdjacentRoomsInfo.bgyml"
ENV_FILE = "Work/Scene/Component/DungeonRoomEnvParam/%s.game__scene__DungeonRoomEnvParam.gyml"
BLACKBOARD = "Component/Blackboard/BlackboardInfo/DungeonRoom.engine__component__BlackboardInfo.gyml"
AREA_FROM = ("DeathMountainCrater_Common_aa0e.logic.module.ainb", 0)      # (the crater's room 1 group: one ActorLogicAreaActor, Layer Player)
QUERY_FROM = ("InsideGanonCastle_Level_Room_19_Prefab_0139.logic.module.ainb", 4)      # (HoldDungeonRoomQueryIsInCurrentRoom: no inputs, IsInCurrentRoom out)


def on(doc):
    return os.environ.get(ENV) == "1" and bool((doc or {}).get("roomsTest"))


def param_name(game, scene):
    """the DungeonParam name the map's GameBancParam names, or None"""
    try:
        root = byml.read(game.read("Banc/GameBancParam/%s.game__banc__GameBancParam.bgyml" % scene)[0])[1]
    except Exception:
        return None
    p = str(root.get("DungeonParam") or "")
    return p.rsplit("/", 1)[-1].split(".")[0] or None


def flag(b, lay, key):
    fl = savedflags.flag_name(savedflags.key(b), lay.id, key, 0)
    if fl not in b.saved_flags: b.saved_flags.append(fl)
    savedflags.note(b, fl, "roomstest", key, "room test: " + key, lay)
    return fl


def _files(b, spec, scene):
    name = spec.get("param") or param_name(b.game, scene)
    if not name: raise ValueError("%s has no DungeonParam in its GameBancParam: give roomsTest.param" % scene)
    out = []
    rooms = spec.get("rooms")
    if rooms:
        raw, did = b.game.read(TABLE)
        ver, table, be = byml.read(raw)
        rows = [r for r in table if str(r.get("__RowId")) == name]
        full = [{"EnvConditionParam": [], "EnvParamFile": ENV_FILE % r["env"] if r.get("env") else "", "IsBossRoom": False, "IsHintEmpty": True,
                 "Label": str(r.get("label", "")), "LoopEvent": "", "RoomStep": []} for r in rooms]
        if rows: rows[0]["RoomParam"] = full
        else: table.append({"IsFieldData": True, "RoomParam": full, "__RowId": name})
        b.extra_files[TABLE] = (byml.write(table, ver, be), did, len(raw))
        loose = {"IsFieldData": True, "RoomParam": [dict({"EnvParamFile": ENV_FILE % r["env"]} if r.get("env") else {}, IsHintEmpty=True,
                                                         **({"Label": str(r["label"])} if r.get("label") else {})) for r in rooms]}
        rel = PARAM % name
        try: orig = len(b.game.read(rel)[0])
        except Exception: orig = None
        b.extra_files[rel] = (byml.write(loose, 7, False), None, orig)
        out.append("rooms test: %s has %d rooms (%s)" % (name, len(rooms), ", ".join("%d %s" % (i, r.get("env") or "-") for i, r in enumerate(rooms))))
    joined = spec.get("joined")
    if joined:
        conn = [{"From": int(k), "To": sorted({int(x) for x in v} | {int(k)})} for k, v in sorted(joined.items(), key=lambda kv: int(kv[0]))]
        adj = [{"From": c["From"], "To": [x for x in c["To"] if x != c["From"]]} for c in conn]
        rel = ADJACENT % name
        try: orig = len(b.game.read(rel)[0])
        except Exception: orig = None
        b.extra_files[rel] = (byml.write({"AdjacentRoomsInfo": [a for a in adj if a["To"]], "ConnectedRoomInfo": conn}, 7, False), None, orig)
        out.append("rooms test: %s joined rooms %s" % (name, conn))
    return out


def _module(b, name, areas, flag_name):
    """a room group's module: an AreaActor slot per box, and the in-room query into the flag pair -> (bytes, rel)"""
    from . import ainb, ainb_edit as ed, ainb_gen as ag
    gl = os.path.join(b.game.folder, "romfs", "Logic")
    new = ag._read(gl, ag.BASE_FROM)
    specs = []
    src = ag._read(gl, AREA_FROM[0])
    for inst in areas:
        s = ag.import_spec(new, src, ed.decompose(src)[AREA_FROM[1]])
        if ed.element_name(new, s) != "ActorLogicAreaActor": raise ValueError("proto of the room box is %s" % ed.element_name(new, s))
        ag._strip(new, s)
        ed.set_prop_string(new, s, "InstanceName", inst)
        specs.append(s)
    if flag_name:
        q = ag._read(gl, QUERY_FROM[0])
        s = ag.import_spec(new, q, ed.decompose(q)[QUERY_FROM[1]])
        if ed.element_name(new, s) != "HoldDungeonRoomQueryIsInCurrentRoom": raise ValueError("proto of the room query is %s" % ed.element_name(new, s))
        s.qrank = s.mrank = None
        specs.append(s)
        here = (len(specs) - 1, "IsInCurrentRoom")
        ag.flag_write(gl, new, specs, here, flag_name)
        ag.flag_clear(gl, new, specs, ag.invert(gl, new, specs, here), flag_name)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name


def _alive_module(b, name, t, inst, flag_name):
    from . import ainb_edit as ed, ainb_gen as ag, brain
    gl = os.path.join(b.game.folder, "romfs", "Logic")
    new = ag._read(gl, ag.BASE_FROM)
    cls = brain.logic_class(b.game, t)
    specs = [ag.class_slot(gl, new, cls, brain.CLASS_PROTOS[cls], inst, brain.DRIVES.get(cls, {}))]
    ag.flag_write(gl, new, specs, (0, "Logic_Alive"), flag_name)
    ag.flag_clear(gl, new, specs, ag.invert(gl, new, specs, (0, "Logic_Alive")), flag_name)
    ed.compose(new, specs)
    new.words[1] = new.add_string("%s.logic.module" % name)
    return new.build(), "Logic/%s.logic.module.ainb" % name, cls


def _name(b, lay, key):
    import hashlib
    return "RoomTest_" + hashlib.blake2b(f"{mod_key(b)}/{lay.id}/{key}".encode(), digest_size=4).hexdigest()


def apply(b, doc, layouts, made, warn):
    """after all changes, before the per-set passes: the files and groups of doc["roomsTest"] -> log lines"""
    if not on(doc): return []
    spec = doc["roomsTest"]
    sid = "/".join(b.set_id(spec.get("set")))
    lay = layouts.get(sid)
    if lay is None or "Static" not in lay.root:
        warn.append(W("error", "bad-change", "roomsTest: %s is not a set of this build with a Static layout" % sid))
        return []
    out = _files(b, spec, sid.split("/")[1])
    for g in spec.get("groups") or []:
        room = int(g["room"])
        insts = []
        for cid in g.get("areas") or []:
            h = made.get(cid)
            w, a = lay.find(h) if h is not None else (None, None)
            if a is None or w != "Static" or str(a.get("Gyaml")) != "DungeonRoomArea":
                warn.append(W("error", "bad-change", "roomsTest: %s is not a DungeonRoomArea in Static" % cid, change=cid, set=sid)); continue
            insts.append(("DungeonRoomArea_" + hexh(h)[-4:], h))
        key = "roomstest/in%d" % room
        fl = flag(b, lay, key) if g.get("flag", True) else None
        mod = _name(b, lay, "room%d" % room)
        data, rel = _module(b, mod, [i for i, _ in insts], fl)
        b.extra_files[rel] = (data, None, None)
        gh = b.fresh_hash(lay, "roomstest#room%d" % room, made)
        made["roomstest#room%d" % room] = gh
        grp = {"Blackboards": [BLACKBOARD], "Hash": byml.U64(gh), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mod, mod),
               "References": [{"Id": i, "Path": i, "Reference": byml.U64(h)} for i, h in insts]}
        if room: grp["Dynamic"] = {"DungeonRoomID": room}
        lay.root["Static"].setdefault("AiGroups", []).append(grp)
        out.append("rooms test: room %d group (%d boxes, module %s, flag %s)" % (room, len(insts), mod, fl))
    for cid in spec.get("alive") or []:
        h = made.get(cid)
        w, a = lay.find(h) if h is not None else (None, None)
        if a is None or w != "Static":
            warn.append(W("error", "bad-change", "roomsTest alive: %s is not a piece in Static (add it with file Static, controller false)" % cid, change=cid, set=sid)); continue
        fl = flag(b, lay, "roomstest/alive/%s" % cid)
        inst = "Target_" + hexh(h)[-6:]
        mod = _name(b, lay, "alive/%s" % cid)
        data, rel, cls = _alive_module(b, mod, str(a["Gyaml"]), inst, fl)
        b.extra_files[rel] = (data, None, None)
        gh = b.fresh_hash(lay, "roomstest#alive/%s" % cid, made)
        made["roomstest#alive/%s" % cid] = gh
        lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(gh), "Logic": "Logic/Module/%s/%s.logic.module.ain" % (mod, mod),
                                                              "References": [{"Id": inst, "Path": inst, "Reference": byml.U64(h)}]})
        out.append("rooms test: %s %s alive -> %s (%s)" % (a["Gyaml"], hexh(h), fl, cls))
    warn.append(W("info", "rooms-test", "A rooms test build (ZMAKER_ROOMS_TEST=1): never a level to keep.", set=sid))
    return out


def finish(b, doc, layouts, made):
    """after the per-set passes: the `plain` pieces lose their room keys -> log lines"""
    if not on(doc): return []
    spec = doc["roomsTest"]
    lay = layouts.get("/".join(b.set_id(spec.get("set"))))
    out = []
    for cid in spec.get("plain") or []:
        h = made.get(cid)
        a = lay.find(h)[1] if lay is not None and h is not None else None
        if a is None: continue
        d = a.get("Dynamic")
        if isinstance(d, dict):
            for k in ("DefaultDungeonRoomIndex", "IsDungeonRoomCheckDisable"): d.pop(k, None)
            if not d: a.pop("Dynamic")
        out.append("rooms test: %s plain (no room keys)" % cid)
    return out

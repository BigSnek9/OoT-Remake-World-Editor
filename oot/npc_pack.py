"""Offline writers for a custom character's game files: the actor pack clone, its schedule, and its rows in the game's
RSDB tables. `oot/npc.py` (`npc.build`, `npc.validate`) calls it. The event flow and
the message files are written elsewhere (`oot/evfl.py`, `oot/msbt.py`).

Nothing here launches the game or writes into romfs\\, mods\\ or bin\\: every writer returns bytes (as the game stores
them) plus the entry mods\\zz_SizeTable\\size_table.py needs, and `write_files` puts them under an output folder only.
EVERYTHING HERE IS UNTESTED IN GAME until a run in the game says otherwise.

What a character is made of (see NPC_FINDINGS.md section 5):
  Pack/Actor/<type>.pack.zs            the base's pack, its root ActorParam renamed, AIScheduleRef -> the new schedule
  Component/AIScheduleParam/<type>.game__component__AIScheduleParam.bgyml   (loose, not compressed) DefaultSchedule
                                       only: stand and play one animation; talking starts the row <type>_T
  RSDB/EventSetting       row <type>_T            copied from the base's talk row, flowchart -> <type>.evfc
  RSDB/GameAnalyzedEventInfo row <type>_T         copied from the same row (it lists the sub-flows a flow calls)
  RSDB/ActorInfo          row <type>              copied from the base's row
  RSDB/GameActorInfo      row <type>              copied from the base's row
  (oot/evfl.py) Event/EventFlow/<type>.bfevfl.zs and EventFlowMsg/<type>.msbt in the 16 Mals archives

Facts this rests on (checked on the files, 2026-11-11):
  - All 8,373 actor packs rebuild byte-identically with oot.files.sarc_write (8-byte alignment, nodes by name hash);
    so do their root ActorParam files with the BYML writer below. The zstd bytes differ (other compressor settings),
    the decompressed bytes do not.
  - RSDB rows are sorted by __RowId in byte order (EventSetting, ActorInfo, GameActorInfo, GameAnalyzedEventInfo); a
    new row goes where that order puts it, so every existing row keeps its place relative to the others.
  - oot.byml.write rebuilds every readable BYML file of the game byte-identically (all RSDB tables included); a row
    copied from a base row keeps that row's child order (byml.Node), new keys fall back to case-insensitive order.
  - Schedule ActionType values are murmur3 hashes of "Action1".."Action10", "Wander1", "Sleep1" (one unresolved:
    1492167251): Action<N> goes with the placement's AnchorAction<N> link. 303 of 972 schedule entries leave it out.
"""
import os
import re
import threading
import zlib

from . import byml
from .byml import U32
from .evfl import murmur3
from .files import Game, sarc_read, sarc_write

NAME_MAX = 64
TAG_MAX = 16
ID_RE = re.compile(r"[A-Za-z0-9]{1,8}")
AGE_RE = re.compile(r"(.+?)(_Child|_Adult)?")
ON_TALK_PARENT = "Work/AISchedule/OnPlayerTalk/OnPlayerTalkBase.game__aischedule__OnPlayerTalk.gyml"
ON_TALK_TYPE = "game__aischedule__OnPlayerTalk"
SCHEDULE_MODEL = "Npc_Zora_009_Adult"   # (the schedule copied: one "Always" entry, two animation keys, one talk entry)
TABLES = ("EventSetting", "GameAnalyzedEventInfo", "ActorInfo", "GameActorInfo")


class PackError(ValueError):
    """code (the build's problem codes where one fits), message, and extra fields"""
    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


# ----------------------------------------------------------------------------------------------------- BYML writer
def byml_write(root, version=7, big_endian=False):
    """oot.byml.write (kept under this name for callers of the first version, which carried its own copy)"""
    return byml.write(root, version, big_endian)


# ------------------------------------------------------------------------------------------------------- names
def tag_of(mod_name):
    """the mod name with everything but A-Za-z0-9 removed, at most 16 characters"""
    t = re.sub(r"[^A-Za-z0-9]", "", str(mod_name or ""))[:TAG_MAX]
    if not t: raise PackError("char.name.tag", f"the mod name {mod_name!r} has no letters or digits to name characters by")
    return t


def derive_names(mod_name, char_id, base):
    """every game name a character gets, from mod name + character id + base type (no check against the game):
    type = <base without _Child/_Adult>_<tag><id><the base's _Child/_Adult>"""
    if not isinstance(char_id, str) or not ID_RE.fullmatch(char_id):
        raise PackError("char.id", f"character id {char_id!r}: 1 to 8 letters or digits")
    if not isinstance(base, str) or not re.fullmatch(r"[A-Za-z0-9_]+", base):
        raise PackError("char.base", f"base {base!r} is not an actor type name")
    stem, age = AGE_RE.fullmatch(base).groups()
    t = f"{stem}_{tag_of(mod_name)}{char_id}{age or ''}"
    row = t + "_T"
    return {
        "type": t,
        "pack": f"Pack/Actor/{t}.pack.zs",
        "actorParam": f"Actor/{t}.engine__actor__ActorParam.bgyml",
        "schedule": f"Component/AIScheduleParam/{t}.game__component__AIScheduleParam.bgyml",
        "eventRow": row,
        "eventSetting": f"Work/Event/EventSetting/{row}.engine__event__EventSettingParam.gyml",
        "flow": f"Event/EventFlow/{t}.bfevfl.zs",
        "flowRef": f"Work/Event/EventFlow/{t}.evfc",
        "msbt": f"EventFlowMsg/{t}.msbt",
        "messageId": f"EventFlowMsg/{t}:",   # (+ a label: Talk_00, ...)
    }


class _Known:
    """the names the game already uses (lowercase: the game's folders are case-insensitive on Windows)"""
    _lock = threading.Lock()
    _cache = {}

    @classmethod
    def of(cls, game):
        with cls._lock:
            k = os.path.normcase(os.path.abspath(game.romfs))
            if k not in cls._cache: cls._cache[k] = cls(game)
            return cls._cache[k]

    def __init__(self, game):
        def ls(rel, suffix):
            d = game.path(rel)
            return {f[:-len(suffix)].lower() for f in os.listdir(d) if f.lower().endswith(suffix.lower())} if os.path.isdir(d) else set()
        self.packs = ls("Pack/Actor", ".pack.zs")
        self.schedules = ls("Component/AIScheduleParam", ".game__component__AIScheduleParam.bgyml")
        try:   # (quest-step overrides: <Step>_<Actor>.game__component__AIScheduleParam.bgyml)
            self.schedules |= {os.path.basename(n).split(".")[0].lower()
                               for n in sarc_read(game.read("Pack/AIScheduleParam.pack.zs")[0])}
        except OSError:
            pass
        self.flows = ls("Event/EventFlow", ".bfevfl.zs")
        self.rows = {t: {r["__RowId"].lower() for r in read_table(game, t)[0]} for t in TABLES}
        try:
            from .msbt import mals_path
            self.msbt = {n[len("EventFlowMsg/"):-len(".msbt")].lower() for n in sarc_read(game.read(mals_path("USen"))[0])
                         if n.startswith("EventFlowMsg/") and n.endswith(".msbt")}
        except (OSError, ImportError):
            self.msbt = set()


def name_problems(game, names, char_id=None):
    """problems (README 2.2 shape, plus "character" and "name") for names that already exist in the game or are too
    long; [] when all are free"""
    k = _Known.of(game)
    t, lt, lr = names["type"], names["type"].lower(), names["eventRow"].lower()
    out = []

    def p(code, msg, name):
        out.append({"level": "blocks", "code": code, "message": msg, "change": None, "set": None, "hash": None,
                    "character": char_id, "name": name})
    for n in (t, names["eventRow"]):
        if len(n) > NAME_MAX: p("char.name.long", f"{n} is {len(n)} characters long (at most {NAME_MAX}): shorten the "
                                "mod name or the character id", n)
    checks = [(lt in k.packs, "an actor pack", names["pack"]),
              (lt in k.schedules, "a schedule file", names["schedule"]),
              (lt in k.flows, "an event flow", names["flow"]),
              (lt in k.msbt, "a message file", names["msbt"]),
              (lt in k.rows["ActorInfo"] or lt in k.rows["GameActorInfo"], "an ActorInfo row", t),
              (lr in k.rows["EventSetting"] or lr in k.rows["GameAnalyzedEventInfo"], "an EventSetting row", names["eventRow"])]
    for hit, what, name in checks:
        if hit: p("char.name.exists", f"the game already has {what} named {name}: pick another character id", name)
    return out


def new_names(game, mod_name, char_id, base):
    """derive_names, refused (PackError "char.name.exists" / "char.name.long", with .extra["problems"]) when any of
    them already exists in the game or is too long"""
    names = derive_names(mod_name, char_id, base)
    probs = name_problems(game, names, char_id)
    if probs: raise PackError(probs[0]["code"], "; ".join(q["message"] for q in probs), problems=probs)
    return names


# ------------------------------------------------------------------------------------------------- size entries
_restbl_cache = {}


def size_entry(game, path, size, original_size=None, like=None):
    """The entry size_table.py needs for one file, in oot.build's report shape: {key, listed, entry, size,
    original_size, raised_to} plus "new" and, for a new file, "like" (the file it was made from) and a note."""
    from .build import _restbl
    k = os.path.normcase(os.path.abspath(game.romfs))
    if k not in _restbl_cache: _restbl_cache[k] = _restbl(game)
    crc, names = _restbl_cache[k]

    def lookup(p):
        key = p[:-3] if p.endswith(".zs") else p
        return key, names.get(key, crc.get(zlib.crc32(key.encode())))
    r32 = lambda n: (n + 31) & ~31
    key, old = lookup(path)
    e = {"key": key, "listed": old is not None, "entry": old, "size": size, "original_size": original_size,
         "new": original_size is None, "raised_to": None}
    if old is not None:
        want = old + max(0, r32(size) - r32(original_size)) if original_size is not None else r32(size) + 0x400
        e["raised_to"] = want if want > old else None
    elif original_size is None:
        lk, lold = lookup(like) if like else (None, None)
        e["like"] = None
        if lk:   # (what an entry would be by the file it was made from: its entry + the growth, as size_table.py raises)
            try:
                lsize = len(game.read(like)[0])
            except OSError:
                lsize = None
            e["like"] = {"key": lk, "entry": lold, "size": lsize,
                         "suggested": lold + r32(size) - r32(lsize) if lold is not None and lsize is not None else None}
        e["note"] = ("new file: the game's size table does not list it, and size_table.py leaves unlisted files to the "
                     "game; whether the game needs an entry for it is untested in game")
    return e


def _file(game, path, data, size, original_size=None, like=None):
    return {"path": path, "data": data, "size": size, "original_size": original_size,
            "sizeTable": size_entry(game, path, size, original_size, like)}


# ------------------------------------------------------------------------------------------------- 1. actor pack
def pack_roundtrip(game, actor):
    """True when Pack/Actor/<actor>.pack.zs and its root ActorParam rebuild byte-identically (decompressed)"""
    raw, _ = game.read(f"Pack/Actor/{actor}.pack.zs")
    arc = sarc_read(raw)
    if sarc_write(arc) != raw: return False
    ap = arc.get(f"Actor/{actor}.engine__actor__ActorParam.bgyml")
    if ap is None: return True
    v, root, be = byml.read(ap)
    return byml_write(root, v, be) == ap


def clone_pack(game, base, new, schedule=None):
    """Pack/Actor/<new>.pack.zs: the base's pack with its root Actor/<base>.engine__actor__ActorParam.bgyml renamed to
    the new name and its Components.AIScheduleRef pointing at `schedule` (a romfs path, e.g. names["schedule"]);
    everything else as the base has it. Returns the file dict {path, data (compressed as the game's), size, sizeTable}.
    (Tried 2026-11-15 and taken out: a root written flat on the family's "..._Default" person, without the base's own brain, senses and event
    parts. In the game the copy then did not appear at all, where this plain rename stands and talks: seen in two quiet boots.)"""
    rel = f"Pack/Actor/{base}.pack.zs"
    if not os.path.isfile(game.path(rel)): raise PackError("char.base", f"there is no actor pack for {base}")
    raw, did = game.read(rel)
    arc = sarc_read(raw)
    old_key, new_key = f"Actor/{base}.engine__actor__ActorParam.bgyml", f"Actor/{new}.engine__actor__ActorParam.bgyml"
    if old_key not in arc: raise PackError("char.base", f"{rel} has no {old_key}")
    if any(k.lower() == new_key.lower() for k in arc): raise PackError("char.name.exists", f"{rel} already holds {new_key}")
    v, root, be = byml.read(arc[old_key])
    if schedule is not None:
        comps = root.setdefault("Components", {})
        if not isinstance(comps, dict): raise PackError("char.base", f"{old_key}: Components is not a dictionary")
        comps["AIScheduleRef"] = "?" + schedule
    files = {(new_key if k == old_key else k): d for k, d in arc.items()}
    files[new_key] = byml_write(root, v, be)
    data = sarc_write(files)
    return _file(game, f"Pack/Actor/{new}.pack.zs", game.compress(data, did), len(data), like=rel)


# --------------------------------------------------------------------------------------------------- 2. schedule
def schedule_root(event_row, idle="Wait", action_type=None, conditional=()):
    """the schedule as Python values: one DefaultSchedule entry (always; play `idle` on arrival and while waiting) and
    one OnPlayerTalk entry starting the EventSetting row `event_row`. Laid out as Npc_Zora_009_Adult's (which has no
    ActionType); `action_type` ("Action1", "Wander1", ...) adds one, as Npc_Kokiri_002_Child's "Action1".
    `conditional`: [{"flag", "reverse"?, "eventRow"}] -> `ConditionalSchedule`, the game's own way to have a character
    say something else once a flag is set (336 entries in its 315 schedules; `IsReverseCondition` on 57): each entry
    stands and plays the same `idle`, and its OnPlayerTalk starts that entry's own EventSetting row. Not seen in the game."""
    if not isinstance(idle, str) or not idle: raise PackError("char.anim", "the idle animation must be an AS command name")
    if action_type and not re.fullmatch(r"(Action(10|[1-9])|Wander1|Sleep1)", action_type):
        raise PackError("char.schedule", f"action type {action_type!r}: Action1..Action10, Wander1 or Sleep1")

    def act():
        entry = {"ActionTimeDivision": U32(murmur3("Always")), "Setting": {"ArrivalAS": idle, "WaitArrivalAS": idle}}
        if action_type: entry["ActionType"] = U32(murmur3(action_type))
        return [entry]

    def talk(row):
        return [{"$parent": ON_TALK_PARENT, "$type": ON_TALK_TYPE, "EventName": f"Work/Event/EventSetting/{row}.engine__event__EventSettingParam.gyml"}]
    root = {"DefaultSchedule": {"ActionSchedule": act(), "EventEntry": talk(event_row)}}
    conds = []
    for c in conditional or ():
        if not isinstance(c.get("flag"), str) or not c["flag"]: raise PackError("char.when.flag", "a conditional schedule needs a flag name")
        e = {"ActionSchedule": act(), "ConditionFlag": c["flag"], "EventEntry": talk(c["eventRow"])}
        if c.get("reverse"): e["IsReverseCondition"] = True
        conds.append(e)
    if conds: root["ConditionalSchedule"] = conds
    return root


def schedule(game, names, idle="Wait", action_type=None, conditional=()):
    """Component/AIScheduleParam/<type>.game__component__AIScheduleParam.bgyml (loose and uncompressed, as the game's
    are): see schedule_root. Returns the file dict."""
    data = byml_write(schedule_root(names["eventRow"], idle, action_type, conditional), 7)
    like = f"Component/AIScheduleParam/{SCHEDULE_MODEL}.game__component__AIScheduleParam.bgyml"
    return _file(game, names["schedule"], data, len(data), like=like)


# ------------------------------------------------------------------------------------------------ 3. table rows
def table_path(game, table):
    """RSDB/<table>.Product.<n>.rstbl.byml.zs (the version number read from the folder)"""
    d = game.path("RSDB")
    hits = sorted(f for f in os.listdir(d) if f.startswith(table + ".") and f.endswith(".rstbl.byml.zs"))
    if len(hits) != 1: raise PackError("char.table", f"expected one RSDB/{table}.*.rstbl.byml.zs, found {hits}")
    return "RSDB/" + hits[0]


def read_table(game, table):
    """(rows, info) for an RSDB table; info = {path, version, bigEndian, dictId, size} (size decompressed)"""
    rel = table_path(game, table)
    raw, did = game.read(rel)
    v, rows, be = byml.read(raw)
    if not isinstance(rows, list): raise PackError("char.table", f"{rel} is not a list of rows")
    return rows, {"path": rel, "version": v, "bigEndian": be, "dictId": did, "size": len(raw)}


def find_row(rows, row_id):
    for r in rows:
        if r.get("__RowId") == row_id: return r
    return None


def talk_row(game, base):
    """the EventSetting row the base's own schedule starts when the player talks to it (DefaultSchedule first, then
    the conditional ones in order); else a row "<base>_..._T" whose flowchart is the base's with entry "Talk"; else None"""
    p = game.path(f"Component/AIScheduleParam/{base}.game__component__AIScheduleParam.bgyml")
    if os.path.isfile(p):
        with open(p, "rb") as f: root = byml.read(f.read())[1]
        for s in [root.get("DefaultSchedule") or {}] + list(root.get("ConditionalSchedule") or []):
            for ev in (s.get("EventEntry") or []) if isinstance(s, dict) else []:
                m = re.fullmatch(r"Work/Event/EventSetting/(.+)\.engine__event__EventSettingParam\.gyml", str(ev.get("EventName", "")))
                if ev.get("$type") == ON_TALK_TYPE and m: return m.group(1)
    rows, _ = read_table(game, "EventSetting")
    flow = f"Work/Event/EventFlow/{base}.evfc"
    for r in rows:
        if r.get("FlowchartFileName") == flow and r.get("EntryPointName") == "Talk" and r["__RowId"].endswith("_T"):
            return r["__RowId"]
    return None


def _copy(row, row_id, **changes):
    out = byml.Node()
    out.order = getattr(row, "order", None)   # (the base row's child order, so the copy is laid out as it is)
    for k, v in row.items(): out[k] = changes.pop(k) if k in changes else v
    out.update(changes)
    out["__RowId"] = row_id
    return out


def actor_info_row(game, base, new, rows=None, model=None):
    """ActorInfo row <new>, copied from <base>'s; its ActorName (present on 1,028 rows) becomes <new> only when it
    named the base itself (518 rows name another actor, e.g. a variant's shared one: kept).
    (Tried 2026-11-15: giving every character its own ActorName. It did not stop the crash it was tried for, and is not seen to help: left as it was.)"""
    rows = rows if rows is not None else read_table(game, "ActorInfo")[0]
    r = find_row(rows, base)
    if r is None: raise PackError("char.base", f"RSDB ActorInfo has no row {base}")
    ch = {"ActorName": new} if r.get("ActorName") == base else {}
    if model and "ModelProjectName" in r: ch["ModelProjectName"] = model      # (a recoloured enemy: the model file stem is ours; FmdbName, the model inside the file, stays)
    return _copy(r, new, **ch)


def game_actor_info_row(game, base, new, rows=None):
    """GameActorInfo row <new>, copied from <base>'s (it lists every actor, NPCs included)"""
    rows = rows if rows is not None else read_table(game, "GameActorInfo")[0]
    r = find_row(rows, base)
    if r is None: raise PackError("char.base", f"RSDB GameActorInfo has no row {base}")
    return _copy(r, new)


def event_setting_row(game, base_row, names, entry="Talk", rows=None):
    """EventSetting row <type>_T, copied from `base_row` (see talk_row) with FlowchartFileName -> the character's
    flowchart and EntryPointName -> `entry`"""
    rows = rows if rows is not None else read_table(game, "EventSetting")[0]
    r = find_row(rows, base_row)
    if r is None: raise PackError("char.base", f"RSDB EventSetting has no row {base_row}")
    return _copy(r, names["eventRow"], FlowchartFileName=names["flowRef"], EntryPointName=entry)


def analyzed_event_row(game, base_row, names, subflows=None, rows=None):
    """GameAnalyzedEventInfo row <type>_T, copied from `base_row`'s; `subflows` (the flowchart names the new flow
    calls, e.g. ["InitTalk", "NpcCommon"]) replaces its SubFlowList when given. Every EventSetting row but one has
    such a row; what the game uses it for is not known (presumably preloading the sub-flows)."""
    rows = rows if rows is not None else read_table(game, "GameAnalyzedEventInfo")[0]
    r = find_row(rows, base_row)
    if r is None: raise PackError("char.base", f"RSDB GameAnalyzedEventInfo has no row {base_row}")
    ch = {} if subflows is None else {"SubFlowList": [str(s) for s in subflows]}
    return _copy(r, names["eventRow"], **ch)


def insert_rows(rows, new_rows):
    """rows with new_rows inserted where the byte order of __RowId puts them (the existing rows keep their order);
    refuses a row id that is already there (ignoring case)"""
    have = {r["__RowId"].lower() for r in rows}
    out = list(rows)
    for n in sorted(new_rows, key=lambda r: r["__RowId"].encode()):
        rid = n["__RowId"]
        if rid.lower() in have: raise PackError("char.name.exists", f"a row {rid} is already in the table")
        have.add(rid.lower())
        lo, hi, key = 0, len(out), rid.encode()
        while lo < hi:
            mid = (lo + hi) // 2
            if out[mid]["__RowId"].encode() < key: lo = mid + 1
            else: hi = mid
        out.insert(lo, n)
    return out


def table_file(game, table, new_rows, rows=None, info=None):
    """the RSDB table with new_rows added (insert_rows), encoded and compressed as the game's. Returns the file dict
    plus "rows": the row ids added."""
    if rows is None or info is None: rows, info = read_table(game, table)
    data = byml_write(insert_rows(rows, new_rows), info["version"], info["bigEndian"])
    f = _file(game, info["path"], game.compress(data, info["dictId"]), len(data), info["size"])
    f["rows"] = [r["__RowId"] for r in new_rows]
    return f


# ------------------------------------------------------------------------------------------- 4. all of a mod's
def character_files(game, mod_name, chars):
    """Every file this module writes for a mod's characters. `chars`: [{"id", "base", "idle"?: "Wait",
    "actionType"?: None, "talkRow"?: (found by talk_row), "entry"?: "Talk", "subflows"?: None}].
    Returns {"names": {id: names}, "files": [file dicts], "sizeTable": [entries], "problems": [...]}; with any
    problem, "files" is empty (nothing half-made). The shared tables appear once, with every character's rows."""
    names, files, probs, rows = {}, [], [], {t: [] for t in TABLES}
    tables = {t: read_table(game, t) for t in TABLES}
    seen = {}
    for c in chars:
        cid = c.get("id")
        try:
            n = derive_names(mod_name, cid, c.get("base"))
        except PackError as e:
            probs.append({"level": "blocks", "code": e.code, "message": e.message, "change": None, "set": None,
                          "hash": None, "character": cid})
            continue
        if n["type"].lower() in seen:
            probs.append({"level": "blocks", "code": "char.id", "message": f"characters {seen[n['type'].lower()]} and "
                          f"{cid} get the same name {n['type']} (ids differing only in case)", "change": None,
                          "set": None, "hash": None, "character": cid})
            continue
        seen[n["type"].lower()] = cid
        p = name_problems(game, n, cid)
        if p:
            probs += p
            continue
        names[cid] = n
        try:
            base = c["base"]
            trow = c.get("talkRow") or talk_row(game, base)
            if not trow: raise PackError("char.base", f"{base} has no talk event to copy the EventSetting row from "
                                         "(pass talkRow)")
            files.append(clone_pack(game, base, n["type"], n["schedule"]))
            # (`variants`: more speech for later in the story, [{"flag", "reverse"?, "eventRow", "flowRef", "entry"?, "subflows"?}]: a
            # conditional schedule entry each, and its own EventSetting and GameAnalyzedEventInfo rows, copies of the same talk row)
            variants = c.get("variants") or []
            for v in variants:
                if len(v["eventRow"]) > NAME_MAX: raise PackError("char.name.long", f"{v['eventRow']} is longer than {NAME_MAX} characters")
            files.append(schedule(game, n, c.get("idle") or "Wait", c.get("actionType"),
                                  [{"flag": v["flag"], "reverse": bool(v.get("reverse")), "eventRow": v["eventRow"]} for v in variants]))
            rows["EventSetting"].append(event_setting_row(game, trow, n, c.get("entry") or "Talk", tables["EventSetting"][0]))
            rows["GameAnalyzedEventInfo"].append(analyzed_event_row(game, trow, n, c.get("subflows"),
                                                                    tables["GameAnalyzedEventInfo"][0]))
            for v in variants:
                vn = dict(n, eventRow=v["eventRow"], flowRef=v["flowRef"])
                rows["EventSetting"].append(event_setting_row(game, trow, vn, v.get("entry") or "Talk", tables["EventSetting"][0]))
                rows["GameAnalyzedEventInfo"].append(analyzed_event_row(game, trow, vn, v.get("subflows"), tables["GameAnalyzedEventInfo"][0]))
            rows["ActorInfo"].append(actor_info_row(game, base, n["type"], tables["ActorInfo"][0]))
            rows["GameActorInfo"].append(game_actor_info_row(game, base, n["type"], tables["GameActorInfo"][0]))
        except PackError as e:
            probs.append({"level": "blocks", "code": e.code, "message": e.message, "change": None, "set": None,
                          "hash": None, "character": cid})
    if not probs and names:
        for t in TABLES: files.append(table_file(game, t, rows[t], *tables[t]))
        from . import tags   # (the Tag table: each character keeps its base's tags)
        for f in tags.files(game, [(n["type"], c["base"]) for c, n in ((c, names[c["id"]]) for c in chars if c.get("id") in names)]):
            data = f["data"]
            nf = _file(game, f["path"], game.compress(data, f["dict_id"]), len(data), f["original_size"])
            nf["rows"] = f["rows"]
            files.append(nf)
    if probs: files = []
    return {"names": names, "files": files, "sizeTable": [f["sizeTable"] for f in files], "problems": probs}


def report(result):
    """character_files' result without the bytes (JSON-able)"""
    return {**result, "files": [{k: v for k, v in f.items() if k != "data"} for f in result["files"]]}


# --------------------------------------------------------------------------------------------------- writing
def _inside(path, folder):
    path, folder = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def write_files(files, out_dir, game=None):
    """write each file dict to <out_dir>/romfs/<path> (temp file + rename). Refuses an out_dir inside the game's
    romfs\\, mods\\ or bin\\ (builds go under map_editor\\out\\). Returns the paths written."""
    game = game or Game()
    for no in ("romfs", "mods", "bin"):
        if _inside(out_dir, os.path.join(game.folder, no)):
            raise PackError("char.out", f"refusing to write into the game's {no} folder ({out_dir})")
    written = []
    for f in files:
        rel = f["path"]
        if rel.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", rel): raise PackError("char.out", f"bad path {rel!r}")
        dst = os.path.join(out_dir, "romfs", *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".tmp"
        with open(tmp, "wb") as h: h.write(f["data"])
        os.replace(tmp, dst)
        written.append(dst)
    return written

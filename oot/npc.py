r"""Custom characters: a borrowed look with its own lines, standing at its own place (tasks/STATUS_D.md has the schema).

    from oot import npc
    npc.validate(doc)                 # [problem]  (README 2.2 shape, plus "character": id)
    npc.build(doc, out)               # writes <out>\romfs\...; returns the report (files, size table, rows, log)
    npc.animations("Npc_Kokiri_002_Child")      # what a base can play, for the picker
    npc.conversation("Npc_Kokiri_002_Child")    # an existing character's talk as a step list
    npc.cast()                        # the types a character can borrow

What one character becomes (NPC_FINDINGS.md section 5; every name derived from the mod name and the character id):
  Pack/Actor/<type>.pack.zs            the base's pack, its ActorParam renamed to <type> and pointed at the schedule
  Component/AIScheduleParam/<type>...  one DefaultSchedule: ActionType Action1 (go to the AnchorAction1 link and play
                                       `idle` there: murmur3("Action1") is the type every generic villager uses) and
                                       one OnPlayerTalk entry, the row below
  Event/EventFlow/<type>.bfevfl.zs     entry Talk: the base's own InitTalk call, then the steps
  Mals/*: EventFlowMsg/<type>.msbt     the lines, the same text in all 16 languages
  RSDB EventSetting <type>_T, GameAnalyzedEventInfo <type>_T, ActorInfo <type>, GameActorInfo <type>: rows copied
                                       from the base's, added in name order (every table is sorted by __RowId)
  the layout                           an AnchorAction1 at `translate` and the character linked to it (Reference), a
                                       copy of one of the base's placements with its Dynamic, Presence and links left
                                       out; written by build.py's own `add` (as the base type, then renamed)

The names, the pack, the schedule and the four table files come from oot/npc_pack.py (derive_names,
name_problems, character_files); this module adds the flow, the messages, the placement, the checks and the writing.
Shared tables are whole files: rows are only added, and the build proves it (the written table with the new rows taken
out rewrites to the game's exact bytes with npc_pack.byml_write).
RSDB Tag: each character keeps its base's tags (npc_pack.character_files via oot/tags.py).
Flags of your own (a name the game's table does not have) and the flags of Only once Ends are added to the game's flag table as saved Bools
(talk_flags: the same table oot/savedflags.py writes for the level's "stays done" flags). Not done (reported, never silently): paths, showsWhen.
"""
import copy
import os
import re
import threading

from . import byml, evfl, msbt
from .files import Game, frame_dict_id, sarc_read

ACTOR_INFO = "RSDB/ActorInfo.Product.111.rstbl.byml.zs"
GAME_ACTOR_INFO = "RSDB/GameActorInfo.Product.111.rstbl.byml.zs"
EVENT_SETTING = "RSDB/EventSetting.Product.111.rstbl.byml.zs"
ANALYZED = "RSDB/GameAnalyzedEventInfo.Product.111.rstbl.byml.zs"
TABLES = (ACTOR_INFO, GAME_ACTOR_INFO, EVENT_SETTING, ANALYZED)
PACK = "Pack/Actor/%s.pack.zs"
SCHEDULE = "Component/AIScheduleParam/%s.game__component__AIScheduleParam.bgyml"
FLOW = "Event/EventFlow/%s.bfevfl.zs"
MSG = "EventFlowMsg/%s.msbt"
TEMPLATE = "Npc_Kokiri_002_Child"   # (the talk row for a base that has none of its own)
ANCHOR = "AnchorAction1"
NAME_MAX = 64
LINE_MAX, LINES_MAX = 40, 3
STEP_KEYS = ("say", "play", "setFlag", "ifFlag", "give", "end", "goto")
# (`says`: what the user typed in the editor's Says box, as typed; `talk` is that text wrapped into message boxes.
# Like `name` it is the editor's own and is never written to the game.)
# (`talks`: more talks, [{"name"?, "all": [{"flag", "not"?: bool}], "priority"?: number, "talk": [steps], "says"?: the text as typed}] (an older
# document has one "when": {"flag", "not"?} in place of "all"). WHICH TALK IS SAID is asked as the game's own people ask it (a design decision, 2026-11-16:
# which talk is said when several talks' conditions hold at once): at the start of the
# talk a row of checks, asked in turn; the first talk whose checks ALL hold is said (Npc_Hylia_045_Adult: "talked before?", then the Goron
# sword quest, then ...; 234 of the 275 talk entries of the game's people start with such a row). The order is the priority, highest first; the same
# priority: the later one first (as before priorities: a later story mark wins). The main `talk` is said when none holds. Not seen in the game.)
TALKS_MAX = 8
FIELDS = {"id", "name", "base", "set", "translate", "rotate", "idle", "path", "talk", "showsWhen", "says", "talks", "parts"}
# PARTS of a talk (a design decision, 2026-11-16): trees of their own that a
# `{"goto": name}` step goes on to, as the game's people go on to theirs (Npc_Hylia_045_Adult: Checks -> GetZeldaLullaby / AfterDekuClear / BeforeDekuClear).
# Each is an entry point of the person's flow file, Part_<name>; `{"end": true}` ends the talk where it stands
PARTS_MAX = 12
PART_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9 ]{0,30}$")


def part_entry(name):
    """the entry point of a part: Part_ and its name without spaces"""
    return "Part_" + str(name).replace(" ", "")


def _pk(name): return str(name or "").replace(" ", "").lower()


FLAG_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.]{0,79}$")


def conditions(v):
    """a talk's checks, all of which must hold: `all` [{flag, not?}], or an older document's single `when`"""
    if not isinstance(v, dict): return []
    if isinstance(v.get("all"), list): return [c for c in v["all"] if isinstance(c, dict)]
    w = v.get("when")
    return [w] if isinstance(w, dict) and w.get("flag") else []


def _talk_key(v, i):
    """what names a talk's Only once flag: its name (so the flag stays the same when talks are put in another order), else its place"""
    n = v.get("name") if isinstance(v, dict) else None
    return _pk(n) if isinstance(n, str) and n.strip() else str(i)


def _prio(v, i):
    p = v.get("priority") if isinstance(v, dict) else None
    return p if isinstance(p, (int, float)) and not isinstance(p, bool) else i + 1


def talk_order(ch):
    """[(index, talk)] of `talks` in the order the game asks them: highest priority first; the same priority: the later one first"""
    ts = [(i, v) for i, v in enumerate(ch.get("talks") or []) if isinstance(v, dict)]
    return sorted(ts, key=lambda x: (-_prio(x[1], x[0]), -x[0]))


def _lists(ch):
    """(section, steps) of every talk list of a character: "talk", "talks/<name or place>", "part/<name>" """
    out = [("talk", ch.get("talk"))]
    out += [("talks/" + _talk_key(v, i), v.get("talk")) for i, v in enumerate(ch.get("talks") or []) if isinstance(v, dict)]
    out += [("part/" + _pk(pt.get("name")), pt.get("talk")) for pt in ch.get("parts") or [] if isinstance(pt, dict)]
    return [(k, L) for k, L in out if isinstance(L, list)]


def flag_key(doc):
    """what the talk's saved flags are named by: the level's own key (its name, mod ID and Start fresh count, oot/savedflags.py key)"""
    from types import SimpleNamespace
    from . import savedflags
    return savedflags.key(SimpleNamespace(mod_name=str((doc or {}).get("name", "")), mod_id=str((doc or {}).get("modId") or ""), fresh=None))


def flag_kind(name, game=None):
    """the type of a flag in the game's table ("Bool", "BoolExp", ...) or None when the game has no such flag"""
    from . import refs
    t = refs.index(_game(game)).flag_types.get(refs.flag_hash(name)) if isinstance(name, str) and name else None
    return t[0] if t else None


def talk_flags(doc, game=None):
    """the flags the characters' talk keeps (WHY A TYPED FIRST-TALK FLAG NEVER WORKED, 2026-11-16: a name the game's flag table does not have is
    not a flag to the game: setting it does nothing and checking it always says "not set"; the game's own first talks use a named Bool of the table,
    HaveTalked_Special.<person>_Talk_Event<n>). -> {"own": {name as typed: name in the table}, "once": {(character id, section): name in the table}}.
    A Give an item said Only once (a design decision, 2026-11-16) is in "once" too, as (character id,
    "give/<item>"): one flag per person and item, so that person hands that item over once, whichever of their talks or sections gives it.
    Each is added to the game's table as a saved Bool, starting off (oot/savedflags.py files), named like the level's other saved flags, so Start
    fresh starts them again too"""
    from . import savedflags
    game = _game(game)
    key = flag_key(doc)
    own, once = {}, {}

    def mine(f):
        if isinstance(f, str) and FLAG_NAME.match(f) and flag_kind(f, game) is None: own.setdefault(f, savedflags.flag_name(key, "talk", f, 0))
    for ch in (doc or {}).get("characters") or []:
        if not isinstance(ch, dict): continue
        cid = str(ch.get("id") or "")
        for sec, L in _lists(ch):
            for _, st in _walk_steps(L):
                if not isinstance(st, dict): continue
                mine(st.get("setFlag"))
                mine(st.get("ifFlag"))
                if "end" in st and st.get("once") is True: once[(cid, sec)] = savedflags.flag_name(key, "talk/" + cid, "once/" + sec, 0)
                if "give" in st and st.get("once") is True and isinstance(st["give"], str):
                    once[(cid, "give/" + st["give"])] = savedflags.flag_name(key, "talk/" + cid, "give/" + st["give"], 0)
        for v in ch.get("talks") or []:
            for c in conditions(v): mine(c.get("flag"))
    # THE TALK ENDED (the Logic's When "talk", `when.who` a person's id; a design decision, 2026-11-23): every end of that person's talk sets this saved Bool, the Logic
    # reads it and adds its table row (oot/savedflags.py talk_end_flag: one function names it on both sides). Only for a person some trigger listens to
    # (the wires' Whens and a cutscene's more Triggers, then.also: oot/trigger.py talk_people; imported here, so the modules don't import each other at load)
    from . import trigger
    ended = {who: savedflags.talk_end_flag(key, who) for who in sorted(trigger.talk_people((doc or {}).get("changes") or []))}
    return {"own": own, "once": once, "ended": ended}


_lock = threading.RLock()
_cache = {}


def _game(game=None):
    return game or _cached("game", Game)


def _cached(key, make):
    with _lock:
        if key not in _cache: _cache[key] = make()
        return _cache[key]


# ------------------------------------------------------------------------------------------------- RSDB tables
def _table(rel, game):
    """(version, rows, big endian, raw bytes, dictionary id) of a game RSDB table, read once"""
    def make():
        data, did = game.read(rel)
        v, rows, be = byml.read(data)
        return v, rows, be, data, did
    return _cached(("table", game.romfs, rel), make)


def _rows(rel, game):
    return _cached(("rows", game.romfs, rel), lambda: {r["__RowId"]: r for r in _table(rel, game)[1]})


def rows_proof(rel, data, added, game):
    """checks a written table (`data` decompressed) against the game's: taking the `added` row ids out again must give
    the game's exact bytes, the rows must be in __RowId byte order, and every row must be there once. Returns the
    proof text; raises ValueError otherwise."""
    v, rows, be, orig, _ = _table(rel, game)
    back = byml.read(data)[1]
    ids = [r["__RowId"] for r in back]
    if ids != sorted(ids, key=lambda x: x.encode("utf-8")): raise ValueError("%s: rows out of order" % rel)
    if len(back) != len(rows) + len(added): raise ValueError("%s: %d rows, expected %d" % (rel, len(back), len(rows) + len(added)))
    gone = set(added)
    from . import npc_pack   # (its byml_write: the writer it encodes the tables with)
    if npc_pack.byml_write([r for r in back if r["__RowId"] not in gone], v, be) != orig:
        raise ValueError("%s: the existing rows did not survive byte-exact" % rel)
    return "%d rows kept byte-exact, %d added" % (len(rows), len(added))


# ------------------------------------------------------------------------------------------------------- names
def tag(doc):
    """the mod-name part of every generated name ("" when the mod name has no letters or digits)"""
    from . import npc_pack
    try:
        return npc_pack.tag_of((doc or {}).get("name", ""))
    except npc_pack.PackError:
        return ""


def names(doc, ch):
    """every name a character gets: npc_pack.derive_names (all of it under "pack"), plus the short keys this
    module's report uses: type, row, flow and msbt (= type), pack, schedule, flowFile, message"""
    from . import npc_pack
    n = npc_pack.derive_names((doc or {}).get("name", ""), ch.get("id"), ch.get("base"))
    return {"type": n["type"], "row": n["eventRow"], "flow": n["type"], "msbt": n["type"], "pack": n["pack"],
            "schedule": n["schedule"], "flowFile": n["flow"], "message": n["msbt"], "names": n}


def _mals_names(game):
    """the message files of the USen archive (every language has the same ones)"""
    return _cached(("mals", game.romfs), lambda: set(sarc_read(game.read(msbt.mals_path("USen"))[0])))


# ------------------------------------------------------------------------------------------------------- bases
def _pack(actor, game):
    rel = PACK % actor
    if not os.path.exists(game.path(rel)): return None, 0
    data, did = game.read(rel)
    return sarc_read(data), did


def _schedule(actor, game):
    p = game.path(SCHEDULE % actor)
    if not os.path.exists(p): return None
    with open(p, "rb") as f: return byml.read(f.read())


def _row_of(event_name):
    """'Work/Event/EventSetting/X.engine__event__EventSettingParam.gyml' -> 'X'"""
    return event_name.rsplit("/", 1)[-1].split(".", 1)[0] if isinstance(event_name, str) else None


def talk_rows(actor, game=None):
    """the actor's talk events from its schedule: [{row, when (flag or None for the default), kind}]"""
    game = _game(game)
    s = _schedule(actor, game)
    if not s: return []
    root, out = s[1], []
    parts = [(None, root.get("DefaultSchedule") or {})] + [(c.get("ConditionFlag"), c) for c in root.get("ConditionalSchedule", []) or []]
    for when, part in parts:
        for e in part.get("EventEntry", []) or []:
            kind = str(e.get("$type", "")).replace("game__aischedule__", "")
            row = _row_of(e.get("EventName"))
            if row: out.append({"row": row, "when": when if isinstance(when, str) else None, "kind": kind})
    return out


def _flows(game):
    from . import refs
    return refs.index(game).flows


# HOW A CHARACTER'S TALK STARTS (a reported bug, 2026-11-15: a copy of a person who is in the map already bugged out, sometimes linked and moving
# together with them, or the stage not loading). Every talk begins with a call into the game's shared flow `InitTalk`. 202 of the 263 castable people call one of
# its two plain entries (`InitTalk` 180, `InitTalk_KokiriOnly` 22: the Kokiri's fairy). The other 61 call a special one, and a copy must not: 14 are
# PAIR talks that name a second person (`InitTalk_Pair...`: adult Kokiri 2 names Kokiri 3), which is how a copy pulled the game's own person into its
# talk; 11 open a shop (`InitTalk_DirectShop`); the rest are the jailed Gorons, the mask buyers, the skull family, a sleeper... Their arguments name
# actors, and with one of them our flow crashed the game as the stage loaded (seen 2026-11-15, a quiet boot: the crash follows the load of the copy's
# flow file). So a character takes the base's own start only when it is one of the two plain entries with plain arguments; else its family's plain one.
PLAIN_STARTS = ("InitTalk", "InitTalk_KokiriOnly")


def _plain_start(e):
    return e.entry in PLAIN_STARTS and all(isinstance(v, (bool, int, float)) for v in (e.params or {}).values())


def _init_talk(base, game):
    """the InitTalk call the base's own talk flow makes (same entry and arguments) when that is a plain start (see PLAIN_STARTS), else the generic one"""
    rows = _rows(EVENT_SETTING, game)
    flows = _flows(game)
    for t in talk_rows(base, game):
        if t["kind"] != "OnPlayerTalk": continue
        r = rows.get(t["row"]) or {}
        fl = _flow_name(r.get("FlowchartFileName"))
        fc = flows.get(fl)
        if not fc or r.get("EntryPointName") not in fc.entry_points: continue
        for x in _reach(fc, fc.entry_points[r["EntryPointName"]].main):
            e = fc.events[x]
            if e.type == evfl.SUBFLOW and e.flowchart == "InitTalk":
                if not _plain_start(e): break      # (a pair talk, a shop, a special case: the family's plain start instead)
                return evfl.SubFlow("InitTalk", e.entry, copy.deepcopy(e.params) if e.params else None)
    return evfl.INIT_TALK_KOKIRI if base.startswith("Npc_Kokiri") else evfl.INIT_TALK


def _flow_name(path):
    return path.rsplit("/", 1)[-1].rsplit(".", 1)[0] if isinstance(path, str) and path else None


def _reach(fc, start, limit=20000):
    out, seen, stack = [], set(), [start]
    while stack and len(out) < limit:
        x = stack.pop()
        if x is None or x == evfl.NONE or x in seen or x >= len(fc.events): continue
        seen.add(x)
        out.append(x)
        stack.extend(reversed(evfl._successors(fc.events[x])))
    return out


def subflow_list(fc, entry, flows, own=None):
    """the flowcharts an entry point calls, directly or through them, sorted ignoring case: the game's own
    GameAnalyzedEventInfo SubFlowList for every one of its 2037 talk and event rows that name a flow (D5 check)"""
    names, todo, done = set(), [(fc, entry)], set()
    while todo:
        f, en = todo.pop()
        if (f.name, en) in done or en not in f.entry_points: continue
        done.add((f.name, en))
        for x in _reach(f, f.entry_points[en].main):
            e = f.events[x]
            if e.type in (evfl.SUBFLOW, evfl.SUBFLOW_SWITCH):
                tgt = e.flowchart or f.name
                if tgt != (own or fc.name): names.add(tgt)
                nf = f if not e.flowchart else flows.get(e.flowchart)
                if nf is not None: todo.append((nf, e.entry))
    return sorted(names, key=str.lower)


def _base_talk_row(base, game):
    rows = _rows(EVENT_SETTING, game)
    for t in talk_rows(base, game):
        if t["kind"] == "OnPlayerTalk" and t["row"] in rows: return t["row"]
    for t in talk_rows(TEMPLATE, game):
        if t["kind"] == "OnPlayerTalk" and t["row"] in rows: return t["row"]
    return None


def animations(actor, game=None):
    """{actor, commands: [{command, usable ("yes" | "partly" | "no" | null), loops, frames, plays, face}], canWalk}
    from oot.asb (the actor's animation graph); None when the actor has no pack"""
    game = _game(game)
    if not os.path.exists(game.path(PACK % actor)): return None

    def make():
        from . import asb
        a = asb.actor_animations(game, actor)
        cmds = [{"command": c["name"], "usable": c["available"], "loops": c["loop"], "frames": c["frames"],
                 "plays": c["plays"], "face": c["face"]} for c in a["commands"]]
        by = {c["command"]: c for c in cmds}
        walk = by.get("Walk", {}).get("usable")
        return {"actor": actor, "asb": a["asb"], "commands": cmds, "canWalk": walk in ("yes", "partly"),
                "note": "usable: yes = every clip it can reach exists; partly = the plain case plays, some branches "
                        "lack clips; no / null = do not use"}
    return _cached(("anims", game.romfs, actor), make)


def default_idle(base, game=None):
    """what a character plays when `idle` is left out: Act_Normal_Wait where the base can play all of it (every Kokiri
    can; their plain Wait is only partly usable), else Wait"""
    a = animations(base, game) or {"commands": []}
    ok = {c["command"] for c in a["commands"] if c["usable"] == "yes"}
    return "Act_Normal_Wait" if "Act_Normal_Wait" in ok else "Wait"


def _text_names(game):
    def make():
        try:
            from . import schema
            return schema.text_names(game)
        except Exception:
            return {}
    return _cached(("textnames", game.romfs), make)


def cast(game=None):
    """the types a character can borrow: NPCs with a pack, both actor table rows and a schedule (how talk is wired).
    [{type, name, talks (has a talk event of its own), placed, initTalk}], sorted by type"""
    game = _game(game)

    def make():
        from . import build
        ai, gai = _rows(ACTOR_INFO, game), _rows(GAME_ACTOR_INFO, game)
        count = build.Builder(game).index.count
        tn = _text_names(game)
        out = []
        for t in sorted(ai):
            if not t.startswith("Npc_") or t not in gai: continue
            if not os.path.exists(game.path(PACK % t)) or not os.path.exists(game.path(SCHEDULE % t)): continue
            c = count.get(t, {})
            out.append({"type": t, "name": tn.get(t) or tn.get(re.sub(r"_(Child|Adult)$", "", t)),
                        "talks": any(r["kind"] == "OnPlayerTalk" for r in talk_rows(t, game)),
                        "placed": c.get("Static", 0) + c.get("Dynamic", 0)})
        return out
    return _cached(("cast", game.romfs), make)


# ------------------------------------------------------------------------------------------------ conversation
def _usen(game):
    return _cached(("usen", game.romfs), lambda: sarc_read(game.read(msbt.mals_path("USen"))[0]))


def _message(game, mid, msbts):
    if not isinstance(mid, str) or ":" not in mid: return None
    arc, _, label = mid.partition(":")
    if arc not in msbts:
        raw = _usen(game).get(arc + ".msbt")
        msbts[arc] = msbt.read(raw) if raw else None
    m = msbts[arc]
    if m is None or label not in m.messages: return None
    return msbt.to_markup(m.messages[label])


def _has_say(steps):
    for s in steps:
        if "say" in s: return True
        for k in ("choice", "cases"):
            if any(_has_say(o.get("then", [])) for o in s.get(k, []) or []): return True
        if any(_has_say(t) for t in s.get("together", []) or []): return True
    return False


def conversation(actor, entry=None, game=None, max_steps=600):
    """See _conversation. Without `entry`: the default talk when it has a line, else the first talk event that has
    one (Saria's first only starts a cutscene), else the first."""
    if entry: return _conversation(actor, entry, game, max_steps)
    first = _conversation(actor, None, game, max_steps)
    if first is None or _has_say(first["steps"]): return first
    for t in first["talks"]:
        if not t["flow"] or not t["entry"]: continue
        c = _conversation(actor, "%s:%s" % (t["flow"], t["entry"]), game, max_steps)
        if c and _has_say(c["steps"]):
            c["row"], c["when"] = t["row"], t["when"]
            return c
    return first


def _conversation(actor, entry=None, game=None, max_steps=600):
    """An existing character's talk as a step list in the character schema's shape (say / choice / play / setFlag),
    plus `do` (another action), `if` (a branch on a query), `call` (a sub flow, not expanded) and `goto` (an event
    already shown). Text is USen markup. None when the actor has no talk event.
    {actor, talks: [{row, when, flow, entry}], row, flow, entry, steps, truncated}"""
    game = _game(game)
    rows = _rows(EVENT_SETTING, game)
    flows = _flows(game)
    talks = []
    for t in talk_rows(actor, game):
        if t["kind"] != "OnPlayerTalk": continue
        r = rows.get(t["row"]) or {}
        talks.append({"row": t["row"], "when": t["when"], "flow": _flow_name(r.get("FlowchartFileName")),
                      "entry": r.get("EntryPointName")})
    pick = None
    if entry:
        fl, _, en = entry.rpartition(":") if ":" in entry else (None, None, entry)
        pick = next((t for t in talks if t["entry"] == en and (fl is None or t["flow"] == fl)), None)
        if pick is None and fl: pick = {"row": None, "when": None, "flow": fl, "entry": en}
        if pick is None and talks: pick = dict(talks[0], entry=en)
    else:
        pick = next((t for t in talks if t["when"] is None), talks[0] if talks else None)
    if pick is None: return None
    fc = flows.get(pick["flow"])
    if fc is None or pick["entry"] not in fc.entry_points: return None
    msbts, shown, budget = {}, set(), [max_steps]

    def label_text(arc_mid, n):
        arc = arc_mid.partition(":")[0]
        return _message(game, "%s:%04d" % (arc, n), msbts)

    def run(x, stop):
        out = []
        while x is not None and x != evfl.NONE and x != stop and x < len(fc.events):
            if budget[0] <= 0: out.append({"more": True}); break
            if x in shown: out.append({"goto": fc.events[x].name}); break
            shown.add(x)
            budget[0] -= 1
            e = fc.events[x]
            a = fc.actors[e.actor] if e.type in (evfl.ACTION, evfl.SWITCH) and e.actor is not None and e.actor < len(fc.actors) else None
            p = e.params or {}
            if e.type == evfl.ACTION:
                act = a.actions[e.action] if a and e.action < len(a.actions) else "?"
                if act == "EventTalk":
                    st = {"say": _message(game, p.get("MessageId"), msbts), "label": p.get("MessageId"), "ev": e.name}      # (ev: the step's own name, unique in its file: oot/gametalk.py)
                    if p.get("ASName"): st["anim"] = p["ASName"]
                    if a.name != "Npc_EventStarter": st["speaker"] = a.name
                    n = p.get("ChoiceNumber") or 0
                    nxt = fc.events[e.next] if e.next not in (None, evfl.NONE) and e.next < len(fc.events) else None
                    if n and nxt is not None and nxt.type == evfl.SWITCH and \
                            fc.actors[nxt.actor].queries[nxt.action].startswith("EventQueryTalkChoice"):
                        shown.add(e.next)
                        join = _merge(fc, [t for _, t in nxt.cases])
                        st["sw"] = nxt.name      # (the answers' check: an answer's arrow is its way of it, oot/gametalk.py)
                        st["choice"] = [{"label": label_text(p.get("MessageId", ""), p.get("ChoiceLabel%d" % (i + 1), i)),
                                         "at": "%04d" % p.get("ChoiceLabel%d" % (i + 1), i),      # (the answer's own message label, in the question's file: oot/words.py)
                                         "value": v, "then": run(t, join)} for i, (v, t) in enumerate(sorted(nxt.cases))]
                        out.append(st)
                        x = join
                        continue
                    out.append(st)
                elif act == "EventPlayAS":
                    out.append({"play": p.get("ASName"), "ev": e.name})
                elif act.startswith("EventTriggerSetGameDataBool"):
                    out.append({"setFlag": p.get("GameDataName"), "value": p.get("Value"), "ev": e.name})
                else:
                    detail = {k: v for k, v in p.items() if isinstance(v, (str, int, float, bool)) and v not in ("", None)}
                    out.append({"do": "%s.%s" % (a.name if a else "?", act), "params": dict(list(detail.items())[:6]), "ev": e.name})
                x = e.next
            elif e.type == evfl.SWITCH:
                q = a.queries[e.action] if a and e.action < len(a.queries) else "?"
                join = _merge(fc, [t for _, t in e.cases])
                detail = {k: v for k, v in p.items() if isinstance(v, (str, int, float, bool)) and v not in ("", None)}
                out.append({"if": "%s.%s" % (a.name if a else "?", q), "params": dict(list(detail.items())[:6]), "ev": e.name,
                            "cases": [{"value": v, "then": run(t, join)} for v, t in e.cases]})
                x = join
            elif e.type in (evfl.SUBFLOW, evfl.SUBFLOW_SWITCH):
                out.append({"call": "%s<%s>" % (e.flowchart or fc.name, e.entry), "ev": e.name, "switch": e.type == evfl.SUBFLOW_SWITCH})
                if e.type == evfl.SUBFLOW_SWITCH:
                    join = _merge(fc, [t for _, t in e.cases])
                    out[-1]["cases"] = [{"value": evfl.KNOWN_LABELS.get(v, v), "then": run(t, join)} for v, t in e.cases]
                    x = join
                else:
                    x = e.next
            elif e.type == evfl.FORK:
                out.append({"together": [run(t, e.join) for t in e.forks]})
                x = e.join
            elif e.type == evfl.JOIN:
                x = e.next
            else:   # RETURN: the label the sub flow returns
                out.append({"return": evfl.KNOWN_LABELS.get(e.label_hash, e.label_hash)})
                break
        return out
    steps = run(fc.entry_points[pick["entry"]].main, None)
    return {"actor": actor, "talks": talks, "row": pick.get("row"), "when": pick.get("when"), "flow": pick["flow"],
            "entry": pick["entry"], "steps": steps, "truncated": budget[0] <= 0}


def _merge(fc, starts):
    """where branches starting at `starts` meet again: the first event, in the first branch's order, that every
    branch reaches (None: they never meet)"""
    starts = [s for s in starts if s not in (None, evfl.NONE)]
    if len(starts) < 2: return None
    sets = [set(_reach(fc, s)) for s in starts[1:]]
    for x in _reach(fc, starts[0]):
        if x in starts[:1]: continue
        if all(x in s for s in sets): return x
    return None


# ----------------------------------------------------------------------------------------------------- talk
GIVE_KINDS = ("Item_", "Obj_", "Weapon_", "Armor_")      # (the rows of PouchActorInfo the game's hand-overs name; Pouch_, Shop_ and TBox_ rows are not)


def givable(game=None):
    """the items a talk can hand over: the rows of RSDB PouchActorInfo by the names the game's own hand-overs use"""
    game = _game(game)

    def make():
        from . import byml, refs
        rows = byml.read(game.read(refs.POUCH)[0])[1]
        return sorted(r["__RowId"] for r in rows if str(r.get("__RowId", "")).startswith(GIVE_KINDS))
    return _cached(("givable", game.romfs), make)


def _steps_to_flow(talk, counter, fx=None):
    """the schema's talk steps -> (evfl steps, {label: markup}). `fx`: {"own": {flag: name in the table}, "exp": flag -> whether it is a BoolExp,
    "once": this list's Only once flag or None, "parts": {part key: that part's Only once flag}, "give": {item: its Only once flag}}"""
    fx = fx or {}
    own, exp = fx.get("own") or {}, fx.get("exp") or (lambda f: False)
    msgs, out = {}, []
    for st in talk:
        if "say" in st and "choice" in st:
            q = "Talk_%02d" % counter["talk"]; counter["talk"] += 1
            msgs[q] = st["say"]
            opts, branches = [], []
            for o in st["choice"]:
                lab = "%04d" % counter["choice"]; counter["choice"] += 1
                msgs[lab] = o.get("label", "")
                sub, m = _steps_to_flow(o.get("then") or [], counter, fx)
                msgs.update(m)
                opts.append(lab)
                branches.append(sub)
            out.append(evfl.Choice(q, tuple(opts), tuple(branches), st.get("anim") or ""))
        elif "say" in st:
            lab = "Talk_%02d" % counter["talk"]; counter["talk"] += 1
            msgs[lab] = st["say"]
            out.append(evfl.Talk(lab, st.get("anim") or ""))
        elif "play" in st:
            out.append(evfl.PlayAS(st["play"], bool(st.get("wait", False))))
        elif "setFlag" in st:
            out.append(evfl.SetFlag(own.get(st["setFlag"], st["setFlag"]), bool(st.get("value", True))))
        elif "ifFlag" in st:
            yes, m1 = _steps_to_flow(st.get("then") or [], counter, fx)
            no, m2 = _steps_to_flow(st.get("else") or [], counter, fx)
            msgs.update(m1)
            msgs.update(m2)
            out.append(evfl.IfFlag(own.get(st["ifFlag"], st["ifFlag"]), tuple(yes), tuple(no), exp=bool(exp(st["ifFlag"]))))
        elif "give" in st:
            got = (fx.get("give") or {}).get(st["give"]) if st.get("once") is True else None
            # (Only once: handed over and the flag set; once it is set the step is passed over and the talk goes on)
            out.append(evfl.IfFlag(got, (), (evfl.Give(st["give"]), evfl.SetFlag(got, True))) if got else evfl.Give(st["give"]))
        elif "end" in st:
            if st.get("once") is True and fx.get("once"): out.append(evfl.SetFlag(fx["once"], True))      # (Only once: this list is not said again)
            out.append(evfl.End())
        elif "goto" in st:      # (and the talk ends there, as the game's own do: Goes on to GetZeldaLullaby -> End; never back into this tree)
            done = (fx.get("parts") or {}).get(_pk(st["goto"]))
            go = (evfl.SubFlow("", part_entry(st["goto"])), evfl.End())
            out += [evfl.IfFlag(done, (evfl.End(),), go), evfl.End()] if done else list(go)      # (a part said Only once, and said: the talk ends here)
    return out, msgs


def _walk_ends(talk, path="talk"):
    """the steps that come after an End or a Goes on to in their own list (never said), with their paths"""
    for i, st in enumerate(talk if isinstance(talk, list) else []):
        if isinstance(st, dict) and ("end" in st or "goto" in st):
            for j in range(i + 1, len(talk)): yield "%s[%d]" % (path, j), talk[j]
            return
        if isinstance(st, dict) and isinstance(st.get("choice"), list):
            for j, o in enumerate(st["choice"]):
                if isinstance(o, dict): yield from _walk_ends(o.get("then") or [], "%s[%d].choice[%d].then" % (path, i, j))
        if isinstance(st, dict) and "ifFlag" in st:
            for side in ("then", "else"): yield from _walk_ends(st.get(side) or [], "%s[%d].%s" % (path, i, side))


def _once(talk):
    """whether a list of steps has an Only once End"""
    return any(isinstance(st, dict) and "end" in st and st.get("once") is True for _, st in _walk_steps(talk))


def _speaks(talk):
    """whether a list of steps says something: a `say` anywhere in it, or a Goes on to (a part has its own check)"""
    return any(isinstance(st, dict) and ("say" in st or "goto" in st) for _, st in _walk_steps(talk))


def _reaches(calls, name):
    """whether the part `name` goes on to itself, through its own steps or other parts"""
    todo, seen = list(calls.get("part %s" % name, ())), set()
    while todo:
        t = todo.pop()
        if t == name: return True
        if t in seen: continue
        seen.add(t)
        todo.extend(calls.get("part %s" % t, ()))
    return False


def _walk_steps(talk, path="talk"):
    """every step with its path, depth first"""
    for i, st in enumerate(talk if isinstance(talk, list) else []):
        p = "%s[%d]" % (path, i)
        yield p, st
        if isinstance(st, dict) and isinstance(st.get("choice"), list):
            for j, o in enumerate(st["choice"]):
                if isinstance(o, dict): yield from _walk_steps(o.get("then") or [], "%s.choice[%d].then" % (p, j))
        if isinstance(st, dict) and "ifFlag" in st:
            for side in ("then", "else"):
                yield from _walk_steps(st.get(side) or [], "%s.%s" % (p, side))


def _font(game):
    """every character the game's own English messages use"""
    def make():
        chars = set()
        for name, raw in _usen(game).items():
            if not name.endswith(".msbt"): continue
            try:
                m = msbt.read(raw)
            except Exception:
                continue
            for parts in m.messages.values():
                for x in parts:
                    if isinstance(x, str): chars.update(x)
        return chars
    return _cached(("font", game.romfs), make)


def kind_colours(game):
    """the word colours each kind of the game's text shows: {folder: set of {0.3:xxxx} data, hex}, from every English line (EventFlowMsg the talk and signs,
    ActorMsg the item descriptions, StaffRollMsg ...). The game uses each colour in one kind of text only (0000 and 0100 in talk; 0300 in item descriptions,
    0400 and 0500 in the staff roll); a {0.3:0500} typed in a talk showed as plain words (2026-11-16). {0.3:ffff} (back to the box's colour) is in each."""
    def make():
        out = {}
        for name, data in _usen(game).items():
            if not name.endswith(".msbt"): continue
            got = out.setdefault(name.split("/")[0], {"ffff"})
            for parts in msbt.read(data).messages.values():
                got.update(p.data.hex() for p in parts if isinstance(p, msbt.Tag) and (p.group, p.type) == (0, 3))
        return out
    return _cached(("kindcolours", game.romfs), make)


def talk_colours(game):
    """the word colours the game's talk boxes show (kind_colours: EventFlowMsg)"""
    return kind_colours(game).get("EventFlowMsg", set())


def stray_colours(text, colours):
    """the {0.3:xxxx} colours of a line (markup) that are not in `colours`: sorted hex"""
    try: parts = msbt.from_markup(text) if isinstance(text, str) else text
    except ValueError: return []
    return sorted({x.data.hex() for x in parts if isinstance(x, msbt.Tag) and (x.group, x.type) == (0, 3)} - set(colours) - {"ffff"})


def _text_problems(text, where, P, colours=None):
    if not isinstance(text, str) or not text.strip():
        P("blocks", "char.text.empty", "%s: empty text" % where)
        return
    try:
        parts = msbt.from_markup(text)
    except ValueError as e:
        P("blocks", "char.text.markup", "%s: %s" % (where, e))
        return
    stray = stray_colours(parts, colours) if colours else []
    if stray:
        P("likely", "char.text.colour", "%s: a colour the game's talk boxes never use ({0.3:%s}), so those words show plain in the game. Pick another colour." %
          (where, "}, {0.3:".join(stray)))
    plain = "".join(x for x in parts if isinstance(x, str))
    lines = plain.split("\n")
    if len(lines) > LINES_MAX or any(len(l) > LINE_MAX for l in lines):
        P("likely", "char.text.long", "%s: %d line(s), the longest %d characters, so the box may overflow. The game's own "
          "lines keep to about %d characters and %d lines." %
          (where, len(lines), max(len(l) for l in lines), LINE_MAX, LINES_MAX))
    return plain


# --------------------------------------------------------------------------------------------------- validate
def validate(doc, game=None):
    """problems of the document's characters: [{level, code, change: None, character, message}]"""
    game = _game(game)
    from . import build, refs
    out = []
    chars = (doc or {}).get("characters") or []
    if not chars: return out
    if not isinstance(chars, list):
        return [{"level": "blocks", "code": "char.id", "change": None, "character": None, "message": "characters must be a list"}]
    mtag = tag(doc)
    if not mtag:
        out.append({"level": "blocks", "code": "char.name.tag", "change": None, "character": None,
                    "message": "the mod name has no letters or digits to build names from"})
    b = build.Builder(game)
    from . import savedflags
    try: cols = talk_colours(game)
    except Exception: cols = None      # (no message files to read: no colour check)
    set_flags = {st["setFlag"] for ch in chars if isinstance(ch, dict) for _, L in _lists(ch) for _, st in _walk_steps(L)
                 if isinstance(st, dict) and isinstance(st.get("setFlag"), str)}      # (a flag one person sets, another may check)
    cast_types = {c["type"] for c in cast(game)}
    font = None
    ids = {}
    for ch in chars:
        cid = ch.get("id") if isinstance(ch, dict) else None

        def P(level, code, message, cid=cid):
            out.append({"level": level, "code": code, "change": None, "character": cid, "message": message})
        if not isinstance(ch, dict):
            P("blocks", "char.id", "a character must be an object"); continue
        if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9]{1,8}", cid):
            P("blocks", "char.id", "id must be 1 to 8 letters or digits (it is part of every generated name)")
            continue
        if cid in ids: P("blocks", "char.id", "two characters use the id %s" % cid)
        ids[cid] = ch
        for k in sorted(set(ch) - FIELDS):
            P("likely", "char.field.unknown", "field %r is not part of a character and is ignored" % k)
        base = ch.get("base")
        if base not in cast_types:
            P("blocks", "char.base", "%r is not a type a character can borrow (GET /api/cast)" % (base,))
            base = None
        sid = None
        try:
            area, name = b.set_id(ch.get("set"))
            sid = "%s/%s" % (area, name)
        except Exception as e:
            P("blocks", "char.set", str(e))
        tr = ch.get("translate")
        if not (isinstance(tr, list) and len(tr) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in tr)):
            P("blocks", "char.position", "translate must be three numbers")
        ro = ch.get("rotate")
        if ro is not None and not (isinstance(ro, list) and len(ro) == 3 and all(isinstance(v, (int, float)) for v in ro)):
            P("blocks", "char.position", "rotate must be three numbers (radians) or left out")
        if base and mtag:   # (npc_pack: too long, or already a pack, schedule, flow, message file or row)
            from . import npc_pack
            for q in npc_pack.name_problems(game, names(doc, ch)["names"], cid):
                P(q["level"], q["code"], q["message"])
        # talk
        talk = ch.get("talk")
        if not isinstance(talk, list) or not _speaks(talk):
            P("blocks", "char.talk.empty", "talk needs at least one `say` step (or a Goes on to a part)")
        anims = animations(base, game) if base else None
        usable = {c["command"]: c["usable"] for c in anims["commands"]} if anims else {}

        def anim_check(cmd, where):
            if not base or cmd in (None, ""): return
            u = usable.get(cmd)
            if u == "partly":
                P("likely", "char.anim.partly", "%s: %s only partly works for %s (some of its steps use movements it doesn't have)." % (where, cmd, base))
            elif u != "yes":
                P("blocks", "char.anim", "%s: %s cannot play %r (%s)" % (where, base, cmd,
                  "not one of its commands" if cmd not in usable else "usable: %s" % u))
        anim_check(ch.get("idle") or (default_idle(base, game) if base else None), "idle")
        # the parts (trees a `goto` goes on to): named, each with steps, no part going on to itself through others (the talk would never end)
        parts = ch.get("parts")
        pnames = set()
        if parts is not None:
            if not isinstance(parts, list) or len(parts) > PARTS_MAX:
                P("blocks", "char.parts", "parts must be a list of at most %d parts" % PARTS_MAX); parts = []
            for k, pt in enumerate(parts):
                nm_ = pt.get("name") if isinstance(pt, dict) else None
                if not isinstance(nm_, str) or not PART_NAME.match(nm_):
                    P("blocks", "char.part.name", "parts[%d]: a part's name is letters, digits and spaces, starting with a letter (up to 31)" % k); continue
                if part_entry(nm_).lower() in {part_entry(x).lower() for x in pnames}:
                    P("blocks", "char.part.name", "parts[%d]: two parts are called %s" % (k, nm_)); continue
                pnames.add(nm_)
                if not isinstance(pt.get("talk"), list) or not pt["talk"]:
                    P("blocks", "char.part.empty", "part %s has no steps" % nm_)
                elif isinstance(pt["talk"][0], dict) and "end" in pt["talk"][0]:
                    P("blocks", "char.part.empty", "part %s starts with an End: nothing in it is said" % nm_)
        lists = [("talk", talk if isinstance(talk, list) else [])] + [("talks[%d].talk" % i, v.get("talk")) for i, v in enumerate(ch.get("talks") or []) if isinstance(v, dict) and isinstance(v.get("talk"), list)] + \
            [("part %s" % pt["name"], pt["talk"]) for pt in (parts or []) if isinstance(pt, dict) and pt.get("name") in pnames and isinstance(pt.get("talk"), list)]
        calls = {}      # (who goes on to which part: for the loop check)
        for where0, L in lists:
            for where, st in _walk_steps(L, where0):
                if isinstance(st, dict) and "goto" in st: calls.setdefault(where0, set()).add(st["goto"])
            for where, st in _walk_ends(L, where0):
                P("likely", "char.talk.after-end", "%s: comes after an End or a Goes on to, so it is never said." % where)
        for nm_ in sorted(pnames):
            if _reaches(calls, nm_):
                P("blocks", "char.part.loop", "Part %s goes on to itself (through its own steps or other parts), so the talk would never end." % nm_)
        for where, st in [x for where0, L in lists for x in _walk_steps(L, where0)]:
            if not isinstance(st, dict):
                P("blocks", "char.talk.step", "%s: a step must be an object" % where); continue
            kinds = [k for k in STEP_KEYS if k in st]
            if len(kinds) != 1:
                P("blocks", "char.talk.step", "%s: a step needs exactly one of %s" % (where, ", ".join(STEP_KEYS))); continue
            if "say" in st:
                plain = _text_problems(st["say"], where, P, cols)
                texts = [plain] if plain else []
                anim_check(st.get("anim"), where)
                if "choice" in st:
                    c = st["choice"]
                    if not isinstance(c, list) or not 2 <= len(c) <= 4:
                        P("blocks", "char.choice.count", "%s: a choice needs 2 to 4 answers" % where)
                    else:
                        for j, o in enumerate(c):
                            if not isinstance(o, dict):
                                P("blocks", "char.talk.step", "%s.choice[%d]: an answer must be an object" % (where, j)); continue
                            pl = _text_problems(o.get("label"), "%s.choice[%d].label" % (where, j), P, cols)
                            if pl: texts.append(pl)
                if font is None: font = _font(game)
                bad = sorted({c for t in texts for c in t if c not in font and c != "\n"})
                if bad:
                    P("likely", "char.text.font", "%s: letters the game's English text never uses, so they may not be in "
                      "its font: %s" % (where, " ".join(bad[:20])))
            elif "play" in st:
                if not isinstance(st["play"], str) or not st["play"]: P("blocks", "char.talk.step", "%s: an Animation step needs an animation picked" % where)
                else: anim_check(st["play"], where)
            elif "ifFlag" in st:
                f = st["ifFlag"]
                if not isinstance(f, str) or not f:
                    P("blocks", "char.talk.step", "%s: ifFlag needs a flag name" % where)
                elif any(not isinstance(st.get(k, []), list) for k in ("then", "else")):
                    P("blocks", "char.talk.step", "%s: ifFlag's then and else are lists of steps" % where)
                elif flag_kind(f, game) is None and f not in set_flags:
                    P("likely", "char.flag.unset", "%s: checks %s, which no talk sets. It is never set, so the talk always goes the 'is not set' way." % (where, f))
                else:
                    P("untested", "char.ifflag", "%s: the talk checks %s with the game's own flag check. "
                      "Not tried in the game yet." % (where, f))
            elif "end" in st:
                if st["end"] is not True: P("blocks", "char.talk.step", "%s: end is true" % where)
                elif "once" in st and not isinstance(st["once"], bool): P("blocks", "char.talk.step", "%s: once is true or false" % where)
                elif st.get("once"): P("untested", "char.once", "%s: Only once sets a saved flag here, so the talk is not picked again "
                                       "(as the game's own first talks do). Not tried in the game yet." % where)
            elif "goto" in st:
                if st["goto"] not in pnames: P("blocks", "char.part.missing", "%s: goes on to %r, which is not one of this person's parts" % (where, st["goto"]))
                else: P("untested", "char.part", "%s: goes on to the part %s, the way the game's own talks do. Not tried in the game yet." % (where, st["goto"]))
            elif "give" in st:
                it = st["give"]
                if not isinstance(it, str) or it not in givable(game):
                    P("blocks", "char.give", "%s: %r is not an item the game can hand over. Pick one from the list." % (where, it))
                else:
                    P("untested", "char.give", "%s: hands Link %s the way the game's own people do. Not tried in the game yet." % (where, it))
                if "once" in st and not isinstance(st["once"], bool): P("blocks", "char.talk.step", "%s: once is true or false" % where)
                elif st.get("once"): P("untested", "char.give.once", "%s: Only once sets a saved flag when the item is handed over; "
                                       "after that this step is passed over and the talk goes on. Not tried in the game yet." % where)
            elif "setFlag" in st:
                f = st["setFlag"]
                if not isinstance(f, str) or not f:
                    P("blocks", "char.talk.step", "%s: setFlag needs a flag name" % where)
                elif flag_kind(f, game) not in (None, "Bool"):
                    P("blocks", "char.flag.kind", "%s: %s is not a yes-or-no flag, so a talk can't set it." % (where, f))
                elif refs.flag_defined(f, game):
                    P("likely", "char.flag.story", "%s: %s is one of the game's own flags, so setting it may change the "
                      "story's progress." % (where, f))
                elif flag_kind(f, game) is None and not savedflags.enabled():
                    P("likely", "char.flag.off", "%s: %s is a flag of your own, and saved flags are switched off, so the game does not keep it." % (where, f))
                elif flag_kind(f, game) is None:
                    P("untested", "char.flag.new", "%s: %s is a flag of your own. It is added to the game as a saved flag that starts "
                      "off. A talk's own flag has not been tried in the game yet." % (where, f))
        path = ch.get("path")
        if path:
            if anims and not anims["canWalk"]:
                P("blocks", "char.path.walk", "This character has no walking movement, so it would slide along the path.")
            else:
                P("untested", "char.path", "Walking paths can't be built yet, so the character stands where it is placed.")
        if ch.get("showsWhen") is not None:
            P("blocks", "char.showsWhen", "showsWhen is not supported yet (it needs level logic, not decoded)")
        talks = ch.get("talks")
        if talks is not None:
            from . import story
            if not isinstance(talks, list) or len(talks) > TALKS_MAX:
                P("blocks", "char.talks", "talks must be a list of at most %d speech sets" % TALKS_MAX)
            else:
                tnames = set()
                for i, v in enumerate(talks):
                    if not isinstance(v, dict):
                        P("blocks", "char.talks", "talks[%d]: a talk must be an object" % i); continue
                    if "all" in v and not isinstance(v["all"], list):
                        P("blocks", "char.when.flag", "talks[%d]: `all` is a list of checks" % i); continue
                    nm_ = v.get("name")
                    if nm_ is not None and (not isinstance(nm_, str) or not PART_NAME.match(nm_)):
                        P("blocks", "char.talk.name", "talks[%d]: a talk's name is letters, digits and spaces, starting with a letter (up to 31)" % i)
                    elif nm_ is not None:
                        if _pk(nm_) in tnames: P("blocks", "char.talk.name", "talks[%d]: two talks are called %s" % (i, nm_))
                        tnames.add(_pk(nm_))
                    pr = v.get("priority")
                    if pr is not None and (not isinstance(pr, (int, float)) or isinstance(pr, bool)):
                        P("blocks", "char.talk.priority", "talks[%d]: priority is a number" % i)
                    for c in conditions(v):
                        f = c.get("flag")
                        if not isinstance(f, str) or not FLAG_NAME.match(f):
                            P("blocks", "char.when.flag", "talks[%d]: a check needs a flag (a story mark, an item, or one of your own)" % i)
                        elif flag_kind(f, game) is None and f not in set_flags:
                            P("likely", "char.when.unset", "talks[%d] waits for %s, which no talk sets, so it is never said." % (i, f))
                        elif flag_kind(f, game) not in (None, "Bool", "BoolExp"):
                            P("blocks", "char.when.flag", "talks[%d]: %s is a %s of the game's, not a flag that is set or not" % (i, f, flag_kind(f, game)))
                    t2 = v.get("talk")
                    if not isinstance(t2, list) or not _speaks(t2):
                        P("blocks", "char.talk.empty", "talks[%d]: needs at least one `say` step (or a Goes on to a part)" % i)
                        continue
                for i, v in talk_order(ch):
                    if not conditions(v) and not _once(v.get("talk")):
                        P("likely", "char.talk.shadow", "talks[%d] has no checks and no Only once End. It is always said, so the talks below it "
                          "and the usual talk never are." % i)
                if talks:
                    P("untested", "char.talks", "which talk is said is built as the game's own people choose theirs: a row of checks at the start, asked "
                      "highest priority first; the first talk whose checks all hold is said, else the usual talk (read off the game's flows: "
                      "234 of the 275 talk entries of its people start with such a row). Not seen in the game")
        if _once(ch.get("talk")):
            P("likely", "char.once.main", "The usual talk has an Only once End: once it is said, they say nothing unless another talk's checks hold.")
        if base and sid:
            here = _cached(("types_in", game.romfs, sid),
                           lambda: {a["Gyaml"] for _, a in build.Layout(game, *sid.split("/")).actors()})
            if base not in here:
                P("untested", "char.base.notInArea", "The game places no character like this in this map, so its look may not load here. "
                  "Not tried in the game yet.")
    return out


# ------------------------------------------------------------------------------------------------------ build
def _placement_changes(doc, ch, game):
    """the build.py `add` changes that place one character: an AnchorAction1 and the base type linked to it (renamed
    to the character's type afterwards). Both in the file the base is placed in most."""
    from . import build
    cnt = build.Builder(game).index.count.get(ch["base"], {"Static": 0, "Dynamic": 0})
    w = "Static" if cnt["Static"] >= cnt["Dynamic"] else "Dynamic"
    yaw = float((ch.get("rotate") or [0, 0, 0])[1])
    cid = "char:%s" % ch["id"]
    return [
        {"id": cid + ":anchor", "set": ch["set"], "op": "add", "type": ANCHOR, "file": w,
         "translate": list(ch["translate"]), "rotate": [0.0, yaw, 0.0], "dynamic": {}, "replace_dynamic": True},
        {"id": cid, "set": ch["set"], "op": "add", "type": ch["base"], "file": w,
         "translate": list(ch["translate"]), "rotate": [0.0, yaw, 0.0], "dynamic": {}, "replace_dynamic": True,
         "links": [{"to": "@" + cid + ":anchor", "name": "Reference", "type": "Reference"}]},
    ]


def build(doc, out_dir, game=None, built=None, baked=()):
    """Write every character of `doc` into <out_dir>\\romfs. Also rewrites the layouts the characters stand in, with
    the document's own changes applied first (the same result build.py gives, plus the characters). Writes nothing
    when a problem blocks. Report: {ok, characters: [...], files: [{path, size, original_size, compressed, dict_id}],
    sizeTable, rows: {table: proof}, log, problems}.
    `built`: the romfs paths oot/build.py has just written into <out_dir> from this same document (Play's build gives them). A layout of a
    set no character stands in is that same file already, so it is not encoded and written a second time (9 of the 10 on a Kokiri
    Forest test level). Without `built` every layout is written, as a build of the characters alone needs.
    `baked`: [(set id, hash)] of the pieces that build gave a baked-light entry and so placed Bakeable (oot/bakeentry.py): placed Bakeable here
    too. Until 2026-11-16 this build wrote every layout again without that mark, so a level with a person in it lost it on every such piece."""
    from . import build as bld
    game = _game(game)
    chars = (doc or {}).get("characters") or []
    probs = validate(doc, game)
    report = {"ok": False, "characters": [], "files": [], "sizeTable": [], "rows": {}, "log": [], "problems": probs}
    if not chars:
        report["ok"] = True
        return report
    if any(p["level"] == "blocks" for p in probs): return report
    romfs = os.path.join(out_dir, "romfs")
    for rel in TABLES + tuple(msbt.mals_path(l) for l in msbt.LANGUAGES):
        if os.path.exists(os.path.join(romfs, rel.replace("/", os.sep))):
            probs.append({"level": "likely", "code": "char.shared", "change": None, "character": None,
                          "message": "%s was already in the output (from another source): it is replaced by the "
                                     "game's table plus the characters' rows" % rel})
    from . import npc_pack
    flows = _flows(game)
    tflags = talk_flags(doc, game)

    def is_exp(f): return flag_kind(f, game) == "BoolExp"
    wanted = {}   # rel -> (bytes as written, decompressed size, original size or None, size-table entry or None)
    messages, packed = {}, []
    for ch in chars:
        nm = names(doc, ch)
        base = ch["base"]
        idle = ch.get("idle") or default_idle(base, game)
        # flow and messages (this module)
        counter = {"talk": 0, "choice": 0}      # (one message file for the character: every list's labels count on)
        cid = ch["id"]
        part_once = {_pk(pt["name"]): tflags["once"][(cid, "part/" + _pk(pt["name"]))] for pt in ch.get("parts") or [] if (cid, "part/" + _pk(pt["name"])) in tflags["once"]}

        gives = {s[5:]: nm_ for (c, s), nm_ in tflags["once"].items() if c == cid and s.startswith("give/")}
        def fx(sec): return {"own": tflags["own"], "exp": is_exp, "once": tflags["once"].get((cid, sec)), "parts": part_once, "give": gives}
        msgs = {}
        parts = {}      # (the parts: entry points of the person's flow file, which any of its talks can go on to)
        for pt in ch.get("parts") or []:
            ps, pm = _steps_to_flow(pt["talk"], counter, fx("part/" + _pk(pt["name"])))
            msgs.update(pm)
            parts[part_entry(pt["name"])] = ps
        # WHICH TALK IS SAID: a row of checks at the start, the first talk whose checks all hold (the game's own way; see `talks` at the top). Pick_<k>: the
        # row from the k-th talk on, an entry point of its own, so a talk that fails a check goes on to the next with no copy of the rest
        main, mm = _steps_to_flow(ch["talk"], counter, fx("talk"))
        msgs.update(mm)
        done = tflags["once"].get((cid, "talk"))
        fallback = [evfl.IfFlag(done, (evfl.End(),), tuple(main))] if done else main
        picks = []
        for i, v in talk_order(ch):
            sec = "talks/" + _talk_key(v, i)
            body, mb = _steps_to_flow(v["talk"], counter, fx(sec))
            msgs.update(mb)
            conds = [(c["flag"], bool(c.get("not"))) for c in conditions(v)]
            if tflags["once"].get((cid, sec)): conds.append((tflags["once"][(cid, sec)], True))
            picks.append((conds, body))

        def row(k):
            if k == len(picks): return list(fallback)
            conds, body = picks[k]
            fail = (evfl.SubFlow("", "Pick_%d" % (k + 1)), evfl.End())
            out = tuple(body)
            for f_, neg in reversed(conds):
                out = (evfl.IfFlag(tflags["own"].get(f_, f_), fail if neg else out, out if neg else fail, exp=is_exp(f_)),)
            return list(out)
        for k in range(1, len(picks) + 1): parts["Pick_%d" % k] = row(k)
        f = evfl.talk_flow(nm["flow"], row(0), init_talk=_init_talk(base, game), entry="Talk", msbt=nm["msbt"], parts=parts,
                           last=[evfl.SetFlag(tflags["ended"][cid])] if cid in tflags["ended"] else None)      # (the Logic's "talk ends": every end sets it)
        data = evfl.write(f)
        wanted[nm["flowFile"]] = (game.compress(data, 1), len(data), None, None)
        subs = subflow_list(f.flowchart, "Talk", flows)
        variants = []      # (no flow per later talk any more: the row of checks picks the talk inside the one flow)
        messages[nm["message"]] = msbt.write(msbt.new(msgs))
        # pack, schedule and rows (npc_pack). Action1: stand at the AnchorAction1 the placement links (D4)
        packed.append({"id": ch["id"], "base": base, "idle": idle, "actionType": "Action1",
                       "talkRow": _base_talk_row(base, game), "entry": "Talk", "subflows": subs, "variants": variants})
        report["characters"].append(dict({k: v for k, v in nm.items() if k != "names"}, id=ch["id"], base=base,
                                         set=ch["set"], subFlows=subs, messages=len(msgs)))
        report["log"].append("[%s] %s from %s: flow %d events, %d messages, idle %s" %
                             (ch["id"], nm["type"], base, len(f.flowchart.events), len(msgs), idle))
    pk = npc_pack.character_files(game, str(doc.get("modId") or doc.get("name", "")), packed)   # (a level with a mod ID names its characters by it)
    if pk["problems"]:
        report["problems"] += [dict(q, level="blocks") for q in pk["problems"]]
        return report
    for fd in pk["files"]:
        wanted[fd["path"]] = (fd["data"], fd["size"], fd["original_size"], fd["sizeTable"])
        if "rows" in fd:
            # (the Tag table is a bit matrix, not a list of rows: its own check, oot/tags.py `proof`)
            from . import tags
            data = game.decompress(fd["data"])
            if fd["path"] in {npc_pack.table_path(game, t) for t in npc_pack.TABLES}: report["rows"][fd["path"]] = rows_proof(fd["path"], data, fd["rows"], game)
            else: report["rows"][fd["path"]] = tags.proof(game, data, fd["rows"])
    # placement: the document's changes, then each character's (as the base type), then renamed
    b = bld.Builder(game)
    b.mod_name = str(doc.get("name", ""))
    b.mod_id = str(doc.get("modId") or "")
    doc2 = copy.deepcopy(doc)
    doc2["changes"] = list(doc2.get("changes") or [])
    for ch in chars: doc2["changes"] += _placement_changes(doc, ch, game)
    from . import cutstudio
    speaks = cutstudio.speakers(doc)
    layouts, log, warn, made = b.apply(doc2)
    errors = [w for w in warn if w.get("level") == "error"]
    if errors:
        report["problems"] += [{"level": "blocks", "code": "char.place", "change": w.get("change"), "character": None,
                                "message": w.get("message")} for w in errors]
        return report
    for ch in chars:
        cid = "char:%s" % ch["id"]
        lay = layouts[b.set_id(ch["set"])[0] + "/" + b.set_id(ch["set"])[1]]
        h = bld.parse_hash(made[cid])
        w, a = lay.find(h)
        a["Gyaml"] = names(doc, ch)["type"]
        for k in ("Presence", "Dynamic", "Name"): a.pop(k, None)
        if ch["id"] in speaks: a["Name"] = cutstudio.speaker_name(ch["id"])      # (a studio cutscene's speaker: its flow's actor binds this Name, oot/cutstudio.py)
        rc = next(r for r in report["characters"] if r["id"] == ch["id"])
        rc.update(hash=made[cid], anchorHash=made[cid + ":anchor"], file=w)
    report["log"] += [l for l in log if "] " in l and l.split("] ", 1)[0].lstrip("[").startswith("char:")]
    stood_in = {"/".join(b.set_id(ch["set"])[:2]) for ch in chars}
    for sid, h in baked:
        a = layouts[sid].find(bld.parse_hash(h))[1] if sid in layouts else None
        if a is not None and a.get("Bakeable") is not True: a["Bakeable"] = True      # (false on a solid copy, no key on a Solid piece baked as still scenery: oot/stillbake.py)
    # (BOTH WRITERS' MARKS KEPT. The layout of a set a character stands in was written by oot/build.py already, and its late steps mark pieces Bakeable after
    # the placing this apply repeats: the area-light entries (oot/bakeentry.py) and a placed Full Room's own light (oot/roomlight.py, 874 pieces in a
    # test level). Written again from this apply, they lost the mark and the game left them unlit: a reported bug, 2026-11-26, placed rooms' baked light
    # not working (Graveyard child, where the level's people stand, 404 listed pieces unmarked; the adult set, no people, kept all). So each piece takes
    # Bakeable as the build wrote it, by its Hash, from the build's own file of its set)
    if built is not None:
        for key in stood_in:
            lay = layouts.get(key)
            if lay is None: continue
            was = {}
            for w in lay.rel:
                if lay.rel[w] not in built: continue
                p = os.path.join(romfs, *lay.rel[w].split("/"))
                if not os.path.isfile(p): continue
                with open(p, "rb") as fh: root = byml.read(game.decompress(fh.read()))[1]
                for x in root.get("Actors", []) or []:
                    if "Hash" in x: was[int(x["Hash"])] = x.get("Bakeable")
            for _w, a in lay.actors():
                h = int(a.get("Hash", -1))
                if h not in was: continue      # (a character and its anchor: new here)
                if was[h] is None: a.pop("Bakeable", None)
                else: a["Bakeable"] = was[h]
    for key, lay in layouts.items():
        for w in lay.rel:
            if built is not None and key not in stood_in and lay.rel[w] in built: continue
            data = lay.encode(w)
            if byml.same(lay.root[w], byml.read(data)[1]) is not None: raise ValueError("%s: did not read back" % lay.rel[w])
            if data != lay.orig[w]:
                wanted[lay.rel[w]] = (game.compress(data, lay.dict_id[w]), len(data), len(lay.orig[w]), None)
    # write (here, not npc_pack.write_files: the in-game tests build straight into mods\EditorTest_<what>, which it
    # refuses). Size-table entries: npc_pack.size_entry, oot.build's report shape
    for rel, (raw, size, orig, entry) in sorted(wanted.items()):
        path = os.path.join(romfs, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh: fh.write(raw)
        report["files"].append({"path": rel, "size": size, "original_size": orig, "compressed": len(raw),
                                "dict_id": frame_dict_id(raw) if rel.endswith(".zs") else 0})
        report["sizeTable"].append(entry or npc_pack.size_entry(game, rel, size, orig))
    for path in msbt.add_to_languages(game, messages, romfs):
        rel = os.path.relpath(path, romfs).replace(os.sep, "/")
        raw = open(path, "rb").read()
        size, orig = len(game.decompress(raw)), len(game.read(rel)[0])
        report["files"].append({"path": rel, "size": size, "compressed": len(raw), "original_size": orig,
                                "dict_id": frame_dict_id(raw)})
        report["sizeTable"].append(npc_pack.size_entry(game, rel, size, orig))
    report["ok"] = True
    return report

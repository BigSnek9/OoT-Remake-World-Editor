"""A BUSINESS SCRUB'S OWN WORDS (a design decision, 2026-11-15: a Business Scrub of one's own, with chosen wares and words; oot/scrubs.py and the
Sells lists are the "sells" half).

WHAT THE GAME DOES, read from its flow `Enemy_Scrub_Business_Common` (Event/EventFlow): every plain scrub talk of the game (`Enemy_Scrub_Business_Arrow_01`,
`_Bomb_01`, `_DekuSeed_01`, the unused `_Shield_Deku`, ...) is one step: it runs the shared shop part `Enemy_Scrub_Business_Seed` with three lines as settings:
  Greeting_00   what he says when Link catches him (the shop asks EventQueryScrubBusinessTalkType: 0)     "Squee... Ya got me! ... Let me sell ya the good stuff"
  Greeting02    the same moment, the other way it can go (TalkType 1)                                     "Ya got me—I give up! I'll sell ya the good stuff ..."
  Greeting_01   when Link talks to him again (EventQueryScrubBusinessIsFirstTalk: 0)                       "I'll sell ya the good stuff!"
The shop part then sells his `ScrubBusiness_ShopItemActorName0..2` (one to three things: Arrow_01's scrub sells three, DekuStickPouch_01's one). Each talk is
one row of the event table (EventSetting, plus its GameAnalyzedEventInfo row with the shop music), and the scrub names its row in `TalkEventName`. The game's
`Enemy_Scrub_Business_Dream` flow is a talk in a file of its own that declares the scrub as one of its actors and calls into the Common file: a talk does
not have to live in the Common file.

THE RULE: the document's `text` change (the signs' {"op": "text", "hash", "text"}: pages split by a blank line, the same limits) on a piece of a kind in
TALKERS gives it its own words. The build makes, per such piece:
  - its line: label `MkScrub_<hash>` in the signs' message file (msbt.SIGN_FILE: one file, every language, written by the signs' writer);
  - its talk: Event/EventFlow/<row>.bfevfl.zs, a copy of the game's talk step (LIKE's) with the "caught" lines (OWN) pointing at its line, in a file of its
    own that declares the scrub as the Dream file does; the "again" line stays the game's;
  - its rows: LIKE's two rows copied under <row> (that flow, that entry; the analyzed row's SubFlowList worked out from the flow, as the game's are);
  - its `TalkEventName` set to <row> after everything else (oot/build.py, after oot/scrubs.py fills in what a scrub sells by default), so the Talk list
    is not used for it.
Rows are only added (oot/camerarow.py's way); the characters' writer rewrites the tables, so oot/project.py puts them back (`add_rows`).
Not seen in the game."""
import copy

from . import byml, evfl, msbt, npc_pack

TALKERS = {      # kind -> its talk: the game's flow, a talk of the game's to copy (its step, its rows), and which of its line settings are "when caught"
    "Enemy_Scrub_Business": {"flow": "Enemy_Scrub_Business_Common", "like": "Enemy_Scrub_Business_Arrow_01", "own": ("Greeting_00", "Greeting02"),
                             "say": "What he says when Link catches him. When Link talks to him again he says the game's line."},
}
TABLES = ("EventSetting", "GameAnalyzedEventInfo")
FLOW = "Event/EventFlow/%s.bfevfl.zs"
FLOW_REF = "Work/Event/EventFlow/%s.evfc"


def kind_of(game, t):
    """the kind in TALKERS a placed type is (a variant copy is still its enemy), or None"""
    if t in TALKERS: return t
    try:
        from . import enemyset
        base = enemyset.base_of(t)
    except Exception:
        return None
    return base if base in TALKERS else None


def label(h):
    """the message label of a piece's own words (in the signs' file)"""
    return "MkScrub_%016x" % (int(h, 16) if isinstance(h, str) else int(h))


def row_id(kind, h):
    return "%s_Mk%016x" % (kind, int(h, 16) if isinstance(h, str) else int(h))


def _game_flow(game, name):
    from . import npc
    return npc._flows(game).get(name)


def _step(game, kind):
    """the game's talk step to copy: the one sub-flow call LIKE's entry is"""
    t = TALKERS[kind]
    fc = _game_flow(game, t["flow"])
    if fc is None or t["like"] not in fc.entry_points: raise ValueError(f"the game's flow {t['flow']} has no talk {t['like']}")
    e = fc.events[fc.entry_points[t["like"]].main]
    if e.type != evfl.SUBFLOW or e.next not in (None, evfl.NONE): raise ValueError(f"{t['like']} is no longer one sub-flow step: read it again")
    actor = next((a for a in fc.actors if a.name == kind and not a.sub_name), None)
    return e, actor


def flow(game, kind, h):
    """the talk file of one piece: (its EventFlowFile, the bytes)"""
    t = TALKERS[kind]
    e, actor = _step(game, kind)
    params = copy.deepcopy(e.params) or {}
    for k in t["own"]:
        if k not in params: raise ValueError(f"{t['like']}'s step has no line setting {k}")
        params[k] = "EventFlowMsg/%s:%s" % (msbt.SIGN_FILE.rsplit("/", 1)[-1].rsplit(".", 1)[0], label(h))
    rid = row_id(kind, h)
    f = evfl.talk_flow(rid, [evfl.SubFlow(e.flowchart or t["flow"], e.entry, params)], entry=rid)
    if actor is not None: f.flowchart.actors.append(copy.deepcopy(actor))      # (the scrub, declared as the game's Dream file declares it)
    return f, evfl.write(f)


def rows(game, kind, h, table, have=None):
    """<row> for `table`: LIKE's row copied (EventSetting: our flow and entry; the analyzed one: what our flow calls)"""
    from . import npc
    t = TALKERS[kind]
    rid = row_id(kind, h)
    names = {"eventRow": rid, "flowRef": FLOW_REF % rid}
    src = have if have is not None else npc_pack.read_table(game, table)[0]
    if table == "EventSetting": return npc_pack.event_setting_row(game, t["like"], names, entry=rid, rows=src)
    f, _ = flow(game, kind, h)
    return npc_pack.analyzed_event_row(game, t["like"], names, npc.subflow_list(f.flowchart, rid, npc._flows(game)), rows=src)


def add_rows(game, table, data, talks):
    """a table's decompressed bytes with the rows of `talks` ([(kind, hash)]) added where missing"""
    v, cur, be = byml.read(data)
    have = {r.get("__RowId") for r in cur}
    src = npc_pack.read_table(game, table)[0]
    new = [rows(game, k, h, table, src) for k, h in talks if row_id(k, h) not in have]
    return byml.write(npc_pack.insert_rows(cur, new), v, be) if new else data


def files(game, talks, wanted=None):
    """[{path, data (decompressed), dict_id, original_size}]: each talk's flow, and both tables with the rows, on top of what `wanted` (build.py's
    {rel: (data, dict_id, original size)}) already has for them"""
    out = []
    for k, h in talks:
        _, data = flow(game, k, h)
        out.append({"path": FLOW % row_id(k, h), "data": data, "dict_id": 1, "original_size": None})
    for t in TABLES:
        _, info = npc_pack.read_table(game, t)
        rel = info["path"]
        have = (wanted or {}).get(rel)
        data = have[0] if have else game.read(rel)[0]
        out.append({"path": rel, "data": add_rows(game, t, data, talks), "dict_id": info["dictId"], "original_size": info["size"]})
    return out


def finish(b, lay):
    """after everything else in a layout: each piece with its own words names its own talk row (log lines)"""
    from .build import to_byml, hexh
    out = []
    for (sid, h), t in sorted(getattr(b, "texts", {}).items()):
        if sid != lay.id or not t.get("talk"): continue
        w, a = lay.find(h)
        if a is None: continue
        d = a.setdefault("Dynamic", {})
        rid = row_id(t["talk"], h)
        d["TalkEventName"] = to_byml(rid, d.get("TalkEventName"))
        out.append(f"{a['Gyaml']} {hexh(h)}: says its own words (talk {rid})")
    return out

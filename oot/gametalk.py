"""STEPS OF YOUR OWN IN A GAME PERSON'S TALK (a design decision, 2026-11-16: flag checks of your own, the talk
going down a different path when one is or isn't true). NPC Dialogue's padlock taken off, a + on an arrow of the game's own talk puts steps there: a box, a question, a
flag set, a flag check with its two ways. Not seen in the game.

THE LEVEL'S `talkSteps`: [{"flow": <the talk file's name>, "at": <the arrow>, "steps": [<steps>]}]
  at {"after": <event name>}              the arrow out of that step of the game's (an action, a sub-flow call or a join: its one next)
     {"after": <event name>, "case": v}   the arrow of a check's (or a question's) way v
     {"entry": <entry point>}             the arrow from where a part starts to its first step
  steps: the character schema's (oot/npc.py): {"say", "anim"?}, {"say", "choice": [{"label", "then"}], "anim"?}, {"setFlag", "value"}, {"ifFlag", "then",
         "else"}; the last one goes on where the arrow went. (Give is not offered here: a game person's talk row would need its sub-flow list changed.)
Event names are unique in every one of the game's 640 talk files, and each entry point's sub-flow list is exactly the sub-flow steps it reaches (read
2026-11-16): so an arrow is named by the step it leaves, and a file stays as the game would have made it.

THE BUILD, per talk file: the game's file read (oot/evfl.py: byte exact), the steps made as events at its end (named MkEvent<n>), the arrow pointed at the
first of them; written whole as Event/EventFlow/<flow>.bfevfl.zs. A box's words are a new line in the file's own message file (the one most of its boxes
use): label MkTalk_<nnn>, an answer 9<nnn> (the game names answers by number). New lines are added in every language (the English words: the game has no
other), so no language is missing a line the talk names; the game's own lines stay as they are (oot/words.py changes those).

A GAME PERSON'S TALK ENDED (the Logic's "Talked to" on one of the game's people, 2026-11-23). A `talk` When's who is
trigger.GAME_WHO + the person's actor type: the game's talk files and its own "has talked" flags are per kind of person, so two Kokiri of one kind are one person here too.
Every talk Link can start with that kind (`talk_entries`: its schedule's talk rows, and the story steps' schedules in Pack/AIScheduleParam.pack.zs) gets a
SetFlag step (GameDataActor.EventTriggerSetGameDataBool, the game's own way: 574 of its talk steps set a talk's flags so) on every arrow that ends the talk
(`end_arrows`), in the same file as any steps of the level's own (`files`, `ends`). Not the game's HaveTalked.<actor>: [program] its people's shared AI
(NpcCommon.event.root and five more) sets that as the person turns to greet Link, at the start of a talk (OneShotAIScheduleRequestSetHaveTalked fn 0x28aa680
asks, the schedule's 0x3e12d8 writes it), and only 224 kinds have one in the table."""
import collections
import copy

from . import evfl, msbt

FLOW = "Event/EventFlow/%s.bfevfl.zs"
LINE = "MkTalk_%03d"
ANSWER0 = 9000
KINDS = ("say", "setFlag", "ifFlag")
PACKED = "Pack/AIScheduleParam.pack.zs"      # (the story steps' schedules: <step>_<actor type>[_n].game__component__AIScheduleParam.bgyml, tasks/atlas/story.md)
_cache = {}


def _err(code, message, **k): return dict({"level": "blocks", "code": code, "message": message}, **k)


def _path(game, flow):
    """the talk file of a flowchart name (the file is named after it in all of the game's)"""
    p = FLOW % flow
    try:
        game.read(p)
        return p
    except Exception:
        return None


def read(game, flow):
    key = ("flow", game.romfs, flow)
    if key not in _cache:
        p = _path(game, flow)
        _cache[key] = (evfl.read(game.read(p)[0]), game.read(p)[1]) if p else None
    got = _cache[key]
    return (copy.deepcopy(got[0]), got[1]) if got else (None, None)


def message_file(fc):
    """the message file most of the flow's boxes use: "EventFlowMsg/<name>" (None: it says nothing)"""
    arcs = collections.Counter()
    for e in fc.events:
        if e.type != evfl.ACTION: continue
        a = fc.actors[e.actor] if e.actor < len(fc.actors) else None
        if a and e.action < len(a.actions) and a.actions[e.action] == "EventTalk" and isinstance((e.params or {}).get("MessageId"), str):
            arcs[e.params["MessageId"].partition(":")[0]] += 1
    return arcs.most_common(1)[0][0] if arcs else None


def talker(fc):
    """the actor that says most of the flow's boxes (Npc_EventStarter, the person Link talks to, in nearly all)"""
    who = collections.Counter()
    for e in fc.events:
        a = fc.actors[e.actor] if e.type == evfl.ACTION and e.actor < len(fc.actors) else None
        if a and e.action < len(a.actions) and a.actions[e.action] == "EventTalk": who[a.name] += 1
    return who.most_common(1)[0][0] if who else "Npc_EventStarter"


def _walk(steps, path="steps"):
    for i, st in enumerate(steps if isinstance(steps, list) else []):
        p = "%s[%d]" % (path, i)
        yield p, st
        if isinstance(st, dict):
            for j, o in enumerate(st.get("choice") or []):
                if isinstance(o, dict): yield from _walk(o.get("then") or [], "%s.choice[%d].then" % (p, j))
            if "ifFlag" in st:
                for side in ("then", "else"): yield from _walk(st.get(side) or [], "%s.%s" % (p, side))


def talk_entries(game, actor):
    """[(flow, entry)] of every talk Link can start with a game person of kind `actor`: the OnPlayerTalk rows of its schedule (the default part and the
    conditional ones, oot/npc.py talk_rows) and of the story steps' schedules for it; each row's flowchart and entry point (RSDB/EventSetting), when the
    game has that file and entry. Read once per kind"""
    key = ("entries", game.romfs, actor)
    if key in _cache: return _cache[key]
    from . import npc, byml
    from .files import sarc_read
    rows = []
    for t in npc.talk_rows(actor, game):
        if t["kind"] == "OnPlayerTalk": rows.append(t["row"])
    pk = ("packed", game.romfs)
    if pk not in _cache:
        try: _cache[pk] = {n.rsplit("/", 1)[-1].split(".", 1)[0]: bytes(d) for n, d in sarc_read(game.read(PACKED)[0]).items()}
        except Exception: _cache[pk] = {}
    for name, data in sorted(_cache[pk].items()):
        stem = name.rsplit("_", 1)[0] if name.rsplit("_", 1)[-1].isdigit() else name      # (a numbered copy: <step>_<actor>_1)
        if not stem.endswith("_" + actor): continue
        root = byml.read(data)[1]
        for part in [root.get("DefaultSchedule") or {}] + list(root.get("ConditionalSchedule") or []):
            for e in (part.get("EventEntry") or []) if isinstance(part, dict) else []:
                if str(e.get("$type", "")).endswith("OnPlayerTalk") and npc._row_of(e.get("EventName")): rows.append(npc._row_of(e.get("EventName")))
    table = npc._rows(npc.EVENT_SETTING, game)
    out = []
    for r in rows:
        row = table.get(r) or {}
        flow, entry = npc._flow_name(row.get("FlowchartFileName")), row.get("EntryPointName")
        if not flow or not entry or (flow, entry) in out: continue
        f, _ = read(game, flow)
        if f is not None and entry in f.flowchart.entry_points: out.append((flow, entry))
    _cache[key] = out
    return out


def end_arrows(fc, entry):
    """the arrows that end a talk started at `entry`: (set, where it went) for every way out of a step that goes nowhere (NONE) or to a RETURN, walked from
    the entry's first step. A sub-flow call is a step whose arrow goes on after the call comes back (its own part is not walked); a fork's ways meet at its
    join, which is walked"""
    ep = fc.entry_points[entry]
    ends = lambda x: x == evfl.NONE or (0 <= x < len(fc.events) and fc.events[x].type == evfl.RETURN)
    out = []
    if ends(ep.main): out.append(((lambda y: setattr(ep, "main", y)), ep.main))
    seen, stack = set(), [ep.main]
    while stack:
        x = stack.pop()
        if x == evfl.NONE or x in seen or x >= len(fc.events): continue
        seen.add(x)
        e = fc.events[x]
        if e.type in (evfl.ACTION, evfl.JOIN, evfl.SUBFLOW):
            if ends(e.next): out.append(((lambda y, e=e: setattr(e, "next", y)), e.next))
            else: stack.append(e.next)
        elif e.type in (evfl.SWITCH, evfl.SUBFLOW_SWITCH):
            for k, (v, to) in enumerate(e.cases):
                if ends(to): out.append(((lambda y, e=e, k=k: e.cases.__setitem__(k, (e.cases[k][0], y))), to))
                else: stack.append(to)
        elif e.type == evfl.FORK:
            stack.extend(list(e.forks) + [e.join])
    return out


def _target(fc, at):
    """(how to point the arrow at a new first step, where it went) for `at`, or a problem's words"""
    names = {e.name: i for i, e in enumerate(fc.events)}
    if not isinstance(at, dict): return None, "no place in the talk"
    if at.get("entry") is not None:
        ep = fc.entry_points.get(at["entry"])
        if ep is None: return None, "the talk has no part %r" % at["entry"]
        return (lambda x: setattr(ep, "main", x)), ep.main
    x = names.get(at.get("after"))
    if x is None: return None, "the talk has no step %r" % at.get("after")
    e = fc.events[x]
    if at.get("case") is None:
        if e.type not in (evfl.ACTION, evfl.SUBFLOW, evfl.JOIN): return None, "the step %r has more than one way on: pick one of its ways" % e.name
        return (lambda y: setattr(e, "next", y)), e.next
    if e.type != evfl.SWITCH: return None, "the step %r is not a check" % e.name
    k = next((k for k, (v, _) in enumerate(e.cases) if v == at["case"]), None)
    if k is None: return None, "the check %r has no way %r" % (e.name, at["case"])
    return (lambda y: e.cases.__setitem__(k, (e.cases[k][0], y))), e.cases[k][1]


def problems(game, edits):
    """[{"level", "code", "message", "flow"?, "path"?}] for the level's `talkSteps`"""
    out = []
    if not isinstance(edits, list): return [_err("talk.steps", "talkSteps must be a list")]
    seen = set()
    for n, ed in enumerate(edits):
        where = "talkSteps[%d]" % n
        if not isinstance(ed, dict) or not isinstance(ed.get("flow"), str) or not isinstance(ed.get("steps"), list):
            out.append(_err("talk.steps", "%s: needs a flow, a place and steps" % where)); continue
        f, _ = read(game, ed["flow"])
        fc = f.flowchart if f else None
        if fc is None: out.append(_err("talk.flow", "%s: the game has no talk file %s" % (where, ed["flow"]), flow=ed["flow"])); continue
        point, why = _target(fc, ed.get("at"))
        if point is None: out.append(_err("talk.at", "%s: %s (the game's talk may have changed)" % (where, why), flow=ed["flow"]))
        key = (ed["flow"], repr(sorted((ed.get("at") or {}).items())))
        if key in seen: out.append(_err("talk.at", "%s: two lists of steps on one arrow" % where, flow=ed["flow"]))
        seen.add(key)
        if not message_file(fc) and any(isinstance(st, dict) and "say" in st for _, st in _walk(ed["steps"])):
            out.append(_err("talk.words", "%s: this talk says nothing of its own, so it has no message file for a new box" % where, flow=ed["flow"]))
        for p, st in _walk(ed["steps"], where + ".steps"):
            if not isinstance(st, dict) or not any(k in st for k in KINDS):
                out.append(_err("talk.step", "%s: a step the game person's talk can not take (a box, a question, a flag, a flag check)" % p, path=p)); continue
            if "say" in st:
                if not str(st.get("say") or "").replace("{0.4}", "").strip(): out.append(_err("char.text.empty", "%s: a box with no words" % p, path=p))
                ch = st.get("choice")
                if ch is not None and (not isinstance(ch, list) or not 2 <= len(ch) <= 4 or any(not str((o or {}).get("label") or "").strip() for o in ch)):
                    out.append(_err("talk.choice", "%s: a question needs 2 to 4 answers, each with words" % p, path=p))
            if "setFlag" in st and not str(st.get("setFlag") or "").strip(): out.append(_err("talk.flag", "%s: a flag with no name" % p, path=p))
            if "ifFlag" in st and not str(st.get("ifFlag") or "").strip(): out.append(_err("talk.flag", "%s: a check with no flag" % p, path=p))
    if edits and not any(p["level"] == "blocks" for p in out):
        out.append({"level": "untested", "code": "talk.game", "message": "Steps added to one of the game's own talks have not been tried in the game yet."})
    return out


def _to_evfl(steps, ctr, msgs):
    """the schema's steps -> evfl steps; new lines into `msgs` ({label: markup}), labels counted by `ctr`"""
    out = []
    for st in steps or []:
        if "say" in st and st.get("choice"):
            q = LINE % ctr["line"]; ctr["line"] += 1
            msgs[q] = st["say"]
            opts, branches = [], []
            for o in st["choice"]:
                lab = "%04d" % ctr["answer"]; ctr["answer"] += 1
                msgs[lab] = o.get("label", "")
                opts.append(lab)
                branches.append(tuple(_to_evfl(o.get("then") or [], ctr, msgs)))
            out.append(evfl.Choice(q, tuple(opts), tuple(branches), st.get("anim") or ""))
        elif "say" in st:
            lab = LINE % ctr["line"]; ctr["line"] += 1
            msgs[lab] = st["say"]
            out.append(evfl.Talk(lab, st.get("anim") or ""))
        elif "setFlag" in st:
            out.append(evfl.SetFlag(st["setFlag"], st.get("value") is not False))
        elif "ifFlag" in st:
            out.append(evfl.IfFlag(st["ifFlag"], tuple(_to_evfl(st.get("then") or [], ctr, msgs)), tuple(_to_evfl(st.get("else") or [], ctr, msgs))))
    return out


def apply(game, flow, edits, ends=None):
    """(the flow file with every edit of `flow` in it, its dict id, {message file: {label: markup}}). `ends`: {entry: [flag]}, each flag set true at every
    end of the talk started there (a game person's talk ended, the Logic's "Talked to"), after the level's own steps are in, so their ends are ends too"""
    fc_file, did = read(game, flow)
    fc = fc_file.flowchart
    arc = message_file(fc)
    b = evfl._Builder.__new__(evfl._Builder)
    b.fc, b.msbt = fc, (arc or "").partition("/")[2]
    # (a new box is said by whoever says most of the file's boxes: the person Link talks to, as the game's own boxes are)
    who = talker(fc)
    b.talker = lambda action: b.actor(who, action, extra={"ExceptionalBindType": 1} if who == "Npc_EventStarter" else None)
    have = set()
    if arc:
        try: have = set(msbt.read(_arc_file(game, "USen", arc + ".msbt")).messages)
        except Exception: have = set()
    ctr = {"line": 0, "answer": ANSWER0}
    while LINE % ctr["line"] in have: ctr["line"] += 1
    msgs = {}
    # (every arrow is found first, on the game's own events, then pointed at its new steps: one edit can not move another's arrow)
    places = []
    for ed in edits:
        point, was = _target(fc, ed["at"])
        if point is None: raise ValueError("%s: %s" % (flow, was))
        places.append((point, was, ed))
    for point, was, ed in places:
        n0 = len(fc.events)
        first = b.steps(_to_evfl(ed["steps"], ctr, msgs), was)
        for k in range(n0, len(fc.events)): fc.events[k].name = "MkEvent%d" % k
        point(first)
    for entry, flags in sorted((ends or {}).items()):      # (one chain of SetFlags for each place a talk ends at: nowhere, or each RETURN)
        if entry not in fc.entry_points: raise ValueError("%s: the talk has no part %r" % (flow, entry))
        chains = {}
        for point, was in end_arrows(fc, entry):
            if was not in chains:
                n0 = len(fc.events)
                chains[was] = b.steps([evfl.SetFlag(f, True) for f in sorted(set(flags))], was)
                for k in range(n0, len(fc.events)): fc.events[k].name = "MkEvent%d" % k
            point(chains[was])
    if any(lab in have for lab in msgs): raise ValueError("%s: a new line's label is the game's already" % flow)
    for name, ep in fc.entry_points.items(): ep.sub_flow_events = evfl.sub_flows_reachable(fc, ep.main)      # (the game's own rule: the same lists as before)
    return fc_file, did, ({arc + ".msbt": msgs} if msgs else {})


def _arc_file(game, lang, name):
    from .files import sarc_read
    key = ("arc", game.romfs, lang)
    if key not in _cache: _cache[key] = sarc_read(game.read(msbt.mals_path(lang))[0])
    return _cache[key][name]


def files(game, edits, ends=None):
    """([{path, data (decompressed), dict_id, original_size}], {message file: {label: markup}}) for the level's `talkSteps` and `ends` ({flow: {entry: [flag]}}:
    the flags a game person's talk sets as it ends, the Logic's "Talked to"): one file per talk, with both in it"""
    by = collections.OrderedDict()
    for ed in edits or []: by.setdefault(ed["flow"], []).append(ed)
    for flow in sorted(ends or {}): by.setdefault(flow, [])
    out, lines = [], {}
    for flow, eds in by.items():
        f, did, m = apply(game, flow, eds, (ends or {}).get(flow))
        p = _path(game, flow)
        out.append({"path": p, "data": evfl.write(f), "dict_id": did, "original_size": len(game.read(p)[0])})
        for k, v in m.items(): lines.setdefault(k, {}).update(v)
    return out, lines


def messages(game, lines, have=None):
    """{file: {lang: bytes}}: the new lines added to each message file in every language (on top of `have`, another writer's files)"""
    out = {}
    for f, labs in lines.items():
        per = {}
        for lang in msbt.LANGUAGES:
            h = (have or {}).get(f)
            raw = (h.get(lang) or h.get("USen")) if isinstance(h, dict) else h
            if raw is None:
                try: raw = _arc_file(game, lang, f)
                except Exception: continue
            m = msbt.read(raw)
            for lab, text in labs.items(): m.messages[lab] = msbt.from_markup(text)
            per[lang] = msbt.write(m)
        if per: out[f] = per
    return out

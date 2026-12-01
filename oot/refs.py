r"""Who refers to what: events, items and flags across the game's event flows, layouts, schedules and tables.

One scan, made once per game folder and cached (thread-safe), of:
  - every Event/EventFlow/*.bfevfl.zs (oot.evfl): each step's actor, action or query, and parameters
  - RSDB EventSetting (event rows: flowchart + entry point, or a timeline), RSDB PouchActorInfo (item links)
  - every layout (Banc/**/*.bcett.byml.zs): Dynamic keys that name an item, an event or a flag
  - Component/AIScheduleParam/*: the flags a character's schedule reads and the events it starts
  - GameData/GameDataList: which flag names the game defines (by murmur3 hash, as the game looks them up)

Item names. A chest's item (Item_Gauntlet_Silver) and what scripts look for (Armor_Adult_Gauntlet_Silver) differ. The
game links them in RSDB PouchActorInfo: BundleActor (a bundle: TBox_DekuNutBundle -> Item_DekuNut), AdultEquipment /
ChildEquipment (the equipment it gives), SmallBagActor, ExpansionMaxNumActor, ShootableActor. Results through those
links are "exact"; names that only share their core (Item_X, Obj_X, TBox_X, Pouch_X, Shop_X_01 ...) are "byName".

    from oot import refs
    refs.event("SageOfSpirit_NaboorIsTakenAway")   # {exists, rows, summary, facts, startedBy, ...}
    refs.item("Item_Gauntlet_Silver")              # {related, steps, places}
    refs.flag("KokiriForest_Npc_Kokiri_007_Child_Blocker")
    refs.problems(doc)                             # likely problems of a change list (README 2.2 shape)

Not covered (say so in the UI): level logic (Logic/*.ainb, not decoded) also reads and sets flags and starts events;
shop shelves other than the business scrubs; flags set by code.
"""
import collections
import glob
import os
import re
import threading

from . import byml, evfl
from .files import Game

EVENT_SETTING = "RSDB/EventSetting.Product.111.rstbl.byml.zs"
POUCH = "RSDB/PouchActorInfo.Product.111.rstbl.byml.zs"
GAMEDATA = "GameData/GameDataList.Product.110.byml.zs"
POUCH_LINKS = ("BundleActor", "AdultEquipment", "ChildEquipment", "SmallBagActor", "ExpansionMaxNumActor",
               "ShootableActor")
# layout Dynamic keys that say what an object gives
ITEM_KEYS = ("Drop__DropActor", "Drop__DropActor_Substitute", "Drop__CheckActor", "DropViewActor",
             "ScrubBusiness_ShopItemActorName0", "ScrubBusiness_ShopItemActorName1", "ScrubBusiness_ShopItemActorName2")
# flow steps on items: how they use it
ITEM_CHECK = ("EventQueryIsExistInPouch", "EventQueryCheckIsGet", "EventQueryPlayerIsEquipArmor",
              "EventQueryPlayerIsEquipWeapon", "EventQueryCanAddToPorch", "EventQueryIsGameDataString64",
              "EventQueryPouchContentGetType")
ITEM_GIVE = ("EventTriggerAddOrRemovePouchContent", "EventTriggerSetForGetWindow", "EventCreateShowItemFromActorFileName",
             "EventTriggerSetGameDataString64", "EventTriggerRemoveWeaponKeepSheath",
             "EventTriggerEquipmentUserRequestCreateStaticEquipment",
             "EventTriggerPlayerRequestCreateDynamicEquipmentNoRelationPouch")
MAX_DEPTH = 6        # sub-flow calls followed from an entry point
MAX_STEPS = 4000     # events visited in one walk
COMMON_FLOWS = ("InitTalk", "NpcCommon")   # (followed, but their facts are not "what this event does")


def _work_name(path):
    """'Work/Event/EventFlow/Npc_X.evfc' -> 'Npc_X'"""
    return os.path.basename(str(path or "")).split(".")[0]


def core(name):
    """an item name without its kind prefix and bundle suffix: Item_DekuNut, Obj_DekuNut, Pouch_DekuNut,
    Shop_DekuNutBundle_01 -> 'DekuNut'; Armor_Adult_Gauntlet_Silver -> 'Gauntlet_Silver'"""
    s = re.sub(r"^(Item|Obj|TBox|Tbox|Pouch|Shop|Weapon|Armor_Adult|Armor_Child|Armor)_", "", name)
    s = re.sub(r"(_\d\d)$", "", s)
    s = re.sub(r"Bundle(_Small|_Medium|_Large)?$", "", s)
    return s


def flag_hash(name):
    return evfl.murmur3(name)


class Index:
    def __init__(self, game=None):
        self.game = game or Game()
        g = self.game
        # event rows
        self.rows = {r["__RowId"]: r for r in byml.read(g.read(EVENT_SETTING)[0])[1]}
        self.rows_of = collections.defaultdict(list)   # (flow, entry) -> [row ids]
        for rid, r in self.rows.items():
            if r.get("FlowchartFileName"):
                self.rows_of[(_work_name(r["FlowchartFileName"]), r.get("EntryPointName", ""))].append(rid)
        # items
        self.pouch = {r["__RowId"]: r for r in byml.read(g.read(POUCH)[0])[1]}
        # flags the game defines (by hash)
        data = byml.read(g.read(GAMEDATA)[0])[1]["Data"]
        self.flag_types = collections.defaultdict(list)
        for t, lst in data.items():
            for x in lst:
                self.flag_types[int(x["Hash"])].append(t)
        # flows
        self.flows = {}                                 # name -> Flowchart (timelines are not walked)
        self.timelines = set()
        self.item_steps = collections.defaultdict(list)  # name -> [step]
        self.flag_steps = collections.defaultdict(list)
        self.transitions = collections.defaultdict(list)  # event row -> [step] that start it
        self.subflow_callers = collections.defaultdict(list)   # flow -> [(caller flow, entry)]
        d = g.path("Event/EventFlow")
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".bfevfl.zs"): continue
            f = evfl.read(g.read("Event/EventFlow/" + fn)[0])
            for t in f.timelines: self.timelines.add(t.name)
            for fc in f.flowcharts:
                self.flows[fc.name] = fc
                self._scan_flow(fc)
        # layouts
        self.places = collections.defaultdict(list)       # value -> [{area, set, file, hash, type, key}]
        for p in sorted(glob.glob(os.path.join(g.romfs, "Banc", "**", "*.bcett.byml.zs"), recursive=True)):
            rel = os.path.relpath(p, g.romfs).replace(os.sep, "/")
            parts = rel.split("/")
            area, base = parts[1], parts[-1].split(".")[0]
            set_name, _, which = base.rpartition("_")
            for a in byml.read(g.read(rel)[0])[1].get("Actors", []) or []:
                for k, v in (a.get("Dynamic") or {}).items():
                    for x in (v if isinstance(v, list) else [v]):
                        if isinstance(x, str) and x:
                            self.places[x].append({"area": area, "set": "%s/%s" % (area, set_name), "file": which,
                                                   "hash": "0x%016x" % int(a["Hash"]), "type": a["Gyaml"], "key": k})
        # schedules
        self.schedule_flags = collections.defaultdict(list)    # flag -> [actor]
        self.schedule_events = collections.defaultdict(list)   # row -> [actor]
        for p in sorted(glob.glob(os.path.join(g.romfs, "Component", "AIScheduleParam", "*.bgyml*"))):
            rel = os.path.relpath(p, g.romfs).replace(os.sep, "/")
            if rel.endswith(".zs"): rel = rel[:-3]
            actor = os.path.basename(rel).split(".")[0]
            try:
                root = byml.read(g.read(rel)[0])[1]
            except Exception:   # (not a schedule we can read: skipped)
                continue
            for s in (root.get("ConditionalSchedule") or []) + [root.get("DefaultSchedule") or {}]:
                if s.get("ConditionFlag"): self.schedule_flags[s["ConditionFlag"]].append(actor)
                for e in s.get("EventEntry") or []:
                    self.schedule_events[_work_name(e.get("EventName"))].append(actor)

    def _scan_flow(self, fc):
        reach = collections.defaultdict(list)   # event index -> entry points reaching it (inside this flowchart)
        for en, ep in fc.entry_points.items():
            seen, stack = set(), [ep.main]
            while stack:
                x = stack.pop()
                if x == evfl.NONE or x in seen or x >= len(fc.events): continue
                seen.add(x)
                reach[x].append(en)
                stack.extend(evfl._successors(fc.events[x]))
        for i, e in enumerate(fc.events):
            if e.type in (evfl.SUBFLOW, evfl.SUBFLOW_SWITCH):
                self.subflow_callers[e.flowchart or fc.name].append((fc.name, e.entry))
                continue
            if e.type not in (evfl.ACTION, evfl.SWITCH) or not e.params: continue
            a = fc.actors[e.actor]
            what = a.actions[e.action] if e.type == evfl.ACTION else a.queries[e.action]
            step = {"flow": fc.name, "event": e.name, "entries": reach.get(i, []), "step": "%s.%s" % (a.name, what)}
            p = e.params
            if a.name == "GameDataActor" and isinstance(p.get("GameDataName"), str):
                role = "read" if e.type == evfl.SWITCH or what.startswith(("EventQuery", "EventWait")) else "set"
                self.flag_steps[p["GameDataName"]].append(dict(step, role=role, value=_plain(p.get("Value"))))
            if what == "EventTransition" and isinstance(p.get("EventName"), str):
                self.transitions[p["EventName"]].append(step)
            if what == "EventQueryHavePlayedEvent" and isinstance(p.get("EventName"), str):
                self.flag_steps["HavePlayedEvent." + p["EventName"]].append(dict(step, role="read"))
            for k, v in p.items():
                if isinstance(v, str) and v in self.pouch:
                    role = ("check" if what in ITEM_CHECK or e.type == evfl.SWITCH else
                            "give" if what in ITEM_GIVE else "mention")
                    if what == "EventTriggerAddOrRemovePouchContent" and p.get("IsAdd") is False: role = "take"
                    self.item_steps[v].append(dict(step, role=role, key=k))

    # ------------------------------------------------------------------------------------------------ items
    def related_items(self, name):
        """{name: (kind, how)}: the item itself, what the game's pouch table links it to and from (exact), and items
        sharing its core name (byName)"""
        out = {name: ("exact", "itself")}
        link = lambda v: _work_name(v)
        row = self.pouch.get(name, {})
        for k in POUCH_LINKS:
            if row.get(k): out.setdefault(link(row[k]), ("exact", "PouchActorInfo %s.%s" % (name, k)))
        for rid, r in self.pouch.items():
            for k in POUCH_LINKS:
                if r.get(k) and link(r[k]) == name: out.setdefault(rid, ("exact", "PouchActorInfo %s.%s" % (rid, k)))
        # one more hop through equipment (Pouch_Gauntlet_Silver -> Armor_Adult_Gauntlet_Silver <- Item_Gauntlet_Silver)
        for n in list(out):
            for rid, r in self.pouch.items():
                for k in ("AdultEquipment", "ChildEquipment"):
                    if r.get(k) and link(r[k]) == n and n != name:
                        out.setdefault(rid, ("exact", "same %s as %s" % (k, n)))
        c = core(name).lower()
        for other in set(self.pouch) | set(self.item_steps) | {x for x in self.places if x.startswith(("Item_", "TBox_", "Obj_"))}:
            if other not in out and core(other).lower() == c:
                out[other] = ("byName", "shares the name %s" % core(name))
        return out


def _plain(v):
    if isinstance(v, (bool, int, float, str)) or v is None: return v
    return str(v)


_cache, _lock = {}, threading.Lock()


def index(game=None):
    """the scan for this game folder, made once (about 20 s)"""
    game = game or Game()
    with _lock:
        if game.romfs not in _cache: _cache[game.romfs] = Index(game)
        return _cache[game.romfs]


# ---------------------------------------------------------------------------------------------------- events
def _resolve_event(ix, name):
    """(rows, flow, entry, timeline): an EventSetting row, a flowchart, or 'flow<entry>' / 'flow:entry'"""
    if name in ix.rows:
        r = ix.rows[name]
        fl = _work_name(r.get("FlowchartFileName"))
        return [name], fl or None, r.get("EntryPointName") or None, _work_name(r.get("TimelineFileName")) or None
    m = re.match(r"^(.+?)(?:<(.+)>|:(.+))$", name)
    if m and m.group(1) in ix.flows:
        fl, en = m.group(1), m.group(2) or m.group(3)
        return ix.rows_of.get((fl, en), []), fl, en, None
    if name in ix.flows:
        return [r for (f, e), rs in ix.rows_of.items() if f == name for r in rs], name, None, None
    if name in ix.timelines: return [], None, None, name
    return None, None, None, None


def walk(ix, flow, entry, max_depth=MAX_DEPTH, max_steps=MAX_STEPS):
    """everything an entry point does, following sub-flow calls into other flowcharts; terminates on loops (each
    (flowchart, event) once) and stops at max_depth nested calls or max_steps events (then `truncated`)"""
    facts = {"cutscenes": [], "flagsSet": [], "flagsRead": [], "itemsGiven": [], "itemsTaken": [], "itemsChecked": [],
             "talk": 0, "choices": 0, "subflows": [], "areaChanges": [], "missing": []}
    seen, truncated, steps = set(), False, 0
    stack = [(flow, None, 0)]   # (flowchart, event index or None = the entry's main, depth)
    entries = {flow: entry}

    def add(k, v):
        if v not in facts[k]: facts[k].append(v)

    while stack:
        fl, x, depth = stack.pop()
        fc = ix.flows.get(fl)
        if fc is None:
            add("missing", fl); continue
        if x is None:
            ep = fc.entry_points.get(entries.get(fl, "")) if entries.get(fl) else None
            if ep is None:
                add("missing", "%s<%s>" % (fl, entries.get(fl))); continue
            x = ep.main
        if x == evfl.NONE or x >= len(fc.events) or (fl, x) in seen: continue
        seen.add((fl, x))
        steps += 1
        if steps > max_steps:
            truncated = True; break
        e = fc.events[x]
        common = fl in COMMON_FLOWS
        if e.type in (evfl.SUBFLOW, evfl.SUBFLOW_SWITCH):
            target = e.flowchart or fl
            add("subflows", "%s<%s>" % (target, e.entry))
            if depth + 1 > max_depth:
                truncated = True
            else:
                fc2 = ix.flows.get(target)
                ep2 = fc2.entry_points.get(e.entry) if fc2 else None
                if ep2 is None: add("missing", "%s<%s>" % (target, e.entry))
                else: stack.append((target, ep2.main, depth + 1))
        elif e.type in (evfl.ACTION, evfl.SWITCH) and not common:
            a = fc.actors[e.actor]
            what = a.actions[e.action] if e.type == evfl.ACTION else a.queries[e.action]
            p = e.params or {}
            if what == "EventTransition" and p.get("EventName"): add("cutscenes", p["EventName"])
            if what.startswith("EventReserveBancChange"):   # (NextBanc can be empty: chosen elsewhere, e.g. a variable)
                add("areaChanges", ("%s %s" % (p.get("NextBanc") or "(an area chosen at run time)", p.get("StartPosName") or "")).strip())
            if a.name == "GameDataActor" and isinstance(p.get("GameDataName"), str):
                add("flagsRead" if e.type == evfl.SWITCH or what.startswith("EventQuery") else "flagsSet", p["GameDataName"])
            if what == "EventTalk":
                facts["talk"] += 1
                if p.get("ChoiceNumber"): facts["choices"] += 1
            for k, v in p.items():
                if isinstance(v, str) and v in ix.pouch:
                    if what in ITEM_GIVE: add("itemsTaken" if p.get("IsAdd") is False else "itemsGiven", v)
                    elif what in ITEM_CHECK or e.type == evfl.SWITCH: add("itemsChecked", v)
        for nxt in evfl._successors(e):
            stack.append((fl, nxt, depth))
    return facts, truncated, steps


def summary(facts):
    """one plain line from walk() facts"""
    parts = []
    if facts["cutscenes"]: parts.append("plays " + _few(facts["cutscenes"]))
    if facts["talk"]: parts.append("%d line%s of talk%s" % (facts["talk"], "s" if facts["talk"] != 1 else "",
                                                          " with %d choice%s" % (facts["choices"], "s" if facts["choices"] != 1 else "") if facts["choices"] else ""))
    if facts["itemsGiven"]: parts.append("gives " + _few(facts["itemsGiven"]))
    if facts["itemsTaken"]: parts.append("takes " + _few(facts["itemsTaken"]))
    if facts["itemsChecked"]: parts.append("checks for " + _few(facts["itemsChecked"]))
    if facts["flagsSet"]: parts.append("sets " + _few(facts["flagsSet"], 2))
    if facts["areaChanges"]:
        parts.append("moves Link to " + _few(list(dict.fromkeys(x.split(" ")[0] if not x.startswith("(") else x
                                                                for x in facts["areaChanges"])), 2))
    if facts["flagsRead"] and not parts: parts.append("checks " + _few(facts["flagsRead"], 2))
    if not parts: return "Does nothing this scan can name."
    line = "; ".join(parts)
    return line[0].upper() + line[1:] + "."


def _few(xs, n=3):
    return ", ".join(xs[:n]) + (" and %d more" % (len(xs) - n) if len(xs) > n else "")


def event(name, game=None):
    """what an event is and does. `name`: an EventSetting row (what layouts and schedules name), a flowchart name,
    or 'flowchart<entry>'"""
    ix = index(game)
    rows, fl, en, tl = _resolve_event(ix, name)
    out = {"name": name, "exists": rows is not None, "match": "exact"}
    if rows is None:
        near = sorted(r for r in ix.rows if name.lower() in r.lower())[:10]
        out.update(summary="No event of that name.", suggestions=near)
        return out
    out.update(rows=rows, flow=fl, entry=en, timeline=tl,
               startedBy={"layouts": ix.places.get(name, []), "schedules": ix.schedule_events.get(name, []),
                          "flows": ix.transitions.get(name, [])})
    if tl and not en:   # (a timeline row: its flowchart, if any, is a generic parent such as DefaultParentEvent)
        out.update(kind="cutscene", summary="A cutscene (timeline %s)." % tl, facts=None, truncated=False)
        return out
    if fl and en:
        facts, truncated, steps = walk(ix, fl, en)
        out.update(kind="flow", facts=facts, truncated=truncated, stepsWalked=steps, summary=summary(facts)
                   + (" (Only partly read: the walk stopped at %d steps or %d nested calls.)" % (MAX_STEPS, MAX_DEPTH) if truncated else ""))
        if tl: out["summary"] = "Plays timeline %s. " % tl + out["summary"]
    elif fl:
        fc = ix.flows.get(fl)
        out.update(kind="flowchart", entries=list(fc.entry_points) if fc else [], facts=None, truncated=False,
                   summary="A flowchart with %d entry points." % (len(fc.entry_points) if fc else 0))
    return out


# ---------------------------------------------------------------------------------------------------- items
def item(name, game=None):
    """who checks, gives or takes an item, and what in the layouts gives it"""
    ix = index(game)
    rel = ix.related_items(name)
    steps, places = [], []
    for n, (kind, how) in rel.items():
        for s in ix.item_steps.get(n, []):
            steps.append(dict(s, item=n, match=kind, how=how))
        for p in ix.places.get(n, []):
            if p["key"] in ITEM_KEYS: places.append(dict(p, item=n, match=kind, how=how))
    return {"name": name, "known": name in ix.pouch or bool(steps) or bool(places),
            "related": [{"name": n, "match": k, "how": h} for n, (k, h) in rel.items()],
            "steps": steps, "places": places,
            "counts": {r: sum(1 for s in steps if s["role"] == r) for r in ("check", "give", "take", "mention")},
            "notCovered": "level logic (AINB) and shop shelves other than business scrubs are not scanned"}


# ---------------------------------------------------------------------------------------------------- flags
def flag(name, game=None):
    ix = index(game)
    steps = ix.flag_steps.get(name, [])
    types = ix.flag_types.get(flag_hash(name), [])
    lay = ix.places.get(name, [])
    return {"name": name, "defined": bool(types), "types": types, "match": "exact",
            "readBy": {"flows": [s for s in steps if s["role"] == "read"], "schedules": ix.schedule_flags.get(name, []),
                       "layouts": [p for p in lay if not p["key"].startswith("ActorDelete")]},
            "setBy": {"flows": [s for s in steps if s["role"] == "set"],
                      "layouts": [p for p in lay if p["key"].startswith("ActorDelete")]},
            "notCovered": "level logic (AINB) and the game's code also read and set flags; not scanned"}


def flag_defined(name, game=None):
    return bool(index(game).flag_types.get(flag_hash(name)))


# ---------------------------------------------------------------------------------------------------- problems
def problems(doc, game=None):
    """likely problems a change list causes elsewhere (README 2.2 shape, level 'likely'):
    - a `set` on a key that says what an object gives: 'N scripts look for <old item>' (with the list)
    - a `delete` of an object that starts events (its event keys) or that flows name"""
    from . import build
    ix = index(game)
    out = []
    if not isinstance(doc, dict): return out
    b = build.Builder(ix.game)
    layouts = {}

    def original(change):
        try:
            area, name = b.set_id(change.get("set"))
            sid = "%s/%s" % (area, name)
            if sid not in layouts: layouts[sid] = build.Layout(ix.game, area, name)
            h = build.parse_hash(change.get("hash"))
            return sid, layouts[sid].find(h)[1]
        except Exception:   # (unknown set or hash: build.py reports those)
            return None, None

    for c in doc.get("changes", []) or []:
        if not isinstance(c, dict): continue
        op = c.get("op")
        if op == "set" and c.get("key") in ITEM_KEYS and not c.get("in"):
            sid, a = original(c)
            if a is None: continue
            old = (a.get("Dynamic") or {}).get(c["key"])
            if not isinstance(old, str) or old == c.get("value"): continue
            r = item(old, ix.game)
            looks = [s for s in r["steps"] if s["role"] in ("check", "take")]
            if looks:
                exact = [s for s in looks if s["match"] == "exact"]
                out.append({"level": "likely", "code": "refs.item.checked", "change": c.get("id"), "set": sid,
                            "hash": c.get("hash"), "match": "exact" if exact else "byName",
                            "message": "%d script%s look%s for %s (or what it gives); this %s will no longer give it"
                                       % (len(looks), "s" if len(looks) != 1 else "", "" if len(looks) != 1 else "s",
                                          old, a.get("Gyaml", "object")),
                            "refs": [{"flow": s["flow"], "entries": s["entries"], "step": s["step"], "item": s["item"],
                                      "match": s["match"]} for s in looks[:50]]})
            ev = (a.get("Dynamic") or {}).get("GetEventName")
            if isinstance(ev, str) and ev:
                e = event(ev, ix.game)
                out.append({"level": "likely", "code": "refs.item.getEvent", "change": c.get("id"), "set": sid,
                            "hash": c.get("hash"), "match": "exact",
                            "message": "after its item this %s plays the event %s, which was written for %s and still "
                                       "plays unchanged (seen in game): %s" % (a.get("Gyaml"), ev, old, e.get("summary", ""))})
            others = [p for p in r["places"] if p["item"] == old and p["hash"] != "0x%016x" % int(a["Hash"])]
            if not others and looks:
                out.append({"level": "likely", "code": "refs.item.lastSource", "change": c.get("id"), "set": sid,
                            "hash": c.get("hash"), "match": "exact",
                            "message": "no other chest, pot or scrub in the game gives %s (it may still come from an event)" % old})
        if op == "delete":
            sid, a = original(c)
            if a is None: continue
            for k, v in (a.get("Dynamic") or {}).items():
                if isinstance(v, str) and v in ix.rows:
                    ev = event(v, ix.game)
                    out.append({"level": "likely", "code": "refs.delete.event", "change": c.get("id"), "set": sid,
                                "hash": c.get("hash"), "match": "exact",
                                "message": "this %s starts the event %s (%s): %s" % (a.get("Gyaml"), v, k, ev.get("summary", ""))})
            nm = a.get("Name")
            if isinstance(nm, str) and nm:
                users = [s for f in ix.flows.values() for s in _name_users(f, nm)]
                if users:
                    out.append({"level": "likely", "code": "refs.delete.named", "change": c.get("id"), "set": sid,
                                "hash": c.get("hash"), "match": "byName",
                                "message": "%d event step%s name this object (%s)" % (len(users), "s" if len(users) != 1 else "", nm),
                                "refs": users[:50]})
    return out


def _name_users(fc, name):
    out = []
    for e in fc.events:
        if e.type in (evfl.ACTION, evfl.SWITCH) and e.params and any(v == name for v in e.params.values()):
            a = fc.actors[e.actor]
            what = a.actions[e.action] if e.type == evfl.ACTION else a.queries[e.action]
            out.append({"flow": fc.name, "event": e.name, "step": "%s.%s" % (a.name, what)})
    return out

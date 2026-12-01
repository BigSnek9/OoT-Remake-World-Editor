"""THE LOAD ZONE (a design decision, 2026-11-16). tasks/MAPS_AND_EXITS.md has the reading.

What the game's files show (all 161 exits read, every layout):
  - an exit is ONE piece, `FieldAndDungeonEntranceEventRequestActor`, whose settings say where it leads: `NextBancParamNameChild` and `NextBancParamNameAdult` (the map
    young Link and adult Link load: a name of Banc/GameBancParam and of the arrival table), `NextStartPosName` (the arrival point's name in that map, a section of
    Banc/BancBasedResource/StartPos.byml), `FirstEventName` (the event that fades out here: `Dm_SY_BancChangeGo` on 99 of them) and `NextEventName` (the event played on
    arrival: `Dm_SY_BancChangeArrive`, the plain one, on 38; it names no piece).
  - 151 of the 161 are set off the same way: an AI group of the game's ONE shared module `Common_FieldDungeonEntranceSet_bad1` with two members, an `Area` (the invisible box,
    no settings, Layer Player in the module) and the exit piece. The module: Link in the box -> the exit piece's `EventRequestTrigger`. The two are listed together in
    `SimultaneousGroups` and `FarDeleteGroups` (151 of 151).
  - every exit piece links (`Reference`) to two `DestinationAnchor`s named `FieldDungeonEntranceGo` (the fade-out event walks Link to it) and `HorsePos` (161 of 161).
  - the arrival side: 307 of the 309 (exit, age) pairs whose arrival is in the table lead to an arrival that has an exit piece OF THE SAME NAME in the map arrived in
    (exits come in pairs; the fade-out event hands the arrival's name on as `EventStarterName`). The other 2 are the escape's own event.

What a Load Zone is: the Toolbox's box (an `Area`, as the Trigger Box) with a mark, `"loadZone": {"child": <map>, "adult": <map>, "start": <arrival point>}`. The build adds
the game's own set around it: the exit piece with the game's five settings, its two anchors, and a group of the game's own module (no new logic file). One rule for every
destination. NOT SEEN IN THE GAME: card LZ1 in tasks/PLAY_EASY.md.

`destinations(game)` (GET /api/loadzones): every map an exit can name and its arrival points, the ones the game's own exits use first."""
import math
import threading

from . import byml, level, where
from .build import START_POS_TABLE, START_POS_TYPE, ChangeError, W, hexh

MARK = "loadZone"
ENTRANCE = "FieldAndDungeonEntranceEventRequestActor"
MODULE = "Logic/Module/Common_FieldDungeonEntranceSet/Common_FieldDungeonEntranceSet_bad1.logic.module.ain"      # (the game's own shared module, named as its 151 groups name it)
MODULE_FILE = "Logic/Common_FieldDungeonEntranceSet_bad1.logic.module.ainb"
AREA_ID, ENTRANCE_ID = "Area_6674", "FieldAndDungeonEntranceEventRequestActor_57cf"      # (the module's two members, by the names its groups give them)
GO_ANCHOR, HORSE_ANCHOR = "FieldDungeonEntranceGo", "HorsePos"
GO_EVENT, ARRIVE_EVENT = "Dm_SY_BancChangeGo", "Dm_SY_BancChangeArrive"      # (the plain fade out and the plain arrival: the events most of the game's exits name)
HORSE_BACK = 3.0      # (m: the horse's spot behind the box's middle. The game's own are 1.4 to 37 m from the box, never on the Go anchor)
UP = 2.0              # (m above the box's top: where the exit piece itself is put. The game's own stand 2 to 27 m above their box)
NO_DOOR = ("No exit of the game arrives at this point (the game's own exits all lead to a point that has an exit object of the same name beside it). "
           "Whether Link arrives cleanly here is not known.")


def spec_of(c):
    """a Load Zone's destination as the build reads it: (child map, adult map, arrival name). A change that is not one: None. A broken one: ChangeError"""
    z = c.get(MARK)
    if z is None: return None
    if not isinstance(z, dict): raise ChangeError("load zone: its destination must be {child, adult, start}")
    child, adult, start = (z.get(k) for k in ("child", "adult", "start"))
    child, adult = child or adult, adult or child      # (one map given: both ages load it, as the game's dungeon exits)
    if not all(isinstance(v, str) and v for v in (child, adult, start)): raise ChangeError("load zone: pick where it leads (a map and an arrival point)")
    return child, adult, start


def arrivals(b, layouts=None):
    """{map: {arrival name}}: the game's arrival table, and the arrival points this level adds itself (a named StartPos the document placed is written to the table by
    oot/build.py start_pos)"""
    if getattr(b, "_lz_table", None) is None:
        b._lz_table = {k: set(v) for k, v in byml.read(b.game.read(START_POS_TABLE)[0])[1].items() if isinstance(v, dict)}
    out = {k: set(v) for k, v in b._lz_table.items()}
    for lay in (layouts or {}).values():
        for _, a in lay.actors():
            if a.get("Gyaml") == START_POS_TYPE and a.get("Name"): out.setdefault(lay.name, set()).add(str(a["Name"]))
    return out


def build_all(b, lay, layouts, touched, made, warn):
    """after all changes: every Load Zone the document placed in this set gets the game's own exit set (see the module's text). The log lines"""
    out = []
    for cid, c in list(getattr(b, "change_index", {}).items()):
        if c.get("op") != "add" or c.get(MARK) is None or cid not in made: continue
        try:
            if "/".join(b.set_id(c.get("set"))) != lay.id: continue
            out.append(_zone(b, lay, layouts, cid, c, touched, made, warn))
        except ChangeError as e:
            warn.append(W("error", "bad-change", f"{e}", change=cid, set=lay.id))
    return out


def _zone(b, lay, layouts, cid, c, touched, made, warn):
    from . import logic_general as lg
    child, adult, start = spec_of(c)
    h = made[cid]
    w, a = lay.find(h)
    if a is None or str(a.get("Gyaml")) != "Area": raise ChangeError("load zone: the object must be the game's invisible box (an Area)")
    if "Static" not in lay.root: raise ChangeError(f"load zone: {lay.id} has no Static layout to hold its group")
    known = arrivals(b, layouts)
    for age, banc in (("young", child), ("adult", adult)):
        if banc not in known: raise ChangeError(f"load zone: the game has no map named {banc!r}")
    there = [banc for banc in dict.fromkeys((child, adult)) if start in known[banc]]
    if not there: raise ChangeError(f"load zone: {child if child == adult else child + ' and ' + adult} has no arrival point named {start!r}")
    if len(there) < len(set((child, adult))):      # (the game's own exits do this where one age can never use them: 13 of them)
        miss = adult if there[0] == child else child
        warn.append(W("info", "loadzone-one-age", f"{miss} has no arrival point named {start!r}: only {'young' if miss == adult else 'adult'} Link can use this Load Zone.", change=cid, set=lay.id))
    p = [float(v) for v in a["Translate"]]      # (a floor box: the build has put its centre at the floor, so this is the floor under the box's middle)
    s = [abs(float(v)) for v in (a.get("Scale") or [1.0, 1.0, 1.0])]
    yaw = float((a.get("Rotate") or [0.0, 0.0, 0.0])[1])
    back = [p[0] - math.sin(yaw) * (s[2] + HORSE_BACK), p[1], p[2] - math.cos(yaw) * (s[2] + HORSE_BACK)]
    n0 = len(warn)
    links = []
    for key, name, at in ((f"{cid}#lzgo", GO_ANCHOR, p), (f"{cid}#lzhorse", HORSE_ANCHOR, back)):
        b._one(lay, {"op": "add", "type": "DestinationAnchor", "translate": at, "rotate": [0.0, yaw, 0.0], "file": "Static", "name": name}, key, made, warn, touched)
        links.append({"to": made[key], "name": "Reference"})
    dyn = {"FirstEventName": GO_EVENT, "NextBancParamNameChild": child, "NextBancParamNameAdult": adult, "NextEventName": ARRIVE_EVENT, "NextStartPosName": start,
           "IsNoDisplayMapIcon": True}      # (the game's own key, on 21 of its exits: no door mark on the map for a zone of ours)
    b._one(lay, {"op": "add", "type": ENTRANCE, "translate": [p[0], p[1] + s[1] + UP, p[2]], "rotate": [0.0, yaw, 0.0], "file": "Static", "dynamic": dyn, "replace_dynamic": True,
                 "links": links}, f"{cid}#lzexit", made, warn, touched)
    warn[n0:] = [x for x in warn[n0:] if x.get("code") not in ("add-event", "no-template")]      # (the event is the point)
    exit_h = made[f"{cid}#lzexit"]
    moved = lg._to_static(lay, [(h, w, a)], touched)      # (the game keeps a whole group in the Static file)
    group = b.fresh_hash(lay, f"{cid}#lzgroup", made)
    made[f"{cid}#lzgroup"] = group
    lay.root["Static"].setdefault("AiGroups", []).append({"Hash": byml.U64(group), "Logic": MODULE, "References": [
        {"Id": AREA_ID, "Path": AREA_ID, "Reference": byml.U64(h)}, {"Id": ENTRANCE_ID, "Path": ENTRANCE_ID, "Reference": byml.U64(exit_h)}]})
    b.__dict__.setdefault("copied_groups", set()).add(group)      # (so its two members are listed together, as the game lists its own: build.link_group_lists)
    if not _has_door(b, there[0], start):
        warn.append(W("warning", "loadzone-no-door", NO_DOOR, change=cid, set=lay.id))
    warn.append(W("info", "loadzone-untested", "A Load Zone is built from the game's own exit set (its box, its exit object, its shared module). One made here has not been tried in the game yet.", change=cid, set=lay.id))
    b.__dict__.setdefault("load_zones", []).append({"change": cid, "set": lay.id, "hash": h, "exit": exit_h, "child": child, "adult": adult, "start": start})
    return (f"load zone {hexh(h)} -> {child if child == adult else child + ' / ' + adult} at {start} (exit object {hexh(exit_h)}, the game's module {MODULE.rsplit('/', 1)[-1]})"
            + (f"; moved to Static: {', '.join(moved)}" if moved else ""))


def _has_door(b, banc, start):
    try: return start in doors(b.game).get(banc, ())
    except Exception: return True      # (the reading failed: say nothing rather than warn wrongly)


# ---- the list the editor offers --------------------------------------------------------------------------------------------------------
_lock = threading.Lock()
_doors = {}


def doors(game):
    """{map: {name: how many of the game's exits lead to an arrival of that name}} for every name an exit piece of that map carries: an arrival with a same-named exit
    piece beside it is one the game's own exits use (read once: every Static layout)"""
    key = getattr(game, "romfs", None) or id(game)
    with _lock:
        if key in _doors: return _doors[key]
    names, uses = {}, {}
    for a in level.areas(game):
        for s in a["sets"]:
            for rel in s["files"]:
                if not rel.endswith("_Static" + level.SUFFIX): continue      # (all 161 exit pieces are in the Static files)
                for x in byml.read(game.read(rel)[0])[1].get("Actors", []):
                    if x.get("Gyaml") != ENTRANCE: continue
                    if x.get("Name"): names.setdefault(s["name"], set()).add(str(x["Name"]))
                    d = x.get("Dynamic") or {}
                    for k in ("NextBancParamNameChild", "NextBancParamNameAdult"):
                        if d.get(k) and d.get("NextStartPosName"):
                            u = uses.setdefault(str(d[k]), {})
                            u[str(d["NextStartPosName"])] = u.get(str(d["NextStartPosName"]), 0) + 1
    out = {banc: {n: uses.get(banc, {}).get(n, 0) for n in ns} for banc, ns in names.items()}
    with _lock: _doors[key] = out
    return out


def words(name, area=""):
    """an arrival point's name in words: KokiriForest_FrontOfLostWood -> Front of Lost Wood"""
    import re
    s = str(name)
    for pre in (area + "_", area):
        if area and s.startswith(pre) and len(s) > len(pre): s = s[len(pre):]; break
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s.replace("_", " "))).strip()
    s = re.sub(r"\b(Of|From|To|The|In|At)\b", lambda m: m.group(1).lower(), s)
    return s[:1].upper() + s[1:] if s else str(name)


def destinations(game):
    """[{id, name, group, child, adult, arrivals: [{name, label, door, uses, ages}]}]: one row per place an exit can lead to. An area with a Child and an Adult map is one
    row (each age loads its own map, as the game's exits name both); an area with one map, and every other map of an area (a boss stage, the escape), is a row whose two
    names are the same. Arrivals: the ones with a same-named exit piece first (most used first), then the rest, marked `door: false`. A map with no arrival is left out."""
    table = {k: v for k, v in byml.read(game.read(START_POS_TABLE)[0])[1].items() if isinstance(v, dict)}
    dr = doors(game)
    out = []

    def row(pid, name, group, child, adult, area):
        seen = {}
        for age, banc in (("child", child), ("adult", adult)):
            for n in table.get(banc, {}):
                if not n: continue      # (the table's nameless entries: nothing can name them)
                e = seen.setdefault(n, {"name": n, "label": words(n, area), "door": False, "uses": 0, "ages": []})
                if age not in e["ages"]: e["ages"].append(age)
                if n in dr.get(banc, {}): e["door"] = True; e["uses"] = max(e["uses"], dr[banc][n])
        arr = sorted(seen.values(), key=lambda e: (not e["door"], -e["uses"], e["label"]))
        if arr: out.append({"id": pid, "name": name, "group": group, "child": child, "adult": adult, "arrivals": arr})

    for a in level.areas(game):
        kinds = {}
        for s in a["sets"]: kinds.setdefault(s["kind"], []).append(s)
        ch, ad = (kinds.get("Child") or [None])[0], (kinds.get("Adult") or [None])[0]
        if ch or ad:      # (an area with one age only, Gerudo Fortress: both ages load that map, as the game's own exits to it say)
            out_c, out_a = (ch or ad)["name"], (ad or ch)["name"]
            row(a["name"], a["title"], a["group"], out_c, out_a, a["name"])
        for s in a["sets"]:
            if s["kind"] in ("Child", "Adult") or s.get("place") is False: continue
            if s["name"] == a["name"]: row(s["name"], a["title"], a["group"], s["name"], s["name"], a["name"])
            else: row(s["name"], s.get("title") or where.scene_title(a["name"], s["name"])[0], "Other" if a["group"] == "Other" else a["group"], s["name"], s["name"], s["name"])
    return out


def routes(ApiError, game):
    cache = {}

    def listing(q, body):
        """GET /api/loadzones: where a Load Zone can lead"""
        if "places" not in cache: cache["places"] = destinations(game)
        return 200, {"places": cache["places"], "events": {"go": GO_EVENT, "arrive": ARRIVE_EVENT},
                     "note": "door: an exit object of the same name stands at the arrival, as at every arrival the game's own exits use"}
    return {("GET", "/api/loadzones"): listing}

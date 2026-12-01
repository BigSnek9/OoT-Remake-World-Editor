"""HOW MANY FULL ACTORS STAND NEAR ONE SPOT (2026-11-25; a test level froze the game 2 to 17 s after Link arrived).

What the game creates near Link is decided per actor type, not by rooms (RSDB ActorInfo: LoadRadius and its offsets; research
2026-11-25) [files]. Three kinds of placement by ActorInfo [files]: a STAND-IN (IsNotTurnToActor: drawn by the pre-actor renderer, never an actor), a
PRE-ACTOR (UsePreActorRenderer only), a FULL actor (neither). A test level placed 438 Solid pieces as full actors (oot/solid.py) and froze; with
any ~10 pieces fewer it did not [in game, runs/logic/tp_bisect]. The cap itself is in the program and not read (LimiterActorCountMgr).

THE COUNT (`peak`): for each full actor of the set, its spot; at each spot, the full actors within their own type's LoadRadius of it. The distance is
3D for a row whose LoadRadiusDistanceType is EuclideanXYZ (63 rows) and across the ground (x, z) for the rest: their type is not read (guess). A full
row with no LoadRadius (19 of 2,318) counts near everywhere: the program's default is not read. A type the build made (`<base>_Mk...`) counts as its
base, a solid copy (_MkS), cut copy (_MkC) or water copy (_MkW) as full, a stand-in copy (_MkG) as none. A type not in the table counts full and near
everywhere. So the count never comes out lower than the game's for lack of a fact.

Measured with this count (tests/test_stillbake.py): the most the game itself puts near one spot is VANILLA_MOST, in the Fire Temple; that test level
with its Solid pieces as solid copies FROZE_AT, and with them baked (oot/stillbake.py) far fewer.

THE LOAD METER (2026-11-27, tasks/ROOMS_PLAN.md Step A; the editor's top bar, web/js/edit/loadmeter.js; tests/test_loadmeter.py). Its number is this
count (`peak`) of the open map AS THE BUILD MAKES IT, how each part is known:
- WHAT IS COUNTED [files: ActorInfo]: a placement whose type's row has neither IsNotTurnToActor nor UsePreActorRenderer (`kind_of`): a stand-in (the
  room shells, 80,843 of the game's Land_ placements) never becomes an actor and is not counted.
- AS BUILT [program: the build's own lists]: the set after `build.Builder.apply` (every change, the build's own helpers: door sets' bars, look boxes,
  logic groups' actors, solid copies), read from its layout, plus the level's people (`characters`, made in a later step as a type of their own: not in
  the table, so full and near everywhere). A Solid piece the build bakes into the area's collision (oot/stillbake.py `place`) is placed as its plain
  stand-in, so it is not counted; one kept alive (`<base>_MkS`: an actor type, a wired one, one outside the cells) is. Proven against a built set:
  the test level's child set built 2026-11-27 15:27 (out\\mods\\_playtest, build 451) holds 446 full actors and this count of its mod.json gives 446
  (444 from the layout and the 2 people).
- NEAR ONE SPOT, not the whole map: the game creates what is within each type's own LoadRadius of Link [files], so the count that froze the game (891)
  and the game's own most (780) are counts near one spot. For a dungeon it is the whole map (the Fire Temple 780 of 780, Forest 495 of 495, Spirit 716
  of 716, Gerudo Training Ground 363 of 363, the Graveyard child 293 of 293: tests/test_loadmeter.py); Hyrule Field child holds 942 full actors but at
  most 488 near one spot (adult 1,057 and 590), so a whole-map total would call the game's own field too heavy.
- THE CEILING shown is VANILLA_MOST, the most the game itself has near one spot. NOT a known limit: the freeze at FROZE_AT is one sighting and the cap
  (LimiterActorCountMgr) is not read [program: name only].
- THINKING (`thinking`): full actors within their own type's CalcRadius of a point (CalcRadiusDistanceType as LoadRadius's) [files]; the game's busiest
  spot has THINK_MOST (the Fire Temple). LOGIC GROUPS: the set's AiGroups; the game's most in one set LOGIC_MOST (Hyrule Field adult) [files].
- KINDS (`kind_key`): by type name, the Toolbox's own families (oot/toolbox.py DOOR, PLATFORM) and the viewer's "no model: a hidden box" (level.role).
- ROOMS (`rooms_of`): the placed Full Rooms the build itself finds (oot/roomlight.py `match`: a kit room's main piece and one more part in place), each
  with its kit name; an object is in the room whose box (the room's own frame, ROOM_MARGIN more each side, roomlight's BORROW_MARGIN) holds it, the
  smallest when several do; else "Outside rooms"."""
import collections
import hashlib
import json
import re
import threading

import numpy as np

from . import npc_pack

VANILLA_MOST = 780        # (this count over every set of the game: the Fire Temple at (-3, 101, 16); then Inside Ganon's Castle 728, the Spirit Temple 716. tests/test_stillbake.py)
FROZE_AT = 891            # (this count of the test level's child set built with its Solid pieces as solid copies: froze in game; 10 pieces fewer did not. Baked: 448)
THINK_MOST = 630          # (`thinking` at the game's busiest spot: the Fire Temple. tests/test_loadmeter.py)
LOGIC_MOST = 268          # (the most AiGroups in one set: Hyrule Field adult. tests/test_loadmeter.py)
ROOM_MARGIN = 1.0         # (metres past a placed room's box that still count as in it: oot/roomlight.py BORROW_MARGIN, the kit rooms' doors stand up to 0.48 m out)
OUTSIDE = "Outside rooms"
# (the breakdown's kinds, in the card's order: key, label. The Toolbox's tabs say "Doors, Gates & Barriers", "Platforms & Traversal": the short forms)
KINDS = (("enemies", "Enemies"), ("doors", "Doors & gates"), ("switches", "Switches"), ("chests", "Chests"), ("lights", "Torches & lights"),
         ("platforms", "Platforms"), ("solid", "Solid copies"), ("people", "People"), ("boxes", "Hidden boxes"), ("other", "Other objects"))
KIND_INDEX = {k: i for i, (k, _l) in enumerate(KINDS)}
LIGHT = re.compile(r"CandleStick|CandleStand|Torch|Lamp|Lantern|Bonfire|Brazier|LocationalLight|PointLight|SpotLight")
_lock = threading.Lock()
_rows = {}
_ranges = {}
_vanilla = {}


def kinds(game):
    """{type: (full, load radius or None, 3D)} of the ActorInfo table (once a game folder)"""
    with _lock:
        if game.romfs in _rows: return _rows[game.romfs]
    out = {}
    for r in npc_pack.read_table(game, "ActorInfo")[0]:
        lr = r.get("LoadRadius")
        out[str(r.get("__RowId"))] = (not r.get("IsNotTurnToActor") and not r.get("UsePreActorRenderer"), float(lr) if lr is not None else None,
                                      r.get("LoadRadiusDistanceType") == "EuclideanXYZ")
    with _lock: _rows[game.romfs] = out
    return out


def kind_of(table, t):
    """(full, load radius or None, 3D) of type `t` (see the module doc for the build's own types)"""
    k = table.get(t)
    if k is not None: return k
    if "_Mk" in t:
        base, suffix = t[:t.rindex("_Mk")], t[t.rindex("_Mk"):]
        bk = table.get(base)
        if suffix.startswith("_MkG"): return (False, None, False)
        if bk is not None: return (True if suffix[:4] in ("_MkS", "_MkC", "_MkW") else bk[0], bk[1], bk[2])
    return (True, None, False)


def _best(P, R, D3):
    """(count, index of the spot) of the most of P within their own radius R (3D where D3, else across x, z) of one of P's spots; (0, -1) for none"""
    best, at = 0, -1
    for i0 in range(0, len(P), 512):      # (spots in blocks: 512 x n distances at a time)
        S = P[i0:i0 + 512]
        dx = S[:, None, 0] - P[None, :, 0]
        dz = S[:, None, 2] - P[None, :, 2]
        d2 = dx * dx + dz * dz
        dy = S[:, None, 1] - P[None, :, 1]
        d2 = np.where(D3[None, :], d2 + dy * dy, d2)
        n = (d2 <= (R * R)[None, :]).sum(1)
        k = int(n.argmax())
        if n[k] > best: best, at = int(n[k]), i0 + k
    return best, at


def _within(P, R, D3, at):
    """a mask of P: within their own radius of the point `at`"""
    d = P - np.asarray(at, np.float64)[None, :]
    d2 = d[:, 0] ** 2 + d[:, 2] ** 2
    d2 = np.where(D3, d2 + d[:, 1] ** 2, d2)
    return d2 <= R * R


def peak(game, actors):
    """(the most full actors near one spot, that spot (x, y, z) or None, full actors in the set) of a set's actors [(type, translate)]"""
    table = kinds(game)
    P, R, D3 = [], [], []
    for t, tr in actors:
        full, radius, d3 = kind_of(table, str(t))
        if not full or not tr: continue
        P.append([float(v) for v in tr][:3])
        R.append(np.inf if radius is None else radius)
        D3.append(d3)
    if not P: return 0, None, 0
    P, R, D3 = np.asarray(P, np.float64), np.asarray(R, np.float64), np.asarray(D3, bool)
    best, k = _best(P, R, D3)
    return best, tuple(float(v) for v in P[k]), len(P)


# ------------------------------------------------------------------------------------------------------------------------------ the load meter
def ranges(game):
    """{type: (CalcRadius or None, 3D)} of the ActorInfo table (once a game folder): how far from Link each type thinks"""
    with _lock:
        if game.romfs in _ranges: return _ranges[game.romfs]
    out = {}
    for r in npc_pack.read_table(game, "ActorInfo")[0]:
        cr = r.get("CalcRadius")
        out[str(r.get("__RowId"))] = (float(cr) if cr is not None else None, r.get("CalcRadiusDistanceType") == "EuclideanXYZ")
    with _lock: _ranges[game.romfs] = out
    return out


def base_type(t):
    """the game's type a build-made type (`<base>_Mk...`) is made from; the type itself otherwise"""
    t = str(t)
    return t[:t.rindex("_Mk")] if "_Mk" in t else t


def calc_of(rng, t):
    """(CalcRadius or None, 3D) of type `t`: a build-made type thinks as its base (its row is the base's, oot/solid.py rows)"""
    k = rng.get(t)
    if k is None: k = rng.get(base_type(t))
    return k if k is not None else (None, False)


def kind_key(t, has_model):
    """the breakdown's kind of a full actor's type (KINDS), by its name as the Toolbox sorts the game's types (oot/toolbox.py), `has_model` False: a hidden box"""
    from .toolbox import DOOR, PLATFORM
    t = str(t)
    if "_MkS" in t: return "solid"      # (a solid copy the build keeps as an actor: oot/solid.py, oot/stillbake.py)
    b = base_type(t)
    if b.startswith("Enemy_"): return "enemies"
    if b.startswith(("Npc_", "NPC_", "Animal_", "EnvironmentalAnimal_")): return "people"
    if re.search(r"_TBox(_|$)", b) and "Pedestal" not in b: return "chests"
    if LIGHT.search(b): return "lights"
    if DOOR.search(b) or b.startswith(("Obj_EnemyCounter_A_", "Obj_silverRupeeCounter")): return "doors"
    if "Switch" in b: return "switches"
    if PLATFORM.search(b): return "platforms"
    if not has_model: return "boxes"
    return "other"


def type_info(game, cat, t, flags=False):
    """[full 0/1, LoadRadius or -1 (near everywhere), 3D 0/1, CalcRadius or -1, 3D 0/1, kind index, solid flags] of a type, as the editor's meter keeps it.
    With `flags` (the level's own pieces): 1 the kit makes it solid by default (oot/solid.py recipe_types), 2 the build makes it a solid copy at the end
    (late_types, its recipe works), 4 a solid one is baked as the game's still scenery (oot/stillbake.py takes), 8 a Water piece (oot/water.py COPIES)"""
    full, lr, d3 = kind_of(kinds(game), str(t))
    cr, c3 = calc_of(ranges(game), str(t))
    out = [1 if full else 0, -1 if lr is None else lr, 1 if d3 else 0, -1 if cr is None else cr, 1 if c3 else 0,
           KIND_INDEX[kind_key(t, base_type(t) in cat.bounds or base_type(t) in cat.model)], 0]
    if flags:
        from . import solid, stillbake, water
        f = 0
        if t in solid.recipe_types(): f |= 1
        if t in solid.late_types() and solid.problem(game, t) is None: f |= 2
        if stillbake.takes(game, solid.base_of(t) or t) is None: f |= 4      # (any type: a piece set Solid by hand bakes the same way)
        if t in water.COPIES: f |= 8
        out[6] = f
    return out


def thinking(game, actors, at=None):
    """full actors within their own type's CalcRadius of `at` (x, y, z); with `at` None, (the most near one of their own spots, that spot)"""
    table, rng = kinds(game), ranges(game)
    P, R, D3 = [], [], []
    for t, tr in actors:
        if not kind_of(table, str(t))[0] or not tr: continue
        cr, c3 = calc_of(rng, str(t))
        P.append([float(v) for v in tr][:3])
        R.append(np.inf if cr is None else cr)
        D3.append(c3)
    if not P: return 0 if at is not None else (0, None)
    P, R, D3 = np.asarray(P, np.float64), np.asarray(R, np.float64), np.asarray(D3, bool)
    if at is not None: return int(_within(P, R, D3, at).sum())
    n, k = _best(P, R, D3)
    return n, tuple(float(v) for v in P[k])


def _rot(r):
    from .cut import rot
    return rot([float(v) for v in (r or [0, 0, 0])])


def rooms_of(b, lay):
    """the placed Full Rooms the build found in `lay` (oot/roomlight.py match, b.room_places): [{id, name, area, anchor (the room's main piece's Hash or
    None), M (3 x 3), T, box [lo, hi]}]: a point p is in the room when M^T (p - T) lies in the box (ROOM_MARGIN more each side)"""
    from . import roomlight
    places = [p for p in getattr(b, "room_places", None) or [] if p.get("set") == lay.id]
    if not places: return []
    kit = [r for rs in roomlight.rooms().values() for r in rs]
    out = []
    for p in places:
        r = next((r for r in kit if r["set"] == p["home"] and np.allclose(np.array(r["origin"], np.float64), p["origin"]) and
                  np.allclose(np.array(r["box"], np.float64), p["box"])), None)
        M, T = np.asarray(p["M"], np.float64), np.asarray(p["T"], np.float64)
        anchor = None
        if r is not None:      # (the room's main piece: of the kit room's type, where the room puts its home piece: T + M (S - origin))
            want = T + M @ np.array(r["anchor"]["p"], np.float64)
            for _w, a in lay.actors():
                if base_type(a.get("Gyaml")) == r["type"] and isinstance(a.get("Translate"), list) and \
                        np.abs(np.array([float(v) for v in a["Translate"]]) - want).max() <= roomlight.FIT:
                    anchor = int(a["Hash"])
                    break
        out.append({"id": r["id"] if r else None, "name": r["name"] if r else "Room", "area": r["areaName"] if r else p.get("area"),
                    "anchor": anchor, "M": M, "T": T, "box": np.asarray(p["box"], np.float64)})
    return name_copies(out)


def name_copies(rooms):
    """each room's shown name, "Room A 11", and for a second copy of one kit room "Room A 11 (2)" (in place)"""
    seen = collections.Counter()
    for r in rooms:
        seen[(r["name"], r["area"])] += 1
        n = seen[(r["name"], r["area"])]
        r["label"] = r["name"] if n == 1 else "%s (%d)" % (r["name"], n)
    return rooms


def room_index(rooms, P):
    """for each point of P (n x 3) the index of the room holding it (the smallest box when several do), -1 for none"""
    out = np.full(len(P), -1, np.int64)
    vol = np.full(len(P), np.inf)
    for i, r in enumerate(rooms):
        L = (P - r["T"][None, :]) @ r["M"]      # (M^T (p - T), row by row)
        inside = ((L >= r["box"][0] - ROOM_MARGIN) & (L <= r["box"][1] + ROOM_MARGIN)).all(1)
        v = float(np.prod(r["box"][1] - r["box"][0]))
        take = inside & (v < vol)
        out[take], vol[take] = i, v
    return out


def _fingerprint(game, doc, mod_name, mod_id):
    return hashlib.sha1(json.dumps([game.romfs, mod_name, mod_id, doc], sort_keys=True, default=str).encode()).hexdigest()


_built = collections.OrderedDict()      # fingerprint -> (b, layouts, log, warn, made) or an Exception
_inflight = {}                          # fingerprint -> threading.Event
BUILT_KEEP = 2                          # (the documents kept: the last one validated and the one before)


def applied(game, doc, mod_name="", mod_id="", wait=120.0):
    """(b, layouts, log, warn, made) of `build.Builder.apply` on the checked document: once per document (its JSON), shared between the editor's
    checks (POST /api/validate, oot/project.py problems) and the load meter (POST /api/load), which both ask when a level opens. A ChangeError is
    raised again to each caller. Never waits on another thread's run for more than `wait` seconds (then runs its own)."""
    from . import build
    key = _fingerprint(game, doc, mod_name, mod_id)
    with _lock:
        hit = _built.get(key)
        ev = None if hit is not None else _inflight.get(key)
        mine = hit is None and ev is None
        if mine: _inflight[key] = threading.Event()
    if ev is not None:
        ev.wait(wait)
        with _lock: hit = _built.get(key)
    if hit is not None:
        if isinstance(hit, Exception): raise hit
        return hit
    try:
        b = build.Builder(game)
        b.mod_name, b.mod_id = mod_name, mod_id
        layouts = {}
        try:
            log, _lays, warn, made = b.apply(doc, layouts)
            got = (b, layouts, log, warn, made)
        except build.ChangeError as e:
            got = e
        with _lock:
            _built[key] = got
            _built.move_to_end(key)
            while len(_built) > BUILT_KEEP: _built.popitem(last=False)
        if isinstance(got, Exception): raise got
        return got
    finally:
        if mine:
            with _lock: e = _inflight.pop(key, None)
            if e is not None: e.set()


def _stand_in(name, cid):
    """the scene hash the editor gives an add with no `hash` of its own (web/js/edit/index.js standIn: FNV-1a 64 of "name/id", top bits 01)"""
    x = 0xcbf29ce484222325
    for ch in f"{name}/{cid}":
        x ^= ord(ch)
        x = (x * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return (x & 0x3FFFFFFFFFFFFFFF) | 0x4000000000000000


def hexh(h):
    return "0x%016x" % (int(h) & 0xFFFFFFFFFFFFFFFF)


def vanilla_rows(game, cat, area, set_name):
    """{Hash: (type, (x, y, z))} of the full actors of a set in the game's own files (once a game folder and set)"""
    from . import byml, level
    key = (game.romfs, area, set_name)
    with _lock:
        if key in _vanilla: return _vanilla[key]
    files = next(s["files"] for a in level.areas(game) if a["name"] == area for s in a["sets"] if s["name"] == set_name)
    table = kinds(game)
    out = {}
    for rel in files:
        for a in byml.read(game.read(rel)[0])[1].get("Actors", []):
            t = str(a.get("Gyaml"))
            if kind_of(table, t)[0] and isinstance(a.get("Translate"), list):
                out[int(a["Hash"]) & 0xFFFFFFFFFFFFFFFF] = (t, tuple(float(v) for v in a["Translate"][:3]))
    with _lock:
        _vanilla[key] = out
        while len(_vanilla) > 64: _vanilla.pop(next(iter(_vanilla)))
    return out


def ai_groups(root):
    return sum(len((root.get(w) or {}).get("AiGroups") or []) for w in ("Static", "Dynamic"))


def _touches(doc, sid):
    """does the document change set `sid` (a change or a person there, or a Both ages piece of its other age: oot/ages.py builds those in both)"""
    area = sid.split("/")[0]
    for c in doc.get("changes") or []:
        s = str(c.get("set") or "")
        if s == sid or (c.get("op") == "add" and c.get("ages") == "both" and s.split("/")[0] == area): return True
    return any(str(p.get("set") or "") == sid for p in doc.get("characters") or [] if isinstance(p, dict))


def load(game, cat, area, set_name, doc=None, mod_name="", mod_id=""):
    """the load meter's numbers for one map, as the build makes it (the module doc): a dict for the editor (web/js/edit/loadmeter.js) and the Play
    check (`warning`). `doc` None or one that does not touch the map: the game's own map (kept per game folder)"""
    sid = f"{area}/{set_name}"
    van = vanilla_rows(game, cat, area, set_name)
    rows, rooms, moved, logic, chars, added = [], [], {}, None, [], []
    lay = b = None
    if doc and _touches(doc, sid):
        b, layouts, _log, _warn, made = applied(game, doc, mod_name, mod_id)
        lay = layouts.get(sid)
    if lay is None:
        from . import byml, level
        rows = [(h, t, p, None) for h, (t, p) in van.items()]
        files = next(s["files"] for a in level.areas(game) if a["name"] == area for s in a["sets"] if s["name"] == set_name)
        logic = sum(len(byml.read(game.read(rel)[0])[1].get("AiGroups") or []) for rel in files)
    else:
        rows, moved, chars, added = _built_rows(game, b, lay, doc, made, van, mod_name)
        logic = ai_groups(lay.root)
        if getattr(b, "room_places", None) is None: b.room_match(layouts)      # (found by the build's look boxes already, unless they are switched off)
        rooms = rooms_of(b, lay)
    add_types = sorted({str(c.get("type")) for c in (doc or {}).get("changes") or [] if c.get("op") == "add" and c.get("type")}) if lay is not None else []
    return summary(game, cat, sid, rows, rooms, logic, van, moved, chars, added, add_types)


def _built_rows(game, b, lay, doc, made, van, mod_name):
    """the built set's full actors [(hash, type, (x, y, z), owner)]: owner None for an object the editor shows (a game piece, an added one), the
    Hash of the object a build helper belongs to (a door set's bars: the door it shares a logic group with; a moved game piece's solid copy: the piece),
    "" for a helper of the level as a whole; plus {game piece Hash: [its own type, its copy's type or None]} of the moved game pieces, and the people"""
    table = kinds(game)
    adds = {str(c.get("id")): c for c in doc.get("changes") or [] if c.get("op") == "add"}
    scene = {}      # built Hash -> the Hash the editor shows it under
    for k, v in (made or {}).items():
        cid, _at, where = str(k).partition("@")
        c = adds.get(cid)
        if c is None or (where and where != lay.id): continue
        scene[int(v, 16)] = int(c["hash"], 16) if c.get("hash") else _stand_in(str(doc.get("name") or mod_name or ""), cid)
    acts = {int(a["Hash"]) & 0xFFFFFFFFFFFFFFFF: a for _w, a in lay.actors()}
    twins = {h2: h for (s, h), h2 in (getattr(b, "twins", None) or {}).items() if s == lay.id}
    groups = collections.defaultdict(list)      # member -> [its groups' other members]
    for w in ("Static", "Dynamic"):
        for g in (lay.root.get(w) or {}).get("AiGroups") or []:
            refs = [int(r["Reference"]) & 0xFFFFFFFFFFFFFFFF for r in g.get("References") or [] if isinstance(r, dict) and r.get("Reference") is not None]
            for x in refs: groups[x].append(refs)
    out, moved = [], {}
    for h, a in acts.items():
        t = str(a.get("Gyaml"))
        if not kind_of(table, t)[0] or not isinstance(a.get("Translate"), list): continue
        p = tuple(float(v) for v in a["Translate"][:3])
        if h in scene: out.append((scene[h], t, p, None)); continue
        if h in van or h in _game_hashes(b): out.append((h, t, p, None)); continue
        if h in twins: out.append((h, t, p, hexh(twins[h]))); continue
        owner = ""
        for refs in groups.get(h, ()):      # (a helper: the first object the editor shows that shares a logic group with it, an added one first)
            cand = [x for x in refs if x != h]
            pick = next((scene[x] for x in cand if x in scene), None) or next((x for x in cand if x in van), None)
            if pick: owner = hexh(pick); break
        out.append((h, t, p, owner))
    for h, h2 in twins.items():
        a = acts.get(h)
        if a is None: continue
        tw = acts.get(h2)
        moved[h] = [str(a.get("Gyaml")) if kind_of(table, str(a.get("Gyaml")))[0] else None,
                    str(tw.get("Gyaml")) if tw is not None and kind_of(table, str(tw.get("Gyaml")))[0] else None]
    for c in doc.get("changes") or []:      # (a moved game piece with no copy of its own: its own built type)
        if c.get("op") != "move" or str(c.get("set")) != lay.id or not c.get("hash"): continue
        try: h = int(str(c["hash"]), 16)
        except ValueError: continue
        if h in moved or h not in acts: continue
        t = str(acts[h].get("Gyaml"))
        moved[h] = [t if kind_of(table, t)[0] else None, None]
    chars = [(f"char:{p.get('id')}", str(p.get("base") or "Npc_Unknown"), tuple(float(v) for v in p["translate"][:3]))
             for p in doc.get("characters") or [] if isinstance(p, dict) and p.get("set") == lay.id and isinstance(p.get("translate"), list)]
    return out, moved, chars, sorted({v for k, v in scene.items() if k in acts})


_layouts = {}


def moved_verdict(game, area, set_name, h, at):
    """[the piece's own type as built, its solid copy's type or None], full actors only (None: not one), for a game piece of the set moved to `at`
    after the map was opened: the build's rule (oot/build.py `_one` move: the game's own scenery, moved, becomes its solid copy, a copy of its own when
    it keeps a baked body; oot/stillbake.py `place` bakes that copy back into the cell where it now stands when it can)"""
    from . import baked, build, markers, movegroup, solid, stillbake
    key = (game.romfs, area, set_name)
    with _lock: lay = _layouts.get(key)
    if lay is None:
        lay = build.Layout(game, area, set_name)
        with _lock:
            _layouts[key] = lay
            while len(_layouts) > 4: _layouts.pop(next(iter(_layouts)))
    a = lay.find(int(h))[1]
    if a is None: return [None, None]
    table = kinds(game)
    t0 = str(a["Gyaml"])
    full = lambda t: t if kind_of(table, t)[0] else None
    wall = markers.kind(t0) == "airwall"
    if not ((t0.startswith(("Land_", "Tree_")) or a.get("Bakeable") is True or wall) and solid.problem(game, t0) is None):
        return [full(t0), None]
    if not baked.keeps_bake(game, lay, a): return [full(solid.clone_name(t0)), None]      # (the piece itself becomes its copy: a game piece's own is never baked)
    names = movegroup.set_cells(game, lay)
    cell = stillbake._cell_finder(names)(float(at[0]), float(at[2])) if names else None
    copy = solid.clone_name(t0) if (stillbake.takes(game, t0) or cell is None) else None
    return [full(t0), full(copy) if copy else None]


def _game_hashes(b):
    try: return b.index.hashes
    except Exception: return set()


def summary(game, cat, sid, rows, rooms, logic, van, moved, chars, added=(), add_types=()):
    """the meter's answer (see `load`): numbers, the breakdown near the busiest spot, by room, and the rows the editor keeps up to date itself"""
    table = kinds(game)
    counted = list(rows)
    people = [(h, t, p, "char") for h, t, p in chars]
    allrows = counted + people
    P = np.asarray([p for _h, _t, p, _o in allrows], np.float64).reshape(-1, 3)
    R, D3, K = [], [], []
    for _h, t, _p, o in allrows:
        if o == "char": R.append(np.inf); D3.append(False); K.append("people"); continue      # (a person's type is made by the build: not in the table)
        _f, lr, d3 = kind_of(table, t)
        R.append(np.inf if lr is None else lr); D3.append(d3)
        K.append(kind_key(t, base_type(t) in cat.bounds or base_type(t) in cat.model))
    R, D3 = np.asarray(R, np.float64), np.asarray(D3, bool)
    near, at = _best(P, R, D3) if len(P) else (0, -1)
    mask = _within(P, R, D3, P[at]) if len(P) else np.zeros(0, bool)
    by_kind = collections.Counter(k for k, m in zip(K, mask) if m)
    ri = room_index(rooms, P) if rooms and len(P) else np.full(len(P), -1)
    by_room = collections.Counter(int(i) for i, m in zip(ri, mask) if m)
    room_rows = [{"label": rooms[i]["label"] if i >= 0 else OUTSIDE, "area": rooms[i]["area"] if i >= 0 else None, "count": n,
                  "anchor": hexh(rooms[i]["anchor"]) if i >= 0 and rooms[i]["anchor"] is not None else None, "index": i}
                 for i, n in sorted(by_room.items(), key=lambda x: (-x[1], x[0]))] if rooms else []
    types = sorted({t for _h, t, _p, o in counted} | {t for _h, (t, _p) in van.items()} | {t for m in moved.values() for t in m if t} | set(add_types))
    ti = {t: i for i, t in enumerate(types)}
    built = {h: t for h, t, _p, o in counted if o is None}
    r2 = lambda v: round(float(v), 2)
    out = {
        "set": sid, "near": int(near), "total": int(len(P)), "spot": [float(v) for v in P[at]] if len(P) else None, "logic": int(logic or 0),
        "ceiling": VANILLA_MOST, "froze": FROZE_AT, "thinkMost": THINK_MOST, "logicMost": LOGIC_MOST,
        "kinds": [list(k) for k in KINDS], "byKind": {k: int(n) for k, n in by_kind.items()}, "rooms": room_rows,
        "roomBoxes": [{"label": r["label"], "area": r["area"], "id": r["id"], "anchor": hexh(r["anchor"]) if r["anchor"] is not None else None,
                       "M": r["M"].tolist(), "T": r["T"].tolist(), "box": r["box"].tolist()} for r in rooms],
        # (types: the names, and their info in the same order (type_info; with the solid flags for the level's own types))
        "typeNames": types, "types": [type_info(game, cat, t, flags=t in add_types) for t in types],
        # (rows: [hash, type index, x, y, z, owner]: owner null for an object the editor shows, a hash for a helper of that object, "" for the level's)
        "rows": [[hexh(h) if not isinstance(h, str) else h, ti[t], r2(p[0]), r2(p[1]), r2(p[2]), o] for h, t, p, o in counted],
        "people": len(people),
        # (the game's own full objects the build left out or made another type (removed, moved): {hash: type index}, what they are when brought back)
        # (and always for a game object moved when the map opened: its own type, should it be put back)
        "vanilla": {hexh(h): ti[t] for h, (t, _p) in van.items() if built.get(h) != t or h in moved},
        "addTypes": list(add_types),      # (the level's own types: their solid flags are in `types`)
        "moved": {hexh(h): [ti[x] if x else None for x in m] for h, m in moved.items()},
        "added": [hexh(h) for h in added],      # (the level's own objects in this map as built: a row of theirs is the build's word on them)
    }
    out["warning"] = warning(out)
    return out


def warning(s):
    """the Play check's line when the map is past the game's own most near one spot (None otherwise): {message, room, anchor}"""
    if s["near"] <= VANILLA_MOST: return None
    heavy = [r for r in s.get("rooms") or [] if r["index"] >= 0][:3]
    rooms = "; ".join("%s %d" % (r["label"], r["count"]) for r in heavy)
    msg = ("This map has %d full objects near one spot; the game's own most is %d (the Fire Temple): it may freeze (the game froze once at %d)." %
           (s["near"], VANILLA_MOST, FROZE_AT)) + (" The heaviest rooms: %s." % rooms if rooms else "")
    return {"message": msg, "room": heavy[0]["label"] if heavy else None, "anchor": heavy[0]["anchor"] if heavy else None}


def check(b, lay):
    """the build's warning when the set holds more full actors near one spot than the game ever does ([] or [W])"""
    from .build import W
    acts = [(a.get("Gyaml"), a.get("Translate")) for _w, a in lay.actors()]
    n, at, total = peak(b.game, acts)
    if n <= VANILLA_MOST: return []
    # (the heaviest placed rooms near that spot, as the editor's Load meter shows them: web/js/edit/loadmeter.js)
    heavy = []
    try:
        rooms = rooms_of(b, lay)
        if rooms:
            table = kinds(b.game)
            P, R, D3 = [], [], []
            for t, tr in acts:
                full, lr, d3 = kind_of(table, str(t))
                if full and tr: P.append([float(v) for v in tr][:3]); R.append(np.inf if lr is None else lr); D3.append(d3)
            P, R, D3 = np.asarray(P, np.float64), np.asarray(R, np.float64), np.asarray(D3, bool)
            near = _within(P, R, D3, at)
            ri = room_index(rooms, P)
            cnt = collections.Counter(int(i) for i, m in zip(ri, near) if m and i >= 0)
            heavy = [{"label": rooms[i]["label"], "count": c, "anchor": hexh(rooms[i]["anchor"]) if rooms[i]["anchor"] is not None else None}
                     for i, c in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))[:3]]
    except Exception:      # (the rooms are a help to the line, never a reason it is not said)
        heavy = []
    w = warning({"near": n, "rooms": [dict(r, index=0) for r in heavy]})
    return [W("warning", "actor-crowd", w["message"] + " Fewer live objects there make it safe: Solid scenery is baked into the area's collision where "
              "it can be.", set=lay.id, count=n, spot=list(at), **({"hash": heavy[0]["anchor"]} if heavy and heavy[0]["anchor"] else {}))]

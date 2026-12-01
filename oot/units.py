"""UNITS: a piece that the game never places alone (a design decision, 2026-11-13).

THE RULE, FOR EVERY ENEMY, READ FROM THE GAME'S OWN PLACEMENTS (no per-enemy code). Across all of the game's layouts, 39 enemy types are ALWAYS placed
with other actors that they LINK to: Dead Hand and its hands and its anchor, Bongo Bongo and its hands, a Peahat larva / underwater Stinger / Bari / Anubis /
White Bubble / Flare Dancer and their anchors, a silver Iron Knuckle and its pillars... A piece placed without them is half a unit (a Dead Hand seen in testing:
it fought and played its music, and its arms never came out of the ground).

`python -X utf8 -I -m oot.units` reads every layout once and writes `kit/units.json`: for each enemy type placed at least twice (or a kit piece), the link
kinds (link name, linked type) that EVERY placement has, and one game placement as the template: each linked actor's place relative to the body (turned
into the body's own frame), its `Dynamic` and its link, in the game's order; and the body's `Name` when every placement has the same one.
  {"<type>": {"from": "<set> 0x<hash>", "name": str | null, "dynamic": {the body's own keys, the same in every placement}, "parts": [{"type", "link", "linkType", "auto": bool, "at": [x, y, z], "yaw": r, "dynamic": {}}]}}
`auto`: the part is the unit's OWN (its type starts with the body's type: a hand) or an anchor (`DestinationAnchor`): the build adds it when the level has
none. Any other part (a pillar, a switch) is level design: it is linked when the level places one of that type within NEAR metres, never added.

`expand(changes)` (oot/build.py, before anything is built) widens the document, so every later step treats the parts as the level's own pieces:
- a body whose document already links it is left alone;
- per part type: the pieces of that type the level placed within NEAR metres of the body (nearest first) are taken; with none, the `auto` parts are added
  at the template's places, turned with the body, at the body's height plus the template's (a flat floor is assumed: a part the game stands on a
  floor higher or lower than the body's stands on the body's floor, `_steps`);
- the links, in the template's order; and for every "appears when" wire into the body the same wire into each part that is an enemy: the unit is created
  by ONE signal, as the game's modules do (Bottom of the Well room 06: body and hands, one `Logic_Create`).
`finish` (after the rooms are given): the body's `Name`; the parts take the body's room keys. NOT SEEN IN THE GAME (the first try, e12a043, linked hands
that were there from the load to a body that appeared later, with no name and no anchor: the arms did not come).

WHOSE PART: a placed part belongs to the NEAREST body (of a unit with that part type) within NEAR, never to two. An anchor is taken only when it is FREE:
one the level made for nothing else (no camera, no Link Spot, no load or light zone, named by no other edit and linked to nothing): a test level's camera
spot c1325 was taken as Dead Hand's anchor, 2026-11-27. (`reach`: NEAR, or the game's farthest part + 2 m: King Dodongo's corners stand 38 m out.)

NAMES AND ROLES (2026-11-28, tasks/atlas/bosses.md). A part keeps the game's own `Name` (`name` in the table): the bosses find their anchors BY it, e.g.
King Dodongo's AI asks its links for 'DodongoRoomFirstCorner' .. 'DodongoRoomFourthCorner' (`QueryActorGetReferenceLinkDstActorInfo` LinkDstInstanceName),
Gohma for 'RoomCenter', Phantom Ganon for 'BattleBasePos' [files]; Volvagia tells her holes by the LINK's name (Zero .. Eight, RoomCenter). Where a unit's
parts of one type have different roles (Names or link names), a placed one takes the role of the game's place nearest it (and that Name, unless it has its
own), and the roles no placed piece took are added at the game's places. Parts of one role (Dead Hand's hands) are taken nearest first, as before.

HOW MANY (`count`, read by `_count_rule` from the game's placements; 2026-11-27, a test Dead Hand with 7 hands whose hands never rose). Dead Hand
takes his hands from his own links [program: ExecuteDeadHandHoldActorManagerAI, link scan 0x2686ca0]: every linked `Enemy_DeadHand_Hand` goes into his
`DeadHandHand` holder, a linked `DestinationAnchor` becomes `DeadHand_CenterPosOfAppearArea`, and he is READY, and wakes any hand, only when exactly 4
are held with `DeadHand_IsManageHandNumByLife` yes, exactly 6 with it no (0x2686ee8), and an anchor was linked. The game's three placements say the same
[files]. So a body ends the build with exactly that many: none placed near him, the game's own layout for that count is added (4: Bottom of the Well,
6: Shadow Temple); exactly that many, they are his; any other number stops Play (a "unit-count" error with its fixes, see `_count_problem`), never a
silent pick. A part of such a unit with no body within NEAR never wakes: a warning ("unit-alone"). The game's hands all face the anchor and the anchor
stands at their middle [files: 14 of 14 within 0.6 degrees, 0.07 m]: an added hand, and a placed one with no turn of its own, faces the anchor; an
anchor the build adds stands at the hands' middle at their mean height.

GROUPS (`group` in the table; 2026-11-28, tasks/atlas/bosses.md "Twinrova"). An enemy body OWNS another enemy type when every placement of that type in the game
is linked FROM such a body and never links one back (a partner links back: oot/partners.py). The game's three: the Koume-Kotake battle manager owns Koume and
Kotake (Spirit Temple room 34, DreamWorld/TwinrovaStage: the manager links both, each sister links the other, and all three link ONE RoomCenterAnchor, the
sisters one BossAppear) [files]; Phantom Ganon owns his two painting riders, the decoy rider owns its horse (neither rider is a kit piece). A placed
Koume and Kotake did not fight alone [seen, 2026-11-14]: their brain reads the manager (`KotakeKoumeBattleClient`, `BattleManagerHP`) [files]. So the
table keeps the whole group of the body's template placement (`members`: the body, its owned enemies and every anchor any of them links, in the body's
frame with their Names and keys; `links`: the game's links among them), and `_groups` (first in `expand`) completes it round a placed owned enemy: the
body (a placed one within reach, else added where the game's stands from that piece), the other owned enemies (placed within reach, else added), the
group's anchors, shared as the game shares them, and the game's links; those pieces are then the document's own linked pieces and the rest of `expand`
leaves them alone. A body placed with none of its owned enemies is left as before."""
import copy
import json
import math
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(HERE, "kit", "units.json")
NEAR = 12.0
MAX_PARTS = 12
ANCHOR = "DestinationAnchor"
ROOM_KEYS = ("DefaultDungeonRoomIndex", "IsDungeonRoomCheckDisable")
# What a game run showed of a unit placed alone as Play builds it [seen 2026-11-28, tasks/atlas/bosses.md "Seen in the game (lab)"]: these appeared
# with their parts and fought Link on the Desert Colossus sand. Not here: a unit whose scene set more than the editor writes (Flare Dancer, the
# Lizalfos chiefs, Meg), or that never reached Link (King Dodongo, the Iron Knuckles, Morpha, Bongo Bongo, Gohma, Phantom Ganon).
SEEN_PARTS = {t: "Seen in the game: it appears with them and fights." for t in (
    "Enemy_DungeonBoss_Barinade", "Enemy_DungeonBoss_Volvagia", "Enemy_DungeonBoss_Ganondorf", "Enemy_DungeonBoss_Ganon",
    "Enemy_MiddleBoss_BigOcto", "Enemy_MiddleBoss_IronKnuckle_Nabooru")}
# one Kotake placed brought Koume and their manager; both flew and fired, nothing hit Link in 25 s; Twinrova herself never came [seen, same run]
SEEN_GROUPS = {"Enemy_KotakeKoumeBattleManager": "Seen in the game: both sisters come, fly and fire; none of their shots was seen to hit Link yet."}
_cache = None


def load():
    global _cache
    if _cache is None:
        try: _cache = json.load(open(FILE, encoding="utf-8"))["units"]
        except (OSError, ValueError, KeyError): _cache = {}
    return _cache


def base_type(t, units=None):
    """the unit a (possibly renamed: `_MkS`, `_Mk<h>`) type belongs to, or None"""
    units = load() if units is None else units
    t = str(t)
    if t in units: return t
    return next((u for u in units if t.startswith(u + "_Mk")), None)


def _plain(v):
    if isinstance(v, bool) or v is None or isinstance(v, str): return v
    if isinstance(v, float): return round(float(v), 6)
    if isinstance(v, int): return int(v)
    if isinstance(v, dict): return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [_plain(x) for x in v]
    try: return int(v)
    except (TypeError, ValueError): return str(v)


def scan(game):
    """every layout of the game -> the units table (see the module's text)"""
    from . import byml, level
    from .build import clean_dynamic
    kit_types = set()
    try: kit_types = {p["type"] for p in json.load(open(os.path.join(HERE, "kit", "kit.json"), encoding="utf-8"))["pieces"]}
    except (OSError, ValueError, KeyError): pass
    linkers = {}      # linked type -> the types that link to it anywhere in the game
    seen = {}      # type -> [(set id, actor, {hash: actor})]
    tmpl = {}      # unit type -> (its template placement, that set's {hash: actor})
    set_groups = {}      # set id -> its AI groups
    floor_cache = {}      # set id -> its baked collision's floors (`_steps`)
    from . import unitlogic
    for a in level.areas(game):
        for s in a["sets"]:
            acts = {}
            for rel in s["files"]:
                _, root, _ = byml.read(game.read(rel)[0])
                for act in root.get("Actors", []): acts[int(act["Hash"])] = act
                set_groups.setdefault(f"{a['name']}/{s['name']}", []).extend(root.get("AiGroups") or [])
            for h, act in acts.items():
                t = act["Gyaml"]
                if (t.startswith("Enemy_") or t in kit_types) and not t.endswith("_Dictionary"): seen.setdefault(t, []).append((f"{a['name']}/{s['name']}", act, acts))
                for l in act.get("Links") or []:      # (who links to what: a part only ONE type ever links to is that type's own)
                    d = acts.get(int(l["Dst"]))
                    if d is not None: linkers.setdefault(d["Gyaml"], set()).add(t)
    out = {}
    for t, places in sorted(seen.items()):
        if len(places) < 2 and t not in kit_types: continue
        kinds = []
        for sid, act, acts in places:
            c = {}
            for l in act.get("Links") or []:
                d = acts.get(int(l["Dst"]))
                if d is None or d["Gyaml"] == t: continue      # (a partner of its own type is not a part: it can't be made from nothing)
                k = (str(l.get("Name")), str(l.get("Gyaml")), d["Gyaml"])
                c[k] = c.get(k, 0) + 1
            kinds.append(c)
        need = {k: min(c.get(k, 0) for c in kinds) for k in kinds[0]}
        need = {k: n for k, n in need.items() if n > 0}
        if not need and not t.startswith("Enemy_") and len(places) >= 5:      # (a piece of the kit: what at least 4 in 5 of its placements link to, once. The small web: 10 of 11 have its parts actor, one has the Shadow Temple's)
            every = {}
            for c in kinds:
                for k in c: every[k] = every.get(k, 0) + 1
            need = {k: 1 for k, n in every.items() if n * 5 >= len(places) * 4}
        if sum(need.values()) > MAX_PARTS:      # (more than a unit can take: only what the build adds itself, its anchors and own pieces. Ganondorf's 80 floor tiles are his room's,
            need = {k: n for k, n in need.items() if k[2] == ANCHOR or k[2].startswith(t + "_")}      # his BasePosAnchor is his: tasks/atlas/bosses.md "Ganondorf")
        if not need or sum(need.values()) > MAX_PARTS: continue
        best = min((i for i in range(len(places)) if all(kinds[i].get(k, 0) >= n for k, n in need.items())), key=lambda i: sum(kinds[i].values()))      # (the placement with the least on top of what every one has)
        sid, act, acts = places[best]

        def parts_of(act, acts, take):
            """the template's parts: each linked actor `take` asks for, in the body's own frame, in the game's link order"""
            yaw = yaw_of(act.get("Rotate"))
            cs, sn = math.cos(-yaw), math.sin(-yaw)
            x0, y0, z0 = (float(v) for v in act["Translate"])
            parts, left = [], dict(take)
            for l in act.get("Links") or []:
                d = acts.get(int(l["Dst"]))
                if d is None: continue
                k = (str(l.get("Name")), str(l.get("Gyaml")), d["Gyaml"])
                if left.get(k, 0) <= 0: continue
                left[k] -= 1
                dx, dy, dz = float(d["Translate"][0]) - x0, float(d["Translate"][1]) - y0, float(d["Translate"][2]) - z0
                dyn = {kk: _plain(v) for kk, v in clean_dynamic(dict(d.get("Dynamic") or {})).items() if kk not in ROOM_KEYS}      # (never a story key: the build's own filter)
                own_spot = (dx * dx + dy * dy + dz * dz) ** 0.5 <= 0.5 and linkers.get(d["Gyaml"]) == {t}      # (on the body's own spot and linked from nothing else in the game: the web's parts actor)
                parts.append({"type": d["Gyaml"], "link": k[0], "linkType": k[1], "auto": d["Gyaml"] == ANCHOR or d["Gyaml"].startswith(t + "_") or own_spot,
                              "at": [round(dx * cs + dz * sn, 3), round(dy, 3), round(-dx * sn + dz * cs, 3)], "yaw": round(_wrap(yaw_of(d.get("Rotate")) - yaw), 4), "dynamic": dyn})
                if d.get("Name"): parts[-1]["name"] = str(d["Name"])      # (the part's own Name: bosses find their anchors BY it, QueryActorGetReferenceLinkDstActorInfo LinkDstInstanceName 'DodongoRoomFirstCorner' [files])
            return parts
        parts = parts_of(act, acts, need)
        count = _count_rule(game, t, places, need)
        if count:      # (one template per count the game uses: the Shadow Temple's six hands beside the Well's four)
            count["layouts"] = {}
            for n in sorted(set(count["by"].values())):
                k_own = next(k for k in need if k[2] == count["type"])
                take = dict(need)
                take[k_own] = n
                fits = [i for i in range(len(places)) if kinds[i].get(k_own, 0) == n and all(kinds[i].get(k, 0) >= m for k, m in take.items())]
                if not fits: continue
                i = min(fits, key=lambda i: sum(kinds[i].values()))
                count["layouts"][str(n)] = {"from": f"{places[i][0]} 0x{int(places[i][1]['Hash']):016x}", "parts": parts_of(places[i][1], places[i][2], take)}
        own = t[len("Enemy_"):] + "_"      # (the body's own settings: the keys named after it that every placement has with the same value)
        dyns = [dict(a_.get("Dynamic") or {}) for _, a_, _ in places]
        common = {k: _plain(v) for k, v in dyns[0].items() if k.startswith(own) and all(k in d_ and _plain(d_[k]) == _plain(v) for d_ in dyns)}
        if not t.startswith("Enemy_"): parts = [p for p in parts if p["auto"]]      # (a kit piece that is no enemy: only its own parts. Linking whatever stands within NEAR, a pot to red ice, would join strangers)
        if not parts: continue
        _steps(game, sid, act, parts, floor_cache)      # (the level's own steps between the body's floor and an added part's: `_steps`)
        names = {str(a_.get("Name")) for _, a_, _ in places}
        out[t] = {"from": f"{sid} 0x{int(act['Hash']):016x}", "placements": len(places), "name": names.pop() if len(names) == 1 and None not in {a_.get("Name") for _, a_, _ in places} else None, "dynamic": common, "parts": parts}
        if count: out[t]["count"] = count
        tmpl[t] = (act, acts)
        rec = unitlogic.record(game, out[t], act, acts, set_groups.get(sid))      # (the game's wires from its pieces to the pieces they drive: oot/unitlogic.py)
        if rec: out[t]["logic"] = rec
    for m, u in out.items():      # (GROUPS: the enemies an enemy body owns, see the module's text)
        if not m.startswith("Enemy_"): continue
        owned = []
        for p in u["parts"]:
            t = p["type"]
            if p["auto"] or not t.startswith("Enemy_") or t in owned or t.startswith(m) or m.startswith(t) or not seen.get(t): continue
            if all(not any(str((acts.get(int(l["Dst"])) or {}).get("Gyaml")) == m for l in a_.get("Links") or [])      # (it never links an m back: a partner is not owned)
                   and any(str(x["Gyaml"]) == m and any(int(l["Dst"]) == int(a_["Hash"]) for l in x.get("Links") or []) for x in acts.values())      # (an m links it)
                   for _, a_, acts in seen[t]):
                owned.append(t)
        if owned: u["group"] = _group(owned, *tmpl[m])
    return out


STEP_MIN = 0.5      # (a floor this much higher or lower than the body's is the level's own step; less is the floor's unevenness, which the flat floor takes as is)
ON_FLOOR = 0.1      # (standing on a floor: this near the first floor under it)


def _steps(game, sid, act, parts, cache):
    """THE LEVEL'S STEPS (2026-11-28; a Flare Dancer stuck in testing, her anchor 2 m under the sand). Where the template's body STANDS on a floor and an
    added part STANDS on another floor STEP_MIN or more higher or lower, the part's `step` is that rise, and the build takes it off: on the editor's flat
    floor the part stands on the body's floor, as the game has it standing on its own. Flare Dancer starts on a raised centre and her first jump lands on
    the room's floor below: Fire Temple room 24 and the Dream stage, she at 149.98 on the centre's floor at 150.0, FirstJumpTargetPos on the room's floor
    at 148.0; room 3 the same, 102.0 / 100.0 [files: the sets' baked collision]. The only step the table holds (2026-11-28): a floating body (Twinrova,
    Phantom Ganon), one on the ceiling (Gohma) or below the floor (Volvagia) does not stand, and its parts keep the game's height from it"""
    import numpy as np
    from . import baked
    from .fullrooms import Floors
    auto = [p for p in parts if p["auto"]]
    if not auto: return
    if sid not in cache:
        area, st = sid.split("/", 1)
        base = f"Phive/StaticCompoundBody/{area}/"
        folder = game.path(base)
        tris = {}
        for fn in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if fn.startswith(st + "_X") or fn.startswith(st + "."):
                for h, T in baked.surfaces(game.read(base + fn)[0]) or []: tris.setdefault(h, []).append(T)
        cache[sid] = Floors({h: np.concatenate(v) for h, v in tris.items()})
    F = cache[sid]
    x, y, z = (float(v) for v in act["Translate"])
    fb = F.floor_y(x, y, z, 40.0)
    if fb is None or abs(y - fb) > ON_FLOOR: return
    for p, at, _ in _ring({"translate": act["Translate"], "rotate": act.get("Rotate")}, auto):
        fp = F.floor_y(at[0], at[1], at[2], 40.0)
        if fp is not None and abs(at[1] - fp) <= ON_FLOOR and abs(fp - fb) >= STEP_MIN: p["step"] = round(fp - fb, 3)


def _group(owned, act, acts):
    """the game's group in one placement: the body `act`, the enemies it owns (`owned` types) and every anchor any of them links, each in the body's frame
    (as a part's `at` / `yaw`), with its Name and Dynamic; and the links among them, in each member's own order: [from, to, link Name, link Gyaml]"""
    from .build import clean_dynamic
    yaw = yaw_of(act.get("Rotate"))
    cs, sn = math.cos(-yaw), math.sin(-yaw)
    x0, y0, z0 = (float(v) for v in act["Translate"])
    order = [int(act["Hash"])]

    def take(a):
        for l in a.get("Links") or []:
            d = acts.get(int(l["Dst"]))
            if d is not None and int(d["Hash"]) not in order and (d["Gyaml"] in owned or d["Gyaml"] == ANCHOR): order.append(int(d["Hash"]))
    take(act)
    for h in list(order[1:]):
        if acts[h]["Gyaml"] != ANCHOR: take(acts[h])
    members, links = [], []
    for i, h in enumerate(order):
        d = acts[h]
        dx, dy, dz = float(d["Translate"][0]) - x0, float(d["Translate"][1]) - y0, float(d["Translate"][2]) - z0
        mem = {"type": d["Gyaml"], "at": [round(dx * cs + dz * sn, 3), round(dy, 3), round(-dx * sn + dz * cs, 3)], "yaw": round(_wrap(yaw_of(d.get("Rotate")) - yaw), 4),
               "dynamic": {k: _plain(v) for k, v in clean_dynamic(dict(d.get("Dynamic") or {})).items() if k not in ROOM_KEYS}}
        if d.get("Name"): mem["name"] = str(d["Name"])
        members.append(mem)
        links += [[i, order.index(int(l["Dst"])), str(l.get("Name")), str(l.get("Gyaml"))] for l in d.get("Links") or [] if int(l["Dst"]) in order]
    return {"owned": owned, "members": members, "links": links}


def _wrap(a):
    """an angle in [-pi, pi)"""
    return (a + math.pi) % (2 * math.pi) - math.pi


def yaw_of(r):
    """the heading of a Rotate (radians, the editor's Z*Y*X order: web/js/edit/changes.js rotMatrix): where the actor's +Z points, seen from above.
    The game writes a half turn as (pi, y, pi): that is a heading of pi - y, not y (the Well's hand that faces back is (pi, -0.0, pi)). An actor
    standing on its nose (no level heading) keeps its Y turn"""
    if not r: return 0.0
    x, y, z = (float(v) for v in r)
    fx = math.cos(z) * math.sin(y) * math.cos(x) + math.sin(z) * math.sin(x)
    fz = math.cos(y) * math.cos(x)
    if fx * fx + fz * fz < 1e-8: return y
    return math.atan2(fx, fz)


def _bb_init(game, t, key):
    """the starting value of blackboard key `key` in type t's pack (its BlackboardParamTable files), or None"""
    from . import byml, files as F
    try: fs = F.sarc_read(game.read(f"Pack/Actor/{t}.pack.zs")[0])
    except (OSError, KeyError, ValueError): return None
    for n, raw in fs.items():
        if "BlackboardParamTable/" not in n or not n.endswith(".bgyml"): continue
        try: root = byml.read(bytes(raw))[1]
        except Exception: continue
        for arr in (root.values() if isinstance(root, dict) else []):
            for e in arr if isinstance(arr, list) else []:
                if isinstance(e, dict) and e.get("BBKey") == key: return e.get("InitVal")
    return None


def _count_rule(game, t, places, need):
    """HOW MANY OWN PARTS, read from the game's placements: when the number of one own part type differs between placements, the body's yes / no key
    that decides it (a placement without the key has the pack's starting value). Dead Hand: `DeadHand_IsManageHandNumByLife` yes in the Well and the
    Dream stage with 4 hands, unset (no) in the Shadow Temple with 6 (files). The program agrees and is strict: the body is ready, and wakes any hand, only
    with exactly that many linked (oot/units.py text, tasks/ENEMIES.md). Also read here: whether every own part faces the linked anchor and the anchor
    stands at the parts' middle (the Dead Hand's hands: all 14 face it within 0.6 degrees, the anchor within 0.07 m of their middle; files).
    -> {"type", "key", "default", "by": {"true": n, "false": n}, "face": bool, "centre": bool} or None"""
    for ot in sorted({k[2] for k in need if k[2].startswith(t + "_")}):
        def linked(a_, acts_, typ): return [acts_[int(l["Dst"])] for l in a_.get("Links") or [] if int(l["Dst"]) in acts_ and acts_[int(l["Dst"])]["Gyaml"] == typ]
        ns = [len(linked(a_, acts_, ot)) for _, a_, acts_ in places]
        if len(set(ns)) < 2: continue
        for k in sorted({k for _, a_, _ in places for k, v in (a_.get("Dynamic") or {}).items() if isinstance(v, bool)}):
            init = _bb_init(game, t, k)
            vals = [bool((a_.get("Dynamic") or {}).get(k, bool(init))) for _, a_, _ in places]
            by = {}
            if not all(by.setdefault(v, n) == n for v, n in zip(vals, ns)) or len(by) < 2: continue
            face = centre = True
            for _, a_, acts_ in places:
                anc, own = linked(a_, acts_, ANCHOR), linked(a_, acts_, ot)
                if len(anc) != 1: face = centre = False; break
                ax, az = float(anc[0]["Translate"][0]), float(anc[0]["Translate"][2])
                for d in own:
                    x, z = float(d["Translate"][0]), float(d["Translate"][2])
                    if abs(_wrap(math.atan2(ax - x, az - z) - yaw_of(d.get("Rotate")))) > math.radians(2): face = False
                mx, mz = sum(float(d["Translate"][0]) for d in own) / len(own), sum(float(d["Translate"][2]) for d in own) / len(own)
                if math.hypot(mx - ax, mz - az) > 0.15: centre = False
            return {"type": ot, "key": k, "default": bool(init), "by": {str(v).lower(): n for v, n in sorted(by.items())}, "face": face, "centre": centre}
    return None


def write(game, only=None):
    """`only`: keep just these types (the types the table had: a newer kit would add units nobody has looked at yet; `--all` writes them)"""
    units = scan(game)
    if only is not None: units = {t: u for t, u in units.items() if t in only}
    with open(FILE, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"format": "zelmk-units", "version": 1, "note": "made by `python -m oot.units` from the game's own placements: do not edit by hand", "units": units}, f, indent=1, sort_keys=True)
    return units


# ---------------------------------------------------------------------------------------------------------------- the document
def _base(cid):
    """the document's own id of a change: an age copy "c12~Adult" (oot/ages.py) is c12"""
    return str(cid).split("~", 1)[0]


def _refs(changes):
    """the ids every edit names ("@c12" anywhere in it), each edit's own id left out"""
    out = set()

    def walk(v, me):
        if isinstance(v, str):
            if v.startswith("@"):
                r = _base(v[1:].split("#", 1)[0].split(":", 1)[0])
                if r != me: out.add(r)
        elif isinstance(v, dict):
            for x in v.values(): walk(x, me)
        elif isinstance(v, list):
            for x in v: walk(x, me)
    for c in changes:
        if isinstance(c, dict): walk({k: v for k, v in c.items() if k not in ("id", "set", "op")}, _base(c.get("id")))
    return out


def reach(u):
    """how far from its body a placed part can be its own: NEAR, or the game's farthest part plus 2 m when the game's own lie farther (King Dodongo's
    corners 38 m, Volvagia's holes 31 m: a corner the user moves is still his)"""
    far = max((math.sqrt(sum(float(v) ** 2 for v in p["at"])) for p in u.get("parts", [])), default=0.0)
    return max(NEAR, far + 2.0)


def free_anchor(c, refs):
    """an anchor the level made for nothing else: no camera, Link Spot, zone, links or group of its own, and named by no other edit"""
    if any(c.get(k) for k in ("camera", "spot", "loadZone", "lightZone", "links", "editor")): return False
    return _base(c.get("id")) not in refs


def _names():
    """{type: the player's name} from the kit"""
    global _kit_names
    if _kit_names is None:
        try: _kit_names = {p["type"]: p["name"] for p in json.load(open(os.path.join(HERE, "kit", "kit.json"), encoding="utf-8"))["pieces"] if p.get("name")}
        except (OSError, ValueError, KeyError): _kit_names = {}
    return _kit_names


_kit_names = None


def names(body_type, part_type):
    """(the body's name, the part's short name): "Dead Hand", "Hand" (the kit's "Dead Hand's Hand" said as the player says it)"""
    n = _names()
    body = n.get(body_type) or body_type.replace("Enemy_", "").replace("_", " ")
    part = n.get(part_type) or part_type.replace("Enemy_", "").replace("_", " ")
    if part.startswith(body + "'s "): part = part[len(body) + 3:]
    return body, part[:1].upper() + part[1:]


def _option_for(body_type, key, value):
    """(option id, answer) of the body's options that writes `key` = value, or None (oot/options.py)"""
    from . import options
    g = options.group_of(body_type)
    for o in (g or {}).get("options", []):
        for x in o["values"]:
            if (x.get("dyn") or {}).get(key, object()) == value: return o["id"], x["value"]
    return None


def key_value(b, rule, changes):
    """the body's count key as the build will write it: its `tune` options, else its own Dynamic, else the game's starting value"""
    from . import options
    g = options.group_of(str(b.get("type")))
    for c in changes:
        if c.get("op") != "tune" or str(c.get("hash")) != "@" + str(b["id"]) or not g: continue
        chosen = ((c.get("values") or {}).get("options")) or {}
        for o in g["options"]:
            if o["id"] in chosen and any(rule["key"] in (x.get("dyn") or {}) for x in o["values"]):
                x = next((x for x in o["values"] if x["value"] == chosen[o["id"]]), None)
                if x and rule["key"] in (x.get("dyn") or {}): return bool(x["dyn"][rule["key"]])
    d = b.get("dynamic") or {}
    return bool(d[rule["key"]]) if rule["key"] in d else bool(rule["default"])


def _ring(b, parts):
    """the template's parts at the body's place and turn: [(part, [x, y, z], yaw)], less the level's own step under a part (`_steps`)"""
    yaw = yaw_of(b.get("rotate"))
    cs, sn = math.cos(yaw), math.sin(yaw)
    x0, y0, z0 = (float(v) for v in b["translate"])
    return [(p, [round(x0 + p["at"][0] * cs + p["at"][2] * sn, 3), round(y0 + p["at"][1] - p.get("step", 0.0), 3), round(z0 - p["at"][0] * sn + p["at"][2] * cs, 3)], _wrap(yaw + p["yaw"]))
            for p in parts]


def _face(at, to):
    """the Y turn that faces `at` toward `to` (seen from above)"""
    return round(math.atan2(float(to[0]) - float(at[0]), float(to[2]) - float(at[2])), 4)


def _count_problem(b, u, n_need, mine, changes, W):
    """the "unit-count" error for a body with the wrong number of own parts (mine: [(change, distance)] nearest first), with its fixes: keep the nearest
    n_need / add the missing ones at the game's own free places; and the same for the other count the game has, with the setting changed"""
    rule = u["count"]
    body, part = names(str(b["type"]), rule["type"])
    n = len(mine)
    s = lambda k: f"{k} {part}" + ("" if k == 1 else "s")
    setting = _option_for(str(b["type"]), rule["key"], next(v == "true" for v, m in rule["by"].items() if m == n_need))
    msg = (f"It has {s(n)}, but it wakes them only when it has exactly {n_need}" + (f" (its {part}s setting)" if setting else "") +
           f", so none of them rise. Only {part}s within {NEAR:g} m of it count as its own.")
    fixes = []
    for m in sorted(set(rule["by"].values()), key=lambda m: (m != n_need, m)):
        key_v = next(v == "true" for v, k in rule["by"].items() if k == m)
        tune = None
        if m != n_need:
            opt = _option_for(str(b["type"]), rule["key"], key_v)
            if opt is None: continue
            tune = {"hash": "@" + _base(b["id"]), "options": {opt[0]: opt[1]}}
        fix = {"set": b["set"]}
        if tune: fix["tune"] = tune
        if n > m:
            gone = [c for c, _ in mine[m:]]
            fix["remove"] = ["@" + _base(c["id"]) for c in gone]
            fix["label"] = f"Keep the nearest {m}" if not tune else f"Use {m} {part}s"
            fix["say"] = f"Removed {s(len(gone))}, the farthest from {body}." + (f" {body} now has {m} {part}s." if tune else "")
        elif n < m:
            lay = (rule.get("layouts") or {}).get(str(m))
            slots = [x for x in _ring(b, (lay or {"parts": u["parts"]})["parts"]) if x[0]["type"] == rule["type"]]
            have = [c["translate"] for c, _ in mine]
            free = [x for x in slots if all(math.dist(x[1], h) > 1.5 for h in have)] + [x for x in slots if any(math.dist(x[1], h) <= 1.5 for h in have)]
            anchor = [sum(v[i] for v in have + [x[1] for x in free[:m - n]]) / m for i in range(3)]
            fix["add"] = [{"type": rule["type"], "p": x[1], "r": [0.0, _face(x[1], anchor) if rule.get("face") else round(x[2], 4), 0.0],
                           "dynamic": dict(x[0]["dynamic"]), "replace_dynamic": True, **({"ages": b["ages"]} if b.get("ages") else {})} for x in free[:m - n]]
            fix["label"] = f"Add {s(m - n)}" if not tune else f"Use {m} {part}s"
            fix["say"] = f"Added {s(m - n)} where the game puts them around {body}." + (f" {body} now has {m} {part}s." if tune else "")
        else:
            fix["label"] = f"Use {m} {part}s"
            fix["say"] = f"{body} now has {m} {part}s."
        fixes.append(fix)
    # ("warning" in the build, "blocks" for Play (oot/project.py BLOCKS): Play stops with the fixes, but Play anyway and a build still go, with the
    # hands linked as placed, which he never wakes. Seen 2026-11-27: a build with anyway=True failed with "the build found errors")
    return W("warning", "unit-count", msg, change=_base(b["id"]), set=b["set"], fixes=fixes, count={"has": n, "needs": n_need})


def _groups(changes, units, warn=None):
    """GROUPS (see the module's text): every placed enemy that a group's body owns, with no document link of its own, gets its group completed as the game
    places it: the body (a placed one within reach, else added where the game's stands from this piece), the other owned enemies (placed ones within reach,
    nearest first, else added), the group's anchors (added), the game's Names and keys, and the game's links among them. A new list."""
    owner_of = {t: m for m, u in units.items() for t in (u.get("group") or {}).get("owned", [])}
    if not owner_of: return changes
    adds = [c for c in changes if c.get("op") == "add" and isinstance(c.get("translate"), list) and len(c["translate"]) == 3]
    trig = sorted((c for c in adds if base_type(c.get("type"), units) in owner_of), key=lambda c: str(c["id"]))
    if not trig: return changes
    from .build import W
    linked = {str(l.get("to")) for c in changes for l in (c.get("links") or [])} | {str(c.get(k)) for c in changes if c.get("op") == "link" for k in ("hash", "to")}
    used = {str(c["id"]) for c in adds if c.get("links") or "@" + str(c["id"]) in linked}      # (the document linked these itself)
    new, links, more, follow = [], [], {}, {}
    for c in trig:
        if str(c["id"]) in used: continue
        m = owner_of[base_type(c["type"], units)]
        g, r = units[m]["group"], reach(units[m])
        mem = g["members"]
        mine = next(i for i, x in enumerate(mem) if x["type"] == base_type(c["type"], units))
        roots = sorted((math.dist(x["translate"], c["translate"]), str(x["id"]), x) for x in adds if base_type(x.get("type"), units) == m and x.get("set") == c.get("set")
                       and str(x["id"]) not in used and math.dist(x["translate"], c["translate"]) <= r)
        if roots:
            root = roots[0][2]
            at0, yaw = [float(v) for v in root["translate"]], yaw_of(root.get("rotate"))
        else:      # (the body stands where the game's stands from this piece: the piece's place less its offset, turned by the piece's turn less its own)
            p = mem[mine]
            yaw = _wrap(yaw_of(c.get("rotate")) - p["yaw"])
            cs, sn = math.cos(yaw), math.sin(yaw)
            x, y, z = (float(v) for v in c["translate"])
            at0 = [x - (p["at"][0] * cs + p["at"][2] * sn), y - p["at"][1], z - (-p["at"][0] * sn + p["at"][2] * cs)]
            root = None
        ring = _ring({"translate": at0, "rotate": [0.0, yaw, 0.0]}, mem)
        ids, added = [], []
        for i, (p, at, turn) in enumerate(ring):
            take = None
            if i == 0 and root is not None: take = root
            elif i == mine and root is None: take = c
            elif p["type"] != ANCHOR:
                near = sorted((math.dist(x["translate"], at), str(x["id"]), x) for x in adds if base_type(x.get("type"), units) == p["type"] and x.get("set") == c.get("set")
                              and str(x["id"]) not in used and math.dist(x["translate"], at0) <= r)
                if c in [x for _, _, x in near] and p["type"] == base_type(c["type"], units): take = c      # (the piece that asked keeps a place of its own type)
                elif near: take = near[0][2]
            if take is not None:
                used.add(str(take["id"]))
                ids.append(str(take["id"]))
                extra = {k: v for k, v in p["dynamic"].items() if k not in (take.get("dynamic") or {})}
                if extra or (p.get("name") and not take.get("name")):
                    more[str(take["id"])] = {"dynamic": extra, "name": None if take.get("name") else p.get("name")}
                continue
            cid = f"{c['id']}#group{i}"
            x = {"id": cid, "set": c["set"], "op": "add", "type": p["type"], "translate": at}
            if abs(turn) > 1e-6: x["rotate"] = [0.0, round(turn, 4), 0.0]
            if p["dynamic"] or p["type"] != ANCHOR: x.update(dynamic=dict(p["dynamic"]), replace_dynamic=True)
            if p.get("name"): x["name"] = p["name"]
            if c.get("ages"): x["ages"] = c["ages"]
            new.append(x)
            ids.append(cid)
            added.append(p["type"])
        links += [{"id": f"{ids[i]}#glink{k}", "set": c["set"], "op": "link", "hash": "@" + ids[i], "to": "@" + ids[j], "name": n, "type": lt} for k, (i, j, n, lt) in enumerate(g["links"])]
        grown = [x["id"] for x in new[len(new) - len(added):] if x["type"] != ANCHOR]
        for i in ids:
            if i not in grown: follow[i] = grown      # (the group appears by one signal: a wire that makes a placed member appear makes the added ones appear too)
        if warn is not None and "~" not in str(c["id"]):
            said = lambda t: _names().get(t) or "the game's hidden battle manager"      # (a piece with no player's name: the manager is never seen)
            who = " and ".join(dict.fromkeys(said(t) for t in g["owned"]))
            what = ", ".join(said(t) for t in added if t != ANCHOR)
            warn.append(W("info", "unit-group", f"{who} fight as one group with {said(m) if m not in _names() else 'their ' + said(m)}, linked as the game places them"
                          + (f" (added: {what})" if what else "") + ". " + (SEEN_GROUPS.get(m) or "Not yet seen in the game."), change=_base(c["id"]), set=c.get("set")))
    out, wires = [], []
    for x in changes:
        cid = str(x.get("id"))
        if cid in more:
            x = dict(x)
            if more[cid]["dynamic"]: x["dynamic"] = dict(more[cid]["dynamic"], **(x.get("dynamic") or {}))
            if more[cid]["name"]: x["name"] = more[cid]["name"]
        out.append(x)
        then = x.get("then") if x.get("op") == "trigger" else None
        if isinstance(then, dict) and then.get("kind") == "enemy_appear" and follow.get(str(then.get("target", ""))[1:]):
            for k, pid in enumerate(follow[str(then["target"])[1:]]):
                w = copy.deepcopy(x)
                w["id"], w["then"]["target"] = f"{cid}#gpart{k}", "@" + pid
                wires.append(w)
    return out + new + wires + links      # (the added pieces before anything that names them)


def expand(changes, units=None, warn=None):
    """the change list with every unit's parts, links and appear wires added (see the module's text). A new list; the document's own changes are copied,
    never edited. `warn`: a list for the build's warnings (a unit with the wrong number of its own parts; a part of one with no body near)"""
    units = load() if units is None else units
    changes = _groups(changes, units, warn)
    adds =[c for c in changes if c.get("op") == "add" and isinstance(c.get("translate"), list) and len(c["translate"]) == 3]
    bodies = [c for c in adds if str(c.get("type")) in units]
    if not bodies: return changes
    from .build import W
    linked_to = {str(l.get("to")) for c in changes for l in (c.get("links") or [])} | {str(c.get("to")) for c in changes if c.get("op") == "link"}
    refs = _refs(changes)
    bodies = [b for b in bodies if not (b.get("links") or any(c.get("op") == "link" and str(c.get("hash")) == "@" + str(b["id"]) for c in changes))]      # (the document linked its own)
    plan = {}      # body id -> (template parts, count rule or None, the parts it needs of the counted type)
    for b in bodies:
        u = units[str(b["type"])]
        rule = u.get("count")
        if rule:
            n_need = rule["by"][str(key_value(b, rule, changes)).lower()]
            plan[str(b["id"])] = ((rule.get("layouts") or {}).get(str(n_need), {"parts": u["parts"]})["parts"], rule, n_need)
        else:
            plan[str(b["id"])] = (u["parts"], None, None)
    # WHOSE PART: each placed piece of a part type goes to the nearest body (of a unit with that type) within NEAR, never to two
    owner, part_types = {}, {}
    for b in bodies:
        for p in plan[str(b["id"])][0]: part_types.setdefault(p["type"], []).append(b)
    for c in adds:
        bs = part_types.get(c.get("type"))
        if not bs or "@" + str(c["id"]) in linked_to: continue
        if c.get("type") == ANCHOR and not free_anchor(c, refs): continue      # (an anchor made for a camera, a spot, a wire: never taken)
        near = [(math.dist(c["translate"], b["translate"]), str(b["id"])) for b in bs if b is not c and b.get("set") == c.get("set") and math.dist(c["translate"], b["translate"]) <= reach(units[str(b["type"])])]
        if near: owner[str(c["id"])] = min(near)[1]
    parts_of, after, more_dyn, more_rot, more_name = {}, {}, {}, {}, {}
    for b in bodies:
        bid, u = str(b["id"]), units[str(b["type"])]
        parts, rule, n_need = plan[bid]
        yaw = yaw_of(b.get("rotate"))
        new, mine = [], []      # mine: [(part id, part, placed)] in the template's order
        by_type = {}
        for p in parts: by_type.setdefault(p["type"], []).append(p)
        chosen, where = {}, {}      # where: part id -> its place
        for typ in sorted(by_type, key=lambda t: t == ANCHOR):      # (the anchor last: it may stand at the middle of the others)
            ps = by_type[typ]
            near = sorted((math.dist(c["translate"], b["translate"]), str(c["id"]), c) for c in adds if owner.get(str(c["id"])) == bid and c.get("type") == typ)
            if rule and typ == rule["type"] and near and len(near) != n_need and warn is not None and "~" not in bid:
                warn.append(_count_problem(b, u, n_need, [(c, d) for d, _, c in near], changes, W))
            todo = _ring(b, ps) if ps[0]["auto"] else []
            if near and len({(p.get("name"), p["link"]) for p in ps}) > 1:      # (parts with ROLES, each its own Name or link name (Dodongo's four corners, Volvagia's holes Zero..Eight): a placed one
                chosen[typ], left = [], list(range(len(todo or _ring(b, ps))))      # takes the role of the game's place nearest it, and the roles no placed piece took are added at the game's places)
                slots = todo or _ring(b, ps)
                for d, cid, c in near:
                    j = min(left, key=lambda j: math.dist(slots[j][1], c["translate"])) if left else None
                    p = slots[j][0] if j is not None else ps[-1]
                    if j is not None: left.remove(j)
                    chosen[typ].append((cid, p, True))
                    where[cid] = [float(v) for v in c["translate"]]
                    if p.get("name") and not c.get("name"): more_name[cid] = p["name"]
                todo = [slots[j] for j in left] if ps[0]["auto"] else []
            elif near:
                chosen[typ] = [(cid, ps[min(i, len(ps) - 1)], True) for i, (d, cid, c) in enumerate(near)]
                for _, cid, c in near: where[cid] = [float(v) for v in c["translate"]]
                todo = []
            if todo:
                chosen.setdefault(typ, [])
                own = [where[cid] for cid, p, _ in chosen.get(rule["type"], [])] if rule else []
                for p, at, turn in todo:
                    cid = f"{bid}#part{len(new)}"
                    if typ == ANCHOR and rule and rule.get("centre") and own:      # (the game's anchor: at the middle of the hands, at their mean height)
                        at = [round(sum(v[i] for v in own) / len(own), 3) for i in range(3)]
                    c = {"id": cid, "set": b["set"], "op": "add", "type": typ, "translate": at}
                    if abs(turn) > 1e-6: c["rotate"] = [0.0, round(turn, 4), 0.0]
                    if not p["yaw"] and max(abs(v) for v in p["at"]) <= 0.5 and any(float(v) for v in (b.get("rotate") or [])):
                        c["rotate"] = [float(v) for v in b["rotate"]]      # (a part on the body's own spot turns exactly as the body does, tilt and all. Seen 2026-11-13: a Giant Web stood upright left its parts actor lying flat, a ring of floating chunks)
                    if p["dynamic"] or typ != ANCHOR: c.update(dynamic=dict(p["dynamic"]), replace_dynamic=True)
                    if p.get("name"): c["name"] = p["name"]      # (the game's own Name: the body looks the part up by it)
                    if b.get("ages"): c["ages"] = b["ages"]
                    new.append(c)
                    chosen[typ].append((cid, p, False))
                    where[cid] = at
        if rule and rule.get("face") and chosen.get(ANCHOR) and chosen.get(rule["type"]):      # (the game's hands face the anchor)
            to = where[chosen[ANCHOR][0][0]]
            for cid, p, placed in chosen[rule["type"]]:
                turn = [0.0, _face(where[cid], to), 0.0]
                if not placed: next(c for c in new if c["id"] == cid)["rotate"] = turn
                elif "rotate" not in next(c for c in adds if str(c["id"]) == cid): more_rot[cid] = turn      # (a turn the user gave it stays)
        used = {t: 0 for t in chosen}
        for p in parts:      # (the links in the template's order; a level with more placed pieces than the template links them all, after)
            if p["type"] in chosen and used[p["type"]] < len(chosen[p["type"]]):
                mine.append(chosen[p["type"]][used[p["type"]]]); used[p["type"]] += 1
        for t, lst in chosen.items(): mine += lst[used[t]:]
        if not mine: continue
        from . import unitlogic
        new += unitlogic.members(b, u, bid, _ring)      # (the pieces the game wires to this unit: Bongo Bongo's drum; oot/unitlogic.py)
        after[bid], parts_of[bid] = new, mine
        if u.get("dynamic"): more_dyn[bid] = dict(u["dynamic"])
        if rule: more_dyn.setdefault(bid, {})[rule["key"]] = key_value(b, rule, changes)      # (the key the count was read from, always written: a copied placement's own is not left to chance)
        for cid, p, placed in mine:
            if placed and p["dynamic"]: more_dyn[cid] = p["dynamic"]
    if warn is not None:      # (a part of a counted unit that no body takes: it never wakes)
        for b_t, u in units.items():
            rule = u.get("count")
            if not rule: continue
            for c in adds:
                if c.get("type") != rule["type"] or str(c["id"]) in owner or "@" + str(c["id"]) in linked_to or "~" in str(c["id"]): continue
                body, part = names(b_t, rule["type"])
                warn.append(W("warning", "unit-alone", f"No {body} is within {NEAR:g} m of this {part}, so it never rises. Move it within {NEAR:g} m of a {body}, or remove it.",
                              change=_base(c["id"]), set=c.get("set"), fixes=[{"set": c.get("set"), "label": "Remove it", "remove": ["@" + _base(c["id"])], "say": f"Removed the {part}."}]))
    if not parts_of: return changes
    out, links = [], []
    for c in changes:
        cid = str(c.get("id"))
        if cid in more_dyn or cid in more_rot or cid in more_name:      # (the game's keys where the piece says none of its own; a hand's turn toward the anchor; a placed anchor's role Name)
            c = dict(c)
            if cid in more_dyn: c["dynamic"] = dict(more_dyn[cid], **(c.get("dynamic") or {}))
            if cid in more_rot: c["rotate"] = more_rot[cid]
            if cid in more_name: c["name"] = more_name[cid]
        out.append(c)
        out.extend(after.get(cid, []))
        if cid in parts_of:
            links += [{"id": f"{cid}#link{i}", "set": c["set"], "op": "link", "hash": "@" + cid, "to": "@" + pid, "name": p["link"], "type": p["linkType"]} for i, (pid, p, _) in enumerate(parts_of[cid])]
        then = c.get("then") if c.get("op") == "trigger" else None
        if isinstance(then, dict) and then.get("kind") == "enemy_appear" and str(then.get("target", ""))[1:] in parts_of:      # (the unit appears by one signal)
            for i, (pid, p, _) in enumerate(parts_of[str(then["target"])[1:]]):
                if not p["type"].startswith("Enemy_"): continue
                w = copy.deepcopy(c)
                w["id"], w["then"]["target"] = f"{cid}#part{i}", "@" + pid
                out.append(w)
    return out + links      # (the links last: every piece they name is there by then)


def finish(b, lay, made, warn):
    """after the rooms are given: the body's name, and its parts in the body's room. (log lines)"""
    from .build import hexh, W
    units, out = load(), []
    acts = {int(a["Hash"]): a for _, a in lay.actors()}
    ours = {int(v, 16) if isinstance(v, str) else int(v) for v in made.values()}
    for h, a in acts.items():
        t = base_type(a["Gyaml"], units)
        if t is None or h not in ours: continue
        part_types = {p["type"] for p in units[t]["parts"]}
        mine = [acts[int(l["Dst"])] for l in a.get("Links") or [] if int(l["Dst"]) in acts and acts[int(l["Dst"])]["Gyaml"] in part_types]
        if not mine: continue
        if units[t]["name"] and "Name" not in a: a["Name"] = units[t]["name"]
        room = {k: (a.get("Dynamic") or {}).get(k) for k in ROOM_KEYS}
        for x in mine:
            d = x.get("Dynamic")
            if d is None:
                if all(v is None for v in room.values()) or x["Gyaml"] == ANCHOR: continue      # (the game's anchors have no Dynamic at all)
                d = x["Dynamic"] = {}
            for k, v in room.items():
                if v is None: d.pop(k, None)
                else: d[k] = v
        warn.append(W("info", "unit-parts", f"{names(t, t)[0]} has its {len(mine)} linked objects, as every placement of it in the game has. "
                      + SEEN_PARTS.get(t, "Not yet seen in the game."), set=lay.id, hash=h))
        out.append(f"{a['Gyaml']} {hexh(h)}: a unit with {len(mine)} linked objects ({', '.join(sorted({x['Gyaml'] for x in mine}))}); they share its room and its appear wires")
    from . import unitlogic
    out += unitlogic.finish(b, lay, made, warn, units)      # (the game's wires from the unit to the pieces it drives, before oot/brain.py's controllers)
    return out


if __name__ == "__main__":
    import sys
    from .files import Game
    u = write(Game(), only=None if "--all" in sys.argv else (set(load()) or None))
    print(f"{len(u)} units -> {FILE}")
    for t, r in sorted(u.items()):
        print(f"  {t:36} {r['placements']:3} placements  parts: {', '.join(('+' if p['auto'] else '') + p['type'] + ('/' + p['link'] if p['link'] != 'Reference' else '') for p in r['parts'])}" + (f"  name {r['name']}" if r["name"] else ""))

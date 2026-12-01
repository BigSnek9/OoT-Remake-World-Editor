"""PARTNERS: enemies the game places as a pair that know each other (a design decision, 2026-11-28: every boss gets a placeable safe version
that works on its own well enough for a battle). Read from the game's own placements; no per-enemy code.

WHAT THE GAME DOES [files: every layout; tasks/atlas/bosses.md "Partners"]. Six enemy types are placed in pairs whose two pieces LINK EACH OTHER with a
`Reference` link: Dinolfos (12 of 12 placements), Lizalfos (4 of 4), the Lizalfos mini-boss (6 of 6), Stalfos (8 of 9), the always-coming-back Stalfos
(4 of 4), the weak Stalfos (6 of 7); and the black and the white Iron Knuckle link each other (2 + 2). What the link is for [files: the packs' AI]: each
one's AI runs `EnemyCommon.common.SetBattlingAllyFromReferenceLink` (Dinolfos, Lizalfos, Stalfos): `QueryActorGetNearestReferenceLinkDstActor` ->
`OneShotTargetSetFromActor` puts the nearest Reference-linked actor in a target slot as its battling ally; the Lizalfos read that ally for their turn
taking (`Lizalfos_CoopAllyStandbyTime`, `IsSendMessageToAlly`, `CalcPosBehindCoopAlly`, `IsEscapingToAlly`); the Iron Knuckles' AI reads
`QueryActorGetNearestReferenceLinkDstActor` too. With no link the slot is cleared (`OneShotTargetClearSlotInfo`): each fights alone. A pair placed in the
editor had no link, so they never fought as a pair.

The game's own lone form: the one weak Stalfos the game places alone (Forest Temple room 17, `Stalfos_C`) carries
`BattlePresentation_OverriteBattlePresentation: Enemy_Stalfos_Weak_Single` (its pack's `Enemy_Stalfos_Weak_Single` presentation; the pair's default
`Enemy_Stalfos_Weak` derives from it with `IsPostBattlePresentAsBattle` false) [files]. `alone`: the keys every unpaired placement of a type has, the same
value in each, that no paired placement has; written on a piece the build leaves without a partner, unless the piece sets that key itself.

`python -X utf8 -I -m oot.partners` reads every layout once and writes `kit/partners.json`:
  {"<type>": {"partner": "<type>", "link": "Reference", "placements": n, "paired": n, "far": metres, "alone": {key: value}}}
(a type is listed when at least two of its placements link exactly one enemy of one other-or-same type with that link, and every such link is answered
by the partner's link back).

`expand(changes, warn)` (oot/build.py, right after oot/units.py `expand`): every placed piece of such a type that the document does not already link to
a piece of its partner type is paired with the nearest free placed piece of its partner type in the same set (nearest pairs first, each piece in one
pair), within max(units.NEAR, the game's farthest pair of that type: `far`), and both get the Reference link to each other, as the game's own do. A
type that a units.json unit already links to its partner (Koume and Kotake: the Twinrova unit) is left to oot/units.py. Files only: not seen in the game."""
import json
import math
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(HERE, "kit", "partners.json")
ROOM_KEYS = ("DefaultDungeonRoomIndex", "IsDungeonRoomCheckDisable")
_cache = None
# Pairs of ours seen in the game [seen 2026-11-28, tasks/atlas/bosses.md "Seen in the game (lab)": pair_dinolfos, pair_lizalfos, pair_stalfos_weak]:
# both came out and fought Link. Who waits while the other fights was not judged (Link fell in 3 to 7 s).
SEEN_PAIRS = {"Enemy_Dinolfos", "Enemy_Lizalfos", "Enemy_Stalfos_Weak"}


def load():
    global _cache
    if _cache is None:
        try: _cache = json.load(open(FILE, encoding="utf-8"))["partners"]
        except (OSError, ValueError, KeyError): _cache = {}
    return _cache


def _plain(v):
    if isinstance(v, bool) or v is None or isinstance(v, str): return v
    if isinstance(v, float): return round(float(v), 6)
    if isinstance(v, int): return int(v)
    try: return int(v)
    except (TypeError, ValueError): return str(v)


def scan(game):
    """every layout of the game -> the partners table (see the module's text)"""
    from . import byml, level
    from .build import story_key
    places = {}      # type -> [(actor, acts)]
    for a in level.areas(game):
        for s in a["sets"]:
            acts = {}
            for rel in s["files"]:
                _, root, _ = byml.read(game.read(rel)[0])
                for act in root.get("Actors", []): acts[int(act["Hash"])] = act
            for h, act in acts.items():
                t = str(act["Gyaml"])
                if t.startswith("Enemy_") and not t.endswith("_Dictionary"): places.setdefault(t, []).append((act, acts))
    out = {}
    for t, ps in sorted(places.items()):
        partner, link, paired, far, broken, alone_dyns, pair_dyns = None, None, 0, 0.0, False, [], []
        for act, acts in ps:
            ens = [(str(l.get("Name")), acts[int(l["Dst"])]) for l in act.get("Links") or [] if int(l["Dst"]) in acts and int(l["Dst"]) != int(act["Hash"])
                   and str(acts[int(l["Dst"])]["Gyaml"]).startswith("Enemy_")]      # (a link to itself is no partner: three Deku Scrub brothers, one Octorok)
            if not ens:
                alone_dyns.append(dict(act.get("Dynamic") or {})); continue
            if len(ens) != 1: broken = True; break
            name, d = ens[0]
            back = any(int(l["Dst"]) == int(act["Hash"]) and str(l.get("Name")) == name for l in d.get("Links") or [])
            if not back or (partner and (partner, link) != (str(d["Gyaml"]), name)): broken = True; break
            partner, link = str(d["Gyaml"]), name
            paired += 1
            far = max(far, math.dist([float(v) for v in act["Translate"]], [float(v) for v in d["Translate"]]))
            pair_dyns.append(dict(act.get("Dynamic") or {}))
        if broken or paired < 2: continue
        alone = {}
        if alone_dyns:
            for k, v in alone_dyns[0].items():
                if k in ROOM_KEYS or story_key(k, v): continue
                if all(k in d_ and _plain(d_[k]) == _plain(v) for d_ in alone_dyns) and not any(k in d_ for d_ in pair_dyns): alone[k] = _plain(v)
        out[t] = {"partner": partner, "link": link, "placements": len(ps), "paired": paired, "far": round(far, 2), "alone": alone}
    return out


def write(game):
    table = scan(game)
    with open(FILE, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"format": "zelmk-partners", "version": 1, "note": "made by `python -m oot.partners` from the game's own placements: do not edit by hand",
                   "partners": table}, f, indent=1, sort_keys=True)
    return table


# ---------------------------------------------------------------------------------------------------------------- the document
def _type_of(t, table):
    """the table's type a (possibly renamed: `_MkS`, `_Mk<h>`) type is, or None"""
    t = str(t)
    if t in table: return t
    return next((u for u in table if t.startswith(u + "_Mk")), None)


def _names(t):
    from . import units
    return units.names(t, t)[0]


def expand(changes, table=None, warn=None):
    """the change list with each pair's two Reference links added (see the module's text). A new list; the document's own changes are kept as they are,
    except an unpaired piece that takes the game's lone keys (`alone`) where it sets none of its own"""
    table = load() if table is None else table
    if not table: return changes
    adds = [c for c in changes if c.get("op") == "add" and isinstance(c.get("translate"), list) and len(c["translate"]) == 3 and _type_of(c.get("type"), table)]
    if not adds: return changes
    from . import units
    from .build import W
    utable = units.load()
    by_id = {str(c.get("id")): c for c in changes if c.get("op") == "add"}
    has = {}      # piece id -> the types it is linked to by the document (its own links, and link changes)
    for c in changes:
        if c.get("op") == "add":
            for l in c.get("links") or []: has.setdefault(str(c["id"]), set()).add(str((by_id.get(str(l.get("to", ""))[1:]) or {}).get("type")))
        elif c.get("op") == "link":
            src, dst = str(c.get("hash", ""))[1:], str(c.get("to", ""))[1:]
            if src in by_id and dst in by_id:
                has.setdefault(src, set()).add(str(by_id[dst].get("type")))
                has.setdefault(dst, set()).add(str(by_id[src].get("type")))
    def free(c):
        t = _type_of(c["type"], table)
        p = table[t]["partner"]
        if any(_type_of(x, {p: 1}) for x in has.get(str(c["id"]), ())): return False      # (the document gave it its partner)
        u = utable.get(t) or {}
        return not any(part["type"] == p for part in u.get("parts", []))      # (a unit that links its partner itself: oot/units.py)
    cand = [c for c in adds if free(c)]
    pairs = []
    for i, a in enumerate(cand):
        ta = _type_of(a["type"], table)
        for b in cand[i + 1:]:
            tb = _type_of(b["type"], table)
            if a.get("set") != b.get("set") or table[ta]["partner"] != tb or table[tb]["partner"] != ta: continue
            d = math.dist([float(v) for v in a["translate"]], [float(v) for v in b["translate"]])
            if d <= max(units.NEAR, float(table[ta]["far"]), float(table[tb]["far"])): pairs.append((d, str(a["id"]), str(b["id"])))
    used, links, made = set(), [], []
    for d, x, y in sorted(pairs):      # (nearest pairs first; each piece in one pair)
        if x in used or y in used: continue
        used |= {x, y}
        made.append((x, y, d))
    more = {}
    for c in cand:
        cid = str(c["id"])
        if cid in used: continue
        alone = table[_type_of(c["type"], table)].get("alone") or {}
        own = c.get("dynamic") or {}
        if any(k not in own for k in alone): more[cid] = {k: v for k, v in alone.items() if k not in own}
    if not made and not more: return changes
    out = []
    for c in changes:
        cid = str(c.get("id"))
        if cid in more:
            c = dict(c)
            c["dynamic"] = dict(more[cid], **(c.get("dynamic") or {}))
        out.append(c)
    for x, y, d in made:
        a, b = by_id[x], by_id[y]
        for s, t in ((a, b), (b, a)):
            link = table[_type_of(s["type"], table)]["link"]
            links.append({"id": f"{s['id']}#partner", "set": s["set"], "op": "link", "hash": "@" + str(s["id"]), "to": "@" + str(t["id"]), "name": link, "type": link})
        if warn is not None and "~" not in x:
            na, nb = _names(a["type"]), _names(b["type"])
            who = f"The two {na}" if na == nb else f"{na} and {nb}"
            seen = a["type"] == b["type"] and a["type"] in SEEN_PAIRS
            warn.append(W("info", "unit-partner", f"{who} ({d:.1f} m apart) fight as a pair: each is the other's ally, as the game places them. "
                          + ("Seen in the game: both come out and fight; how they take turns was not checked yet." if seen else "Not yet seen in the game."),
                          change=units._base(x), set=a.get("set")))
    return out + links


if __name__ == "__main__":
    from .files import Game
    t = write(Game())
    print(f"{len(t)} pair types -> {FILE}")
    for k, r in sorted(t.items()):
        print(f"  {k:40} partner {r['partner']:32} {r['paired']}/{r['placements']} paired, up to {r['far']} m apart" + (f", alone: {r['alone']}" if r["alone"] else ""))

"""Enemy settings (MAKER.md 24): how an enemy behaves, when it appears, and its stats, written from the game's own data.

Every enemy placed in the editor can take, where the game has the knob for it:
  behaviour  "guard" (stays put until Link comes within a range: the game's own waiting brain) or "patrol" (walks back and forth along a drawn path)
  sight      how far away it notices Link, in metres (a guard's ring)
  hp         how much it takes to defeat it (the game's MaxLife)
  size       how big it is, as a multiple of its normal size (the placement's Scale)
  speed      how fast it moves, as a multiple of its normal speed
  damage     how hard it hits, as a multiple of its normal damage
and when it appears: always (the default), or after a "When" (the card's new Then, `enemy_appear`, oot/logic_general.py).

Where each knob lives (read from the actor's pack, never faked; `facts` finds the files by following the actor's own references):
  size     the placement: `Scale` on the piece (every enemy)
  patrol   the placement: a rail (`Rails` -> the Static layout's `Rails` list), for the enemies whose pack has path-walking AI (the Bubbles,
           the Moblin, the Big Poe: the same shape as the platforms' rails; oot/rail.py `write_rail`)
  hp       Life/LifeParameters/<x>.bgyml `MaxLife` (found through ActorParam.Components.LifeRef -> LifeParam.LifeParameters)
  ai       how it fights: its lists of moves (ActorParam.Components.BSARef -> BSAParam -> SchedulerParam -> the block lists -> the move pickers; oot/enemyai.py)
  damage   GameBalance/AttackParam/<x>.bgyml, every attack's `DamageMultiplier` (ActorParam.GameParameterTableRef -> .Components.gamebalance_AttackParam)
  speed    BSA/MovementParam/<x>.bgyml, every `...Speed` that is not a rotation (ActorParam.GameParameterTableRef -> .Components.MovementParam)
  sight    Component/PerceptionReceiverParam/<x>.bgyml, every mode's `DiscoverHorizontalRange` / `AlertHorizontalRange` (ActorParam.PerceptionReceiverRef)
The game keeps hp, damage, speed and sight per actor, not per placement, so a changed setting is a *variant actor*: a copy of the enemy's pack
under a new name `<Enemy>_Mk<8 hex>` (one per distinct setting; the name is a hash of the numbers) whose ActorParam points at renamed copies of the
files above with the new numbers (the way oot/solid.py makes its solid clones), plus the two RSDB rows the game needs for a new actor. The
placement then names the variant. Nothing of the original pack changes, so the game's own enemies are untouched.

Not seen in the game yet: every setting here is built from the game's data and marked untested until one has been run in the game (PROVEN).

Document changes (the enemy's card writes these):
  {"op": "tune", "set": "<Area>/<Set>", "hash": <enemy hash or "@id">, "values": {"behaviour"?: "guard" | "patrol", "range"?: <m>, "hp"?: <whole number>,
   "size"?: <multiple>, "speed"?: <multiple>, "damage"?: <multiple>}}      one per piece; a key left out is the game's own value
  {"op": "rail", ...} on the enemy (oot/rail.py): the path of a patrol (only enemies with path-walking AI)
  {"op": "trigger", ..., "then": {"kind": "enemy_appear", "target": <enemy>}}: it is created when its When happens (oot/logic_general.py)
`GET /api/enemysettings[?type=Enemy_X]` lists what each enemy supports (ranges, defaults, which are written how)."""
import hashlib
import math
import re

from . import area, byml, npc_pack, rail
from .build import ChangeError, W, hexh, parse_hash, to_byml
from .files import sarc_read, sarc_write

SUFFIX = "_Mk"
STATS = ("hp", "damage", "speed", "sight")
RANGES = {   # (min, max, step) of the multiples; hp and sight come from the enemy's own numbers
    "size": (0.5, 3.0, 0.1), "speed": (0.25, 3.0, 0.05), "damage": (0.25, 4.0, 0.25),
}
HP_CAP = 100
SIGHT_RANGE = (2.0, 100.0)
SIGHT_KEYS = ("DiscoverHorizontalRange", "AlertHorizontalRange")
ALWAYS_PATROL = ("Enemy_Moblin",)   # (the Moblin's brain is its patrol: all 5 of the game's have a rail; a Moblin with none stays on patrol and never fights. The Club Moblin stands guard)
NO_PATH = {"Enemy_Bubble_Red": "A Red Bubble that is given a path never appears in the game (on its own it does), so it can't be put on one. The big Green Bubble walks paths."}      # (a path that was SEEN to break the enemy: the path is switched off for it)
RAILED = ("Enemy_Moblin", "Enemy_Bubble_Green_Big", "Enemy_Skulltula_Gold", "Enemy_Poe_Big")   # (the enemies the game places with a path: read from every layout, 27 placements)
APPEAR_SEEN = ("Enemy_Skulltula", "Enemy_Stalfos", "Enemy_Wolfos", "Enemy_Gibdo", "Enemy_Dekubaba", "Enemy_Bubble_Red", "Enemy_Keese")      # (seen made to appear by a zone or a wire in the game, test batches 34-45; the Keese from batch 41's frames, e393bad)
PROVEN = {("*", "hp"): "game", ("*", "near"): "game"}   # (type or "*", setting) -> "game" once seen working; absent = untested. HP: seen in the game (2026-11-13)
OFF = {"size": "Making an enemy bigger or smaller did nothing in the game (the game never scales an enemy), so it is switched off.",
       "speed": "Changing how fast an enemy moves did nothing in the game (tried on a Wolfos), so it is switched off."}

WORDS = {
    "behaviour": ("What it does", "Stands guard until Link gets close, or walks back and forth along a path you draw."),
    "sight": ("How far it notices you", "How close Link can get before the enemy goes for him."),
    "appears": ("When it appears", "There from the start, only after something happens (a switch, a torch, enemies defeated, a chest opened), or when Link comes near."),
    "near": ("How close Link gets", "The enemy appears when Link gets this close to where it stands."),
    "hp": ("Health", "How much damage it takes to defeat it."),
    "size": ("Size", "How big it is. 1 is its normal size."),
    "speed": ("Speed", "How fast it moves. 1 is its normal speed."),
    "damage": ("Damage", "How hard it hits. 1 is its normal damage."),
    "drops": ("Drops", "What it leaves when it is defeated."),
}
HOW = {
    "size": "Written on the object itself.",
    "behaviour": "Written as a path on the object itself (patrol), or nothing (guard: the game's own waiting).",
    "hp": "Made as its own copy of the enemy with the new number.",
    "damage": "Made as its own copy of the enemy with the new number.",
    "speed": "Made as its own copy of the enemy with the new number.",
    "sight": "Made as its own copy of the enemy with the new number.",
    "appears": "Made with the When ... then ... card (a generated module).",
    "drops": "The item is set on the enemy itself (Drop__DropActor), as the game's own enemies do.",
    "near": "Made as an invisible zone around the enemy and a generated module that creates it when Link is inside (the game's own way of doing it).",
}
WHY_NOT = {
    "hp": "The game doesn't keep a health number for this enemy where the editor can reach it.",
    "damage": "The game doesn't keep an attack-power number for this enemy where the editor can reach it.",
    "speed": "The game doesn't keep a walking-speed table for this enemy where the editor can reach it.",
    "speedunused": "This enemy doesn't read the walking and running speeds the editor can change, so changing them would do nothing.",
    "sight": "This enemy uses the game's standard senses, which the editor can't change.",
    "patrol": "This enemy doesn't walk paths in the game.",
    "guard": "This enemy always walks a path in the game and fights from it, so it can't stand still. Use the Club Moblin for one that stays put.",
}

_facts = {}
_packs = {}


# ---------------------------------------------------------------------------------------------------------------- reading the pack
def _files(game, t):
    """{path: bytes} of Pack/Actor/<t>.pack.zs, or None"""
    if t not in _packs:
        try:
            _packs[t] = dict(sarc_read(game.read("Pack/Actor/%s.pack.zs" % t)[0]))
        except (OSError, KeyError):
            _packs[t] = None
        if len(_packs) > 24:   # (a pack is a few MB decompressed)
            for k in list(_packs)[:8]: _packs.pop(k, None)
    return _packs[t]


def _bg(path):
    """a gyml reference ('Work/Life/X.gyml', '?Life/X.bgyml') as a path inside the pack ('Life/X.bgyml')"""
    p = str(path or "").lstrip("?")
    if p.startswith("Work/"): p = p[5:]
    if p.endswith(".gyml"): p = p[:-5] + ".bgyml"
    return p


def _read(files, path):
    """(root, version, big endian) of a pack file, or None"""
    p = _bg(path)
    if not p or p not in files: return None
    v, root, be = byml.read(files[p])
    return root, v, be


def _components(files, t):
    """the actor's Components (its own, over its parent's when the parent is in the pack)"""
    r = _read(files, "Actor/%s.engine__actor__ActorParam.bgyml" % t)
    if r is None: return None, None
    root = r[0]
    comps = dict(root.get("Components") or {})
    parent = _read(files, root.get("$parent")) if root.get("$parent") else None
    if parent:
        for k, v in (parent[0].get("Components") or {}).items(): comps.setdefault(k, v)
    return comps, root


def _life(files, comps):
    r = _read(files, comps.get("LifeRef"))
    if r is None or "LifeParameters" not in r[0]: return None
    lp = _read(files, r[0]["LifeParameters"])
    if lp is None or not isinstance(lp[0].get("MaxLife"), (int, float)) or isinstance(lp[0].get("MaxLife"), bool): return None
    return {"ref": "LifeRef", "param": _bg(comps["LifeRef"]), "path": _bg(r[0]["LifeParameters"]), "default": int(lp[0]["MaxLife"])}


def _table(files, comps):
    r = _read(files, comps.get("GameParameterTableRef"))
    return (r[0], _bg(comps["GameParameterTableRef"])) if r is not None else (None, None)


def _attack(files, gpt):
    ref = ((gpt or {}).get("Components") or {}).get("gamebalance_AttackParam")
    r = _read(files, ref) if ref else None
    if r is None or not (r[0].get("AttackParams") or []): return None
    return {"path": _bg(ref), "n": len(r[0]["AttackParams"])}


def _speeds(files, gpt):
    ref = ((gpt or {}).get("Components") or {}).get("MovementParam")
    r = _read(files, ref) if ref else None
    if r is None: return None
    keys = [k for k, v in r[0].items() if k.endswith("Speed") and "Rotate" not in k and isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0]
    if not keys: return None
    me = _bg(ref)
    # does any of the enemy's own AI read the walk / run speeds by name? (the Wolfos' Walk action does: `game__bsa__MovementParam` WalkSpeed / RunSpeed; the Lizalfos' and the red Tektite's don't)
    read = sum(1 for n, d in files.items() if n != me and n.startswith(("AI/", "BSA/")) and (b"WalkSpeed" in d or b"RunSpeed" in d))
    # speeds the enemy keeps in its own parameter table (the Wolfos' BackStepSpeed ...): a copy does not touch them
    own = []
    for n, d in files.items():
        if n.startswith("GameParameter/") and n.split("/")[1].endswith("Param") and n.split("/")[1] not in ("EnemyCommonParam", "NaviAttentionParam") and n.endswith(".bgyml"):
            try:
                for k, v in byml.read(d)[1].items():
                    if "Speed" in k and "Rotate" not in k and "Angular" not in k and isinstance(v, (int, float)) and not isinstance(v, bool) and v and k not in own: own.append(k)
            except Exception:
                pass
    return {"path": me, "keys": keys, "walk": max([abs(r[0][k]) for k in keys] or [0]), "read": read, "own": own[:6]}


def _sight(files, comps):
    ref = comps.get("PerceptionReceiverRef")
    r = _read(files, ref) if ref else None
    if r is None: return None
    modes = r[0].get("CustomSightParam") or {}
    best = 0.0
    for m in modes.values():
        if isinstance(m, dict):
            for k in SIGHT_KEYS:
                if isinstance(m.get(k), (int, float)) and m[k] > best: best = float(m[k])
    return {"path": _bg(ref), "default": round(best, 2)} if best > 0 else None


def facts(game, t):
    """what the enemy `t` has: {"life"?, "attack"?, "speed"?, "sight"?, "table"?: the GameParameterTable path, "patrol": bool, "pack": bool}"""
    if t in _facts: return _facts[t]
    files = _files(game, t)
    out = {"pack": files is not None, "patrol": False}
    if files is not None:
        comps, _ = _components(files, t)
        if comps:
            out["life"] = _life(files, comps)
            gpt, gpath = _table(files, comps)
            out["table"] = gpath
            out["attack"] = _attack(files, gpt)
            out["speed"] = _speeds(files, gpt)
            out["sight"] = _sight(files, comps)
        out["patrol"] = any(re.search(r"rail|patrol", n, re.I) and n.endswith(".ainb") for n in files)
    _facts[t] = out
    return out


def is_enemy(t):
    return isinstance(t, str) and t.startswith("Enemy_")


# ---------------------------------------------------------------------------------------------------------------- what an enemy supports
def settings(game, t):
    """What the enemy `t` supports, in the shape the editor's card reads (MAKER 24; also served as `types[<type>]` by GET /api/pieceinfo, on the
    kit pieces, and by GET /api/enemysettings?type=). **The same set of settings for every enemy** (MAKER 29: the card looks the same whichever enemy is picked); a setting this
    enemy can't have stays in the list with `available: false` and a plain `why`, so the card shows it disabled instead of missing. Per-enemy differences live in `options` only.
      {"type", "settings": {"behaviour": {"default": "guard" | "patrol", "guard": {"available", "why"?, "proven", "range": SLIDER}, "patrol": {"available", "why"?, "proven"}},
                            "appears": {"available": true, "proven", "choices": ["always", "when", "near"], "near": SLIDER},
                            "stats": {"hp", "size", "speed", "damage": SLIDER}, "drops": {"available": true, "proven", "key"}},
       "options": [], "unsupported": {setting: the plain reason it isn't there (kept for older readers)}, "note"}
    SLIDER = {available, why?, min, max, step, default, unit?, label, hint, how, proven}. An unavailable slider keeps the generic range so it can be drawn. `proven` is "game" only
    after the setting has been seen working in the game, else "no"."""
    from . import recolour, spawn
    f = facts(game, t)
    no = {}

    def pv(sid): return PROVEN.get((t, sid)) or PROVEN.get(("*", sid)) or "no"

    def slider(sid, lo, hi, step, default, unit=None, why=None):
        label, hint = WORDS[sid]
        d = {"available": why is None, "min": lo, "max": hi, "step": step, "default": default, "label": label, "hint": hint, "how": HOW[sid], "proven": pv(sid)}
        if unit: d["unit"] = unit
        if why: d["why"] = why
        return d

    always_patrol = t in ALWAYS_PATROL
    if f.get("sight"):
        d = f["sight"]["default"]
        rng = slider("sight", SIGHT_RANGE[0], max(SIGHT_RANGE[1], math.ceil(d * 2)), 1.0, d, "m", WHY_NOT["guard"] if always_patrol else None)
    else:
        rng = slider("sight", SIGHT_RANGE[0], SIGHT_RANGE[1], 1.0, 30.0, "m", WHY_NOT["guard"] if always_patrol else WHY_NOT["sight"])
    if rng.get("why"): no["range"] = rng["why"]
    guard = {"available": not always_patrol, "proven": pv("behaviour"), "range": rng}
    if always_patrol:
        guard["why"] = WHY_NOT["guard"]
        no["guard"] = WHY_NOT["guard"]
    broken = (base_of(t) or t) in NO_PATH
    patrol = {"available": bool(f["patrol"]) and not broken, "proven": pv("behaviour"), "seenInGame": t in RAILED}
    if broken and f["patrol"]:
        patrol["why"] = why_no_patrol(t)
        no["patrol"] = patrol["why"]
    elif f["patrol"] and t not in RAILED:
        patrol["note"] = "The game never gives this enemy a path. It has the walking-a-path behaviour in its files, but nobody has seen it walk one."
    if not f["patrol"]:
        patrol["why"] = WHY_NOT["patrol"]
        no["patrol"] = WHY_NOT["patrol"]
    beh = {"default": "patrol" if always_patrol else "guard", "guard": guard, "patrol": patrol, "label": WORDS["behaviour"][0], "hint": WORDS["behaviour"][1], "how": HOW["behaviour"]}
    stats = {}
    if f.get("life"):
        d = f["life"]["default"]
        stats["hp"] = slider("hp", 1, max(HP_CAP, d * 4), 1, d)
    else:
        no["hp"] = WHY_NOT["hp"]
        stats["hp"] = slider("hp", 1, HP_CAP, 1, 1, why=WHY_NOT["hp"])
    for sid in ("size", "speed"):       # (MAKER 34: both did nothing in the game: kept in the list, switched off with the reason)
        no[sid] = OFF[sid]
        stats[sid] = slider(sid, RANGES[sid][0], RANGES[sid][1], RANGES[sid][2], 1.0, "x", OFF[sid])
    for sid, key in (("damage", "attack"),):
        if f.get(key):
            stats[sid] = slider(sid, RANGES[sid][0], RANGES[sid][1], RANGES[sid][2], 1.0, "x")
        else:
            no[sid] = WHY_NOT[sid]
            stats[sid] = slider(sid, RANGES[sid][0], RANGES[sid][1], RANGES[sid][2], 1.0, "x", WHY_NOT[sid])
    return {"type": t,
            "settings": {"behaviour": beh,
                         "appears": {"available": True, "proven": "no", "seenAppearing": t in APPEAR_SEEN or (base_of(t) or t) in APPEAR_SEEN, "label": WORDS["appears"][0], "hint": WORDS["appears"][1], "how": HOW["appears"], "then": "enemy_appear",
                                     "choices": ["always", "when", "near"],
                                     "near": slider("near", area.NEAR["min"], area.NEAR["max"], area.NEAR["step"], area.NEAR["default"], "m"),
                                     "circle": spawn.circle(slider("near", area.NEAR["min"], area.NEAR["max"], area.NEAR["step"], area.NEAR["default"], "m")),      # (the circle the editor draws round the enemy)
                                     },      # (no Entry / appear-animation choice any more, MAKER 36 rule 2: the game shows its own flame or entry either way; the build still sets the enemy's own entry keys, and an older document's `tune appear` is still read)
                         "stats": stats,
                         "colour": recolour.settings(game, t),
                         "drops": {"available": True, "proven": "no", "label": WORDS["drops"][0], "hint": WORDS["drops"][1], "how": HOW["drops"], "key": "Drop__DropActor"}},
            "options": [], "unsupported": no, "sections": card_sections(patrol),
            "note": "These settings are built from the game's own data but have not been tried in the game yet."}


def card_sections(patrol):
    """the enemy card in three sections (MAKER 36 rule 3, Carbon): Appears (always there / within X m, a round ring / from a wire, set automatically), Combat and memory (HP, When Link comes back, Drops),
    Path (only on an enemy the game puts on rails: `available` is the patrol setting's)"""
    return [{"id": "appears", "label": "Appears", "keys": ["appears"],
             "choices": [{"value": "always", "label": "Always there"}, {"value": "near", "label": "Within X m", "ring": "round"},
                         {"value": "wire", "label": "From a wire", "auto": True, "hint": "Picked by itself when a wire is dragged into the enemy's Appear slot."}]},
            {"id": "combat", "label": "Combat and memory", "keys": ["stats.hp", "remember", "drops"]},
            {"id": "path", "label": "Path", "keys": ["behaviour.patrol"], "available": bool(patrol.get("available")), "railOnly": True,
             **({"why": patrol["why"]} if patrol.get("why") else {})}]


# ---------------------------------------------------------------------------------------------------------------- variant actors
def variant_name(base, key):
    """the actor name for `base` with the stat numbers `key` ({stat: value}), a hash of the numbers"""
    h = hashlib.blake2b(repr(sorted(key.items())).encode(), digest_size=4).hexdigest()
    return base + SUFFIX + h


def base_of(t):
    m = re.fullmatch(r"(.+)_Mk[0-9a-f]{8}", str(t))
    return m.group(1) if m else None


def _stem(path):
    """('Life/LifeParameters', 'game__life__LifeParameters.bgyml') of a pack path: the folder and what follows the name"""
    d, _, f = path.rpartition("/")
    return d, f.split(".", 1)[1]


def _renamed(path, new):
    d, ext = _stem(path)
    return "%s/%s.%s" % (d, new, ext)


def _gyml(path):
    return "Work/" + path[:-len(".bgyml")] + ".gyml"


def _scale(root, keys, f, lo=None):
    for k in keys:
        if isinstance(root.get(k), (int, float)) and not isinstance(root.get(k), bool): root[k] = to_byml(root[k] * f, root[k])


def variant_pack(game, base, new, key):
    """-> {path: bytes} of the variant's pack: the base's pack with the actor param renamed and pointing at renamed, edited copies"""
    files = dict(_files(game, base))
    fa = facts(game, base) if set(key) - {"price"} else {}      # (a shop item is not an enemy: only its price file is copied)
    ap_old = "Actor/%s.engine__actor__ActorParam.bgyml" % base
    ap_new = "Actor/%s.engine__actor__ActorParam.bgyml" % new
    v, ap, be = byml.read(files.pop(ap_old))
    comps = ap.setdefault("Components", {})
    base_comps, _ = _components(dict(_files(game, base)), base)
    for k, val in (base_comps or {}).items(): comps.setdefault(k, val)   # (what a parent in the pack gave)

    def put(path, root, ver=7, bigend=False):
        files[path] = byml.write(root, ver, bigend)

    def edit_copy(path):
        r = _read(files, path)
        return r

    if "price" in key:      # (a shop shelf with a price of its own: the kind's table and price file copied under the new name, oot/shops.py)
        tref = comps.get("GameParameterTableRef")
        got = edit_copy(tref) if tref else None
        if got is None: raise ChangeError("price: the item's parameter table is not in its own files")
        gpt, gv, gbe = got
        t2, steps = gpt, 0
        price = None
        while t2 is not None and steps < 8:      # (the price file: the table's own, else its parent table's)
            steps += 1
            ref = (t2.get("Components") or {}).get("PriceParam")
            if ref:
                price = (_bg(ref), edit_copy(ref))
                break
            up = edit_copy(t2["$parent"]) if t2.get("$parent") else None
            t2 = up[0] if up else None
        if price is None or price[1] is None: raise ChangeError("price: the item has no price file of its own")
        ppath, (pr, pv, pbe) = price
        pr["BuyingPrice"] = to_byml(int(key["price"]), pr.get("BuyingPrice"))
        pnew = _renamed(ppath, new)
        put(pnew, pr, pv, pbe)
        gpt.setdefault("Components", {})["PriceParam"] = "?" + pnew
        gnew = _renamed(_bg(tref), new)
        put(gnew, gpt, gv, gbe)
        comps["GameParameterTableRef"] = "?" + gnew
    if "hp" in key:
        info = fa["life"]
        lp, lv, lbe = edit_copy(info["path"])
        lp["MaxLife"] = to_byml(int(key["hp"]), lp["MaxLife"])
        lnew = _renamed(info["path"], new)
        put(lnew, lp, lv, lbe)
        pr, pv, pbe = edit_copy(info["param"])
        pr["LifeParameters"] = _gyml(lnew)
        pnew = _renamed(info["param"], new)
        put(pnew, pr, pv, pbe)
        comps["LifeRef"] = "?" + pnew
    if "damage" in key or "speed" in key:
        gpt, gv, gbe = edit_copy(fa["table"])
        gc = gpt.setdefault("Components", {})
        if "damage" in key:
            info = fa["attack"]
            at, av, abe = edit_copy(info["path"])
            for a in at["AttackParams"]:
                if isinstance(a.get("DamageMultiplier"), (int, float)): a["DamageMultiplier"] = to_byml(a["DamageMultiplier"] * key["damage"], a["DamageMultiplier"])
            anew = _renamed(info["path"], new)
            put(anew, at, av, abe)
            gc["gamebalance_AttackParam"] = "?" + anew
        if "speed" in key:
            info = fa["speed"]
            mv, mvv, mbe = edit_copy(info["path"])
            _scale(mv, info["keys"], key["speed"])
            mnew = _renamed(info["path"], new)
            put(mnew, mv, mvv, mbe)
            gc["MovementParam"] = "?" + mnew
        gnew = _renamed(fa["table"], new)
        put(gnew, gpt, gv, gbe)
        comps["GameParameterTableRef"] = "?" + gnew
    if "sight" in key:
        info = fa["sight"]
        pr, pv, pbe = edit_copy(info["path"])
        f = key["sight"] / info["default"]
        for m in (pr.get("CustomSightParam") or {}).values():
            if isinstance(m, dict): _scale(m, SIGHT_KEYS, f)
        snew = _renamed(info["path"], new)
        put(snew, pr, pv, pbe)
        comps["PerceptionReceiverRef"] = "?" + snew
    if "ai" in key:      # (ticket AI-1: the fight's own data, edited: oot/enemyai.py copies the files on the way to the lists of moves and points BSARef at them)
        from . import enemyai
        try: enemyai.apply(files, comps, base, new, key["ai"])
        except ValueError as e: raise ChangeError("ai: " + str(e))
    if "report" in key:      # (a Logic wire listens to this enemy: its hit reaction sets saved flags, oot/enemyreport.py. After "ai": it builds on the copy's own fight files)
        from . import enemyreport
        try: enemyreport.edit(files, comps, base, new, key["report"], game)
        except ValueError as e: raise ChangeError("report: " + str(e))
    if "young" in key:       # (young Dark Link: the young hero's body, physics, animations and weapons, his reach x0.70: oot/youngdark.py. Last of the edits: it
        #   follows the copy's own files the edits above made)
        from . import youngdark
        try: youngdark.edit(files, comps, game, new)
        except (ValueError, KeyError) as e: raise ChangeError("young: " + str(e))
    if "colour" in key:      # (MAKER 35: the model is a copy with the colour parameters patched: oot/recolour.py; its ModelInfo names the copy)
        ref = comps.get("ModelInfoRef")
        got = edit_copy(ref) if ref else None
        if got is None: raise ChangeError("colour: the model's ModelInfo is not in the enemy's own files")
        mi, miv, mibe = got
        mi["ModelProjectName"] = new      # (the file stem the engine loads the model by. FmdbName, the name of the model INSIDE the file, stays the original: the copy still holds the original's model, and
        #   a lookup of the new name inside it finds nothing: the crash at area load, test batch 16, write to guest 0x8, right after the variant model is taken)
        mnew = _renamed(_bg(ref), new)
        put(mnew, mi, miv, mibe)
        comps["ModelInfoRef"] = "?" + mnew
    files[ap_new] = byml.write(ap, v, be)
    return files


def files(game, variants, wanted=None):
    """every file the variant actors need: [{path, data, dict_id, original_size}]. `variants`: {new name: (base, key)}. The two RSDB tables come
    with the variants' rows added to `wanted`'s copy when the build already wrote one (the solid clones' rows are kept)."""
    out, pairs, made = [], [], {}
    young = sorted(new for new, (base, key) in variants.items() if key.get("young"))
    if young:       # (young Dark Link's model, its skeleton file, his weapons and their rows: once for every young one, oot/youngdark.py)
        from . import youngdark
        like = youngdark.size_like()      # (each new file sized as the game file it is made from: the model's +1 KB row left it unloadable)
        for path, data, did, _notes in youngdark.model_files(game):
            out.append({"path": path, "data": data, "dict_id": did, "original_size": None, "like": like[path[:-3]]})
        for path, data, did in youngdark.weapon_files(game):
            out.append({"path": path, "data": data, "dict_id": did, "original_size": None, "like": like[path[:-3]]})
        # (each young one's own voice: his own sound user in the one SLink2 table and his own bank of young Link's takes through the dark
        #  voices' processing, oot/slink.py; the shared table and bank list are passed from one young one to the next, so none is dropped)
        from . import slink
        sl = bl = None
        for new in young:
            for path, data, did in slink.young_voice(game, new, slink=sl, barslist=bl):
                if path == slink.SLINK: sl = data
                elif path == slink.BARSLIST: bl = data
                else: out.append({"path": path, "data": data, "dict_id": did, "original_size": None, "like": slink.size_like(new)[path[:-3]]})
        for path, data in ((slink.SLINK, sl), (slink.BARSLIST, bl)):
            raw, did = game.read(path)
            out.append({"path": path, "data": data, "dict_id": did, "original_size": len(raw)})
        ai_rows, gai_rows = npc_pack.read_table(game, "ActorInfo")[0], npc_pack.read_table(game, "GameActorInfo")[0]
        for new in young:
            for name, (ai, gai, base) in youngdark.rows(game, new, ai_rows, gai_rows).items():
                if name not in made: made[name] = (ai, gai)
                if name != new and (name, base) not in pairs: pairs.append((name, base))
    for new, (base, key) in sorted(variants.items()):
        raw, did = game.read("Pack/Actor/%s.pack.zs" % base)
        out.append({"path": "Pack/Actor/%s.pack.zs" % new, "data": sarc_write(variant_pack(game, base, new, key)), "dict_id": did, "original_size": None})
        if "colour" in key:
            from . import recolour
            path, data, mdid = recolour.model_file(game, base, key["colour"], new)
            out.append({"path": path, "data": data, "dict_id": mdid, "original_size": None})
            for cpath, craw, cdid in recolour.companions(game, base, new):
                out.append({"path": cpath, "data": craw, "dict_id": cdid, "original_size": None})
        pairs.append((new, base))
    return out + row_files(game, pairs, wanted, {new: new for new, (base, key) in variants.items() if "colour" in key}, made)


def row_files(game, pairs, wanted=None, models=None, made=None):
    """the two RSDB tables with a row for each new actor `pairs` [(new name, base name)] (copied from the base's row, or the rows `made` gives:
    {new: (ActorInfo row, GameActorInfo row or None)}), merged into `wanted`'s copy when the build already wrote one (the solid clones', the enemy
    variants'): [{path, data, dict_id, original_size, rows}]"""
    out, ai_new, gai_new = [], [], []
    ai_rows, ai_info = npc_pack.read_table(game, "ActorInfo")
    gai_rows, gai_info = npc_pack.read_table(game, "GameActorInfo")
    for new, base in pairs:
        ai, gai = (made or {}).get(new, (None, None))
        ai_new.append(ai if ai is not None else npc_pack.actor_info_row(game, base, new, ai_rows, (models or {}).get(new)))
        gai_new.append(gai if gai is not None else npc_pack.game_actor_info_row(game, base, new, gai_rows))
    for rows, info, new in ((ai_rows, ai_info, ai_new), (gai_rows, gai_info, gai_new)):
        have = (wanted or {}).get(info["path"])
        if have is not None:   # (rows the solid clones added come first)
            ver, cur, be = byml.read(have[0])
            data = byml.write(npc_pack.insert_rows(cur, new), ver, be)
            out.append({"path": info["path"], "data": data, "dict_id": have[1], "original_size": have[2], "rows": [r["__RowId"] for r in new]})
        else:
            data = byml.write(npc_pack.insert_rows(rows, new), info["version"], info["bigEndian"])
            out.append({"path": info["path"], "data": data, "dict_id": info["dictId"], "original_size": info["size"], "rows": [r["__RowId"] for r in new]})
    from . import tags   # (the Tag table: every clone keeps the base's tags, oot/tags.py)
    return out + tags.files(game, pairs, wanted)


# ---------------------------------------------------------------------------------------------------------------- the change
def _number(c, k, lo, hi, whole=False):
    v = c.get(k)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ChangeError(f"tune: {k} must be a number")
    if whole and v != int(v): raise ChangeError(f"tune: {k} must be a whole number")
    if not lo <= v <= hi: raise ChangeError(f"tune: {k} must be {lo:g} to {hi:g}")
    return int(v) if whole else float(v)


def apply(b, lay, c, cid, made, warn, touched):
    """one `tune` change on layout `lay` (Builder `b`): {"op": "tune", "set", "hash", "values": {...}}; the log line.
    values: behaviour "guard" | "patrol" (a patrol's path is the piece's `rail` change), range (metres: how far it notices Link), hp (whole number),
    size / speed / damage (multiples of normal); a key left out is the game's own. One `tune` change per piece."""
    h = parse_hash(c.get("hash"), made) if "hash" in c else None
    if h is None: raise ChangeError("tune: no 'hash' (the object)")
    w, a = lay.find(h)
    if a is None: raise ChangeError(f"tune: no object {hexh(h)} in {lay.id}")
    t = str(a["Gyaml"])
    vals = c.get("values")
    if not isinstance(vals, dict): raise ChangeError("tune: 'values' must be an object")
    done = b.__dict__.setdefault("enemy_done", {})
    if (lay.id, h) in done: raise ChangeError(f"tune: this object already has settings (change {done[(lay.id, h)]})")
    done[(lay.id, h)] = cid
    off = [k for k in ("size", "speed") if k in vals]
    if off:       # (an older document: left out, said once)
        vals = {k: v for k, v in vals.items() if k not in off}
        warn.append(W("info", "setting-off", OFF[off[0]], change=cid, set=lay.id, hash=h))
    if "colour" in vals:
        from . import recolour
        if not recolour.ENABLED:       # (it crashes the game for now: the value is left out and said once)
            vals = {k: v for k, v in vals.items() if k != "colour"}
            warn.append(W("warning", "setting-off", recolour.WHY_OFF, change=cid, set=lay.id, hash=h))
    if vals.get("appear") not in (None, "animation", "plain"): raise ChangeError("tune: appear is animation or plain")
    if "appear" in vals: b.__dict__.setdefault("piece_state", {}).setdefault((lay.id, h), {})["appear"] = vals["appear"]
    unknown = [k for k in vals if k not in ("behaviour", "range", "hp", "size", "speed", "damage", "options", "near", "appear", "colour", "floor", "price", "ai")]
    if unknown: raise ChangeError(f"tune: unknown setting {unknown[0]}")
    opts, head, young = vals.get("options"), [], None
    ai = vals.get("ai")      # (how it fights: the edits of oot/enemyai.py, given here or as the answer of one of the piece's options)
    if opts:   # (the game version the options stand for comes first: the stats below are those of that actor)
        if not isinstance(opts, dict): raise ChangeError("tune: options must be an object")
        from . import options
        r = options.apply_options(b, lay, a, h, opts, cid, warn, W)
        if r is None: return "tune: options refused"
        head.append(r[0])
        t = r[1]
        touched.setdefault(h, "set")
        if ai is None: ai = getattr(b, "piece_state", {}).get((lay.id, h), {}).get("ai")      # (an answer that changes the fight: its `maker`, oot/options.py)
        young = getattr(b, "piece_state", {}).get((lay.id, h), {}).get("young")      # (Dark Link's "Age: Young" answer, oot/youngdark.py)
        if "price" in vals and not [k for k in vals if k not in ("options", "price")]: pass      # (a shelf's goods and its price: the price below)
        elif ai is None and not young and not [k for k in vals if k != "options"]:
            warn.append(W("info", "option-untested", "These options are built from the game's own actors but have not been seen working in the game yet.", change=cid, set=lay.id, hash=h))
            return f"{t} {hexh(h)}: " + "; ".join(head)
    if "price" in vals:      # (a shop shelf with a price of its own, 2026-11-15. oot/shops.py)
        from . import shops
        row = shops.goods().get(t)
        if row is None or [k for k in vals if k not in ("options", "price")]:
            warn.append(W("error", "enemy-setting", "Only a shop's shelf item has a price.", change=cid, set=lay.id, hash=h, setting="price"))
            return "tune: price refused"
        v = int(_number(vals, "price", 0, shops.PRICE_MAX, whole=True))
        log = list(head) + [f"price {v}"]
        if row.get("price") is None or v != int(row["price"]):
            new = variant_name(t, {"price": v})
            a["Gyaml"] = new
            b.__dict__.setdefault("variants", {})[new] = (t, {"price": v})
            log.append(f"as its own copy {new}")
            warn.append(W("info", "price-untested", shops.PRICE_NOTE, change=cid, set=lay.id, hash=h))
        touched.setdefault(h, "set")
        return f"{t} {hexh(h)}: " + ", ".join(log)
    if not is_enemy(t):
        warn.append(W("error", "enemy-setting", f"A {t} has no settings yet.", change=cid, set=lay.id, hash=h))
        return f"tune: {t} refused"
    spec = settings(b.game, t)
    st = spec["settings"]
    stats = st["stats"]
    log, key = list(head), {}

    def refuse(k):
        warn.append(W("error", "enemy-setting", f"{spec['unsupported'].get(k) or 'This enemy has no such setting.'}", change=cid, set=lay.id, hash=h, setting=k))
        return f"tune: {k} refused"

    if "size" in vals:
        v = _number(vals, "size", stats["size"]["min"], stats["size"]["max"])
        if v == 1.0: a.pop("Scale", None)
        else: a["Scale"] = [v, v, v]
        log.append(f"size x{v:g}")
    for k, src in (("hp", "hp"), ("damage", "damage"), ("speed", "speed"), ("range", "sight")):
        if k not in vals: continue
        d = stats.get(k) if k != "range" else st["behaviour"]["guard"]["range"]
        if d is None or not d.get("available", True): return refuse(k)
        v = _number(vals, k, d["min"], d["max"], whole=(k == "hp"))
        if v != d["default"]: key[src] = v
        log.append(f"{k} {v:g}")
    beh = vals.get("behaviour")
    if beh not in (None, "guard", "patrol"): raise ChangeError("tune: behaviour must be guard or patrol")
    if beh == "patrol":
        if not st["behaviour"]["patrol"]["available"]:
            warn.append(W("error", "enemy-setting", why_no_patrol(t), change=cid, set=lay.id, hash=h, setting="patrol"))
            return "tune: patrol refused"
        if not a.get("Rails") and (lay.id, "rail", h) not in b.appears:     # (the path's own change may come later in the list: the builder asks again at the end, `no_path_left`)
            b.__dict__.setdefault("patrol_wanted", []).append((lay.id, h, cid))
        log.append("walks its path")
    elif beh == "guard":
        if not st["behaviour"]["guard"]["available"]:
            warn.append(W("error", "enemy-setting", WHY_NOT["guard"], change=cid, set=lay.id, hash=h, setting="guard"))
            return "tune: guard refused"
        log.append("stands guard")
    if "colour" in vals:
        from . import recolour
        try:
            key["colour"] = recolour.colours(b.game, t, vals["colour"])
        except ValueError as e:
            warn.append(W("error", "enemy-setting", str(e), change=cid, set=lay.id, hash=h, setting="colour"))
            return "tune: colour refused"
        log.append("colour " + ", ".join(sorted(vals["colour"])))
        warn.append(W("info", "colour-untested", "A recoloured enemy is a copy of the enemy with a copy of its model: built from the game's own files, not tried in the game yet.", change=cid, set=lay.id, hash=h))
    if ai is not None:      # (ticket AI-1: its lists of moves, edited in its own copy; checked here against the enemy's own lists so a wrong move is said, not built)
        from . import enemyai
        try:
            fl = _files(b.game, t)
            key["ai"], n = enemyai.check(fl, _components(fl, t)[0] or {}, ai)
        except ValueError as e:
            warn.append(W("error", "enemy-setting", str(e), change=cid, set=lay.id, hash=h, setting="ai"))
            return "tune: ai refused"
        log.append(f"fights its own way ({enemyai.words(key['ai'])}: {n} moves)")
        warn.append(W("info", "ai-untested", enemyai.NOTE, change=cid, set=lay.id, hash=h))
    if young:
        from . import youngdark
        if t != youngdark.BASE:
            warn.append(W("error", "enemy-setting", "Only Dark Link can be made young.", change=cid, set=lay.id, hash=h, setting="young"))
            return "tune: young refused"
        if "colour" in key:
            warn.append(W("error", "enemy-setting", "A young Dark Link has its own model, so it can't be recoloured too.", change=cid, set=lay.id, hash=h, setting="colour"))
            return "tune: colour refused"
        key["young"] = True
        log.append("young (the young hero's body, reach x%.2f)" % youngdark.K)
        warn.append(W("info", "young-untested", youngdark.NOTE, change=cid, set=lay.id, hash=h))
    if key:
        new = variant_name(t, key)
        a["Gyaml"] = new
        b.__dict__.setdefault("variants", {})[new] = (t, key)
        log.append(f"as its own copy {new}")
    touched.setdefault(h, "set")
    if "near" in vals:   # (the enemy is created only once Link is within that many metres of it: a zone around it and a generated module)
        d = _number(vals, "near", st["appears"]["near"]["min"], st["appears"]["near"]["max"])
        floor = _number(vals, "floor", -10000.0, 10000.0) if vals.get("floor") is not None else None       # (the floor under a raised enemy, from the viewer's raycast: the ring sits on it)
        log.append(_near(b, lay, c, cid, made, warn, touched, h, a, d, floor))
    left = [k for k in ("behaviour", "range", "hp", "size", "speed", "damage") if k in vals and not PROVEN.get((t, k)) and not PROVEN.get(("*", k))]
    if left:
        warn.append(W("info", "enemy-untested", "These enemy settings are built from the game's own data but have not been seen working in the game yet: "
                      + ", ".join(left) + ".", change=cid, set=lay.id, hash=h))
    return f"{t} {hexh(h)}: " + ", ".join(log)


def no_path_left(b, lay):
    """the enemies set to patrol that still have no path once every change is applied (a path may be drawn after the setting): info lines"""
    out = []
    for sid, h, cid in getattr(b, "patrol_wanted", []):
        if sid != lay.id: continue
        w, a = lay.find(h)
        if a is not None and not a.get("Rails"):
            out.append(W("info", "enemy-no-path", "This enemy is set to walk a path, but no path is drawn yet, so it stands where it is.", change=cid, set=lay.id, hash=h))
    return out


def _near(b, lay, c, cid, made, warn, touched, h, a, d, floor=None):
    """"When Link comes near": an invisible zone (an `Area` actor, 2 x d metres each way) around the enemy and the enemy_appear trigger with that zone as its When"""
    import copy
    from . import logic_general
    from .build import hexh as _hex
    if "Static" not in lay.root: raise ChangeError(f"tune: {lay.id} has no Static layout to put the zone in")
    pos, scale = area.around(a["Translate"], d)
    pos, raised = area.ring_centre(pos, floor)       # (an enemy above the floor: the ring is centred on the floor below it)
    zid = b.fresh_hash(lay, f"{cid}#near", made)
    made[f"{cid}#near"] = zid
    z = type(a)({"Gyaml": area.TYPE, "Hash": byml.U64(zid), "SRTHash": byml.U32(int.from_bytes(hashlib.blake2b(zid.to_bytes(8, "little"), digest_size=4).digest(), "little")),
                 "Phive": {"Placement": {"ID": byml.U64(zid)}}, "Translate": pos, "Scale": scale})
    if area.near_dynamic(): z["Dynamic"] = {k: to_byml(v) for k, v in area.near_dynamic().items()}      # (a round zone: a cylinder, radius X all round)
    lay.root["Static"].setdefault("Actors", []).append(z)
    touched[zid] = "add"
    warn.append(W("info", "area-near", "Link walking into this zone has not been tried in the game yet.", change=cid, set=lay.id, hash=zid))
    if raised: warn.append(W("info", "ring-on-floor", "This enemy is above the floor, so the ring is on the floor below it.", change=cid, set=lay.id, hash=zid))
    if cid in getattr(b, "near_defer", ()):    # (the enemy has other Whens: the zone is one more source of the same trigger, built with them: oot/multi.py)
        b.near_zone[(lay.id, h)] = (zid, cid)
        return f"zone {_hex(zid)} placed round it: it joins the enemy's other Whens"
    trig = {"when": {"kind": "near", "on": [_hex(zid)]}, "then": {"kind": "enemy_appear", "target": _hex(parse_hash(c.get("hash"), made))}}
    return logic_general.enemy_general(b, lay, trig, cid, made, warn, touched)


def patrol_ok(game, t):
    """whether the enemy `t` has path-walking AI (a `rail` change may give it a path)"""
    return is_enemy(t) and facts(game, t)["patrol"] and t not in NO_PATH


def why_no_patrol(t):
    """the plain reason the enemy `t` has no path"""
    return NO_PATH.get(base_of(t) or t) or WHY_NOT["patrol"]


def decorate(kit, game):
    """the kit with `settings` and `options` on every enemy piece (a copy): what that enemy supports, as `settings(game, type)` (the card reads them)"""
    out, cache = [], {}
    for p in kit.get("pieces", []):
        t = p.get("type")
        if is_enemy(t):
            if t not in cache:
                try:
                    cache[t] = settings(game, t) if facts(game, t)["pack"] else None
                except Exception:   # (a pack the editor can't read: no settings, never a broken kit)
                    cache[t] = None
            s = cache[t]
            if s: p = dict(p, settings=s["settings"], options=p.get("options") or s["options"], settingsUnsupported=s["unsupported"], settingsSections=s["sections"])
        out.append(p)
    return dict(kit, pieces=out)


def routes(ApiError, game):
    def get(q, body):
        t = q.get("type")
        if t:
            if not is_enemy(t) or not facts(game, t)["pack"]: raise ApiError(404, "no-enemy", f"{t} is not an enemy the game has")
            return 200, settings(game, t)
        from . import kit
        types = sorted({p["type"] for p in kit.load()["pieces"] if is_enemy(p["type"])})
        return 200, {"types": {x: settings(game, x) for x in types}}
    return {("GET", "/api/enemysettings"): get}

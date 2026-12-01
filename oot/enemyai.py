"""An enemy's fight, edited (ticket AI-1; what the game's files say is in tasks/ENEMY_AI.md). Built from the game's files. NOT seen in the game yet.

Where the game keeps a fight (every link is a path in a BYML file of the enemy's own pack, found from the actor itself; `chain` follows it):
  ActorParam.Components.BSARef -> Component/BSAParam (`SchedulerParamPath`)
    -> BSA/SchedulerParam: one row per state (`BrainVerbs[].ActionSeqContainer`, and `FormChangeActionSeqContainers` for an enemy with forms)
      -> Game/BSA/ActionSeqContainer: the state's blocks (`ActionSeqs[]`), each naming its move pickers (`ActionVerbContainerSelectorPath`, `AddActionVerbContSelectorPaths`)
        -> Game/BSA/ActionVerbContainerSelector: weighted chains of moves (`ActionVerbContainers[].ActionList[]`: `ActionVerb`, `ActionVerbVariation`, and an
           `AltActionVerb` to fall back on). A picker or a block list may sit on a `$parent` of its kind.
A move's name is stored as its murmur3 hash (`mm3`: "BasicAttack", "JumpAttack", "BackStep" ...).

The `ai` part of an enemy's settings (a `tune` value, or the answer of a piece's option: oot/options.py `maker`) is a list of edits to that data:
  {"swap": {"BasicAttack": "JumpAttack", ...}}     wherever one of the enemy's chains does the first move, it does the second instead.
      The second move takes the variation the enemy's own chains use it with most (the Stalfos's JumpAttack: "Chance"): read from the pack, never typed.
      Both moves must already be in the enemy's own chains: nothing is offered that the game does not have for that enemy.
  {"drop": ["BasicAttack", ...]}                    every chain that does one of these moves is taken out of its list, so the enemy only does its
      other chains, as the game wrote them (their own distances and checks). Refused when a list would be left with no chain.
  {"edits": [{"list": "Enemy_Stalfos_LandBattle", "plan": 3, "remove": true},                        one chain ("plan") of one list taken out, or one
             {"list": "Enemy_Stalfos_LandBattle", "plan": 0, "step": 2, "move": "JumpAttack"}]}      move of one chain changed: what the Brain panel
      writes (web/js/edit/brain.js, oot/brainview.py). A list is named by its file's name before the first dot; `plan` and `step` count from 0 in the
      game's own list, whatever else is edited. Built on the two seen kinds of change (a move swapped, a chain taken out); not seen by itself.
             {"list": "Enemy_Stalfos_LandBattle", "plan": 4, "weight": 100}                          also: one plan's weight (the game's `RandomWeight`:
      how often it is picked among the plans whose checks pass). Not seen in the game: card BR2.
  {"pace": 0.5}                                      the pauses between its attacks, times this number (0.1 to 5; under 1 is shorter pauses). The six
      numbers of its own GameBalance/AttackInterval file (short, medium and long pause, each a least and a most) are multiplied, in a copy the copy's
      GameBalanceClientParam names (`interval`). An enemy with no such file in its pack is refused. Not seen in the game: card BR2.
  {"cut": ["BackStep"]}                             no wind-up: in every plan that has an attack, the steps doing one of these moves before its first
      attack are taken out (the Brain's "Spacing": a Stalfos that does not back off before it comes in). A plan with no attack, or with
      nothing else before its attack, is left as it is. Not seen in the game: card BR3.
  {"counter": 1}                                    a counter-attack (1: sometimes, 2: often): one plan is ADDED to the enemy's main fight list, "if Link is
      attacking and within N m: its basic attack". The checks are copies of two of the enemy's own (a Target check set to Link + Attack, a Distance
      check), the step a copy of one of its own basic attacks with its start checks off, the weight twice (or ten times) the list's middle weight,
      N the distance its own plans run in to before a basic attack (`counter_plan`). Refused for an enemy with no main list, no basic attack, or no
      such checks to copy. Not seen in the game, and the game only picks a plan between moves, so it is not an instant read: card BR3.
  {"counter": {"level": 2, "within": 4.5}}          the same, with the distance said (1 to 10 m) instead of the enemy's own N (the Brain's "Reactive").
  A swap is done first, then the edits' moves and weights, then the cut, then the chains are taken out (the edits' and the drop's), then the counter
  plan is added at the end of its list (so every plan the game wrote keeps its number).
  A swap is done before a drop. Both are seen in the game (2026-11-16): a Stalfos with every attack swapped for its taunt only taunted (card AI2); one with
  its slash chains dropped always backed off and leaped (card AI3).
More kinds of edit (a weight, a block's distance, a new chain) go here as their own keys, each after its own game test (tasks/ENEMY_AI.md section 4).

The edit is built as part of the enemy's own copy (oot/enemyset.py `variant_pack`, the way HP is): `apply` writes a renamed copy of every file on the chain
that changes or that names one that does (the pickers, the block lists naming them, the SchedulerParam, the BSAParam) and points the copy's actor at them.
Files that do not change are left as the game's and still named by the copies. The graph files (AINB) are never touched: they find the pickers by key.
"""
import collections
import hashlib
import re
import struct

from . import byml

NOTE = "A changed fight is a copy of the enemy with its own lists of moves. Seen working in the game on a Stalfos; other enemies have not been tried yet."
NOT_HERE = "The game does not keep this enemy's fight as lists of moves, so there is nothing here to change."
NO_PACE = "This enemy has no settings of its own for the pauses between its attacks."
LISTS = ("swap", "drop", "edits", "cut", "counter")      # (the edits of the lists of moves; `pace` is a settings file beside them)
NO_COUNTER = "This enemy can't be given a counter-attack: it has no main list of plans with a basic attack and the checks to copy."
# a list named for a moment (its file ends in one of these) is not the enemy's main fight list
MOMENTS = ("ReturnFromDamage", "ReturnFromQuickGuard", "ReturnFromGuard", "CoopAlly", "CoopAllyAttack", "InaccessibleToTarget", "CloseRangeAttack", "RangeAttack",
           "MiddleRange", "TimeOutAttack", "GuardContinueCounter", "LowLifeStart", "SecondHalf", "Crouch", "Avoid", "Step", "BackLayer", "RangeKeepMove")
ATTACK = re.compile(r"Attack|^Charge$")
NOT_ATTACK = ("OrderAttack",)      # (a signal to a partner, not a hit)
LONGEST = 153      # (the longest path of these kinds in the game's own packs: Ganon's ..._BrokenHandWeakPoint picker; a copy's name is kept within it)
MOVE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


def mm3(text, seed=0):
    """murmur3 (32 bit) of a name: how the game's BSA data names moves and states (checked on LandBattle, Wait, ReturnToHomePosition, EventAIAndHidden)"""
    data = text.encode("utf-8")
    c1, c2, h, n = 0xcc9e2d51, 0x1b873593, seed, len(data)
    for i in range(0, n - n % 4, 4):
        k = struct.unpack_from("<I", data, i)[0]
        k = (k * c1) & 0xffffffff; k = ((k << 15) | (k >> 17)) & 0xffffffff; k = (k * c2) & 0xffffffff
        h ^= k; h = ((h << 13) | (h >> 19)) & 0xffffffff; h = (h * 5 + 0xe6546b64) & 0xffffffff
    k, t = 0, n % 4
    tail = data[n - t:]
    if t >= 3: k ^= tail[2] << 16
    if t >= 2: k ^= tail[1] << 8
    if t >= 1:
        k ^= tail[0]; k = (k * c1) & 0xffffffff; k = ((k << 15) | (k >> 17)) & 0xffffffff; k = (k * c2) & 0xffffffff; h ^= k
    h ^= n; h ^= h >> 16; h = (h * 0x85ebca6b) & 0xffffffff; h ^= h >> 13; h = (h * 0xc2b2ae35) & 0xffffffff; h ^= h >> 16
    return h


def _bg(path):
    p = str(path or "").lstrip("?")
    if p.startswith("Work/"): p = p[5:]
    if p.endswith(".gyml"): p = p[:-5] + ".bgyml"
    return p


def _gyml(path):
    return "Work/" + path[:-len(".bgyml")] + ".gyml"


def stem(path):
    """a list's name: its file's name before the first dot (`Game/BSA/.../Enemy_Stalfos_LandBattle.game__bsa__...bgyml` -> `Enemy_Stalfos_LandBattle`)"""
    return path.rsplit("/", 1)[-1].split(".")[0]


def normal(spec):
    """the `ai` part in one fixed shape (the same edits always name the same copy), or ValueError with a plain sentence"""
    if not isinstance(spec, dict) or not spec: raise ValueError("ai must be an object of edits, such as {\"swap\": {\"BasicAttack\": \"JumpAttack\"}}.")
    unknown = [k for k in spec if k not in LISTS + ("pace",)]
    if unknown: raise ValueError(f"ai has no edit called {unknown[0]}.")
    out = {}
    if "drop" in spec:
        drop = spec["drop"]
        if not isinstance(drop, list) or not drop: raise ValueError("ai drop must name at least one move.")
        if not all(isinstance(a, str) and MOVE.fullmatch(a) for a in drop): raise ValueError("ai drop: a move is a plain name, such as BasicAttack.")
        out["drop"] = sorted(set(drop))
    if "swap" in spec:
        swap = spec["swap"]
        if not isinstance(swap, dict) or not swap: raise ValueError("ai swap must name at least one move and the move to do instead.")
        for a, b in swap.items():
            if not (isinstance(a, str) and isinstance(b, str) and MOVE.fullmatch(a) and MOVE.fullmatch(b)): raise ValueError("ai swap: a move is a plain name, such as BasicAttack.")
            if a == b: raise ValueError(f"ai swap: {a} is swapped for itself.")
        out["swap"] = dict(sorted(swap.items()))
    if "edits" in spec:
        edits = spec["edits"]
        if not isinstance(edits, list) or not edits: raise ValueError("ai edits must be a list with at least one edit.")
        num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)      # noqa: E731
        whole = lambda x: isinstance(x, int) and not isinstance(x, bool) and x >= 0    # noqa: E731
        gone, moved, weigh = set(), {}, {}
        for e in edits:
            if not (isinstance(e, dict) and isinstance(e.get("list"), str) and e["list"] and whole(e.get("plan"))):
                raise ValueError("ai edits: each edit names a list and a plan (a number from 0).")
            if e.get("remove") is True and set(e) == {"list", "plan", "remove"}: gone.add((e["list"], e["plan"]))
            elif set(e) == {"list", "plan", "step", "move"} and whole(e["step"]) and isinstance(e["move"], str) and MOVE.fullmatch(e["move"]):
                moved[(e["list"], e["plan"], e["step"])] = e["move"]
            elif set(e) == {"list", "plan", "weight"} and num(e["weight"]):
                if not 0 <= e["weight"] <= 100000: raise ValueError("ai edits: a plan's weight is from 0 to 100000.")
                weigh[(e["list"], e["plan"])] = round(float(e["weight"]), 4)
            else: raise ValueError("ai edits: an edit removes a plan, gives one step a move, or gives a plan a weight.")
        out["edits"] = ([{"list": l, "plan": i, "remove": True} for l, i in sorted(gone)]
                        + [{"list": l, "plan": i, "step": j, "move": m} for (l, i, j), m in sorted(moved.items()) if (l, i) not in gone]
                        + [{"list": l, "plan": i, "weight": w} for (l, i), w in sorted(weigh.items()) if (l, i) not in gone])
    if "cut" in spec:
        cut = spec["cut"]
        if not isinstance(cut, list) or not cut or not all(isinstance(a, str) and MOVE.fullmatch(a) for a in cut): raise ValueError("ai cut must name at least one move, such as BackStep.")
        out["cut"] = sorted(set(cut))
    if "counter" in spec:
        c = spec["counter"]
        level, within = (c.get("level"), c.get("within")) if isinstance(c, dict) and set(c) <= {"level", "within"} else (c, None)
        if level not in (1, 2) or isinstance(level, bool): raise ValueError("ai counter is 1 (sometimes) or 2 (often).")
        if within is not None and not (isinstance(within, (int, float)) and not isinstance(within, bool) and 1 <= within <= 10):
            raise ValueError("ai counter: the distance is from 1 to 10 m.")
        out["counter"] = level if within is None else {"level": level, "within": round(float(within), 2)}
    if "pace" in spec:
        x = spec["pace"]
        if not (isinstance(x, (int, float)) and not isinstance(x, bool) and 0.1 <= x <= 5): raise ValueError("ai pace is a number from 0.1 to 5 (1 is the game's own pauses).")
        if round(float(x), 2) == 1: raise ValueError("ai pace 1 is the game's own pauses: leave it out.")
        out["pace"] = round(float(x), 2)
    return out


def interval(files, comps):
    """the enemy's pause-between-attacks settings in its pack `files`: (its GameBalanceClientParam's path, its AttackInterval file's path), the
    interval named by the client param or by one it sits on; or None when the pack has none"""
    ref = _bg(comps.get("GameBalanceClientRef"))
    p, hops = ref, 0
    while p and p in files and hops < 8:
        root = byml.read(files[p])[1]
        if root.get("AttackIntervalRef"):
            ip = _bg(root["AttackIntervalRef"])
            return (ref, ip) if ip in files else None
        p, hops = _bg(root.get("$parent")), hops + 1
    return None


def pauses(files, comps):
    """{"short": [least, most], "medium": [...], "long": [...]} of the enemy's own pauses between attacks (the game's numbers), or None"""
    at = interval(files, comps)
    if at is None: return None
    root = byml.read(files[at[1]])[1]
    return {k.lower(): [round(float(root.get(k + "IntervalMin", 0)), 2), round(float(root.get(k + "IntervalMax", 0)), 2)] for k in ("Short", "Medium", "Long")}


def chain(files, comps):
    """the fight's files of a pack `files` {path: bytes}, from the actor's `comps` -> {"bsa": path, "scheduler": path, "lists": {path: (ver, root, be)},
    "pickers": {path: (ver, root, be)}} (each read fresh: the roots may be changed), or None when the enemy's fight is not kept this way"""
    bsa = _bg(comps.get("BSARef"))
    if not bsa or bsa not in files: return None
    sch = _bg(byml.read(files[bsa])[1].get("SchedulerParamPath"))
    if not sch or sch not in files: return None
    lists, pickers = {}, {}

    def take(into, p):
        """read `p` and the parents it sits on; -> its root"""
        p = _bg(p)
        if not p or p not in files: return None
        if p not in into:
            into[p] = byml.read(files[p])
            take(into, into[p][1].get("$parent"))
        return into[p][1]

    for row in byml.read(files[sch])[1].get("BrainVerbs") or []:
        forms = row.get("FormChangeActionSeqContainers")
        for ref in [row.get("ActionSeqContainer")] + (list(forms.values()) if isinstance(forms, dict) else []):
            if _bg(ref) in lists: continue
            take(lists, ref)
    for _, root, _ in list(lists.values()):
        for blk in root.get("ActionSeqs") or []:
            take(pickers, blk.get("ActionVerbContainerSelectorPath"))
            more = blk.get("AddActionVerbContSelectorPaths")
            for ref in (more.values() if isinstance(more, dict) else []): take(pickers, ref)
    return {"bsa": bsa, "scheduler": sch, "lists": lists, "pickers": pickers}


def main_list(files, ch):
    """the enemy's main fight list: the first move picker that is the own list of a block of its LandBattle state and is not named for a moment
    (MOMENTS) and has plans of its own; its path, or None (the Wolfos has none: its only list is what it does after it blocks)"""
    for row in byml.read(files[ch["scheduler"]])[1].get("BrainVerbs") or []:
        if int(row.get("BrainVerb", 0)) != mm3("LandBattle"): continue
        p, hops = _bg(row.get("ActionSeqContainer")), 0
        while p and p in ch["lists"] and hops < 6:
            for blk in ch["lists"][p][1].get("ActionSeqs") or []:
                q = _bg(blk.get("ActionVerbContainerSelectorPath"))
                if q in ch["pickers"] and stem(q).rsplit("_", 1)[-1] not in MOMENTS and ch["pickers"][q][1].get("ActionVerbContainers"): return q
            p, hops = _bg(ch["lists"][p][1].get("$parent")), hops + 1
    return None


def _is_attack(h):
    return any(mm3(n) == int(h) for n in _ATTACKS)


_ATTACKS = ("BasicAttack", "ConsecutiveAttack", "JumpAttack", "LargeAttack", "RangedAttack", "RushAttack", "SpinAttack", "ChargeAttack", "SpecialAttack01", "Charge")


def _first_attack(c):
    """the place of a plan's first attack step, or None"""
    return next((j for j, a in enumerate(c.get("ActionList") or []) if isinstance(a.get("ActionVerb"), int) and _is_attack(a["ActionVerb"])), None)


def counter_of(spec):
    """the `counter` part of an ai part -> (level: 0 when it has none, the distance said: None for the enemy's own)"""
    c = (spec or {}).get("counter")
    return (c.get("level", 0), c.get("within")) if isinstance(c, dict) else (c or 0, None)


def counter_plan(files, ch, level, within=None):
    """the plan the `counter` edit adds, built from the enemy's own data -> (the main list's path, the plan, the distance), or ValueError(NO_COUNTER).
    Everything in it is a copy of something the game wrote for this enemy: a Target check (set to: Link, attacking), a Distance check (set to: within
    the distance its own plans run in to before a basic attack, else 3 m; `within` says another), and a basic attack step (its start checks off).
    The distance returned is the one in the plan."""
    import copy
    main = main_list(files, ch)
    if main is None: raise ValueError(NO_COUNTER)
    target = dist = step = None
    near = collections.Counter()
    for _, root, _ in ch["pickers"].values():
        for c in root.get("ActionVerbContainers") or []:
            acts = c.get("ActionList") or []
            conds = list(c.get("PickConditions") or [])
            for j, a in enumerate(acts):
                conds += list(a.get("StartCondition") or []) + list(a.get("EndCondition") or [])
                if isinstance(a.get("ActionVerb"), int) and int(a["ActionVerb"]) == mm3("BasicAttack"):
                    if step is None or (a.get("ActionVerbVariation") or "") == "Chance": step = a
                    if j and int(acts[j - 1].get("ActionVerb", 0)) in (mm3("Run"), mm3("Walk")):
                        for x in acts[j - 1].get("EndCondition") or []:
                            if str(x.get("$type", "")).endswith("ConditionDistance") and not x.get("IsUseFarDistance"): near[round(float(x.get("Distance", 0)), 2)] += 1
            for x in conds:
                t = str(x.get("$type", ""))
                if t.endswith("PickConditionTarget") and target is None: target = x
                if t.endswith("PickConditionDistance") and dist is None: dist = x
    if step is None or target is None or dist is None: raise ValueError(NO_COUNTER)
    if within is None: within = near.most_common(1)[0][0] if near else 3.0
    live = sorted(float(c.get("RandomWeight", 0)) for c in ch["pickers"][main][1]["ActionVerbContainers"] if float(c.get("RandomWeight", 0)) > 0)
    middle = live[len(live) // 2] if live else 1.0
    t2 = copy.deepcopy(target)
    t2.update({"ActionVerbAttributes": byml.U32(mm3("Attack")), "CheckActionVerbAttributes": True, "IsNegativeActionVerbAttributes": False,
               "CheckIsForbidAttackPermission": False, "IsNegativeForbidAttack": False, "IsInvalidTargetSlot": False, "TargetSlot": byml.U32(mm3("Main"))})
    d2 = copy.deepcopy(dist)
    d2.update({"Distance": float(within), "IsUseFarDistance": False})
    st = copy.deepcopy(step)
    st.update({"StartCondition": [], "EndCondition": []})
    like = ch["pickers"][main][1]["ActionVerbContainers"][0]
    plan = copy.deepcopy(like)
    plan.update({"ActionList": [st], "PickConditions": [t2, d2], "RandomWeight": float(middle * (2 if level == 1 else 10)), "AddWeightOnNotPicked": 0.0,
                 "IsFirstPick": True, "IsNoChain": False, "ChainPermissionNum": type(like.get("ChainPermissionNum", 1))(1)})
    return main, plan, within


def _acts(ch):
    """every (action entry, verb key, variation key) of the enemy's chains"""
    for _, root, _ in ch["pickers"].values():
        for c in root.get("ActionVerbContainers") or []:
            for act in c.get("ActionList") or []:
                for kv, kvar in (("ActionVerb", "ActionVerbVariation"), ("AltActionVerb", "AltActionVerbVariation")):
                    if isinstance(act.get(kv), int): yield act, kv, kvar


def moves(ch):
    """{move hash: Counter of the variations the enemy's own chains do it with}"""
    out = collections.defaultdict(collections.Counter)
    for act, kv, kvar in _acts(ch): out[int(act[kv])][str(act.get(kvar) or "")] += 1
    return out


def _edit(ch, spec, files=None):
    """change the roots of `ch` by `spec`; -> {picker path: how many entries changed}, or ValueError with a plain sentence.
    `files`: the enemy's pack, needed by the `counter` edit (it reads the scheduler to find the main list)"""
    have = moves(ch)
    extra = None
    if "counter" in spec:      # (built from the game's own lists, before any of them changes)
        if files is None: raise ValueError(NO_COUNTER)
        extra = counter_plan(files, ch, *counter_of(spec))
    cut = set()
    for a in spec.get("cut") or []:
        if mm3(a) not in have: raise ValueError(f"This enemy never does {a} in its lists of moves.")
        cut.add(mm3(a))
    swap = {}
    for a, b in (spec.get("swap") or {}).items():
        if mm3(a) not in have: raise ValueError(f"This enemy never does {a} in its lists of moves.")
        if mm3(b) not in have: raise ValueError(f"This enemy has no {b} in its lists of moves.")
        swap[mm3(a)] = (mm3(b), have[mm3(b)].most_common(1)[0][0])      # (decided from the game's own lists, before any of them changes)
    drop = set()
    for a in spec.get("drop") or []:
        if mm3(a) not in have: raise ValueError(f"This enemy never does {a} in its lists of moves.")
        drop.add(mm3(a))
    stems = {stem(p): p for p in ch["pickers"]}
    gone, moved, weigh = collections.defaultdict(set), collections.defaultdict(dict), collections.defaultdict(dict)
    for e in spec.get("edits") or []:
        p = stems.get(e["list"])
        if p is None: raise ValueError(f"This enemy has no list of moves called {e['list']}.")
        plans = ch["pickers"][p][1].get("ActionVerbContainers") or []
        if e["plan"] >= len(plans): raise ValueError(f"{e['list']} has no plan {e['plan'] + 1}: it has {len(plans)}.")
        if e.get("remove"): gone[p].add(e["plan"]); continue
        if "weight" in e: weigh[p][e["plan"]] = e["weight"]; continue
        acts = plans[e["plan"]].get("ActionList") or []
        if e["step"] >= len(acts): raise ValueError(f"Plan {e['plan'] + 1} of {e['list']} has no step {e['step'] + 1}: it has {len(acts)}.")
        if mm3(e["move"]) not in have: raise ValueError(f"This enemy has no {e['move']} in its lists of moves.")
        moved[p][(e["plan"], e["step"])] = (mm3(e["move"]), have[mm3(e["move"])].most_common(1)[0][0])
    changed = collections.Counter()
    for p, (_, root, _) in ch["pickers"].items():
        for c in root.get("ActionVerbContainers") or []:
            for act in c.get("ActionList") or []:
                for kv, kvar in (("ActionVerb", "ActionVerbVariation"), ("AltActionVerb", "AltActionVerbVariation")):
                    to = swap.get(int(act[kv])) if isinstance(act.get(kv), int) else None
                    if to is None: continue
                    act[kv], act[kvar] = byml.U32(to[0]), to[1]
                    changed[p] += 1
        for (i, j), to in moved[p].items():      # (one step of one plan: its move, in the variation the enemy's own lists do it with most)
            act = root["ActionVerbContainers"][i]["ActionList"][j]
            if (int(act["ActionVerb"]), act.get("ActionVerbVariation") or "") != (to[0], to[1]):
                act["ActionVerb"], act["ActionVerbVariation"] = byml.U32(to[0]), to[1]
                changed[p] += 1
        for i, w in weigh[p].items():      # (how often a plan is picked: the game's RandomWeight)
            c = root["ActionVerbContainers"][i]
            if float(c.get("RandomWeight", 0)) != float(w):
                c["RandomWeight"] = float(w)
                changed[p] += 1
        if cut:      # (no wind-up: the steps doing a cut move before a plan's first attack go; a plan is never left with no step)
            for c in root.get("ActionVerbContainers") or []:
                j = _first_attack(c)
                if j is None: continue
                acts = c["ActionList"]
                kept = [a for i, a in enumerate(acts) if i >= j or not (isinstance(a.get("ActionVerb"), int) and int(a["ActionVerb"]) in cut)]
                if kept and len(kept) < len(acts):
                    changed[p] += len(acts) - len(kept)
                    c["ActionList"] = kept
        if (drop or gone[p]) and root.get("ActionVerbContainers"):
            keep = [c for i, c in enumerate(root["ActionVerbContainers"]) if i not in gone[p]
                    and not any(isinstance(act.get(kv), int) and int(act[kv]) in drop for act in c.get("ActionList") or [] for kv in ("ActionVerb", "AltActionVerb"))]
            if not keep: raise ValueError(f"That would leave {stem(p)} with nothing to do.")
            if len(keep) < len(root["ActionVerbContainers"]):
                changed[p] += len(root["ActionVerbContainers"]) - len(keep)
                root["ActionVerbContainers"] = keep
    if extra is not None:      # (the counter plan, last in its list: the game's own plans keep their numbers)
        ch["pickers"][extra[0]][1]["ActionVerbContainers"].append(extra[1])
        changed[extra[0]] += 1
    return dict(changed)


def check(files, comps, spec):
    """the `ai` part `spec` against the enemy's own pack -> (the part in its fixed shape, how many moves it changes), or ValueError with a plain sentence"""
    spec, n = normal(spec), 0
    if any(k in spec for k in LISTS):
        ch = chain(files, comps)
        if ch is None or not ch["pickers"]: raise ValueError(NOT_HERE)
        n += sum(_edit(ch, spec, files).values())
    if "pace" in spec:
        if interval(files, comps) is None: raise ValueError(NO_PACE)
        n += 1
    return spec, n


def words(spec):
    n = len(spec.get("edits") or [])
    return ", ".join([f"no chain with {a}" for a in spec.get("drop") or []] + [f"{a} becomes {b}" for a, b in (spec.get("swap") or {}).items()]
                     + ([f"{n} change{'' if n == 1 else 's'} to its plans"] if n else [])
                     + ([f"no {a} before an attack" for a in spec.get("cut") or []])
                     + (["a counter-attack " + ("sometimes" if counter_of(spec)[0] == 1 else "often")
                         + (f" within {counter_of(spec)[1]:g} m" if counter_of(spec)[1] else "")] if "counter" in spec else [])
                     + ([f"the pauses between its attacks times {spec['pace']:g}"] if "pace" in spec else []))


def _name(path, base, new, taken):
    """the copy's path for the pack file `path` of enemy `base`: `<base>_LandBattle` -> `<new>_LandBattle`; a file not named after the enemy keeps its name behind `<new>_`"""
    d, _, f = path.rpartition("/")
    stem, ext = f.split(".", 1)
    out = "%s/%s.%s" % (d, new + (stem[len(base):] if stem.startswith(base) else "_" + stem), ext)
    if len(out) > LONGEST or out in taken:
        out = "%s/%s_%s.%s" % (d, new, hashlib.blake2b(stem.encode(), digest_size=4).hexdigest(), ext)
    taken.add(out)
    return out


def apply(files, comps, base, new, spec):
    """write the edited fight of enemy `base` into its copy's pack `files` (in place) for the copy `new`, and point `comps` (the copy's Components) at it.
    -> {old path: new path} of the files copied. ValueError when the enemy has no such data or the edit changes nothing."""
    spec = normal(spec)
    taken, renamed = set(files), {}
    if any(k in spec for k in LISTS): _lists(files, comps, base, new, spec, taken, renamed)
    if "pace" in spec:      # (its pauses between attacks: a copy of its AttackInterval file with the six numbers multiplied, named by a copy of its client param)
        at = interval(files, comps)
        if at is None: raise ValueError(NO_PACE)
        ref, ip = at
        ver, root, be = byml.read(files[ip])
        for k, v in list(root.items()):
            if k.endswith(("IntervalMin", "IntervalMax")) and isinstance(v, float): root[k] = round(v * spec["pace"], 3)
        renamed[ip] = _name(ip, base, new, taken)
        files[renamed[ip]] = byml.write(root, ver, be)
        ver, root, be = byml.read(files[ref])
        root["AttackIntervalRef"] = _gyml(renamed[ip])
        renamed[ref] = _name(ref, base, new, taken)
        files[renamed[ref]] = byml.write(root, ver, be)
        comps["GameBalanceClientRef"] = "?" + renamed[ref]
    return renamed


def _lists(files, comps, base, new, spec, taken, renamed):
    """the lists of moves, edited, into the copy's pack (the part of `apply` for swap, drop and edits)"""
    ch = chain(files, comps)
    if ch is None or not ch["pickers"]: raise ValueError(NOT_HERE)
    _edit(ch, spec, files)
    orig = chain(files, comps)

    def spread(kind, seed, refs):
        """the files of `kind` to copy: `seed`, and (until none is left) every one that names one of them by `refs(root)`"""
        out = set(seed)
        while True:
            more = {p for p, (_, root, _) in ch[kind].items() if p not in out and any(_bg(r) in out for r in refs(root))}
            if not more: return out
            out |= more

    def picker_refs(blk):
        more = blk.get("AddActionVerbContSelectorPaths")
        return [blk.get("ActionVerbContainerSelectorPath")] + (list(more.values()) if isinstance(more, dict) else [])

    pick = spread("pickers", {p for p in ch["pickers"] if ch["pickers"][p][1] != orig["pickers"][p][1]}, lambda r: [r.get("$parent")])
    if not pick: raise ValueError("This change leaves the enemy's lists of moves as they are.")
    lists = spread("lists", {p for p, (_, root, _) in ch["lists"].items() if any(_bg(r) in pick for blk in root.get("ActionSeqs") or [] for r in picker_refs(blk))},
                   lambda r: [r.get("$parent")])
    for p in sorted(pick) + sorted(lists) + [ch["scheduler"], ch["bsa"]]: renamed[p] = _name(p, base, new, taken)

    def to(ref):
        """a reference as the copy must have it: the copied file's new name, or as it was"""
        p = _bg(ref)
        return _gyml(renamed[p]) if p in renamed else ref

    for p in pick:
        ver, root, be = ch["pickers"][p]
        if root.get("$parent"): root["$parent"] = to(root["$parent"])
        files[renamed[p]] = byml.write(root, ver, be)
    for p in lists:
        ver, root, be = ch["lists"][p]
        if root.get("$parent"): root["$parent"] = to(root["$parent"])
        for blk in root.get("ActionSeqs") or []:
            if blk.get("ActionVerbContainerSelectorPath"): blk["ActionVerbContainerSelectorPath"] = to(blk["ActionVerbContainerSelectorPath"])
            more = blk.get("AddActionVerbContSelectorPaths")
            for k in (list(more) if isinstance(more, dict) else []): more[k] = to(more[k])
        files[renamed[p]] = byml.write(root, ver, be)
    ver, root, be = byml.read(files[ch["scheduler"]])
    for row in root.get("BrainVerbs") or []:
        if row.get("ActionSeqContainer"): row["ActionSeqContainer"] = to(row["ActionSeqContainer"])
        forms = row.get("FormChangeActionSeqContainers")
        for k in (list(forms) if isinstance(forms, dict) else []): forms[k] = to(forms[k])
    files[renamed[ch["scheduler"]]] = byml.write(root, ver, be)
    ver, root, be = byml.read(files[ch["bsa"]])
    root["SchedulerParamPath"] = _gyml(renamed[ch["scheduler"]])
    files[renamed[ch["bsa"]]] = byml.write(root, ver, be)
    comps["BSARef"] = "?" + renamed[ch["bsa"]]

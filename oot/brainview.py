"""An enemy's fight in plain words, for the editor's Brain panel (web/js/edit/brain.js; a design decision, 2026-11-16: a simple loop chart that
breaks the enemy AI into blocks, so almost anyone can open it, follow it well enough, move pieces about and tinker).

What it reads is what oot/enemyai.py edits (tasks/ENEMY_AI.md): the enemy's states (BSA/SchedulerParam `BrainVerbs`), and for each state its lists of
"plans" (the move pickers: Game/BSA/ActionVerbContainerSelector, a weighted list of chains of moves, each with checks).

  view(game, actor, ai=None) -> {
    "type", "ok": True,
    "states": [{"id", "label", "lists": [list key, ...], "note"}],          in the game's order; a state with no list is the game's own routine;
               "routine": a sentence, on a state whose fight is one of the game's built-in routines (ROUTINES): its plans are only for moments in it
    "loop":   [[from state id, to state id, words], ...],                    the changes between its states that its own brain graph makes (`rounds`)
    "round":  "own" | "none" (its graph changes between none of the states drawn) | "unknown" (no graph read for this kind),
    "lists":  [{"key", "label" ("Main" for the state's own list, else when it is used: "When hit"), "state", "plans": [PLAN],
                "gist": what it mostly does there, in a few words, from its likeliest plans ("Steps back, or waits"),
                "main": True on the enemy's main fight list, which also has "lead": how it usually comes in before attacking ("Steps back, runs to
                        3 m") and "attacks": what it attacks with ("Slash, Combo or Jump slash"),
                "form": the form the list belongs to ("Second half", "Berserk": a boss's state swaps to other lists when it changes form), when it has one,
                "edit": the key an edit of its plans names (its own; for a borrowed list the lender's), "borrowed": the lender's key, when the list has
                        no plans of its own and uses those of the list it sits on}],
    "moves":  [{"id", "label", "attack", "kind"}],                                   every move in the enemy's own lists: what a step may be changed to
    "dials":  what the page's Difficulty dials can do for this enemy, and where each stands (the edits behind them are oot/enemyai.py's):
               {"face": {"can", "on"} (Spacing; no wind-up: `cut` BackStep), "counter": {"can", "level": 0 | 1 | 2, "within": metres now,
               "default": the enemy's own metres} (Reactive: `counter`)},
    "pace":   {"factor": the pauses between its attacks times this (1: the game's own), "own": {"short": [least, most], "medium", "long"} the game's
               own numbers} or None when its pack has no such settings (oot/enemyai.py `pauses`),
    "ai": the edits in their fixed shape or None, "changed": how many entries they change}
  PLAN: {"i": its place in the game's list (from 0), "name": its attacks in order ("Slash, then Jump slash") or "No attack", "weight",
         "was_weight": the game's own weight when the edits changed it,
         "boost" (added each time it is passed over), "checks": [CHECK],
         "first": False for a plan the game does not open with (`IsFirstPick` off, 57 of 294 plans; most likely it can still be picked later:
                  tasks/ENEMY_AI_PATTERNS.md Q1),
         "never": True for a plan that can never win the draw (weight 0 and no growth), "fallback": True for the list's last plan when it has no
                  checks and a tiny weight (what it does when nothing else passes),
         "nochain" (`IsNoChain`), "chain" (`ChainPermissionNum`): the game's own, shown in the plan's tip; what they do exactly is not known,
         "steps": [{"move", "var", "label", "attack", "kind" (move_kind), "if": [CHECK], "until": [CHECK], "was": the game's own label when the edits changed it,
                    "else": with "if" only, what the step does when those checks fail: "skip" (the next step runs) | "end" (the plan ends there) |
                            "other" (it does its fallback move, "alt": that move's label),
                    "limit": its time limit when it has one (the game's number; most likely frames, 60 to a second: a guess)}],
         "removed": True when the edits take it out, "added": True on a plan the edits add (the counter-attack: it has no place in the game's list,
         so it can't be edited by itself)}
  A step has "j": its place in the game's own plan (what an edit names; a step the edits cut is not shown).
  CHECK: {"text": a few plain words ("Link within 3 m"), "kind": what it is about, for its icon (see _check), "tip": a line more, on some,
          "inner": True on a check of the game's own memory (a boss's switches, counters, timers): the page folds these away}
  A plan also has "says": what it does as one sentence ("Steps back, runs to 3 m, then slashes"), and "when": when it may be picked as one
  ("If Link is within 5.5 m and it has 2.5 m free behind", "Any time"), with "inner": how many inner checks that sentence leaves out. A step has
  "does": its part of the sentence ("runs to 3 m").
  or {"type", "ok": False, "why"} for an enemy whose fight is not kept as lists (62 kinds keep it in graph files, 37 are outside this system).

The words are read from the game's own names for its checks and moves (ActionVerbPickConditionDistance, BackStep ...). FROM THE FILES: the names and
numbers. A GUESS: what a few of them mean exactly (see `_check`); none of the wording is seen in the game but through the tests of oot/enemyai.py.
"""
import re

from . import byml, enemyai, enemyset

NOT_LISTS = "The game keeps this enemy's fight inside its graph files, not as lists of plans, so the Brain can't open it yet."
NOT_ENEMY = "The game does not keep this one's fight as states and plans, so the Brain has nothing to show for it."

# (every name the pickers and schedulers of the 48 kinds with lists use, so a hash can be said by its name; found with experiments/enemy_ai.py `names`)
NAMES = """Attack BackFlip BackStep BasicAttack BreakingUp Charge ChargeAttack ConsecutiveAttack Demoralized Down Eat Entrust Equal Escape EventAIAndHidden
Flee Fly GetUp HangingBattle Hiding InaccessibleToTarget Jump JumpAttack JumpOut LandBattle LargeAttack LockOnWait Main MoveTo None OrderAttack Parry
PreparatoryOperation01 PreparatoryOperation02 PreparatoryOperation03 Provoke RangedAttack Reaction ReturnFromDamage ReturnToHomePosition Rolling Run
RushAttack SideStep Sleep SpecialAttack01 SpinAttack Stop Strafe Turn Uproar Wait WaitAtCamp Walk Wander Warp
LessThan GreaterThan LessThanOrEqualTo GreaterThanOrEqualTo BattlingAlly Alerted EnemyLost FlyingBattle
DoNextAction SuccessEnd OtherActionVerb GuardBreakReaction""".split()
_BY_HASH = {enemyai.mm3(n): n for n in NAMES}

STATES = {"Wait": "Idle", "Wander": "Wander", "LandBattle": "Fight", "FlyingBattle": "Fight in the air", "HangingBattle": "Fight while hanging",
          "ReturnToHomePosition": "Go home", "InaccessibleToTarget": "Can't reach Link", "ReturnFromDamage": "After a hit", "GetUp": "Get up",
          "Hiding": "Hiding", "Sleep": "Asleep", "Escape": "Run away", "Eat": "Eat", "BreakingUp": "Fall apart", "Demoralized": "Lost heart",
          "MoveTo": "Go somewhere", "WaitAtCamp": "Wait at camp", "Alerted": "Alerted", "EnemyLost": "Lost Link"}
HIDDEN = {"EventAIAndHidden"}      # (the state a cutscene holds it in: not part of its fight)
# the game's built-in fight routines (a block's `$type`): the enemy's main fight is the routine, set by plain numbers in the block (how far it keeps, when it
# comes in, how many may attack at once), which the page does not show yet; its lists of plans are only for moments inside it. 16 kinds use RangeKeepMove,
# 14 MoveToAndAttack (counted 2026-11-17).
ROUTINES = {"RangeKeepMove": "Its main fight is built in: it keeps its distance, circles Link and comes in to attack. The plans below are only for the moments named on the tabs.",
            "MoveToAndAttack": "Its main fight is built in: it walks up to Link and attacks. The plans below are only for the moments named on the tabs.",
            "MoveToAndAction": "Its main fight is built in: it moves in and does its move. The plans below are only for the moments named on the tabs."}
FORMS = {"SecondHalfBattle": "Second half", "Berserk": "Berserk", "Invincible": "Invincible", "RideFireBody": "Riding its fire body"}
# what Link (or the partner) is doing, for the Target check: the game's names, and two it gives only as numbers (named by where Link's own files set
# them: tasks/ENEMY_AI_PATTERNS.md 4.2)
DOING = {"Attack": "attacking", "Down": "knocked down", "GuardBreakReaction": "guard broken", 4227159151: "locked in a move", 3269189240: "knocked flat"}
PARTNER_TIP = "Its partner is the enemy linked to it in the level. With no link it has no partner."
SENT_TIP = "Sent in: it closed in from out of reach, got its turn in a group, or Link just dropped his guard."
# The changes between an enemy's states, from its own brain graph: kit/brain_rounds.json (written by experiments/brain_rounds.py from the graph nodes
# that set the next state; tasks/ENEMY_AI_PATTERNS.md Q5). Only the changes between the five states the page draws as a round are in it. The game's
# graph decides them: not editable here.
_rounds = None


def rounds():
    global _rounds
    if _rounds is None:
        import json
        import os
        try:
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit", "brain_rounds.json"), encoding="utf-8") as f: _rounds = json.load(f)
        except (OSError, ValueError): _rounds = {}
    return _rounds


MAIN = "Normally"      # (a state's own list: what it does when no special moment applies)
SLOTS = {"": "", "ReturnFromDamage": "When hit", "ReturnFromQuickGuard": "When Link blocks it", "ReturnFromGuard": "After it blocks",
         "CoopAlly": "Partner attacking", "CoopAllyAttack": "Partner attacking", "InaccessibleToTarget": "Can't reach Link",
         "CloseRangeAttack": "Up close", "RangeAttack": "At range", "MiddleRange": "Middle range", "TimeOutAttack": "Waited too long",
         "GuardContinueCounter": "After blocking a while", "LowLifeStart": "Health gets low", "SecondHalf": "Second half",
         "Crouch": "While crouched", "Avoid": "Dodging", "Step": "Stepping", "BackLayer": "From the back row", "RangeKeepMove": "Keeping its distance"}
MOVES = {"BackFlip": "Back flip", "BackStep": "Back step", "BasicAttack": "Attack", "Charge": "Charge up", "ChargeAttack": "Charged attack",
         "ConsecutiveAttack": "Combo", "Entrust": "Hand over to partner", "Flee": "Run away", "Fly": "Fly", "Jump": "Jump", "JumpAttack": "Jump attack",
         "JumpOut": "Jump out", "LargeAttack": "Big attack", "LockOnWait": "Wait, watching Link", "OrderAttack": "Signal partner to attack", "Parry": "Parry",
         "PreparatoryOperation01": "Set-up step 1", "PreparatoryOperation02": "Set-up step 2", "PreparatoryOperation03": "Set-up step 3", "Provoke": "Taunt",
         "RangedAttack": "Ranged attack", "Reaction": "React", "Rolling": "Roll", "Run": "Run", "RushAttack": "Rush attack", "SideStep": "Side step",
         "SpecialAttack01": "Special attack", "SpinAttack": "Spin attack", "Stop": "Stop", "Strafe": "Circle Link", "Turn": "Turn to Link", "Uproar": "Roar",
         "Wait": "Wait", "Walk": "Walk", "Warp": "Warp"}
# (an enemy's own words for its moves, where the game's files or a look in the game say more: the Stalfos's from its action graph and cards AI2 and AI3)
# a move as part of a sentence ("steps back", "runs in"): what a plan `says`
DO = {"BackFlip": "back flips", "BackStep": "steps back", "BasicAttack": "attacks", "Charge": "charges up", "ChargeAttack": "does a charged attack",
      "ConsecutiveAttack": "does a combo", "Entrust": "hands over to its partner", "Flee": "runs away", "Fly": "flies", "Jump": "jumps",
      "JumpAttack": "does a jump attack", "JumpOut": "jumps out", "LargeAttack": "does a big attack", "LockOnWait": "waits, watching Link",
      "OrderAttack": "signals its partner to attack", "Parry": "parries", "PreparatoryOperation01": "does set-up step 1",
      "PreparatoryOperation02": "does set-up step 2", "PreparatoryOperation03": "does set-up step 3", "Provoke": "taunts", "RangedAttack": "attacks from range",
      "Reaction": "reacts", "Rolling": "rolls", "Run": "runs in", "RushAttack": "rushes in to attack", "SideStep": "side steps",
      "SpecialAttack01": "does a special attack", "SpinAttack": "does a spin attack", "Stop": "stops", "Strafe": "circles Link", "Turn": "turns to Link",
      "Uproar": "roars", "Wait": "waits", "Walk": "walks", "Warp": "warps"}
OWN_DO = {"Enemy_Stalfos": {"BasicAttack": "slashes", "JumpAttack": "jump slashes", "ConsecutiveAttack": "does its combo", "PreparatoryOperation01": "calls its partner",
                            "PreparatoryOperation02": "ends the group attack", "PreparatoryOperation03": "sets the group camera"}}
INNER = {"BBBool", "BBEnum", "BBS32", "GeneralCounter", "GameDataInt", "ShootableRest"}      # (checks of the game's own memory: folded away on the page)
OWN = {"Enemy_Stalfos": {"BasicAttack": "Slash", "JumpAttack": "Jump slash", "Provoke": "Taunt (shield bang)", "PreparatoryOperation01": "Call partner",
                         "PreparatoryOperation02": "End group attack", "PreparatoryOperation03": "Group attack camera"}}
VARS = {"": "", "Chance": "", "Left": "left", "Right": "right", "Quick": "quick", "Long": "long", "Auto": "", "RightHand": "right hand", "RightHand_Weak": "right hand, weak",
        "CutBack": "cut back", "Side": "from the side", "EarlyCancel": "cut short", "DoubleAttack": "double", "Coop": "with partner", "PreAttack": "before attacking",
        "Crouch": "crouched", "CrouchFast": "crouched, fast", "Straight": "straight", "AfterRush": "after a rush"}
ATTACK = re.compile(r"Attack|^Charge$")
OPS = {"LessThan": "below", "LessThanOrEqualTo": "at or below", "GreaterThan": "above", "GreaterThanOrEqualTo": "at or above", "Equal": "at"}


def name_of(v):
    """a hashed name as its word, or None"""
    return _BY_HASH.get(int(v)) if isinstance(v, int) and not isinstance(v, bool) else (v if isinstance(v, str) else None)


def words(camel):
    """`GuardContinueCounter` -> `Guard continue counter`"""
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|_", " ", str(camel)).strip()
    return s[:1].upper() + s[1:].lower() if s else ""


def _n(x):
    return ("%g" % round(float(x), 2))


def move_label(base, verb, var=""):
    own = next((m for k, m in OWN.items() if base.startswith(k)), {})
    label = own.get(verb) or MOVES.get(verb) or (words(verb) if verb else "A move the files do not name")
    extra = VARS.get(var, words(var).lower() if var else "")
    return f"{label} ({extra})" if extra else label


def _side(angle):
    a = float(angle) % 360
    return "ahead" if a < 45 or a >= 315 else "on its right" if a < 135 else "behind" if a < 225 else "on its left"


def _check(c):
    """one of the game's checks as {"text": a few plain words, "kind": what it is about (the page's icon)}.
    kind: "distance" | "space" (room round it, a clear path) | "facing" | "partner" | "link" (what Link is doing) | "mode" | "timer" | "health" | "other".
    FROM THE FILES: its kind and numbers. A GUESS (from the names and where the Stalfos uses them): that TargetLOS with an angle is "room that way" (a back
    step asks 180, a side step 90 / 270), that the far flag turns within into beyond."""
    t = str(c.get("$type", "")).replace("game__bsa__ActionVerbPickCondition", "").replace("game__bsa__Condition", "")
    g = c.get

    def out(kind, text, tip=None): return {"text": text, "kind": kind, **({"tip": tip} if tip else {}), **({"inner": True} if t in INNER else {})}
    if t == "Distance": return out("distance", f"Link {'beyond' if g('IsUseFarDistance') else 'within'} {_n(g('Distance', 0))} m")
    if t == "CoopAllyStandbyPos":      # (the distance to a waiting spot behind the partner, not to the partner: ENEMY_AI_PATTERNS 4.4)
        return out("partner", f"partner's waiting spot {'beyond' if g('IsUseFarDistance') else 'within'} {_n(g('Distance', 0))} m", PARTNER_TIP)
    if t == "Angle": return out("facing", f"turned over {_n(g('Angle', 0))}° away" if g("IsUseFarAngle") else f"facing Link (±{_n(g('Angle', 0))}°)")
    if t == "TargetLOS":
        if g("IsCalcTargetDist"): return out("space", "clear path to Link" if g("IsOK", True) else "path to Link blocked")
        ang, dist = float(g("Angle", 0)), float(g("Dist", 0))
        if dist > 30 >= ang: ang, dist = dist, ang      # (one Stalfos plan has the two the wrong way round in the game's own file: Angle 2.5, Dist 180)
        return out("space", f"{'' if g('IsOK', True) else 'under '}{_n(dist)} m free {_side(ang)}")
    if t == "LOS": return out("space", f"{'no ' if g('IsOK', True) else ''}enemy {_side(g('Angle', 0))} ({_n(g('Dist', 0))} m)")
    if t == "TargetIsBehind":
        who = "partner" if name_of(g("TargetSlot")) == "BattlingAlly" else "Link"
        return out("partner" if who == "partner" else "link", f"{who} {'not ' if g('IsInvertResult') else ''}behind it ({_n(g('AngleMin', 0))}–{_n(g('AngleMax', 180))}°)",
                   PARTNER_TIP if who == "partner" else None)
    if t == "Target":
        who = "partner" if name_of(g("TargetSlot")) == "BattlingAlly" else "Link"
        kind, tip = ("partner", PARTNER_TIP) if who == "partner" else ("link", None)
        if g("IsInvalidTargetSlot"): return out(kind, "no partner" if who == "partner" else "no target", tip)
        if g("CheckIsForbidAttackPermission"): return out(kind, f"{who} {'can' if g('IsNegativeForbidAttack') else 'cannot'} be attacked", tip)
        if g("CheckActionVerbAttributes"):
            a = g("ActionVerbAttributes")
            what = DOING.get(name_of(a)) or DOING.get(int(a) if isinstance(a, int) and not isinstance(a, bool) else None) or "in an unnamed state"
            return out(kind, f"{who} {'not ' if g('IsNegativeActionVerbAttributes') else ''}{what}", tip)
        return out(kind, f"{who} is there", tip)
    if t == "SwiftAttack": return out("mode", "sent in to attack" if g("IsSwiftAttacking") else "not sent in", SENT_TIP)
    if t == "GeneralCounter": return out("timer", f"timer {'over' if g('IsEnded', True) else 'running'}: {words(str(g('Key', '')).split('_', 1)[-1]).lower()}")
    if t == "Life": return out("health", f"health {OPS.get(name_of(g('CompareOperator')) or '', 'compared with')} {_n(g('LifePercent', 0))}%")
    if t == "MeleeBattlePermission": return out("mode", "its turn to attack" if g("HasMeleeBattlePermission", True) else "not its turn to attack")
    if t == "IsInsideUserPerception": return out("link", "senses Link")
    if t == "BBBool": return out("mode", f"{words(str(g('BBName', '')).split('_', 1)[-1]).lower()}: {'on' if g('BBCondition') else 'off'}")
    if t == "BBEnum": return out("mode", f"phase {'is' if g('IsCompareEqual') else 'is not'} {g('BBCondition')}")
    if t == "BBS32": return out("mode", f"{words(str(g('BBName', '')).split('_', 1)[-1]).lower()} {OPS.get(name_of(g('CompareOperator')) or '', 'compared with')} {g('BBCondition')}")
    if t == "ShootableRest": return out("other", f"{'under' if g('IsInverse') else 'at least'} {g('Num')} {words(g('Key', '')).lower()} shots left")
    if t == "GameDataInt": return out("other", f"{words(str(g('GameDataName', '')).split('_')[-1]).lower()} {'is' if g('TrueIfMatchTargetValue') else 'is not'} {g('TargetValue')}")
    return out("other", words(t).lower() or "an unnamed check")


# (a signal first: OrderAttack tells the partner to attack, it is not a hit of its own)
KINDS = (("signal", re.compile(r"^(Entrust|OrderAttack|PreparatoryOperation\d+|Reaction|Parry)$")), ("attack", re.compile(r"Attack|^Charge$")),
         ("step", re.compile(r"^(BackStep|SideStep|Jump|JumpOut|BackFlip|Rolling)$")), ("move", re.compile(r"^(Run|Walk|Strafe|Fly|Flee|Warp)$")),
         ("wait", re.compile(r"^(Wait|LockOnWait|Stop)$")), ("turn", re.compile(r"^Turn$")), ("taunt", re.compile(r"^(Provoke|Uproar)$")))
# what a step does when its own start checks fail (the game's `ExecModeOnStartFailed`, three names found by their hashes; counted over every list in
# tasks/ENEMY_AI.md section 8): the step is skipped, the plan ends there, or it does its fallback move (`AltActionVerb`)
ELSE = {"DoNextAction": "skip", "SuccessEnd": "end", "OtherActionVerb": "other"}


def does(base, a):
    """a step as part of a sentence: "steps back", "runs to 3 m", "side steps left" (the step `a` of the game's list, for the enemy `base`)"""
    verb, var = name_of(a.get("ActionVerb")), a.get("ActionVerbVariation") or ""
    own = next((m for k, m in OWN_DO.items() if base.startswith(k)), {})
    text = own.get(verb) or DO.get(verb) or (words(verb).lower() if verb else "does a move the files do not name")
    if verb in ("Run", "Walk"):      # (how far: its own end check on the distance to Link)
        d = next((x for x in a.get("EndCondition") or [] if str(x.get("$type", "")).endswith("ConditionDistance")), None)
        go = "runs" if verb == "Run" else "walks"
        if d is not None: text = f"{go} until Link is {_n(d.get('Distance', 0))} m away" if d.get("IsUseFarDistance") else f"{go} to {_n(d.get('Distance', 0))} m"
    if verb == "Turn" and var == "Quick": return "turns quickly to Link"
    extra = VARS.get(var, words(var).lower() if var else "")
    return f"{text} {extra}" if extra and verb in ("SideStep", "Walk") and not text.endswith(" m") and "until" not in text else text


def clause(text):
    """a check's few words as part of a sentence after "If": "2.5 m free behind" -> "it has 2.5 m free behind", "Link within 3 m" -> "Link is within 3 m" """
    t = text
    if t[:1].isdigit() or t.startswith("under "): return "it has " + t
    if t.startswith("no partner"): return "it has " + t
    if t.startswith(("sent in", "not sent in", "facing ", "turned ")): return "it is " + t
    if t.startswith("no enemy"): return "there is " + t
    if t.startswith("enemy "): return "there is an " + t
    if t.startswith("health "): return "its health is " + t[len("health "):]
    if t.startswith("senses "): return "it " + t
    if t.startswith(("its turn", "not its turn")): return "it is " + t
    for who, lead in (("Link ", "Link "), ("partner's waiting spot ", "its partner's waiting spot "), ("partner ", "its partner ")):
        if t.startswith(who):
            rest = t[len(who):]
            return lead + (rest if rest.split(" ", 1)[0] in ("can", "cannot", "is") else "is " + rest)
    return t


def sentence(parts):
    """["steps back", "steps back", "runs to 3 m", "slashes"] -> "Steps back twice, runs to 3 m, then slashes" """
    runs = []
    for x in parts:
        if runs and runs[-1][0] == x: runs[-1][1] += 1
        else: runs.append([x, 1])
    said = [x if n == 1 else f"{x} twice" if n == 2 else f"{x} {n} times" for x, n in runs]
    if not said: return "Nothing"
    text = said[0] if len(said) == 1 else ", ".join(said[:-1]) + ", then " + said[-1]
    return text[:1].upper() + text[1:]


def move_kind(verb):
    """what sort of move it is, for the page's icon: attack | step | move | wait | turn | taunt | signal | other"""
    return next((k for k, rx in KINDS if verb and rx.search(verb)), "other")


def _actor(game, actor):
    fl = enemyset._files(game, actor)
    comps = enemyset._components(fl, actor)[0] if fl else None
    return fl, comps


def view(game, actor, ai=None):
    fl, comps = _actor(game, actor)
    if not comps: return {"type": actor, "ok": False, "why": NOT_ENEMY}
    ch = enemyai.chain(fl, comps)
    if ch is None or not ch["pickers"]: return {"type": actor, "ok": False, "why": NOT_LISTS if comps.get("BSARef") else NOT_ENEMY}
    spec = enemyai.normal(ai) if ai else None
    # the game's own plans, kept beside the edited ones: an edit changes a plan's moves in place or leaves the plan out of its list (enemyai._edit)
    own = {p: [(c, None) for c in root.get("ActionVerbContainers") or []] for p, (_, root, _) in ch["pickers"].items()}
    # (each step of the game's own plans by itself: its place and its move, so a step the edits cut is told from one they changed)
    step0 = {id(a): (j, name_of(a.get("ActionVerb")), a.get("ActionVerbVariation") or "") for cs in own.values() for c, _ in cs for j, a in enumerate(c.get("ActionList") or [])}
    weight0 = {id(c): round(float(c.get("RandomWeight", 0)), 3) for cs in own.values() for c, _ in cs}
    # what the Difficulty dials can do here, read from the game's own lists before anything changes
    face_can = any((enemyai._first_attack(c) or 0) > 0 and any(int(a.get("ActionVerb", 0)) == enemyai.mm3("BackStep") for a in c["ActionList"][:enemyai._first_attack(c)])
                   for cs in own.values() for c, _ in cs)
    try: counter_at = enemyai.counter_plan(fl, ch, 1)[2]
    except ValueError: counter_at = None
    main_path = enemyai.main_list(fl, ch)
    lists_spec = {k: v for k, v in (spec or {}).items() if k in enemyai.LISTS}
    changed = sum(enemyai._edit(ch, lists_spec, fl).values()) if lists_spec else 0
    own_pauses = enemyai.pauses(fl, comps)
    if spec and "pace" in spec:
        if own_pauses is None: raise ValueError(enemyai.NO_PACE)
        changed += 1
    kept = {p: {id(c) for c in root.get("ActionVerbContainers") or []} for p, (_, root, _) in ch["pickers"].items()}

    def plan(p, i, c, was):
        steps = []
        for a in c.get("ActionList") or []:
            j0, verb0, var0 = step0.get(id(a), (None, None, None))
            verb, var = name_of(a.get("ActionVerb")), a.get("ActionVerbVariation") or ""
            st = {"j": j0, "move": verb or "", "var": var, "label": move_label(actor, verb, var), "attack": move_kind(verb) == "attack", "kind": move_kind(verb), "does": does(actor, a),
                  "if": [_check(x) for x in a.get("StartCondition") or []], "until": [_check(x) for x in a.get("EndCondition") or []]}
            if j0 is not None and (verb, var) != (verb0, var0): st["was"] = move_label(actor, verb0, var0)
            alt = name_of(a.get("AltActionVerb"))
            if st["if"]:      # (a step with start checks: what it does when they fail)
                mode = ELSE.get(name_of(a.get("ExecModeOnStartFailed")) or "", "skip")
                if mode == "other" and (not alt or alt == "None"): mode = "skip"
                st["else"] = mode
                if mode == "other": st["alt"] = move_label(actor, alt, a.get("AltActionVerbVariation") or "")
            limit = float(a.get("TimeoutTime", -1))
            if limit > 0: st["limit"] = round(limit, 2)      # (the game's own number; its unit is not known)
            steps.append(st)
        n = len(own[p])
        out = {"i": i, "weight": round(float(c.get("RandomWeight", 0)), 3), "boost": round(float(c.get("AddWeightOnNotPicked", 0)), 3),
               "first": bool(c.get("IsFirstPick")), "nochain": bool(c.get("IsNoChain")), "chain": int(c.get("ChainPermissionNum", 1)),
               "checks": [_check(x) for x in c.get("PickConditions") or []], "steps": steps}
        hits = list(dict.fromkeys(s["label"] for s in steps if s["attack"]))      # (what the plan is for: its attacks in order, each once)
        out["name"] = ", then ".join(hits) if hits else "No attack"
        out["says"] = sentence([s["does"] for s in steps])
        seen_ = [x["text"] for x in out["checks"] if not x.get("inner")]
        out["when"] = ("If " + " and ".join(clause(x) for x in seen_)) if seen_ else ("Any time" if not out["checks"] else "If the game's own checks pass")
        out["inner"] = len(out["checks"]) - len(seen_)
        if id(c) not in weight0: out["added"] = True      # (a plan the edits add: the counter-attack)
        elif out["weight"] != weight0[id(c)]: out["was_weight"] = weight0[id(c)]
        if out["weight"] == 0 and out["boost"] == 0: out["never"] = True
        elif out["weight"] <= 0.01 and not out["checks"] and i == n - 1 and n > 1: out["fallback"] = True
        if id(c) not in kept[p]: out["removed"] = True
        return out

    def plans_of(src):
        """the plans of the list at `src`: the game's own in their order (one the edits took out still shown), then any the edits add"""
        mine = {id(c) for c, _ in own[src]}
        return [plan(src, i, c, None) for i, (c, _) in enumerate(own[src])] + \
               [plan(src, len(own[src]) + k, c, None) for k, c in enumerate(x for x in ch["pickers"][src][1].get("ActionVerbContainers") or [] if id(x) not in mine)]

    def gist(plans):
        """what a list mostly does, in a few words: its two likeliest plans that need no partner (those need a linked pair)"""
        live = [q for q in plans if not q.get("removed") and not q.get("never")]
        live.sort(key=lambda q: (any(x["kind"] == "partner" for x in q["checks"]), -q["weight"]))
        said = list(dict.fromkeys(q["says"] for q in live))[:2]
        return said[0] if len(said) == 1 else (said[0] + ", or " + said[1][:1].lower() + said[1][1:]) if said else "Nothing"

    def lender(q):
        """the list whose plans `q` uses: itself, or (a list with no plans of its own) the one it sits on"""
        src, hops = q, 0
        while "ActionVerbContainers" not in ch["pickers"][src][1] and hops < 6:
            up = enemyai._bg(ch["pickers"][src][1].get("$parent"))
            if not up or up not in ch["pickers"]: break
            src, hops = up, hops + 1
        return src

    lists, states, seen, mains = [], [], {}, {}

    def named(key, slot, sid, form):
        """a list's name on the page: when it is used ("When hit"); "Main" for a state's first own list; a later own list (a boss's blocks each have
        one, chosen by the block's checks) by the last part of its file's name ("Weapon attack")"""
        if slot: return SLOTS.get(slot, words(slot))
        last = key.rsplit("_", 1)[-1]
        if last in SLOTS and last: return SLOTS[last]      # (the Wolfos's only list is ..._LandBattle_ReturnFromGuard: what it does after it blocks, not its whole fight)
        n = mains[(sid, form)] = mains.get((sid, form), 0) + 1
        if n == 1: return MAIN
        tail = key.split("Battle_")[-1] if "Battle_" in key else key.rsplit("_", 1)[-1]
        return words(tail) or MAIN
    sched = byml.read(fl[ch["scheduler"]])[1]
    for row in sched.get("BrainVerbs") or []:
        sid = name_of(row.get("BrainVerb")) or "#%d" % int(row.get("BrainVerb", 0))
        if sid in HIDDEN: continue
        label = STATES.get(sid) or (words(sid) if not sid.startswith("#") else "Unnamed state")
        keys = []
        forms = row.get("FormChangeActionSeqContainers")
        # (the state's own block list, then the one each of its forms swaps to: Ganon's second half, Dark Link's Berserk)
        for form, start in [(None, row.get("ActionSeqContainer"))] + (sorted(forms.items()) if isinstance(forms, dict) else []):
            p = enemyai._bg(start)
            while p and p in ch["lists"]:      # (the blocks, and those of the list it sits on)
                root = ch["lists"][p][1]
                for blk in root.get("ActionSeqs") or []:
                    more = blk.get("AddActionVerbContSelectorPaths")
                    for slot, ref in [("", blk.get("ActionVerbContainerSelectorPath"))] + (sorted(more.items()) if isinstance(more, dict) else []):
                        q = enemyai._bg(ref)
                        if not q or q not in ch["pickers"]: continue
                        key = enemyai.stem(q)
                        if key not in seen:
                            seen[key] = True
                            src = lender(q)
                            one = {"key": key, "state": sid, "label": named(key, slot, sid, form), "edit": enemyai.stem(src), "plans": plans_of(src)}
                            one["gist"] = gist(one["plans"])
                            if q == main_path:      # (the main fight list: how it usually comes in, and what it attacks with)
                                import collections
                                leads, hits = collections.Counter(), collections.Counter()
                                for pl in one["plans"]:
                                    if pl.get("removed") or pl.get("added"): continue
                                    k = next((j for j, st in enumerate(pl["steps"]) if st["attack"]), None)
                                    if k: leads[sentence([st["does"] for st in pl["steps"][:k]])] += 1
                                    for st in pl["steps"]:
                                        if st["attack"]: hits[st["label"]] += pl["weight"] or 0.001
                                top = [x for x, _ in hits.most_common(3)]
                                one["main"] = True
                                one["lead"] = leads.most_common(1)[0][0] if leads else "Comes straight in"
                                one["attacks"] = (", ".join(top[:-1]) + " or " + top[-1]) if len(top) > 1 else (top[0] if top else "No attack")
                            if form: one["form"] = FORMS.get(form, words(form))
                            if src != q: one["borrowed"] = enemyai.stem(src)
                            lists.append(one)
                        if key not in keys: keys.append(key)
                p = enemyai._bg(root.get("$parent"))
        one = {"id": sid, "label": label, "lists": keys, "note": "" if keys else "The game runs this state by itself: there are no plans to change."}
        # (a state whose block is one of the game's built-in routines: the routine is the fight, set by numbers in the block; the lists are only for moments in it)
        kinds_ = [str(blk.get("$type", "")).replace("game__bsa__ActionSeq_", "") for q in ([enemyai._bg(row.get("ActionSeqContainer"))] if enemyai._bg(row.get("ActionSeqContainer")) in ch["lists"] else [])
                  for blk in ch["lists"][q][1].get("ActionSeqs") or []]
        built = next((ROUTINES[k] for k in kinds_ if k in ROUTINES), None)
        if built and sid not in ("ReturnToHomePosition",): one["routine"] = built
        states.append(one)
    have = {s["id"] for s in states}
    names = {}      # (two lists of one state and form with the same name, a boss's blocks: the later ones are numbered)
    for l in lists:
        k = (l["state"], l.get("form"), l["label"])
        names[k] = names.get(k, 0) + 1
        if names[k] > 1: l["label"] = "%s (%d)" % (l["label"], names[k])
    own_round = rounds().get(actor)
    loop = [[a, b, w] for a, b, w in own_round or [] if a in have and b in have]
    how = "unknown" if own_round is None else "own" if loop else "none"
    moves = sorted(({"id": name_of(h), "label": move_label(actor, name_of(h)), "attack": move_kind(name_of(h)) == "attack", "kind": move_kind(name_of(h))}
                    for h in enemyai.moves(enemyai.chain(fl, comps)) if name_of(h) and name_of(h) != "None"), key=lambda m: m["label"])
    pace = {"factor": (spec or {}).get("pace", 1), "own": own_pauses} if own_pauses else None
    dials = {"face": {"can": face_can, "on": "BackStep" in ((spec or {}).get("cut") or [])},
             "counter": {"can": counter_at is not None, "level": enemyai.counter_of(spec)[0], "within": enemyai.counter_of(spec)[1] or counter_at,
                         "default": counter_at}}
    return {"type": actor, "ok": True, "states": states, "loop": loop, "round": how, "lists": lists, "moves": moves, "pace": pace, "dials": dials, "ai": spec,
            "changed": changed}


def of_piece(game, placed, options=None, ai=None):
    """the Brain of a placed piece: the game actor its answers `options` make it (oot/options.py), with the edits `ai`, or those its answers carry
    -> view(...) with "from": "piece" | "option" | None (where the edits came from)"""
    actor, src, oid = placed, ("piece" if ai else None), None
    from . import options as _opt
    g = _opt.group_of(placed)
    if g:
        try: actor = _opt.resolve(g, options or {})[0]
        except _opt.OptionError: actor = placed
        if not ai:
            chosen = {**_opt.defaults(g), **{k: v for k, v in (options or {}).items() if any(o["id"] == k for o in g["options"])}}
            for o in g["options"]:      # (the answer that changes the fight: its `maker` carries the edits)
                for x in o["values"]:
                    if x["value"] == chosen.get(o["id"]) and (x.get("maker") or {}).get("ai"): ai, src, oid = x["maker"]["ai"], "option", o["id"]
    out = view(game, actor, ai)
    out["from"] = src
    if oid: out["option"] = oid      # (the Brain sets this option back when its own edits take over)
    return out

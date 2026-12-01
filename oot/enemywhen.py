"""Enemy Triggers (a design decision, 2026-11-19: Logic Triggers for an enemy that gets hit, takes damage, is stunned, is low on health, or is hit by an attack,
without being intrusive in the mod). This is the Logic side: the enemy Whens and orders (since 2026-11-25), what each one listens for, and the two choices set on the enemy's own card
(Low health at, Hit by). The enemy side is oot/enemyreport.py: a copy of the enemy whose own AI sets a saved flag when it happens.
A wire reads that flag like any other signal (oot/signals.py): no logic module of ours runs for the enemy, it is not moved into a group, and an enemy no
wire listens to is not touched.

A report flag only ever turns on (the enemy's AI never clears it, and neither does the Logic): the wire is set off once and stays set off until Link leaves
the map, or for good when the wire stays done (the saved flag is kept, reset 8).

The choices are one per enemy: one health level and one attack. Built from the files (tasks/DAMAGE_PROBE.md for the attack numbers); not seen in the game."""

# When kind -> (label, the enemy check of oot/enemyreport.py, or None for the one its card's choice gives)
KINDS = {
    "foe_hit": ("An enemy is hit", "hit"),
    "foe_hurt": ("An enemy takes damage", "damaged"),
    "foe_stun": ("An enemy is stunned", "stunned"),
    "foe_low": ("An enemy's health is low", None),
    "foe_by": ("An enemy is hit by an attack", None),
    # (since 2026-11-25: an enemy's health at a percentage, and more. The checks of oot/enemyreport.py, seen in the game there: aware, guard
    # on the Stalfos; calm and the reactions from the files only)
    "foe_aware": ("An enemy notices Link", "aware"),
    "foe_calm": ("An enemy gives up the fight", "calm"),
    "foe_guard": ("An enemy blocks a hit", "guard"),
    "foe_react": ("An enemy reacts", None),
}

# THE WHEN'S DETAIL, per wire (since 2026-11-25): it rides in the When's `flag`, as Link's state's check does (oot/trigger.py CHECK), so every path that carries
# a flag carries it. foe_low: "hp%:P", below P % of its full life (1-99; the copy's own full life, its card's hp setting too: enemyreport hp%). foe_by: an
# attack of BY. foe_react: a reaction of REACTS. Left out on foe_low / foe_by (a wire made before): the enemy card's choice, as before
DETAIL = ("foe_low", "foe_by", "foe_react")
PCT = (1, 99, 50)      # (foe_low's percent: least, most, the editor's first)
# the reactions (enemyreport.VERB_CHECKS, but the stun and the block, which are Whens of their own): check -> words after "the <enemy>"
REACTS = {"frozen": "is frozen", "burning": "catches fire", "shocked": "is shocked", "down": "is knocked down", "smash": "is knocked flying",
          "weakpoint": "is hit on its weak point", "repelled": "makes a hit bounce off", "guardbreak": "has its guard broken"}

# THE ORDERS (since 2026-11-25: deal damage to an enemy, set its life, and so on): a Then whose target is an enemy, built as the
# order's saved flag set once each time the wire turns on (enemyreport.order: the enemy does it once and clears the flag). Then kind -> (label, the order,
# whether it takes an amount: then.amount, 1-9999 of the enemy's own life units). Seen in the game there: kill, dmg, life, full, guard_on; the rest from
# the files. Not offered: making it react (the ask did nothing in the game), a speed (no game node sets one from outside its moves)
ORDERS = {
    "foe_dmg": ("An enemy is hurt", "dmg", True),
    "foe_heal": ("An enemy is healed", "heal", True),
    "foe_life": ("An enemy's health is set", "life", True),
    "foe_full": ("An enemy's health is filled", "full", False),
    "foe_kill": ("An enemy is defeated at once", "kill", False),
    "foe_shield": ("An enemy can't be hurt", "guard_on", False),
    "foe_unshield": ("An enemy can be hurt again", "guard_off", False),
    "foe_blind": ("An enemy can't see Link", "blind", False),
    "foe_see": ("An enemy can see Link again", "see", False),
    "foe_home": ("An enemy goes home", "calm", False),
    "foe_angry": ("An enemy attacks Link", "angry", False),
}
AMOUNT = (1, 9999)

# "Low health at": answer -> (label, the share of its full health, plain note)
LOW = {
    "3q": ("Three quarters", 0.75, "Once it has lost a quarter of its health."),
    "half": ("Half", 0.5, "Once it has lost half its health."),
    "1q": ("A quarter", 0.25, "Once it has a quarter of its health left."),
}
LOW_DEFAULT = "half"

# "Hit by": answer -> (label, the enemy check: ty:<damage type> or el:<element>, plain note). The numbers: tasks/DAMAGE_PROBE.md, the player's attacks
BY = {
    "sword": ("Sword", "ty:2", "A slash of the Kokiri or Master Sword (a Deku Stick too)."),
    "bigsword": ("Biggoron Sword", "ty:3", "A slash of the two-handed sword."),
    "hammer": ("Megaton Hammer", "ty:17", "A swing of the hammer."),
    "arrow": ("Any arrow", "ty:6", "Any arrow: plain, fire, ice or light."),
    "fire": ("Fire", "el:0", "Anything with fire: a Fire Arrow, Din's Fire, a lit Deku Stick."),
    "ice": ("Ice Arrow", "el:1", "An Ice Arrow."),
    "light": ("Light Arrow", "el:10", "A Light Arrow."),
    "bomb": ("Bomb", "ty:7", "A bomb or a bombchu going off."),
    "slingshot": ("Slingshot", "ty:14", "A slingshot seed."),
    "boomerang": ("Boomerang", "ty:15", "The boomerang."),
    "hookshot": ("Hookshot", "ty:16", "The hookshot or longshot."),
    "dekunut": ("Deku Nut", "el:4", "A Deku Nut's flash."),
}
BY_DEFAULT = "sword"

ONLY_NEW = "Only used by a Logic wire"      # (the cards' notes: the choice does nothing on its own)
NO_LIFE = "The game keeps no health number for this enemy where the editor can reach it, so its health can't be told."


def is_kind(kind):
    return kind in KINDS


def life(b, lay, h):
    """the full health of the placed enemy `h`: its own number when its card changed it (oot/enemyset.py, the copy's `hp`), else the game's MaxLife. ValueError"""
    a = lay.find(h)[1]
    t = str(a["Gyaml"])
    base, key = getattr(b, "variants", {}).get(t, (t, {}))
    if isinstance(key, dict) and isinstance(key.get("hp"), (int, float)) and not isinstance(key.get("hp"), bool): return int(key["hp"])
    from . import enemyset
    f = enemyset.facts(b.game, base).get("life")
    if not f: raise ValueError(NO_LIFE)
    return int(f["default"])


def detail_ok(kind, flag):
    """the When's detail as kept (`flag`, DETAIL), None when it has none, else ChangeError-ready ValueError (plain)"""
    if kind not in DETAIL:
        if flag is not None: raise ValueError(f"'{KINDS[kind][0]}' takes no detail")
        return None
    if flag is None:
        if kind == "foe_react": raise ValueError("'An enemy reacts' needs which reaction (flag)")
        return None
    if kind == "foe_low":
        head, _, n = str(flag).partition(":")
        if head != "hp%" or not n.isdigit() or not PCT[0] <= int(n) <= PCT[1]: raise ValueError(f"'An enemy's health is low' takes hp%:P, P from {PCT[0]} to {PCT[1]}")
        return f"hp%:{int(n)}"
    if kind == "foe_by":
        if flag not in BY: raise ValueError(f"'An enemy is hit by an attack' takes one of {', '.join(BY)}")
        return flag
    if flag not in REACTS: raise ValueError(f"'An enemy reacts' takes one of {', '.join(REACTS)}")
    return flag


def amount_ok(kind, amount):
    """an order's amount as kept (ORDERS), None for an order with none, else ValueError (plain)"""
    if not ORDERS[kind][2]:
        if amount is not None: raise ValueError(f"'{ORDERS[kind][0]}' takes no amount")
        return None
    if isinstance(amount, bool) or not isinstance(amount, int) or not AMOUNT[0] <= amount <= AMOUNT[1]: raise ValueError(f"'{ORDERS[kind][0]}' takes an amount from {AMOUNT[0]} to {AMOUNT[1]}")
    return amount


def order_of(then):
    """the enemyreport order a normalized order Then gives: 'dmg:4', 'kill' ..."""
    _lab, cmd, num = ORDERS[then["kind"]]
    return f"{cmd}:{then['amount']}" if num else cmd


def check(b, lay, h, kind, detail=None):
    """the enemy check (oot/enemyreport.py `check_ok`) the When `kind` listens for on the placed enemy `h`: its detail (the When's flag) when it has one, else
    its card's choices. ValueError (plain)"""
    from . import multi
    if kind == "foe_react": return detail
    if kind == "foe_low" and detail: return detail
    if kind == "foe_by" and detail: return BY[detail][1]
    if kind == "foe_low":
        share = LOW.get(multi.state(b, lay, h, "low", LOW_DEFAULT), LOW[LOW_DEFAULT])[1]
        return f"hp:{max(1, int(life(b, lay, h) * share))}"
    if kind == "foe_by": return BY.get(multi.state(b, lay, h, "by", BY_DEFAULT), BY[BY_DEFAULT])[1]
    return KINDS[kind][1]


def options():
    """the two choices on a reporting enemy's card (oot/options.py): the editor's own keys (`maker`), read by `check`. The default answers carry none"""
    from .options import O, V
    return [O("low", "Low health at", f"When its health counts as low, for the Trigger \"An enemy's health is low\". {ONLY_NEW}.",
              [V(k, lab, note, maker=None if k == LOW_DEFAULT else {"low": k}) for k, (lab, _s, note) in LOW.items()], default=LOW_DEFAULT, proven="no"),
            O("by", "Hit by", f"Which attack sets off the Trigger \"An enemy is hit by an attack\". {ONLY_NEW}.",
              [V(k, lab, note, maker=None if k == BY_DEFAULT else {"by": k}) for k, (lab, _c, note) in BY.items()], default=BY_DEFAULT, ask="list", proven="no")]

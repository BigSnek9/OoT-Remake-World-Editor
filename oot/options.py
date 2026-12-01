"""One piece per thing, with options (MAKER.md 25): where the game has several versions or skins of one thing, the Maker shows one piece and its
versions are `options` with a one-line plain explanation each. The build picks the game actor (or placement key) that matches the chosen mix.

An option is a question with a few answers: {"id", "label", "explain", "default", "proven", "values": [{"value", "label", "explain", "requires"?, "why"?,
"blocked"?}]}. `requires` is what the piece's card also sets when this answer is picked ({option id: value}; `why` is the toast); `blocked` greys an answer
out with the reason. The kit piece carries `options`; `GET /api/pieceinfo?set=` has them in `types[<actor type>]` for every piece of a group in the set,
with `default` set to what that placed actor already is (a game Fire Keese shows Kind = Fire).

The change is the card's `tune`: {"op": "tune", "set", "hash", "values": {"options": {<option id>: <value>}}} (a value equal to the default is left out).
The build resolves the options of the piece to ONE game actor (the placement's type becomes that actor) plus the Dynamic keys of the answers that are
switches (`dyn`), through the group's table. A mix the game has no actor for is never offered: picking an answer sets the others it needs (`requires`).
Sources, all from tasks/ENEMIES.md "One piece per creature" and the game's files; nothing is in the game as a run yet (`proven` "no" unless every
actor the option reaches has been seen in the game).

Left out on purpose (the book says why): the Finale-only ReDead (belongs to the last fight), the territory options ("Stays in an area": need a marked
area piece), Wallmaster "Appears from an event" (needs a game event), the bosses and mini-bosses, the Scrubs (a scrub and its leaf are two actors and a group:
a stand-in piece, MAKER 23).
"""
from .build import ChangeError

SOURCE = "tasks/ENEMIES.md, One piece per creature, and the game's files"


class OptionError(ValueError):
    """a plain sentence: why this mix can't be built"""


def V(value, label, explain, actor=None, dyn=None, requires=None, why=None, maker=None, keep=False):
    """`maker`: {key: value} the editor's own builder reads (not a game key): the fire wall's `starts`, the trigger box's `fires` (oot/multi.py `state`).
    `keep`: this answer leaves the option's keys as the placement has them (a game piece keeps its own values; a new one has the game's normal)"""
    d = {"value": value, "label": label, "explain": explain}
    if keep: d["keep"] = True
    if maker: d["maker"] = maker
    if actor: d["actor"] = actor
    if dyn: d["dyn"] = dyn
    if requires: d["requires"] = requires
    if why: d["why"] = why
    return d


def O(oid, label, explain, values, default=None, ask=None, legacy=None, focus=None, proven=None):
    """`ask`: how the card asks it: "tick" (an off / on pair as one tick box), "list" (a drop-down), else a row of buttons.
    `legacy`: {an answer a level was saved with before this option was split: {option id: value} it is now}
    `focus`: {"slot": the moment, "on": the answer that plays it}: the option turns a Focus cutscene on or off; the editor puts a Camera piece for that moment next to
    the piece when it is turned on and takes it away when off (web/js/edit/camerapiece.js; oot/multi.py camera_piece)"""
    d = {"id": oid, "label": label, "explain": explain, "values": values, "default": default or values[0]["value"]}
    if ask: d["as"] = ask
    if legacy: d["legacy"] = legacy
    if focus: d["focus"] = focus
    if proven: d["proven"] = proven      # ("no": this option is not seen in the game even where every actor of its piece is)
    return d


def yes_no(oid, label, explain, on_label, on_explain, dyn=None, requires=None, why=None):
    """a switch: Off (the game's normal) / On"""
    return O(oid, label, explain, [V("off", "Off", "The game's normal way."), V("on", on_label, on_explain, dyn=dyn, requires=requires, why=why)])


GROUPS = {}   # piece (default actor) -> group


def group(piece, name, options, table=None, axes=(), fresh=()):
    """`table`: {tuple of the chosen values of `axes`: actor or (actor, {dyn})}; without a table one option's values carry the actor.
    `fresh`: keys a newly placed piece starts without (the game's normal). An add copies a game placement, own settings and all (oot/build.py add), so
    without this a new red Bubble would jump and see as the Bubble it was copied from while its card says Normal"""
    GROUPS[piece] = {"piece": piece, "name": name, "options": options, "table": table, "axes": tuple(axes), "fresh": tuple(fresh)}


# ---------------------------------------------------------------------------------------------------------------- the floor switch
# "Also an Armos": the game has that plate only on the stone look; on the other looks the build makes it (oot/platevariant.py: the skin's pack with the three
# bodies of the Armos plate in its controller set). Not run in game: the stone one is the game's own, the others are generated.
group("Obj_StepSwitch_A_01", "Floor Switch", [
    O("look", "Look", "How the plate looks.", [
        V("standard", "Standard", "The plate most of the temples use."),
        V("stone", "Stone", "A plate made of stone.", requires={"timer": "off"}, why="The timed plate only comes in its own look, so it went back to stays down."),
        V("gerudo", "Gerudo", "The plate of the Gerudo Training Ground.", requires={"timer": "off"}, why="The timed plate only comes in its own look, so it went back to stays down."),
        V("deku", "Deku", "The plate of the Deku Tree.", requires={"timer": "off"}, why="The timed plate only comes in its own look, so it went back to stays down.")]),
    O("presses", "What presses it", "Which things are heavy enough to press the plate.", [
        V("link", "Link and objects", "Link, or a block or pot put on it, presses it."),
        V("armos", "Also an Armos", "An Armos standing on it presses it too (on the stone look this is the game's own plate; on the others the editor makes it).")]),
    O("timer", "Stays down?", "Whether it stays pressed or pops back up.", [
        V("off", "Stays down", "Once pressed it stays pressed while something is on it."),
        V("on", "Pops back up", "It pops back up by itself after a while (this is the game's timed plate and it has its own look).",
          requires={"look": "standard"}, why="The timed plate only comes in its own look, so the look changed.")])],
    table={("standard", "link", "off"): "Obj_StepSwitch_A_01", ("stone", "link", "off"): "Obj_Stepswitch_A_03", ("gerudo", "link", "off"): "Obj_StepSwitch_A_04",
           ("deku", "link", "off"): "Obj_StepSwitch_A_05", ("stone", "armos", "off"): "Obj_Stepswitch_A_03_Amos",
           ("standard", "armos", "off"): "Obj_StepSwitch_A_01_MkA", ("gerudo", "armos", "off"): "Obj_StepSwitch_A_04_MkA", ("deku", "armos", "off"): "Obj_StepSwitch_A_05_MkA",
           ("standard", "link", "on"): ("Obj_StepSwitch_A_02", {"CountTime": 19.0}),
           ("standard", "armos", "on"): ("Obj_StepSwitch_A_02_MkA", {"CountTime": 19.0})},
    axes=("look", "presses", "timer"))

# ---------------------------------------------------------------------------------------------------------------- the creatures


# "Comes back after it's beaten" is no longer an option of each enemy: it is the one setting "When Link comes back" (`remember` "back" | "done", oot/remember.py), on every
# enemy. The game's `_AlwaysRespawn` actors are how a game placement is made to come back (they never record the kill); RESPAWN_ACTORS names them.
RESPAWN_ACTORS = {"Enemy_Amos": "Enemy_Amos_AlwaysRespawn", "Enemy_Shabom": "Enemy_Shabom_AlwaysRespawn", "Enemy_ReDead": "Enemy_ReDead_AlwaysRespawn", "Enemy_Stalfos": "Enemy_Stalfos_AlwaysRespawn"}

LENS = ("Only seen with the Lens of Truth", "Invisible until you use the Lens of Truth.")
# EVERY KIND ITS OWN TILE (a design decision, 2026-11-14): a Fire Keese, a Blue Tektite,
# a White Wolfos, a Black Iron Knuckle, a Dinolfos, each Bubble colour and the withered Deku Baba are pieces of their own (kit/kit.json), not answers of an option.
# What stays an option is a switch on ONE kind (seen with the Lens only, drops a stick, the big green Bubble). A level saved while they were options: KINDS_ONCE.
group("Enemy_Keese", "Keese", [O("lens", LENS[0], LENS[1], [V("off", "Off", "Seen normally.", actor="Enemy_Keese"),
                                                            V("on", "On", "Invisible until you use the Lens of Truth.", actor="Enemy_Keese_Truth")])])
group("Enemy_Skulltula", "Skulltula", [O("lens", LENS[0], LENS[1], [V("off", "Off", "Seen normally.", actor="Enemy_Skulltula"),
                                                                    V("on", "On", "Invisible until you use the Lens of Truth.", actor="Enemy_Skulltula_Truth")])])
group("Enemy_Skulltula_Gold", "Gold Skulltula", [
    yes_no("night", "Only there at night", "Whether it only shows up after dark.", "Night only", "Only there at night.", dyn={"Enemy_Skulltula_Gold_Nocturnal": True}),
    yes_no("popout", "Pops out when Link is near", "Whether it hides in the wall until Link is close.", "Pops out", "Hidden in the wall until Link is close.",
           dyn={"Enemy_Skulltula_Gold_AppearPopOut": True})])
group("Enemy_Dekubaba", "Deku Baba", [O("stick", "Drops a Deku Stick", "Whether it leaves a Deku Stick when cut down.", [
    V("off", "Off", "The game's normal way.", actor="Enemy_Dekubaba"), V("on", "Drops a stick", "Leaves a Deku Stick when cut down.", actor="Enemy_Dekubaba_DekuStickDrop")])])
group("Enemy_Dekubaba_Withered", "Withered Deku Baba", [O("stick", "Drops a Deku Stick", "Whether it leaves a Deku Stick when cut down.", [
    V("off", "Off", "The game's normal way.", actor="Enemy_Dekubaba_Withered"), V("on", "Drops a stick", "Leaves a Deku Stick when cut down.", actor="Enemy_Dekubaba_Withered_DekuStickDrop")])])
group("Enemy_ReDead", "ReDead", [
    yes_no("crouch", "Starts crouched", "Whether it waits crouched until Link is close.", "Crouched", "Waits crouched until Link is close.",
           dyn={"Enemy_Redead_IsInitialStateCrouching": True})])
group("Enemy_Stalfos", "Stalfos", [
    O("strength", "How strong", "Which Stalfos.", [
        V("normal", "Normal", "A skeleton swordsman.", actor="Enemy_Stalfos"),
        V("weak", "Weak", "The easy one of the Forest Temple: it hits for half as hard, and looks a little different. It fights the same way.", actor="Enemy_Stalfos_Weak"),
        V("child", "For a child", "The Spirit Temple one made for the young hero: it attacks from a little closer (2.5 m, not 3 m) and notices Link from half as far.", actor="Enemy_Stalfos_ForChild")]),
    # (ticket AI-1, the first enemy with a changed fight: the answer's `ai` is built into a copy of the Stalfos by oot/enemyai.py. Every answer is seen
    # in the game, 2026-11-16: "Only taunts" (card AI2) and "Only leaps" (card AI3), so the option is proven where its Stalfos are)
    O("fight", "How it fights", "Which attacks it uses.", [
        V("normal", "Normal", "The game's own mix of slashes, combos and leaps."),
        # (first built as a swap, slash -> leap: card AI1 looked like a normal Stalfos, as every swapped chain ran in to 3 m first. Now the slash chains are
        # taken out and the game's own leap chains are left, each backing off to about 7 m first. Seen, card AI3.)
        V("leap", "Only leaps", "It never swings its sword where it stands: it backs off and leaps at Link, as the game's own leaps do.",
          maker={"ai": {"drop": ["BasicAttack", "ConsecutiveAttack"]}}),
        # (seen 2026-11-16, card AI2: it only taunted, so a changed list of moves reaches the game)
        V("taunt", "Only taunts (test)", "Never attacks: every slash, combo and leap is swapped for its taunt. Handy to check that a changed fight reaches the game.",
          maker={"ai": {"swap": {"BasicAttack": "Provoke", "ConsecutiveAttack": "Provoke", "JumpAttack": "Provoke"}}})])])
# (young Dark Link, a design decision, 2026-11-25: his distances made closer to make up for his size. The answer's `young` is built
# into a copy of Dark Link by oot/youngdark.py: the young hero's model dressed dark, his physics and animations, Dark Link's fight at the young hero's reach)
# (2026-11-27: young Dark Link did not work well enough in the game, so for now the Young answer is not offered and a level saved
# with it builds the game's own Dark Link (`legacy`). ZMAKER_YOUNG_DARK=1 brings it back: the tests and experiments/youngdark_ingame.py set it)
YOUNG_DARK = __import__("os").environ.get("ZMAKER_YOUNG_DARK") == "1"
if YOUNG_DARK:
    group("Enemy_MiddleBoss_DarkLink", "Dark Link", [
        O("age", "Age", "Which hero he is the shadow of.", [
            V("adult", "Adult", "The game's own Dark Link: the grown hero's shadow, with a dark Master Sword and Hylian Shield."),
            V("young", "Young", "The young hero's shadow: his size, a dark Kokiri Sword and Deku Shield, and he fights from closer in (0.7 times as far), as "
              "his reach is shorter. Built from the game's own files; not tried in the game yet.", maker={"young": True})])])
else:
    group("Enemy_MiddleBoss_DarkLink", "Dark Link", [
        O("age", "Age", "Which hero he is the shadow of.", [
            V("adult", "Adult", "The game's own Dark Link: the grown hero's shadow, with a dark Master Sword and Hylian Shield.")],
          legacy={"young": {"age": "adult"}})])
# (Dead Hand's hands, a design decision, 2026-11-27: the game's own Dead Hand rules are built into the editor. He wakes his hands only when exactly this many are linked to him
# [program: ExecuteDeadHandHoldActorManagerAI 0x2686ee8; oot/units.py]; the build adds the game's own layout for the count when none are placed, and stops
# Play with a fix when the placed number is wrong. "By his life" [program, update 0x2687050]: with the key on, the number he wakes is 1 while the ratio of
# two of his values (read as his life now and his full life: the key's own name; not seen) is 1, 2 below that, all 4 below one half. With it off he
# takes 6 and wakes them by his own timer (DeadHand_HoldActorCancelSleepFrame, 1800 frames in the game's placements; how exactly: not read).)
group("Enemy_DeadHand", "Dead Hand", [
    O("hands", "Hands", "How many Hands he has. He wakes them only when he has exactly this many within 12 m of him.", [
        V("4", "4, by his life", "4 Hands, as in the Bottom of the Well. More of them rise as he gets hurt: one while he is unhurt, two once he is "
          "hurt, all four below half his life (from the game's program; not tried in the game yet).", dyn={"DeadHand_IsManageHandNumByLife": True}),
        V("6", "6", "6 Hands, as in the Shadow Temple. They don't wait for him to be hurt.", dyn={"DeadHand_IsManageHandNumByLife": False})])])
# (the Logic: the enemy Triggers' two choices, "Low health at" and "Hit by", on each enemy that can tell the Logic what happens to it: oot/enemywhen.py,
# oot/enemyreport.py KINDS)
from . import enemyreport as _enemyreport, enemywhen as _enemywhen
for _k in sorted(_enemyreport.KINDS):
    if _k in GROUPS: GROUPS[_k]["options"] = GROUPS[_k]["options"] + _enemywhen.options()
group("Enemy_Beamos", "Beamos", [O("turns", "Turns by itself", "Whether its eye sweeps round on its own (the high-place one).", [
    V("off", "No", "A statue eye that shoots a beam. It only sees what is straight in front of it, within about 6 m.", actor="Enemy_Beamos"),
    V("on", "Yes", "Sweeps its eye round on its own, and sees about 8 m. (The game sets its sweep speed and start turn on each one; the editor gives it a sweep of 40 and a start turn of 180.)",
      actor="Enemy_Beamos_For_High_Place", dyn={"RotationSpeedApf": 40.0, "InitialEyeRotationAngle": 180.0})])])
group("Enemy_Poe", "Poe", [yes_no("fade", "Fades in and out", "Whether it fades like the game's Poes (off keeps it solid).", "Fades", "Fades in and out like the game's.", dyn={"Poe_IsUseAlphaCurveParam": True})])
group("Enemy_Peahat", "Peahat", [O("carries", "Carries larvae", "Whether it lets small ones loose.", [
    V("off", "No", "A flying plant that chases Link.", actor="Enemy_Peahat"), V("on", "Yes", "Lets small ones loose.", actor="Enemy_Peahat_AircraftCarrier")])])
group("Enemy_Floormaster", "Floormaster", [
    O("lens", LENS[0], LENS[1], [V("off", "Off", "Seen normally.", actor="Enemy_Floormaster"), V("on", "On", "Invisible until you use the Lens of Truth.", actor="Enemy_Floormaster_Truth")]),
    yes_no("quick", "Appears at once", "Whether it skips its waiting.", "At once", "Skips its waiting.", dyn={"Floormaster_IsSkipWait": True}),
    yes_no("wide", "Wide sensing", "Whether it notices Link from further away.", "Wide", "Notices Link from further away.", dyn={"Floormaster_IsUseWidePerceptionRange": True})])
# THE RED BUBBLE'S AMBUSH (a design decision, 2026-11-25: on each placed one, how high it jumps and how close Link must be before it jumps
# at him). The game's own per-placement keys [files: Enemy_BubbleBase BlackboardParamTable, tasks/atlas/areas/ai_brains.md "Red Bubble lava ambush"]: on
# seeing Link it rises out (Appear) by the larger of `ApperMinHeightLimit` (3 m normal; the game's own 2.5 to 6) and Link's height, then leaps at him; it sees
# by its sight set (8 m in 45 degrees normal; the named sets are red's own CustomSightParam). Placed just under lava it waits hidden, as the game's do.
_RANGE = lambda name: {"BubbleBase_IsUseCustomPerceptionRange": True, "BubbleBase_UseCustomPerceptionRangeName": name}
group("Enemy_Bubble_Red", "Red Bubble", [
    O("jump", "Jump height", "How high it rises out before it leaps at Link. If Link stands higher, it rises to him.", [
        V("normal", "Normal", "The game's normal: 3 m. A Bubble the game placed keeps its own.", keep=True),
        V("2.5", "2.5 m", "Rises 2.5 m.", dyn={"ApperMinHeightLimit": 2.5}),
        V("4", "4 m", "Rises 4 m.", dyn={"ApperMinHeightLimit": 4.0}),
        V("5", "5 m", "Rises 5 m.", dyn={"ApperMinHeightLimit": 5.0}),
        V("6", "6 m", "Rises 6 m, the highest the game uses.", dyn={"ApperMinHeightLimit": 6.0})], ask="list", proven="no"),
    O("sees", "Jumps within", "How close Link must be before it jumps at him. It only sees about 6 m up or down.", [
        V("normal", "Normal", "The game's normal: 8 m, in front of it. A Bubble the game placed keeps its own.", keep=True),
        V("7", "7 m", "7 m, all round its front (the crater's Bubbles).", dyn=_RANGE("DeathMountainCrater")),
        V("10", "10 m", "10 m, all round its front.", dyn=_RANGE("WideLongRange")),
        V("12", "12 m", "12 m, all round its front.", dyn=_RANGE("WideLongRange_01")),
        V("14", "14 m", "14 m, but only straight ahead.", dyn=_RANGE("NarrowLongRange_01")),
        V("16", "16 m", "16 m, but only straight ahead.", dyn=_RANGE("NarrowVeryLongRange"))], ask="list", proven="no")],
    fresh=("ApperMinHeightLimit", "AppearHegihtOffset", "BubbleBase_IsUseCustomPerceptionRange", "BubbleBase_UseCustomPerceptionRangeName", "BubbleBase_IsOverFenceJump"))
group("Enemy_Bubble_Green", "Green Bubble", [O("big", "Big", "The big green one.", [
    V("off", "No", "The normal size.", actor="Enemy_Bubble_Green"), V("on", "Yes", "The big green one that follows a path.", actor="Enemy_Bubble_Green_Big")])])
group("Enemy_Guay_Fixed", "Guay", [yes_no("night", "Only at night", "Whether it only comes out after dark.", "Night only", "Only comes out after dark.", dyn={"Enemy_Guay_Nocturnal": True})])
group("Enemy_Freezard", "Freezard", [O("fixed", "Stands still", "Whether it stays a statue and only breathes frost.", [
    V("off", "No", "An ice statue that comes alive.", actor="Enemy_Freezard"), V("on", "Yes", "Stays a statue and only breathes frost.", actor="Enemy_Freezard_Fixed")])])
group("Enemy_Stinger", "Stinger", [O("under", "Underwater", "Whether it stays below the surface.", [
    V("off", "No", "A water insect.", actor="Enemy_Stinger"), V("on", "Yes", "Stays below the surface.", actor="Enemy_Stinger_UnderWater")])])
# (the Club Moblin looks nothing like the spear Moblin and does not walk a path: it is its own piece, not a Moblin option - a design decision, MAKER 29)
# (the Stalchild and the Big Stalchild are a tile each, as every kind is: oot/enemykinds.py found them, 2026-11-16. The size was an option here before
# either had a piece, so no level was ever saved with it)


# ---------------------------------------------------------------------------------------------------------------- fire walls and the trigger box (MAKER 33)
# The fire wall is turned on and off by a module the build writes (oot/multi.py): `starts` is the editor's own setting, not a key of the game's actor.
STARTS = O("starts", "Starts", "Whether it is burning when the level begins.", [
    V("on", "On", "It is burning from the start (until something turns it off).", maker={"starts": "on"}),
    V("off", "Off", "It is not there until something turns it on.", maker={"starts": "off"})])
group("Obj_FireWallPlane_A_08", "Fire Wall", [STARTS])
group("Obj_FireWall_A_01", "Fire Pillar", [
    O("size", "Size", "How wide the pillar of fire is.", [V("small", "Small", "A pillar about 1.6 m across.", actor="Obj_FireWall_A_01"),
                                                         V("large", "Large", "A pillar about 3.4 m across.", actor="Obj_FireWall_A_03")]), STARTS])
# (the Fire Temple's fire-wall segment, and the Fire Wall Row of them (one setting for the whole row: its anchor's, oot/multi.py fire_row). On, it is the game's trap: there,
# flaring as Link comes near; Off, not there until a wire turns it on. oot/multi.py FIRE_TRAP)
group("Obj_FireTemple_FireWallTrap_A_01", "Fire Wall Segment", [O("starts", "Starts", "Whether it is there when the level begins.", [
    V("on", "On", "It is there from the start, flaring up as Link comes near (until something turns it off).", maker={"starts": "on"}),
    V("off", "Off", "It is not there until something turns it on.", maker={"starts": "off"})])])
# THE DOORS (a design decision, 2026-11-13, tasks/PICKS.md: each door type its own tile, all with the same lock setting): the Deku Tree's
# stone door, Dodongo's door and Jabu-Jabu's are three tiles, each a sliding door of the game's door sets (oot/doorset.py) with the same one setting: Starts
# Unlocked / Locked (the right-click menu's "Locked" tick). Wires lock and unlock it.
DOOR_LOOKS = {"deku": "Obj_SwitchShutter_A_01", "dodongo": "Obj_DodongoCave_SwitchShutter_A_01", "jabu": "Obj_InsideJabu_Jabu_SwitchShutter_A_01"}      # (a level saved while the door was one tile with a Look: `apply_options`)
# A level saved while a kind was an option's answer (the door's Look; an enemy's kind or colour): {the type it was placed as: {option id: {answer: the kind's own type}}}
KINDS_ONCE = {
    **{t: {"look": DOOR_LOOKS} for t in DOOR_LOOKS.values()},
    "Enemy_Keese": {"kind": {"normal": "Enemy_Keese", "fire": "Enemy_Keese_Fire", "ice": "Enemy_Keese_Ice"}},
    "Enemy_Dekubaba": {"kind": {"normal": "Enemy_Dekubaba", "withered": "Enemy_Dekubaba_Withered"}},
    "Enemy_Tektite_Red": {"colour": {"red": "Enemy_Tektite_Red", "blue": "Enemy_Tektite_Blue"}},
    "Enemy_Wolfos": {"colour": {"grey": "Enemy_Wolfos", "white": "Enemy_Wolfos_White"}},
    "Enemy_IronKnuckle_Silver": {"colour": {"silver": "Enemy_IronKnuckle_Silver", "black": "Enemy_IronKnuckle_Black", "white": "Enemy_IronKnuckle_White"}},
    "Enemy_Lizalfos": {"kind": {"lizalfos": "Enemy_Lizalfos", "dinolfos": "Enemy_Dinolfos"}},
    "Enemy_Poe": {"kind": {"normal": "Enemy_Poe", "fire": "Enemy_Poe_Hyrule"}},
    "Enemy_Bubble_Red": {"colour": {"red": "Enemy_Bubble_Red", "blue": "Enemy_Bubble_Blue", "green": "Enemy_Bubble_Green", "white": "Enemy_Bubble_White"}},
}
# BARS ARE NOT A LOCK (a design decision, 2026-11-15: a door held by bars is barred, not locked; a lock is what needs a small key). The bars keep their answers' ids ("locked" / "unlocked": saved levels read the same) and are called Barred / Open. The key is its own tick:
# "Needs a small key" (the editor's own setting `needs_key`; oot/lock.py keyed_doors builds the game's chain-lock set). A door is barred by wires OR locked with a key.
def _door_starts():
    return O("starts", "Starts", "Whether bars hold it shut when the level begins.", [
        V("unlocked", "Open", "It slides open when Link walks up, until something bars it.", maker={"starts": "unlocked"}),
        V("locked", "Barred", "Barred on both sides, until something takes the bars away.", maker={"starts": "locked"})])
def _door_key():
    return O("key", "Small key", "Whether the door has chains that a Small Key opens.", [
        V("off", "No key", "No chains: it opens as its bars allow."),
        V("on", "Needs a small key", "Chains on both sides. A Small Key opens it, and the key is used up.", maker={"needs_key": "yes"}, requires={"starts": "unlocked"},
          why="A door is barred or locked with a key, not both, so its bars were taken off.")], ask="tick")
def _door_options(): return [_door_starts(), _door_key()]
group("Obj_SwitchShutter_A_01", "Deku Tree Door", _door_options())
group("Obj_DodongoCave_SwitchShutter_A_01", "Dodongo Door", _door_options())
group("Obj_InsideJabu_Jabu_SwitchShutter_A_01", "Jabu-Jabu Door", _door_options())
group("Obj_InsideGanonCastle_SwitchShutter_A_04", "Ganon's Castle Door", _door_options())      # (a design decision, 2026-11-14)
# THE BOSS DOORS (a design decision, 2026-11-20): Boss lock, a tick, on by default:
# the game's big chain lock that the Boss Key opens (oot/lock.py boss_doors, the editor's own setting `boss_lock`). Off: a plain door the bars and wires run. A door is
# barred or boss-locked, not both, so each answer takes the other off.
def _boss_starts():
    s = _door_starts()
    s["values"][1] = dict(s["values"][1], requires={"boss": "off"}, why="A door is barred or boss-locked, not both, so its boss lock was taken off.")
    return s
def _boss_lock():
    return O("boss", "Boss lock", "Whether the big chain lock that the Boss Key opens is on the door.", [
        V("off", "No lock", "No chain lock: it opens as its bars allow.", maker={"boss_lock": "off"}),
        V("on", "Boss lock", "The big chain lock. The Boss Key found in this dungeon opens it.", maker={"boss_lock": "on"}, requires={"starts": "unlocked"},
          why="A door is barred or boss-locked, not both, so its bars were taken off.")], default="on", ask="tick")
def _boss_options(): return [_boss_starts(), _boss_lock()]
group("Obj_InsideGanonCastle_SwitchShutter_A_03", "Ganon's Boss Door", _boss_options())      # (a design decision, 2026-11-14; the lock 2026-11-20)
group("Obj_ForestTemple_SwitchShutter_A_04", "Forest Boss Door", _boss_options())
group("Obj_FireTemple_SwitchShutter_A_02", "Fire Boss Door", _boss_options())
group("Obj_WaterTemple_SwitchShutter_A_04", "Water Boss Door", _boss_options())
group("Obj_ShadowTemple_SwitchShutter_A_01", "Shadow Boss Door", _boss_options())
group("Obj_SpiritTemple_SwitchShutter_A_03", "Spirit Boss Door", _boss_options())
group("Obj_ForestTemple_SwitchShutter_A_03", "Forest Temple Door", _door_options())      # (a design decision, 2026-11-17: every major dungeon door, with its frame; experiments/doors_shells_1117.py)
group("Obj_FireTemple_SwitchShutter_A_01", "Fire Temple Door", _door_options())
group("Obj_WaterTemple_SwitchShutter_A_01", "Water Temple Door", _door_options())
group("Obj_ShadowTemple_SwitchShutter_A_04", "Shadow Temple Door", _door_options())
group("Obj_SpiritTemple_SwitchShutter_A_01", "Spirit Temple Door", _door_options())
group("Obj_Well_SwitchShutter_A_01", "Well Door", _door_options())
group("Obj_IceCave_SwitchShutter_A_02", "Ice Cavern Door", _door_options())
group("Obj_Gerudo_SwitchShutter_A_04", "Training Ground Door", _door_options())
group("Obj_UnderTheGrave_SwitchShutter_A_01", "Royal Tomb Door", _door_options())
# THE HINGED DOORS (a design decision, 2026-11-24: no new kind of lock; every door can be barred or locked in its properties, exactly as the
# other doors): the sliding doors' two settings, the same answers. Barred: Link can't open it until a wire opens it (its `DoSendAttention`, the
# way the game's rooms shut their hinged doors: oot/signals.py, the door target; signals.lone_barred_doors with no wire). Needs a small key: the game's own hinged
# chain-lock set (oot/lock.py HINGED_KEY). The Shop Door: Barred only. The game's one lock for it is the Treasure Chest game's (lock.py `apply`), which counts that
# game's keys and never a dungeon's Small Key, so a tick would make a door nothing opens
def _hinged_starts():
    return O("starts", "Starts", "Whether it is shut when the level begins.", [
        V("unlocked", "Open", "Link can open it, until something shuts it.", maker={"starts": "unlocked"}),
        V("locked", "Barred", "Shut: Link can't open it until something opens it.", maker={"starts": "locked"})])
group("Obj_ForestTemple_Door_A_01", "Hinged Door", [_hinged_starts(), _door_key()])
group("Obj_FireTemple_Door_A_01", "Big Door", [_hinged_starts(), _door_key()])
group("Obj_HrlCity_Shop_Door_A_01", "Shop Door", [_hinged_starts()])
# ONE TORCH, ONE RUPEE (a design decision, 2026-11-13: one torch with look options, all working the same, lit sends a signal; one rupee
# piece with a choice of which). The Torch's kinds are the three standing torches the GAME ITSELF reads "lit" from (`ActorLogicBurnControlActor` in its
# modules; the Shadow Temple's skull candle and the Forest Temple's have classes of their own, the Well's has no "lit" output: not offered).
# THE TORCH AS A MODEL AND A TICK BOX (a design decision, 2026-11-14: a list for the torch's model in place of odd look names, and a tick for
# whether it goes out after a while or stays lit). The three were one row, Candle / Bowl / Goes out
# again; but "Goes out again" is not a look: it is the Candle's own stand (the same model, measured) as another game actor. So: Model (the stand, the
# bowl), and Goes out after a while, which only the stand has. A level saved with look "timed" reads as the stand that goes out (`legacy`).
# How long it burns is the piece's own setting (ExtinguishTime: 45 s on 24 of the game's 50, 8 s on 3, 22 s on 1; oot/rawwords.py names it).
_ONLY_STAND = "Only the standing torch comes as one that goes out"
group("Obj_CandleStick_A_02", "Torch", [
    O("look", "Model", "Which torch it is. Lighting any of them sends its signal.", [
        V("candle", "Standing torch", "A stone stand with the flame on top."),
        V("bowl", "Bowl candle", "A wide bowl on a stand.", requires={"timed": "off"}, why=_ONLY_STAND + ", so it stays lit now")],
      ask="list", legacy={"timed": {"look": "candle", "timed": "on"}}),
    O("timed", "When lit", "Whether the flame stays or dies again.", [
        V("off", "Stays lit", "Once lit it stays lit."),
        V("on", "Goes out after a while", "The flame dies after a while, and its signal with it.", requires={"look": "candle"}, why=_ONLY_STAND + ", so the model changed")],
      ask="tick")],
    table={("candle", "off"): "Obj_CandleStick_A_02", ("bowl", "off"): "Obj_SwitchCandleStick_A_02", ("candle", "on"): "Obj_CandleStick_TimeExtinguish_A_01"},
    axes=("look", "timed"))
group("Obj_Rupee_Green", "Rupee", [O("worth", "Worth", "Which rupee it is.", [
    V("green", "Green", "1 rupee.", actor="Obj_Rupee_Green"), V("blue", "Blue", "5 rupees.", actor="Obj_Rupee_Blue"),
    V("red", "Red", "20 rupees.", actor="Obj_Rupee_Red"), V("purple", "Purple", "50 rupees.", actor="Obj_Rupee_Purple")])])
# The Cave Platform (the Jabu-Jabu lift) is started by a module the build writes and travels a path the build copies (oot/appear.py): where the path ends is the
# editor's own setting. The game's own: 16.85 m straight down. On the ground "down" has nowhere to go (a design decision, 2026-11-13).
group("Obj_InsideJabu_Jabu_MoveFloor_A_01", "Cave Platform", [
    O("moves", "Moves", "Which way it goes when something starts it.", [
        V("down", "Down", "It sinks. It needs empty space under it.", maker={"moves": "down"}),
        V("up", "Up", "It rises. It needs empty space above it.", maker={"moves": "up"})]),
    O("far", "How far", "How far it goes.", [
        V("long", "Long", "About 17 m, as in Jabu-Jabu.", maker={"far": 16.85}),
        V("medium", "Medium", "About 8 m.", maker={"far": 8.0}),
        V("short", "Short", "About 4 m.", maker={"far": 4.0})])])
# Dodongo's Cavern room 1: the lava pillar and the octagon floor on it (oot/dodongo.py `travel`: the mover's TargetPosX / LinearVelX and the octagon's rail).
# From the files; not seen in the game.
group("Obj_DodongoCave_MoveFloor_A_02", "Lava Pillar", [
    O("rise", "Rise", "How far the pillar rises when something raises it. The octagon floor on it goes as high.", [
        V("full", "Full", "12.25 m, up to the floor switch's ledge, as in the game.", maker={"rise": 12.25}),
        V("high", "9 m", "Three quarters of the way.", maker={"rise": 9.0}),
        V("half", "6 m", "Half way.", maker={"rise": 6.0}),
        V("low", "3 m", "A short step up.", maker={"rise": 3.0})]),
    O("speed", "Speed", "How fast it rises.", [
        V("game", "Normal", "About 1.7 m a second, as in the game.", maker={"speed": 1.656}),
        V("slow", "Slow", "Half as fast.", maker={"speed": 0.828}),
        V("fast", "Fast", "Twice as fast.", maker={"speed": 3.312})])])
group("Obj_DodongoCave_MoveFloor_A_01", "Octagon Floor", [
    O("bob", "Bob", "How far the floor sinks into the lava and comes back up while it waits. Only the floor on the lava pillar moves.", [
        V("game", "Normal", "3.6 m, as in the game.", maker={"bob": 3.6}),
        V("small", "Small", "1.8 m.", maker={"bob": 1.8}),
        V("deep", "Deep", "5.4 m.", maker={"bob": 5.4})])])
group("Area", "Trigger Box", [
    O("fires", "Sets off", "How often walking into the box sets things off.", [
        V("once", "Once", "The first time Link walks in; it stays set off.", maker={"fires": "once"}),
        V("every", "Every time", "Every time Link walks in (and only while he is in it).", maker={"fires": "every"})])])
# the Hit Box (oot/hitbox.py): what has to hit it. Only the slingshot's name is the game's own; seen in the game: seeds, the Kokiri Sword, Link for Anything.
from . import hitbox as _hitbox
group(_hitbox.TYPE, "Hit Box", [
    O("by", "Hit by", "What has to hit the box to set things off.", [V(k, lab, note, dyn=_hitbox.dynamic(k)) for k, (lab, _n, note, _s) in _hitbox.BY.items()], ask="list")])
# the Song Spot (oot/ocarina.py): which song it listens for. The build puts it in the spot's own event (its MelodyType); the warp songs are left out (ocarina.WARP_WHY)
from . import ocarina as _ocarina
group(_ocarina.TYPE, "Song Spot", [
    O("song", "Song", "The song Link has to play standing in the box. " + _ocarina.WARP_WHY,
      [V(k, lab, note, maker={"song": k}) for k, (_m, lab, note) in _ocarina.SONGS.items()], default=_ocarina.DEFAULT, ask="list")])


# ---------------------------------------------------------------------------------------------------------------- the silver rupee gate's set
# WHICH RUPEES ARE A GATE'S (a design decision, 2026-11-14, after two gates side by side were tested: each silver rupee can be tied to a gate by hand). By default a
# rupee goes to the nearest gate; a Set (A to L) on a gate and on its rupees ties them by hand, whatever the distance. A Set on rupees alone keeps them together: they go,
# all of them, to one gate (oot/signals.py rupee_gates). `rupee_set` is the editor's own setting (oot/signals.py
# rupee_gates reads it), not a key of the game's actor.
RUPEE_SETS = "abcdefghijkl"      # (twelve, a design decision, 2026-11-15: one gate type used 6 times needs 6 sets. A set is not tied to a gate's look: any gates, any number of the same)
_GATE_SET = O("set", "Its rupees", "Which Silver Rupees open this gate.", [V("near", "The nearest ones", "The Silver Rupees nearer to this gate than to any other.")] + [
    V(x, "Set %s" % x.upper(), "Only the Silver Rupees you gave Set %s, wherever they are." % x.upper(), maker={"rupee_set": x}) for x in RUPEE_SETS], ask="list")
_RUPEE_SET = O("set", "Counts for", "Which Silver Rupee Gate this rupee opens.", [V("near", "The nearest gate", "The Silver Rupee Gate nearest to it.")] + [
    V(x, "Set %s" % x.upper(), "The gate you gave Set %s, wherever it is." % x.upper(), maker={"rupee_set": x}) for x in RUPEE_SETS], ask="list")
# THE LOOK WHEN IT OPENS (a design decision, 2026-11-15). A tick,
# on by default: every one of the game's gates has that moment (its `AllGet` starts an event requester). `open_camera` is the editor's own setting (oot/signals.py rupee_gates)
_GATE_CAMERA = O("camera", "When it opens", "Whether the camera moves over to the gate as it opens.", [
    V("off", "No camera", "The gate just goes, a moment after the last rupee.", maker={"open_camera": "off"}),
    V("on", "Focus cutscene", "The camera moves over to the gate and looks at it as it opens (once).", maker={"open_camera": "on"})], default="on", ask="tick",
    focus={"slot": "open", "on": "on"})      # (its Camera piece: the moment "open", oot/signals.py rupee_gates)
for _t in ("Obj_silverRupeeCounter", "Obj_silverRupeeCounter_02", "Obj_silverRupeeCounter_03", "Obj_silverRupeeCounter_06"): group(_t, "Silver Rupee Gate", [_GATE_SET, _GATE_CAMERA])
group("Obj_RupeeToken_Silver", "Silver Rupee", [_RUPEE_SET])


# ---------------------------------------------------------------------------------------------------------------- what a shop shelf sells
# WHAT A SHELF SELLS (a design decision, 2026-11-15: anything a shop can sell). A shelf item is its own placed piece, one game kind per thing sold (43 kinds,
# kit/shops.json, written from the game's layouts by oot/shops.py). So what a shelf sells is which kind the piece is: one list, "Sells", an answer per kind. The card
# of any shelf item (the game's own or a new one) shows what it sells now; picking another retypes the piece, and the build puts the right board under it
# (oot/shops.py fix_boards). The price shown is the kind's own (its file's BuyingPrice): a price of the user's own is not built.

def _shop_goods():
    from . import shops
    rows = shops.load()["goods"]
    if not rows: return None
    vals = []
    for r in sorted(rows, key=lambda r: (r["name"], r["actor"])):
        name = r["name"]
        price = "%d rupees" % r["price"] if r.get("price") else "no price of its own (the game gives it out another way)"
        vals.append(V(r["actor"], name, "%s: %s." % (name, price), actor=r["actor"]))
    return O("goods", "Sells", "What this shelf sells. The price is the item's own.", vals, ask="list")


_goods = _shop_goods()
if _goods: group(_goods["values"][0]["actor"], "Shop Shelf", [_goods])


# ---------------------------------------------------------------------------------------------------------------- the Deku merchant
# A DEKU MERCHANT OF ONE'S OWN (a design decision, 2026-11-15: what he sells and what he says are chosen). A Business Scrub has three settings naming what it sells and
# one naming its talk (kit/scrubs.json, read from the game's 51 by oot/scrubs.py). So: three "Sells" lists and one "Talk" list, each answer a setting. The goods
# offered are what the game's own scrubs sell plus every kind a shop shelf sells (the same family of piece: five of them the scrubs already use), the Deku Shield
# among them. A talk is one of the game's own; its words are ordinary lines, changed in the Words panel. Not seen in the game.
SCRUB_TALKS = {      # the game's talk rows in plain words (the row's name says what its scrub sells; the two "Dream" ones are the boss-rush room's)
    "Enemy_Scrub_Business_Dream_Onetime": ("One thing, sold once", "The talk of the game's scrubs that sell a single thing of any kind (a heart container, a sword, boots)."),
    "Enemy_Scrub_Business_Dream": ("A choice of three", "The talk of the game's scrubs that offer three things to pick from."),
}


def _scrub_business():
    from . import scrubs, shops
    try:
        row = scrubs.load().get("Enemy_Scrub_Business")
    except Exception:
        row = None
    if not row or not row.get("goods") or not row.get("talks"): return None
    seen, goods = set(), []
    for r in row["goods"]:
        seen.add(r["actor"])
        goods.append((r["actor"], r["name"], "%s. Sold by %d of the game's scrubs." % (r["name"], r["n"])))
    for r in sorted(shops.load()["goods"], key=lambda r: (r["name"], r["actor"])):
        if r["actor"] in seen: continue
        seen.add(r["actor"])
        goods.append((r["actor"], r["name"], "%s. A shop sells it%s; no scrub of the game's does." % (r["name"], " for %d rupees" % r["price"] if r.get("price") else "")))
    first = next((g for g in goods if g[0] == "Shop_DekuNutBundle_01"), goods[0])
    goods = [first] + sorted((g for g in goods if g is not first), key=lambda g: g[1])
    opts = []
    for i, key in enumerate(scrubs.SELLS):
        vals = [V(a, n, e, dyn={key: a}) for a, n, e in goods]
        if i: vals = [V("none", "Nothing", "Only %s to sell." % ("one thing" if i == 1 else "two things"))] + vals
        opts.append(O("sells%d" % (i + 1), "Sells" if i == 0 else "Also sells" if i == 1 else "And", "What he sells%s." % ("" if i == 0 else " as well"), vals, ask="list"))
    talks = []
    for t in row["talks"]:
        e = t["event"]
        if e in SCRUB_TALKS: name, why = SCRUB_TALKS[e]
        else:
            import re
            name = re.sub(r"([a-z])([A-Z])", r"\1 \2", e.replace("Enemy_Scrub_Business_", "").replace("_", " ")).strip()
            sold = ", ".join(next((g[1] for g in goods if g[0] == a), a) for a in (t["sells"][0] if t["sells"] else []))
            why = "One of the game's scrub talks%s." % ((": its scrub sells " + sold) if sold else "")
        talks.append(V(e, name, why, dyn={"TalkEventName": e}))
    talks.sort(key=lambda v: (v["value"] not in SCRUB_TALKS, v["value"] != "Enemy_Scrub_Business_Dream_Onetime", v["label"]))
    opts.append(O("talk", "Talk", "What he says when Link comes to buy, from the game's own talks. For words of his own, use Edit his words (right-click him, or the Text section): then this list is not used.", talks, ask="list"))
    return opts


_scrub = _scrub_business()
if _scrub: group("Enemy_Scrub_Business", "Business Scrub", _scrub)


def maker_of(g, chosen):
    """{editor key: value} of the answers `chosen` {option id: value} over the group's defaults (the `maker` entries of the picked values)"""
    c = defaults(g)
    c.update(chosen)
    out = {}
    for o in g["options"]:
        for x in o["values"]:
            if x["value"] == c[o["id"]] and x.get("maker"): out.update(x["maker"])
    return out


# ---------------------------------------------------------------------------------------------------------------- lookups
def _actors(g):
    """{actor: {option id: value}} the group reaches (the chosen values that make each actor; the switches at their first value)"""
    out = {}
    if g["table"]:
        for key, v in g["table"].items():
            act = v[0] if isinstance(v, tuple) else v
            out[act] = dict(zip(g["axes"], key))
    else:
        o = next((o for o in g["options"] if any(x.get("actor") for x in o["values"])), None)
        if o is None: out[g["piece"]] = {}   # (only switches: the actor is the piece itself)
        else:
            for x in o["values"]: out[x["actor"]] = {o["id"]: x["value"]}
    return out


def _build_index():
    idx = {}
    for g in GROUPS.values():
        g["actors"] = _actors(g)
        for a in g["actors"]: idx[a] = g
    return idx


INDEX = _build_index()
FOLDED = {}   # kit piece type -> the group's piece type, for pieces now options of another (filled by `decorate`)


def group_of(actor):
    return INDEX.get(actor)


def defaults(g):
    return {o["id"]: o["default"] for o in g["options"]}


def current(g, actor):
    """the option answers a placed `actor` of the group stands for"""
    c = defaults(g)
    c.update(g["actors"].get(actor, {}))
    return c


def _clean(o, cur, proven):
    vals = []
    for x in o["values"]:
        y = {k: x[k] for k in ("value", "label", "explain", "requires", "why") if k in x}
        vals.append(y)
    out = {"id": o["id"], "label": o["label"], "explain": o["explain"], "default": cur[o["id"]], "proven": o.get("proven", proven), "values": vals}
    for k in ("as", "legacy", "focus"):
        if k in o: out[k] = o[k]
    return out


def options_for(actor, proven_actors=()):
    """the options of the piece `actor` belongs to (the card's list; each `default` is what this actor already is), or []"""
    g = INDEX.get(actor)
    if not g: return []
    cur = current(g, actor)
    reach = set(g["actors"])
    proven = "game" if reach <= set(proven_actors) else "no"   # (an option is proven when every actor it can reach has been seen in the game)
    return [_clean(o, cur, proven) for o in g["options"]]


def resolve(g, chosen):
    """(actor, {dyn keys to set}, {dyn keys to remove}) for the answers `chosen` {option id: value} over the group's defaults, or OptionError"""
    c = defaults(g)
    chosen = dict(chosen)
    for o in g["options"]:      # (an answer from before the option was split: what it is now, under anything said since)
        now = (o.get("legacy") or {}).get(chosen.get(o["id"]))
        if now: chosen = {**now, **{k: v for k, v in chosen.items() if k != o["id"] and k not in now}}
    for k, v in chosen.items():
        o = next((o for o in g["options"] if o["id"] == k), None)
        if o is None: raise OptionError(f"{g['name']} has no option called {k}.")
        if v not in [x["value"] for x in o["values"]]: raise OptionError(f"{o['label']} can't be {v}.")
        c[k] = v
    if g["table"]:
        key = tuple(c[a] for a in g["axes"])
        if key not in g["table"]:
            raise OptionError(f"The game has no {g['name']} with that mix of options.")
        t = g["table"][key]
        actor, extra = (t[0], dict(t[1])) if isinstance(t, tuple) else (t, {})
    else:
        o = next((o for o in g["options"] if any(x.get("actor") for x in o["values"])), None)
        actor, extra = (next(x["actor"] for x in o["values"] if x["value"] == c[o["id"]]) if o else g["piece"]), {}
    on, off = dict(extra), {}
    if g["table"]:   # (a key one of the table's actors needs, such as the timed plate's CountTime, goes when another actor is picked)
        for v in g["table"].values():
            if isinstance(v, tuple):
                for k in v[1]: off[k] = True
    for o in g["options"]:
        kept = any(x.get("keep") and x["value"] == c[o["id"]] for x in o["values"])      # (an answer that keeps the placement's own keys)
        for x in o["values"]:
            for k, v in (x.get("dyn") or {}).items():
                if x["value"] == c[o["id"]]: on[k] = v
                elif not kept: off[k] = True
    for k in on: off.pop(k, None)
    return actor, on, off


def apply_options(b, lay, a, h, chosen, cid, warn, W):
    """the `options` of a `tune` on the placed piece `a`: its type becomes the matching game actor, its switches set. -> (log text, new actor type) or None
    after an error line"""
    t = str(a["Gyaml"])
    from . import enemyset, platevariant
    chosen = dict(chosen)
    legacy = chosen.pop("respawn", None)       # (an older document: "Comes back after it's beaten" is now `remember`, oot/remember.py)
    if legacy is not None:
        from . import remember
        text = remember.make_back(b, lay, a, h) if legacy == "on" else None
        if not chosen: return (f"options respawn {legacy}: now the setting 'When Link comes back'" + (f" ({text})" if text else "")), str(a["Gyaml"])
        t = str(a["Gyaml"])
    for k, kinds in KINDS_ONCE.get(t, {}).items():      # (an older document: the kind was an answer of this piece's option; each kind is its own piece now)
        if chosen.get(k) in kinds:
            a["Gyaml"] = t = kinds[chosen.pop(k)]
            chosen = {k2: v for k2, v in chosen.items() if (INDEX.get(t) and any(o["id"] == k2 for o in INDEX[t]["options"]))}      # (and only the switches that kind has)
            if not chosen: return f"options {k}: it is a {t}", t
            break
    base = enemyset.base_of(t) or t
    g = INDEX.get(base)
    if g is None:
        warn.append(W("error", "option-setting", "This object has no options.", change=cid, set=lay.id, hash=h))
        return None
    cur = current(g, base)
    want = {k: v for k, v in chosen.items()}
    # (answers that go with another: the card sets them; here a lone answer that needs another is refused with the reason)
    merged = dict(cur)
    merged.update(want)
    try:
        actor, on, off = resolve(g, merged)
    except OptionError as e:
        warn.append(W("error", "option-setting", str(e), change=cid, set=lay.id, hash=h))
        return None
    from .build import to_byml
    from . import platevariant
    mk = maker_of(g, merged)
    if mk: b.__dict__.setdefault("piece_state", {})[(lay.id, h)] = mk       # (the editor's own settings of the piece: oot/multi.state)
    if platevariant.base_of(actor): b.__dict__.setdefault("plates", {})[actor] = platevariant.base_of(actor)   # (made by the build)
    a["Gyaml"] = actor
    d = a.get("Dynamic")
    for k in off:
        if d and k in d: d.pop(k)
    if on:
        d = a.setdefault("Dynamic", {})
        for k, v in on.items(): d[k] = to_byml(v, d.get(k))
    if d is not None and not d: a.pop("Dynamic", None)
    return f"options {', '.join(f'{k}={v}' for k, v in sorted(want.items()))} -> {actor}", actor


# ---------------------------------------------------------------------------------------------------------------- the kit
def looks_for(actor):
    """[{"actor", "when": {option id: value}}]: which game actor each mix of answers makes the piece `actor` belongs to, so the editor can draw the model the answers
    lead to (a design decision, 2026-11-15). [] for a piece whose answers never change its actor"""
    g = INDEX.get(actor)
    if not g or len(g["actors"]) < 2: return []
    return [{"actor": a, "when": dict(w)} for a, w in g["actors"].items()]


def decorate(kit, proven_actors=None):
    """the kit with `options` on every piece of a group (a copy), and `foldedInto` on the kit pieces that are now an option of another piece"""
    if proven_actors is None:
        proven_actors = {p["type"] for p in kit.get("pieces", []) if p.get("proven") == "game"}
    names = {p["type"]: p["name"] for p in kit.get("pieces", [])}
    out = []
    for p in kit.get("pieces", []):
        t = p.get("type")
        g = INDEX.get(t)
        if g:
            if t == g["piece"]:
                p = dict(p, options=options_for(t, proven_actors) or p.get("options", []), looks=looks_for(t))
                if g.get("fresh"): p["dynamic"] = {**(p.get("dynamic") or {}), **{k: None for k in g["fresh"]}}      # (a null removes the copied key: the add)
            else:
                p = dict(p, foldedInto=g["piece"], foldedWhy=f"It is an option of the {g['name']} now.")
        from . import scrubtalk
        if t in scrubtalk.TALKERS and not (p.get("offers") or {}).get("text"):      # (a piece that takes its own words, the Business Scrub: the right-click menu's Edit text)
            p = dict(p, offers=dict(p.get("offers") or {}, text={"proven": "no", "talk": True}))
        out.append(p)
    return dict(kit, pieces=out)


def types_for(actors, proven_actors=()):
    """{actor type: {"options": [...]}} for the actors of a set that belong to a group (GET /api/pieceinfo `types`)"""
    return {a: {"options": options_for(a, proven_actors), "looks": looks_for(a)} for a in sorted(set(actors)) if a in INDEX}

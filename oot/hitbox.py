"""The Hit Box (a design decision, 2026-11-19: Logic Triggers for "hit by" an attack, the least intrusive way): the game's own invisible box that says when an
attack hits inside it.

The game's actor `AtHitPerceiveAreaActor` (one placed, Hyrule Castle `HyruleCastle_Static`): a box (Area shape, Scale = half size like the Trigger Box) whose
own AI (`AI/AtHitPerceiveAreaActor.root.ainb`) asks its sensor for a hit (`QueryGetSpecifiedSensorHitInfo`: IsHit, HitActorName), compares the name with
`AcceptSpecifyActorName` when `IsAcceptSpecifyActor` is on (`QueryStringIsEqual`), and sets its logic output `IsAtHit` (slot `ActorLogicAtHitPerceiveArea`).
The game's one: `AcceptSpecifyActorName` "Item_DekuSeed" (a slingshot shot at a window), `IsAtHit` -> an event.

So a When "a Hit Box is hit" needs no enemy file and no new code in the game: a level piece and the level's logic, like a switch. The box stays where it is
placed (it does not follow a moving enemy), it tells attacks apart by the name of the actor that hit it, and it does not know HP or damage.

COST (it must not run so often that it causes lag): each box is one sensor and three AI nodes, the same kind of thing as the game's
4,820 Trigger Boxes. Its sensor tracks nothing while nothing touches it (`IsSkipTrackingWhenNoHit`). The build warns past `MANY` boxes in one map.

The names for "hit by" (`BY`): only the slingshot's is the game's own. The others follow from which actor carries the attack in the files (its AttackParam:
the bomb's and the bombchu's in their Item_ packs, every arrow's in `NormalArrow`, the hookshot's in `Shootable_Hook`) or from the game's other checks
(`Item_Bomb` is what Hyrule Castle's logic watches for a bomb lying there). A wrong name never fires; "Anything" has no name to get wrong.
The swords, the Deku Stick and the hammer are the held weapons' own actors (`Weapon_*`), each with the same attack sensor (`WeaponAtk`) [files].

Seen in the game (2026-11-24, experiments/logic_ingame.py struck_seed, struck_any_seed, struck_sword_named, struck_link_still, struck_gate):
- Slingshot seeds set it off, set to Slingshot and to Anything.
- The Kokiri Sword sets off a box that takes only `Weapon_Sword_Kokiri`, swung with the blade inside it; swings from 0.4 m outside its edge did not.
- Anything counts Link himself: a box round the spot where he stood, reaching the floor, fired with no attack at all. Its sensor (`Tgt`, layer Object)
  collects `SensorHitGetObject`: Object, Player, PlayerAttack, AttackAll, ChemicalObject, CustomReceiver [files]. A box hung 0.15 m above the sand was
  walked through without firing; which of Link's sensors counts is not known.
"""

TYPE = "AtHitPerceiveAreaActor"
SOURCE_KIND = "athit"
MANY = 24      # (more Hit Boxes than this in one map: a warning. Not a measured limit: the game runs thousands of Trigger Boxes; this only catches a runaway copy)

# answer -> (label, actor name or None for anything, plain note, how sure)
BY = {
    "any": ("Anything", None, "Anything that touches it, Link too: walking into it sets it off. Pick a weapon below to count only that.", "game"),
    "slingshot": ("Slingshot", "Item_DekuSeed", "A slingshot seed. The game's own Hit Box is set to this.", "game"),
    "kokiri_sword": ("Kokiri Sword", "Weapon_Sword_Kokiri", "Young Link's sword, swung with the blade inside the box. Walking in does not count.", "game"),
    "master_sword": ("Master Sword", "Weapon_Sword_Master", "Adult Link's Master Sword. Only this sword counts.", "files"),
    "giant_knife": ("Giant's Knife", "Weapon_Sword_Giant", "The Giant's Knife. Only this sword counts.", "files"),
    "biggoron_sword": ("Biggoron's Sword", "Weapon_Sword_Biggoron", "Biggoron's Sword. Only this sword counts.", "files"),
    "deku_stick": ("Deku Stick", "Weapon_DekuStick", "A swung Deku Stick.", "files"),
    "hammer": ("Megaton Hammer", "Weapon_Hammer", "The Megaton Hammer.", "files"),
    "bomb": ("Bomb", "Item_Bomb", "A bomb going off in the box.", "guess"),
    "bombchu": ("Bombchu", "Item_Bombchu", "A bombchu going off in the box.", "guess"),
    "arrow": ("Arrow", "NormalArrow", "An arrow. This box only knows what hit it, not its fire, ice or light, so those probably count as arrows here too.", "guess"),
    "boomerang": ("Boomerang", "Item_Boomerang", "The boomerang.", "guess"),
    "hookshot": ("Hookshot", "Shootable_Hook", "The hookshot's tip (not the longshot's).", "guess"),
    "longshot": ("Longshot", "Shootable_HookLong", "The longshot's tip.", "guess"),
    "dekunut": ("Deku Nut", "Item_DekuNut", "A Deku Nut's flash.", "guess"),
}

BLOCK = {
    "floorAnchored": False, "turnAxes": "y", "type": TYPE, "unit": 2.0,
    "default": {"width": 1.5, "length": 1.5, "height": 1.5},
    "limits": {"width": [0.2, 60.0], "length": [0.2, 60.0], "height": [0.2, 60.0]},
    "scale": "scale = [width / 2, height / 2, length / 2]: the box is 2 m at scale 1 (its Scale is the HALF extent, as the game's Area) and has no picture",
    "origin": "the box's centre is its origin; it can hang anywhere (on a wall, round a target)",
    "fires": "it fires when something hits inside it: set to Anything, Link walking in counts too",
    "proven": "game", "provenNote": "the game places one (Hyrule Castle, for a slingshot shot); seen in the game as ours (seeds, the Kokiri Sword, Link for Anything)",
}


def dynamic(by):
    """the placement's Dynamic for a "hit by" answer"""
    name = BY.get(by, BY["any"])[1]
    return {"IsAcceptSpecifyActor": True, "AcceptSpecifyActorName": name} if name else {}


def too_many(n):
    """a plain warning sentence when one map has more Hit Boxes than MANY, else None"""
    if n <= MANY: return None
    return (f"This map has {n} Hit Boxes. Each one watches for hits all the time it is loaded, so keep them to the places that need one "
            f"(up to {MANY} is fine).")

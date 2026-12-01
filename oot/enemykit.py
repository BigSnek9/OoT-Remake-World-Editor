"""Kit pieces for the creatures of the enemy book (tasks/ENEMIES.md, MAKER.md 23): one piece per creature, its game versions are options
(oot/options.py, MAKER.md 25). Run once from map_editor with -X utf8 -I:   python oot\\enemykit.py        (adds the pieces kit/kit.json lacks)

Each row: (piece id, the game actor it places, name, hint, needs). `needs` are the kinds of spot the book says the actor works in (the editor turns them into
placement rules): wall, ceiling, water, sand. Every piece is `proven: "files"` and sits under "Untested" in the Maker until it has been run in the game (oot/tiers.py);
the size and box are measured from the game's model, the Dynamic block is empty (`DefaultDungeonRoomIndex` is room bookkeeping, the book says to leave it out).
Left out, with the book's reason: the Scrubs and the Stalchild (a stand-in group), the Crazy Floor Tile and the Trap Door (a group with their own slot),
Skull Kid, the Poes of the sisters, Big Poe, the tentacles (not placeable), the bosses."""
import os
import sys

if __name__ == "__main__" and __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "oot"
from . import build, kit, kitgen, level, sections
from .files import Game

PIECES = (
    ("skulltula_gold", "Enemy_Skulltula_Gold", "Gold Skulltula", "A golden spider on a wall that leaves a token.", ["wall"]),
    ("skullwalltula", "Enemy_Skullwalltula", "Skullwalltula", "A spider that crawls over walls.", ["wall"]),      # (the game's own name, 2026-11-14)
    ("gibdo", "Enemy_Gibdo", "Gibdo", "A bandaged corpse that grabs Link.", []),
    ("stalfos", "Enemy_Stalfos", "Stalfos", "A skeleton swordsman.", []),
    ("lizalfos", "Enemy_Lizalfos", "Lizalfos", "A lizard warrior.", []),
    ("poe", "Enemy_Poe", "Poe", "A ghost with a lantern.", []),
    ("peahat", "Enemy_Peahat", "Peahat", "A flying plant that chases Link.", []),
    ("peahat_larva", "Enemy_Peahat_Larva_Independent", "Peahat Larva", "A small flying larva released by a Peahat.", []),
    ("anubis", "Enemy_Anubis", "Anubis", "A fire sorcerer.", []),
    ("dodongo", "Enemy_Dodongo", "Dodongo", "A big fire-breathing lizard.", []),
    ("baby_dodongo", "Enemy_BabyDodongo", "Baby Dodongo", "A small Dodongo that explodes.", []),
    ("floormaster", "Enemy_Floormaster", "Floormaster", "A hand in the floor.", []),
    ("bubble", "Enemy_Bubble_Red", "Red Bubble", "A flaming skull.", []),
    # every kind its own tile (a design decision, 2026-11-14; oot/options.py KINDS_ONCE): they were answers of an option
    ("bubble_blue", "Enemy_Bubble_Blue", "Blue Bubble", "A cold flaming skull.", []),
    ("bubble_green", "Enemy_Bubble_Green", "Green Bubble", "A poison skull that circles.", []),
    ("bubble_white", "Enemy_Bubble_White", "White Bubble", "A spirit skull.", []),
    ("tektite_blue", "Enemy_Tektite_Blue", "Blue Tektite", "A jumpy spider that walks on water.", []),
    ("wolfos_white", "Enemy_Wolfos_White", "White Wolfos", "The white wolf of the ice caves.", []),
    ("iron_knuckle_black", "Enemy_IronKnuckle_Black", "Black Iron Knuckle", "The dark armoured giant of Ganon's Castle.", []),
    ("iron_knuckle_white", "Enemy_IronKnuckle_White", "White Iron Knuckle", "The pale armoured giant of Ganon's Castle.", []),
    ("dinolfos", "Enemy_Dinolfos", "Dinolfos", "A bigger, tougher lizard warrior.", []),
    ("poe_field", "Enemy_Poe_Hyrule", "Field Poe", "The Hyrule Field ghost that throws fire balls.", []),
    ("deku_baba_withered", "Enemy_Dekubaba_Withered", "Withered Deku Baba", "A wilted, slower snapping plant.", []),
    ("guay", "Enemy_Guay_Fixed", "Guay", "A crow that waits on its perch.", []),
    ("biri", "Enemy_Biri", "Biri", "A small floating jelly that shocks.", []),
    ("bari", "Enemy_Bari", "Bari", "A big jelly that splits into small ones.", []),
    ("shabom", "Enemy_Shabom", "Shabom", "A bubble that drifts and pops.", []),
    ("tailpasaran", "Enemy_Tailpasaran", "Tailpasaran", "An electric worm.", []),
    ("freezard", "Enemy_Freezard", "Freezard", "An ice statue that comes alive.", []),
    ("stinger", "Enemy_Stinger", "Stinger", "A water insect.", ["water"]),
    ("wallmaster", "Enemy_Wallmaster", "Wallmaster", "A hand that drops from above.", ["ceiling"]),
    ("moblin", "Enemy_Moblin", "Moblin", "A spear guard that walks a drawn path.", []),
    ("club_moblin", "Enemy_Moblin_Club", "Club Moblin", "A club guard that stands its ground.", []),
    ("gohma_egg", "Enemy_Gohma_Egg", "Gohma Egg", "An egg that hatches into a Gohma Larva.", ["wall"]),
    ("leever", "Enemy_Leever_Fixed", "Leever", "A cactus that burrows through the sand.", ["sand"]),
    ("flying_pot", "Enemy_FlyingPot_SpiritTemple", "Flying Pot", "A pot that flies at Link when he comes near.", []),
    # MAKER 35: every creature the game places gets a piece (the rest of the family is an option or a stand-in; helpers and museum models stay out: tasks/catalog/ENEMIES_GUIDE.md)
    ("iron_knuckle", "Enemy_IronKnuckle_Silver", "Iron Knuckle", "An armoured giant with an axe.", []),
    ("dead_hand", "Enemy_DeadHand", "Dead Hand", "A pale thing that reaches out of the ground.", []),
    ("dead_hand_hand", "Enemy_DeadHand_Hand", "Dead Hand's Hand", "One of the hands that grab from the ground.", []),
    ("scrub_business", "Enemy_Scrub_Business", "Business Scrub", "A scrub that pops up and spits nuts.", []),
    ("scrub_mad", "Enemy_Scrub_Mad", "Mad Scrub", "A scrub that spits nuts at Link.", []),
    ("scrub_deku", "Enemy_Scrub_Deku", "Deku Scrub", "A scrub that hides in its leaves.", []),
    ("scrub_forest_stage", "Enemy_Scrub_ForestStage", "Stage Scrub", "A scrub of the forest stage.", []),
    ("skull_kid", "Enemy_SkullKid", "Skull Kid", "A masked kid that plays tricks.", []),
    ("poe_big", "Enemy_Poe_Big", "Big Poe", "A big ghost with a lantern.", []),
    ("poe_flat", "Enemy_Poe_Flat", "Flat Poe", "A flat ghost of the Graveyard.", []),
    ("poe_sharp", "Enemy_Poe_Sharp", "Sharp Poe", "A ghost of the Graveyard.", []),
    ("poe_sister", "Enemy_Poe_Amy", "Poe Sister", "One of the four Poe sisters.", []),
    ("crazy_floor_tile", "Enemy_CrazyFloorTile", "Crazy Floor Tile", "A floor tile that jumps up at Link.", []),
    ("trap_door", "Enemy_TrickyDoor", "Trap Door", "A door that is really a monster.", []),
    ("tentacle", "Enemy_Tentacle_Green", "Parasitic Tentacle", "A tentacle that grabs from the walls.", ["wall"]),
    ("big_octo", "Enemy_MiddleBoss_BigOcto", "Big Octo", "A giant water creature.", ["water"]),
    ("dark_link", "Enemy_MiddleBoss_DarkLink", "Dark Link", "A dark copy of Link.", []),
    ("flare_dancer", "Enemy_MiddleBoss_FlareDancer", "Flare Dancer", "A dancer wrapped in fire.", []),
    ("gerudo_thief", "Enemy_MiddleBoss_GerudoThief", "Gerudo Thief", "A thief of the Gerudo.", []),
    ("nabooru", "Enemy_MiddleBoss_IronKnuckle_Nabooru", "Nabooru", "The Iron Knuckle with the Gerudo's face.", []),
    ("lizalfos_boss", "Enemy_MiddleBoss_Lizalfos", "Lizalfos Chief", "A big lizard warrior.", []),
    ("poe_meg", "Enemy_MiddleBoss_Poe_Meg", "Meg", "The Poe sister who fights back.", []),
    ("boss_gohma", "Enemy_DungeonBoss_Gohma", "Gohma", "A giant spider boss.", []),
    ("boss_dodongo", "Enemy_DungeonBoss_Dodongo", "King Dodongo", "A giant fire-breathing boss.", []),
    ("boss_barinade", "Enemy_DungeonBoss_Barinade", "Barinade", "A giant jelly boss.", []),
    ("boss_volvagia", "Enemy_DungeonBoss_Volvagia", "Volvagia", "A dragon that bursts from the floor.", []),
    ("boss_morpha", "Enemy_DungeonBoss_Morpha", "Morpha", "A water creature boss.", ["water"]),
    ("boss_bongo_bongo", "Enemy_DungeonBoss_BongoBongo", "Bongo Bongo", "A shadow boss with two hands.", []),
    ("boss_twinrova", "Enemy_DungeonBoss_Twinrova", "Twinrova", "Two witches in one fight.", []),
    ("boss_koume", "Enemy_DungeonBoss_Koume", "Koume", "The fire witch.", []),
    ("boss_kotake", "Enemy_DungeonBoss_Kotake", "Kotake", "The ice witch.", []),
    ("boss_phantom_ganon", "Enemy_DungeonBoss_PhantomGanon", "Phantom Ganon", "A ghost of Ganon on a horse.", []),
    ("boss_ganondorf", "Enemy_DungeonBoss_Ganondorf", "Ganondorf", "The King of Evil in his first fight.", []),
    ("boss_ganon", "Enemy_DungeonBoss_Ganon", "Ganon", "The beast form of Ganondorf.", []),
)
BOSSES = {"boss_gohma", "boss_dodongo", "boss_barinade", "boss_volvagia", "boss_morpha", "boss_bongo_bongo", "boss_twinrova", "boss_koume", "boss_kotake", "boss_phantom_ganon", "boss_ganondorf", "boss_ganon"}
MINIBOSSES = {"big_octo", "dark_link", "flare_dancer", "gerudo_thief", "nabooru", "lizalfos_boss", "poe_meg"}
HONEST = {"boss": "A dungeon boss. Its fight is built around its arena (doors, camera, music, a way out), so on its own it may do nothing or break. Not seen in game.",
          "miniboss": "A mini-boss. Its fight is built around its room, so on its own it may behave strangely. Not seen in game."}
NEEDS = {"shellblade": ["water"]}   # (a piece the kit already has: only its spot is added)


def make(game=None):
    """-> (new pieces, [(id, why not)])"""
    game = game or Game()
    cat = level.Catalog(game)
    idx = build.Builder(game).index
    have = {p["id"] for p in kit.load()["pieces"]}
    out, skipped = [], []
    for pid, typ, name, hint, needs in PIECES:
        if pid in have: continue
        try:
            trap = typ.startswith(sections.HAZARD_TYPES)   # (a hazard that is not a creature: the Traps section)
            p = kitgen.piece(game, cat, idx, typ, pid, name, "Enemies", hint=hint)
            p["section"] = "Traps" if trap else "Enemies"
        except ValueError as e:
            skipped.append((pid, str(e)))
            continue
        p["internalName"] = name
        p["offers"] = {"contents": {"keys": ["Drop__DropActor", "Drop__DropTable"], "proven": "files", "label": "Drops"}}
        if needs: p["needs"] = list(needs)
        if pid in BOSSES: p["kind"], p["note"] = "boss", (p.get("note", "") + " " + HONEST["boss"]).strip()
        elif pid in MINIBOSSES: p["kind"], p["note"] = "miniboss", (p.get("note", "") + " " + HONEST["miniboss"]).strip()
        out.append(p)
    return out, skipped


def main():
    pieces, skipped = make()
    print("adding", len(pieces), [p["id"] for p in pieces], "skipped", skipped)
    print("added", kitgen.add_to_kit(pieces))


if __name__ == "__main__":
    main()

"""Every item of the item list as something a chest can hold or an enemy can drop (MAKER.md 26). The list is `kit/item_list.txt` (124 names).

One table of `{id, name, group, icon, note, proven, verdict, size, ...}`; `GET /api/itemtable` serves it with the names that were folded or left out and why, and the
kit's chests and enemies carry it as `offers.contents.values` (the picker's list; a chest gets the chest actor of each item, an enemy its drop actor).

What a chest or a drop holds is one actor name in `Drop__DropActor` (tasks/ITEMS.md, from the game's files: the chest opens, spawns that actor in its "get" scene and the
actor's own pouch parts put it in Link's pouch; `GetEventName` is only the camera). A chest holds `Item_*` / `TBox_*` / `Obj_Heart_Piece` actors, a pot, plant or enemy drops `Obj_*`
ones, so rupees and ammunition have two values. This table follows ITEMS.md name by name (a test reads it: verdict, chest actor and drop actor agree), with these differences:
  - the Small Key is the dungeon's own (`Item_Dungeon_SmallKey` in a chest, `Obj_Dungeon_SmallKey` as a drop: the kit's `keys` block). Until 2026-11-14 it was the Market
    shop's `Obj_MiniGame_SmallKey`, which no dungeon door takes (it can't be used in a dungeon);
  - the Bombchu has no single pickup to drop, so a drop gives the bundle;
  - the item survey says not to offer `Item_*` key items as drops until its crate test has run; MAKER 26 says any item can be a drop, so they are offered, with the note
    "the game never drops this ... not seen" (untested).
Only the Bottle and the Keaton Mask are `proven` ("game", in a chest of ours: game test 29); the rest are "no". `seen` = the game itself puts that very actor there (38 chest values, 13 drop values, read from every
layout); `verdict` = the item survey's word: game (the game does it), note (works, read the note), try (the actor has the same parts, never placed); `size` = the chest kind the game's pattern
uses for it (only looks); `needs` = what else the player needs for it to be of use. `icon` = `UI/Tex/Icon/<icon>.bntx.zs` (None: the game has no picture file).

Folded or left out (`LEFT`, with the plain reason): the four bottle slots are one Bottle; the two trade-quest slots, the three combined Bow-and-arrow pictures, Sold Out, the Kokiri
Tunic and the plain Boots are not items; the original-icon Mirror Shield is the Mirror Shield.
"""
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

GROUPS = ("Rupees & hearts", "Ammo", "Equipment", "Items", "Upgrades", "Bottles", "Masks & trade", "Quest", "Dungeon")

# the Drop__DropActor values the game's own chests hold (every layout read, 2026-11-12) and the ones its pots, plants and enemies drop
# Seen in a chest of ours (game test 29, runs/batch_1/29_x/sheet_02.jpg): the chest opened and gave the item with its normal "You got" text. Chest only; not drops.
PROVEN_CHEST = {"Item_Bottle", "Item_Mask_Keaton"}
PROVEN_NOTE = "Seen in the game: a chest of ours gave it with its normal text."
SEEN_CHEST = {"Item_Dungeon_SmallKey", "TBox_Rupee_Red", "TBox_Rupee_Blue", "TBox_Rupee_Purple", "Item_ScrubBusinessSeed", "Item_Dungeon_Compass", "Item_Dungeon_Map",
              "TBox_Rupee_Gold", "TBox_Rupee_Green", "Obj_Heart_Piece", "Item_Dungeon_BossKey", "TBox_Shield_Deku", "Item_BombBundle_Small", "Item_BombchuBundle_Small",
              "Item_Gauntlet_Silver", "Item_Shield_Mirror", "TBox_Shield_Hylian", "TBox_ArrowBundle_Medium", "TBox_DekuNutBundle", "Item_Sword_Kokiri", "Item_GlassTruth",
              "Item_BombBag_Small", "Item_Hammer", "Item_Range_Bow", "TBox_ArrowBundle_Large", "Item_Arrow_Ice", "Item_Hookshot", "Item_HeavyBoot", "Item_Gauntlet_Gold",
              "Item_Boomerang", "Item_Range_SlingShot", "Item_DekuStickBundle_Small", "Item_HoverBoot", "Tbox_MagicJar_Large", "Item_Longshot", "TBox_ArrowBundle_Small",
              "TBox_DekuSeedBundle", "Obj_MiniGame_SmallKey"}
SEEN_DROP = {"Obj_Rupee_Green", "Obj_Rupee_Blue", "Obj_Rupee_Red", "Obj_Rupee_Purple", "Obj_Heart", "Obj_Fairy", "Obj_MagicJar_Small", "Obj_DekuStick", "Obj_DekuSeed",
             "Obj_Bomb", "Obj_ArrowBundle_Small", "Obj_Heart_Piece", "Obj_MiniGame_SmallKey"}

ITEMS = []   # filled by `item`
LEFT = []    # [{"name", "into"?, "why"}]
VERDICTS = {"game": "The game puts this very actor in chests or drops today.",
            "note": "It works the same way; read the note.",
            "try": "The actor exists with the same parts, but the game never puts it in a chest or drop: expected to work, not tried in the game yet."}


def item(iid, name, group, chest, drop, icon, verdict, note, size="small", needs="", names=()):
    """one entry. `chest` / `drop`: the actor for that use (None for `drop`: the same actor as the chest); `verdict`: the item survey's (game / note / try); `size`: the chest kind the
    game's pattern uses for it (small, large, boss: only looks); `needs`: what else the player needs for it to be of use; `names`: the list's other names it stands for"""
    if group not in GROUPS: raise ValueError(group)
    if verdict not in VERDICTS: raise ValueError(verdict)
    ITEMS.append({"id": iid, "name": name, "group": group, "chest": chest, "drop": chest if drop is None else drop, "icon": icon, "verdict": verdict, "note": note,
                  "size": size, "needs": needs, "names": [name] + list(names)})


def left(names, why, into=None):
    for n in ([names] if isinstance(names, str) else names): LEFT.append(dict({"name": n, "why": why}, **({"into": into} if into else {})))


PLAIN = "Gives the item itself."
NEVER_DROPPED = " The game never drops this from an enemy or a pot, and that has not been tried yet."
# ---------------------------------------------------------------------------------------------------------------- Rupees & hearts
item("rupee_green", "Green Rupee", "Rupees & hearts", "TBox_Rupee_Green", "Obj_Rupee_Green", "Obj_Rupee_Green", "game", "Worth 1 rupee.")
item("rupee_blue", "Blue Rupee", "Rupees & hearts", "TBox_Rupee_Blue", "Obj_Rupee_Blue", "Obj_Rupee_Blue", "game", "Worth 5 rupees.")
item("rupee_red", "Red Rupee", "Rupees & hearts", "TBox_Rupee_Red", "Obj_Rupee_Red", "Obj_Rupee_Red", "game", "Worth 20 rupees.")
item("rupee_purple", "Purple Rupee", "Rupees & hearts", "TBox_Rupee_Purple", "Obj_Rupee_Purple", "Obj_Rupee_Purple", "game", "Worth 50 rupees.")
item("rupee_gold", "Gold Rupee", "Rupees & hearts", "TBox_Rupee_Gold", "Obj_Rupee_Gold", "Obj_Rupee_Gold", "game", "Worth 200 rupees. The game puts it in chests; as a drop it exists but is never placed.")
item("rupee_silver", "Silver Rupee", "Rupees & hearts", "Obj_Rupee_Silver", "Obj_Rupee_Silver", None, "note",
     "A rupee pickup built from the green rupee's parts, with no picture and no worth in the files, so what it gives is not known. The silver rupees of the puzzle rooms are another actor, "
     "a puzzle token the room counts, and are not offered.")
item("heart", "Heart", "Rupees & hearts", "Obj_Heart", "Obj_Heart", None, "game", "Refills a little life; it is not kept. The game drops it from pots and enemies; in a chest it has not been tried yet.")
item("heart_container", "Heart Container", "Rupees & hearts", "Obj_Heart_Container", "Obj_Heart_Container", None, "note",
     "A whole new heart for good. The game places it after bosses, never in a chest.", "large")
item("heart_piece", "Piece of Heart", "Rupees & hearts", "Obj_Heart_Piece", "Obj_Heart_Piece", None, "game", "Four of them make a new heart. The game puts it in chests and on the ground.", "large")
item("magic_jar", "Magic Jar", "Rupees & hearts", "Tbox_MagicJar_Large", "Obj_MagicJar_Small", None, "game",
     "Refills magic (a chest gives the large jar, a defeated enemy the small one).")
# ---------------------------------------------------------------------------------------------------------------- Ammo
item("deku_stick", "Deku Stick", "Ammo", "Item_DekuStickBundle_Small", "Obj_DekuStick", "Item_DekuStick", "game", "A stick to burn or hit with (a chest gives a bundle, a drop one).",
     needs="Its size is capped by the stick bag.")
item("deku_nut", "Deku Nut", "Ammo", "TBox_DekuNutBundle", "Obj_DekuNut", "Item_DekuNut", "game", "Stuns enemies (a chest gives a bundle of 3).", needs="Capped by the nut bag.")
item("bomb", "Bomb", "Ammo", "Item_BombBundle_Small", "Obj_Bomb", "Item_Bomb", "game", "A chest gives a bundle; a drop gives one.", needs="A Bomb Bag to keep any.")
item("bombchu", "Bombchu", "Ammo", "Item_BombchuBundle_Small", "Item_BombchuBundle_Small", "Item_Bombchu", "game",
     "A walking bomb (a bundle). The game has no single Bombchu pickup to drop, so a drop gives the bundle too.", needs="A Bomb Bag (the Bombchu share its size).")
item("arrows", "Bundle of Arrows", "Ammo", "TBox_ArrowBundle_Small", "Obj_ArrowBundle_Small", "Item_Arrow_Normal", "game", "Arrows for the bow.", needs="The Fairy Bow and a Quiver.")
item("arrows_medium", "Bundle of Arrows (medium)", "Ammo", "TBox_ArrowBundle_Medium", "Obj_ArrowBundle_Medium", "Item_Arrow_Normal", "game", "A bigger bundle of arrows.",
     needs="The Fairy Bow and a Quiver.")
item("arrows_large", "Bundle of Arrows (large)", "Ammo", "TBox_ArrowBundle_Large", "Obj_ArrowBundle_Large", "Item_Arrow_Normal", "game", "The biggest bundle of arrows.",
     needs="The Fairy Bow and a Quiver.")
item("deku_seed", "Deku Seed", "Ammo", "TBox_DekuSeedBundle", "Obj_DekuSeed", "Item_DekuSeed", "game", "Ammo for the slingshot.", needs="The Fairy Slingshot and a Bullet Bag.")
# ---------------------------------------------------------------------------------------------------------------- Items (tools)
item("bow", "Fairy Bow", "Items", "Item_Range_Bow", None, "Weapon_Range_Bow", "game", "A bow. The arrows are separate.", "large", "Arrows and a Quiver.")
item("slingshot", "Fairy Slingshot", "Items", "Item_Range_SlingShot", None, "Weapon_Range_SlingShot", "game", "A slingshot. The seeds are separate.", "large", "Seeds and a Bullet Bag.")
item("boomerang", "Boomerang", "Items", "Item_Boomerang", None, "Item_Boomerang", "game", PLAIN, "large")
item("hookshot", "Hookshot", "Items", "Item_Hookshot", None, "Item_Hookshot", "game", "Pulls Link across to a target. It and the Longshot are separate items: giving the Longshot takes its own slot.", "large")
item("longshot", "Longshot", "Items", "Item_Longshot", None, "Item_Longshot", "game", "A longer Hookshot, its own item.", "large")
item("hammer", "Megaton Hammer", "Items", "Item_Hammer", None, "Item_Hammer", "game", "Smashes pegs and rocks.", "large")
item("lens", "Lens of Truth", "Items", "Item_GlassTruth", None, "Armor_GlassTruth", "game", "Shows what is hidden; worn like a mask while it is used.", "large", "Magic.")
item("magic_bean", "Magic Bean", "Items", "Item_MagicBean", None, "Item_MagicBean", "try", "Grows into a platform where it is planted. The game gives it through the bean seller.")
item("ocarina_fairy", "Fairy Ocarina", "Items", "Item_Ocarina_Fairy", None, "Item_Ocarina_Fairy", "try", "The game gives it in a cutscene, never from a chest. It and the Ocarina of Time share one slot.", "large")
item("ocarina_time", "Ocarina of Time", "Items", "Item_Ocarina_Time", None, "Item_Ocarina_Time", "try", "The game gives it in a cutscene, never from a chest; it is expected to replace the Fairy Ocarina.", "large")
item("arrow_fire", "Fire Arrow", "Items", "Item_Arrow_Fire", None, "Item_Arrow_Fire", "try", "Uses magic with the bow.", "large", "The Fairy Bow and magic.")
item("arrow_ice", "Ice Arrow", "Items", "Item_Arrow_Ice", None, "Item_Arrow_Ice", "game", "Uses magic with the bow.", "large", "The Fairy Bow and magic.")
item("arrow_light", "Light Arrow", "Items", "Item_Arrow_Light", None, "Item_Arrow_Light", "try", "Uses magic with the bow.", "large", "The Fairy Bow and magic.")
item("din", "Din's Fire", "Items", "Item_DinFire", None, "Item_DinFire", "try", "A spell. The game gives it through the Great Fairy, never from a chest.", "large", "Magic.")
item("farore", "Farore's Wind", "Items", "Item_FaroreWind", None, "Item_FaroreWind", "try", "A spell, as Din's Fire.", "large", "Magic.")
item("nayru", "Nayru's Love", "Items", "Item_NayruLove", None, "Item_NayruLove", "try", "A spell, as Din's Fire.", "large", "Magic.")
# ---------------------------------------------------------------------------------------------------------------- Equipment
item("sword_kokiri", "Kokiri Sword", "Equipment", "Item_Sword_Kokiri", None, "Weapon_Sword_Kokiri", "game", PLAIN, "large")
item("sword_master", "Master Sword", "Equipment", "Weapon_Sword_Master", None, "Weapon_Sword_Master", "note",
     "The remake has no pick-up item for it: this is the sword itself (the one on the pedestal), put in the chest. How a chest hands it over has not been tried yet.", "large")
item("sword_biggoron", "Biggoron's Sword", "Equipment", "Item_Sword_Biggoron", None, "Weapon_Sword_Biggoron", "try", "The big two-handed sword. Biggoron gives it in the game.", "large")
item("sword_giant", "Giant's Knife", "Equipment", "Item_Sword_Giant", None, "Weapon_Sword_Giant", "try", "The Giant's Knife (Biggoron gives it in the game).", "large")
item("sword_giant_broken", "Broken Giant's Knife", "Equipment", "Item_Sword_BrokenGiant", None, "Weapon_Sword_BrokenGiant", "try", "The broken knife (a shop sells it in the game).", "large")
item("shield_deku", "Deku Shield", "Equipment", "TBox_Shield_Deku", None, None, "game", "Burns. Link just holds it and it goes to the pouch.", "large")
item("shield_hylian", "Hylian Shield", "Equipment", "TBox_Shield_Hylian", None, None, "game", PLAIN, "large")
item("shield_mirror", "Mirror Shield", "Equipment", "Item_Shield_Mirror", None, "Weapon_Shield_Mirror", "game", "Reflects light. The remake has one picture for it.", "large",
     names=["Mirror Shield (Original Icon)"])
item("tunic_goron", "Goron Tunic", "Equipment", "Armor_Adult_Goron", None, "Armor_Adult_Goron", "try",
     "The remake has no pick-up item for it, only the tunic itself (a shop sells it). A chest holding it was never placed.", "large", "The adult form.")
item("tunic_zora", "Zora Tunic", "Equipment", "Armor_Adult_Zora", None, "Armor_Adult_Zora", "try", "As the Goron Tunic.", "large", "The adult form.")
item("boots_iron", "Iron Boots", "Equipment", "Item_HeavyBoot", None, None, "game", "Heavy: sinks and holds on in wind.", "large", "The adult form.")
item("boots_hover", "Hover Boots", "Equipment", "Item_HoverBoot", None, None, "game", "Lets Link hover for a moment.", "large", "The adult form.")
# ---------------------------------------------------------------------------------------------------------------- Upgrades (each size is its own actor; the game gives the one named)
PROG = "Progressive by separate items: this one sets the size named (and fills the bag). A smaller one after a bigger one has not been tried and may lower it."
for n, t, sz, cap in (("Bullet Bag", "BulletBag", "Small", 30), ("Bigger Bullet Bag", "BulletBag", "Medium", 40), ("Biggest Bullet Bag", "BulletBag", "Large", 50)):
    item(f"bullet_bag_{sz.lower()}", n, "Upgrades", f"Item_{t}_{sz}", None, f"Item_{t}_{sz}", "note", f"Holds {cap} seeds. {PROG}")
for n, sz, cap in (("Quiver", "Small", 30), ("Big Quiver", "Medium", 40), ("Biggest Quiver", "Large", 50)):
    item(f"quiver_{sz.lower()}", n, "Upgrades", f"Item_Quiver_{sz}", None, f"Item_Quiver_{sz}", "note", f"Holds {cap} arrows. {PROG}")
for n, sz, cap in (("Bomb Bag", "Small", 20), ("Big Bomb Bag", "Medium", 30), ("Biggest Bomb Bag", "Large", 40)):
    item(f"bomb_bag_{sz.lower()}", n, "Upgrades", f"Item_BombBag_{sz}", None, f"Item_BombBag_{sz}", "note",
         f"Holds {cap} bombs, and the Bombchu come with it. {PROG}", "large")
item("wallet_adult", "Adult's Wallet", "Upgrades", "Item_Wallet_Medium", None, "Item_Wallet_Medium", "note", "Holds 500 rupees. The child wallet (200) has no item: Link starts with it.")
item("wallet_giant", "Giant's Wallet", "Upgrades", "Item_Wallet_Large", None, "Item_Wallet_Large", "note", "Holds 1000 rupees.")
item("gauntlet_goron", "Goron's Bracelet", "Upgrades", "Item_Gauntlet_Goron", None, "Armor_Child_Gauntlet_Goron", "try", "Lifts heavier things (the child's grade).", "large", "The child form.")
item("gauntlet_silver", "Silver Gauntlets", "Upgrades", "Item_Gauntlet_Silver", None, "Armor_Adult_Gauntlet_Silver", "game", "Lifts boulders.", "large", "The adult form.")
item("gauntlet_gold", "Golden Gauntlets", "Upgrades", "Item_Gauntlet_Gold", None, "Armor_Adult_Gauntlet_Gold", "game", "Lifts the heaviest things.", "large", "The adult form.")
item("scale_silver", "Silver Scale", "Upgrades", "Item_Scale_Silver", None, "Item_Scale_Silver", "try", "Lets Link dive 6 m. The Zora diving game gives it; never from a chest.")
item("scale_gold", "Golden Scale", "Upgrades", "Item_Scale_Gold", None, "Item_Scale_Gold", "try", "Lets Link dive 9 m.")
# ---------------------------------------------------------------------------------------------------------------- Bottles
BOTTLE = "Needs a free bottle slot (Link has four); with none free it is expected to be lost, but that has not been tried."
item("bottle", "Bottle", "Bottles", "Item_Bottle", None, "Item_Bottle", "note",
     "An empty bottle. Each one you get takes the next free slot, so four of them fill the four slots; a fifth cannot be held.", names=["Bottle (#1)", "Bottle (#2)", "Bottle (#3)", "Bottle (#4)"])
item("bottle_red", "Red Potion", "Bottles", "Item_Bottle_RedPotion", None, "Item_Bottle_RedPotion", "note", "A bottle of red potion: refills life. " + BOTTLE)
item("bottle_green", "Green Potion", "Bottles", "Item_Bottle_GreenPotion", None, "Item_Bottle_GreenPotion", "note", "A bottle of green potion: refills magic. " + BOTTLE)
item("bottle_blue", "Blue Potion", "Bottles", "Item_Bottle_BluePotion", None, "Item_Bottle_BluePotion", "note", "A bottle of blue potion: refills both. " + BOTTLE)
item("bottle_milk", "Lon Lon Milk", "Bottles", "Item_Bottle_Milk", None, "Item_Bottle_Milk", "note", "A bottle of milk. " + BOTTLE)
item("bottle_milk_half", "Lon Lon Milk (Half Bottle)", "Bottles", "Item_Bottle_HalfMilk", None, "Item_Bottle_HalfMilk", "note", "A half bottle of milk. " + BOTTLE)
item("bottle_fairy", "Fairy in a Bottle", "Bottles", "Item_Bottle_Fairy", None, "Item_Bottle_Fairy", "note",
     "A bottled fairy that brings Link back. (A free fairy that flies out and heals is another thing, the Fairy of pots and grass.) " + BOTTLE, names=["Fairy"])
item("bottle_fish", "Fish", "Bottles", "Item_Bottle_Fish", None, "Item_Bottle_Fish", "note", "A fish in a bottle. " + BOTTLE)
item("bottle_bug", "Bug", "Bottles", "Item_Bottle_Bug", None, "Item_Bottle_Bug", "note", "Bugs in a bottle (not the crawling bug that grass drops). " + BOTTLE)
item("bottle_bluefire", "Blue Fire", "Bottles", "Item_Bottle_BlueFire", None, "Item_Bottle_BlueFire", "note", "Melts red ice. " + BOTTLE)
item("bottle_poe", "Poe Soul", "Bottles", "Item_Bottle_Poe", None, "Item_Bottle_Poe", "note", "A Poe in a bottle. " + BOTTLE)
item("bottle_bigpoe", "Big Poe Soul", "Bottles", "Item_Bottle_BigPoe", None, "Item_Bottle_BigPoe", "note", "A Big Poe in a bottle. " + BOTTLE)
item("bottle_letter", "Letter", "Bottles", "Item_Bottle_Letter", None, "Item_Bottle_Letter", "note", "Ruto's Letter, in a bottle. " + BOTTLE)
# ---------------------------------------------------------------------------------------------------------------- Masks & trade
for iid, n, t in (("keaton", "Keaton Mask", "Keaton"), ("skull", "Skull Mask", "Skull"), ("spooky", "Spooky Mask", "Spooky"), ("bunny", "Bunny Hood", "Bunny"),
                  ("truth", "Mask of Truth", "Truth"), ("goron", "Goron Mask", "Goron"), ("zora", "Zora Mask", "Zora"), ("gerudo", "Gerudo Mask", "Gerudo")):
    item(f"mask_{iid}", n, "Masks & trade", f"Item_Mask_{t}", None, f"Armor_Child_Mask_{t}", "try", "A mask to wear. The mask shop sells it; the game never puts one in a chest.",
         needs="The child form (masks are child-only).")
TRADE = "A trading-quest item; the chain runs on flags in the people's talk, not on the item."
item("weird_egg", "Weird Egg", "Masks & trade", "Item_WeirdEgg", None, "Item_WeirdEgg", "try", "The egg of the trading quest. " + TRADE)
item("cucco", "Cucco", "Masks & trade", "Item_AlarmCucco", None, "Item_AlarmCucco", "try", "The Cucco of the trading chain (Pocket Cucco is another item). " + TRADE)
item("zelda_letter", "Zelda's Letter", "Masks & trade", "Item_ZeldaLetter", None, "Item_ZeldaLetter", "try", "The letter from the princess. " + TRADE)
item("pocket_egg", "Pocket Egg", "Masks & trade", "Item_PocketEgg", None, "Item_PocketEgg", "try", TRADE)
item("pocket_cucco", "Pocket Cucco", "Masks & trade", "Item_PocketCucco", None, "Item_PocketCucco", "try", TRADE)
item("cojiro", "Cojiro", "Masks & trade", "Item_CojiroCucco", None, "Item_CojiroCucco", "try", TRADE)
item("odd_mushroom", "Odd Mushroom", "Masks & trade", "Item_OddMushroom", None, "Item_OddMushroom", "try", TRADE)
item("odd_potion", "Odd Potion", "Masks & trade", "Item_OddPowder", None, "Item_OddPowder", "try", "The game calls it the Odd Powder. " + TRADE)
item("poachers_saw", "Poacher's Saw", "Masks & trade", "Item_PoacherSaw", None, "Item_PoacherSaw", "try", TRADE)
item("broken_sword", "Broken Goron's Sword", "Masks & trade", "Item_BrokenSword", None, "Item_BrokenSword", "try", TRADE)
item("prescription", "Prescription", "Masks & trade", "Item_Prescription", None, "Item_Prescription", "try", TRADE)
item("eyeball_frog", "Eyeball Frog", "Masks & trade", "Item_EyeballFrog", None, "Item_EyeballFrog", "try", TRADE)
item("eye_drops", "World's Finest Eye Drops", "Masks & trade", "Item_EyeDrop", None, "Item_EyeDrop", "try", TRADE)
item("claim_check", "Claim Check", "Masks & trade", "Item_ClaimCheck", None, "Item_ClaimCheck", "try", TRADE)
# ---------------------------------------------------------------------------------------------------------------- Quest
STORY = "A chest only adds the item: the game's cutscene that sets the story's flag does not play, so the story will not react."
item("stone_forest", "Spiritual Stone of the Forest", "Quest", "Item_Stone_Forest", None, None, "note", STORY)
item("stone_fire", "Spiritual Stone of Fire", "Quest", "Item_Stone_Fire", None, None, "note", STORY)
item("stone_water", "Spiritual Stone of Water", "Quest", "Item_Stone_Water", None, None, "note", STORY)
for iid, n, t in (("light", "Light Medallion", "Light"), ("forest", "Forest Medallion", "Forest"), ("fire", "Fire Medallion", "Fire"), ("water", "Water Medallion", "Water"),
                  ("shadow", "Shadow Medallion", "Shadow"), ("spirit", "Spirit Medallion", "Spirit")):
    item(f"medal_{iid}", n, "Quest", f"Item_Medal_{t}", None, None, "note", STORY)
item("token_gerudo", "Gerudo Token", "Quest", "Item_Token_Gerudo", None, "Item_Token_Gerudo", "try", "The Gerudo membership card.")
item("agony", "Stone of Agony", "Quest", "Item_AgonyStone", None, "Item_AgonyStone", "try", "Rumbles near secrets; worn.")
item("token_gold", "Gold Skulltula Token", "Quest", "Item_Token_Gold", "Obj_Token_Gold", "Item_Token_Gold", "note",
     "A token, counted up to 100. A chest uses the get scene (the item), a drop the pickup. The game never puts one in a chest or drop: a Skulltula's own death makes it.", names=["Token"])
item("sinking_lure", "Sinking Lure", "Quest", "Weapon_SinkingLure", None, "Weapon_SinkingLure", "note",
     "The fishing pond keeper's reward, a fishing-rod accessory: expected to do something only with the rod. Not tried in the game yet.", needs="The fishing rod.")
# ---------------------------------------------------------------------------------------------------------------- Dungeon
PER_DUNGEON = "Counts for the dungeon of the area it is picked up in; in your own level it only means something where a door or a lock reads it."
item("boss_key", "Boss Key", "Dungeon", "Item_Dungeon_BossKey", None, "Item_Dungeon_BossKey", "note", PER_DUNGEON, "boss")
item("compass", "Compass", "Dungeon", "Item_Dungeon_Compass", None, "Item_Dungeon_Compass", "note", PER_DUNGEON, "large")
item("dungeon_map", "Dungeon Map", "Dungeon", "Item_Dungeon_Map", None, "Item_Dungeon_Map", "note", PER_DUNGEON, "large")
item("small_key", "Small Key", "Dungeon", "Item_Dungeon_SmallKey", "Obj_Dungeon_SmallKey", "Item_Dungeon_SmallKey", "note",
     "The dungeon's own key (in 37 of the game's chests). It counts for the dungeon this level is in and opens that dungeon's locked doors; outside a dungeon it has nothing to count for.")

left(["Biggoron Sword Trading Quest Items Slot", "Mask Salesman Trading Quest Items Slot"],
     "That is a slot in the menu where the trade items go, not an item. Pick the trade item itself (Cojiro, Odd Mushroom, the masks ...).")
left(["Bow and Fire Arrows", "Bow and Ice Arrows", "Bow and Light Arrows"],
     "That picture is the Bow and the arrow drawn together, not an item of its own. Pick the Fairy Bow and the Fire, Ice or Light Arrow.", "bow")
left("Sold Out", "That is the sign the shop puts on an empty shelf, not an item.")
left("Kokiri Tunic", "That is the tunic Link starts in, not an item: there is nothing to pick up.")
left("Boots", "The plain boots Link starts with are part of his model: there is nothing to pick up. Pick the Iron Boots or the Hover Boots.")


# Progressive / once-only items (MAKER 30 A3). The game has 9 chests with `Drop__CheckActor` + `Drop__DropActor_Substitute` (read from every layout, all of the special chest kind
# `Obj_TBox_A_06`, once `_A_06_NoBake`): "if Link already has the CheckActor, give the Substitute instead". What they are:
#   Deku Shield x4 (Bottom of the Well, Dodongo's Cavern x2, Spirit Temple)  drop TBox_Shield_Deku, check TBox_Shield_Deku, substitute a Bomb Bundle / Blue Rupee / Deku Seed Bundle / Red Rupee
#   Hylian Shield x2 (Graveyard child and adult)                              drop TBox_Shield_Hylian, check TBox_Shield_Hylian, substitute a Red Rupee
#   Gerudo Training Ground x3                                                 drop a Red Rupee (or nothing), check Item_Range_Bow, substitute an Arrow Bundle: the reverse, "ammo once he has the bow"
# (9 chests: 4 Deku Shield, 2 Hylian Shield, 3 in the Gerudo Training Ground: the game has no more.)
# So the items that need the pair are the shields (a second one is no use), and the builder adds it whenever one goes in a chest. Other once-only items (the upgrade sizes, the
# swords) have no game evidence and are left as they are; the Bow-and-arrows pair is the one reverse pattern and is not generated.
CHECK_CHESTS = [("BottomOfTheWell", "TBox_Shield_Deku", "TBox_Shield_Deku", "Item_BombBundle_Small"), ("DodongoCavern", "TBox_Shield_Deku", "TBox_Shield_Deku", "TBox_Rupee_Blue"),
                ("DodongoCavern", "TBox_Shield_Deku", "TBox_Shield_Deku", "TBox_DekuSeedBundle"), ("SpiritTemple", "TBox_Shield_Deku", "TBox_Shield_Deku", "TBox_Rupee_Red"),
                ("Graveyard", "TBox_Shield_Hylian", "TBox_Shield_Hylian", "TBox_Rupee_Red"), ("Graveyard", "TBox_Shield_Hylian", "TBox_Shield_Hylian", "TBox_Rupee_Red"),
                ("GerudoTrainingGround", None, "Item_Range_Bow", "TBox_ArrowBundle_Medium"),
                ("GerudoTrainingGround", "TBox_Rupee_Red", "Item_Range_Bow", "TBox_ArrowBundle_Small"),
                ("GerudoTrainingGround", "TBox_Rupee_Red", "Item_Range_Bow", "TBox_ArrowBundle_Small")]
CHECKED = {   # chest actor -> (the actor Link already has, what the chest gives instead)
    "TBox_Shield_Deku": ("TBox_Shield_Deku", "TBox_Rupee_Red"),
    "TBox_Shield_Hylian": ("TBox_Shield_Hylian", "TBox_Rupee_Red"),
}
CHECKED_NOTE = "A second one is no use, so if Link already has it the chest gives 20 rupees instead (the game's special chest)."
CHECK_KIND = "Obj_TBox_A_06"


def checked(actor):
    """{"check", "substitute", "chest"} when a chest holding `actor` needs the game's check pair, else None"""
    c = CHECKED.get(actor)
    return None if c is None else {"check": c[0], "substitute": c[1], "chest": CHECK_KIND}


def listed_names():
    path = os.path.join(HERE, "kit", "item_list.txt")
    with open(path, encoding="utf-8") as f: txt = f.read()
    return [n.strip() for n in txt.replace("\n", " ").split(",") if n.strip()]


def table(role):
    """the table for a chest (`role` "chest") or an enemy's drop ("drop"): [{id, name, group, icon, note, proven, type}] in the list's order; an item with no actor for that use is left out of it"""
    seen = SEEN_CHEST if role == "chest" else SEEN_DROP
    out = []
    for it in ITEMS:
        a = it[role]
        if not a: continue
        # `proven` stays "no" for every item until a chest of ours has been seen to give it (game test 29 opened no chest); `seen` is what the game itself does,
        # `verdict` is the item survey's (game / note / try) and `size` the chest kind its pattern uses
        row = {"id": it["id"], "name": it["name"], "group": it["group"], "icon": it["icon"], "note": (it["note"] + (" " + it["needs"] if it["needs"] else "")).strip(),
               "proven": "game" if role == "chest" and a in PROVEN_CHEST else "no", "type": a, "seen": a in seen, "verdict": it["verdict"], "size": it["size"]}
        if row["proven"] == "game": row["note"] = (row["note"] + " " + PROVEN_NOTE).strip()
        if role == "drop" and a not in SEEN_DROP: row["note"] = (row["note"] + NEVER_DROPPED).strip()
        if role == "chest" and checked(a):
            row["checked"] = checked(a)
            row["note"] = (row["note"] + " " + CHECKED_NOTE).strip()
        if it["id"] == "small_key":   # (the level's own key also needs the counter's second key: the kit's `keys` block)
            row["fields"] = ({"Drop__DropActor": a, "DropViewActor": a} if role == "chest" else {"Drop__DropActor": a, "Drop__DropTable": "None"})
        out.append(row)
    return out


def served():
    """GET /api/itemtable"""
    return {"groups": list(GROUPS), "verdicts": VERDICTS,
            "items": [dict(i, proven={"chest": "game" if i["chest"] in PROVEN_CHEST else "no", "drop": "no"}, seen={"chest": i["chest"] in SEEN_CHEST, "drop": i["drop"] in SEEN_DROP}) for i in ITEMS],
            "left": LEFT,
            "note": "Every item is built the same way the game's own chests and drops are. None has been tried in a chest of ours yet; "
                    "'seen' means the game itself puts that item there."}


def decorate(kit):
    """the kit with the full table as `offers.contents.values` on every chest and every enemy (a copy)"""
    chest, drop = table("chest"), table("drop")
    out = []
    for p in kit.get("pieces", []):
        o = p.get("offers") or {}
        c = o.get("contents")
        if c and isinstance(c.get("keys"), list) and "Drop__DropActor" in c["keys"]:
            role = "drop" if p.get("category") == "Enemies" else "chest"
            vals = drop if role == "drop" else chest
            p = dict(p, offers=dict(o, contents=dict(c, values=vals, groups=list(GROUPS),
                                                      note="an enemy drops the item where the enemy dies (the game's own drop)" if role == "drop" else "the chest holds this item")))
        out.append(p)
    return dict(kit, pieces=out)


def routes(ApiError):
    return {("GET", "/api/itemtable"): lambda q, body: (200, served())}

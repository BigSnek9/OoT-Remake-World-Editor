"""Story progress a character can wait for (a design decision, 2026-11-14: conditions such as beating a dungeon,
meeting Zelda for the first time or gaining the Light Arrows).

The game keeps its story in named flags (GameData/GameDataList, found by the hash of the name), and its own characters
already change what they do and say on them: every AIScheduleParam can carry `ConditionalSchedule` entries, each with a
`ConditionFlag` (336 of them in the game's 315 schedules, 205 different flags; 57 with `IsReverseCondition`). So a
condition here is one of the game's own flag names, nothing made up:

  BEATS   the main story, in its order: each quest's own "<Quest>_IsCompleted_Exp" flag (the game's expression over
          the quest's step). The WORDS beside each are my reading of the flag's name and of who uses it (Saria waits for
          Get_StoneOfForest_IsAfter_DefeatBoss_Exp; the Zora's Domain "after the Water Temple" set for
          SageOfWater_IsCompleted_Exp): not seen in the game, so they say what the name says and no more.
  items   "IsGet.<item>": one flag per thing Link can hold (197 in the game); listed for the items the editor knows by
          name (oot/items.py), under that name.

`listing(game)` -> {"beats": [{flag, label, not?}], "items": [{flag, label}], "note"}: only flags the game's table has.
`known(game, flag)` -> the flag is a row of the game's table (any flag name may be typed; this is the check).
`GET /api/story` serves the listing.
"""
import re

BEATS = [
    ("Meet_DekuTree_IsCompleted_Exp", False, "Met the Great Deku Tree"),
    ("Get_StoneOfForest_IsAfter_DefeatBoss_Exp", False, "Beat the Deku Tree's boss"),
    ("Get_StoneOfForest_IsCompleted_Exp", False, "Got the forest's stone (Kokiri Emerald)"),
    ("Goto_HyruleCastle_IsCompleted_Exp", False, "Went to Hyrule Castle (met Zelda)"),
    ("Get_StoneOfFire_IsCompleted_Exp", False, "Got the fire stone (Goron's Ruby)"),
    ("Get_StoneOfWater_IsCompleted_Exp", False, "Got the water stone (Zora's Sapphire)"),
    ("DoorOfTime_IsCompleted_Exp", False, "Opened the Door of Time"),
    ("Sequence_IsChildhood", False, "Link is a child"),
    ("Sequence_IsChildhood", True, "Link is an adult"),
    ("SageOfForest_IsCompleted_Exp", False, "Forest Temple done (Forest Sage)"),
    ("SageOfFire_IsCompleted_Exp", False, "Fire Temple done (Fire Sage)"),
    ("SageOfWater_IsCompleted_Exp", False, "Water Temple done (Water Sage)"),
    ("SageOfShadow_IsCompleted_Exp", False, "Shadow Temple done (Shadow Sage)"),
    ("SageOfSpirit_IsCompleted_Exp", False, "Spirit Temple done (Spirit Sage)"),
    ("Get_Epona_IsCompleted_Exp", False, "Got Epona"),
]
NOTE = ("These are the game's own story flags. The words are read from each flag's name: what exactly sets one, to the "
        "moment, has not been watched in the game.")


def known(game, flag):
    from . import refs
    return isinstance(flag, str) and bool(flag) and refs.flag_defined(flag, game)


def listing(game):
    from . import items
    beats = [{"flag": f, "label": w, **({"not": True} if rev else {})} for f, rev, w in BEATS if known(game, f)]
    have, seen = [], set()
    for it in items.served().get("items", []):
        for actor in (it.get("chest"), it.get("drop")):
            f = "IsGet.%s" % actor if actor else None
            if f and f not in seen and known(game, f):
                seen.add(f)
                have.append({"flag": f, "label": "Has: %s" % it.get("name", actor)})
                break
    have.sort(key=lambda r: r["label"].lower())
    # what a talk can hand over (oot/npc.py givable), named as the item list names it where it does
    from . import npc
    named = {}
    for it in items.served().get("items", []):
        for actor in (it.get("chest"), it.get("drop")):
            if actor and actor not in named: named[actor] = it.get("name") or actor
    # (one per thing: the game has the same thing as Item_X, Obj_X and Weapon_X rows; the one the item list names comes first, then Item_, Obj_,
    # Weapon_: the forms the game's own hand-overs use, Item_EyeDrop, Obj_Heart_Piece, Item_Bottle)
    from .refs import core
    order = ("Item_", "Obj_", "Weapon_", "Armor_")
    best = {}
    for a in npc.givable(game):
        k = (core(a), a.startswith("Armor_Adult_"), a.startswith("Armor_Child_"))
        rank = (a not in named, next((i for i, p in enumerate(order) if a.startswith(p)), 9), "Bundle" in a, a)
        if k not in best or rank < best[k][0]: best[k] = (rank, a)
    gives = [{"actor": a, "label": named.get(a) or re.sub(r"([a-z])([A-Z])", r"\1 \2", re.sub(r"^(Item|Obj|Weapon|Armor_Adult|Armor_Child|Armor)_", "", a).replace("_", " "))}
             for _, a in best.values()]
    for r in gives:      # (the adult's and the child's of one thing: told apart)
        if r["actor"].startswith(("Armor_Adult_", "Armor_Child_")): r["label"] += " (adult)" if r["actor"].startswith("Armor_Adult_") else " (child)"
    gives.sort(key=lambda r: r["label"].lower())
    return {"beats": beats, "items": have, "gives": gives, "note": NOTE}


def routes(ApiError, game):
    """GET /api/story: the story flags and "has item" flags a character's speech can wait for"""
    def get(q, body):
        return 200, listing(game)
    return {("GET", "/api/story"): get}

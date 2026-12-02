"""The Toolbox's seven tabs and the enemy groups (MAKER 36 rules 4 and 5, Carbon's design; data only, the editor draws it). Nothing here changes a build.

`decorate(kit)` (GET /api/kit) adds, on top of what the kit already has:
  tabs         [{id, label, hint}]  the seven tabs: Enemies, Switches & Triggers, Doors / Gates & Barriers, Platforms & Traversal, Hazards, Treasure & Pickups, Props & Scenery
  enemyGroups  [{id, label, untested}]  Carbon's five groups plus "Bosses & special (untested)", which keeps ALL the enemies in the list (arena bosses, scrubs, Skull Kid)
  and on each piece: `tab` (the id; None for the room-building pieces, which stay in the Rooms tool), `tags` (breakable / block: "breakables and blocks are cross-tagged", the editor
  also lists them where they are used), and on an enemy `group` and `groupUntested`.
The Rooms pieces are not in the seven tabs: they are the room-building tool, as before."""
import re

TABS = [
    {"id": "enemies", "label": "Enemies", "hint": "Things that fight Link."},
    {"id": "switches", "label": "Switches & Triggers", "hint": "Switches and torches: what starts things."},
    # (a design decision, 2026-11-16: the Horse Wall, Invisible Wall, Trigger Box and Link Spot are one family, the Logic Boxes, each in its own
    # colour; four tiles in one family rather than one tile with a drop-down. Each is drawn in its own colour, web/js/logicbox.js, and a placed one
    # is changed into another from its right-click menu, web/js/edit/logicbox.js)
    {"id": "logic", "label": "Logic Boxes", "hint": "Invisible boxes, each its own colour: the Trigger Box, the Teleport Spot, the Invisible Wall, the Horse Wall and the Load Zone."},      # (the Cut Box: put away, oot/cut.py ON)
    {"id": "doors", "label": "Doors, Gates & Barriers", "hint": "Doors, gates, fences and webs that open or block the way."},
    {"id": "platforms", "label": "Platforms & Traversal", "hint": "Lifts, moving floors, hookshot spots and ways to get across."},
    # (a design decision, 2026-11-24: climbing has its own tab, out of Platforms: every ladder and vine wall Link climbs,
    # the kit's own and the game's (experiments/climbing_1124.py), each climbable by its own collision (oot/climb.py `kind`); the kit marks them `climb`)
    {"id": "climbing", "label": "Climbing", "hint": "Ladders and vine walls Link climbs, each climbable by its own surface."},
    {"id": "hazards", "label": "Hazards", "hint": "Fire, spikes and falling things."},
    {"id": "treasure", "label": "Treasure & Pickups", "hint": "Chests, rupees, hearts and keys."},
    {"id": "props", "label": "Props & Scenery", "hint": "Pots, crates, rocks, statues and the rest of the dressing."},
    # (a design decision, 2026-11-15: plants in a tab of their own, hidden from All by default: the game's plants placed as pieces, experiments/props_flora_1115.py.
    # `notInAll`: the Toolbox leaves its pieces out of All unless asked for, as it does the People)
    {"id": "plants", "label": "Plants", "hint": "Trees, mushrooms, ivy, roots and other growing things from the game's areas.", "notInAll": True},
    # (a design decision, 2026-11-15: a kit of useful scene-building tiles, kept under 100, such as Lon Lon Ranch's buildings and wooden fences: whole buildings, fences, gates and bridges from the game, checked for missing surfaces; experiments/props_buildings_1115.py.
    # Then, 2026-11-16: modular structure pieces (walls, ruined walls, archways) to build whole structures and dungeons, in their own section, and
    # a section of cliffs and rocks from the different regions: experiments/props_structures_1116.py, each checked for missing surfaces; the cliffs
    # may be open at the back (accepted).
    # The two were tabs of their own, Buildings and Walls & Structures, until 2026-11-18: the two names were too vague, so they merged into one Structures)
    {"id": "structures", "label": "Structures", "hint": "Whole buildings, walls, ruins, archways, fences, gates, bridges, pillars, stairs and paving."},
    {"id": "cliffs", "label": "Cliffs & Rocks", "hint": "Big cliffs and rocks from each region, for building land."},
    # (a design decision, 2026-11-17: every other tile of the game, kept apart from the building pieces in one Game Scene category sorted by
    # region and dungeon: every other piece the game places, kit/scene.json (experiments/scene_sweep_1117.py), a heading
    # per area (`scene`, the kit's `sceneGroups`). Left out of All, even while searching: they are the game's own scene, not building blocks)
    # (a design decision, 2026-11-23: every room again, this time with everything it comes with in the game (doors, enemies, objects) as one
    # piece: each room model with what the game puts in it, kit/rooms_full.json (oot/fullrooms.py), a heading per dungeon
    # (`fullRoomGroup`, the kit's `fullRoomGroups`). Left out of All and its search, as the Game Scene is: whole rooms of the game's own places)
    {"id": "fullrooms", "label": "Full Rooms", "hint": "The game's rooms with everything in them: doors, windows, enemies, chests and scenery, by dungeon.", "notInAll": True, "notInSearch": True},
    {"id": "scene", "label": "Game Scene", "hint": "Every other object of the game's own places, by area: very specific, not made to build with.", "notInAll": True, "notInSearch": True},
]
TAB_IDS = tuple(t["id"] for t in TABS)

GROUPS = [
    {"id": "swordsmen", "label": "Swordsmen & Brutes", "untested": False},
    {"id": "beasts", "label": "Beasts, Plants & Crawlers", "untested": False},
    {"id": "flyers", "label": "Flyers & Floaters", "untested": False},
    {"id": "undead", "label": "Spiders, Undead & Creepy", "untested": False},
    {"id": "traps", "label": "Living Traps & Water Guards", "untested": False},
    {"id": "special", "label": "Bosses & Special", "untested": True},
]
GROUP_OF = {}
for _g, _ts in (
    ("swordsmen", ("Enemy_Stalfos", "Enemy_Lizalfos", "Enemy_Moblin", "Enemy_Moblin_Club", "Enemy_IronKnuckle_Silver")),
    ("beasts", ("Enemy_Wolfos", "Enemy_Dodongo", "Enemy_BabyDodongo", "Enemy_Dekubaba", "Enemy_Tektite_Red", "Enemy_Leever_Fixed", "Enemy_TorchSlug", "Enemy_Tailpasaran", "Enemy_Gohma_Egg")),
    ("flyers", ("Enemy_Keese", "Enemy_Keese_Fire", "Enemy_Keese_Ice", "Enemy_Guay_Fixed", "Enemy_Peahat", "Enemy_Peahat_Larva_Independent", "Enemy_Bubble_Red", "Enemy_Shabom",
                "Enemy_FlyingPot_SpiritTemple")),
    ("undead", ("Enemy_Skulltula", "Enemy_Skulltula_Gold", "Enemy_Skullwalltula", "Enemy_Gibdo", "Enemy_ReDead", "Enemy_Poe", "Enemy_Poe_Big", "Enemy_Poe_Flat", "Enemy_Poe_Sharp",
                "Enemy_Poe_Amy", "Enemy_Floormaster", "Enemy_Wallmaster", "Enemy_DeadHand", "Enemy_DeadHand_Hand", "Enemy_LikeLike")),
    ("traps", ("Enemy_Amos", "Enemy_Beamos", "Enemy_Spike", "Enemy_CrazyFloorTile", "Enemy_TrickyDoor", "Enemy_Anubis", "Enemy_Freezard", "Enemy_Octorok", "Enemy_ShellBlade", "Enemy_Stinger",
              "Enemy_Tentacle_Green", "Enemy_Biri", "Enemy_Bari")),
):
    for _t in _ts: GROUP_OF[_t] = _g
UNTESTED_ENEMIES = ("Enemy_IronKnuckle_Silver",)      # (Carbon: Iron Knuckles stay in the list, marked untested)


def family_of(typ):
    """the named type a kind of enemy goes with (2026-11-16: the Blue Bubble, the White Wolfos and the new Shadow Temple Flying Pot sat under "Bosses & special"
    because only their family's first kind was named above): the type itself when named; else the piece it was a kind of (oot/options.py KINDS_ONCE: the
    Dinolfos goes with the Lizalfos); else the named type that shares the most of its name, at least `Enemy_<Name>` (Enemy_FlyingPot_ShadowTemple goes with
    Enemy_FlyingPot_SpiritTemple, Enemy_Poe_Beth with the Poes). None: nothing like it is named (the bosses, the scrubs, Skull Kid, the Stalchild)"""
    t = str(typ)
    if t in GROUP_OF: return t
    from . import options
    base = next((b for b, axes in options.KINDS_ONCE.items() for kinds in axes.values() if t in kinds.values() and b in GROUP_OF), None)
    if base: return base
    parts = t.split("_")
    shared = lambda o: next((i for i, (x, y) in enumerate(zip(parts, o.split("_"))) if x != y), min(len(parts), len(o.split("_"))))
    best = max(sorted(GROUP_OF), key=shared)
    return best if shared(best) >= 2 else None


def group_of(typ):
    """the enemy group id of an enemy type: its family's group (family_of), else 'special' (the middle and dungeon bosses, every scrub, Skull Kid, anything new)"""
    f = family_of(typ)
    return GROUP_OF[f] if f else "special"


CRAWL_ID = "crawl_"      # (the game's crawl spaces, copied whole: experiments/props_crawl_1117.py)
FLORA_ID = "fl_"      # (the plant pieces' ids: experiments/props_flora_1115.py)
BUILDING_IDS = ("bd_", "fn_")      # (the buildings, and the fences and gates of MAKER 11 that were shelved under Doors: experiments/props_buildings_1115.py)
STRUCTURE_ID = "sw_"      # (walls, ruins, archways, pillars, stairs, paving and the Invisible Wall: experiments/props_structures_1116.py)
CLIFF_ID = "cl_"      # (the big cliffs and rocks of each region: experiments/props_structures_1116.py)
HOLE_ID = "hole_"      # (a bomb hole and a Song of Storms hole: a cover over a hole, with its dirt ring; experiments/props_buildings_1115.py)
# (Hyrule Field's props and cliffs, and the Temple of Time hall: experiments/props_hyrulefield_1116.py. Each to the tab of its kind, before Doors: a field fence
# or a ruined gate that never opens is a wall, not a barrier)
HF_ID = "hf_"
HF_TABS = (("hf_cliff_", "cliffs"), (re.compile(r"^hf_(rock|stone|jump_rock|gate_rubble|rubble|oasis_rocks|mossy_slab)"), "cliffs"),
           (re.compile(r"^hf_(owl_tree|desert_tree|fallen_tree|jump_log|mushroom)"), "plants"))
BUILDING_TYPES = ("Land_TempleOfTime_Inside_A_01",)
# (the fairy fountains, experiments/props_fairyfountain_1116.py: the whole rooms and their pieces, all Structures)
FF_ID = "ff_"
# (Zora's Domain's shop arches, pillar and fountains, experiments/props_zora_shop_1116.py: Structures)
ZD_ID = "zd_"
TREASURE = re.compile(r"^Obj_(TBox|Rupee|Heart|Fairy|MiniGame_SmallKey|Dungeon_SmallKey|Key)")
HAZARD = re.compile(r"LavaFall|FireWall|FallingIcicle|Spike|ThornStick|FlameDevice|MoveSpike|FireWallTrap")
DOOR = re.compile(r"Shutter|Door|SpiderWeb|WallCrack|Land_\w*(Fence|Gate)|Barrier")
# (SinkFloor: the Fire Temple's blocks that sink in the lava while Link stands on them, Props until 2026-11-24: they are platforms)
PLATFORM = re.compile(r"MoveFloor|SinkFloor|RiseFloor|Elevator|ExtendingPlatform|HookShot|Ladder|Ivy|Platform|LiftFloor|_Lift_")
SWITCH = re.compile(r"CandleStick|CandleStand|SwitchHit|StepSwitch|Stepswitch|EyeSwitch|HammerSwitch|SolarSwitch|DiveSwitch")
BREAKABLE = re.compile(r"Pot_|BrokenBox|BrokenRock|BrokenIce|Plant_Grass|Beehive|SkullPot|BrokenFloor|LiftRock|BombFlower|HrlField_HidingHoleCover|Zora_HidingHoleCover")
BLOCK = re.compile(r"MovableBox|SongOfTimeBlock|HammerSlipPillar|RedIce|_Block_")


# THE LOGIC BOXES, in the tab's order (web/js/logicbox.js has their colours, in the same order)
# (the Warp Corridor and the Warp Door last, a design decision, 2026-12-01: invisible boxes and spots too, beside the Teleport Spot and the Safe Box they are made of;
# web/js/edit/warp.js)
LOGIC_BOXES = ("trigger_area", "hit_box", "link_spot", "sw_invisible_wall", "sw_horse_wall", "cut_box", "cut_door_small", "cut_door_large", "cut_door_wood", "cut_door_fire", "cut_door_dodongo", "cut_door_jabu", "load_zone", "safe_box", "kill_box", "walk_box", "light_zone", "room_change", "song_spot",
               "warp_corridor", "warp_door")


def tab_of(p):
    """the tab id of a kit piece, or None for the room-building pieces"""
    from . import logic_general, sections
    t = str(p.get("type", ""))
    if p.get("studioTile") and p.get("tab") in TAB_IDS: return p["tab"]      # (a tile made in the Studio goes where its maker sent it: oot/capture.py studio_piece)
    if p.get("fullRoom"): return "fullrooms"      # (a Full Room: kit/rooms_full.json, oot/fullrooms.py)
    if p.get("scene"): return "scene"      # (the Game Scene: kit/scene.json)
    if p.get("climb"): return "climbing"      # (a ladder or vines: experiments/climbing_1124.py)
    if p.get("section", sections.section_of(p)) == "Rooms": return None
    if p.get("id") in LOGIC_BOXES: return "logic"      # (before Structures: the two walls' ids start sw_)
    if str(p.get("id", "")).startswith(CRAWL_ID): return "platforms"      # (a crawl space is a way through, whatever scenery its tunnel is cut in)
    if str(p.get("id", "")).startswith(FLORA_ID): return "plants"      # (before Platforms: climbable ivy is a plant first)
    if str(p.get("id", "")).startswith(BUILDING_IDS): return "structures"      # (before Doors: a fence that never opens is not a barrier. Buildings are Structures: a design decision, 2026-11-18)
    if str(p.get("id", "")).startswith(STRUCTURE_ID): return "structures"      # (before Doors: an archway or a doorway frame is a wall, not a barrier)
    if str(p.get("id", "")).startswith(CLIFF_ID): return "cliffs"
    pid = str(p.get("id", ""))
    if pid.startswith(HF_ID):
        return next((tab for k, tab in HF_TABS if (pid.startswith(k) if isinstance(k, str) else k.match(pid))), "structures")
    if t in BUILDING_TYPES: return "structures"
    if pid.startswith(FF_ID): return "structures"
    if pid.startswith(ZD_ID): return "structures"
    if str(p.get("id", "")).startswith(HOLE_ID): return "doors"      # (a cover you bomb open, as the Wall Crack)
    if t.startswith("Enemy_"): return "enemies"
    if TREASURE.match(t): return "treasure"
    if t == "Area" or SWITCH.search(t) or (logic_general.source_kind(t) and not t.startswith("Obj_TBox")): return "switches"
    if str(p.get("id", "")).startswith("tr_") or HAZARD.search(t): return "hazards"
    if t in logic_general.GATES or t in logic_general.DOORS or DOOR.search(t): return "doors"
    if t.startswith("Obj_silverRupeeCounter"): return "doors"      # (the Silver Rupee Gate: a barrier; oot/signals.py rupee_gates)
    if t.startswith("Obj_EnemyCounter_A_"): return "doors"      # (Seal Bars, the game's enemy counter: a barrier. oot/multi.py SEAL_PREFIX)
    if PLATFORM.search(t) or t == logic_general.LIFT: return "platforms"
    return "props"


def tags_of(p):
    t = str(p.get("type", ""))
    if t.startswith("Enemy_"): return []
    return [x for x, rx in (("breakable", BREAKABLE), ("block", BLOCK)) if rx.search(t)]


# THE SHORT LIST (a design decision, 2026-11-13: a clean selection to work from). In these tabs only the pieces
# named here show in the Toolbox; the rest are SHELVED (`makerHidden`, `shelved`): still in the kit, still built in a level that already uses them, only not
# offered. Enemies and Props are not cut (Props: all but the ones in SHELVED_PROPS). To bring a piece back: add its id here.
KEEP = {
    "switches": ("switch_hit", "floor_switch", "switch_candle", "pz_solarswitch_a_01", "pz_hammerswitch_a_01", "switch_eye", "switch_onoff",
                 "switch_jabu_hit",      # (Jabu-Jabu's crystal switch, 2026-11-17)
                 # (the switch sweep, 2026-11-17: all of them: the new switches (experiments/switches_more_1117.py), the shelved switches and torches)
                 "switch_lake_hit", "switch_jabu_floor", "switch_jabu_floor_b", "pz_stepswitch_a_02", "pz_stepswitch_a_03", "pz_solarswitch_a_03",
                 "torch", "torch_truth", "torch_timed", "torch_fire_lit", "torch_wall", "torch_castle_lit", "torch_stand_lit", "torch_stand_b",
                 "torch_shadow_unlit", "torch_shadow_lit", "torch_tree_unlit", "torch_well_unlit"),      # (switch_onoff: the Fire Temple's hit switch, 2026-11-15. The Trigger Box went to Logic Boxes, 2026-11-16)
    "logic": LOGIC_BOXES,
    "doors": ("sliding_door", "door_dodongo", "door_jabu", "door_ganon", "door_ganon_boss",
              "door_forest_temple", "door_fire_temple", "door_water_temple", "door_shadow_temple", "door_spirit_temple", "door_well", "door_ice_cavern",
              "door_training", "door_royal_tomb",      # (2026-11-17: every major dungeon door, each with its frame: experiments/doors_shells_1117.py)
              "door_forest_boss", "door_fire_boss", "door_water_boss", "door_shadow_boss", "door_spirit_boss",      # (2026-11-20: every boss door, its frame and its Boss lock: experiments/boss_doors_1120.py)
"spider_web", "spider_web_giant", "wall_crack", "gate_shutter", "seal_bars", "seal_bars_wide", "seal_bars_fence", "seal_bars_jabu", "seal_bars_wall", "goron_door", "door_of_time", "gate_rupee", "gate_rupee_wide", "gate_rupee_tall", "gate_rupee_wall",
              "hole_bomb_field", "hole_bomb_zora", "hole_storm"),      # (a design decision, 2026-11-15)      # (the Giant Web: the pick list, tasks/PICKS.md)
    "platforms": ("hookshot_target", "sink_block", "lift_fire_rise", "lift_spout_lava",      # (the ladders and vines went to Climbing, 2026-11-24: the Deku Tree's ladder that drops with them: a ladder, not a trap, 2026-11-20)
                  "crawl_kokiri", "crawl_stone", "crawl_stone_long", "crawl_deku",      # (a design decision, 2026-11-17)
                  "crawl_stone_3", "crawl_deku_long", "crawl_well",      # (2026-11-18: all the crawl spaces: experiments/props_crawl_1118.py)
                  # (a design decision, 2026-11-15: the old moving platforms back: the ones the path tool moves (oot/rail.py MOVERS), and the Shadow Temple's floor on chains)
                  "pz_firetemple_movefloor_a_01", "pz_shadowtemple_movefloor_a_03", "pz_shadowtemple_movefloor_a_01", "pz_shadowtemple_movefloor_a_02"),      # (lifts are scrapped for now: the Cave Platform is Jabu-Jabu's own lift, its scripts and its roof switch came with it)
    "hazards": ("tr_fire_wall", "tr_fire_wall_segment", "tr_fire_wall_row", "lava_fall", "tr_rolling_rock", "tr_rolling_rock_fire", "tr_spin_blade", "tr_spin_blade_shadow", "tr_guillotine",
                "tr_deku_falling_log"),      # (the Deku Tree's log bridge that falls and breaks, 2026-11-20)      # (the rolling rocks, 2026-11-14. The Gerudo one is shelved: it looks the same as the rolling rock, one is enough, 2026-11-15)
    "treasure": ("chest_boss", "chest_big", "chest_small", "rupee_green", "heart", "heart_container", "fairy", "key_small", "dais", "rupee_silver"),      # (dais: the stone slab; taken out for having no collision, then kept as a slab)
}
SHELVED_PROPS = ("pr_forest_stone_pillar",)      # (Round Stone Pillar: no collision)


def shelved(p, tab):
    if p.get("studioTile"): return False      # (a tile made in the Studio is never shelved: the short lists are of the game's pieces)
    if p.get("id") == "cut_box" or p.get("cutShape"):      # (the Cut Box and its door shapes: put away while the cut is off, oot/cut.py ON)
        from . import cut
        if not cut.ON: return True
    return (tab in KEEP and p.get("id") not in KEEP[tab]) or p.get("id") in SHELVED_PROPS


def decorate(kit):
    """the kit with the seven tabs, the enemy groups and each piece's `tab`, `tags` and (enemies) `group` / `groupUntested` (a copy)"""
    out = []
    for p in kit.get("pieces", []):
        e = {"tab": tab_of(p), "tags": tags_of(p)}
        if shelved(p, e["tab"]): e.update(makerHidden=True, shelved=True)
        t = str(p.get("type", ""))
        if t.startswith("Enemy_"):
            g = group_of(t)
            e["group"] = g
            e["groupUntested"] = g == "special" or t in UNTESTED_ENEMIES or family_of(t) in UNTESTED_ENEMIES
        out.append(dict(p, **e))
    # (every creature kind of the game and how the Toolbox offers it: oot/enemykinds.py, kit/enemy_kinds.json; the editor's test checks none is missing)
    from . import enemykinds
    kinds = enemykinds.summary(enemykinds.load(), kit.get("pieces", []))
    return dict(kit, pieces=out, tabs=[dict(x) for x in TABS], enemyGroups=[dict(x) for x in GROUPS], enemyKinds=kinds)

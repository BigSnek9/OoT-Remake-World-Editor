"""The piece list in clear sections (MAKER.md 15 B): every kit piece has a `section`, in this order:
  Rooms              whole rooms, door pieces and doors, dungeon-style shapes (blocks, steps, ramps, pillars, arches)
  Props              fences, railings, plants, rocks, pots, crates, statues
  Enemies
  Traps              spikes, falling icicles, fire grates... (as the game has them; untested until seen)
  Puzzles & journey  chests, pickups, switches, torches, push blocks, signs, gates, moving platforms, hookshot targets
`section_of(piece)` is the rule; `python -m oot.sections` writes the field (and the top-level `sections` list) into kit.json.
The small trusted list and Extra / Keep (oot.tiers) apply inside each section."""
import json
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(HERE, "kit", "kit.json")
SECTIONS = ("Rooms", "Props", "Enemies", "Traps", "Puzzles & journey")

ROOM_IDS = {"door_forest", "door_fire", "door_shop", "step_block", "column"}
ROOM_PREFIX = ("dr_", "sh_", "st_", "room_")
PUZZLE_IDS = {"push_block", "sign", "guidepost", "lift", "dais", "torch", "torch_timed", "torch_wall", "floor_switch", "hookshot_target",
              "hookshot_post", "heart", "fairy", "seal_bars", "seal_bars_wide", "seal_bars_fence", "seal_bars_jabu", "seal_bars_wall", "link_spot",
              "hit_box", "song_spot", "light_zone", "lift_fire_rise", "lift_spout_lava", "warp_corridor", "warp_door"}      # (the Hit Box and the Song Spot: invisible When boxes like the Teleport Spot; the Light Zone: a box like the Area boxes; the Fire Temple's two lifts, like `lift`)      # (link_spot: the Teleport Spot, where Teleport Link puts Link. seal_bars: the game's enemy counter, bars that wires bring up and take away, like a gate)
PUZZLE_PREFIX = ("chest_", "rupee_", "switch_", "gate_", "torch_", "key_", "block_")
PUZZLE_PZ = ("switch", "movefloor", "elevatorlift", "extendingplatform")   # (pz_ ids: switches and moving platforms)


# hazards the game files under Enemy_ that are not creatures (MAKER 23: Flying Pot, Trap Door, Crazy Floor Tile): they go in Traps
HAZARD_TYPES = ("Enemy_FlyingPot", "Enemy_TrickyDoor", "Enemy_CrazyFloorTile")
# the Maker view hides these for now (MAKER 23): rooms, the user's own captured pieces and every tile, doorway, archway, corridor or door piece. They are
# kept (the advanced editor and the build still have them); the kit says so with `makerHidden` and the reason
HIDDEN_PREFIX = ("dr_", "st_", "sh_", "room_")
PROPS_SHOWN = ("water", "poison_water")      # (the pieces in the Props section that are a feature, not decoration: swimmable water, and the poison bog: 2026-11-23)


def _props50():
    """Carbon's 50 props (MAKER 36 rule 6): kit/props50.json, written by experiments/props50_build.py; the hand-picked set that the Maker shows"""
    try:
        with open(os.path.join(HERE, "kit", "props50.json"), encoding="utf-8") as f: return tuple(json.load(f)["shown"])
    except (OSError, ValueError, KeyError):
        return ()


PROPS_SHOWN = PROPS_SHOWN + _props50()
# (the pick list, tasks/PICKS.md: pieces of the Props section picked while walking the dungeons, 2026-11-13)
PROPS_SHOWN = PROPS_SHOWN + ("spider_web_giant", "wall_crack", "heart_container", "lava_fall", "sliding_door", "door_dodongo", "door_jabu", "door_ganon", "door_ganon_boss", "ladder_wood",
                                       "ladder_deku_falling")      # (the Deku Tree's ladder that drops when Logic says: 2026-11-20)
PROPS_SHOWN = PROPS_SHOWN + ("door_forest_temple", "door_fire_temple", "door_water_temple", "door_shadow_temple", "door_spirit_temple", "door_well", "door_ice_cavern", "door_training", "door_royal_tomb")      # (2026-11-17: every major dungeon door, with its frame; experiments/doors_shells_1117.py)
PROPS_SHOWN = PROPS_SHOWN + ("door_forest_boss", "door_fire_boss", "door_water_boss", "door_shadow_boss", "door_spirit_boss")      # (2026-11-20: every boss door, its frame and its Boss lock; experiments/boss_doors_1120.py)
# the props added 2026-11-14 (more props, palm trees, the Hyrule Field board): experiments/props_owner_1114.py
PROPS_SHOWN = PROPS_SHOWN + ("floor_plaque", "talking_skull")      # (2026-11-15: pieces that speak your words when checked)
PROPS_SHOWN = PROPS_SHOWN + ("palm_tree", "practice_post", "stone_sign", "stone_sign_b", "sign_kokiri", "sign_zora", "sign_mountain", "sign_crater", "sign_shop", "sign_shop_b",
                             "sign_market", "goron_door",
                             "sleeping_mat", "goron_carpet", "goron_rock_wall", "ruby_stand", "goron_pot_giant", "goron_pot_lid",      # ("some more", the same evening)
                             "rock_big_liftable", "rock_big_breakable",
                             "warp_pad_forest", "warp_pad_fire", "warp_pad_water", "warp_pad_shadow", "warp_pad_spirit", "warp_pad_light", "giant_boulder",
                             "target_post", "target_post_b",
                             "slider_box", "sink_block", "prison_cage", "door_of_time", "blue_fire_bowl", "blue_fire_lid", "wagon_horse", "hyrule_banner")      # (the dark rock pillar and the big boulder: in the kit already, not shown before then)

# (Hyrule Field's boulders already in the kit (MAKER 11), shown with the new ones, fb_: 2026-11-15, the various boulders of Hyrule Field.
# Not rk_hrlfield_rock_c_01: it is made to lean on a hill, its back is open. experiments/props_buildings_1115.py)
SHOWN_PREFIX = ("bd_", "fn_", "fb_", "hole_", "bug_", "sw_", "cl_", "hf_", "hall_temple_of_time", "ff_", "zd_")      # (+ Hyrule Field's props and cliffs and the Temple of Time hall, added 2026-11-16: experiments/props_hyrulefield_1116.py; the fairy fountains, ff_: experiments/props_fairyfountain_1116.py; Zora's Domain's shop arches and fountains, zd_: experiments/props_zora_shop_1116.py)
# (the Buildings tab, Hyrule Field's boulders and the holes, 2026-11-15; the forest insects, 2026-11-16: shown though they are Props, a design decision; the Walls & Structures and Cliffs & Rocks tabs, 2026-11-16)
FIELD_ROCKS = ("rk_hrlfield_rock_a_01", "rk_hrlfield_stone_a_02", "rk_hrlfield_stone_a_04")


def maker_hidden(p):
    """the plain reason a piece is hidden in the Maker view, or None when it shows"""
    pid = p.get("id", "")
    if p.get("foldedInto"): return p.get("foldedWhy") or "It is an option of another object now."
    if p.get("studioTile"): return None      # (a tile made in the Studio shows in its tab: a design decision, 2026-11-19, a tile can go to any category)
    if p.get("mine"): return "Your own objects are kept for the advanced editor."
    if p.get("section", section_of(p)) == "Rooms" or pid.startswith(HIDDEN_PREFIX):
        return "Rooms, tiles, doorways, archways and doors are kept for the advanced editor."
    if p.get("scene"): return None      # (the Game Scene's pieces: shown, on their own tab, left out of All; oot/toolbox.py)
    if p.get("climb"): return None      # (every ladder and vine wall Link climbs: shown, in the Climbing tab; 2026-11-24. oot/toolbox.py)
    if pid.startswith("fl_"): return None      # (the game's plants: shown, in their own Plants tab, left out of All; 2026-11-15. oot/toolbox.py)
    if pid.startswith(SHOWN_PREFIX) or pid in FIELD_ROCKS: return None      # (the Buildings tab, Hyrule Field's boulders and the holes: 2026-11-15)
    if p.get("section", section_of(p)) == "Props" and pid not in PROPS_SHOWN:     # (MAKER 35: the props are mostly junk with no collision; about 50 are hand-picked)
        return "Props are hidden except a chosen set: most of them are not solid."
    return None


def section_of(p):
    pid, cat = p.get("id", ""), p.get("category")
    if pid.startswith("tr_") or str(p.get("type", "")).startswith(HAZARD_TYPES): return "Traps"
    if cat == "Enemies": return "Enemies"
    if p.get("type") == "Area": return "Puzzles & journey"      # (every invisible Area box is a When or a zone, the Room Change too, though its id starts with room_)
    if cat == "Rooms" or pid in ROOM_IDS or pid.startswith(ROOM_PREFIX): return "Rooms"
    if pid.startswith("mg_") and "lamp" not in pid: return "Rooms"   # (the merged pillars: dungeon-style shapes)
    if pid in PUZZLE_IDS or pid.startswith(PUZZLE_PREFIX): return "Puzzles & journey"
    if pid.startswith("pz_") and any(w in pid for w in PUZZLE_PZ): return "Puzzles & journey"
    return "Props"


def apply(path=KIT):
    """write `section` on every piece and the ordered `sections` list into kit.json (one line per piece, as the file is written)"""
    with open(path, encoding="utf-8", newline="") as f: text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    for i, l in enumerate(lines):
        if not l.lstrip().startswith('{"id"'): continue
        p = json.loads(l.rstrip().rstrip(","))
        q = {}
        for k, v in p.items():
            if k != "section": q[k] = v
            if k == "category": q["section"] = section_of(p)
        lines[i] = "  " + json.dumps(q, ensure_ascii=False) + ("," if l.rstrip().endswith(",") else "")
    out = nl.join(lines)
    d = json.loads(out)
    if d.get("sections") != list(SECTIONS):
        head = '"categories": '
        j = out.index(head)
        out = out[:j] + '"sections": ' + json.dumps(list(SECTIONS)) + ", " + out[j:]
        json.loads(out)
    with open(path, "w", encoding="utf-8", newline="") as f: f.write(out)
    return {s: sum(1 for p in json.loads(out)["pieces"] if p["section"] == s) for s in SECTIONS}


if __name__ == "__main__":
    print(apply())

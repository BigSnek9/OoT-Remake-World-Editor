"""Mario Maker words for the kit (MAKER.md 13): every piece gets a friendly `name` (what a player would call it: no actor names,
no metres) and a one-line `hint`; its old name is kept in `internalName` for the advanced editor (its actor type is `type`).

`python -m oot.kitwords` rewrites kit/kit.json once from the tables below (safe to run again: a piece that already has an
`internalName` keeps it). New pieces made later by `oot.kitgen` get their words by adding a row here, or by the rules for
boulders (`rk_`) which follow the piece's size and where the game places it.

A hint is one short plain sentence that says what the piece is or does, in the third person (Link by name, never "you"),
ending in a full stop. The hints of boulders and cliffs are written by rule: `hint_for` (their size and their region)."""
import json
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(HERE, "kit", "kit.json")

# id -> (name, hint)
WORDS = {
    "chest_small": ("Small Chest", "A small treasure chest."),
    "chest_big": ("Large Chest", "A big chest for big treasures."),
    "chest_special": ("Special Chest", "A chest for a special find."),
    "chest_boss": ("Boss Key Chest", "A chest with the boss key inside."),
    "keese_ice": ("Ice Keese", "A frosty bat."),
    "chest_purple": ("Purple Rupee Chest", "A chest with a purple rupee inside."),
    "chest_key": ("Key Chest", "A chest with a small key inside."),
    "pot": ("Pot", "A pot Link can lift and throw to find what is inside."),
    "pot_plain": ("Empty Pot", "A pot with nothing inside."),
    "pot_heart": ("Heart Pot", "A pot that breaks open to give a heart."),
    "pot_magic": ("Magic Pot", "A pot that breaks open to refill magic."),
    "crate": ("Wooden Crate", "A wooden crate that can be smashed or pushed aside."),
    "crate_small": ("Small Stone Box", "A small carved stone box that can be smashed."),      # (2026-11-13: it is carved stone, not a crate)
    "push_block": ("Push Block", "A block Link pushes to make a path or a step."),
    "sign": ("Sign", "A wooden sign that shows a written message."),
    "guidepost": ("Guide Post", "A signpost that shows a written message."),
    "hanging_sign": ("Hanging Sign", "A hanging wooden sign for decoration, with no message."),
    "rock_breakable": ("Cracked Rock", "A cracked rock that a bomb destroys."),
    "rock_big_breakable": ("Big Cracked Rock", "A big rock that a bomb can break."),
    "rock_liftable": ("Small Rock", "A small rock Link can lift and throw."),
    "rock_big_liftable": ("Heavy Rock", "A heavy rock that only the Silver Gauntlets can lift."),
    "boulder": ("Rock", "A plain solid rock."),
    "rock_flat": ("Flat Rock", "A low, flat rock to stand on."),
    "ice_pillar": ("Ice Pillar", "A block of ice that can break."),
    "tree": ("Tree", "A big tree."),
    "grass": ("Grass", "Low grass Link can walk through."),
    "grass_tall": ("Tall Grass", "Tall grass that a sword cuts down."),
    "bomb_flower": ("Bomb Flower", "A flower that gives a bomb when picked."),
    "floor_switch": ("Floor Switch", "A floor switch pressed by stepping on it."),
    "switch_hit": ("Crystal Switch", "A crystal switch set off by a hit or a shot."),
    "switch_eye": ("Eye Switch", "An eye switch set off by a slingshot or bow shot."),
    "switch_candle": ("Torch", "A torch that sets something off when lit."),
    "door_forest": ("Door", "A door that opens when Link walks up to it."),
    "door_fire": ("Big Door", "A wide door that opens when Link walks up to it."),
    "door_shop": ("Shop Door", "A small wooden door."),
    "lift": ("Lift", "A platform that goes up and down."),
    "rupee_green": ("Rupee", "A rupee whose value is set in its options."),
    "rupee_blue": ("Blue Rupee", "Worth five rupees."),
    "rupee_red": ("Red Rupee", "Worth twenty rupees."),
    "rupee_purple": ("Purple Rupee", "Worth fifty rupees."),
    "heart": ("Heart", "Restores health when picked up."),
    "fairy": ("Fairy", "A fairy that heals Link."),
    "torch": ("Lit Torch", "A torch that is already burning."),
    "torch_timed": ("Unlit Torch", "An unlit torch that burns for a while once lit."),
    "torch_wall": ("Wall Torch", "A torch for a wall."),
    "tektite_red": ("Red Tektite", "A jumping spider that hops at Link."),
    "deku_baba": ("Deku Baba", "A plant that snaps at Link."),
    "wolfos": ("Wolfos", "A wolf that circles and bites."),
    "keese": ("Keese", "A bat that swoops at Link."),
    "keese_fire": ("Fire Keese", "A flaming bat."),
    "skulltula": ("Skulltula", "A spider that hangs and drops down."),
    "octorok": ("Octorok", "Spits rocks at Link."),
    "beamos": ("Beamos", "A statue that watches for Link."),
    "like_like": ("Like Like", "Swallows Link and eats his shield."),
    "redead": ("ReDead", "Its scream freezes Link."),
    "armos": ("Armos", "A statue that wakes up when Link comes near."),
    "hookshot_target": ("Hookshot Target", "A target the hookshot latches onto."),
    "hookshot_post": ("Hookshot Post", "A tall post the hookshot latches onto."),
    "step_block": ("Step Block", "A low block to step up on."),
    "column": ("Column", "A stone column to build with."),
    "dais": ("Chest Stand", "A flat stone slab for decoration; Link walks through it."),
    "gate_forest": ("Big Switch Gate", "A big gate that opens when its switch is pressed."),
    "gate_shutter": ("Switch Gate", "A gate that opens when its switch is triggered."),
    "room_forest_hall": ("Stone Hall", "A whole hall with a doorway at each end."),
    "room_ganon_square": ("Square Room", "A whole room with doorways on every side."),
    # hidden loose parts (kept for old mods)
    "st_floor": ("Temple Floor", "A loose floor object."),
    "st_wall": ("Temple Wall", "A loose wall object."),
    "st_wall_low": ("Low Temple Wall", "A loose low wall object."),
    "st_pillar": ("Temple Pillar", "A loose pillar object."),
    "st_step": ("Temple Step", "A loose step object."),
    "st_doorway": ("Temple Doorway", "A loose doorway object."),
    # fences and gates
    "fn_kokiri_fieldprop_fence_a_01": ("Carved Fence", "A wooden fence with a carved top."),
    "fn_kokiri_fieldprop_fence_a_03": ("Carved Fence 2", "A second style of carved wooden fence."),
    "fn_kakariko_fence_a_02": ("Wooden Fence", "A low wooden fence for decoration; Link walks through it."),
    "fn_kakariko_fence_a_12": ("Picket Fence", "A small fence with pointed pickets."),
    "fn_kakariko_fence_a_08": ("Tall Picket Fence", "A tall fence of wooden pickets."),
    "fn_kakariko_fence_a_05": ("Plank Gate", "A gate made of wooden planks."),
    "fn_gerudo_horsebackarcheryfence_a_01": ("Ranch Fence", "A wooden rail fence."),
    "fn_gerudo_horsebackarcheryfence_a_02": ("Ranch Fence 2", "A second style of wooden rail fence."),
    "fn_gerudo_horsebackarcheryfence_a_03": ("Ranch Fence 3", "A third style of wooden rail fence."),
    "fn_gerudo_fortressfence_a_02": ("Log Fence", "A fence made of logs."),
    "fn_gerudo_fortressfence_a_03": ("Log Fence 2", "A shorter fence made of logs."),
    "fn_gerudo_fortressfence_a_04": ("Log Fence Corner", "A corner for log fences."),
    "fn_lakehrl_farmfence_a_01": ("Stick Fence", "A fence made of crossed sticks."),
    "fn_graveyard_gate_a_06": ("Iron Fence", "An iron fence on a stone base."),
    "fn_graveyard_gate_a_10": ("Iron Fence 2", "A second style of iron fence on a stone base."),
    "fn_graveyard_gate_a_09": ("Stone Fence", "A stone wall with iron spikes."),
    "fn_lonlon_gate_a_01": ("Ranch Gate", "A wooden gate with an arch."),
    "fn_lonlon_gate_b_01": ("Big Ranch Gate", "A big gate with a wooden arch."),
    "fn_hrlfield_fence_a_01": ("Long Rail Fence", "A long wooden rail fence."),
    # puzzle pieces
    "pz_stepswitch_a_02": ("Timed Floor Switch", "A floor switch that pops back up after a while."),
    "pz_stepswitch_a_03": ("Stone Floor Switch", "A floor switch made of stone."),
    "pz_hammerswitch_a_01": ("Hammer Switch", "A switch pressed down by a hammer blow."),
    "pz_solarswitch_a_01": ("Sun Switch", "A switch set off by light shining on it."),
    "pz_solarswitch_a_03": ("Sun Switch 2", "A switch set off by light shining on it."),
    "pz_eyeswitch_a_03": ("Eye Switch 2", "An eye switch set off by a slingshot or bow shot."),
    "pz_eyeswitch_a_05": ("Timed Eye Switch", "An eye switch that resets a while after it is shot."),
    "pz_firetemple_movefloor_a_01": ("Moving Platform", "A platform that glides along a drawn path."),
    "pz_firetemple_movefloor_a_02": ("Stone Platform", "A platform made of stone."),
    "pz_deku_movefloor_a_01": ("Round Platform", "A round platform."),
    "pz_insidejabu_jabu_movefloor_a_01": ("Cave Platform", "A platform Link can stand on."),
    "pz_insidethedekutree_elevatorlift_a_01": ("Stump Lift", "A lift Link can stand on."),
    "pz_insidethedekutree_elevatorlift_a_02": ("Stump Lift 2", "A smaller lift Link can stand on."),
    "pz_insidethedekutree_elevatorlift_a_03": ("Stump Lift 3", "A smaller lift Link can stand on."),
    "pz_insideganoncastle_extendingplatform_a_01": ("Tall Pillar 2", "A tall pillar from inside Ganon's Castle."),
    "pz_shadowtemple_movefloor_a_03": ("Moving Lift", "A lift that goes up and down along a drawn path."),
    # rooms, doors, shapes, props and traps (MAKER 15)
    "room_forest_hall_wide": ("Long Hall", "A long hall with solid walls."),
    "room_forest_hall_b": ("Long Hall 2", "A second long hall with solid walls."),
    "room_forest_hall_c": ("Tall Hall", "A hall with a high ceiling that Link can walk through."),
    "room_shadow_stone_hall": ("Big Stone Room", "A big room with solid stone walls."),
    "room_shadow_square": ("Square Stone Room", "A square stone room that Link can walk through."),
    "room_ganon_round": ("Round Room", "A fancy round room that Link can walk through."),
    "room_dodongo_chamber": ("Cave Room", "A small room dug in rock, with solid walls."),
    "dr_forest_wood": ("Wooden Doorway", "A solid wooden frame for a doorway."),
    "dr_forest_tall": ("Tall Doorway", "A tall wooden doorway."),
    "dr_gtg_brick": ("Brick Doorway", "A doorway in a block of bricks."),
    "dr_gtg_brick2": ("Brick Doorway 2", "A smaller brick doorway."),
    "dr_shadow_stone": ("Stone Doorway", "A stone doorway with a heavy top."),
    "dr_spirit_white": ("White Doorway", "A white stone doorway with a solid frame."),
    "dr_forest_arch": ("Wooden Arch", "A wooden arch to walk under."),
    "dr_forest_arch2": ("Wooden Arch 2", "A second style of wooden arch."),
    "dr_zora_arch": ("Stone Arch", "A curved stone arch."),
    "sh_water_steps": ("Steps", "A few stone steps."),
    "sh_water_low": ("Low Steps", "Very low steps."),
    "sh_water_ramp": ("Stone Ramp", "A stone ramp with steps."),
    "sh_water_curve": ("Curved Steps", "Steps that curve around."),
    "sh_dodongo_step": ("Stone Step", "A big step made of stone."),
    "sh_fire_block": ("Stone Block", "A solid block of stone."),
    "pr_fire_head": ("Stone Head", "A statue of a stone head."),
    "pr_fire_head_big": ("Big Stone Head", "A big stone head."),
    "pr_spirit_statue": ("Statue", "A statue of a warrior."),
    "pr_bench": ("Wooden Bench", "A wooden bench for decoration."),
    "pr_pedestal": ("Stone Pedestal", "A stone stand."),
    "pr_shrine": ("Shrine", "A little stone shrine."),
    "pr_railing": ("Stone Railing", "A low stone railing."),
    "tr_icicle": ("Falling Icicle", "An icicle that hangs overhead and falls."),
    "tr_icicle_small": ("Small Falling Icicle", "A small icicle that falls."),
    "tr_spike_ball": ("Spike Ball", "A spiky ball that hurts to touch."),
    "tr_spike_floor": ("Spike Floor", "A floor of sharp spikes."),
    "tr_thorn_log": ("Thorn Log", "A log covered in thorns."),
    "tr_fire_grate": ("Fire Grate", "A grate with fire."),
    "tr_spike_disc": ("Spike Disc", "A spiked disc that patrols its path and bounces back."),
    "tr_spike_disc_water": ("Water Spike Disc", "A Spike Disc that splashes water as it slides."),
    "tr_spike_disc_circling": ("Circling Spike Disc", "A spiked disc that circles round a centre."),
    "shellblade": ("Shell Blade", "A snapping plant that bites."),
    "torchslug": ("Fire Snail", "A snail with a flame on its back."),
    # merged pieces
    "mg_forest_stone_pillar": ("Stone Pillar", "A tall stone pillar."),
    "mg_forest_stone_pillar_b": ("Stone Pillar 2", "A taller stone pillar."),
    "mg_forest_pillar": ("Tall Pillar", "A tall stone pillar to build with."),
    "mg_forest_pillar_high": ("Very Tall Pillar", "A very tall stone pillar."),
    "mg_fire_pillar": ("Brick Pillar", "A tall pillar of bricks."),
    "mg_water_pillar": ("Fancy Pillar", "A pillar with a capital from the Water Temple."),
    "mg_water_deco_pillar": ("Thin Pillar", "A tall, thin pillar."),
    "mg_zora_pillar_c": ("Round Pillar", "A round pillar from Zora's Domain."),
    "mg_zora_pillar_b": ("Tiled Pillar", "A tiled pillar from Zora's Domain."),
    "mg_zora_pillar_d": ("Twisted Pillar", "A twisted pillar from Zora's Domain."),
    "mg_well_pillar": ("Old Pillar", "A tall pillar of old bricks."),
    "mg_kakariko_lamp": ("Lamp Post", "A post with a lamp on top."),
}

# boulders: "<size> <flavour> Rock" from the piece's footprint and the region it comes from
FLAVOUR = {"deathmttrail": "Mountain", "deathmtcrater": "Mountain", "ganoncastle": "Castle", "hrlcastle": "Castle",
           "gerudovalley": "Canyon", "graveyard": "Graveyard", "hrlfield": "Field", "kakariko": "Village", "kokiri": "Forest",
           "royalfamilytomb": "Tomb", "zorafountain": "Water", "zora": "Water"}


# hints for rocks and cliffs: the region in the piece's type (Land_<Region>_...) or, without one, in its id (rk_<region>_...)
REGION = {"deathmttrail": "Death Mountain Trail", "deathmtcrater": "Death Mountain Crater", "ganoncastle": "Ganon's Castle",
          "hrlcastle": "Hyrule Castle", "gerudovalley": "Gerudo Valley", "gerudo": "Gerudo Fortress", "graveyard": "the Graveyard",
          "hrlfield": "Hyrule Field", "kakariko": "Kakariko Village", "kokiri": "Kokiri Forest", "royalfamilytomb": "the Royal Family's Tomb",
          "zorafountain": "Zora's Fountain", "zorariver": "Zora's River", "zora": "Zora's Domain", "lostwood": "the Lost Woods",
          "sacredforest": "the Sacred Forest Meadow", "lakehrl": "Lake Hylia", "desertcolossus": "the Desert Colossus",
          "dodongocave": "Dodongo's Cavern"}
# what a cliff piece is called in its hint, by the first of these words its name has
CLIFF_NOUNS = (("Pillar", "rock pillar"), ("Ledge", "rock ledge"), ("Slab", "rock slab"), ("Slope", "rock slope"), ("Cliff Edge", "cliff edge"),
               ("Cliff Wall", "cliff wall"), ("Wall", "rock wall"), ("Cliff", "cliff"), ("Rock", "rock"))
CLIFF_IDS = ("cl_", "hf_cliff_")


def region_of(piece):
    """the place a scenery piece comes from, as a hint says it ("Hyrule Field", "the Graveyard"), or "" when it is not known"""
    t = piece.get("type") or ""
    body = t[len("Land_"):].lower() if t.startswith("Land_") else piece["id"].split("_", 1)[-1]
    return next((v for k, v in sorted(REGION.items(), key=lambda kv: -len(kv[0])) if body.startswith(k)), "")


def rock_size(piece):
    w, d = piece["size"][0], piece["size"][2]
    area = w * d
    return "Small" if area < 2 else "" if area < 8 else "Big" if area < 30 else "Huge"


def rock_hint(piece):
    """a boulder's hint: its size (the same word as in its name) and its region"""
    size, region = rock_size(piece).lower(), region_of(piece)
    return "A " + " ".join(x for x in (size, "rock", region and "from " + region) if x) + "."


def cliff_hint(piece):
    """a cliff's hint: its size and shape from the piece's `size`, what it is from its name, and its region"""
    w, h, d = piece["size"]
    span = max(w, d)
    size = "small" if max(span, h) < 8 else "" if max(span, h) < 20 else "large" if max(span, h) < 35 else "huge"
    shape = "tall" if h >= span else "low" if h * 3 <= span else ""
    noun = next((n for k, n in CLIFF_NOUNS if k in piece.get("name", "")), "cliff")
    look, region = ", ".join(x for x in (size, shape) if x), region_of(piece)
    return "A " + " ".join(x for x in (look, noun, region and "from " + region) if x) + "."


def rock_words(piece, taken):
    size = rock_size(piece)
    body = piece["id"][3:]
    flavour = next((v for k, v in sorted(FLAVOUR.items(), key=lambda kv: -len(kv[0])) if body.startswith(k)), "")
    base = " ".join(x for x in (size, flavour, "Rock") if x)
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base} {n}"
    return name, rock_hint(piece)


def hint_for(piece):
    """the hint a rule writes for a piece (boulders and cliffs), or None when its hint is written by hand"""
    if piece["id"].startswith("rk_"): return rock_hint(piece)
    if piece["id"].startswith(CLIFF_IDS): return cliff_hint(piece)
    return None


def words_for(piece, taken):
    """(name, hint) for a piece, or None when it has no row and is not a boulder"""
    if piece["id"] in WORDS: return WORDS[piece["id"]]
    if piece["id"].startswith("rk_"): return rock_words(piece, taken)
    return None


def apply(path=KIT):
    """rewrite kit.json: friendly name and hint on every piece, the old name in internalName (kept if already there)"""
    with open(path, encoding="utf-8", newline="") as f: text = f.read()
    kit = json.loads(text)
    nl = "\r\n" if "\r\n" in text else "\n"
    taken = set()
    for p in kit["pieces"]:
        if p["id"] in WORDS: taken.add(WORDS[p["id"]][0])
    missing = []
    out = []
    for p in kit["pieces"]:
        w = words_for(p, taken)
        if w is None:
            missing.append(p["id"]); out.append(p); continue
        taken.add(w[0])
        q = {}
        for k, v in p.items():
            if k == "name":
                q["name"] = w[0]
                q["hint"] = w[1]
                q["internalName"] = p.get("internalName") or v
            elif k not in ("hint", "internalName"): q[k] = v
        out.append(q)
    kit["pieces"] = out
    # one line per piece, as the file is written
    lines = text.split(nl)
    first = next(i for i, l in enumerate(lines) if l.lstrip().startswith('{"id"'))
    last = max(i for i, l in enumerate(lines) if l.lstrip().startswith('{"id"'))
    body = ["  " + json.dumps(p, ensure_ascii=False) + "," for p in out]
    body[-1] = body[-1].rstrip(",")
    lines[first:last + 1] = body
    new = nl.join(lines)
    json.loads(new)
    with open(path, "w", encoding="utf-8", newline="") as f: f.write(new)
    return missing


if __name__ == "__main__":
    print("no words for:", apply())

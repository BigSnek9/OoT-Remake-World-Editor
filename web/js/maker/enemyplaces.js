// THE ENEMIES BY DUNGEON (a design decision, 2026-11-17): the Enemies tab of Pieces lays its enemies
// out under the place you first meet them, in the order the game takes you there. Each row gets a small tag for Link's age then (Child, Adult) and a
// red skull for a boss. The first six places and what is in them were set by hand; the rest come from where the game itself puts each enemy (the kit's
// `areas`, read from the game's own rooms), checked against the Fextralife wiki's enemy list. An enemy the lists below don't name finds its place
// from its areas (the first, in the game's order); one with none goes under Others.
// Plain data and two small functions: pieces.js asks placeOf(); toolbox.js draws the tags.

// the places in the game's order, with Link's age while there
export const PLACES = [
  { id: "deku", label: "Deku Tree & Kokiri Forest", age: "child" },
  { id: "dodongo", label: "Dodongo's Cavern & Death Mountain", age: "child" },
  { id: "jabu", label: "Jabu-Jabu's Belly & Zora's River", age: "child" },
  { id: "field", label: "Hyrule Field & the Overworld", age: "child" },
  { id: "forest", label: "Forest Temple & Sacred Forest Meadow", age: "adult" },
  { id: "fire", label: "Fire Temple & Death Mountain Crater", age: "adult" },
  { id: "water", label: "Water Temple & Ice Cavern", age: "adult" },
  { id: "well", label: "Bottom of the Well", age: "child" },
  { id: "shadow", label: "Shadow Temple & Graveyard", age: "adult" },
  { id: "spirit", label: "Spirit Temple & the Desert", age: "adult" },
  { id: "ganon", label: "Ganon's Castle", age: "adult" },
  { id: "others", label: "Others", age: null },
];
const PLACE = new Map(PLACES.map((p) => [p.id, p]));

// each enemy (by the kit's piece id) under its place. The hand-made lists first, as given
const WHERE = {
  // Deku Tree / Kokiri Forest (the hand-made list; the Lost Woods' scrubs and Skull Kid with them)
  deku_baba: "deku", gohma_egg: "deku", gohma_larva: "deku", keese: "deku", deku_baba_withered: "deku", skulltula: "deku", boss_gohma: "deku", scrub_deku: "deku",
  scrub_mad: "deku", scrub_forest_stage: "deku", scrub_forest_stage_elder: "deku", skull_kid: "deku",
  // Dodongo's Cavern / Eldin (the hand-made list; Fire Keese and the Lizalfos Chief are there too)
  baby_dodongo: "dodongo", beamos: "dodongo", lizalfos: "dodongo", dodongo: "dodongo", armos: "dodongo", boss_dodongo: "dodongo", keese_fire: "dodongo", lizalfos_boss: "dodongo",
  // Jabu-Jabu's Belly / Zora's River (the hand-made list, every tentacle)
  octorok: "jabu", tentacle: "jabu", tentacle_blue: "jabu", tentacle_red: "jabu", bari: "jabu", biri: "jabu", stinger: "jabu", boss_barinade: "jabu", shabom: "jabu",
  big_octo: "jabu", tailpasaran: "jabu",
  // Hyrule / Overworld (the hand-made list, every Tektite; the Poes of the field with them)
  wolfos: "field", poe_big: "field", poe_field: "field", poe: "field", skulltula_gold: "field", peahat: "field", peahat_larva: "field", scrub_business: "field",
  skullwalltula: "field", guay: "field", guay_boss: "field", tektite_red: "field", tektite_blue: "field", stalchild: "field", stalchild_big: "field",
  // Forest Temple / Sacred Forest Meadow (the hand-made list; the Poe Sisters, the Bubbles and the Floormasters of the temple too)
  bubble_green: "forest", stalfos: "forest", moblin: "forest", club_moblin: "forest", boss_phantom_ganon: "forest", poe_sister: "forest", poe_meg: "forest",
  poe_beth: "forest", poe_joelle: "forest", bubble_blue: "forest", floormaster: "forest", floormaster_little: "forest", wallmaster: "forest",
  // Fire Temple / Death Mountain Crater
  torchslug: "fire", bubble: "fire", flare_dancer: "fire", boss_volvagia: "fire", crazy_floor_tile: "fire", trap_door: "fire", dinolfos: "fire",
  // Water Temple / Ice Cavern (Lake Hylia)
  tr_spike_ball: "water", shellblade: "water", dark_link: "water", boss_morpha: "water", keese_ice: "water", freezard: "water", wolfos_white: "water",
  flying_pot_ice_cavern: "water",
  // Bottom of the Well (the hand-made list: its Green Bubbles are under the Forest Temple, where they come first)
  dead_hand: "well", dead_hand_hand: "well", gibdo: "well", like_like: "well",
  // Shadow Temple / Graveyard
  redead: "shadow", poe_flat: "shadow", poe_sharp: "shadow", flying_pot_shadow_temple: "shadow", boss_bongo_bongo: "shadow",
  // Spirit Temple / the Desert (Gerudo Valley, the Fortress, the Haunted Wasteland, the Colossus)
  anubis: "spirit", iron_knuckle: "spirit", nabooru: "spirit", boss_twinrova: "spirit", boss_koume: "spirit", boss_kotake: "spirit", flying_pot: "spirit",
  bubble_white: "spirit", leever: "spirit", leever_big: "spirit", tricky_door_spirit_temple: "spirit", gerudo_thief: "spirit",
  // Ganon's Castle
  iron_knuckle_black: "ganon", iron_knuckle_white: "ganon", boss_ganondorf: "ganon", boss_ganon: "ganon",
};
// Link's age where it differs from its place's (met first as the other age)
const AGE = { wolfos: "adult", poe_big: "adult" };
// the bosses: a red skull on their rows (the dungeons' own, and the two named by hand: Big Octo, the big Guay)
const BOSSES = new Set(["boss_gohma", "boss_dodongo", "boss_barinade", "big_octo", "guay_boss", "boss_phantom_ganon", "boss_volvagia", "boss_morpha",
  "boss_bongo_bongo", "boss_twinrova", "boss_koume", "boss_kotake", "boss_ganondorf", "boss_ganon"]);
// an enemy the lists don't name: its first area in the game's order (the kit's area ids) decides
const AREA = {
  KokiriForest: "deku", InsideTheDekuTree: "deku", LostWood: "deku",
  DodongoCavern: "dodongo", DeathMountainTrail: "dodongo", GoronCity: "dodongo",
  InsideJabuJabuBelly: "jabu", ZoraRiver: "jabu", ZoraDomain: "jabu", ZoraFountain: "jabu",
  HyruleField: "field", Market: "field", HyruleCastle: "field", KakarikoVillage: "field", LonLonRanch: "field",
  SacredForestMeadow: "forest", ForestTemple: "forest",
  FireTemple: "fire", DeathMountainCrater: "fire",
  WaterTemple: "water", IceCavern: "water", LakeHylia: "water",
  BottomOfTheWell: "well",
  ShadowTemple: "shadow", Graveyard: "shadow",
  SpiritTemple: "spirit", DesertColossus: "spirit", HountedWasteland: "spirit", GerudoValley: "spirit", GerudoFortress: "spirit", GerudoTrainingGround: "spirit",
  InsideGanonCastle: "ganon", GanonCastle: "ganon",
};
const ORDER = PLACES.map((p) => p.id);

// placeOf(piece) → {id, label, age, boss}: the place an enemy is met first, Link's age then, and whether it is a boss
export function placeOf(p) {
  let id = WHERE[p.id];
  if (!id && Array.isArray(p.areas)) {
    const ids = p.areas.map((a) => AREA[a && a.id]).filter(Boolean);
    if (ids.length) id = ids.sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b))[0];
  }
  const place = PLACE.get(id || "others");
  return { id: place.id, label: place.label, age: AGE[p.id] || place.age, boss: BOSSES.has(p.id) || /^boss_/.test(p.id || "") };
}
// a place's index, for sorting (Others last)
export const placeIndex = (id) => { const i = ORDER.indexOf(id); return i < 0 ? ORDER.length : i; };

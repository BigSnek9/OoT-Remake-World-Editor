// What the Toolbox shows (MAKER.md 32), as plain data with no page: the kit's sections, what each piece is (moves, needs,
// age, options, holds items, search words), the filters, the sorts, favourites, recent and most used. toolbox.js draws it.
// The sections and kept pieces moved here from the old drawer.js (MAKER 14, 15, 23); recent pieces from hotbar.js.
// Where the server's kit gives a field the Toolbox reads it first; until then it is worked out from what the kit has:
//   moves  kit `moves` ("flies" | "walks" | "swims" | "stays") or `flies: true`; else: a known flyer, a swimmer (needs
//          water), an enemy that can patrol walks, the rest stays put; a piece on a rail (`mover`) is none of them
//   ages   kit `ages` (["child", "adult"]); none: unknown, so it passes either filter (needs it from the server's kit)
//   tags   kit `tags` (["spider", ...]) plus words from the name, hint, category, section, type, skins, needs, moves
//   holds  kit `offers.contents` (a chest, a pot, an enemy with drops)
import { local } from "../state.js";
import { api } from "../api.js";
import { editorRef } from "../editorref.js";
import { PLACES, placeOf, placeIndex } from "./enemyplaces.js";
import * as K from "./kits.js";
// (not shell.js: it loads the 3D view, and the tests page has none)
const toast = (...a) => { if (editorRef.ui && editorRef.ui.toast) editorRef.ui.toast(...a); };

// ---- the kit's sections (the server, MAKER 15) and the ones the Maker view shows (MAKER 23) ----
export const sectionsOf = (kit) => (kit && Array.isArray(kit.sections) && kit.sections.length ? kit.sections : null);
export function sectionOf(p, kit) {
  const s = sectionsOf(kit);
  if (!s) return p.category || "Props";
  return s.includes(p.section) ? p.section : s.includes("Props") ? "Props" : s[0];
}
// ---- the seven tabs (MAKER 36, commit 539d476: kit.tabs [{id, label, hint}], each piece's `tab`, null for the Rooms
// pieces; kit.enemyGroups [{id, label, untested}], an enemy's `group`). A kit without them keeps the sections below. ----
export const tabsKit = (kit) => !!(kit && Array.isArray(kit.tabs) && kit.tabs.length && kit.pieces.some((p) => "tab" in p));
export const homeTabOf = (p, kit) => (tabsKit(kit) ? p.tab || null : sectionOf(p, kit));
// (a piece you sent to another of the game's sections sits there instead: maker/kits.js, the right-click menu's Send to)
export function tabIdOf(p, kit) {
  const m = K.movedTo(p.id);
  return m && makerSections(kit).includes(m) ? m : homeTabOf(p, kit);
}
export const groupsOf = (kit) => (kit && Array.isArray(kit.enemyGroups) && kit.enemyGroups.length ? kit.enemyGroups : null);
export const ENEMY_TAB = "enemies";
const MAKER_ORDER = ["Enemies", "Props", "Traps", "Puzzles & journey"];
const MAKER_HIDDEN = ["Rooms", "My pieces"];
// (MAKER 35 item 3: every Prop is hidden in the Toolbox (tabs, All, search) until some are hand-picked. A piece with
// the kit flag `handPicked: true` comes back, in the Props tab, now named "Hand-picked props"; until then the tab is an
// empty place, kept even when the server's kit hides every prop itself (makerHidden). props.hidden = false shows them all, as
// before (the older tests).)
export const props = { hidden: true };
export const HAND_PICKED = "Hand-picked props";
const isProp = (p, kit) => sectionOf(p, kit) === "Props";
// (once the server's kit hides props itself (makerHidden on some), its flags decide: Water, which it keeps, stays)
const kitHides = new WeakMap();
const kitHidesProps = (kit) => { if (!kitHides.has(kit)) kitHides.set(kit, kit.pieces.some((p) => p.makerHidden && isProp(p, kit))); return kitHides.get(kit); };
const propHidden = (p, kit) => props.hidden && !p.handPicked && isProp(p, kit) && !kitHidesProps(kit);
const hiddenHere = (p, kit) => p.hidden || (p.makerHidden && !(p.handPicked && isProp(p, kit))) || propHidden(p, kit);
export const inMaker = (p, kit) => !hiddenHere(p, kit) && (tabsKit(kit) ? !!p.tab && makerSections(kit).includes(p.tab) : !sectionsOf(kit) || makerSections(kit).includes(sectionOf(p, kit)));
let msKit = null, msList = null, msProps = null;
// the sections shown, in this order: Enemies, Props, Traps, Puzzles & journey, then any new one (an older kit
// without sections: its categories)
export function makerSections(kit) {
  if (!kit) return [];
  if (msKit === kit && msProps === props.hidden) return msList;
  const secs = sectionsOf(kit);
  let list;
  // (the seven tabs, in the kit's order; the Props & Scenery one stays while props are hidden, even with none in it)
  if (tabsKit(kit)) list = kit.tabs.map((t) => t.id).filter((id) => kit.pieces.some((p) => p.tab === id && (!(p.makerHidden || p.hidden) || (id === "props" && props.hidden))));
  else if (!secs) list = [...new Set(kit.pieces.filter((p) => !p.makerHidden && !p.hidden).map((p) => p.category || "Props"))];
  else {
    const empty = (x) => { const ps = kit.pieces.filter((p) => sectionOf(p, kit) === x); return !ps.length || ps.every((p) => p.makerHidden || p.hidden); };
    // (the Hand-picked props place stays while props are hidden, even with none in it)
    const shown = secs.filter((x) => !MAKER_HIDDEN.includes(x) && ((x === "Props" && props.hidden && kit.pieces.some((p) => isProp(p, kit))) || !empty(x)));
    list = [...MAKER_ORDER.filter((x) => shown.includes(x)), ...shown.filter((x) => !MAKER_ORDER.includes(x))];
  }
  msKit = kit; msList = list; msProps = props.hidden;
  return list;
}
export const SECTION_ICON = {
  Props: '<path d="M5 2.5h6M5.6 2.5c-2.4 1.6-3 3.6-3 6 0 3 2.2 5 5.4 5s5.4-2 5.4-5c0-2.4-.6-4.4-3-6"/>',
  Enemies: '<path d="M3 9.5C3 5.6 5.2 2.5 8 2.5s5 3.1 5 7v3.2l-1.7-1.2-1.6 1.6L8 11.4l-1.7 1.7-1.6-1.6L3 12.7z"/><circle cx="6.2" cy="7.4" r=".9" fill="currentColor"/><circle cx="9.8" cy="7.4" r=".9" fill="currentColor"/>',
  Traps: '<path d="M1.5 13.5h13M2.5 13.5l2-6 2 6M6.5 13.5l2-9 2 9M10.5 13.5l2-6 2 6"/>',
  "Puzzles & journey": '<rect x="2" y="6.5" width="12" height="7" rx="1"/><path d="M2 9.5h12M3 6.5c0-2.2 2.2-4 5-4s5 1.8 5 4"/><rect x="7" y="8.6" width="2" height="2.2" rx=".4"/>',
  Water: '<path d="M2 6c1.5-1.2 2.5-1.2 4 0s2.5 1.2 4 0 2.5-1.2 4 0M2 10c1.5-1.2 2.5-1.2 4 0s2.5 1.2 4 0 2.5-1.2 4 0"/>',
  Rooms: '<path d="M2 5.5L8 2.5l6 3v6L8 14.5l-6-3z"/><path d="M2 5.5l6 3 6-3M8 8.5v6"/>',
  "My pieces": '<path d="M8 13.6S2.2 10.2 2.2 6.1A2.9 2.9 0 0 1 8 4.6a2.9 2.9 0 0 1 5.8 1.5c0 4.1-5.8 7.5-5.8 7.5z"/>',
};
// (the seven tabs' icons, by the kit's tab id)
SECTION_ICON.enemies = SECTION_ICON.Enemies;
SECTION_ICON.switches = '<rect x="2.5" y="10" width="11" height="3.5" rx="1"/><path d="M5.5 10V8.2a2.5 2.5 0 0 1 5 0V10"/>';
SECTION_ICON.doors = '<path d="M3 14V4.5a5 5 0 0 1 10 0V14M2 14h12M6 14V8M8 14V6.5M10 14V8"/>';
SECTION_ICON.platforms = '<rect x="2" y="9" width="12" height="3" rx=".8"/><path d="M5 9V6.5M11 9V6.5M3.5 4.5h9M6 2.8L3.5 4.5 6 6.2M10 2.8l2.5 1.7L10 6.2"/>';
SECTION_ICON.climbing = '<path d="M5 1.5v13M11 1.5v13M5 4.5h6M5 8h6M5 11.5h6"/>';   // (a ladder: the ladders and vine walls Link climbs)
SECTION_ICON.hazards = SECTION_ICON.Traps;
SECTION_ICON.treasure = '<rect x="2" y="6.5" width="12" height="7" rx="1"/><path d="M2 9.5h12M3 6.5c0-2.2 2.2-4 5-4s5 1.8 5 4"/><rect x="7" y="8.6" width="2" height="2.2" rx=".4"/>';
SECTION_ICON.props = SECTION_ICON.Props;
SECTION_ICON.people = '<circle cx="8" cy="5" r="2.6"/><path d="M3 14c.3-3.2 2.3-5 5-5s4.7 1.8 5 5"/>';   // (a head and shoulders: the characters who stand and talk)
// the short name under a tab's icon (its full name is in its tip)
SECTION_ICON.plants = '<path d="M8 14.5V7.5M8 9.5C5 9.5 3 7.6 3 4.5c3 0 5 1.9 5 5zM8 8c0-3 2-5 5-5 0 3-2 5-5 5z"/>';   // (a sprout: the game's plants)
SECTION_ICON.structures = '<path d="M2.5 14.5V6.5h11v8M2.5 6.5L8 2.5l5.5 4M6 14.5V11a2 2 0 0 1 4 0v3.5"/>';   // (an archway: walls and structures)
SECTION_ICON.cliffs = '<path d="M1.5 14.5h13M2.5 14.5L5.5 6l2 3 2.5-5.5 4 10.5"/>';   // (a crag: cliffs and rocks)
SECTION_ICON.logic = '<path d="M2.5 6l5.5-3 5.5 3v5.5L8 14.5l-5.5-3z" stroke-dasharray="2 1.6"/><path d="M2.5 6L8 9l5.5-3M8 9v5.5"/>';   // (a see-through box: the Logic Boxes, ../logicbox.js)
export const TAB_SHORT = { switches: "Switches", doors: "Doors", platforms: "Platforms", climbing: "Climbing", treasure: "Treasure", props: "Props", people: "People", plants: "Plants", structures: "Structures", logic: "Boxes", cliffs: "Cliffs" };
// (the Logic Boxes are "Boxes" in the list: a bare "Logic" in their purple read as the Logic tab in another colour and icon; a design decision, 2026-11-18: one
// colour and icon per part of the tool. Their full name, Logic Boxes, stays in the tip)
export const SECTION_TIP = {
  Enemies: "Monsters to fight",
  Props: "Fences, plants, pots, crates",
  Traps: "Spikes and blades",
  "Puzzles & journey": "Chests, switches, torches, signs",
  Water: "Water and terrain",
  Rooms: "Floors, walls, doors, shapes",
  "My pieces": "Your rooms and sets",
};
// a section's shown name where it differs from its key: "My pieces" stays the key the server and saved kits use (oot/capture.py SECTION); the
// user reads Objects (a design decision, 2026-11-23: Objects, not Piece, wherever it is shown)
export const SECTION_LABEL = { "My pieces": "My objects" };

// ---- kept pieces (MAKER 14: the server's POST /api/kit/keep, shared across browsers) ----
let keptKit = null, kept = new Set();
function keptSet(kit) {
  if (kit && keptKit !== kit) { keptKit = kit; kept = new Set(kit.pieces.filter((p) => p.kept).map((p) => p.type)); }
  return kept;
}
export const isKept = (p, kit) => keptSet(kit).has(p.type);
export async function setKept(p, kit, on, repaint) {
  const set = keptSet(kit), was = set.has(p.type);
  if (on) set.add(p.type); else set.delete(p.type);
  repaint();
  try {
    const r = await api.post("/api/kit/keep", { type: p.type, keep: !!on });
    if (r && Array.isArray(r.kept)) { kept = new Set(r.kept); keptKit = kit; }
  } catch (e) {
    console.warn("maker: keep", p.type, e);
    const s = keptSet(kit);
    if (was) s.add(p.type); else s.delete(p.type);
    toast(on ? "Couldn't keep it. Try again." : "Couldn't remove it. Try again.", "warn");
  }
  repaint();
}
// with the main pieces: the kit's trusted tier (`tier: "core"`; an older kit: proven in the game), or kept by the user.
// The rest is in the Experimental section (the old drawer's split, MAKER 14). The flask on a tile and the Proven /
// Experimental filter follow `proven` alone: seen working in the game or not.
export const isMain = (p, kit) => isKept(p, kit) || (p.tier ? p.tier === "core" : p.proven === "game");
export const isProven = (p) => p.proven === "game";

// ---- recent and most used (per browser) ----
const recent = local.get("maker.recent", {}) || {};
const uses = local.get("maker.uses", {}) || {};
export const recentOf = (id) => recent[id] || 0;
export const usesOf = (id) => uses[id] || 0;
// a piece was picked or placed: its time, and one more use
export function used(piece) {
  if (!piece) return false;
  recent[piece.id] = Date.now();
  uses[piece.id] = (uses[piece.id] || 0) + 1;
  local.set("maker.recent", recent);
  local.set("maker.uses", uses);
  return true;
}
// (tests: the in-memory lists set again, as given, and kept; a test never leaves its picks in this browser's Recent)
export const _usedReset = (rec = {}, use = {}) => {
  for (const k of Object.keys(recent)) delete recent[k];
  for (const k of Object.keys(uses)) delete uses[k];
  Object.assign(recent, rec); Object.assign(uses, use);
  local.set("maker.recent", recent); local.set("maker.uses", uses);
};
export const RECENT_MAX = 12;
// the last 12 used, newest first
export const recentIds = () => Object.entries(recent).sort((a, b) => b[1] - a[1]).slice(0, RECENT_MAX).map(([id]) => id);

// ---- favourites (per browser; the server as a fallback when this browser keeps nothing) ----
const FAV = "maker.favs";
let favs = new Set(local.get(FAV, []) || []);
let favStore = "local";   // "local" | "server" | "memory"
function storageWorks() {
  try { const k = "mapeditor.__t"; localStorage.setItem(k, "1"); localStorage.removeItem(k); return true; } catch (e) { return false; }
}
if (!storageWorks()) {
  favStore = "server";
  api.get("/api/prefs?key=favourites").then((r) => { if (r && Array.isArray(r.value)) favs = new Set(r.value); }, () => { favStore = "memory"; });
}
export const isFav = (id) => favs.has(id);
export const favList = () => [...favs];
export const favWhere = () => favStore;
export function setFav(id, on) {
  if (on) favs.add(id); else favs.delete(id);
  if (favStore === "local") local.set(FAV, [...favs]);
  else if (favStore === "server") api.post("/api/prefs", { key: "favourites", value: [...favs] }).catch(() => { favStore = "memory"; });
  return favs.has(id);
}
export const toggleFav = (id) => setFav(id, !favs.has(id));
export const _favReset = (list = []) => { favs = new Set(list); local.set(FAV, list); };   // (tests)

// ---- what a piece is ----
const FLYERS = /^Enemy_(Keese|Guay|Peahat|Bubble|Biri|Bari|Poe|Shabom|Anubis|Fairy)/;
// "flies" | "walks" | "swims" | "stays" | "" (moves on a rail: none of them)
export function movesOf(p) {
  if (["flies", "walks", "swims", "stays"].includes(p.moves)) return p.moves;
  if (p.flies === true || FLYERS.test(p.type || "")) return "flies";
  if (Array.isArray(p.needs) && p.needs.includes("water") && /^Enemy_/.test(p.type || "")) return "swims";
  if (p.mover) return "";
  const pat = p.settings && p.settings.behaviour && p.settings.behaviour.patrol;
  if (pat && pat.available) return "walks";
  return "stays";
}
// what it must be placed on: ["wall"] … or ["nothing"]
export const needsOf = (p) => (Array.isArray(p.needs) && p.needs.length ? p.needs : ["nothing"]);
// ["child", "adult"], or null (the kit doesn't say: either filter keeps it)
export const agesOf = (p) => (Array.isArray(p.ages) && p.ages.length ? p.ages : null);
// a row's tags (a design decision, 2026-11-17): Link's age when you first meet it ("child" | "adult" | null) and a boss's skull. Enemies: from where they are first
// met (enemyplaces.js); anything else: the kit's one age, when it has just one
export function tagsFor(p, kit) {
  if (tabIdOf(p, kit) === ENEMY_TAB || p.tab === ENEMY_TAB) { const w = placeOf(p); return { age: w.age, boss: w.boss, place: w.label }; }
  const a = agesOf(p);
  return { age: a && a.length === 1 ? a[0] : null, boss: false, place: null };
}
export const hasOptions = (p) => (Array.isArray(p.options) && p.options.length > 0) || !!(p.settings && Object.keys(p.settings).length);
export const holdsItems = (p) => !!(p.offers && p.offers.contents);
export const kitHas = (kit) => ({ ages: kit.pieces.some((p) => agesOf(p)), moves: kit.pieces.some((p) => p.moves || p.flies === true), tags: kit.pieces.some((p) => Array.isArray(p.tags)) });
const NEED_WORDS = { wall: "a wall", ceiling: "a ceiling", water: "water", sand: "sand" };
export const needsWords = (p) => (Array.isArray(p.needs) && p.needs.length ? `Needs ${p.needs.map((n) => NEED_WORDS[n] || n).join(" or ")}` : "");
const MOVE_TAGS = { flies: "flies flying fly air", walks: "walks walking patrol", swims: "swims swimming water", stays: "stays still" };
// every word a search can match, lower case (cached per piece)
const words = new WeakMap();
export function tagsOf(p, kit) {
  let w = words.get(p);
  if (w !== undefined) return w;
  const opt = (Array.isArray(p.options) ? p.options : []).flatMap((o) => [o.label, ...(o.values || []).map((v) => v && v.label)]);
  // (not the dungeon, area or region a piece came from: "fire" means fire things, not every Fire Temple piece)
  const tabLabel = tabsKit(kit) && p.tab ? (kit.tabs.find((t) => t.id === p.tab) || {}).label : null;
  const group = groupsOf(kit) && p.group ? (groupsOf(kit).find((g) => g.id === p.group) || {}).label : null;
  const parts = [p.name, p.hint, p.internalName, p.category, sectionOf(p, kit), tabLabel, group,
    String(p.type || "").replace(/^(Enemy|Obj|Npc|Land)_/, "").split(/[_\d]+/).join(" "),
    ...(Array.isArray(p.tags) ? p.tags : []), ...opt, ...(Array.isArray(p.needs) ? p.needs.map((n) => `needs ${n}`) : []),
    MOVE_TAGS[movesOf(p)] || "", holdsItems(p) ? "holds items contents" : "", p.mover ? "moves path rail moving" : "",
    /Switch/.test(p.type || "") && !/Shutter/.test(p.type || "") ? "switch" : "", /TBox/.test(p.type || "") ? "chest" : "",
    /_Fire(_|$)|Fire/.test(p.type || "") ? "fire" : ""];
  w = parts.filter(Boolean).join(" ").toLowerCase();
  words.set(p, w);
  return w;
}
// a piece's size class by its widest side (S under 1 m, M under 3 m, L under 8 m, XL beyond)
export function sizeClass(p) {
  if (!Array.isArray(p.size) || p.size.length !== 3) return "";
  const m = Math.max(...p.size.map(Number));
  return m < 1 ? "S" : m < 3 ? "M" : m < 8 ? "L" : "XL";
}
export const extent = (p) => (Array.isArray(p.size) ? Math.max(...p.size.map(Number)) : 0);

// ---- the tabs, filters and sorts ----
export const TAB_ALL = "all", TAB_FAV = "fav", TAB_RECENT = "recent";
export const PEOPLE_TAB = "people", PLANTS_TAB = "plants";
// the tabs All leaves out unless asked for (o.people, o.plants): the People (a design decision, 2026-11-15) and the
// Plants (their own tab, hidden from All by default); a tab the kit marks `notInAll` too. Their own tab and a search still show them
export function notInAll(kit) {
  const s = new Set([PEOPLE_TAB, PLANTS_TAB]);
  for (const t of (kit && Array.isArray(kit.tabs) ? kit.tabs : [])) if (t && t.notInAll) s.add(t.id);
  return s;
}
// the tabs a search outside them leaves out too (the kit's `notInSearch`): the Game Scene, thousands of the game's own pieces, found on its own tab only
export function notInSearch(kit) {
  return new Set((kit && Array.isArray(kit.tabs) ? kit.tabs : []).filter((t) => t && t.notInSearch).map((t) => t.id));
}
export const SCENE_TAB = "scene";
// (Full Rooms: each of the game's rooms with what is in it, oot/fullrooms.py; a heading per dungeon, the kit's `fullRoomGroups`, each room's `fullRoomGroup`)
export const FULLROOMS_TAB = "fullrooms";
export function tabsOf(kit) {
  return [{ id: TAB_ALL, label: "All", tip: "Every object" }, { id: TAB_FAV, label: "Favourites", tip: "Press F to star" },
    { id: TAB_RECENT, label: "Recent", tip: `Last ${RECENT_MAX} placed` },
    ...(tabsKit(kit) ? makerSections(kit).map((id) => { const t = kit.tabs.find((x) => x.id === id) || { label: id };
      return { id, label: t.label, short: TAB_SHORT[id] || null, tip: id === "props" && props.hidden ? `${t.label}` : t.hint ? `${t.label}` : t.label }; })
      : makerSections(kit).map((s) => (s === "Props" && props.hidden ? { id: s, label: HAND_PICKED, tip: `${HAND_PICKED}` }
      : { id: s, label: SECTION_LABEL[s] || s, tip: SECTION_TIP[s] || s }))),
    // (your own sections, after the game's: maker/kits.js)
    ...K.sections().map((s) => ({ id: s.id, label: s.name, short: s.name, tip: `${s.name}: a section of your own`, mine: true }))];
}
// a group of chips: several on in one group = any of them; groups together = all of them
export const FILTERS = [
  // (the "Tried in the game" filter is off with the rest of that talk: a design decision, 2026-11-13)
  { key: "needs", label: "Needs", values: [["wall", "A wall"], ["ceiling", "A ceiling"], ["water", "Water"], ["sand", "Sand"], ["nothing", "Nothing"]] },
  { key: "moves", label: "Moves", values: [["flies", "Flies"], ["walks", "Walks"], ["swims", "Swims"], ["stays", "Stays put"]] },
  { key: "age", label: "Link's age", values: [["child", "Child"], ["adult", "Adult"]] },
  { key: "more", label: "More", values: [["options", "Has options", "Settings or looks"], ["holds", "Can hold items", "Chests, pots, enemy drops"]] },
];
export const emptyFilters = () => Object.fromEntries(FILTERS.map((f) => [f.key, []]));
export const filterCount = (f) => FILTERS.reduce((n, g) => n + ((f && f[g.key]) || []).length, 0);
const TEST = {
  proof: (p, v) => (v === "proven" ? isProven(p) : !isProven(p)),
  needs: (p, v) => needsOf(p).includes(v),
  moves: (p, v) => movesOf(p) === v,
  age: (p, v) => { const a = agesOf(p); return !a || a.includes(v); },
  more: (p, v) => (v === "options" ? hasOptions(p) : holdsItems(p)),
};
// (no medallion filter: a design decision, 2026-11-16. The kit's `areas` on a piece is still there for whoever wants it)
// The orders. By kind first and the default (a design decision, 2026-11-16: All opened on a boss and rows of cliffs, A to Z): in All it is the kinds in the tabs'
// order, a heading each; in a tab it is that tab's pieces by name. Names sort as people read them: "Cliff 7" before "Cliff 13".
// By place leads since 2026-11-18 (people too by dungeon or area, as the Models page has them, in every list by default; a
// user can choose another order): a heading per place, any other order takes the headings away.
export const SORTS = [["place", "By place"], ["category", "By kind"], ["az", "A–Z"], ["most", "Most used"], ["recent", "Recently used"], ["size", "Size"]];
// THE PLACES (as the Models page has them: towns and villages first, where people are, then the dungeons). A piece's place is the kit's own `areaId` (where
// the game puts most of them); one the game puts in many places (`common`: pots, chests, crates) is under All over; one it puts nowhere is under Others.
// The Enemies tab keeps its own places (enemyplaces.js) and the Game Scene its areas (the kit's sceneGroups).
export const AREA_ORDER = ["KokiriForest", "LostWood", "SacredForestMeadow", "HyruleField", "Market", "HyruleCastle", "LonLonRanch", "KakarikoVillage", "Graveyard",
  "DeathMountainTrail", "GoronCity", "DeathMountainCrater", "ZoraRiver", "ZoraDomain", "ZoraFountain", "LakeHylia", "GerudoValley", "GerudoFortress",
  "GerudoTrainingGround", "HountedWasteland", "DesertColossus", "InsideTheDekuTree", "DodongoCavern", "InsideJabuJabuBelly", "ForestTemple", "FireTemple",
  "WaterTemple", "IceCavern", "BottomOfTheWell", "ShadowTemple", "SpiritTemple", "GanonCastle", "InsideGanonCastle", "SageRoom", "DreamWorld"];
export const ALL_OVER = "everywhere", NOWHERE = "others";
// areaOf(piece) → {id, label}: its place in every list but Enemies and the Game Scene
export function areaOf(p) {
  if (p.common) return { id: ALL_OVER, label: "All over the game" };
  const areas = Array.isArray(p.areas) ? p.areas.filter((a) => a && a.id) : [];
  const id = p.areaId || (areas[0] && areas[0].id) || null;
  if (!id) return { id: NOWHERE, label: "Others" };
  const a = areas.find((x) => x.id === id);
  return { id, label: p.area || (a && a.name) || String(id).replace(/([a-z])([A-Z])/g, "$1 $2") };
}
const areaIndex = (id) => { if (id === NOWHERE) return AREA_ORDER.length + 2; if (id === ALL_OVER) return AREA_ORDER.length + 1; const i = AREA_ORDER.indexOf(id); return i < 0 ? AREA_ORDER.length : i; };
const byName = (a, b) => String(a.name).localeCompare(String(b.name), undefined, { numeric: true, sensitivity: "base" });

// the pieces to show: {all (in the order asked for), main, exp (the same, split by proven), counts: {tab: n}, total, groups, groupOf, groupBy}.
// o: {tab, q, filters, sort, favFirst, only: Set of ids (the context chip) | null}. A search looks in every section's pieces, as the tab says.
// groups: the headings to lay the tiles under, [{id, label}], or null: the Enemies tab's enemy groups; in All, Favourites and Recent ordered By kind,
// the kinds (the tabs). groupOf(piece) → its heading's id.
export function query(kit, o = {}) {
  const pieces = kit.pieces.filter((p) => inMaker(p, kit));
  const q = String(o.q || "").trim().toLowerCase(), terms = q ? q.split(/\s+/) : [];
  const f = o.filters || {};
  const pass = pieces.filter((p) => {
    if (o.only && !o.only.has(p.id)) return false;
    if (terms.length) { const w = tagsOf(p, kit); if (!terms.every((t) => w.includes(t))) return false; }
    for (const g of FILTERS) { const on = f[g.key] || []; if (on.length && !on.some((v) => TEST[g.key](p, v, kit))) return false; }
    return true;
  });
  const rec = recentIds(), recSet = new Set(rec);
  // (a design decision, 2026-11-15: 263 people drown the rest. They stay on their own tab; All shows them when asked
  // (o.people) and while a search is typed, since a search looks everywhere)
  const left = notInAll(kit), asked = { [PEOPLE_TAB]: !!o.people, [PLANTS_TAB]: !!o.plants };
  const hush = notInSearch(kit);
  const inAll = (p) => { const t = tabIdOf(p, kit); return hush.has(t) ? false : terms.length > 0 || !left.has(t) || !!asked[t]; };
  const mine = K.kitSets();
  const inTab = (p, t) => (t === TAB_ALL ? inAll(p) : t === TAB_FAV ? favs.has(p.id) : t === TAB_RECENT ? recSet.has(p.id)
    : mine.has(t) ? mine.get(t).has(p.id) : tabIdOf(p, kit) === t);
  const counts = {};
  for (const t of tabsOf(kit)) counts[t.id] = pass.filter((p) => inTab(p, t.id)).length;
  const tab = counts[o.tab] !== undefined ? o.tab : TAB_ALL;
  const list = pass.filter((p) => inTab(p, tab));
  const secs = makerSections(kit);
  // (the names A to Z, or Z to A: a design decision, 2026-11-17. o.desc turns every order's names round)
  const nm = o.desc ? (a, b) => byName(b, a) : byName;
  const by = {
    place: nm,
    az: nm,
    category: (a, b) => secs.indexOf(tabIdOf(a, kit)) - secs.indexOf(tabIdOf(b, kit)) || nm(a, b),
    most: (a, b) => usesOf(b.id) - usesOf(a.id) || nm(a, b),
    recent: (a, b) => recentOf(b.id) - recentOf(a.id) || nm(a, b),
    size: (a, b) => extent(a) - extent(b) || nm(a, b),
  };
  const sort = tab === TAB_RECENT ? "recent" : by[o.sort] ? o.sort : SORTS[0][0];
  list.sort((a, b) => (o.favFirst ? favs.has(b.id) - favs.has(a.id) : 0) || by[sort](a, b));
  // (the Enemies tab: by the place you first meet them, in the game's order (enemyplaces.js; a design decision, 2026-11-17), each place sorted as asked.
  // The kit's groups (kit.enemyGroups: Swordsmen, Flyers…) are no longer the headings)
  // Only while the order is By place (the default): any other order is one list without headings
  const placed = sort === "place";
  const byPlace = placed && tab === ENEMY_TAB;
  if (byPlace) { const at = (p) => placeIndex(placeOf(p).id); list.sort((a, b) => at(a) - at(b)); }
  const out = { tab, all: list, main: list.filter((p) => isMain(p, kit)), exp: list.filter((p) => !isMain(p, kit)), counts, total: pieces.length, groups: null, groupOf: () => "", groupBy: "" };
  // (a place's heading says how many are under it, as the Models page's do)
  const counted = (gs, of) => { const n = new Map(); for (const p of list) { const id = of(p); n.set(id, (n.get(id) || 0) + 1); } return gs.map((g) => ({ ...g, count: n.get(g.id) || 0 })); };
  if (byPlace) { const of = (p) => placeOf(p).id; Object.assign(out, { groups: counted(PLACES, of), groupOf: of, groupBy: "place" }); }
  // (the Game Scene: a heading per area, in the order Link meets them (the kit's `sceneGroups`), each area sorted as asked: a design decision, 2026-11-17)
  else if (placed && tab === SCENE_TAB && Array.isArray(kit.sceneGroups) && kit.sceneGroups.length) {
    const gs = kit.sceneGroups.map((g) => ({ id: g.id, label: g.label })), at = new Map(gs.map((g, i) => [g.id, i]));
    const idx = (p) => (at.has(p.scene) ? at.get(p.scene) : gs.length);
    list.sort((a, b) => idx(a) - idx(b));
    for (const k of ["main", "exp"]) out[k].sort((a, b) => idx(a) - idx(b));
    const of = (p) => p.scene || "";
    Object.assign(out, { groups: counted(gs, of), groupOf: of, groupBy: "scene" });
  }
  // (Full Rooms: a heading per dungeon or boss stage, in the order Link meets them (the kit's `fullRoomGroups`), each sorted as asked)
  else if (placed && tab === FULLROOMS_TAB && Array.isArray(kit.fullRoomGroups) && kit.fullRoomGroups.length) {
    const gs = kit.fullRoomGroups.map((g) => ({ id: g.id, label: g.label })), at = new Map(gs.map((g, i) => [g.id, i]));
    const idx = (p) => (at.has(p.fullRoomGroup) ? at.get(p.fullRoomGroup) : gs.length);
    list.sort((a, b) => idx(a) - idx(b));
    for (const k of ["main", "exp"]) out[k].sort((a, b) => idx(a) - idx(b));
    const of = (p) => p.fullRoomGroup || "";
    Object.assign(out, { groups: counted(gs, of), groupOf: of, groupBy: "fullroom" });
  }
  // (every other list: a heading per area or dungeon, the Models page's order, All over and Others last; each place sorted as asked)
  // (no headings when not one piece has a place: one heading saying Others says nothing)
  else if (placed && list.some((p) => areaOf(p).id !== NOWHERE)) {
    const at = new Map();
    const key = (p) => { let k = at.get(p); if (!k) { k = areaOf(p); k.i = areaIndex(k.id); at.set(p, k); } return k; };
    const cmp = (a, b) => { const x = key(a), y = key(b); return x.i - y.i || (x.id < y.id ? -1 : x.id > y.id ? 1 : 0); };
    list.sort(cmp);
    for (const k of ["main", "exp"]) out[k].sort(cmp);
    const gs = [];
    for (const p of list) { const k = key(p); if (!gs.length || gs[gs.length - 1].id !== k.id) gs.push({ id: k.id, label: k.label }); }
    const of = (p) => key(p).id;
    Object.assign(out, { groups: counted(gs, of), groupOf: of, groupBy: "area" });
  }
  // (the kinds as headings: only where more than one kind can show, and only while the order keeps a kind's pieces together)
  else if (sort === "category" && !o.favFirst && (tab === TAB_ALL || tab === TAB_FAV || mine.has(tab)) && new Set(list.map((p) => tabIdOf(p, kit))).size > 1) {
    const names = tabsOf(kit);
    Object.assign(out, { groups: secs.map((id) => ({ id, label: (names.find((t) => t.id === id) || {}).label || id })), groupOf: (p) => tabIdOf(p, kit), groupBy: "kind" });
  }
  return out;
}

// Shared state of the viewer: what is open, what is shown, the objects (by hash), and a small event bus.
// Lens settings (flag overrides, time, look, quality, view-as) live here and in localStorage, never in the mod.
import * as THREE from "three";

export const $ = (id) => document.getElementById(id);
export function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

export const ROLES = ["Interactive", "Characters", "Exits", "Logic", "Scenery"];
const css = getComputedStyle(document.documentElement);
export const ROLE_COLOR = Object.fromEntries(ROLES.map((r) => [r, new THREE.Color(css.getPropertyValue("--" + r.toLowerCase()).trim() || "#888")]));
export const KIND_LABEL = { Child: "separate layouts: edits affect Child only", Adult: "separate layouts: edits affect Adult only",
  Shared: "shared layout: edits affect both ages", Set: "a cutscene or stage set" };

// per-browser settings (never in the mod)
export const local = {
  get(key, def) { try { const v = localStorage.getItem("mapeditor." + key); return v === null ? def : JSON.parse(v); } catch (e) { return def; } },
  set(key, v) { try { localStorage.setItem("mapeditor." + key, JSON.stringify(v)); } catch (e) { /* (private mode) */ } },
};

export const S = {
  areas: [], area: null, set: null, data: null, mod: null, mode: "view",
  objs: new Map(),      // hash -> the object as shown (original + changes); see objects below
  orig: new Map(),      // hash -> the object as in the game files
  list: [],             // [...objs.values()], kept in step
  incoming: new Map(),  // hash -> [hashes of objects linking to it]
  preview: new Map(),   // hash -> {p, r, s}: moved on screen only (editor.scene.preview)
  overrides: new Map(), // flag -> true / false, set by hand (the state's base is New game: nothing set)
  flagDefaults: new Map(), // flag -> the game's starting value for this set (the server's GET /api/flags), used when nothing is set by hand
  hidden: new Set(["role:none"]), // "role:X", "type:X", "cond:X", "file:X" keys switched off with the eye
  locked: new Set(["Scenery"]),   // roles that can't be clicked in 3D
  open: new Set(["g:Interactive", "g:Characters", "g:Exits"]),
  search: "", groupby: "role", ghost: "ghost", scenery: "solid", look: "tex", geo: new Map(),
  sel: null,            // the primary selected hash (or null)
  selection: [],        // every selected hash, primary first
  quality: "full",      // (the lit look's detail: always Best since 2026-11-23, a design decision: the Fast detail did not work;
                        // a "fast" kept in this browser from before is not read. lens.js setQuality stays for tests)
  viewAs: local.get("viewAs", "Child"),            // shared layouts: which age to look as (lens)
  logicFollow: local.get("logicFollow", true),     // logic drawn only where the selection touches it
  logicShow: new Set(local.get("logicShow", [])),  // logic families always drawn
  links: local.get("links", "selection"),          // "selection" | "kind" | "off"
  linkKind: null,
  linkHover: null,                                 // the inspector row the mouse is on (its link line shows)
  rooms: new Set(),                                // rooms shown (empty: all); "none" = objects with no room
  roomDim: { on: false, active: null },            // YOUR ROOMS (edit/roompick.js): on while the map has rooms; your objects not in `active` (null: Outside) draw dimmed (scene.js roomDimmed)
  chips: new Set(),                                // outliner filters: "drop", "cond", "changed"
  names: new Map(),                                // type -> friendly name (the server's catalogue)
  nameFrom: new Map(),                             // type -> "game" | "guess" | ... (where that name came from)
  items: null,                                     // item value -> {name, nameFrom} (the server's /api/items)
  typeInfo: new Map(),                             // type -> {bounds, role, model, base} for types not in the area (POST /api/typeinfo)
  provisional: new Set(),                          // types drawn with a stand-in size until their real one arrives
};
for (const [f, v] of local.get("overrides", [])) S.overrides.set(f, !!v);
export const ENV = { hour: 12, weather: "bluesky", light: null };

// the plain name of a type (the server's catalogue), or null; the item an object gives, by its name when known
export const nameOf = (type) => S.names.get(type) || null;
// an object's own plain name (the server puts "name" on every layout object, e.g. "Chest"), else its type's
export const objName = (a) => (a.name && a.name !== a.type ? a.name : null) || nameOf(a.type);
export const nameGuessed = (type) => S.nameFrom.get(type) === "guess";
export function itemName(value) { const i = S.items && S.items.get(value); return i && i.name ? i.name : value; }
export const DROP_KEYS = ["Drop__DropActor", "DropViewActor", "Drop__CheckActor"];
export function givesOf(a) { const d = (a.raw && a.raw.Dynamic) || {}; const k = DROP_KEYS.find((x) => typeof d[x] === "string" && d[x]); return k ? d[k] : null; }

// ---------- events ----------
const handlers = new Map();
export function on(name, fn) {
  if (!handlers.has(name)) handlers.set(name, new Set());
  handlers.get(name).add(fn);
  return () => handlers.get(name).delete(fn);
}
export function emit(name, payload) {
  for (const fn of [...(handlers.get(name) || [])]) {
    try { fn(payload); } catch (e) { console.error(`editor event ${name}:`, e); }
  }
}

// ---------- objects, by hash ----------
export function setObjects(actors) {
  S.orig = new Map(actors.map((a) => [a.hash, a]));
  S.objs = new Map(actors.map((a) => [a.hash, a]));
  S.preview = new Map();
  reindex();
}
export function reindex() {
  S.list = [...S.objs.values()];
  S.incoming = new Map();
  for (const a of S.list) for (const l of a.links || []) {
    if (!S.incoming.has(l.to)) S.incoming.set(l.to, []);
    S.incoming.get(l.to).push(a.hash);
  }
}
export const objects = {
  get: (hash) => S.objs.get(hash) || null,
  original: (hash) => S.orig.get(hash) || null,
  all: () => S.list,
};
// the object where it is drawn now: with an on-screen preview applied
export function shownObject(a) {
  const pv = S.preview.get(a.hash);
  return pv ? { ...a, ...pv } : a;
}
export function kindOfSet() {
  const area = S.areas.find((x) => x.name === S.area);
  const s = area && area.sets.find((x) => x.name === S.set);
  return s ? s.kind : null;
}

// ---------- the state lens: what shows ----------
// a flag's value in the lens: set by hand, else the layout's age for Sequence_IsChildhood (shared layouts and sets: View as),
// else not set (New game)
export function flagValue(flag) {
  if (S.overrides.has(flag)) return S.overrides.get(flag);
  if (flag === "Sequence_IsChildhood") { const k = kindOfSet(); return k === "Child" ? true : k === "Adult" ? false : S.viewAs !== "Adult"; }
  if (S.flagDefaults.has(flag)) return S.flagDefaults.get(flag);   // (a Bool's start value, or a BoolExp worked out from the flags it names)
  return false;
}
// the game's own logic groups a piece is in (oot/ties.py: S.data.groups, [{id, title, explain, sure, members: [{hash, slot}]}]): an exit's
// walk-in box is tied to its exit only this way
let groupData = null, groupIndex = new Map();
export function groupsOf(hash) {
  if (!S.data || !Array.isArray(S.data.groups)) return [];
  if (groupData !== S.data) {
    groupData = S.data;
    groupIndex = new Map();
    for (const g of S.data.groups) for (const m of g.members || []) { if (!groupIndex.has(m.hash)) groupIndex.set(m.hash, []); groupIndex.get(m.hash).push(g); }
  }
  return groupIndex.get(hash) || [];
}
export const GROUP_LINES = 24;   // (a bigger group: no lines from each member, only its row in the panel)
export function shownInState(a) { return !a.cond || (a.cond.not ? !flagValue(a.cond.flag) : flagValue(a.cond.flag)); }
export function eyeHidden(a) {
  return S.hidden.has("role:" + a.role) || S.hidden.has("type:" + a.type) || S.hidden.has("file:" + a.file) ||
    S.hidden.has("cond:" + (a.cond ? a.cond.flag : ""));
}
export const hasDrop = (a) => { const d = a.raw && a.raw.Dynamic; return !!d && Object.keys(d).some((k) => /Drop/.test(k) && d[k] !== "" && d[k] != null); };
let changesGetter = () => null;
export const changesApi = () => changesGetter();
export function setChangesGetter(fn) { changesGetter = fn; }
export const isChanged = (a) => { const ch = changesApi(); try { return !!(ch && ch.of && ch.of(a.hash).length); } catch (e) { return false; } };
// search text and the outliner's chips
export function matches(a) {
  if (S.chips.size) {
    if (S.chips.has("drop") && !hasDrop(a)) return false;
    if (S.chips.has("cond") && !a.cond) return false;
    if (S.chips.has("changed") && !isChanged(a)) return false;
  }
  if (!S.search) return true;
  const q = S.search;
  const name = S.names.get(a.type);
  return a.type.toLowerCase().includes(q) || (a.label || "").toLowerCase().includes(q) || a.hash.includes(q) ||
    !!(name && name.toLowerCase().includes(q)) || !!(a.cond && a.cond.flag.toLowerCase().includes(q));
}
export const typing = () => {
  const e = document.activeElement;
  if (!e) return false;
  if (e.tagName === "INPUT") return !["checkbox", "radio", "button", "range", "color", "submit", "reset"].includes(e.type);   // (a ticked box keeps keys working)
  return ["SELECT", "TEXTAREA"].includes(e.tagName) || e.isContentEditable;
};

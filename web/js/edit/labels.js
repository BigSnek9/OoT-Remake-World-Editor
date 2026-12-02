import { logicBoxOf, warpNameOf } from "../logicbox.js";
// Plain names for the editing tools' panels: an object's label from its *current* state (oot/level.py label(), ported, so an
// edited chest is titled by what it gives now), and item names from the server's GET /api/items ("TBox_Rupee_Red" ->
// "Red Rupee"). Real IDs stay available to callers for hover titles.
// (MAKER 26: the answer may also be the server's item table {items: [...], groups: [names in order]}; itemGroups())
let items = null, loading = null, groups = null;
const listOf = (r) => (Array.isArray(r) ? r : r && Array.isArray(r.items) ? r.items : []);
const groupsOf = (r) => (r && !Array.isArray(r) && Array.isArray(r.groups) ? r.groups.slice() : null);

export function loadItems(api) {
  if (items) return Promise.resolve(items);
  if (!loading) {
    loading = api.get("/api/items")
      .then((r) => { items = new Map(listOf(r).filter((i) => i && i.value).map((i) => [i.value, i])); groups = groupsOf(r); return items; })
      .catch(() => { loading = null; return null; });   // (tried again next time)
  }
  return loading;
}
export function setItems(list) { items = list ? new Map(listOf(list).map((i) => [i.value, i])) : null; groups = groupsOf(list); loading = null; }   // (tests)
// the server's group order, or null (itemgrid.js GROUPS then)
export const itemGroups = () => (groups ? groups.slice() : null);

// the item's name, or null when it is not a known item value
export function itemName(v) {
  const i = items && typeof v === "string" ? items.get(v) : null;
  return i && i.name ? i.name : null;
}
export const itemGuessed = (v) => { const i = items && items.get(v); return !!(i && i.nameFrom && i.nameFrom !== "game"); };

// Plain names for types: the kit's names (what the palette called the piece) first, then the game's own names that
// the layout records carry (`name`, the server's level.py), then the item list. setTypeNames(map, {kit}) adds to it.
const kitNames = new Map(), gameNames = new Map();
export function setTypeNames(entries, { kit = false } = {}) {
  const m = kit ? kitNames : gameNames;
  if (entries === null) { m.clear(); return; }
  for (const [t, n] of entries) if (t && typeof n === "string" && n && n !== t) m.set(t, n);
}
// Where an exit leads, as a player knows it (oot/level.py place): every game map's name, from GET /api/areas (a scene of its own by its title, else its area's).
const placeNames = new Map();
export function setPlaceNames(areas) {
  placeNames.clear();
  for (const a of areas || []) for (const s of a.sets || []) placeNames.set(s.name, s.title || a.title || a.name);
}
export function typeName(t) { return kitNames.get(t) || gameNames.get(t) || itemName(t) || null; }
const givesWord = (t) => (/^(Obj_TBox|TBox|Tbox)/.test(t) ? "gives" : "drops");

const PREFIXES = new Set(["Obj", "Land", "Npc", "Enemy", "Item", "FldObj"]);
export function shortType(t) {
  t = String(t || "");
  const i = t.indexOf("_");
  return (i > 0 && PREFIXES.has(t.slice(0, i)) ? t.slice(i + 1) : t).replace(/_/g, " ");
}

// label(actor) from oot/level.py. names: true uses item names for "drops" (the ledger); false keeps the server's
// ID-based form (the scene, so changed and unchanged objects read alike in the viewer's outliner).
export function labelOf(raw, { names = true } = {}) {
  if (!raw || !raw.Gyaml) return "";
  const short = (names && typeName(raw.Gyaml)) || shortType(raw.Gyaml);
  const dyn = raw.Dynamic || {};
  for (const k of Object.keys(dyn).sort()) if (k.startsWith("NextBanc") && typeof dyn[k] === "string" && dyn[k]) return `${short} · → ${placeNames.get(dyn[k]) || dyn[k]}`;
  for (const k of ["RequestEventName", "EventName", "StartEventName"]) if (typeof dyn[k] === "string" && dyn[k]) return `${short} · ${dyn[k]}`;
  const drop = dyn.Drop__DropActor;
  if (typeof drop === "string" && drop) {
    const n = names && itemName(drop);
    return `${short} · ${givesWord(raw.Gyaml)} ${n || (drop.includes("_") ? drop.slice(drop.indexOf("_") + 1) : drop).replace(/_/g, " ")}`;
  }
  if (typeof raw.Name === "string" && raw.Name) return `${short} · ${raw.Name}`;
  return short;
}

// A piece's plain name (MAKER.md 13): the kit piece of its type whose own Dynamic keys it still has (three chests share
// one type: Treasure Chest, Purple Rupee Chest, Key Chest), else the first of that type (as the viewer's chip and palette),
// else the game's label. a: the object as shown (editor.objects.get).
// the kit's pieces of a type (and of its base type), in the kit's order: an index made once per kit list (and again if pieces are added to it), so a name
// costs a lookup, not a pass over the whole kit (a map of 6,000 objects is named in one go for the numbers below)
const kitIndex = new WeakMap();   // kit.pieces -> {n, by: Map(type -> [piece])}
function kitByType(pieces, type, base) {
  let ix = kitIndex.get(pieces);
  if (!ix || ix.n !== pieces.length) {
    ix = { n: pieces.length, by: new Map() };
    for (const p of pieces) { if (!p) continue; let l = ix.by.get(p.type); if (!l) ix.by.set(p.type, (l = [])); l.push(p); }
    kitIndex.set(pieces, ix);
  }
  const one = ix.by.get(type) || [];
  if (base === type) return one;
  const two = ix.by.get(base) || [];
  return two.length ? pieces.filter((p) => p && (p.type === type || p.type === base)) : one;
}
export function pieceName(editor, changes, a, { own: mine = true } = {}) {
  if (!a) return "object";
  // (a character of the level: the name the user gave it)
  const person = changes && changes.characterOf && a.hash ? changes.characterOf(a.hash) : null;
  if (person && person.name) return person.name;
  // (a piece the user named: that name)
  const own = mine && changes && changes.labelOf && a.hash ? changes.labelOf(a.hash) : null;
  if (own) return own;
  if (a.camera) return "Camera";   // (a Camera piece: never the Link Spot tile's name, which shares its type)
  const warp = warpNameOf(a);   // (a Warp Corridor's ends and spots, a Warp Door and its spot: edit/warp.js)
  if (warp) return warp;
  const box = a.spot || a.cutBox || a.walkBox || a.loadZone || a.oob || a.lightZone || a.roomChange ? logicBoxOf(a) : null;   // (a Logic Box told by its mark: its own tile's name, not the Trigger Box's)
  if (box) return box.name;
  // (one of the game's own spots: its name by its own Name, oot/ties.py, "Exit walk-out spot"; never the Link Spot tile's, which shares its type)
  if (a.type === "DestinationAnchor" && !a.added && !a.spot) return a.name && a.name !== "Event anchor" && a.name !== a.type ? a.name : "Event spot";
  // (a *_NoBake / *_UnBake twin is the same thing, its light not baked in: the chest that appears is Obj_TBox_A_01_NoBake, a Small Chest; oot/appear.py, tasks/ITEMS.md [files])
  const base = String(a.type || "").replace(/_MkS$/, "").replace(/_(NoBake|UnBake)$/, "");
  const kit = editor && editor.maker && editor.maker.kit;
  const same = kit && Array.isArray(kit.pieces) ? kitByType(kit.pieces, a.type, base) : [];
  if (same.length) {
    const dyn = { ...((a.raw && a.raw.Dynamic) || {}), ...(a.dynamic || {}) };
    let best = same[0], score = -1;
    for (const p of same) {
      const keys = Object.entries(p.dynamic || {});
      if (keys.every(([k, v]) => JSON.stringify(dyn[k]) === JSON.stringify(v)) && keys.length > score) { best = p; score = keys.length; }
    }
    if (best.name) return best.name;
  }
  const p = changes && changes.kitPieceOf ? changes.kitPieceOf(a.type) : null;
  return (p && p.name) || a.label || a.type || "object";
}

// AN OBJECT'S NAME AS EVERY PANEL SHOWS IT (the Logic page's chips, the connection card, Properties' title, the right-click menu): its plain name
// (pieceName), with a number when two or more objects of this map show that same plain name, so different objects never read alike in one list
// ("Deku Baba 1" … "Deku Baba 4", whatever their types: two types can share one player's name). One count per shown name, over the game's objects and
// the ones placed here alike, in the map's own order (the game's in their layout's order, then the placed ones in the order placed), so placing one
// never renumbers the others. A name of the user's own, or a character's, is never numbered and not counted. The index is made once per change of the
// map's objects (state.js reindex makes a new list on every add, change and delete) or of the kit, and only when a name is asked.
const shownIndex = new WeakMap();   // editor -> {list, kit, changes, ver, num: Map(hash -> number)}
// (a count of the mod's changes, so a name given or taken away is seen even when the objects stay the same: null for a changes without events)
const changeCount = new WeakMap();
function versionOf(changes) {
  if (!changes || typeof changes.on !== "function") return null;
  let c = changeCount.get(changes);
  if (!c) { c = { v: 0 }; changeCount.set(changes, c); try { changes.on("changes:updated", () => { c.v++; }); } catch (e) { return null; } }
  return c.v;
}
const ownName = (changes, a) => !!a && !!a.hash && ((changes && changes.labelOf && changes.labelOf(a.hash)) || (changes && changes.characterOf && (changes.characterOf(a.hash) || {}).name));
function shownNumbers(editor, changes) {
  const list = (editor && editor.objects && editor.objects.all && editor.objects.all()) || [];
  const kit = editor && editor.maker && editor.maker.kit;
  const ver = versionOf(changes);
  let ix = editor ? shownIndex.get(editor) : null;
  if (ix && ix.kit === kit && ix.changes === changes && ix.ver === ver) {
    if (ix.list === list) return ix.num;
    // (a new array of the very same objects, as a caller that copies its list hands it, with no change to the mod since: the same index, checked in one
    // pass, never made again)
    let same = ver !== null && ix.list.length === list.length;
    for (let i = 0; same && i < list.length; i++) same = ix.list[i] === list[i];
    if (same) { ix.list = list; return ix.num; }
  }
  const groups = new Map();
  for (const o of list) {
    if (!o || o.ghost || ownName(changes, o)) continue;
    const n = pieceName(editor, changes, o, { own: false });
    let g = groups.get(n);
    if (!g) groups.set(n, (g = []));
    g.push(o.hash);
  }
  const num = new Map();
  for (const g of groups.values()) if (g.length > 1) g.forEach((x, i) => num.set(x, i + 1));
  ix = { list, kit, changes, ver, num };
  if (editor) shownIndex.set(editor, ix);
  return num;
}
export function shownName(editor, changes, a) {
  if (!a) return "object";
  const n = pieceName(editor, changes, a);
  if (a.ghost || ownName(changes, a)) return n;
  const k = shownNumbers(editor, changes).get(a.hash);
  return k ? `${n} ${k}` : n;
}

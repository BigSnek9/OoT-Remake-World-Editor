// The shell: loading an area, selection, the state lens refresh, object changes from the editing tools, mount slots and toasts.
import { S, $, el, emit, setObjects, reindex, kindOfSet, local } from "./state.js";
import { api } from "./api.js";
import { resize } from "./core.js";
import { draw, drawSelection, clearScene, requestDraw, START_HIDDEN } from "./scene.js";
import { applyLook, loadEnv, loadBake, loadProbes, disposeBake, disposeProbes } from "./lighting.js";
import { loadModels, fetchModels, disposeModels, ensureModels } from "./models.js";
import { editorRef } from "./editorref.js";
import { loadTerrain, fetchTerrain, disposeTerrain } from "./terrain.js";
import { releaseTextures } from "./materials.js";
import { placeCamera, view, bindInput, camText } from "./camera.js";
import { renderTopbar, initTopbar, noteRecent, friendly } from "./topbar.js";
import { gameWorlds } from "./worlds.js";
import { initLens } from "./lens.js";
import { initTabs } from "./tabs.js";
import { initTopFit } from "./topfit.js";
import { noteError, initReport } from "./report.js";
import { closeMenu } from "./ui.js";
import { startLoad, arrived, part, step, failLoad } from "./loader.js";
import { showHome, hideHome } from "./home.js";

// ---------- selection ----------
// hashes: an array of hashes, one hash, or null/[] for none. from: "view" | "list" | "api"
export function select(hashes, from = "api") {
  const list = hashes == null ? [] : Array.isArray(hashes) ? hashes : [hashes];
  const sel = [...new Set(list.map(String))].filter((h) => S.objs.has(h));
  const same = sel.length === S.selection.length && sel.every((h, i) => h === S.selection[i]), was = S.selection;
  S.selection = sel;
  S.sel = sel[0] || null;
  // (in the game's look a Camera piece shows only while it or what it films is selected: scene.js)
  const camAt = (hs) => hs.length > 0 && S.look === "game" && (hs.some((h) => { const a = S.objs.get(h); return !!(a && a.camera); }) || S.list.some((a) => a.camera && hs.includes(a.camera.for)));
  if (S.logicFollow || S.scenery === "hidden" || (!same && (camAt(sel) || camAt(was)))) requestDraw();   // (logic that follows the selection; hidden scenery when selected)
  drawSelection();
  if (!same) emit("selection:changed", { hashes: [...sel], from });
}

// the selection tidied at the next frame (after many object changes)
let refreshQueued = false;
export function requestRefresh() {
  if (refreshQueued) return;
  refreshQueued = true;
  requestAnimationFrame(() => {
    refreshQueued = false;
    S.selection = S.selection.filter((h) => S.objs.has(h));
    S.sel = S.selection[0] || null;
  });
}

// ---------- objects changed by the editing tools ----------
const DEFAULTS = { r: [0, 0, 0], s: [1, 1, 1], links: [], cond: null, file: "Dynamic", raw: {} };
// A type the open area does not have (placed from the palette or the Add tab): its role from the server's type info
// when known, else from its prefix as the server would; never "Logic" by default (logic is hidden until selected, which
// made placed pieces invisible). Its size and model arrive through needTypes().
// (The Hit Box, oot/hitbox.py, is a Logic helper as the Trigger Box is, shown by the same Triggers switch: its type is in no area to copy the role from.)
const LOOK_ZONE = /^(EnvPaletteTimeTableChangeArea|FixedEnvPaletteChangeArea|WeatherPaletteChangeArea)$/;
const guessRole = (t) => (S.typeInfo.has(t) ? S.typeInfo.get(t).role
  : t === "AtHitPerceiveAreaActor" || t === "OcarinaPoint_Base" || LOOK_ZONE.test(t) ? "Logic"      // (and a look zone, the Light Zone's actor: oot/lightzone.py; and a Song Spot, oot/ocarina.py)
  : /^(Land_|Tree_)/.test(t) ? "Scenery" : /^(Enemy_|Npc_|Animal_|EnvironmentalAnimal_)/.test(t) ? "Characters" : "Interactive");
function normalise(o) {
  if (!o || typeof o.hash !== "string" || !/^0x[0-9a-f]{16}$/.test(o.hash)) throw new Error("upsert: hash must be a string \"0x\" + 16 lowercase hex digits");
  if (!o.type || !Array.isArray(o.p)) throw new Error("upsert: type and p are required");
  const like = S.list.find((b) => b.type === o.type);
  const a = { ...DEFAULTS, role: like ? like.role : guessRole(o.type), label: o.type, ...o };
  if (!like && !o.role) a.roleGuessed = true;
  if (a.hasScale === undefined) a.hasScale = !!(a.raw && "Scale" in a.raw);
  return a;
}
// Size, role and shapes for types the area's files do not have. Until they arrive the object is a dashed ≈ box of the
// kit piece's size (else 1 m), pickable like any box: anything placed is always visible and selectable.
const typeWait = new Map();   // type -> promise
export function needTypes(types) {
  if (!S.data) return Promise.resolve();
  const missing = [...new Set(types)].filter((t) => !S.data.bounds[t] || S.provisional.has(t));
  const fresh = missing.filter((t) => !typeWait.has(t));
  for (const t of missing) if (!S.data.bounds[t]) { S.data.bounds[t] = provisionalBounds(t); S.provisional.add(t); }
  if (fresh.length) {
    const set = S.set;
    const p = (async () => {
      const info = await api.post("/api/typeinfo", { types: fresh }).catch(() => ({}));
      if (S.set !== set) return;
      for (const [t, v] of Object.entries(info || {})) {
        S.typeInfo.set(t, v);
        if (v.bounds) { S.data.bounds[t] = v.bounds; S.provisional.delete(t); }
        if (v.marker) (S.data.markers || (S.data.markers = {}))[v.base || t] = v.marker;      // (an effect piece with no model: scene.js colours its box by this)
        if (v.wallWho) (S.data.wallWho || (S.data.wallWho = {}))[v.base || t] = v.wallWho;      // (who a wall stops: a Horse Wall placed where the area has none, walls.js)
        for (const a of S.objs.values()) if (a.type === t && a.roleGuessed && v.role) a.role = v.role;
      }
      const withModel = fresh.filter((t) => !info || !info[t] || info[t].model !== false);
      if (withModel.length) await ensureModels(withModel).catch(() => []);
      if (S.set !== set) return;
      for (const t of fresh) {   // (no database size: the decoded shapes' own box)
        const g = S.geo.get(t);
        if (S.provisional.has(t) && g) {
          if (!g.boundingBox) g.computeBoundingBox();
          S.data.bounds[t] = [g.boundingBox.min.toArray(), g.boundingBox.max.toArray()];
          S.provisional.delete(t);
        }
      }
      reindex(); requestDraw(); requestRefresh();
    })();
    for (const t of fresh) typeWait.set(t, p);
    p.finally(() => { for (const t of fresh) typeWait.delete(t); });
  }
  return Promise.all(missing.map((t) => typeWait.get(t)).filter(Boolean));
}
function provisionalBounds(t) {
  const piece = editorRef.maker && editorRef.maker.kit && editorRef.maker.kit.pieces.find((p) => p.type === t || p.type + "_MkS" === t);
  // the kit's own box: its bounds, else its size on its pivot ("center": around the origin). A reported bug, 2026-11-15: trigger boxes had a dashed
  // line that never lined up: the Trigger Box's origin is its centre, and this stood its box ON the origin, half its height above the dashed one
  // the editor draws from the kit (edit/snap/boxes.js). One rule for both now.
  const b = piece && piece.bounds;
  if (Array.isArray(b) && b.length === 2 && b.every((v) => Array.isArray(v) && v.length === 3 && v.every((x) => Number.isFinite(Number(x))))) return [b[0].map(Number), b[1].map(Number)];
  const s = piece && Array.isArray(piece.size) ? piece.size.map(Number) : [1, 1, 1];
  const y0 = piece && piece.pivot === "center" ? -s[1] / 2 : 0;
  return [[-s[0] / 2, y0, -s[2] / 2], [s[0] / 2, y0 + s[1], s[2] / 2]];
}
export function upsert(objs) {
  const list = (Array.isArray(objs) ? objs : [objs]).map(normalise);
  for (const a of list) { S.objs.set(a.hash, a); S.preview.delete(a.hash); }
  reindex();
  // (by size, not by shape: the placer fetches a piece's shapes for its ghost before adding it, so a type can have
  // its shapes and still no size: drawn as a pin in Hyrule Field until this asked by size)
  needTypes(list.filter((a) => !S.data.bounds[a.type] || S.provisional.has(a.type)).map((a) => a.type));
  // (the model its answers lead to, scene.js shapeType: its size when the area has none of that type, and its shapes)
  const looks = [...new Set(list.filter((a) => a.look).map((a) => a.look))];
  needTypes(looks.filter((t) => !S.data.bounds[t] || S.provisional.has(t)));
  const bare = looks.filter((t) => S.data.bounds[t] && !S.provisional.has(t) && !S.geo.has(t));
  if (bare.length) ensureModels(bare).then(() => { requestDraw(); requestRefresh(); }, () => {});
  requestDraw(); requestRefresh();
  for (const a of list) emit("object:changed", { hash: a.hash });
  emit("objects:changed", { hashes: list.map((a) => a.hash) });
}
export function remove(hashes) {
  const list = (Array.isArray(hashes) ? hashes : [hashes]).filter((h) => S.objs.has(h));
  for (const h of list) { S.objs.delete(h); S.preview.delete(h); }
  if (!list.length) return;
  reindex();
  requestDraw(); requestRefresh();
  for (const h of list) emit("object:changed", { hash: h, removed: true });
  emit("objects:changed", { hashes: list, removed: true });
}

// ---------- the state lens ----------
export function refreshState() {
  draw();
  emit("lens:changed", { overrides: Object.fromEntries(S.overrides) });
}
// a flag set by hand for the view (true / false), or null: back to the game's start. Only the view: never the mod or a save
export function setFlag(flag, value) {
  if (!flag) return;
  if (value === null || value === undefined) S.overrides.delete(flag); else S.overrides.set(flag, !!value);
  local.set("overrides", [...S.overrides]);
  refreshState();
  requestRefresh();
}

// ---------- loading an area ----------
// the names of an area's game maps per age (the two ages of one place, and Kakariko's later adult one: worlds.js)
const agesOf = (area) => new Set(gameWorlds(S.areas.find((a) => a.name === area)).map((w) => w.name));
let loadCtl = null;
export async function load(area, set) {
  if (loadCtl) loadCtl.abort();   // (the area being left: its downloads stop and never paint here)
  const ctl = (loadCtl = new AbortController());
  const signal = ctl.signal;
  closeMenu();
  hideHome();   // (the start page, home.js: a map is coming)
  startLoad(area, set);   // (loader.js: the old area dims, a card shows each part's progress)
  // (the shapes and the ground download with the layout; the area being left stays on screen, dimmed, until all three
  // are here, so the view is never blank: MAKER.md 21)
  const pre = { models: fetchModels(area, set, signal), terrain: fetchTerrain(area, set, signal) };
  for (const p of Object.values(pre)) p.catch(() => {});
  let data;
  try {
    data = await api.get(`/api/layout?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}`, { signal });
    if (ctl !== loadCtl) return;
    part("objects", { state: "done" });
    await Promise.allSettled(Object.values(pre));
  } catch (e) {
    if (e.name === "AbortError" || ctl !== loadCtl) return;
    failLoad();
    if (!S.area) showHome();   // (the first map failed: back to the start page, not a black view)
    ctl.abort();   // (the shapes and ground started with it stop too)
    toast(`Could not load ${friendly(area)}: ${e.message}`, "error", { retry: () => load(area, set) });
    throw e;
  }
  if (ctl !== loadCtl) return;
  // (a design decision, 2026-11-15: switching between Adult and Child keeps the camera where it is. The two ages of one area are
  // the same place, so the camera stays; any other load (another area, one of its scenes) starts at the new place's own view)
  const sameSpot = area === S.area && set !== S.set && agesOf(area).has(set) && agesOf(area).has(S.set);
  // free everything the last area put on the GPU
  clearScene();
  disposeModels();
  disposeBake();
  disposeProbes();
  disposeTerrain();
  if (area !== S.area) releaseTextures();   // (the next set of the same area uses the same pictures)
  S.data = data;
  S.provisional = new Set();
  S.area = area; S.set = set;
  S.flagDefaults = new Map();   // (the new set's own, from /api/flags below)
  setObjects(data.actors);
  S.sel = null; S.selection = [];
  S.rooms = new Set();
  for (const t of new Set(data.actors.map((a) => a.type))) if (START_HIDDEN.test(t)) S.hidden.add("type:" + t);
  local.set("last", [area, set]);
  noteRecent(area, set);
  S.scenery = "solid";   // (dungeons too: outlines left dungeon walls invisible; lead, 2026-11-12)
  renderTopbar();
  placeCamera({ keep: sameSpot });
  applyLook();
  draw();
  history.replaceState(null, "", location.pathname + location.search);
  emit("layout:loaded", { area, set, kind: kindOfSet() });
  emit("selection:changed", { hashes: [], from: "load" });
  arrived();   // (the new area is on screen: the veil lifts, the card becomes a pill until every part is in)
  loadNames(area, set, signal);
  loadFlagDefaults(area, set, signal);
  // (Models and Ground report their own steps and bytes; Light is its three files at once, each saying "done", "none" or "fail")
  for (const [id, p] of [["sky", loadEnv(set, signal)], ["bake", loadBake(set, signal)], ["probes", loadProbes(area, set, signal)]]) {
    step("light", id, "busy");
    Promise.resolve(p).then((r) => { if (ctl === loadCtl) step("light", id, r || "done"); }, () => { if (ctl === loadCtl) step("light", id, "fail"); });
  }
  loadModels(area, set, signal, pre.models);
  loadTerrain(area, set, signal, pre.terrain);
}
// the game's starting value of every flag this set's pieces use (the server's /api/flags; a BoolExp such as ZoraDomain_ExistWater is worked out
// from the flags it names): what shows in a new game, before anything is set by hand
async function loadFlagDefaults(area, set, signal) {
  try {
    const r = await api.get(`/api/flags?set=${encodeURIComponent(area + "/" + set)}`, { signal });
    if (S.set !== set || !r || !r.flags) return;
    S.flagDefaults = new Map(Object.entries(r.flags).map(([k, v]) => [k, !!v.value]));
    refreshState();
  } catch (e) { /* (no flag list: pieces behind a flag stay hidden, as before) */ }
}
// friendly type names from the server's catalogue (falls back to the type)
async function loadNames(area, set, signal) {
  try {
    const cat = await api.get(`/api/catalog?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}&scope=here`, { signal });
    if (S.set !== set || !Array.isArray(cat)) return;
    // (any name the catalogue did not just tidy from the ID: the game's text, a guess from a similar ID, or a plain
    // family name such as "Chest"; nameFrom is kept so a guess can carry the unsure chip)
    const named = cat.filter((c) => c.name && c.nameFrom && c.nameFrom !== "id" && c.name !== c.type);
    S.names = new Map(named.map((c) => [c.type, c.name]));
    S.nameFrom = new Map(named.map((c) => [c.type, c.nameFrom]));
    if (!S.items) {   // (item names for "gives …": once per session)
      const items = await api.get("/api/items").catch(() => null);
      if (Array.isArray(items)) S.items = new Map(items.map((i) => [i.value, i]));
    }
  } catch (e) { /* (no catalogue: real type names only) */ }
}
// the area again from the server (after a lost WebGL context, or a retry)
export function reload() { if (S.area) return load(S.area, S.set); }

// ---------- mount slots and toasts ----------
export function mount(slot, element) {
  const box = document.querySelector(`[data-slot="${slot}"]`);
  if (!box) throw new Error(`no mount slot "${slot}"`);
  box.append(element);
  box.hidden = false;
  if (slot === "view:mode") $("app").classList.add("in-mode");
  return () => {
    element.remove();
    if (!box.children.length) {
      box.hidden = true;
      if (slot === "view:mode") $("app").classList.remove("in-mode");
    }
  };
}
export function toast(text, level = "info", opts = {}) {
  // (kept for a bug report, report.js. opts.detail: the technical words behind a plain message, for the report only)
  if (level === "error") noteError(opts.detail ? `${text} (${opts.detail})` : text);
  const box = $("toasts");
  if (!box) { console.log(`[${level}] ${text}`); return () => {}; }
  // (one message at a time, MAKER 34 item 1: the newest replaces the one up; the "Did it work?" card, data-stay, stays)
  for (const o of [...box.children]) if (!o.dataset.stay && o._close) o._close();
  const t = el("div", "toast " + level + (opts.cls ? " " + opts.cls : ""));
  t.setAttribute("role", level === "error" ? "alert" : "status");
  t.append(el("span", null, text));
  // (opts.onClose: called once when it goes, by a button, × or its time)
  let gone = false;
  const close = () => { if (gone) return; gone = true; t.remove(); if (opts.onClose) { try { opts.onClose(); } catch (e) { console.error(e); } } };
  t._close = close;
  if (opts.retry) {
    const b = el("button", null, "Retry");
    b.onclick = () => { close(); opts.retry(); };
    t.append(b);
  }
  // (more buttons: [{label, fn, keep}]; a button closes the toast unless keep)
  for (const x of opts.actions || []) {
    const b = el("button", "tact", x.label);
    b.onclick = () => { if (!x.keep) close(); x.fn(); };
    t.append(b);
  }
  const x = el("button", "x", "×");
  x.title = "Dismiss";
  x.setAttribute("aria-label", "Dismiss");
  x.onclick = close;
  t.append(x);
  box.append(t);
  if (level !== "error") setTimeout(close, opts.ms || 5000);
  return close;
}

// ---------- start ----------
export async function start() {
  initReport();      // (script errors from here on are kept for a bug report: report.js)
  resize();
  bindInput();
  initTopbar();
  initTabs();
  initTopFit();      // (the bar drops its words, then clips its names, as the window narrows: topfit.js)
  initLens();
  // (the camera readout, bottom left of the view: a click copies the line; editor.view(line) or #view=<line> goes back there)
  if ($("campos")) $("campos").onclick = () => {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(camText()).then(() => { $("campos").classList.add("copied"); setTimeout(() => $("campos").classList.remove("copied"), 800); }).catch(() => {});
  };
  try { S.areas = await api.get("/api/areas"); } catch (e) {
    // (a first run: no game chosen yet, server.py "no-game". The game menu opens (runner.js); choosing one starts the server again and reloads)
    if (e.code !== "no-game") throw e;
    S.areas = [];
    showHome();      // (the start page, as on any start: no tab's tour starts over an empty editor, tour.js tabOpened)
    toast(e.message, "warn", { ms: 60000 });
    const g = $("gamebtn");
    if (g) setTimeout(() => g.click(), 0);
    return;
  }
  if (location.hash.startsWith("#view=")) {
    try { await view(decodeURIComponent(location.hash.replace(/^#view=/, ""))); return; } catch (e) { /* (a bad link: the usual start) */ }
  }
  // NO MAP UNTIL ONE IS PICKED (a design decision, 2026-11-17): the start page
  // (home.js) over the view, with Continue (the last map), Open a Map, Open a Mod and What's New. A test page can still ask for one:
  // ?map=Area/Set, or ?map=last (the last map, else Hyrule Field)
  const want = new URLSearchParams(location.search).get("map");
  if (want) {
    const lastSet = local.get("last", null);
    const ok = (a, s) => S.areas.some((x) => x.name === a && x.sets.some((y) => y.name === s));
    const [a, s] = want === "last" ? (Array.isArray(lastSet) && ok(...lastSet) ? lastSet : ["HyruleField", "HyruleField_Child"]) : want.split("/");
    if (ok(a, s)) { await load(a, s); return; }
  }
  showHome();
}

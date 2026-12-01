// The top bar: Options (the mod's menu: New Mod, My Mods, Mods Folder, saving, sharing, Quick Open), the mod's name, and Area (the area button names the game's map with its age, "Hyrule Field – Child": each age's copy is its own row in the Area
// menu, worlds.js; a one-map area's View as stays), undo / redo, then the game on the right: the game's folder, Save Manager (Teleport is in it) and Play. Everything here is the level (the mod). UI_DESIGN.md B2: the cutscene and stage
// sets are the area menu's last group, "Scenes".
import { S, $, el, on, kindOfSet, local, typing } from "./state.js";
import { api } from "./api.js";
import { openMenu, menuItem, menuHead, segmented } from "./ui.js";
import { load, toast, refreshState } from "./shell.js";
import { editorRef } from "./editorref.js";
import { shareLevel, openShared } from "./share.js";
import { openReport } from "./report.js";
import { frameLevel } from "./camera.js";
import { mapRows, isLaterWorld } from "./worlds.js";
import { openMyMods } from "./mymods.js";
import { openSaveEditor } from "./saveedit.js";
import * as keymap from "./keymap.js";
import { openKeybinds } from "./maker/keybinds.js";
import { TOURS, tourSeen, playTour } from "./tour.js";

// (MAKER.md 20: "Visit an area" is gone; every area opens for editing. A visit remembered by this browser is dropped)
try { localStorage.removeItem("mapeditor.visit"); } catch (e) { /* (private mode) */ }

const words = (name) => String(name || "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/([A-Z]+)([A-Z][a-z])/g, "$1 $2");
// an area's or a scene's name as a player knows it (GET /api/areas names both: oot/where.py); else its file name in words
export const friendly = (name) => {
  for (const a of S.areas || []) {
    if (a.name === name && a.title) return a.title;
    for (const x of a.sets) if (x.name === name && x.title) return x.title;
  }
  return words(name);
};
// the scenes that are places of their own (the escape, the last fight, the boss stages): [{area, set}] of one area
const placesOf = (a) => a.sets.filter((x) => x.kind === "Set" && x.place);

export function renderTopbar() {
  const kind = kindOfSet();
  $("app").className = $("app").className.replace(/\bkind-\w+/g, "").trim() + " kind-" + (kind || "none");
  // (a scene that is a place of its own, the escape or a boss stage, is named as the place it is, not as its folder)
  $("areaname").textContent = S.area ? friendly(kind === "Set" ? S.set : S.area) : "None";
  $("areaname").classList.toggle("t3", !S.area);
  const area = S.areas.find((a) => a.name === S.area);
  // (a map of an area with two or more game copies: its age after the name, with its colour dot, as its row in the Area menu says it)
  const row = area && kind !== "Set" ? mapRows(area, "").find((r) => r.set && r.set === S.set) : null;
  if (row) $("areaname").append(ageTag(row));
  renderModName();
  const sw = $("layoutsw");
  sw.textContent = "";
  if (area) {
    // (a later copy, KakarikoVillage_Adult_Alternative, is an adult map with its own Area menu row, not "both ages": worlds.js)
    const shared = area.sets.find((s) => s.kind === "Shared" && !isLaterWorld(s.name));
    if (kind === "Set") {
      const x = area.sets.find((s) => s.name === S.set);
      const t = el("span", "settag", (x && x.note) || "Scene");
      t.title = `${S.area}/${S.set}`;
      sw.append(t);
    } else if (kind === "Shared") {
      // (one map for both ages: no age switch, nothing to pick (a design decision, 2026-11-15). View as stays only where the layout has pieces
      // that show for one age (Sequence_IsChildhood): there the look differs, so it is worth a switch; else there is nothing to see change)
      const byAge = S.list.some((a) => a.cond && a.cond.flag === "Sequence_IsChildhood");
      if (byAge) {
        const va = el("span", "viewas");
        va.title = "View only, not saved";
        va.append("View as", segmented([{ value: "Child", label: "Child" }, { value: "Adult", label: "Adult" }], S.viewAs,
          (v) => { S.viewAs = v; local.set("viewAs", v); renderTopbar(); refreshState(); }, "seg small neutral"));
        sw.append(va);
      }
    }
    if (shared && kind !== "Shared") {   // (an area with both kinds: a way across)
      // (from a scene, the way across is back to the area itself: say its name)
      const b = el("button", "crumb plain", kind === "Set" ? friendly(S.area) : "Both ages");
      b.title = shared.name;
      b.onclick = () => load(S.area, shared.name);
      sw.append(b);
    }
  }
  // where changes go: the age switch's tip (and its words for a screen reader)
  const say = kind === "Shared" ? "Saves to both ages" : kind === "Set" ? "Saves to this scene" : kind ? `Saves to ${kind} only` : "";
  for (const n of [sw, ...sw.querySelectorAll("button, .bothtag, .settag")]) {
    if (n !== sw && n.dataset.tip === undefined && n.title) { n.dataset.tip = n.title; n.removeAttribute("title"); }
    if (n === sw) { sw.setAttribute("aria-description", say); continue; }
    // (View as: what the button does, then where changes go; not "Child: Changes go to both ages" on both)
    if (n.classList.contains("bothtag")) { n.dataset.tip = "One map, both ages"; continue; }
    if (n.closest(".viewas")) { const age = n.textContent.trim(); n.dataset.tip = `See as ${age === "Child" ? "young" : "adult"} Link`; continue; }
    const own = n.dataset.own ?? (n.dataset.own = n.dataset.tip || "");
    n.dataset.tip = say ? `${say}` : own;
  }
  renderUndo();
}

// the age of a game map, after its name: "– Child" with its colour dot ("– Adult, later" for Kakariko's and Zora's Domain's later adult map)
function ageTag(row) {
  const t = el("span", "agetag " + row.age.toLowerCase(), row.later ? `${row.age}, later` : row.age);
  t.dataset.tip = row.later
    ? `Later ${row.age.toLowerCase()} map`
    : `This area's ${row.age.toLowerCase()} map`;
  return t;
}

export function renderUndo() {
  const ch = editorRef.changes;
  $("undo").disabled = !(ch && ch.canUndo);
  $("redo").disabled = !(ch && ch.canRedo);
}

// ---------- area menu: groups, search, recents ----------
// hint: a few words at its head (New Mod from the start page: newModFromHome)
function areaMenu(e, hint = null) {
  const btn = $("areabtn");
  openMenu(btn, (box) => {
    if (hint) {
      const h = el("div", "menu-hint");
      h.setAttribute("role", "note");
      h.append(el("b", null, hint.title), el("span", null, hint.text));
      box.append(h);
    }
    const q = el("input");
    q.type = "search"; q.placeholder = "Search maps"; q.spellcheck = false;
    const list = el("div");
    // (a recent is "Area" or, for an area with a map per age, "Area/Set": the map last open there; the open one is not repeated)
    const recents = local.get("recentAreas", []).filter((n) => S.areas.some((a) => a.name === n.split("/")[0]) && n.split("/")[0] !== S.area).slice(0, 5);
    // (MAKER.md 20: picking an area opens it for editing, dungeons included; one mod can change several areas, and the
    // ones this mod changes are listed first with their change count)
    const changed = changedAreas();
    const item = (name, extra = {}) => {
      const n = changed.get(name) || 0;
      const b = menuItem(friendly(name), () => openArea(name), { on: name === S.area && kindOfSet() !== "Set", ...extra,
        right: n ? `${n} change${n === 1 ? "" : "s"}` : extra.right });
      if (n) b.classList.add("changed");
      return b;
    };
    // EACH GAME MAP ITS OWN ROW (a design decision, 2026-11-16): an area with a Child and an Adult map is two rows side by side (three for Kakariko and Zora's Domain); a one-map area one row.
    // `only`: the maps to list (by set name), else all; `s`: the search, which also finds a map by its age word
    const rowsOf = (name, { only = null, s = "" } = {}) => {
      const a = S.areas.find((x) => x.name === name);
      const maps = a ? mapRows(a, friendly(name)) : [];
      if (!a || !maps[0].set) return [item(name, a && !a.sets.some((x) => x.kind === "Shared") ? { right: a.sets.filter((x) => x.kind === "Child" || x.kind === "Adult").map((x) => x.kind).join(" ") } : {})];
      return maps.filter((r) => (!only || only.has(r.set)) && (!s || friendly(name).toLowerCase().includes(s) || name.toLowerCase().includes(s) || r.label.toLowerCase().includes(s))).map((r) => {
        const n = changedMaps.get(`${name}/${r.set}`) || 0;
        const label = el("span", "grow");
        label.append(friendly(name), ageTag(r));
        const b = menuItem(label, () => load(name, r.set), { on: name === S.area && r.set === S.set, right: n ? `${n} change${n === 1 ? "" : "s"}` : "" });
        b.dataset.map = r.set;
        if (n) b.classList.add("changed");
        return b;
      });
    };
    const changedMaps = changedSets();
    // a scene that is a place of its own: listed under its area (a design decision, 2026-11-14: the escape sequence's
    // final room and the final boss needed rows; they were only shown once their area was open)
    const scene = (a, x) => {
      const n = changed.get(a.name) || 0;
      const b = menuItem(friendly(x.name), () => load(a.name, x.name), { on: a.name === S.area && x.name === S.set,
        cls: "sub", right: x.note || "" });
      b.dataset.scene = x.name;
      if (n && a.name === S.area && x.name === S.set) b.classList.add("changed");
      return b;
    };
    const fill = () => {
      list.textContent = "";
      const s = q.value.trim().toLowerCase();
      const says = (x) => [x.name, x.title, x.note].some((w) => w && String(w).toLowerCase().includes(s));
      const hit = (a) => !s || says(a) || friendly(a.name).toLowerCase().includes(s);
      if (!s && changed.size) {
        list.append(menuHead(`${changed.size} changed`));
        for (const n of changed.keys()) list.append(...rowsOf(n, { only: new Set([...changedMaps.keys()].filter((k) => k.startsWith(n + "/")).map((k) => k.slice(n.length + 1))) }));
      }
      if (!s && recents.length) {
        list.append(menuHead("Recent"));
        for (const n of recents) { const [ar, st] = n.split("/"); list.append(...rowsOf(ar, st ? { only: new Set([st]) } : {})); }
      }
      for (const g of ["Overworld", "Dungeons", "Other"]) {
        // (an area with ages is one row, its own scenes under it; an area that is only scenes, the boss stages, is its scenes)
        const rows = [], only = [];
        for (const a of S.areas.filter((x) => x.group === g)) {
          const ages = a.sets.some((x) => x.kind !== "Set");
          const subs = placesOf(a).filter((x) => !s || says(x) || (ages && hit(a)));
          if (ages) {      // (a search finds a map by its area's name, or by its age word: "adult")
            const r = rowsOf(a.name, { s: !s || hit(a) || subs.length ? "" : s });
            if (!s || hit(a) || subs.length || (r.length && r[0].dataset.map)) rows.push(...r);
          }
          // (an area that is only scenes (DreamWorld: the boss stages, the Enemy Museum, the Boss Rush room) is one closed row: they are copies of
          // rooms the dungeons already have, for the game's boss rush; the story's boss is edited in its dungeon. No duplicate maps in
          // the map list (a design decision, 2026-11-15). A search still finds each one)
          if (!ages && subs.length && !s) {
            const open = foldOpen.has(a.name);
            const b = menuItem(`${open ? "▾" : "▸"} ${friendly(a.name)}`, () => { if (open) foldOpen.delete(a.name); else foldOpen.add(a.name); fill(); },
              { keepOpen: true, right: `${subs.length} copies`, title: "Boss rush copies" });
            b.dataset.fold = a.name;
            only.push(b);
            if (!open) continue;
          } else if (!ages && subs.length) only.push(menuHead(friendly(a.name)));
          for (const x of subs) (ages ? rows : only).push(scene(a, x));
        }
        rows.push(...only);
        if (!rows.length) continue;
        list.append(menuHead(g), ...rows);
      }
      const area = S.areas.find((a) => a.name === S.area);
      // the open area's cutscene sets, last (the scenes that are places are listed under their area, above)
      if (!s && area && area.sets.some((x) => x.kind === "Set" && !x.place)) {
        list.append(menuHead("Cutscene sets"));
        for (const x of area.sets.filter((y) => y.kind === "Set" && !y.place)) list.append(menuItem(friendly(x.name),
          () => load(S.area, x.name), { on: x.name === S.set }));
      }
      if (!list.children.length) list.append(el("div", "note", "Nothing found."));
    };
    q.oninput = fill;
    q.onkeydown = (e) => { if (e.key === "Enter") { const b = list.querySelector(".mi"); if (b) b.click(); } };
    box.append(q, list);
    fill();
  }, { width: 300 });
}
const foldOpen = new Set();      // (the Area menu's closed rows opened this visit)
// (no Shops rows: they were only shortcuts, a design decision, 2026-11-16. A shop is pieces in its area's map; its keeper's
// panel still edits the shelves: edit/shop.js)
// an area's set to open: the same age as now when it has one
function setFor(name) {
  const a = S.areas.find((x) => x.name === name);
  if (!a) return null;
  // (coming from a scene, a boss stage or the escape: the age last looked at, never the other area's own cutscene set)
  // (a later copy, Kakariko's adult one after a story step, is its age: never the area's "Shared" pick, and from it the age is kept)
  const later = /_(Child|Adult)_Alternative$/.exec(S.set || "");
  const kind = later ? later[1] : kindOfSet() === "Set" ? "Shared" : kindOfSet();
  const keep = a.sets.find((s) => s.kind === kind && !isLaterWorld(s.name)) || (kind === "Shared" && a.sets.find((s) => s.kind === (S.viewAs || "Child")));
  return (keep || a.sets.find((s) => s.kind !== "Set") || a.sets[0]).name;
}
export function openArea(name) {
  const set = setFor(name);
  return set ? load(name, set) : undefined;
}
// the areas the open mod changes (saved or not): area -> number of changes, most changed first (the editing tools' document:
// every change names its "Area/Set")
export function changedAreas() {
  const ch = editorRef.changes, m = new Map();
  let d = null;
  try { d = ch ? (typeof ch.doc === "function" ? ch.doc() : ch.doc) : null; } catch (e) { d = null; }
  for (const c of (d && Array.isArray(d.changes) ? d.changes : [])) {
    const area = typeof c.set === "string" ? c.set.split("/")[0] : "";
    if (area) m.set(area, (m.get(area) || 0) + 1);
  }
  return new Map([...m].sort((a, b) => b[1] - a[1]));
}
// (an area with a map per age is remembered as "Area/Set", the map open there: its row in the Area menu's Recent)
// the game maps the open mod changes: "Area/Set" -> number of changes seen there (a Both ages piece counts in both maps: changes.js _in)
export function changedSets() {
  const ch = editorRef.changes, m = new Map();
  let d = null;
  try { d = ch ? (typeof ch.doc === "function" ? ch.doc() : ch.doc) : null; } catch (e) { d = null; }
  const list = d && Array.isArray(d.changes) ? d.changes : [];
  for (const c of list) {
    if (typeof c.set !== "string") continue;
    const area = S.areas.find((a) => a.name === c.set.split("/")[0]);
    for (const r of area ? mapRows(area, "") : []) {
      const key = `${area.name}/${r.set}`;
      let seen = false;
      try { seen = c.set === key || (typeof ch._in === "function" && ch._in(c, key)); } catch (e) { seen = c.set === key; }
      if (r.set && seen) m.set(key, (m.get(key) || 0) + 1);
    }
  }
  return m;
}
export function noteRecent(area, set) {
  const a = S.areas.find((x) => x.name === area);
  const key = a && set && mapRows(a, "").some((r) => r.set === set) ? `${area}/${set}` : area;
  const r = [key, ...local.get("recentAreas", []).filter((n) => n.split("/")[0] !== area)].slice(0, 8);
  local.set("recentAreas", r);
  if (S.mod) noteModMap(S.mod, key);
}
// EACH MOD'S LAST MAP (a design decision, 2026-11-18: Options' Quick Open loads the map the mod was last on): mod -> "Area" or "Area/Set", kept when a map opens with
// the mod and when the mod is saved (a first Save names it)
function noteModMap(mod, key) {
  if (!mod || !key) return;
  const m = local.get("modMaps", {});
  if (m[mod] === key) return;
  m[mod] = key;
  local.set("modMaps", m);
}
const mapKeyNow = () => (S.area ? (S.set && S.set !== S.area ? `${S.area}/${S.set}` : S.area) : null);

// on the area button: how many areas this mod changes (MAKER.md 20), the names in its tip
function renderAreaCount() {
  const btn = $("areabtn");
  if (!btn) return;
  let b = $("areacount");
  if (!b) {
    b = el("span", "areacount");
    b.id = "areacount";
    btn.insertBefore(b, btn.querySelector(".chev"));
  }
  const m = changedAreas();
  b.hidden = !m.size;
  b.textContent = String(m.size);
  const tip = m.size ? `Changed: ${[...m.keys()].map(friendly).join(", ")}` : "";
  b.dataset.tip = tip;
  // (the map's whole name first: the bar clips it in a narrow window, topfit.js)
  const name = ($("areaname") && $("areaname").textContent) || "";
  btn.title = (S.area && name ? `${name}\n` : "") + "Pick a map" + (tip ? `\n${tip}` : "");
}

// ---------- the mod: Untitled until saved; Save, Save as, Open (the editing tools' editor.changes saves) ----------
// The name in the top bar (its tip says when there are unsaved changes). Nothing is saved, and no mod made, until asked.
export function renderModName() {
  const ch = editorRef.changes;
  const n = $("modname");
  n.textContent = S.mod || "Untitled";
  n.classList.toggle("t3", !S.mod);
  const dirty = !!(ch && ch.dirty);
  // (no yellow dot beside the name: a design decision, 2026-11-17; the name's tip still says so, and Save lights)
  renderAreaCount();
  // (the mod's whole name first: the bar clips it in a narrow window, topfit.js)
  $("modbtn").title = (S.mod ? `${S.mod}\nThe mod you have open` : "This mod is not saved yet") + (dirty ? `, with unsaved changes (${keymap.wordsOf("save") || "Save"} saves them)` : "") + ". Click to pick another mod";
}
// the mods, as the server lists them (the editor's own test mods, zz…, left out). Asked when a menu opens: the list changes as mods are saved
async function listMods() {
  try { return ((await api.get("/api/mods")).mods || []).filter((m) => !/^zz/.test(m.name)); }
  catch (e) { console.warn("mods", e); toast("Couldn't load your mods.", "error"); return null; }
}
// a mod's row: its icon, its name, its changes (Options' Quick Open and the Mod menu)
function modRow(m, run) {
  const it = menuItem(el("span", "mi-mod-n", m.name), run, { on: m.name === S.mod, cls: "mi-mod",
    right: `${m.changes} change${m.changes === 1 ? "" : "s"}`, title: m.sets && m.sets.length ? m.sets.join(", ") : "" });
  it.insertAdjacentHTML("afterbegin", MOD_ICON);
  it.dataset.mod = m.name;
  return it;
}
// THE MOD MENU (the top bar's Mod): New Mod, My Mods, then every mod to open. Picking one opens the mod only, no map with it (a design decision, 2026-11-18); Options' Quick Open opens its last map as well.
async function pickModMenu() {
  const btn = $("modbtn");
  const mods = await listMods();
  if (!mods) return;
  openMenu(btn, (box) => {
    box.append(menuItem("New Mod", () => newMod(), { title: "" }));
    box.append(menuItem("My Mods", () => openMyMods(), { title: "Turn mods on or off and set their order" }));
    box.append(el("div", "msep"));
    if (!mods.length) { box.append(el("div", "note", "No mods yet.")); return; }
    const rows = mods.map((m) => modRow(m, () => openMod(m.name, { go: "none" })));
    // (a search once there are more than a few; the rows are made once and only shown or hidden as it is typed)
    if (mods.length > 8) {
      const q = el("input");
      q.type = "search"; q.placeholder = "Search mods"; q.spellcheck = false;
      q.oninput = () => { const s = q.value.trim().toLowerCase(); for (const r of rows) r.hidden = !!s && !r.dataset.mod.toLowerCase().includes(s); };
      box.append(q);
    }
    box.append(...rows);
  }, { width: 300, focus: mods.length > 8 });
}
// OPTIONS (a design decision, 2026-11-17: the brand became an Options drop-down with all the Level drop-down's options, and Level became
// "Mod:", not a thing to click): the menu that was on the Level button, on the brand; the mod's name beside it is a label only.
async function modMenu() {
  const btn = $("optbtn");
  const ch = editorRef.changes;
  const mods = await listMods();      // (the editor's own test levels, named zz…, left out: the test page saves one each run)
  if (!mods) return;
  // (a design decision, 2026-11-17: no mod name and no "Not saved yet" at its head; "New Mod, My Mods | Save, Save As, Autosave | Share, Open Shared | Quick Open"; the
  // Mods Folder button of the top bar is a row here now)
  openMenu(btn, (box) => {
    // NEW LEVEL, FIRST AND ALWAYS (a design decision, 2026-11-14). It asks before it
    // drops unsaved work (the editing tools' closeMod).
    box.append(menuItem("New Mod", () => newMod(), { title: "" }));
    box.append(menuItem("My Mods", () => openMyMods(), { title: "Turn mods on or off and set their order" }));
    box.append(menuItem("Mods Folder", () => openModsFolder(), { title: "Open the game's mods folder" }));
    box.append(el("div", "msep"));
    // CHANGE MAP (a design decision, 2026-11-17): the Area menu, from here or its key (Ctrl+M by default)
    box.append(menuItem("Change Map", () => setTimeout(changeMap, 0), { right: keymap.wordsOf("changeMap") }));
    box.append(el("div", "msep"));
    if (ch) {
      const dirty = ch.dirty;
      const save = menuItem("Save", () => { ch.save(); }, { right: keymap.wordsOf("save") });
      if (S.mod && !dirty) save.disabled = true;
      box.append(save);
      box.append(menuItem("Save As", () => { ch.askSaveAs(); }, { right: keymap.wordsOf("saveAs") }));
      // per browser, off by default (the editing tools' switch)
      const auto = el("label", "mi autosave zswitch");
      const cb = el("input");
      cb.type = "checkbox"; cb.checked = !!ch.autosave;
      cb.onchange = () => { ch.autosave = cb.checked; };
      auto.append(cb, el("span", "grow", "Autosave"));
      auto.title = "Saves after each change";
      box.append(auto);
    } else box.append(el("div", "note", "Saving isn't ready yet."));
    // (MAKER 30 B5: a .zmaker holds the changes only, never game files; the server makes and reads it)
    box.append(el("div", "msep"));
    // (Export, not Share: Export and Import, a .zmaker file either way; a design decision, 2026-11-17)
    // (anything exported can be shared and works in anyone's mods folder: a .zip to unzip into mods; a design decision, 2026-11-17)
    const share = menuItem("Export", () => shareLevel(), { title: "Saves this mod as a .zip: unzip it into any game's mods folder to play it, or Import it into the editor" });
    if (!ch) share.disabled = true;
    box.append(share);
    box.append(menuItem("Import", () => openShared(openMod), { title: "Opens an exported mod (.zip or .zmaker) as a new mod" }));
    // (a Keybinds menu: a design decision, 2026-11-17)
    box.append(el("div", "msep"));
    box.append(menuItem("Keybinds", () => openKeybinds(true)));
    // (one tour per part, again whenever wanted from here: a design decision, 2026-11-18)
    box.append(menuItem("Tours", () => setTimeout(toursMenu, 0), { title: "A quick walk round each part of the editor" }));
    // (what to say and the technical details filled in: report.js; a design decision, 2026-12-01)
    box.append(menuItem("Report a Bug", () => openReport({ exportMod: shareLevel }), { title: "What helps in a bug report, with the technical details filled in for you" }));
    box.append(el("div", "msep"));
    box.append(menuHead("Quick Open"));
    if (!mods.length) box.append(el("div", "note", "No mods yet."));
    // (a design decision, 2026-11-17): each row a little in, smaller, with the mod icon (style.css .mi-mod)
    for (const m of mods) box.append(modRow(m, () => openMod(m.name, { go: "last" })));      // (and the map last open with it)
  }, { width: 300, focus: false });
}
// MODS FOLDER (a design decision, 2026-11-17): Explorer at the mods folder of the
// game picked in the Game menu (oot/mymods.py open_folder; the server opens only that folder)
async function openModsFolder() {
  try {
    const r = await api.post("/api/mymods/open", {});
    toast(`Opened ${r.folder}`, "info", { ms: 2500 });
  } catch (e) { toast(e.message || "Couldn't open the mods folder.", "error"); }
}
// The editing tools' openMod / closeMod ask about unsaved changes, load the document and set the top bar (editor.setMod); without
// the editing tools, the top bar only. (Not editor.setMod(null) for Close: the editing tools' mod:changed follower ignores a null
// mod while it is idle, so the mod stayed open under an "Untitled" label.)
// NEW MOD ON THE START PAGE (a design decision, 2026-11-18): once the fresh mod is made (and anything unsaved asked about), Options fades shut, the Area button glows
// and its menu opens with a few words at its head. Anywhere else, New Mod is as it was.
function newMod() {
  const home = $("home");
  const fromHome = !!(home && !home.hidden) && !S.mod;
  const done = openMod(null);
  if (!fromHome) return;
  Promise.resolve(done).then((ok) => {
    if (ok === false) return;
    setTimeout(() => {
      const b = $("areabtn");
      if (!b || b.disabled) return;
      b.classList.remove("nudge"); void b.offsetWidth; b.classList.add("nudge");
      clearTimeout(b._nudgeT);
      b._nudgeT = setTimeout(() => b.classList.remove("nudge"), 1600);
      areaMenu(null, { title: "Your new mod is ready", text: "Just pick a map below and start editing. Save whenever you like." });
    }, 170);      // (after Options' own fade: ui.js OUT_MS)
  });
}
// go: where to after: "changed" (the area it changes most, when it changes nothing in the one open: Import), "last" (the map last open with it, else as
// "changed": Options' Quick Open), "none" (stay: the top bar's Mod menu, the start page's Continue, which opens its own map)
export function openMod(name, { go: where = "changed" } = {}) {
  const ch = editorRef.changes;
  if (ch && typeof ch.openMod === "function" && typeof ch.closeMod === "function") {
    return Promise.resolve(name ? ch.openMod(name) : ch.closeMod()).then((ok) => {
      if (ok !== false) local.set("mod", name);
      renderModName();
      if (!name || ok === false || where === "none") return ok;
      if (where === "last") {
        const key = local.get("modMaps", {})[name];
        const [a, s] = key ? key.split("/") : [];
        const area = a && S.areas.find((x) => x.name === a);
        if (area && (!s || area.sets.some((x) => x.name === s))) {
          if (key !== mapKeyNow()) Promise.resolve(s ? load(a, s) : openArea(a)).catch(() => {});
          return ok;
        }
      }
      // (the milestone build: a Forest Temple level opened from Dodongo's Cavern showed none of its pieces. A level picked
      // here that changes nothing in the area open now goes to the area it changes most; the start-up reopen stays put)
      const areas = changedAreas();
      const go = areas && areas.size && !areas.has(S.area) ? openArea([...areas.keys()][0]) : null;
      // (then its pieces in view: rough edge 5)
      if (areas && areas.size) Promise.resolve(go).then(() => frameLevel(), () => {});
      return ok;
    }, () => { renderModName(); return false; });
  }
  editorRef.setMod(name);
  local.set("mod", name);
}
// follow the editing tools' save state: the dot, the name after a first Save
let unhook = null;
function hookChanges() {
  if (unhook) unhook();
  const ch = editorRef.changes;
  unhook = null;
  if (!ch || typeof ch.on !== "function") { renderModName(); return; }
  const offs = ["changes:updated", "changes:saved", "changes:error", "mod:opened", "autosave:changed"].map((ev) => ch.on(ev, renderModName));
  offs.push(ch.on("changes:saved", () => noteModMap(S.mod, mapKeyNow())));      // (a first Save names the mod: the map open is its last)
  unhook = () => offs.forEach((f) => typeof f === "function" && f());
  renderModName();
}

// (a box: a mod)
const MOD_ICON = '<svg class="mi-mod-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.8l5.6 2.8v6.8L8 14.2l-5.6-2.8V4.6z"/><path d="M2.4 4.6L8 7.4l5.6-2.8M8 7.4v6.8"/></svg>';
// OPTIONS > TOURS: each part's tour, again (tour.js); one not seen yet says New
function toursMenu() {
  openMenu($("optbtn"), (box) => {
    box.append(menuHead("Tours"));
    for (const [id, name, tab] of TOURS) {
      const b = $(tab);
      const it = menuItem(name, () => playTour(id), { right: tourSeen(id) ? "" : "New" });
      if (b && b.disabled) it.disabled = true;
      it.dataset.tour = id;
      box.append(it);
    }
  }, { width: 220, focus: false });
}
// the Area menu, as its button opens it (Options' Change Map and its key)
export function changeMap() { const b = $("areabtn"); if (b && !b.disabled) b.click(); }
export function initTopbar() {
  $("areabtn").onclick = areaMenu;
  $("modbtn").onclick = pickModMenu;
  addEventListener("keydown", (e) => {
    if (typing() || !keymap.match(e, ["changeMap"])) return;
    e.preventDefault();
    if (e.repeat) return;
    keymap.did("changeMap");
    changeMap();
  });
  $("optbtn").onclick = modMenu;
  $("livebtn").onclick = () => openSaveEditor();      // (Save Manager: saveedit.js)
  watchGame();
  $("undo").onclick = () => editorRef.changes && editorRef.changes.undo();
  $("redo").onclick = () => editorRef.changes && editorRef.changes.redo();
  on("mod:changed", renderTopbar);
  on("changes:attached", hookChanges);
  hookChanges();
}

// LIVE: a dot on Save Manager while the game runs (its changes then go to the game at once). Asked every 6 s, only while this tab is seen.
let liveTimer = null;
function watchGame() {
  const tick = async () => {
    if (document.hidden) return;
    let on = false;
    try { on = !!(await api.get("/api/session")).gameRunning; } catch (e) { on = false; }
    const b = $("livebtn");
    if (!b) return;
    b.classList.toggle("running", on);
    b.title = on ? "Save Manager: the game is running. After you save, load the save again in the game to see your changes." : "Save Manager";
  };
  if (liveTimer) clearInterval(liveTimer);
  liveTimer = setInterval(tick, 6000);
  addEventListener("visibilitychange", tick);
  tick();
}

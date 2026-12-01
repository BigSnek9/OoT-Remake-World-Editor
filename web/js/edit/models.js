// Models: the game's people, each one's model turning with its animations, on a page of its own (a design decision, 2026-11-18: a model viewer tab
// next to the Brain's, laid out as the Pieces list but with people only). For a modder who wants to see who is there before placing or changing one.
// A page over the 3D view, as the Brain, the Logic graph and NPC Dialogue are (one of them at a time; nothing docked on the left beside it). Its tab is
// on the top bar's left, right after the Brain's.
//   - Left: the People, as the Pieces panel lists them (maker/pieces.js query on the People tab, P.PEOPLE_TAB: the same names, search words and
//     Child / Adult tags), with the same search box, A–Z button and View menu (List, Small tiles, Big tiles), the same rows and the same hover card
//     (toolbox.js makePeek). Only the rows near the view hold tiles (lay() and sweep(), as toolbox.js does): hundreds of people stay quick. A row's
//     picture is asked for only when it comes near, and only as big as it shows (thumbs.js thumbAt).
//   - Right: the picked one in the model viewer (modelview.js, in the page: one canvas, the model swapped on each pick; the page
//     shut, the viewer is closed and the rows dropped: unrender()), with how many the game has and where (toolbox.js peekFacts). Up and Down in the list pick the next one.
//   - By place (the default; A–Z in the View menu): a heading per place in the order Link gets there (placeOf, below). Everyone / Child / Adult as the
//     segmented tabs the Logic graph's Add list has.
//   - One row per model (a design decision, 2026-11-18): people whose actor names the
//     same model file (POST /api/typeinfo's "file", asked once per kit when the page opens) are one row, the first in the list's order; the facts
//     name the others. (Gerudo 9 to 20 and the Fortress Guard are one model; they differ only in name, clips and what they hold.)
//   Remembered per browser ("models.page"): the view, the order, A–Z or Z–A, Child / Adult, the one picked.
//   installModels(editor, changes, {kit: () → Promise of the kit, viewer: openModelViewer}) → {open(id?), close(), toggle(), isOpen, win, pick(id),
//     picked, shown(), tilesOnPage(), setSearch(q), setView(k), setAge(a), setDesc(onOff), viewer, ready, dispose()}
import { h } from "./dom.js";
import { windows } from "../win.js";
import { local, on } from "../state.js";
import { openMenu, menuItem, menuHead } from "../ui.js";
import { maker } from "../maker/api.js";
import { api } from "../api.js";
// (the viewer and the pictures are loaded when first wanted: both draw with the editor's own renderer, core.js, which the test page has not got)
let thumbsP = null;
const thumbAt = (type, px) => (thumbsP = thumbsP || import("../maker/thumbs.js").catch(() => null)).then((m) => (m ? m.thumbAt(type, px) : null), () => null);
const openModelViewer = (type, title, o) => import("../modelview.js").then((m) => m.openModelViewer(type, title, o));
import { makePeek, peekFacts } from "../maker/toolbox.js";
import * as P from "../maker/pieces.js";

const KEY = "models.page";
const VIEWS = [["list", "List"], ["small", "Small tiles"], ["big", "Big tiles"]];
const AGES = [["", "Everyone"], ["child", "Child"], ["adult", "Adult"]];
// Link's age when you meet them: the kit's (pieces.js tagsFor), else the game's own name for the model says it ("Npc_Goron_Biggoron_Adult"), else the
// piece's name ("Ruto (child)"); null when none says (Gerudo, Dampé)
export function ageOf(p, kit) {
  const a = kit ? P.tagsFor(p, kit).age : null;
  if (a) return a;
  const m = /_(Child|Adult)(?:_|$)/i.exec(String(p.type || "")) || /\((child|adult)\)/i.exec(String(p.name || ""));
  return m ? m[1].toLowerCase() : null;
}
// THE PEOPLE BY PLACE (a design decision, 2026-11-18): a heading per place, in the order Link gets there, as the
// Pieces panel's Enemies tab has them by dungeon (enemyplaces.js). A person's place is the kit's own (its `areaId` and `area`: where the game puts most of
// them), towns and villages first since that is where people are, then the dungeons; one the kit puts nowhere is under Others.
const ORDERS = [["place", "By place"], ["az", "A–Z"]];
const PLACE_ORDER = ["KokiriForest", "LostWood", "SacredForestMeadow", "HyruleField", "Market", "HyruleCastle", "LonLonRanch", "KakarikoVillage", "Graveyard",
  "DeathMountainTrail", "GoronCity", "DeathMountainCrater", "ZoraRiver", "ZoraDomain", "ZoraFountain", "LakeHylia", "GerudoValley", "GerudoFortress",
  "GerudoTrainingGround", "HountedWasteland", "DesertColossus", "InsideTheDekuTree", "DodongoCavern", "InsideJabuJabuBelly", "ForestTemple", "FireTemple",
  "WaterTemple", "IceCavern", "BottomOfTheWell", "ShadowTemple", "SpiritTemple", "GanonCastle", "InsideGanonCastle", "SageRoom", "DreamWorld"];
// placeOf(p) → {id, label}: its place (the kit's main area, else its first), or Others
export function placeOf(p) {
  const areas = Array.isArray(p.areas) ? p.areas.filter((a) => a && a.id) : [];
  const id = p.areaId || (areas[0] && areas[0].id) || null;
  if (!id) return { id: "", label: "Others" };
  const a = areas.find((x) => x.id === id);
  return { id, label: p.area || (a && a.name) || id.replace(/([a-z])([A-Z])/g, "$1 $2") };
}
const placeIndex = (id) => { if (!id) return PLACE_ORDER.length + 1; const i = PLACE_ORDER.indexOf(id); return i < 0 ? PLACE_ORDER.length : i; };
const ROW_GUESS = { list: 28, small: 66, big: 130 }, PIC_GUESS = { list: 22, small: 48, big: 76 }, PIC_STEPS = [32, 48, 64, 96, 128, 192];
const NEAR = 900;    // (px: a chunk this near the view holds its tiles)
const PATHS = {
  // a person with a turning ring at the feet: the tab
  models: "M8 1.8a2.1 2.1 0 1 0 0 4.2 2.1 2.1 0 0 0 0-4.2zM4.6 11.6c.2-2.6 1.6-4.3 3.4-4.3s3.2 1.7 3.4 4.3M2.6 11.2c-.9.6-1.1 1.2-.4 1.8 1.2 1 3.4 1.5 5.8 1.5s4.6-.5 5.8-1.5c.7-.6.5-1.2-.4-1.8M12.4 14.1l1.4-.9-.6-1.5",
  search: "M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM10.4 10.4 14 14",
  x: "M4.5 4.5l7 7M11.5 4.5l-7 7",
  sort: "M2.5 4.5h11M2.5 8h11M2.5 11.5h11",
};
const svg = (k) => `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="${PATHS[k]}"/></svg>`;
const ico = (k, cls = "") => { const s = h("span" + (cls ? "." + cls : ""), { "aria-hidden": "true" }); s.innerHTML = svg(k); return s; };

function loadState() {
  const s = local.get(KEY, {}) || {};
  return { view: VIEWS.some(([k]) => k === s.view) ? s.view : "list", desc: s.desc === true, order: ORDERS.some(([k]) => k === s.order) ? s.order : "place", age: AGES.some(([k]) => k === s.age) ? s.age : "", picked: typeof s.picked === "string" ? s.picked : null };
}

export function installModels(editor, changes, { kit: kitOf = () => maker.loadKit(), viewer: makeViewer = openModelViewer } = {}) {
  const offs = [];
  const tv = loadState();
  const save = () => local.set(KEY, tv);
  let stage = null, win = null, railBtn = null, ui = null, viewer = null, making = null;
  let kit = null, err = null, q = "", list = [], ready = Promise.resolve(null);
  const tiles = new Map();      // piece id -> its tile (made once per kit, reused)
  let chunks = [], cols = 0;    // the list's chunks: {el, ps, filled}; the columns when they were cut
  const rowH = {};              // one row's height in each view, as last measured
  const card = () => { const s = local.get("maker.toolbox", {}) || {}; const n = Number(s.card); return n >= 0.75 && n <= 1.5 ? n : 1; };   // (the Pieces panel's card size)
  const peek = makePeek(card);
  const isOpen = () => !!stage && !stage.hidden;
  const viewEl = () => document.getElementById("view") || document.body;
  const byId = (id) => list.find((p) => p.id === id) || (kit && kit.byId ? kit.byId.get(id) : null) || null;
  const typeOf = (p) => maker.typeOf(p) || p.type;
  let fileOf = null, filesFor = null;      // type -> its model file (null until asked); the kit it was asked for
  let byFile = new Map();                  // model file -> every person with it, A to Z
  function askFiles() {
    if (!kit || filesFor === kit) return;
    const k = filesFor = kit;
    const all = P.query(kit, { tab: P.PEOPLE_TAB, q: "", sort: "az" }).all || [];
    const types = [...new Set(all.map(typeOf))], parts = [];
    for (let i = 0; i < types.length; i += 400) parts.push(types.slice(i, i + 400));      // (the route takes 400 at a time: one request for the People today)
    Promise.all(parts.map((t) => api.post("/api/typeinfo", { types: t }))).then((rs) => {
      if (kit !== k) return;
      fileOf = new Map();
      for (const r of rs) for (const [t, i] of Object.entries(r || {})) if (i && i.file) fileOf.set(t, i.file);
      byFile = new Map();
      for (const p of all) { const f = fileOf.get(typeOf(p)); if (f) { if (!byFile.has(f)) byFile.set(f, []); byFile.get(f).push(p); } }
      paint();
    }, () => { filesFor = null; });      // (not answered: every person shown, asked again next time)
  }
  const othersOf = (p) => { const f = fileOf && fileOf.get(typeOf(p)); return f ? byFile.get(f).filter((x) => x !== p) : []; };

  // ---- the page ----
  function make() {
    if (stage && stage.isConnected) return win;
    const input = h("input", { type: "text", placeholder: "Search people", spellcheck: "false", autocomplete: "off", "aria-label": "Search people", "data-k": "models-search" });
    const clear = h("button.tbx-clear", { type: "button", "aria-label": "Clear the search", "data-tip": "Clear the search (Esc)" });
    clear.innerHTML = svg("x");
    const az = h("button.tbx-btn.tbx-az", { type: "button", "aria-label": "Names A to Z or Z to A", "data-k": "models-az" });
    const viewBtn = h("button.tbx-btn.tbx-sort", { type: "button", "aria-label": "View", "data-tip": "Tile size and order", "data-k": "models-view" });
    viewBtn.innerHTML = svg("sort");
    // (the segmented tabs the Logic graph's Add list has, z-seg: a design decision, 2026-11-18)
    const ages = h("div.z-seg.wide.mdl-ages", { role: "group", "aria-label": "Link's age" }, ...AGES.map(([k, n]) => h("button", { type: "button", "data-age": k, "data-tip": k ? `Only those met as ${n.toLowerCase()} Link` : "Everyone", "data-k": "models-age" }, n)));
    const search = h("label.tbx-search", ico("search"), input, clear);
    const grid = h("div.tbx-grid", { role: "listbox", "aria-label": "People", "data-k": "models-list" });
    const empty = h("div.tbx-empty", { hidden: true });
    const scroll = h("div.tbx-scroll", grid, empty);
    const count = h("span.mdl-count", { "data-k": "models-count" });
    const side = h("aside.mdl-side.tbx", { "aria-label": "People" }, h("div.tbx-bar", search, az, viewBtn), h("div.mdl-filter", ages, count), scroll);
    const facts = h("div.mdl-facts", { "data-k": "models-facts" });
    const host = h("div.mdl-host");
    const view = h("div.mdl-view", facts, host);
    const head = h("div.mdl-head", ico("models", "mdl-ic"), h("h2.mdl-h", "Models"), h("span.mdl-hint", "The game's people. Pick one to see it move."));
    stage = h("section.mdl", { hidden: true, "aria-label": "Models", "data-k": "models", tabindex: "-1" }, head, h("div.mdl-body", side, view));
    viewEl().append(stage);
    ui = { input, clear, az, viewBtn, ages, grid, empty, scroll, count, side, facts, host };

    input.addEventListener("input", () => { q = input.value; paint(); ui.scroll.scrollTop = 0; });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "Enter") { e.preventDefault(); const p = list[0]; if (p) { pick(p.id); focusTile(p.id); } }
    });
    clear.onclick = () => { setSearch(""); input.focus(); };
    az.onclick = () => { tv.desc = !tv.desc; save(); paint(); };
    for (const b of ages.children) b.onclick = () => setAge(b.dataset.age);
    viewBtn.onclick = () => openMenu(viewBtn, (box) => {
      box.append(menuHead("Tiles"));
      const rows = VIEWS.map(([k, n]) => menuItem(n, () => { setView(k); rows.forEach((r, i) => r.classList.toggle("on", VIEWS[i][0] === tv.view)); }, { on: tv.view === k, keepOpen: true }));
      const ords = ORDERS.map(([k, n]) => menuItem(n, () => { setOrder(k); ords.forEach((r, i) => r.classList.toggle("on", ORDERS[i][0] === tv.order)); }, { on: tv.order === k, keepOpen: true }));
      box.append(...rows, h("div.msep"), menuHead("Order"), ...ords);
    }, { width: 180, focus: false });
    // a row: a click picks it; Up and Down pick the next
    grid.addEventListener("click", (e) => { const t = e.target.closest && e.target.closest(".tile"); if (t) pick(t.dataset.id); });
    grid.addEventListener("keydown", (e) => {
      const t = e.target.closest && e.target.closest(".tile");
      if (!t) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); pick(t.dataset.id); return; }
      const step = { ArrowDown: 1, ArrowUp: -1, ArrowRight: tv.view === "list" ? 0 : 1, ArrowLeft: tv.view === "list" ? 0 : -1 }[e.key];
      if (!step) return;
      e.preventDefault(); e.stopPropagation();
      const by = (e.key === "ArrowDown" || e.key === "ArrowUp") && tv.view !== "list" ? Math.max(1, cols) : 1;
      const i = list.findIndex((p) => p.id === t.dataset.id), p = list[Math.min(list.length - 1, Math.max(0, i + step * by))];
      if (p) { pick(p.id); focusTile(p.id); }
    });
    // the card by the mouse (not over the one already shown big)
    scroll.addEventListener("pointermove", (e) => {
      const t = e.target.closest && e.target.closest(".tile"), p = t && t.dataset.id !== tv.picked && byId(t.dataset.id);
      if (p) peek.show(p, t, e.clientX, e.clientY); else peek.hide();
    });
    scroll.addEventListener("pointerleave", () => peek.hide());
    scroll.addEventListener("pointerdown", () => peek.hide(), true);
    scroll.addEventListener("wheel", () => peek.hide(), { passive: true });
    scroll.addEventListener("scroll", sweep, { passive: true });
    if (typeof ResizeObserver === "function") {
      let soon = 0;
      ui.ro = new ResizeObserver(() => { clearTimeout(soon); soon = setTimeout(() => { if (colsOf() !== cols) lay(); else sweep(); }, 0); });
      ui.ro.observe(scroll);
    }
    stage.addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || document.fullscreenElement) return;
      e.stopPropagation();
      if (q) { setSearch(""); ui.input.focus(); } else close();
    });
    win = { el: stage, body: stage, get isOpen() { return isOpen(); }, open: () => open(), close: () => close(), front() {}, dispose() { stage.remove(); } };
    return win;
  }

  // ---- the people ----
  function load() {
    return (ready = Promise.resolve().then(() => kitOf()).then((k) => {
      if (k !== kit) tiles.clear();
      kit = k || null; err = null;
      askFiles();
      paint();
      return kit;
    }, (e) => { err = (e && e.message) || "The objects did not load."; paint(); return null; }));
  }
  function people() {
    if (!kit) return [];
    const r = P.query(kit, { tab: P.PEOPLE_TAB, q, sort: "az", desc: tv.desc });
    if (r.tab !== P.PEOPLE_TAB) return [];      // (a kit with no People tab: none, never every piece)
    const out = tv.age ? r.all.filter((p) => ageOf(p, kit) === tv.age) : r.all;
    // (by place: the places in the game's order, each one's people A to Z or Z to A as the button says; a stable sort keeps the names' order)
    if (tv.order === "place") { const at = new Map(out.map((p) => [p, placeIndex(placeOf(p).id)])); out.sort((a, b) => at.get(a) - at.get(b) || (at.get(a) === PLACE_ORDER.length ? placeOf(a).label.localeCompare(placeOf(b).label) : 0)); }
    if (!fileOf) return out;
    const seen = new Set();      // (one per model: the first in this order; one with no model file known stays)
    return out.filter((p) => { const f = fileOf.get(typeOf(p)); if (!f) return true; if (seen.has(f)) return false; seen.add(f); return true; });
  }
  function paint() {
    paintRail();
    if (!stage || !ui) return;
    const look = tv.view;
    for (const [k] of VIEWS) ui.side.classList.toggle("tbx-" + k, look === k);
    ui.side.classList.toggle("tbx-models", look !== "list");
    if (ui.input.value !== q) ui.input.value = q;
    ui.clear.hidden = !q;
    ui.az.textContent = tv.desc ? "Z–A" : "A–Z";
    ui.az.classList.toggle("on", tv.desc);
    ui.az.setAttribute("aria-pressed", String(tv.desc));
    for (const b of ui.ages.children) { const on = b.dataset.age === tv.age; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    list = people();
    ui.count.textContent = !kit ? "" : fileOf ? `${list.length} ${list.length === 1 ? "model" : "models"}` : `${list.length} ${list.length === 1 ? "person" : "people"}`;
    lay();
    ui.empty.hidden = !!list.length;
    ui.empty.textContent = err ? "Couldn't load. Reload the page." : !kit ? "Loading people…" : q || tv.age ? "No one matches." : "No people in this kit.";
    paintFacts();
  }
  function paintRail() {
    if (!railBtn) return;
    railBtn.classList.toggle("on", isOpen());
    railBtn.setAttribute("aria-expanded", String(isOpen()));
  }
  // the others with this one's model: "Same model: Gerudo 10, Gerudo 11, Gerudo 12 +8" (all of them in its tip)
  function same(p) {
    const o = othersOf(p);
    if (!o.length) return null;
    const names = o.map((x) => x.name);
    return h("span.mdl-where.mdl-same", { title: "The same model as " + names.join(", ") }, "Same model: " + names.slice(0, 3).join(", ") + (names.length > 3 ? ` +${names.length - 3}` : ""));
  }
  function paintFacts() {
    if (!ui) return;
    const p = tv.picked && byId(tv.picked);
    if (!p) { ui.facts.replaceChildren(h("span.mdl-none", kit ? "Pick someone on the left." : "")); return; }
    const f = peekFacts(p, typeOf(p)), age = ageOf(p, kit);
    ui.facts.replaceChildren(...[      // (its name and the game's name for it are the viewer's title, just under)
      age ? h(`span.tbx-age.tbx-${age}`, age === "child" ? "Child" : "Adult") : null,
      f.count ? h("span.mdl-n", f.count === 1 ? "1 in the game" : `${f.count.toLocaleString()} in the game`) : null,
      h("span.mdl-where", f.where),
      same(p)].filter(Boolean));      // (not its hint: every person's is the same line)
  }

  // ---- ONLY THE ROWS NEAR THE VIEW (as toolbox.js lay() and sweep(): the list in chunks of whole rows, a chunk far from the view an empty box its height) ----
  function colsOf() { if (!ui) return 0; const t = getComputedStyle(ui.grid).gridTemplateColumns; return t && t !== "none" ? t.trim().split(/\s+/).length : 0; }
  function lay() {
    if (!ui || !isOpen()) return;      // (shut: no rows, unrender())
    cols = colsOf();
    const per = (cols || 6) * (tv.view === "list" ? 24 : 4);
    // (by place: a heading spans the row before each place's people, and a chunk never runs across two places)
    const out = [];
    let run = [], at = null;
    chunks = [];
    const cut = () => { if (!run.length) return; const c = { el: h("div.tbx-chunk"), ps: run, filled: false }; chunks.push(c); out.push(c.el); run = []; };
    for (const p of list) {
      if (tv.order === "place") {
        const pl = placeOf(p);
        if (pl.id !== at) {
          cut(); at = pl.id;
          const n = list.reduce((k, x) => k + (placeOf(x).id === pl.id), 0);
          out.push(h("div.tbx-group.mdl-group", { role: "heading", "aria-level": "3", "data-place": pl.id, "data-k": "models-place" }, pl.label, h("span.mdl-gn", String(n))));
        }
      }
      run.push(p);
      if (run.length >= per) cut();
    }
    cut();
    const keep = ui.scroll.scrollTop;
    ui.grid.style.minHeight = `${ui.grid.offsetHeight}px`;
    ui.grid.replaceChildren(...out);
    if (chunks.length) { fill(chunks[0]); sizeEmpty(); }      // (the first chunk filled now and measured: the others are given its row height)
    ui.grid.style.minHeight = "";
    if (Math.abs(ui.scroll.scrollTop - keep) >= 1) ui.scroll.scrollTop = keep;
    sweep();
  }
  function sweep() {
    if (!ui) return;
    for (let pass = 0; pass < 12; pass++) {
      const sr = ui.scroll.getBoundingClientRect();
      if (!sr.height) return;      // (the page is hidden: nothing is near)
      const lo = sr.top - NEAR, hi = sr.bottom + NEAR, want = [], away = [];
      for (const c of chunks) {
        const r = c.el.getBoundingClientRect(), near = r.bottom >= lo && r.top <= hi;
        if (near && !c.filled) want.push(c);
        else if (!near && c.filled && !c.el.contains(document.activeElement)) away.push([c, r.height]);
      }
      if (!want.length && !away.length) return;
      for (const [c, ht] of away) { c.el.style.height = `${ht}px`; c.el.replaceChildren(); c.filled = false; }
      for (const c of want) fill(c);
    }
  }
  function fill(c) {
    if (c.filled) return;
    const ts = c.ps.map(tileFor);
    c.el.replaceChildren(...ts);
    c.el.style.height = "";
    c.filled = true;
    const px = picturePx(ts[0]);
    for (const t of ts) t.picture(px);
    // (a row's real height, now it is drawn: the empty chunks are given it, if the guess was wrong, so the scrollbar tells the truth)
    const h0 = ts[0] ? ts[0].offsetHeight : 0;
    if (cols && h0 > 0 && Math.abs(h0 - (rowH[tv.view] || 0)) >= 1) { rowH[tv.view] = h0; sizeEmpty(); }
  }
  function sizeEmpty() {
    const rh = rowH[tv.view] || ROW_GUESS[tv.view], gap = ui ? parseFloat(getComputedStyle(ui.grid).rowGap) || 0 : 0;
    for (const c of chunks) if (!c.filled) { const rows = Math.ceil(c.ps.length / (cols || 1)); c.el.style.height = `${rows * rh + (rows - 1) * gap}px`; }
  }
  // the pixels a row's picture square takes on this screen, rounded up to a few sizes (thumbs.js makes each small copy once)
  function picturePx(t) {
    const p = t && t.querySelector(".pic"), css = p ? Math.max(p.clientWidth, p.clientHeight) : 0;
    const want = Math.ceil((css || PIC_GUESS[tv.view] || 48) * Math.min(3, Math.max(1, window.devicePixelRatio || 1)));
    return PIC_STEPS.find((s) => s >= want) || PIC_STEPS[PIC_STEPS.length - 1];
  }
  // a row, as the Pieces panel draws one (its picture, its name, its Child / Adult tag), made once and reused
  function tileFor(p) {
    let t = tiles.get(p.id);
    if (t) { t.classList.toggle("held", p.id === tv.picked); return t; }
    const ty = typeOf(p);
    const pic = h("div.pic", h("i.ph", { style: { background: "var(--characters)" } }));
    t = h("div.tile", { "data-id": p.id, tabindex: "0", role: "option", "data-k": "models-row", "data-notip": "1" }, pic, h("div.nm", p.name));
    // (its Child / Adult tag, as the Pieces panel's rows have, but not twice: "Ruto (child)" says it already)
    const age = ageOf(p, kit);
    if (age && !/\((child|adult)\)/i.test(p.name)) t.append(h("span.tbx-tags", h(`span.tbx-age.tbx-${age}`, age === "child" ? "Child" : "Adult")));
    let have = 0, img = null;
    t.picture = (px) => {
      if (px <= have || t.classList.contains("approx")) return;
      have = px;
      thumbAt(ty, px).then((url) => {
        if (px !== have) return;
        if (!url) { t.classList.add("approx"); return; }
        if (img) { img.src = url; return; }
        img = h("img", { alt: "", draggable: "false", decoding: "async", src: url });
        pic.append(img);
        t.classList.add("has-pic");
      });
    };
    t.classList.toggle("held", p.id === tv.picked);
    t.setAttribute("aria-selected", String(p.id === tv.picked));
    tiles.set(p.id, t);
    return t;
  }
  function focusTile(id) {
    const c = chunks.find((x) => x.ps.some((p) => p.id === id));
    if (!c) return;
    fill(c);
    const t = tiles.get(id);
    if (t && t.isConnected) { t.scrollIntoView({ block: "nearest" }); t.focus({ preventScroll: true }); }
  }

  // ---- the one picked: shown big ----
  function pick(id) {
    const p = byId(id);
    if (!p) return false;
    const was = tv.picked;
    tv.picked = p.id; save();
    for (const x of [was, p.id]) { const t = x && tiles.get(x); if (t) { t.classList.toggle("held", x === tv.picked); t.setAttribute("aria-selected", String(x === tv.picked)); } }
    peek.hide();
    paintFacts();
    show();
    return true;
  }
  function show() {
    if (!ui || !isOpen()) return;
    const p = tv.picked && byId(tv.picked);
    if (viewer) { if (p) viewer.show(typeOf(p), p.name); return viewer; }
    // (the first time: made in the page, then shown whoever is picked by the time it is ready)
    if (!making) {
      const host = ui.host;
      making = Promise.resolve(makeViewer(p ? typeOf(p) : null, p ? p.name : null, { host })).then((v) => {
        making = null;
        if (!ui || ui.host !== host || !isOpen()) { v.close(); return null; }      // (the page went, or shut, while it loaded)
        viewer = v;
        const now = tv.picked && byId(tv.picked);
        if (now) v.show(typeOf(now), now.name);
        return v;
      }, (e) => { making = null; if (ui) ui.host.replaceChildren(h("div.mdl-none", "The model viewer did not load.")); console.error(e); return null; });
    }
    return making;
  }

  // ---- open and close: one page over the view at a time ----
  const leftPanels = () => windows.list().map((id) => windows.get(id)).filter((w) => w && w.panel && w.isOpen && w.el.closest && w.el.closest("#dockleft"));
  function open(id) {
    make();
    if (!isOpen()) {
      for (const w of leftPanels()) w.close();
      if (changes.graph && changes.graph.isOpen && !changes.graph.popped) changes.graph.close();
      if (changes.wordsPanel && changes.wordsPanel.isOpen) changes.wordsPanel.close();
      if (changes.brain && changes.brain.isOpen) changes.brain.close();
      stage.hidden = false;
      document.body.classList.add("mdl-open");
      stage.focus({ preventScroll: true });
      if (ui && ui.ro) ui.ro.observe(ui.scroll);
    }
    paint();
    const go = load().then(() => {
      if (!isOpen()) return null;
      if (id && byId(id)) tv.picked = id;
      if (!(tv.picked && byId(tv.picked)) && list.length) tv.picked = list[0].id;      // (the first time: the first one, so the page never opens empty)
      if (id || !viewer) save();
      paint();
      const v = show();
      if (tv.picked) focusTile(tv.picked);
      return Promise.resolve(v).then(() => kit);      // (ready: the viewer made too)
    });
    ready = go;
    return api_;
  }
  function close() {
    if (stage && isOpen()) {
      peek.hide();
      stage.hidden = true;
      document.body.classList.remove("mdl-open");
      unrender();
    }
    paintRail();
    return api_;
  }
  // (shut: nothing of it is kept or worked on (a design decision, 2026-11-18): the viewer closed (its model, pictures and WebGL context let go), the list's rows dropped, its
  //  watcher stopped. Opening again makes them anew; the person picked, the search and the view are kept.)
  function unrender() {
    if (viewer) viewer.close();
    viewer = null;      // (one still loading is closed as it arrives: show())
    if (ui) {
      if (ui.ro) ui.ro.disconnect();
      ui.grid.replaceChildren();
      ui.host.replaceChildren();
      ui.facts.replaceChildren();
    }
    chunks = [];
    tiles.clear();
  }
  const toggle = () => (isOpen() ? close() : open());
  function setSearch(s) { q = String(s || ""); paint(); if (ui) ui.scroll.scrollTop = 0; }
  function setView(k) { if (!VIEWS.some(([x]) => x === k)) return; peek.hide(); tv.view = k; save(); paint(); }
  function setOrder(k) { if (!ORDERS.some(([x]) => x === k)) return; tv.order = k; save(); paint(); if (ui) ui.scroll.scrollTop = 0; }
  function setAge(a) { if (!AGES.some(([x]) => x === a)) return; tv.age = a; save(); paint(); if (ui) ui.scroll.scrollTop = 0; }

  // (another page over the view opened while this shows, or a panel docked on the left: this one closes)
  const pages = new MutationObserver(() => {
    const b = document.body.classList;
    if (isOpen() && (b.contains("lg-open") || b.contains("dgs-open") || b.contains("brn-open") || b.contains("std-open"))) close();
  });
  pages.observe(document.body, { attributes: true, attributeFilter: ["class"] });
  offs.push(() => pages.disconnect());
  const onDock = (e) => { if (isOpen() && e.detail && e.detail.side === "left" && leftPanels().length) close(); };
  addEventListener("dock:changed", onDock);
  offs.push(() => removeEventListener("dock:changed", onDock));
  // its keys are its own while it shows: the 3D view's actions are muted, but for Undo and Redo
  if (changes.input && changes.input.mute) offs.push(changes.input.mute((action) => isOpen() && action !== "undo" && action !== "redo"));
  (function rail() {
    const r = document.getElementById("railleft");
    if (!r) return;
    railBtn = h("button.railbtn", { type: "button", id: "modelsbtn", "aria-label": "Models", "data-k": "models-rail" });
    railBtn.innerHTML = svg("models");
    railBtn.dataset.tip = "Models: the game's people, each one turning with its animations";
    railBtn.onclick = () => toggle();
    const brain = document.getElementById("brainbtn");
    if (brain && brain.parentNode === r) brain.after(railBtn); else r.append(railBtn);      // (right after the Brain's)
    offs.push(() => railBtn.remove());
  })();
  // (a skin chosen for a person: its row and the viewer follow it)
  offs.push(on("maker:skin", () => { tiles.clear(); if (isOpen()) { paint(); show(); } }));

  const api_ = {
    open, close, toggle, pick, setSearch, setView, setAge, setOrder,
    // (tests) the place headings in the list, in order
    groups: () => (ui ? [...ui.grid.querySelectorAll(".mdl-group")].map((x) => x.firstChild.nodeValue) : []),
    setDesc(onOff) { tv.desc = !!onOff; save(); paint(); },
    get isOpen() { return isOpen(); }, get win() { return win; }, get picked() { return tv.picked; }, get ready() { return ready; }, get viewer() { return viewer; },
    get state() { return { ...tv, q }; }, get ui() { return ui; },
    // (tests) the people listed, in order; the rows on the page now (only those near the view)
    shown: () => list.map((p) => p.id),
    tilesOnPage: () => (ui ? [...ui.grid.querySelectorAll(".tile")].map((t) => t.dataset.id) : []),
    dispose() {
      for (const o of offs.splice(0)) { try { if (typeof o === "function") o(); } catch (e) { /* */ } }
      peek.dispose();
      if (ui && ui.ro) ui.ro.disconnect();
      if (viewer) viewer.close();
      viewer = null;
      document.body.classList.remove("mdl-open");
      if (stage) stage.remove();
      stage = null; ui = null; tiles.clear();
    },
  };
  cssOnce();
  return api_;
}

function cssOnce() {
  if (document.querySelector("link[data-mdl-css]")) return;
  const l = document.createElement("link");
  l.rel = "stylesheet"; l.href = new URL("../../models.css", import.meta.url).href; l.dataset.mdlCss = "";
  document.head.append(l);
}

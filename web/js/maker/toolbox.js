// The Toolbox (MAKER.md 32; v1.0: docked on the left): every piece in one panel. Tab or the rail's button shows and
// hides it; the dock's edge is dragged to size it (docks.js). The grid reflows to its width (whole tiles only, no
// sideways scrolling). (On the test page, with no dock, it is a floating window sized from its edges, as it was.)
//   - The kinds of piece are a list down the left, each with its icon, its name and its count (a design decision, 2026-11-16: the icons alone said nothing):
//     All, Favourites, Recent (the last 12 used), then the kit's seven
//     tabs (MAKER 36, the server's kit.tabs: Enemies, Switches & Triggers, Doors / Gates & Barriers, Platforms & Traversal,
//     Hazards, Treasure & Pickups, Props & Scenery; an older kit: its sections). Keys 1–9 pick a tab while it is open.
//     The Enemies tab is laid out under the kit's enemy groups (kit.enemyGroups), a heading each.
//   - The search box is always ready: typing while the window has focus (and the mouse is over it) goes there. It
//     matches names, hints, categories, sections and tags (pieces.js `tagsOf`); Esc clears it first, then closes.
//   - Filters: no button any more (a design decision, 2026-11-17: the panel is tidy without it); the
//     panel's code stays for tests (showFilters, setFilter), and filters are no longer remembered, so none hides pieces unseen. One View button holds the rest: the tile size (big, small, a list) and the
//     order (By kind, with a heading per kind in All; A–Z; Most used; Recently used; Size), and Favourites first. All per browser ("maker.toolbox").
//   - Favourites: the star on a hovered tile, or F over it (pieces.js, per browser).
//   - Proven pieces first, then the Experimental section with the flask, folded or open as last left.
//   - With one piece selected in the world, a chip offers related pieces ("Show things that can open this gate");
//     a click shows just those, a click on "Showing …" clears it.
// Placing is index.js's, as before: a tile is a click-to-place or drag source (tileOf). Tiles are made once per kit and
// reused (only their order and visibility change), so tabs, search and filters never re-render pictures or the 3D view.
import { el, local, on } from "../state.js";
import { makeWindow } from "../win.js";
import { openMenu, menuItem, menuHead } from "../ui.js";
import { maker, marksOf } from "./api.js";
import * as P from "./pieces.js";
import * as K from "./kits.js";
import { tabMenu, setKitSource } from "./kitmenu.js";
// OFF (a design decision, 2026-11-13: few pieces have been tried in the game yet): no "tried in the game" claim and no
// "untested" / "experimental" mark anywhere. The proven data (kit `proven`, the sections' untested lists) is kept, only not shown.
const PROOF_TALK = false;

export const TOOLBOX_NAME = "Objects";      // (was "Toolbox", then "Pieces" (a design decision, 2026-11-17); "Objects" since 2026-11-23. The code still says toolbox and piece)
const KEY = "maker.toolbox";
// (two Big tiles modes: a design decision, 2026-11-17; the one with models is not kept, in case it
// crashes. Big tiles is light, a soft mark in each square and no model drawn; Big tiles with models draws each piece's model in its square,
// laid out as Big tiles, and is never remembered: a reload opens Big tiles. LOOK says which layout a view takes)
const VIEWS = [["big", "Big tiles"], ["bigm", "Big tiles with models"], ["small", "Small tiles"], ["list", "List"]];
const LOOK = { big: "big", bigm: "big", small: "small", list: "list" };
const picturesIn = (view) => view !== "big";   // (the views whose tiles draw the piece's model)
const STATE_V = 4;      // (2: the order starts as By kind, 2026-11-16; an older remembered A–Z was only the old default. 3: the list is the default, 2026-11-17. 4: By place is the default, 2026-11-18)
// a tile's cell per view (px, with the gap): the minimum size is 4 of them by 3 rows plus the window's own parts
const CELL = { big: [100, 138], bigm: [100, 138], small: [66, 66], list: [260, 28] };
const GAP = 8, CHROME_W = 2 * 12 + 2 + 22, CHROME_H = 224;   // (the grid's padding, the border, a scrollbar)
// (a tab's label under its icon: short enough to show whole; its full name is in its tip)
const SHORT = { "Puzzles & journey": "Puzzles", "Hand-picked props": "Props" };

const ICON = {
  all: '<rect x="2" y="2" width="5" height="5" rx="1.2"/><rect x="9" y="2" width="5" height="5" rx="1.2"/><rect x="2" y="9" width="5" height="5" rx="1.2"/><rect x="9" y="9" width="5" height="5" rx="1.2"/>',
  fav: '<path d="M8 1.9l1.85 3.85 4.2.55-3.07 2.9.78 4.17L8 11.35l-3.76 2.02.78-4.17L1.95 6.3l4.2-.55z"/>',
  mykit: '<path d="M2.5 5.5h11v7.5a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1z"/><path d="M5.5 5.5V3.8a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v1.7M2.5 8.5h11"/>',
  recent: '<circle cx="8" cy="8" r="6"/><path d="M8 4.5V8l2.4 1.6"/>',
  search: '<circle cx="7" cy="7" r="4.5"/><path d="M10.4 10.4l3.6 3.6"/>',
  filter: '<path d="M2 3h12l-4.6 5.4v4.4l-2.8 1.4V8.4z"/>',
  sort: '<path d="M2.5 4.5h11M2.5 8h11M2.5 11.5h11"/><circle cx="5.5" cy="4.5" r="1.5" fill="var(--z-surface)"/><circle cx="10.5" cy="8" r="1.5" fill="var(--z-surface)"/><circle cx="6.5" cy="11.5" r="1.5" fill="var(--z-surface)"/>',
  big: '<rect x="2" y="2" width="5" height="5" rx="1.2"/><rect x="9" y="2" width="5" height="5" rx="1.2"/><rect x="2" y="9" width="5" height="5" rx="1.2"/><rect x="9" y="9" width="5" height="5" rx="1.2"/>',
  small: '<rect x="1.8" y="1.8" width="3.2" height="3.2" rx=".7"/><rect x="6.4" y="1.8" width="3.2" height="3.2" rx=".7"/><rect x="11" y="1.8" width="3.2" height="3.2" rx=".7"/><rect x="1.8" y="6.4" width="3.2" height="3.2" rx=".7"/><rect x="6.4" y="6.4" width="3.2" height="3.2" rx=".7"/><rect x="11" y="6.4" width="3.2" height="3.2" rx=".7"/><rect x="1.8" y="11" width="3.2" height="3.2" rx=".7"/><rect x="6.4" y="11" width="3.2" height="3.2" rx=".7"/><rect x="11" y="11" width="3.2" height="3.2" rx=".7"/>',
  list: '<rect x="2" y="2.5" width="3" height="3" rx=".7"/><rect x="2" y="10.5" width="3" height="3" rx=".7"/><path d="M7 4h7M7 12h7"/>',
  x: '<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>',
  chev: '<path d="M4.5 6.2L8 9.7l3.5-3.5"/>',
  // (Fold all: two chevrons meeting; Open again: two chevrons parting)
  foldall: '<path d="M4.5 2.5L8 6l3.5-3.5M4.5 13.5L8 10l3.5 3.5"/>',
  openall: '<path d="M4.5 6L8 2.5 11.5 6M4.5 10L8 13.5l3.5-3.5"/>',
  link: '<path d="M6.5 9.5l3-3M7 4.6l1.2-1.2a2.6 2.6 0 0 1 3.7 3.7L10.7 8.3M9 11.4l-1.2 1.2a2.6 2.6 0 0 1-3.7-3.7L5.3 7.7"/>',
};
// a boss's skull (its row's red tag)
const SKULL = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.6c-3.3 0-5.6 2.3-5.6 5.3 0 1.8.8 3.1 2 3.9v2.1c0 .7.5 1.2 1.2 1.2h4.8c.7 0 1.2-.5 1.2-1.2v-2.1c1.2-.8 2-2.1 2-3.9 0-3-2.3-5.3-5.6-5.3z" fill="currentColor"/><circle cx="5.8" cy="7.4" r="1.45" fill="var(--z-surface)"/><circle cx="10.2" cy="7.4" r="1.45" fill="var(--z-surface)"/><path d="M8 9.6l-.8 1.3h1.6z" fill="var(--z-surface)"/><path d="M6.6 12.4v1.5M8 12.4v1.5M9.4 12.4v1.5" stroke="var(--z-surface)" stroke-width=".7"/></svg>';
ICON.bigm = ICON.big;   // (Big tiles with models: the Big tiles mark)
// a tab's icon as the tabs draw it (maker/kitmenu.js's Send to rows too)
export const tabIcon = (id, mine = false) => svg(mine ? "mykit" : id === P.TAB_ALL ? "all" : id === P.TAB_FAV ? "fav" : id === P.TAB_RECENT ? "recent" : id);
const svg = (k, cls = "") => `<svg viewBox="0 0 16 16" aria-hidden="true"${cls ? ` class="${cls}"` : ""}>${ICON[k] || P.SECTION_ICON[k] || ICON.all}</svg>`;

// ---- remembered choices ----
function loadState() {
  const s = local.get(KEY, {}) || {};
  const f = P.emptyFilters();
  // (filters are not read back: with the filter button gone, a remembered one would hide pieces with nothing on screen to say why)
  return {
    tab: typeof s.tab === "string" ? (s.tab === "buildings" ? "structures" : s.tab) : P.TAB_ALL,      // (Buildings is part of Structures now: a design decision, 2026-11-18)
    sort: s.v >= 4 && P.SORTS.some(([k]) => k === s.sort) ? s.sort : P.SORTS[0][0],
    // (a design decision, 2026-11-17: the list is the default, once, for everyone; the tiles stay in View)
    view: s.v >= 3 && VIEWS.some(([k]) => k === s.view) ? s.view : "list",
    card: cardK(s.card),      // (the hover card's size, the View menu: a design decision, 2026-11-17)
    desc: s.desc === true,      // (names Z to A: the A–Z button on the bar)
    favFirst: s.favFirst === true, people: s.people === true, plants: s.plants === true, expOpen: s.expOpen === true, open: s.open !== false, filters: f, v: STATE_V,
  };
}

// initToolbox(editor, {tileOf(piece) → a tile element (index.js: click and drag to place), onOpen(open)}) → the toolbox (see the returned object)
export function initToolbox(editor, { tileOf, onOpen = () => {} } = {}) {
  const tv = loadState();
  const save = () => local.set(KEY, tv.view === "bigm" ? { ...tv, view: "big" } : tv);   // (Big tiles with models is never remembered)
  let kit = null, err = null, q = "", hovered = null, pointerIn = false, panel = false;
  let ctx = null;   // {hash, words, ids: Set, on, back (the tab before it)}
  const tiles = new Map();   // piece id -> its tile (made once per kit, reused)
  // (only the rows near the view hold tiles, lay(): each grid's chunks, a chunk by its element, one row's height in each view as last measured)
  const NEAR = 900;
  const lays = new Map();
  const rowH = {};
  const ROW_GUESS = { big: 130, bigm: 130, small: 66, list: 28 };
  const PIC_STEPS = [32, 48, 64, 96, 128, 192], PIC_GUESS = { big: 130, small: 48, list: 22 };   // (192: the stored picture, thumbs.js)
  let atTop = null;      // the tile at the top of the view, as the last sweep saw it: { id, dy, at: the scroll then } (only while the list has not been scrolled since)
  let sweeping = false;  // (relay(): lay() leaves the sweep to its caller)
  const colsOf = (box) => { const t = getComputedStyle(box).gridTemplateColumns; return t && t !== "none" ? t.trim().split(/\s+/).length : 0; };
  const gapOf = (box) => parseFloat(getComputedStyle(box).rowGap) || 0;
  let byId = new Map();      // piece id -> the piece (the hover window's)
  // (every view: a design decision, 2026-11-17)
  const peekable = () => true;
  const peek = makePeek(() => tv.card);
  let w = null, ui = null;

  // ---- the window ----
  // (what surrounds the grid, measured once the window is drawn: its margins, the head, the tabs, a scrollbar; until
  // then the constants)
  const chrome = () => {
    if (!w || !ui || !w.isOpen || !ui.main.clientWidth) return [CHROME_W, CHROME_H];
    const s = getComputedStyle(ui.scroll);
    return [w.el.offsetWidth - ui.main.clientWidth + 14 * (ui.scroll.offsetWidth === ui.scroll.clientWidth),   // (room for a scrollbar)
      w.el.offsetHeight - ui.scroll.clientHeight + parseFloat(s.paddingTop) + parseFloat(s.paddingBottom) + (ui.active.hidden ? 36 : 0)];
  };
  const minSize = () => {
    const [cw, ch] = CELL[tv.view];
    const cols = tv.view === "list" ? 1 : 4;
    const [xw, xh] = chrome();
    return [Math.ceil(Math.max(440, cols * cw + (cols - 1) * GAP + xw + 6)), Math.ceil(3 * ch + 2 * GAP + xh)];   // (+6: sub-pixel slack)
  };
  function win() {
    if (w && w.el.isConnected) return w;
    w = makeWindow({
      id: "toolbox", title: TOOLBOX_NAME, sub: "Click or drag an object.", width: 560, height: 680, cls: "tbx",
      panel: "left", popout: true, key: "Tab", resize: { min: minSize },
      // (its first place: where the piece columns were, at the top left of the view under its toolbars)
      place: (r, a) => {
        const view = document.getElementById("view"), v = view ? view.getBoundingClientRect() : a;
        let top = Math.max(a.top + 12, v.top + 14);
        for (const id of ["mktools", "roomsbar"]) {
          const n = document.getElementById(id);
          if (n && !n.hidden && n.offsetParent) top = Math.max(top, n.getBoundingClientRect().bottom + 10);
        }
        // (a short screen: smaller, under the room bar, rather than up over it)
        const room = a.bottom - 12 - top;
        if (r.height > room && room >= minSize()[1] && w) { w.el.style.height = `${Math.round(room)}px`; return [Math.max(a.left + 12, v.left + 14), top]; }
        return [Math.max(a.left + 12, v.left + 14), Math.min(top, a.bottom - r.height - 12)];
      },
      escape: () => {
        if (q) { setSearch(""); return true; }
        if (panel) { panel = false; paint(); return true; }
        return false;
      },
      onClose: () => { if (tv.open) { tv.open = false; save(); onOpen(false); } },
    });
    const ic = el("span");
    ic.innerHTML = svg("all", "z-ic");
    w.setPicture(ic.firstChild);
    w.el.tabIndex = -1;
    build();
    w.body.replaceChildren(ui.root);
    w.el.addEventListener("pointerenter", () => { pointerIn = true; });
    w.el.addEventListener("pointerleave", () => { pointerIn = false; hovered = null; });
    // (the bars at the bottom middle of the view, "Placing …" and the selection strip, move into the free space beside
    // the open Toolbox instead of hiding under it: --tbx-shift, style.css)
    // (popped out it floats over the view, so always watched: docked it is beside the view and shifts nothing)
    new MutationObserver(shiftBars).observe(w.el, { attributes: true, attributeFilter: ["style", "hidden", "class"] });
    addEventListener("resize", shiftBars);
    return w;
  }
  function shiftBars() {
    const view = document.getElementById("view");
    let s = 0;
    if (view && w && w.isOpen && !w.el.hidden && !tb.isAway) {
      const v = view.getBoundingClientRect(), r = w.el.getBoundingClientRect(), mid = (v.left + v.right) / 2;
      const low = r.bottom > v.bottom - 140;   // (it reaches down to the bars)
      if (low && r.right > v.left && r.left < mid && v.right - r.right >= 420) s = (Math.max(v.left, r.right) - v.left) / 2;
      else if (low && r.left < v.right && r.right > mid && r.left - v.left >= 420) s = -(v.right - Math.min(v.right, r.left)) / 2;
    }
    document.documentElement.style.setProperty("--tbx-shift", `${Math.round(s)}px`);
  }

  // ---- the parts made once: tabs, the bar, the filter panel, the grids ----
  function build() {
    const root = el("div", "tbx-root");
    const tabs = el("div", "tbx-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", `${TOOLBOX_NAME} tabs`);
    const bar = el("div", "tbx-bar");
    const search = el("label", "tbx-search");
    search.innerHTML = svg("search");
    const input = el("input");
    Object.assign(input, { type: "text", placeholder: "Search objects", spellcheck: false, autocomplete: "off" });
    input.setAttribute("aria-label", "Search objects");
    input.oninput = () => { q = input.value; paint(); };
    input.onkeydown = (e) => {
      if (e.key === "Enter") { e.preventDefault(); const t = ui.main.querySelector(".tile") || ui.exp.querySelector(".tile"); if (t) t.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); }
      if (e.key === "ArrowDown") { e.preventDefault(); const t = ui.scroll.querySelector(".tile"); if (t) t.focus(); }
    };
    const clear = el("button", "tbx-clear");
    clear.type = "button";
    clear.innerHTML = svg("x");
    clear.dataset.tip = "Clear the search (Esc)";
    clear.setAttribute("aria-label", "Clear the search");
    clear.onclick = () => { setSearch(""); input.focus(); };
    search.append(input, clear);
    const funnel = el("button", "tbx-btn tbx-funnel");
    funnel.type = "button";
    funnel.dataset.tip = "Filter";
    funnel.setAttribute("aria-label", "Filter");
    funnel.innerHTML = `${svg("filter")}<span class="tbx-fn"></span>`;
    funnel.onclick = () => { panel = !panel; paint(); };
    const sort = el("button", "tbx-btn tbx-sort");
    sort.type = "button";
    sort.dataset.tip = "Tile size and order";
    sort.setAttribute("aria-label", "View");
    sort.innerHTML = `${svg("sort")}<span class="tbx-sv"></span>`;
    sort.onclick = () => openMenu(sort, (box) => {
      // (the tile size sits here too, a design decision, 2026-11-16: three more icons in the title bar were three too many)
      box.append(menuHead("Tiles"));
      const sizes = VIEWS.map(([k, n]) => { const r = menuItem(n, () => { setView(k); marks(); }, { on: tv.view === k, keepOpen: true }); r.dataset.view = k; return r; });
      box.append(...sizes, cardRow(), el("div", "msep"), menuHead("Order"));
      // (settings: a pick applies at once and the menu stays open; a click outside, Esc or Sort again closes it)
      const rows = P.SORTS.map(([k, n]) => menuItem(n, () => { tv.sort = k; save(); paint(); marks(); }, { on: tv.sort === k, keepOpen: true }));
      const ff = menuItem("Favourites first", () => { tv.favFirst = !tv.favFirst; save(); paint(); marks(); }, { on: tv.favFirst, keepOpen: true });
      // (a design decision, 2026-11-15: people are left out of All unless asked for here; they keep their own tab)
      const pp = menuItem("People in All", () => { tv.people = !tv.people; save(); paint(); marks(); }, { on: tv.people, keepOpen: true });
      // (the plants too: their own tab, left out of All unless asked for here; a design decision, 2026-11-15)
      const pl = menuItem("Plants in All", () => { tv.plants = !tv.plants; save(); paint(); marks(); }, { on: tv.plants, keepOpen: true });
      pl.dataset.k = "plants-in-all";
      const marks = () => { VIEWS.forEach(([k], i) => sizes[i].classList.toggle("on", tv.view === k)); P.SORTS.forEach(([k], i) => rows[i].classList.toggle("on", tv.sort === k)); ff.classList.toggle("on", !!tv.favFirst); pp.classList.toggle("on", !!tv.people); pl.classList.toggle("on", !!tv.plants); };
      box.append(...rows, el("div", "msep"), ff, pp, pl);
    }, { width: 210, focus: false });
    const views = el("div", "tbx-views");
    views.hidden = true;      // (kept for the tests: the View menu is where the sizes show)
    views.setAttribute("role", "group");
    views.setAttribute("aria-label", "View");
    for (const [k, n] of VIEWS) {
      const b = el("button", "tbx-view");
      b.type = "button";
      b.dataset.view = k;
      b.dataset.tip = n;
      b.setAttribute("aria-label", n);
      b.innerHTML = svg(k);
      b.onclick = () => setView(k);
      views.append(b);
    }
    // (a design decision, 2026-11-17: one button on the bar, A–Z or Z–A, every order's names follow it)
    const az = el("button", "tbx-btn tbx-az");
    az.type = "button";
    az.setAttribute("aria-label", "Names A to Z or Z to A");
    az.onclick = () => { tv.desc = !tv.desc; save(); paint(); };
    // (a design decision, 2026-11-18: one button that folds every heading and opens them on a second press: Fold all, then the
    // same headings open again)
    const foldBtn = el("button", "tbx-btn tbx-fold");
    foldBtn.type = "button";
    foldBtn.dataset.k = "fold-all";
    foldBtn.onclick = () => foldAll();
    bar.append(search, az, foldBtn, sort, views);   // (no funnel: a design decision, 2026-11-17, see the top)
    const active = el("div", "tbx-active");
    const filters = el("div", "tbx-panel");
    filters.setAttribute("role", "group");
    filters.setAttribute("aria-label", "Filters");
    const scroll = el("div", "tbx-scroll");
    const main = el("div", "tbx-grid");
    const exphead = el("button", "tbx-exphead");
    exphead.type = "button";
    exphead.innerHTML = `${svg("chev")}<span class="z-mark"></span><span class="tbx-expn">Experimental</span><span class="tbx-count"></span><span class="tbx-expnote">Untested</span>`;
    exphead.dataset.tip = "Untested";
    exphead.onclick = () => { tv.expOpen = !expShown(); save(); paint(); };
    const exp = el("div", "tbx-grid tbx-exp");
    const empty = el("div", "tbx-empty");
    scroll.append(main, exphead, exp, empty);
    // (which tile the mouse is over: F stars it)
    scroll.addEventListener("pointerover", (e) => { const t = e.target.closest && e.target.closest(".tile"); hovered = t ? t.dataset.id : null; });
    scroll.addEventListener("pointerleave", () => { hovered = null; });
    root.append(tabs, bar, active, filters, scroll);
    // (the turning model by the mouse, in the list and the small tiles: peek)
    scroll.addEventListener("pointermove", (e) => {
      const t = e.target.closest && e.target.closest(".tile");
      const p = t && peekable() && byId.get(t.dataset.id);
      if (p) { t.dataset.notip = "1"; peek.show(p, t, e.clientX, e.clientY); } else { if (t) delete t.dataset.notip; peek.hide(); }
    });
    scroll.addEventListener("pointerleave", () => peek.hide());
    scroll.addEventListener("pointerdown", () => peek.hide(), true);
    scroll.addEventListener("wheel", () => peek.hide(), { passive: true });
    if (ui && ui.ro) ui.ro.disconnect();
    lays.clear();
    ui = { root, tabs, input, clear, funnel, sort, az, foldBtn, views, active, filters, scroll, main, exphead, exp, empty, tabBtns: new Map() };
    // (only the rows near the view hold tiles: lay() and sweep(), below. A scroll fills the rows coming near before the frame is drawn)
    scroll.addEventListener("scroll", sweep, { passive: true });
    if (typeof ResizeObserver === "function") {
      // (a wider or narrower window, or one just shown, can change how many tiles make a row: the chunks are cut again to whole rows)
      let soon = 0;
      ui.ro = new ResizeObserver(() => {
        clearTimeout(soon);
        soon = setTimeout(() => {
          for (const [box, L] of [...lays]) { const c = colsOf(box); if (c && c !== L.cols) lay(box, L.items); }
          sweep();
        }, 0);
      });
      ui.ro.observe(scroll);
      ui.ro.observe(main);
      ui.ro.observe(exp);
    }
  }

  // ---- tiles: made once per kit, reused ----
  function tileFor(p) {
    let t = tiles.get(p.id);
    if (t) return t;
    t = tileOf(p);
    const star = el("button", "tbx-star");
    star.type = "button";
    star.tabIndex = -1;
    star.innerHTML = svg("fav");
    star.addEventListener("pointerdown", (e) => e.stopPropagation());
    star.onclick = (e) => { e.stopPropagation(); fav(p.id); };
    const hint = el("div", "tbx-hint", p.hint || "");
    t.append(star, hint);
    if (!P.isProven(p)) t.querySelector(".nm").append(el("span", "z-mark"));
    // (a design decision, 2026-11-17: a small red or green tag for child or adult, by when each is first met, and a red skull on a boss's row)
    const tg = P.tagsFor(p, kit), tags = el("span", "tbx-tags");
    if (tg.boss) { const b = el("span", "tbx-boss"); b.dataset.tip = "Boss"; b.setAttribute("aria-label", "Boss"); b.innerHTML = SKULL; tags.append(b); }
    if (tg.age) tags.append(el("span", "tbx-age tbx-" + tg.age, tg.age === "child" ? "Child" : "Adult"));
    if (tags.childElementCount) { t.classList.toggle("boss", !!tg.boss); t.append(tags); }
    t.classList.toggle("fav", P.isFav(p.id));
    star.dataset.tip = P.isFav(p.id) ? "Remove from favourites (F)" : "Add to favourites (F)";
    tiles.set(p.id, t);
    return t;
  }
  function fav(id) {
    const now = P.toggleFav(id);
    const t = tiles.get(id);
    if (t) { t.classList.toggle("fav", now); const s = t.querySelector(".tbx-star"); if (s) s.dataset.tip = now ? "Remove from favourites (F)" : "Add to favourites (F)"; }
    paint();
    return now;
  }

  // ---- painting: the tabs' counts, the chips, the grids (tiles moved, never made again) ----
  const expShown = () => !PROOF_TALK || tv.expOpen || (!!last && !last.main.length && last.exp.length > 0) || (tv.filters.proof || []).includes("experimental");
  let last = null;
  let loadingSince = 0;      // (when "Loading objects…" first showed)
  const SLOW_LOAD_MS = 4000;
  let shownHeads = new Set();      // (the headings the last paint showed: grouped(), Fold all)
  function paint() {
    if (!w || !ui) return;
    const box = w.el;
    for (const k of new Set(Object.values(LOOK))) box.classList.toggle("tbx-" + k, LOOK[tv.view] === k);
    box.classList.toggle("tbx-models", picturesIn(tv.view));
    for (const b of ui.views.children) { const on = b.dataset.view === tv.view; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    if (ui.input.value !== q) ui.input.value = q;
    ui.clear.hidden = !q;
    if (!kit) {
      ui.tabs.replaceChildren(); lay(ui.main, []); lay(ui.exp, []);
      ui.exphead.hidden = true;
      ui.empty.hidden = false;
      // (a first start reads the game's files for the whole list, once: about 15 s to a minute or two on a slow PC. Said after a few seconds,
      // so nobody takes it for stuck: one timer, and the words follow on the paint it asks for)
      if (!err && !loadingSince) { loadingSince = performance.now(); setTimeout(() => { if (!kit && !err) paint(); }, SLOW_LOAD_MS + 50); }
      ui.empty.textContent = err ? "Couldn't load. Reload the page."
        : performance.now() - loadingSince >= SLOW_LOAD_MS ? "Loading objects… The first time, the editor reads the game's files. This can take a minute or two." : "Loading objects…";
      return;
    }
    const r = last = P.query(kit, { tab: tv.tab, q, filters: tv.filters, sort: tv.sort, desc: tv.desc, favFirst: tv.favFirst, people: tv.people, plants: tv.plants, only: ctx && ctx.on ? ctx.ids : null });
    if (r.tab !== tv.tab) tv.tab = r.tab;
    paintTabs(r);
    paintBar();
    paintActive();
    paintPanel();
    shownHeads = new Set();      // (grouped() lists the headings this paint shows; Fold all reads them, paintFold below)
    // (ONE GRID while the "tried in the game" talk is off: the old split put every not-yet-proven piece in a second grid under the first, so a search's
    // results fell into ragged rows and the order asked for was kept twice over. r.main / r.exp still say which is which: shown(), the tests)
    const one = !PROOF_TALK;
    lay(ui.main, grouped(one ? r.all : r.main, r));
    const open = expShown() && !one;
    ui.exphead.hidden = !PROOF_TALK || !r.exp.length;
    ui.exphead.classList.toggle("closed", !open);
    ui.exphead.setAttribute("aria-expanded", String(open));
    ui.exphead.querySelector(".tbx-count").textContent = r.exp.length;
    lay(ui.exp, open ? grouped(r.exp, r) : []);
    paintFold(r);
    ui.exp.hidden = !open;
    ui.empty.hidden = !!(r.main.length || r.exp.length);
    const picked = (tv.tab === "Props" || tv.tab === "props") && P.props.hidden && !q && !P.filterCount(tv.filters);   // (MAKER 35 item 3: the empty Hand-picked props place)
    ui.empty.textContent = picked ? "No props here yet."
      : tv.tab === P.TAB_FAV && !q && !P.filterCount(tv.filters) ? "No favourites yet. Press F."
      : tv.tab === P.TAB_RECENT && !q ? "Nothing placed yet." : "No objects match.";
    // (a search that finds nothing in this tab but finds pieces in All: one click there)
    if (!r.main.length && !r.exp.length && tv.tab !== P.TAB_ALL && r.counts[P.TAB_ALL] && !picked) {
      const n = r.counts[P.TAB_ALL];
      const go = el("button", "tbx-chip tbx-goall", `${n} in All`);
      go.type = "button";
      go.onclick = () => setTab(P.TAB_ALL);
      ui.empty.append(el("br"), go);
    }
    markHeld();
  }
  // the pieces, under headings where the result has them (r.groups: the Enemies tab's enemy groups, or the kinds in All when ordered By kind; r.groupOf
  // says which a piece is under): a heading (an element) spans the row; the pieces become tiles only when lay() shows them
  // FOLDING (a design decision, 2026-11-18): every heading folds; a list starts with all of them folded, and what you open is kept while the editor is open (per tab and
  // grouping). A folded heading's pieces are left out of the list. Alt+click folds or opens them all.
  // WHILE SEARCHING each new search starts with every heading open, so a find is never hidden; its headings still fold, and Fold all works, for that
  // search only (searchShut, cleared when the words change). They used to be dead while words were typed: still looking clickable, the bar's Fold all
  // greyed out (a reported bug, 2026-11-23)
  const opened = new Map();      // `${tab}|${groupBy}` -> the ids open
  const searchShut = new Set();  // the ids folded in this search
  let searchKey = "";            // (the search, tab and grouping searchShut is for)
  let foldOff = false;           // (tests: every heading open)
  const foldKey = (r) => `${tv.tab}|${r.groupBy || ""}`;
  const searchingNow = () => !!q.trim();
  function toggleGroup(r, id, all) {
    if (searchingNow()) {
      const was = searchShut.has(id);
      if (all) { searchShut.clear(); if (!was) for (const x of shownHeads) searchShut.add(x); }
      else if (was) searchShut.delete(id); else searchShut.add(id);
      paint();
      return;
    }
    const key = foldKey(r);
    let s = opened.get(key);
    if (!s) opened.set(key, (s = new Set()));
    const was = s.has(id);
    if (all) { s.clear(); if (!was) for (const g of r.groups || []) s.add(g.id); if (!was) s.add(""); }
    else if (was) s.delete(id); else s.add(id);
    paint();
  }
  // Fold all (the bar's button): any heading open -> all fold; none open -> all open. (It used to open again only the ones that had been open, so with
  // one open it folded and opened that one alone; a reported bug, 2026-11-20. Now it is the Logic list's: all or none.)
  // "Open" counts only the headings in the list now (shownHeads, made by grouped()): a heading opened before and since left out by a filter, a search
  // chip or "only its targets" stayed in the set, so the button said Fold all, folded nothing you could see, and only the second press did anything
  // (a reported bug, 2026-11-23)
  const anyHeadOpen = (r) => {
    if (searchingNow()) { for (const id of shownHeads) if (!searchShut.has(id)) return true; return false; }
    const s = opened.get(foldKey(r));
    if (!s || !s.size) return false;
    for (const id of shownHeads) if (s.has(id)) return true;
    return false;
  };
  function foldAll() {
    if (!last || !last.groups || foldOff) return;
    const shut = anyHeadOpen(last);
    if (searchingNow()) { searchShut.clear(); if (shut) for (const id of shownHeads) searchShut.add(id); }
    else opened.set(foldKey(last), shut ? new Set() : new Set([...last.groups.map((g) => g.id), ""]));
    paint();
  }
  function paintFold(r) {
    const b = ui.foldBtn, can = !!(r && r.groups) && shownHeads.size > 0 && !foldOff;
    const anyOpen = can && anyHeadOpen(r);
    b.disabled = !can;
    b.innerHTML = svg(anyOpen || !can ? "foldall" : "openall");
    b.dataset.tip = !can ? "Fold all (no headings here)" : anyOpen ? "Fold all" : "Open all";
    b.setAttribute("aria-label", b.dataset.tip);
  }
  function grouped(list, r) {
    const groups = r.groups;
    if (!groups) return list.slice();
    const searching = searchingNow(), open = opened.get(foldKey(r)) || new Set();
    if (searching) { const k = `${q.trim()}|${foldKey(r)}`; if (k !== searchKey) { searchKey = k; searchShut.clear(); } }
    const n = new Map();
    for (const p of list) { const id = r.groupOf(p) || ""; n.set(id, (n.get(id) || 0) + 1); }
    const byId = new Map(groups.map((x) => [x.id, x]));
    const out = [];
    let at, shut = false;
    for (const p of list) {
      const id = r.groupOf(p) || "";
      if (id !== at) {
        const g = byId.get(id) || null;
        at = id;
        shut = foldOff ? false : searching ? searchShut.has(id) : !open.has(id);
        const head = el("div", "tbx-group" + (g && g.untested ? " untested" : "") + (shut ? " folded" : ""));
        const chev = el("span", "tbx-chev");
        chev.innerHTML = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M3.5 2l3 3-3 3"/></svg>';
        head.append(chev, el("span", "tbx-gl", g ? g.label : "Others"),
          el("span", "tbx-gn", String(g && typeof g.count === "number" ? g.count : n.get(id) || 0)));      // (a place: how many are under it; a kind: how many here)
        head.dataset.group = id;
        shownHeads.add(id);
        if (r.groupBy === "kind") head.dataset.kind = id;
        head.setAttribute("role", "button");
        head.tabIndex = 0;
        head.setAttribute("aria-expanded", String(!shut));      // (no Open / Fold box: the chevron says it; a design decision, 2026-11-19)
        if (!foldOff) {
          head.onclick = (e) => toggleGroup(r, id, e.altKey);
          head.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleGroup(r, id, e.altKey); } };
        } else head.classList.add("nofold");
        out.push(head);
      }
      if (!shut) out.push(p);
    }
    return out;
  }

  // ---- ONLY THE ROWS NEAR THE VIEW (a reported bug, 2026-11-17: long lists cut the frame rate) ----
  // The Game Scene tab alone is thousands of pieces, and every one was a tile on the page: some 57,000 elements to lay out and a waiting pulse running on
  // each. Now a grid's tiles go in chunks of a few whole rows (.tbx-chunk: it spans the grid and shares its columns); a chunk far from the view is an
  // empty box of its own height, filled when it comes within NEAR of the view and emptied again when it goes. A tile is still made once, the first time
  // its chunk fills, and kept (tiles) for the next time.
  function lay(box, items) {
    const cols = colsOf(box);
    const per = (cols || 12) * (LOOK[tv.view] === "list" ? 24 : 4);   // (whole rows per chunk; until the grid is drawn, a guess cut again when it is)
    const out = [], chunks = [];
    let run = [];
    const close = () => {
      if (!run.length) return;
      const c = { el: el("div", "tbx-chunk"), ps: run, filled: false };
      chunks.push(c);
      out.push(c.el);
      run = [];
    };
    for (const it of items) {
      if (it instanceof Element) { close(); out.push(it); continue; }
      run.push(it);
      if (run.length >= per) close();
    }
    close();
    lays.set(box, { items, cols, chunks });
    // (the list keeps its height and its scroll while it is cut again: a moment short, the scroll would snap back to the top)
    const sc = ui && ui.scroll, keepTop = sc ? sc.scrollTop : 0;
    if (sc) box.style.minHeight = `${box.offsetHeight}px`;
    box.replaceChildren(...out);
    if (!chunks.length || !ui) { if (sc) box.style.minHeight = ""; return; }
    // the first chunk filled now and measured: the others are given its row height until each is seen
    const gap = gapOf(box);
    fill(chunks[0]);
    if (cols) {
      const h0 = chunks[0].el.firstElementChild ? chunks[0].el.firstElementChild.offsetHeight : 0;   // (one tile: a row, however the rows wrap this moment)
      if (h0 > 0) rowH[tv.view] = h0;
    }
    const rh = rowH[tv.view] || ROW_GUESS[tv.view] || 40;
    for (const c of chunks) {
      if (c.filled) continue;
      const rows = Math.ceil(c.ps.length / (cols || 1));
      c.el.style.height = `${rows * rh + (rows - 1) * gap}px`;
    }
    if (sc) { box.style.minHeight = ""; if (Math.abs(sc.scrollTop - keepTop) >= 1) sc.scrollTop = keepTop; }
    if (!sweeping) sweep();   // (those already in or near the view filled now, not a frame later: no empty flash after a search or a new tab)
  }
  // fill the chunks within NEAR of the view, empty the others (all positions read first, then the changes made; again while a fill moved things)
  function sweep() {
    if (!ui) return;
    // (a row grew or shrank by a tile since the chunks were cut: cut again, whole rows, and the tile that was at the top of the view, as the last sweep
    // saw it, put back at the top: the browser kept the place by itself while every tile was on the page)
    let cut = false;
    for (const [box, L] of [...lays]) {
      const c = colsOf(box);
      if (c && L.cols !== c && L.chunks.length) { relay(box, L.items); cut = true; }
    }
    if (cut && atTop && Math.abs(ui.scroll.scrollTop - atTop.at) < 1) {
      const ch = [...lays.values()].flatMap((L) => L.chunks).find((x) => x.ps.some((p) => p.id === atTop.id));
      const t = ch && (fill(ch), tiles.get(atTop.id));
      if (t && t.isConnected) ui.scroll.scrollTop += t.getBoundingClientRect().top - ui.scroll.getBoundingClientRect().top - atTop.dy;
    }
    for (let pass = 0; pass < 12; pass++) {
      const sr = ui.scroll.getBoundingClientRect();
      if (!sr.height) return;                 // (the window shut: nothing is near)
      const lo = sr.top - NEAR, hi = sr.bottom + NEAR, want = [], away = [];
      let first = null;
      for (const L of lays.values()) {
        for (const c of L.chunks) {
          const r = c.el.getBoundingClientRect(), near = r.bottom >= lo && r.top <= hi;
          if (near && !c.filled) want.push(c);
          else if (!near && c.filled && !c.el.contains(document.activeElement)) away.push([c, r.height]);   // (never under the keyboard's focus)
          if (!first && c.filled && r.bottom > sr.top) first = c;
        }
      }
      if (!want.length && !away.length) {
        const t = first && [...first.el.children].find((x) => x.getBoundingClientRect().bottom > sr.top);
        atTop = t ? { id: t.dataset.id, dy: t.getBoundingClientRect().top - sr.top, at: ui.scroll.scrollTop } : null;
        return;
      }
      for (const [c, h] of away) empty(c, h);
      for (const c of want) fill(c);
    }
  }
  // (lay() without its own sweep: the caller sweeps)
  function relay(box, items) { sweeping = true; try { lay(box, items); } finally { sweeping = false; } }
  function fill(c) {
    if (c.filled) return;
    const ts = c.ps.map(tileFor);
    c.el.replaceChildren(...ts);
    c.el.style.height = "";
    c.filled = true;
    // (a tile's model picture is asked for when its rows come near the view, only in a view that draws models, and only as big as its square is on
    // this screen: index.js tile(), t.picture(px); thumbs.js thumbAt makes the small copies)
    if (picturesIn(tv.view) && ts.length) { const px = picturePx(ts); for (const t of ts) if (t.picture) t.picture(px); }
  }
  function empty(c, h) {
    if (h) c.el.style.height = `${h}px`;
    c.el.replaceChildren();
    c.filled = false;
  }
  // the View menu's Card size: a slider and a box, 75% to 150%, kept with the Toolbox's other choices
  function cardRow() {
    const row = el("label", "tbx-cardsize");
    const range = el("input");
    Object.assign(range, { type: "range", min: String(CARD_MIN * 100), max: String(CARD_MAX * 100), step: "5" });
    range.setAttribute("aria-label", "Card size");
    const box = el("input", "tbx-cardnum");
    Object.assign(box, { type: "number", min: String(CARD_MIN * 100), max: String(CARD_MAX * 100), step: "5" });
    box.setAttribute("aria-label", "Card size, percent");
    const paint = () => {
      const v = Math.round(tv.card * 100);
      range.value = String(v);
      range.style.setProperty("--p", (((v - CARD_MIN * 100) / ((CARD_MAX - CARD_MIN) * 100)) * 100).toFixed(1) + "%");
      if (document.activeElement !== box) box.value = String(v);
    };
    const set = (v) => { tv.card = cardK(v / 100); save(); paint(); };
    range.addEventListener("input", () => set(Number(range.value)));
    box.addEventListener("change", () => { set(Number(box.value)); box.value = String(Math.round(tv.card * 100)); });
    box.addEventListener("keydown", (e) => { if (e.key === "Enter") box.blur(); e.stopPropagation(); });
    const nums = el("span", "tbx-cardnums");
    nums.append(box, el("span", null, "%"));
    row.append(el("span", null, "Card size"), range, nums);
    row.dataset.tip = "The size of the card that shows an object under the mouse";
    paint();
    return row;
  }
  // the pixels a tile's picture square takes on this screen, rounded up to a few sizes so each type is shrunk only a few ways
  function picturePx(ts) {
    const p = ts[0].querySelector(".pic"), css = p ? Math.max(p.clientWidth, p.clientHeight) : 0;
    const want = Math.ceil((css || PIC_GUESS[LOOK[tv.view]] || 64) * Math.min(3, Math.max(1, window.devicePixelRatio || 1)));
    return PIC_STEPS.find((s) => s >= want) || PIC_STEPS[PIC_STEPS.length - 1];
  }
  const idsIn = (box) => { const L = lays.get(box); return L ? L.items.filter((x) => !(x instanceof Element)).map((p) => p.id) : []; };
  function paintTabs(r) {
    const list = P.tabsOf(kit);
    const ids = list.map((t) => t.id + ":" + t.label).join("|");   // (a section of yours renamed: the tabs are made again)
    if (ui.tabs.dataset.ids !== ids) {
      ui.tabs.dataset.ids = ids;
      ui.tabBtns.clear();
      ui.tabs.replaceChildren(...list.map((t, i) => {
        const b = el("button", "tbx-tab");
        b.type = "button";
        b.dataset.tab = t.id;
        b.dataset.label = t.label;   // (its full name: the tab shows a short one, SHORT)
        b.setAttribute("role", "tab");
        b.dataset.tip = i < 9 ? `${t.tip} (${i + 1})` : t.tip;
        b.dataset.tipname = ".tbx-tl";      // (the tip only while its name is hidden or cut short, tips.js)
        b.innerHTML = svg(t.mine ? "mykit" : t.id === P.TAB_ALL ? "all" : t.id === P.TAB_FAV ? "fav" : t.id === P.TAB_RECENT ? "recent" : t.id);
        // (yours: right-click to rename or delete it, maker/kitmenu.js)
        if (t.mine) { b.classList.add("mine"); b.oncontextmenu = (e) => { e.preventDefault(); tabMenu(b, t.id); }; }
        b.append(el("span", "tbx-tl", t.short || SHORT[t.label] || t.label), el("span", "tbx-n"));
        if (i < 9) b.append(el("span", "tbx-key", String(i + 1)));
        b.onclick = () => setTab(t.id);
        ui.tabBtns.set(t.id, b);
        return b;
      }));
    }
    for (const [id, b] of ui.tabBtns) {
      const on = id === r.tab;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
      b.querySelector(".tbx-n").textContent = r.counts[id];
      b.classList.toggle("none", !r.counts[id]);
    }
  }
  function paintBar() {
    const n = P.filterCount(tv.filters);
    ui.funnel.classList.toggle("on", panel || n > 0);
    ui.funnel.setAttribute("aria-expanded", String(panel));
    ui.funnel.querySelector(".tbx-fn").textContent = n ? String(n) : "";
    ui.sort.querySelector(".tbx-sv").textContent = (P.SORTS.find(([k]) => k === tv.sort) || [])[1] + (tv.favFirst ? " · ★ first" : "");
    ui.az.textContent = tv.desc ? "Z–A" : "A–Z";
    ui.az.classList.toggle("on", !!tv.desc);
    ui.az.setAttribute("aria-pressed", String(!!tv.desc));
    ui.az.dataset.notip = "1";
  }
  function chip(label, onX, tip, cls = "") {
    const b = el("button", "tbx-chip on" + (cls ? " " + cls : ""));
    b.type = "button";
    b.innerHTML = `<span></span>${svg("x")}`;
    b.firstChild.textContent = label;
    b.dataset.tip = tip || `Remove`;
    b.onclick = onX;
    return b;
  }
  function paintActive() {
    const out = [];
    if (ctx) {
      const b = el("button", "tbx-chip tbx-ctx" + (ctx.on ? " on" : ""));
      b.type = "button";
      b.innerHTML = svg("link");
      b.append(el("span", null, `${ctx.on ? "Showing" : "Show"} ${ctx.words}`));
      if (ctx.on) b.insertAdjacentHTML("beforeend", svg("x"));
      b.dataset.tip = ctx.on ? "Show all objects" : `${ctx.ids.size} matching objects`;
      b.onclick = () => setContext(!ctx.on);
      out.push(b);
    }
    for (const g of P.FILTERS) for (const v of tv.filters[g.key] || []) {
      const [, label] = g.values.find(([k]) => k === v) || [v, v];
      out.push(chip(g.key === "needs" ? `Needs: ${label.toLowerCase()}` : label, () => { toggleFilter(g.key, v); }));
    }
    if (P.filterCount(tv.filters) > 1) {
      const c = el("button", "tbx-clearall", "Clear all");
      c.type = "button";
      c.onclick = () => { tv.filters = P.emptyFilters(); save(); paint(); };
      out.push(c);
    }
    ui.active.replaceChildren(...out);
    ui.active.hidden = !out.length;
  }
  function paintPanel() {
    ui.filters.hidden = !panel;
    if (!panel) return;
    const has = P.kitHas(kit);
    ui.filters.replaceChildren(...P.FILTERS.map((g) => {
      const row = el("div", "tbx-frow");
      row.append(el("span", "tbx-flabel", g.label));
      for (const [v, label, tip] of g.values) {
        const on = (tv.filters[g.key] || []).includes(v);
        const b = el("button", "tbx-chip" + (on ? " on" : ""), label);
        b.type = "button";
        b.dataset.f = `${g.key}-${v}`;
        b.setAttribute("aria-pressed", String(on));
        // (a filter the kit has no data for yet says so: it keeps every piece until the server's kit adds it)
        b.dataset.tip = g.key === "age" && !has.ages ? `The ages are not known yet`
          : g.key === "moves" && !has.moves ? `Worked out from each object's settings` : tip || label;
        b.onclick = () => toggleFilter(g.key, v);
        row.append(b);
      }
      return row;
    }));
  }
  function toggleFilter(key, v) {
    const list = tv.filters[key] || [];
    tv.filters[key] = list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
    save();
    paint();
  }
  function markHeld() {
    const h = maker.held;
    for (const t of tiles.values()) t.classList.toggle("held", !!h && t.dataset.id === h.id);
  }

  // ---- what the rest calls ----
  function setTab(id) {
    tv.tab = id;
    save();
    paint();
    if (ui) ui.scroll.scrollTop = 0;
  }
  function setSearch(s) { q = String(s || ""); paint(); if (ui) ui.scroll.scrollTop = 0; }
  function setView(k) {
    if (!VIEWS.some(([x]) => x === k)) return;
    peek.hide();
    tv.view = k;
    save();
    paint();
    if (w && w.isOpen) w.place();   // (a bigger tile can raise the minimum size)
  }
  function setContext(onOff) {
    if (!ctx) return;
    if (onOff && !ctx.on) { ctx.on = true; ctx.back = tv.tab; tv.tab = P.TAB_ALL; }
    else if (!onOff && ctx.on) { ctx.on = false; if (ctx.back) tv.tab = ctx.back; }
    paint();
  }
  // the selected piece in the world: what goes with it (pieces that can set it off, or what it can set off)
  function related(hash) {
    const ch = editor.changes, be = ch && ch.triggerCard && ch.triggerCard.backend, a = editor.objects && editor.objects.get(hash);
    if (!be || !a || !kit) return null;
    const ty = (x) => String((x && x.type) || "").replace(/_MkS$/, "");
    const typesOf = (p) => [p.type, ...((maker.skinOption(p) || {}).values || []).map((v) => v && v.type).filter(Boolean)];
    const pieces = kit.pieces.filter((p) => P.inMaker(p, kit));
    const ids = new Set();
    const then = be.thenOf(a);
    if (then) {
      const combos = be.options(a);
      for (const p of pieces) if (typesOf(p).some((t) => { const ks = be.kindsOf({ type: t }); return combos.some((c) => ks.includes(c.when) && (!be.pairsOf(c) || be.pairsOf(c)[t] === ty(a))); })) ids.add(p.id);
      const W = { gate_open: "its triggers", chest_appear: "its triggers", platform_start: "its triggers",
        door_unlock: "its triggers", enemy_appear: "its triggers" };
      if (ids.size) return { hash, ids, words: W[then] || "its triggers", on: false };
    }
    const kinds = be.kindsOf(a);
    if (!kinds.length) return null;
    const combos = (be.data.combos || []).filter((c) => c.buildable && kinds.includes(c.when));
    for (const p of pieces) if (typesOf(p).some((t) => { const th = be.thenOf({ type: t }); return combos.some((c) => c.then === th && (!be.pairsOf(c) || be.pairsOf(c)[ty(a)] === t)); })) ids.add(p.id);
    const K = { switch: "this switch", torch: "this torch", enemies: "defeating this enemy", chest: "opening this chest", near: "this Trigger Box" };
    return ids.size ? { hash, ids, words: `its targets`, on: false } : null;
  }
  const offSel = on("selection:changed", (e) => {
    const hs = (e && e.hashes) || [];
    const was = ctx;
    const next = hs.length === 1 ? related(hs[0]) : null;
    if (next && was && was.on) { next.on = true; next.back = was.back; }
    if (!next && was && was.on && was.back) tv.tab = was.back;
    ctx = next;
    if (w && w.isOpen && (was || next)) paint();
  });
  on("maker:held", () => markHeld());
  // (a piece sent to another section, a section of yours made, renamed or deleted, an Undo: maker/kits.js)
  K.onChange(() => { if (w && w.isOpen) paint(); });
  setKitSource(() => kit);

  const tb = {
    get win() { return w; }, get el() { return w ? w.el : null; }, get isOpen() { return !!w && w.isOpen; },
    get state() { return { ...tv, filters: JSON.parse(JSON.stringify(tv.filters)), q, panel, hovered, context: ctx ? { words: ctx.words, on: ctx.on, n: ctx.ids.size } : null }; },
    get last() { return last; }, get ui() { return ui; },
    // the kit arrived (or failed): tiles are made afresh
    setKit(k, e = null) { if (k !== kit) tiles.clear(); kit = k; err = e; byId = new Map(((k && k.pieces) || []).map((p) => [p.id, p])); if (w) paint(); },
    // repaint; rebuild: make every tile again (a skin chosen, pictures' coverage known)
    refresh({ rebuild = false } = {}) { if (rebuild) tiles.clear(); paint(); },
    open() { win(); if (!tv.open) { tv.open = true; save(); } w.away(false).open(); paint(); onOpen(true); return tb; },
    close() { if (w) w.close(); return tb; },
    toggle() { return tb.isOpen ? tb.close() : tb.open(); },
    // remembered open (the first time: open, it is the only way to the pieces)
    get wantsOpen() { return tv.open; },
    away(onOff) { if (w && w.isOpen) w.away(onOff); return tb; },
    get isAway() { return !!w && w.awayOn; },
    setTab, setSearch, setView, setContext, fav, markHeld,
    setDesc(onOff) { tv.desc = !!onOff; save(); paint(); },
    get peek() { return peek; },
    setSort(k, favFirst = tv.favFirst) { if (P.SORTS.some(([x]) => x === k)) tv.sort = k; tv.favFirst = !!favFirst; save(); paint(); },
    setFilter(key, v, onOff = true) { const l = tv.filters[key] || []; if (l.includes(v) !== onOff) toggleFilter(key, v); },
    clearFilters() { tv.filters = P.emptyFilters(); save(); paint(); },
    showFilters(onOff = !panel) { panel = !!onOff; paint(); },
    setExpOpen(onOff) { tv.expOpen = !!onOff; save(); paint(); },
    // keys 1–9: the n-th tab (false: none)
    tabKey(n) { if (!kit || !tb.isOpen) return false; const list = P.tabsOf(kit); if (n < 1 || n > list.length) return false; setTab(list[n - 1].id); return true; },
    // a key pressed anywhere (index.js's capture listener): F over a tile stars it; typing while the window has focus
    // and the mouse is over it goes into the search. true: used.
    key(e) {
      if (!tb.isOpen || tb.isAway || e.ctrlKey || e.metaKey || e.altKey) return false;
      if (e.target === ui.input) return false;
      if (e.code === "KeyF" && hovered && !e.repeat) { fav(hovered); return true; }
      const inside = w.el.contains(document.activeElement);
      if (inside && pointerIn && e.key.length === 1 && !/^Digit/.test(e.code)) { ui.input.focus({ preventScroll: true }); return "typed"; }
      return false;
    },
    // (tests) the pieces' ids in the grid, in order: [main, experimental]
    // (from the result, not the page: while the "tried in the game" talk is off both are in one grid, in the order asked for)
    shown() {
      if (!ui || !last) return [[], []];
      if (PROOF_TALK) return [idsIn(ui.main), idsIn(ui.exp)];
      return [last.main.map((p) => p.id), expShown() ? last.exp.map((p) => p.id) : []];
    },
    // the tiles listed, in order (those far from the view are not on the page until scrolled to: lay())
    tilesShown() { return ui ? [...idsIn(ui.main), ...idsIn(ui.exp)] : []; },
    // (tests) the tiles on the page now
    tilesOnPage() { return ui ? [...ui.scroll.querySelectorAll(".tile")].map((t) => t.dataset.id) : []; },
    // (tests) the group headings in the grid, in order
    groups() { return ui ? [...ui.main.querySelectorAll(".tbx-group"), ...ui.exp.querySelectorAll(".tbx-group")].map((x) => { const l = x.querySelector(".tbx-gl"); return l ? l.textContent : ""; }) : []; },
    // (tests) every heading open (true) or folding as the user has it (false); and one heading opened or folded
    set foldOff(v) { foldOff = !!v; paint(); }, get foldOff() { return foldOff; },
    openGroup(id, on = true) { if (!last || !last.groups) return; const s = opened.get(foldKey(last)) || new Set(); if (on) s.add(id); else s.delete(id); opened.set(foldKey(last), s); paint(); },
    get hovered() { return hovered; }, set hovered(id) { hovered = id; },
    minSize,
    dispose() { offSel && offSel(); peek.dispose(); if (ui && ui.ro) ui.ro.disconnect(); lays.clear(); if (w) w.dispose(); w = null; ui = null; tiles.clear(); },
  };
  return tb;
}

// THE MODEL WINDOW BY THE MOUSE (a design decision, 2026-11-17):
// over a row a moment, a small card beside the pointer turns the piece's real model (maker.spinner, thumbs.js), with its name and where it is first met.
// Until the model is in, its picture; with no model, the card shows the name only. It follows the mouse, stays inside the window's edges, and goes on
// leaving the list, a press, a scroll or another view.
// THE CARD'S WORDS (a design decision, 2026-11-17): from the kit's `areas` (each place the game puts the piece, with how many there).
// → { name, internal (the game's own name for it), count (how many the game places, all places together), where (one short sentence) }
export function peekFacts(p, type = null) {
  const areas = (Array.isArray(p.areas) ? p.areas : []).filter((a) => a && a.name);
  const count = areas.reduce((n, a) => n + (Number(a.count) || 0), 0);
  const byPlace = new Map();
  for (const a of areas) byPlace.set(a.name, (byPlace.get(a.name) || 0) + (Number(a.count) || 0));
  const names = [...byPlace].sort((a, b) => b[1] - a[1]).map(([n]) => n);      // (where most of them are first)
  let where;
  if (!names.length) where = p.area ? `Found in ${p.area}.` : "Not placed anywhere in the game.";
  else if (names.length === 1) where = `Found in ${names[0]}.`;
  else if (names.length === 2) where = `Found in ${names[0]} and ${names[1]}.`;
  else { const more = names.length - 2; where = `Found in ${names[0]}, ${names[1]} and ${more} more place${more === 1 ? "" : "s"}.`; }
  return { name: p.name, internal: type || p.type || "", count, where };
}
const countWords = (n) => (n === 1 ? "1 in the game" : `${n.toLocaleString()} in the game`);

// THE CARD'S SIZE (a design decision, 2026-11-17): 75% to 150%, the View menu's Card size
const CARD_MIN = 0.75, CARD_MAX = 1.5;
function cardK(v) { const n = Number(v); return Number.isFinite(n) && n > 0 ? Math.min(CARD_MAX, Math.max(CARD_MIN, n)) : 1; }

const CARD_MARKS = new Set(["solid", "dark", "group", "quirk"]);      // (the marks the hover card says in words)
export function makePeek(scale = () => 1) {      // (the Models page's list has the same card: edit/models.js)
  let card = null, cv = null, pic = null, nm = null, sub = null, intl = null, num = null, marks = null, cur = null, raf = 0, timer = 0, spin = null, t0 = 0, mx = 0, my = 0;
  const build = () => {
    card = el("div", "tbx-peek");
    card.setAttribute("aria-hidden", "true");
    const stage = el("div", "tbx-peek-stage");
    cv = el("canvas");
    cv.width = cv.height = 256;
    pic = el("img");
    pic.alt = "";
    stage.append(pic, cv);
    nm = el("div", "tbx-peek-name");
    intl = el("div", "tbx-peek-int");
    num = el("div", "tbx-peek-n");
    sub = el("div", "tbx-peek-sub");
    marks = el("div", "tbx-peek-marks");
    card.append(stage, nm, intl, num, sub, marks);
    document.body.append(card);
  };
  const place = () => {
    if (!card) return;
    const r = card.getBoundingClientRect(), gap = 18;
    let x = mx + gap, y = my - r.height / 2;
    if (x + r.width > innerWidth - 8) x = mx - gap - r.width;
    y = Math.max(8, Math.min(innerHeight - r.height - 8, y));
    card.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
  };
  const loop = (now) => {
    raf = 0;
    if (!cur || !spin) return;
    spin.draw(cv, ((now - t0) / 1000) * 1.1 - 0.5);      // (about a turn every six seconds)
    // (the model turns: the stand-in picture under it is let go, not just hidden, so it is not kept drawn)
    if (cv.hidden) { cv.hidden = false; pic.hidden = true; pic.removeAttribute("src"); pic.classList.remove("stand"); }
    raf = requestAnimationFrame(loop);
  };
  function show(p, tile, x, y) {
    mx = x; my = y;
    if (cur === p.id) { place(); return; }
    hide();
    cur = p.id;
    // (a short wait, so running the mouse down the list does not flash a card per row)
    timer = setTimeout(() => {
      if (cur !== p.id) return;
      if (!card) build();
      const ty = maker.typeOf(p) || p.type;
      const f = peekFacts(p, ty);
      nm.textContent = f.name;
      intl.textContent = f.internal;
      intl.hidden = !f.internal;
      num.textContent = f.count ? countWords(f.count) : "";
      num.hidden = !f.count;
      sub.textContent = f.where;
      sub.hidden = !f.where;
      // (what its badges mean, a short line each in the badge's colour: a design decision, 2026-11-18: the card says in a line what the collision
      // badge means, for one that may not be solid; the moon and the group say theirs too)
      const said = marksOf(p).filter((m) => CARD_MARKS.has(m.cls) && m.note);
      marks.replaceChildren(...said.map((m) => { const d = el("div", "pm " + m.cls); d.textContent = m.note; return d; }));
      marks.hidden = !said.length;
      const img = tile.querySelector(".pic img");
      // (until the model turns, the tile's own small picture, blurred: it is only a stand-in, and small)
      if (img) { pic.src = img.src; pic.classList.add("stand"); } else pic.removeAttribute("src");
      pic.hidden = !img; cv.hidden = true;
      card.style.setProperty("--pk", String(scale()));
      card.classList.add("on");
      place();
      maker.spinner(ty).then((s) => {
        if (cur !== p.id || !s) return;
        spin = s; t0 = performance.now();
        if (!raf) raf = requestAnimationFrame(loop);
      });
    }, 140);
  }
  function hide() {
    clearTimeout(timer);
    if (raf) cancelAnimationFrame(raf);
    raf = 0; cur = null; spin = null;
    if (card) { card.classList.remove("on"); if (pic) pic.removeAttribute("src"); }
  }
  return { show, hide, get shown() { return !!card && card.classList.contains("on") ? cur : null; }, get el() { return card; },
    dispose() { hide(); if (card) card.remove(); card = null; } };
}

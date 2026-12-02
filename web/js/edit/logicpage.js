// THE LOGIC PAGE (a design decision, 2026-11-28: logic on a whole page of its own again, cleaner, better organised and easy to follow, every edge
// case considered; plan: tasks/LOGIC_MENU_PLAN.md). Logic is a page of its own again, over the 3D view as
// NPC Dialogue, Brain, Models and Object Studio are (the node graph was, 2026-11-15 to 2026-11-25; then the rules were a panel beside the view, story.js).
//
//   [Logic] Logic  12 rules · 2 problems   [+ New rule]                                   (?) [×]
//   ┌ Find…               ┐ ‹ All rules   Gate puzzle                          [See in 3D]
//   [All 12][Problems 2][Drafts 1]        ! Missing object                    [Fix]
//   Group  Room | Trigger | None          ┌ the rule, as story.js draws it, opened ┐
//   ▾ Entry Hall               4
//     [icon] Gate puzzle    !
//            → Gate opens  +2
//
// LEFT, THE INDEX: every rule at the top (a When and all it sets off, its chain under it counted) on one line: its When's icon in its kind's colour, its
// name or its When in words, what it sets off first, how many more, a mark when it has a problem. Filters: All, Problems (what the build can't make: a
// missing object, two groups), Drafts (a When with nothing yet), the objects selected in 3D; Find (its name, its When, its steps); grouped by Room (your
// rooms, roompick.js: the room of its first object; Anywhere for the Whens with no object), by Trigger (the When kinds, WHEN_KINDS) or None (as made).
// RIGHT, THE DETAIL: story.js's list, mounted here (story.host): the rules the index shows, or the one picked, opened, its problems above it with Fix.
// THE 3D VIEW: the page covers it (and the view is not drawn under it, main.js COVERS). See in 3D selects the rule's objects and steps the page aside, a
// bar on the view to come Back; a name's click, Pick in 3D and placing a new object for a Then step it aside the same way. The objects selected in 3D are
// the Selected filter. Since 2026-12-02 a rule is kept in the mod, the editor's only (logicrules.js: its id, its place, its name; the build reads the wires alone),
// so it never moves, merges or splits by itself; a follow-on (a rule that starts from what another's step makes) sits right under that rule, indented once.
// The list draws only the lines in view (fixed heights: ROW_H, KID_H, HEAD_H). Every edit is story.js's own.
//   installLogicPage(editor, changes, story) → {open, close, toggle, isOpen, shown, el, select(key), selected, filter(k), group(g), query(q), index(), dispose}
import { h } from "./dom.js";
import { wiEl, WHEN_KINDS } from "./wireicons.js";
import { tabIcon } from "../tabs.js";
import { closeMenu } from "../ui.js";
import { helpMark } from "../tips.js";
import { roomColor } from "./roomdoors.js";

export const IDX_PAGE = 200;      // (kept for callers: the list draws the rows in view, not pages)
export const ROW_H = 50, KID_H = 46, HEAD_H = 36, OVER = 10;      // (the list's fixed line heights, edit.css .lgp-row / .lgp-row.kid / .lgp-gh; lines drawn past the view each side)
const GROUPS = [["room", "Room", "By your rooms: the room its first object stands in"], ["kind", "Trigger", "By what sets it off"], ["none", "None", "As they were made"]];
const FILTERS = [["all", "All", "Every rule"], ["problems", "Problems", "Rules the build can't make as they are"], ["drafts", "Drafts", "Rules with nothing happening yet"]];
const OTHER = ["Other", "#8a93a6"];
const readJ = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k) || "null"); return v === null ? d : v; } catch (e) { return d; } };
const writeJ = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* (private window: this visit only) */ } };
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const sameKids = (el, els) => { const k = el.childNodes; if (k.length !== els.length) return false; for (let i = 0; i < els.length; i++) if (k[i] !== els[i]) return false; return true; };
const OTHER_PAGES = ["dgs-open", "brn-open", "mdl-open", "std-open"];

// THE INDEX, pure but for the names (tests call it): roots [{st, d (story.describe)}] → {rows (in the order shown), groups [{id, label, color, icon, n,
// rows}], counts {all, problems, drafts}, keys (the rows' rule keys)}; `room(x)`: the room an object stands in (a number, null for Outside), `rooms`:
// [{n, name}] in order
export function groupRules(items, { group = "kind", filter = "all", query = "", picked = null, room = () => null, rooms = [] } = {}) {
  const counts = { all: items.length, problems: 0, drafts: 0 };
  for (const it of items) { if (it.d.problems.length) counts.problems++; if (it.d.draft) counts.drafts++; }
  const q = String(query || "").trim().toLowerCase();
  const shown = items.filter((it) => (filter === "problems" ? it.d.problems.length > 0 : filter === "drafts" ? it.d.draft : true)
    && (!q || it.d.text.includes(q) || it.d.title.toLowerCase().includes(q))
    && (!picked || [...picked].some((x) => it.d.objects.has(x))));
  const groups = new Map();
  const into = (id, label, color, icon, it, at) => { let g = groups.get(id); if (!g) groups.set(id, (g = { id, label, color, icon, at, rows: [] })); g.rows.push(it); groupOf.set(it.d.key, g); };
  // FOLLOW-ONS (decision 3): a rule that follows another shown just above it in the list sits under it, indented once (deeper ones no further), in its group
  const shownKeys = new Map(shown.map((it, i) => [it.d.key, i])), kidOf = new Map();
  let block = null;
  for (const it of shown) {
    const p = it.d.follows;
    if (p && block && block.has(p) && shownKeys.has(p)) { kidOf.set(it.d.key, block.root); block.add(it.d.key); }
    else { block = new Set([it.d.key]); block.root = it; }
  }
  const groupOf = new Map();
  for (const it of shown) {
    const root = kidOf.get(it.d.key);
    if (root && groupOf.has(root.d.key)) { const g = groupOf.get(root.d.key); g.rows.push(it); groupOf.set(it.d.key, g); it.kid = true; continue; }
    it.kid = false;
    if (group === "none") { into("all", "", null, null, it, 0); continue; }
    if (group === "room") {
      const x = firstObject(it.st);
      if (x === null) { into("room:any", "Anywhere", null, "load", it, 1e6 + 1); continue; }
      const n = room(x);
      const r = Number.isInteger(n) ? rooms.find((y) => y.n === n) : null;
      if (r) into(`room:${n}`, r.name || `Room ${n}`, roomColor(n), null, it, rooms.indexOf(r));
      else into("room:out", "Outside", roomColor(null), null, it, 1e6);
      continue;
    }
    const k = it.d.kind, wk = WHEN_KINDS[k] || OTHER, order = Object.keys(WHEN_KINDS).indexOf(k);
    into(`kind:${wk[0]}`, wk[0], wk[1], WHEN_KINDS[k] ? k : "plus", it, order < 0 ? 1e6 : order);
  }
  const gs = [...groups.values()].sort((a, b) => a.at - b.at);
  for (const g of gs) g.n = g.rows.length;
  return { groups: gs, counts, keys: shown.map((it) => it.d.key), n: shown.length };
}
// (where a rule stands: its first Trigger's object, else the first object it changes; none: a When with no object and no object changed)
export function firstObject(st) {
  for (const t of st.when.terms) if (t.on.length) return String(t.on[0]);
  for (const r of st.rows) if (r.targets && r.targets.length) return String(r.targets[0]);
  return null;
}

export function installLogicPage(editor, changes, story) {
  const offs = [];
  const obj = (x) => editor.objects.get(x);
  const ro = () => !!changes.readOnly;
  const viewEl = () => document.getElementById("view") || document.body;
  let stage = null, barEl = null, countEl = null, newBtn = null, roEl = null, idxEl = null, findEl = null, chipsEl = null, groupEl = null, listEl = null;
  let detEl = null, headEl = null, probsEl = null, bodyEl = null, backBar = null;
  let isOpenP = false;
  const asides = new Set();      // (why the page stands aside: "peek" (See in 3D, a name clicked), "pick", "place")
  let sel = null, filt = "all", query = "", grp = readJ("zm.logic.group", null), shownN = IDX_PAGE, lastPicked = "", followNext = false;
  // THE LIST'S TWO LENSES (decision 4, the study's section 3): Rules, or Objects (every object in a rule, its part; with Find, every one that could). Find reads the
  // one shown. A name's click anywhere opens its sheet and the list turns to Objects, that object lit; the sheet closed, Rules again (unless Objects was picked here)
  let mode = readJ("zm.logic.mode", "rules") === "objects" ? "objects" : "rules", autoObj = false, modeEl = null;
  const qR = () => (mode === "rules" ? query : "");
  const folds = new Set(readJ("zm.logic.folds", []));
  const rowCache = new Map(), headCache = new Map(), objCache = new Map();
  let I = null, moreBtn = null, emptyEl = null;

  // ---- the index's data: each rule at the top described once per model (story.describe keeps it per story), grouped per paint
  let roomMemo = { m: null, map: null };
  function roomMap(m) {
    if (roomMemo.m === m) return roomMemo.map;
    const map = new Map();
    try { for (const r of changes.rooms ? changes.rooms() : []) for (const x of changes.roomObjects(r.n)) map.set(String(x), r.n); } catch (e) { /* (no map open) */ }
    roomMemo = { m, map };
    return map;
  }
  const hasRooms = () => { try { return !!(changes.rooms && changes.rooms().length); } catch (e) { return false; } };
  const groupNow = () => (grp === "room" && !hasRooms() ? "kind" : grp || (hasRooms() ? "room" : "kind"));
  function pickedSet() {
    const s = story.selected;
    if (!s || !s.length) return null;
    const out = new Set();
    for (const x of s) { out.add(String(x)); const o = obj(x); if (o && o.camera && o.camera.for) out.add(String(o.camera.for)); }      // (a wire's Camera stands for what it films)
    return out;
  }
  function index(m = story.model()) {
    const picked = pickedSet(), pk = picked ? [...picked].join(",") : "", g = groupNow(), q = qR();
    if (I && I.m === m && I.ro === ro() && I.filt === filt && I.query === q && I.pk === pk && I.g === g) return I;
    const items = m.roots.map((st) => ({ st, d: story.describe(st) }));
    const rooms = g === "room" ? (changes.rooms ? changes.rooms() : []) : [];
    const map = g === "room" ? roomMap(m) : null;
    const out = groupRules(items, { group: g, filter: filt, query: q, picked, rooms, room: (x) => (map && map.has(x) ? map.get(x) : null) });
    const byKey = new Map(items.map((it) => [it.d.key, it]));
    I = { m, ro: ro(), filt, query: q, pk, g, items, byKey, ...out };
    return I;
  }
  // (the rules the detail shows: the one picked; else the filter's, or every one (null) when nothing filters)
  const onlyOf = (ix) => (sel ? [sel] : filt === "all" && !qR() ? null : ix.keys);
  const topOf = (m, key) => { let s = m.byKey.get(key); for (let n = 0; s && s.parent && n < 64; n++) s = s.parent.story; return s || null; };

  // ---- story.js's host: what it calls (story.host below)
  const host = {
    mount(root) { make(); bodyEl.replaceChildren(root); },
    isOpen: () => isOpenP,
    shown: () => isOpenP && !asides.size,
    open: () => showPage(),
    close: () => hidePage(),
    toggle() { if (isOpenP && asides.size) back(); else if (isOpenP) story.close(); else story.open(); },
    aside(why, on) { if (on) asides.add(why); else asides.delete(why); paintShown(); },
    peek() { if (isOpenP) { asides.add("peek"); paintShown(); } },
    // (a link on a card to another rule, a follow-on or the rule it follows: that rule picked)
    pick(key) { filt = "all"; query = ""; if (findEl) findEl.value = ""; select(key); },
    // (the object's sheet opened or closed: no rule picked meanwhile; the list beside it on Objects, that object lit (the study's section 3); closed, Rules again)
    sheet(x) {
      if (x) { sel = null; if (mode !== "objects") { setMode("objects", false); autoObj = true; } }
      else if (autoObj) { autoObj = false; setMode("rules", false); }
      if (headEl) headEl.dataset.sig = "";
    },
    // (the card's See in 3D: its objects selected, only its lines drawn, the page aside)
    see(key) { const it = index().byKey.get(key); if (it) seeIn3D(it.d); },
    // (before story.js paints: a rule made or changed here is followed, the picked one kept if it is still a rule, and the detail told what to show)
    before(m, fk) {
      const was = sel;
      if (!fk && !story.building) followNext = false;      // (New rule closed with nothing picked)
      if (fk) {
        const top = topOf(m, fk);
        if (top && (sel || top.draft || followNext)) {      // (a new rule, or New rule's When that is a rule already: that rule picked)
          followNext = false;
          sel = top.key;
          const ix = index(m);
          if (!ix.byKey.has(sel) || !ix.keys.includes(sel)) { filt = "all"; query = ""; if (findEl) findEl.value = ""; }
        }
      }
      if (sel) { const top = topOf(m, sel); sel = top ? top.key : null; }
      const pk = (story.selected || []).join(",");
      if (pk !== lastPicked) { lastPicked = pk; if (pk) sel = null; }      // (objects picked in 3D: their rules, not the one picked before)
      const ix = index(m);
      story.only(onlyOf(ix));
      if (sel && sel !== was) story.openRule(sel);      // (a rule picked or followed opens; folded by hand, it stays so)
    },
    painted(m) { if (isOpenP) paintPage(m); },
  };

  function make() {
    if (stage) return;
    const pic = tabIcon("graphbtn", "wi");
    countEl = h("span.lg-count", { "data-k": "logic-count" });
    newBtn = h("button.z-btn.tabc-logic.lgp-new", { type: "button", "data-k": "logic-new", title: "New rule: pick what sets it off, then what happens" }, wiEl("plus"), "New rule");
    newBtn.onclick = () => newRule();
    roEl = h("span.lgp-ro", { hidden: true, "data-k": "logic-ro" }, "Read only");
    const help = helpMark("A rule is When something happens, then what follows, in order. Pick a rule on the left to change it; New rule makes one. See in 3D shows its objects; Back brings you here.");
    const shut = h("button.z-ibtn.lgp-x", { type: "button", title: "Close (Esc)", "aria-label": "Close Logic", "data-k": "logic-close", onclick: () => story.close() }, wiEl("x"));
    barEl = h("div.lg-bar.lgp-bar", h("span.lg-title", pic, "Logic"), countEl, newBtn, h("span.lg-grow"), roEl, help, shut);
    modeEl = h("div.lg-seg.teal.wide.lgp-mode", { role: "group", "aria-label": "List" },
      ...[["rules", "Rules", "Every rule, one line each"], ["objects", "Objects", "Every object in a rule and its part; drag one onto a card's When or Then"]].map(([k, label, tip]) =>
        h("button", { type: "button", "data-k": `logic-mode-${k}`, "data-m": k, title: tip, "aria-pressed": String(mode === k), onclick: () => { autoObj = false; if (k === "rules" && story.sheet) story.closeSheet(); setMode(k); } }, label)));
    findEl = h("input.z-input.lgp-find", { type: "search", placeholder: mode === "objects" ? "Find objects" : "Find rules", "aria-label": "Find", "data-k": "logic-find", spellcheck: "false", maxlength: "80" });
    let qt = 0;
    findEl.addEventListener("input", () => { clearTimeout(qt); qt = setTimeout(() => setQuery(findEl.value), 120); });
    findEl.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { e.preventDefault(); moveSel(1); } else if (e.key === "Enter") { e.preventDefault(); if (!sel) moveSel(1); } });
    chipsEl = h("div.lgp-chips", { role: "group", "aria-label": "Show" });
    groupEl = h("div.lgp-group", { role: "group", "aria-label": "Group" });
    listEl = h("div.lgp-list", { role: "listbox", "aria-label": "Rules", "data-k": "logic-index", tabindex: "-1" });
    idxEl = h("aside.lgp-idx", { "aria-label": "Rules and objects" }, h("div.lgp-tools", modeEl, findEl, chipsEl, groupEl), listEl);
    headEl = h("div.lgp-head", { "data-k": "logic-head" });
    probsEl = h("div.lgp-probs", { hidden: true, "data-k": "logic-problems", role: "status" });
    bodyEl = h("div.lgp-body");
    detEl = h("section.lgp-det", { "aria-label": "Rule" }, headEl, probsEl, bodyEl);
    stage = h("section.lgp", { hidden: true, "aria-label": "Logic", "data-k": "logic-page", tabindex: "-1" }, barEl, h("div.lgp-main", idxEl, detEl));
    viewEl().append(stage);
    listEl.addEventListener("click", (e) => {
      const o = e.target.closest ? e.target.closest(".lgp-orow") : null;
      if (o) { pickObject(o.dataset.h); return; }
      const r = e.target.closest ? e.target.closest(".lgp-row") : null;
      if (r) { select(r.dataset.key); return; }
      const g = e.target.closest ? e.target.closest(".lgp-gh") : null;
      if (g) foldGroup(g.dataset.g);
    });
    // (an object's line dragged: onto a card's When or Then, story.js dropOn; its line hovered outlines it in 3D)
    listEl.addEventListener("dragstart", (e) => {
      const o = e.target.closest ? e.target.closest(".lgp-orow") : null;
      if (!o || ro() || !e.dataTransfer) { if (o) e.preventDefault(); return; }
      e.dataTransfer.setData(story.DRAG, o.dataset.h);
      e.dataTransfer.setData("text/plain", story.nameOf(o.dataset.h));
      e.dataTransfer.effectAllowed = "copy";
      stage.classList.add("dragging");
    });
    listEl.addEventListener("dragend", () => stage.classList.remove("dragging"));
    listEl.addEventListener("pointerover", (e) => { const o = e.target.closest ? e.target.closest(".lgp-orow") : null; story.hover(o ? o.dataset.h : null); });
    listEl.addEventListener("pointerleave", () => story.hover(null));
    listEl.addEventListener("keydown", onListKey);
    // (a scroll draws the lines now in view once a frame; a page in a hidden pane gets no frames, so a timer stands in)
    const runScroll = () => { if (!scrollQ) return; cancelAnimationFrame(scrollQ.f); clearTimeout(scrollQ.t); scrollQ = 0; if (I) paintIndex(I); };
    listEl.addEventListener("scroll", () => { topY = listEl.scrollTop; if (scrollQ) return; scrollQ = { f: requestAnimationFrame(runScroll), t: setTimeout(runScroll, 120) }; }, { passive: true });
    if (typeof ResizeObserver === "function") { const ro2 = new ResizeObserver((es) => { const e = es[es.length - 1]; const hh = Math.round(e.contentRect.height); if (hh && hh !== viewH) { viewH = hh; if (I) paintIndex(I); } }); ro2.observe(listEl); offs.push(() => ro2.disconnect()); }
    stage.addEventListener("keydown", onStageKey);
  }
  function paintShown() {
    if (!stage) return;
    const vis = isOpenP && !asides.size;
    if (stage.hidden === vis) stage.hidden = !vis;
    document.body.classList.toggle("lg-open", vis);
    // (the tab: "on" while the page shows; aside, the 3D view's key and the tab bring the view, then the page back)
    const rb = document.getElementById("graphbtn");
    if (rb) { rb.classList.toggle("on", vis); rb.setAttribute("aria-expanded", String(vis)); }
    const peeking = isOpenP && asides.has("peek") && !asides.has("pick") && !asides.has("place");
    if (peeking && !backBar) {
      backBar = h("div.lg-floatbar.lgp-back", { "data-k": "logic-back", role: "status" }, tabIcon("graphbtn", "wi"), h("span.lgp-bt"),
        h("button.z-btn.sm.tabc-logic", { type: "button", "data-k": "logic-back-btn", onclick: () => back() }, "Back to Logic"));
      viewEl().append(backBar);
    } else if (!peeking && backBar) { backBar.remove(); backBar = null; }
    if (backBar) {
      const d = sel && I && I.byKey.get(sel) ? I.byKey.get(sel).d : null, t = d ? d.title : "Logic";
      const bt = backBar.querySelector(".lgp-bt");
      if (bt.textContent !== t) { bt.textContent = t; bt.title = t; }
    }
  }
  function showPage() {
    make();
    if (!isOpenP) {
      // (one page over the view at a time: NPC Dialogue, the Brain, Models, the Studio step back; they close on lg-open too)
      for (const p of [changes.wordsPanel, changes.brain, changes.models, changes.studio]) { try { if (p && p.isOpen && p.close) p.close(); } catch (e) { /* */ } }
      isOpenP = true;
    }
    asides.clear();
    paintShown();
    if (!stage.contains(document.activeElement)) stage.focus({ preventScroll: true });
  }
  function hidePage() {
    if (!isOpenP) return;
    isOpenP = false;
    story.showLines(null);
    asides.clear();
    closeMenu();
    paintShown();
    story.closed();
  }
  function back() { story.stopPicking(); story.showLines(null); asides.clear(); paintShown(); story.paint(); if (stage) stage.focus({ preventScroll: true }); }
  // (another page opened over the view while this one is open, shown or aside: this one closes)
  const pages = new MutationObserver(() => { if (isOpenP && OTHER_PAGES.some((c) => document.body.classList.contains(c))) story.close(); });
  pages.observe(document.body, { attributes: true, attributeFilter: ["class"] });
  offs.push(() => pages.disconnect());

  // ---- the page's own state
  function select(key) {
    const k = key || null;
    if (k && story.sheet) story.closeSheet();
    if (k === sel) { if (k) focusRow(k); return; }
    sel = k;
    if (sel) story.openRule(sel);
    story.paint();
    if (sel) { focusRow(sel); if (bodyEl) bodyEl.scrollTop = 0; }
  }
  function setQuery(q) { const v = String(q || "").trim().toLowerCase(); if (v === query) return; query = v; if (mode === "rules") sel = null; shownN = IDX_PAGE; topY = 0; if (listEl) listEl.scrollTop = 0; story.paint(); }
  function setMode(k, repaint = true) {
    const m = k === "objects" ? "objects" : "rules";
    if (m === mode && repaint) return;
    mode = m;
    writeJ("zm.logic.mode", mode);
    lastWin = ""; topY = 0;
    if (listEl) { listEl.scrollTop = 0; listEl.setAttribute("aria-label", mode === "objects" ? "Objects" : "Rules"); }
    if (findEl) findEl.placeholder = mode === "objects" ? "Find objects" : "Find rules";
    if (modeEl) for (const b of modeEl.children) b.setAttribute("aria-pressed", String(b.dataset.m === mode));
    if (repaint) story.paint();
  }
  // (an object's line picked: its sheet on the right, the list stays on Objects)
  function pickObject(x) { if (!x) return; sel = null; story.openSheet(x); focusObj(x); }
  function setFilter(k) { if (k === "sel") { story.showAll(); return; } filt = FILTERS.some((f) => f[0] === k) ? k : "all"; sel = null; shownN = IDX_PAGE; story.paint(); }
  function setGroup(g) { grp = GROUPS.some((x) => x[0] === g) ? g : null; writeJ("zm.logic.group", grp); shownN = IDX_PAGE; story.paint(); }
  function foldGroup(id) { if (folds.has(id)) folds.delete(id); else folds.add(id); writeJ("zm.logic.folds", [...folds].slice(-200)); if (I) paintIndex(I); }
  function newRule() { if (ro()) return; sel = null; filt = "all"; query = ""; if (findEl) findEl.value = ""; story.showAll(); followNext = true; story.newRule(); }
  function seeIn3D(d) {
    const xs = [...d.objects].filter((x) => obj(x));
    if (!xs.length) { try { editor.ui.toast("Its objects are not in this area.", "warn", { ms: 4000 }); } catch (e) { /* */ } return; }
    story.selectQuiet(xs);
    story.showLines(d.key);      // (only this rule's lines in 3D, in its kinds' colours)
    asides.add("peek");
    paintShown();
    import("../camera.js").then((m) => m.frame(obj(xs[0]))).catch(() => {});
  }

  // ---- painting: the bar, the chips, the index (rows kept per rule until they change), the detail's head and problems
  function paintPage(m) {
    if (!stage) return;
    const ix = index(m);
    const n = ix.counts.all, bad = ix.counts.problems;
    const say = `${plural(n, "rule", "rules")}${bad ? ` · ${plural(bad, "problem", "problems")}` : ""}`;
    if (countEl.textContent !== say) { countEl.replaceChildren(plural(n, "rule", "rules"), ...(bad ? [" · ", h("b", plural(bad, "problem", "problems"))] : [])); countEl.title = say; }
    newBtn.disabled = ro();
    roEl.hidden = !ro();
    stage.classList.toggle("has-sel", !!sel || !!story.sheet);
    stage.classList.toggle("building", !!story.building);
    stage.classList.toggle("objs", mode === "objects");
    stage.classList.toggle("empty", !n && !story.building && !story.sheet);
    paintChips(ix);
    paintIndex(ix);
    paintHead(ix);
    paintShown();
  }
  function paintChips(ix) {
    const objs = mode === "objects";
    if (chipsEl.hidden !== objs) { chipsEl.hidden = objs; groupEl.hidden = objs; }
    if (objs) return;
    const sig = JSON.stringify([filt, ix.counts, story.selected, groupNow(), hasRooms()]);
    if (chipsEl.dataset.sig === sig) return;
    chipsEl.dataset.sig = sig;
    const chip = (k, label, tip, n) => h(`button.lgp-chip${filt === k ? ".on" : ""}${k === "problems" && n ? ".bad" : ""}`, { type: "button", "data-k": `logic-filter-${k}`, title: tip, "aria-pressed": String(filt === k), onclick: () => setFilter(k) },
      h("span", label), h("span.lgp-n", String(n)));
    const kids = FILTERS.map(([k, label, tip]) => chip(k, label, tip, ix.counts[k]));
    const ps = story.selected;
    if (ps && ps.length) {
      const nm = ps.length === 1 ? story.nameOf(ps[0]) : `${ps.length} objects`;
      kids.push(h("span.lgp-chip.on.lgp-picked", { "data-k": "logic-filter-sel", title: `Selected in 3D: ${nm}` }, h("span.lgp-pn", nm),
        h("button.lgp-cx", { type: "button", title: "Show every rule", "aria-label": "Clear the selection filter", onclick: () => setFilter("sel") }, wiEl("x"))));
    }
    chipsEl.replaceChildren(...kids);
    const g = groupNow(), rooms = hasRooms();
    groupEl.replaceChildren(h("span.lgp-gl", "Group"), h("span.lg-seg.lgp-gseg", ...GROUPS.map(([k, label, tip]) => h("button", { type: "button", "data-k": `logic-group-${k}`, "aria-pressed": String(g === k),
      disabled: k === "room" && !rooms, title: k === "room" && !rooms ? "No rooms on this map yet" : tip, onclick: () => setGroup(k) }, label))));
  }
  // A ROW (decision 1): the rule's title (its name, else its first trigger), then one quiet line of what it does ("Gate opens, chest appears +3"); a follow-on
  // indented once under the rule it follows, with a hook
  function rowEl(it) {
    const d = it.d, kid = !!it.kid;
    let c = rowCache.get(d.key);
    if (c && c.d === d && c.kid === kid) return c.el;
    const sig = JSON.stringify([d.title, d.named, d.say, d.line, d.problems.map((p) => p.text), d.draft, d.color, d.kind, kid]);
    if (c && c.sig === sig) { c.d = d; return c.el; }
    const tip = [d.title, d.say, d.line, ...d.problems.map((p) => `! ${p.text}`)].filter(Boolean).join("\n");
    const el = h(`div.lgp-row${d.draft ? ".draft" : ""}${kid ? ".kid" : ""}`, { role: "option", tabindex: "-1", "data-k": "logic-row", "data-key": d.key, title: tip, style: `--kc:${d.color}` },
      kid ? h("span.lgp-hook", { "aria-hidden": "true" }) : null,
      h("span.lgp-kic", wiEl(WHEN_KINDS[d.kind] ? d.kind : "plus")),
      h("span.lgp-rt", h(`span.lgp-rn${d.named ? "" : ".auto"}`, d.title), d.problems.length ? h("span.lgp-bad", { "aria-label": plural(d.problems.length, "problem", "problems") }, "!") : null),
      h("span.lgp-rs", d.line ? h("span.lgp-rf", d.line) : h("span.lgp-rf.none", "Nothing happens yet")));
    rowCache.set(d.key, (c = { el, d, sig, kid }));
    return el;
  }
  // AN OBJECT'S LINE (the Objects lens): its kind's tile, its name, its kind and its part ("sets off 2 · 3 done to it"); dragged onto a card's When or Then
  function objRowEl(it) {
    let c = objCache.get(it.x);
    const sig = `${it.name}|${it.label}|${it.color}|${it.icon}|${it.sets}|${it.done}|${it.gone}|${it.twin || ""}|${ro()}`;
    if (c && c.sig === sig) return c.el;
    const part = story.partSay(it);
    const el = h(`div.lgp-row.lgp-orow${it.gone ? ".gone" : ""}`, { role: "option", tabindex: "-1", "data-k": "logic-obj", "data-h": it.x, draggable: ro() || it.gone ? "false" : "true",
      title: `${it.name}${it.twin ? ` · ${it.twin}` : ""}\n${it.label} · ${part}${ro() || it.gone ? "" : "\nClick: everything it does. Drag onto a rule's When or Then."}`, style: `--kc:${it.color}` },
      h("span.lgp-kic", wiEl(it.icon || "plus")),
      h("span.lgp-rt", h("span.lgp-rn", it.name), it.twin ? h("span.lgp-twin", it.twin) : null),
      h("span.lgp-rs", h("span.lgp-kind", it.label), h("span.lgp-rf", part)));
    objCache.set(it.x, (c = { el, sig }));
    return el;
  }
  function headOf(g) {
    let c = headCache.get(g.id);
    const open = !folds.has(g.id), sig = `${g.label}|${g.n}|${open}|${g.color}`;
    if (c && c.sig === sig) return c.el;
    const el = h("button.lgp-gh", { type: "button", "data-k": "logic-group", "data-g": g.id, "aria-expanded": String(open), title: open ? "Fold" : "Open", style: g.color ? `--gc:${g.color}` : null },
      h("span.lgp-gch", wiEl("chevron")), g.icon ? h("span.lgp-gic", wiEl(g.icon)) : h("span.lgp-gdot"), h("span.lgp-gt", g.label), h("span.lgp-n", String(g.n)));
    headCache.set(g.id, (c = { el, sig }));
    return el;
  }
  // THE LIST, ONLY THE ROWS IN VIEW (a design decision, 2026-12-02: 500 rules scroll with a few dozen rows in the page): every line has a fixed height (a rule ROW_H,
  // a follow-on KID_H, a heading HEAD_H; an object ROW_H), so where each one sits is a sum, worked out once per index (flat) and never read back from the page; a
  // scroll draws the window of lines in view (and OVER more each side) between two spacers, once a frame at most
  let flat = null, oflat = null, topSp = null, botSp = null, scrollQ = 0, viewH = 600, topY = 0, lastWin = "";      // (the list's height and scroll, kept by its own events: a paint reads no layout)
  const foldSig = () => folds.size + [...folds].join();
  function flatOf(ix) {
    if (flat && flat.ix === ix && flat.folds === foldSig()) return flat;
    const lines = [];
    let y = 0;
    for (const g of ix.groups) {
      if (g.id !== "all") { lines.push({ g, y, h: HEAD_H }); y += HEAD_H; }
      if (folds.has(g.id) && g.id !== "all") continue;
      for (const it of g.rows) { const hh = it.kid ? KID_H : ROW_H; lines.push({ it, y, h: hh }); y += hh; }
    }
    flat = { ix, folds: foldSig(), lines, total: y, keys: lines.filter((l) => l.it).map((l) => l.it.d.key) };
    return flat;
  }
  // (the Objects lens: its lines by kind, the same way)
  function flatObj() {
    const ol = story.objectList(query);
    if (oflat && oflat.ol === ol && oflat.folds === foldSig()) return oflat;
    const lines = [];
    let y = 0;
    for (const g of ol.groups) {
      lines.push({ g, y, h: HEAD_H }); y += HEAD_H;
      if (folds.has(g.id)) continue;
      for (const o of g.rows) { lines.push({ o, y, h: ROW_H }); y += ROW_H; }
    }
    oflat = { ol, folds: foldSig(), lines, total: y, keys: lines.filter((l) => l.o).map((l) => l.o.x), n: ol.n };
    return oflat;
  }
  const flatNow = (ix) => (mode === "objects" ? flatObj() : flatOf(ix));
  function paintIndex(ix) {
    const F = flatNow(ix), out = [], objs = mode === "objects", n = objs ? F.n : ix.n;
    if (!topSp) { topSp = h("div.lgp-sp", { "aria-hidden": "true" }); botSp = h("div.lgp-sp", { "aria-hidden": "true" }); }
    const view = viewH || 600, top = topY, lo = top - OVER * ROW_H, hi = top + view + OVER * ROW_H;
    let a = 0;
    while (a < F.lines.length && F.lines[a].y + F.lines[a].h < lo) a++;
    let b = a;
    while (b < F.lines.length && F.lines[b].y < hi) b++;
    topSp.style.height = `${a < F.lines.length ? F.lines[a].y : F.total}px`;
    botSp.style.height = `${b < F.lines.length ? F.total - F.lines[b].y : 0}px`;
    // (nothing changed and the same lines in view: nothing to do)
    const win = `${a}|${b}|${F.lines.length}`;
    if (F === lastWin.F && win === lastWin.w && n) { markSel(); return; }
    lastWin = { F, w: win };
    out.push(topSp);
    for (let i = a; i < b; i++) { const l = F.lines[i]; out.push(l.g ? headOf(l.g) : l.o ? objRowEl(l.o) : rowEl(l.it)); }
    out.push(botSp);
    if (!n) {
      const say = objs ? (query ? ["Nothing found.", "No object here matches."] : ["No objects in rules yet.", "Type in Find: every object that can take part."])
        : !ix.counts.all ? ["No rules yet.", ro() ? "This area sets nothing off." : "A rule: when something happens, then what follows."]
          : filt === "problems" && !query ? ["No problems.", "Every rule here can be built."] : filt === "drafts" && !query ? ["No drafts.", "Every rule sets something off."] : ["Nothing found.", "No rule matches."];
      const sig = say.join("|");
      if (!emptyEl || emptyEl.dataset.sig !== sig) { emptyEl = h("div.lgp-empty", { "data-k": "logic-empty", "data-sig": sig }, h("b", say[0]), h("span", say[1])); }
      out.push(emptyEl);
    }
    if (!sameKids(listEl, out)) listEl.replaceChildren(...out);
    markSel();
    // (rows of rules gone are let go; a hundred kept for a quick undo)
    if (rowCache.size > ix.items.length + 100) for (const k of [...rowCache.keys()]) if (!ix.byKey.has(k)) rowCache.delete(k);
    if (objCache.size > 2000) objCache.clear();
  }
  // (the picked rule's line lit, or the sheet's object's: only the lines drawn are looked at)
  function markSel() {
    const sh = story.sheet, one = typeof sh === "string" ? sh : null;
    for (const r of listEl.children) {
      const k = r.dataset ? (r.dataset.key || r.dataset.h) : null;
      if (!k) continue;
      const on = r.dataset.key ? r.dataset.key === sel : r.dataset.h === one;
      if (r.classList.contains("on") !== on) { r.classList.toggle("on", on); r.setAttribute("aria-selected", String(on)); }
    }
  }
  // THE HEAD OVER THE RIGHT SIDE: a plain way back ("‹ Rules") when a rule or a sheet is shown (the title is the card's own, once); with nothing picked, what is
  // shown ("All rules · 12", "Found · 3"); under it the picked rule's problems, each a line that goes to the spot, with its Fix
  function paintHead(ix) {
    const back = () => h("button.lg-btn.ghost.sm.lgp-crumb", { type: "button", "data-k": "logic-all", title: "Back to every rule (Esc)", onclick: () => { if (story.sheet) story.closeSheet(); select(null); } }, wiEl("chevron"), "Rules");
    if (story.sheet) {
      const x = story.sheet, sig = `sheet|${x}`;
      if (headEl.dataset.sig === sig) return;
      headEl.dataset.sig = sig;
      headEl.replaceChildren(back());
      probsEl.hidden = true;
      probsEl.replaceChildren();
      return;
    }
    const it = sel ? ix.byKey.get(sel) : null, d = it ? it.d : null, q = qR();
    const sig = d ? JSON.stringify([d.key, d.problems.map((p) => [p.text, p.fix, p.x]), ro()]) : `all|${filt}|${q}|${ix.n}|${ix.counts.all}`;
    if (headEl.dataset.sig === sig) return;
    headEl.dataset.sig = sig;
    if (!d) {
      const lab = q ? `Found · ${ix.n}` : filt === "problems" ? `Problems · ${ix.n}` : filt === "drafts" ? `Drafts · ${ix.n}` : ix.counts.all ? `All rules · ${ix.counts.all}` : "";
      headEl.replaceChildren(h("span.lgp-ht", lab));
      probsEl.hidden = true;
      probsEl.replaceChildren();
      return;
    }
    headEl.replaceChildren(back());
    if (!d.problems.length) { probsEl.hidden = true; probsEl.replaceChildren(); return; }
    probsEl.hidden = false;
    probsEl.replaceChildren(h("div.lgp-pl", h("span.lgp-bad", "!"), h("span", plural(d.problems.length, "Problem", "Problems")), helpMark("What the build can't make as it is. Click one to go to it on the card; Fix mends it here.")),
      ...d.problems.map((p) => {
        const kids = [h("button.lgp-pt", { type: "button", "data-k": "logic-prob-go", title: `${p.title || p.text}\nClick: show it on the card`, onclick: () => goSpot(p) }, p.text)];
        if (p.fix && !ro()) kids.push(h("button.lg-btn.primary.sm", { type: "button", "data-k": "logic-fix", title: p.k === "missing" ? "Put the rule's trigger back on that step (Undo takes it off again)" : "Take it off the rule (Undo brings it back)",
          onclick: () => (p.k === "missing" ? story.fixMissing(p.st, p.r) : story.fixGone(p.st)) }, "Fix"));
        if (p.x && obj(p.x)) kids.push(h("button.lg-btn.sm", { type: "button", "data-k": "logic-show", title: "Show it in 3D", onclick: () => { story.selectQuiet([p.x]); asides.add("peek"); paintShown(); import("../camera.js").then((m) => m.frame(obj(p.x))).catch(() => {}); } }, "Show"));
        return h("div.lgp-prob", { "data-k": "logic-problem" }, ...kids);
      }));
  }
  // (a problem's line clicked: the spot on the card brought into view and flashed: a missing object's chip, a step's note)
  function goSpot(p) {
    const card = bodyEl.querySelector(`.st-story[data-key="${CSS.escape(p.st.key)}"]`);
    if (!card) return;
    const spot = p.k === "gone" ? card.querySelector(".st-chipfix, .st-chip.gone") : p.k === "missing" ? card.querySelector('[data-k="slot-missing"]') : card.querySelector(`[data-k="${CSS.escape(p.k)}"]`) || (p.x ? card.querySelector(`.st-chip[data-h="${CSS.escape(p.x)}"]`) : null);
    const el = spot || card;
    if (el.scrollIntoView) el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.remove("lg-spot"); void el.offsetWidth; el.classList.add("lg-spot");
    const f = el.querySelector ? el.querySelector("button") : null;
    if (f) f.focus({ preventScroll: true });
  }

  // ---- keys: the index's rows (Up, Down, Home, End, Enter, Delete, F2); the page's (Esc, Ctrl+F, /)
  // (the rules, or objects, in the list's order, the ones out of view too: the list draws only the rows in view)
  const keysNow = () => (mode === "objects" ? flatObj().keys : I ? flatOf(I).keys : []);
  const rowsNow = () => [...listEl.querySelectorAll(".lgp-row")];
  // (a line brought into view by its place in the list (a sum, no layout read), then focused)
  function scrollToKey(key) {
    if (!I) return null;
    const objs = mode === "objects", F = flatNow(I), l = F.lines.find((x) => (objs ? x.o && x.o.x === key : x.it && x.it.d.key === key));
    if (!l) return null;
    const top = topY, view = viewH || 600;
    if (l.y < top) listEl.scrollTop = topY = l.y; else if (l.y + l.h > top + view) listEl.scrollTop = topY = l.y + l.h - view;
    paintIndex(I);
    return rowsNow().find((x) => (objs ? x.dataset.h === key : x.dataset.key === key)) || null;
  }
  function focusRow(key) {
    const r = scrollToKey(key);
    if (r) { r.tabIndex = 0; if (document.activeElement !== r && stage.contains(document.activeElement) && document.activeElement !== findEl) r.focus({ preventScroll: true }); }
  }
  const focusObj = (x) => { if (mode === "objects") focusRow(x); };
  function moveSel(by, to = null) {
    const keys = keysNow();
    if (!keys.length) return;
    const now = mode === "objects" ? (typeof story.sheet === "string" ? story.sheet : null) : sel;
    let i = keys.indexOf(now);
    i = to === "first" ? 0 : to === "last" ? keys.length - 1 : i < 0 ? (by > 0 ? 0 : keys.length - 1) : Math.max(0, Math.min(keys.length - 1, i + by));
    if (mode === "objects") story.openSheet(keys[i]); else select(keys[i]);
    const r = scrollToKey(keys[i]);
    if (r) r.focus({ preventScroll: true });
  }
  function onListKey(e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); moveSel(e.key === "ArrowDown" ? 1 : -1); }
    else if (e.key === "Home" || e.key === "End") { e.preventDefault(); moveSel(0, e.key === "Home" ? "first" : "last"); }
    else if ((e.key === "Enter" || e.key === " ") && e.target.classList.contains("lgp-gh")) { /* (a button: its click folds) */ }
    else if ((e.key === "Enter" || e.key === " ") && e.target.dataset.h) { e.preventDefault(); pickObject(e.target.dataset.h); const f = bodyEl.querySelector(".st-sheet button"); if (f && e.key === "Enter") f.focus(); }
    else if ((e.key === "Enter" || e.key === " ") && e.target.dataset.key) { e.preventDefault(); select(e.target.dataset.key); const f = bodyEl.querySelector(".st-story button, .st-story [tabindex='0']"); if (f && e.key === "Enter") f.focus(); }
    else if (e.key === "Delete" && sel && !ro() && mode === "rules") {
      e.preventDefault();
      const it = I && I.byKey.get(sel), keys = keysNow(), i = keys.indexOf(sel), nk = keys[i + 1] || keys[i - 1] || null;
      if (it) { sel = null; story.remove(it.st); sel = nk && nk !== it.d.key ? nk : null; story.paint(); if (sel) focusRow(sel); }
    } else if (e.key === "F2" && sel && !ro()) {
      e.preventDefault();
      const b = bodyEl.querySelector(`.st-story.top[data-key="${CSS.escape(sel)}"] [data-k="story-rename"]`);
      if (b) b.click();
    }
  }
  function onStageKey(e) {
    if ((e.ctrlKey || e.metaKey) && (e.key === "f" || e.key === "F")) { e.preventDefault(); findEl.focus(); findEl.select(); return; }
    const typingNow = e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA" || e.target.isContentEditable);
    if (e.key === "/" && !typingNow) { e.preventDefault(); findEl.focus(); findEl.select(); return; }
    if (e.key !== "Escape") return;
    e.stopPropagation();
    if (story.escape()) return;
    if (e.target === findEl && findEl.value) { findEl.value = ""; setQuery(""); return; }
    if (sel) { const k = sel; select(null); focusRow(k); return; }
    if (filt !== "all" || query) { filt = "all"; query = ""; findEl.value = ""; story.paint(); return; }
    story.close();
  }

  // ---- the area and the mod: a new map or mod starts at every rule; its keys are muted for the view while the page shows (Undo and Redo pass)
  if (editor.on) offs.push(editor.on("layout:loaded", () => { sel = null; query = ""; filt = "all"; if (findEl) findEl.value = ""; shownN = IDX_PAGE; rowCache.clear(); I = null; }));
  if (changes.on) offs.push(changes.on("mod:opened", () => { sel = null; rowCache.clear(); I = null; }));
  if (changes.input && changes.input.mute) offs.push(changes.input.mute((action) => host.shown() && action !== "undo" && action !== "redo"));
  story.host(host);

  const api = {
    open: () => story.open(), close: () => story.close(), toggle: () => host.toggle(),
    get isOpen() { return isOpenP; }, get shown() { return host.shown(); }, get el() { make(); return stage; }, get aside() { return [...asides]; },
    select(key) { select(key); return api; }, get selected() { return sel; }, filter(k) { setFilter(k); return api; }, group(g) { setGroup(g); return api; },
    query(q) { make(); findEl.value = q || ""; setQuery(q); return api; }, back, index: () => index(), paint: () => story.paint(),
    // (the list's lens: "rules" or "objects")
    lens(k) { make(); autoObj = false; setMode(k); return api; }, get lensNow() { return mode; },
    dispose() { for (const o of offs.splice(0)) { try { if (typeof o === "function") o(); } catch (e) { /* */ } } story.host(null); document.body.classList.remove("lg-open"); if (backBar) backBar.remove(); if (stage) stage.remove(); },
  };
  return api;
}

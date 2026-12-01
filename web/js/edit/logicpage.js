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
// the Selected filter. Nothing is kept in the mod: the rules are the store's wires (story.js buildStories) and every edit is story.js's own.
//   installLogicPage(editor, changes, story) → {open, close, toggle, isOpen, shown, el, select(key), selected, filter(k), group(g), query(q), index(), dispose}
import { h } from "./dom.js";
import { wiEl, WHEN_KINDS } from "./wireicons.js";
import { tabIcon } from "../tabs.js";
import { closeMenu } from "../ui.js";
import { helpMark } from "../tips.js";
import { roomColor } from "./roomdoors.js";

export const IDX_PAGE = 200;      // (index rows drawn at a time; Show more draws the next)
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
  const into = (id, label, color, icon, it, at) => { let g = groups.get(id); if (!g) groups.set(id, (g = { id, label, color, icon, at, rows: [] })); g.rows.push(it); };
  for (const it of shown) {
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
  const folds = new Set(readJ("zm.logic.folds", []));
  const rowCache = new Map(), headCache = new Map();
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
    const picked = pickedSet(), pk = picked ? [...picked].join(",") : "", g = groupNow();
    if (I && I.m === m && I.ro === ro() && I.filt === filt && I.query === query && I.pk === pk && I.g === g) return I;
    const items = m.roots.map((st) => ({ st, d: story.describe(st) }));
    const rooms = g === "room" ? (changes.rooms ? changes.rooms() : []) : [];
    const map = g === "room" ? roomMap(m) : null;
    const out = groupRules(items, { group: g, filter: filt, query, picked, rooms, room: (x) => (map && map.has(x) ? map.get(x) : null) });
    const byKey = new Map(items.map((it) => [it.d.key, it]));
    I = { m, ro: ro(), filt, query, pk, g, items, byKey, ...out };
    return I;
  }
  // (the rules the detail shows: the one picked; else the filter's, or every one (null) when nothing filters)
  const onlyOf = (ix) => (sel ? [sel] : filt === "all" && !query ? null : ix.keys);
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
    findEl = h("input.z-input.lgp-find", { type: "search", placeholder: "Find…", "aria-label": "Find a rule", "data-k": "logic-find", spellcheck: "false", maxlength: "80" });
    let qt = 0;
    findEl.addEventListener("input", () => { clearTimeout(qt); qt = setTimeout(() => setQuery(findEl.value), 120); });
    findEl.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { e.preventDefault(); moveSel(1); } else if (e.key === "Enter") { e.preventDefault(); if (!sel) moveSel(1); } });
    chipsEl = h("div.lgp-chips", { role: "group", "aria-label": "Show" });
    groupEl = h("div.lgp-group", { role: "group", "aria-label": "Group" });
    listEl = h("div.lgp-list", { role: "listbox", "aria-label": "Rules", "data-k": "logic-index", tabindex: "-1" });
    idxEl = h("aside.lgp-idx", { "aria-label": "Rules" }, h("div.lgp-tools", findEl, chipsEl, groupEl), listEl);
    headEl = h("div.lgp-head", { "data-k": "logic-head" });
    probsEl = h("div.lgp-probs", { hidden: true, "data-k": "logic-problems", role: "status" });
    bodyEl = h("div.lgp-body");
    detEl = h("section.lgp-det", { "aria-label": "Rule" }, headEl, probsEl, bodyEl);
    stage = h("section.lgp", { hidden: true, "aria-label": "Logic", "data-k": "logic-page", tabindex: "-1" }, barEl, h("div.lgp-main", idxEl, detEl));
    viewEl().append(stage);
    listEl.addEventListener("click", (e) => {
      const r = e.target.closest ? e.target.closest(".lgp-row") : null;
      if (r) { select(r.dataset.key); return; }
      const g = e.target.closest ? e.target.closest(".lgp-gh") : null;
      if (g) foldGroup(g.dataset.g);
    });
    listEl.addEventListener("keydown", onListKey);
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
    asides.clear();
    closeMenu();
    paintShown();
    story.closed();
  }
  function back() { story.stopPicking(); asides.clear(); paintShown(); story.paint(); if (stage) stage.focus({ preventScroll: true }); }
  // (another page opened over the view while this one is open, shown or aside: this one closes)
  const pages = new MutationObserver(() => { if (isOpenP && OTHER_PAGES.some((c) => document.body.classList.contains(c))) story.close(); });
  pages.observe(document.body, { attributes: true, attributeFilter: ["class"] });
  offs.push(() => pages.disconnect());

  // ---- the page's own state
  function select(key) {
    const k = key || null;
    if (k === sel) { if (k) focusRow(k); return; }
    sel = k;
    if (sel) story.openRule(sel);
    story.paint();
    if (sel) { focusRow(sel); if (bodyEl) bodyEl.scrollTop = 0; }
  }
  function setQuery(q) { const v = String(q || "").trim().toLowerCase(); if (v === query) return; query = v; sel = null; shownN = IDX_PAGE; story.paint(); }
  function setFilter(k) { if (k === "sel") { story.showAll(); return; } filt = FILTERS.some((f) => f[0] === k) ? k : "all"; sel = null; shownN = IDX_PAGE; story.paint(); }
  function setGroup(g) { grp = GROUPS.some((x) => x[0] === g) ? g : null; writeJ("zm.logic.group", grp); shownN = IDX_PAGE; story.paint(); }
  function foldGroup(id) { if (folds.has(id)) folds.delete(id); else folds.add(id); writeJ("zm.logic.folds", [...folds].slice(-200)); if (I) paintIndex(I); }
  function newRule() { if (ro()) return; sel = null; filt = "all"; query = ""; if (findEl) findEl.value = ""; story.showAll(); followNext = true; story.newRule(); }
  function seeIn3D(d) {
    const xs = [...d.objects].filter((x) => obj(x));
    if (!xs.length) { try { editor.ui.toast("Its objects are not in this area.", "warn", { ms: 4000 }); } catch (e) { /* */ } return; }
    story.selectQuiet(xs);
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
    if (countEl.textContent !== say) countEl.textContent = say;
    newBtn.disabled = ro();
    roEl.hidden = !ro();
    stage.classList.toggle("has-sel", !!sel);
    stage.classList.toggle("building", !!story.building);
    paintChips(ix);
    paintIndex(ix);
    paintHead(ix);
    paintShown();
  }
  function paintChips(ix) {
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
    groupEl.replaceChildren(h("span.lgp-gl", "Group"), ...GROUPS.map(([k, label, tip]) => h(`button.lgp-seg${g === k ? ".on" : ""}`, { type: "button", "data-k": `logic-group-${k}`, "aria-pressed": String(g === k),
      disabled: k === "room" && !rooms, title: k === "room" && !rooms ? "No rooms on this map yet" : tip, onclick: () => setGroup(k) }, label)));
  }
  function rowEl(it) {
    const d = it.d;
    let c = rowCache.get(d.key);
    if (c && c.d === d) return c.el;
    const sig = JSON.stringify([d.title, d.named, d.say, d.first, d.count, d.problems.map((p) => p.text), d.draft, d.color, d.kind]);
    if (c && c.sig === sig) { c.d = d; return c.el; }
    const more = d.count - 1;
    const tip = [d.title, d.named ? d.say : null, ...d.problems.map((p) => `! ${p.text}`)].filter(Boolean).join("\n");
    const el = h(`div.lgp-row${d.draft ? ".draft" : ""}`, { role: "option", tabindex: "-1", "data-k": "logic-row", "data-key": d.key, title: tip, style: `--kc:${d.color}` },
      h("span.lgp-kic", wiEl(WHEN_KINDS[d.kind] ? d.kind : "plus")),
      h("span.lgp-rt", h(`span.lgp-rn${d.named ? "" : ".auto"}`, d.title), d.problems.length ? h("span.lgp-bad", { "aria-label": plural(d.problems.length, "problem", "problems") }, "!") : null),
      h("span.lgp-rs", d.first ? [h(`span.lgp-ric${d.first.off ? ".off" : ""}`, wiEl(d.first.icon)), h("span.lgp-rf", d.first.text)] : h("span.lgp-rf.none", "Nothing happens yet"),
        more > 0 ? h("span.lgp-more", `+${more}`) : null));
    rowCache.set(d.key, (c = { el, d, sig }));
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
  function paintIndex(ix) {
    const out = [];
    let left = shownN, total = 0;
    for (const g of ix.groups) {
      if (g.id !== "all") out.push(headOf(g));
      if (folds.has(g.id) && g.id !== "all") continue;
      total += g.rows.length;
      for (const it of g.rows) { if (left <= 0) break; out.push(rowEl(it)); left--; }
    }
    if (total > shownN) {
      if (!moreBtn) moreBtn = h("button.z-btn.sm.lgp-morebtn", { type: "button", "data-k": "logic-more", onclick: () => { shownN += IDX_PAGE; if (I) paintIndex(I); } });
      const say = `Show ${Math.min(IDX_PAGE, total - shownN)} more of ${total - shownN}`;
      if (moreBtn.textContent !== say) moreBtn.textContent = say;
      out.push(moreBtn);
    }
    if (!ix.n) {
      const say = !ix.counts.all ? ["No rules yet.", ro() ? "This area sets nothing off." : "New rule: pick what sets it off, then what happens."]
        : filt === "problems" && !query ? ["No problems.", "Every rule here can be built."] : filt === "drafts" && !query ? ["No drafts.", "Every rule sets something off."] : ["Nothing found.", "No rule matches."];
      const sig = say.join("|");
      if (!emptyEl || emptyEl.dataset.sig !== sig) { emptyEl = h("div.lgp-empty", { "data-k": "logic-empty", "data-sig": sig }, h("b", say[0]), h("span", say[1])); }
      out.push(emptyEl);
    }
    if (!sameKids(listEl, out)) listEl.replaceChildren(...out);
    for (const c of rowCache.values()) { const on = c.d.key === sel; if (c.el.classList.contains("on") !== on) { c.el.classList.toggle("on", on); c.el.setAttribute("aria-selected", String(on)); } }
    // (rows of rules gone are let go; a hundred kept for a quick undo)
    if (rowCache.size > ix.items.length + 100) for (const k of [...rowCache.keys()]) if (!ix.byKey.has(k)) rowCache.delete(k);
  }
  function paintHead(ix) {
    const it = sel ? ix.byKey.get(sel) : null, d = it ? it.d : null;
    const sig = d ? JSON.stringify([d.key, d.title, d.problems.map((p) => [p.text, p.fix, p.x]), ro()]) : `all|${filt}|${query}|${ix.n}|${ix.counts.all}`;
    if (headEl.dataset.sig === sig) return;
    headEl.dataset.sig = sig;
    if (!d) {
      const lab = query ? `Found · ${ix.n}` : filt === "problems" ? `Problems · ${ix.n}` : filt === "drafts" ? `Drafts · ${ix.n}` : `All rules · ${ix.counts.all}`;
      headEl.replaceChildren(h("span.lgp-ht", lab));
      probsEl.hidden = true;
      probsEl.replaceChildren();
      return;
    }
    const crumb = h("button.z-btn.sm.lgp-crumb", { type: "button", "data-k": "logic-all", title: "Every rule (Esc)", onclick: () => select(null) }, wiEl("chevron"), "All rules");
    const see = h("button.z-btn.sm.lgp-see", { type: "button", "data-k": "logic-see", title: "Select its objects in the 3D view; Back brings you here", onclick: () => seeIn3D(d) }, wiEl("eye"), "See in 3D");
    if (![...d.objects].some((x) => obj(x))) see.disabled = true;
    headEl.replaceChildren(crumb, h("span.lgp-ht", { title: d.title }, d.title), see);
    if (!d.problems.length) { probsEl.hidden = true; probsEl.replaceChildren(); return; }
    probsEl.hidden = false;
    probsEl.replaceChildren(h("div.lgp-pl", h("span.lgp-bad", "!"), h("span", plural(d.problems.length, "Problem", "Problems")), helpMark("What the build can't make as it is. Fix takes a missing object off the rule; Show goes to it.")),
      ...d.problems.map((p) => {
        const kids = [h("span.lgp-pt", { title: p.title || p.text }, p.text)];
        if (p.fix && !ro()) kids.push(h("button.z-btn.sm.tabc-logic", { type: "button", "data-k": "logic-fix", title: "Take it off the rule (Undo brings it back)", onclick: () => story.fixGone(p.st) }, "Fix"));
        if (p.x && obj(p.x)) kids.push(h("button.z-btn.sm", { type: "button", "data-k": "logic-show", title: "Show it in 3D", onclick: () => { story.selectQuiet([p.x]); asides.add("peek"); paintShown(); import("../camera.js").then((m) => m.frame(obj(p.x))).catch(() => {}); } }, "Show"));
        return h("div.lgp-prob", { "data-k": "logic-problem" }, ...kids);
      }));
  }

  // ---- keys: the index's rows (Up, Down, Home, End, Enter, Delete, F2); the page's (Esc, Ctrl+F, /)
  const rowsNow = () => [...listEl.querySelectorAll(".lgp-row")];
  function focusRow(key) {
    const r = rowsNow().find((x) => x.dataset.key === key);
    if (r) { r.tabIndex = 0; if (document.activeElement !== r && stage.contains(document.activeElement) && document.activeElement !== findEl) r.focus({ preventScroll: true }); r.scrollIntoView({ block: "nearest" }); }
  }
  function moveSel(by, to = null) {
    const rows = rowsNow();
    if (!rows.length) return;
    let i = rows.findIndex((r) => r.dataset.key === sel);
    i = to === "first" ? 0 : to === "last" ? rows.length - 1 : i < 0 ? (by > 0 ? 0 : rows.length - 1) : Math.max(0, Math.min(rows.length - 1, i + by));
    const k = rows[i].dataset.key;
    select(k);
    rows[i].focus({ preventScroll: true });
    rows[i].scrollIntoView({ block: "nearest" });
  }
  function onListKey(e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); moveSel(e.key === "ArrowDown" ? 1 : -1); }
    else if (e.key === "Home" || e.key === "End") { e.preventDefault(); moveSel(0, e.key === "Home" ? "first" : "last"); }
    else if ((e.key === "Enter" || e.key === " ") && e.target.classList.contains("lgp-gh")) { /* (a button: its click folds) */ }
    else if ((e.key === "Enter" || e.key === " ") && e.target.dataset.key) { e.preventDefault(); select(e.target.dataset.key); const f = bodyEl.querySelector(".st-story button, .st-story [tabindex='0']"); if (f && e.key === "Enter") f.focus(); }
    else if (e.key === "Delete" && sel && !ro()) {
      e.preventDefault();
      const it = I && I.byKey.get(sel), rows = rowsNow(), i = rows.findIndex((r) => r.dataset.key === sel), next = rows[i + 1] || rows[i - 1];
      if (it) { const nk = next ? next.dataset.key : null; sel = null; story.remove(it.st); sel = nk && nk !== it.d.key ? nk : null; story.paint(); if (sel) focusRow(sel); }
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
    dispose() { for (const o of offs.splice(0)) { try { if (typeof o === "function") o(); } catch (e) { /* */ } } story.host(null); document.body.classList.remove("lg-open"); if (backBar) backBar.remove(); if (stage) stage.remove(); },
  };
  return api;
}

// The piece panel (MAKER 27 step C2; v1.0: docked on the right, win.js `panel`): everything about the selected
// piece, on the viewer's window component (editor.ui.window, win.js). It follows the selection (nothing selected: "No piece
// selected"). Its tabs run across the top, only those this piece has, and it opens on the tab used last for that kind of
// piece. Several pieces selected: General only. On the test page (no dock) it is a floating window, as it was.
//   General   the piece's one-line hint; Position (X, Y, Z: type a number, or drag a letter); Facing (a dial, the angle,
//             Turn left Q / Turn right E, "More turning": tilts, degrees, Reset turning); Height (on the ground or N m
//             up, Move it, Bring here); several pieces: Align (to the first one picked) and Space evenly; the Wires
//             diagrams (wirecard.js, through addGeneral); the piece's rows (every addMenuItem item that applies and
//             names no other tab); Duplicate, Delete
//   Advanced  (Details, folded at the foot of the first tab) game name, position, facing, area; Notes (the server's line
//             about the piece); the piece's raw settings, by the game's own names, each one editable; Reset all
// Other modules' later tabs come through addSection.
// Pages (MAKER 35 item 4: fewer pages, every control kept; MAKER 36: an enemy's card in 3 sections): sections share a
// page. Basics: General, Options, Colour, and Details folded under "Advanced"; Combat & memory (an enemy): Stats, When
// Link comes back, Drops, Size; Path (an enemy on rails): Behaviour and its path; the rest (Appears, Contents, Lock,
// Path on a platform, Water, Text, …) a page each. A tab is a page; open({tab}) takes a page or a section on one (it
// shows that page there; Details opens Advanced). The tab buttons carry data-tab (the page) and data-parts (its sections).
//
//   installProperties(editor, changes, {menu, rot, tools, locked}) → editor.changes.properties:
//     open(hash?, {tab}?)   show it (that piece selected first), on that tab   close(), toggle(), isOpen, piece
//     addSection({id, label, order, when(a), render(host, a, ctx), untested?(a) → [{what, why}], changed?(a),
//                 reset?(a)}) → off      ctx = {rerender(), toast, readOnly, hashes}
//     addGeneral(render(host, a, ctx)) → off   a block in General under Position and Facing, one piece only (the wires)
//     rerender(), refresh() (now, and back from stepping aside when nothing picks any more)
//     untestedOf(hashes, {used}?) → [{tab, what, why}]   (the quick menu's head counts it; used: what the level uses, Play's count)
import * as THREE from "three";
import { h, titled, titleAll, choicesAsStrip } from "./dom.js";
import { wiEl } from "./wireicons.js";
import { tabIcon } from "../tabs.js";
import { makeWindow } from "../win.js";
import { pieceName, shownName } from "./labels.js";
import { bringHere } from "./bring.js";
import { reachOf } from "./reach.js";
import { KIND } from "./piecemenu.js";
import { areaOf } from "./area.js";
import { AGE, agesOf } from "./age.js";
import { tileKeyOf } from "../logicbox.js";

const RAD = Math.PI / 180;
const TABS_KEY = "mapeditor.maker.props.tabs";
const fix = (v, n = 2) => (Math.round(v * 10 ** n) / 10 ** n).toFixed(n);
const deg = (r) => { const d = Math.round(r / RAD) % 360; return d < 0 ? d + 360 : d; };
const mark = (why = "Untested") => h("span.z-mark", { title: why, "aria-label": why });
// OFF (a design decision, 2026-11-13): no "tried in the game" claim and no
// "untested" / "experimental" mark anywhere. The proven data (kit `proven`, the sections' untested lists) is kept, only not shown.
const PROOF_TALK = false;
const PAGE = { general: "basics", options: "basics", colour: "basics", details: "basics", stats: "combat", remember: "combat", drops: "combat", size: "combat", behaviour: "path" };
const PAGE_LABEL = { basics: "Basics", combat: "Combat & memory", path: "Path" };
const MORE = new Set(["details"]);   // (folded under "More" on its page)
// THE SECTIONS FOLD (a design decision, 2026-11-16, for less scrolling): every section under General is one line, its name and what it is set to now
// ("Appears · Always There", "Drops · Nothing"); a click opens it. Which are open is remembered per kind of section, per browser. Docked (the app),
// they start folded; in a window of its own (popped out, the test page) they start open, as it has the room.
const FOLD_KEY = "mapeditor.maker.props.open";
const foldsRead = () => { try { const v = JSON.parse(localStorage.getItem(FOLD_KEY) || "{}"); return v && typeof v === "object" ? v : {}; } catch (e) { return {}; } };
const foldsWrite = (v) => { try { localStorage.setItem(FOLD_KEY, JSON.stringify(v)); } catch (e) { /* (private mode) */ } };
// what a section is set to, in a few words, read from what it drew: its own summary(a) first; else the answers picked in its strips (one strip: its
// answer; several: the ones not on their first answer, by name, "How It Fights: Only Leaps"; all on their first: that answer once); else what it holds
// now ("Now: Blue Rupee"); else its first sliders' names and values ("Health 18 · Damage 1 x")
export function summaryOf(sec, part, a) {
  const clean = (x) => String(x || "").replace(/\s+/g, " ").trim();
  const own = (el) => clean([...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(" ")) || clean(el.textContent);
  if (typeof sec.summary === "function") { try { const v = clean(sec.summary(a)); if (v) return v; } catch (e) { /* (its own words failed: read the page) */ } }
  const strips = [...part.querySelectorAll(".z-seg")].map((seg) => {
    const bs = [...seg.children].filter((b) => b.tagName === "BUTTON"), on = bs.find((b) => b.classList.contains("on") || b.getAttribute("aria-pressed") === "true");
    if (!on) return null;
    const f = seg.closest(".z-field"), n = f && f.querySelector(".z-field-name"), b = on.querySelector("b");
    return { name: n ? own(n) : "", value: clean((b || on).textContent), first: bs[0] === on };
  }).filter(Boolean);
  if (strips.length === 1) return strips[0].name && clean(sec.label).toLowerCase() !== strips[0].name.toLowerCase() ? `${strips[0].name}: ${strips[0].value}` : strips[0].value;
  if (strips.length > 1) { const moved = strips.filter((x) => !x.first); return moved.length ? moved.slice(0, 2).map((x) => (x.name ? `${x.name}: ${x.value}` : x.value)).join(" · ") : strips[0].value; }
  const now = part.querySelector(".oe-ct-name");
  if (now && clean(now.textContent)) return clean(now.textContent);
  const vals = [...part.querySelectorAll(".z-field-top")].map((f) => { const n = f.querySelector(".z-field-name"), v = f.querySelector(".z-field-val, .z-field-num, output"); return n && v && clean(v.textContent) ? `${own(n)} ${clean(v.textContent)}` : ""; }).filter(Boolean);
  return vals.slice(0, 2).join(" · ");
}
// the pages for these sections, in order of their first: [{id, label, parts}], and pageOf(a section or page id)
export function pagesOf(tabs) {
  const pageOf = (id) => PAGE[id] || id;
  const pages = [];
  for (const s of tabs) {
    const id = pageOf(s.id);
    let p = pages.find((x) => x.id === id);
    if (!p) { p = { id, label: PAGE_LABEL[id] || s.label, parts: [] }; pages.push(p); }
    p.parts.push(s);
  }
  return { pages, pageOf };
}

export function installProperties(editor, changes, { menu = null, rot = null, tools = {}, locked = () => false } = {}) {
  const toast = (t, l = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(t, l, o) : undefined);
  const M = () => editor.maker || null;
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  const ro = () => !!changes.readOnly;
  const now = (hash) => {
    const a = editor.objects.get(hash);
    if (!a) return null;
    const c = changes.current ? changes.current(hash) : null;
    return { ...a, p: (c && c.p) || a.p || [0, 0, 0], r: (c && c.r) || a.r || [0, 0, 0], s: (c && c.s) || a.s || [1, 1, 1] };
  };
  // (a locked piece is shown as well: greyed and out of reach, under a note; a design decision, 2026-11-18)
  const selection = () => (editor.selection ? editor.selection() : []).filter((x) => !!editor.objects.get(x));
  const isLocked = (x) => { const a = editor.objects.get(x); return !!a && locked(a); };
  // (a Camera piece shares its type with the Link Spot tile, changes.js CAMERA_TYPE: it has no kit piece, never the Link Spot's)
  const kitOf = (a) => (a && a.camera ? null : kitPiece(tileKeyOf(a)));
  const kindKey = (a) => { const kp = kitPiece(a.type); return kp ? kp.id || kp.type : a.type; };

  // ---- the window (the viewer's component) -------------------------------------------------------------------------
  const make = (editor.ui && editor.ui.window) || makeWindow;
  const win = make({ id: "props", title: "Properties", width: 620, height: 700, dock: ["right", "left"], cls: "oe-props-win", panel: "right", key: "P",
    place: (r, a) => [a.right - r.width - 24, a.top + 16], onClose: () => { stopAway(); wantOpen(false); } });
  // (docked, v1.0: the panel is there from the start and stays as it was left, shown or hidden, in this browser)
  const OPEN_KEY = "mapeditor.maker.props.open";
  const wantOpen = (on) => { if (win.panel) { try { localStorage.setItem(OPEN_KEY, on ? "1" : "0"); } catch (e) { /* (private mode) */ } } };
  const untestedBtn = h("button.z-marknote.oe-props-untested", { type: "button", title: "See what is not yet tried in the game", hidden: true,
    onclick: () => { const a = shown(); if (a && a.length === 1) { setTab(editor.objects.get(a[0]), "details"); paint(); } } });
  win.actions.append(untestedBtn);

  // the tab used last per kind of piece (this browser)
  const tabBy = (() => { try { return new Map(Object.entries(JSON.parse(localStorage.getItem(TABS_KEY) || "{}"))); } catch (e) { return new Map(); } })();
  let jumpTo = null;   // (a section asked for: the next paint scrolls its page there)
  let detailsOpen = false;   // ("More" on Basics, as last left)
  function setTab(a, tab) {
    if (!a || !tab) return;
    jumpTo = tab;
    tabBy.set(kindKey(a), tab);
    try { localStorage.setItem(TABS_KEY, JSON.stringify(Object.fromEntries(tabBy))); } catch (e) { /* (private mode) */ }
  }

  // ---- sections (tabs) -------------------------------------------------------------------------------------------------
  const sections = [];
  const generals = [];   // (addGeneral: blocks under the name in General)
  function addSection(spec) {
    if (!spec || !spec.id || typeof spec.render !== "function") throw new Error("addSection: {id, label, render(host, a, ctx)} needed");
    const s = { order: 50, when: () => true, label: spec.id, ...spec };
    sections.push(s);
    sections.sort((x, y) => x.order - y.order);
    queue();
    return () => { const i = sections.indexOf(s); if (i >= 0) sections.splice(i, 1); queue(); };
  }
  const tabsOf = (a, several) => (several ? sections.filter((s) => s.id === "general")
    : sections.filter((s) => { try { return s.id === "general" || s.id === "details" || !!s.when(a); } catch (e) { console.error(`editor: properties ${s.id}`, e); return false; } }));

  // the menu's rows for these pieces (piecemenu.js rowSpecs): the added items that apply, the sign's text, the contents
  const rowsFor = (hs) => { try { return menu && menu.rowSpecs ? menu.rowSpecs(hs) : []; } catch (e) { console.error("editor: properties rows", e); return []; } };
  // what is not tried in the game yet, each with its tab and why: the kit piece, the marked rows, every section's own.
  // used: only what the level uses (the level's count by Play): the piece if the level adds it, and the settings it
  // changed (a section's changed(a); its own untested(a, {used}) narrows to the keys set), not every one offered
  function untestedOf(a, hs, rows, { used = false } = {}) {
    const out = [];
    const kp = a ? kitOf(a) : null;
    const ours = !!a && !(editor.objects.original && editor.objects.original(a.hash));
    if (kp && kp.proven && kp.proven !== "game" && (!used || ours)) out.push({ tab: "general", what: kp.name || a.type, why: "untested" });
    if (!used) for (const r of rows) if (r.untested) out.push({ tab: r.section || "general", what: r.label, why: r.untestedWhy || "untested" });
    if (a) for (const s of tabsOf(a, hs.length > 1)) {
      if (typeof s.untested !== "function") continue;
      try {
        if (used && typeof s.changed === "function" && !s.changed(a)) continue;
        for (const u of s.untested(a, { used }) || []) out.push({ tab: s.id, what: u.what, why: u.why });
      } catch (e) { console.error(`editor: properties ${s.id}`, e); }
    }
    return out;
  }

  // ---- painting -----------------------------------------------------------------------------------------------------
  let pinned = null;   // (the hashes shown: the selection, read on each paint)
  const shown = () => { pinned = selection(); return pinned; };
  let queued = false;
  function queue() { if (queued || !win.isOpen) return; queued = true; queueMicrotask(() => { queued = false; paint(); }); }
  const ctxFor = (hs) => ({ rerender: queue, toast, readOnly: changes.readOnly || null, hashes: hs.slice() });

  let titling = null;
  function paint() {
    if (!win.isOpen) return;
    // (keep what has focus and the pane's scroll across a repaint)
    const act = document.activeElement && win.el.contains(document.activeElement) ? document.activeElement : null;
    const focusKey = act && act.dataset ? act.dataset.k || act.dataset.item || null : null;
    const typed = act && act.tagName === "INPUT" && act.type !== "range" ? act.value : null;
    const oldPane = win.body.querySelector(".oe-props-pane"), was = oldPane ? oldPane.dataset.view : null, scroll = oldPane ? oldPane.scrollTop : 0;
    const hs = shown();
    untestedBtn.hidden = true;
    if (!hs.length) {
      win.setTitle("Properties", "Nothing selected").setPicture(null);
      win.body.replaceChildren(h("div.z-empty.oe-props-empty", h("b", "No object selected"), h("span", "Click an object in the editor.")));
      win.foot.replaceChildren();
      return;
    }
    const several = hs.length > 1, a = several ? null : now(hs[0]);
    // (a character of the level is its People tile's piece, found by the tile's id: never by its type)
    const person = a && changes.characterOf ? changes.characterOf(a.hash) : null;
    const kp = a ? (person ? kitPiece("npc_" + String(person.base || "").replace(/^Npc_/, "").toLowerCase()) : kitOf(a)) : null;
    const rows = rowsFor(hs), un = untestedOf(a, hs, rows);
    if (several) win.setTitle(`${hs.length} objects`, "Changes all of them").setPicture(null);
    else {
      win.setTitle(shownName(editor, changes, a), [kp ? KIND[kp.category] || kp.category || "Object" : a.camera ? "Camera" : "Game object", kp ? kp.hint : a.camera ? "where a Focus shot looks from" : null].filter(Boolean).join(" · "));
      win.setPicture(null);
      if (M() && M().thumb) { const want = a.hash; M().thumb(kp ? kp.type : a.type).then((u) => { if (u && pinned && pinned.length === 1 && pinned[0] === want) win.setPicture(u); }, () => {}); }
    }
    if (PROOF_TALK && un.length) { untestedBtn.hidden = false; untestedBtn.replaceChildren(mark(), `${un.length} untested`); }
    // (one page, every section on it in order, Advanced folded at the foot: a design decision, 2026-11-15. open({tab}) scrolls
    // to that section)
    const tabs = tabsOf(a, several);
    const jump = jumpTo;
    jumpTo = null;
    const tab = "all", page = { id: tab, parts: [...tabs.filter((s) => !MORE.has(s.id)), ...tabs.filter((s) => MORE.has(s.id))] };
    // (a box whose append skips null: a tab may pass null for "nothing here")
    const box = (sel, attrs) => { const b = h(sel, attrs); b.append = (...kids) => Element.prototype.append.apply(b, kids.flat().filter((x) => x !== null && x !== undefined && x !== false)); return b; };
    const pane = box("div.oe-props-pane", { role: "tabpanel", "data-tab": tab, "data-view": `${hs.join(",")}|${tab}` });
    const c = { ...ctxFor(hs), rows, untested: un, several, run: runFrom, renderRows };
    // (Link's age, first and plain: green Child, red Adult, and the panel's top edge glows that colour, so no time goes on the wrong age's settings (a design decision, 2026-11-15). age.js has the one rule)
    const age = agesOf(hs.map((x) => now(x)));
    for (const k of ["Child", "Adult", "Both", "Mixed"]) win.el.classList.toggle(`age-${k.toLowerCase()}`, age === k);
    // (an added piece in an area with a Child and an Adult map: the toggle, this map's age | Both Ages. Never the other age: a piece is not sent off to
    // the map you are not in (a design decision, 2026-11-18).
    // A one-map area has no toggle (changes.js agesOf: null); a game piece is in its own map only, so it just says)
    const own = !several && a && changes.agesOf ? changes.agesOf(a.hash) : null;
    const here = own && changes.mapAge ? changes.mapAge() : null;
    if (own && here) {
      const pick = (v) => { try { changes.setAges(a.hash, v); } catch (e) { toast(e.message, "warn"); } };
      pane.append(h("div.oe-age.oe-age-pick", { "data-k": "age", "data-age": age },
        h("div.z-seg.oe-age-seg", { role: "group", "aria-label": "Link's age" }, [[here, here], ["both", "Both"]].map(([v, k]) =>
          h(`button.${k.toLowerCase()}` + (own === v ? ".on" : ""), { type: "button", "data-k": `age-${k.toLowerCase()}`, "aria-pressed": String(own === v), title: AGE[k].say,
            onclick: () => { if (own !== v) pick(v); } }, AGE[k].word))),
        h("span.oe-age-say", AGE[age] ? AGE[age].say : "")));
    } else if (age) pane.append(h("div.oe-age", { "data-k": "age", "data-age": age, title: age === "Mixed" ? "" : AGE[age].say },
      h("span.oe-age-dot"), h("b", age === "Mixed" ? "Mixed Ages" : AGE[age].word), h("span.oe-age-say", age === "Mixed" ? "Not all for the same age." : AGE[age].say)));
    const rr = roomRow(hs);
    if (rr) pane.append(rr);
    const folded = [];
    for (const sec of page.parts) {
      const part = box("div.oe-props-part", { "data-part": sec.id });
      try { sec.render(part, a, c); }
      catch (e) { console.error(`editor: properties ${sec.id}`, e); part.replaceChildren(h("div.z-field-say", `Can't draw this part: ${e.message}`)); }
      const head = sec.id === "general" ? null : part.querySelector(":scope > .oe-props-h");
      if (MORE.has(sec.id) && page.parts.length > 1) {
        const d = h("details.oe-props-fold", { "data-more": sec.id }, h("summary", h("span.oe-sec-t", "Advanced")), part);
        if (jump === sec.id) detailsOpen = true;   // (asked for: open, and kept open across repaints)
        if (detailsOpen) d.open = true;
        d.addEventListener("toggle", () => { detailsOpen = d.open; });
        pane.append(d);
      } else if (head && !several) {
        // (a section: one line, its name and what it is set to; open: its own page under it. Its heading stays in the page for whoever reads it there)
        const folds = foldsRead();
        if (jump === sec.id) { folds[sec.id] = true; foldsWrite(folds); }
        const d = h("details.oe-props-fold.oe-props-sec", { "data-sec": sec.id },
          h("summary", h("span.oe-sec-t", titled(head.textContent)), h("span.oe-sec-v", { "data-k": `sum-${sec.id}` })), part);
        d.open = sec.id in folds ? !!folds[sec.id] : !win.panel;
        // (only a toggle by hand is kept: a details made open fires "toggle" by itself, which would save every section as open)
        let was = d.open;
        d.addEventListener("toggle", () => { if (d.open === was) return; was = d.open; const f = foldsRead(); f[sec.id] = d.open; foldsWrite(f); });
        folded.push([sec, part, d]);
        pane.append(d);
      } else pane.append(part);
    }
    for (const b of pane.querySelectorAll(".z-choices")) choicesAsStrip(b);
    // (each fold's one line; again a moment later, for a section that fills itself in after it is drawn: Drops, Contents)
    const say = () => { for (const [sec, part, d] of folded) { const v = d.querySelector(":scope > summary > .oe-sec-v"), s = titled(summaryOf(sec, part, a)); if (v.textContent !== s) { v.textContent = s; v.title = s; } } };
    say();
    if (folded.length) setTimeout(say, 0);   // (a section that draws itself a moment after; a timer, not a frame: a hidden page draws no frames)
    // (and whenever a section's page changes: a list read from the server, an answer picked; until the panel is drawn again)
    if (folded.length && typeof MutationObserver === "function") {
      let q = 0;
      const mo = new MutationObserver(() => { if (!folded[0][2].isConnected) { mo.disconnect(); return; } if (!q) q = setTimeout(() => { q = 0; say(); }, 0); });
      for (const [, part] of folded) mo.observe(part, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["class", "aria-pressed"] });
    }
    // (a locked piece: everything shown, greyed and out of reach, under a note saying why and an Unlock; a design decision, 2026-11-18)
    const shut = hs.filter(isLocked);
    if (shut.length) {
      for (const k of pane.children) k.inert = true;
      pane.classList.add("oe-props-locked");
      const them = shut.length === 1 ? "it" : "them";
      pane.prepend(h("div.oe-props-locknote", { "data-k": "locked-note" }, cardPic("lock"),
        h("span", h("b", "Locked. "), shut.length === hs.length
          ? `${hs.length === 1 ? "This is" : "These are"} the game's own scenery: unlock ${them} first to change ${them}.`
          : `${shut.length} of these are the game's own scenery: unlock them first to change them.`),
        tools.unlockAsk && !ro() ? h("button.z-btn.sm", { type: "button", "data-k": "locked-unlock", title: `Unlock ${them}`, onclick: () => tools.unlockAsk(shut, { after: () => queue() }) }, "Unlock") : null));
    }
    win.body.replaceChildren(h("div.oe-props", pane));
    if (!titling) titling = titleAll(win.body);      // (every card's words in title case, the joining words small: a design decision, 2026-11-15)
    pane.scrollTop = was === pane.dataset.view ? scroll : 0;   // (another page or piece starts at its top)
    if (jump && jump !== tab) {   // (a section asked for on a shared page: scroll to it)
      const at = pane.querySelector(`[data-part="${jump}"]`);
      if (at) pane.scrollTop = Math.max(0, at.getBoundingClientRect().top - pane.getBoundingClientRect().top + pane.scrollTop - 4);
    }
    // the foot: Reset all (each tab's own reset, one undo step), the promise, Done
    const resettable = a ? resettableOf(a) : [];
    if (win.panel) win.foot.replaceChildren();   // (docked: no Done to press; Reset all is under Advanced)
    else win.foot.replaceChildren(
      h("button.z-btn.quiet.oe-props-reset", { type: "button", disabled: ro() || !resettable.length || shut.length > 0, title: "Back to game settings",
        onclick: () => resetAll(a) }, "Reset all"),
      h("span.z-grow"), h("span.oe-props-kept", "Changes are kept."),
      h("button.z-btn.primary.oe-props-done", { type: "button", onclick: () => win.close() }, "Done"));
    if (focusKey) {
      const back = win.el.querySelector(`[data-k="${focusKey}"], [data-item="${focusKey}"]`);
      if (back) { if (typed !== null && back.tagName === "INPUT") back.value = typed; try { back.focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
    }
  }

  // YOUR ROOM (tasks/ROOMS_PLAN.md Step C0, roompick.js): which room the object is in, the truth the picker's dimming shows. One object: its room and
  // "Use" (make its room the active one: placing goes on there); several: "Move to" for all of yours at once (one undo step). Only objects you added have
  // a room here; the game's own say nothing. Shown once the map has a room (with none, every object is Outside and there is nothing to pick)
  function roomRow(hs) {
    if (!changes.rooms || !changes.roomOf) return null;
    const rooms = changes.rooms();
    if (!rooms.length) return null;
    if (hs.length === 1 && changes.roomDoors && changes.roomDoors.row) { const dr = changes.roomDoors.row(hs[0]); if (dr) return dr; }      // (a door: its two sides instead, edit/roomdoors.js)
    const mine = hs.filter((x) => changes.roomOf(x) !== undefined);
    if (!mine.length) return null;
    const nums = [...new Set(mine.map((x) => changes.roomOf(x)))];
    const cur = nums.length === 1 ? nums[0] : undefined, act = changes.activeRoom();
    const label = (n) => (n === null ? "Outside" : `${n} · ${changes.roomName(n)}`);
    const sel = h("select.z-input.oe-room-sel", { "data-k": "room", "aria-label": mine.length > 1 ? `Room of ${mine.length} objects` : "Room", disabled: ro() });
    if (cur === undefined) sel.append(h("option", { value: "", disabled: true, selected: true }, "Mixed rooms"));
    for (const n of [null, ...rooms.map((r) => r.n)]) sel.append(h("option", { value: n === null ? "out" : String(n), selected: cur === n }, label(n)));
    sel.title = cur === undefined ? "Mixed rooms" : label(cur);
    sel.addEventListener("change", () => {
      const n = sel.value === "out" ? null : Number(sel.value);
      try { const k = changes.moveToRoom(mine, n); if (k && mine.length > 1) toast(`${k} object${k === 1 ? "" : "s"} moved to ${n === null ? "Outside" : changes.roomName(n)}.`, "info", { ms: 3000 }); }
      catch (e) { toast(e.message, "warn"); }
    });
    const use = cur !== undefined && cur !== act
      ? h("button.z-btn.sm.oe-room-use", { type: "button", "data-k": "room-use", title: `Make ${cur === null ? "Outside" : changes.roomName(cur)} the active room: what you place goes there` },
        "Use") : null;
    if (use) use.addEventListener("click", () => { try { changes.setActiveRoom(cur); } catch (e) { toast(e.message, "warn"); } });
    return h("div.oe-room", { "data-k": "room-row" }, h("span.oe-room-l", mine.length > 1 ? "Move to" : "Room"), sel, use,
      cur !== undefined && cur === act ? h("span.oe-room-on", { title: "This is the active room" }, "Active") : null);
  }

  const resettableOf = (a) => (a ? tabsOf(a, false).filter((s) => typeof s.reset === "function" && (() => { try { return !!(s.changed && s.changed(a)); } catch (e) { return false; } })()) : []);
  function resetAll(a) { const list = resettableOf(a); if (!list.length) return; changes.gesture(`Reset ${pieceName(editor, changes, a)}`, () => { for (const s of list) s.reset(a); }); queue(); }

  // ---- stepping aside while the view needs a click (a grab, a path, picking a When, a capture) -------------------------
  const busy = () => (editor.state.mode || "view") !== "view" || !!(changes.grab && changes.grab.grabbed) || !!(changes.rails && changes.rails.editing)
    || !!(changes.chestLinks && changes.chestLinks.linking) || !!(changes.snap && changes.snap.placer && changes.snap.placer.active);
  let awayTimer = null;
  function stepAside() {
    if (!win.isOpen || !busy()) return;
    win.away(true);
    if (!awayTimer) awayTimer = setInterval(() => { if (!busy()) { stopAway(); queue(); } }, 200);
  }
  function stopAway() { if (awayTimer) { clearInterval(awayTimer); awayTimer = null; } if (win.awayOn) win.away(false); }
  // run something from the window; when it starts a mode, step aside until it ends
  function runFrom(fn) {
    const was = busy();   // (a mode that was on already, e.g. a grab's snap steps: the window stays)
    try { fn(); } catch (e) { toast(e.message, "error"); }
    if (!was) { stepAside(); setTimeout(stepAside, 0); }   // (a mode that starts a moment later)
    queue();
  }

  // ---- General -----------------------------------------------------------------------------------------------------------
  const btn = (label, { k, run, cls = "", disabled = false, key = null, title = null, icon = null } = {}) =>
    h("button.z-btn" + cls, { type: "button", "data-k": k, disabled: disabled || ro(), title, onclick: () => runFrom(run) }, icon ? wiEl(icon) : null, h("span.z-btn-t", titled(label)), key ? h("span.z-kbd", key) : null);
  const turnStep = () => (M() && M().settings && M().settings.turn) || 90;
  // a small square button with a picture, beside a field (its words are its tip)
  const turnBtn = (k, title, path, run) => { const b = h("button.z-ibtn.oe-turn", { type: "button", "data-k": k, disabled: !rot || ro(), title, "aria-label": title, onclick: () => runFrom(run) });
    b.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${path}</svg>`; return b; };

  // how far above what is under it: a ray down from just above its origin, past the piece itself; else the terrain
  const ray = new THREE.Raycaster();
  let heightMemo = { key: null, v: null };
  function heightOf(a) {
    const key = `${a.hash}:${a.p.join(",")}`;
    if (heightMemo.key === key) return heightMemo.v;
    let v = null;
    const t = editor.scene && editor.scene.three;
    if (t && t.scene) {
      ray.set(new THREE.Vector3(a.p[0], a.p[1] + 0.5, a.p[2]), new THREE.Vector3(0, -1, 0));
      ray.far = 200;
      const skip = new Set([a.hash, ...(changes.companionsOf ? changes.companionsOf(a.hash) : [])]);
      try {
        for (const hit of ray.intersectObject(t.scene, true)) {
          const o = hit.object, ids = o.userData && o.userData.ids;
          if (!o.visible || !o.isMesh) continue;
          const id = Array.isArray(ids) ? ids[hit.instanceId === undefined ? 0 : hit.instanceId] : null;
          if (id && skip.has(id)) continue;
          v = a.p[1] - hit.point.y; break;
        }
      } catch (e) { v = null; }
    }
    if (v === null) { const g = reachOf(editor).heightAt(a.p[0], a.p[2]); if (g !== null && g !== undefined) v = a.p[1] - g; }
    heightMemo = { key, v };
    return v;
  }
  const whereWords = (v) => (v === null ? null : Math.abs(v) < 0.5 ? "On the ground" : v > 0 ? `${fix(v, 1)} m up` : `${fix(-v, 1)} m underground`);

  // a row with a list (a merged piece's parts, makepiece.js): a fold, "Pieces (6)", that shows them, the same names counted ("Wooden Plank ×3"),
  // and the action as a button under them. Open or shut is kept while the editor is open.
  const listOpen = new Set();
  function listFold(r) {
    const counts = new Map();
    for (const x of r.list) { const n = pieceName(editor, changes, editor.objects.get(x)); counts.set(n, (counts.get(n) || 0) + 1); }
    const names = h("div.oe-props-parts", [...counts].map(([n, c]) => h("div.oe-props-pc", h("span", titled(n)), c > 1 ? h("span.oe-props-pc-n", `×${c}`) : null)));
    return h("details.oe-props-more.oe-props-list", { "data-item": r.id, open: listOpen.has(r.id) || null,
      ontoggle: (e) => { if (e.target.open) listOpen.add(r.id); else listOpen.delete(r.id); } },
      h("summary", titled(`${r.listLabel || "Pieces"} (${r.list.length})`)),
      names,
      h("div.oe-props-btns", btn(r.action || r.label, { k: r.id, cls: ".sm", disabled: ro() || !!r.why, title: r.why || null, run: r.run })));
  }
  function renderRows(host, rows) {
    for (const r of rows) {
      if (r.list && r.list.length) { host.append(listFold(r)); continue; }
      if (r.choices) {
        host.append(h("div.z-field.oe-props-choices", { "data-item": r.id },
          h("div.z-field-top", h("span.z-field-name.oe-props-label", titled(r.label), r.untested ? mark() : null)),
          h("div.z-seg.oe-props-seg", { role: "group", "aria-label": r.label }, r.choices.map((c, i) => h("button", { type: "button", class: c.on ? "on" : null,
            "aria-pressed": String(!!c.on), "data-choice": String(i), "data-k": `${r.id}:${i}`, disabled: ro(), onclick: () => runFrom(c.run) }, h("span.oe-props-label", titled(c.label)))))));
        continue;
      }
      // (a tick, "☐ Barred" / "☑ Barred": a switch, its words without the box; a design decision, 2026-11-18)
      const tick = /^([☐☑])\s*/.exec(String(r.label || ""));
      if (tick) {
        const on = tick[1] === "☑";
        host.append(h("button.z-btn.oe-props-row.oe-tick" + (on ? ".on" : ""), { type: "button", "data-item": r.id, role: "switch", "aria-checked": String(on),
          disabled: ro() || !!r.why, title: r.why || null, onclick: () => runFrom(r.run) },
          h("span.oe-props-label", titled(String(r.label).slice(tick[0].length))), r.untested ? mark() : null, r.tag ? h("span.oe-props-tag", r.tag) : null,
          h("span.oe-sw", { "aria-hidden": "true" }), r.why ? h("span.oe-props-why", r.why) : null));
        continue;
      }
      host.append(h("button.z-btn.oe-props-row", { type: "button", "data-item": r.id, disabled: ro() || !!r.why, title: r.why || null, onclick: () => runFrom(r.run) },
        h("span.oe-props-label", titled(r.label)), r.untested ? mark() : null, r.tag ? h("span.oe-props-tag", r.tag) : null,
        h("span.oe-row-go", { "aria-hidden": "true" }), r.why ? h("span.oe-props-why", r.why) : null));
    }
  }
  // a card's small picture (its words are beside it)
  const CARD_PIC = { place: '<path d="M8 1.5v13M1.5 8h13"/><path d="M6.3 3.2 8 1.5l1.7 1.7M6.3 12.8 8 14.5l1.7-1.7M3.2 6.3 1.5 8l1.7 1.7M12.8 6.3 14.5 8l-1.7 1.7"/>',
    lock: '<rect x="3.5" y="7" width="9" height="7" rx="1.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/>' };
  const cardPic = (k) => { const s = h("span.oe-card-pic", { "aria-hidden": "true" }); s.innerHTML = `<svg viewBox="0 0 16 16">${CARD_PIC[k]}</svg>`; return s; };

  // a number field: a letter (drag it to change the number), the number, a unit. commit(v) on Enter, blur or the drag's end
  function numField(letter, value, { k, unit = null, step = 0.05, commit, cls = "", tip = null, digits = 2 } = {}) {
    const input = h("input", { type: "text", inputmode: "decimal", value: fix(value, digits), "data-k": k, disabled: ro(), "aria-label": tip || letter,
      onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } if (e.key === "Escape") { input.value = fix(value, digits); input.blur(); } },
      onfocus: () => input.select(),
      onchange: () => { const v = Number(input.value); if (Number.isFinite(v) && Math.abs(v - value) > 1e-9) commit(v); else input.value = fix(value, digits); } });
    const tag = h("i" + (cls ? `.${cls}` : ""), { title: tip ? `${tip} · drag` : "Drag to change it" }, letter);
    if (!ro()) tag.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const x0 = e.clientX;
      let v = value;
      try { tag.setPointerCapture(e.pointerId); } catch (err) { /* (a synthetic press) */ }
      tag.onpointermove = (m) => { v = value + Math.round(m.clientX - x0) * step * (m.shiftKey ? 0.1 : 1); input.value = fix(v, digits); };
      tag.onpointerup = tag.onpointercancel = () => { tag.onpointermove = tag.onpointerup = tag.onpointercancel = null; if (Math.abs(v - value) > 1e-9) commit(Math.round(v * 1000) / 1000); };
    });
    return h("span.oe-num-f", tag, input, unit ? h("u", unit) : null);
  }
  // a labelled row. Its buttons go on a line of their own under it, the panel's whole width, shared equally, whenever the row also holds a field or has no
  // label (a design decision, 2026-11-15: buttons squeezed to the right had their words cut off, Turn Left / Right beside the dial, Move It under the label)
  const isBtn = (k) => !!k && k.nodeType === 1 && k.classList.contains("z-btn");
  const prow = (label, ...kids) => {
    kids = kids.filter(Boolean);
    const btns = kids.filter(isBtn), rest = kids.filter((k) => !isBtn(k));
    if (!btns.length || (!rest.length && label)) return h("div.oe-pr", h("span.oe-pr-l", label), h("div.oe-pr-c", ...kids));
    const out = document.createDocumentFragment();
    if (rest.length) out.append(h("div.oe-pr", h("span.oe-pr-l", label), h("div.oe-pr-c", ...rest)));
    out.append(h("div.oe-props-btns.oe-pr-btns", { style: { gridTemplateColumns: `repeat(${Math.min(btns.length, 3)}, minmax(0, 1fr))` } }, ...btns));
    return out;
  };
  const AXES = [["X", 0, "x"], ["Y", 1, "y"], ["Z", 2, "z"]];
  // several pieces: line them up on one axis (to the first one picked), or space them evenly between the two end ones
  function align(hs, i) {
    const first = now(hs[0]);
    if (!first) return;
    changes.gesture(`Align ${hs.length} objects`, () => {
      for (const x of hs.slice(1)) { const o = now(x); if (!o) continue; const p = o.p.slice(); p[i] = first.p[i]; changes.move(x, { p }, { skip: hs }); }
    });
  }
  function spread(hs, i) {
    const list = hs.map(now).filter(Boolean).sort((p, q) => p.p[i] - q.p[i]);
    if (list.length < 3) return;
    const lo = list[0].p[i], step = (list[list.length - 1].p[i] - lo) / (list.length - 1);
    changes.gesture(`Space ${list.length} objects evenly`, () => {
      list.forEach((o, n) => { const p = o.p.slice(); p[i] = Math.round((lo + step * n) * 1000) / 1000; changes.move(o.hash, { p }, { skip: hs }); });
    });
  }

  function renderGeneral(host, a, ctx) {
    const hs = ctx.hashes, several = ctx.several;
    const kp = a ? kitOf(a) : null;
    // (a Trigger Box: when it fires, the server's areaBox.fires; only on one placed as a Trigger Box, not on the game's Areas)
    const fires = a && changes.floorBoxOf && changes.floorBoxOf(a.hash) && areaOf(kp) && typeof areaOf(kp).fires === "string" ? areaOf(kp).fires : null;
    if (a) {
      host.append(h("h3.oe-props-h", shownName(editor, changes, a)), kp && kp.hint ? h("p.oe-props-lead", kp.hint) : null);
      if (fires) host.append(h("p.z-field-say", { "data-k": "fires" }, fires.charAt(0).toUpperCase() + fires.slice(1).replace(/\.?$/, ".")));
    } else host.append(h("h3.oe-props-h", `${hs.length} objects`), h("p.oe-props-lead", "Others line up with the first."));   // (several pieces only)
    const step = turnStep();
    // the piece's main buttons, at the top, always the same six in the same places, three a row, one that can't be used greyed, the
    // coloured ones together on the bottom row (a design decision, 2026-11-18): Go To, Model, Duplicate; Logic, Dialogue, Delete. Model and Dialogue come from animview.js, Logic from
    // wirecard.js (ctx.top), each in its place by edit.css's order; one nobody gave is put in greyed. Edit Brain goes under them
    const rowB = h("div.oe-props-btns.oe-top-row.oe-top-tools", { "data-k": "top-tools" });
    const rowC = rowB;
    if (a) rowB.append(h("button.z-btn.sm", { type: "button", "data-k": "go-to", title: "Show in 3D view",
      onclick: () => import("../camera.js").then((m) => m.frame(now(a.hash) || a)).catch(() => {}) }, wiEl("find"), h("span.z-btn-t", "Go To")));
    const info = changes.pieceInfo || null;
    const noDel = info ? hs.map((x) => info.refused(editor.objects.get(x), "delete")).find(Boolean) || null : null;
    if (tools.duplicate) rowC.append(btn("Duplicate", { k: "duplicate", key: "Ctrl+D", cls: ".sm.oe-top-late", title: "Duplicate (Ctrl+D)", run: () => tools.duplicate() }));
    // (a solid red button with a bin, like Logic and Dialogue beside it: a design decision, 2026-11-18)
    if (tools.del) rowC.append(btn("Delete", { k: "delete", key: "Del", icon: "bin", cls: ".sm.danger.oe-top-last", disabled: !!noDel && hs.length === 1, title: noDel || "Delete (Del)", run: () => tools.del() }));
    host.prepend(h("div.oe-props-top", { "data-k": "top" }, rowB, noDel && hs.length === 1 ? h("div.z-field-say.oe-props-keepnote", cardPic("lock"), h("span", noDel)) : null));
    ctx = { ...ctx, top: { find: rowB, view: rowB } };
    const tf = h("div.oe-props-rows.oe-tf", { "data-k": "transform" }, h("div.oe-card-h", cardPic("place"), h("span", "Placement")));
    // Name: its own, any time (a design decision, 2026-11-15); blank: the kit name. Not a
    // character's (its People card names it). The editor's only: the game never sees it
    if (a && changes.setLabel && !(changes.characterOf && changes.characterOf(a.hash))) {
      const was = (changes.labelOf && changes.labelOf(a.hash)) || "";
      const nameIn = h("input.z-input.oe-props-name", { type: "text", value: was, maxlength: "60", spellcheck: "false", "data-k": "name", disabled: ro(),
        placeholder: pieceName(editor, changes, a, { own: false }), "aria-label": "Its own name", title: "Editor-only name" });
      let off = false;
      const save = () => { if (off) return; const v = nameIn.value.replace(/\s+/g, " ").trim(); if (v !== was) runFrom(() => changes.setLabel(a.hash, v)); };
      nameIn.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") nameIn.blur(); if (e.key === "Escape") { off = true; nameIn.value = was; nameIn.blur(); off = false; } });
      nameIn.addEventListener("blur", save);
      tf.append(prow("Name", nameIn));
    }
    // Position: X, Y (height), Z, in metres (one piece); Align and Space evenly (several)
    if (a) {
      tf.append(prow("Position", h("div.oe-xyz", AXES.map(([l, i, c]) => numField(l, a.p[i], { k: `pos-${c}`, cls: c, tip: i === 1 ? "Height (m)" : `${l} (m)`,
        commit: (v) => runFrom(() => { const p = a.p.slice(); p[i] = v; changes.gesture("Move", () => changes.move(a.hash, { p })); }) })))));
    } else {
      tf.append(prow("Align", ...AXES.map(([l, i, c]) => h("button.z-btn.sm", { type: "button", "data-k": `align-${c}`, disabled: ro(),
        title: i === 1 ? "Same height as first" : `Same ${l} as first`, onclick: () => runFrom(() => align(hs, i)) }, i === 1 ? "Height" : l))));
      tf.append(prow("Space", ...AXES.filter(([, i]) => i !== 1).map(([l, i, c]) => h("button.z-btn.sm", { type: "button", "data-k": `spread-${c}`, disabled: ro() || hs.length < 3,
        title: `Between the end objects`, onclick: () => runFrom(() => spread(hs, i)) }, `Evenly on ${l}`))));
    }
    // Facing: the dial, the angle (type one), Turn left / right; More turning under it
    const yaw = a ? deg(a.r[1]) : null;
    const tilted = a && (Math.abs(a.r[0]) > 1e-4 || Math.abs(a.r[2]) > 1e-4);
    const degIn = h("input.z-input.oe-props-deg", { type: "number", step: "any", placeholder: "°", "data-k": "deg", "aria-label": "Degrees to turn",
      onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); turnBy(); } } });
    const turnBy = () => { const v = +degIn.value; if (!Number.isFinite(v) || !v) return; runFrom(() => rot.rotate("y", v, hs)); degIn.value = ""; };
    tf.append(prow("Facing",
      a ? h("div.oe-props-dial", { "aria-hidden": "true", title: tilted ? "Tilted" : null }, h("i", { style: { transform: `rotate(${-yaw}deg)` } })) : null,
      a ? numField("°", yaw, { k: "yaw", step: 1, digits: 0, tip: "Facing (degrees)", commit: (v) => runFrom(() => rot.rotate("y", v - yaw, hs)) }) : null,
      // (two small arrows beside the angle, Q and E: a picture cannot be cut off, the way the words Left and Right were beside the dial)
      turnBtn("turn-left", `Turn Left ${step}° (Q)`, '<path d="M4.2 3v3.6h3.6"/><path d="M4.6 6.4A4.6 4.6 0 1 1 3.6 10"/>', () => rot.rotate("y", step, hs)),
      turnBtn("turn-right", `Turn Right ${step}° (E)`, '<path d="M11.8 3v3.6H8.2"/><path d="M11.4 6.4A4.6 4.6 0 1 0 12.4 10"/>', () => rot.rotate("y", -step, hs))));
    // Height: where it is over the ground
    const up = a ? heightOf(a) : null;
    if (a) tf.append(prow("Height", h("span.z-field-val", { "data-k": "where" }, whereWords(up) || `${fix(a.p[1], 1)} m high`)));
    host.append(tf);
    // (Move It, Bring Here and the tilts: a double-click, the right-click menu and the keys do them too, so they wait in one fold, not on the page all day;
    // at the foot of the Placement card)
    tf.append(h("details.oe-props-more", { "data-k": "more-turning", open: moreOpen || null, ontoggle: (e) => { moreOpen = e.target.open; } },
      h("summary", titled("Move and turn")),
      h("div.oe-props-btns",
        a ? btn("Move it", { k: "move-it", cls: ".sm", title: "Pick it up", disabled: !(changes.grab && changes.grab.grab), run: () => changes.grab.grab(a.hash) }) : null,
        btn("Bring here", { k: "bring", cls: ".sm", title: "To the ground under the camera (B: to the mouse)", run: () => bringHere(editor, changes, hs) })),
      h("div.oe-props-btns",
        btn("Tilt forward", { k: "tilt-fwd", cls: ".sm", disabled: !rot, run: () => rot.rotate("x", 45, hs) }),
        btn("Tilt back", { k: "tilt-back", cls: ".sm", disabled: !rot, run: () => rot.rotate("x", -45, hs) }),
        btn("Lean left", { k: "lean-left", cls: ".sm", disabled: !rot, run: () => rot.rotate("z", 45, hs) }),
        btn("Lean right", { k: "lean-right", cls: ".sm", disabled: !rot, run: () => rot.rotate("z", -45, hs) })),
      h("div.oe-props-btns.oe-props-by", degIn, h("button.z-btn.sm", { type: "button", "data-k": "turn-by", disabled: ro() || !rot, onclick: turnBy }, titled("Turn by")),
        btn("Reset turning", { k: "reset-turning", cls: ".sm", disabled: !rot, run: () => rot.reset(hs) }))));
    if (a) for (const g of generals) { try { g(host, a, ctx); } catch (e) { console.error("editor: properties general block", e); } }
    const ev = a && ((a.raw && a.raw.Dynamic) || a.dynamic || {}).GetEventName;
    if (typeof ev === "string" && ev) host.append(h("div.z-field-say.oe-props-event", "Opening it plays a scene."));
    // the piece's own rows (what other modules add, the sign's text, the contents) that belong here
    const mine = ctx.rows.filter((r) => (r.section || "general") === "general" || !sections.some((s) => s.id === r.section));
    if (mine.length) { const box = h("div.oe-props-rows.oe-rowlist"); renderRows(box, mine); host.append(box); }
    // (a place at the top nobody filled: its button greyed, so the six keep their places)
    if (a) {
      const off = (k, tab, word, why) => {
        if (!rowB.querySelector(`[data-k="${k}"]`)) rowB.append(h("button.z-btn.sm", { type: "button", "data-k": k, disabled: true, title: why }, tabIcon(tab), h("span.z-btn-t", word)));
      };
      off("view-model", "modelsbtn", "Model", "Nothing to look at: it has no model");
      off("wire-logic", "graphbtn", "Logic", "Nothing for Logic: it can't set anything off, and nothing sets it off");
      off("speech", "wordsbtn", "Dialogue", "It has nothing to say");
    }
  }
  let moreOpen = false;

  // ---- Details ---------------------------------------------------------------------------------------------------------
  function renderDetails(host, a, ctx) {
    const kp = kitOf(a), area = [editor.state.area, editor.state.set].filter(Boolean).join(" · ");
    host.append(h("h3.oe-props-h", "Details"),
      h("div.z-field", h("dl.oe-props-kv",
        h("dt", "Game name"), h("dd.oe-mono", { "data-k": "type" }, a.type),
        h("dt", "Position"), h("dd.oe-mono", `x ${fix(a.p[0])}  y ${fix(a.p[1])}  z ${fix(a.p[2])}`),
        h("dt", "Facing"), h("dd.oe-mono", a.r.map((v) => `${Math.round(v / RAD * 10) / 10}°`).join(" · ")),
        h("dt", "Area"), h("dd", area || "—"))));
    const un = ctx.untested;
    if (PROOF_TALK) host.append(h("div.z-field.oe-props-untried",
      h("div.z-field-top", h("span.z-field-name", un.length ? "Untested" : "Nothing untested"), un.length ? mark() : null),
      un.length ? h("ul.oe-props-ulist", un.map((u) => h("li", mark(), h("span", h("b", u.what), h("span.oe-props-why", `: ${u.why}`))))) : null,
      un.length ? h("div.z-field-sub", "These are not yet tried in the game: check them when you play.") : null));
    // (no builders' notes in the panel, too specific for it: design decisions, 2026-11-14 and 2026-11-18.
    // What the piece is and does is the one line under its name, the kit's `hint`)
    const mine = ctx.rows.filter((r) => r.section === "details");
    if (mine.length) { const box = h("div.oe-props-rows.oe-rowlist"); renderRows(box, mine); host.append(box); }
    host.append(rawSettings(a));
    // (every tab's own reset, one undo step: the same as the window's Reset all)
    const resettable = resettableOf(a);
    host.append(h("div.oe-props-btns", h("button.z-btn.sm.quiet", { type: "button", "data-k": "reset-all", disabled: ro() || !resettable.length, title: "Back to game settings",
      onclick: () => resetAll(a) }, "Reset all settings")));
  }
  // the piece's raw settings (v1.0: what is left of the advanced editor): the game's own names and values, as the piece
  // has them now. A value typed keeps its kind (a number stays a number, true / false stay so); × takes a setting this
  // level added away again (the game's own go back to their value); a new one can be added by name.
  const parse = (text, like) => {
    const t = String(text).trim();
    if (typeof like === "number") { const n = Number(t); return Number.isFinite(n) ? n : like; }
    if (typeof like === "boolean") return /^(true|1|yes|on)$/i.test(t);
    if (like === undefined) { if (/^(true|false)$/i.test(t)) return /^true$/i.test(t); if (t !== "" && Number.isFinite(Number(t))) return Number(t); }
    return t;
  };
  const show = (v) => (v !== null && typeof v === "object" ? JSON.stringify(v) : String(v));
  function rawSettings(a) {
    const dyn = (a.raw && a.raw.Dynamic) || a.dynamic || {};
    const orig = editor.objects.original ? editor.objects.original(a.hash) : null, was = (orig && orig.raw && orig.raw.Dynamic) || {};
    const box = h("div.oe-raw", { "data-k": "raw" }, h("div.oe-sec-h", "Raw settings", h("span.oe-sec-n", String(Object.keys(dyn).length))));
    const set = (key, value) => runFrom(() => { try { changes.set(a.hash, key, value); } catch (e) { toast(e.message, "error"); } });
    for (const key of Object.keys(dyn).sort()) {
      const v = dyn[key], plain = v === null || typeof v !== "object";
      const changed = orig ? JSON.stringify(was[key]) !== JSON.stringify(v) : false;
      const input = h("input", { type: "text", value: show(v), "data-raw": key, spellcheck: false, disabled: ro() || !plain, title: plain ? null : "Not editable here",
        onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } if (e.key === "Escape") { input.value = show(v); input.blur(); } },
        onchange: () => { const nv = parse(input.value, v === null ? undefined : v); if (nv !== v) set(key, nv); } });
      box.append(h("div.oe-raw-row" + (changed ? ".changed" : ""), h("span.oe-raw-k", { title: key }, key), input,
        changed && orig ? h("button.oe-raw-x", { type: "button", title: key in was ? "Back to game value" : "Remove this setting", "aria-label": "Reset", disabled: ro(),
          onclick: () => set(key, key in was ? was[key] : null) }, "×") : h("span")));
    }
    if (!Object.keys(dyn).length) box.append(h("div.z-field-sub", "No settings of its own."));
    const nk = h("input.z-input", { type: "text", placeholder: "Setting name", spellcheck: false, "data-k": "raw-key", disabled: ro() });
    const nv = h("input.z-input", { type: "text", placeholder: "Value", spellcheck: false, "data-k": "raw-value", disabled: ro(), onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } } });
    const add = () => { const key = nk.value.trim(); if (!key) { nk.focus(); return; } set(key, parse(nv.value, undefined)); };
    box.append(h("div.oe-raw-add", nk, nv, h("button.z-btn.sm", { type: "button", "data-k": "raw-add", disabled: ro(), onclick: add }, "Add")));
    return box;
  }
  addSection({ id: "general", label: "General", order: 0, render: renderGeneral });
  addSection({ id: "details", label: "Details", order: 1000, render: renderDetails });

  // ---- the API -----------------------------------------------------------------------------------------------------------
  function open(hash = null, { tab = null } = {}) {
    if (hash && editor.objects.get(hash) && !selection().includes(hash) && editor.select) editor.select([hash]);
    const hs = selection();
    if (tab && hs.length === 1) setTab(editor.objects.get(hs[0]), tab);
    stopAway();
    win.open();
    wantOpen(true);
    paint();
    return api;
  }
  const close = () => { win.close(); return api; };
  const toggle = () => (win.isOpen ? close() : open());

  // P (input.js "properties"): open or close it, in the view (not while placing, grabbing or picking)
  const input = changes.input || null;
  const offs = [
    input ? input.on("properties", () => { if ((editor.state.mode || "view") !== "view" || busy()) return false; toggle(); return true; }) : () => {},
    // (Esc as an action, e.g. a gamepad's: closes the window when nothing else is going on; the key itself is win.js's)
    // (docked, v1.0: Esc never hides the panel)
    input ? input.on("cancel", () => { if (win.panel || !win.isOpen || busy() || win.awayOn) return false; win.close(); return true; }, { priority: 45 }) : () => {},
    editor.on("selection:changed", queue),
    editor.on("objects:changed", queue),
    editor.on("layout:loaded", queue),
    changes.on ? changes.on("changes:updated", queue) : () => {},
    changes.on ? changes.on("rooms:active", queue) : () => {},      // (the Room row's "Use" and "Active")
  ];
  // (a design decision, 2026-11-17: the panel starts hidden; a click on a piece (docks.js clickOpensPiece) or P shows it)
  const api = {
    open, close, toggle, addSection, rerender: queue,
    addGeneral: (fn) => { generals.push(fn); queue(); return () => { const i = generals.indexOf(fn); if (i >= 0) generals.splice(i, 1); queue(); }; },
    refresh: () => { if (!busy()) stopAway(); paint(); },
    untestedOf: (hs, o = {}) => { const ok = hs.filter((x) => editor.objects.get(x)); return ok.length ? untestedOf(ok.length === 1 ? now(ok[0]) : null, ok, rowsFor(ok), o) : []; },
    get isOpen() { return win.isOpen; },
    get piece() { const hs = selection(); return win.isOpen && hs.length === 1 ? hs[0] : null; },
    get window() { return win; },
    dispose() { stopAway(); for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } win.dispose(); },
  };
  return api;
}

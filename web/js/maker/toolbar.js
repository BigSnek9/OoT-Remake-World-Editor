// The Maker toolbar's look (MAKER.md section 10): the editing tools' Magnets / Grid snap / Follow ground / Show grid / grid step /
// fade controls (snap/index.js, mounted into the viewer's "view:maker" slot) become square icon buttons in one toolbar in
// the hotbar's style, with a clear on / off state, and the grid's settings (show grid, grid size, fade) move into a
// small drop-down that opens while the Grid button is hovered. The editing tools' elements are kept and only moved and dressed:
// their own handlers and paint (oe-on, aria-pressed, values) keep working. Matched by `data-tool` when the editing tools set it,
// else by their words; anything not recognised stays in the bar as it is.
import { el, on } from "../state.js";
import { VISUALS, visual, setVisual, onVisual } from "../visuals.js";

import * as keymap from "../keymap.js";
import { gizmoOn, setGizmo, onGizmo, initHoverGizmo } from "./hovergizmo.js";
import { gizmoSize, setGizmoSize, onGizmoSize, MIN as GMIN, MAX as GMAX } from "../gizmosize.js";
import { wiresApi } from "../wires.js";
import { kindsHere, setKind, setGroup, setAllKinds, anyKindOn, layersHere, hideLayers, GROUPS as KIND_GROUPS } from "../boxkinds.js";
import { helpMark } from "../tips.js";

// tool -> {name, icon (16 x 16 SVG paths, stroked), action (for the hotkey from the editing tools' key map)}
const TOOLS = {
  magnets: { name: "Magnets", match: /^magnets$/i, action: "magnets", icon: '<path d="M4 2.5v6a4 4 0 0 0 8 0v-6"/><path d="M4 5.5h2.4M9.6 5.5H12"/><path d="M6.4 2.5v6a1.6 1.6 0 0 0 3.2 0v-6"/>' },
  gridSnap: { name: "Grid Snap", match: /^grid snap$/i, action: "gridSnap", icon: '<rect x="2" y="2" width="12" height="12" rx="1.5"/><path d="M6 2v12M10 2v12M2 6h12M2 10h12"/><circle cx="10" cy="10" r="1.6" fill="currentColor"/>' },
  follow: { name: "Follow Ground", match: /^follow ground$/i, action: "followGround", icon: '<path d="M1.5 12.5c2-2.4 3.6-2.4 5.2-.6s3.4 1.8 7.8-1.4"/><path d="M8 2.5v6M5.6 6.2 8 8.6l2.4-2.4"/>' },
  showGrid: { name: "Show Grid", match: /^show grid$/i, action: "gridShow", icon: '<path d="M2 8s2.3-4 6-4 6 4 6 4-2.3 4-6 4-6-4-6-4z"/><circle cx="8" cy="8" r="1.8"/>' },
};

function toolOf(b) {
  if (b.dataset.tool && TOOLS[b.dataset.tool]) return b.dataset.tool;
  const t = (b.dataset.tbText || b.textContent || "").trim();
  return Object.keys(TOOLS).find((k) => TOOLS[k].match.test(t)) || null;
}
// one of the editing tools' buttons as a square icon button (its words kept for screen readers and the tooltip)
function dress(b, id) {
  if (b.classList.contains("tbtn")) return;
  const T = TOOLS[id];
  b.dataset.tbText = b.textContent.trim();
  const desc = (b.getAttribute("title") || b.dataset.tip || "").replace(/^[^:]*:\s*/, "").replace(/\s*\([^)]*\)\s*$/, "");
  b.removeAttribute("title");
  b.dataset.tip = desc ? `${desc}` : T.name;
  if (T.action && keymap.command(T.action)) { b.dataset.keycmd = T.action; delete b.dataset.key; }   // (its key, the user's, live: tips.js)
  b.setAttribute("aria-label", T.name);
  b.classList.add("tbtn");
  b.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${T.icon}</svg><span class="tbl">${T.name}</span>`;
}

function arrange(bar) {
  if (bar.dataset.tbDone) return;
  const btns = [...bar.querySelectorAll("button")];
  const by = {};
  for (const b of btns) { const id = toolOf(b); if (id) { by[id] = b; dress(b, id); } }
  if (!by.gridSnap) return;   // (not the bar this knows)
  bar.dataset.tbDone = "1";
  bar.classList.add("tbar");
  // the Grid group: the button, and a drop-down with show grid, grid size and fade
  const group = el("div", "tgroup");
  bar.insertBefore(group, by.gridSnap);
  group.append(by.gridSnap);
  const sub = el("div", "tsub");
  sub.setAttribute("role", "group");
  sub.setAttribute("aria-label", "Grid settings");
  sub.append(el("div", "tsub-h", "Grid"));
  if (by.showGrid) {
    const row = el("div", "tsub-row");
    by.showGrid.classList.add("tswitch");
    row.append(by.showGrid);
    sub.append(row);
  }
  const step = bar.querySelector("select:not(.oe-turnstep)");
  if (step) { const row = el("label", "tsub-row"); row.append(el("span", null, "Grid Size"), step); step.removeAttribute("title"); sub.append(row); }
  const turn = bar.querySelector("select.oe-turnstep");      // (how far Q / E and Alt+wheel turn a piece: a design decision, 2026-11-15)
  if (turn) { const row = el("label", "tsub-row"); row.append(el("span", null, "Turn Step"), turn); turn.removeAttribute("title"); sub.append(row); }
  const fade = bar.querySelector("label.oe-fade, .oe-fade");
  if (fade) {
    fade.classList.add("tsub-row");
    sub.append(fade);
    const r = fade.querySelector("input[type=range]");
    if (r) {   // (its filled part, as the camera's sliders)
      r.removeAttribute("title");
      const p = () => r.style.setProperty("--p", ((r.value - (r.min || 0)) / ((r.max || 100) - (r.min || 0)) * 100).toFixed(1) + "%");
      r.addEventListener("input", p);
      p();
    }
  }
  group.append(sub);
  hoverGroup(group, by.gridSnap);
  // the other toggles in a fixed order: Magnets, Grid, Follow ground
  if (by.magnets) bar.insertBefore(by.magnets, group);
  if (by.follow) group.after(by.follow);
  // (grid snap and follow ground off the bar for now, a design decision, 2026-11-17: their buttons hidden; G and T still switch them)
  group.hidden = true;
  if (by.follow) by.follow.hidden = true;
  // HIDDEN BOXES & WIRES (a design decision, 2026-11-17): one switch for the wires, the game's triggers, the walls
  // that stop Link and the other walls (horse, enemy, camera); on when all four show
  const boxes = el("button", "tbtn tboxes");
  boxes.type = "button";
  boxes.setAttribute("aria-label", "Hidden Boxes & Logic");
  boxes.dataset.tip = "Shows the hidden boxes, such as triggers and walls, and the Logic lines between objects";
  boxes.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${BOXES_ICON}</svg><span class="tbl">Hidden Boxes &amp; Logic</span>`;
  // (each kind hidden or kept on its own: a design decision, 2026-11-18): hovered, a list of the kinds this map has (boxkinds.js), each with its
  // count and switch, and the wires; the button's click still shows or hides them all (lit while anything shows)
  const anyShown = () => !!wiresApi.all || anyKindOn();
  const bgroup = el("div", "tgroup tboxes-g");
  bar.insertBefore(bgroup, bar.firstChild);
  bgroup.append(boxes);
  const bsub = el("div", "tsub tboxes-sub");
  bsub.setAttribute("role", "group");
  bsub.setAttribute("aria-label", "Hidden boxes and Logic lines to show");
  bgroup.append(bsub);
  // (no colour squares and no subheadings: a design decision, 2026-11-18. Headings since 2026-11-23, when the
  // kinds were regrouped. Each heading is 1-3 words with a (?) card, boxkinds.js GROUPS)
  const kindSw = (label, n, isOn, flip, tip) => {
    const b = el("button", "tbtn tswitch tbk");
    b.type = "button";
    b.append(el("span", "tbl", label));      // (text, never markup: a layer's name is its own)
    if (n != null) b.append(el("span", "tbk-n", String(n)));
    b.title = "";
    if (tip) b.dataset.tip = tip;
    b.classList.toggle("oe-on", isOn);
    b.setAttribute("aria-pressed", String(isOn));
    b.onclick = () => { flip(!isOn); paintBoxes(); };
    return b;
  };
  function paintList() {
    const here = kindsHere();
    const head = el("div", "tsub-h tbk-top");
    head.append(el("span", null, "Hidden Boxes & Wires"));
    const all = el("button", "tbk-all", "Show all");
    all.type = "button";
    all.onclick = () => { wiresApi.setAll(true); setAllKinds(true, { reset: true }); paintBoxes(); };
    const none = el("button", "tbk-all", "Hide all");
    none.type = "button";
    none.onclick = () => { wiresApi.setAll(false); setAllKinds(false); hideLayers(); paintBoxes(); };
    head.append(all, none);
    const list = el("div", "tbk-list");
    list.append(kindSw("Logic Lines", null, !!wiresApi.all, (v) => wiresApi.setAll(v), "The lines between objects that set each other off"));
    const more = layersHere();      // (not Logic pieces: boxkinds.js addLayer; each under its own group's heading, else at the end)
    for (const g of KIND_GROUPS) {
      const xs = here.filter((x) => x.kind.group === g.id), ls = more.filter((l) => (l.group || "other") === g.id);
      if (!xs.length && !ls.length) continue;      // (a group this map has none of: no heading)
      // (the heading: its name switches every kind of it on or off, lit while one shows; its (?) says what the group is)
      const on = xs.some((x) => x.on) || ls.some((l) => l.on());
      const h = el("div", "tbk-g");
      const hb = el("button", "tbk-gh", g.name);
      hb.type = "button";
      hb.dataset.tip = `${g.name}: ${on ? "hide" : "show"} every kind`;
      hb.classList.toggle("oe-on", on);
      hb.setAttribute("aria-pressed", String(on));
      hb.onclick = () => { if (xs.length) setGroup(g.id, !on); for (const l of ls) l.set(!on); paintBoxes(); };
      h.append(hb, helpMark(g.tip));
      list.append(h);
      for (const x of xs) list.append(kindSw(x.kind.name, x.n, x.on, (v) => setKind(x.kind.id, v), x.kind.tip));
      for (const l of ls) list.append(kindSw(l.name, l.count(), l.on(), (v) => l.set(v), l.tip));
    }
    if (!here.length && !more.length) list.append(el("div", "tbk-none", "This map has no hidden boxes."));
    bsub.replaceChildren(head, list);
  }
  const paintBoxes = () => {
    const v = anyShown();
    boxes.classList.toggle("oe-on", v);
    boxes.setAttribute("aria-pressed", String(v));
    if (bgroup.classList.contains("open")) { const top = (bsub.querySelector(".tbk-list") || {}).scrollTop || 0; paintList(); const l = bsub.querySelector(".tbk-list"); if (l) l.scrollTop = top; }
  };
  boxes.onclick = () => { const v = !anyShown(); wiresApi.setAll(v); setAllKinds(v); paintBoxes(); };
  boxes.addEventListener("pointerenter", () => { paintList(); paintBoxes(); });
  boxes.addEventListener("focus", () => paintList());
  for (const ev of ["wires:changed", "walls:changed", "layout:loaded", "boxlayers:changed"]) on(ev, paintBoxes);
  paintList();
  paintBoxes();
  hoverGroup(bgroup, boxes);
  // the Gizmo toggle (hovergizmo.js), after Follow Ground: the toolbar's own button, not the editing tools'
  const giz = el("button", "tbtn tgizmo");
  giz.type = "button";
  giz.setAttribute("aria-label", "Gizmo");
  giz.dataset.tip = "Shows the move gizmo on the surface under the mouse: where a paste lands";
  giz.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${GIZMO_ICON}</svg><span class="tbl">Gizmo</span>`;
  // (a gizmo that can be resized: a design decision, 2026-11-17): hovered, a drop-down with the size of every gizmo (gizmosize.js). Only the size: the
  // button itself turns the guide on and off (a design decision, 2026-11-18)
  const ggroup = el("div", "tgroup");
  bgroup.after(ggroup);
  ggroup.append(giz);
  const gsub = el("div", "tsub");
  gsub.setAttribute("role", "group");
  gsub.setAttribute("aria-label", "Gizmo settings");
  gsub.append(el("div", "tsub-h", "Gizmo"));
  const row = el("label", "tsub-row tsub-size");
  const range = el("input");
  Object.assign(range, { type: "range", min: String(GMIN * 100), max: String(GMAX * 100), step: "5" });
  range.setAttribute("aria-label", "Gizmo size");
  const box = el("input", "tsub-num");
  Object.assign(box, { type: "number", min: String(GMIN * 100), max: String(GMAX * 100), step: "5" });
  box.setAttribute("aria-label", "Gizmo size, percent");
  const pct = el("span", "tsub-unit", "%");
  const nums = el("span", "tsub-nums");
  nums.append(box, pct);
  row.append(el("span", null, "Size"), range, nums);
  gsub.append(row);
  const paintSize = () => {
    const v = Math.round(gizmoSize() * 100);
    range.value = String(v);
    range.style.setProperty("--p", ((v - GMIN * 100) / ((GMAX - GMIN) * 100) * 100).toFixed(1) + "%");
    if (document.activeElement !== box) box.value = String(v);
  };
  range.addEventListener("input", () => setGizmoSize(Number(range.value) / 100));
  box.addEventListener("change", () => { setGizmoSize(Number(box.value) / 100); box.value = String(Math.round(gizmoSize() * 100)); });
  box.addEventListener("keydown", (e) => { if (e.key === "Enter") box.blur(); e.stopPropagation(); });      // (typing a number: not the editor's keys)
  onGizmoSize(paintSize);
  paintSize();
  ggroup.append(gsub);
  hoverGroup(ggroup, giz);
  const paint = (v) => { giz.classList.toggle("oe-on", v); giz.setAttribute("aria-pressed", String(v)); };
  paint(gizmoOn());
  onGizmo(paint);
  giz.onclick = () => setGizmo(!gizmoOn());
  visualsMenu(ggroup);
}

// VISUAL HELPERS (first "Visuals"; renamed as "Visuals" could mean graphics. A design decision, 2026-11-20: the red clipping
// marks can hide what they mark, so they and helpers like them each get a switch in a menu next to Gizmo): after Gizmo, a button whose hover drop-down has a switch per
// helper drawn over the view; the button's click turns them all on or off (lit while any is on), as Hidden Boxes & Wires does. The list and the switches
// are ../visuals.js's (kept in this browser); then "Add all six": Hover outline, Selection box, Drop line, Line-up guides, Enemy ranges, Platform paths.
function visualsMenu(after) {
  const btn = el("button", "tbtn tvisuals");
  btn.type = "button";
  btn.setAttribute("aria-label", "Visual Helpers");
  btn.dataset.k = "visuals";
  btn.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${VISUALS_ICON}</svg><span class="tbl">Visual Helpers</span>`;
  const group = el("div", "tgroup tvisuals-g");
  after.after(group);
  const sub = el("div", "tsub tvisuals-sub");
  sub.setAttribute("role", "group");
  sub.setAttribute("aria-label", "Visual helpers to show");
  group.append(btn, sub);
  const any = () => VISUALS.some((v) => visual(v.id));
  function paint() {
    const a = any();
    btn.classList.toggle("oe-on", a);
    btn.setAttribute("aria-pressed", String(a));
    const head = el("div", "tsub-h tbk-top");
    head.append(el("span", null, "Visual Helpers"));
    const list = el("div", "tbk-list");
    for (const v of VISUALS) {
      const b = el("button", "tbtn tswitch tbk");
      b.type = "button";
      b.dataset.k = "visual-" + v.id;
      b.innerHTML = `<span class="tbl">${v.label}</span>`;
      b.dataset.tip = v.tip;
      const isOn = visual(v.id);
      b.classList.toggle("oe-on", isOn);
      b.setAttribute("aria-pressed", String(isOn));
      b.onclick = () => setVisual(v.id, !visual(v.id));   // (as it is now, not as painted: onVisual repaints)
      list.append(b);
    }
    sub.replaceChildren(head, list);
  }
  btn.onclick = () => { const a = !any(); for (const v of VISUALS) setVisual(v.id, a); };
  paint();
  // (a switch turned elsewhere (a test, the red tint's own setter, another part's call) shows here too: before, a row kept the look it was painted with,
  // and clicking it set the value it already had)
  onVisual(paint);
  hoverGroup(group, btn);
}
// (an eye with a spark: what is drawn over the view to help you see)
const VISUALS_ICON = '<path d="M1.8 8.5S4.2 4.5 8 4.5s6.2 4 6.2 4-2.4 4-6.2 4-6.2-4-6.2-4z"/><circle cx="8" cy="8.5" r="1.9"/><path d="M12.6 1.6v2.2M11.5 2.7h2.2"/>';
// (a box drawn in dashes, and a wire leaving it)
const BOXES_ICON = '<rect x="1.8" y="5.2" width="7.4" height="7.4" rx="1" stroke-dasharray="2 1.6"/><path d="M9.2 8.9c2.2 0 2.2-5.6 4.6-5.6"/><circle cx="13.8" cy="3.3" r="1.2" fill="currentColor"/>';
// (three arrows from one point, and a ring under them)
const GIZMO_ICON = '<ellipse cx="8" cy="11.5" rx="5.5" ry="2"/><path d="M8 11.5V2.5M6.4 4.2 8 2.5l1.6 1.7"/><path d="M8 11.5 13.6 8M12 7.6l1.6.4-.7 1.5"/><path d="M8 11.5 3 8.6M3.5 10.2 3 8.6l1.6-.3"/>';
let gizmoStarted = false;

// a .tgroup's drop-down opens on hover (and on keyboard focus inside), with a short close delay so the pointer can
// travel into it; Escape closes it. Also the camera's and the help's groups (camtools.js).
// A click on a choice or a switch inside applies it and the drop-down stays open, not closing at once (a design decision, 2026-11-13): it closes on a click outside it, Esc, or its button again (pinOnClick).
// (no menus overlapping, a design decision, 2026-11-17: one opening shuts every other, pinned or not)
const GROUPS = new Set();
// (a design decision, 2026-11-18: the Hidden Boxes drop-down and the area's loading card overlapped; the cards
// now move tidily aside instead): while a drop-down is open over the view's bottom-left corner, the loading card and
// the Play card there sit beside it (--dd-x on the view, style.css). Measured only when a group opens or closes, never per frame.
const CORNER = 16 + 400;      // (the cards' left edge and their widest width, in the view)
let ddX = -1;
const side = typeof MutationObserver === "function" ? new MutationObserver(() => {
  const v = document.getElementById("view");
  if (!v) return;
  let x = 0, vr = null;
  for (const g of GROUPS) {
    if (!g.classList.contains("open")) continue;
    const s = g.querySelector(".tsub");
    if (!s) continue;
    vr = vr || v.getBoundingClientRect();
    const r = s.getBoundingClientRect();
    if (r.width && r.left - vr.left < CORNER) x = Math.max(x, Math.round(r.right - vr.left - 16 + 10));
  }
  if (x === ddX) return;
  ddX = x;
  if (x) v.style.setProperty("--dd-x", x + "px"); else v.style.removeProperty("--dd-x");
}) : null;
function shutOthers(group) {
  for (const g of GROUPS) if (g !== group && g.classList.contains("open")) { if (g._unpin) g._unpin(); g.classList.remove("open", "pinned"); }
}
export function hoverGroup(group, btn) {
  let closeT = 0, shut = false;
  GROUPS.add(group);
  if (side) side.observe(group, { attributes: true, attributeFilter: ["class"] });
  // (a reported bug, 2026-11-15: the button's own tip covered the box that opens on the same hover. The box says what the button is, so the button has no tip)
  btn.dataset.notip = "1";
  const open = () => { if (shut) return; clearTimeout(closeT); shutOthers(group); group.classList.add("open"); };
  // (a choice repaints the rows, so the focused one leaves the page and focus falls to the body: pinned, that never
  // closes it. The click still reaches the group: its path was fixed when it began.)
  group.addEventListener("click", (e) => { if (!btn.contains(e.target) && group.classList.contains("open")) { clearTimeout(closeT); group.classList.add("pinned"); } });
  addEventListener("pointerdown", (e) => { if (group.classList.contains("pinned") && !group.contains(e.target)) group.classList.remove("open", "pinned"); }, true);
  const close = () => { clearTimeout(closeT); closeT = setTimeout(() => { if (!group.classList.contains("pinned")) group.classList.remove("open"); }, 160); };
  group.addEventListener("pointerenter", open);
  group.addEventListener("pointerleave", close);
  group.addEventListener("focusin", open);
  group.addEventListener("focusout", (e) => { if (!group.contains(e.relatedTarget)) close(); });
  // Esc, wherever the focus is (after a choice it is on the page, not in here): closes it first, before anything else
  // takes Esc. (The focus goes back to its button without opening it again.)
  addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !group.classList.contains("open")) return;
    group.classList.remove("open", "pinned");
    const f = document.activeElement;
    if (!f || f === document.body || group.contains(f)) { shut = true; btn.focus(); shut = false; }
    e.preventDefault(); e.stopPropagation();
  }, true);
  return { open, close };
}

// dress whatever the editing tools mount into the slot, now and later
export function initToolbar() {
  if (!gizmoStarted) { gizmoStarted = true; initHoverGizmo(); }
  const slot = document.querySelector('[data-slot="view:maker"]');
  if (!slot) return;
  const scan = () => { for (const bar of slot.querySelectorAll('[role="toolbar"], .oe-makerbar')) arrange(bar); };
  Promise.resolve().finally(() => {
    new MutationObserver(scan).observe(slot, { childList: true });
    scan();
  });
}
const keyFor = (action) => keymap.wordsOf(action);      // (the user's key for an action: ../keymap.js)
export const _test = { arrange, toolOf, keyFor };
// a click keeps a hover drop-down open (pinned) until a second click, a click outside it or Esc. (Before: the hover
// had opened it, so the click closed it again.)
export function pinOnClick(group, btn, before) {
  const pin = (on) => {
    if (on) shutOthers(group);
    group.classList.toggle("pinned", on); group.classList.toggle("open", on);
    btn.classList.toggle("oe-on", on); btn.setAttribute("aria-expanded", String(on));
  };
  btn.addEventListener("click", () => { if (before) before(); pin(!group.classList.contains("pinned")); });
  // (a click on a choice inside pins it too, so its button shows it open and a click on it closes it)
  group.addEventListener("click", (e) => { if (!btn.contains(e.target) && group.classList.contains("open")) pin(true); });
  addEventListener("pointerdown", (e) => { if (group.classList.contains("pinned") && !group.contains(e.target)) pin(false); }, true);
  addEventListener("keydown", (e) => { if (e.key === "Escape" && btn.getAttribute("aria-expanded") === "true") pin(false); }, true);
  group._unpin = () => { if (group.classList.contains("pinned")) pin(false); };
  return pin;
}

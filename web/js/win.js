// Windows (UI_DESIGN.md 2.5 and 3.1): one component for Properties, All pieces, Controls, the sign
// box and every dialog. Drag a window by its title bar; it remembers its place (and dock) per browser under
// "maker.win.<id>"; a double-click on the title puts it back; it never leaves the screen (120 px stay visible, pulled
// back in when the browser window shrinks); a press brings it to the front; Esc closes the top one (after a menu or a
// mode); away(true) steps it aside while the view needs a click. Modal windows (dialogs) open centred and dim the rest; they are dragged by the title
// too, for that time only (a design decision, 2026-11-18), a double-click on the title centres them again.
// Keys pressed in a window's fields (typing, arrows on a slider) never reach the camera.
//   const w = makeWindow({id, title, sub?, width, height?, place?(rect) → [x, y], dock?: ["right", "left"] | false,
//                         modal?, onClose?, cls?, resize?: {min() → [w, h]}, onResize?(), escape?() → true when it used Esc})
//   w.el, w.body, w.foot, w.actions; w.open(), close(), toggle(), isOpen; setTitle(title, sub?), setPicture(url | node)
//   w.away(on), front(), reset(), dispose(), size (its remembered [w, h] or null), setSize(w, h)
// MAKER 32: `resize` lets a window be sized from any edge or corner (8 handles); the size is remembered with its place,
// never under `min()` nor over the screen; a double-click on the title puts place and size back. `escape` is asked
// first when Esc would close it (the Toolbox clears its search first).
//   windows: {get(id), top(), closeTop(), resetAll(), list()}
// v1.0: `panel: "left" | "right"` docks the window in that side's dock (#dockleft / #dockright, index.html) instead of
// floating it: no dragging, no sizing of its own (the dock's edge is dragged, docks.js), Esc never closes it, away()
// does nothing (it is beside the view, not over it), its × folds the dock (`key`: the key that shows it again, for the
// tip). Without that dock on the page (the test page) it is a floating window as before.
// `popout: true` (with `panel`; a design decision, 2026-11-15): its title bar has Pop out, which makes it a
// floating window (moved, sized, remembered as any), and then Anchor, which puts it back in the dock. A panel of the left dock opened there closes the
// other panel docked there (one at a time); popped out, any number are open. w.popped, w.popOut(on).
// `stack: true` (with `panel`; a design decision, 2026-11-16): a
// small panel that shares its dock, at the bottom: opening it closes no other panel there, and another opening there never closes it. w.stack.
import { el, local, S } from "./state.js";
// (a docked panel's slide out, style.css dock-out: its length; none when the system asks for less motion)
const LEAVE_MS = 190, OPEN_MS = 260;      // (style.css: the panel's .18s slide out, .24s slide in)
const REDUCED = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };
// (a panel that stays open in a dock while another opens or shuts beside it glides to its new place instead of jumping there: Ground fills the
// dock alone and sits at its foot under Pieces. A reported bug, 2026-11-18: with both open, closing Pieces made Ground snap
// back roughly; every combination must move smoothly. FLIP: each shown panel's top read once before the change and once after (one layout,
// on an open or a shut only), then a transform-only animation from the old place; a stacked panel arriving under another rises from the foot)
const GLIDE_MS = 220;
let gliding = 0;
function glide(dock, change) {
  if (gliding || !dock || REDUCED() || !dock.classList.contains("open") || typeof Element.prototype.animate !== "function") { change(); return; }
  const was = new Map();
  for (const c of dock.children) if (!c.hidden) was.set(c, c.offsetTop);
  gliding++;
  try { change(); } finally { gliding--; }
  if (!dock.classList.contains("open")) return;
  const ease = { duration: GLIDE_MS, easing: "cubic-bezier(.2, .8, .2, 1)" };
  for (const c of dock.children) {
    if (c.hidden) continue;
    const top = c.offsetTop, t0 = was.get(c);
    if (t0 === undefined) { if (top > 0 && was.size) c.animate([{ transform: `translateY(${c.offsetHeight}px)` }, { transform: "none" }], ease); continue; }
    if (t0 !== top) c.animate([{ transform: `translateY(${t0 - top}px)` }, { transform: "none" }], ease);
  }
}

const KEY = (id) => "maker.win." + id;
const SMALL = 1500, SCALE = 540 / 620;   // (below 1500 px wide, sizes shrink as the Properties window does)
const KEEP = 120;                        // px of a window that always stay on screen
const Z0 = 12, Z1 = 19;                  // windows' z-index range: over the view's bars, under menus (20) and tips
const MODAL_Z = 45;
const all = new Map();                   // id -> window
let order = [];                          // open windows, front last
let layer = null, mlayer = null, dim = null;   // (two layers: windows under menus, dialogs over everything but tips)

const ICON = {
  grip: '<circle cx="6" cy="4" r="1.1"/><circle cx="10" cy="4" r="1.1"/><circle cx="6" cy="8" r="1.1"/><circle cx="10" cy="8" r="1.1"/><circle cx="6" cy="12" r="1.1"/><circle cx="10" cy="12" r="1.1"/>',
  x: '<path d="M4 4l8 8M12 4l-8 8"/>',
  foldl: '<path d="M9.5 4.5L6 8l3.5 3.5"/><path d="M3 3v10"/>',
  foldr: '<path d="M6.5 4.5L10 8l-3.5 3.5"/><path d="M13 3v10"/>',
  dock: '<rect x="2" y="3" width="12" height="10" rx="1.6"/><path d="M10 3v10"/>',
  popout: '<path d="M9 2.5h4.5V7M13.5 2.5 8 8M11.5 9.5v3a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1h3"/>',
  anchor: '<rect x="2.5" y="3.5" width="11" height="9" rx="1.2"/><path d="M6.5 3.5v9M12 8H9M10.3 6.3 8.6 8l1.7 1.7"/>',
};
const svg = (k, fill) => `<svg viewBox="0 0 16 16" aria-hidden="true" class="z-ic${fill ? " fill" : ""}">${ICON[k]}</svg>`;
const scaled = (px) => (px && innerWidth < SMALL ? Math.round(px * SCALE) : px);

function host(modal) {
  if (modal) { if (!mlayer || !mlayer.isConnected) { mlayer = el("div", "z-layer modal"); document.body.append(mlayer); } return mlayer; }
  if (!layer || !layer.isConnected) { layer = el("div", "z-layer"); document.body.append(layer); }
  return layer;
}
// the area windows live in: under the top bar, the whole browser window wide
function area() {
  const top = document.getElementById("top");
  const t = top && top.offsetParent !== null ? Math.round(top.getBoundingClientRect().bottom) : 0;
  return { left: 0, top: t, right: innerWidth, bottom: innerHeight };
}
function restack() {
  order = order.filter((w) => w.isOpen);
  let z = Z0;
  for (const w of order) if (!w.modal) w.el.style.zIndex = String(Math.min(Z1, z++));
  const modal = order.filter((w) => w.modal);
  if (dim) dim.hidden = !modal.some((w) => !w.awayOn);
  modal.forEach((w, i) => { w.el.style.zIndex = String(MODAL_Z + 1 + i); });
}

export function makeWindow(o) {
  const id = String(o.id || "");
  if (!id) throw new Error("a window needs an id");
  if (all.has(id)) all.get(id).dispose();
  const sides = Array.isArray(o.dock) ? o.dock.filter((s) => s === "right" || s === "left") : [];
  const modal = !!o.modal;
  const dockEl = !modal && o.panel ? document.getElementById("dock" + o.panel) : null, canPop = !!(dockEl && o.popout);
  if (dockEl) sides.length = 0;
  const saved = (!modal && (!dockEl || canPop) && local.get(KEY(id), null)) || {};
  let out = canPop && !!saved.out, panel = !!dockEl && !out;      // (a dock panel popped out is a floating window until it is anchored back)
  const rsOpt = !modal && o.resize ? o.resize : null;
  let rs = panel ? null : rsOpt;
  const st = { x: +saved.x, y: +saved.y, user: !modal && Number.isFinite(+saved.x) && Number.isFinite(+saved.y),
    dock: sides.includes(saved.dock) ? saved.dock : null,
    w: rsOpt && +saved.w > 0 ? +saved.w : null, h: rsOpt && +saved.h > 0 ? +saved.h : null };
  const save = () => {
    if (modal || (panel && !canPop)) return;
    const sized = st.w || st.h;
    local.set(KEY(id), st.user || st.dock || sized || out ? { x: st.user ? Math.round(st.x) : null, y: st.user ? Math.round(st.y) : null, dock: st.dock,
      ...(sized ? { w: st.w ? Math.round(st.w) : null, h: st.h ? Math.round(st.h) : null } : {}), ...(out ? { out: true } : {}) } : null);
  };

  const box = el("section", "z-win" + (modal ? " modal" : "") + (panel ? " z-panel" : "") + (o.panel && o.stack ? " z-stack" : "") + (o.cls ? " " + o.cls : ""));
  box.setAttribute("role", "dialog");
  box.dataset.win = id;
  if (modal) box.setAttribute("aria-modal", "true");
  const head = el("header", "z-win-head");
  let grip = null;
  if (!modal && (!panel || canPop)) { head.insertAdjacentHTML("beforeend", `<span class="z-win-grip">${svg("grip", true)}</span>`); grip = head.lastChild; }
  const gripTip = () => { if (grip) grip.hidden = panel; if (!panel) head.dataset.tip = "Drag to move"; else delete head.dataset.tip; };
  gripTip();
  const pic = el("span", "z-win-pic");
  pic.hidden = true;
  const words = el("div", "z-win-words");
  const ttl = el("div", "z-win-title"), sub = el("div", "z-win-sub");
  words.append(ttl, sub);
  const actions = el("div", "z-win-actions");
  head.append(pic, words, el("span", "z-grow"), actions);
  let dockBtn = null;
  if (sides.length) {
    dockBtn = el("button", "z-ibtn z-win-dock");
    dockBtn.type = "button";
    dockBtn.innerHTML = svg("dock");
    dockBtn.onclick = () => { const i = st.dock ? sides.indexOf(st.dock) + 1 : 0; st.dock = i < sides.length ? sides[i] : null; apply(); save(); };
    head.append(dockBtn);
  }
  let popBtn = null;
  if (canPop) {
    popBtn = el("button", "z-ibtn z-win-pop");
    popBtn.type = "button";
    popBtn.dataset.k = "win-pop";
    popBtn.onclick = () => w.popOut(panel);
    head.append(popBtn);
  }
  const xBtn = el("button", "z-ibtn z-win-x");
  xBtn.type = "button";
  const paintHead = () => {
    xBtn.innerHTML = svg(panel ? (o.panel === "left" ? "foldl" : "foldr") : "x");
    xBtn.dataset.tip = panel ? `Hide${o.key ? ` (${o.key})` : ""}` : "Close (Esc)";
    xBtn.setAttribute("aria-label", panel ? "Hide" : "Close");
    if (popBtn) {
      popBtn.innerHTML = svg(panel ? "popout" : "anchor");
      popBtn.dataset.tip = panel ? "Pop out" : `Put back`;
      popBtn.setAttribute("aria-label", panel ? "Pop out" : "Anchor back");
    }
    gripTip();
  };
  paintHead();
  xBtn.onclick = () => w.close();
  head.append(xBtn);
  const body = el("div", "z-win-body"), foot = el("footer", "z-win-foot");
  box.append(head, body, foot);
  box.hidden = true;
  (panel ? dockEl : host(modal)).append(box);
  // a docked panel shut while its dock stays out (another panel takes its place, or stays beside it): drawn a moment where it was, fading out over
  // them (style.css .z-swapout: hidden, no clicks), not gone at once, nor sliding out under them
  const swapOut = (c) => {
    c.classList.remove("z-leaving");
    if (REDUCED()) return;
    const r = c._was || { top: 0, height: dockEl.clientHeight };
    c.style.setProperty("--so-top", r.top + "px");
    c.style.setProperty("--so-h", r.height + "px");
    c.classList.add("z-swapout");
    clearTimeout(c._swapOutT);
    c._swapOutT = setTimeout(() => c.classList.remove("z-swapout"), 220);
  };
  const dockSync = () => {
    if (!dockEl) return;
    const shown = [...dockEl.children].some((c) => !c.hidden), was = dockEl.classList.contains("open") || dockEl.classList.contains("leaving");
    dockEl.classList.toggle("open", shown);
    if (shown && !was && !REDUCED()) {      // (the dock coming out: its panel slides in, style.css .opening)
      dockEl.classList.add("opening");
      clearTimeout(dockEl._openT);
      dockEl._openT = setTimeout(() => { dockEl.classList.remove("opening"); dispatchEvent(new CustomEvent("dock:settled", { detail: { side: o.panel } })); }, OPEN_MS);
    }
    // (a design decision, 2026-11-17): the dock's last panel
    // hidden slides out (transform and opacity only, style.css .z-leaving) and the dock folds after it, so the view resizes once, at the end.
    // Its state is shut at once (isOpen false, no "open"); only the drawing waits.
    // (a panel hidden while another stays open there, Ground under Pieces: gone at once, and the other takes its room. It used to keep .z-leaving, drawn
    // see-through over the bottom of the dock until the whole dock folded: it left a mark, a reported bug, 2026-11-17)
    // (now it fades out where it was, over the others, instead: .z-swapout. A reported bug, 2026-11-18: Logic's Add a node and Ground vanished, then snapped back)
    if (shown) for (const c of dockEl.children) if (c.hidden && c.classList.contains("z-leaving")) swapOut(c);
    const leaving = !shown && [...dockEl.children].some((c) => c.classList.contains("z-leaving"));
    dockEl.classList.toggle("leaving", leaving);
    clearTimeout(dockEl._leaveT);
    if (leaving) dockEl._leaveT = setTimeout(() => { dockEl.classList.remove("leaving"); for (const c of dockEl.children) c.classList.remove("z-leaving"); }, LEAVE_MS);
    dispatchEvent(new CustomEvent("dock:changed", { detail: { side: o.panel } }));
  };

  // (a resizable window: its own size, at least min() and at most the screen; else the size it was made with)
  const minOf = () => { const m = rs && typeof rs.min === "function" ? rs.min() : null; return Array.isArray(m) ? m : [240, 160]; };
  const size = () => {
    const a = area();
    if (rs) {
      const [mw, mh] = minOf(), maxW = a.right - a.left - 24, maxH = a.bottom - a.top - 24;
      const ww = st.w || scaled(o.width) || 0, hh = st.h || scaled(o.height) || 0;
      box.style.width = ww ? `${Math.round(Math.max(Math.min(mw, maxW), Math.min(ww, maxW)))}px` : "";
      box.style.height = hh && !st.dock ? `${Math.round(Math.max(Math.min(mh, maxH), Math.min(hh, maxH)))}px` : "";
      box.style.minWidth = `${Math.min(mw, maxW)}px`;
      box.style.maxHeight = "none";
      return;
    }
    box.style.width = o.width ? `min(${scaled(o.width)}px, calc(100vw - 24px))` : "";
    box.style.height = o.height && !st.dock ? `min(${scaled(o.height)}px, calc(100vh - ${area().top + 24}px))` : "";
  };
  function apply() {
    if (!w.isOpen || panel) return;
    size();
    const a = area();
    box.classList.toggle("docked", !!st.dock);
    if (dockBtn) {
      dockBtn.classList.toggle("on", !!st.dock);
      const next = st.dock ? sides[sides.indexOf(st.dock) + 1] : sides[0];
      dockBtn.dataset.tip = next ? `Dock to the ${next}` : "Float";
      dockBtn.setAttribute("aria-label", dockBtn.dataset.tip);
    }
    if (modal && !st.user) {
      const r = box.getBoundingClientRect();
      box.style.left = Math.round((a.left + a.right - r.width) / 2) + "px";
      box.style.top = Math.round(Math.max(a.top + 12, (a.top + a.bottom - r.height) / 2)) + "px";
      return;
    }
    if (st.dock) {
      box.dataset.dock = st.dock;
      box.style.top = a.top + 12 + "px";
      box.style.left = st.dock === "left" ? "12px" : "";
      box.style.right = st.dock === "right" ? "12px" : "";
      return;
    }
    delete box.dataset.dock;
    box.style.right = "";
    const r = box.getBoundingClientRect();
    if (!st.user) {
      const p = typeof o.place === "function" ? o.place(r, a) : null;
      [st.x, st.y] = Array.isArray(p) ? p : [(a.left + a.right - r.width) / 2, a.top + Math.max(12, (a.bottom - a.top - r.height) / 3)];
    }
    st.x = Math.max(a.left + KEEP - r.width, Math.min(st.x, a.right - KEEP));
    st.y = Math.max(a.top + 4, Math.min(st.y, a.bottom - 48));
    box.style.left = Math.round(st.x) + "px";
    box.style.top = Math.round(st.y) + "px";
  }

  // drag by the title bar (not its buttons); a docked window comes off the side where it is
  head.addEventListener("pointerdown", (e) => {
    if (panel || e.button !== 0 || e.target.closest("button, input, select, a")) return;
    e.preventDefault();
    const r = box.getBoundingClientRect();
    if (st.dock) { st.dock = null; st.user = true; st.x = r.left; st.y = r.top; apply(); }
    const ox = e.clientX - r.left, oy = e.clientY - r.top;
    let moved = false;
    try { head.setPointerCapture(e.pointerId); } catch (err) { /* (a synthetic press: no capture) */ }
    box.classList.add("dragging");
    head.onpointermove = (m) => { moved = true; st.user = true; st.x = m.clientX - ox; st.y = m.clientY - oy; apply(); };
    head.onpointerup = head.onpointercancel = () => {
      head.onpointermove = head.onpointerup = head.onpointercancel = null;
      box.classList.remove("dragging");
      if (moved) save();
    };
  });
  head.addEventListener("dblclick", (e) => {
    if (panel || e.target.closest("button")) return;
    if (modal) { st.user = false; apply(); } else w.reset();
  });
  // sizing from any edge or corner (MAKER 32): the opposite edges stay where they are
  if (rsOpt) {
    box.classList.toggle("z-sizable", !panel);
    for (const edge of ["n", "s", "e", "w", "ne", "nw", "se", "sw"]) {
      const hdl = el("div", "z-win-rs");
      hdl.dataset.edge = edge;
      hdl.setAttribute("aria-hidden", "true");
      hdl.addEventListener("pointerdown", (e) => {
        if (e.button !== 0 || panel) return;
        e.preventDefault(); e.stopPropagation();
        // (its layout box, not its drawn one: the opening pop scales it for a moment)
        const l = box.offsetLeft, tp = box.offsetTop, wd = box.offsetWidth, ht = box.offsetHeight;
        const r = { left: l, top: tp, width: wd, height: ht, right: l + wd, bottom: tp + ht }, x0 = e.clientX, y0 = e.clientY;
        try { hdl.setPointerCapture(e.pointerId); } catch (err) { /* (a synthetic press) */ }
        box.classList.add("dragging", "sizing");
        hdl.onpointermove = (m) => w.sizeBy(edge, r, m.clientX - x0, m.clientY - y0);
        hdl.onpointerup = hdl.onpointercancel = () => {
          hdl.onpointermove = hdl.onpointerup = hdl.onpointercancel = null;
          box.classList.remove("dragging", "sizing");
          save();
        };
      });
      box.append(hdl);
    }
  }
  box.addEventListener("pointerdown", () => { if (!panel) w.front(); }, true);
  // keys in a window's fields stay there (the camera flies on WASD and arrows); Esc goes on to close it
  box.addEventListener("keydown", (e) => {
    if (e.key === "Escape") return;
    const t = e.target;
    if (t.matches && (t.matches("input, select, textarea, [contenteditable]") || /^Arrow/.test(e.key))) e.stopPropagation();
  });

  const w = {
    id, el: box, body, foot, actions, modal,
    get panel() { return panel; },
    get popped() { return out; },
    stack: !!(o.panel && o.stack),
    // a dock panel popped out (true) or anchored back (false): moved between the dock and the window layer, open as it was
    popOut(on = panel) {
      if (!canPop || !!on === out) return w;
      const was = w.isOpen;
      if (was) { box.hidden = true; order = order.filter((x) => x !== w); restack(); }
      out = !!on; panel = !out; rs = panel ? null : rsOpt;
      box.classList.toggle("z-panel", panel);
      box.classList.toggle("z-sizable", !!rs);
      box.classList.remove("docked", "away", "dragging", "sizing");
      box.inert = false;
      if (panel) { for (const k of ["left", "top", "right", "width", "height", "minWidth", "maxHeight", "zIndex"]) box.style[k] = ""; delete box.dataset.dock; }
      (panel ? dockEl : host(false)).append(box);
      paintHead();
      save();
      dockSync();
      if (was) w.open();
      if (typeof o.onPop === "function") { try { o.onPop(out); } catch (err) { console.error(err); } }
      return w;
    },
    get isOpen() { return !box.hidden; },
    get awayOn() { return box.classList.contains("away"); },
    open() {
      if (panel) { glide(dockEl, () => {
        // (one panel docked on the left at a time: a design decision, 2026-11-15)
        // (a stacked panel shares the dock: it closes none, and none closes it)
        if (o.panel === "left" && !o.stack) for (const c of [...dockEl.children]) if (c !== box && !c.hidden) { const other = all.get(c.dataset.win); if (other && other.stack) continue; if (other && other !== w) other.close(); else { c._was = { top: c.offsetTop, height: c.offsetHeight }; c.hidden = true; c.classList.add("z-leaving"); } }
        // (another panel taking the dock: the one it takes the place of fades out over it while it fades in, not gone at once, nor sliding out
        // under it; one shut a moment before by other code, sliding out, too: a smooth swap, not a sharp one, a design decision, 2026-11-18)
        for (const c of dockEl.children) if (c !== box && c.classList.contains("z-leaving")) swapOut(c);
        box.classList.remove("z-leaving", "z-swapout");      // (itself, shut a moment ago and opened again)
        // (a tab's panel taking a dock already out: a short fade, style.css .z-swapin; a dock coming out slides instead)
        if (box.hidden && (dockEl.classList.contains("open") || dockEl.classList.contains("leaving")) && !REDUCED()) {
          box.classList.add("z-swapin");
          clearTimeout(box._swapT);
          box._swapT = setTimeout(() => box.classList.remove("z-swapin"), 240);
        }
        box.hidden = false; dockSync(); }); return w;
      }
      if (modal && !dim) { dim = el("div", "z-dim"); dim.hidden = true; dim.style.zIndex = String(MODAL_Z); host(true).prepend(dim); }
      const was = w.isOpen;
      box.hidden = false;
      if (!was) { box.classList.remove("z-in"); void box.offsetWidth; box.classList.add("z-in"); }
      w.front();
      apply();
      return w;
    },
    close() {
      if (!w.isOpen) return w;
      const shut = () => {
        if (panel) box._was = { top: box.offsetTop, height: box.offsetHeight };      // (where it was: it fades out there, swapOut)
        box.hidden = true;
        box.classList.remove("away");
        if (panel && !REDUCED()) box.classList.add("z-leaving");      // (drawn while it slides out: dockSync)
        if (panel) dockSync(); else { restack(); if (canPop) dockSync(); }
      };
      if (panel) glide(dockEl, shut); else shut();
      if (typeof o.onClose === "function") { try { o.onClose(); } catch (err) { console.error(err); } }
      return w;
    },
    toggle() { return w.isOpen ? w.close() : w.open(); },
    setTitle(title, subtitle) {
      ttl.textContent = title == null ? "" : String(title);
      sub.textContent = subtitle == null ? "" : String(subtitle);
      sub.hidden = !sub.textContent;
      box.setAttribute("aria-label", ttl.textContent);
      return w;
    },
    setPicture(p) {
      pic.replaceChildren();
      if (typeof p === "string" && p) { const i = el("img"); i.src = p; i.alt = ""; i.draggable = false; pic.append(i); }
      else if (p instanceof Node) pic.append(p);
      pic.hidden = !pic.childNodes.length;
      return w;
    },
    away(on) { if (panel) return w; box.classList.toggle("away", !!on); box.inert = !!on; restack(); return w; },
    front() { if (panel) return w; order = order.filter((x) => x !== w); order.push(w); restack(); return w; },
    reset() { if (panel) return w; st.user = false; st.dock = null; st.w = st.h = null; save(); apply(); if (rs && o.onResize) o.onResize(); return w; },
    // (a resizable window) its remembered size, or null; setSize(w, h) sizes it (kept within min() and the screen)
    get size() { return st.w || st.h ? [st.w, st.h] : null; },
    setSize(ww, hh) { if (!rs) return w; st.w = ww; st.h = hh; apply(); const r = box.getBoundingClientRect(); st.w = r.width; st.h = r.height; save(); if (o.onResize) o.onResize(); return w; },
    // an edge or corner dragged by (dx, dy) from the rectangle r the drag started with
    sizeBy(edge, r, dx, dy) {
      if (!rs) return w;
      const [mw, mh] = minOf(), a = area();
      let { left, top, width, height } = r;
      if (edge.includes("e")) width = Math.min(Math.max(mw, r.width + dx), a.right - left);
      if (edge.includes("s")) height = Math.min(Math.max(mh, r.height + dy), a.bottom - top);
      if (edge.includes("w")) { width = Math.min(Math.max(mw, r.width - dx), r.right - a.left); left = r.right - width; }
      if (edge.includes("n")) { height = Math.min(Math.max(mh, r.height - dy), r.bottom - a.top - 4); top = r.bottom - height; }
      st.w = width; st.h = height; st.user = true; st.x = left; st.y = top;
      apply();
      if (o.onResize) o.onResize();
      return w;
    },
    dispose() { w.close(); box.remove(); all.delete(id); dockSync(); },
    // (tests: where it is and what it remembers)
    get state() { return { x: st.x, y: st.y, user: st.user, dock: st.dock, w: st.w, h: st.h }; },
    place: apply,
    escape: typeof o.escape === "function" ? o.escape : null,
  };
  w.setTitle(o.title || id, o.sub);
  all.set(id, w);
  return w;
}

export const windows = {
  get: (id) => all.get(id) || null,
  top: () => { const o = order.filter((w) => w.isOpen && !w.awayOn); return o.length ? o[o.length - 1] : null; },
  closeTop() { const w = windows.top(); if (w) w.close(); return !!w; },
  resetAll() {
    for (const w of all.values()) w.reset();
    try { for (const k of Object.keys(localStorage)) if (k.startsWith("mapeditor.maker.win.")) localStorage.removeItem(k); } catch (e) { /* (private mode) */ }
  },
  list: () => [...all.keys()],
};

// Esc closes the top window: after a menu (ui.js, earlier) and a mode (placing, picking, a path, a grab: the editing tools')
addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || e.defaultPrevented) return;
  if (document.querySelector(".menu:not(.leaving), .oe-pmenu, .oe-rotmenu")) return;   // (a menu first, even one opened in a window)
  // (a docked panel with the focus: its own use of Esc first, the Toolbox clears its search; it never closes)
  for (const p of all.values()) {
    if (p.panel && p.isOpen && typeof p.escape === "function" && p.el.contains(document.activeElement) && p.escape()) { e.preventDefault(); e.stopPropagation(); return; }
  }
  const w = windows.top();
  if (!w) return;
  const inMode = S.mode !== "view" || document.getElementById("app")?.classList.contains("in-mode");
  if (inMode && !w.modal) return;
  if (typeof w.escape === "function" && w.escape()) { e.preventDefault(); e.stopPropagation(); return; }   // (MAKER 32: its own first)
  const t = e.target;
  if (t && t.matches && t.matches("input:not([type=range]):not([type=checkbox]), textarea") && t.value && w.el.contains(t)) return;   // (a field clears itself first)
  e.preventDefault();
  e.stopPropagation();
  w.close();
}, true);
addEventListener("resize", () => { for (const w of all.values()) if (w.isOpen) w.place(); });

// Small UI helpers: menus/popovers, icons, the role glyph.
import { el } from "./state.js";

export const ICON = {
  chev: '<svg class="chev" viewBox="0 0 10 10" aria-hidden="true"><path d="M2 3.5l3 3 3-3"/></svg>',
  eye: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M1 7s2.2-4 6-4 6 4 6 4-2.2 4-6 4-6-4-6-4z"/><circle cx="7" cy="7" r="1.7" fill="currentColor"/></svg>',
  eyeOff: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M1 7s2.2-4 6-4 6 4 6 4-2.2 4-6 4-6-4-6-4z"/><path d="M2 12L12 2"/></svg>',
  lock: '<svg viewBox="0 0 14 14" aria-hidden="true"><rect x="3" y="6.5" width="8" height="5.5" rx="1"/><path d="M4.8 6.5V4.6a2.2 2.2 0 014.4 0v1.9"/></svg>',
  unlock: '<svg viewBox="0 0 14 14" aria-hidden="true"><rect x="3" y="6.5" width="8" height="5.5" rx="1"/><path d="M4.8 6.5V4.6a2.2 2.2 0 014.3-.7"/></svg>',
  lens: '<svg viewBox="0 0 14 14" aria-hidden="true"><circle cx="6" cy="6" r="4"/><path d="M9 9l3.5 3.5"/></svg>',
  clock: '<svg viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="5.5"/><path d="M7 4v3l2 1.5"/></svg>',
  layers: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M7 1.5l5.5 3L7 7.5 1.5 4.5z"/><path d="M1.5 7.5L7 10.5l5.5-3"/><path d="M1.5 10L7 13l5.5-3"/></svg>',
  frame: '<svg viewBox="0 0 14 14" aria-hidden="true"><path d="M1.5 4.5v-3h3M9.5 1.5h3v3M12.5 9.5v3h-3M4.5 12.5h-3v-3"/><circle cx="7" cy="7" r="1.6"/></svg>',
  copy: '<svg viewBox="0 0 12 12" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><path d="M8.5 3.5V2.2a.7.7 0 00-.7-.7H2.2a.7.7 0 00-.7.7v5.6a.7.7 0 00.7.7h1.3"/></svg>',
  sun: '<svg viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="2.6"/><path d="M7 .8v1.8M7 11.4v1.8M.8 7h1.8M11.4 7h1.8M2.6 2.6l1.3 1.3M10.1 10.1l1.3 1.3M2.6 11.4l1.3-1.3M10.1 3.9l1.3-1.3"/></svg>',
};
export function html(s) { const t = document.createElement("template"); t.innerHTML = s.trim(); return t.content.firstChild; }

// ---------- menus ----------
let open = null;   // {box, anchor, close}
// (a menu shut fades out over a moment instead of vanishing, smooth as the Pieces panel is, not abrupt (a
// design decision, 2026-11-17). It is shut at once (open is null, .leaving: no clicks, and code looking for an open menu skips it,
// .menu:not(.leaving)); only the drawing waits, then it is removed)
const OUT_MS = 140;
function fadeOut(box) {
  if (matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) { box.remove(); return; }
  box.classList.add("leaving");
  box.setAttribute("aria-hidden", "true");
  const done = () => box.remove();
  box.addEventListener("animationend", done, { once: true });
  setTimeout(done, OUT_MS + 60);      // (no animation frames, a hidden page: still removed)
}
// A SUBMENU beside a row of the open menu (a design decision, 2026-11-18):
// one at a time, to the right of the menu (to its left when there is no room), shut with it. Clicks in it count as in the menu.
let sub = null;
export function closeSubmenu() { if (sub) { const s = sub; sub = null; fadeOut(s.box); s.row.classList.remove("sub-open"); s.row.setAttribute("aria-expanded", "false"); } }
export function openSubmenu(row, build, opts = {}) {
  if (sub && sub.row === row) return sub.box;
  closeSubmenu();
  const box = el("div", "menu menu-sub" + (opts.cls ? " " + opts.cls : ""));
  box.setAttribute("role", "menu");
  if (opts.width) box.style.width = opts.width + "px";
  document.getElementById("menus").append(box);
  sub = { box, row };
  row.classList.add("sub-open");
  row.setAttribute("aria-expanded", "true");
  build(box);
  // (where the menu is laid out, not where its opening animation draws it now: its own left and top, and the row's place in it)
  const m = row.closest(".menu"), bw = box.offsetWidth, bh = box.offsetHeight;
  const ml = m ? parseFloat(m.style.left) || 0 : 0, mt = m ? parseFloat(m.style.top) || 0 : 0, mw = m ? m.offsetWidth : 0;
  const rowTop = m ? mt + row.offsetTop - m.scrollTop : row.getBoundingClientRect().top;
  let x = ml + mw + 4;
  if (x + bw > innerWidth - 8) { x = Math.max(8, ml - bw - 4); box.classList.add("to-left"); }
  box.style.left = x + "px";
  box.style.top = Math.max(8, Math.min(rowTop - 4, innerHeight - bh - 8)) + "px";
  return box;
}
export function closeMenu() { closeSubmenu(); if (open) { const o = open; open = null; fadeOut(o.box); if (o.anchor) o.anchor.setAttribute("aria-expanded", "false"); if (o.onClose) o.onClose(); } }
// a popover under (or above) an anchor; build(box) fills it. Toggling the same anchor closes it.
export function openMenu(anchor, build, opts = {}) {
  if (open && open.anchor === anchor) { closeMenu(); return null; }
  closeMenu();
  // (A NEW MENU REPLACES THE LAST (a design decision, 2026-12-02): one opened from another's row, or right after one shut, takes its place at once; the one
  // before is not left fading under it. Only a menu shut with nothing after it fades)
  const host = document.getElementById("menus");
  if (host) for (const b of [...host.children]) if (b.classList.contains("leaving")) b.remove();
  const box = el("div", "menu" + (opts.cls ? " " + opts.cls : ""));
  box.setAttribute("role", opts.role || "menu");
  if (opts.width) box.style.width = opts.width + "px";
  host.append(box);
  build(box);
  place(box, anchor, opts);
  open = { box, anchor, onClose: opts.onClose };
  if (anchor) anchor.setAttribute("aria-expanded", "true");
  const first = box.querySelector("input, button");
  if (first && opts.focus !== false) first.focus();
  return box;
}
function place(box, anchor, opts) {
  const r = anchor.getBoundingClientRect(), bw = box.offsetWidth, bh = box.offsetHeight;
  let x = opts.alignRight ? r.right - bw : r.left, y = r.bottom + 6;
  if (opts.above || y + bh > innerHeight - 8) y = Math.max(8, r.top - bh - 6);
  if (opts.beside) { x = opts.beside.getBoundingClientRect().right + 8; y = Math.max(8, Math.min(r.top, innerHeight - bh - 8)); }   // (to the right of it)
  x = Math.max(8, Math.min(x, innerWidth - bw - 8));
  box.style.left = x + "px"; box.style.top = y + "px";
}
export function rePlace() { if (open && open.anchor) place(open.box, open.anchor, {}); }
addEventListener("mousedown", (e) => {
  if (open && !open.box.contains(e.target) && !(open.anchor && open.anchor.contains(e.target)) && !(sub && sub.box.contains(e.target))) closeMenu();
}, true);
addEventListener("keydown", (e) => {
  if (e.key === "Escape" && open) { if (sub) { const r = sub.row; closeSubmenu(); r.focus(); } else closeMenu(); e.preventDefault(); e.stopPropagation(); }
  // (Left in a submenu: back to its row)
  else if (e.key === "ArrowLeft" && sub && sub.box.contains(document.activeElement) && document.activeElement.tagName !== "INPUT") { const r = sub.row; closeSubmenu(); r.focus(); e.preventDefault(); }
}, true);   // (preventDefault: other Escape handlers see it was used)
addEventListener("resize", closeMenu);

export function menuItem(text, onClick, opts = {}) {
  const b = el("button", "mi" + (opts.on ? " on" : "") + (opts.cls ? " " + opts.cls : ""));
  b.setAttribute("role", "menuitem");
  b.append(typeof text === "string" ? document.createTextNode(text) : text);
  if (opts.right != null) b.append(el("span", "r", opts.right));
  if (opts.title) b.title = opts.title;
  b.onclick = (e) => { if (!opts.keepOpen) closeMenu(); onClick(e); };
  return b;
}
export function menuHead(text) { return el("div", "mh", text); }

export function segmented(items, value, onPick, cls = "seg") {
  const g = el("div", cls);
  g.setAttribute("role", "group");
  for (const it of items) {
    const b = el("button", it.cls || "", it.label);
    b.setAttribute("aria-pressed", String(it.value === value));
    if (it.title) b.title = it.title;
    b.onclick = () => onPick(it.value);
    g.append(b);
  }
  return g;
}
export function roleDot(role, shape = "rd") {
  const d = el("span", shape);
  d.style.background = `var(--${String(role || "scenery").toLowerCase()})`;
  if (role === "Characters" || role === "Exits") d.style.borderRadius = "50%";
  return d;
}
export const fmtInt = (n) => Number(n).toLocaleString("en-US");

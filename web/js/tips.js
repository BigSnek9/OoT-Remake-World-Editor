// Hover tooltips for every button (MAKER.md section 10, "a more polished UI"): its name and hotkey, styled, fading in
// fast (opacity and transform only: no layout, no frame cost). Taken from the element's own words, so nothing has to
// register: `data-tip` (name), else `title` (moved to data-tip so the browser's slow native tip never shows), else
// `aria-label`, else a short text of its own. The hotkey: `data-key`, else a trailing "(G)" / "(Shift+G)" in the
// words, else a hotbar slot's number. "Name: what it does" shows the name in bold over the rest.
import { el } from "./state.js";
import * as keymap from "./keymap.js";

const SEL = "button, [role=button], [role=menuitem], .tile, label[title], select[title], input[type=range][title], [data-tip], .z-mark, .tb.untested, .z-help";
// A (?) beside a short label: hovered, a small card says what it means, in the notices' own look (blue ?, orange !, red !; style.css .uitip.card).
// More (?) boxes, each a small card on hover that explains in the same style (a design decision, 2026-11-18). Headings stay one to three
// words; the sentence goes here. level: "info" (?), "warn" or "error" (!)
export function helpMark(text, level = "info") {
  const m = el("span", "z-help " + level, level === "info" ? "?" : "!");
  m.dataset.tip = text;
  m.dataset.tipcard = level;
  m.setAttribute("role", "img");
  m.setAttribute("aria-label", text);
  return m;
}
// MAKER 30 B2: every experimental mark (the flask: the viewer's and the editing tools' `.z-mark`, a tile's `.tb.untested`) says the
// same words; its own reason, when it gives one beyond "not tried yet", follows on the next line
export const EXPERIMENTAL = "Untested";
const GENERIC = /^(experimental|untested|not (yet )?tried( in the game)?( yet)?\.?|not tried in the game yet\.?)$/i;
const DELAY = 380, WARM = 600;   // ms before a tip shows; within WARM of the last one, at once
let tip = null, at = null, timer = 0, lastHide = 0;

function words(t) {
  if (t.hasAttribute("title")) {   // (no native tip: ours instead)
    const v = t.getAttribute("title");
    t.removeAttribute("title");
    if (v && !t.dataset.tip) t.dataset.tip = v;
  }
  let s = t.dataset.tip || t.getAttribute("aria-label") || "";
  // (its own words only when they are cut short: a tip saying what the button already says in full is in the way)
  if (!s) { const txt = (t.textContent || "").replace(/\s+/g, " ").trim(); if (txt.length <= 40 && clipped(t)) s = txt; }
  return s.trim();
}
const clipped = (t) => t.scrollWidth > t.clientWidth + 1 || [...t.querySelectorAll("*")].some((x) => x.scrollWidth > x.clientWidth + 1 && getComputedStyle(x).overflow !== "visible");
function keyOf(t, s) {
  // (data-keycmd: the user's keys for those commands, as they are now (keymap.js); a "(Ctrl+Z)" in the words gives way to them)
  if (t.dataset.keycmd) {
    const key = t.dataset.keycmd.split(/\s+/).map((id) => keymap.wordsOf(id, true)).filter(Boolean).join(" / ");
    return { s: s.replace(/\s*\([^()]*\)\s*$/, ""), key };
  }
  if (t.dataset.key) return { s, key: t.dataset.key };
  const m = /\s*\(((?:Ctrl\+|Shift\+|Alt\+)*(?:[A-Z0-9]|F\d{1,2}|Tab|Esc|Enter|Delete|Space|PageUp|PageDown))\)\s*$/.exec(s);
  if (m) return { s: s.slice(0, m.index), key: m[1] };
  const slot = t.closest(".hslot");
  if (slot) { const k = slot.querySelector(".hkey"); if (k) return { s, key: k.textContent }; }
  return { s, key: "" };
}

function show(t) {
  if (t.dataset.notip === "1") return;      // (a button whose hover opens its own box: maker/toolbar.js hoverGroup)
  // (data-tipname: the part of it that says its name; while that shows whole, no tip (a design decision, 2026-11-19, of the Pieces tabs: a small black
  // box saying what the tab already says is not shown). Its tip is for when the name is hidden (a narrow dock) or cut short)
  if (t.dataset.tipname) { const n = t.querySelector(t.dataset.tipname); if (n && n.offsetParent !== null && n.scrollWidth <= n.clientWidth + 1) return; }
  let raw = words(t);
  if (t.matches(".z-mark, .tb.untested")) {
    const own = (raw || "").replace(/^(Experimental|Untested|Not tried in the game yet)[:.]?\s*/i, "").trim();
    raw = EXPERIMENTAL + (own && !GENERIC.test(own) && own !== EXPERIMENTAL ? "\n" + own : "");
  }
  if (!raw) return;
  if (!tip) { tip = el("div", "uitip"); tip.setAttribute("role", "tooltip"); document.body.append(tip); }
  const card = t.dataset.tipcard || "";
  tip.className = "uitip" + (card ? " card " + card : "");
  if (card) { tip.replaceChildren(el("div", "uitip-c", raw)); place(t); return; }
  const { s, key } = keyOf(t, raw);
  const lines = s.split("\n");
  const list = t.dataset.tiplist === "1";   // (a list: each further line its own row, MAKER 30 B3)
  let name = lines[0], more = list ? "" : lines.slice(1).join(" ");
  const c = name.indexOf(": ");
  if (c > 0 && c < 40) { more = (name.slice(c + 2) + (more ? " " + more : "")).trim(); name = name.slice(0, c); }
  tip.replaceChildren();
  const head = el("div", "uitip-h");
  head.append(el("span", "uitip-n", name));
  if (key) for (const k of key.split(/\s*\/\s*/)) head.append(el("span", "kbd", k));
  tip.append(head);
  if (more) tip.append(el("div", "uitip-d", more));
  if (list) for (const l of lines.slice(1)) tip.append(el("div", "uitip-l", l));
  place(t);
}
// above the element when there is room, else below; kept inside the window
function place(t) {
  const r = t.getBoundingClientRect();
  tip.classList.remove("on", "below");
  tip.style.left = "0px"; tip.style.top = "0px";
  const w = tip.offsetWidth, h = tip.offsetHeight;
  const below = r.top - h - 8 < 4;
  tip.classList.toggle("below", below);
  tip.style.left = Math.round(Math.max(6, Math.min(innerWidth - w - 6, r.left + r.width / 2 - w / 2))) + "px";
  tip.style.top = Math.round(below ? r.bottom + 8 : r.top - h - 8) + "px";
  void tip.offsetWidth;   // (start the fade from its first state)
  tip.classList.add("on");
}
function hide() {
  clearTimeout(timer);
  if (at) lastHide = performance.now();
  at = null;
  if (tip) tip.classList.remove("on");
}

export function initTips() {
  addEventListener("pointerover", (e) => {
    if (e.pointerType === "touch") return;
    const t = e.target instanceof Element ? e.target.closest(SEL) : null;
    if (t === at) return;
    if (!t || t.closest(".uitip")) { hide(); return; }
    hide();
    at = t;
    const now = performance.now() - lastHide < WARM;
    timer = setTimeout(() => { if (at === t && t.isConnected) show(t); }, now ? 0 : DELAY);
  }, true);
  addEventListener("pointerdown", hide, true);
  addEventListener("keydown", hide, true);
  addEventListener("wheel", hide, { capture: true, passive: true });
  addEventListener("blur", hide);
  document.addEventListener("pointerleave", hide);
}

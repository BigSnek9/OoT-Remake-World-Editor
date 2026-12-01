// Tiny DOM helpers for the editing tools' panels (no framework).
//   h("div.oe-row", {onclick, title, style: {...}, dataset: {...}}, "text", child, [more children])
//   dialog({title, body, buttons, sticky, onClose}) → {el, close}: the shell's modal window (MAKER 27 C7)
//   closeDialogs(): every dialog still open (tests)
//   titled("what presses it") → "What Presses It": a name, a heading or a button's words in title case; the small joining words (and, or, of, an…)
//     stay small except first or after a colon (a design decision, 2026-11-15). Never lowers a
//     capital it was given (Link, Logic, Ctrl)
import { makeWindow } from "../win.js";
const SMALL = new Set("a an the and or nor but of in on at to by for from with as per vs via into onto off".split(" "));
export function titled(s) {
  if (typeof s !== "string") return s;
  return s.replace(/[A-Za-z\u00C0-\u024F][\w'\u2019\u00C0-\u024F]*/g, (w, i) => {
    const first = !/[A-Za-z0-9]/.test(s.slice(0, i)) || /[:?!.]\s*$/.test(s.slice(0, i));
    const end = !/[A-Za-z0-9]/.test(s.slice(i + w.length));      // (the last word is never small: "Turn By")
    if (!first && !end && SMALL.has(w)) return w;
    if (/\d\s*$/.test(s.slice(0, i)) && w.length <= 2) return w;      // (a unit after a number stays as it is: "15 m", "2 x")
    return w.charAt(0).toUpperCase() + w.slice(1);
  });
}
// every name, heading, button and answer under `root` in title case (its own words, not a key hint or a count inside it), now and whenever a card draws
// more there: one rule for every piece's panel, whatever card drew the words. → stop()
const TITLED = ".oe-props-h, .z-field-name, .z-seg > button, .z-choice b, .z-btn, .z-btn-t, .oe-props-label, .z-tick > span, summary, .oe-props-tabs button, .oe-sec-h";
export function titleAll(root) {
  const run = (el) => {
    const list = el.matches && el.matches(TITLED) ? [el, ...el.querySelectorAll(TITLED)] : el.querySelectorAll ? el.querySelectorAll(TITLED) : [];
    for (const x of list) for (const n of x.childNodes) if (n.nodeType === 3 && /[a-z]/.test(n.nodeValue)) { const v = titled(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
  };
  run(root);
  const mo = new MutationObserver((ms) => { for (const m of ms) { if (m.type === "childList" && m.target.nodeType === 1) run(m.target); } });
  mo.observe(root, { childList: true, subtree: true });
  return () => mo.disconnect();
}
// a box of radio cards (.z-choices of .z-choice: title + words) as the panel's own choice strip, the way Options looks: the answers side by side, the
// one picked says its words under the strip; what goes with a choice (a slider, a button) stays under that (a design decision, 2026-11-15: it had looked unlike the rest of the UI)
export function choicesAsStrip(box) {
  if (!box || box.dataset.strip) return;
  const opts = [...box.children].filter((c) => c.classList.contains("z-choice"));
  if (opts.length < 2) return;
  box.dataset.strip = "1";
  const seg = h("div.z-seg.oe-choice-seg", { role: "group", style: { gridTemplateColumns: `repeat(${opts.length}, minmax(0, 1fr))` } });
  const on = opts.find((o) => o.classList.contains("on")), words = on && on.querySelector("small");
  for (const o of opts) {      // (its words become its tip, and the picked one's say them under the strip; the radio dot goes)
    const sm = o.querySelector("small"), dot = o.querySelector(".z-radio");
    if (sm && !o.title) o.title = sm.textContent;
    if (sm && sm !== words) sm.remove();
    if (dot) dot.remove();
    seg.append(o);
  }
  box.prepend(seg);
  // (an answer greyed keeps its plain why in sight, under the picked one's words: never only a tip)
  const whys = opts.filter((o) => o.disabled && o.title && o !== on).map((o) => h("div.z-field-say.oe-choice-why", { "data-k": `why-${o.dataset.value || ""}` }, `${(o.querySelector("b") || o).textContent.trim()}: ${o.title}`));
  seg.after(...[words && words.textContent ? h("div.z-field-say.oe-choice-say", words.textContent) : null, ...whys].filter(Boolean));
  if (words) words.remove();
}
export function h(tag, attrs, ...kids) {
  const [name, ...classes] = tag.split(".");
  const el = document.createElement(name || "div");
  if (classes.length) el.className = classes.join(" ");
  if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k === "class") el.className += (el.className ? " " : "") + v;
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  append(el, kids);
  return el;
}
function append(el, kids) {
  for (const k of kids) {
    if (k === null || k === undefined || k === false) continue;
    if (Array.isArray(k)) append(el, k);
    else el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}
export function clear(el) { while (el.firstChild) el.firstChild.remove(); return el; }

// A dialog in the standard style (UI_DESIGN 2.5, MAKER 27 C7): the shell's window, modal: centred, the rest dimmed, the
// title in its head, the buttons in its foot (z-btn: primary, danger). Esc and ✕ close it (calling onClose), unless
// `sticky`: then only a button answers it. `width` (480) and `cls` are optional. Returns {el, close, place}.
let seq = 0;
const open = new Set();
export function dialog({ title, body, buttons = [], sticky = false, onClose, width = 480, cls = "" } = {}) {
  const prev = document.activeElement;
  let done = false;
  const w = makeWindow({ id: `oe-dialog-${++seq}`, title: title || "", width, modal: true, dock: false, cls: "oe-dialog" + (cls ? " " + cls : ""),
    onClose: () => { if (done) return; if (sticky) { w.open(); return; } close("esc"); } });   // (sticky: Esc does not answer it)
  const close = (why) => {
    if (done) return;
    done = true;
    open.delete(close);
    w.dispose();
    if (prev && prev.focus && prev.isConnected) prev.focus();
    if (onClose) onClose(why);
  };
  const btns = buttons.filter(Boolean).map((b) => h("button.z-btn.oe-btn" + (b.primary ? ".primary.oe-primary" : "") + (b.danger ? ".danger.oe-danger" : ""),
    { type: "button", onclick: async () => { const r = b.onclick ? await b.onclick() : undefined; if (r !== false) close(b.label); } }, b.label));
  if (sticky) { const x = w.el.querySelector(".z-win-x"); if (x) x.hidden = true; }
  w.body.append(h("div.oe-dialog-body", body));
  w.foot.append(h("span.z-grow"), ...btns);
  w.open();
  open.add(close);
  (btns.find((b) => b.classList.contains("primary")) || btns[0] || w.el).focus();
  return { el: w.el, close, place: () => w.place() };      // (place: centre it again after its body grew)
}
export function closeDialogs() { for (const c of [...open]) c("closed"); }

// True when the keyboard focus is in something that takes typing: tool keys must not fire then.
export function typing(ev) {
  const t = (ev && ev.target) || document.activeElement;
  if (!t || !t.tagName) return false;
  if (t.isContentEditable) return true;
  if (t.tagName === "TEXTAREA" || t.tagName === "SELECT") return true;
  if (t.tagName === "INPUT") return !["button", "checkbox", "radio", "range", "submit", "reset", "color"].includes((t.type || "").toLowerCase());
  return false;
}

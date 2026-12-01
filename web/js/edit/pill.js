// The prompt bar (the viewer's view:mode slot, bottom middle, the .z-prompt look; MAKER 27 C6, UI_DESIGN 2.2): one
// instruction while a tool owns clicks in the view, then its buttons. Every editing tool's prompt goes through here: placing,
// grabbing (with Move / Turn / Size and Snap, grab.js), picking a switch (chestlinks.js), drawing a path (rails.js),
// stretching water, Make a piece, "Needs a wall".
//   modePill(changes, text, buttons = [{label, onclick, primary?, quiet?, title?}], {nodes, cls}) → close(), with .el,
//     .set(text), .say (the line)
//   mountPrompt(changes, el) → unmount: an element of its own (the pick bar, the path prompt) into the same bar
import { h } from "./dom.js";

export function mountPrompt(changes, el) {
  el.classList.add("z-prompt");
  if (changes && typeof changes.mountSlot === "function") return changes.mountSlot("view:mode", el);
  document.body.append(el);
  return () => el.remove();
}
export function modePill(changes, text, buttons = [], { nodes = [], cls = "" } = {}) {
  const say = h("span.z-say", text);
  // (a line starting "Placing X ·" shows X bold: what is held, then what to do)
  const paint = (t) => { const m = /^(Placing )(.+?)( · .*)$/.exec(String(t)); if (m) say.replaceChildren(m[1], h("b", m[2]), m[3]); else say.textContent = t; };
  paint(text);
  const el = h("div.oe-pill" + (cls ? `.${cls}` : ""), { role: "status" }, say, ...nodes,
    buttons.map((b) => h("button.z-btn.sm" + (b.primary ? ".primary" : b.quiet ? ".quiet" : ""), { type: "button", title: b.title || null, onclick: b.onclick }, b.label)));
  const off = mountPrompt(changes, el);
  return Object.assign(() => off(), { el, say, set: paint });
}

// The docks (v1.0): the Toolbox on the left and the selected piece on the right are panels beside the view (win.js
// `panel`), never over it. Here: the edge between a dock and the view is dragged to size the dock (remembered per
// browser, "dock.left" / "dock.right"; a double-click puts it back), and the right rail's button shows or hides the
// piece panel (the left rail's Toolbox button is maker/index.js's).
import { $, el, local } from "./state.js";
import { editorRef } from "./editorref.js";

const LIMIT = { left: [280, 620], right: [280, 560] };
const VAR = { left: "--dock-left", right: "--dock-right" };

function setWidth(side, px) {
  const [lo, hi] = LIMIT[side];
  const w = Math.round(Math.max(lo, Math.min(hi, px)));
  document.documentElement.style.setProperty(VAR[side], w + "px");
  return w;
}

function grip(side) {
  const g = $("grip" + side), dock = $("dock" + side);
  if (!g || !dock) return;
  const saved = +local.get("dock." + side, 0);
  if (saved > 0) setWidth(side, saved);
  g.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const x0 = e.clientX, w0 = dock.getBoundingClientRect().width;
    let w = w0;
    try { g.setPointerCapture(e.pointerId); } catch (err) { /* (a synthetic press) */ }
    g.classList.add("drag");
    dock.classList.add("resizing");      // (no slide while its edge is dragged: style.css)
    g.onpointermove = (m) => { w = setWidth(side, w0 + (side === "left" ? m.clientX - x0 : x0 - m.clientX)); };
    g.onpointerup = g.onpointercancel = () => {
      g.onpointermove = g.onpointerup = g.onpointercancel = null;
      g.classList.remove("drag");
      dock.classList.remove("resizing");
      local.set("dock." + side, w);
    };
  });
  g.addEventListener("dblclick", () => { document.documentElement.style.removeProperty(VAR[side]); local.set("dock." + side, null); });
}

let pieceBtn = null;
function sync() {
  for (const side of ["left", "right"]) {
    const g = $("grip" + side), dock = $("dock" + side);
    if (g && dock) g.classList.toggle("on", dock.classList.contains("open"));
  }
  const props = editorRef.changes && editorRef.changes.properties;
  if (pieceBtn) { const on = !!(props && props.isOpen); pieceBtn.classList.toggle("on", on); pieceBtn.setAttribute("aria-expanded", String(on)); }
}

export function initDocks() {
  grip("left"); grip("right");
  // (no Piece button on the right rail: a design decision, 2026-11-17: the panel opens on a click on a piece anyway, so
  // it can't be lost. Its key, Properties, still shows and hides it)
  const rail = null;
  if (rail && !pieceBtn) {
    pieceBtn = el("button", "railbtn");
    pieceBtn.type = "button";
    pieceBtn.id = "piecebtn";
    pieceBtn.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 4.5h11M2.5 8h11M2.5 11.5h11"/><circle cx="5.5" cy="4.5" r="1.4" fill="var(--z-surface)"/><circle cx="10.5" cy="8" r="1.4" fill="var(--z-surface)"/><circle cx="6.5" cy="11.5" r="1.4" fill="var(--z-surface)"/></svg>';
    pieceBtn.setAttribute("aria-label", "Object");
    pieceBtn.dataset.tip = "Object settings";
    pieceBtn.dataset.keycmd = "properties";      // (its key, the user's: tips.js)
    pieceBtn.onclick = () => { const props = editorRef.changes && editorRef.changes.properties; if (props) props.toggle(); };
    rail.append(pieceBtn);
  }
  addEventListener("dock:changed", sync);
  sync();
  clickOpensPiece();
}

// A CLICK ON A PIECE SHOWS THE PIECE PANEL (a reported bug, 2026-11-17: with the rail's Piece button gone,
// a panel hidden once came back only by its key, P). A plain click (or double-click) on the view that leaves a piece selected opens it again
// when it is hidden. Never mid-drag (the view would narrow under the piece), never while placing or grabbing (not the plain view mode).
function clickOpensPiece() {
  const canvas = $("canvas");
  if (!canvas) return;
  let down = null;
  canvas.addEventListener("pointerdown", (e) => { down = e.button === 0 ? { x: e.clientX, y: e.clientY } : null; });
  canvas.addEventListener("pointerup", (e) => {
    const d = down;
    down = null;
    if (!d || e.button !== 0 || Math.hypot(e.clientX - d.x, e.clientY - d.y) >= 4) return;
    setTimeout(() => {      // (after the view's own click has picked the piece)
      const ed = editorRef.editor || window.editor, props = editorRef.changes && editorRef.changes.properties;
      if (!ed || !props || props.isOpen) return;
      if ((ed.state.mode || "view") !== "view") return;
      if ((ed.state.selection || []).length) props.open();
    }, 0);
  });
}

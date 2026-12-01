// VISUAL HELPERS (the Visual Helpers menu): the helpers drawn over the 3D view that a person can switch off (a design decision, 2026-11-20: a menu next to Gizmo where such helpers
// are switched on and off, all six of them). maker/toolbar.js's Visual Helpers menu lists VISUALS; each part that draws one
// asks visual(id) where it draws (a Map read, cheap enough for a frame) and redraws on onVisual. On by default; kept in this browser (maker.visuals).
// It imports only state.js, so scene.js, highlight.js and the rest can import it without a loop.
//   visual(id) -> bool, setVisual(id, on), onVisual(fn(id, on)) -> off, VISUALS: [{id, label, tip}]
import { local } from "./state.js";

export const VISUALS = Object.freeze([
  { id: "clip", label: "Clipping", tip: "A held object's parts behind or inside the level turn red" },
  { id: "touch", label: "Touch lines", tip: "Green lines where a held box meets a wall or floor; a faint green face where it lies flat against one" },
  { id: "hover", label: "Hover outline", tip: "The thin outline on the object under the mouse" },
  { id: "selbox", label: "Selection box", tip: "The white box round a selected object" },
  { id: "drop", label: "Drop line", tip: "The dashed yellow line from a held object down to the ground" },
  { id: "lineup", label: "Line-up guides", tip: "The pink lines when a dragged object lines up with another" },
  { id: "ranges", label: "Enemy ranges", tip: "The zone round an enemy that appears when Link comes near, its guard ring and patrol line" },
  { id: "paths", label: "Platform paths", tip: "A selected moving platform's path and the ghost sliding along it" },
]);
const KEY = "maker.visuals";
const state = new Map();
{ const kept = local.get(KEY, {}) || {}; for (const v of VISUALS) if (typeof kept[v.id] === "boolean") state.set(v.id, kept[v.id]); }
const subs = new Set();
export const visual = (id) => state.get(id) !== false;
export function setVisual(id, on) {
  on = !!on;
  if (visual(id) === on) return;
  state.set(id, on);
  local.set(KEY, Object.fromEntries(VISUALS.map((v) => [v.id, visual(v.id)])));
  for (const f of [...subs]) { try { f(id, on); } catch (e) { console.error("visuals:", e); } }
}
export function onVisual(fn) { subs.add(fn); return () => subs.delete(fn); }

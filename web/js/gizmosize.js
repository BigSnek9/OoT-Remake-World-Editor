// THE GIZMO'S SIZE (a design decision, 2026-11-17): one size for every move / turn / size gizmo (edit/glow.js brightGizmo
// hands each TransformControls here: grab.js, tools.js, rails.js) and the hover gizmo (maker/hovergizmo.js), 50% to 200%, kept in this browser.
// Set on the toolbar's Gizmo drop-down (maker/toolbar.js). A gizmo keeps its own size (gizmo.size, as its code sets it); what is drawn and
// pressed is that times this (TransformControls' inner gizmo, _gizmo.size: its handles and their pick shapes both read it).
const KEY = "maker.gizmoSize";
export const MIN = 0.5, MAX = 2;
const clamp = (v) => { const n = Number(v); return Number.isFinite(n) ? Math.min(MAX, Math.max(MIN, n)) : 1; };
let k = 1;
try { const s = localStorage.getItem(KEY); if (s != null) k = clamp(JSON.parse(s)); } catch (e) { /* (no storage: 100%) */ }
const gizmos = new Set(), fns = new Set();

export const gizmoSize = () => k;
export function setGizmoSize(v) {
  const n = clamp(v);
  if (n === k) return;
  k = n;
  try { localStorage.setItem(KEY, JSON.stringify(k)); } catch (e) { /* */ }
  for (const g of gizmos) apply(g);
  for (const fn of fns) { try { fn(k); } catch (e) { /* */ } }
}
export function onGizmoSize(fn) { fns.add(fn); return () => fns.delete(fn); }

function apply(g) { if (g._gizmo) g._gizmo.size = g.size * k; }
// a TransformControls drawn at the chosen size, now and whenever its own size is set again
export function sizedGizmo(g) {
  if (!g || gizmos.has(g)) return g;
  gizmos.add(g);
  if (g.addEventListener) g.addEventListener("size-changed", () => apply(g));
  apply(g);
  return g;
}

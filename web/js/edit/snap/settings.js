// Maker settings (tasks\MAKER.md 2): kept per browser, never in the mod. One store for the placer, the view tools,
// the grid and the toolbar; listeners hear every change.
const KEY = "oot-editor:maker";
export const STEPS = [0.25, 0.5, 1, 2, 4];
export const VSTEPS = [0.1, 0.25, 0.5, 1];
export const TURNS = [15, 45, 90];
export const DEFAULTS = Object.freeze({ magnets: true, gridSnap: true, gridVisible: true, step: 0.5, vstep: 0.25, fade: 12, turn: 90 });

function tidy(v) {
  const o = { ...DEFAULTS, ...v };
  for (const k of ["magnets", "gridSnap", "gridVisible"]) o[k] = !!o[k];
  if (!STEPS.includes(o.step)) o.step = DEFAULTS.step;
  if (!VSTEPS.includes(o.vstep)) o.vstep = DEFAULTS.vstep;
  if (!TURNS.includes(o.turn)) o.turn = DEFAULTS.turn;
  o.fade = Math.min(40, Math.max(4, Number(o.fade) || DEFAULTS.fade));
  return o;
}

export function settingsStore({ remember = true } = {}) {
  let v;
  try { v = tidy(remember ? JSON.parse(localStorage.getItem(KEY) || "{}") : {}); } catch (e) { v = tidy({}); }
  const fns = new Set();
  return {
    get value() { return v; },
    set(patch) {
      v = tidy({ ...v, ...patch });
      if (remember) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch (e) { /* (kept for this tab) */ } }
      for (const fn of fns) { try { fn(v); } catch (e) { console.error(e); } }
      return v;
    },
    on(fn) { fns.add(fn); return () => fns.delete(fn); },
  };
}

// a world-anchored grid: X and Z to the step; Y to the vertical step unless the ground decides it
export function snapToGrid(p, s, { y = false } = {}) {
  const r = (x, st) => Math.round(x / st) * st;
  const q = (x) => Math.round(x * 1e6) / 1e6;   // (no 0.30000000000000004)
  return [q(r(p[0], s.step)), y ? q(r(p[1], s.vstep)) : p[1], q(r(p[2], s.step))];
}

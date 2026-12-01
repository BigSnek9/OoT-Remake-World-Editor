// A wheel gesture is one undo step (a design decision, 2026-11-12): the notches of one burst (each within BURST_MS of the
// last, on the same thing) each write their step at once, and every step after the first joins the burst's first one
// (editor.changes.joinStep), so one Undo takes the whole burst back. Something else written in between starts a new
// burst.
//   const b = createBurst(changes); b.write(key, () => { ...writes one step... }); b.end()
export const BURST_MS = 600;

export function createBurst(changes, ms = BURST_MS) {
  let first = null, key = null, at = -Infinity;
  const now = () => (globalThis.performance ? performance.now() : Date.now());
  return {
    write(k, fn) {
      const t = now(), going = first && key === k && t - at < ms;
      const before = changes.lastStep ? changes.lastStep() : null;
      const out = fn();
      const made = changes.lastStep ? changes.lastStep() : null;
      if (made && made !== before && !(going && changes.joinStep && changes.joinStep(first))) first = made;
      key = k; at = t;
      return out;
    },
    end() { first = null; },
  };
}

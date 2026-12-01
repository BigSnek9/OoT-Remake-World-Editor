// Holds that always end (a bug reported 2026-11-12: stuck while dragging). A hold (a free drag, a ground
// drag, an arrow drag, a path handle) ends on its own pointer-up, and also on every other way out:
//   the window loses focus (blur), the page is hidden, the pointer is cancelled or its capture lost, a mouse move
//   arrives with no button down (the release happened outside the window), or a right press during it.
//   onHoldExit(isHolding, end(why)) → off       (end runs once per exit, only while isHolding() is true)
// And no per-frame path re-enters itself:
//   once(fn, name) → a function that, called again while it is still running, returns the running call's last result
//   instead of running again (the snap moving the piece must not start a new snap search inside the first).
export function onHoldExit(isHolding, end, { target = globalThis, doc = globalThis.document } = {}) {
  const fire = (why) => {
    if (!isHolding()) return;
    try { end(why); } catch (e) { console.error(`editor: ending a hold (${why})`, e); }
  };
  const blur = () => fire("blur");
  const hidden = () => { if (doc && doc.visibilityState === "hidden") fire("hidden"); };
  const cancel = (e) => fire(e.type);
  const move = (e) => { if (e.pointerType === "mouse" && e.buttons === 0) fire("no-button"); };
  const down = (e) => { if (e.button === 2) fire("right-press"); };
  target.addEventListener("blur", blur);
  if (doc) doc.addEventListener("visibilitychange", hidden);
  target.addEventListener("pointercancel", cancel, true);
  target.addEventListener("lostpointercapture", cancel, true);
  target.addEventListener("pointermove", move, true);
  target.addEventListener("pointerdown", down, true);
  return () => {
    target.removeEventListener("blur", blur);
    if (doc) doc.removeEventListener("visibilitychange", hidden);
    target.removeEventListener("pointercancel", cancel, true);
    target.removeEventListener("lostpointercapture", cancel, true);
    target.removeEventListener("pointermove", move, true);
    target.removeEventListener("pointerdown", down, true);
  };
}

export const reentries = { count: 0, last: null };   // (for tests and the console: how often a guard stopped a loop)
export function once(fn, name = fn.name || "a frame step") {
  let running = false, last;
  return function guarded(...a) {
    if (running) {
      reentries.count++;
      reentries.last = name;
      return last;
    }
    running = true;
    try { last = fn.apply(this, a); return last; } finally { running = false; }
  };
}

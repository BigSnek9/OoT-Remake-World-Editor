// PARTS OF THE EDITOR THAT CAN BE LEFT OUT OF A RELEASE. A part that is off is never put on the page: nothing installs it, so it has no tab, key, tour,
// card or tip. Its code stays, and so does what a mod already holds of it (an enemy's plans changed on the Brain page still build: oot/brain.py).
//
// Brain is off for v1 (2026-12-01: "hide the brain feature for now"). To see it again: add ?feature=brain to the editor's address (several: a comma
// between), or set DEFAULTS.brain to true to bring it back for everyone. The test page turns every part on (tests.html: window.ZM_FEATURES).
const DEFAULTS = { brain: false, cutscenes: false };      // (cutscenes: Dialogue's Cutscenes tab and its studio, never tried in the game: off since 2026-12-02)

function asked() {
  const on = new Set();
  try { for (const w of (new URLSearchParams(location.search).get("feature") || "").split(",")) if (w.trim()) on.add(w.trim().toLowerCase()); } catch (e) { /* (no address: a worker, a test) */ }
  const g = (typeof globalThis !== "undefined" && globalThis.ZM_FEATURES) || null;
  if (g) for (const k of Object.keys(g)) { if (g[k] === true) on.add(k); else on.delete(k); }
  return on;
}
const ON = asked();
export const FEATURES = Object.freeze(Object.fromEntries(Object.keys(DEFAULTS).map((k) => [k, DEFAULTS[k] === true || ON.has(k)])));
// is this part of the editor in this build? (an unknown name: no)
export const has = (name) => FEATURES[name] === true;

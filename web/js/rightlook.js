// RIGHT-DRAG LOOKS (a design decision, 2026-11-17: the look is a right drag; the Ground brush had the left button and the view could not turn).
// A right press in the view looks once it moves LOOK_PX; a right click that does not move is the menu (edit/input.js, the same LOOK_PX). The left
// button is the pieces' and the brushes': it never looks. While it may look, the view's pointer moves stop here.
//
// A LOOK ENDS WHEN THE MOUSE LEAVES THE WINDOW, and it never trusts the browser's word that the right button is still down. A reported bug,
// 2026-11-17: a look whose mouse left the editor and let go of the right button stayed stuck turning; after a first
// fix, still so for a pan let go over another window. Why: Chrome on Windows does not
// hold the mouse for the right button (it does for the left), so a right release over another program never reaches the editor, and the
// browser goes on reporting the right button as down (e.buttons & 2) on every move after: the view turned with no button held. The first fix
// held the pointer (setPointerCapture) and so ignored the mouse leaving the window: that hold is only the page's, not Windows', and it was the bug.
// Now the view does not hold the pointer at all (so the browser always says when the mouse leaves the window), and a look ends on:
//   the mouse leaving the window or coming back into it (an out / over with no other element: relatedTarget null); a move outside the window;
//   its release; a move with the right button not down; a cancel; any context menu (a right button came up somewhere); a native drag starting;
//   blur or the tab hidden (camera.js: stop()). To go on looking after leaving the window, press right in the view again.
// No timers: a look is turned only by moves while one is on, and ending one is a plain flag, so nothing can keep it turning afterwards.
// Kept apart from camera.js (which makes the renderer) so a page test can drive it: edit/tests/rightlook.test.js.
export const LOOK_PX = 4;   // (a right press that moves this far looks; less is a click: the menu)
const QUIET_MS = 600;       // (a right release just after a look, over a panel: no browser menu)

// view: the element pressed on (the 3D canvas); look(dx, dy): turn by screen pixels. Returns
//   stop(): end any look; takeLooked(): whether the press just ended was a look (not a click), once; on: a look is turning now; dispose().
// wants(e): is this press the Look's? (camera.js: the user's Look gesture, keymap.js mLook; the right button by default)
const BIT = [1, 4, 2];      // (e.buttons' bit for each e.button)
export function rightLook(view, look, win = window, wants = (e) => e.button === 2) {
  let seeing = null, looked = false, endedAt = -1e9;
  const now = () => (win.performance || performance).now();
  const stop = () => {
    if (!seeing) return;
    looked = seeing.on; seeing = null;
    if (looked) endedAt = now();
    view.classList.remove("looking");
  };
  const mine = (e) => seeing && e.pointerId === seeing.id;
  const outside = (e) => e.clientX < 0 || e.clientY < 0 || e.clientX >= win.innerWidth || e.clientY >= win.innerHeight;
  const windowEdge = (e) => { if (seeing && !e.relatedTarget) stop(); };   // (left the window, or came back into it)
  const on = {
    pointerdown(e) {
      if (mine(e) && e.button !== seeing.b) return;   // (another button pressed during a look: the look goes on)
      stop();
      if (e.target !== view || !wants(e)) return;
      seeing = { id: e.pointerId, x: e.clientX, y: e.clientY, on: false, b: e.button, bit: BIT[e.button] || 2 };
    },
    pointermove(e) {
      if (!mine(e)) return;
      if (!(e.buttons & seeing.bit) || outside(e)) { stop(); return; }
      if (!seeing.on && Math.hypot(e.clientX - seeing.x, e.clientY - seeing.y) >= LOOK_PX) { seeing.on = true; view.classList.add("looking"); }
      if (seeing.on) look(e.movementX, e.movementY);
      e.stopPropagation();
    },
    pointerup(e) { if (mine(e) && !(e.buttons & seeing.bit)) stop(); },
    pointercancel(e) { if (mine(e)) { stop(); looked = false; } },
    pointerout: windowEdge, mouseout: windowEdge, pointerover: windowEdge, mouseover: windowEdge,
    contextmenu(e) {
      const was = !!(seeing && seeing.on) || now() - endedAt < QUIET_MS;
      stop();
      if (was) e.preventDefault();   // (the release of a look over a panel: not the browser's own menu)
    },
    dragstart() { stop(); },
  };
  // (the press as it bubbles: a press something else took, the arrows say, starts no look; the rest first, before anything else hears them)
  const opts = (k) => ({ capture: k !== "pointerdown" });
  for (const [k, f] of Object.entries(on)) win.addEventListener(k, f, opts(k));
  return {
    stop,
    takeLooked() { const was = looked; looked = false; return was; },
    forget() { looked = false; },
    get on() { return !!(seeing && seeing.on); },
    get pressed() { return !!seeing; },
    dispose() { stop(); for (const [k, f] of Object.entries(on)) win.removeEventListener(k, f, opts(k)); },
  };
}

// The action layer (MAKER.md section 7, "Controller-ready"): every Maker input is a named action. A binding turns
// a device into actions (the keyboard and the mouse today; a gamepad later is one more binding, nothing else changes);
// the code that does the work listens to actions, never to keys. Handlers are asked in turn (higher priority first,
// then the earliest); the first that returns true takes the action and the rest are not asked. A binding that sees its
// action taken stops the browser event there (preventDefault, stopImmediatePropagation); otherwise the event goes on as
// before, so the viewer's own handlers (WASD, the wheel's step) still get what nobody took.
//
//   const input = createInput({view: () => canvas})       (editor.changes.input: one per editor)
//   input.on(action, fn(detail) → true when taken, {priority}) → off
//   input.fire(action, detail?) → true when taken          (any binding, a test, a gamepad)
//   input.hold(action, down) / input.held(action)          precise (Shift), free (Ctrl): held while the key is down
//   input.bindings() → [{action, label, keys: ["Shift+KeyR", ...], mouse: [...]}]   (for a help panel)
// detail always carries {precise, free} (the holds now, unless the binding says: the wheel's Shift raises, so its
// precise is Ctrl) and the binding's own fields ({source, x, y, n, dx, dy}).
// The wheel over the view (a design decision, 2026-11-12): spins the held or selected piece about the upright (spinLeft /
// spinRight, never a flip); Shift+wheel raises and lowers it; Ctrl+wheel and Ctrl+Shift+wheel: the fine steps.
export const ACTIONS = Object.freeze({
  pick: { label: "Pick up / put down" },
  cycleMode: { label: "Move / Turn / Size" },
  aimArrows: { label: "Arrows follow camera" },
  worldArrows: { label: "World arrows" },
  cancel: { label: "Put back / close" },
  menu: { label: "Menu" },
  properties: { label: "Properties" },
  turnLeft: { label: "Turn left", repeat: true },
  turnRight: { label: "Turn right", repeat: true },
  spinLeft: { label: "Spin left" },
  spinRight: { label: "Spin right" },
  raise: { label: "Raise", repeat: true },
  lower: { label: "Lower", repeat: true },
  precise: { label: "Precise (hold)", hold: true },
  free: { label: "No snap (hold)", hold: true },
  duplicate: { label: "Duplicate" },
  cut: { label: "Cut" },
  copy: { label: "Copy" },
  paste: { label: "Paste" },
  save: { label: "Save" },
  saveAs: { label: "Save as" },
  delete: { label: "Delete" },
  bringToMouse: { label: "Move to the mouse" },   // (B: the selected piece onto the surface under the mouse; bring.js)
  undo: { label: "Undo", repeat: true },
  redo: { label: "Redo", repeat: true },
  gridSnap: { label: "Grid snap" },
  gridShow: { label: "Show the grid" },
  magnets: { label: "Magnets" },
  followGround: { label: "Follow ground" },
  look: { label: "Look around" },         // {dx, dy}: screen pixels, as a drag
  step: { label: "Step forward / back" }, // {n}: steps, n > 0 forward
  paletteNext: { label: "Next object" },
  palettePrev: { label: "Previous object" },
  palettePlace: { label: "Place the object" },
  play: { label: "Play" },
  addPoint: { label: "Add path point" },
});

// the keyboard binding: the keys are the user's own now (../keymap.js: the Keybinds window changes them, live). KEYS: the defaults, for reading.
// Shift and Ctrl are also the precise / free holds: a combo not bound with them falls back to the key alone (Shift+Q turns, precisely), unless
// another command owns that combo (a tab hotkey on Alt+1 is never a piece key by a fallback).
export const KEYS = Object.freeze({ Escape: "cancel", ...Object.fromEntries(keymap.COMMANDS.filter((c) => c.act).flatMap((c) => c.keys.map((k) => [k, c.id]))) });
export const HOLDS = Object.freeze({ Shift: "precise", Control: "free" });
// the mouse binding, for bindings(): the wheel over the view, a right click (press and release without moving), a double-click
export const MOUSE = Object.freeze({ spinLeft: ["wheel up", "Ctrl+wheel up (fine)"], spinRight: ["wheel down", "Ctrl+wheel down (fine)"],
  raise: ["Shift+wheel up", "Ctrl+Shift+wheel up (fine)"], lower: ["Shift+wheel down", "Ctrl+Shift+wheel down (fine)"], menu: ["right click"], pick: ["double click"] });

const typingIn = (e) => { const t = (e && e.target) || document.activeElement; return !!(t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))); };

import * as keymap from "../keymap.js";
export const DBL_MS = 350, DBL_PX = 4;
import { LOOK_PX } from "../rightlook.js";   // (a right press that moves this far is a look, rightlook.js; less is a click: the menu)

// how much of one notch a wheel event is, 0..1: Chrome and Edge give 100 px a notch (deltaMode 0), Firefox 3 lines (deltaMode 1), a page (2) is one.
// Never more than one: a notch is one step, however far the system's scroll setting scrolls; a touchpad's small moves are parts of a step
export function wheelNotch(e) {
  const d = Math.abs(e.deltaY || e.deltaX || 0);
  return d ? Math.min(1, e.deltaMode === 1 ? d / 3 : e.deltaMode === 2 ? 1 : d / 100) : 0;
}
export { LOOK_PX };
// A key held down repeats an action at most this often (ms, so key repeat never floods turns or undo steps);
// the wheel and a fresh press are never slowed. Two picks by the mouse within PICK_MS on the same spot are one (a
// double-click fires one action, never two).
export const REPEAT_MS = Object.freeze({ turnLeft: 220, turnRight: 220, undo: 300, redo: 300, raise: 60, lower: 60 });
export const PICK_MS = 400;   // a double click: the second press within 350 ms and 4 px of the first

export function createInput({ view = () => null, keys = null, typing = typingIn, target = globalThis } = {}) {
  // (keys given: a test's own map, fixed; none: the user's, read at each press)
  const keyMap = () => keys || { ...keymap.actionKeys(), Escape: "cancel" };
  const handlers = new Map();   // action -> [{fn, priority, n}]
  const holds = new Set(), mutes = new Set();
  let n = 0;

  function on(action, fn, { priority = 0 } = {}) {
    if (!handlers.has(action)) handlers.set(action, []);
    const h = { fn, priority, n: n++ }, list = handlers.get(action);
    list.push(h);
    list.sort((a, b) => b.priority - a.priority || a.n - b.n);
    return () => { const i = list.indexOf(h); if (i >= 0) list.splice(i, 1); };
  }
  const lastAt = new Map();
  let lastMousePick = { t: -Infinity, x: NaN, y: NaN };
  function fire(action, detail = {}) {
    const now = (globalThis.performance && performance.now()) || Date.now();
    if (detail.repeat && now - (lastAt.get(action) ?? -Infinity) < (REPEAT_MS[action] || 0)) return true;   // (a held key: slowed, still taken)
    if (action === "pick" && detail.source === "mouse") {   // (the same spot again at once: the same double-click)
      const same = now - lastMousePick.t < PICK_MS && Math.hypot((detail.x ?? 0) - lastMousePick.x, (detail.y ?? 0) - lastMousePick.y) <= DBL_PX;
      if (same) return true;
      lastMousePick = { t: now, x: detail.x ?? 0, y: detail.y ?? 0 };
    } else if (!detail.repeat) lastMousePick.t = -Infinity;   // (anything else in between: the next one counts)
    lastAt.set(action, now);
    const d = { ...detail, action, precise: detail.precise !== undefined ? !!detail.precise : holds.has("precise"), free: holds.has("free") };
    for (const h of (handlers.get(action) || []).slice()) {
      try { if (h.fn(d) === true) return true; } catch (e) { console.error(`editor: action ${action}`, e); }
    }
    return false;
  }
  function hold(action, down) {
    if (!!down === holds.has(action)) return;
    if (down) holds.add(action); else holds.delete(action);
    fire(action, { down: !!down });
  }

  // ---- the keyboard ---------------------------------------------------------------------------------------------------
  const combo = (e, shift = e.shiftKey, alt = e.altKey) => [(e.ctrlKey || e.metaKey) && "Ctrl", alt && "Alt", shift && "Shift", e.code].filter(Boolean).join("+");
  // (the holds are the user's (../keymap.js: Precise, No Snap; Shift and Ctrl by default): a modifier key is whichever holds it is)
  const HOLD_OF = { hPrecise: "precise", hNoSnap: "free" };
  const holdsOf = (key) => keymap.holdsOfKey(key).map((id) => HOLD_OF[id]).filter(Boolean);
  function keydown(e) {
    if (keymap.holdsOfKey(e.key).length || HOLDS[e.key]) { for (const h of holdsOf(e.key)) hold(h, true); syncHolds(e, holdsOf(e.key)); return; }
    syncHolds(e);   // (a modifier pressed while the window was elsewhere)
    if (typing(e)) return;
    if (/Enter$/.test(e.code) && e.target && e.target.closest && e.target.closest("button, a, [role=menu], [role=dialog]")) return;   // (Enter on a button presses it)
    if (!keys && keymap.choosing) return;   // (a key being chosen in the Keybinds window)
    const map = keyMap(), exact = combo(e);
    const other = !keys && !map[exact] && keymap.ownerOf(exact);
    const action = map[exact] || (other ? null : map[combo(e, false, false)] || map[combo(e, e.shiftKey, false)] || map[combo(e, false, e.altKey)]);
    if (!action || (e.repeat && !(ACTIONS[action] && ACTIONS[action].repeat))) return;
    for (const m of mutes) { try { if (m(action, e)) return; } catch (err) { /* */ } }   // (a panel over the view owns its keys: the Logic graph's Delete is never a piece's)
    keymap.did(action);
    if (fire(action, { source: "keys", code: e.code, repeat: e.repeat })) { e.preventDefault(); e.stopImmediatePropagation(); }
  }
  function keyup(e) { for (const h of holdsOf(e.key)) hold(h, false); syncHolds(e); }
  // each hold as the event's modifiers say (keep: the holds this very key press just set)
  function syncHolds(e, keep = []) { for (const [id, h] of Object.entries(HOLD_OF)) if (!keep.includes(h)) hold(h, keymap.holding(id, e)); }
  const blur = () => { hold("precise", false); hold("free", false); };

  // ---- the mouse over the view: the wheel, a right click --------------------------------------------------------------
  const onView = (e) => { const v = view(); return !!v && e.target === v; };
  // (Shift+wheel: Chrome and Edge turn it into a sideways scroll, deltaX, so that counts too; Ctrl: fine, never a zoom
  // of the page while taken)
  // THE PLAIN WHEEL IS THE CAMERA'S (a design decision, 2026-11-14): a piece spins
  // on Alt+wheel and rises on Shift+wheel; with neither held the wheel is not an action at all, held piece or not.
  function wheel(e) {
    const dy = e.deltaY || (e.shiftKey ? e.deltaX : 0);
    if (!onView(e) || !dy) return;
    for (const p of Object.values(press)) if (p && (e.buttons & keymap.BUTTON_BIT[p.b])) p.wheeled = true;   // (a button held + wheel moves the camera, camera.js: its release is no menu)
    // (the user's wheels, ../keymap.js: Rotate Alt+Wheel, Raise Shift+Wheel, the Fine steps hold with either; anything else is the camera's)
    const c = keymap.wheelCmd(e, ["mRotate", "mRaise"]);
    if (!c) { if (e.ctrlKey) e.preventDefault(); return; }   // (the camera's; Ctrl+wheel over the view still never zooms the page)
    const up = dy < 0, action = c.id === "mRaise" ? (up ? "raise" : "lower") : (up ? "spinLeft" : "spinRight");
    // (notch: how much of one notch this event is, grab.js wheelNotch: a turn is that part of a step)
    if (fire(action, { source: "wheel", x: e.clientX, y: e.clientY, precise: c.precise, notch: wheelNotch(e) })) { e.preventDefault(); e.stopImmediatePropagation(); }
    else if (e.ctrlKey) e.preventDefault();   // (over the view Ctrl+wheel never zooms the page)
  }
  // a deliberate double click only (MAKER.md 9: moving the camera never grabs): two left clicks on the view, the second
  // press within DBL_MS of the first and DBL_PX of it, and neither click dragged (a look is never a click)
  // (press: the middle and right presses on the view, kept for their release: a click that did not move is the Menu's when it is the Menu's gesture)
  let left = null;
  const press = { 1: null, 2: null };
  const clicks = [];
  const pd = (e) => {
    if (e.button === 1 || e.button === 2) press[e.button] = onView(e) ? { x: e.clientX, y: e.clientY, b: e.button } : null;
    left = e.button === 0 && onView(e) ? { t: e.timeStamp, x: e.clientX, y: e.clientY } : null;
  };
  function pu(e) {
    if (e.button === 0) {
      const d = left;
      left = null;
      if (d && Math.hypot(e.clientX - d.x, e.clientY - d.y) <= DBL_PX) { clicks.push(d); if (clicks.length > 2) clicks.shift(); }
      else clicks.length = 0;
      if (d && Math.hypot(e.clientX - d.x, e.clientY - d.y) < LOOK_PX && keymap.mouseIs("mMenu", e, "click")) fire("menu", { source: "mouse", x: e.clientX, y: e.clientY });   // (the Menu given a left click)
      return;
    }
    const d = press[e.button];
    if (!d) return;
    press[e.button] = null;
    if (Math.hypot(e.clientX - d.x, e.clientY - d.y) >= LOOK_PX) return;   // (a drag looks (camera.js, the same LOOK_PX): not a click)
    if (d.wheeled) return;   // (the wheel turned while it was down: the camera moved, not a click)
    if (!keymap.mouseIs("mMenu", e, "click")) return;   // (the user's Menu gesture: Right-Click by default)
    fire("menu", { source: "mouse", x: e.clientX, y: e.clientY });
  }
  function dbl(e) {
    if (e.button !== 0 || !onView(e)) return;
    if (keymap.mouseIs("mAdd", e, "click")) { clicks.length = 0; return; }   // (two Ctrl+clicks pick two pieces, never a grab)
    const [a, b] = clicks;
    clicks.length = 0;
    if (!a || !b || b.t - a.t > DBL_MS || Math.hypot(b.x - a.x, b.y - a.y) > DBL_PX) return;   // (too slow, or the mouse moved)
    // (grab: the user's Pick up gesture (Double-Click); placing takes any double-click, snap/index.js, grab.js the Pick up one only)
    if (fire("pick", { source: "mouse", x: e.clientX, y: e.clientY, grab: keymap.mouseIs("mGrab", e, "dbl") })) e.preventDefault();
  }

  target.addEventListener("keydown", keydown, true);
  target.addEventListener("keyup", keyup, true);
  target.addEventListener("blur", blur);
  target.addEventListener("wheel", wheel, { capture: true, passive: false });
  target.addEventListener("pointerdown", pd, true);
  target.addEventListener("pointerup", pu, true);
  target.addEventListener("dblclick", dbl, true);

  return {
    on, fire, hold,
    // mute(fn(action, event) → true while the keys are someone else's) → off: the key goes on as a plain event, never an action
    mute: (fn) => { mutes.add(fn); return () => mutes.delete(fn); },
    held: (action) => holds.has(action),
    bindings: () => Object.entries(ACTIONS).map(([action, a]) => ({ action, label: a.label,
      keys: [...Object.entries(keyMap()).filter(([, v]) => v === action).map(([k]) => k), ...Object.entries(HOLDS).filter(([, v]) => v === action).map(([k]) => k)],
      mouse: MOUSE[action] || [] })),
    dispose() {
      target.removeEventListener("keydown", keydown, true); target.removeEventListener("keyup", keyup, true); target.removeEventListener("blur", blur);
      target.removeEventListener("wheel", wheel, { capture: true }); target.removeEventListener("pointerdown", pd, true); target.removeEventListener("pointerup", pu, true); target.removeEventListener("dblclick", dbl, true);
      handlers.clear(); holds.clear(); mutes.clear();
    },
  };
}

// THE KEYS, IN ONE PLACE (a design decision, 2026-11-17: a Keybinds menu whose changes update the UI and work for every rebind, tested so,
// and bindable hotkeys to go to the tabs). Every key the editor answers is a command here, with its default keys; the
// user's own choices are kept in this browser (localStorage) and every place that reads a key reads it from here, so a change is live at once:
//   the keys themselves   edit/input.js (the piece keys), edit/index.js (undo, copy, save...), camera.js (fly, play...), tabs.js (the tab hotkeys),
//                         maker/index.js (Pieces: Tab)
//   the words             the hint bar (maker/status.js), the tooltips (tips.js: data-keycmd), the menus, the Keybinds window (maker/keybinds.js)
// A key does one thing: giving it to a command takes it off any other. A combo is written "Ctrl+Alt+Shift+KeyQ" (KeyboardEvent.code, the
// modifiers always in that order).
//   keysOf(id) → ["KeyQ", ...]      words(combo) / wordsOf(id) → "Q" / "Ctrl+Z"      match(e, ids?) → id | null
//   bind(id, combo, slot?) → the id it was taken from | null      unbind(id, combo)      reset(id)      resetAll()      onChange(fn) → off
//   did(id) / log: what the keys asked for, newest last (for the tests)

import { has as hasFeature } from "./features.js";

export const GROUPS = ["Objects", "Edit", "Tabs", "Camera", "Models"];

// id, group, label, default keys; act: an action of edit/input.js (it fires it); plain: no modifiers (a held fly key; Shift is "faster");
// typing: it works in a text box too (Save)
export const COMMANDS = [
  { id: "turnLeft", group: "Objects", label: "Turn left", keys: ["KeyQ"], act: true },
  { id: "turnRight", group: "Objects", label: "Turn right", keys: ["KeyE"], act: true },
  { id: "cycleMode", group: "Objects", label: "Arrows: move / turn / size", keys: ["KeyR"], act: true },
  { id: "pick", group: "Objects", label: "Pick up / put down", keys: ["Enter", "NumpadEnter"], act: true },
  { id: "raise", group: "Objects", label: "Raise", keys: ["PageUp"], act: true },
  { id: "lower", group: "Objects", label: "Lower", keys: ["PageDown"], act: true },
  { id: "gridSnap", group: "Objects", label: "Grid Snap", keys: ["KeyG"], act: true },
  { id: "gridShow", group: "Objects", label: "Show the grid", keys: ["Shift+KeyG"], act: true },
  { id: "followGround", group: "Objects", label: "Follow Ground", keys: ["KeyT"], act: true },
  { id: "bringToMouse", group: "Objects", label: "Move to the mouse", keys: ["KeyB"], act: true },
  { id: "addPoint", group: "Objects", label: "Add path point", keys: ["KeyN"], act: true },
  { id: "aimArrows", group: "Objects", label: "Arrows face the camera", keys: ["KeyX"], act: true },
  { id: "worldArrows", group: "Objects", label: "Arrows face the world", keys: ["Shift+KeyX"], act: true },
  { id: "menu", group: "Objects", label: "Object menu", keys: ["ContextMenu", "Shift+F10"], act: true },
  // THE MOUSE AND THE HELD KEYS (a design decision, 2026-11-17): commands like the rest,
  // shown locked in the Keybinds window until its padlock is opened. mouse: what can be given to it, "click" (Click, Middle-Click, Right-Click),
  // "dbl" (Double-Click), "wheel" (Wheel), "drag" (Right-Drag, Middle-Drag: the left drag is the pieces'), each with Ctrl / Alt / Shift, or "hold"
  // (Ctrl, Alt or Shift on its own, held). A hold is not one command's alone: Ctrl is No Snap and the fine wheel steps at once.
  { id: "mSelect", group: "Objects", label: "Select", keys: ["Click"], mouse: "click" },
  { id: "mAdd", group: "Objects", label: "Add / remove from the selection", keys: ["Ctrl+Click"], mouse: "click" },
  { id: "mGrab", group: "Objects", label: "Pick up (full selection)", keys: ["Double-Click"], mouse: "dbl" },
  { id: "mRotate", group: "Objects", label: "Rotate", keys: ["Alt+Wheel"], mouse: "wheel" },
  { id: "mRaise", group: "Objects", label: "Raise / lower", keys: ["Shift+Wheel"], mouse: "wheel" },
  { id: "mMenu", group: "Objects", label: "Menu", keys: ["Right-Click"], mouse: "click" },
  { id: "hFine", group: "Objects", label: "Fine steps (with the wheel)", keys: ["Ctrl"], mouse: "hold" },
  { id: "hNoSnap", group: "Objects", label: "No Snap (hold)", keys: ["Ctrl"], mouse: "hold" },
  { id: "hPrecise", group: "Objects", label: "Precise (hold)", keys: ["Shift"], mouse: "hold" },
  // (a design decision, 2026-11-20: a key held, then a drag, moves an entire object: M held, a drag moves the
  // whole piece, never its rings or arrows; edit/grab.js. A plain key held, as the fly keys are)
  { id: "hMove", group: "Objects", label: "Move the whole object (hold, then drag)", keys: ["KeyM"], plain: true },

  { id: "undo", group: "Edit", label: "Undo", keys: ["Ctrl+KeyZ"] },
  { id: "redo", group: "Edit", label: "Redo", keys: ["Ctrl+Shift+KeyZ"] },      // (one key: a design decision, 2026-11-17)
  { id: "cut", group: "Edit", label: "Cut", keys: ["Ctrl+KeyX"] },
  { id: "copy", group: "Edit", label: "Copy", keys: ["Ctrl+KeyC"] },
  { id: "paste", group: "Edit", label: "Paste (at the mouse)", keys: ["Ctrl+KeyV"] },
  { id: "duplicate", group: "Edit", label: "Duplicate", keys: ["Ctrl+KeyD"], act: true },
  { id: "delete", group: "Edit", label: "Delete", keys: ["Delete"], act: true },
  { id: "save", group: "Edit", label: "Save", keys: ["Ctrl+KeyS"], typing: true },
  { id: "saveAs", group: "Edit", label: "Save as", keys: ["Ctrl+Shift+KeyS"], typing: true },
  { id: "changeMap", group: "Edit", label: "Change map", keys: ["Ctrl+KeyM"] },      // (Change map in Options, with a hotkey: a design decision, 2026-11-17)

  { id: "goEditor", group: "Tabs", label: "3D view", keys: ["Alt+Digit1"], view: true },      // (no tab since 2026-11-23: closes the page over the view, tabs.js toView)
  { id: "goPieces", group: "Tabs", label: "Objects", keys: ["Alt+Digit2"], tab: "toolboxbtn" },
  { id: "goWords", group: "Tabs", label: "Dialogue", keys: ["Alt+Digit3"], tab: "wordsbtn" },
  { id: "goLogic", group: "Tabs", label: "Logic", keys: ["Alt+Digit4"], tab: "graphbtn" },
  { id: "goGround", group: "Tabs", label: "Ground", keys: ["Alt+Digit5"], tab: "groundbtn" },
  { id: "goBrain", group: "Tabs", label: "Brain", keys: ["Alt+Digit6"], tab: "brainbtn", feature: "brain" },      // (only while the Brain page is in the build: features.js)
  { id: "togglePieces", group: "Tabs", label: "Show / hide Objects", keys: ["Tab"] },
  { id: "properties", group: "Tabs", label: "Properties", keys: ["KeyP"], act: true },      // (a design decision, 2026-11-18: P for Properties; Tab is Pieces)

  { id: "flyForward", group: "Camera", label: "Fly forward", keys: ["KeyW"], plain: true },
  { id: "flyBack", group: "Camera", label: "Fly back", keys: ["KeyS"], plain: true },
  { id: "flyLeft", group: "Camera", label: "Fly left", keys: ["KeyA"], plain: true },
  { id: "flyRight", group: "Camera", label: "Fly right", keys: ["KeyD"], plain: true },
  { id: "flyUp", group: "Camera", label: "Fly up", keys: ["Space"], plain: true },
  { id: "flyDown", group: "Camera", label: "Fly down", keys: ["KeyC"], plain: true },
  { id: "recenter", group: "Camera", label: "Recentre", keys: ["KeyH"] },
  { id: "frame", group: "Camera", label: "Look at the object", keys: ["KeyF"] },
  { id: "roomPrev", group: "Camera", label: "Previous room", keys: ["BracketLeft"] },
  { id: "roomNext", group: "Camera", label: "Next room", keys: ["BracketRight"] },
  { id: "play", group: "Camera", label: "Play", keys: ["F5"] },
  { id: "mLook", group: "Camera", label: "Look around", keys: ["Right-Drag"], mouse: "drag" },
  { id: "mForward", group: "Camera", label: "Forward / back", keys: ["Wheel"], mouse: "wheel" },
  { id: "mZoom", group: "Camera", label: "Zoom", keys: ["Ctrl+Wheel"], mouse: "wheel" },
  { id: "hFaster", group: "Camera", label: "Faster", keys: ["Shift"], mouse: "hold" },

  // THE MODEL VIEWER'S (modelview.js; a design decision, 2026-11-18). space: "models": keys of their own place, so Space here is not Fly up's and a key given to one of these is taken off
  // the others of this place only. (The left drag turns the model: FIXED below.)
  { id: "mvPlay", group: "Models", label: "Play / pause", keys: ["Space"], space: "models" },
  { id: "mvMove", group: "Models", label: "Move the view", keys: ["Right-Drag", "Shift+Drag"], mouse: "drag", space: "models" },
  { id: "mvZoom", group: "Models", label: "Zoom", keys: ["Wheel"], mouse: "wheel", space: "models" },
  { id: "mvHome", group: "Models", label: "Put the view back", keys: ["Double-Click"], mouse: "dbl", space: "models" },
].filter((c) => !c.feature || hasFeature(c.feature));
// what can't be changed, shown in the window as it is: [group, what, words]
// (Esc, the arrows and 1–9 stay as they are even with the padlock open: every window, list and menu reads them itself. [group, what, words, why])
export const FIXED = [
  ["Objects", "Nudge", "Arrow keys", "The arrows move objects, lists and sliders everywhere"],
  ["Objects", "Cancel", "Esc", "Esc closes and cancels everywhere"],
  ["Tabs", "An Objects tab", "1–9", "1 to 9 pick a tab while Objects is open"],
  ["Models", "Turn", "Drag", "The left drag turns the model"],
];
// keys kept for their own use (a press of one while choosing says so): Esc cancels everywhere, the arrows nudge, 1–9 pick a Pieces tab,
// and the browser's own that it never hands to a page
const RESERVED = {
  Escape: "Esc is kept for Cancel.", ArrowUp: "The arrow keys nudge objects.", ArrowDown: "The arrow keys nudge objects.", ArrowLeft: "The arrow keys nudge objects.",
  ArrowRight: "The arrow keys nudge objects.", "Ctrl+KeyW": "The browser keeps Ctrl+W.", "Ctrl+KeyT": "The browser keeps Ctrl+T.", "Ctrl+KeyN": "The browser keeps Ctrl+N.",
  "Ctrl+Tab": "The browser keeps Ctrl+Tab.", "Ctrl+Shift+Tab": "The browser keeps Ctrl+Shift+Tab.", "Ctrl+Shift+KeyN": "The browser keeps Ctrl+Shift+N.",
  "Ctrl+Shift+KeyT": "The browser keeps Ctrl+Shift+T.", "Ctrl+Shift+KeyI": "The browser keeps Ctrl+Shift+I.", F11: "The browser keeps F11.", F12: "The browser keeps F12.",
  "Alt+F4": "Windows keeps Alt+F4.",
};
for (let i = 1; i <= 9; i++) RESERVED["Digit" + i] = "1 to 9 pick a tab in Objects.";
export const reservedWhy = (combo) => RESERVED[combo] || null;

const BY = new Map(COMMANDS.map((c) => [c.id, c]));
export const command = (id) => BY.get(id) || null;
const STORE = "maker.keybinds";
let mine = load();                 // {id: [combos]}: only what differs from the defaults
const listeners = new Set();

function load() {
  try { const v = JSON.parse(localStorage.getItem(STORE) || "{}"); return v && typeof v === "object" ? v : {}; } catch (e) { return {}; }
}
function keep() {
  try { if (Object.keys(mine).length) localStorage.setItem(STORE, JSON.stringify(mine)); else localStorage.removeItem(STORE); } catch (e) { /* (private window: this session only) */ }
  tables.clear();
  for (const fn of [...listeners]) { try { fn(); } catch (e) { console.error("keymap listener", e); } }
}
export function onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }
// (tests: start again from what is stored, or from nothing)
export function reload() { mine = load(); tables.clear(); for (const fn of [...listeners]) { try { fn(); } catch (e) { /* */ } } }

export function keysOf(id) {
  const c = BY.get(id);
  if (!c) return [];
  return Array.isArray(mine[id]) ? mine[id].slice() : c.keys.slice();
}
export const isDefault = (id) => !Array.isArray(mine[id]) || JSON.stringify(mine[id]) === JSON.stringify((BY.get(id) || {}).keys || []);
// combo → id, for every command of a place ("": the editor's; "models": the model viewer's), made when first asked and again after a change
const tables = new Map();
function lookup(space = "") {
  let t = tables.get(space);
  if (t) return t;
  t = new Map();
  for (const c of COMMANDS) if (c.mouse !== "hold" && (c.space || "") === space) for (const k of keysOf(c.id)) if (!t.has(k)) t.set(k, c.id);
  tables.set(space, t);
  return t;
}
export const ownerOf = (combo, space = "") => lookup(space).get(combo) || null;
const spaceOf = (id) => (BY.get(id) || {}).space || "";

function setKeys(id, list) {
  const c = BY.get(id);
  if (!c) return;
  const uniq = [...new Set(list.filter(Boolean))];
  if (JSON.stringify(uniq) === JSON.stringify(c.keys)) delete mine[id]; else mine[id] = uniq;
}
// give combo to id (in place of its slot-th key; past its last: one more). The command that had it loses it: its id is returned.
export function bind(id, combo, slot = 0) {
  const c = BY.get(id);
  if (!c || !combo) return null;
  if (c.plain) combo = plainOf(combo);
  if (c.mouse === "hold") { setKeys(id, [combo]); keep(); return null; }   // (one modifier, and shared: Ctrl is No Snap and the fine steps both)
  const was = ownerOf(combo, spaceOf(id));
  if (was && was !== id) setKeys(was, keysOf(was).filter((k) => k !== combo));
  const list = keysOf(id).filter((k) => k !== combo);
  if (slot < list.length) list.splice(slot, 1, combo); else list.push(combo);
  setKeys(id, list);
  keep();
  return was && was !== id ? was : null;
}
export function unbind(id, combo) { setKeys(id, keysOf(id).filter((k) => k !== combo)); keep(); }
export function reset(id) {
  // (its own keys back; another command that took one of them since gives it up)
  const c = BY.get(id);
  if (!c) return;
  if (c.mouse !== "hold") for (const k of c.keys) { const o = ownerOf(k, spaceOf(id)); if (o && o !== id) setKeys(o, keysOf(o).filter((x) => x !== k)); }
  delete mine[id];
  keep();
}
export function resetAll() { mine = {}; keep(); }

// ---- events → combos ------------------------------------------------------------------------------------------------
const MODS = new Set(["Control", "Shift", "Alt", "Meta", "AltGraph", "OS"]);
// the combo of a key press (null for a modifier on its own)
export function comboOf(e) {
  if (!e || MODS.has(e.key)) return null;
  const code = e.code || codeOfKey(e.key);
  if (!code) return null;
  return [(e.ctrlKey || e.metaKey) && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", code].filter(Boolean).join("+");
}
// (a press made by a page, not the keyboard, may carry its letter only: "z" is KeyZ)
function codeOfKey(k) {
  if (typeof k !== "string") return "";
  if (/^[a-z]$/i.test(k)) return "Key" + k.toUpperCase();
  if (/^[0-9]$/.test(k)) return "Digit" + k;
  return { Escape: "Escape", Enter: "Enter", Delete: "Delete", Tab: "Tab", " ": "Space", PageUp: "PageUp", PageDown: "PageDown" }[k] || (/^F\d{1,2}$/.test(k) ? k : "");
}
export const plainOf = (combo) => String(combo).split("+").pop();
// is this key press one of command id's keys? (a place's own keys, as the model viewer's: no table, no allocation past the combo)
export function pressed(id, e) {
  if (choosing) return false;
  const combo = comboOf(e);
  return !!combo && keysOf(id).includes(combo);
}
// the command a key press asks for, among ids (all when none given); a "plain" command answers its key with Shift held too (Shift: faster),
// never with Ctrl or Alt. Nothing while a key is being chosen in the Keybinds window.
export let choosing = false;
export function setChoosing(on) { choosing = !!on; }
export function match(e, ids = null) {
  if (choosing) return null;
  const combo = comboOf(e);
  if (!combo) return null;
  const want = ids ? new Set(ids) : null;
  let id = ownerOf(combo);
  if (id && (!want || want.has(id))) return id;
  if (modsOf(e).length === 1 && holding("hFaster", e)) {   // (the Faster hold (Shift) + a fly key: the fly key, faster)
    id = ownerOf(e.code);
    if (id && BY.get(id).plain && (!want || want.has(id))) return id;
  }
  return null;
}
// ---- the mouse and the held keys ------------------------------------------------------------------------------------
// e.button 0 / 1 / 2: the left, the middle, the right
const CLICK = ["Click", "Middle-Click", "Right-Click"], DRAG = ["Drag", "Middle-Drag", "Right-Drag"];
export const BUTTON_BIT = [1, 4, 2];      // (e.buttons' bit for each e.button)
export const modsOf = (e) => [(e.ctrlKey || e.metaKey) && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift"].filter(Boolean);
// the gesture an event makes, of a kind ("click" | "dbl" | "wheel" | "drag"): "Ctrl+Right-Click", "Alt+Wheel"...
export function gestureOf(e, kind) {
  const g = kind === "wheel" ? "Wheel" : kind === "dbl" ? (e.button === 0 || e.button === undefined ? "Double-Click" : null) : kind === "drag" ? DRAG[e.button] : CLICK[e.button];
  return g ? [...modsOf(e), g].join("+") : null;
}
// is this event the gesture of command id? (never while a key is being chosen)
export function mouseIs(id, e, kind = (BY.get(id) || {}).mouse) { if (choosing) return false; const g = gestureOf(e, kind); return !!g && keysOf(id).includes(g); }
// the wheel command among ids an event asks for: {id, precise} | null. Rotate and Raise answer with the Fine steps hold held too (precise)
export function wheelCmd(e, ids) {
  if (choosing) return null;
  let id = ownerOf(gestureOf(e, "wheel"));
  if (id && ids.includes(id)) return { id, precise: false };
  const fine = keysOf("hFine")[0];
  if (fine && holding("hFine", e)) {
    id = ownerOf([...modsOf(e).filter((m) => m !== fine), "Wheel"].join("+"));
    if (id && ids.includes(id) && (id === "mRotate" || id === "mRaise")) return { id, precise: true };
  }
  return null;
}
const FLAG = { Ctrl: (e) => !!(e.ctrlKey || e.metaKey), Alt: (e) => !!e.altKey, Shift: (e) => !!e.shiftKey };
// is the hold of command id (Ctrl, Alt or Shift) down in this event?
export const holding = (id, e) => keysOf(id).some((m) => FLAG[m] && FLAG[m](e));
// the hold commands a modifier key (KeyboardEvent.key: "Control", "Shift"...) is
const KEYNAME = { Control: "Ctrl", Meta: "Ctrl", Alt: "Alt", Shift: "Shift" };
export const holdsOfKey = (key) => (KEYNAME[key] ? COMMANDS.filter((c) => c.mouse === "hold" && keysOf(c.id).includes(KEYNAME[key])).map((c) => c.id) : []);
// the look's button(s), for the camera's "Right+Wheel": the drag gestures given to Look around ([2] by default)
export const lookButtons = () => keysOf("mLook").map((g) => DRAG.indexOf(plainOf(g))).filter((b) => b > 0);

// the piece keys of edit/input.js: {combo: action}
export function actionKeys() {
  const out = {};
  for (const c of COMMANDS) if (c.act) for (const k of keysOf(c.id)) out[k] = c.id;
  return out;
}

// ---- words ----------------------------------------------------------------------------------------------------------
const WORD = {
  Escape: "Esc", Delete: "Del", Insert: "Ins", PageUp: "Page Up", PageDown: "Page Down", ContextMenu: "Menu", NumpadEnter: "Num Enter", Space: "Space",
  BracketLeft: "[", BracketRight: "]", Backquote: "`", Minus: "-", Equal: "=", Semicolon: ";", Quote: "'", Comma: ",", Period: ".", Slash: "/",
  Backslash: "\\", IntlBackslash: "\\", ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→", NumpadAdd: "Num +", NumpadSubtract: "Num -",
  NumpadMultiply: "Num *", NumpadDivide: "Num /", NumpadDecimal: "Num .",
};
export function words(combo) {
  if (!combo) return "";
  if (/(Click|Wheel|Drag)$/.test(combo) || /^(Ctrl|Alt|Shift)$/.test(combo)) return combo;   // (the mouse and the holds: written as they are)
  return String(combo).split("+").map((k) => WORD[k] || k.replace(/^Key/, "").replace(/^Digit/, "").replace(/^Numpad/, "Num ")).join("+");
}
// the first key's words ("" when it has none); all: every key, " / " between
export const wordsOf = (id, all = false) => { const ks = keysOf(id); return all ? ks.map(words).join(" / ") : words(ks[0]); };

// ---- what the keys asked for (the tests read it) ----------------------------------------------------------------------
export const log = [];
export function did(id) { log.push(id); if (log.length > 200) log.shift(); }

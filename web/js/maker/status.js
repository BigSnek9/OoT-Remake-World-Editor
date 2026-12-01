// The status bar's line (v1.0): what the mouse and the keys do right now, as key chips with one or two words each.
// It follows what is going on: nothing selected, one piece selected, several, a piece held, a piece being placed, a
// wire being dragged, a path being drawn, pieces being picked for a wire. One place to look; the same words everywhere.
import { $, el, S, on } from "../state.js";
import { maker } from "./api.js";
import * as keymap from "../keymap.js";

// [keys, what], one or two words each, in Title Case, words shortened (a design decision, 2026-11-16); the key chips
// stay as the keyboard writes them. The most used come first: a narrow window drops the last ones whole (style.css .sbhint), never half a chip.
// "@id" is the user's key for that command (../keymap.js, the Keybinds window: live), "@a @b" two chips ("Q" "E"), "@fly" the four fly keys as
// one ("WASD"); a command with no key has no chip, and a row with no chip is left out. Anything else is written as it is (the mouse, Ctrl held).
const IDLE = [["@mSelect", "Select"], ["@mLook", "Look"], ["@fly", "Fly"], ["@properties", "Properties"], ["@togglePieces", "Objects Menu"], ["@paste", "Paste", "clip"]];   // (Tab: a design decision, 2026-11-18; look: the right button since 2026-11-17, camera.js)
const ONE = [["Drag", "Move"], ["@turnLeft @turnRight", "Turn"], ["@mRotate", "Rotate"], ["@mRaise", "Raise"], ["@delete", "Delete"], ["@copy", "Copy"],
  ["@cut", "Cut"], ["@paste", "Paste", "clip"], ["@duplicate", "Duplicate"], ["@mMenu", "Menu"], ["@properties", "Properties"]];
const MANY = [["@mAdd", "Add / Remove"], ["Drag", "Move"], ["@turnLeft @turnRight", "Turn"], ["@delete", "Delete"], ["@copy", "Copy"], ["@cut", "Cut"],
  ["@paste", "Paste", "clip"], ["@duplicate", "Duplicate"], ["@properties", "Properties"]];
// (Del while held: tools.js deletes the selection, which a held piece is; a design decision, 2026-11-17)
const HELD = [["Drag", "Move"], ["@mRotate", "Rotate"], ["@mRaise", "Raise"], ["@lookwheel", "Zoom"], ["@cycleMode", "Arrows"], ["@hPrecise", "Fine Move"], ["@hNoSnap", "No Snap"], ["@delete", "Delete"], ["@pick", "Done"], ["Esc", "Cancel"]];   // (Fine Move: held as an arrow drag starts, grab.js MICRO)
// ("Double-Click" with its capital, a design decision, 2026-11-17; Alt is Rotate, never No Snap: No Snap is Ctrl now, input.js HOLDS)
// (Right+Wheel: forward and back with the piece still in hand, named in the hints too; a design decision, 2026-11-17)
const PLACING = [["Double-Click", "Place"], ["@turnLeft @turnRight", "Turn"], ["@mRotate", "Rotate"], ["@mRaise", "Raise"], ["@lookwheel", "Zoom"], ["@hNoSnap", "No Snap"], ["Esc", "Stop"]];
const WIRING = [["Drop on Object", "Connect"], ["Esc", "Cancel"]];
const PATH = [["Click", "Pick"], ["Drag", "Move"], ["@addPoint", "Add Point"], ["@delete", "Remove"], ["@pick", "Done"], ["Esc", "Cancel"]];
const PICKING = [["Click", "Pick"], ["@pick", "Done"], ["Esc", "Cancel"]];
// the Models page: the viewer's own mouse and Space (modelview.js), not the editor's, which don't apply there (a design decision, 2026-11-18)
const MODELS = [["Drag", "Turn"], ["Wheel", "Zoom"], ["Right-Drag", "Move"], ["Space", "Play / Pause"]];
// the other pages over the 3D view, each its own (a design decision, 2026-11-18). Their keys are the pages' own, not in Keybinds: dialogue.js (Dialogue's
// talk), brain.js (Brain: all clicks). (Logic is a panel beside the 3D view since 2026-11-25, edit/story.js: the view's own keys apply; while it picks, LOGIC_PICK)
const LOGIC_PICK = [["Click", "Pick"], ["Esc", "Cancel"]];
const DIALOGUE = [["Drag", "Pan"], ["Wheel", "Zoom"], ["Drag Box", "Move"], ["Double-Click", "Open"], ["Right-Click", "Menu"], ["F", "Fit"], ["Del", "Remove"]];
const BRAIN = [["Click Enemy", "Open"], ["Click State", "Plans"], ["Click Plan", "Steps"], ["Esc", "Close"]];
// [tab id, state key, name, rows]: the first page whose tab is on
const PAGE_HINTS = [["modelsbtn", "models", "Models", MODELS], ["wordsbtn", "dialogue", "Dialogue", DIALOGUE],
  ["brainbtn", "brain", "Brain", BRAIN]];

// the chips of a row's keys (none: the row is left out)
const FLY = ["flyForward", "flyLeft", "flyBack", "flyRight"];
function chips(keys) {
  if (keys === "@fly") {
    const w = FLY.map((id) => keymap.wordsOf(id));
    if (w.some((x) => !x)) return [];
    return w.every((x) => x.length === 1) ? [w.join("")] : w;
  }
  if (keys === "@lookwheel") { const b = keymap.lookButtons()[0]; return b ? [(b === 1 ? "Middle" : "Right") + "+Wheel"] : []; }   // (the Look's button held + the wheel)
  if (!keys.startsWith("@")) return /^[A-Z]( [A-Z])+$/.test(keys) ? keys.split(" ") : [keys];   // (a chord is one chip, "Alt+Wheel"; a phrase is one)
  return keys.split(" ").map((t) => keymap.wordsOf(t.slice(1))).filter(Boolean);
}
let editor = null, shown = "", keysSeen = 0;
keymap.onChange(() => { keysSeen++; paint(); });      // (a key changed in the Keybinds window: the chips follow at once)
const pageTabs = new Map();      // (tab id -> its button, found once: the tabs are made as their pages install)
function pageState() {
  for (const p of PAGE_HINTS) {
    let b = pageTabs.get(p[0]);
    if (!b || !b.isConnected) { b = $(p[0]); if (b) pageTabs.set(p[0], b); }
    if (b && b.classList.contains("on")) return p.slice(1);
  }
  return null;
}
function state() {
  // (Object Studio, open: its own rows, by what is going on in it (studio.js hint: [key, name, rows]); its Paste is its own clipboard's)
  const st = editor && editor.changes && editor.changes.studio;
  if (st && st.isOpen && st.hint) return st.hint();
  const pg = pageState();
  if (pg) return pg;
  const ch = editor && editor.changes;
  if (ch && ch.wireHandle && ch.wireHandle.dragging) return ["wire", "Connecting", WIRING];
  if (ch && ch.graph && ch.graph.picking) return ["pick", "Picking", LOGIC_PICK];      // (the Logic panel's Pick in 3D)
  if (ch && ch.rails && ch.rails.editing) return ["path", "Path", PATH];
  if (ch && ch.chestLinks && ch.chestLinks.linking) return ["pick", "Picking", PICKING];
  if (maker.held) return ["place:" + maker.held.id, `Placing ${maker.held.name}`, PLACING];
  if (ch && ch.grab && ch.grab.grabbed) return ["held", "Holding", HELD];
  const n = S.selection.length;
  if (n > 1) return ["many:" + n, `${n} Selected`, MANY];
  if (n === 1) return ["one", "Selected", ONE];
  return ["idle", "Hands Free", IDLE];
}
function paint() {
  const box = $("sbhint");
  if (!box) return;
  const [key0, name, rows] = state();
  const clip = !!(editor && editor.changes && editor.changes.several && editor.changes.several.clip) && !key0.startsWith("std:");
  const key = `${key0}|${clip}|${keysSeen}`;
  if (key === shown) return;
  shown = key;
  const out = [];
  if (name) out.push(el("span", "hmode", name));
  for (const [keys, what, when] of rows) {
    if (when === "clip" && !clip) continue;   // (Paste: once something is copied)
    const parts = chips(keys);
    if (!parts.length) continue;
    const hk = el("span", "hk");
    for (const k of parts) hk.append(el("span", "kbd", k));
    hk.append(el("b", null, what));
    out.push(hk);
  }
  box.replaceChildren(...out);
}

// drawn again now (a page that changes what it shows without an event of ours: Object Studio); nothing when nothing changed
export function refreshStatus() { paint(); }

export function initStatus(ed) {
  editor = ed;
  for (const ev of ["selection:changed", "maker:held", "mode:changed", "layout:loaded"]) on(ev, paint);
  setInterval(paint, 250);   // (a hold, a wire or a path starts and ends without an event of ours)
  paint();
}

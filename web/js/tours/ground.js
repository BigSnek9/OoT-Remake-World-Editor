// Ground's tour: a few short stops shown the first time Ground is opened, and again from Options > Tours (tour.js runs it).
// Keep it short and sweet: 3 to 6 stops, a 1-3 word title each, a line or two of plain words, no jargon.
// A stop: { at: [css selectors: one element, or the span from the first to the last], title, text: "words" or () => "words" (made when shown, so a key
// the user changed in Keybinds is named: import * as keymap from "../keymap.js"; keymap.wordsOf(id)) }. A stop whose element isn't on screen is skipped.
// (the hooks are the panel's own data-k names, web/js/edit/ground.js paint())
import * as keymap from "../keymap.js";

export default [
  { at: [".gr-win"], title: "Ground", text: "Shape the land of this map: hills, dips, flat ground and walls." },
  { at: ["[data-k=ground-raise]", "[data-k=ground-smooth]"], title: "Four tools",
    text: "Raise and Lower build up or dig down. Flatten levels the ground. Smooth turns steps and bumps into even slopes." },
  { at: ["[data-k=ground-how]"], title: "Drag to shape",
    text: "Hold the left mouse button and drag on the ground. Shift does the opposite, right-drag looks around, Esc puts the brush down." },
  { at: ["[data-k=ground-size]", "[data-k=ground-size-n]"], title: "Brush size",
    text: "How far the brush reaches: the ring on the ground. Type in the box for an exact size." },
  { at: ["[data-k=ground-hard]", "[data-k=ground-hard-n]"], title: "Hardness",
    text: "0% makes soft, round hills. 100% makes a sharp wall right at the ring's edge." },
  { at: ["[data-k=ground-count]", "[data-k=ground-clear]"], title: "Undo or reset",
    text: () => `Each drag is one step${keymap.wordsOf("undo") ? `: ${keymap.wordsOf("undo")} takes the last one back` : ", and Undo takes the last one back"}. Put back returns the whole map to the game's own ground.` },
];

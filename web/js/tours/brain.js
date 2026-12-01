// Brain's tour: a few short stops shown the first time Brain is opened, and again from Options > Tours (tour.js runs it).
// Keep it short and sweet: 3 to 6 stops, a 1-3 word title each, a line or two of plain words, no jargon.
// A stop: { at: [css selectors: one element, or the span from the first to the last], title, text: "words" or () => "words" (made when shown, so a key
// the user changed in Keybinds is named: import * as keymap from "../keymap.js"; keymap.wordsOf(id)) }. A stop whose element isn't on screen is skipped.
// Three ways it opens: with no enemy picked (the list, then "Pick one"), on an enemy the Brain can't open (the Beamos, the Octorok: "No brain yet"),
// or on one it can (the list, its states, the dials, the chart, a plan, the bar). At most six of the seven stops show at once.
// The parts are brain.js's, by their data-k (tasks/BRAIN_UI.md).
import * as keymap from "../keymap.js";

const key = (id) => { try { return keymap.wordsOf(id) || ""; } catch (e) { return ""; } };

export default [
  { at: ["[data-k=\"brain-foes\"]", ".brn-side-none"], title: "Enemies", text: "Every enemy on this map. Each one has its own brain: pick one to see how it fights." },
  { at: ["[data-k=\"brain-empty\"]"], title: "Pick one", text: "Pick an enemy on the left, or click Edit Brain on an enemy's card." },
  { at: ["[data-k=\"brain-why\"]"], title: "No brain yet", text: "The game keeps this enemy's fight in a form the Brain can't open yet. Pick another enemy to edit." },
  { at: [".brn-states"], title: "States", text: "What it is doing, such as waiting or fighting, and what moves it from one to the next." },
  { at: ["[data-k=\"brain-dials\"]"], title: "Difficulty", text: "Quick ways to make it harder. Eagerness: how soon it attacks again. Spacing: how close it fights. Reactive: it hits back when you swing." },
  { at: ["[data-k=\"brain-chart\"]"], title: "Fight", text: "How it fights, as a small chart. Click a box to see the plans it picks from there." },
  { at: ["[data-k=\"brain-list\"] [data-k=\"brain-plan\"]"], title: "Plans", text: "Each plan is one thing it might do. Click one to change a move, set how often it happens, or take it out." },
  { at: ["[data-k=\"brain-reset\"]", "[data-k=\"brain-redo\"]", "[data-k=\"brain-undo\"]"], title: "Undo",
    text: () => `${key("undo") ? `${key("undo")} takes back` : "Undo takes back"} one change.${document.querySelector("[data-k=\"brain-reset\"]") ? " Put Back returns its whole fight to the game's own." : ""}` },
];

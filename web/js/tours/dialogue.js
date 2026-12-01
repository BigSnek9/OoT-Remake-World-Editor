// Dialogue's tour: a few short stops shown the first time Dialogue is opened, and again from Options > Tours (tour.js runs it).
// Keep it short and sweet: 3 to 6 stops, a 1-3 word title each, a line or two of plain words, no jargon.
// A stop: { at: [css selectors: one element, or the span from the first to the last], title, text: "words" or () => "words" (made when shown, so a key
// the user changed in Keybinds is named: import * as keymap from "../keymap.js"; keymap.wordsOf(id)) }. A stop whose element isn't on screen is skipped.
// The first time Dialogue opens it shows the Find list (no talk open), so the lines and speech box stops show only when the tour is played again from
// Options > Tours with a talk open; the list's stop says what a click opens, so the first run still covers it.
import * as keymap from "../keymap.js";

const key = (id) => { try { return keymap.wordsOf(id) || ""; } catch (e) { return ""; } };

export default [
  { at: ['[data-k="words-find"]', '[data-k="words-changes"]'], title: "Tabs",
    text: "Find has everyone in the game who talks. Your people are the ones you placed. Your changes lists every line you've changed." },
  { at: [".dgl-rail", ".dgl-bar"], title: "Find someone",
    text: "Pick a group on the left, or type a name or any words they say. Child and Adult show who you meet as young or grown-up Link." },
  { at: [".dgl-scroll"], title: "Open a talk",
    text: "Click someone to see everything they say, as a list grouped by talk." },
  { at: [".wl-list"], title: "Their lines",
    text: "Click any line to change it. Type in the filter box to find a line by its words." },
  { at: [".wl-pane"], title: "Change a line",
    text: () => `Type straight into the game's speech box. Select words to colour them, then press Keep${key("undo") ? `. ${key("undo")} undoes` : ""}.` },
  { at: [".wl-view"], title: "Lines or Chart",
    text: "Chart shows the same talk as boxes and arrows, with every question and what follows it." },
];

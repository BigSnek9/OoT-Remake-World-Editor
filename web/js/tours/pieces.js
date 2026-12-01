// Pieces's tour: a few short stops shown the first time Pieces is opened, and again from Options > Tours (tour.js runs it).
// Keep it short and sweet: 3 to 6 stops, a 1-3 word title each, a line or two of plain words, no jargon.
// A stop: { at: [css selectors: one element, or the span from the first to the last], title, text: "words" or () => "words" (made when shown, so a key
// the user changed in Keybinds is named: import * as keymap from "../keymap.js"; keymap.wordsOf(id)) }. A stop whose element isn't on screen is skipped.
import * as keymap from "../keymap.js";

export default [
  { at: [".tbx-root"], title: "Objects",
    text: () => `Everything you can put on the map: people, enemies, chests, walls and more.${keymap.wordsOf("togglePieces") ? ` ${keymap.wordsOf("togglePieces")} shows or hides it.` : ""}` },
  { at: [".tbx-tabs"], title: "Tabs", text: "Each tab holds one kind of object. Keys 1 to 9 pick a tab too." },
  { at: [".tbx-search"], title: "Search", text: "Type part of a name to find an object. On the All tab it looks nearly everywhere." },
  { at: [".tbx-group"], title: "Headings", text: "Objects are grouped by where the game uses them. Click a heading to open it, and again to fold it away." },
  { at: [".tbx-sort"], title: "Order", text: "Sort by place, kind, name or what you use most, and pick the tile size." },
  // (the list itself, not a tile: a list starts with every heading folded, so no tile is on screen for a first visit and the stop was skipped)
  { at: [".tbx-scroll"], title: "Placing", text: "Open a heading, then drag an object into the world. Or click it, then double-click where it goes." },
];

// Logic's tour: a few short stops shown the first time Logic is opened, and again from Options > Tours (tour.js runs it).
// Keep it short and sweet: 3 to 6 stops, a 1-3 word title each, a line or two of plain words, no jargon.
// A stop: { at: [css selectors: one element, or the span from the first to the last], title, text: "words" or () => "words" (made when shown, so a key
// changed in Keybinds is named: import * as keymap from "../keymap.js"; keymap.wordsOf(id)) }. A stop whose element isn't on screen is skipped.
// Logic is a page of its own (edit/logicpage.js, since 2026-11-28): the rules listed on the left, the picked rule's card on the right (edit/story.js
// draws the card). With no rule yet, the stops about a rule's card are skipped.
export default [
  { at: ['[data-k="logic-index"]'], title: "Rules", text: "Every rule in this map, one line each, and it stays where you put it. Objects lists everything in a rule: drag one onto a rule's When or Then." },
  { at: ['[data-k="logic-new"]'], title: "New rule", text: "Pick what sets it off. Objects selected in 3D are offered first, then add what follows." },
  { at: ['[data-k="story-when"]'], title: "When", text: "What sets the whole rule off. + Trigger picks one or several; with two or more, click “all of these” or “any of these” to change it." },
  { at: ['[data-k="story-row"]'], title: "Then", text: "The steps, on a timeline. Click a time to make one wait; the + between two steps adds one there. Also when gives one step a cause of its own." },
  { at: ['[data-k="story-chip"]'], title: "Names", text: "Click any name to see everything that object sets off and everything done to it." },
  { at: ['[data-k="logic-see"]'], title: "See in 3D", text: "Moves the page aside and draws this rule's lines in your map. Back brings the page again." },
];

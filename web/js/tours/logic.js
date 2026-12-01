// Logic's tour: a few short stops shown the first time Logic is opened, and again from Options > Tours (tour.js runs it).
// Keep it short and sweet: 3 to 6 stops, a 1-3 word title each, a line or two of plain words, no jargon.
// A stop: { at: [css selectors: one element, or the span from the first to the last], title, text: "words" or () => "words" (made when shown, so a key
// changed in Keybinds is named: import * as keymap from "../keymap.js"; keymap.wordsOf(id)) }. A stop whose element isn't on screen is skipped.
// Logic is a page of its own (edit/logicpage.js, since 2026-11-28): the rules listed on the left, the picked rule's card on the right (edit/story.js
// draws the card). With no rule yet, the stops about a rule's card are skipped.
export default [
  { at: ['[data-k="logic-index"]'], title: "Rules", text: "Every rule in this map, one line each: when something happens, what follows. A switch is pressed, so a gate opens. Click one to open it." },
  { at: ['[data-k="logic-find"]', '[data-k="logic-group"]'], title: "Find", text: "Search by name, show only the rules with problems or the ones not finished, and group them by room or by what sets them off." },
  { at: ['[data-k="logic-new"]'], title: "New rule", text: "Pick what sets it off (an object, Link entering, a talk or a flag), then add what follows." },
  { at: ['[data-k="story-when"]'], title: "When", text: "What sets the rule off. Hover a name to see it in 3D. Add trigger stacks another, then pick All or Any." },
  { at: ['[data-k="story-row"]'], title: "Then", text: "The steps, on a timeline. Click a time to make that step wait, and click a tag like Permanent to switch it. Add step adds what follows." },
  { at: ['[data-k="logic-see"]'], title: "See in 3D", text: "Moves the page aside and shows the rule's objects in your map. Back brings the page again." },
];

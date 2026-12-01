// Models's tour: a few short stops shown the first time Models is opened, and again from Options > Tours (tour.js runs it).
// Keep it short and sweet: 3 to 6 stops, a 1-3 word title each, a line or two of plain words, no jargon.
// A stop: { at: [css selectors: one element, or the span from the first to the last], title, text: "words" or () => "words" (made when shown, so a key
// the user changed in Keybinds is named: import * as keymap from "../keymap.js"; keymap.wordsOf(id)) }. A stop whose element isn't on screen is skipped.
// (The viewer's keys are the Keybinds window's Models group: the stops name them as the user has them. The Game shaders stop is skipped where
// the game folder has no shader cache: its switch is not shown there.)
import * as keymap from "../keymap.js";

// a command's keys in words ("Right-Drag or Shift+Drag"); none: where to give it one
const keys = (id) => keymap.keysOf(id).map(keymap.words).join(" or ") || "(none: Options > Keybinds)";

export default [
  { at: [".mdl-side"], title: "People", text: "Everyone in the game, one row per model. Search by name, or show only Child or Adult. Click one to see it." },
  { at: [".mv-stage"], title: "Viewer", text: () => `Drag to turn it, ${keys("mvZoom")} to zoom, ${keys("mvMove")} to move. ${keys("mvHome")} puts the view back.` },
  { at: ["[data-k=mv-find]", "[data-k=mv-scrub]"], title: "Animations", text: () => `Click one to play it. ${keys("mvPlay")} pauses, and the bar under the list steps through it.` },
  { at: ["[data-k=mv-light]"], title: "Light", text: "Pick a scene, then turn and raise the light. Floor adds ground and a soft shadow." },
  { at: [".mv-top .seg"], title: "Background", text: "Black, white, green for a green screen, or the light scene's own sky." },
  { at: ["label:has(> [data-k=mv-game])"], title: "Game shaders", text: "Draws the model as the game does. It starts off for each model; the card at the bottom left shows it getting ready." },
];

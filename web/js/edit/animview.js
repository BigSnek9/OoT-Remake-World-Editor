// "View model" in the piece panel (a design decision, 2026-11-14). The list of animations that sat here is in the
// viewer now (web/js/modelview.js, through editor.ui.viewModel): this is only the way in, for any piece that has a
// model. For a character of the level the viewer shows the game character it copies.
// Beside it, for a person of the game: "Speech" (a design decision, 2026-11-15). It opens NPC Dialogue (the Words panel) on that person's whole talk (words.js `who`); shown only when the game has
// lines for that kind (words.js `has`). A character of the level's own gets it too, opening its own talk (words.js `mine`), so every person's Properties
// look the same (a design decision, 2026-11-18).
//   installAnimView(editor, changes, properties) → {dispose()}
import { h, titled } from "./dom.js";
import { pieceName } from "./labels.js";
import { tabIcon } from "../tabs.js";

export function installAnimView(editor, changes, properties) {
  const offs = [];
  const can = () => !!(editor.ui && typeof editor.ui.viewModel === "function");
  // (a piece with nothing to look at: the Trigger Box and the other invisible helpers)
  const hasModel = (a) => !!a && !!a.type && a.type !== "Area" && !(editor.scene && editor.scene.boundsOf && editor.scene.boundsOf(a.type) === null);

  function render(host, a, ctx) {
    const top = ctx && ctx.top && ctx.top.view;      // (the panel's top: View Model with the main buttons)
    const row = top || h("div.oe-props-btns", { "data-k": "view-model-row" });
    if (can() && hasModel(a)) row.append(h("button.z-btn.sm", { type: "button", "data-k": "view-model", title: "Open model viewer",
      onclick: () => editor.ui.viewModel(a.type, pieceName(editor, changes, a)) }, tabIcon("modelsbtn"), h("span.z-btn-t", "Model")));      // (the Models tab's icon, 2026-11-18)      // (its icon: a design decision, 2026-11-17)
    const wp = changes.wordsPanel, own = a && changes.characterOf ? changes.characterOf(a.hash) : null;
    if (wp && wp.mine && own) row.append(h("button.z-btn.sm", { type: "button", "data-k": "speech", title: "Edit what they say, in NPC Dialogue",
      onclick: () => wp.mine(a.hash) }, tabIcon("wordsbtn"), h("span.z-btn-t", "Dialogue")));      // ("Dialogue", the tab's name and icon: a design decision, 2026-11-18)
    else if (wp && wp.has && a && a.type && !own) {
      const b = h("button.z-btn.sm", { type: "button", "data-k": "speech", title: "Edit what they say",
        onclick: () => wp.who(a.type) }, tabIcon("wordsbtn"), h("span.z-btn-t", "Dialogue"));
      // (greyed while it has nothing to say: the panel's top keeps Speech in its place, a design decision, 2026-11-18)
      const say = (yes) => { b.disabled = !yes; b.title = yes ? "Edit what they say" : "It has nothing to say"; };
      say(wp.known(a.type) === true);
      row.append(b);
      if (wp.known(a.type) === null) wp.has(a.type).then((yes) => { say(yes); if (!top && yes && !row.isConnected && host.isConnected) host.append(row); });
    }
    if (!top && (row.querySelector("button:not([hidden])") || row.childElementCount)) host.append(row);
  }
  if (properties && properties.addGeneral) offs.push(properties.addGeneral(render));
  return { dispose() { for (const off of offs.splice(0)) { try { off && off(); } catch (e) { /* ignore */ } } } };
}

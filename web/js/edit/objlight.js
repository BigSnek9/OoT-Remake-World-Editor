// "Light" on an object (a design decision, 2026-11-24).
// The build's rule is oot/objlight.py: Auto (as before), Live (lit from the light probes where it is now, no baked shadow on the ground), Baked
// (an entry in the area's baked light: a piece you added only, a game piece has the game's own) or None (no light of its own from the build, no
// baked shadow). Kept on the piece's tune change, `"light"` (changes.light). One model serves every piece of it, so Live on one lights all of
// them in the level the same way: said under the choices.
// What a type can take comes from GET /api/objlight?types=<type> ({model, baked, live, shadow}), asked once per type. Every piece with a model
// has the section (2026-11-24: a floor switch showed no section, which read as nothing having changed): one with nothing baked and no baked
// shadow (floor, eye and hit switches, pots, enemies) says so in one line. Boxes and markers with no model have none.
//   installObjLight(editor, changes, {properties, api}) → {kindOf(type) → Promise, dispose()}
import { h } from "./dom.js";

const SAY = {
  auto: { ours: "Live where it can be, else baked.", game: "As the game has it." },
  live: "Lit where it is now, as it moves. No baked shadow.",
  baked: "Takes the light of its spot. Fixed.",
  none: "No light added. No baked shadow.",
};
const TITLE = { auto: "Auto", live: "Live", baked: "Baked", none: "None" };

export function installObjLight(editor, changes, { properties = changes.properties || null, api = null } = {}) {
  const apiOf = () => api || editor.api;
  const offs = [];
  const kinds = new Map();      // type -> {baked, live, shadow} once known
  const asking = new Map();     // type -> Promise
  const storeHash = (x) => String(changes.storeHash ? changes.storeHash(x) : x);
  const ours = (a) => storeHash(a.hash).startsWith("@");
  const ro = () => !!changes.readOnly;
  const failed = new Map();     // type -> when the server last failed to answer (asked again after RETRY ms, not on every repaint)
  const RETRY = 15000;
  function kindOf(type) {
    if (!type) return Promise.resolve(null);
    if (!asking.has(type)) {
      if (failed.has(type) && performance.now() - failed.get(type) < RETRY) return Promise.resolve(null);
      const p = (apiOf() && apiOf().get ? apiOf().get(`/api/objlight?types=${encodeURIComponent(type)}`) : Promise.reject(new Error("no server")))
        .then((r) => { const k = (r && r.types && r.types[type]) || null; kinds.set(type, k); failed.delete(type); if (properties && properties.rerender) properties.rerender(); return k; },
          () => { asking.delete(type); failed.set(type, performance.now()); return null; });
      asking.set(type, p);
    }
    return asking.get(type);
  }
  // (every object with a model has the section, so the choice is never hidden: one with nothing baked says so in one line)
  const has = (a) => {
    if (!a || !a.type) return false;
    if (!kinds.has(a.type)) { kindOf(a.type); return false; }      // (shown once the answer is in: rerender)
    const k = kinds.get(a.type);
    return !!k && !!k.model;
  };
  const nothing = (k) => !k.baked && !k.shadow;
  const cur = (a) => (changes.lightOf ? changes.lightOf(a.hash) : null) || "auto";
  function set(a, value, ctx) {
    if (ro()) { if (ctx && ctx.toast) ctx.toast(`Read only: ${changes.readOnly}`, "warn"); return; }
    try { changes.light(a.hash, value === "auto" ? null : value); } catch (e) { if (ctx && ctx.toast) ctx.toast(e.message, "warn"); }
    if (ctx && ctx.rerender) ctx.rerender();
  }
  function render(host, a, ctx = {}) {
    const k = kinds.get(a.type) || { model: false, baked: false, live: null, shadow: false };
    const mine = ours(a), now = cur(a);
    if (nothing(k) && now === "auto") {
      host.append(h("h3.oe-props-h", "Light"), h("div.z-field-say", { "data-k": "light-say" }, "Always lit live: nothing of it is baked, and it casts no baked shadow."));
      return;
    }
    const options = ["auto", "live", ...(mine && k.baked ? ["baked"] : []), "none"];
    const box = h("div.z-choices", { "data-setting": "light" });
    for (const v of options) {
      const on = v === now;
      box.append(h("button.z-choice", { type: "button", class: on ? "on" : null, "data-value": v, "aria-pressed": String(on), disabled: ro(),
        onclick: () => { if (!on) set(a, v, ctx); } },
        h("span.z-radio"), h("span", h("b", TITLE[v]), h("small", v === "auto" ? SAY.auto[mine ? "ours" : "game"] : SAY[v]))));
    }
    host.append(h("h3.oe-props-h", "Light"), box);
    const notes = [];
    if (now === "live" && k.baked) notes.push("Every object of this kind in the level is lit live too: they share one model.");
    if (now === "live" && k.live === false) notes.push("Part of it stays baked: the game can't light that part live.");
    if (now !== "auto" && !k.shadow) notes.push("It casts no baked shadow in the game either.");
    if (notes.length) host.append(h("div.z-field-say", { "data-k": "light-say" }, notes.join(" ")));
  }
  if (properties) offs.push(properties.addSection({ id: "light", label: "Light", order: 56, when: has, render,
    summary: (a) => { const k = kinds.get(a.type); return k && nothing(k) && cur(a) === "auto" ? "Always live" : TITLE[cur(a)]; },
    changed: (a) => cur(a) !== "auto",
    reset: (a) => { if (cur(a) !== "auto") changes.light(a.hash, null); } }));
  return { kindOf, dispose() { for (const o of offs) { try { o(); } catch (e) { /* ignore */ } } kinds.clear(); asking.clear(); } };
}

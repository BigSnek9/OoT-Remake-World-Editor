// A piece told to react to a second thing (a design decision, 2026-11-13: Play used to refuse it late, with "Skulltula: Can't do
// that: it already waits for something else. Undo this change, or take it off the list of changes.", which was hard to act on).
// The editor asks right there, while editing, instead of letting Play refuse later:
//   a wire dropped on a piece that already reacts to something (a wire, or an enemy's own "When Link comes near"), or
//   "When Link comes near" picked on an enemy that is wired, opens a small card at the piece:
//     "The Stalfos already appears when Link comes near."
//     [Both: needs both] [Either one] [Replace with the Skulltula] [Cancel]
//   Both / Either are the trigger's Needs (all / any, MAKER 30 C2); what the build can't make (the server's /api/triggers:
//   one kind of thing per piece, a kind that takes one piece, `near.joinsOtherWhens`, the Needs it offers) is greyed out
//   and the card says why. Each button is one undo step.
//   clashOf(editor, changes, backend, to, add) → null (nothing to ask) | {say, choices: [{k, label, ok, why, run}]}
//     add: {from, check} (a wire from piece `from`, the backend's wireCheck) | {near: metres} ("When Link comes near")
//   askClash(editor, changes, clash, {at: {x, y} | element, done(k)}) → the card (one at a time; Esc, Cancel or a click
//     elsewhere changes nothing)
//   whenNow(changes, backend, to) → [{near: true, words} | {trigger, words}]: what the piece reacts to now
import { h } from "./dom.js";

const cap = (s) => String(s).replace(/^./, (c) => c.toUpperCase());
// a kind of thing a piece can react to, in plain words
const KIND = { switch: "a switch", torch: "a torch", enemies: "beaten enemies", chest: "an opened chest", near: "Link coming near" };
const nearOf = (changes, x) => { const v = changes.tuneOf ? changes.tuneOf(x).near : undefined; return v === undefined || v === null ? null : v; };

export function whenNow(changes, backend, to) {
  const out = [], t = backend.get(to);
  if (nearOf(changes, to) !== null) out.push({ near: true, words: "Link comes near" });
  if (t && t.on.length) out.push({ trigger: t, words: backend.whenWords(to) });
  return out;
}

export function clashOf(editor, changes, backend, to, add) {
  const obj = (x) => editor.objects.get(x);
  const b = obj(to);
  if (!b || !add) return null;
  const now = whenNow(changes, backend, to);
  const nearOn = now.some((n) => n.near), t = backend.get(to), wired = !!(t && t.on.length);
  const the = (x) => backend.the(x), verb = backend.verbOf(to), joins = backend.nearJoins ? backend.nearJoins() : null;
  const say = (words) => `${cap(the(to))} already ${verb} when ${words}.`;
  const needsOf = (combo) => (combo && Array.isArray(combo.needs) && combo.needs.length ? combo.needs : ["all"]);
  const tag = (label) => `${label}: ${cap(the(to))}`;
  if (add.from) {
    const c = add.check, from = add.from;
    if (!c || !c.ok || (!nearOn && !wired)) return null;
    // (MAKER 36 rule 1: a second wire into a slot that joins is never a clash: it joins, with ALL / ANY on the target)
    if ((c.joins || (c.slots && c.slots.length > 1)) && !nearOn) return null;
    // (what can be built: the same kind that takes several, and "comes near" only when the build joins it)
    let why = null, needs = ["all", "any"];
    if (wired && t.when !== c.when) why = `Can't mix ${KIND[t.when] || t.when} and ${KIND[c.when] || c.when} yet.`;
    else if (wired && !(backend.comboFor(b, c.when) || {}).several) why = `Can't yet: only one ${c.when === "near" ? "Trigger Box" : "object"} of this kind.`;
    else if (nearOn && !joins) why = `Can't yet: "Link comes near" together with a Logic rule.`;
    if (!why) {
      if (wired) needs = needs.filter((n) => needsOf(backend.comboFor(b, c.when)).includes(n));
      if (nearOn) needs = needs.filter((n) => joins.needs.includes(n));
    }
    const words = now.map((n) => n.words).join(", and when ");
    const join = (need) => () => changes.gesture(tag(need === "any" ? "Either one" : "Both"), () => {
      const on = wired && t.when === c.when ? [...t.on, from] : [from];
      changes.trigger(to, { when: c.when, on, then: c.then, ...(wired && t.how ? { how: t.how } : {}), ...(wired && t.latch ? { latch: t.latch } : {}), needs: need }, { keepNeeds: nearOn });
    });
    const label = `Connect ${the(from)} to ${the(to)}`;
    return {
      say: say(words), to, from,
      choices: [
        { k: "both", label: "Both", ok: !why && needs.includes("all"), why: why || `Can't yet: the build can't wait for both.`, run: join("all") },
        { k: "either", label: "Either one", ok: !why && needs.includes("any"), why: why || `Can't yet: the build needs both.`, run: join("any") },
        { k: "replace", label: `Replace with ${the(from)}`, ok: true, why: null, run: () => changes.gesture(label, () => {
          if (nearOn) changes.tune(to, { near: null, floor: null }, { label });
          changes.trigger(to, { when: c.when, on: [from], then: c.then });
        }) },
      ],
    };
  }
  if (add.near !== undefined) {
    if (!wired || nearOn) return null;
    const why = !joins ? `Can't yet: "Link comes near" together with a Logic rule.` : null;
    const needs = joins ? joins.needs : [];
    const near = (need) => () => changes.gesture(tag(need === "any" ? "Either one" : "Both"), () => {
      changes.tune(to, { near: Number(add.near), ...(changes.nearFloorPatch ? changes.nearFloorPatch(to) : {}) }, { label: "Appears when Link comes near" });
      if ((t.needs || "all") !== need) changes.trigger(to, { when: t.when, on: t.on, then: t.then, ...(t.how ? { how: t.how } : {}), ...(t.latch ? { latch: t.latch } : {}), needs: need }, { keepNeeds: true });
    });
    return {
      say: say(backend.whenWords(to)), to,
      choices: [
        { k: "both", label: "Both", ok: !why && needs.includes("all"), why: why || `Can't yet: the build can't wait for both.`, run: near("all") },
        { k: "either", label: "Either one", ok: !why && needs.includes("any"), why: why || `Can't yet: the build needs both.`, run: near("any") },
        { k: "replace", label: `Use "Link comes near"`, ok: true, why: null, run: () => changes.gesture("Appears when Link comes near", () => {
          changes.trigger(to, null);
          changes.tune(to, { near: Number(add.near), ...(changes.nearFloorPatch ? changes.nearFloorPatch(to) : {}) }, { label: "Appears when Link comes near" });
        }) },
      ],
    };
  }
  return null;
}

let open = null;   // {card, close}
export function askClash(editor, changes, clash, { at = null, done = () => {} } = {}) {
  if (open) open.close();
  const offs = [];
  let card = null;
  function close() {
    if (!card) return false;
    card.remove(); card = null;
    for (const o of offs.splice(0)) { try { o && o(); } catch (e) { /* */ } }
    open = null;
    return true;
  }
  const pick = (ch) => {
    if (!ch.ok || changes.readOnly) return;
    close();
    try { ch.run(); } catch (e) { try { editor.ui.toast(`That didn't work: ${e.message}`, "warn"); } catch (x) { /* */ } return; }
    done(ch.k);
  };
  const whys = [...new Set(clash.choices.filter((c) => !c.ok && c.why).map((c) => c.why))];
  card = h("div.oe-wirecard.oe-clash", { role: "dialog", "aria-label": "Choose", "data-target": clash.to },
    h("p.oe-wirecard-say", clash.say),
    h("div.oe-wirecard-btns",
      ...clash.choices.map((c) => h(`button.z-btn.sm${c.k === "replace" ? "" : ".quiet"}`, { type: "button", "data-k": `clash-${c.k}`, disabled: !c.ok || !!changes.readOnly, title: c.ok ? null : c.why, onclick: () => pick(c) }, c.label)),
      h("button.z-btn.sm.quiet", { type: "button", "data-k": "clash-cancel", onclick: () => { close(); done(null); } }, "Cancel")),
    ...whys.map((w) => h("p.oe-wirecard-sub.oe-clash-why", w)));
  document.body.append(card);
  let x = innerWidth / 2, y = innerHeight / 3;
  if (at && at.getBoundingClientRect) { const r = at.getBoundingClientRect(); x = r.left; y = r.bottom; }
  else if (at && Number.isFinite(at.x)) { x = at.x; y = at.y; }
  const cw = card.offsetWidth || 320, chh = card.offsetHeight || 120;
  card.style.left = `${Math.round(Math.max(8, Math.min(x + 12, innerWidth - cw - 8)))}px`;
  card.style.top = `${Math.round(Math.max(8, Math.min(y + 12, innerHeight - chh - 8)))}px`;
  const outside = (e) => { if (card && !card.contains(e.target)) { close(); done(null); } };
  setTimeout(() => { if (card) addEventListener("pointerdown", outside, true); }, 0);
  offs.push(() => removeEventListener("pointerdown", outside, true));
  if (changes.input) offs.push(changes.input.on("cancel", () => (card ? (close(), done(null), true) : false), { priority: 66 }));
  const first = card.querySelector("button:not([disabled])");
  if (first) try { first.focus({ preventScroll: true }); } catch (e) { /* */ }
  open = { card, close };
  return card;
}
export const clashCard = () => (open ? open.card : null);
export const closeClash = () => (open ? open.close() : false);

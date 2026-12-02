// The level's checks, with no panel of their own (v1.0: the ledger dock went with the advanced editor). After each
// edit the document goes to POST /api/validate (debounced); what comes back is kept for whoever shows it: the wires'
// notes in the piece panel (triggers.js: wire-other-room, piece-in-two-groups), Play's own checks. Also the save chip
// (savebar.js) for the status bar: Saved / Unsaved changes [Save] / the save's errors.
//   installChecks(editor, changes) → {problems(), validate(now?), onLoad(fn) (each map's load as the same build counts it), onCuts(fn) (the pieces a cut
//   reaches and their cut copies), chip (an element, or null), dispose()}
import { h } from "./dom.js";
import { saveChip } from "./savebar.js";

export function installChecks(editor, changes) {
  let problems = [], error = null, timer = null, seq = 0, roomKey = "", chip = null;
  const loadFns = new Set();   // (who wants each map's load from the same build: {"area/set": {near, total, logic}})
  const cutFns = new Set();    // (who wants the pieces a cut reaches: {"area/set": {piece: its cut copy}}, the Wall Eraser's hole in the view, eraser.js)
  const chipBox = h("span.oe-savebox");
  function showChip() {
    if (chip) chip.dispose();
    chip = null;
    chipBox.replaceChildren();
    if (changes.saver) { chip = saveChip(changes.saver, { save: () => changes.save(), auto: () => changes.autosave }); chipBox.append(chip); }
  }
  // (the server's wire-other-room and piece-in-two-groups lines show on the wires in the piece panel: repaint it when they change)
  function roomLines() {
    const k = problems.filter((p) => p && (p.code === "wire-other-room" || p.code === "piece-in-two-groups")).map((p) => `${p.code}|${p.hash}|${p.change}`).sort().join(",");
    if (k === roomKey) return;
    roomKey = k;
    if (changes.properties && changes.properties.rerender) changes.properties.rerender();
  }
  function validateSoon() { clearTimeout(timer); timer = setTimeout(() => validate(), 1200); }
  async function validate(now) {
    if (now) clearTimeout(timer);
    const my = ++seq;
    if (!changes.mod && !changes.store.changes.length) { problems = []; error = null; roomLines(); for (const fn of cutFns) { try { fn({}, {}); } catch (e) { console.error(e); } } return problems; }
    try {
      const r = await editor.api.post("/api/validate", { doc: changes.store.toJSON(), name: changes.mod || undefined });
      if (my !== seq) return problems;
      problems = r.problems || [];
      error = null;
      roomLines();
      if (r.load) for (const fn of loadFns) { try { fn(r.load); } catch (e) { console.error(e); } }   // (the Load meter's logic groups, loadmeter.js)
      for (const fn of cutFns) { try { fn(r.cuts || {}, r.cutReach || {}); } catch (e) { console.error(e); } }
    } catch (e) {
      if (my === seq) error = e.message;
    }
    return problems;
  }
  const offs = [
    changes.on("changes:updated", (e) => { if (!e || (e.reason !== "meta" && e.reason !== "saved")) validateSoon(); }),
    changes.on("autosave:changed", showChip),
    changes.on("mod:opened", () => { showChip(); problems = []; validate(true); }),
  ];
  showChip();
  if (changes.mod || changes.dirty) validate(true);
  return {
    problems: () => problems,
    get error() { return error; },
    validate,
    onLoad(fn) { loadFns.add(fn); return () => loadFns.delete(fn); },
    onCuts(fn) { cutFns.add(fn); return () => cutFns.delete(fn); },
    el: chipBox,
    dispose() { clearTimeout(timer); for (const o of offs) if (typeof o === "function") o(); if (chip) chip.dispose(); chipBox.remove(); },
  };
}

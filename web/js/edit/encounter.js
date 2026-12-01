// The Encounter tab of the piece panel (a design decision, 2026-11-14). An encounter is not a thing that is placed or saved: it is every
// piece joined to the selected one by wires, worked out from the wires themselves each time it is shown, so it can
// never disagree with them. The same wires the pieces' own rows show (wirecard.js), read the other way round, by what
// happens:
//
//     WHEN  [Trigger Box]                         +
//       →  Turn on · Fire Wall        (pin) (camera) ×
//       →  Appear · Stalfos 1                        ×
//       + then…
//     WHEN  [Stalfos 1] [Stalfos 2] [Stalfos 3]  ALL   +
//       →  Turn off · Fire Wall       (pin) (camera) ×
//
// A rule is one cause (the same pieces, joined the same way) and everything it sets off. Its + adds a piece to the
// cause (wired into every action of the rule); "+ then…" adds something the cause sets off; ALL / ANY flips every
// action of the rule; a name goes to that piece and stays on this tab. Each action keeps its row's own buttons (Stays
// done, Focus cutscene, Remove), taken from the row itself so the two can never differ.
//   rulesOf(groupOf(x)) is what is drawn; both are exported for the tests through the returned object.
//   installEncounter(editor, changes, {backend, wireCard, properties}) → {groupOf, rulesOf, groups, ruleBox, dispose}
//   groups() is every encounter of the area and ruleBox(rule, x, goTo) one rule drawn: the Wiring panel (wiring.js) lists them all with the very same rows.
import { h } from "./dom.js";
import { wiEl, fxOf, didOf, WHEN_KINDS } from "./wireicons.js";

export function installEncounter(editor, changes, { backend, wireCard, properties } = {}) {
  const offs = [];
  const C = wireCard;
  const obj = (x) => editor.objects.get(x);
  const ro = () => !!changes.readOnly;
  const name = (x) => (C && C.name ? C.name(x) : (obj(x) || {}).type || "object");
  const toast = (m, k = "info", o) => { try { editor.ui.toast(m, k, o); } catch (e) { /* (no toasts) */ } };
  const undoAction = () => (changes.undo ? [{ label: "Undo", fn: () => changes.undo() }] : []);
  const step = (label, fn) => (changes.gesture ? changes.gesture(label, fn) : fn());

  // every wire of the area: [{target, then, when, on: [sources]}] (the view's own list when it has one: it is kept up to date)
  function wiresAll() {
    const W = editor.maker && editor.maker.wires;
    if (W && typeof W.list === "function") { try { return W.list(); } catch (e) { /* (fall through) */ } }
    const out = [];
    for (const a of editor.objects.all()) {
      let ts = [];
      try { ts = changes.triggersOf ? changes.triggersOf(a.hash) : []; } catch (e) { ts = []; }
      for (const t of ts) { const on = (t.on || []).filter((x) => obj(x)); if (on.length) out.push({ target: a.hash, then: t.then, when: t.when, on }); }
    }
    return out;
  }
  // the pieces joined to x by wires, x among them, in the order met: targets and sources alike
  function groupOf(x) {
    const ws = wiresAll(), next = new Map();
    const link = (a, b) => { if (!next.has(a)) next.set(a, new Set()); next.get(a).add(b); };
    for (const w of ws) for (const s of w.on) { link(w.target, s); link(s, w.target); }
    if (!next.has(x)) return [];
    const seen = [x];
    for (let i = 0; i < seen.length; i++) for (const y of next.get(seen[i]) || []) if (!seen.includes(y) && obj(y)) seen.push(y);
    return seen;
  }
  // the rules of a group: one per cause, [{key, sources: [{hash, when}], needs: "all" | "any" | null, actions: [{target, then, slot, now}]}]
  function rulesOf(group) {
    const rules = new Map();
    for (const t of group) {
      const a = obj(t);
      if (!a) continue;
      for (const s of backend.slotsOf ? backend.slotsOf(a) : []) {
        const now = backend.slotNow(t, s);
        if (!now.n) continue;
        const sources = now.wires.flatMap((w) => w.on.map((hash) => ({ hash, when: w.when })));
        const needs = now.n > 1 ? now.needs : null;
        const key = `${sources.map((q) => q.hash).sort().join(",")}|${needs || ""}`;
        if (!rules.has(key)) rules.set(key, { key, sources, needs, actions: [] });
        rules.get(key).actions.push({ target: t, then: s.then, slot: s, now });
      }
    }
    return [...rules.values()];
  }

  // every encounter of the area: the groups of pieces joined by wires, each in the order met
  function groups() {
    const seen = new Set(), out = [];
    for (const w of wiresAll()) for (const y of [...w.on, w.target]) {
      if (seen.has(y) || !obj(y)) continue;
      const g = groupOf(y);
      for (const z of g) seen.add(z);
      if (g.length > 1) out.push(g);
    }
    return out;
  }

  const toTab = (x) => { if (properties && properties.open) properties.open(x, { tab: "encounter" }); else if (editor.select) editor.select([x]); };
  // a row's own buttons and notes, from the row itself (wirecard.js `group`): everything but its +
  function rowParts(act) {
    const g = C && C.group ? C.group(act.target, act.slot) : null;
    if (!g) return { tools: [], notes: [] };
    return { tools: [...g.querySelectorAll(".oe-wg-tools > *")].filter((b) => b.dataset.k !== "slot-add"), notes: [...g.querySelectorAll(".oe-wg-note")] };
  }
  // + on a cause: a piece that fits every action of the rule, wired into each of them
  function addSource(anchor, rule) {
    const fits = rule.actions.map((act) => new Map(C.sourcesFor(act.target, act.slot).map((r) => [r.from, r])));
    const rows = [...fits[0].values()].filter((r) => fits.every((m) => m.has(r.from)));
    C.openList(anchor, "Also when…", rows.map((r) => ({ label: name(r.from), hint: C.metres(r.d), icon: r.when, kind: r.when, own: r.own, d: r.d, piece: r.from, run: () => {
      const n = step("Connect", () => rule.actions.map((act) => backend.wire(r.from, act.target, act.then)).filter((q) => q && q.ok).length);
      if (n) toast(`Connected: ${name(r.from)} now sets off ${n === 1 ? "this rule" : `${n} things`}.`, "info", { ms: 6000, actions: undoAction() });
    } })), null);
  }
  // "+ then…": something every piece of the cause can set off
  function addAction(anchor, rule) {
    const key = (r) => `${r.to}|${r.then}`;
    const fits = rule.sources.map((q) => new Map(C.targetsFor(q.hash).map((r) => [key(r), r])));
    const have = new Set(rule.actions.map((act) => `${act.target}|${act.then}`));
    const rows = [...fits[0].values()].filter((r) => !have.has(key(r)) && fits.every((m) => m.has(key(r))));
    C.openList(anchor, "Then also…", rows.map((r) => { const fx = fxOf(r.then); return { label: `${fx.label} · ${name(r.to)}`, hint: C.metres(r.d), icon: fx.icon, own: r.own, d: r.d, then: r.then, piece: r.to, run: () => {
      const n = step("Connect", () => rule.sources.map((q) => backend.wire(q.hash, r.to, r.then)).filter((x) => x && x.ok).length);
      if (n && rule.needs && changes.slotNeeds) changes.slotNeeds(r.to, r.then, rule.needs);   // (joined as the rule is: ALL stays ALL)
      if (n) toast(`Connected: ${fx.label} · ${name(r.to)}.`, "info", { ms: 6000, actions: undoAction() });
    } }; }), null);
  }
  // "+ When…" under the rules: a new cause, then what it sets off (the piece's own Connect to… list)
  function addRule(anchor, x, group) {
    const rows = editor.objects.all().filter((o) => o && !o.ghost && backend.canWire && backend.canWire(o) && C.targetsFor(o.hash).length)
      .map((o) => ({ label: name(o.hash), hint: C.metres(C.far(o.hash, x)), icon: (backend.kindsOf ? backend.kindsOf(o) : [])[0] || "arrow", kind: (backend.kindsOf ? backend.kindsOf(o) : [])[0], piece: o.hash, own: C.ownPiece(o.hash) || group.includes(o.hash), d: C.far(o.hash, x),
        run: () => C.connectFrom(anchor, o.hash) }))
      .sort((p, q) => p.d - q.d);
    C.openList(anchor, "When…", rows, null);
  }

  // THE EVENT AND THE ACTION ARE CHOICES (a design decision, 2026-11-15). Each cause says what its piece does ("Defeated", "Entered", "Pressed") on a small button: its list is the
  // events the game lets that piece be listened to for (one, for most pieces today). Each action's word is a button too: its list is everything else this
  // cause can do to that piece ("Open" for "Appear" on bars); picking one rewires it in one undo step, ALL / ANY kept.
  const cap = (s) => String(s || "").replace(/^./, (c) => c.toUpperCase());
  const eventOf = (q) => cap(didOf(q.when, (obj(q.hash) || {}).type));
  function pickEvent(anchor, q) {
    const a = obj(q.hash), kinds = a && backend.kindsOf ? backend.kindsOf(a) : [q.when];
    const rows = (kinds.includes(q.when) ? kinds : [q.when, ...kinds]).map((k) => ({ label: cap(didOf(k, a && a.type)), hint: k === q.when ? "now" : null, icon: k, kind: k, own: true, d: 0,
      run: () => { if (k !== q.when) toast("This event isn't built yet.", "info", { ms: 5000 }); } }));
    C.openList(anchor, `${name(q.hash)}: when it is…`, rows, null);
  }
  // the other things the piece of an action can have done to it (its other slots). Whether this cause may do one is only known with the old wire out of
  // the way (while it is wired the check says "already wired"), so it is tried: the old wires out, the new ones in; if the new one is refused, the old
  // ones go back and the reason is said. One undo step either way.
  const otherThens = (rule, act) => { const have = new Set(rule.actions.filter((x) => x.target === act.target).map((x) => x.then));
    return (backend.slotsOf ? backend.slotsOf(obj(act.target)) : []).map((sl) => sl.then).filter((t) => !have.has(t)); };
  function swapAction(anchor, rule, act) {
    const srcs = rule.sources.map((q) => q.hash), thens = otherThens(rule, act);
    if (!thens.length) { toast(`Only ${fxOf(act.then).label} works for ${name(act.target)}.`, "info", { ms: 4000 }); return; }
    C.openList(anchor, `${name(act.target)}: instead…`, thens.map((then) => { const fx = fxOf(then); return { label: `${fx.label} · ${name(act.target)}`, icon: fx.icon, then, piece: act.target, own: true, d: 0, run: () => {
      let why = null;
      const n = step("Change what happens", () => {
        const keep = rule.actions.filter((x) => x.target === act.target && x.then !== act.then);
        for (const sh of srcs) backend.unwire(act.target, sh);
        const got = srcs.map((sh) => backend.wire(sh, act.target, then));
        const k = got.filter((r) => r && r.ok).length;
        if (k < srcs.length) {      // (refused for one of the causes: everything as it was)
          why = (got.find((r) => r && !r.ok && r.why) || {}).why || null;
          for (const sh of srcs) backend.unwire(act.target, sh);
          for (const sh of srcs) backend.wire(sh, act.target, act.then);
        }
        for (const x of keep) for (const sh of srcs) backend.wire(sh, x.target, x.then);      // (the same cause's other actions on this piece went with the unwire)
        if (k === srcs.length && rule.needs && changes.slotNeeds) changes.slotNeeds(act.target, then, rule.needs);
        return k === srcs.length ? k : 0;
      });
      if (n) toast(`${name(act.target)}: ${fx.label} now.`, "info", { ms: 6000, actions: undoAction() });
      else toast(`Can't do "${fx.label}" to ${name(act.target)}${why ? `: ${why}` : ""}.`, "warn", { ms: 7000 });
    } }; }), null);
  }
  // one rule drawn: its cause on top (the pieces, ALL / ANY, +), what it sets off under it. `x`: the piece shown as "this one" (or null); goTo(hash): a name clicked
  function ruleBox(rule, x = null, goTo = toTab) {
    {
      const many = rule.sources.length > 1, any = rule.needs === "any";
      const kindOf = (el, kind) => { if (WHEN_KINDS[kind]) el.style.setProperty("--k", WHEN_KINDS[kind][1]); return el; };      // (a custom property: set, not assigned)
      const chips = rule.sources.map((q) => kindOf(h("div.oe-wchip" + (q.hash === x ? ".on" : ""), { "data-k": "enc-src", "data-from": q.hash, "data-kind": q.when, role: "button", tabindex: "0", title: `Go to ${name(q.hash)}`,
        onclick: (e) => { if (e.target.closest(".oe-wchip-x, .oe-wchip-ev")) return; goTo(q.hash); } },
        wiEl(q.when), h("span.oe-wchip-n", name(q.hash)),
        h("button.oe-wchip-ev", { type: "button", "data-k": "enc-event", title: "Pick its event", "aria-label": `${name(q.hash)}: ${eventOf(q)}`, onclick: (e) => pickEvent(e.currentTarget, q) }, eventOf(q)),
        h("button.oe-wchip-x", { type: "button", "data-k": "enc-src-remove", title: `Remove ${name(q.hash)}`, "aria-label": `Remove ${name(q.hash)}`, disabled: ro(),
          onclick: () => { const n = step("Remove connections", () => rule.actions.filter((act) => backend.unwire(act.target, q.hash)).length); if (n) toast(`Connections removed: ${name(q.hash)}.`, "info", { ms: 6000, actions: undoAction() }); } }, "×")), q.when));
      const gate = many ? h("button.oe-wgate", { type: "button", "data-k": "enc-join", "data-value": rule.needs, disabled: ro(),
        title: any ? "One is enough" : "All are needed",
        onclick: () => step("Needs", () => { for (const act of rule.actions) if (changes.slotNeeds) changes.slotNeeds(act.target, act.then, any ? "all" : "any"); }) }, any ? "ANY" : "ALL") : null;
      const more = h("button.oe-wt", { type: "button", "data-k": "enc-add-src", title: "Add an object", "aria-label": "Add an object", disabled: ro(),
        onclick: (e) => addSource(e.currentTarget, rule) }, wiEl("plus"));
      const acts = rule.actions.map((act) => {
        const fx = fxOf(act.then), parts = rowParts(act);
        const row = h("div.oe-enc-act" + (act.target === x ? ".on" : ""), { "data-k": "enc-act", "data-target": act.target, "data-then": act.then, "data-slot": fx.off ? "off" : "on" },
          (otherThens(rule, act).length
            ? h("button.oe-enc-fx", { type: "button", "data-k": "enc-fx", disabled: ro(), title: "Change what happens", onclick: (e) => swapAction(e.currentTarget, rule, act) }, wiEl(fx.icon), fx.label)
            : h("span.oe-enc-fx", { "data-k": "enc-fx", title: "The only option" }, wiEl(fx.icon), fx.label)), h("span.oe-dot", "·"),
          h("button.oe-enc-name", { type: "button", "data-k": "enc-go", title: `Go to ${name(act.target)}`, onclick: () => goTo(act.target) }, name(act.target)),
          h("span.oe-wg-tools", ...parts.tools));
        return [row, ...parts.notes];
      });
      return h("div.oe-wg.oe-enc-rule", { "data-k": "enc-rule", "data-key": rule.key },
        h("div.oe-enc-when", h("span.oe-enc-l", "When"), h("div.oe-enc-srcs", ...chips), gate, more),
        h("div.oe-enc-then", ...acts.flat(),
          h("button.oe-enc-more", { type: "button", "data-k": "enc-add-act", disabled: ro(), title: "Add an action", onclick: (e) => addAction(e.currentTarget, rule) }, wiEl("plus"), "then…")));
    }
  }

  function render(host, a) {
    const x = a.hash, group = groupOf(x), rules = rulesOf(group);
    const box = h("div.oe-enc", { "data-k": "encounter" });
    box.append(h("div.oe-sec-h", "Encounter", h("span.oe-sec-n", `${group.length} objects`)),
      h("p.oe-props-lead", "Click a name to go there."));
    for (const rule of rules) box.append(ruleBox(rule, x, toTab));
    box.append(h("button.z-btn.sm", { type: "button", "data-k": "enc-add-rule", disabled: ro(), title: "Add a rule",
      onclick: (e) => addRule(e.currentTarget, x, group) }, wiEl("plus"), "When…"));
    host.append(box);
  }
  // (no Encounter tab in the piece panel any more: wiring is not shown in Properties, a design decision, 2026-11-15; the Logic panel shows the same wires, story.js.
  // `render` stays for whoever wants the rules as a list again)
  void render;
  return { groupOf, rulesOf, groups, ruleBox, name, dispose() { for (const off of offs.splice(0)) { try { off && off(); } catch (e) { /* ignore */ } } } };
}

// THE LOGIC PAGE'S RULES, KEPT (a design decision, 2026-12-02: a rule is a real thing with an identity, a place in the list and a name; it stays put).
// The game keeps one set of triggers and one join per EFFECT (an object and the thing done to it: "the Switch Gate opens"), oot/multi.py slot_needs
// [program]; the build reads only those wires. A RULE is the editor's own grouping of effects, kept in the mod as editor-only data the build never reads:
//   doc.logicRules = {"Area/Set": [{id: "r1", name?: "Gate puzzle", when: [term], join?: "any", fx: [effect]}]}
//     term:   {kind, on: [hash], needs?: "any", who?, flag?, not?}   (as a trigger change's `when`: the rule's own triggers, the ones its steps share)
//     effect: {t: <target hash>, k: <then kind>, a?: <amount>}      (a step on an object: every wire into that slot of that object)
//           | {c: <change id>}                                       (a cutscene, a Cut Studio cutscene or a sound: one trigger change each)
// An effect belongs to one rule. A step's own extra causes ("also when") are the wires of its effect that are not the rule's own triggers: the game's
// own shape (that effect's triggers = the rule's + its own), nothing invented.
// RULES ARE NEVER WORKED OUT AGAIN once kept: an edit to triggers, steps or other rules never moves, merges, splits or renames one. A map with no kept rules
// (every mod made before 2026-12-02) gets them once, by the grouping the Logic page always showed (equal triggers; a follow-on its own rule, right after the
// rule that makes its object), and they are written with the first edit to that map's logic (changes.js keeps them: _keepRules), never on open.
// Pure: no DOM (changes.js and the tests use it).
import { ENEMY_ORDERS, CHANNEL_THEN, ENEMY_WHENS } from "./wireicons.js";
import { slotOfThen } from "./changes.js";

export const NO_PIECE = new Set(["load", "talk", "flag", "check"]);
const ORDER_SET = new Set([...ENEMY_ORDERS, CHANNEL_THEN]);
// what a Then makes that a When then waits for (story.js MAKES): an enemy that appears is defeated, a chest is opened, a Trigger Box entered, a torch lit, a door
// unlocked gone through
export const MAKES = { enemy_appear: ["enemies", ...ENEMY_WHENS], chest_appear: ["chest"], box_on: ["near"], torch_light: ["torch"], door_unlock: ["door"] };

// ---- a When, as the Logic page reads it ------------------------------------------------------------------------------------------------------------
// one When as the store keeps it → {kind, on (no repeats), needs ("all" | "any", only with 2 or more), who, flag, not}
export function termOf(w) {
  const on = [...new Set((w && Array.isArray(w.on) ? w.on : []).map(String))];
  return { kind: w && w.kind, on, needs: on.length > 1 && w.needs === "any" ? "any" : "all", who: (w && w.who) || null, flag: (w && w.flag) || null, not: !!(w && w.not) };
}
export const termKey = (t) => `${t.kind}|${[...t.on].sort().join(",")}|${t.on.length > 1 ? t.needs : ""}|${t.who || ""}|${t.flag || ""}|${t.not ? "!" : ""}`;
// several Whens joined ALL / ANY: a When waiting for several objects of one kind with the rule's own join is the same as one wire per object
export function normWhen(terms, join) {
  const J0 = terms.length > 1 ? (join === "any" ? "any" : "all") : terms.length && terms[0].on.length > 1 ? terms[0].needs : "all";
  const out = [], seen = new Set();
  for (const t of terms) {
    const parts = t.on.length > 1 && (terms.length === 1 || t.needs === J0) ? t.on.map((x) => ({ ...t, on: [x], needs: "all" })) : [t];
    for (const p of parts) { const k = termKey(p); if (!seen.has(k)) { seen.add(k); out.push(p); } }
  }
  return { terms: out, join: out.length > 1 ? J0 : "all" };
}
export const whenKey = (w) => (w.terms.length > 1 ? `${w.join}:` : "") + w.terms.map(termKey).sort().join(" ; ");
// how the wires into one slot join (oot/multi.py slot_needs [program])
export function slotJoin(then, wires) {
  for (const c of wires) if (c.then && c.then.needs) return c.then.needs;
  return slotOfThen(then) === "off" && wires.length && wires.every((c) => c.when.kind === "enemies") ? "all" : "any";
}

// ---- effects ------------------------------------------------------------------------------------------------------------------------------------------
export const fxKey = (f) => (f && f.c !== undefined ? `c:${f.c}` : `s:${f.t}|${f.k}|${f.a || ""}`);
// an effect as kept (checked: anything else is not one)
const fxOk = (f) => !!f && typeof f === "object" && (typeof f.c === "string" || (typeof f.t === "string" && typeof f.k === "string" && (f.a === undefined || Number.isInteger(f.a))));
// the effects of a map's trigger changes ([{id, when, then}] in the order kept): Map(key → {ref, key, at, when: {terms, join}, wires, then, target})
export function effectsOf(trigs) {
  const out = new Map();
  (trigs || []).forEach((c, i) => {
    if (!c || !c.when || !c.then) return;
    if (c.then.kind === "cutscene") {
      const ref = { c: String(c.id) }, terms = [termOf(c.when), ...(Array.isArray(c.then.also) ? c.then.also : []).map(termOf)];
      out.set(fxKey(ref), { ref, key: fxKey(ref), at: i, when: normWhen(terms, c.then.join === "any" ? "any" : "all"), wires: [c], then: "cutscene", target: null });
      return;
    }
    if (!c.then.target) return;
    const amt = ORDER_SET.has(c.then.kind) && c.then.amount ? c.then.amount : null;
    const ref = { t: String(c.then.target), k: c.then.kind, ...(amt ? { a: amt } : {}) }, k = fxKey(ref);
    let e = out.get(k);
    if (!e) out.set(k, (e = { ref, key: k, at: i, when: null, wires: [], then: c.then.kind, target: String(c.then.target) }));
    e.wires.push(c);
  });
  for (const e of out.values()) if (!e.when) e.when = normWhen(e.wires.map((w) => termOf(w.when)), slotJoin(e.then, e.wires));
  return out;
}
// a rule's own When as kept → {terms, join}
export const ruleWhen = (r) => normWhen((Array.isArray(r.when) ? r.when : []).filter((t) => t && typeof t.kind === "string").map(termOf), r.join === "any" ? "any" : "all");
// a When as kept in a rule: [{kind, on, needs?, who?, flag?, not?}] (the store's own shape of a When)
export const keptTerms = (when) => when.terms.map((t) => ({ kind: t.kind, on: t.on.slice(), ...(t.on.length > 1 && t.needs === "any" ? { needs: "any" } : {}), ...(t.who ? { who: t.who } : {}), ...(t.flag ? { flag: t.flag } : {}), ...(t.not ? { not: true } : {}) }));

// ---- the first rules of a map (a mod from before: the grouping the page always showed) ----------------------------------------------------------------
// effects with equal triggers are one rule; a rule whose trigger's object a step of an earlier rule makes (MAKES) is a follow-on, placed right after that
// rule (its follow-ons in the order made); names from the map's old names: nameOf(when) → the name kept for that When (changes.js storyNames), or null
export function firstRules(trigs, nameOf = null) {
  const effs = [...effectsOf(trigs).values()].sort((a, b) => a.at - b.at);
  const groups = new Map();
  for (const e of effs) {
    const k = whenKey(e.when);
    let g = groups.get(k);
    if (!g) groups.set(k, (g = { key: k, when: e.when, at: e.at, fx: [], makes: [] }));
    g.fx.push(e.ref);
    if (MAKES[e.then]) g.makes.push({ x: e.target, kinds: MAKES[e.then], weak: e.then === "door_unlock" });
  }
  const list = [...groups.values()].sort((a, b) => a.at - b.at);
  // (a follow-on: under the earliest rule that makes one of its trigger objects, the strong makers first, a door's unlock last; never in a ring)
  const parent = new Map(), under = (g, goal) => { for (let s = g, n = 0; s && n < 10000; s = parent.get(s), n++) if (s === goal) return true; return false; };
  for (const weak of [false, true]) for (const g of list) {
    if (parent.has(g)) continue;
    let best = null;
    for (const t of g.when.terms) for (const x of t.on) for (const m of list) {
      if (m === g || under(m, g)) continue;
      if (!m.makes.some((mk) => mk.x === x && mk.weak === weak && mk.kinds.includes(t.kind))) continue;
      if (!best || m.at < best.at) best = m;
    }
    if (best) parent.set(g, best);
  }
  const kids = new Map();
  for (const g of list) { const p = parent.get(g); if (p) { if (!kids.has(p)) kids.set(p, []); kids.get(p).push(g); } }
  const order = [], seen = new Set();
  const walk = (g) => { if (seen.has(g)) return; seen.add(g); order.push(g); for (const k of kids.get(g) || []) walk(k); };
  for (const g of list) if (!parent.has(g)) walk(g);
  for (const g of list) walk(g);      // (a ring the guard missed: never lost)
  return order.map((g, i) => {
    let nm = null;
    try { nm = nameOf ? nameOf(g.when) : null; } catch (e) { nm = null; }
    nm = typeof nm === "string" && nm.trim() ? nm.replace(/\s+/g, " ").trim().slice(0, 80) : null;
    return { id: `r${i + 1}`, ...(nm ? { name: nm } : {}), when: keptTerms(g.when), ...(g.when.join === "any" && g.when.terms.length > 1 ? { join: "any" } : {}), fx: g.fx };
  });
}

// ---- the kept rules brought up to date with the wires (an edit made): nothing moves, merges, splits or is renamed ------------------------------------------
// - an effect kept in a rule that still exists stays there; one that is gone is let go (an effect deleted elsewhere: dropped, silently);
// - an effect new to the map goes to `aim` (the rule the Logic page is editing: {id, name?, when?, join?, after?}); else to the rule that held an effect of the
//   same object that is gone now (its Then or its amount changed elsewhere); else to the first rule whose own When is the effect's; else a rule of its own at the end;
// - a rule with no effect and no When of its own is let go (a rule whose steps were all taken off keeps its When: "Nothing happens yet").
// Rules kept by a newer editor in a shape this one doesn't know are kept as they are (an effect it can't read is kept, never dropped).
export function keepRules(kept, trigs, aim = null) {
  const effs = effectsOf(trigs), ids = new Set();
  const rules = [];
  for (const r of Array.isArray(kept) ? kept : []) {
    if (!r || typeof r !== "object" || typeof r.id !== "string" || !r.id || ids.has(r.id)) continue;
    ids.add(r.id);
    rules.push({ ...r, when: Array.isArray(r.when) ? r.when.filter((t) => t && typeof t === "object" && typeof t.kind === "string") : [], fx: Array.isArray(r.fx) ? r.fx : [] });
  }
  const holder = new Map(), lostOf = new Map();
  for (const r of rules) {
    const fx = [];
    for (const f of r.fx) {
      if (!fxOk(f)) { fx.push(f); continue; }      // (a newer editor's: kept as it is)
      const k = fxKey(f);
      if (effs.has(k) && !holder.has(k)) { holder.set(k, r); fx.push(f); }
      else if (!effs.has(k) && f.t !== undefined && !lostOf.has(f.t)) lostOf.set(f.t, r);
    }
    r.fx = fx;
  }
  let target = null;
  if (aim && typeof aim.id === "string" && aim.id) {
    target = rules.find((r) => r.id === aim.id) || null;
    if (!target) {
      target = { id: aim.id, ...(aim.name ? { name: String(aim.name).slice(0, 80) } : {}), when: Array.isArray(aim.when) ? aim.when : [], ...(aim.join === "any" ? { join: "any" } : {}), fx: [], fresh: true };
      // (a follow-on goes right after the rule it follows, and after that rule's follow-ons already there: aim.after; else at the end)
      const at = aim.after ? rules.findIndex((r) => r.id === aim.after) : -1;
      if (at < 0) rules.push(target);
      else {
        const made = new Set(rules[at].fx.filter((f) => f && f.t !== undefined && MAKES[f.k]).map((f) => f.t));
        let i = at + 1;
        while (i < rules.length && rules[i].when.some((t) => Array.isArray(t.on) && t.on.some((x) => made.has(String(x))))) i++;
        rules.splice(i, 0, target);
      }
    }
  }
  const byWhen = () => { const m = new Map(); for (const r of rules) { const k = whenKey(ruleWhen(r)); if (!m.has(k)) m.set(k, r); } return m; };
  let wm = null, n = Math.max(0, ...rules.map((r) => (/^r(\d+)$/.test(r.id) ? +r.id.slice(1) : 0)));
  for (const e of [...effs.values()].sort((a, b) => a.at - b.at)) {
    if (holder.has(e.key)) continue;
    let r = target || (e.target !== null && lostOf.get(e.target)) || null;
    if (!r) { wm = wm || byWhen(); r = wm.get(whenKey(e.when)) || null; }
    if (!r) {
      r = { id: `r${++n}`, when: keptTerms(e.when), ...(e.when.join === "any" && e.when.terms.length > 1 ? { join: "any" } : {}), fx: [] };
      rules.push(r);
      if (wm) wm.set(whenKey(e.when), r);
    }
    holder.set(e.key, r);
    r.fx.push(e.ref);
  }
  return rules.filter((r) => r.fx.length || r.when.length).map(({ fresh, ...r }) => r);
}
// a new rule's id: the next free "rN"
export const nextRuleId = (rules) => `r${1 + Math.max(0, ...(rules || []).map((r) => (r && /^r(\d+)$/.test(r.id) ? +r.id.slice(1) : 0)))}`;
// the rules of a map: the kept ones brought up to date, or (none kept yet) the first ones worked out from the wires
export function rulesOf(kept, trigs, nameOf = null) {
  return Array.isArray(kept) ? keepRules(kept, trigs) : firstRules(trigs, nameOf);
}
// the same, compared: two kept lists that say the same (the order of their keys aside)
export const sameRules = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// THE LOGIC PANEL: the area's logic read as short stories (a design decision, 2026-11-25: no nodes, but still modular, easy and very flexible, setting off
// sequences with triggers at any time; easy to read and powerful, and easy to move between it and the rest of the editor). It takes the Logic graph's place (graph.js, the node canvas over the 3D view): a
// panel docked on the left (Pop out floats it), so the 3D view stays beside it.
// LINK'S STATE and THINGS DONE AT ONCE (a design decision, 2026-11-25): a When can be about Link or the world (his hearts,
// rupees, tokens, ammo, age, day or night, the Iron Boots: checks.js, oot/checks.py), and a row can give or take rupees, heal, fill magic, save, set a flag, set
// the time, shake the screen, rumble the pad or change the weather (cutsteps.js ACT_KEYS, oot/cutscene.py): steps of a cutscene that take no time.
//
//   When [Fire Temple Door 2] is gone through                              ⋯
//     at once   Cutscene: the camera goes to [Camera], 3 s there, holds 1.5 s
//     3 s  cam  [Fire Temple Door 2] locks                                  (its shot shows it: it waits for the camera)
//     4 s       [Stalfos 1] [Stalfos 2] appear
//     15 s      [Dead Hand] appears
//        When [Dead Hand] is defeated                                       (it sits under the row that made the Dead Hand appear)
//          5 s     [Chest] appears
//             When [Chest] is opened
//               at once  [Fire Temple Door 2] unlocks
//     + Then…
//
// A STORY is one When and all it sets off. In the store (changes.js) a wire is a trigger change {when: {kind, on, needs?, who?, flag?, not?}, then: {kind,
// target, wait?, …}}; the wires into one slot of one object (its target and Then) are joined ALL / ANY (then.needs; else multi.slot_needs: an Off slot fed only
// by beaten enemies is ALL, else ANY [program]) and so are ONE When: "When A or B is defeated". Every slot whose When is the same is a row of the same story,
// and so is a cutscene whose When (with its more Triggers, then.also, joined by then.join) is the same. Two wires A, B joined ANY and one wire waiting for
// [A, B] with needs ANY are the same When (normWhen), so they are one story.
// SINCE 2026-12-02 (a design decision: a rule is a real thing, and it stays put) the stories the page shows are the RULES kept in the mod (logicrules.js,
// buildRules): a rule's own When is the triggers its steps share; a step may carry causes of its own ("also when"); grouping by equal Whens (above) only makes
// the first rules of a map kept before that day, once, and nothing regroups after.
// A ROW is what happens and when: its time is the slot's then.wait; a row whose object a cutscene's shot looks at or acts on waits for that shot (oot/signals.py
// 1b: the shot's arrival plus its own wait, for a wire whose When is one of the cutscene's, oot/signals.py when_id [program]); rows that do the same thing at the
// same time with the same options are one row with several objects.
// FOLLOW-ONS: a rule whose trigger waits for what another rule's step makes (an enemy that appears, then is defeated; a chest that appears, then is opened; a
// Trigger Box that appears, then is entered; a torch lit, then lit; a door unlocked, then gone through, which counts last) is a rule of its own, linked from that
// step and listed under that rule, never drawn inside its timeline (buildStories, kept for the tests of the old grouping, still nests them).
// A DRAFT is a When with nothing after it yet: kept in this browser per area (zm.story.<mod>.<area>) until its first Then makes it a story.
//
// EDITS are the store's own calls, the ones the graph made, so a mod reads, builds and plays as before: a Then is B.wireCheck / B.wire (triggers.js; with the
// When's kind, so an enemy's "hit" is kept as hit) per source, or changes.wireInto for a When with no object (Link enters the area, a talk, a flag), then
// changes.slotNeeds for the join; a time is changes.slotWait; tags are slotStays / slotLatch / slotCamera / slotScene; a cutscene is changes.cutscene; taking a
// source or a row away is changes.unwire / unwireLoad. Every edit is one undo step (changes.gesture).
// THE 3D VIEW: an object is a chip in its kind's colour. Hover outlines it in the view; on the Logic page a click opens its sheet (everything it does), in the
// window it selects it and flies there; Pick in 3D takes the next object clicked (Ctrl+click: several). Picking an object in the view shows the rules that use it.
//   installStory(editor, changes, {backend, wireCard?, outlines?}) → {open, close, toggle, isOpen, popped, popOut(on), focusPiece(hash), model(), el, ownsKeys,
//     pickIn3D(say, accept, done), dispose}   (mounted as changes.graph, tools.js: the name the other panels already call)
import { h } from "./dom.js";
import { makeWindow } from "../win.js";
import { wiEl, fxOf, didOf, WHEN_KINDS, K, ENEMY_WHENS, ENEMY_ORDERS, ORDER_NUM as FOE_NUM, FOE_DETAIL, CHANNEL_THEN, CHANNEL, channelSay } from "./wireicons.js";
import { PCT, AMOUNT, BY, REACTS, ORDERS as FOE_ORDERS, pctOf, pctFlag, foeDid, orderSay as foeOrderSay, plural } from "./foewords.js";
import { SOUNDS, MUSIC, LIMITS, MAX_STEPS, MAX_ACTS, isAct, actSay, RUPEES, HEAL, SHAKES, RUMBLES, LONG_RUMBLES, RUMBLE_LEN, WEATHERS } from "./cutsteps.js";
import { parseCheck, checkSay, withCount, checkMenu, COUNTS } from "./checks.js";
import { TAB_ICONS, tabIcon } from "../tabs.js";
import { openMenu, closeMenu, menuItem, menuHead } from "../ui.js";
import { slotOfThen, WAIT, CAMERA_LEAD } from "./changes.js";
import { pieceName, shownName } from "./labels.js";
import { AGE, ageMark } from "./age.js";
import { helpMark } from "../tips.js";
import { termOf, termKey, normWhen, whenKey, slotJoin, effectsOf, fxKey, firstRules, ruleWhen, keptTerms, MAKES as RULE_MAKES } from "./logicrules.js";

// ---- the model: pure, no DOM (tests call it) ------------------------------------------------------------------------------------------------------
export const NO_PIECE = new Set(["load", "talk", "flag", "check"]);
// what a Then makes that a When then waits for: an enemy that appears is defeated (or hit, hurt …), a chest is opened, a Trigger Box is entered, a torch is lit,
// a door unlocked is gone through. A door counts last: it may be gone through before (it starts unlocked, or another wire unlocks it)
export const MAKES = RULE_MAKES;
const WEAK = new Set(["door_unlock"]);
// what can wait (then.wait, oot/trigger.py WAIT) and what a shot can time (a cutscene's acts, oot/cutscene.py): the graph's Wait and Focus nodes' lists
export const WAIT_OK = new Set(["gate_open", "enemy_appear", "firewall_on", "firewall_off", "seal_on", "seal_off", "rupeegate_on", "ladder_fall", "ladder_up", "log_fall", "torch_light", "torch_out", "box_off", "rupeegate_off", "platform_stop", "chest_disappear",
  "chest_appear", "platform_start", "door_unlock", "door_lock", "box_on", "enemy_disappear", "gate_close", "teleport", ...ENEMY_ORDERS, CHANNEL_THEN]);
export const FOCUS_OK = new Set(["gate_open", "enemy_appear", "firewall_on", "firewall_off", "seal_on", "seal_off", "rupeegate_on", "door_lock", "door_unlock", "ladder_fall", "ladder_up", "log_fall", "torch_light", "torch_out", "platform_stop",
  "chest_appear", "platform_start", "box_on", "enemy_disappear", "gate_close"]);
export const MAX_ALSO = 7;      // (a cutscene's more Triggers: oot/trigger.py MAX_ALSO)
// AN ENEMY IS TOLD (oot/enemywhen.py ORDERS, since 2026-11-25): each order of one enemy is a slot of its own, and one of an amount (hurt 3, heal 5) is a row of its own,
// so its slot is the enemy, the order and the amount; ENEMY WHENS with a detail (low health's percent, the attack, the reaction) keep it in the When's flag
const ORDER_SET = new Set([...ENEMY_ORDERS, CHANNEL_THEN]), REPORT = new Set(ENEMY_WHENS), FOE_SET = new Set(ENEMY_ORDERS);
// A DOOR'S TP CHANNEL (wireicons.js CHANNEL_THEN; oot/tpdoor.py): a numbered Then as an order with an amount is, so its row is the door, the Then and the channel;
// its number from CHANNEL, its words "leads to TP Channel 7"
const ORDER_NUM = new Set([...FOE_NUM, CHANNEL_THEN]);
const ORDERS = { ...FOE_ORDERS, [CHANNEL_THEN]: { say: "leads to TP Channel {n}", bare: "changes its TP Channel", menu: "Change its TP Channel…", n: true } };
const orderSay = (kind, amount = null, many = false) => (kind === CHANNEL_THEN ? channelSay(amount, many) : foeOrderSay(kind, amount, many));
const AMT = (then) => (then === CHANNEL_THEN ? CHANNEL : AMOUNT);      // (the number's range: a channel, else an enemy's amount)

// one When as the store keeps it → {kind, on (scene hashes, no repeats), needs ("all" | "any", only with 2 or more), who, flag, not}; several joined ALL / ANY (normWhen,
// whenKey); how the wires into one slot join (slotJoin, oot/multi.py slot_needs [program]): logicrules.js, the rules' own module (the store keeps the rules with them)
export { termOf, termKey, normWhen, whenKey, slotJoin };
// (what tells two wires' Whens apart for a cutscene's shots: oot/signals.py when_id, no needs)
export const leadKey = (t) => `${t.kind}|${[...t.on].sort().join(",")}|${t.who || ""}|${t.flag || ""}|${t.not ? "!" : ""}`;
// a cutscene's shots: when each arrives, seconds from its start (oot/cutscene.py timeline), and the objects each leads (its look and acts: leads)
export function shotTimes(steps) {
  let t = 0;
  const arr = [];
  for (let i = 0; i < steps.length; i++) {
    const st = steps[i];
    if ("look" in st) { t += st.move || 0; arr.push([i, t]); t += st.hold || 0; }
    else if ("wait" in st) t += st.wait || 0;
  }
  return { arr, end: t };
}
export function leadsOf(steps) {
  const m = new Map();
  for (const [i, t] of shotTimes(steps).arr) for (const x of [steps[i].look, ...(steps[i].acts || [])]) if (!m.has(String(x))) m.set(String(x), { at: Math.round(t * 100) / 100, shot: i });
  return m;
}
// (a cutscene of quick steps only, no camera: sounds, music, things done at once and waits. Its row says what it does, a "sound" row)
export const isQuick = (x) => "sound" in x || "music" in x || isAct(x);
const isSoundOnly = (steps) => steps.length > 0 && steps.every((x) => isQuick(x) || "wait" in x) && steps.some(isQuick);
// (each thing done at once: its icon, wireicons.js)
export const ACT_ICON = { rupees: "rupee", heal: "heal", magic: "magic", save: "save", flag: "flag", time: "clock", shake: "shake", rumble: "rumble", weather: "weather" };
export const actIcon = (x) => ACT_ICON[Object.keys(ACT_ICON).find((k) => k in x)] || "plus";
const leadWait = (steps) => { let t = 0; for (const st of steps) { if (!("wait" in st)) break; t += st.wait; } return Math.round(t * 100) / 100; };

// the stories of an area from its trigger changes ([{id, when, then}] in the order kept) and its drafts ([{when}]):
//   {list (every story, in the order made), roots (the ones at the top: drafts first), byKey}
//   a story: {key, when: {terms, join}, at, draft, rows, parent: {story, row} | null}
//   a row: {type: "slot" | "cut" | "sound" | "studio", t (seconds from the When), kids (stories under it), items}; a slot row: {then, targets, wait, lead, opts …}
// (the old grouping, worked out on every paint: kept for the tests of what a mod from before reads as. The page reads buildRules)
export function buildStories(trigs, drafts = []) {
  const byKey = new Map();
  const storyFor = (when, at) => {
    const key = whenKey(when);
    let s = byKey.get(key);
    if (!s) byKey.set(key, (s = { key, when, at, draft: false, items: [], rows: [], parent: null }));
    else if (at < s.at) s.at = at;
    return s;
  };
  for (const it of itemsOf(trigs)) storyFor(it.when, it.at).items.push(it);
  drafts.forEach((d, i) => {
    if (!d || !d.when || !Array.isArray(d.when.terms) || !d.when.terms.length) return;
    const st = storyFor(normWhen(d.when.terms.map((t) => ({ ...termOf(t), needs: t.needs === "any" ? "any" : "all" })), d.when.join), Infinity);
    if (!st.items.length) { st.draft = true; st.dn = i; }
  });
  for (const st of byKey.values()) st.rows = rowsOf(st.items);
  const byAt = (a, b) => (a.draft || b.draft ? (b.draft - a.draft) || a.dn - b.dn : a.at - b.at || (a.key < b.key ? -1 : 1));      // (drafts: in the order kept)
  const list = [...byKey.values()].sort(byAt);
  // under the row that makes its object: the strong makers first, then a door's unlock; never in a ring
  const makers = new Map();
  for (const st of list) st.rows.forEach((r, ri) => {
    const ks = r.type === "slot" ? MAKES[r.then] : null;
    if (!ks) return;
    for (const x of r.targets) { let m = makers.get(x); if (!m) makers.set(x, (m = [])); m.push({ st, ri, kinds: ks, weak: WEAK.has(r.then) }); }
  });
  const under = (st, goal) => { for (let s = st, n = 0; s && n < 10000; s = s.parent && s.parent.story, n++) if (s === goal) return true; return false; };
  for (const weak of [false, true]) for (const st of list) {
    if (st.parent) continue;
    let best = null;
    for (const t of st.when.terms) for (const x of t.on) for (const m of makers.get(x) || []) {
      if (m.weak !== weak || m.st === st || !m.kinds.includes(t.kind) || under(m.st, st)) continue;
      if (!best || m.st.at < best.st.at || (m.st === best.st && m.ri < best.ri)) best = m;
    }
    if (best) { st.parent = { story: best.st, row: best.ri }; best.st.rows[best.ri].kids.push(st); }
  }
  for (const st of list) for (const r of st.rows) r.kids.sort((a, b) => a.at - b.at);
  const roots = list.filter((s) => !s.parent).sort(byAt);
  return { list, roots, byKey };
}

// THE RULES (a design decision, 2026-12-02: a rule is a real thing, kept in the mod, logicrules.js; follow-ons are rules of their own, linked, never nested in a
// timeline): the stories of a map from its trigger changes, its rules as kept (changes.logicRules: [{id, name?, when, join?, fx}], null: the first ones worked out
// from the wires, as a mod from before reads) and this browser's drafts ([{when}]): {list (drafts first, then every rule in its kept order), roots (the same: nothing
// is hidden under another), byKey}
//   a story: {key (the rule's id; a draft's: its When's key), id, name, when (the rule's own triggers, the ones its steps share), at, draft, kept, rows, parent: null,
//     follows: {story, row} | null (the earlier rule whose step makes the object its trigger waits for: the list hangs it under that one), from: [{story, row}]}
//   a row: as buildStories', and its steps' own causes: extra (triggers of its effect beyond the rule's: "also when" with join "any", "only if also" with "all"),
//     missing (the rule's triggers its effect lacks: a problem at the spot), join (the effect's own), leads (the rules that start from what it makes)
export function buildRules(trigs, drafts = [], rules = null) {
  const R = Array.isArray(rules) ? rules : firstRules(trigs);
  const items = new Map();
  for (const it of itemsOf(trigs)) items.set(it.fx, it);
  const list = [], byKey = new Map(), wkOf = new Map();
  R.forEach((r, i) => {
    if (!r || typeof r.id !== "string" || byKey.has(r.id)) return;
    const own = ruleWhen(r), ownKeys = new Set(own.terms.map(termKey));
    const mine = [];
    for (const f of Array.isArray(r.fx) ? r.fx : []) {
      if (!f || (typeof f.c !== "string" && typeof f.t !== "string")) continue;
      const it = items.get(fxKey(f));
      if (!it) continue;
      items.delete(fxKey(f));      // (an effect in one rule only: the first that keeps it)
      const effKeys = new Set(it.when.terms.map(termKey));
      mine.push({ ...it, extra: it.when.terms.filter((t) => !ownKeys.has(termKey(t))), missing: own.terms.filter((t) => !effKeys.has(termKey(t))), join: it.when.join });
    }
    const st = { key: r.id, id: r.id, name: typeof r.name === "string" && r.name ? r.name : null, when: own, at: i, draft: !mine.length, kept: true, items: mine, rows: [], parent: null, follows: null, from: [] };
    st.rows = rowsOf(mine);
    byKey.set(st.key, st);
    list.push(st);
    if (!wkOf.has(whenKey(own))) wkOf.set(whenKey(own), st);
  });
  // (an effect no rule keeps: a rule of its own, as the store will keep it on its next edit; logicrules.js keepRules does the same)
  for (const it of items.values()) {
    const k = whenKey(it.when), st0 = wkOf.get(k);
    const x = { ...it, extra: [], missing: [], join: it.when.join };
    if (st0) { st0.items.push(x); st0.rows = rowsOf(st0.items); st0.draft = false; continue; }
    const id = `r${1 + Math.max(0, ...list.map((s) => (/^r(\d+)$/.test(s.id) ? +s.id.slice(1) : 0)))}`;
    const st = { key: id, id, name: null, when: it.when, at: list.length, draft: false, kept: true, items: [x], rows: rowsOf([x]), parent: null, follows: null, from: [] };
    byKey.set(id, st); list.push(st); wkOf.set(k, st);
  }
  // this browser's drafts: a When with nothing yet. One whose When is a rule's own is that rule
  const ds = [];
  drafts.forEach((d, i) => {
    if (!d || !d.when || !Array.isArray(d.when.terms) || !d.when.terms.length) return;
    const when = normWhen(d.when.terms.map((t) => ({ ...termOf(t), needs: t.needs === "any" ? "any" : "all" })), d.when.join), key = whenKey(when);
    if (wkOf.has(key) || byKey.has(key)) return;
    const st = { key, id: null, name: null, when, at: -1, draft: true, kept: false, dn: i, after: d.after || null, items: [], rows: [], parent: null, follows: null, from: [] };
    byKey.set(key, st); ds.push(st);
  });
  // follow-ons: a rule whose trigger waits for what a step of another rule makes is linked to it (row.leads, st.from); the earlier such rule is the one the list
  // hangs it under (st.follows: the strong makers first, a door's unlock last)
  const makers = new Map();
  for (const st of list) st.rows.forEach((r, ri) => {
    r.leads = [];
    const ks = r.type === "slot" ? MAKES[r.then] : null;
    if (!ks) return;
    for (const x of r.targets) { let m = makers.get(x); if (!m) makers.set(x, (m = [])); m.push({ st, ri, kinds: ks, weak: WEAK.has(r.then) }); }
  });
  const all = [...ds, ...list];
  for (const st of all) {
    const seen = new Set();
    let best = null;
    for (const t of st.when.terms) for (const x of t.on) for (const m of makers.get(x) || []) {
      if (m.st === st || !m.kinds.includes(t.kind) || seen.has(`${m.st.key}|${m.ri}`)) continue;
      seen.add(`${m.st.key}|${m.ri}`);
      st.from.push({ story: m.st, row: m.ri });
      m.st.rows[m.ri].leads.push(st);
      if (st.at >= 0 && m.st.at < st.at && (!best || m.weak < best.weak || (m.weak === best.weak && (m.st.at < best.st.at || (m.st === best.st && m.ri < best.ri))))) best = m;
    }
    if (best) st.follows = { story: best.st, row: best.ri };
    else if (st.after && byKey.has(st.after)) st.follows = { story: byKey.get(st.after), row: -1 };      // (a draft made from a step: under the rule it follows)
  }
  return { list: all, roots: all, byKey };
}

// ALSO WHEN's one refusal (decision 2): an effect has one join in the game (oot/multi.py slot_needs [program]), so with two or more triggers of its own a rule's
// join is every step's. A step of a rule that waits for all of them can't also start on one more thing alone ("also when", any), and a step of a rule that starts on
// any one can't wait for one more as well ("only if also", all): said in plain words with the nearest thing that works; null when it can be done
export function alsoWhyOf(when, mode) {
  if (when.terms.length > 1 && when.join !== mode) {
    return when.join === "all" ? "This rule waits for all of its triggers, so one step can't also start on something alone. Use “Only if also”, or give the step a rule of its own."
      : "This rule starts on any one of its triggers, so one step can't wait for one more as well. Use “Also when”, or give the step a rule of its own.";
  }
  return null;
}
// every effect of a map as one item each, with its own When: a slot (an object and the thing done to it, its wires joined), a cutscene, a sound, a Cut Studio cutscene
function itemsOf(trigs) {
  const out = [];
  const slots = new Map(), cuts = [];
  trigs.forEach((c, i) => {
    if (!c || !c.when || !c.then) return;
    if (c.then.kind === "cutscene") { cuts.push({ c, at: i }); return; }
    if (!c.then.target) return;
    const amt = ORDER_SET.has(c.then.kind) && c.then.amount ? c.then.amount : null;
    const k = `${c.then.target}\u0001${c.then.kind}${amt ? `\u0001${amt}` : ""}`;
    let s = slots.get(k);
    if (!s) slots.set(k, (s = { target: String(c.then.target), then: c.then.kind, amount: amt, wires: [], at: i }));
    s.wires.push(c);
  });
  const leads = [];      // [{keys (leadKey of its Whens), leads: Map(object → {at, shot}), id}]
  for (const { c, at } of cuts) {
    const t0 = termOf(c.when), also = (Array.isArray(c.then.also) ? c.then.also : []).map(termOf);
    const when = normWhen([t0, ...also], c.then.join === "any" ? "any" : "all"), fx = fxKey({ c: String(c.id) });
    const steps = Array.isArray(c.then.steps) ? c.then.steps : [];
    if (c.then.studio) { out.push({ type: "studio", id: c.id, at, repeat: !!c.then.repeat, load: c.when.kind === "load", when, fx, ref: { c: String(c.id) } }); continue; }
    const sound = isSoundOnly(steps);
    out.push({ type: sound ? "sound" : "cut", id: c.id, at, steps, repeat: !!c.then.repeat, load: c.when.kind === "load", when, fx, ref: { c: String(c.id) } });
    if (!sound) leads.push({ keys: new Set([t0, ...also].map(leadKey)), leads: leadsOf(steps), id: c.id });
  }
  for (const s of slots.values()) {
    const when = normWhen(s.wires.map((w) => termOf(w.when)), slotJoin(s.then, s.wires)), f = s.wires[0].then;
    let lead = null;
    if (FOCUS_OK.has(s.then)) for (const L of leads) {
      const x = L.leads.get(s.target);
      if (x && s.wires.some((w) => L.keys.has(leadKey(termOf(w.when)))) && (!lead || x.at < lead.at)) lead = { at: x.at, shot: x.shot, cut: L.id };
    }
    const ref = { t: s.target, k: s.then, ...(s.amount ? { a: s.amount } : {}) };
    out.push({ type: "slot", target: s.target, then: s.then, at: s.at, n: s.wires.length, wait: f.wait || 0, remember: f.remember || null,
      stays: f.stays || (f.latch === "resets" ? "resets" : null), camera: !!f.camera, cameraLead: f.camera_lead === undefined ? null : f.camera_lead,
      scene: f.scene !== false, how: f.how || null, lead, amount: s.amount, when, fx: fxKey(ref), ref });
  }
  return out.sort((a, b) => a.at - b.at);
}
// a story's items as rows on its timeline: what does the same thing at the same time with the same options (and the same own causes) is one row of several objects
const ROW_ORDER = { cut: 0, sound: 1, studio: 2, slot: 3 };
const causeKey = (it) => (it.extra || it.missing ? `${(it.extra || []).map(termKey).sort().join(";")}/${(it.missing || []).map(termKey).sort().join(";")}/${(it.extra || []).length ? it.join : ""}` : "");
function rowsOf(items) {
  const rows = [], merge = new Map();
  for (const it of items) {
    const t = it.type === "slot" ? Math.round(((it.lead ? it.lead.at : 0) + it.wait) * 100) / 100 : it.type === "sound" ? leadWait(it.steps) : 0;
    const cause = { extra: it.extra || [], missing: it.missing || [], join: it.join || "all" };
    if (it.type !== "slot") { rows.push({ type: it.type, t, at: it.at, items: [it], kids: [], leads: [], id: it.id, steps: it.steps || null, repeat: it.repeat, load: it.load, ...cause }); continue; }
    const sig = [t, it.then, it.wait, it.lead ? `${it.lead.cut}:${it.lead.at}` : "", it.remember, it.stays, it.camera, it.cameraLead, it.scene, it.how, it.amount, causeKey(it)].join("|");
    const r = merge.get(sig);
    if (r) { r.targets.push(it.target); r.items.push(it); continue; }
    const row = { type: "slot", t, at: it.at, then: it.then, wait: it.wait, lead: it.lead, remember: it.remember, stays: it.stays, camera: it.camera,
      cameraLead: it.cameraLead, scene: it.scene, how: it.how, amount: it.amount, targets: [it.target], items: [it], kids: [], leads: [], ...cause };
    merge.set(sig, row);
    rows.push(row);
  }
  rows.sort((a, b) => a.t - b.t || ROW_ORDER[a.type] - ROW_ORDER[b.type] || a.at - b.at);
  return rows;
}
// every object a story names: its Whens', its rows', its shots'
export function objectsOf(st) {
  const out = new Set();
  for (const t of st.when.terms) for (const x of t.on) out.add(x);
  for (const r of st.rows) {
    for (const t of r.extra || []) for (const x of t.on) out.add(x);      // (a step's own extra causes)
    if (r.targets) for (const x of r.targets) out.add(x);
    if (r.steps) for (const s of r.steps) if ("look" in s) { out.add(String(s.look)); for (const x of s.acts || []) out.add(String(x)); }
  }
  return out;
}

// ---- words --------------------------------------------------------------------------------------------------------------------------------------
// a Then as a story says it: [one object, several]
const SAY = { chest_appear: ["appears", "appear"], enemy_appear: ["appears", "appear"], gate_open: ["opens", "open"], platform_start: ["starts moving", "start moving"],
  door_unlock: ["unlocks", "unlock"], firewall_on: ["turns on", "turn on"], firewall_off: ["turns off", "turn off"], gate_close: ["closes", "close"], door_lock: ["locks", "lock"],
  // (a design decision, 2026-12-02: a verb a player would say, one word for one act: an enemy "vanishes" (was "goes", read as "starts going"), Seal Bars "rise", a
  // Trigger Box and a Silver Rupee Gate "disappear" as a chest does)
  enemy_disappear: ["vanishes", "vanish"], seal_on: ["rise", "rise"], seal_off: ["open", "open"], box_on: ["appears", "appear"], rupeegate_on: ["appears", "appear"],
  ladder_fall: ["falls", "fall"], ladder_up: ["goes back up", "go back up"], log_fall: ["falls and breaks", "fall and break"], torch_light: ["lights", "light"], torch_out: ["goes out", "go out"], box_off: ["disappears", "disappear"],
  rupeegate_off: ["disappears", "disappear"], platform_stop: ["stops", "stop"], chest_disappear: ["disappears", "disappear"], teleport: ["", ""],
  ...Object.fromEntries([...ENEMY_ORDERS, CHANNEL_THEN].map((k) => [k, [orderSay(k), orderSay(k, null, true)]])) };
const HOW = { drop: ["drops in", "drop in"], magic: ["appears by magic", "appear by magic"] };
const sayOf = (then, n, how = null) => ((then === "chest_appear" && HOW[how]) || SAY[then] || ["changes", "change"])[n > 1 ? 1 : 0];
const cap = (s) => String(s).replace(/^./, (c) => c.toUpperCase());
// what an object did, for a When: "defeated", "pressed", "hit" (wireicons.js DID); a door: gone through (oot/trigger.py DOOR: Link going through it)
const didWord = (kind, type) => (kind === "door" ? "gone through" : didOf(kind, type));
// a When kind as a menu says it, for one object
// (an enemy's: what it does, foewords.js; one with a detail says it is asked next)
const FOE_ASK = { foe_low: "falls low on health…", foe_by: "is hit by an attack…", foe_react: "reacts (frozen, knocked down…)" };
const kindLabel = (kind, type) => (kind === "near" ? "Link enters it" : kind === "door" ? "Link goes through it" : REPORT.has(kind) ? `It ${FOE_ASK[kind] || foeDid(kind)}` : `It is ${didWord(kind, type)}`);
// a kind as a menu item: "Is hit", "Notices Link"
const kindItem = (kind, type) => kindLabel(kind, type).replace(/^It is /, "Is ").replace(/^It (?!is )/, "").replace(/^./, (c) => c.toUpperCase());
export const fmtT = (t) => (!t ? "at once" : `${Math.round(t * 10) / 10} s`);
// a row's place on the story's timeline: "at once", "after 3 s" (a design decision, 2026-11-25: a delay reads as a step on a timeline, not a bare number)
export const fmtAfter = (t) => (!t ? "at once" : `after ${fmtT(t)}`);
// the same on the card's left rail, short enough to read at a glance: "At once", "+2 s", "+0.5 s" (a design decision, 2026-12-02)
export const fmtRail = (t) => (!t ? "At once" : `+${Math.round(t * 10) / 10} s`);
// how many things a story sets off, the ones under its rows too
export const countOf = (st) => st.rows.reduce((n, r) => n + 1 + r.kids.reduce((m, k) => m + countOf(k), 0), 0);
// a When's kind: its icon (wireicons.js PATH, the When lists' own) and its colour (WHEN_KINDS: the same colour the When menus and the Encounter tab give it)
const kindColor = (k) => (WHEN_KINDS[k] || [null, "#3fc1b0"])[1];
const FLAG_NAME = /^[A-Za-z][A-Za-z0-9_.]{0,79}$/;      // (oot/trigger.py FLAG_NAME)
const GAME_WHO = "game:";      // (a talk with one of the game's people: GAME_WHO + its actor type, oot/trigger.py GAME_WHO)
const PAGE = 50;      // (stories at the top drawn at a time; Show more draws the next)
const lookAt = (a) => import("../camera.js").then((m) => m.frame(a)).catch(() => {});
const viewEl = () => document.getElementById("view") || document.body;
const HOVER = "sel:story";      // (the outline a hovered chip puts on its object, outline.js)

export function installStory(editor, changes, { backend, wireCard = null, outlines = null } = {}) {
  const B = backend, C = wireCard, offs = [];
  const obj = (x) => editor.objects.get(x);
  const store = () => changes.store || changes;
  const ro = () => !!changes.readOnly;
  const step = (label, fn) => (changes.gesture ? changes.gesture(label, fn) : fn());
  const toast = (m, k = "info", o) => { try { editor.ui.toast(m, k, o); } catch (e) { /* (no toasts) */ } };
  const undoAction = () => (changes.undo ? [{ label: "Undo", fn: () => changes.undo() }] : []);
  const selection = () => { try { const s = typeof editor.selection === "function" ? editor.selection() : editor.selection; return Array.isArray(s) ? s : [...(s || [])]; } catch (e) { return []; } };
  const kitName = (type) => { try { const k = changes.kitPieceOf ? changes.kitPieceOf(type) : null; return (k && k.name) || null; } catch (e) { return null; } };
  const area = () => { const s = store(); return `${(s.doc && s.doc.name) || "untitled"}.${s.scope || "?"}`; };

  // ---- names: an object's as the other panels say it ("Stalfos 2": numbered when this level placed two or more of a kind, triggers.js numbered), worked out
  // once per change of the area and kept (the backend's numbered() looks at every object per call)
  let epoch = 0, memo = { epoch: -1, names: new Map(), byType: null };
  function nameOf(x) {
    if (memo.epoch !== epoch) memo = { epoch, names: new Map(), byType: null };
    if (memo.names.has(x)) return memo.names.get(x);
    const a = obj(x);
    let n = null;
    if (a) n = shownName(editor, changes, a);      // (numbered per shown name over the whole map, labels.js: two Deku Baba types never both read "Deku Baba")
    memo.names.set(x, n);
    return n;
  }
  const nm = (x) => nameOf(x) || "Missing object";
  // (where an object stands, to tell twins apart: its room's name, "Switch Gate · Entry Hall"; null when it stands in none)
  const twinOf = (x) => { try { const n = changes.roomOf ? changes.roomOf(x) : undefined; return Number.isInteger(n) ? (changes.roomName ? changes.roomName(n) : null) || `Room ${n}` : null; } catch (e) { return null; } };
  // AN OBJECT'S COLOUR (decision 4; a design decision, 2026-12-02: one colour per kind everywhere): its kit piece's Toolbox tab (wireicons.js K, style.css --k-*); a level's
  // own object by what it sets off (a switch the switches', a chest treasure's), else by what can be done to it; kept per object until the area changes
  const THEN_TAB = { enemy_appear: "enemies", chest_appear: "treasure", gate_open: "doors", door_unlock: "doors", [CHANNEL_THEN]: "doors", firewall_on: "hazards", seal_on: "doors", box_on: "logic",
    rupeegate_on: "treasure", ladder_fall: "climbing", log_fall: "climbing", torch_light: "switches", platform_start: "platforms", teleport: "logic" };
  let kcMemo = { epoch: -1, m: new Map() };
  function kindColorOf(x) {
    if (kcMemo.epoch !== epoch) kcMemo = { epoch, m: new Map() };
    if (kcMemo.m.has(x)) return kcMemo.m.get(x);
    const a = obj(x);
    let c = "#8a93a6";
    if (a) {
      let tab = null;
      try { const k = changes.kitPieceOf ? changes.kitPieceOf(a.type) : null; tab = k && k.tab && K[k.tab] ? k.tab : null; } catch (e) { tab = null; }
      if (tab) c = K[tab];
      else {
        const w = B.canWire && B.canWire(a) ? (B.kindsOf(a) || [])[0] : null;
        if (w && WHEN_KINDS[w]) c = WHEN_KINDS[w][1];
        else { const s = (B.slotsOf ? B.slotsOf(a) : [])[0]; const t = s && (THEN_TAB[s.then] || (FOE_SET.has(s.then) ? "enemies" : null)); if (t) c = K[t]; }
      }
    }
    kcMemo.m.set(x, c);
    return c;
  }
  // your people (the Dialogue tab's: doc.characters) and the game's (GET /api/triggers/people, asked once; again 30 s after it failed)
  const people = () => { const d = store().doc || {}; return (Array.isArray(d.characters) ? d.characters : []).filter((c) => c && c.id); };
  let cast = null, castP = null, castFail = 0;
  function castOf() {
    if (castP || Date.now() - castFail < 30000) return castP;
    castP = fetch("/api/triggers/people").then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then((r) => { cast = new Map((Array.isArray(r) ? r : []).filter((c) => c && c.type).map((c) => [c.type, c])); epoch++; queue(); return cast; })
      .catch(() => { castP = null; castFail = Date.now(); return null; });
    return castP;
  }
  function personName(who) {
    const w = String(who || "");
    if (w.startsWith(GAME_WHO)) {
      const t = w.slice(GAME_WHO.length), c = cast && cast.get(t);
      if (!cast) castOf();
      if ((c && c.name) || kitName(t)) return (c && c.name) || kitName(t);
      // (a person the game gives no name: as the other panels call one standing here, "Hylia 030 Child")
      const a = (editor.objects.all() || []).find((o) => o && !o.ghost && o.type === t);
      return (a && nameOf(a.hash)) || "One of the game's people";
    }
    const p = people().find((c) => String(c.id) === w);
    return p ? p.name || p.id : "Nobody picked";
  }
  // (an area as the player knows it: the map's title from the editor's list of areas, GET /api/areas, as labels.js names an exit's place)
  const placeOf = (set) => {
    const nm2 = String(set || "").split("/").pop();
    for (const a of (editor.state && editor.state.areas) || []) for (const s of a.sets || []) if (s.name === nm2) return s.title || a.title || a.name || "another area";
    return "another area";
  };
  const gamePeople = () => {
    if (!cast) return [];
    const seen = new Map();
    for (const a of editor.objects.all() || []) if (a && !a.ghost && !a.character && !seen.has(a.type) && cast.has(a.type)) seen.set(a.type, { who: GAME_WHO + a.type, name: (cast.get(a.type) || {}).name || kitName(a.type) || nameOf(a.hash) || "One of the game's people" });
    return [...seen.values()].sort((p, q) => p.name.localeCompare(q.name));
  };
  // flags: the ones your people's talks set or check, then the game's story and item flags (GET /api/story, asked once)
  const ownFlags = () => {
    const out = new Set(), walk = (L) => { for (const st of Array.isArray(L) ? L : []) { if (!st || typeof st !== "object") continue;
      if (typeof st.setFlag === "string") out.add(st.setFlag); if (typeof st.ifFlag === "string") out.add(st.ifFlag);
      for (const a of st.choice || []) walk(a && a.then); walk(st.then); walk(st.else); } };
    for (const c of people()) { walk(c.talk); for (const t of c.talks || []) walk(t && t.talk); for (const p of c.parts || []) walk(p && p.talk); }
    return [...out].filter((f) => FLAG_NAME.test(f)).sort();
  };
  // (the game's flags come with the player's words for them: "Met the Great Deku Tree", "Has: Big Bomb Bag"; kept once, a flag chip then says them)
  let storyP = null;
  const flagLabels = new Map();
  const storyFlags = () => (storyP = storyP || fetch("/api/story").then((r) => (r.ok ? r.json() : {})).then((r) => {
    const beats = ((r && r.beats) || []).filter((x) => x && x.flag && FLAG_NAME.test(x.flag)).map((x) => ({ ...x, group: "Story" }));
    const items = ((r && r.items) || []).filter((x) => x && x.flag && FLAG_NAME.test(x.flag)).map((x) => ({ ...x, group: "Items" }));
    let fresh = false;
    for (const x of [...beats, ...items]) if (x.label && !flagLabels.has(x.flag)) { flagLabels.set(x.flag, String(x.label)); fresh = true; }
    if (fresh) { epoch++; queue(); }
    return [...beats, ...items];
  }).catch(() => { storyP = null; return []; }));
  const flagSay = (f) => flagLabels.get(f) || null;

  // ---- drafts and folds, per area, in this browser
  // (keyed by the mod's name, encoded so a name with "." or "|" can't run into another's, then the area: an added object's @id is the mod's own)
  const modOf = () => encodeURIComponent(((store().doc && store().doc.name) || "untitled"));
  const dKey = () => `zm.story.d|${modOf()}|${store().scope || "?"}`, fKey = () => `zm.story.f|${modOf()}|${store().scope || "?"}`;
  const keysOf = (mod) => { const e = encodeURIComponent(mod), p = [`zm.story.d|${e}|`, `zm.story.f|${e}|`], out = []; try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k && p.some((x) => k.startsWith(x))) out.push(k); } } catch (er) { /* (no storage) */ } return out; };
  const readJ = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k) || "null"); return v === null ? d : v; } catch (e) { return d; } };
  const writeJ = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* (private window: kept for this visit only) */ } };
  let drafts = [], folds = {}, keptFor = null, knownCuts = null;
  function kept() {
    const a = area();
    if (keptFor === a) return;
    keptFor = a;
    knownCuts = null;
    drafts = (readJ(dKey(), []) || []).filter((d) => d && d.when && Array.isArray(d.when.terms));
    folds = readJ(fKey(), {}) || {};
  }
  const saveFolds = () => writeJ(fKey(), folds);
  // FOLDED STORIES (a design decision, 2026-11-25): a story at the top is one line (its When, then what it sets
  // off first) until opened. Open all / Fold all is the default in this browser; a story opened or folded by hand is kept per area (folds "o:<key>": 1 open,
  // 0 folded), Open all / Fold all clears those. One made or changed here opens (flashKey). A draft is always open; a story under a row is open unless folded
  const OPEN_ALL = "zm.story.openall";
  let openAll = null;
  const allOpen = () => (openAll === null ? (openAll = readJ(OPEN_ALL, false) === true) : openAll);
  const topOpen = (st) => { if (st.draft) return true; const v = folds[`o:${st.key}`]; return v === undefined ? allOpen() : !!v; };
  const isOpenSt = (st) => (st.parent ? !folds[st.key] : topOpen(st));
  function setOpen(st, on) {
    if (st.parent) { if (on) delete folds[st.key]; else folds[st.key] = true; }
    else if (on === allOpen()) delete folds[`o:${st.key}`]; else folds[`o:${st.key}`] = on ? 1 : 0;
    saveFolds();
  }
  function foldAll(open) {
    openAll = !!open;
    writeJ(OPEN_ALL, openAll);
    kept();
    for (const k of Object.keys(folds)) if (k.startsWith("o:")) delete folds[k];
    saveFolds();
    if (isOpen()) paint();
  }
  const saveDrafts = () => writeJ(dKey(), drafts);
  // (`after`: the rule it follows, a draft made from a step's "Then, when…": its rule is placed right after that one, logicrules.js)
  function addDraft(when, after = null) {
    kept();
    const key = whenKey(when);
    if (!drafts.some((d) => whenKey(d.when) === key)) { drafts.unshift({ when, ...(after ? { after } : {}) }); saveDrafts(); }
    return key;
  }
  function dropDraft(key) { kept(); const n = drafts.length; drafts = drafts.filter((d) => whenKey(normWhen(d.when.terms, d.when.join)) !== key); if (drafts.length !== n) saveDrafts(); }

  // ---- the model, worked out again only when the store or the area changed
  let M = null, mDirty = true;
  function model() {
    if (!mDirty && M) return M;
    kept();
    let trigs = [], rules = null;
    try { trigs = changes.triggers ? changes.triggers() : []; } catch (e) { trigs = []; }
    try { rules = changes.logicRules ? changes.logicRules() : null; } catch (e) { rules = null; }      // (the rules as kept: logicrules.js; none kept yet, the first ones)
    M = buildRules(trigs, drafts, rules);
    // (a draft whose When is a rule's now is done)
    const live = drafts.filter((d) => { const s = M.byKey.get(whenKey(normWhen(d.when.terms, d.when.join))); return s && s.draft && !s.kept; });
    if (live.length !== drafts.length) { drafts = live; saveDrafts(); }
    // (a cutscene is one line, its shots folded away (folds "cut:<id>": open). The ones there when the panel first saw this area start folded; one made
    // since opens, to be filled in. Kept per area in this browser, as the stories' folds)
    const cuts = [];
    for (const st of M.list) for (const r of st.rows) if (r.type === "cut") cuts.push(String(r.id));
    if (knownCuts === null) knownCuts = new Set(cuts);
    else {
      let fresh = false;
      for (const id of cuts) if (!knownCuts.has(id)) { knownCuts.add(id); folds[`cut:${id}`] = true; fresh = true; }
      if (fresh) saveFolds();
    }
    mDirty = false;
    return M;
  }

  // ---- what a story can be wired to: its sources, one per object (a When waiting for several objects of one kind is one wire each, joined)
  function sourcesOf(st) {
    const out = [];
    for (const t of st.when.terms) {
      if (NO_PIECE.has(t.kind)) out.push({ kind: t.kind, from: null, who: t.who, flag: t.flag, not: t.not });
      else for (const x of t.on) out.push({ kind: t.kind, from: x, flag: t.flag || null });      // (an enemy's detail: low health's percent, the attack, the reaction)
    }
    return out;
  }
  // (a When with no object: what GET /api/triggers says of it with this Then)
  function freeWhy(when, then) {
    const combos = (B.data && B.data.combos) || null, c = combos ? combos.find((x) => x.when === when && x.then === then) : null;
    if (combos && !c) return "Not in this build yet";
    if (c && !c.buildable) return c.reason || "The build refuses it";
    return null;
  }
  // why one source can't set off this Then on this object (null: it can, or it does already)
  function srcWhy(s, target, then) {
    if (s.from === null) return freeWhy(s.kind, then);
    const c = B.wireCheck(s.from, target, then, s.kind, s.flag || null);
    if (!c.ok) return c.already ? null : c.why || "The build refuses it";
    if (c.replaces && !(c.replaces.on || []).every((x) => x === s.from)) return `The ${nm(target)} waits for one thing only`;
    return null;
  }
  // (`amount`: an enemy's hurt, heal or set health, its row's)
  function wireSrc(s, target, then, amount = null) {
    const amt = ORDER_NUM.has(then) ? amount || AMT(then)[0] : undefined;
    if (s.from === null) return !!changes.wireInto(target, { when: s.kind, from: null, then, who: s.who || undefined, flag: s.flag || undefined, not: s.not || undefined, amount: amt });
    const r = B.wire(s.from, target, then, s.kind, { flag: s.flag || null, amount: amt });
    return !!(r && r.ok);
  }
  function unwireSrc(s, target, then, amount = null) {
    const amt = ORDER_NUM.has(then) ? { amount: amount || null } : {};
    if (s.from === null) return !!(changes.unwireLoad && changes.unwireLoad(target, { then, when: s.kind, who: s.who || undefined, flag: s.flag || undefined, not: s.not || undefined }));
    // (an order: only this When's wire, as one enemy may be told two things on two Whens)
    return !!changes.unwire(target, s.from, { then, ...(ORDER_SET.has(then) ? { when: s.kind, flag: s.flag || null, ...amt } : {}) });
  }
  // (an order's row is its amount's wires: changes.js sameAmount)
  const amtOpt = (then, amount) => (ORDER_SET.has(then) ? { amount: amount || null } : {});
  // the then options of a slot as kept, and put back (a slot emptied and filled again in one edit keeps its time and tags)
  function slotOpts(target, then, amount = null) {
    const w = (changes.triggersOf ? changes.triggersOf(target) : []).find((y) => y.then === then && (!ORDER_SET.has(then) || (y.amount || null) === (amount || null)));
    return w ? { wait: w.wait || null, remember: w.remember || null, stays: w.stays || null, camera: !!w.camera, cameraLead: w.cameraLead, scene: w.scene !== false, amount: w.amount || null } : null;
  }
  function putOpts(target, then, o) {
    if (!o) return;
    const now = slotOpts(target, then, o.amount);
    if (!now) return;
    if ((now.wait || null) !== (o.wait || null) && changes.slotWait) changes.slotWait(target, then, o.wait || null, amtOpt(then, o.amount));
    if (now.remember !== o.remember && changes.slotStays) changes.slotStays(target, then, o.remember === null ? null : o.remember === "done");
    if (now.stays !== o.stays && changes.slotLatch) changes.slotLatch(target, then, o.stays || null);
    if (now.camera !== o.camera && changes.slotCamera && !o.camera) changes.slotCamera(target, then, false);
    if (o.camera && o.cameraLead !== null && o.cameraLead !== undefined && changes.slotCameraLead) changes.slotCameraLead(target, then, o.cameraLead);
    if (then === "chest_appear" && now.scene !== o.scene && changes.slotScene) changes.slotScene(target, then, o.scene);
  }
  // the rule a slot is in now: a slot has one set of wires and one join (multi.slot_needs), so it is in one rule only
  function slotStory(target, then, amount = null) {
    for (const s of model().list) for (const r of s.rows) if (r.type === "slot" && r.then === then && (!ORDER_SET.has(then) || (r.amount || null) === (amount || null)) && r.targets.includes(String(target))) return s;
    return null;
  }
  // AN EDIT FOR ONE RULE (logicrules.js; a design decision, 2026-12-02): one undo step, and what it makes stays in that rule (changes.ruleEdit). A draft of this
  // browser becomes a kept rule with its first step: its id is asked for once (aimOf) and the page follows it (flashKey)
  function aimOf(st) {
    if (st.id) return { id: st.id };
    if (!st.newId) st.newId = changes.newRuleId ? changes.newRuleId() : null;
    return { id: st.newId, when: keptTerms(st.when), join: st.when.join, ...(st.after ? { after: st.after } : {}) };
  }
  const ruleStep = (st, label, fn) => (changes.ruleEdit && st ? changes.ruleEdit(aimOf(st), label, fn) : step(label, fn));
  // (a local draft that got its first step: the kept rule now, picked)
  function madeRule(st) { if (!st.id && st.newId) { dropDraft(st.key); flashKey = st.newId; } }
  // the sources of one step: the rule's own triggers and the step's own extra causes
  const itemSources = (st, it) => sourcesOf({ when: { terms: [...st.when.terms, ...((it && it.extra) || [])] } });
  // a Then for every source of the rule (one undo step); false with why when one can't. A slot another rule has already: this rule's triggers are added there, as
  // that step's own extra causes ("Add trigger there"; the picker asks first: chooseThen)
  function addThen(st, target, then, label = null, amount = null, at = null) {
    if (ro()) return false;
    const srcs = sourcesOf(st);
    if (!srcs.length) return false;
    for (const s of srcs) { const why = srcWhy(s, target, then); if (why) { toast(`Can't: ${why}.`, "warn", { ms: 7000 }); return false; } }
    const said = ORDER_SET.has(then) ? orderSay(then, amount) : sayOf(then, 1);
    const other = slotStory(target, then, amount), there = other && other.key !== st.key ? other : null;
    if (there && there.when.terms.length > 1 && there.when.join === "all") { toast(`Can't: “${titleOf(there)}” waits for all of its triggers, so one more can't set it off alone. Move it here instead.`, "warn", { ms: 9000 }); return false; }
    let ok = false;
    const go = () => {
      const o = slotOpts(target, then, amount);
      for (const s of srcs) ok = wireSrc(s, target, then, amount) || ok;
      if (there && changes.slotNeeds) changes.slotNeeds(target, then, "any", amtOpt(then, amount));      // (also when: any one of them)
      else if (srcs.length > 1 && changes.slotNeeds) changes.slotNeeds(target, then, st.when.join, amtOpt(then, amount));
      if (o) putOpts(target, then, o);
      if (ok && !there) waitAt(st, target, then, amount, at, !!o);
      return ok;
    };
    if (there) step(label || `Also when: ${nm(target)} ${said}`, go); else ruleStep(st, label || `Then: ${nm(target)} ${said}`.trim(), go);
    if (ok) {
      if (there) { toast(`The ${nm(target)} ${said} in “${titleOf(there)}”: this rule's ${srcs.length > 1 ? "triggers were" : "trigger was"} added there.`, "info", { ms: 9000, actions: undoAction() }); return ok; }
      madeRule(st);
      if (!flashKey) flashKey = st.key;
      toast(`${cap(then === "teleport" ? `Link teleports to the ${nm(target)}` : `${nm(target)} ${said}`)} when ${whenSay(st.when)}.`, "info", { ms: 5000, actions: undoAction() });
    }
    return ok;
  }
  // a step that another rule does, moved to this one ("Move it here"): its wires from that rule's triggers taken off, this rule's put on, its own extra causes kept
  function moveHere(st, target, then, amount = null) {
    const other = slotStory(target, then, amount);
    if (ro() || !other || other.key === st.key) return false;
    const r = other.rows.find((x) => x.type === "slot" && x.then === then && x.targets.includes(String(target))), it = r && r.items.find((y) => y.target === String(target));
    if (!it) return false;
    const srcs = sourcesOf(st);
    for (const s of srcs) { const why = srcWhy(s, target, then); if (why) { toast(`Can't: ${why}.`, "warn", { ms: 7000 }); return false; } }
    let ok = false;
    ruleStep(st, `Move it here: ${nm(target)}`, () => {
      const o = slotOpts(target, then, amount);
      for (const s of srcs) ok = wireSrc(s, target, then, amount) || ok;
      for (const s of sourcesOf(other)) if (!srcs.some((y) => sameSrc(y, s))) ok = unwireSrc(s, target, then, amount) || ok;
      if (changes.moveEffect && it.ref) ok = !!changes.moveEffect(it.ref, aimOf(st).when ? aimOf(st) : st.id) || ok;
      if (srcs.length > 1 && changes.slotNeeds) changes.slotNeeds(target, then, st.when.join, amtOpt(then, amount));
      if (o) putOpts(target, then, o);
      return ok;
    });
    if (ok) { madeRule(st); if (!flashKey) flashKey = st.key; toast(`The ${nm(target)} moved here from “${titleOf(other)}”.`, "info", { ms: 6000, actions: undoAction() }); }
    return ok;
  }
  const sameSrc = (a, b) => a.kind === b.kind && a.from === b.from && (a.who || null) === (b.who || null) && (a.flag || null) === (b.flag || null) && !!a.not === !!b.not;
  // ALSO WHEN (decision 2): more causes for one step, on that step: its effect's triggers become the rule's + these. `mode` "any": also when (any one of them sets it
  // off), "all": only if also. With two or more triggers of its own the rule's join is every step's: the one mix the game can't hold is refused in plain words
  const alsoWhy = (st, mode) => alsoWhyOf(st.when, mode);
  function alsoStep(st, r, terms, mode = "any") {
    if (ro() || !r || r.type !== "slot") return false;
    const why = alsoWhy(st, mode);
    if (why) { toast(why, "warn", { ms: 9000 }); return false; }
    const srcs = sourcesOf({ when: { terms } });
    for (const it of r.items) for (const s of srcs) { const w = srcWhy(s, it.target, it.then); if (w) { toast(`Can't: ${nm(it.target)}: ${w}.`, "warn", { ms: 7000 }); return false; } }
    let ok = false;
    ruleStep(st, mode === "any" ? "Also when" : "Only if also", () => {
      for (const it of r.items) {
        const o = slotOpts(it.target, it.then, it.amount);
        for (const s of srcs) ok = wireSrc(s, it.target, it.then, it.amount) || ok;
        if (changes.slotNeeds) ok = !!changes.slotNeeds(it.target, it.then, mode, amtOpt(it.then, it.amount)) || ok;
        if (o) putOpts(it.target, it.then, o);
      }
      return ok;
    });
    if (ok) { flashKey = st.key; toast(`${cap(r.targets.map(nm).join(" and "))} ${mode === "any" ? "also" : "now only"} when ${whenSay({ terms: [...st.when.terms, ...r.extra, ...terms], join: mode })}.`, "info", { ms: 6000, actions: undoAction() }); }
    return ok;
  }
  // one of a step's own extra causes taken off (its rule's own triggers stay)
  function dropExtra(st, r, t, x = null) {
    const srcs = sourcesOf({ when: { terms: [x === null ? t : { ...t, on: [x] }] } });
    let ok = false;
    ruleStep(st, "Take it off", () => { for (const it of r.items) for (const s of srcs) ok = unwireSrc(s, it.target, it.then, it.amount) || ok; return ok; });
    return ok;
  }
  // the rule's triggers a step lacks (a wire taken off elsewhere) put back: one undo step
  function fixMissing(st, r) {
    const srcs = sourcesOf({ when: { terms: r.missing } });
    for (const it of r.items) for (const s of srcs) { const w = srcWhy(s, it.target, it.then); if (w) { toast(`Can't: ${w}.`, "warn", { ms: 7000 }); return false; } }
    let ok = false;
    ruleStep(st, "Put the trigger back", () => { for (const it of r.items) for (const s of srcs) ok = wireSrc(s, it.target, it.then, it.amount) || ok; return ok; });
    return ok;
  }
  // a row's wires taken away, its own extra causes' too (its objects stay)
  function dropSlots(st, items) {
    let ok = false;
    for (const it of items) {
      if (it.type === "slot") { for (const s of itemSources(st, it)) ok = unwireSrc(s, it.target, it.then, it.amount) || ok; }
      else if (it.type === "studio") ok = !!(changes.cutStudio && changes.cutStudio(it.id, null)) || ok;
      else ok = !!(changes.cutscene && changes.cutscene(it.id, null)) || ok;
    }
    return ok;
  }
  // a cutscene's When from a story's: its first When and the rest as more Triggers (each as the slots' wires are, so its shots time them: signals.py when_id)
  function cutWhen(when) {
    const [t0, ...rest] = when.terms;
    const one = (t) => ({ when: t.kind, on: t.on.slice(), ...(t.on.length > 1 ? { needs: t.needs } : {}), ...(t.who ? { who: t.who } : {}), ...(t.flag ? { flag: t.flag, not: t.not } : {}) });
    const a = one(t0);
    return { when: a.when, on: a.on, needs: a.needs || null, who: a.who, flag: a.flag, not: a.not, also: rest.map(one), join: when.join };
  }
  const cutWhy = (when) => (when.terms.length - 1 > MAX_ALSO ? `A cutscene waits for at most ${MAX_ALSO + 1} things` : null);
  const cutOf = (id) => (changes.cutscenes ? changes.cutscenes() : []).find((c) => String(c.id) === String(id)) || null;
  const studioOf = (id) => (changes.cutStudios ? changes.cutStudios() : []).find((c) => String(c.id) === String(id)) || null;
  function setSteps(id, steps, label) {
    const c = cutOf(id);
    if (!c || ro()) return false;
    if (!steps.length) return step(label, () => changes.cutscene(id, null));
    try { return step(label, () => changes.cutscene(id, { ...c, steps })); } catch (e) { toast(String(e.message || e).replace(/^cutscene: /, ""), "warn", { ms: 6000 }); return false; }
  }
  // the rule's own When changed to `when` (a source added, taken off, its kind, the join): every step's wires moved over in one undo step, their times, tags and
  // own extra causes kept; the rule keeps its place, its id and its name (decision 1)
  function rewhen(st, when, label) {
    if (ro()) return false;
    const before = sourcesOf(st), after = sourcesOf({ when });
    const gone = before.filter((s) => !after.some((t) => sameSrc(s, t))), added = after.filter((s) => !before.some((t) => sameSrc(s, t)));
    const slots = st.rows.flatMap((r) => r.items).filter((it) => it.type === "slot");
    // (every new source must fit every row first: half a story moved is worse than none)
    for (const it of slots) for (const s of added) { const why = srcWhy(s, it.target, it.then); if (why) { toast(`Can't: ${nm(it.target)}: ${why}.`, "warn", { ms: 7000 }); return false; } }
    const cuts = st.rows.flatMap((r) => r.items).filter((it) => it.type === "cut" || it.type === "sound");
    const cw = cuts.length ? cutWhy({ terms: [...when.terms, ...cuts.flatMap((it) => it.extra || [])] }) : null;
    if (cw) { toast(`Can't: ${cw}.`, "warn", { ms: 7000 }); return false; }
    if (st.draft && !st.kept) { dropDraft(st.key); addDraft(when, st.after); movedKey = whenKey(normWhen(when.terms, when.join)); queue(); return true; }      // (a draft of this browser: its When is only kept here)
    let ok = false;
    ruleStep(st, label, () => {
      for (const it of slots) {
        const o = slotOpts(it.target, it.then, it.amount);
        const extra = new Set((it.extra || []).flatMap((t) => sourcesOf({ when: { terms: [t] } })).map((s) => `${s.kind}|${s.from}|${s.who}|${s.flag}|${s.not}`));
        for (const s of gone) if (!extra.has(`${s.kind}|${s.from}|${s.who}|${s.flag}|${s.not}`)) ok = unwireSrc(s, it.target, it.then, it.amount) || ok;      // (a cause the step has of its own stays)
        for (const s of added) ok = wireSrc(s, it.target, it.then, it.amount) || ok;
        if (after.length > 1 && changes.slotNeeds) ok = !!changes.slotNeeds(it.target, it.then, when.join, amtOpt(it.then, it.amount)) || ok;
        putOpts(it.target, it.then, o);
      }
      for (const it of cuts) { const c = cutOf(it.id); if (c) { changes.cutscene(it.id, { ...c, ...cutWhen({ terms: [...when.terms, ...(it.extra || [])], join: when.join }), steps: c.steps, repeat: c.repeat }); ok = true; } }
      for (const it of st.rows.flatMap((r) => r.items).filter((x) => x.type === "studio")) {
        const c = studioOf(it.id), t0 = when.terms[0];
        if (!c || !t0 || when.terms.some((t) => t.kind !== t0.kind || NO_PIECE.has(t.kind) && when.terms.length > 1)) continue;      // (a Cut Studio start is one kind: it keeps its own)
        changes.cutStudio(it.id, { ...c, when: t0.kind, on: NO_PIECE.has(t0.kind) ? [] : when.terms.flatMap((t) => t.on), who: t0.who, flag: t0.flag, not: t0.not });
        ok = true;
      }
      if (st.id && changes.setRuleWhen) ok = !!changes.setRuleWhen(st.id, keptTerms(normWhen(when.terms, when.join)), when.join) || ok;      // (the rule's own triggers, kept)
      return ok;
    });
    if (host) movedKey = st.key;      // (the same rule: the Logic page keeps it picked)
    return ok;
  }

  // ---- the When in words: "[A] or [B] is defeated", "Link enters [Box]", "Link has talked to [Ruto]"
  function termWords(t) {
    if (t.kind === "load") return "Link enters the area";
    if (t.kind === "talk") return `Link has talked to ${personName(t.who)}`;
    if (t.kind === "flag") { const l = flagSay(t.flag); return l ? `"${l}" is ${t.not ? "not so" : "so"}` : `flag ${t.flag} is ${t.not ? "not set" : "set"}`; }
    if (t.kind === "check") return checkSay(t.flag, t.not);
    const names = t.on.map(nm), many = names.length > 1, j = t.needs === "any" ? "or" : "and";
    const list = many ? `${names.slice(0, -1).join(", ")} ${j} ${names[names.length - 1]}` : names[0] || "nothing";
    if (t.kind === "near") return `Link enters ${list}`;
    if (t.kind === "door") return `Link goes through ${list}`;
    if (REPORT.has(t.kind)) return `${list} ${foeDid(t.kind, t.flag, many && j === "and")}`;
    return `${list} ${many && j === "and" ? "are" : "is"} ${didWord(t.kind, (obj(t.on[0]) || {}).type)}`;
  }
  const whenSay = (w) => w.terms.map(termWords).join(w.join === "any" ? " or " : " and ");

  // ---- the panel ----------------------------------------------------------------------------------------------------------------------------------
  let win = null, railBtn = null, root = null, listEl = null, barEl = null, filterEl = null, searchEl = null, roEl = null, foldBtn = null;
  // THE LOGIC PAGE (logicpage.js, 2026-11-28: logic on a page of its own again): when a host is set, the list lives in the page's right column
  // (host.mount), opening and closing are the page's, a pick or a chip's click steps it aside (host.aside, host.peek), and `only` is the set of rule keys
  // at the top it shows (the rule picked in its index, or its filter's); null: every one
  let host = null, only = null, movedKey = null;
  // (New: the builder card at the top of the list, 1 When then 2 Then; while it is open, and while the draft it made has nothing yet, the rest step back)
  let building = false, buildEl = null, freshKey = null;
  let shown = PAGE, query = "", filterSel = null, hovered = null, rq = 0, picking = null, flashKey = null;
  const cache = new Map();      // story key → {sig, el, kidSlots}
  function rail() {
    const r = document.getElementById("railleft");
    if (!r || railBtn) return;
    railBtn = h("button.railbtn", { type: "button", id: "graphbtn", "aria-label": "Logic", "data-k": "graph-rail" });
    railBtn.innerHTML = TAB_ICONS.graphbtn;      // (the top bar's Logic icon: one icon, one colour per part of the tool)
    railBtn.dataset.tip = "Logic";
    railBtn.onclick = () => toggle();
    r.append(railBtn);
  }
  // (the Logic page stepped aside to show the 3D view: its tab is not "on", so the 3D view's key and the tab bring the view, then the page back)
  function paintRail() { if (railBtn) { const on = host ? host.shown() : isOpen(); railBtn.classList.toggle("on", on); railBtn.setAttribute("aria-expanded", String(on)); } }
  // (Esc and closing, the window's or the Logic page's: a pick, the builder, Find, in that order)
  const escNow = () => { if (picking) { endPick(); return true; } if (placing) { endPlace(); return true; } if (building) { endBuild(); return true; } if (sheetX) { closeSheet(); return true; } if (query) { searchEl.value = ""; setQuery(""); return true; } return false; };
  const closedNow = () => { endPick(); endPlace(); hoverTo(null); closeMenu(); building = false; buildEl = null; freshKey = null; sheetX = null; paintRail(); };
  function make() {
    if (win || (host && root)) return win;
    if (!host) {
      win = makeWindow({ id: "logic-story", title: "Logic", sub: "What sets what off", width: 460, height: 680, cls: "st-win", panel: "left", popout: true,
        resize: { min: () => [320, 280] }, escape: escNow, onClose: closedNow });
      const ic = tabIcon("graphbtn", "z-ic");
      if (ic) win.setPicture(ic);
    }
    searchEl = h("input.z-input.st-search", { type: "search", placeholder: "Find…", "aria-label": "Find in Logic", "data-k": "story-find", spellcheck: "false" });
    let qt = 0;
    searchEl.addEventListener("input", () => { clearTimeout(qt); qt = setTimeout(() => setQuery(searchEl.value), 120); });
    const newBtn = h("button.z-btn.tabc-logic.st-new", { type: "button", "data-k": "story-new", title: "New rule: pick what sets it off, then what happens" }, wiEl("plus"), "New");
    newBtn.onclick = () => startBuild();
    foldBtn = h("button.z-btn.sm.st-foldall", { type: "button", "data-k": "story-openall" });
    foldBtn.onclick = () => foldAll(!allOpen());
    barEl = h("div.st-bar", newBtn, searchEl, foldBtn);
    roEl = h("div.st-ro", { hidden: true, "data-k": "story-ro" }, "Read only: Logic can be looked at, not changed.");
    filterEl = h("div.st-filter", { hidden: true, "data-k": "story-filter" });
    listEl = h("div.st-list", { role: "list", "data-k": "story-list" });
    root = h("div.st-root", barEl, roEl, filterEl, listEl);
    // (one listener each for the whole list: a chip under the mouse outlines its object, a click goes to it)
    listEl.addEventListener("pointerover", (e) => { const c = e.target.closest ? e.target.closest("[data-h]") : null; hoverTo(c ? c.dataset.h : null); });
    listEl.addEventListener("pointerleave", () => hoverTo(null));
    listEl.addEventListener("click", (e) => {
      const c = e.target.closest ? e.target.closest(".st-chip[data-h]") : null;
      if (c && !e.target.closest(".st-cx")) { if (host) openSheet(c.dataset.h); else goTo(c.dataset.h); }      // (decision 4: a name's click, everything that object does)
    });
    listEl.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("st-chip")) { e.preventDefault(); if (host) openSheet(e.target.dataset.h); else goTo(e.target.dataset.h); } });
    if (host) { barEl.hidden = true; host.mount(root); dragWire(listEl); }      // (the Logic page has its own bar: New rule, Find; objects dragged from its list land on cards)
    else win.body.replaceChildren(root);
    return win;
  }
  function hoverTo(x) {
    if (x === hovered) return;
    hovered = x;
    if (!outlines) return;
    if (x && obj(x)) outlines.show(HOVER, x); else outlines.hide(HOVER);
  }
  function goTo(x) {
    const a = obj(x);
    if (!a) { toast("That object isn't in this area.", "warn", { ms: 4000 }); return; }
    quietSel = true;
    if (editor.select) editor.select([x]);
    quietSel = false;
    if (host && host.peek) host.peek([x]);      // (the Logic page steps aside to show it)
    lookAt(a);
  }
  const isOpen = () => (host ? host.isOpen() : !!win && win.isOpen);
  function show() {
    make();
    if (host) { if (!host.isOpen()) host.open(); paintRail(); paint(); return api; }
    // (the pages over the 3D view step back: Logic's chips show and go to things in it. NPC Dialogue, the Brain, Models and the Studio; tabs.js PAGES)
    if (!win.popped) for (const p of [changes.wordsPanel, changes.brain, changes.models, changes.studio]) { try { if (p && p.isOpen && p.close) p.close(); } catch (e) { /* */ } }
    if (!win.isOpen) win.open();
    paintRail();
    paint();
    return api;
  }
  function hide() { endPick(); hoverTo(null); if (host) host.close(); else if (win && win.isOpen) win.close(); paintRail(); return api; }
  const toggle = () => (host ? host.toggle() : isOpen() ? hide() : show());
  function queue() { mDirty = true; if (rq || !isOpen()) return; rq = requestAnimationFrame(() => { rq = 0; paint(); }); }
  function setQuery(q) { query = String(q || "").trim().toLowerCase(); shown = PAGE; paint(); }

  // ---- the selection: the stories that use the objects picked in the 3D view
  let quietSel = false;
  function onSel() {
    if (picking || quietSel) return;
    const s = selection().filter((x) => obj(x));
    filterSel = s.length ? s : null;
    shown = PAGE;
    if (isOpen()) paint(true);
  }
  // (`uses`: how many stories it is in. With one object picked, its own Trigger is offered either way: a door a switch unlocks still sets things off as Link
  // goes through it, though it is wired already: a design decision, 2026-11-25)
  function paintFilter(m, uses) {
    if (!filterSel) { filterEl.hidden = true; filterEl.replaceChildren(); return; }
    filterEl.hidden = false;
    const one = filterSel.length === 1 ? filterSel[0] : null, label = one ? nm(one) : `${filterSel.length} objects`;
    const all = h("button.z-btn.sm", { type: "button", "data-k": "story-showall", onclick: () => { filterSel = null; paint(); } }, "Show all");
    const kids = [uses ? h("span.st-ft.st-in", h("b", { title: label }, label), h("span.st-fn", ` · in ${uses} ${uses === 1 ? "rule" : "rules"}`))
      : h("span.st-ft", "No rule uses ", h("b", { title: label }, label), " yet.")];
    const a = one ? obj(one) : null;
    if (a && !ro()) {
      const ks = B.canWire && B.canWire(a) ? B.kindsOf(a).filter((k) => (B.data.combos || []).some((c) => c.when === k && c.buildable)) : [];
      if (ks.length) {
        const k1 = ks.length === 1 ? ks[0] : null, say = k1 ? `When ${kindLabel(k1, a.type).replace(/^It /, "it ").replace(/…$/, "")}` : "When it…";
        const b = h("button.z-btn.sm.tabc-logic", { type: "button", "data-k": "story-when-it", title: "Start a rule: what this object sets off" }, wiEl(k1 || "plus"), h("span.st-cn", say));
        b.onclick = () => (k1 ? startStory(one, k1) : kindMenu(b, one, (k) => startStory(one, k)));      // (one thing it can do: started at once)
        kids.push(b);
      }
      const ss = B.slotsOf ? B.slotsOf(a) : [];
      if (ss.length) { const b = h("button.z-btn.sm", { type: "button", "data-k": "story-make-it" }, wiEl("plus"), "Make it…"); b.onclick = () => slotMenu(b, one, ss, (s) => newMenu(b, { target: one, then: s.then })); kids.push(b); }
      if (host) kids.push(h("button.lg-btn.sm", { type: "button", "data-k": "story-sheet", title: "Everything it sets off and everything done to it", onclick: () => openSheet(one) }, "Everything"));
    }
    // (several selected: their sheet, what they have in common and each one's part)
    if (host && filterSel.length > 1) kids.push(h("button.lg-btn.sm", { type: "button", "data-k": "story-sheet", title: "What they have in common, and what each of them does", onclick: () => openSheet(filterSel) }, "Everything"));
    kids.push(all);
    filterEl.replaceChildren(...kids);
  }

  // ---- painting: each story drawn once and kept until it changes (its signature); the kids moved into their rows
  function paint(scrollToHit = false) {
    if (!root || !isOpen()) return;
    const m = model();
    epochCheck();
    // (the Logic page follows a rule made or changed here: its key, or the one its When moved to)
    if (host && host.before) host.before(m, flashKey || movedKey);
    movedKey = null;
    roEl.hidden = !ro();
    barEl.classList.toggle("ro", ro());
    if (ro() && building) endBuild(false);
    const fo = allOpen(), fSay = fo ? "Fold all" : "Open all";
    if (foldBtn.dataset.on !== String(fo)) {
      foldBtn.dataset.on = String(fo);
      foldBtn.title = fo ? "Fold all: each rule one line" : "Open all: every rule in full";
      foldBtn.replaceChildren(wiEl("chevron"), fSay);
    }
    // (one made or changed here opens, and the stories it hangs under)
    if (flashKey) for (let s = m.byKey.get(flashKey), n = 0; s && n < 64; s = s.parent && s.parent.story, n++) if (!isOpenSt(s)) setOpen(s, true);
    if (freshKey) { const s = m.byKey.get(freshKey); if (!s || !s.draft) freshKey = null; }
    // (a wire's own Camera object, selected as it is made, stands for what it films: changes.slotCamera, its .camera.for)
    const hitSet = filterSel ? new Set(filterSel.flatMap((x) => { const o = obj(x); return o && o.camera && o.camera.for ? [x, String(o.camera.for)] : [x]; })) : null;
    const usesHit = (st) => { const o = objectsOf(st); for (const x of hitSet) if (o.has(x)) return true; return false; };
    const treeHas = (st, test) => test(st) || st.rows.some((r) => r.kids.some((k) => treeHas(k, test)));
    const textOf = (st) => [storyName(st) || "", whenSay(st.when), ...st.rows.map((r) => rowText(r))].join(" ").toLowerCase();
    let roots = m.roots;
    const hits = new Set();
    if (hitSet) { for (const st of m.list) if (usesHit(st)) hits.add(st.key); roots = roots.filter((r) => treeHas(r, (s) => hits.has(s.key))); }
    if (query) roots = roots.filter((r) => treeHas(r, (s) => textOf(s).includes(query)));
    if (only) roots = roots.filter((r) => only.has(r.key));      // (the Logic page: the rule picked in its index, or the ones its filter shows)
    paintFilter(m, hits.size);
    // (the object's sheet, open: it alone)
    if (sheetX && host) { const el = Array.isArray(sheetX) ? sheetManyEl(sheetX) : sheetEl(sheetX); if (!sameKids(listEl, [el])) listEl.replaceChildren(el); listEl.classList.remove("focus"); if (host.painted) host.painted(m); return; }
    const used = new Set(), out = [], now = stampNow(m);
    if (building) out.push(builder());
    for (const st of roots.slice(0, shown)) out.push(drawTree(st, used, now));
    // (a story not shown now (a pick, Find) is kept drawn while it is still a story: letting go of the pick puts it back, nothing built again; one gone is dropped)
    for (const k of [...cache.keys()]) if (!used.has(k) && !m.byKey.has(k)) cache.delete(k);
    if (roots.length > shown) {
      if (!moreBtn) moreBtn = h("button.z-btn.st-more-page", { type: "button", "data-k": "story-more", onclick: () => { shown += PAGE; paint(); } });
      const say = `Show ${Math.min(PAGE, roots.length - shown)} more of ${roots.length - shown}`;
      if (moreBtn.textContent !== say) moreBtn.textContent = say;
      out.push(moreBtn);
    }
    if (!m.list.length) { if (!building) out.push(host ? blankEl() : h("div.st-empty", { "data-k": "story-empty" }, h("b", "No Logic here yet."), h("span", ro() ? "This area sets nothing off." : "New rule starts one: pick what sets it off, then what happens."))); }
    else if (!roots.length && !filterSel && !only) out.push(h("div.st-empty", h("b", "Nothing found."), h("span", "Nothing here matches what you typed.")));
    if (!sameKids(listEl, out)) listEl.replaceChildren(...out);
    listEl.classList.toggle("focus", building || !!freshKey);
    for (const c of cache.values()) { c.el.classList.toggle("hit", hits.has(c.key)); c.el.classList.toggle("new", c.key === freshKey); }
    // (the picked objects' names marked; with nothing picked, the marks a kept story still had are taken off)
    for (const c of listEl.querySelectorAll(hitSet ? ".st-chip[data-h]" : ".st-chip.sel")) c.classList.toggle("sel", !!hitSet && hitSet.has(c.dataset.h));
    if (scrollToHit && hits.size) { const first = listEl.querySelector(".st-story.hit"); if (first && first.scrollIntoView) first.scrollIntoView({ block: "nearest" }); }
    if (flashKey) { const c = cache.get(flashKey); flashKey = null; if (c) { c.el.classList.remove("flash"); void c.el.offsetWidth; c.el.classList.add("flash"); if (c.el.scrollIntoView) c.el.scrollIntoView({ block: "nearest" }); } }
    // (a rule started from the empty page or the sheet for several: its step picker at once, at its + Step)
    if (stepNext) {
      const k = freshKey || null, st = k ? m.byKey.get(k) : null, c = k ? cache.get(k) : null, b = c ? c.el.querySelector('[data-k="story-then"]') : null;
      stepNext = false;
      if (st && b && b.isConnected) thenMenu(b, st);
    }
    // (a step put in between two: its time focused, a number can be typed at once)
    if (focusAfter) {
      const c = cache.get(focusAfter.key), x = focusAfter.x;
      focusAfter = null;
      const row = c ? [...c.el.querySelectorAll(".st-row")].find((r) => r.querySelector(`.st-chip[data-h="${CSS.escape(x)}"]`)) : null, tb = row && row.querySelector('[data-k="story-time"]');
      if (tb) { tb.focus({ preventScroll: true }); row.parentNode.classList.remove("flash"); void row.offsetWidth; row.parentNode.classList.add("flash"); }
    }
    if (host && host.painted) host.painted(m);
  }
  let seenObjs = -1;
  function epochCheck() { const n = (editor.objects.all() || []).length; if (n !== seenObjs) { seenObjs = n; epoch++; } }
  // (a story is drawn again only when what it shows changed: its wires, its objects' names and ages, its tags and notes; the rest are kept as they are.
  // Its check (lookOf and the signature: names, tags and notes asked again) is skipped too when nothing it reads can have changed since: the same model
  // (every store or object change makes a new one: changes:updated, objects:changed → queue), the same names (epoch), read-only and wire rules, and its folds the same (foldKey).
  // So a click in 3D, a fold, Find or Show more costs nothing per story kept; 300 stories shown: 52 ms a paint before, see tasks/atlas/areas/logic.md)
  let stamp = null, moreBtn = null;
  function stampNow(m) {
    const s = [m, epoch, ro(), B.data];
    return stamp && s.every((v, i) => v === stamp[i]) ? stamp : (stamp = s);
  }
  // (a fold is kept per story, not in the stamp: opening one story of 300 re-checks that one; bit 0 its own fold, then one bit per cutscene row opened)
  function foldKey(st) {
    let k = isOpenSt(st) ? 1 : 0;
    for (let i = 0, b = 2; i < st.rows.length; i++) { const r = st.rows[i]; if (r.type !== "cut") continue; if (folds[`cut:${r.id}`]) k += b; b *= 2; }
    return k;
  }
  const sameKids = (el, els) => { const k = el.childNodes; if (k.length !== els.length) return false; for (let i = 0; i < els.length; i++) if (k[i] !== els[i]) return false; return true; };
  function drawTree(st, used, now) {
    used.add(st.key);
    let c = cache.get(st.key);
    const fk = foldKey(st);
    if (!c || c.st !== st || c.stamp !== now || c.fk !== fk) {
      const look = lookOf(st), sig = JSON.stringify([ro(), isOpenSt(st), !!st.parent, st.draft, st.when, st.rows.map((r) => ({ ...r, kids: 0, leads: (r.leads || []).map((k) => k.key), items: r.items.map((it) => (it.type === "slot" ? [it.target, it.n] : it.id)) })), look,
        st.rows.map((r) => (r.type === "cut" && folds[`cut:${r.id}`] ? 1 : 0)), itOf(st), openMany.size ? [...openMany].filter((k) => k.startsWith(`${st.key}|`)) : 0, !!host]);
      if (!c || c.sig !== sig) { c = { key: st.key, sig, ...storyEl(st, look) }; cache.set(st.key, c); }
      c.st = st;
      c.stamp = now;
      c.fk = fk;
    }
    st.rows.forEach((r, i) => {
      const slot = c.kidSlots[i];
      if (!slot) return;
      const els = r.kids.map((k) => drawTree(k, used, now));
      if (!sameKids(slot, els)) slot.replaceChildren(...els);
    });
    return c.el;
  }
  function lookOf(st) {
    const names = [...objectsOf(st)].map((x) => { const a = obj(x), mk = a ? ageMark(a) : null; return `${nm(x)}${mk === "Child" || mk === "Adult" ? `|${mk}` : ""}`; });
    return { say: whenSay(st.when), auto: autoTitle(st.when), name: storyName(st), names, follows: st.follows ? titleOf(st.follows.story) : null,
      leads: st.rows.map((r) => (r.leads || []).map((k) => [k.key, titleOf(k)])), extra: st.rows.map((r) => (r.extra || []).map(termWords)), count: countOf(st), tags: st.rows.map((r) => (r.type === "slot" ? tagsOf(st, r) : [])), notes: st.rows.map((r) => (r.type === "slot" ? notesOf(r) : [])),
      cuts: st.rows.map((r) => (r.type === "cut" || r.type === "sound" ? !!cutOf(r.id) : null)) };
  }
  function rowText(r) {
    if (r.type === "slot") return `${r.targets.map(nm).join(" ")} ${ORDER_SET.has(r.then) ? orderSay(r.then, r.amount, r.targets.length > 1) : sayOf(r.then, r.targets.length, r.how)}`;
    if (r.type === "sound") return (r.steps || []).map((s) => (isAct(s) ? actSay(s) : SOUNDS[s.sound] || MUSIC[s.music] || "")).join(" ");
    if (r.type === "studio") return "cutscene cut studio";
    return `cutscene camera ${(r.steps || []).map((s) => ("look" in s ? nm(String(s.look)) : isAct(s) ? actSay(s) : "")).join(" ")}`;
  }

  // ---- one story
  // (`say`: the words shown in its place, "it" for the object of the row above; its name stays on hover)
  // (`fix`: {off, swap?}: a missing object's one-click fix, drawn beside its chip: chips() returns the chip and its fix then)
  function chip(x, { rm = null, cls = "", say = null, fix = null } = {}) {
    const a = obj(x), n = nm(x), mk0 = a ? ageMark(a) : null, mk = mk0 === "Child" || mk0 === "Adult" ? mk0 : null;      // (only an object of one age: Both is what most are)
    const el = h(`span.st-chip${cls}${a ? "" : ".gone"}`, { "data-h": x, "data-k": "story-chip", role: "button", tabindex: "0", style: `--kc:${kindColorOf(x)}`,
      title: a ? `${n}${twinOf(x) ? ` · ${twinOf(x)}` : ""}: click for everything it does` : "Missing: this object was deleted, so the build leaves it out of the rule" },
      h("span.st-cn", say || n), mk && !say ? h(`span.st-age.${mk.toLowerCase()}`, { title: `${AGE[mk].word}: ${AGE[mk].say}` }) : null);
    if (rm && !ro() && a) el.append(h("button.st-cx", { type: "button", title: "Take it off", "aria-label": `Take ${n} off`, "data-k": "story-chip-x", onclick: (e) => { e.stopPropagation(); rm(); } }, wiEl("x")));
    if (!a && fix && !ro()) { const f = goneFix(fix.off, fix.swap); return h("span.st-chipfix", el, f); }
    return el;
  }
  // A MISSING OBJECT AT THE SPOT (decision 5's red, the study's "Problems, at the spot"): its chip struck through on a red edge, "Missing" on hover, and beside it
  // its fix in one click: take it off the rule, or pick another in its place (each one undo step). The page's problem bar stays as the summary and comes here
  function goneFix(off, swap = null) {
    const box = h("span.st-fix", { "data-k": "logic-gone-fix" },
      h("button.lg-btn.danger.sm", { type: "button", "data-k": "logic-gone-off", title: "Take the missing object off this rule (Undo puts it back)", onclick: (e) => { e.stopPropagation(); off(); } }, "Take off"));
    if (swap) { const b = h("button.lg-btn.sm", { type: "button", "data-k": "logic-gone-swap", title: "Pick another object to take its place" }, "Pick another"); b.onclick = (e) => { e.stopPropagation(); swap(b); }; box.append(b); }
    return box;
  }
  const word = (t) => h("span.st-word", t);
  // a story under the row that makes its one object says "it" for it: "when it is opened" under "Small Chest appears". Only one object made, one waited for
  function itOf(st) {
    if (!st.parent || st.when.terms.length !== 1) return null;
    const t = st.when.terms[0], r = st.parent.story.rows[st.parent.row];
    return t.on.length === 1 && r && r.targets && r.targets.length === 1 && r.targets[0] === t.on[0] ? t.on[0] : null;
  }
  // THE CARD (a design decision, 2026-12-02: rebuilt to the study's mock, tasks/LOGIC_UI_DECISIONS.md decisions 1 to 5). Its title is said once, in its head (the
  // list's row says it as a list does, the page's crumb is only a way back); When reads as a sentence with one join control in words; Then is a timeline, each
  // step's time on a left rail that reads at a glance, a dot on the line, the step one sentence with its quiet choices inline:
  //   [kind] Gate puzzle                                       [pencil] [See in 3D] [⋯] [›]
  //          Floor Switch is pressed                                                         (the sub-line: its When in words, or "Follows “…”")
  //   WHEN all of these (?)                                                                  (two or more triggers: "all of these" / "any of these", one click flips it)
  //          [Stalfos] is defeated
  //     and  [Lizalfos] is defeated
  //          + Trigger
  //   THEN (?)                                                                     2 steps
  //   At once ○ [Small Chest] appears  (Drops in)  · also when [Eye Switch] is hit  [⧉] [×] [⋯]
  //              ↳ then: Ambush (when it is opened)                                          (a follow-on: a link line, never inside the timeline)
  //           ⊕                                                                              (between two steps: a "+" on hover or focus, a step at that time)
  //   +2 s    ● [Switch Gate] closes  (Permanent)
  //          + Step
  // (only a rule at the top since 2026-12-02: a follow-on is a rule of its own, buildRules; the old nesting of buildStories is never drawn on the page)
  // a story's own name (changes.storyNameOf: the mod's, this map's; a design decision, 2026-11-25)
  // (since 2026-12-02 the name is the rule's own, kept with it: logicrules.js. A draft of this browser has none yet)
  function storyName(st) { return st && st.name ? st.name : null; }
  // A RULE'S TITLE (decision 1): the user's name; else its first trigger as a short sentence, "+2" when it has more
  function autoTitle(when) {
    const ts = when.terms;
    if (!ts.length) return "Nothing sets it off";
    const more = ts.length - 1;
    return `${cap(termWords(ts[0]))}${more > 0 ? ` +${more}` : ""}`;
  }
  const titleOf = (st) => storyName(st) || autoTitle(st.when);
  function renameAt(st, look, titleEl) {
    if (ro() || !titleEl.isConnected) return;
    const was = look.name || "";
    const inp = h("input.z-input.st-name", { type: "text", value: was, maxlength: "80", spellcheck: "false", placeholder: look.say, "aria-label": "Rule name", "data-k": "story-name" });
    let done = false;
    const finish = (save) => {
      if (done) return;
      done = true;
      const v = inp.value.replace(/\s+/g, " ").trim();
      if (inp.isConnected) inp.replaceWith(titleEl);
      if (save && v !== was && st.id && changes.setRuleName) changes.setRuleName(st.id, v);      // (one undo step; blank: its first trigger's words again)
    };
    inp.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); finish(true); } else if (e.key === "Escape") { e.preventDefault(); finish(false); } });
    inp.addEventListener("blur", () => finish(true));
    inp.addEventListener("click", (e) => e.stopPropagation());
    titleEl.replaceWith(inp);
    inp.focus();
    inp.select();
  }
  const plural2 = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  function storyEl(st, look) {
    const open = isOpenSt(st);
    const t0 = st.when.terms[0] || { kind: "load" };
    const el = h(`section.st-story.top.lg-card${st.draft ? ".draft" : ""}${open ? "" : ".folded"}`, { "data-k": "story", "data-key": st.key, role: "listitem",
      style: `--kc:${kindColor(t0.kind)}` });
    const kidSlots = [];      // (no rule is drawn inside another since 2026-12-02: kept empty for drawTree)
    const fold = h("button.lg-ibtn.st-fold", { type: "button", title: open ? "Fold" : "Open", "aria-label": open ? "Fold" : "Open", "aria-expanded": String(open), "data-k": "story-fold",
      onclick: (e) => { e.stopPropagation(); setOpen(st, !open); paint(); } }, wiEl("chevron"));
    if (st.draft) fold.disabled = true;      // (a draft has nothing to fold away)
    const more = h("button.lg-ibtn.st-dots", { type: "button", title: "More", "aria-label": "More", "data-k": "story-more-menu" }, "⋯");
    let rename = null;
    more.onclick = (e) => { e.stopPropagation(); storyMenu(more, st, rename); };
    // THE HEAD: the title once (the user's name, else its first trigger in words), under it one quiet line: its When in full when that says more, "Follows …"
    // for a follow-on (a link back), else how many steps
    const title = h(`span.st-title${look.name ? "" : ".auto"}`, { "data-k": "story-title", title: look.name ? `${look.name}\n${look.say}` : look.say }, look.name || look.auto);
    const canName = !ro() && !!changes.setRuleName && !!st.id, ren = canName ? h("button.lg-ibtn.st-ren", { type: "button", title: "Rename (F2)", "aria-label": "Rename", "data-k": "story-rename" }, wiEl("pencil")) : null;
    if (canName) { rename = () => renameAt(st, look, title); ren.onclick = (e) => { e.stopPropagation(); rename(); }; }
    // (open, how many steps is said by Then's own heading: not twice)
    const subWords = look.name || st.when.terms.length > 1 ? look.say : st.draft ? "Nothing happens yet" : open ? "" : plural2(look.count, "step", "steps");
    const sub = st.follows && look.follows
      ? h("button.st-sub2.st-follows", { type: "button", "data-k": "story-follows", "data-key": st.follows.story.key, title: `Go to “${look.follows}”`, onclick: (e) => { e.stopPropagation(); goRule(st.follows.story.key); } },
        h("span.st-lk", "Follows"), h("span.st-ln", `“${look.follows}”`))
      : subWords ? h("span.st-sub2", { title: subWords }, subWords) : null;
    const see = host && host.see ? h("button.lg-btn.sm.st-see", { type: "button", "data-k": "logic-see", title: "Steps the page aside: its objects selected in 3D, only its lines drawn. Back brings you here",
      onclick: (e) => { e.stopPropagation(); host.see(st.key); } }, wiEl("eye"), h("span.st-seet", "See in 3D")) : null;
    if (see && ![...objectsOf(st)].some((x) => obj(x))) see.disabled = true;
    const top = h("div.st-top", { "data-k": "story-top" }, h("span.st-kic", wiEl(t0.kind)), h("div.st-tname", title, sub), ren, see, more, fold);
    if (!st.draft) top.onclick = (e) => { if (!e.target.closest("button, input, .st-chip")) { setOpen(st, !open); paint(); } };
    el.append(top);
    if (!open) {
      const sum = h("div.st-sum", sumEls(st, look));
      sum.onclick = () => { setOpen(st, true); paint(); };
      el.append(sum);
      return { el, kidSlots };
    }
    // WHEN: a line per trigger; two or more: ONE join control, in words, beside the heading ("When all of these" / "When any of these")
    const J = st.when.join, lab = h("div.st-lab", h("span.st-labt", wiEl("foe_stun"), "When"));
    if (st.when.terms.length > 1) {
      const say = J === "any" ? "any of these" : "all of these";
      const flip = () => rewhen(st, { terms: st.when.terms, join: J === "any" ? "all" : "any" }, J === "any" ? "Needs all of them" : "Needs any one");
      lab.append(ro() ? h("span.st-joinw", say) : h("button.st-joinw", { type: "button", "data-k": "story-join", "data-j": J, "aria-label": `When ${say}. Click: ${J === "any" ? "all of these" : "any of these"}`,
        title: J === "any" ? "Any one of them sets it off. Click: it waits for all of them" : "It waits for all of them. Click: any one of them is enough", onclick: flip }, h("span", say), wiEl("loop")));
    }
    lab.append(helpMark("What sets the rule off. Two or more: “all of these” waits for every one, “any of these” needs one. Click a name: everything that object does."));
    const sec = h("div.st-head.st-sec.st-when", { "data-k": "story-when" }, lab, whenEl(st, true));
    if (!ro()) {
      const b = h("button.st-add.st-addw", { type: "button", title: "Add triggers: tick one or several", "aria-label": "Add trigger", "data-k": "story-also" }, wiEl("plus"), "Trigger");
      b.onclick = (e) => { e.stopPropagation(); alsoMenu(b, st); };
      sec.append(h("div.st-addrow", b));
    }
    el.append(sec);
    // THEN: the timeline
    const rows = h("div.st-rows");
    rows.append(h("div.st-lab", h("span.st-labt", wiEl("arrow"), "Then"), helpMark("What happens, in time order. Each time is counted from the trigger: click it to change it. Between two steps a + adds one at that time."),
      h("span.st-grow"), st.rows.length ? h("span.st-count", plural2(st.rows.length, "step", "steps")) : null));
    const nr = st.rows.length;
    st.rows.forEach((r, i) => {
      const rb = rowEl(st, r, look.tags[i], look.notes[i]);
      if (i === 0) rb.classList.add("first");
      if (i === nr - 1) rb.classList.add("last");
      if (i > 0 && !ro()) rb.prepend(insEl(st, i));
      rows.append(rb);
    });
    if (st.draft) rows.append(h("div.st-hint", "Nothing happens yet. + Step: what it sets off."));
    el.append(rows);
    if (!ro()) {
      const add = h(`button.st-add${st.draft ? ".go" : ""}`, { type: "button", "data-k": "story-then", title: "Add a step: an object, a cutscene, a sound or something for Link" }, wiEl("plus"), "Step");
      add.onclick = () => thenMenu(add, st);
      el.append(h("div.st-foot", add));
    }
    return { el, kidSlots };
  }
  // "+" BETWEEN TWO STEPS (the study's 7.2): on the line, shown on hover or keyboard focus; the new step takes the time of the step above (it happens with it)
  // and its time is then focused, so a number can be typed at once
  function insEl(st, i) {
    const at = st.rows[i - 1] ? st.rows[i - 1].t || 0 : 0;
    const b = h("button.st-ins", { type: "button", "data-k": "logic-insert", "data-at": String(at), title: `Add a step here, ${fmtRail(at).toLowerCase()}`, "aria-label": `Add a step ${fmtRail(at).toLowerCase()}` }, wiEl("plus"));
    b.onclick = (e) => { e.stopPropagation(); thenMenu(b, st, at); };
    return b;
  }
  // a folded story in one line: → what it sets off first (its icon and words), and how many more
  function sumEls(st, look) {
    const r = st.rows.find((x) => x.type === "slot") || st.rows[0];
    if (!r) return [h("span.st-sub", "Nothing happens yet")];
    const ic = r.type === "slot" ? fxOf(r.then) : { icon: r.type === "sound" ? (r.steps || []).some(isAct) ? actIcon((r.steps || []).find(isAct)) : "sound" : "camera" };
    const txt = r.type === "slot" ? (r.then === "teleport" ? `Link teleports to ${r.targets.map(nm).join(", ")}` : cap(rowText(r))) : r.type === "sound" ? cap(rowText(r)) || "Sounds" : "Cutscene";
    const more = look.count - 1;
    return [h("span.st-arrow", wiEl("arrow")), h(`span.st-ic${ic.off ? ".off" : ""}`, wiEl(ic.icon)), h("span.st-stxt", { title: txt }, txt), more > 0 ? h("span.st-more", `+${more}`) : null];
  }
  // the When: its sources as chips, joined; a click on the join word turns ALL / ANY; on a kind word picks another kind.
  // `lines`: a story at the top, each group of Triggers on a line of its own with its kind's icon (the join word starts the next line)
  function whenEl(st, lines = false) {
    const box = h(lines ? "div.st-whens" : "span.st-cond"), w = st.when, J = w.join, it = itOf(st);
    const joinBtn = () => (ro() ? word(J === "any" ? "or" : "and")
      : h(`button.st-join.${J}`, { type: "button", "data-k": "story-join", title: J === "any" ? "Any one of them sets it off. Click: all of them" : "All of them are needed. Click: any one",
        onclick: () => rewhen(st, { terms: w.terms, join: J === "any" ? "all" : "any" }, J === "any" ? "Needs all of them" : "Needs any one") }, J === "any" ? "or" : "and"));
    // (consecutive single-object Whens of one kind read as one group: "[A], [B] or [C] is defeated")
    const groups = [];
    for (const t of w.terms) {
      const g = groups[groups.length - 1];
      if (!lines && g && !NO_PIECE.has(t.kind) && g.kind === t.kind && (g.terms[0].flag || null) === (t.flag || null) && t.on.length === 1 && g.single) g.terms.push(t);
      else groups.push({ kind: t.kind, terms: [t], single: !NO_PIECE.has(t.kind) && t.on.length === 1 });
    }
    const rmSrc = (t, x) => () => {
      const terms = w.terms.flatMap((u) => (u !== t ? [u] : u.on.length > 1 ? [{ ...u, on: u.on.filter((y) => y !== x) }] : []));
      if (!terms.length) { removeStory(st); return; }
      rewhen(st, normWhen(terms, J), `Take ${nm(x)} off`);
    };
    // (a missing trigger's "Pick another": the picker, then the rule's When with the picked in its place, one undo step)
    const swapSrc = (b, t, x) => picker(b, { mode: "when", title: "Pick another", tabs: false, keep: new Set(w.terms.flatMap((u) => u.on)), join: J, done: (terms) => {
      const rest = w.terms.flatMap((u) => (u !== t ? [u] : u.on.length > 1 ? [{ ...u, on: u.on.filter((y) => y !== x) }] : []));
      rewhen(st, normWhen([...rest, ...terms], J), "Pick another");
    } });
    groups.forEach((g, gi) => {
      let tgt = box;
      if (lines) {
        // (a line: the join word in a column of its own, a plain word: the one control that changes it is beside the heading, decision 2)
        tgt = h("span.st-wt");
        box.append(h("div.st-wl", { "data-k": "story-when-line" }, h("span.st-wj", gi ? (J === "any" ? "or" : "and") : ""), tgt));
      } else if (gi) tgt.append(joinBtn());
      const t0 = g.terms[0], type = (obj(t0.on[0]) || {}).type;
      const kindBtn = (txt) => {
        if (ro() || NO_PIECE.has(g.kind)) return word(txt);
        const b = h("button.st-kind", { type: "button", "data-k": "story-kind", title: "What it does: click for another" }, txt);
        b.onclick = () => kindMenu(b, t0.on[0], (k) => rewhen(st, normWhen(w.terms.map((u) => (g.terms.includes(u) ? { ...u, kind: k, flag: foeStart(k, u.on) } : u)), J), "Trigger kind"), g.kind, g.terms.flatMap((u) => u.on));
        return b;
      };
      if (g.kind === "load") { tgt.append(h("span.st-src.load", wiEl("load"), "Link enters the area")); return; }
      if (g.kind === "talk") {
        // (your person placed here: hovering the chip outlines them, as an object's chip does)
        const w0 = String(t0.who || ""), at = w0 && !w0.startsWith(GAME_WHO) ? (editor.objects.all() || []).find((o) => o && !o.ghost && String(o.character || "") === w0) : null;
        tgt.append(word("Link has talked to"), h("span.st-chip.person", { title: personName(t0.who), ...(at ? { "data-h": at.hash } : {}) }, h("span.st-cn", personName(t0.who))));
        return;
      }
      if (g.kind === "flag") {
        // (a game flag in the player's words, its file name on hover; your own flag as you typed it)
        const l = flagSay(t0.flag);
        if (!l) storyFlags();
        const say = t0.not ? "is not set" : "is set";
        const turn = ro() ? word(say) : h("button.st-kind", { type: "button", "data-k": "story-flag-turn", title: t0.not ? "While it is not set. Click: while it is set" : "Once it is set. Click: while it is not set",
          onclick: () => rewhen(st, normWhen(w.terms.map((u) => (u === t0 ? { ...u, not: !u.not } : u)), J), t0.not ? "Flag is set" : "Flag is not set") }, say);
        tgt.append(word(l ? "the flag" : "flag"), h(l ? "span.st-chip.flag" : "span.st-chip.flag.raw", { title: t0.flag }, h("span.st-cn", l || t0.flag)), turn);
        return;
      }
      if (g.kind === "check") { tgt.append(checkEl(st, t0)); return; }
      if (g.kind === "near") tgt.append(kindBtn("Link enters"));
      else if (g.kind === "door") tgt.append(kindBtn("Link goes through"));
      const objs = g.terms.flatMap((t) => t.on.map((x) => ({ t, x })));
      const inner = !g.single && t0.on.length > 1 ? (t0.needs === "any" ? "or" : "and") : null;      // (a mixed When: its own join inside, kept as it is)
      objs.forEach(({ t, x }, i) => {
        if (i) tgt.append(inner ? word(inner) : i === objs.length - 1 ? (lines ? word(J === "any" ? "or" : "and") : joinBtn()) : word(","));
        tgt.append(chip(x, { rm: rmSrc(t, x), ...(x === it ? { say: "it", cls: ".it" } : {}),
          fix: { off: rmSrc(t, x), swap: (b) => swapSrc(b, t, x) } }));
      });
      const many = objs.length > 1 && (inner || J) === "all";
      if (FOE_DETAIL.has(g.kind)) tgt.append(...foeEls(st, g, many, kindBtn));
      else if (REPORT.has(g.kind)) tgt.append(kindBtn(foeDid(g.kind, null, many)));
      else if (g.kind !== "near" && g.kind !== "door") tgt.append(kindBtn(`${many ? "are" : "is"} ${didWord(g.kind, type)}`));
    });
    return box;
  }
  // Link's state in words: a count is a number to change in place ("Link has fewer than [3] hearts"); a click on the words picks another check or turns it round
  function checkEl(st, t) {
    const w = st.when, c = parseCheck(t.flag), say = checkSay(t.flag, t.not);
    const el = h("span.st-src.check", { "data-k": "story-check" }, wiEl("check"));
    const re = (spec, not, label) => rewhen(st, normWhen(w.terms.map((u) => (u === t ? { ...u, flag: spec, not: !!not } : u)), w.join), label);
    if (!c) { el.append(h("span.st-ctext", say)); return el; }      // (a check this editor doesn't know: said as kept, left alone)
    const words = (txt) => {
      if (ro()) return h("span.st-ctext", txt);
      const b = h("button.st-kind.st-ck", { type: "button", "data-k": "story-check-pick", title: "Click: another check, or turned round" }, txt);
      b.onclick = () => checkPick(b, (spec) => re(spec, parseCheck(spec).k === c.k ? t.not : false, "Link's state"), t, () => re(t.flag, !t.not, "Turned round"));
      return b;
    };
    if (!(c.k in COUNTS)) { el.append(words(say)); return el; }
    const [lo, hi] = COUNTS[c.k], at = say.indexOf(` ${c.v} `);
    const before = say.slice(0, at), after = say.slice(at + String(c.v).length + 2);
    const inp = h("input.z-input.st-num.st-cnum", { type: "number", min: String(lo), max: String(hi), step: "1", value: String(c.v), disabled: ro(), "data-k": "story-check-n",
      "aria-label": `How many (${lo} to ${hi})`, title: `${lo} to ${hi}` });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") inp.blur(); else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); inp.value = String(c.v); inp.blur(); } });
    inp.addEventListener("change", () => {
      const x = Number(inp.value);
      if (inp.value === "" || !Number.isFinite(x)) { inp.value = String(c.v); return; }
      const spec = withCount(t.flag, x);
      if (spec === t.flag) { inp.value = String(c.v); return; }
      re(spec, t.not, "How many");
    });
    el.append(words(before), inp, h("span.st-ctext", after));
    return el;
  }
  // AN ENEMY WHEN'S DETAIL in the story (oot/enemywhen.py DETAIL): low health's percent a number in place ("falls below [30]% health"), the attack and the reaction a
  // click that picks another (its menu greys what this kind can't: /api/triggers `enemies`). With none (an older wire): its card's choice, said so
  function foeEls(st, g, many, kindBtn) {
    const w = st.when, t0 = g.terms[0], re = (flag, label) => rewhen(st, normWhen(w.terms.map((u) => (g.terms.includes(u) ? { ...u, flag } : u)), w.join), label);
    if (g.kind === "foe_low") {
      const v = pctOf(t0.flag);
      if (v === null) {
        const b = ro() ? word("(its card's)") : h("button.st-tag", { type: "button", "data-k": "story-foe-pct-card", title: "The level set on its card. Click: a percent of its health" }, "its card's");
        if (!ro()) b.onclick = () => numMenu(b, "Below what health?", { min: PCT[0], max: PCT[1], value: PCT[2], unit: "%", whole: true }, (n) => re(pctFlag(n), "Low health"));
        return [kindBtn(foeDid("foe_low", null, many)), b];
      }
      const inp = h("input.z-input.st-num.st-cnum", { type: "number", min: String(PCT[0]), max: String(PCT[1]), step: "1", value: String(v), disabled: ro(), "data-k": "story-foe-pct",
        "aria-label": `Health, percent (${PCT[0]} to ${PCT[1]})`, title: `${PCT[0]} to ${PCT[1]}% of its full health` });
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") inp.blur(); else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); inp.value = String(v); inp.blur(); } });
      inp.addEventListener("change", () => {
        const x = Number(inp.value);
        if (inp.value === "" || !Number.isFinite(x)) { inp.value = String(v); return; }
        const f = pctFlag(x);
        if (f === t0.flag) { inp.value = String(pctOf(f)); return; }
        re(f, "Low health");
      });
      return [kindBtn(many ? "fall below" : "falls below"), inp, word("% health")];
    }
    // the attack, the reaction: one button with the words, its menu the choices and "Something else…" (the kind)
    const types = g.terms.flatMap((u) => u.on).map((x) => obj(x)).filter(Boolean);
    const txt = foeDid(g.kind, t0.flag, many);
    if (ro()) return [word(txt)];
    const b = h("button.st-kind", { type: "button", "data-k": g.kind === "foe_by" ? "story-foe-by" : "story-foe-react", title: "Click: another" }, txt);
    b.onclick = () => openMenu(b, (box) => {
      if (g.kind === "foe_by") {
        box.append(menuHead("Hit by"));
        box.append(menuItem(h("span.st-mi", h("span.st-cn", "The attack set on its card")), () => { if (t0.flag) re(null, "Hit by"); }, { on: !t0.flag }));
        for (const [k, l] of Object.entries(BY)) box.append(menuItem(h("span.st-mi", h("span.st-cn", l)), () => { if (k !== t0.flag) re(k, "Hit by"); }, { on: k === t0.flag }));
      } else {
        box.append(menuHead(types.length > 1 ? "When they…" : "When it…"));
        for (const [k, l] of Object.entries(REACTS)) {
          const has = types.every((a) => (B.reactsOf ? B.reactsOf(a) : []).includes(k));
          const it = menuItem(h("span.st-mi", h("span.st-cn", many ? plural(l) : l)), () => { if (has && k !== t0.flag) re(k, "Reacts"); }, { on: k === t0.flag, title: has ? "" : `${types.length > 1 ? "Not all of them do" : "It never does"} this (the game's files say so)` });
          if (!has) it.disabled = true;
          box.append(it);
        }
      }
      box.append(menuHead("Or"));
      box.append(menuItem(h("span.st-mi", wiEl("loop"), h("span.st-cn", "Something else…")), () => {
        const x = t0.on[0];
        kindMenu(anyAnchor(b), x, (k) => rewhen(st, normWhen(w.terms.map((u) => (g.terms.includes(u) ? { ...u, kind: k, flag: foeStart(k, u.on) } : u)), w.join), "Trigger kind"), g.kind, g.terms.flatMap((u) => u.on));
      }));
    }, { cls: "st-menu" });
    return [b];
  }
  // the detail a new enemy When starts with: low health at half, the first reaction they all have; the attack: its card's (none). null for any other kind
  function foeStart(kind, on) {
    if (kind === "foe_low") return pctFlag(PCT[2]);
    if (kind !== "foe_react") return null;
    const as = (on || []).map((x) => obj(x)).filter(Boolean);
    return Object.keys(REACTS).find((k) => as.length && as.every((a) => (B.reactsOf ? B.reactsOf(a) : []).includes(k))) || null;
  }
  // ALSO WHEN, on the step (decision 2): "[Switch Gate] opens · also when [Eye Switch] is hit"; "only if also" when its effect waits for all of them. Each extra
  // cause's chip has its ×; "+ also when" opens the picker for more (alsoPick). A word flips Also / Only if (refused in plain words where the game can't hold it)
  function alsoEls(st, r) {
    const out = [], ex = r.extra || [];
    if (ex.length) {
      const any = r.join !== "all", lab = any ? "also when" : "only if also";
      const flip = ro() ? h("span.st-alsow", lab) : h("button.st-alsow", { type: "button", "data-k": "story-also-mode", title: any ? "Any one of them sets it off. Click: only if all of them" : "It waits for all of them. Click: any one of them",
        onclick: () => { const mode = any ? "all" : "any", why = alsoWhy(st, mode); if (why) { toast(why, "warn", { ms: 9000 }); return; } ruleStep(st, any ? "Only if also" : "Also when", () => { let ok = false; for (const it of r.items) if (it.type === "slot" && changes.slotNeeds) ok = !!changes.slotNeeds(it.target, it.then, mode, amtOpt(it.then, it.amount)) || ok; return ok; }); } }, lab);
      const box = h("span.st-also", { "data-k": "story-also-when" }, h("span.st-dot2", "·"), flip);
      ex.forEach((t, i) => { if (i) box.append(word(any ? "or" : "and")); box.append(...extraEls(st, r, t)); });
      out.push(box);
    }
    if (!ro() && r.type === "slot") {
      const b = h("button.st-alsoadd", { type: "button", "data-k": "story-also-step", title: "Another cause for this step only: it also happens when…", "aria-label": "Also when" }, wiEl("plus"), ex.length ? "" : "also when");
      b.onclick = (e) => { e.stopPropagation(); alsoPick(b, st, r); };
      out.push(b);
    }
    return out;
  }
  function extraEls(st, r, t) {
    const rm = (x) => () => dropExtra(st, r, t, x);
    if (NO_PIECE.has(t.kind)) {
      const el = h("span.st-src.extra", termWords(t));
      if (!ro()) el.append(h("button.st-cx", { type: "button", title: "Take it off", "aria-label": "Take it off", "data-k": "story-extra-x", onclick: (e) => { e.stopPropagation(); rm(null)(); } }, wiEl("x")));
      return [el];
    }
    const many = t.on.length > 1 && t.needs !== "any", type = (obj(t.on[0]) || {}).type, out = [];
    if (t.kind === "near") out.push(word("Link enters"));
    else if (t.kind === "door") out.push(word("Link goes through"));
    t.on.forEach((x, i) => { if (i) out.push(word(i === t.on.length - 1 ? (t.needs === "any" ? "or" : "and") : ",")); out.push(chip(x, { rm: rm(x) })); });
    if (REPORT.has(t.kind)) out.push(word(foeDid(t.kind, t.flag, many)));
    else if (t.kind !== "near" && t.kind !== "door") out.push(word(`${many ? "are" : "is"} ${didWord(t.kind, type)}`));
    return out;
  }
  // + also when: what else sets this step off (an object, picked in 3D or found; a talk, a flag, Link's state). Its join: the rule's when it has two or more
  // triggers of its own, else "any" (also when)
  function alsoPick(anchor, st, r) {
    const mode = st.when.terms.length > 1 ? st.when.join : r.extra && r.extra.length ? r.join : "any";
    const keep = new Set([...st.when.terms, ...(r.extra || [])].flatMap((t) => t.on));
    picker(anchor, { mode: "when", title: mode === "any" ? "Also when" : "Only if also", keep, join: mode, done: (terms) => alsoStep(st, r, terms, mode),
      onLink: (a) => linkMenu(a, (t) => alsoStep(st, r, [t], mode), true) });
  }
  // (a link to another rule: the Logic page picks it)
  function goRule(key) { flashKey = key; if (host && host.pick) host.pick(key); else queue(); }
  // ONE STEP (a design decision, 2026-12-02): its time on the rail, a dot on the line, one sentence ("[Small Chest] appears (Drops in) · also when [Eye Switch] is
  // hit"), its tools at the end (Same for others, Take off, More: shown on the line's hover or focus); under it its notes and its follow-ons' link lines
  function rowEl(st, r, tags, notes) {
    const el = h(`div.st-row.${r.type}${r.t ? ".wait" : ""}`, { "data-k": "story-row", "data-then": r.then || r.type });
    el.append(timeEl(st, r), h("span.st-dot", { "aria-hidden": "true" }));
    const say = h("div.st-say");
    if (r.type === "slot") {
      const many = r.targets.length;
      const verb = ro() ? word(sayOf(r.then, many, r.how)) : h("button.st-verb", { type: "button", "data-k": "story-verb", title: "What happens: click for another" }, sayOf(r.then, many, r.how));
      if (!ro()) verb.onclick = () => verbMenu(verb, st, r);
      // (a missing object: its fix beside it, take it off this step or pick another that does the same, one undo step)
      const tchip = (x) => chip(x, { rm: () => dropRow(st, r, x), fix: { off: () => dropRow(st, r, x), swap: (b) => swapTarget(b, st, r, x) } });
      // (several objects: "A, B and C"; more than four: the first three and "+N more", which opens the rest in place)
      const chips = () => {
        const xs = r.targets, cut = xs.length > 4 && !openMany.has(`${st.key}|${r.then}|${xs[0]}`), shown = cut ? xs.slice(0, 3) : xs, out = [];
        shown.forEach((x, i) => { if (i) out.push(word(i === shown.length - 1 && !cut ? "and" : ",")); out.push(tchip(x)); });
        if (cut) out.push(h("button.st-manyb", { type: "button", "data-k": "story-many", title: xs.slice(3).map(nm).join(", "), onclick: (e) => { e.stopPropagation(); openMany.add(`${st.key}|${r.then}|${xs[0]}`); stamp = null; paint(); } }, `+${xs.length - 3} more`));
        return out;
      };
      if (r.then === "teleport") say.append(word("Link teleports to"), ...chips());
      else if (ORDER_NUM.has(r.then)) say.append(...chips(), ...amountEls(st, r));
      else say.append(...chips(), verb);
      for (const t of tags) say.append(h(`button.st-tag.st-opt${t.on ? ".on" : ""}`, { type: "button", "data-k": t.k, title: t.title, disabled: ro(), onclick: t.fn }, t.txt));
    } else if (r.type === "cut") {
      const open = !!folds[`cut:${r.id}`];
      const tog = h("button.st-verb.st-cut", { type: "button", "data-k": "story-cut-open", "aria-expanded": String(open), title: open ? "Fold its shots away" : "Open: its shots, waits and sounds" }, "Cutscene", wiEl("chevron"));
      tog.onclick = () => { if (folds[`cut:${r.id}`]) delete folds[`cut:${r.id}`]; else folds[`cut:${r.id}`] = true; saveFolds(); paint(); };
      say.append(h("span.st-ic", wiEl("camera")), tog, h("span.st-sub", `${fmtLen(r.steps)}`), repeatTag(st, r));
    } else if (r.type === "sound") {
      // (its quick steps in order, a wait between two said as "then 2 s"; only sounds: "[Puzzle jingle] plays")
      const steps = r.steps || [], first = steps.findIndex(isQuick), q = steps.filter(isQuick), sounds = q.every((x) => !isAct(x));
      if (sounds) say.append(h("span.st-ic", wiEl("sound")));      // (things done at once: each chip has its own icon)
      steps.forEach((x, i) => {
        if (i < first) return;
        if ("wait" in x) say.append(h("span.st-sub", `then ${fmtT(x.wait)}`));
        else say.append(isAct(x) ? actBtn(r, i, x) : soundBtn(r, i, x));
      });
      if (sounds) say.append(word(q.length > 1 ? "play" : "plays"));
      say.append(repeatTag(st, r));
    } else {
      const open = h("button.lg-btn.sm", { type: "button", "data-k": "story-studio-open", onclick: () => { if (changes.cutStudioPanel && changes.cutStudioPanel.open) changes.cutStudioPanel.open(r.id); } }, "Open");
      say.append(h("span.st-ic", wiEl("camera")), word("Cut Studio cutscene"), open);
    }
    if (r.type === "slot" || r.type === "cut" || r.type === "sound") say.append(...alsoEls(st, r));
    el.append(say);
    const tools = h("span.st-tools");
    if (!ro() && r.type === "slot" && r.then !== "teleport") {
      const same = h("button.lg-ibtn.sm.st-same", { type: "button", title: "Same for others: more objects that do this, at the same time", "aria-label": "Same for others", "data-k": "story-same" }, wiEl("copy"));
      same.onclick = (e) => { e.stopPropagation(); sameFor(same, st, r); };
      tools.append(same);
    }
    if (!ro()) {
      tools.append(h("button.lg-ibtn.sm.st-rowx", { type: "button", title: "Take this step off (its objects stay)", "aria-label": "Take this step off", "data-k": "story-row-x", onclick: (e) => { e.stopPropagation(); dropRow(st, r); } }, wiEl("x")));
      const more = h("button.lg-ibtn.sm.st-dots", { type: "button", title: "More", "aria-label": "More", "data-k": "story-row-menu" }, "⋯");
      more.onclick = () => rowMenu(more, st, r);
      tools.append(more);
    }
    if (tools.childNodes.length) el.append(tools);
    const frag = h("div.st-rowbox", el);
    if (r.type === "cut" && folds[`cut:${r.id}`]) frag.append(stepsEl(st, r));
    // (a trigger of the rule's that this step lacks, taken off elsewhere: said at the spot, with its fix)
    if ((r.missing || []).length && st.kept) {
      const fix = ro() ? null : h("button.lg-btn.sm", { type: "button", "data-k": "story-fix-missing", title: "Put the rule's trigger back on this step (Undo takes it off again)", onclick: () => fixMissing(st, r) }, "Put it back");
      frag.append(h("div.st-notes", h("div.st-note.bad", { "data-k": "slot-missing" }, h("span.st-ntxt", { title: "Taken off this step elsewhere: the rest of the rule still waits for it." }, `Not when ${whenSay({ terms: r.missing, join: st.when.join })}`), fix)));
    }
    // FOLLOW-ONS (decision 3): the rules that start from what this step makes, one quiet link line each; a click goes there
    for (const L of r.leads || []) {
      const how = L.when.terms.find((t) => t.on.some((x) => (r.targets || []).includes(x)));
      const w = how ? kindItem(how.kind, (obj(how.on[0]) || {}).type).replace(/^(?!Link )./, (c) => c.toLowerCase()) : "";
      frag.append(h("button.st-link", { type: "button", "data-k": "story-link", "data-key": L.key, title: `Go to “${titleOf(L)}”`, onclick: () => goRule(L.key) },
        h("span.st-lk", "↳ then:"), h("span.st-ln", titleOf(L)), w && L.name ? h("span.st-lw", `(when ${/^Link /.test(w) ? w : `it ${w}`})`) : null));      // (an unnamed one's title says it already)
    }
    // (a warning: its words in the warning colour, a ! card says why)
    if (notes.length) frag.append(h("div.st-notes", ...notes.map((n) => h("div.st-note", { "data-k": n.k }, helpMark(n.title, "warn"), h("span.st-ntxt", { title: n.text }, n.text)))));
    return frag;
  }
  // (one step of many objects shown whole: the cards' "+N more" opened, kept for this visit)
  const openMany = new Set();
  // a missing object of a step: another that can do the same picked in its place (its time and options kept), one undo step
  function swapTarget(b, st, r, x) {
    const o = r.items.find((it) => it.target !== x) ? slotOpts(r.items.find((it) => it.target !== x).target, r.then, r.amount) : null;
    picker(b, { mode: "then", title: "Pick another", same: { then: r.then }, tabs: false, keep: new Set(r.targets), done: (xs) => {
      step("Pick another", () => { const ok = addSteps(st, xs, r.then, r.amount, o || { wait: r.wait || null, remember: null, stays: null, camera: false, cameraLead: null, scene: true }); if (ok) dropSlots(st, r.items.filter((it) => it.target === x)); return ok; });
    } });
  }
  // an order's amount in place ("takes [3] damage", "has its health set to [5] of 8": the "of" its full life, read from its files when all its objects share it)
  function amountEls(st, r) {
    const many = r.targets.length > 1, [pre, post] = orderSay(r.then, "\u0000", many).split("\u0000"), v = r.amount || AMT(r.then)[0], [lo, hi] = AMT(r.then), ch = r.then === CHANNEL_THEN;
    const verb = ro() ? word(pre.trim()) : h("button.st-verb", { type: "button", "data-k": "story-verb", title: "What happens: click for another" }, pre.trim());
    if (!ro()) verb.onclick = () => verbMenu(verb, st, r);
    const inp = h("input.z-input.st-num.st-cnum", { type: "number", min: String(lo), max: String(hi), step: "1", value: String(v), disabled: ro(), "data-k": "story-amount",
      "aria-label": ch ? `TP Channel (${lo} to ${hi})` : `How much (${lo} to ${hi})`, title: ch ? "The channel it leads to from then on" : "In its own health units" });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") inp.blur(); else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); inp.value = String(v); inp.blur(); } });
    inp.addEventListener("change", () => {
      const x = Math.round(Number(inp.value));
      if (inp.value === "" || !Number.isFinite(x) || x < lo || x > hi) { inp.value = String(v); toast(ch ? `A TP Channel from ${lo} to ${hi}.` : `An amount from ${lo} to ${hi}.`, "warn", { ms: 4000 }); return; }
      if (x === v) return;
      setAmount(st, r, x);
    });
    const lives = ch ? [] : [...new Set(r.targets.map((x) => (B.lifeOf ? B.lifeOf(obj(x)) : null)))], life = lives.length === 1 ? lives[0] : null;
    const out = [verb, inp];
    if (post.trim()) out.push(word(post.trim()));
    if (life) out.push(h("span.st-sub", { "data-k": "story-amount-of", title: "Its full health, from its files" }, `of ${life}`));
    return out;
  }
  function setAmount(st, r, v) {
    return ruleStep(st, `${cap(orderSay(r.then, v, r.targets.length > 1))}`, () => { let ok = false; for (const it of r.items) ok = !!changes.slotAmount(it.target, it.then, v, { was: it.amount }) || ok; return ok; });
  }
  const fmtLen = (steps) => { const n = (steps || []).filter((s) => "look" in s).length; return `${n} ${n === 1 ? "shot" : "shots"}, ${fmtT(shotTimes(steps || []).end).replace("at once", "0 s")}`; };
  function timeEl(st, r) {
    const can = !ro() && ((r.type === "slot" && WAIT_OK.has(r.then)) || r.type === "sound");
    const cam = r.type === "slot" && r.lead;
    const title = cam ? `After the camera: it gets there at ${fmtT(r.lead.at)}${r.wait ? `, then ${fmtT(r.wait)} more` : ""}` : r.type === "cut" || r.type === "studio" ? "It starts at once" : r.t ? `${fmtAfter(r.t)}, counted from the trigger` : "At once, as the trigger happens";
    const z = !r.t && !cam ? ".zero" : "";      // (at once: quieter than a wait, still readable)
    const el = can ? h(`button.st-time${z}`, { type: "button", "data-k": "story-time", title: `${title}. Click to change` }) : h(`span.st-time${z}`, { title });
    if (cam) el.append(h("span.st-tcam", wiEl("camera")));
    // (the rail's words, "At once", "+2 s": one piece, never broken over two lines)
    el.append(h("span.st-tw", fmtRail(r.t)));
    if (can) el.onclick = () => editTime(el, st, r);
    return el;
  }
  function editTime(btn, st, r) {
    const now = r.type === "sound" ? leadWait(r.steps) : r.wait || 0;
    const inp = h("input.z-input.st-tin", { type: "number", min: "0", max: String(WAIT[1]), step: "0.5", value: String(now), "data-k": "story-time-in", "aria-label": r.lead ? "Seconds after the camera gets there" : "Seconds after the When" });
    const wrap = h("span.st-tedit", inp, h("span.st-tu", r.lead ? "s after cam" : "s"));
    let done = false;
    const end = (save) => {
      if (done) return;
      done = true;
      const v = Number(inp.value);
      if (save && inp.value !== "" && Number.isFinite(v) && v >= 0) {
        const nv = v < WAIT[0] ? null : Math.round(Math.min(WAIT[1], v) * 10) / 10;
        if ((nv || 0) !== now) setTime(st, r, nv);
        else paint();
      } else paint();
    };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); end(true); } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); end(false); } });
    inp.addEventListener("blur", () => end(true));
    btn.replaceWith(wrap);
    inp.focus();
    inp.select();
  }
  function setTime(st, r, v) {
    if (r.type === "sound") {
      const rest = r.steps.slice(r.steps.findIndex((s) => !("wait" in s)));
      return setSteps(r.id, v ? [{ wait: v }, ...rest] : rest, v ? `Wait ${v} s` : "No wait");
    }
    return step(v ? `Wait ${v} s` : "No wait", () => { let ok = false; for (const it of r.items) ok = !!changes.slotWait(it.target, it.then, v, amtOpt(it.then, it.amount)) || ok; return ok; });
  }
  // the row's tags: what is set and differs from nothing (a click changes it); ⋯ has the rest
  function tagsOf(st, r) {
    const out = [], it = r.items[0], a = obj(it.target), s = a && B.slotFor ? B.slotFor(a, it.then) : null;
    const tag = (k, txt, title, on, fn) => out.push({ k, txt, title, on: !!on, fn });
    if (s && s.staysDone && changes.slotStays) {
      const now = B.slotNow(it.target, s);
      tag("story-tag-stays", now.stays ? "Permanent" : "Until you leave", now.stays ? "Permanent: it stays that way when Link leaves the area and comes back. Click: undone when he leaves" : "Until you leave: it is undone when Link leaves the area. Click: permanent", now.stays,
        () => each(r, now.stays ? "Not kept" : "Stays done", (y, ys) => ys && ys.staysDone && changes.slotStays(y.target, y.then, !now.stays)));
    }
    const l = s && B.latchOf ? B.latchOf(it.target, s) : null;
    if (l && l.offered && changes.slotLatch) tag("story-tag-latch", l.now === "resets" ? "Undone on release" : "Stays on", l.now === "resets" ? `Undone on release: ${B.resetsSay(it.target, s) || "it goes back when the switch is let go."} Click: it stays` : "Stays on: it stays when the switch is let go. Click: undone on release",
      l.now === "resets", () => { const nv = l.now === "resets" ? "solved" : "resets"; each(r, nv === "resets" ? "Goes back when let go" : "Stays", (y) => changes.slotLatch(y.target, y.then, nv === l.dflt ? null : nv)); });
    if (r.lead) tag("story-tag-cam", "After camera", "After camera: it waits for the cutscene's camera to get there, so the player sees it happen. Click: it doesn't wait", true, () => setOnCamera(st, r, false));
    if (r.camera) tag("story-tag-oldcam", r.cameraLead !== null ? `Old camera +${r.cameraLead} s` : "Old camera", "This object's own Focus cutscene (an older way). Click: its time, or off", true,
      (e) => oldCamMenu(e && e.currentTarget, r));
    const cam = B.camera ? B.camera() : null;
    if (r.then === "chest_appear" && cam && Array.isArray(cam.own) && cam.own.includes("chest_appear") && changes.slotScene)
      tag("story-tag-scene", r.scene ? "Drops in" : "Just appears", r.scene ? "Drops in: the chest falls into place with its own short scene, as in the game. Click: it just appears" : "Just appears: the chest is there, no scene. Click: it drops in", r.scene,
        () => each(r, r.scene ? "No chest scene" : "Chest scene", (y) => y.then === "chest_appear" && changes.slotScene(y.target, y.then, !r.scene)));
    return out;
  }
  function each(r, label, fn) {
    return step(label, () => { let ok = false; for (const it of r.items) { const a = obj(it.target), s = a && B.slotFor ? B.slotFor(a, it.then) : null; ok = !!fn(it, s) || ok; } return ok; });
  }
  function repeatTag(st, r) {
    const c = r.type === "studio" ? null : cutOf(r.id);
    return h(`button.st-tag.st-opt${r.repeat ? ".on" : ""}`, { type: "button", "data-k": "story-tag-repeat", disabled: ro() || !c, title: r.repeat ? "Every time: it plays each time the When happens. Click: only the first time" : "Plays once: only the first time the When happens. Click: every time",
      onclick: () => { const cc = cutOf(r.id); if (cc) step(r.repeat ? "Plays once" : "Plays each time", () => changes.cutscene(r.id, { ...cc, repeat: !r.repeat })); } }, r.repeat ? "Every time" : "Plays once");
  }
  // (what the build will say of a slot, the graph's notes: one that goes back when let go, a late enemy, two groups, another room)
  function notesOf(r) {
    const out = [], add = (k, text, title) => out.push({ k, text, title: title || text });
    for (const it of r.items) {
      const a = obj(it.target), s = a && B.slotFor ? B.slotFor(a, it.then) : null;
      if (!s) continue;
      const pre = r.items.length > 1 ? `${nm(it.target)}: ` : "";
      const late = B.lateFrom ? B.lateFrom(it.target, it.then) : [];
      if (late.length) add("slot-late", pre + B.lateSay(), B.lateWhy(late));
      const two = B.twoGroups ? B.twoGroups(it.target, it.then) : null;
      if (two) add("slot-groups", `${pre}Can't build: ${two.why || two.message}`, [two.detail, two.fix].filter(Boolean).join(" "));
      const room = /^enemy_/.test(it.then) && B.otherRoomSay ? B.otherRoomSay(it.target) : null;
      if (room) add("slot-room", pre + room.text, room.title);
    }
    if (r.camera && r.targets.length > 1) add("slot-camera-many", "Only one camera is seen: the first object's", "The older Focus cutscene films one object. A cutscene with a shot for each shows them all.");
    const seen = new Set();
    return out.filter((n) => (seen.has(n.k + n.text) ? false : (seen.add(n.k + n.text), true))).slice(0, 4);
  }
  // a cutscene's steps: shots, waits, sounds; each changed in place
  function stepsEl(st, r) {
    const box = h("ol.st-steps", { "data-k": "story-steps" }), steps = r.steps || [];
    const num = (k, v, i, lim) => {
      const [lo, hi] = lim;
      const inp = h("input.z-input.st-num", { type: "number", min: String(lo), max: String(hi), step: "0.5", value: String(v), disabled: ro(), "data-k": `story-step-${k}`, "aria-label": `${k} seconds` });
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") inp.blur(); });
      inp.addEventListener("change", () => {
        const x = Number(inp.value);
        if (inp.value === "" || !Number.isFinite(x)) { inp.value = String(v); return; }
        const nv = Math.round(Math.min(hi, Math.max(lo, x)) * 10) / 10;
        if (nv === v) { inp.value = String(v); return; }
        setSteps(r.id, steps.map((s, j) => (j === i ? { ...s, [k]: nv } : s)), k === "wait" ? `Wait ${nv} s` : k === "move" ? "Camera time" : "Camera hold");
      });
      return inp;
    };
    const tools = (i) => (ro() ? null : h("span.st-stools",
      i > 0 ? h("button.z-ibtn", { type: "button", title: "Earlier", "aria-label": "Earlier", "data-k": "story-step-up", onclick: () => setSteps(r.id, swap(steps, i, i - 1), "Step earlier") }, "↑") : null,
      i < steps.length - 1 ? h("button.z-ibtn", { type: "button", title: "Later", "aria-label": "Later", "data-k": "story-step-down", onclick: () => setSteps(r.id, swap(steps, i, i + 1), "Step later") }, "↓") : null,
      h("button.z-ibtn", { type: "button", title: "Take this step off", "aria-label": "Take this step off", "data-k": "story-step-x", onclick: () => setSteps(r.id, steps.filter((_, j) => j !== i), "Take a step off") }, wiEl("x"))));
    steps.forEach((s, i) => {
      if ("look" in s) {
        const acts = (s.acts || []).map(String).filter((x) => x !== String(s.look)), a = obj(String(s.look));
        // (a Camera object's shot: aimed by the view; the view put on it to see what it shows. index.js focusCamera(hash), viewFrom)
        const cam = a && a.camera && !ro() ? h("span.st-camtools",
          changes.viewFrom ? h("button.z-ibtn", { type: "button", title: "Look through it: the 3D view where this camera stands", "aria-label": "Look through it", "data-k": "story-cam-view", onclick: () => changes.viewFrom(String(s.look)) }, wiEl("eye")) : null,
          changes.focusCamera ? h("button.z-ibtn", { type: "button", title: "Set to my view: this camera moved to where the 3D view stands, looking its way", "aria-label": "Set to my view", "data-k": "story-cam-set", onclick: () => { step("Camera set to the view", () => changes.focusCamera(String(s.look))); } }, wiEl("camera")) : null) : null;
        box.append(h("li.st-step.shot", h("span.st-ic", wiEl("camera")), word("Camera to"), chip(String(s.look)), num("move", s.move, i, LIMITS.move), word("s there, holds"), num("hold", s.hold, i, LIMITS.hold), word("s"),
          acts.length ? word("· then") : null, ...acts.map((x) => chip(x)), cam, tools(i)));
      }
      else if ("wait" in s) box.append(h("li.st-step.wait", h("span.st-ic", wiEl("clock")), word("Wait"), num("wait", s.wait, i, LIMITS.wait), word("s"), tools(i)));
      else if (isAct(s)) box.append(h("li.st-step.act", actBtn(r, i, s), tools(i)));
      else box.append(h("li.st-step.snd", h("span.st-ic", wiEl("sound")), soundBtn(r, i, s), tools(i)));
    });
    if (!ro() && steps.length < MAX_STEPS) {
      const add = h("li.st-stepadd");
      const shotB = h("button.st-add.sm", { type: "button", "data-k": "story-add-shot" }, wiEl("plus"), "Shot");
      shotB.onclick = () => shotMenu(shotB, (look) => setSteps(r.id, [...steps, { look, move: LIMITS.move[2], hold: LIMITS.hold[2] }], "Add a shot"));
      const waitB = h("button.st-add.sm", { type: "button", "data-k": "story-add-wait", onclick: () => setSteps(r.id, [...steps, { wait: LIMITS.wait[2] }], "Add a wait") }, wiEl("plus"), "Wait");
      const sndB = h("button.st-add.sm", { type: "button", "data-k": "story-add-sound" }, wiEl("plus"), "Sound");
      sndB.onclick = () => soundMenu(sndB, (x) => setSteps(r.id, [...steps, x], "Add a sound"));
      const doB = h("button.st-add.sm", { type: "button", "data-k": "story-add-do", title: "Rupees, hearts, magic, save, a flag, the time, a shake, a rumble, the weather" }, wiEl("plus"), "Do");
      doB.onclick = () => actMenu(doB, (x) => setSteps(r.id, [...steps, x], actSay(x)));
      add.append(shotB, waitB, sndB, doB);
      box.append(add);
    }
    return box;
  }
  const swap = (a, i, j) => { const b = a.slice(); [b[i], b[j]] = [b[j], b[i]]; return b; };
  function soundBtn(r, i, s) {
    const label = "sound" in s ? SOUNDS[s.sound] || s.sound : MUSIC[s.music] || s.music;
    if (ro()) return h("span.st-chip.snd", h("span.st-cn", label));
    const b = h("button.st-chip.snd", { type: "button", "data-k": "story-sound", title: "Click for another" }, h("span.st-cn", label));
    b.onclick = () => soundMenu(b, (x) => setSteps(r.id, r.steps.map((y, j) => (j === i ? x : y)), "Sound"));
    return b;
  }

  // a thing done at once, as a chip: a click changes it (or takes it off)
  function actBtn(r, i, x) {
    const label = actSay(x);
    if (ro()) return h("span.st-chip.act", wiEl(actIcon(x)), h("span.st-cn", label));
    const b = h("button.st-chip.act", { type: "button", "data-k": "story-act", title: `${label}: click to change` }, wiEl(actIcon(x)), h("span.st-cn", label));
    b.onclick = () => actEdit(b, x, (y) => {
      const steps = r.steps || [];
      if (y) return setSteps(r.id, steps.map((z, j) => (j === i ? y : z)), actSay(y));
      const left = steps.filter((_, j) => j !== i);
      return setSteps(r.id, r.type === "sound" && !left.some(isQuick) ? [] : left, "Take a step off");      // (a row left with waits only goes)
    });
    return b;
  }

  // ---- menus
  // a number asked for in a menu: [input] unit, Use it; Enter uses it, a value out of range is refused with why. extra(box): more at its foot
  function numMenu(anchor, head, { min, max, step: by = 1, value, unit = "", whole = false }, pick, extra = null) {
    const anc = anyAnchor(anchor);
    openMenu(anc, (box) => {
      box.append(menuHead(head));
      const inp = h("input.z-input.st-num.st-mnum", { type: "number", min: String(min), max: String(max), step: String(by), value: String(value), "data-k": "story-num-in", "aria-label": head });
      const why = h("div.st-why");
      const ok = h("button.z-btn.sm.tabc-logic", { type: "button", "data-k": "story-num-ok" }, "Use it");
      const use = () => {
        const v = Number(inp.value);
        if (inp.value === "" || !Number.isFinite(v) || v < min || v > max || (whole && !Number.isInteger(v)) || Math.abs(Math.round(v / by) * by - v) > 1e-9) {
          why.textContent = `${min} to ${max}${whole ? ", whole" : by < 1 ? `, in steps of ${by}` : ""}.`;
          return;
        }
        closeMenu();
        pick(v);
      };
      ok.onclick = use;
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); use(); } });
      inp.addEventListener("input", () => { why.textContent = ""; });
      box.append(h("div.st-mrow", inp, unit ? h("span.st-sub", unit) : null, ok), why);
      if (extra) extra(box);
      setTimeout(() => { if (inp.isConnected) { inp.focus(); inp.select(); } }, 0);
    }, { cls: "st-menu st-formmenu", width: 240 });
  }
  // the time of day asked for (HH:MM, the game's clock)
  function timeMenu(anchor, now, pick, extra = null) {
    const anc = anyAnchor(anchor);
    openMenu(anc, (box) => {
      box.append(menuHead("The time becomes"));
      const inp = h("input.z-input.st-mtime", { type: "time", value: now || "06:00", "data-k": "story-time-of-day", "aria-label": "Time of day" });
      const why = h("div.st-why");
      const ok = h("button.z-btn.sm.tabc-logic", { type: "button", "data-k": "story-num-ok" }, "Use it");
      const use = () => { const m = /^(\d{2}):(\d{2})/.exec(inp.value || ""); if (!m) { why.textContent = "Pick a time."; return; } closeMenu(); pick(`${m[1]}:${m[2]}`); };
      ok.onclick = use;
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); use(); } });
      const quick = h("div.st-mrow", ...[["06:00", "Morning"], ["12:00", "Noon"], ["18:00", "Evening"], ["00:00", "Midnight"]].map(([v, l]) =>
        h("button.z-btn.sm", { type: "button", title: v, "data-k": "story-time-quick", onclick: () => { closeMenu(); pick(v); } }, l)));
      box.append(h("div.st-mrow", inp, ok), why, quick);
      if (extra) extra(box);
    }, { cls: "st-menu st-formmenu", width: 260 });
  }
  // one of a table: Small, Medium …
  function tableMenu(anchor, head, table, now, pick, extra = null) {
    const anc = anyAnchor(anchor);
    openMenu(anc, (box) => {
      box.append(menuHead(head));
      for (const [k, v] of Object.entries(table)) box.append(menuItem(v, () => pick(k), { on: k === now }));
      if (extra) extra(box);
    }, { cls: "st-menu" });
  }
  // a pad rumble: one of the Cut Studio's, a long one (rattle, quake) for how long
  function rumbleMenu(anchor, now, pick, extra = null) {
    tableMenu(anchor, "Pad rumble", RUMBLES, now && now.rumble, (k) => {
      if (!LONG_RUMBLES.includes(k)) { pick({ rumble: k }); return; }
      numMenu(anchor, `${RUMBLES[k]}: how long`, { min: RUMBLE_LEN[0], max: RUMBLE_LEN[1], step: 0.1, value: (now && now.rumble === k && now.length) || RUMBLE_LEN[2], unit: "s" }, (n) => pick({ rumble: k, length: n }));
    }, extra);
  }
  // + Do…: the things a step does at once, each the game's own event (oot/cutscene.py ACT_KEYS)
  function actMenu(anchor, pick, extra = null) {
    const anc = anyAnchor(anchor);
    openMenu(anc, (box) => {
      const it = (icon, txt, fn, title) => box.append(menuItem(h("span.st-mi", wiEl(icon), txt), fn, title ? { title } : undefined));
      box.append(menuHead("Link"));
      it("rupee", "Give rupees…", () => numMenu(anc, "Link gets rupees", { min: 1, max: RUPEES[1], value: 50, unit: "rupees", whole: true }, (n) => pick({ rupees: n })));
      it("rupee", "Take rupees…", () => numMenu(anc, "Link pays rupees", { min: 1, max: -RUPEES[0], value: 10, unit: "rupees", whole: true }, (n) => pick({ rupees: -n })), "Link pays: never below 0 rupees");
      it("heal", "Heal hearts…", () => numMenu(anc, "Link heals", { min: HEAL[0], max: HEAL[1], step: 0.25, value: 3, unit: "hearts" }, (n) => pick({ heal: n })));
      it("heal", "Fill his hearts", () => pick({ heal: "full" }));
      it("magic", "Fill his magic", () => pick({ magic: "full" }));
      box.append(menuHead("Game"));
      it("save", "Save the game", () => pick({ save: true }), "The game's own autosave, as after a boss");
      it("flag", "Set a flag…", () => flagMenu(anc, (flag) => pick({ flag, on: true }), { act: true }));
      it("flag", "Clear a flag…", () => flagMenu(anc, (flag) => pick({ flag, on: false }), { act: true }));
      it("clock", "Set the time…", () => timeMenu(anc, null, (v) => pick({ time: v })));
      box.append(menuHead("Feel"));
      it("shake", "Shake the screen…", () => tableMenu(anc, "Screen shake", SHAKES, null, (k) => pick({ shake: k })));
      it("rumble", "Rumble the pad…", () => rumbleMenu(anc, null, pick));
      it("weather", "Weather…", () => tableMenu(anc, "Weather", WEATHERS, null, (k) => pick({ weather: k })));
      if (extra) extra(box);
    }, { cls: "st-menu" });
  }
  // a thing done at once, changed: its own editor; Take it off (done(null))
  function actEdit(anchor, x, done) {
    const off = (box) => box.append(menuItem(h("span.st-mi", wiEl("bin"), "Take it off"), () => done(null), { cls: "danger" }));
    if ("rupees" in x) { numMenu(anchor, x.rupees > 0 ? "Link gets rupees" : "Link pays rupees", { min: 1, max: 999, value: Math.abs(x.rupees), unit: "rupees", whole: true }, (n) => done({ rupees: x.rupees > 0 ? n : -n }), off); return; }
    if ("heal" in x && x.heal !== "full") { numMenu(anchor, "Link heals", { min: HEAL[0], max: HEAL[1], step: 0.25, value: x.heal, unit: "hearts" }, (n) => done({ heal: n }), off); return; }
    if ("time" in x) { timeMenu(anchor, x.time, (v) => done({ time: v }), off); return; }
    if ("shake" in x) { tableMenu(anchor, "Screen shake", SHAKES, x.shake, (k) => done({ shake: k }), off); return; }
    if ("rumble" in x) { rumbleMenu(anchor, x, (y) => done(y), off); return; }
    if ("weather" in x) { tableMenu(anchor, "Weather", WEATHERS, x.weather, (k) => done({ weather: k }), off); return; }
    openMenu(anchor, (box) => {
      box.append(menuHead(actSay(x)));
      if ("flag" in x) {
        box.append(menuItem(h("span.st-mi", wiEl("flag"), x.on === false ? "Set it instead" : "Clear it instead"), () => done({ flag: x.flag, on: x.on === false })));
        box.append(menuItem(h("span.st-mi", wiEl("pencil"), "Another flag…"), () => flagMenu(anchor, (f) => done({ flag: f, on: x.on !== false }), { act: true })));
      }
      if ("heal" in x) box.append(menuItem(h("span.st-mi", wiEl("heal"), "Heal some hearts…"), () => numMenu(anchor, "Link heals", { min: HEAL[0], max: HEAL[1], step: 0.25, value: 3, unit: "hearts" }, (n) => done({ heal: n }))));
      off(box);
    }, { cls: "st-menu" });
  }
  // Link's state: the checks, by kind (a count kind keeps its number when it is the one there); the one there turned round
  function checkPick(anchor, pick, now = null, turn = null) {
    const anc = anyAnchor(anchor);
    const c0 = now ? parseCheck(now.flag) : null;
    openMenu(anc, (box) => {
      let g = null;
      for (const m of checkMenu()) {
        const c = parseCheck(m.spec), grp = m.count ? "Counts" : c.k === "has" ? "Ammo" : "State";
        if (grp !== g) { g = grp; box.append(menuHead(grp)); }
        const on = !!c0 && c0.k === c.k && (c.k !== "has" || c0.v === c.v);
        box.append(menuItem(h("span.st-mi", h("span.st-cn", m.say)), () => { if (!on) pick(m.spec); }, { on, title: m.count ? `${m.say.replace("…", "N")}: the number is changed in the rule` : m.say }));
      }
      if (turn && now) {
        box.append(menuHead("Turned round"));
        box.append(menuItem(h("span.st-mi", wiEl("loop"), h("span.st-cn", checkSay(now.flag, !now.not))), () => turn(), { title: "On while it is not so" }));
      }
    }, { cls: "st-menu" });
  }
  function soundMenu(anchor, pick) {
    openMenu(anchor, (box) => {
      box.append(menuHead("Sound"));
      for (const [k, v] of Object.entries(SOUNDS)) box.append(menuItem(v, () => pick({ sound: k })));
      box.append(menuHead("Music"));
      for (const [k, v] of Object.entries(MUSIC)) box.append(menuItem(v, () => pick({ music: k })));
    }, { cls: "st-menu" });
  }
  // the kinds an object can be a When of (all of `many`'s when given): a Stalfos "is defeated", "is hit" …
  function kindMenu(anchor, x, pick, now = null, many = null) {
    const list = many && many.length ? many : [x];
    const ks = (B.kindsOf(obj(x)) || []).filter((k) => list.every((y) => (B.kindsOf(obj(y)) || []).includes(k)) && (B.data.combos || []).some((c) => c.when === k && c.buildable));
    if (!ks.length) { toast(`The ${nm(x)} can't set anything off yet.`, "warn", { ms: 5000 }); return; }
    if (ks.length === 1 && !now) { pick(ks[0]); return; }
    openMenu(anchor, (box) => {
      box.append(menuHead(list.length > 1 ? "When they…" : `When the ${nm(x)}…`));
      const type = (obj(x) || {}).type;
      for (const k of ks) box.append(menuItem(h("span.st-mi", wiEl(k), kindItem(k, type)), () => { if (k !== now) pick(k); }, { on: k === now }));
    }, { cls: "st-menu" });
  }
  // the things that can happen to an object (its slots): "Opens", "Closes"
  function slotMenu(anchor, x, ss, pick, refused = null, st = null) {
    if (ss.length === 1 && !(refused && refused.length) && !(st && ss.some((s) => { const o = slotStory(x, s.then); return o && o.key !== st.key; }))) { pick(ss[0]); return; }
    openMenu(anchor, (box) => {
      box.append(menuHead(`The ${nm(x)}…`));
      let told = false;
      for (const s of ss) {
        if (FOE_SET.has(s.then) && !told) { told = true; box.append(menuHead("Tell it…")); }
        const b = menuItem(h("span.st-mi", wiEl(fxOf(s.then).icon), ORDER_SET.has(s.then) ? ORDERS[s.then].menu : cap(sayOf(s.then, 1)) || "Teleports Link here"), () => pick(s));
        const other = st ? slotStory(x, s.then) : null;
        if (other && other.key !== st.key) {
          const say = `Already in “${titleOf(other)}”`;
          b.append(h("span.st-why", say));
          b.title = `${say}: next, add this rule's trigger there, or move it here.`;
        }
        box.append(b);
      }
      for (const f of refused || []) { const b = menuItem(h("span.st-mi", wiEl(fxOf(f.slot.then).icon), ORDER_SET.has(f.slot.then) ? ORDERS[f.slot.then].menu.replace(/…$/, "") : cap(sayOf(f.slot.then, 1))), () => {}, { title: f.why }); b.disabled = true; b.append(h("span.st-why", f.why)); box.append(b); }
    }, { cls: "st-menu" });
  }
  // + Then…: an object picked in 3D or from the list, a cutscene, a sound
  // + Step (the picker, decision 2): one object or several, Pick in 3D, the Camera, a Sound, something For Link. One object whose step another rule has: asked
  // first (thereMenu); an amount (hurt, heal, a TP Channel) asked once for all
  // (`at`: the "+" between two steps, the time of the step above: the new step happens with it, its time then focused)
  function thenMenu(anchor, st, at = null) {
    const hasCut = st.rows.some((r) => r.type === "cut");
    picker(anchor, { mode: "then", title: at !== null ? `Add a step, ${fmtRail(at).toLowerCase()}` : "Add a step", at, done: (xs, then) => {
      if (!xs) {
        const cr = st.rows.find((r) => r.type === "cut" && cutOf(r.id));
        if (then.cut) { if (hasCut && cr) setSteps(cr.id, [...(cr.steps || []), ...then.cut], "Add a shot"); else addCut(st, then.cut); }
        else if (then.quick) addQuick(st, then.quick);
        else if (then.teleport) placeThen(st, "link_spot", "teleport");
        return;
      }
      if (xs.length === 1) { chooseThen(anchor, st, xs[0], then, at); return; }
      if (!ORDER_NUM.has(then)) { addSteps(st, xs, then, null, null, at); return; }
      const anc = anyAnchor(anchor);
      if (then === CHANNEL_THEN) numMenu(anc, "TP Channel", { min: CHANNEL[0], max: CHANNEL[1], value: CHANNEL[0], whole: true, unit: "" }, (n) => addSteps(st, xs, then, n, null, at));
      else numMenu(anc, `${ORDERS[then].menu.replace(/…$/, "")}: how much`, { min: AMOUNT[0], max: AMOUNT[1], value: AMOUNT[0], whole: true, unit: "" }, (n) => addSteps(st, xs, then, n, null, at));
    } });
  }
  // (a step put in at a time, "+" between two: a new slot gets that wait, inside the same undo step; its time is focused after the paint)
  function waitAt(st, target, then, amount, at, had) {
    if (!at || had || !WAIT_OK.has(then) || !changes.slotWait) return;
    changes.slotWait(target, then, Math.round(Math.min(WAIT[1], Math.max(WAIT[0], at)) * 10) / 10, amtOpt(then, amount));
    focusAfter = { key: st.id || st.newId || st.key, x: String(target) };
  }
  let focusAfter = null;
  // the old + Step menu (Find, Teleport to a new spot, Cutscene, Sound, Do): the picker's For Link tab keeps Teleport and Do
  function stepMenu(anchor, st) {
    openMenu(anchor, (box) => {
      box.append(menuHead("Add step"));
      box.append(menuItem(h("span.st-mi", wiEl("pick"), "Pick an object in 3D"), () => pickThen(st)));
      box.append(menuItem(h("span.st-mi", wiEl("find"), "Find an object…"), () => listMenu(anchor, "Then…", targetRows(), (x) => chooseThen(anchor, st, x))));
      box.append(menuItem(h("span.st-mi", wiEl("warp"), "Teleport Link to a new spot…"), () => placeThen(st, "link_spot", "teleport"), { title: "Double-click in 3D where Link goes. Esc stops." }));
      const hasCut = st.rows.some((r) => r.type === "cut");
      if (!hasCut) box.append(menuItem(h("span.st-mi", wiEl("camera"), "Cutscene: the camera shows…"), () => shotMenu(anchor, (look) => addCut(st, [{ look, move: LIMITS.move[2], hold: LIMITS.hold[2] }]))));
      box.append(menuItem(h("span.st-mi", wiEl("sound"), "Play a sound…"), () => soundMenu(anchor, (x) => addQuick(st, x))));
      box.append(menuItem(h("span.st-mi", wiEl("rupee"), "Do something…"), () => actMenu(anchor, (x) => addQuick(st, x)), { title: "Rupees, hearts, magic, save, a flag, the time, a shake, a rumble, the weather" }));
    }, { cls: "st-menu" });
  }
  // a quick step (a sound, a thing done at once) for a story: into its quick row when it has one, else at the end of its cutscene (one event: the camera's, so
  // nothing runs beside it), else a new quick row
  function addQuick(st, x) {
    if (ro()) return;
    const q = st.rows.find((r) => r.type === "sound" && cutOf(r.id)), cut = st.rows.find((r) => r.type === "cut" && cutOf(r.id));
    const label = isAct(x) ? actSay(x) : "Add a sound", into = q || cut;
    if (!into) { addCut(st, [x]); return; }
    if ((into.steps || []).length >= MAX_STEPS) { toast(`Can't: a cutscene has at most ${MAX_STEPS} steps.`, "warn", { ms: 6000 }); return; }
    if (setSteps(into.id, [...(into.steps || []), x], label)) {
      flashKey = st.key;
      if (!q) toast("Added at the end of the cutscene: ↑ moves it earlier.", "info", { ms: 6000, actions: undoAction() });
    }
  }
  function pickThen(st) {
    pickIn3D("Click what it sets off.", (x) => (B.slotsOf(obj(x)).length ? true : `Nothing happens to the ${nm(x)}`), (x) => chooseThen(addBtnOf(st) || anyAnchor(null), st, x));
  }
  const addBtnOf = (st) => { const c = cache.get(st.key); return c ? c.el.querySelector(".st-add") : null; };
  // (`then0`: what it does, picked already in the picker: no menu)
  function chooseThen(anchor, st, x, then0 = null, at = null) {
    const a = obj(x), ss = a ? B.slotsOf(a).filter((s) => !then0 || s.then === then0) : [];
    if (!ss.length) { toast(`Nothing happens to the ${nm(x)}.`, "warn", { ms: 5000 }); return; }
    const srcs = sourcesOf(st), fit = [], refused = [];
    for (const s of ss) { const why = srcs.map((y) => srcWhy(y, x, s.then)).find(Boolean); if (why) refused.push({ slot: s, why }); else fit.push(s); }
    if (!fit.length) { toast(`Can't: ${refused[0] ? refused[0].why : "the build refuses it"}.`, "warn", { ms: 7000 }); return; }
    const anc = anyAnchor(anchor);
    (then0 ? (an, xx, f, pick) => pick(f[0]) : slotMenu)(anc, x, fit, (s) => {
      flashKey = st.id ? st.key : null;
      if (!ORDER_NUM.has(s.then)) { const o = slotStory(x, s.then); if (o && o.key !== st.key) { thereMenu(anc, st, x, s.then, o); return; } addThen(st, x, s.then, null, null, at); return; }
      // (hurt, heal, set health: how much, of its own health units; its full health said beside)
      if (s.then === CHANNEL_THEN) { numMenu(anc, "TP Channel", { min: CHANNEL[0], max: CHANNEL[1], value: CHANNEL[0], whole: true, unit: "" }, (n) => addThen(st, x, s.then, null, n, at)); return; }      // (a door: which channel)
      const life = B.lifeOf ? B.lifeOf(a) : null;
      numMenu(anc, `${ORDERS[s.then].menu.replace(/…$/, "")}: how much`, { min: AMOUNT[0], max: AMOUNT[1], value: s.then === "foe_life" && life ? Math.max(1, Math.round(life / 2)) : AMOUNT[0], whole: true, unit: life ? `of ${life}` : "" },
        (n) => addThen(st, x, s.then, null, n, at));
    }, refused, st);
  }
  // A STEP ANOTHER RULE ALREADY HAS (decision 2: an effect lives in one rule only, the game's limit; never an error, never a third rule): "The Switch Gate already
  // opens in “Gate puzzle”." Add trigger there (this rule's triggers become that step's own "also when"; the default) or Move it here
  function thereMenu(anchor, st, x, then, other, amount = null) {
    const said = ORDER_SET.has(then) ? orderSay(then, amount) : sayOf(then, 1);
    openMenu(anchor && anchor.isConnected ? anchor : (root || document.body), (box) => {
      box.append(h("div.st-there", { "data-k": "story-there" }, "The ", h("b", nm(x)), ` already ${said} in `, h("b", { title: titleOf(other) }, `“${titleOf(other)}”`), "."));
      const add = h("button.lg-btn.primary.sm", { type: "button", "data-k": "story-there-add", title: "This rule's triggers set that step off too (also when)", onclick: () => { closeMenu(); addThen(st, x, then, null, amount); } }, "Add trigger there");
      const mv = h("button.lg-btn.sm", { type: "button", "data-k": "story-there-move", title: "The step leaves that rule and comes to this one", onclick: () => { closeMenu(); moveHere(st, x, then, amount); } }, "Move it here");
      box.append(h("div.st-mrow", add, mv));
      setTimeout(() => { if (add.isConnected) add.focus(); }, 0);
    }, { cls: "st-menu st-formmenu", width: 300 });
  }
  function addCut(st, steps) {
    if (ro()) return;
    const why = cutWhy(st.when);
    if (why) { toast(`Can't: ${why}.`, "warn", { ms: 6000 }); return; }
    try {
      ruleStep(st, steps.some((s) => "look" in s) ? "Add a cutscene" : steps.some(isAct) ? actSay(steps.find(isAct)) : "Add a sound", () => changes.cutscene(null, { ...cutWhen(st.when), steps }));
      madeRule(st);
      if (!flashKey) flashKey = st.key;
    } catch (e) { toast(String(e.message || e).replace(/^cutscene: /, ""), "warn", { ms: 6000 }); }
  }
  function shotMenu(anchor, pick) {
    openMenu(anchor, (box) => {
      box.append(menuHead("The camera shows…"));
      box.append(menuItem(h("span.st-mi", wiEl("pick"), "Pick an object in 3D"), () => pickIn3D("Click what the camera shows.", () => true, (x) => pick(x))));
      // (a design decision, 2026-11-17: the camera is set only by placing the view: a Camera object where the view stands, the view left where it is; the camera and
      // its shot one undo step)
      if (changes.focusCamera) box.append(menuItem(h("span.st-mi", wiEl("camera"), "A camera where my view is"), () => {
        let cam = null;
        step("A camera shot", () => { try { cam = changes.focusCamera(null); } catch (e) { cam = null; } if (cam) pick(cam); return !!cam; });
        if (!cam) toast("Can't place a camera here.", "warn", { ms: 5000 });
      }, { title: "A Camera object placed where the 3D view stands, looking the way it looks" }));
    }, { cls: "st-menu" });
  }
  // a list of objects with a search box: the first 80 that match, by kind
  function listMenu(anchor, title, rows, pick) {
    const anc = anyAnchor(anchor);
    openMenu(anc, (box) => {
      box.append(menuHead(title));
      const q = h("input.z-input.st-lq", { type: "search", placeholder: "Find…", "aria-label": "Find an object", "data-k": "story-list-find" });
      const out = h("div.st-lrows");
      const draw = () => {
        const s = q.value.trim().toLowerCase(), hit = s ? rows.filter((r) => r.name.toLowerCase().includes(s) || r.group.toLowerCase().includes(s)) : rows;
        const kids = [];
        let g = null;
        for (const r of hit.slice(0, 80)) {
          if (r.group !== g) { g = r.group; kids.push(menuHead(g)); }
          const b = menuItem(h("span.st-mi", h("span.st-cn", r.name), r.twin ? h("span.st-sub", r.twin) : null), () => pick(r.x), { title: r.twin ? `${r.name} (${r.twin})` : r.name });
          b.dataset.h = r.x;
          kids.push(b);
        }
        if (!hit.length) kids.push(h("div.st-none", rows.length ? "Nothing matches." : "Nothing here can do that."));
        else if (hit.length > 80) kids.push(h("div.st-none", `${hit.length - 80} more: type to narrow it down.`));
        out.replaceChildren(...kids);
      };
      let t = 0;
      q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(draw, 100); });
      // (a row hovered outlines its object in 3D, as a chip does: two Large Chests are told apart by where they are)
      out.addEventListener("pointerover", (e) => { const b = e.target.closest ? e.target.closest("[data-h]") : null; if (b) hoverTo(b.dataset.h); });
      out.addEventListener("pointerleave", () => hoverTo(null));
      box.append(q, out);
      draw();
    }, { cls: "st-menu st-listmenu", width: 300, onClose: () => hoverTo(null) });
  }
  // (the objects things can happen to, and the ones that can set something off: worked out once per change of the area)
  let tMemo = null, sMemo = null;
  const GROUP = { enemy_appear: "Enemies", enemy_disappear: "Enemies", chest_appear: "Chests", gate_open: "Gates", gate_close: "Gates", door_unlock: "Doors", door_lock: "Doors",
    firewall_on: "Fire walls", firewall_off: "Fire walls", platform_start: "Lifts and platforms", seal_on: "Seal bars", seal_off: "Seal bars", box_on: "Trigger Boxes",
    rupeegate_on: "Silver Rupee Gates", ladder_fall: "Falling things", ladder_up: "Falling things", log_fall: "Falling things", torch_light: "Torches", teleport: "Link Spots",
    torch_out: "Torches", box_off: "Trigger Boxes", rupeegate_off: "Silver Rupee Gates", platform_stop: "Lifts and platforms", chest_disappear: "Chests",
    ...Object.fromEntries(ENEMY_ORDERS.map((k) => [k, "Enemies"])), [CHANNEL_THEN]: "Doors" };
  // (rows that share a name in their group say whose they are: "added" or "the game's"; hovering one shows which in 3D. Sorted rows: twins sit together)
  function twins(rows) {
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i], p = rows[i - 1], n = rows[i + 1];
      if ((p && p.group === r.group && p.name === r.name) || (n && n.group === r.group && n.name === r.name)) { const a = obj(r.x); r.twin = a && a.added ? "added" : "the game's"; }
    }
  }
  function targetRows() {
    if (tMemo && tMemo.epoch === epoch) return tMemo.rows;
    const rows = [];
    for (const a of editor.objects.all() || []) {
      if (!a || a.ghost) continue;
      const ss = B.slotsOf(a);
      if (ss.length) rows.push({ x: a.hash, name: nm(a.hash), group: GROUP[ss[0].then] || "Other" });
    }
    rows.sort((p, q) => p.group.localeCompare(q.group) || p.name.localeCompare(q.name, undefined, { numeric: true }));
    twins(rows);
    tMemo = { epoch, rows };
    return rows;
  }
  function sourceRows() {
    if (sMemo && sMemo.epoch === epoch) return sMemo.rows;
    const rows = [];
    for (const a of editor.objects.all() || []) {
      if (!a || a.ghost || !B.canWire(a)) continue;
      const k = B.kindsOf(a)[0];
      rows.push({ x: a.hash, name: nm(a.hash), group: (WHEN_KINDS[k] || ["Other"])[0] });
    }
    rows.sort((p, q) => p.group.localeCompare(q.group) || p.name.localeCompare(q.name, undefined, { numeric: true }));
    twins(rows);
    sMemo = { epoch, rows };
    return rows;
  }
  // (a menu's anchor when the one clicked has gone: the page's own root, else the window's)
  const anyAnchor = (a) => (a && a.isConnected ? a : root && root.isConnected ? root : win ? win.el : document.body);
  // THE PICKER (decision 2; the study's 7.1): one popover for triggers, steps, "also when" and "same for these". Its rows by kind, each with a tick: a click on a
  // row's name picks that one alone and goes on; ticks (or Ctrl / Shift + click) collect several, "Next: 3 objects"; what is selected in 3D starts ticked; Pick in
  // 3D (Ctrl+click for many). Then what they do: the verbs all of them share (one: skipped), and for triggers of two or more objects, joined Any or All.
  //   mode "when": done(terms, join)   mode "then": done(xs, then)   same: {then}: only objects that can do that   tabs: false for objects only
  //   keep: objects shown greyed, "In this rule"
  function picker(anchor, { mode, title, done, same = null, tabs = true, keep = null, join = null, onLink = null, _xs = null }) {
    if (ro()) return null;
    const when = mode === "when";
    let rows = when ? sourceRows() : targetRows();
    if (same) rows = rows.filter((r) => { const a = obj(r.x); return a && (B.slotsOf(a) || []).some((s) => s.then === same.then); });
    const ticked = new Set();
    for (const x of selection()) if (rows.some((r) => r.x === x) && !(keep && keep.has(x))) ticked.add(x);      // (what is selected in 3D starts ticked, listed first)
    const first = new Set(ticked);
    const anc = anyAnchor(anchor);
    // (picked in 3D already, with nothing left to ask: done at once, no popover)
    if (_xs && _xs.length) {
      const as = _xs.map((x) => obj(x)).filter(Boolean);
      if (when && as.length === 1) {
        const ks = (B.kindsOf(as[0]) || []).filter((k) => (B.data.combos || []).some((c) => c.when === k && c.buildable));
        if (ks.length === 1) { done([{ kind: ks[0], on: [_xs[0]], needs: "all", who: null, flag: foeStart(ks[0], [_xs[0]]), not: false }], join || "any"); return null; }
      }
      if (!when && as.length === 1 && !same) { done(_xs, null); return null; }
      if (!when) {
        const lists = as.map((a) => (B.slotsOf(a) || []).map((s) => s.then)), common = (same ? [same.then] : lists[0] || []).filter((t) => lists.every((l) => l.includes(t)));
        if (!common.length) { toast("They have nothing in common: pick them one at a time.", "warn", { ms: 6000 }); return null; }
        if (common.length === 1) { done(_xs, common[0]); return null; }
      }
    }
    return openMenu(anc, (box) => {
      box.dataset.k = "logic-picker";
      const head = h("div.lg-pk-head", h("span.lg-pk-t", { title }, title));
      const body = h("div.lg-pk-body");
      box.append(head, body);
      const stage1 = () => {
        body.replaceChildren();
        if (tabs) {
          const tabEls = when
            ? [["Objects", null], ["Link", (a) => (onLink ? onLink(a) : null)], ["People", (a) => talkMenu(a, (who) => done([{ kind: "talk", on: [], needs: "all", who, flag: null, not: false }], join || "any"))],
              ["Flags", (a) => flagMenu(a, (flag, not) => done([{ kind: "flag", on: [], needs: "all", who: null, flag, not: !!not }], join || "any"))]]
            : [["Objects", null], ["Camera", (a) => shotMenu(a, (look) => done(null, { cut: [{ look, move: LIMITS.move[2], hold: LIMITS.hold[2] }] }))], ["Sound", (a) => soundMenu(a, (x) => done(null, { quick: x }))],
              ["For Link", (a) => actMenu(a, (x) => done(null, { quick: x }), (box) => box.prepend(menuItem(h("span.st-mi", wiEl("warp"), "Teleport Link to a new spot…"), () => done(null, { teleport: true }), { title: "Double-click in 3D where Link goes. Esc stops." })))]];
          body.append(h("div.lg-seg.lg-pk-tabs", { role: "tablist" }, ...tabEls.map(([t, fn]) => h("button", { type: "button", role: "tab", "aria-pressed": String(!fn), "data-k": `logic-pick-tab-${t.toLowerCase().replace(/ /g, "")}`,
            onclick: () => { if (fn) { closeMenu(); fn(anc); } } }, t))));
        }
        const q = h("input.z-input.lg-pk-q", { type: "search", placeholder: "Find an object", "aria-label": "Find an object", "data-k": "logic-pick-find", spellcheck: "false" });
        const list = h("div.lg-pk-list", { role: "listbox", "aria-multiselectable": "true", "data-k": "logic-pick-list" });
        const next = h("button.lg-btn.primary.sm", { type: "button", "data-k": "logic-pick-next" });
        const pick3d = h("button.lg-btn.ghost.sm.mi", { type: "button", "data-k": "logic-pick-3d", title: "Click objects in 3D. Ctrl+click adds more." }, wiEl("pick"), "Pick in 3D");
        const paintNext = () => { next.disabled = !ticked.size; next.textContent = ticked.size > 1 ? `Next: ${ticked.size} objects` : "Next"; };
        const MAXR = 200;
        const draw = () => {
          const s = q.value.trim().toLowerCase(), all = s ? rows.filter((r) => r.name.toLowerCase().includes(s) || r.group.toLowerCase().includes(s)) : rows;
          const hit = s || !first.size ? all : [...all.filter((r) => first.has(r.x)).map((r) => ({ ...r, group: "Selected in 3D" })), ...all.filter((r) => !first.has(r.x))];
          const kids = [];
          let g = null;
          for (const r of hit.slice(0, MAXR)) {
            if (r.group !== g) { g = r.group; kids.push(h("div.mh", g)); }
            const held = !!(keep && keep.has(r.x));
            const box2 = h("input", { type: "checkbox", tabindex: "-1", "aria-label": `Tick ${r.name}`, checked: ticked.has(r.x), disabled: held });
            const row = h(`div.lg-pk-row${held ? ".held" : ""}${ticked.has(r.x) ? ".on" : ""}`, { role: "option", tabindex: "0", "aria-selected": String(ticked.has(r.x)), "data-h": r.x, "data-k": "logic-pick-row", title: r.twin ? `${r.name} (${r.twin})` : r.name },
              box2, h("span.lg-pk-n", r.name), held ? h("span.lg-pk-sub", "In this rule") : r.twin ? h("span.lg-pk-sub", r.twin) : null);
            const tick = () => { if (held) return; if (ticked.has(r.x)) ticked.delete(r.x); else ticked.add(r.x); row.classList.toggle("on", ticked.has(r.x)); box2.checked = ticked.has(r.x); row.setAttribute("aria-selected", String(ticked.has(r.x))); paintNext(); };
            box2.addEventListener("click", (e) => { e.stopPropagation(); e.preventDefault(); tick(); });
            row.addEventListener("click", (e) => { if (held) return; if (e.ctrlKey || e.metaKey || e.shiftKey) { tick(); return; } stage2([r.x]); });      // (a click on a name: that one alone, at once; its box or Ctrl+click: ticked)
            row.addEventListener("keydown", (e) => {
              if (e.key === " ") { e.preventDefault(); tick(); }
              else if (e.key === "Enter") { e.preventDefault(); if (e.ctrlKey && ticked.size) stage2([...ticked]); else if (!held) stage2(ticked.size ? [...ticked] : [r.x]); }
              else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const all = [...list.querySelectorAll(".lg-pk-row")], i = all.indexOf(row), n = all[i + (e.key === "ArrowDown" ? 1 : -1)]; if (n) n.focus(); else if (e.key === "ArrowUp") q.focus(); }
            });
            kids.push(row);
          }
          if (!hit.length) kids.push(h("div.st-none", rows.length ? "Nothing matches." : when ? "Nothing here can set something off. Place one in Objects first." : same ? "Nothing else here can do that. Place another in Objects first." : "Nothing here can be changed. Place one in Objects first."));
          else if (hit.length > MAXR) kids.push(h("div.st-none", `${hit.length - MAXR} more: type to narrow it down.`));
          list.replaceChildren(...kids);
        };
        let qt = 0;
        q.addEventListener("input", () => { clearTimeout(qt); qt = setTimeout(draw, 100); });
        q.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { e.preventDefault(); const f = list.querySelector(".lg-pk-row"); if (f) f.focus(); } else if (e.key === "Enter" && e.ctrlKey && ticked.size) { e.preventDefault(); stage2([...ticked]); } });
        list.addEventListener("pointerover", (e) => { const b = e.target.closest ? e.target.closest("[data-h]") : null; hoverTo(b ? b.dataset.h : null); });
        list.addEventListener("pointerleave", () => hoverTo(null));
        next.onclick = () => { if (ticked.size) stage2([...ticked]); };
        pick3d.onclick = () => {
          closeMenu();
          pickIn3D(when ? "Click what sets it off. Ctrl+click adds more." : "Click what it changes. Ctrl+click adds more.", (x) => (rows.some((r) => r.x === x) ? true : when ? `The ${nm(x)} can't set anything off` : `Nothing happens to the ${nm(x)}`),
            (xs) => reopen(xs), { many: true });
        };
        body.append(q, list, h("div.lg-pk-foot", pick3d, h("span.lg-grow"), next));
        draw();
        paintNext();
        setTimeout(() => { if (q.isConnected) q.focus(); }, 0);
      };
      // (what they do: the kinds every picked object offers; triggers of 2+ objects: Any / All)
      const stage2 = (xs) => {
        const as = xs.map((x) => obj(x)).filter(Boolean);
        if (!as.length) return;
        if (when) {
          const ks = (B.kindsOf(as[0]) || []).filter((k) => as.every((a) => (B.kindsOf(a) || []).includes(k)) && (B.data.combos || []).some((c) => c.when === k && c.buildable));
          let J = join || (as.every((a) => (B.kindsOf(a) || [])[0] === "enemies") ? "all" : "any");
          const go = (k) => { closeMenu(); done(xs.map((x) => ({ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false })), J); };
          if (!ks.length) { toast(`They have nothing in common: pick them one at a time.`, "warn", { ms: 6000 }); return; }
          if (ks.length === 1 && xs.length === 1) { go(ks[0]); return; }
          body.replaceChildren();
          head.querySelector(".lg-pk-t").textContent = xs.length > 1 ? `When each of the ${xs.length}…` : `When the ${nm(xs[0])}…`;
          if (xs.length > 1 && !join) {
            const seg = h("div.lg-seg.teal.lg-pk-join", { role: "group", "aria-label": "Joined with" });
            const paintJ = () => { for (const b of seg.children) b.setAttribute("aria-pressed", String(b.dataset.j === J)); };
            for (const [j, t] of [["any", "Any"], ["all", "All"]]) seg.append(h("button", { type: "button", "data-j": j, "data-k": `logic-pick-join-${j}`, title: j === "any" ? "Any one of them sets it off" : "It waits for all of them", onclick: () => { J = j; paintJ(); } }, t));
            paintJ();
            body.append(h("div.lg-pk-jrow", h("span.lg-pk-sub", "Joined with"), seg));
          }
          const type = as[0].type;
          for (const k of ks) body.append(menuItem(h("span.st-mi", wiEl(k), kindItem(k, type)), () => go(k), { keepOpen: true, cls: "lg-pk-verb" }));
          return;
        }
        // (a step: the things every picked object can do. One object: its own menu, with what the build refuses greyed in its words and a step another rule
        // has said: chooseThen)
        if (xs.length === 1 && !same) { closeMenu(); done(xs, null); return; }
        const lists = as.map((a) => (B.slotsOf(a) || []).map((s) => s.then));
        const common = (same ? [same.then] : lists[0] || []).filter((t) => lists.every((l) => l.includes(t)));
        if (!common.length) { toast("They have nothing in common: pick them one at a time.", "warn", { ms: 6000 }); return; }
        if (common.length === 1) { closeMenu(); done(xs, common[0]); return; }
        body.replaceChildren();
        head.querySelector(".lg-pk-t").textContent = xs.length > 1 ? `The ${xs.length} objects…` : `The ${nm(xs[0])}…`;
        let told = false;
        for (const t of common) {
          if (FOE_SET.has(t) && !told) { told = true; body.append(menuHead(xs.length > 1 ? "Tell them…" : "Tell it…")); }
          body.append(menuItem(h("span.st-mi", wiEl(fxOf(t).icon), ORDER_SET.has(t) ? ORDERS[t].menu : cap(sayOf(t, xs.length)) || "Teleports Link here"), () => { closeMenu(); done(xs, t); }, { cls: "lg-pk-verb" }));
        }
      };
      const reopen = (xs) => { picker(anchor, { mode, title, done, same, tabs, keep, join, onLink, _xs: xs }); };
      stage1();
      if (_xs) stage2(_xs);      // (picked in 3D: straight on to what they do)
    }, { cls: "st-menu lg-pick", width: Math.min(360, innerWidth - 24), focus: false });
  }
  // WHAT CAN SET A STORY OFF: New's builder card and its menu, Add trigger. Each {k, icon, short (a builder button), long (a menu item), title?, fn(anchor)};
  // add(term) gets the Trigger picked. `load`: Link entering the area is offered (it can't join other Triggers in a cutscene: cutWhy); `say`: Pick in 3D's bar
  // (`addAll(terms, join)`: several objects picked at once, "When these 3 are defeated"; else each its own add)
  function whenChoices(add, { load = true, say = "Click what sets it off. Ctrl+click adds more.", addAll = null } = {}) {
    const free = (kind, o = {}) => ({ kind, on: [], needs: "all", who: null, flag: null, not: false, ...o });
    const all = addAll || ((terms) => { for (const t of terms) add(t); });
    // (what is selected in 3D and can set something off: one click, "When these 3 are defeated" (decision 2: start from the selection))
    const sel = selection().filter((x) => { const a = obj(x); return a && B.canWire && B.canWire(a); });
    const out = sel.length ? [{ k: "sel", icon: "pick", short: sel.length > 1 ? `Selected (${sel.length})` : "Selected", long: `The selected: ${countNamesOf(sel)}`, title: `When ${countNamesOf(sel)}…`,
      fn: (a) => picker(a, { mode: "when", title: "When…", done: all, _xs: sel }) }] : [];
    out.push(
      { k: "pick", icon: "pick", short: "Pick in 3D", long: "An object: pick it in 3D", fn: (a) => pickIn3D(say, (x) => (B.canWire(obj(x)) ? true : `The ${nm(x)} can't set anything off`), (xs) => picker(a, { mode: "when", title: "When…", done: all, _xs: xs }), { many: true }) },
      { k: "find", icon: "find", short: "Find", long: "An object: find it…", fn: (a) => picker(a, { mode: "when", title: "When…", done: all, onLink: load ? (b) => linkMenu(b, add, true) : null }) });
    if (load) out.push({ k: "load", icon: "load", short: "Link enters", long: "Link enters the area", fn: () => add(free("load")) });
    out.push({ k: "talk", icon: "talk", short: "Talked to", long: "Link has talked to…", fn: (a) => talkMenu(a, (who) => add(free("talk", { who }))) },
      { k: "flag", icon: "flag", short: "Flag set", long: "A flag is set…", fn: (a) => flagMenu(a, (flag, not) => add(free("flag", { flag, not }))) },
      { k: "check", icon: "check", short: "Link's state", long: "Link's state…", title: "Link's state: his hearts, rupees, tokens or ammo; his age; day or night; the Iron Boots",
        fn: (a) => checkPick(a, (spec) => add(free("check", { flag: spec }))) });
    return out;
  }
  const choiceItem = (c, anchor) => menuItem(h("span.st-mi", wiEl(c.icon), c.long), () => c.fn(anchor), c.title ? { title: c.title } : {});
  // a story begun with this When: a draft, the builder's next step (the rest step back until it has a step); `then` ({target, then}): that Then at once
  function newWhen(when, then = null) {
    endBuild(false);
    // (a When a rule has as its own already: that rule, picked; nothing new made)
    const same = model().list.find((s) => s.kept && whenKey(s.when) === whenKey(when));
    const st = same || { key: whenKey(when), when, rows: [], draft: true };
    // (`then.targets`: several objects at once, the sheet's "Same for these": one step of them all)
    if (then) { if (then.targets ? addSteps(st, then.targets, then.then) : addThen(st, then.target, then.then)) { if (!flashKey) flashKey = st.key; filterSel = null; } queue(); return; }
    if (same) { flashKey = same.key; filterSel = null; query = ""; if (searchEl) searchEl.value = ""; queue(); return; }
    flashKey = freshKey = addDraft(when);
    filterSel = null;
    query = ""; if (searchEl) searchEl.value = "";
    if (listEl) listEl.scrollTop = 0;
    queue();
  }
  // + New (a design decision, 2026-11-25; before, it only showed the list of stories, hard to tell apart): a card of its own at the
  // top of the list, 1 When as buttons, 2 Then once a When is picked; the stories under it step back. Esc or × closes it
  function startBuild() {
    if (ro()) return;
    closeMenu();
    building = true;
    if (listEl) listEl.scrollTop = 0;
    paint();
    const b = buildEl && buildEl.querySelector(".st-choice");
    if (b) b.focus();
  }
  function endBuild(repaint = true) {
    if (!building) return;
    building = false;
    if (buildEl) buildEl.remove();      // (gone at once, not on the next paint: a second click can't reach it)
    buildEl = null;
    if (repaint && isOpen()) paint();
  }
  function builder() {
    if (buildEl) return buildEl;
    const close = h("button.z-ibtn.st-dots.st-bx", { type: "button", title: "Close (Esc)", "aria-label": "Close", "data-k": "story-build-x", onclick: () => endBuild() }, wiEl("x"));
    const grid = h("div.st-choices", ...whenChoices((t) => newWhen(normWhen([t], "all")), { addAll: (terms, J) => newWhen(normWhen(terms, J)) }).map((c) => {
      const b = h("button.st-choice", { type: "button", "data-k": `story-new-${c.k}`, "aria-label": c.long, title: c.title || c.long, style: `--kc:${WHEN_KINDS[c.k] ? kindColor(c.k) : "#3fc1b0"}` }, wiEl(c.icon), h("span.st-cn", c.short));
      b.onclick = () => c.fn(b);
      return b;
    }));
    buildEl = h("section.st-build", { "data-k": "story-build", role: "listitem" },
      h("div.st-top", h("span.st-kic", { style: "--kc:#3fc1b0" }, wiEl("plus")), h("span.st-title", "New rule"), close),
      h("div.st-sec", h("div.st-lab", h("span", "1 · When"), helpMark("What sets it off: an object (a switch hit, an enemy defeated, a chest opened…), Link entering the area, a talk, a flag or Link's state.")), grid),
      h("div.st-sec.st-later", h("div.st-lab", h("span", "2 · Then")), h("div.st-hint", "Pick what sets it off first.")));
    return buildEl;
  }
  // New's menu (Make it… on a picked object: the story gets that Then at once)
  function newMenu(anchor, then = null) {
    if (ro()) return;
    openMenu(anchor, (box) => {
      box.append(menuHead("When…"));
      for (const c of whenChoices((t) => newWhen(normWhen([t], "all"), then), { addAll: (terms, J) => newWhen(normWhen(terms, J), then) })) box.append(choiceItem(c, anchor));
    }, { cls: "st-menu" });
  }
  function talkMenu(anchor, pick) {
    castOf();
    const anc = anyAnchor(anchor);
    openMenu(anc, (box) => {
      const all = people(), game = gamePeople(), here = String(store().scope || "");
      // (your people here first, then the ones in other areas by the place's name; two of one name here say which (1 of 2) and a hovered row outlines its
      // piece, as the object lists do. Worked out once as the menu opens)
      const at = new Map();
      for (const o of editor.objects.all() || []) if (o && !o.ghost && o.character) at.set(String(o.character), o.hash);
      const setOf = (c) => String(c.set || here);
      const mine = [...all.filter((c) => setOf(c) === here), ...all.filter((c) => setOf(c) !== here)];
      const count = new Map(), nth = new Map();
      for (const c of mine) { const k = `${setOf(c)}|${c.name || c.id}`; count.set(k, (count.get(k) || 0) + 1); }
      box.append(menuHead("Your people"));
      if (!mine.length) box.append(h("div.st-none", "None yet: the Dialogue tab makes them."));
      for (const p of mine) {
        const n = String(p.name || p.id), k = `${setOf(p)}|${n}`, parts = [];
        if (setOf(p) !== here) parts.push(placeOf(setOf(p)));
        if (count.get(k) > 1) { const i = (nth.get(k) || 0) + 1; nth.set(k, i); parts.push(`${i} of ${count.get(k)}`); }
        const sub = parts.join(" · ");
        const b = menuItem(h("span.st-mi", h("span.st-cn", n), sub ? h("span.st-sub", sub) : null), () => pick(String(p.id)), { title: sub ? `${n} (${sub})` : n });
        if (at.has(String(p.id))) b.dataset.h = at.get(String(p.id));
        box.append(b);
      }
      box.addEventListener("pointerover", (e) => { const b = e.target.closest ? e.target.closest("[data-h]") : null; hoverTo(b ? b.dataset.h : null); });
      box.addEventListener("pointerleave", () => hoverTo(null));
      box.append(menuHead("The game's people here"));
      const gameBox = h("div.st-lrows");
      const fillGame = (l) => gameBox.replaceChildren(...(l.length ? l.slice(0, 60).map((p) => menuItem(h("span.st-mi", h("span.st-cn", p.name)), () => pick(p.who), { title: p.name }))
        : [h("div.st-none", cast ? "None in this area." : castFail && !castP ? "The game didn't answer: try again soon." : "Asking the game…")]));
      fillGame(game);
      box.append(gameBox);
      if (!cast) { const p = castOf(); if (p) p.then(() => { if (gameBox.isConnected) fillGame(gamePeople()); }); }
    }, { cls: "st-menu st-listmenu", width: 300, onClose: () => hoverTo(null) });
  }
  function flagMenu(anchor, pick, { act = false } = {}) {      // (act: a flag a step sets or clears, so no "Not set")
    const anc = anyAnchor(anchor);
    openMenu(anc, (box) => {
      box.append(menuHead("Flag"));
      const inp = h("input.z-input.st-lq", { type: "text", placeholder: "A flag's name", "aria-label": "Flag name", "data-k": "story-flag-in", maxlength: "80", spellcheck: "false" });
      const not = h("input", { type: "checkbox", "data-k": "story-flag-not" });
      const ok = h("button.z-btn.sm.tabc-logic", { type: "button", "data-k": "story-flag-ok" }, "Use it");
      const why = h("div.st-why");
      const list = h("div.st-lrows");
      const use = (f) => { if (!FLAG_NAME.test(f)) { why.textContent = "Letters, digits, _ and . (a letter first)."; return; } closeMenu(); pick(f, not.checked); };
      ok.onclick = () => use(inp.value.trim());
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); use(inp.value.trim()); } });
      let game = null;
      const fill = () => {
        const q = inp.value.trim().toLowerCase(), mine = ownFlags(), kids = [];
        const rows = [...mine.map((f) => ({ flag: f, label: null, group: "Your people's flags" })), ...(game || []).filter((x) => !mine.includes(x.flag))];
        const hit = q ? rows.filter((x) => x.flag.toLowerCase().includes(q) || (x.label && x.label.toLowerCase().includes(q))) : rows;
        let g = null;
        for (const x of hit.slice(0, 80)) {
          if (x.group !== g) { g = x.group; kids.push(menuHead(g)); }
          kids.push(menuItem(h("span.st-mi", h(x.label ? "span.st-cn" : "span.st-cn.st-raw", x.label || x.flag)), () => pick(x.flag, not.checked), { title: x.flag }));
        }
        if (!game) kids.push(h("div.st-none", "Asking the game for its flags…"));
        else if (!hit.length) kids.push(h("div.st-none", q ? "None match: Use it makes a flag of that name." : "No flags yet."));
        else if (hit.length > 80) kids.push(h("div.st-none", `${hit.length - 80} more: type to narrow it down.`));
        list.replaceChildren(...kids);
      };
      let ft = 0;
      inp.addEventListener("input", () => { why.textContent = ""; clearTimeout(ft); ft = setTimeout(fill, 100); });
      fill();
      storyFlags().then((x) => { game = x || []; if (list.isConnected) fill(); });
      box.append(inp, act ? null : h("label.st-not", not, "Not set (while it is not set)"), why, ok, list);
    }, { cls: "st-menu st-listmenu", width: 300 });
  }
  // + Add trigger: more things that set the rule off, one or several in one pick (joined with the rule's join; a second enemy beside an enemy means all of them;
  // several picked at once: the join the picker shows). One undo step
  function alsoMenu(anchor, st) {
    const own = new Set(st.when.terms.flatMap((t) => t.on));
    const add = (terms, J) => addTriggers(st, terms, J);
    picker(anchor, { mode: "when", title: "Add triggers", keep: own, join: st.when.terms.length > 1 ? st.when.join : null, done: add, onLink: (a) => linkMenu(a, (t) => add([t], "any"), false) });
  }
  // more triggers for a rule, with its join (a second enemy beside an enemy: all of them; else any; two or more already: the rule's). One undo step
  function addTriggers(st, terms, J) {
    const join = st.when.terms.length > 1 ? st.when.join : terms.length > 1 ? J : st.when.terms.every((u) => u.kind === "enemies") && terms.every((t) => t.kind === "enemies") ? "all" : st.when.terms.length ? "any" : J;
    const when = normWhen([...st.when.terms, ...terms], join);
    if (whenKey(when) === whenKey(st.when)) { toast("It already waits for that.", "info", { ms: 3000 }); return false; }
    return rewhen(st, when, terms.length > 1 ? "Add triggers" : "Add trigger");
  }
  // the picker's Link tab: Link entering the area (not with other Triggers of a cutscene: cutWhy), his state
  function linkMenu(anchor, add, load = true) {
    openMenu(anyAnchor(anchor), (box) => {
      box.append(menuHead("Link"));
      if (load) box.append(menuItem(h("span.st-mi", wiEl("load"), "Link enters the area"), () => add({ kind: "load", on: [], needs: "all", who: null, flag: null, not: false })));
      box.append(menuItem(h("span.st-mi", wiEl("check"), "Link's state…"), () => checkPick(anchor, (spec) => add({ kind: "check", on: [], needs: "all", who: null, flag: spec, not: false })), { title: "His hearts, rupees, tokens or ammo; his age; day or night; the Iron Boots" }));
    }, { cls: "st-menu" });
  }
  // several steps in one pick (decision 2: "tie five things to one switch in one pick"): every one checked first, all or nothing, then one undo step. An object whose
  // step another rule has: this rule's triggers are added there ("Add trigger there"), said in the toast
  function addSteps(st, xs, then, amount = null, opts = null, at = null) {
    if (ro() || !xs.length) return false;
    const srcs = sourcesOf(st);
    if (!srcs.length) return false;
    for (const x of xs) for (const s of srcs) { const why = srcWhy(s, x, then); if (why) { toast(`Can't: ${nm(x)}: ${why}.`, "warn", { ms: 7000 }); return false; } }
    const there = xs.filter((x) => { const o = slotStory(x, then, amount); return o && o.key !== st.key; });
    for (const x of there) { const o = slotStory(x, then, amount); if (o.when.terms.length > 1 && o.when.join === "all") { toast(`Can't: the ${nm(x)} is in “${titleOf(o)}”, which waits for all of its triggers. Add it alone and move it here.`, "warn", { ms: 9000 }); return false; } }
    const said = ORDER_SET.has(then) ? orderSay(then, amount, xs.length > 1) : sayOf(then, xs.length);
    let ok = false;
    ruleStep(st, `Then: ${xs.length} objects ${said}`, () => {
      for (const x of xs) {
        const o = slotOpts(x, then, amount);
        for (const s of srcs) ok = wireSrc(s, x, then, amount) || ok;
        if (there.includes(x)) { if (changes.slotNeeds) changes.slotNeeds(x, then, "any", amtOpt(then, amount)); }
        else if (srcs.length > 1 && changes.slotNeeds) changes.slotNeeds(x, then, st.when.join, amtOpt(then, amount));
        if (opts) putOpts(x, then, { ...opts, amount });      // (Same for others: its time and options, so they are one row)
        else if (o) putOpts(x, then, o);
        if (!there.includes(x) && !opts) waitAt(st, x, then, amount, at, !!o);
      }
      return ok;
    });
    if (ok) {
      madeRule(st);
      if (!flashKey) flashKey = st.key;
      const mine = xs.filter((x) => !there.includes(x));
      toast(`${cap(mine.length ? `${countNamesOf(mine)} ${ORDER_SET.has(then) ? orderSay(then, amount, mine.length > 1) : sayOf(then, mine.length)} when ${whenSay(st.when)}.` : "")}${there.length ? ` ${countNamesOf(there)}: this rule's trigger added in ${there.length > 1 ? "their rules" : `“${titleOf(slotStory(there[0], then, amount))}”`}.` : ""}`.trim(),
        "info", { ms: there.length ? 9000 : 5000, actions: undoAction() });
    }
    return ok;
  }
  const countNamesOf = (xs) => (xs.length > 3 ? `${xs.length} objects` : xs.map(nm).join(xs.length === 2 ? " and " : ", "));
  // SAME FOR OTHERS (a step's copy tool): the picker of the objects that can do that very thing; the ticked ones join the same line (its time and options)
  function sameFor(anchor, st, r) {
    const o = r.items[0] ? slotOpts(r.items[0].target, r.then, r.amount) : null;
    picker(anchor, { mode: "then", title: "Same for others", same: { then: r.then }, tabs: false, keep: new Set(r.targets), done: (xs) => addSteps(st, xs, r.then, r.amount, o) });
  }
  function storyMenu(anchor, st, rename = null) {
    openMenu(anchor, (box) => {
      box.append(menuHead("Rule"));
      if (rename && !ro() && changes.setRuleName && st.id) box.append(menuItem(h("span.st-mi", wiEl("pencil"), "Rename"), () => rename()));
      const objs = [...objectsOf(st)].filter((x) => obj(x));
      if (objs.length) box.append(menuItem(h("span.st-mi", wiEl("pick"), "Select its objects"), () => { quietSel = true; if (editor.select) editor.select(objs); quietSel = false; }));
      if (!ro()) {
        box.append(menuItem(h("span.st-mi", wiEl("plus"), "Add trigger…"), () => alsoMenu(anchor, st)));
        box.append(menuItem(h("span.st-mi", wiEl("bin"), st.draft ? "Throw away" : "Delete rule"), () => removeStory(st), { cls: "danger", title: "The rule and its cutscenes go; its objects stay" }));
      }
    }, { cls: "st-menu", alignRight: true });
  }
  // a rule deleted: its wires and its place in the list, one undo step (a draft of this browser: let go)
  function removeStory(st) {
    if (st.draft && !st.kept) { dropDraft(st.key); queue(); return; }
    const items = st.rows.flatMap((r) => r.items);
    if (step("Delete rule", () => { let a = dropSlots(st, items); if (st.id && changes.removeRule) a = !!changes.removeRule(st.id) || a; return a; })) toast("Rule deleted. Its objects stay.", "info", { ms: 5000, actions: undoAction() });
  }
  // a step taken off (or one of its objects): the rule stays, "Nothing happens yet" when it was the last
  function dropRow(st, r, only = null) {
    const items = only ? r.items.filter((it) => it.target === only) : r.items;
    if (ruleStep(st, only ? `Take ${nm(only)} off` : "Take it off", () => dropSlots(st, items))) toast(`${only ? nm(only) : "It"} taken off. Objects stay.`, "info", { ms: 4000, actions: undoAction() });
  }
  function rowMenu(anchor, st, r) {
    openMenu(anchor, (box) => {
      if (r.type === "slot") {
        const it = r.items[0], a = obj(it.target), s = a && B.slotFor ? B.slotFor(a, it.then) : null;
        box.append(menuHead(r.targets.length > 1 ? `${r.targets.length} objects` : nm(it.target)));
        if (r.items.some((y) => FOCUS_OK.has(y.then)))
          box.append(menuItem(h("span.st-mi", wiEl("camera"), "The camera shows it"), () => setOnCamera(st, r, !r.lead), { on: !!r.lead, title: "The cutscene's camera goes to it first; it happens when the camera is there" }));
        const cutRow = st.rows.find((x) => x.type === "cut"), shots = cutRow ? shotTimes(cutRow.steps || []).arr : [];
        if (shots.length > 1 || (shots.length === 1 && !r.lead)) {
          box.append(menuHead("Waits for the camera"));
          shots.forEach(([i, at], n) => box.append(menuItem(h("span.st-mi", wiEl("camera"), h("span.st-cn", `Shot ${n + 1}: ${nm(String(cutRow.steps[i].look))}, ${fmtT(at)}`)),
            () => leadShot(st, r, cutRow, i), { on: !!r.lead && r.lead.shot === i, title: "It happens when this shot's camera gets there" })));
        }
        if (s && s.staysDone) { const now = B.slotNow(it.target, s); box.append(menuItem(h("span.st-mi", wiEl("loop"), B.staysLabel(s)), () => each(r, now.stays ? "Not kept" : "Stays done", (y, ys) => ys && ys.staysDone && changes.slotStays(y.target, y.then, !now.stays)), { on: now.stays, title: "Kept when Link leaves the area and comes back" })); }
        const ks = MAKES[r.then] ? r.targets.map((x) => obj(x)).filter(Boolean) : [];
        if (ks.length === 1) {
          const x = r.targets[0], kinds = (B.kindsOf(ks[0]) || []).filter((k) => MAKES[r.then].includes(k) && (B.data.combos || []).some((c) => c.when === k && c.buildable));
          if (kinds.length) {
            box.append(menuHead("Then, when it…"));
            for (const k of kinds) box.append(menuItem(h("span.st-mi", wiEl(k), kindItem(k, ks[0].type).replace(/^(?!Link )./, (c) => c.toLowerCase())), () => { flashKey = addDraft(normWhen([{ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false }], "all"), st.id); filterSel = null; queue(); }));
          }
        }
        box.append(menuItem(h("span.st-mi", wiEl("bin"), "Take it off"), () => dropRow(st, r), { cls: "danger", title: "The object leaves this rule but stays in the map" }));
      } else if (r.type === "studio") {
        box.append(menuItem(h("span.st-mi", wiEl("camera"), "Open in Cut Studio"), () => { if (changes.cutStudioPanel) changes.cutStudioPanel.open(r.id); }));
        box.append(menuItem(h("span.st-mi", wiEl("bin"), "Take the cutscene off"), () => dropRow(st, r), { cls: "danger" }));
      } else {
        const q = r.type === "sound" ? (r.steps || []).map((x, i) => [x, i]).filter(([x]) => isQuick(x)) : [];
        if (q.length > 1) {
          box.append(menuHead("Take off"));
          for (const [x, i] of q) box.append(menuItem(h("span.st-mi", wiEl(isAct(x) ? actIcon(x) : "sound"), h("span.st-cn", isAct(x) ? actSay(x) : SOUNDS[x.sound] || MUSIC[x.music] || "Sound")), () => {
            const left = r.steps.filter((_, j) => j !== i);
            setSteps(r.id, left.some(isQuick) ? left : [], "Take a step off");
          }));
        }
        const sounds = q.every(([x]) => !isAct(x));
        box.append(menuItem(h("span.st-mi", wiEl("bin"), r.type === "sound" ? (q.length > 1 ? "Take them all off" : sounds ? "Take the sound off" : "Take it off") : "Take the cutscene off"), () => dropRow(st, r), { cls: "danger" }));
      }
    }, { cls: "st-menu", alignRight: true });
  }
  // another Then for the same objects (Opens → Closes): their wires moved to that slot, times and tags kept, one undo step
  function verbMenu(anchor, st, r) {
    const common = r.targets.map((x) => (B.slotsOf(obj(x)) || []).map((s) => s.then)).reduce((p, q) => p.filter((t) => q.includes(t)));
    const opts = common.filter((t) => t !== r.then);
    if (!opts.length) { toast(`The ${r.targets.length > 1 ? "objects only" : `${nm(r.targets[0])} only`} ${sayOf(r.then, r.targets.length)}.`, "info", { ms: 4000 }); return; }
    openMenu(anchor, (box) => {
      box.append(menuHead("Instead it…"));
      for (const t of opts) box.append(menuItem(h("span.st-mi", wiEl(fxOf(t).icon), ORDER_SET.has(t) ? orderSay(t, ORDER_NUM.has(t) ? (t === CHANNEL_THEN) === (r.then === CHANNEL_THEN) && r.amount || AMT(t)[0] : null, r.targets.length > 1) : sayOf(t, r.targets.length)), () => reThen(st, r, t)));
    }, { cls: "st-menu" });
  }
  function reThen(st, r, then) {
    const srcs = itemSources(st, r);      // (its own extra causes go with it)
    for (const it of r.items) for (const s of srcs) {
      const why = s.from === null ? freeWhy(s.kind, then) : (() => { const c = B.wireCheck(s.from, it.target, then, s.kind, s.flag || null); return c.ok || c.already ? null : c.why || "The build refuses it"; })();
      if (why && !/Already wired to this object's other slot|Already/.test(why)) { toast(`Can't: ${why}.`, "warn", { ms: 7000 }); return; }
    }
    const amt = ORDER_NUM.has(then) ? (then === CHANNEL_THEN) === (r.then === CHANNEL_THEN) && r.amount || AMT(then)[0] : null;      // (a channel is no amount: each its own)
    let ok = false;
    ruleStep(st, `Instead: ${ORDER_SET.has(then) ? orderSay(then, amt, r.targets.length > 1) : sayOf(then, r.targets.length)}`, () => {
      for (const it of r.items) {
        const o = slotOpts(it.target, it.then, it.amount);
        for (const s of srcs) unwireSrc(s, it.target, it.then, it.amount);
        for (const s of srcs) ok = wireSrc(s, it.target, then, amt) || ok;
        if (srcs.length > 1 && changes.slotNeeds) changes.slotNeeds(it.target, then, (r.extra || []).length ? r.join : st.when.join, amtOpt(then, amt));
        if (o && WAIT_OK.has(then)) putOpts(it.target, then, { ...o, amount: amt, camera: false, scene: then === "chest_appear" ? o.scene : true });
      }
      return ok;
    });
    if (!ok) toast("Can't: the build refuses it.", "warn", { ms: 6000 });
  }
  // THE CAMERA SHOWS IT (the graph's Focus node): a shot of each of the row's objects in the story's cutscene (made if it has none), acting on it; off takes it out
  // an older wire's own Focus cutscene (then.camera): how long after its camera starts the object acts (then.camera_lead; 2 s, the usual, writes nothing), or off
  function oldCamMenu(anchor, r) {
    if (ro() || !anchor) return;
    const now = r.cameraLead === null || r.cameraLead === undefined ? CAMERA_LEAD[2] : r.cameraLead;
    openMenu(anchor, (box) => {
      box.append(menuHead("Old camera"));
      const inp = h("input.z-input.st-num", { type: "number", min: String(CAMERA_LEAD[0]), max: String(CAMERA_LEAD[1]), step: "0.5", value: String(now), "data-k": "story-oldcam-lead", "aria-label": "Seconds after the camera starts" });
      const set = () => {
        const v = Number(inp.value);
        if (inp.value === "" || !Number.isFinite(v)) { inp.value = String(now); return; }
        const nv = Math.round(Math.min(CAMERA_LEAD[1], Math.max(CAMERA_LEAD[0], v)) * 10) / 10;
        if (nv !== now && changes.slotCameraLead) each(r, "Camera time", (y) => changes.slotCameraLead(y.target, y.then, nv === CAMERA_LEAD[2] ? null : nv));
        closeMenu();
      };
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); set(); } });
      inp.addEventListener("change", set);
      box.append(h("div.st-not", "Acts", inp, "s after the camera starts"));
      box.append(menuItem(h("span.st-mi", wiEl("x"), "Turn it off"), () => each(r, "No camera", (y) => changes.slotCamera(y.target, y.then, false)), { title: "The object acts with no camera of its own" }));
    }, { cls: "st-menu", width: 260 });
  }
  // a row's objects acted on by one shot of the story's cutscene (taken off the others): the build's lead, oot/cutscene.py timeline. One undo step
  function leadShot(st, r, cutRow, i) {
    if (ro()) return;
    const xs = r.items.filter((it) => FOCUS_OK.has(it.then)).map((it) => it.target);
    if (!xs.length) return;
    const steps = cutRow.steps.map((s, j) => {
      if (!("look" in s)) return s;
      const acts = (s.acts || []).map(String).filter((x) => !xs.includes(x));
      if (j === i) acts.push(...xs);
      const out = { ...s };
      if (acts.length) out.acts = acts; else delete out.acts;
      return out;
    });
    if (steps[i].acts && steps[i].acts.length > MAX_ACTS) { toast(`At most ${MAX_ACTS} objects in one shot.`, "warn", { ms: 5000 }); return; }
    setSteps(cutRow.id, steps, "Waits for the camera");
  }
  function setOnCamera(st, r, on) {
    if (ro()) return;
    const cutRow = st.rows.find((x) => x.type === "cut"), targets = r.items.filter((it) => FOCUS_OK.has(it.then)).map((it) => it.target);
    if (on) {
      const why = cutWhy(st.when);
      if (why) { toast(`Can't: ${why}.`, "warn", { ms: 6000 }); return; }
      if (!cutRow) { addCut(st, targets.map((x) => ({ look: x, move: LIMITS.move[2], hold: LIMITS.hold[2], acts: [x] }))); return; }
      const steps = cutRow.steps.map((s) => ({ ...s, ...(s.acts ? { acts: s.acts.slice() } : {}) }));
      for (const x of targets) {
        const at = steps.find((s) => "look" in s && String(s.look) === x);
        if (at) { at.acts = [...new Set([...(at.acts || []), x])]; continue; }
        if (steps.length >= MAX_STEPS) { toast(`At most ${MAX_STEPS} steps in a cutscene.`, "warn", { ms: 5000 }); break; }
        steps.push({ look: x, move: LIMITS.move[2], hold: LIMITS.hold[2], acts: [x] });
      }
      if (steps.some((s) => (s.acts || []).length > MAX_ACTS)) { toast(`At most ${MAX_ACTS} objects in one shot.`, "warn", { ms: 5000 }); return; }
      setSteps(cutRow.id, steps, "The camera shows it");
      return;
    }
    // (off: out of every shot's acts; a shot that only looked at it goes)
    for (const row of st.rows.filter((x) => x.type === "cut")) {
      const steps = row.steps.map((s) => ("look" in s ? { ...s, ...(s.acts ? { acts: s.acts.filter((y) => !targets.includes(String(y))) } : {}) } : s))
        .filter((s) => !("look" in s) || !targets.includes(String(s.look)) || (s.acts && s.acts.length));
      const clean = steps.map((s) => ("look" in s && s.acts && !s.acts.length ? (({ acts, ...rest }) => rest)(s) : s));
      if (JSON.stringify(clean) !== JSON.stringify(row.steps)) setSteps(row.id, clean, "The camera doesn't show it");
    }
  }
  // THE OBJECT'S SHEET (decision 4; the study's section 6): everything one object does, two lenses on the same rules. "Sets off": a line per rule it starts
  // ("When it is defeated → Small Chest appears, Keese appears · Clear the room"), then a pill for each thing it can do that no rule uses yet (one click starts that
  // rule). "Done to it": a line per thing done to it, all its causes together, named by the rule each comes from, "+ also when" on it (the card's own picker);
  // filmed by a cutscene's shot; then a pill for each thing that can be done to it and is not yet. From a chip's click, Properties' Logic button, the 3D selection.
  // Worked out from the model when it is painted (one pass over the rules; the model is made once per change)
  let sheetX = null, sheetCache = null;
  // THE 3D LINES (decision 4): only the picked rule's, or the sheet's object's, while the page stands aside to show them (wires.js only); null: as before
  function showLines(keys) { const W = editor.maker && editor.maker.wires; if (W && "only" in W) W.only = keys && keys.size ? keys : null; }
  const ruleLines = (st) => new Set(st ? st.rows.filter((r) => r.type === "slot").flatMap((r) => r.targets.map((x) => `${x}|${r.then}`)) : []);
  function objectLines(x) {
    const S0 = sheetOf(x, model()), out = new Set();
    for (const d of S0.done) out.add(`${x}|${d.r.then}`);
    for (const s of S0.sets) for (const r of s.extra ? [s.r] : s.st.rows) if (r && r.type === "slot") for (const y of r.targets) out.add(`${y}|${r.then}`);
    return out;
  }
  // (`x`: one object, or a list of them: two or more, the sheet for several)
  function openSheet(x) {
    if (Array.isArray(x)) { const xs = [...new Set(x.map(String))]; if (!xs.length) return; x = xs.length === 1 ? xs[0] : xs; }
    if (!x) return;
    sheetX = Array.isArray(x) ? x : String(x);
    sheetCache = null;
    if (host && host.sheet) host.sheet(sheetX);
    queue();
    if (isOpen()) paint();
  }
  function closeSheet() { if (!sheetX) return; sheetX = null; sheetCache = null; if (host && host.sheet) host.sheet(null); if (isOpen()) paint(); }
  function sheetOf(x, m) {
    const sets = [], done = [], shot = [];
    for (const st of m.list) {
      const own = st.when.terms.find((t) => t.on.includes(x));
      if (own) sets.push({ st, t: own, extra: false });
      st.rows.forEach((r) => {
        const ex = (r.extra || []).find((t) => t.on.includes(x));
        if (ex && !own) sets.push({ st, t: ex, extra: true, r });
        if (r.type === "slot" && r.targets.includes(x)) done.push({ st, r });
        if (r.steps && r.steps.some((s) => "look" in s && (String(s.look) === x || (s.acts || []).map(String).includes(x)))) shot.push({ st, r });
      });
    }
    return { sets, done, shot };
  }
  function sheetEl(x) {
    const m = model(), a = obj(x), S0 = sheetOf(x, m);
    const sig = JSON.stringify([x, !!a, ro(), epoch, S0.sets.map((s) => [s.st.key, termKey(s.t)]), S0.done.map((d) => [d.st.key, d.r.then, d.r.t, (d.r.extra || []).map(termKey)]), S0.shot.map((s) => s.st.key), m.list.length]);
    if (sheetCache && sheetCache.sig === sig && sheetCache.m === m) return sheetCache.el;
    const kc = kindColorOf(x), n = a ? nm(x) : "Deleted object", where = twinOf(x), uses = new Set([...S0.sets, ...S0.done, ...S0.shot].map((y) => y.st.key)).size;
    const kit = (() => { try { const k = a && changes.kitPieceOf ? changes.kitPieceOf(a.type) : null; return k && k.tab ? k.tab[0].toUpperCase() + k.tab.slice(1) : null; } catch (e) { return null; } })();
    const sub = [kit, where, !a ? "Deleted from the map" : uses ? `in ${uses} ${uses === 1 ? "rule" : "rules"}` : "in no rule yet"].filter(Boolean).join(" · ");
    const icon = a && B.canWire && B.canWire(a) ? (B.kindsOf(a) || [])[0] : a && B.slotsOf && (B.slotsOf(a) || [])[0] ? fxOf(B.slotsOf(a)[0].then).icon : "plus";
    const close = h("button.z-ibtn", { type: "button", title: "Close (Esc)", "aria-label": "Close", "data-k": "sheet-close", onclick: () => closeSheet() }, wiEl("x"));
    const show = a ? h("button.lg-btn.sm", { type: "button", "data-k": "sheet-show", title: "Steps the page aside: the object in 3D, its lines drawn", onclick: () => { showLines(objectLines(x)); goTo(x); } }, wiEl("eye"), "Show in 3D") : null;
    const head = h("div.sh-head", { style: `--kc:${kc}` }, h("span.sh-big", wiEl(icon || "plus")), h("div.sh-name", h("b", { title: n }, n), h("span", { title: sub }, sub)), show, close);
    const link = (st) => h("button.sh-rule", { type: "button", "data-k": "sheet-rule", "data-key": st.key, title: `Go to “${titleOf(st)}”`, onclick: () => { closeSheet(); goRule(st.key); } }, titleOf(st));
    const ruleSteps = (st) => { const t = st.rows.slice(0, 3).map((r) => (r.type === "slot" ? rowText(r) : r.type === "sound" ? rowText(r) : "a cutscene")).join(", "); return st.rows.length ? `${cap(t)}${st.rows.length > 3 ? ` +${st.rows.length - 3}` : ""}` : "Nothing happens yet"; };
    // sets off
    const setsBox = h("div.sh-lines");
    for (const s of S0.sets) {
      const w = NO_PIECE.has(s.t.kind) ? termWords(s.t) : kindLabel(s.t.kind, (a || {}).type).replace(/^It /, "it ").replace(/…$/, "");
      setsBox.append(h("div.sh-line", { "data-k": "sheet-sets" }, h("span.sh-what", wiEl(s.t.kind), h("span", `When ${w}${s.extra ? " (also)" : ""}`)), h("span.sh-by", wiEl("arrow"), h("span", ruleSteps(s.st))), link(s.st)));
    }
    const usedK = new Set(S0.sets.map((s) => s.t.kind));
    const freeK = a && B.canWire && B.canWire(a) ? (B.kindsOf(a) || []).filter((k) => !usedK.has(k) && (B.data.combos || []).some((c) => c.when === k && c.buildable)) : [];
    if (!ro() && freeK.length) setsBox.append(h("div.sh-unused", ...freeK.map((k) => h("button.st-add", { type: "button", "data-k": "sheet-start", title: "A new rule that starts from this", onclick: () => { closeSheet(); startStory(x, k); } }, wiEl("plus"), `When ${kindLabel(k, a.type).replace(/^It /, "it ").replace(/…$/, "")}`))));
    if (!S0.sets.length && !freeK.length) setsBox.append(h("div.sh-none", a && B.canWire && B.canWire(a) ? "It sets nothing off yet." : "This object can't set anything off."));
    // done to it
    const doneBox = h("div.sh-lines");
    for (const d of S0.done) {
      const r = d.r, causes = { terms: [...d.st.when.terms.filter((t) => !(r.missing || []).some((u) => termKey(u) === termKey(t))), ...(r.extra || [])], join: (r.extra || []).length ? r.join : d.st.when.join };
      const verb = ORDER_SET.has(r.then) ? orderSay(r.then, r.amount) : sayOf(r.then, 1, r.how);
      const add = ro() ? null : h("button.st-alsoadd", { type: "button", "data-k": "sheet-also", title: "Another cause for this: it also happens when…" }, wiEl("plus"), "also when");
      if (add) add.onclick = (e) => { e.stopPropagation(); alsoPick(add, d.st, r); };
      doneBox.append(h("div.sh-line", { "data-k": "sheet-done" }, h("span.sh-what", wiEl(fxOf(r.then).icon), h("span", cap(verb || "Teleports Link here"))),
        h("span.sh-by", h("span", `when ${causes.terms.length ? whenSay(causes) : "nothing"}${r.t ? ` · ${fmtAfter(r.t)}` : ""}`), add), link(d.st)));
    }
    for (const s of S0.shot) doneBox.append(h("div.sh-line", { "data-k": "sheet-shot" }, h("span.sh-what", wiEl("camera"), h("span", "Filmed")), h("span.sh-by", h("span", "the camera shows it")), link(s.st)));
    const usedT = new Set(S0.done.map((d) => d.r.then));
    const freeT = a && B.slotsOf ? (B.slotsOf(a) || []).filter((s) => !usedT.has(s.then)) : [];
    if (!ro() && freeT.length) {
      const pills = freeT.slice(0, 12).map((s) => {
        const b = h("button.st-add", { type: "button", "data-k": "sheet-make", title: `A new rule: what makes the ${n} ${ORDER_SET.has(s.then) ? ORDERS[s.then].bare || ORDERS[s.then].menu : sayOf(s.then, 1)}?` }, wiEl("plus"), ORDER_SET.has(s.then) ? ORDERS[s.then].menu.replace(/…$/, "") : cap(sayOf(s.then, 1)) || "Teleport Link here");
        b.onclick = () => newMenu(b, { target: x, then: s.then });
        return b;
      });
      doneBox.append(h("div.sh-unused", ...pills));
    }
    if (!S0.done.length && !S0.shot.length && !freeT.length) doneBox.append(h("div.sh-none", a && B.slotsOf && (B.slotsOf(a) || []).length ? "No rule changes it yet." : "Nothing can be done to this object."));
    const el = h("section.st-sheet", { "data-k": "logic-sheet", "data-h": x, style: `--kc:${kc}` }, head,
      h("div.sh-sec", h("div.st-lab", h("span", "Sets off"), helpMark("Rules this object starts. One click on a + starts a new rule from it.")), setsBox),
      h("div.sh-sec", h("div.st-lab", h("span", "Done to it"), helpMark("Everything rules do to this object, with what sets each off and the rule it is in. The game keeps one set of triggers for each thing done: + also when adds another.")), doneBox));
    sheetCache = { sig, el, m };
    return el;
  }
  // a story with its first source and kind
  function startStory(x, k) { flashKey = addDraft(normWhen([{ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false }], "all")); filterSel = null; queue(); }

  // ---- THE PAGE'S OBJECTS LIST (the study's section 3, the Rules | Objects switch; a design decision, 2026-12-02): every object that takes part in a rule (and,
  // with words typed in Find, every object that could), its kind and its part: "sets off 2 · 3 done to it". Worked out once per change of the model
  // (one pass over the rules), never per paint or per row
  const TAB_NAME = { enemies: "Enemies", switches: "Switches", logic: "Logic Boxes", doors: "Doors", platforms: "Platforms", climbing: "Climbing", hazards: "Hazards", treasure: "Treasure",
    props: "Props", plants: "Plants", buildings: "Buildings", structures: "Structures", cliffs: "Cliffs", people: "People" };
  // (an object's kind, as the Toolbox names it, and its colour: kindColorOf's own way, its name too)
  // (by its type, kept while the kit and the wire rules are the same: a kind never changes with an edit, so 6,000 objects are looked at once, not once a change)
  let kiMemo = { kit: null, data: null, m: new Map() };
  function kindInfo(x) {
    const a = obj(x);
    if (!a) return { label: "Missing", color: "#ee6b6b" };
    const kit = editor.maker && editor.maker.kit;
    if (kiMemo.kit !== kit || kiMemo.data !== B.data) kiMemo = { kit, data: B.data, m: new Map() };
    const k0 = `${a.type}|${a.added ? 1 : 0}`;
    let v = kiMemo.m.get(k0);
    if (!v) { v = kindInfoOf(a); v.icon = iconOfA(a); kiMemo.m.set(k0, v); }
    return v;
  }
  function kindInfoOf(a) {
    let tab = null;
    try { const k = changes.kitPieceOf ? changes.kitPieceOf(a.type) : null; tab = k && k.tab && K[k.tab] ? k.tab : null; } catch (e) { tab = null; }
    if (tab) return { label: TAB_NAME[tab] || cap(tab), color: K[tab] };
    const w = B.canWire && B.canWire(a) ? (B.kindsOf(a) || [])[0] : null;
    if (w && WHEN_KINDS[w]) return { label: WHEN_KINDS[w][0], color: WHEN_KINDS[w][1] };
    const s = (B.slotsOf ? B.slotsOf(a) : [])[0], t = s && (THEN_TAB[s.then] || (FOE_SET.has(s.then) ? "enemies" : null));
    return t ? { label: TAB_NAME[t] || cap(t), color: K[t] } : { label: "Other", color: "#8a93a6" };
  }
  const iconOfA = (a) => (a && B.canWire && B.canWire(a) ? (B.kindsOf(a) || [])[0] || "plus" : a && B.slotsOf && (B.slotsOf(a) || [])[0] ? fxOf(B.slotsOf(a)[0].then).icon : "plus");
  const iconOf = (x) => { const a = obj(x); return a ? kindInfo(x).icon : "plus"; };
  let roleMemo = { m: null, ep: -1, map: null };
  function objectRoles(m = model()) {
    if (roleMemo.m === m && roleMemo.ep === epoch) return roleMemo.map;
    const map = new Map(), get = (x) => { let e = map.get(x); if (!e) map.set(x, (e = { sets: new Set(), done: 0, rules: new Set() })); return e; };
    for (const st of m.list) {
      for (const t of st.when.terms) for (const x of t.on) { const e = get(String(x)); e.sets.add(st.key); e.rules.add(st.key); }
      for (const r of st.rows) {
        for (const t of r.extra || []) for (const x of t.on) { const e = get(String(x)); e.sets.add(st.key); e.rules.add(st.key); }
        if (r.type === "slot") for (const x of r.targets) { const e = get(x); e.done++; e.rules.add(st.key); }
        if (r.steps) for (const s of r.steps) if ("look" in s) { const e = get(String(s.look)); e.done++; e.rules.add(st.key); }
      }
    }
    roleMemo = { m, ep: epoch, map };
    return map;
  }
  let olMemo = null;
  function objectList(q = "") {
    const m = model(), qq = String(q || "").trim().toLowerCase();
    if (olMemo && olMemo.m === m && olMemo.ep === epoch && olMemo.q === qq) return olMemo.out;
    const R = objectRoles(m), xs = new Set(R.keys());
    if (qq) { for (const r of sourceRows()) xs.add(r.x); for (const r of targetRows()) xs.add(r.x); }      // (Find: every object that could take part)
    const items = [];
    for (const x of xs) {
      const name = nm(x);
      if (qq && !name.toLowerCase().includes(qq)) continue;
      const role = R.get(x), k = kindInfo(x);
      items.push({ x, name, gone: !obj(x), label: k.label, color: k.color, icon: iconOf(x), sets: role ? role.sets.size : 0, done: role ? role.done : 0, rules: role ? role.rules.size : 0, twin: twinOf(x) });
    }
    items.sort((p, o) => (p.gone - o.gone) || p.label.localeCompare(o.label) || p.name.localeCompare(o.name, undefined, { numeric: true }));
    const groups = [];
    for (const it of items) { const g = groups[groups.length - 1]; if (g && g.label === it.label) g.rows.push(it); else groups.push({ id: `obj:${it.label}`, label: it.label, color: it.color, rows: [it] }); }
    for (const g of groups) g.n = g.rows.length;
    const out = { items, groups, n: items.length, q: qq };
    olMemo = { m, ep: epoch, q: qq, out };
    return out;
  }
  // (an object's part, said short: "sets off 2 · 3 done to it", "in no rule yet")
  const partSay = (it) => (it.gone ? "Deleted from the map" : it.sets || it.done ? [it.sets ? `sets off ${it.sets}` : "", it.done ? `${it.done} done to it` : ""].filter(Boolean).join(" · ") : "in no rule yet");

  // THE SHEET FOR SEVERAL (the study's section 6, "Several objects selected"): what they have in common, as starts ("When these are defeated", "Same for these:
  // Open"), then each one's part, a line each with its rules
  function sheetManyEl(xs) {
    const m = model(), live = xs.filter((x) => obj(x)), R = objectRoles(m);
    const sig = JSON.stringify([xs, live.length, ro(), epoch, B.data ? 1 : 0]);
    if (sheetCache && sheetCache.sig === sig && sheetCache.m === m) return sheetCache.el;
    const as = live.map(obj), names = xs.map(nm).join(", ");
    const close = h("button.lg-ibtn", { type: "button", title: "Close (Esc)", "aria-label": "Close", "data-k": "sheet-close", onclick: () => closeSheet() }, wiEl("x"));
    const show = live.length ? h("button.lg-btn.sm", { type: "button", "data-k": "sheet-show", title: "Steps the page aside: these selected in 3D, their lines drawn",
      onclick: () => { const ls = new Set(); for (const x of live) for (const k of objectLines(x)) ls.add(k); showLines(ls); quietSel = true; if (editor.select) editor.select(live); quietSel = false; if (host && host.peek) host.peek(live); lookAt(obj(live[0])); } }, wiEl("eye"), "Show in 3D") : null;
    const head = h("div.sh-head", { style: "--kc:var(--lg)" }, h("span.sh-big", wiEl("pick")), h("div.sh-name", h("b", `${xs.length} objects`), h("span", { title: names }, names)), show, close);
    // in common: what each of them can set off, and what can be done to each
    const ks = as.length ? (B.kindsOf(as[0]) || []).filter((k) => as.every((a) => B.canWire && B.canWire(a) && (B.kindsOf(a) || []).includes(k)) && (B.data.combos || []).some((c) => c.when === k && c.buildable)) : [];
    const lists = as.map((a) => (B.slotsOf ? B.slotsOf(a) || [] : []).map((s) => s.then)), ts = lists.length ? lists[0].filter((t) => lists.every((l) => l.includes(t))) : [];
    const allFoes = as.length && as.every((a) => (B.kindsOf(a) || [])[0] === "enemies");
    const whenThese = (k) => (k === "near" ? "When Link enters these" : k === "door" ? "When Link goes through these" : REPORT.has(k) ? `When these ${foeDid(k, null, true)}` : `When these are ${didWord(k, (as[0] || {}).type)}`);
    const setsBox = h("div.sh-lines");
    if (!ro() && ks.length) setsBox.append(h("div.sh-unused", ...ks.map((k) => h("button.st-add", { type: "button", "data-k": "sheet-many-start", title: `A new rule: ${whenThese(k).toLowerCase()} (${allFoes ? "all of them" : "any one of them"}; the card changes it)`,
      onclick: () => { closeSheet(); stepNext = true; newWhen(normWhen(live.map((x) => ({ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false })), allFoes ? "all" : "any")); } }, wiEl("plus"), whenThese(k)))));
    else setsBox.append(h("div.sh-none", live.length ? "They have nothing in common that sets something off." : "Deleted from the map."));
    const doneBox = h("div.sh-lines");
    if (!ro() && ts.length) doneBox.append(h("div.sh-unused", h("span.sh-lead", "Same for these:"), ...ts.slice(0, 12).map((t) => {
      const b = h("button.st-add", { type: "button", "data-k": "sheet-many-make", title: `A new rule: what makes these ${live.length} ${sayOf(t, live.length)}?` }, wiEl("plus"), ORDER_SET.has(t) ? ORDERS[t].menu.replace(/…$/, "") : cap(sayOf(t, live.length)) || "Teleport Link here");
      b.onclick = () => newMenu(b, { targets: live, then: t });
      return b;
    })));
    else doneBox.append(h("div.sh-none", live.length ? "Nothing can be done to all of them alike." : "Deleted from the map."));
    // each one's part: its name, what it does in short, the rules it is in (a click goes there)
    const each = h("div.sh-lines");
    for (const x of xs.slice(0, 24)) {
      const role = R.get(x), it = { gone: !obj(x), sets: role ? role.sets.size : 0, done: role ? role.done : 0 };
      const links = role ? [...role.rules].slice(0, 3).map((k) => m.byKey.get(k)).filter(Boolean).map((st) => h("button.sh-rule", { type: "button", "data-k": "sheet-rule", "data-key": st.key, title: `Go to “${titleOf(st)}”`, onclick: () => { closeSheet(); goRule(st.key); } }, titleOf(st))) : [];
      each.append(h("div.sh-line.sh-one", { "data-k": "sheet-many-one" }, h("span.sh-what", chip(x)), h("span.sh-by", h("span", partSay(it))), h("span.sh-links", ...links)));
    }
    if (xs.length > 24) each.append(h("div.sh-none", `${xs.length - 24} more: pick fewer to see each one.`));
    const el = h("section.st-sheet.many", { "data-k": "logic-sheet", "data-many": String(xs.length), style: "--kc:var(--lg)" }, head,
      h("div.sh-sec", h("div.st-lab", h("span.st-labt", wiEl("foe_stun"), "Sets off"), helpMark("What all of them can set off: one click starts a rule from all of them at once.")), setsBox),
      h("div.sh-sec", h("div.st-lab", h("span.st-labt", wiEl("arrow"), "Done to them"), helpMark("What can be done to every one of them: one click, then what sets it off, and it is one step of them all.")), doneBox),
      h("div.sh-sec", h("div.st-lab", h("span.st-labt", wiEl("pick"), "Each one")), each));
    sheetCache = { sig, el, m };
    return el;
  }

  // ---- THE EMPTY PAGE (the study's section 8; a design decision, 2026-12-02): what a rule is in one line, and three starts in words, each one click into the picker:
  // From an object, When Link enters, From what is selected (only when something that can set something off is selected in 3D). A start's When made, its step
  // picker opens at once (stepNext)
  let blankC = null, stepNext = false;
  function blankEl() {
    const sel = selection().filter((x) => { const a = obj(x); return a && B.canWire && B.canWire(a); });
    const sig = `${ro()}|${sel.join(",")}|${epoch}`;
    if (blankC && blankC.sig === sig) return blankC.el;
    const made = (terms, J) => { stepNext = true; newWhen(normWhen(terms, J || "all")); };
    const start = (k, icon, title, say, fn) => { const b = h("button.lg-start", { type: "button", "data-k": `logic-start-${k}`, title: say }, h("b", wiEl(icon), title), h("span", say)); b.onclick = () => fn(b); return b; };
    const starts = ro() ? null : h("div.lg-starts",
      start("object", "pick", "From an object", "Pick what sets it off: a switch, an enemy, a chest.", (b) => picker(b, { mode: "when", title: "When…", done: made, onLink: (a) => linkMenu(a, (t) => made([t]), true) })),
      start("load", "load", "When Link enters", "Something happens as Link comes into the area.", () => made([{ kind: "load", on: [], needs: "all", who: null, flag: null, not: false }])),
      sel.length ? start("selected", "pick", "From what is selected", `When ${countNamesOf(sel)}…`, (b) => picker(b, { mode: "when", title: "When…", done: made, _xs: sel })) : null);
    const el = h("div.lg-blank", { "data-k": "logic-blank" }, h("div.lg-art", wiEl("foe_stun")), h("h2", "No rules yet"),
      h("p", ro() ? "This area sets nothing off. A rule is: when something happens, then what follows." : "A rule is: when something happens, then what follows. A switch is pressed, so a gate opens."), starts);
    blankC = { sig, el };
    return el;
  }

  // ---- DRAGGING AN OBJECT ONTO A CARD (the study's 7.2 "Drag"): from the page's Objects list onto a card's When (it becomes a trigger, its usual kind; the kinds
  // to pick from when it has several) or its Then (a step: what it does picked as + Step's picker does). The part it would land in is outlined while over it;
  // Esc or a drop anywhere else does nothing. Per move: one closest() and a class only when the part changes
  const DRAG = "text/x-logic-obj";
  let dropOnEl = null;
  function dropMark(sec) { if (sec === dropOnEl) return; if (dropOnEl) dropOnEl.classList.remove("lg-drop"); dropOnEl = sec; if (sec) sec.classList.add("lg-drop"); }
  function dropSecOf(t) {
    const s = t && t.closest ? t.closest(".st-story:not(.folded) > .st-when, .st-story:not(.folded) > .st-rows, .st-story:not(.folded) > .st-foot") : null;
    return s && s.classList.contains("st-foot") ? s.previousElementSibling : s;
  }
  function dropOn(sec, x) {
    const card = sec.closest(".st-story"), st = card ? model().byKey.get(card.dataset.key) : null, a = obj(x);
    if (!st || !a || ro()) return false;
    if (sec.classList.contains("st-when")) {
      if (st.when.terms.some((t) => t.on.includes(x))) { toast(`The ${nm(x)} sets it off already.`, "info", { ms: 4000 }); return false; }
      if (!(B.canWire && B.canWire(a))) { toast(`The ${nm(x)} can't set anything off.`, "warn", { ms: 5000 }); return false; }
      kindMenu(sec.querySelector(".st-addw") || anyAnchor(sec), x, (k) => addTriggers(st, [{ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false }], "any"));
      return true;
    }
    chooseThen(card.querySelector('[data-k="story-then"]') || anyAnchor(sec), st, x);
    return true;
  }
  function dragWire(el) {
    el.addEventListener("dragover", (e) => {
      if (ro() || !e.dataTransfer || !e.dataTransfer.types || !e.dataTransfer.types.includes(DRAG)) return;
      const s = dropSecOf(e.target);
      dropMark(s);
      if (s) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; }
    });
    el.addEventListener("dragleave", (e) => { if (dropOnEl && !(e.relatedTarget && dropOnEl.contains(e.relatedTarget))) dropMark(null); });
    el.addEventListener("drop", (e) => { const s = dropOnEl; dropMark(null); if (!s || !e.dataTransfer) return; e.preventDefault(); const x = e.dataTransfer.getData(DRAG); if (x) dropOn(s, x); });
    const end = () => dropMark(null);
    addEventListener("dragend", end, true);
    offs.push(() => removeEventListener("dragend", end, true));
  }
  // ---- Pick in 3D: a bar over the view; the next object clicked (that fits) is taken; Esc or Cancel stops
  // (`many`: Ctrl+click collects several (the view's own Ctrl+click adds to its selection), Enter or Done ends and done gets them all; a plain click on one ends at once)
  function pickIn3D(say, accept, done, { many = false } = {}) {
    if (ro()) return;
    endPick();
    quietSel = true;
    if (editor.select) editor.select([]);
    quietSel = false;
    const count = h("span.st-pickn");
    const fin = () => { const xs = selection().filter((x) => obj(x) && accept(x) === true); if (!xs.length) { endPick(); return; } endPick(); done(xs); };
    const bar = h("div.lg-floatbar.pick.st-pickbar", { "data-k": "story-pickbar", role: "status" }, wiEl("pick"), h("span", say), many ? count : null,
      many ? h("button.lg-btn.primary.sm", { type: "button", "data-k": "story-pick-done", onclick: () => fin() }, "Done") : null,
      h("button.z-btn.sm", { type: "button", "data-k": "story-pick-cancel", onclick: () => endPick() }, "Cancel"));
    viewEl().append(bar);
    let t = 0, mod = false;
    const down = (e) => { mod = !!(e.ctrlKey || e.metaKey || e.shiftKey); };
    if (many) addEventListener("pointerdown", down, true);
    const off = editor.on ? editor.on("selection:changed", () => {
      clearTimeout(t);
      t = setTimeout(() => {
        if (!picking) return;
        const s = selection().filter((x) => obj(x));
        if (many) {
          const bad = s.filter((x) => accept(x) !== true);
          if (bad.length) { const why = accept(bad[0]); toast(typeof why === "string" ? `${why}.` : "That one can't be used here.", "warn", { ms: 4000 }); }
          const okN = s.length - bad.length;
          count.textContent = okN ? `${okN} picked` : "";
          if (s.length === 1 && !mod && !bad.length) { endPick(); done([s[0]]); }      // (a plain click on one: that one, at once)
          return;
        }
        if (s.length !== 1) return;
        const ok = accept(s[0]);
        if (ok !== true) { toast(typeof ok === "string" ? `${ok}.` : "That one can't be used here.", "warn", { ms: 4000 }); return; }
        const x = s[0];
        endPick();
        done(x);
      }, 0);
    }) : () => {};
    const esc = (e) => { if (e.key === "Escape") { e.stopPropagation(); e.preventDefault(); endPick(); } else if (many && e.key === "Enter") { e.preventDefault(); fin(); } };
    addEventListener("keydown", esc, true);
    picking = { bar, stop: () => { clearTimeout(t); if (typeof off === "function") off(); removeEventListener("keydown", esc, true); if (many) removeEventListener("pointerdown", down, true); } };
    if (root) root.classList.add("picking");
    if (host && host.aside) host.aside("pick", true);
    return true;
  }
  // ---- a new object placed in 3D for a Then (the Toolbox's placer, changes.placeKit: its own pill says "double-click to place", Esc or Stop ends it): wired
  // when it lands, the place and the wire one undo step (changes.joinStep). The placer says it ended by leaving the "place" mode; maker:placed names the piece
  let placing = null;
  function placeThen(st, id, then) {
    if (ro()) return;
    const pl = changes.placeKit;
    if (!pl) { toast("The placing tools did not load.", "warn", { ms: 5000 }); return; }
    const go = (kit) => {
      const p = kit && Array.isArray(kit.pieces) ? kit.pieces.find((x) => x.id === id) : null;
      if (!p) { toast("The kit has no such object.", "warn", { ms: 5000 }); return; }
      endPick(); endPlace();
      const pl2 = { st, then, type: p.type, before: new Set((editor.objects.all() || []).filter(Boolean).map((o) => o.hash)), hash: null, offs: [] };
      placing = pl2;
      const found = (hash) => {
        if (placing !== pl2 || pl2.hash || !obj(hash)) return;
        pl2.hash = hash;
        const step = changes.lastStep ? changes.lastStep() : null;
        setTimeout(() => {
          const pk = changes.placeKit;
          if (pk && pk.active) { try { pk.cancel(); } catch (e) { /* */ } }      // (one spot: Shift or not)
          endPlace();
          const ok = addThen(st, hash, then);
          if (ok && step && changes.joinStep && changes.lastStep && changes.lastStep() !== step) changes.joinStep(step);      // (placed and wired: one undo step)
          if (!ok && changes.undo) changes.undo();      // (it can't be wired: the new object goes again, the toast said why)
        }, 0);
      };
      const seen = () => {
        if (placing !== pl2 || pl2.hash) return;
        const fresh = (editor.objects.all() || []).filter((o) => o && !o.ghost && !pl2.before.has(o.hash) && o.type === pl2.type);
        if (fresh.length) found(fresh[fresh.length - 1].hash);
      };
      if (editor.on) {
        pl2.offs.push(editor.on("maker:placed", (e) => { if (e && e.hash) found(e.hash); }));
        pl2.offs.push(editor.on("objects:changed", seen));
        pl2.offs.push(editor.on("mode:changed", (e) => { if (e && e.mode !== "place") setTimeout(() => { if (placing === pl2 && !pl2.hash) { seen(); if (!pl2.hash) endPlace(); } }, 0); }));
        pl2.offs.push(editor.on("layout:loaded", () => endPlace()));
      }
      if (changes.on) pl2.offs.push(changes.on("changes:updated", seen));
      // (Esc: the placer stops, nothing placed; the placer may take it first, its cancel() then does nothing more)
      const esc = (e) => { if (e.key === "Escape" && placing === pl2 && !pl2.hash) { const pk = changes.placeKit; if (pk && pk.active) { try { pk.cancel(); } catch (x) { /* */ } } setTimeout(() => { if (placing === pl2 && !pl2.hash) endPlace(); }, 0); } };
      addEventListener("keydown", esc, true);
      pl2.offs.push(() => removeEventListener("keydown", esc, true));
      try { pl.pick(p); } catch (e) { console.error(e); endPlace(); return; }
      if (root) root.classList.add("picking");
      if (host && host.aside) host.aside("place", true);
    };
    const M = editor.maker, kit = M && M.kit && Array.isArray(M.kit.pieces) ? M.kit : null;
    if (kit) go(kit); else if (pl.kit) Promise.resolve().then(() => pl.kit()).then(go, () => go(null)); else go(null);
  }
  function endPlace() {
    const p = placing;
    if (!p) return;
    placing = null;
    for (const f of p.offs.splice(0)) { try { if (typeof f === "function") f(); } catch (e) { /* */ } }
    if (root && !picking) root.classList.remove("picking");
    if (host && host.aside) host.aside("place", false);
  }
  function endPick() {
    const p = picking;
    if (!p) return;
    picking = null;
    p.stop();
    p.bar.remove();
    if (root) root.classList.remove("picking");
    if (host && host.aside) host.aside("pick", false);
  }

  // the piece panel's Logic button (enemycard.js, wirecard.js, triggers.js): the panel, showing what uses this object (or ways to start)
  // (the Logic page: the object's sheet, everything it does; decision 4)
  function focusPiece(x) {
    if (!obj(x)) return false;
    show();
    if (host) { openSheet(x); return true; }
    filterSel = [x];
    shown = PAGE;
    paint(true);
    return true;
  }

  rail();
  if (changes.on) offs.push(changes.on("changes:updated", () => { epoch++; queue(); }));
  // (THE DRAFTS GO WITH THEIR MOD, as the graph's picture did: a bug of 2026-11-23, New Mod left Logic's drafts in place. New Mod and Close (a fresh
  // untitled document): the untitled drafts go. Save As: copied to the new name. Once per mod event)
  if (changes.on) offs.push(changes.on("mod:opened", (e) => {
    const name = e && e.name ? e.name : null;
    if (e && e.fresh && !name) for (const k of keysOf("untitled")) { try { localStorage.removeItem(k); } catch (er) { /* */ } }
    else if (e && "from" in e && name && (e.from || "untitled") !== name) {
      const from = encodeURIComponent(e.from || "untitled"), to = encodeURIComponent(name);
      for (const k of keysOf(e.from || "untitled")) { try { localStorage.setItem(k.replace(`|${from}|`, `|${to}|`), localStorage.getItem(k)); } catch (er) { /* (storage full: this visit only) */ } }
    }
    keptFor = null; filterSel = null; freshKey = null; building = false; buildEl = null; cache.clear(); epoch++; mDirty = true; queue();
  }));
  if (editor.on) {
    offs.push(editor.on("objects:changed", () => { epoch++; queue(); }));
    offs.push(editor.on("layout:loaded", () => { endPick(); keptFor = null; filterSel = null; freshKey = null; building = false; buildEl = null; cache.clear(); epoch++; queue(); }));
    offs.push(editor.on("selection:changed", () => onSel()));
  }
  // ---- THE LOGIC PAGE's side (logicpage.js): a rule's index line, its problems and their one-click fix
  // describe(st) → {key, title, named, say, kind, color, first: {icon, text} | null, count, objects (Set, its chain's), problems [{k, text, title, st, x?,
  // fix?}], draft, text (what Find reads, its chain's)}. Kept per story until the model (a new one on every change), the names, read-only or the wire rules
  // change: the index of 500 rules is worked out once per change, not once per paint
  const descs = new WeakMap();
  const goneOf = (s) => {
    const src = [], tgt = [];
    for (const t of s.when.terms) for (const x of t.on) if (!obj(x)) src.push(x);
    for (const r of s.rows) for (const t of r.extra || []) for (const x of t.on) if (!obj(x)) src.push(x);      // (a step's own extra cause)
    for (const r of s.rows) if (r.type === "slot") for (const x of r.targets) if (!obj(x)) tgt.push(x);
    const shot = [];
    for (const r of s.rows) if (r.steps) for (const x of r.steps) if (x && "look" in x && !obj(String(x.look))) shot.push(String(x.look));
    return { src, tgt, shot };
  };
  // (a rule the last change did not touch keeps its line: its own words and parts compared, not worked out again. 500 rules, a step added to one: the index
  // re-described 500 lines (25 ms) before, a signature each now. What it reads of other rules: none (a slot's two groups are its own wires))
  const descByKey = new Map();
  const descSig = (st) => JSON.stringify([st.name, st.draft, st.kept, st.follows ? st.follows.story.key : null, st.when, st.rows.map((r) => [r.type, r.then, r.targets, r.t, r.amount, r.how,
    r.extra, r.missing, r.join, r.id, r.steps, r.lead, r.camera, r.items.length]), [...objectsOf(st)].map((x) => (obj(x) ? nm(x) : "\u0000")),      // (its objects' names, and which are gone)
    st.when.terms.map((t) => (t.kind === "talk" ? personName(t.who) : t.kind === "flag" ? flagSay(t.flag) : 0))]);      // (a person's name, a flag's words: they arrive later)
  function describe(st) {
    const d0 = descs.get(st);      // (the names' epoch is checked once per paint, before the page asks: paint → epochCheck → host.before)
    if (d0 && d0.epoch === epoch && d0.ro === ro() && d0.data === B.data) return d0;
    const sig = descSig(st), p = descByKey.get(st.key);
    if (p && p.sig === sig && p.d.ro === ro() && p.d.data === B.data) { p.d.epoch = epoch; descs.set(st, p.d); return p.d; }
    const d = describeNow(st);
    descByKey.set(st.key, { sig, d });
    if (descByKey.size > 4000) descByKey.clear();
    return d;
  }
  function describeNow(st) {
    const t0 = st.when.terms[0] || { kind: "load" }, name = storyName(st), say = whenSay(st.when);
    const objects = new Set(), problems = [], words = [name || ""];
    for (const x of objectsOf(st)) objects.add(x);
    words.push(say, ...st.rows.map((r) => rowText(r)), ...st.rows.flatMap((r) => (r.extra || []).map(termWords)));
    const g = goneOf(st), n = g.src.length + g.tgt.length + g.shot.length;
    if (n) problems.push({ k: "gone", st, text: n === 1 ? "Missing object" : `${n} missing objects`, x: [...g.src, ...g.tgt, ...g.shot][0],
      title: "An object in this rule was deleted: the build leaves that part of the rule out.", fix: !ro() && g.src.length + g.tgt.length > 0 });
    for (const r of st.rows) if (r.type === "slot") for (const nt of notesOf(r)) if (nt.k === "slot-groups") problems.push({ k: nt.k, st, text: nt.text, title: nt.title, x: r.targets[0] });
    for (const r of st.rows) if ((r.missing || []).length && st.kept) problems.push({ k: "missing", st, r, text: "A step lacks a trigger", title: `${cap(rowText(r))}: not when ${whenSay({ terms: r.missing, join: st.when.join })} (taken off elsewhere). Fix puts it back.`, fix: !ro(), x: r.targets ? r.targets[0] : null });
    const r = st.rows.find((x) => x.type === "slot") || st.rows[0];
    const first = !r ? null : r.type === "slot" ? { icon: fxOf(r.then).icon, off: !!fxOf(r.then).off, text: r.then === "teleport" ? `Link teleports to ${r.targets.map(nm).join(", ")}` : cap(rowText(r)) }
      : r.type === "sound" ? { icon: (r.steps || []).some(isAct) ? actIcon((r.steps || []).find(isAct)) : "sound", text: cap(rowText(r)) || "Sounds" } : { icon: "camera", text: "Cutscene" };
    // (the list's quiet line: what it does, the first two steps, "+3" for the rest: "Gate opens, chest appears +3")
    const shortOf = (x) => (x.type === "slot" ? (x.then === "teleport" ? `Link teleports to ${x.targets.map(nm).join(", ")}` : rowText(x)) : x.type === "sound" ? rowText(x) || "Sounds" : "Cutscene");
    const line = st.rows.length ? `${cap(st.rows.slice(0, 2).map(shortOf).join(", "))}${st.rows.length > 2 ? ` +${st.rows.length - 2}` : ""}` : "";
    const d = { key: st.key, title: titleOf(st), named: !!name, say, kind: t0.kind, color: kindColor(t0.kind), first, line, count: countOf(st), objects, problems, draft: !!st.draft,
      follows: st.follows ? st.follows.story.key : null, kept: !!st.kept, text: words.join(" ").toLowerCase(), epoch, ro: ro(), data: B.data };
    descs.set(st, d);
    return d;
  }
  // every missing object taken off one rule (its own When and rows, not the ones under it): one undo step. A When left with nothing: the rule goes
  function fixGone(st) {
    if (ro() || !st) return false;
    const g = goneOf(st), lost = new Set([...g.src, ...g.tgt]);
    if (!lost.size) return false;
    const items = st.rows.flatMap((r) => r.items), bad = items.filter((it) => it.type === "slot" && lost.has(it.target));
    const terms = st.when.terms.flatMap((u) => (NO_PIECE.has(u.kind) || !u.on.some((x) => lost.has(x)) ? [u] : u.on.some((x) => !lost.has(x)) ? [{ ...u, on: u.on.filter((x) => !lost.has(x)) }] : []));
    const left = { ...st, rows: st.rows.map((r) => ({ ...r, items: r.items.filter((it) => !bad.includes(it)) })) };
    if (st.draft && !st.rows.length && !st.kept) { if (terms.length) rewhen(st, normWhen(terms, st.when.join), "Take missing objects off"); else { dropDraft(st.key); queue(); } return true; }
    const ok = ruleStep(st, "Take missing objects off", () => {
      let did = false;
      if (bad.length) did = dropSlots(st, bad) || did;
      // (a step's own extra cause on a missing object: that wire taken off)
      for (const r of st.rows) for (const t of r.extra || []) for (const x of t.on) if (lost.has(x)) did = dropExtra(st, { ...r, items: r.items.filter((it) => !bad.includes(it)) }, t, x) || did;
      if (!terms.length) { did = dropSlots(st, items.filter((it) => !bad.includes(it))) || did; if (st.id && changes.removeRule) did = !!changes.removeRule(st.id) || did; }
      else if (st.when.terms.some((u) => u.on.some((x) => lost.has(x)))) did = rewhen(left, normWhen(terms, st.when.join), "Take missing objects off") || did;
      return did;
    });
    if (ok) toast(`Missing ${lost.size === 1 ? "object" : "objects"} taken off.`, "info", { ms: 5000, actions: undoAction() });
    return !!ok;
  }
  const api = {
    open: show, close: hide, toggle, model, pickIn3D, focusPiece, paint: () => paint(),
    // (the Logic page: its host, the rules it shows, a rule's index line and fix, New rule, delete, Esc, the objects picked in 3D)
    host(hst) { host = hst || null; return api; }, only(keys) { only = keys ? new Set(keys) : null; return api; }, get shownKeys() { return only; },
    describe, fixGone, fixMissing: (st, r) => fixMissing(st, r), alsoStep: (st, r, terms, mode) => alsoStep(st, r, terms, mode), moveHere: (st, x, then, amount) => moveHere(st, x, then, amount),
    titleOf: (st) => titleOf(st), newRule: () => startBuild(), openSheet: (x) => openSheet(x), closeSheet: () => closeSheet(), get sheet() { return sheetX; },
    // (the page's Objects list: every object in a rule, with Find every one that could; an object's kind; dropping one on a card, as a drag does)
    objectList: (q) => objectList(q), partSay: (it) => partSay(it), DRAG, dropOn: (sec, x) => dropOn(sec, x), hover: (x) => hoverTo(x),
    showLines(key) { showLines(key ? ruleLines(model().byKey.get(key)) : null); }, remove: (st) => removeStory(st), escape: () => escNow(), closed: () => closedNow(),
    stopPicking() { endPick(); endPlace(); }, get selected() { return filterSel ? filterSel.slice() : null; },
    showAll() { filterSel = null; shown = PAGE; if (isOpen()) paint(); }, setQuery(q) { if (searchEl) searchEl.value = q || ""; setQuery(q); },
    nameOf: (x) => nm(x), get building() { return building; }, get root() { return root; },
    openRule(key) { const s = model().byKey.get(key); if (s && !isOpenSt(s)) setOpen(s, true); },
    selectQuiet(xs) { quietSel = true; try { if (editor.select) editor.select(xs); } finally { quietSel = false; } },
    get isOpen() { return isOpen(); }, get popped() { return !!(win && win.popped); }, get picking() { return !!picking; }, popOut(on) { make(); if (win && win.popOut) win.popOut(on); return api; },
    get el() { return root; }, get window() { return host ? (root ? { el: root } : null) : win; }, ownsKeys: false,
    // (tests: what is drawn, and the drafts; draft(when): a story with nothing yet, as + New makes one, drawn at once)
    get drafts() { kept(); return drafts.slice(); },
    draft(when) { const k = addDraft(normWhen(when.terms, when.join)); mDirty = true; if (isOpen()) paint(); return k; },
    get placing() { return !!placing; },
    // (Open all / Fold all, the bar's button: true opens every story)
    foldAll,
    dispose() { endPick(); endPlace(); hoverTo(null); for (const o of offs) { try { if (typeof o === "function") o(); } catch (e) { /* */ } } if (rq) cancelAnimationFrame(rq); if (win) win.dispose(); if (railBtn) railBtn.remove(); },
  };
  return api;
}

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
// A ROW is what happens and when: its time is the slot's then.wait; a row whose object a cutscene's shot looks at or acts on waits for that shot (oot/signals.py
// 1b: the shot's arrival plus its own wait, for a wire whose When is one of the cutscene's, oot/signals.py when_id [program]); rows that do the same thing at the
// same time with the same options are one row with several objects.
// NESTING: a story sits under the row that makes its object there (an enemy that appears, then is defeated; a chest that appears, then is opened; a Trigger Box
// that appears, then is entered; a torch lit, then lit; a door unlocked, then gone through, which counts last), never in a ring (the door that locks behind
// Link and is unlocked by the chest stays at the top). The rest are at the top, in the order they were made.
// A DRAFT is a When with nothing after it yet: kept in this browser per area (zm.story.<mod>.<area>) until its first Then makes it a story.
//
// EDITS are the store's own calls, the ones the graph made, so a mod reads, builds and plays as before: a Then is B.wireCheck / B.wire (triggers.js; with the
// When's kind, so an enemy's "hit" is kept as hit) per source, or changes.wireInto for a When with no object (Link enters the area, a talk, a flag), then
// changes.slotNeeds for the join; a time is changes.slotWait; tags are slotStays / slotLatch / slotCamera / slotScene; a cutscene is changes.cutscene; taking a
// source or a row away is changes.unwire / unwireLoad. Every edit is one undo step (changes.gesture).
// THE 3D VIEW: an object is a chip. Hover outlines it in the view; a click selects it and flies there; Pick in 3D takes the next object clicked. Picking an object
// in the view shows the stories that use it (Show all shows them all again).
//   installStory(editor, changes, {backend, wireCard?, outlines?}) → {open, close, toggle, isOpen, popped, popOut(on), focusPiece(hash), model(), el, ownsKeys,
//     pickIn3D(say, accept, done), dispose}   (mounted as changes.graph, tools.js: the name the other panels already call)
import { h } from "./dom.js";
import { makeWindow } from "../win.js";
import { wiEl, fxOf, didOf, WHEN_KINDS, ENEMY_WHENS, ENEMY_ORDERS, ORDER_NUM as FOE_NUM, FOE_DETAIL, CHANNEL_THEN, CHANNEL, channelSay } from "./wireicons.js";
import { PCT, AMOUNT, BY, REACTS, ORDERS as FOE_ORDERS, pctOf, pctFlag, foeDid, orderSay as foeOrderSay, plural } from "./foewords.js";
import { SOUNDS, MUSIC, LIMITS, MAX_STEPS, MAX_ACTS, isAct, actSay, RUPEES, HEAL, SHAKES, RUMBLES, LONG_RUMBLES, RUMBLE_LEN, WEATHERS } from "./cutsteps.js";
import { parseCheck, checkSay, withCount, checkMenu, COUNTS } from "./checks.js";
import { TAB_ICONS, tabIcon } from "../tabs.js";
import { openMenu, closeMenu, menuItem, menuHead } from "../ui.js";
import { slotOfThen, WAIT, CAMERA_LEAD } from "./changes.js";
import { pieceName, shownName } from "./labels.js";
import { AGE, ageMark } from "./age.js";
import { helpMark } from "../tips.js";

// ---- the model: pure, no DOM (tests call it) ------------------------------------------------------------------------------------------------------
export const NO_PIECE = new Set(["load", "talk", "flag", "check"]);
// what a Then makes that a When then waits for: an enemy that appears is defeated (or hit, hurt …), a chest is opened, a Trigger Box is entered, a torch is lit,
// a door unlocked is gone through. A door counts last: it may be gone through before (it starts unlocked, or another wire unlocks it)
export const MAKES = { enemy_appear: ["enemies", ...ENEMY_WHENS], chest_appear: ["chest"], box_on: ["near"], torch_light: ["torch"], door_unlock: ["door"] };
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

// one When as the store keeps it → {kind, on (scene hashes, no repeats), needs ("all" | "any", only with 2 or more), who, flag, not}
export function termOf(w) {
  const on = [...new Set((w && Array.isArray(w.on) ? w.on : []).map(String))];
  return { kind: w.kind, on, needs: on.length > 1 && w.needs === "any" ? "any" : "all", who: w.who || null, flag: w.flag || null, not: !!w.not };
}
export const termKey = (t) => `${t.kind}|${[...t.on].sort().join(",")}|${t.on.length > 1 ? t.needs : ""}|${t.who || ""}|${t.flag || ""}|${t.not ? "!" : ""}`;
// (what tells two wires' Whens apart for a cutscene's shots: oot/signals.py when_id, no needs)
export const leadKey = (t) => `${t.kind}|${[...t.on].sort().join(",")}|${t.who || ""}|${t.flag || ""}|${t.not ? "!" : ""}`;
// several Whens joined ALL / ANY, one story: a When waiting for several objects of one kind with the story's own join is the same as one wire per object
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
export function buildStories(trigs, drafts = []) {
  const byKey = new Map();
  const storyFor = (when, at) => {
    const key = whenKey(when);
    let s = byKey.get(key);
    if (!s) byKey.set(key, (s = { key, when, at, draft: false, items: [], rows: [], parent: null }));
    else if (at < s.at) s.at = at;
    return s;
  };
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
    const st = storyFor(normWhen([t0, ...also], c.then.join === "any" ? "any" : "all"), at);
    const steps = Array.isArray(c.then.steps) ? c.then.steps : [];
    if (c.then.studio) { st.items.push({ type: "studio", id: c.id, at, repeat: !!c.then.repeat, load: c.when.kind === "load" }); continue; }
    const sound = isSoundOnly(steps);
    st.items.push({ type: sound ? "sound" : "cut", id: c.id, at, steps, repeat: !!c.then.repeat, load: c.when.kind === "load" });
    if (!sound) leads.push({ keys: new Set([t0, ...also].map(leadKey)), leads: leadsOf(steps), id: c.id });
  }
  for (const s of slots.values()) {
    const st = storyFor(normWhen(s.wires.map((w) => termOf(w.when)), slotJoin(s.then, s.wires)), s.at), f = s.wires[0].then;
    let lead = null;
    if (FOCUS_OK.has(s.then)) for (const L of leads) {
      const x = L.leads.get(s.target);
      if (x && s.wires.some((w) => L.keys.has(leadKey(termOf(w.when)))) && (!lead || x.at < lead.at)) lead = { at: x.at, shot: x.shot, cut: L.id };
    }
    st.items.push({ type: "slot", target: s.target, then: s.then, at: s.at, n: s.wires.length, wait: f.wait || 0, remember: f.remember || null,
      stays: f.stays || (f.latch === "resets" ? "resets" : null), camera: !!f.camera, cameraLead: f.camera_lead === undefined ? null : f.camera_lead,
      scene: f.scene !== false, how: f.how || null, lead, amount: s.amount });
  }
  drafts.forEach((d, i) => {
    if (!d || !d.when || !Array.isArray(d.when.terms) || !d.when.terms.length) return;
    const st = storyFor(normWhen(d.when.terms.map((t) => ({ ...termOf(t), needs: t.needs === "any" ? "any" : "all" })), d.when.join), Infinity);
    if (!st.items.length) { st.draft = true; st.dn = i; }
  });
  const ORDER = { cut: 0, sound: 1, studio: 2, slot: 3 };
  for (const st of byKey.values()) {
    const rows = [], merge = new Map();
    for (const it of st.items) {
      const t = it.type === "slot" ? Math.round(((it.lead ? it.lead.at : 0) + it.wait) * 100) / 100 : it.type === "sound" ? leadWait(it.steps) : 0;
      if (it.type !== "slot") { rows.push({ type: it.type, t, at: it.at, items: [it], kids: [], id: it.id, steps: it.steps || null, repeat: it.repeat, load: it.load }); continue; }
      const sig = [t, it.then, it.wait, it.lead ? `${it.lead.cut}:${it.lead.at}` : "", it.remember, it.stays, it.camera, it.cameraLead, it.scene, it.how, it.amount].join("|");
      const r = merge.get(sig);
      if (r) { r.targets.push(it.target); r.items.push(it); continue; }
      const row = { type: "slot", t, at: it.at, then: it.then, wait: it.wait, lead: it.lead, remember: it.remember, stays: it.stays, camera: it.camera,
        cameraLead: it.cameraLead, scene: it.scene, how: it.how, amount: it.amount, targets: [it.target], items: [it], kids: [] };
      merge.set(sig, row);
      rows.push(row);
    }
    rows.sort((a, b) => a.t - b.t || ORDER[a.type] - ORDER[b.type] || a.at - b.at);
    st.rows = rows;
  }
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
// every object a story names: its Whens', its rows', its shots'
export function objectsOf(st) {
  const out = new Set();
  for (const t of st.when.terms) for (const x of t.on) out.add(x);
  for (const r of st.rows) {
    if (r.targets) for (const x of r.targets) out.add(x);
    if (r.steps) for (const s of r.steps) if ("look" in s) { out.add(String(s.look)); for (const x of s.acts || []) out.add(String(x)); }
  }
  return out;
}

// ---- words --------------------------------------------------------------------------------------------------------------------------------------
// a Then as a story says it: [one object, several]
const SAY = { chest_appear: ["appears", "appear"], enemy_appear: ["appears", "appear"], gate_open: ["opens", "open"], platform_start: ["starts moving", "start moving"],
  door_unlock: ["unlocks", "unlock"], firewall_on: ["turns on", "turn on"], firewall_off: ["turns off", "turn off"], gate_close: ["closes", "close"], door_lock: ["locks", "lock"],
  enemy_disappear: ["goes", "go"], seal_on: ["come up", "come up"], seal_off: ["open", "open"], box_on: ["appears", "appear"], rupeegate_on: ["appears", "appear"],
  ladder_fall: ["falls", "fall"], ladder_up: ["goes back up", "go back up"], log_fall: ["falls and breaks", "fall and break"], torch_light: ["lights", "light"], torch_out: ["goes out", "go out"], box_off: ["goes away", "go away"],
  rupeegate_off: ["goes away", "go away"], platform_stop: ["stops", "stop"], chest_disappear: ["disappears", "disappear"], teleport: ["", ""],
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
  function addDraft(when) {
    kept();
    const key = whenKey(when);
    if (!drafts.some((d) => whenKey(d.when) === key)) { drafts.unshift({ when }); saveDrafts(); }
    return key;
  }
  function dropDraft(key) { kept(); const n = drafts.length; drafts = drafts.filter((d) => whenKey(normWhen(d.when.terms, d.when.join)) !== key); if (drafts.length !== n) saveDrafts(); }

  // ---- the model, worked out again only when the store or the area changed
  let M = null, mDirty = true;
  function model() {
    if (!mDirty && M) return M;
    kept();
    let trigs = [];
    try { trigs = changes.triggers ? changes.triggers() : []; } catch (e) { trigs = []; }
    M = buildStories(trigs, drafts);
    // (a draft whose When is a story now is done)
    const live = drafts.filter((d) => { const s = M.byKey.get(whenKey(normWhen(d.when.terms, d.when.join))); return s && s.draft; });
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
  // the story a slot is in now: a slot has one set of wires and one join (multi.slot_needs), so a Then another story already sets off joins that story
  function slotStory(target, then, amount = null) {
    for (const s of model().list) for (const r of s.rows) if (r.type === "slot" && r.then === then && (!ORDER_SET.has(then) || (r.amount || null) === (amount || null)) && r.targets.includes(String(target))) return s;
    return null;
  }
  // a Then for every source of the story (one undo step); false with why when one can't
  function addThen(st, target, then, label = null, amount = null) {
    if (ro()) return false;
    const srcs = sourcesOf(st);
    if (!srcs.length) return false;
    for (const s of srcs) { const why = srcWhy(s, target, then); if (why) { toast(`Can't: ${why}.`, "warn", { ms: 7000 }); return false; } }
    const said = ORDER_SET.has(then) ? orderSay(then, amount) : sayOf(then, 1);
    let ok = false;
    step(label || `Then: ${nm(target)} ${said}`.trim(), () => {
      const o = slotOpts(target, then, amount);
      for (const s of srcs) ok = wireSrc(s, target, then, amount) || ok;
      if (srcs.length > 1 && changes.slotNeeds) changes.slotNeeds(target, then, st.when.join, amtOpt(then, amount));
      if (o) putOpts(target, then, o);
      return ok;
    });
    if (ok) {
      dropDraft(st.key);
      // (said as it is now: joined with another story's When when that story set it off already)
      const now = slotStory(target, then, amount), when = now ? now.when : st.when;
      if (now) flashKey = now.key;
      toast(`${cap(then === "teleport" ? `Link teleports to the ${nm(target)}` : `${nm(target)} ${said}`)} when ${whenSay(when)}.`, "info", { ms: now && now.key !== st.key ? 9000 : 5000, actions: undoAction() });
    }
    return ok;
  }
  // a row's wires taken away (its objects stay)
  function dropSlots(st, items) {
    const srcs = sourcesOf(st);
    let ok = false;
    for (const it of items) {
      if (it.type === "slot") { for (const s of srcs) ok = unwireSrc(s, it.target, it.then, it.amount) || ok; }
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
  // the story's When changed to `when` (a source added, taken off, its kind, the join): every row moved over in one undo step, its times and tags kept
  function rewhen(st, when, label) {
    if (ro()) return false;
    const before = sourcesOf(st), after = sourcesOf({ when });
    const same = (a, b) => a.kind === b.kind && a.from === b.from && (a.who || null) === (b.who || null) && (a.flag || null) === (b.flag || null) && !!a.not === !!b.not;
    const gone = before.filter((s) => !after.some((t) => same(s, t))), added = after.filter((s) => !before.some((t) => same(s, t)));
    const slots = st.rows.flatMap((r) => r.items).filter((it) => it.type === "slot");
    // (every new source must fit every row first: half a story moved is worse than none)
    for (const it of slots) for (const s of added) { const why = srcWhy(s, it.target, it.then); if (why) { toast(`Can't: ${nm(it.target)}: ${why}.`, "warn", { ms: 7000 }); return false; } }
    const cuts = st.rows.flatMap((r) => r.items).filter((it) => it.type === "cut" || it.type === "sound");
    const cw = cuts.length ? cutWhy(when) : null;
    if (cw) { toast(`Can't: ${cw}.`, "warn", { ms: 7000 }); return false; }
    let ok = false;
    step(label, () => {
      for (const it of slots) {
        const o = slotOpts(it.target, it.then, it.amount);
        for (const s of gone) ok = unwireSrc(s, it.target, it.then, it.amount) || ok;
        for (const s of added) ok = wireSrc(s, it.target, it.then, it.amount) || ok;
        if (after.length > 1 && changes.slotNeeds) ok = !!changes.slotNeeds(it.target, it.then, when.join, amtOpt(it.then, it.amount)) || ok;
        putOpts(it.target, it.then, o);
      }
      for (const it of cuts) { const c = cutOf(it.id); if (c) { changes.cutscene(it.id, { ...c, ...cutWhen(when), steps: c.steps, repeat: c.repeat }); ok = true; } }
      for (const it of st.rows.flatMap((r) => r.items).filter((x) => x.type === "studio")) {
        const c = studioOf(it.id), t0 = when.terms[0];
        if (!c || !t0 || when.terms.some((t) => t.kind !== t0.kind || NO_PIECE.has(t.kind) && when.terms.length > 1)) continue;      // (a Cut Studio start is one kind: it keeps its own)
        changes.cutStudio(it.id, { ...c, when: t0.kind, on: NO_PIECE.has(t0.kind) ? [] : when.terms.flatMap((t) => t.on), who: t0.who, flag: t0.flag, not: t0.not });
        ok = true;
      }
      if ((ok || st.draft) && changes.moveStoryName && storyName(st)) changes.moveStoryName(st.key, whenKey(normWhen(when.terms, when.join)));      // (its name goes with it)
      return ok;
    });
    if (host) movedKey = whenKey(normWhen(when.terms, when.join));      // (the Logic page keeps it picked under its new key)
    if (st.draft) { dropDraft(st.key); addDraft(when); queue(); return true; }      // (a draft has no wires yet: its When is only kept here)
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
  const escNow = () => { if (picking) { endPick(); return true; } if (placing) { endPlace(); return true; } if (building) { endBuild(); return true; } if (query) { searchEl.value = ""; setQuery(""); return true; } return false; };
  const closedNow = () => { endPick(); endPlace(); hoverTo(null); closeMenu(); building = false; buildEl = null; freshKey = null; paintRail(); };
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
      if (c && !e.target.closest(".st-cx")) goTo(c.dataset.h);
    });
    listEl.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("st-chip")) { e.preventDefault(); goTo(e.target.dataset.h); } });
    if (host) { barEl.hidden = true; host.mount(root); }      // (the Logic page has its own bar: New rule, Find)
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
    }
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
    if (!m.list.length) { if (!building) out.push(h("div.st-empty", { "data-k": "story-empty" }, h("b", "No Logic here yet."), h("span", ro() ? "This area sets nothing off." : "New rule starts one: pick what sets it off, then what happens."))); }
    else if (!roots.length && !filterSel && !only) out.push(h("div.st-empty", h("b", "Nothing found."), h("span", "Nothing here matches what you typed.")));
    if (!sameKids(listEl, out)) listEl.replaceChildren(...out);
    listEl.classList.toggle("focus", building || !!freshKey);
    for (const c of cache.values()) { c.el.classList.toggle("hit", hits.has(c.key)); c.el.classList.toggle("new", c.key === freshKey); }
    // (the picked objects' names marked; with nothing picked, the marks a kept story still had are taken off)
    for (const c of listEl.querySelectorAll(hitSet ? ".st-chip[data-h]" : ".st-chip.sel")) c.classList.toggle("sel", !!hitSet && hitSet.has(c.dataset.h));
    if (scrollToHit && hits.size) { const first = listEl.querySelector(".st-story.hit"); if (first && first.scrollIntoView) first.scrollIntoView({ block: "nearest" }); }
    if (flashKey) { const c = cache.get(flashKey); flashKey = null; if (c) { c.el.classList.remove("flash"); void c.el.offsetWidth; c.el.classList.add("flash"); if (c.el.scrollIntoView) c.el.scrollIntoView({ block: "nearest" }); } }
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
      const look = lookOf(st), sig = JSON.stringify([ro(), isOpenSt(st), !!st.parent, st.draft, st.when, st.rows.map((r) => ({ ...r, kids: 0, items: r.items.map((it) => (it.type === "slot" ? [it.target, it.n] : it.id)) })), look,
        st.rows.map((r) => (r.type === "cut" && folds[`cut:${r.id}`] ? 1 : 0)), itOf(st)]);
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
    return { say: whenSay(st.when), name: st.parent ? null : storyName(st), names, count: countOf(st), tags: st.rows.map((r) => (r.type === "slot" ? tagsOf(st, r) : [])), notes: st.rows.map((r) => (r.type === "slot" ? notesOf(r) : [])),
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
  function chip(x, { rm = null, cls = "", say = null } = {}) {
    const a = obj(x), n = nm(x), mk0 = a ? ageMark(a) : null, mk = mk0 === "Child" || mk0 === "Adult" ? mk0 : null;      // (only an object of one age: Both is what most are)
    const el = h(`span.st-chip${cls}${a ? "" : ".gone"}`, { "data-h": x, "data-k": "story-chip", role: "button", tabindex: "0", title: a ? `${n}: click to see it in 3D` : "This object is gone" },
      h("span.st-cn", say || n), mk && !say ? h(`span.st-age.${mk.toLowerCase()}`, { title: `${AGE[mk].word}: ${AGE[mk].say}` }) : null);
    if (rm && !ro()) el.append(h("button.st-cx", { type: "button", title: "Take it off", "aria-label": `Take ${n} off`, "data-k": "story-chip-x", onclick: (e) => { e.stopPropagation(); rm(); } }, wiEl("x")));
    return el;
  }
  const word = (t) => h("span.st-word", t);
  // a story under the row that makes its one object says "it" for it: "when it is opened" under "Small Chest appears". Only one object made, one waited for
  function itOf(st) {
    if (!st.parent || st.when.terms.length !== 1) return null;
    const t = st.when.terms[0], r = st.parent.story.rows[st.parent.row];
    return t.on.length === 1 && r && r.targets && r.targets.length === 1 && r.targets[0] === t.on[0] ? t.on[0] : null;
  }
  // A STORY CARD (a design decision, 2026-11-25: outlined cards, their relationships and separators shown, as easy to take in as can be):
  //   at the top:  [›] [kind icon] When, in words              [n steps] [⋯]      ← the card's line; a click opens or folds it
  //                  → [icon] what it sets off first  +3                          (folded: that, and how many more)
  //                When (?)  [All | Any]                                          (open: each Trigger on a line of its own, its icon and colour)
  //                  [icon] Eye Switch 1 is hit
  //                  and [icon] Eye Switch 3 is hit
  //                  + Add trigger
  //                ───────────────
  //                Then (?)                                                       (a timeline: each row's time, a dot on the line)
  //                  at once   ● [icon] Cutscene  1 shot, 4.5 s  Plays once
  //                  after 3 s ● [icon] Fire Temple Door locks  After camera
  //                            └ when it is defeated …                            (a story under a row: an outlined card hung off the line)
  //                  + Add step
  //   under a row: "when it is defeated" its own line (the sentence goes on from the row above), then its timeline
  // a story's own name (changes.storyNameOf: the mod's, this map's; a design decision, 2026-11-25): stories at
  // the top only (a story under a row reads on from the row above it)
  function storyName(st) { try { return changes.storyNameOf ? changes.storyNameOf(st.key) : null; } catch (e) { return null; } }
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
      if (save && v !== was) changes.setStoryName(st.key, v);      // (one undo step; blank: its words again)
    };
    inp.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); finish(true); } else if (e.key === "Escape") { e.preventDefault(); finish(false); } });
    inp.addEventListener("blur", () => finish(true));
    inp.addEventListener("click", (e) => e.stopPropagation());
    titleEl.replaceWith(inp);
    inp.focus();
    inp.select();
  }
  function storyEl(st, look) {
    const kid = !!st.parent, open = isOpenSt(st);
    const t0 = st.when.terms[0] || { kind: "load" };
    const el = h(`section.st-story.${kid ? "kid" : "top"}${st.draft ? ".draft" : ""}${open ? "" : ".folded"}`, { "data-k": "story", "data-key": st.key, role: "listitem",
      style: `--kc:${kindColor(t0.kind)}` });
    const fold = h("button.st-fold", { type: "button", title: open ? "Fold" : "Open", "aria-expanded": String(open), "data-k": "story-fold",
      onclick: (e) => { e.stopPropagation(); setOpen(st, !open); paint(); } }, wiEl("chevron"));
    if (st.draft) fold.disabled = true;      // (a draft has nothing to fold away)
    const more = h("button.z-ibtn.st-dots", { type: "button", title: "More", "aria-label": "More", "data-k": "story-more-menu" }, "⋯");
    let rename = null;
    more.onclick = (e) => { e.stopPropagation(); storyMenu(more, st, rename); };
    const alsoBtn = (cls, kids) => {
      const b = h(`button.${cls}`, { type: "button", title: "Add trigger: another thing that sets it off", "aria-label": "Add trigger", "data-k": "story-also" }, ...kids);
      b.onclick = (e) => { e.stopPropagation(); alsoMenu(b, st); };
      return b;
    };
    const kidSlots = [];
    if (kid) {
      // (under a row: its When is one line, "when it is defeated", going on from the row above; + adds a Trigger)
      const head = h("div.st-head", { "data-k": "story-when" }, fold, h("span.st-w", "When"), whenEl(st));
      if (!ro()) head.append(alsoBtn("st-also", [wiEl("plus")]));
      head.append(more);
      el.append(head);
      if (!open) { el.append(h("div.st-sum", sumEls(st, look))); return { el, kidSlots }; }
    } else {
      // (its name: the user's own, else the When in words; Rename (the pencil, or ⋯) types one in place, blank gives the words back)
      const title = h(`span.st-title${look.name ? "" : ".auto"}`, { "data-k": "story-title", title: look.name ? `${look.name}\n${look.say}` : look.say }, look.name || look.say);
      const canName = !ro() && !!changes.setStoryName, ren = canName ? h("button.z-ibtn.st-ren", { type: "button", title: "Rename", "aria-label": "Rename", "data-k": "story-rename" }, wiEl("pencil")) : null;
      if (canName) { rename = () => renameAt(st, look, title); ren.onclick = (e) => { e.stopPropagation(); rename(); }; }
      const top = h("div.st-top", { "data-k": "story-top" },
        fold, h("span.st-kic", wiEl(t0.kind)), title, ren,
        look.count ? h("span.st-count", { title: `${look.count} ${look.count === 1 ? "thing happens" : "things happen"}, the ones under its rows too` }, `${look.count} ${look.count === 1 ? "step" : "steps"}`) : null, more);
      if (!st.draft) top.onclick = (e) => { if (!e.target.closest("button, input, .st-chip")) { setOpen(st, !open); paint(); } };
      el.append(top);
      if (!open) {
        const sum = h("div.st-sum", look.name ? h("span.st-stxt.st-wsay", { title: look.say }, look.say) : null, sumEls(st, look));
        sum.onclick = () => { setOpen(st, true); paint(); };
        el.append(sum);
        return { el, kidSlots };
      }
      // the When: a line for each Trigger; All / Any when there are two or more; + Add trigger always there
      const J = st.when.join, lab = h("div.st-lab", h("span", "When"), helpMark("What sets the rule off. Add trigger: two or more things. All: it waits for every one. Any: one of them is enough."));
      if (st.when.terms.length > 1) {
        const seg = h("span.st-needs", { role: "group", "aria-label": "Needs" });
        for (const [j, txt, tip] of [["all", "All", "All of them are needed"], ["any", "Any", "Any one of them sets it off"]]) {
          const b = h(`button.st-need${J === j ? ".on" : ""}`, { type: "button", "data-k": `story-needs-${j}`, title: tip, "aria-pressed": String(J === j), disabled: ro() }, txt);
          b.onclick = () => { if (J !== j) rewhen(st, { terms: st.when.terms, join: j }, j === "any" ? "Needs any one" : "Needs all of them"); };
          seg.append(b);
        }
        lab.append(seg);
      }
      const sec = h("div.st-head.st-sec", { "data-k": "story-when" }, lab, whenEl(st, true));
      if (!ro()) sec.append(alsoBtn("st-add.st-addw", [wiEl("plus"), "Add trigger"]));
      el.append(sec);
    }
    const rows = h("div.st-rows");
    if (!kid) rows.append(h("div.st-lab", h("span", "Then"), helpMark("What happens, in order. Each time is counted from the When: click it to change it. A step's ⋯ has more; a dashed word, another choice.")));
    // (the timeline is drawn by the steps and the cards under them, one stroke: from the first step's dot to the last step's, or on to the last card under
    // it, each card's line curving off it: first / last say where it starts and ends, edit.css "THE TIMELINE")
    const nr = st.rows.length;
    st.rows.forEach((r, i) => {
      const rb = rowEl(st, r, look.tags[i], look.notes[i]);
      if (i === 0) rb.classList.add("first");
      if (i === nr - 1) rb.classList.add("last");
      rows.append(rb);
      const slot = h(`div.st-kids${i === nr - 1 ? ".last" : ""}`);
      kidSlots.push(slot);
      rows.append(slot);
    });
    if (st.draft) rows.append(h("div.st-hint", "Nothing happens yet. Add a step: what it sets off."));
    el.append(rows);
    if (!ro()) {
      const add = h(`button.st-add${st.draft ? ".go" : ""}`, { type: "button", "data-k": "story-then", title: "Add step: an object to change, a cutscene, a sound or something done at once" }, wiEl("plus"), "Add step");
      add.onclick = () => thenMenu(add, st);
      el.append(h("div.st-foot", add));
    }
    return { el, kidSlots };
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
    groups.forEach((g, gi) => {
      let tgt = box;
      if (lines) {
        // (a line: the join word in a column of its own, so the icons line up; the kind's icon in its colour)
        tgt = h("span.st-wt");
        box.append(h("div.st-wl", { "data-k": "story-when-line" }, h("span.st-wj", gi ? joinBtn() : null), h("span.st-kic", { style: `--kc:${kindColor(g.kind)}` }, wiEl(g.kind)), tgt));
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
        if (i) tgt.append(inner ? word(inner) : i === objs.length - 1 ? joinBtn() : word(","));
        tgt.append(chip(x, { rm: rmSrc(t, x), ...(x === it ? { say: "it", cls: ".it" } : {}) }));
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
        kindMenu(b.isConnected ? b : win.el, x, (k) => rewhen(st, normWhen(w.terms.map((u) => (g.terms.includes(u) ? { ...u, kind: k, flag: foeStart(k, u.on) } : u)), w.join), "Trigger kind"), g.kind, g.terms.flatMap((u) => u.on));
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
  // one row: its time, what happens, its tags, ⋯
  function rowEl(st, r, tags, notes) {
    const el = h(`div.st-row.${r.type}`, { "data-k": "story-row", "data-then": r.then || r.type });
    el.append(timeEl(st, r));
    const say = h("div.st-say");
    if (r.type === "slot") {
      const many = r.targets.length;
      const verb = ro() ? word(sayOf(r.then, many, r.how)) : h("button.st-verb", { type: "button", "data-k": "story-verb", title: "What happens: click for another" }, sayOf(r.then, many, r.how));
      if (!ro()) verb.onclick = () => verbMenu(verb, st, r);
      const icon = h("span.st-ic", { title: fxOf(r.then).label }, wiEl(fxOf(r.then).icon));
      if (fxOf(r.then).off) icon.classList.add("off");
      if (r.then === "teleport") say.append(icon, word("Link teleports to"), ...r.targets.map((x) => chip(x, { rm: () => dropRow(st, r, x) })));
      else if (ORDER_NUM.has(r.then)) say.append(icon, ...r.targets.map((x) => chip(x, { rm: () => dropRow(st, r, x) })), ...amountEls(st, r));
      else say.append(icon, ...r.targets.map((x) => chip(x, { rm: () => dropRow(st, r, x) })), verb);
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
      const open = h("button.z-btn.sm", { type: "button", "data-k": "story-studio-open", onclick: () => { if (changes.cutStudioPanel && changes.cutStudioPanel.open) changes.cutStudioPanel.open(r.id); } }, "Open");
      say.append(h("span.st-ic", wiEl("camera")), word("Cut Studio cutscene"), open);
    }
    el.append(say);
    if (!ro()) {
      const more = h("button.z-ibtn.st-dots", { type: "button", title: "More", "aria-label": "More", "data-k": "story-row-menu" }, "⋯");
      more.onclick = () => rowMenu(more, st, r);
      el.append(more);
    }
    const frag = h("div.st-rowbox", el);
    if (r.type === "cut" && folds[`cut:${r.id}`]) frag.append(stepsEl(st, r));
    // (a warning: its words in the warning colour, a ! card says why)
    if (notes.length) frag.append(h("div.st-notes", ...notes.map((n) => h("div.st-note", { "data-k": n.k }, helpMark(n.title, "warn"), h("span.st-ntxt", { title: n.text }, n.text)))));
    return frag;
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
    return step(`${cap(orderSay(r.then, v, r.targets.length > 1))}`, () => { let ok = false; for (const it of r.items) ok = !!changes.slotAmount(it.target, it.then, v, { was: it.amount }) || ok; return ok; });
  }
  const fmtLen = (steps) => { const n = (steps || []).filter((s) => "look" in s).length; return `${n} ${n === 1 ? "shot" : "shots"}, ${fmtT(shotTimes(steps || []).end).replace("at once", "0 s")}`; };
  function timeEl(st, r) {
    const can = !ro() && ((r.type === "slot" && WAIT_OK.has(r.then)) || r.type === "sound");
    const cam = r.type === "slot" && r.lead;
    const txt = fmtAfter(r.t), title = cam ? `After the camera: it gets there at ${fmtT(r.lead.at)}${r.wait ? `, then ${fmtT(r.wait)} more` : ""}` : r.type === "cut" || r.type === "studio" ? "It starts at once" : "";
    const z = !r.t && !cam ? ".zero" : "";      // (at once: quieter than a wait)
    const el = can ? h(`button.st-time${z}`, { type: "button", "data-k": "story-time", title: title || "When it happens: click to change" }) : h(`span.st-time${z}`, { title });
    if (cam) el.append(h("span.st-tcam", wiEl("camera")));
    // ("after" and the time each kept whole: in the narrowest panel they go on two lines, never "after 15" over "s")
    if (r.t) el.append(h("span.st-tw", "after"), " ", h("span.st-tw", fmtT(r.t))); else el.append(txt);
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
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
  function actMenu(anchor, pick) {
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
          const say = `It already does when ${whenSay(other.when)}: the two join`;
          b.append(h("span.st-why", say));
          b.title = `${say} (${other.when.terms.length > 1 && other.when.join === "all" ? "it will need all of them" : "either one sets it off"}).`;
        }
        box.append(b);
      }
      for (const f of refused || []) { const b = menuItem(h("span.st-mi", wiEl(fxOf(f.slot.then).icon), ORDER_SET.has(f.slot.then) ? ORDERS[f.slot.then].menu.replace(/…$/, "") : cap(sayOf(f.slot.then, 1))), () => {}, { title: f.why }); b.disabled = true; b.append(h("span.st-why", f.why)); box.append(b); }
    }, { cls: "st-menu" });
  }
  // + Then…: an object picked in 3D or from the list, a cutscene, a sound
  function thenMenu(anchor, st) {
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
    pickIn3D("Click what it sets off.", (x) => (B.slotsOf(obj(x)).length ? true : `Nothing happens to the ${nm(x)}`), (x) => chooseThen(addBtnOf(st) || win.el, st, x));
  }
  const addBtnOf = (st) => { const c = cache.get(st.key); return c ? c.el.querySelector(".st-add") : null; };
  function chooseThen(anchor, st, x) {
    const a = obj(x), ss = a ? B.slotsOf(a) : [];
    if (!ss.length) { toast(`Nothing happens to the ${nm(x)}.`, "warn", { ms: 5000 }); return; }
    const srcs = sourcesOf(st), fit = [], refused = [];
    for (const s of ss) { const why = srcs.map((y) => srcWhy(y, x, s.then)).find(Boolean); if (why) refused.push({ slot: s, why }); else fit.push(s); }
    if (!fit.length) { toast(`Can't: ${refused[0] ? refused[0].why : "the build refuses it"}.`, "warn", { ms: 7000 }); return; }
    const anc = anchor && anchor.isConnected ? anchor : win.el;
    slotMenu(anc, x, fit, (s) => {
      flashKey = st.key;
      if (!ORDER_NUM.has(s.then)) { addThen(st, x, s.then); return; }
      // (hurt, heal, set health: how much, of its own health units; its full health said beside)
      if (s.then === CHANNEL_THEN) { numMenu(anc, "TP Channel", { min: CHANNEL[0], max: CHANNEL[1], value: CHANNEL[0], whole: true, unit: "" }, (n) => addThen(st, x, s.then, null, n)); return; }      // (a door: which channel)
      const life = B.lifeOf ? B.lifeOf(a) : null;
      numMenu(anc, `${ORDERS[s.then].menu.replace(/…$/, "")}: how much`, { min: AMOUNT[0], max: AMOUNT[1], value: s.then === "foe_life" && life ? Math.max(1, Math.round(life / 2)) : AMOUNT[0], whole: true, unit: life ? `of ${life}` : "" },
        (n) => addThen(st, x, s.then, null, n));
    }, refused, st);
  }
  function addCut(st, steps) {
    if (ro()) return;
    const why = cutWhy(st.when);
    if (why) { toast(`Can't: ${why}.`, "warn", { ms: 6000 }); return; }
    try {
      step(steps.some((s) => "look" in s) ? "Add a cutscene" : steps.some(isAct) ? actSay(steps.find(isAct)) : "Add a sound", () => changes.cutscene(null, { ...cutWhen(st.when), steps }));
      dropDraft(st.key);
      flashKey = st.key;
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
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
  // WHAT CAN SET A STORY OFF: New's builder card and its menu, Add trigger. Each {k, icon, short (a builder button), long (a menu item), title?, fn(anchor)};
  // add(term) gets the Trigger picked. `load`: Link entering the area is offered (it can't join other Triggers in a cutscene: cutWhy); `say`: Pick in 3D's bar
  function whenChoices(add, { load = true, say = "Click what sets it off." } = {}) {
    const term = (k, x) => ({ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false });
    const free = (kind, o = {}) => ({ kind, on: [], needs: "all", who: null, flag: null, not: false, ...o });
    const kindOf = (a, x) => kindMenu(a && a.isConnected ? a : win.el, x, (k) => add(term(k, x)));
    const out = [
      { k: "pick", icon: "pick", short: "Pick in 3D", long: "An object: pick it in 3D", fn: (a) => pickIn3D(say, (x) => (B.canWire(obj(x)) ? true : `The ${nm(x)} can't set anything off`), (x) => kindOf(a, x)) },
      { k: "find", icon: "find", short: "Find object", long: "An object: find it…", fn: (a) => listMenu(a, "When…", sourceRows(), (x) => kindOf(a, x)) },
    ];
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
    const st = { key: whenKey(when), when, rows: [], draft: true };
    if (then) { if (addThen(st, then.target, then.then)) { flashKey = st.key; filterSel = null; } queue(); return; }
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
    const grid = h("div.st-choices", ...whenChoices((t) => newWhen(normWhen([t], "all"))).map((c) => {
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
      for (const c of whenChoices((t) => newWhen(normWhen([t], "all"), then))) box.append(choiceItem(c, anchor));
    }, { cls: "st-menu" });
  }
  function talkMenu(anchor, pick) {
    castOf();
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
    const anc = anchor && anchor.isConnected ? anchor : win.el;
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
  // + Add trigger: another thing that sets the story off (joined with the story's join; a second enemy beside an enemy means all of them)
  function alsoMenu(anchor, st) {
    const join = (t) => (st.when.terms.length > 1 ? st.when.join : st.when.terms.every((u) => u.kind === "enemies") && t.kind === "enemies" ? "all" : "any");
    const add = (t) => { const when = normWhen([...st.when.terms, t], join(t)); if (whenKey(when) === st.key) { toast("It already waits for that.", "info", { ms: 3000 }); return; } flashKey = whenKey(when); rewhen(st, when, "Add trigger"); };
    openMenu(anchor, (box) => {
      box.append(menuHead("Add trigger"));
      for (const c of whenChoices(add, { load: false, say: "Click what else sets it off." })) box.append(choiceItem(c, anchor));
    }, { cls: "st-menu" });
  }
  function storyMenu(anchor, st, rename = null) {
    openMenu(anchor, (box) => {
      box.append(menuHead("Rule"));
      if (rename && !ro() && changes.setStoryName) box.append(menuItem(h("span.st-mi", wiEl("pencil"), "Rename"), () => rename()));
      const objs = [...objectsOf(st)].filter((x) => obj(x));
      if (objs.length) box.append(menuItem(h("span.st-mi", wiEl("pick"), "Select its objects"), () => { quietSel = true; if (editor.select) editor.select(objs); quietSel = false; }));
      if (!ro()) {
        box.append(menuItem(h("span.st-mi", wiEl("plus"), "Add trigger…"), () => alsoMenu(anchor, st)));
        box.append(menuItem(h("span.st-mi", wiEl("bin"), st.draft ? "Throw away" : "Delete rule"), () => removeStory(st), { cls: "danger", title: "The rule and its cutscenes go; its objects stay" }));
      }
    }, { cls: "st-menu", alignRight: true });
  }
  function removeStory(st) {
    const unname = () => (storyName(st) && changes.setStoryName ? !!changes.setStoryName(st.key, "") : false);
    if (st.draft && !st.rows.length) { dropDraft(st.key); unname(); queue(); return; }
    const items = st.rows.flatMap((r) => r.items);
    if (step("Delete rule", () => { const a = dropSlots(st, items); if (a) unname(); return a; })) toast("Rule deleted. Its objects stay.", "info", { ms: 5000, actions: undoAction() });
  }
  function dropRow(st, r, only = null) {
    const items = only ? r.items.filter((it) => it.target === only) : r.items;
    if (step(only ? `Take ${nm(only)} off` : "Take it off", () => dropSlots(st, items))) toast(`${only ? nm(only) : "It"} taken off. Objects stay.`, "info", { ms: 4000, actions: undoAction() });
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
            for (const k of kinds) box.append(menuItem(h("span.st-mi", wiEl(k), kindItem(k, ks[0].type).replace(/^(?!Link )./, (c) => c.toLowerCase())), () => { flashKey = addDraft(normWhen([{ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false }], "all")); filterSel = null; queue(); }));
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
    const srcs = sourcesOf(st);
    for (const it of r.items) for (const s of srcs) {
      const why = s.from === null ? freeWhy(s.kind, then) : (() => { const c = B.wireCheck(s.from, it.target, then, s.kind, s.flag || null); return c.ok || c.already ? null : c.why || "The build refuses it"; })();
      if (why && !/Already wired to this object's other slot|Already/.test(why)) { toast(`Can't: ${why}.`, "warn", { ms: 7000 }); return; }
    }
    const amt = ORDER_NUM.has(then) ? (then === CHANNEL_THEN) === (r.then === CHANNEL_THEN) && r.amount || AMT(then)[0] : null;      // (a channel is no amount: each its own)
    let ok = false;
    step(`Instead: ${ORDER_SET.has(then) ? orderSay(then, amt, r.targets.length > 1) : sayOf(then, r.targets.length)}`, () => {
      for (const it of r.items) {
        const o = slotOpts(it.target, it.then, it.amount);
        for (const s of srcs) unwireSrc(s, it.target, it.then, it.amount);
        for (const s of srcs) ok = wireSrc(s, it.target, then, amt) || ok;
        if (srcs.length > 1 && changes.slotNeeds) changes.slotNeeds(it.target, then, st.when.join, amtOpt(then, amt));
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
  // a story with its first source and kind
  function startStory(x, k) { flashKey = addDraft(normWhen([{ kind: k, on: [x], needs: "all", who: null, flag: foeStart(k, [x]), not: false }], "all")); filterSel = null; queue(); }

  // ---- Pick in 3D: a bar over the view; the next object clicked (that fits) is taken; Esc or Cancel stops
  function pickIn3D(say, accept, done) {
    if (ro()) return;
    endPick();
    quietSel = true;
    if (editor.select) editor.select([]);
    quietSel = false;
    const bar = h("div.lg-floatbar.pick.st-pickbar", { "data-k": "story-pickbar", role: "status" }, wiEl("pick"), h("span", say),
      h("button.z-btn.sm", { type: "button", "data-k": "story-pick-cancel", onclick: () => endPick() }, "Cancel"));
    viewEl().append(bar);
    let t = 0;
    const off = editor.on ? editor.on("selection:changed", () => {
      clearTimeout(t);
      t = setTimeout(() => {
        if (!picking) return;
        const s = selection();
        if (s.length !== 1 || !obj(s[0])) return;
        const ok = accept(s[0]);
        if (ok !== true) { toast(typeof ok === "string" ? `${ok}.` : "That one can't be used here.", "warn", { ms: 4000 }); return; }
        const x = s[0];
        endPick();
        done(x);
      }, 0);
    }) : () => {};
    const esc = (e) => { if (e.key === "Escape") { e.stopPropagation(); e.preventDefault(); endPick(); } };
    addEventListener("keydown", esc, true);
    picking = { bar, stop: () => { clearTimeout(t); if (typeof off === "function") off(); removeEventListener("keydown", esc, true); } };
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
  function focusPiece(x) {
    if (!obj(x)) return false;
    show();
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
    for (const r of s.rows) if (r.type === "slot") for (const x of r.targets) if (!obj(x)) tgt.push(x);
    const shot = [];
    for (const r of s.rows) if (r.steps) for (const x of r.steps) if (x && "look" in x && !obj(String(x.look))) shot.push(String(x.look));
    return { src, tgt, shot };
  };
  function describe(st) {
    const d0 = descs.get(st);      // (the names' epoch is checked once per paint, before the page asks: paint → epochCheck → host.before)
    if (d0 && d0.epoch === epoch && d0.ro === ro() && d0.data === B.data) return d0;
    const t0 = st.when.terms[0] || { kind: "load" }, name = st.parent ? null : storyName(st), say = whenSay(st.when);
    const objects = new Set(), problems = [], words = [name || ""];
    const walk = (s, depth) => {
      if (depth > 64) return;
      for (const x of objectsOf(s)) objects.add(x);
      words.push(whenSay(s.when), ...s.rows.map((r) => rowText(r)));
      const g = goneOf(s), n = g.src.length + g.tgt.length + g.shot.length;
      if (n) problems.push({ k: "gone", st: s, text: n === 1 ? "Missing object" : `${n} missing objects`, x: [...g.src, ...g.tgt, ...g.shot][0],
        title: "An object in this rule was deleted: the build leaves that part of the rule out.", fix: !ro() && g.src.length + g.tgt.length > 0 });
      for (const r of s.rows) if (r.type === "slot") for (const nt of notesOf(r)) if (nt.k === "slot-groups") problems.push({ k: nt.k, st: s, text: nt.text, title: nt.title, x: r.targets[0] });
      for (const r of s.rows) for (const k of r.kids) walk(k, depth + 1);
    };
    walk(st, 0);
    const r = st.rows.find((x) => x.type === "slot") || st.rows[0];
    const first = !r ? null : r.type === "slot" ? { icon: fxOf(r.then).icon, off: !!fxOf(r.then).off, text: r.then === "teleport" ? `Link teleports to ${r.targets.map(nm).join(", ")}` : cap(rowText(r)) }
      : r.type === "sound" ? { icon: (r.steps || []).some(isAct) ? actIcon((r.steps || []).find(isAct)) : "sound", text: cap(rowText(r)) || "Sounds" } : { icon: "camera", text: "Cutscene" };
    const d = { key: st.key, title: name || say, named: !!name, say, kind: t0.kind, color: kindColor(t0.kind), first, count: countOf(st), objects, problems, draft: !!st.draft,
      text: words.join(" ").toLowerCase(), epoch, ro: ro(), data: B.data };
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
    if (st.draft && !st.rows.length) { if (terms.length) rewhen(st, normWhen(terms, st.when.join), "Take missing objects off"); else { dropDraft(st.key); queue(); } return true; }
    const ok = step("Take missing objects off", () => {
      let did = false;
      if (bad.length) did = dropSlots(st, bad) || did;
      if (!terms.length) { did = dropSlots(st, items.filter((it) => !bad.includes(it))) || did; if (storyName(st) && changes.setStoryName) changes.setStoryName(st.key, ""); }
      else if (g.src.length) did = rewhen(left, normWhen(terms, st.when.join), "Take missing objects off") || did;
      return did;
    });
    if (ok) toast(`Missing ${lost.size === 1 ? "object" : "objects"} taken off.`, "info", { ms: 5000, actions: undoAction() });
    return !!ok;
  }
  const api = {
    open: show, close: hide, toggle, model, pickIn3D, focusPiece, paint: () => paint(),
    // (the Logic page: its host, the rules it shows, a rule's index line and fix, New rule, delete, Esc, the objects picked in 3D)
    host(hst) { host = hst || null; return api; }, only(keys) { only = keys ? new Set(keys) : null; return api; }, get shownKeys() { return only; },
    describe, fixGone, newRule: () => startBuild(), remove: (st) => removeStory(st), escape: () => escNow(), closed: () => closedNow(),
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

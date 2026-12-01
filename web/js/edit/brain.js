// Brain: how an enemy fights, as blocks you can read and change (a design decision, 2026-11-16): the enemy AI narrowed down to blocks in a simple
// loop chart, so almost anyone can open it, follow it well enough and move parts about; a tab of its own, with a clear layout, pictures of the flow and
// short descriptions.
// The layout is a plain one (a design decision, 2026-11-17): it assumes no prior knowledge but keeps every explanation short, and stays professional
// in look: its states as one line of words, the time between its
// attacks, and each plan as one sentence with when it applies and how often, opening to its steps on a click.
// On top of that (a design decision, 2026-11-17): DIFFICULTY, three dials that each make the right edits underneath
// (Eagerness: `pace`; Spacing: `cut` BackStep; Reactive: `counter`), and the picked state drawn as a small FLOW CHART: how it comes
// in, what it attacks with, the wait, then the moments that interrupt (when hit, when Link blocks it ...), each box one line, a click showing its plans.
// A page over the 3D view, as the Logic graph and NPC Dialogue are (one of the three at a time; the Toolbox folds while it shows). How it is laid out, what
// every part is called and what it reads is written up for whoever restyles it in tasks/BRAIN_UI.md: keep that file true when this one changes.
// What it shows is the server's (POST /api/brain, oot/brainview.py). What it changes is the piece's own `ai` setting ({"op": "tune", "values": {"ai":
// {"edits": [...], "pace": 0.5}}}, oot/enemyai.py): a plan taken out, one step's move changed to another of the enemy's own moves (both kinds of change
// were seen working in the game on a Stalfos: cards AI2 and AI3, 2026-11-16), and, not seen yet (card BR2): how often a plan is picked (its weight) and
// the pauses between its attacks (the Pace slider). The checks and the order of steps are shown and not changed yet.
// An edit is asked of the server before it is kept, so a refused one (a list left with no plan) is said in plain words and nothing changes. A piece whose
// option already changes its fight (the Stalfos's How it fights) opens with that shown; the first change made here turns it into the Brain's own edits and
// sets that option back, so the two never fight over the piece.
//   installBrain(editor, changes, {properties, ask}) → {open(hash?), close(), toggle(), isOpen, win {el, body}, shown, state(), pick(stateId, listKey?),
//                                                       remove(list, i), putBack(list, i), setMove(list, i, j, move), setWeight(list, i, weight | null),
//                                                       setPace(factor), setFace(on), setCounter(0 | 1 | 2, metres?), copyToOthers(), others(),
//                                                       reset(), ready, dispose()}
// Every placed enemy has its own brain: the side lists each one by itself ("Stalfos 1", "Stalfos 2"), and Copy to others gives this one's brain to the
// others of its kind in one undo step.
import { h, titled } from "./dom.js";
import { windows } from "../win.js";
import { api } from "../api.js";
import { isEnemy } from "./chestlinks.js";
import { pieceName } from "./labels.js";
import { wordsOf } from "../keymap.js";
import { TAB_ICONS } from "../tabs.js";

// 16 px line icons: the page's own (brain: the tab), a move's kind (oot/brainview.py move_kind), a check's kind (_check), and the bar's
const ICONS = {
  brain: "M3.2 6.2A4.9 4.9 0 0 1 12 4.6M12.4 2.3v2.6H9.8M12.8 9.8A4.9 4.9 0 0 1 4 11.4M3.6 13.7v-2.6h2.6M8 6.7a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6z",
  attack: "M13 3 5.5 10.5M13 3h-3M13 3v3M4 9l3 3M3 13l1.5-1.5", step: "M2.5 12c1-6.5 8-6.5 10.5-1M10.5 10.5l2.5.7.8-2.6",
  move: "M5 8h9M11 5l3 3-3 3M2 5h3M2 11h3M2 8h1", wait: "M8 2.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11zM8 5v3l2 1.5",
  turn: "M12.5 8a4.5 4.5 0 1 1-1.6-3.4M11.5 2v3h-3", taunt: "M3 6.5v3l6 2.5v-8zM11.5 6.5c.8.8.8 2.2 0 3M13 5c1.6 1.6 1.6 4.4 0 6",
  signal: "M4 14V2.5M4 3h7.5l-2 2.5 2 2.5H4", other: "M8 6.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z",
  distance: "M2 8h12M2 8l2.5-2.5M2 8l2.5 2.5M14 8l-2.5-2.5M14 8l-2.5 2.5", space: "M2.5 5V2.5H5M11 2.5h2.5V5M13.5 11v2.5H11M5 13.5H2.5V11",
  facing: "M1.5 8s2.5-4.5 6.5-4.5S14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8zM8 6.2a1.8 1.8 0 1 0 0 3.6 1.8 1.8 0 0 0 0-3.6z",
  partner: "M5.5 4a1.7 1.7 0 1 0 0 3.4 1.7 1.7 0 0 0 0-3.4zM2.5 12.5c0-2 1.3-3 3-3s3 1 3 3M11 5a1.4 1.4 0 1 0 0 2.8A1.4 1.4 0 0 0 11 5zM10.5 9.6c1.8-.2 3 .9 3 2.9",
  link: "M8 3a5 5 0 1 0 0 10A5 5 0 0 0 8 3zM8 1v3M8 12v3M1 8h3M12 8h3", mode: "M9 1.5 3.5 9H8l-1 5.5L12.5 7H8z",
  timer: "M4.5 2h7M4.5 14h7M5 2.2c0 3 3 3.8 3 5.8s-3 2.8-3 5.8M11 2.2c0 3-3 3.8-3 5.8s3 2.8 3 5.8",
  health: "M8 13.5S2.5 10 2.5 6.2A2.9 2.9 0 0 1 8 5a2.9 2.9 0 0 1 5.5 1.2C13.5 10 8 13.5 8 13.5z",
  x: "M4 4l8 8M12 4l-8 8", right: "M6 4l4 4-4 4", down: "M4 6l4 4 4-4", undo: "M6 4 3 7l3 3M3 7h6a4 4 0 0 1 0 8H7", redo: "M10 4l3 3-3 3M13 7H7a4 4 0 0 0 0 8h2", next: "M3 8h9M9 5l3 3-3 3",
  check: "M3 8.5l3 3 7-7", dice: "M3 3h10v10H3zM6 6h.01M10 10h.01M10 6h.01M6 10h.01M8 8h.01", play: "M5 3.5v9l7-4.5z", list: "M6 4h8M6 8h8M6 12h8M2.5 4h.01M2.5 8h.01M2.5 12h.01",
};
const svg = (name) => `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="${ICONS[name] || ICONS.other}"/></svg>`;
// (the Brain itself, wherever it is drawn (its page's title, Edit Brain, the empty pictures), is the top bar's tab icon: one icon per part, 2026-11-18)
const ic = (name, cls = "") => { const el = h("span.brn-ic" + (cls ? "." + cls : ""), { "aria-hidden": "true" }); el.innerHTML = name === "brain" ? TAB_ICONS.brainbtn : svg(name); return el; };
const IDLE = ["Wait", "Wander"], FIGHT = "LandBattle", HOME = "ReturnToHomePosition";      // (the usual round: the game's own names for those states)
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

export function installBrain(editor, changes, { properties = changes.properties || null, ask = (body) => api.post("/api/brain", body) } = {}) {
  const offs = [];
  let win = null, stage = null, bar = null, side = null, main = null, railBtn = null;
  let hash = null, data = null, busy = false, error = null, picked = null, menu = null, asked = 0, ready = Promise.resolve(null);
  const listOf = new Map();      // state id -> the list shown under it
  let mine = false, again = 0;   // (mine: the level is changing by this page's own edit; again: the timer that reads the piece again after any other change)
  const detail = true;           // (a plan's steps show only in its opened card, with everything written out)
  const openPlans = new Set();   // "<list key> <plan>": the plan cards showing their steps
  const foldKinds = new Map();   // the side: a kind's name -> its rows shown (true) or folded (false), once the user has clicked it
  const obj = (x) => (x ? editor.objects.get(x) : null);
  const ro = () => !!changes.readOnly;
  const toast = (m, k = "info", o = {}) => { try { editor.ui.toast(m, k, { ms: 5000, ...o }); } catch (e) { /* (no toasts) */ } };
  const tuneOf = (x) => { try { return (changes.tuneOf ? changes.tuneOf(x) : {}) || {}; } catch (e) { return {}; } };
  const baseType = (a) => String((a && a.type) || "").replace(/_MkS$/, "");
  const isOpen = () => !!stage && !stage.hidden;
  const viewEl = () => document.getElementById("view") || document.body;

  // ---- asking the server ----
  function body(x, ai) {
    const a = obj(x), v = tuneOf(x);
    return { type: baseType(a), options: v.options || {}, ai: ai === undefined ? (v.ai || null) : ai };
  }
  function load() {
    const a = obj(hash);
    if (!a || !isEnemy(a)) { data = null; error = null; busy = false; paint(); return (ready = Promise.resolve(null)); }
    const mine = ++asked;
    busy = true; paint();
    return (ready = ask(body(hash)).then((d) => {
      if (mine !== asked) return null;
      data = d; error = null; busy = false;
      if (d.ok && !(d.states || []).some((s) => s.id === picked)) picked = ((d.states || []).find((s) => s.lists.length) || d.states[0] || {}).id || null;
      paint();
      return d;
    }, (e) => { if (mine === asked) { data = null; error = (e && e.message) || "The server did not answer."; busy = false; paint(); } return null; }));
  }

  // ---- the edits: the page as it stands, as the piece's own list of edits, with one change ----
  function editsOf(d) {
    // (a list that borrows its plans shows the lender's: an edit names the lender, `edit`, and is counted once)
    const out = new Map();
    for (const l of d.lists) for (const p of l.plans) {
      const k = l.edit || l.key;
      if (p.removed && !p.added) { out.set(`${k} ${p.i}`, { list: k, plan: p.i, remove: true }); continue; }
      if (p.added) continue;      // (a plan a dial adds has no place in the game's list: the dial is its edit)
      for (const s of p.steps) if (s.was && s.move && s.j !== null) out.set(`${k} ${p.i} ${s.j}`, { list: k, plan: p.i, step: s.j, move: s.move });
      if (p.was_weight !== undefined) out.set(`${k} ${p.i} w`, { list: k, plan: p.i, weight: p.weight });
    }
    return [...out.values()];
  }
  const paceOf = (d) => (d && d.pace ? d.pace.factor : 1);
  // the dials' own edits as the piece has them (the server's `ai`): no wind-up, and the counter-attack
  const dialsOf = (d) => ({ pace: paceOf(d), cut: (d && d.ai && d.ai.cut) || null, counter: (d && d.ai && d.ai.counter) || 0 });
  const countOf = (d) => { const x = dialsOf(d); return editsOf(d).length + (x.pace !== 1 ? 1 : 0) + (x.cut ? 1 : 0) + (x.counter ? 1 : 0); };
  // (the server names a list by its file: said here by the names it has on the page)
  const nameOfList = (d, l) => { const s = d.states.find((y) => y.id === l.state); return l.label === "Normally" ? (s ? s.label : "Normally") : l.label; };
  const plain = (m, d) => d.lists.slice().sort((x, y) => y.key.length - x.key.length).reduce((t, l) => t.split(l.key).join(`"${nameOfList(d, l)}"`), String(m));
  function keep(edits, label, over = {}) {
    if (ro()) { toast(`Read only: ${changes.readOnly}`, "warn"); return Promise.resolve(false); }
    if (!data || !data.ok || !obj(hash)) return Promise.resolve(false);
    const x = hash, was = data, now = { ...dialsOf(data), ...over };
    const spec = { ...(edits.length ? { edits } : {}), ...(now.pace !== 1 ? { pace: now.pace } : {}), ...(now.cut && now.cut.length ? { cut: now.cut } : {}), ...(now.counter ? { counter: now.counter } : {}) };
    const ai = Object.keys(spec).length ? spec : null;
    // (asked first: the server builds the edit against the enemy's own lists, and says in plain words why it can't)
    return (ready = ask(body(x, ai)).then((d) => {
      const patch = { ai };
      if (was.from === "option" && was.option) patch.options = { [was.option]: null };      // (the option's own change is now the Brain's)
      // (its own change: the answer just got is what the page shows, so the level's "changed" is not a reason to ask again, which would close an open menu)
      mine = true;
      try { changes.tune(x, patch, { label }); } finally { mine = false; }
      if (was.from === "option" && was.option) toast("Its option is set back to normal: the changes made here take over.", "info");
      if (x === hash) { data = { ...d, from: ai ? "piece" : null }; error = null; paint(); }
      return true;
    }, (e) => { toast(plain((e && e.message) || "That change could not be made.", was), "warn"); return false; }));
  }
  const without = (edits, f) => edits.filter((e) => !f(e));
  const remove = (list, i) => keep([...without(editsOf(data), (e) => e.list === list && e.plan === i), { list, plan: i, remove: true }], "Take out a plan");
  const putBack = (list, i) => keep(without(editsOf(data), (e) => e.list === list && e.plan === i && e.remove), "Put a plan back");
  function setMove(list, i, j, move) {
    const l = data.lists.find((y) => (y.edit || y.key) === list), s = l && l.plans[i] && !l.plans[i].added && l.plans[i].steps.find((y) => y.j === j);
    if (!s) return Promise.resolve(false);
    const rest = without(editsOf(data), (e) => e.list === list && e.plan === i && e.step === j);
    return keep(move === null ? rest : [...rest, { list, plan: i, step: j, move }], "Change a move");      // (null: back to the game's own move, the edit goes)
  }
  // how often a plan is picked: its weight (null: back to the game's own)
  function setWeight(list, i, weight) {
    const l = data.lists.find((y) => (y.edit || y.key) === list), q = l && l.plans[i];
    if (!q) return Promise.resolve(false);
    const game = q.was_weight !== undefined ? q.was_weight : q.weight, rest = without(editsOf(data), (e) => e.list === list && e.plan === i && e.weight !== undefined);
    return keep(weight === null || Number(weight) === game ? rest : [...rest, { list, plan: i, weight: Math.max(0, Math.round(Number(weight) * 1000) / 1000) }], "Change how often");
  }
  // the pauses between its attacks, times `factor` (1: the game's own)
  const setPace = (factor) => keep(editsOf(data), "Change its eagerness", { pace: Math.max(0.1, Math.min(5, Math.round(Number(factor) * 100) / 100)) || 1 });
  // the other two dials: no wind-up (the back step before an attack goes), and a counter-attack plan (0: none, 1: sometimes, 2: often)
  const setFace = (on) => keep(editsOf(data), on ? "Come straight in" : "Back off first", { cut: on ? ["BackStep"] : null });
  // (the distance: left out when it is the enemy's own, so a plain 1 or 2 is kept as before)
  function setCounter(level, within) {
    const c = (data && data.dials && data.dials.counter) || {}, lv = [0, 1, 2].includes(level) ? level : 0;
    const m = within === undefined ? c.within : within === null ? c.default : Math.max(1, Math.min(10, Math.round(Number(within) * 100) / 100));
    return keep(editsOf(data), "Change how it reacts", { counter: !lv ? 0 : !m || m === c.default ? lv : { level: lv, within: m } });
  }
  // ---- the others of its kind: the placed enemies with the same name and game actor, each with its own brain ----
  const kindOf = (a) => `${baseType(a)}|${pieceName(editor, changes, a)}`;
  const others = () => { const a = obj(hash); return a && isEnemy(a) ? editor.objects.all().filter((b) => isEnemy(b) && b.hash !== hash && kindOf(b) === kindOf(a)).map((b) => b.hash) : []; };
  // this one's brain, given to the others of its kind: each is asked of the server first (one whose options make it another actor may refuse), all kept in one undo step
  async function copyToOthers() {
    if (ro()) { toast(`Read only: ${changes.readOnly}`, "warn"); return 0; }
    const to = others(), a = obj(hash);
    if (!data || !data.ok || !a || !to.length) return 0;
    const ai = (data.from === "piece" || data.from === "option") ? (data.ai || null) : null, name = pieceName(editor, changes, a), patches = [];
    for (const x of to) {
      try {
        const v = tuneOf(x), patch = { ai };
        // (an option of its own that changes its fight is set back, as when the Brain takes over here)
        if (ai && !v.ai && Object.keys(v.options || {}).length) { const cur = await ask(body(x)); if (cur && cur.from === "option" && cur.option) patch.options = { [cur.option]: null }; }
        if (ai) await ask(body(x, ai));
        patches.push([x, patch]);
      } catch (e) { /* (refused for that one: left as it is, counted below) */ }
    }
    if (patches.length) {
      mine = true;
      try {
        const run = () => { for (const [x, patch] of patches) changes.tune(x, patch, { label: "Copy a brain" }); };
        if (changes.gesture) changes.gesture("Copy a brain to the others", run); else run();
      } finally { mine = false; }
    }
    const miss = to.length - patches.length;
    toast(patches.length ? `Copied to ${patches.length} other ${name}${miss ? `; ${miss} could not take it` : ""}. Undo takes it back.` : `The other ${name} could not take this brain.`, patches.length ? "info" : "warn");
    paint();
    return patches.length;
  }
  const reset = () => keep([], "Put its fight back", { pace: 1, cut: null, counter: 0 });
  function pick(stateId, listKey) { picked = stateId; if (listKey) listOf.set(stateId, listKey); closeMenu(); paint(); return api_; }

  // ---- the bar ----
  function paintBar() {
    const a = obj(hash), ok = !!(a && data && data.ok), n = ok ? countOf(data) : 0;
    const btn = (k, icon, label, o = {}) => h("button.z-btn.quiet.sm" + (o.on ? ".on" : ""), { type: "button", "data-k": k, title: o.title || label, "aria-label": label, disabled: !!o.off,
      ...(o.pressed === undefined ? {} : { "aria-pressed": String(o.pressed) }), onclick: o.run }, icon ? ic(icon) : null, o.text === false ? null : label);
    bar.replaceChildren(...[      // (an absent part is left out: replaceChildren would write null as the word "null")
      h("span.lg-title.brn-title", ic("brain"), "Brain"),
      h("span.lg-bsep"),
      a && isEnemy(a) ? h("b.brn-who", { "data-k": "brain-who" }, pieceName(editor, changes, a)) : h("span.lg-count", "How an enemy fights"),
      ok ? h("span.brn-count" + (n || data.from === "option" ? ".chg" : ""), { "data-k": "brain-count" },
        data.from === "option" ? "Changed by its option" : n ? `${n} change${n === 1 ? "" : "s"}` : "The game's own fight") : null,
      h("span.lg-grow"),
      ok && others().length ? btn("brain-copy", null, titled("Copy to others"), { off: ro() || busy,
        title: `Give this brain to the other ${others().length} ${pieceName(editor, changes, a)} here (one Undo takes it back)`, run: () => copyToOthers() }) : null,
      ok ? btn("brain-reset", null, titled("Put back"), { off: ro() || !n, title: "Put its whole fight back as the game's (Undo brings yours back)", run: () => reset() }) : null,
      h("span.lg-bsep"),
      btn("brain-undo", "undo", "Undo", { off: changes.canUndo === false, title: `Undo (${wordsOf("undo")})`, run: () => changes.undo && changes.undo() }),
      btn("brain-redo", "redo", "Redo", { off: changes.canRedo === false, title: `Redo (${wordsOf("redo")})`, run: () => changes.redo && changes.redo() }),
      h("span.lg-bsep"),
      btn("brain-close", "x", "Close", { text: false, title: "Close the Brain (back to the 3D view)", run: () => close() })].filter(Boolean));
  }

  // ---- the side: every enemy in the area can be picked by itself (each has its own brain). One of a kind is one row. Several of a kind sit under
  // their kind's row, told apart by a number in the order placed; a kind of more than FOLD is folded until clicked (Hyrule Field has 65 enemies),
  // and the kind of an enemy just picked opens ----
  const FOLD = 4;
  let sideFor = null;      // (the enemy the side was last painted for: another one picked opens its kind again)
  function paintSide() {
    const kinds = new Map(), fresh = hash !== sideFor;
    sideFor = hash;
    for (const a of editor.objects.all()) { if (!isEnemy(a)) continue; const n = pieceName(editor, changes, a); if (!kinds.has(n)) kinds.set(n, []); kinds.get(n).push(a); }
    const row = (a, name, sub) => {
      const on = a.hash === hash, edited = !!tuneOf(a.hash).ai;
      return h("button.brn-foe" + (sub ? ".sub" : "") + (on ? ".on" : ""), { type: "button", "data-hash": a.hash, "aria-pressed": String(on),
        onclick: () => { if (editor.select) editor.select([a.hash]); open(a.hash); } }, h("span.brn-foe-n", name), edited ? h("span.brn-foe-c.chg", { "data-k": "brain-foe-edited" }, "edited") : null);
    };
    const rows = [...kinds].sort((x, y) => x[0].localeCompare(y[0])).flatMap(([name, all]) => {
      if (all.length === 1) return [row(all[0], name, false)];
      const has = all.some((a) => a.hash === hash);
      if (has && fresh) foldKinds.delete(name);
      const shown = foldKinds.has(name) ? foldKinds.get(name) : has || all.length <= FOLD;
      const edited = all.filter((a) => tuneOf(a.hash).ai).length;
      return [h("button.brn-foe.kind", { type: "button", "data-k": "brain-kind", "data-kind": name, "aria-expanded": String(shown),
        onclick: () => { foldKinds.set(name, !shown); paintSide(); } },
        ic(shown ? "down" : "right"), h("span.brn-foe-n", name), !shown && edited ? h("span.brn-foe-c.chg", `${edited} edited`) : null, h("span.brn-foe-c", String(all.length))),
        ...(shown ? all.map((a, k) => row(a, `${name} ${k + 1}`, true)) : [])];
    });
    side.replaceChildren(...[
      h("div.brn-side-h", "Enemies here"),
      rows.length ? h("div.brn-foes", { "data-k": "brain-foes" }, ...rows) : h("p.brn-side-none", { "data-k": "brain-nofoes" }, "No enemies in this area yet. Place one from Objects."),
      rows.length ? h("p.brn-side-tip", "Each one has its own brain. The one picked here is selected in the 3D view.") : null].filter(Boolean));
  }

  // ---- its states, as lines of words: the usual round, the state the fight drops into, the rest ----
  // (only the changes its own brain graph makes are said: the server's `loop`, from kit/brain_rounds.json. A state is a button: it shows that state's plans)
  function statesEl() {
    const by = new Map(data.states.map((s) => [s.id, s])), word = (a, b) => (data.loop.find((x) => x[0] === a && x[1] === b) || [])[2] || "";
    const has = (a, b) => data.loop.some((x) => x[0] === a && x[1] === b), drawn = new Set();
    const count = (s) => s.lists.reduce((t, k) => t + (data.lists.find((l) => l.key === k) || { plans: [] }).plans.filter((p) => !p.removed).length, 0);
    const pill = (s) => { drawn.add(s.id); return h("button.brn-st" + (s.id === picked ? ".on" : "") + (s.lists.length ? "" : ".plain"), { type: "button", "data-k": "brain-state", "data-state": s.id,
      "aria-pressed": String(s.id === picked), title: s.lists.length ? `${s.label}: ${count(s)} plan${count(s) === 1 ? "" : "s"}` : `${s.label}. ${s.note}`, onclick: () => pick(s.id) }, s.label); };
    const go = (t) => h("span.brn-go", t);
    const first = [], idle = IDLE.filter((id) => by.has(id));
    idle.forEach((id, k) => { if (k) first.push(go("or")); first.push(pill(by.get(id))); });
    if (by.has(FIGHT)) {
      const from = idle.find((id) => has(id, FIGHT));
      if (idle.length) first.push(go(from ? `→ ${word(from, FIGHT)} →` : "·"));
      first.push(pill(by.get(FIGHT)));
      if (by.has(HOME) && has(FIGHT, HOME)) {
        first.push(go(`→ ${word(FIGHT, HOME)} →`), pill(by.get(HOME)));
        const back = idle.find((id) => has(HOME, id));
        if (back) first.push(go(`→ back to ${by.get(back).label}`));
      } else {
        const quit = idle.find((id) => has(FIGHT, id));
        if (quit) first.push(go(`→ ${word(FIGHT, quit)} → back to ${by.get(quit).label}`));
      }
    }
    const rows = first.length ? [h("div.brn-line", ...first)] : [];
    for (const s of data.states) {      // (a state the fight drops into and comes back from: Can't reach Link)
      if (drawn.has(s.id) || !by.has(FIGHT) || !(has(FIGHT, s.id) || has(s.id, FIGHT))) continue;
      rows.push(h("div.brn-line", go(has(FIGHT, s.id) ? `When it ${word(FIGHT, s.id)}:` : "From the fight:"), pill(s), has(s.id, FIGHT) && word(s.id, FIGHT) ? go(`until it ${word(s.id, FIGHT).replace(/ again$/, "")} again`) : null));
    }
    const rest = data.states.filter((s) => !drawn.has(s.id));
    if (rest.length) rows.push(h("div.brn-line", rows.length ? go("Also:") : null, ...rest.map(pill)));
    return h("div.brn-states-line", { "data-k": "brain-loop" }, ...rows);
  }

  // ---- a list's plans ----
  function closeMenu() { if (menu) { menu.remove(); menu = null; } }
  function moveMenu(at, l, p, k) {
    closeMenu();
    const s = p.steps[k], j = s.j;
    menu = h("div.brn-menu", { "data-k": "brain-moves", role: "menu" },
      h("div.brn-menu-h", "Do this instead"),
      ...data.moves.filter((m) => m.id !== s.move).map((m) => h("button.brn-menu-i.k-" + m.kind, { type: "button", role: "menuitem", "data-move": m.id,
        onclick: () => { closeMenu(); setMove(l.edit || l.key, p.i, j, m.id); } }, ic(m.kind), m.label)),
      s.was ? h("button.brn-menu-i.back", { type: "button", role: "menuitem", "data-move": "",
        onclick: () => { closeMenu(); setMove(l.edit || l.key, p.i, j, null); } }, ic("undo"), `Back to ${s.was}`) : null);
    menu._for = at;
    main.append(menu);
    const r = at.getBoundingClientRect(), b = main.getBoundingClientRect();
    menu.style.left = Math.max(6, Math.min(r.left - b.left + main.scrollLeft, main.clientWidth - menu.offsetWidth - 6)) + "px";
    menu.style.top = (r.bottom - b.top + main.scrollTop + 4) + "px";
  }
  const chip = (c) => h("span.brn-chk.k-" + c.kind, { title: c.tip ? `${c.text}\n${c.tip}` : c.text }, ic(c.kind), c.text);
  // (a step's time limit is the game's own number: most likely frames, 60 to a second, which is a guess: tasks/ENEMY_AI_PATTERNS.md Q3)
  const span = (n) => (n >= 30 ? `about ${Math.round(n / 6) / 10} s` : "a moment");
  const said = (cs) => cs.map((c) => c.text).join(", ");
  function stepEl(l, p, k) {
    const s = p.steps[k], j = s.j === null || s.j === undefined ? k : s.j, can = !ro() && !p.removed && !p.added && !!s.move && s.j !== null;
    // (a step with checks of its own runs only if they pass; when they fail the game skips it, ends the plan there, or does its fallback move:
    // oot/brainview.py `else`, from the game's ExecModeOnStartFailed. Such a step is drawn dashed)
    const opt = s.if.length > 0;
    const last = k === p.steps.length - 1;
    const orElse = !opt ? "" : s.else === "end" ? (last ? "the plan ends without this move" : "the plan ends here") : s.else === "other" ? `it does ${s.alt} instead` : "this step is skipped";
    const short = !opt ? "" : s.else === "end" ? "else stop" : s.else === "other" ? `else ${s.alt}` : "else skip";
    const tip = [s.label, opt ? `Only if: ${said(s.if)}` : "", opt ? `Otherwise ${orElse}.` : "", s.until.length ? `Until: ${said(s.until)}` : "",
      s.limit ? `Gives up after ${span(s.limit)} (the game's number is ${s.limit}; reading it as 60 to a second is a guess)` : "", s.was ? `Changed here. The game's own: ${s.was}` : "", can ? "Click to change this move" : ""].filter(Boolean).join("\n");
    const b = h("button.brn-mv.k-" + s.kind + (opt ? ".opt" : "") + (s.was ? ".chg" : ""), { type: "button", "data-k": "brain-step", "data-step": String(j), "data-else": opt ? s.else : null,
      disabled: !can, title: tip, onclick: (e) => { e.stopPropagation(); if (menu && menu._for === b) { closeMenu(); return; } moveMenu(b, l, p, k); } },
      h("span.brn-mv-top", ic(s.kind), h("span.brn-mv-t", s.label)),
      s.until.length ? h("span.brn-mv-s.until", "until " + said(s.until)) : null,
      detail && opt ? h("span.brn-mv-s.if", "only if " + said(s.if)) : null,
      detail && opt ? h("span.brn-mv-s.else", short) : null);
    return b;
  }
  // how likely, in a word (the bar's share is the weight's logarithm against the list's heaviest plan)
  const likely = (p, share) => (p.weight <= 0 ? "Never" : share >= 66 ? "Often" : share >= 33 ? "Sometimes" : "Rarely");
  function planEl(l, p, top) {
    const share = p.removed ? 0 : Math.round(100 * Math.log(1 + p.weight) / Math.log(1 + (top || 1)));
    const k = `${l.key} ${p.i}`, open = openPlans.has(k) && !p.removed;
    const toggle = () => { if (p.removed) return; if (openPlans.has(k)) openPlans.delete(k); else openPlans.add(k); closeMenu(); paint(); };
    const stop = (fn) => (e) => { e.stopPropagation(); fn(); };
    const inner = p.checks.filter((c) => c.inner).map((c) => c.text);
    const head = h("header.brn-plan-h", { "data-k": "brain-plan-head", role: "button", tabindex: p.removed ? "-1" : "0", "aria-expanded": String(open),
      title: p.removed ? "" : open ? "Hide its steps" : "Show its steps, to change a move", onclick: toggle,
      onkeydown: (e) => { if (e.target === head && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggle(); } } },
      h("span.brn-caret", ic(open ? "down" : "right")),
      h("div.brn-say",
        h("b.brn-name", p.says),
        h("span.brn-when", { "data-k": "brain-when" }, p.when,
          p.inner ? h("span.brn-inner", { title: `The game's own checks, in its words:\n${inner.join("\n")}` }, `${p.when === "If the game's own checks pass" ? "" : " and"} ${p.inner} more of the game's own`) : null)),
      // (`IsFirstPick` off: most likely only that the game does not open with it; it can still be picked later. tasks/ENEMY_AI_PATTERNS.md Q1)
      p.first ? null : h("span.brn-tag", { "data-k": "brain-follow", title: "Not used as the opening move.\nThe game does not start with this plan; it can most likely still be picked later.\n(Read from the game's files, not seen in the game.)" }, "not an opener"),
      p.never ? h("span.brn-tag", { "data-k": "brain-never", title: "Its weight is 0 and never grows, so the draw can never pick it.\nSomething else in the game may still call for it." }, "never picked by chance") : null,
      p.fallback ? h("span.brn-tag.quiet", { "data-k": "brain-fallback", title: "The last plan, with no checks and a tiny weight: what it does when no other plan passes." }, "fallback") : null,
      p.added ? h("span.brn-tag.add", { "data-k": "brain-added", title: "Added by the Reactive dial. Turn the dial to change or remove it." }, "added by a dial") : null,
      p.removed ? h("span.brn-out", "taken out") : often(l, p, share),
      p.added ? h("span.brn-x") : p.removed
        ? h("button.z-btn.sm", { type: "button", "data-k": "brain-back", disabled: ro(), title: "Put this plan back", onclick: stop(() => putBack(l.edit || l.key, p.i)) }, titled("Put back"))
        : h("button.z-btn.sm.quiet.brn-x", { type: "button", "data-k": "brain-remove", disabled: ro(), "aria-label": "Take this plan out", title: "Take this plan out: it never does it",
          onclick: stop(() => remove(l.edit || l.key, p.i)) }, ic("x")));
    if (!open) return h("article.brn-plan" + (p.removed ? ".off" : "") + (p.first ? "" : ".follow"), { "data-k": "brain-plan", "data-plan": String(p.i) }, head);
    // opened: every check as a chip, then its moves in order, each a button that changes it
    const flow = [h("span.brn-when-chips", h("span.brn-lab", "When"), ...(p.checks.length ? p.checks.map(chip) : [h("span.brn-chk.any", "any time")])),
      h("span.brn-then", { "aria-hidden": "true" }, ic("next"))];
    p.steps.forEach((s, j) => { if (j) flow.push(h("span.brn-link", { "aria-hidden": "true" })); flow.push(stepEl(l, p, j)); });
    return h("article.brn-plan.open" + (p.first ? "" : ".follow"), { "data-k": "brain-plan", "data-plan": String(p.i) }, head,
      h("div.brn-plan-flow", { "data-k": "brain-steps" }, ...flow),
      h("p.brn-hint.brn-steps-hint", "Click a move to change it.", p.steps.some((s) => s.if.length) ? h("span", " ", h("span.brn-dash", { "aria-hidden": "true" }), " A dashed move runs only if its own check passes.") : null));
  }
  // how often: the plan's weight as a bar and a number; a click opens a few weights to pick from (not seen in the game yet: card BR2)
  function often(l, p, share) {
    const b = h("button.brn-often" + (p.was_weight !== undefined ? ".chg" : ""), { type: "button", "data-k": "brain-often", disabled: ro() || !!p.added,
      title: `How often: weight ${p.weight}${p.boost ? `, plus ${p.boost} each time it is passed over` : ""}.\nOf the plans whose checks pass, one with twice the weight is picked twice as often.`
        + (p.was_weight !== undefined ? `\nChanged here. The game's own: ${p.was_weight}` : "") + "\nClick to change it",
      onclick: (e) => { e.stopPropagation(); if (menu && menu._for === b) { closeMenu(); return; } weightMenu(b, l, p); } },
      h("span.brn-w", likely(p, share)), h("span.brn-meter", h("i", { style: { width: Math.max(4, share) + "%" } })));
    return b;
  }
  function weightMenu(at, l, p) {
    closeMenu();
    const k = l.edit || l.key, game = p.was_weight !== undefined ? p.was_weight : p.weight;
    const set = (w) => { closeMenu(); setWeight(k, p.i, w); };
    const item = (w, words) => h("button.brn-menu-i" + (w === p.weight ? ".on" : ""), { type: "button", role: "menuitem", "data-weight": String(w), onclick: () => set(w) },
      h("span.brn-menu-w", "×" + w), words || (w === game ? "the game's own" : ""));
    const picks = [...new Set([0, 1, 2, 5, 10, 20, 50, 100, game])].sort((x, y) => x - y);
    menu = h("div.brn-menu.brn-weights", { "data-k": "brain-weights", role: "menu" },
      h("div.brn-menu-h", "How often it is picked"),
      h("div.brn-menu-row",
        h("button.z-btn.sm", { type: "button", "data-weight": "half", disabled: p.weight <= 0, onclick: () => set(Math.round(p.weight * 500) / 1000) }, "Half"),
        h("button.z-btn.sm", { type: "button", "data-weight": "double", disabled: p.weight <= 0, onclick: () => set(Math.round(p.weight * 2000) / 1000) }, "Double")),
      ...picks.map((w) => item(w, w === 0 ? "never, unless it grows" : "")),
      p.was_weight !== undefined ? h("button.brn-menu-i.back", { type: "button", role: "menuitem", "data-weight": "", onclick: () => set(null) }, ic("undo"), `Back to the game's ×${game}`) : null);
    menu._for = at;
    main.append(menu);
    const r = at.getBoundingClientRect(), b = main.getBoundingClientRect();
    menu.style.left = Math.max(6, Math.min(r.left - b.left + main.scrollLeft, main.clientWidth - menu.offsetWidth - 6)) + "px";
    menu.style.top = (r.bottom - b.top + main.scrollTop + 4) + "px";
  }
  // DIFFICULTY: three dials in plain words; each makes its edits underneath (oot/enemyai.py). None is seen in the game yet (cards BR2, BR3).
  //   Eagerness            how soon it attacks again: `pace`, the game's AttackInterval numbers times a factor. Right is sooner (a smaller factor).
  //   Spacing              how close it fights: Close takes the back step out before it comes in (`cut` BackStep)
  //   Reactive             a counter-attack plan added to its main list: `counter` 1 (sometimes) or 2 (often), within a distance that can be set
  // A dial an enemy can't have is shown greyed, with why.
  function dialsEl() {
    const d = data.dials || {}, cards = [];
    const card = (k, name, what, ...kids) => h("div.brn-dial", { "data-k": k }, h("b.brn-dial-n", name), h("span.brn-dial-w", what), ...kids);
    const seg = (k, now, opts, off, run) => h("div.brn-seg", { role: "radiogroup", "data-k": k }, ...opts.map(([v, words, tip]) =>
      h("button" + (v === now ? ".on" : ""), { type: "button", role: "radio", "aria-checked": String(v === now), "data-v": String(v), disabled: off || ro(), title: tip || "", onclick: () => { if (v !== now) run(v); } }, words)));
    if (data.pace) {
      const f = data.pace.factor, own = data.pace.own, pct = Math.round(f * 100), at = (v) => 225 - Number(v);      // (the slider runs the other way: right is a shorter wait)
      const nums = (x) => ["short", "medium", "long"].map((k) => `${k} ${Math.round(own[k][0] * x)} to ${Math.round(own[k][1] * x)}`).join(", ");
      const say = (x) => (x === 100 ? "Normal" : x < 100 ? `Attacks sooner: ${x}% of the normal wait` : `Waits longer: ${x}% of the normal wait`);
      const tip = (x) => `The game's own numbers for the wait between attacks, times ${x / 100}: ${nums(x / 100)} (most likely 60 to a second)`;
      const out = h("span.brn-dial-say" + (f !== 1 ? ".chg" : ""), { "data-k": "brain-pace-say" }, say(pct));
      const slider = h("input.brn-pace-in", { type: "range", min: "25", max: "200", step: "5", value: String(225 - pct), "data-k": "brain-pace-in", disabled: ro(), title: tip(pct),
        "aria-label": "Eagerness: how soon it attacks again",
        oninput: () => { out.textContent = say(at(slider.value)); slider.title = tip(at(slider.value)); },
        onchange: () => setPace(at(slider.value) / 100) });
      slider.addEventListener("keydown", (e) => e.stopPropagation());
      cards.push(card("brain-pace", "Eagerness", "How soon it attacks again.",
        h("div.brn-dial-row", h("span.brn-lab", "Patient"), slider, h("span.brn-lab", "Relentless")),
        h("div.brn-dial-row", out, h("button.z-btn.sm.quiet", { type: "button", "data-k": "brain-pace-reset", disabled: ro() || f === 1, title: "Back to the normal wait between attacks", onclick: () => setPace(1) }, "Normal"))));
    }
    const face = d.face || {}, ctr = d.counter || {};
    cards.push(card("brain-face", "Spacing", face.can ? "How close it fights, and whether it backs off before it attacks." : "This enemy has no step back before its attacks to take out.",
      seg("brain-face-seg", !!face.on, [[false, "Normal", "As the game has it: it backs off before it comes in"], [true, "Close", "It stays close: its back step before an attack is taken out of every plan"]], !face.can, (v) => setFace(v))));
    const lv = ctr.level || 0, own = ctr.default, at = ctr.within;
    const steps = [...new Set([1.5, 2, 2.5, 3, 4, 5, 6, 8, own, at].filter((x) => x))].sort((x, y) => x - y);
    const dist = h("select.brn-dist", { "data-k": "brain-counter-dist", "aria-label": "How close Link must be", disabled: !ctr.can || !lv || ro(), title: lv ? "How close Link must be for it to react" : "Pick Sometimes or Often first",
      onchange: () => setCounter(lv, Number(dist.value) === own ? null : Number(dist.value)) },
      ...steps.map((x) => h("option", { value: String(x) }, x === own ? `${x} m (its own)` : `${x} m`)));
    dist.value = String(at);
    dist.addEventListener("keydown", (e) => e.stopPropagation());
    cards.push(card("brain-counter", "Reactive", ctr.can ? "Attacks back when Link swings close by. It only decides between moves, so it is not an instant read."
      : "This enemy's main fight is not a list of plans with a basic attack, so a counter-attack can't be added.",
      seg("brain-counter-seg", lv, [[0, "Never", "As the game has it"], [1, "Sometimes", "A counter-attack plan is added, picked now and then"], [2, "Often", "A counter-attack plan is added, picked most times it applies"]], !ctr.can, (v) => setCounter(v)),
      ctr.can ? h("div.brn-dial-row", h("span.brn-lab", "Within"), dist) : null));
    return h("section.brn-sec.brn-dials", { "data-k": "brain-dials" },
      h("div.brn-sec-h", h("h2.brn-h", "Difficulty"), h("span.brn-hint", "Built from the game's files; not seen in the game yet.")),
      h("div.brn-dial-grid", ...cards));
  }
  const live = (l) => l.plans.filter((p) => !p.removed);
  function stateEl() {
    const st = data.states.find((s) => s.id === picked) || data.states[0];
    if (!st) return [];
    const lists = st.lists.map((k) => data.lists.find((l) => l.key === k)).filter(Boolean);
    if (!lists.length) return [h("section.brn-sec", h("h2.brn-h", st.label), h("p.brn-note", { "data-k": "brain-note" }, st.note))];
    const cur = lists.find((l) => l.key === listOf.get(st.id)) || lists[0];
    const total = Math.max(1, ...live(cur).map((p) => p.weight)), out = cur.plans.length - live(cur).length;
    // a box of the chart: a list of plans, by its name and what it mostly does there; a click shows its plans underneath
    const box = (l, name, words, cls = "", k = "brain-tab") => h("button.brn-box" + cls + (l === cur ? ".on" : ""), { type: "button", role: "tab", "data-k": k, "data-list": l.key,
      "aria-selected": String(l === cur), title: `${name}: ${live(l).length} plan${live(l).length === 1 ? "" : "s"}. Click to see them.`, onclick: () => pick(st.id, l.key) },
      h("b.brn-box-n", name, k === "brain-tab" ? h("span.brn-tab-n", String(live(l).length)) : null), h("span.brn-box-w", words));
    const still = (k, name, words) => h("div.brn-box.still", { "data-k": k }, h("b.brn-box-n", name), h("span.brn-box-w", words));
    const arrow = () => h("span.brn-box-go", { "aria-hidden": "true" }, ic("next"));
    const main_ = lists.find((l) => l.main && !l.form && l.attacks !== "No attack");
    const f = paceOf(data), wait = !data.pace ? "A moment" : f === 1 ? "A moment, then again" : f < 1 ? "A shorter moment (Eagerness)" : "A longer moment (Eagerness)";
    // the round: comes in, attacks, waits (a main list of plans with attacks); or the game's built-in routine, said in one box
    const round = main_ ? h("div.brn-chart-row", { "data-k": "brain-round-row" },
      box(main_, "Comes in", main_.lead, ".lead", "brain-lead"), arrow(), box(main_, "Attacks", main_.attacks, ".at"), arrow(), still("brain-wait-box", "Waits", wait),
      h("span.brn-box-loop", { "aria-hidden": "true" }, "↺"))
      : st.routine ? h("div.brn-chart-row", { "data-k": "brain-round-row" }, still("brain-routine", "Built in", st.routine)) : null;
    const rest = lists.filter((l) => l !== main_);
    const forms = [...new Set(rest.map((l) => l.form || ""))];
    return [h("section.brn-sec",
      h("div.brn-sec-h", h("h2.brn-h", st.label), h("span.brn-hint", { "data-k": "brain-how" }, "Click a box to see what it does there, and change it.")),
      h("div.brn-chart", { "data-k": "brain-chart", role: "tablist" },
        round,
        // (a row of boxes a form: a boss's state swaps to other lists when it changes form, "Second half", "Berserk")
        ...forms.map((form) => h("div.brn-chart-group", { "data-k": "brain-tabs", "data-form": form },
          h("span.brn-lab", { title: form ? `When it is in this form, ${st.label} uses these instead` : "" }, form || (round ? "Interruptions" : "Its plans")),
          h("div.brn-chart-row.wrap", ...rest.filter((l) => (l.form || "") === form).map((l) => box(l, l.label, l.gist)))))),
      h("div.brn-sec-h.brn-cur", h("h3.brn-h3", { "data-k": "brain-cur" }, main_ && cur === main_ ? "Comes in and attacks" : cur.label),
        h("span.brn-hint", "Each time, it picks one of the plans that apply. Click a plan to see its steps; click its bar to change how often.")),
      cur.borrowed ? h("p.brn-note.brn-lent", { "data-k": "brain-borrowed" }, `This list has no plans of its own: it uses those of "${nameOfList(data, data.lists.find((l) => l.key === cur.borrowed) || { label: cur.borrowed })}". A change here changes both.`) : null,
      h("div.brn-list", { "data-k": "brain-list", "data-list": cur.key, "data-count": `${live(cur).length} plan${live(cur).length === 1 ? "" : "s"}${out ? `, ${out} taken out` : ""}` },
        ...cur.plans.map((p) => planEl(cur, p, total))))];
  }
  const centred = (k, icon, title, text) => h("div.brn-empty", { "data-k": k }, ic(icon, "big"), h("strong", title), text ? h("p", text) : null);
  function paintMain() {
    closeMenu();
    const a = obj(hash);
    if (!a || !isEnemy(a)) { main.replaceChildren(centred("brain-empty", "brain", "Pick an enemy", "Choose one on the left to see how it fights: its states, and the plans it picks between.")); return; }
    if (error) { main.replaceChildren(centred("brain-error", "x", "Could not read its fight", error)); return; }
    if (!data) { main.replaceChildren(centred("brain-wait", "wait", "Reading its fight…", "")); return; }
    if (!data.ok) { main.replaceChildren(centred("brain-why", "brain", "No brain to open yet", data.why)); return; }
    const top = main.scrollTop;
    main.replaceChildren(h("div.brn-page" + (busy ? ".busy" : ""), { "data-k": "brain-body" },
      h("section.brn-sec.brn-states",
        h("div.brn-sec-h", h("h2.brn-h", "States"), h("span.brn-hint", { "data-k": "brain-round" }, data.round === "own" ? "What it is doing, and what moves it on."
          : "What it can be doing. How the game moves this enemy between them is not read yet.")),
        statesEl()),
      dialsEl(),
      ...stateEl(),
      h("p.brn-foot", { "data-k": "brain-seen" }, ic("check"), "Seen working in the game: a plan taken out, a move changed. Not seen yet: the three dials, and how often.")));
    main.scrollTop = top;
  }
  function paint() {
    paintRail();
    if (!stage || !isOpen()) return;
    paintBar(); paintSide(); paintMain();
  }
  function paintRail() {
    if (!railBtn) return;
    railBtn.classList.toggle("on", isOpen());
    railBtn.setAttribute("aria-expanded", String(isOpen()));
  }

  // ---- the page (over the 3D view), the tab and the card's button ----
  function make() {
    if (stage && stage.isConnected) return win;
    bar = h("div.lg-bar.brn-bar");
    side = h("aside.brn-side", { "aria-label": "The area's enemies" });
    main = h("div.brn-main");
    stage = h("section.brn", { hidden: true, "aria-label": "Brain", "data-k": "brain", tabindex: "-1" }, bar, h("div.brn-body", side, main));
    viewEl().append(stage);
    main.addEventListener("pointerdown", (e) => { if (menu && !menu.contains(e.target) && !(e.target.closest && e.target.closest(".brn-mv, .brn-often"))) closeMenu(); });
    stage.addEventListener("keydown", (e) => { if (e.key !== "Escape") return; e.stopPropagation(); if (menu) closeMenu(); else close(); });
    win = { el: stage, body: stage, get isOpen() { return isOpen(); }, open: () => open(), close: () => close(), front() {}, dispose() { stage.remove(); } };
    return win;
  }
  // one page over the view at a time, and nothing docked on the left beside it (as NPC Dialogue does)
  const leftPanels = () => windows.list().map((id) => windows.get(id)).filter((w) => w && w.panel && w.isOpen && w.el.closest && w.el.closest("#dockleft"));
  function one() { const s = editor.selection ? editor.selection() : []; return s.length === 1 && isEnemy(obj(s[0])) ? s[0] : null; }
  function open(x) {
    make();
    const to = x || one() || (obj(hash) ? hash : null);
    if (to !== hash) { hash = to; data = null; picked = null; listOf.clear(); }
    if (!isOpen()) {
      for (const w of leftPanels()) w.close();
      if (changes.graph && changes.graph.isOpen && !changes.graph.popped) changes.graph.close();
      if (changes.wordsPanel && changes.wordsPanel.isOpen) changes.wordsPanel.close();
      stage.hidden = false;
      document.body.classList.add("brn-open");
      stage.focus({ preventScroll: true });
    }
    load();
    return api_;
  }
  function close() {
    if (stage && isOpen()) { closeMenu(); stage.hidden = true; document.body.classList.remove("brn-open"); }
    paintRail();
    return api_;
  }
  const toggle = () => (isOpen() ? close() : open());
  // (another page over the view, or a panel docked on the left, opened while this shows: this one closes)
  const pages = new MutationObserver(() => { if (isOpen() && (document.body.classList.contains("lg-open") || document.body.classList.contains("dgs-open"))) close(); });
  pages.observe(document.body, { attributes: true, attributeFilter: ["class"] });
  offs.push(() => pages.disconnect());
  const onDock = (e) => { if (isOpen() && e.detail && e.detail.side === "left" && leftPanels().length) close(); };
  addEventListener("dock:changed", onDock);
  offs.push(() => removeEventListener("dock:changed", onDock));
  // its keys are its own while it shows: the 3D view's actions are muted (Delete never deletes a piece), but for Undo and Redo
  if (changes.input && changes.input.mute) offs.push(changes.input.mute((action) => isOpen() && action !== "undo" && action !== "redo"));
  (function rail() {
    const r = document.getElementById("railleft");
    if (!r) return;
    railBtn = h("button.railbtn", { type: "button", id: "brainbtn", "aria-label": "Brain", "data-k": "brain-rail" });
    railBtn.innerHTML = svg("brain");
    railBtn.dataset.tip = "Brain: how an enemy fights, as blocks you can change";
    railBtn.onclick = () => toggle();
    r.append(railBtn);
    offs.push(() => railBtn.remove());
  })();
  // Edit Brain: under Add to Logic on an enemy's card, in the Brain's green
  function cardButton(host, a, ctx) {
    if (!a || !isEnemy(a)) return;
    const row = h("div.oe-props-btns.oe-top-row.oe-top-brain", { "data-k": "top-brain" },
      h("button.z-btn.oe-brainbtn", { type: "button", "data-k": "edit-brain", title: "Edit Brain: see how it fights as blocks, and change its plans", onclick: () => open(a.hash) },
        ic("brain"), h("span.z-btn-t", titled("Edit Brain"))));
    const logic = ctx && ctx.top && ctx.top.find, tools = ctx && ctx.top && ctx.top.view;
    if (logic && logic.parentNode) logic.after(row); else if (tools && tools.parentNode) tools.before(row); else host.append(row);
  }
  if (properties && properties.addGeneral) offs.push(properties.addGeneral(cardButton));
  // it follows the one enemy picked while it is open; a change to that piece (Undo, its options) is read again
  offs.push(editor.on("selection:changed", () => { const x = one(); if (isOpen() && x && x !== hash) open(x); }) || (() => {}));
  if (changes.on) offs.push(changes.on("changes:updated", () => {
    if (!isOpen() || mine) return;
    clearTimeout(again);
    again = setTimeout(() => { if (!isOpen()) return; if (hash) load(); else paint(); }, 60);
  }) || (() => {}));
  offs.push(editor.on("layout:loaded", () => { hash = null; data = null; if (isOpen()) paint(); }) || (() => {}));

  const api_ = {
    open, close, toggle, pick, get isOpen() { return isOpen(); }, get win() { return win; }, get shown() { return hash; }, get ready() { return ready; },
    state: () => data, remove, putBack, setMove, setWeight, setPace, setFace, setCounter, copyToOthers, others, reset,
    dispose() { clearTimeout(again); for (const o of offs.splice(0)) { try { o && o(); } catch (e) { /* */ } } document.body.classList.remove("brn-open"); if (stage) stage.remove(); },
  };
  return api_;
}

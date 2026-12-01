// NPC DIALOGUE (a design decision, 2026-11-16): a tidy visual editor for flowing conversations, with several answers, branching trees,
// an animation per box and the quick formatting box, its boxes joined by arrows, zoomed out like the Logic graph; the game's own people too.
// Plan and decisions:
// tasks/DIALOGUE.md.
//
// A conversation as nodes joined by arrows, on a canvas that pans and zooms like the Logic graph (graph.js): the wheel zooms, a drag on the empty canvas
// pans, F fits. Laid out by itself (top to bottom; the answers of a question side by side, their branches under them, joining back after), then any node
// can be dragged; where it was dragged to is kept (localStorage zm.dialogue.<key>), and Tidy puts every node back.
//
// Two kinds of talk:
//   your own person   (a character of the level, oot/npc.py): its `talk` steps and its `talks` for later in the story, one column each. Everything can be
//                     changed: a + on an arrow puts a box, a question, a flag... there; the panel under the canvas changes the picked node. Each change is
//                     one undo step (o.write).
//   a game person     (GET /api/words?file=, oot/words.py): the game's own tree, as the game runs it. Its words, animations and moods can be changed (the
//                     level's `words` list, o.word); boxes and answers can not, while the padlock is shut (decision 1 of DIALOGUE.md).
//
// The step kinds of your own person's talk (the builder's, oot/npc.py): {say, anim?} a box; {say, choice: [{label, then}], anim?} a question with 2 to 4
// answers; {setFlag, value} set a flag; {ifFlag, then, else} a fork on a flag; {give} give Link an item; {play, wait?} an animation on its own; {end: true}
// the talk ends there; {goto: name} it goes on to a PART and ends there. Parts (the character's `parts`: [{name, talk}]) are trees of their own, a column each,
// reached only by a Goes on to: the game's own people have them (a design decision, 2026-11-16). A speech is a number (0 the talk, k the k-th
// for later); a part is "p<k>".
//
//   buildGraph(source, {all}) → {nodes: Map, edges, cols}      (pure: the tests read it)
//   layoutGraph(graph, sizeOf) → Map id → [x, y]
//   pathKey(path), listAt(character, speech, listPath)
//   dialogue(o) → {el, refresh(), select(id), fit(), tidy(), get selected, get culled, dispose()}
// Drawing stays light on a big talk: nodes and arrows out of view are not drawn (cull), and zoomed out the nodes lose shadows and chips (mid), then become
// plain coloured boxes (far). o.raw() shows the game's own names on the nodes.
import * as keymap from "../keymap.js";
import { h } from "./dom.js";
import { pagesOf, editor as speechEditor } from "./speech.js";

export const SIZE = { say: 260, ask: 260, answer: 180, case: 150, flag: 230, if: 230, give: 230, play: 230, goto: 230, note: 230, start: 230, end: 120, stop: 170, pick: 280 };
const H0 = { say: 92, ask: 92, answer: 34, case: 30, flag: 54, if: 54, give: 54, play: 54, goto: 54, note: 40, start: 46, end: 30, stop: 32, pick: 50 };
// a part's name (oot/npc.py PART_NAME): letters, digits and spaces, starting with a letter; two parts may not differ only by case or spaces
export const PART_NAME = /^[A-Za-z][A-Za-z0-9 ]{0,30}$/;
export const PARTS_MAX = 12;
const partKey = (n) => String(n || "").replace(/ /g, "").toLowerCase();
const FPAD = 16, FHEAD = 30;      // the room round the nodes Fit leaves; the gap under the top of a column
const FAR_Z = 0.42;               // below this zoom every node is a plain box (edit.css .dg-canvas.far)
const MID_Z = 0.7;                // below this zoom the nodes lose their shadows and small chips (edit.css .dg-canvas.mid)
const CULL_PX = 240;              // a node or an arrow further than this (screen pixels) outside the canvas is not drawn
const GAPY = 30, GAPX = 26, COLGAP = 90 + 2 * FPAD, MIN_Z = 0.05, MAX_Z = 2, GRID = 22, DRAG_PX = 4;
export const ANSWERS_MIN = 2, ANSWERS_MAX = 4;

// small pictures (16 x 16, stroked: the words panel's own hand)
const circle = (cx, cy, r) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;
const ICONS = {
  say: "M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z",
  ask: "M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2zM6.7 6.3a1.4 1.4 0 1 1 2 1.2c-.4.3-.7.5-.7 1",
  answer: "M4 3v4.5a2 2 0 0 0 2 2h6.5M10 7l2.5 2.5L10 12",
  flag: "M4 14V2.5M4 3h8l-1.8 2.7L12 8.5H4",
  if: "M8 2.5v4M8 6.5 4 10v3.5M8 6.5l4 3.5v3.5",
  on: `${circle(8, 8, 5.6)}M5.4 8.2l1.8 1.8 3.4-3.7`,
  off: `${circle(8, 8, 5.6)}M6 6l4 4M10 6l-4 4`,
  give: "M3 7h10v6.5H3zM2.5 4.5h11V7h-11zM8 4.5v9M8 4.5C6.5 2 4.5 2.5 5 4.5M8 4.5c1.5-2.5 3.5-2 3 0",
  play: "M5 3.5v9l7-4.5z",
  goto: "M3 8h9M9 4.5 12.5 8 9 11.5",
  note: "M3 4h10M3 8h10M3 12h6",
  start: `${circle(8, 5.3, 2.5)}M3.2 13.5c.5-2.8 2.4-4.2 4.8-4.2s4.3 1.4 4.8 4.2`,
  later: `${circle(8, 8, 5.6)}M8 5v3.3l2.2 1.4`,
  end: "M4 4h8v8H4z",
  stop: `${circle(8, 8, 5.6)}M6 6h4v4H6z`,
  min: "M4 8h8",
  sub: "M2.5 3.5h11v9h-11zM2.5 6.2h11",
  up: "M8 12.5v-9M4.5 7 8 3.5 11.5 7",
  down: "M8 3.5v9M4.5 9 8 12.5 11.5 9",
  left: "M12.5 8h-9M7 4.5 3.5 8 7 11.5",
  right: "M3.5 8h9M9 4.5 12.5 8 9 11.5",
  x: "M4.5 4.5l7 7M11.5 4.5l-7 7",
  plus: "M8 3.5v9M3.5 8h9",
  fit: "M3 6V3h3M10 3h3v3M13 10v3h-3M6 13H3v-3",
  tidy: "M3 3.5h4v4H3zM9 8.5h4v4H9zM5 7.5v3h4",
  lock: "M4.5 7.5h7v6h-7zM6 7.5V5.5a2 2 0 0 1 4 0v2",
  unlock: "M4.5 7.5h7v6h-7zM6 7.5V5.5a2 2 0 0 1 3.9-.6",
  warn: "M8 2.5 14 13H2zM8 6.5v3M8 11.2v.3",
};
export const icon = (name, cls = "") => { const s = h("span.dg-ico" + (cls ? "." + cls : ""), { "aria-hidden": "true" }); s.innerHTML = `<svg viewBox="0 0 16 16"><path d="${ICONS[name] || ""}"/></svg>`; return s; };
const animWords = (cmd) => String(cmd || "").replace(/^Act_/, "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
const itemWords = (n) => String(n || "").replace(/^(Item|Obj|Weapon|Armor_Adult|Armor_Child|Armor)_/, "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
const plain = (t) => String(t || "").replace(/\{[^}]*\}/g, " ").replace(/\s+/g, " ").trim();
const tidyName = (q) => String(q || "").split(".").pop().replace(/^Event(?:[A-Za-z]*?Query|Trigger)?/, "").replace(/([a-z])([A-Z])/g, "$1 $2");
const clone = (x) => JSON.parse(JSON.stringify(x));
// what a case of the game's flag check means: true (the flag is set), false (it is not) or null. The game's EventQueryIsGameDataBool answers 0 when the flag
// is set and 1 when it is not (read off its flows: tasks/DIALOGUE.md; oot/words.py flag_set is the same rule)
export function flagSet(query, value) {
  return value === 0 || value === true ? true : value === 1 || value === false ? false : null;
}
// WHAT AN ANSWER OF A GAME'S CHECK MEANS, IN WORDS (a design decision, 2026-11-16: no bare "answer 1"; a check shows what it checks). The game's yes/no checks answer 0 for YES and 1 for NO, read off its talk files: EventQueryHasRuppe 0 leads to "are you sure you want to send
// 20 rupees?" and 1 to "Not enough rupees, eh?"; EventQueryIsExistInPouch 0 to "You already have an item checked out"; EventQueryHaveTalked 0 to the words
// for someone met before; EventQueryPlayerIsEquipMask 0 to "This is no time for silly games"; EventQueryIsGameDataBool 0 is the flag set (oot/words.py).
// A check is a yes/no one when its name asks (Is, Has, Have, Can, Exist, Check) and it only ever answers 0 or 1 here; any other answer is shown as it is.
const YESNO = /(^|[a-z])(Is|Has|Have|Can|Exist|Check)[A-Z]/;
export function caseWords(query, value, values = [0, 1]) {
  const name = String(query || "").split(".").pop().replace(/^Event[A-Za-z]*?Query/, "");
  if (/^IsGameDataBool/.test(name)) return value === 0 ? "Is set" : value === 1 ? "Is not set" : `Gives ${value}`;
  if (/RandomChoice/.test(name) && typeof value === "number") return `Chance ${value + 1}`;
  if (YESNO.test(name) && values.every((v) => v === 0 || v === 1)) return value === 0 ? "Yes" : "No";
  return `Gives ${value}`;
}
// a check's own settings, as the game names them (the flag's name and the "whole flag" index are shown elsewhere)
export const checkParams = (params) => Object.entries(params || {}).filter(([k, v]) => k !== "GameDataName" && !(k === "Index" && v === -1));

// ---- a step's place in the character ----
// a path into a speech's talk: [2] the third step; [2, "choice", 1, "then", 0] the first step after its second answer; [2, "then", 0] / [2, "else", 0] the
// first step of a flag fork's two sides. As a short key: "2", "2/c1/0", "2/t/0", "2/e/0"
export function pathKey(path) {
  const out = [];
  for (let k = 0; k < path.length; k++) {
    const s = path[k];
    if (s === "choice") { out.push("c" + path[k + 1]); k += 2; }
    else if (s === "then") out.push("t");
    else if (s === "else") out.push("e");
    else out.push(String(s));
  }
  return out.join("/");
}
const talkOf = (c, s) => {
  if (c.edits) { const e = c.edits[s]; if (!Array.isArray(e.steps)) e.steps = []; return e.steps; }      // (a game person: the level's steps in their talk, one list per arrow)
  if (s === 0) { if (!Array.isArray(c.talk)) c.talk = []; return c.talk; }
  if (typeof s === "string" && s[0] === "p") { const pt = (c.parts || [])[+s.slice(1)]; if (!Array.isArray(pt.talk)) pt.talk = []; return pt.talk; }
  const t = c.talks[s - 1];
  if (!Array.isArray(t.talk)) t.talk = [];
  return t.talk;
};
// the list a path names (made where it is missing: an answer with nothing after it yet)
export function listAt(c, s, lp) {
  let x = talkOf(c, s);
  for (const seg of lp) {
    if (typeof seg === "number") x = x[seg];
    else { if (x[seg] === undefined || x[seg] === null) x[seg] = []; x = x[seg]; }
    if (x === undefined || x === null) return null;
  }
  return x;
}
const peek = (c, s, lp) => { try { return listAt(clone(c), s, lp); } catch (e) { return null; } };
const isSay = (st) => st && typeof st.say === "string";
// WHICH TALK IS SAID (oot/npc.py talk_order; a design decision, 2026-11-16): each talk has checks that must ALL hold and a priority; the game asks them in turn, highest priority first (the same
// priority: the later one first), and the first whose checks all hold is said; else the usual talk. An older talk has one `when` in place of `all`
export const condsOf = (t) => (t && Array.isArray(t.all) ? t.all.filter((c) => c && typeof c === "object") : t && t.when && t.when.flag ? [t.when] : []);
export const prioOf = (t, i) => (t && typeof t.priority === "number" ? t.priority : i + 1);
export const talkOrder = (talks) => (talks || []).map((t, i) => i).sort((a, b) => prioOf(talks[b], b) - prioOf(talks[a], a) || b - a);
// an End with "Only once" (once: true) in a list of steps, nested ones too
export function onceIn(list) {
  for (const st of Array.isArray(list) ? list : []) {
    if (!st || typeof st !== "object") continue;
    if ("end" in st && st.once === true) return true;
    if ((st.choice || []).some((a) => a && onceIn(a.then)) || onceIn(st.then) || onceIn(st.else)) return true;
  }
  return false;
}
const ordinal = (k) => `${k}${k % 10 === 1 && k % 100 !== 11 ? "st" : k % 10 === 2 && k % 100 !== 12 ? "nd" : k % 10 === 3 && k % 100 !== 13 ? "rd" : "th"}`;
const hasSay = (talk) => (talk || []).some(isSay);

// ---- the graph ----
// a node: {id, kind, ...what it shows}; an edge: {from, to, kind: "next" | "answer" | "jump", ins: where a + on it puts a step ({sp, list, i}) or null}
// cols: one column per speech (or part of a game talk): {start, block, end}; a block is the layout's tree: [{node, lanes: [{head, block}]}]
export function buildGraph(src, { all = false } = {}) {
  const nodes = new Map(), edges = [], cols = [];
  const add = (n) => { nodes.set(n.id, n); return n.id; };
  const link = (outs, to) => { for (const x of outs) edges.push({ from: x.from, to, kind: x.kind || "next", ins: x.ins || null }); };

  const partJumps = [];      // (a Goes on to of yours: drawn to its part's start)
  // (`dead`: the step comes after an End or a Goes on to, or after a Check or a Question whose every way ends: it is never said)
  const mineWalk = (list, s, lp, incoming, dead0 = false) => {
      const block = [];
      let outs = incoming;
      (Array.isArray(list) ? list : []).forEach((st, i) => {
        if (!st || typeof st !== "object") return;
        const path = lp.concat(i), id = `${s}|${pathKey(path)}`, ref = { sp: s, list: lp, i };
        const dead = dead0 || !outs.length || outs.every((o) => o.dead);      // (a way out of a step never said is never taken either)
        const mk = (n) => add(dead ? { ...n, dead: true } : n);
        if ("end" in st || "goto" in st) {
          if ("end" in st) mk({ id, kind: "stop", ref, once: st.once === true });
          else { mk({ id, kind: "goto", ref, entry: st.goto || "", part: true }); partJumps.push({ from: id, name: st.goto }); }
          link(outs, id);
          block.push({ node: id });
          outs = [];
        } else if (isSay(st) && Array.isArray(st.choice)) {
          mk({ id, kind: "ask", ref, text: st.say, anim: st.anim || null, answers: st.choice.length });
          link(outs, id);
          const lanes = [];
          outs = [];
          st.choice.forEach((o, j) => {
            const aid = `${id}/a${j}`, bl = path.concat("choice", j, "then");
            mk({ id: aid, kind: "answer", ref, j, text: (o && o.label) || "" });
            edges.push({ from: id, to: aid, kind: "answer", ins: null });
            const sub = mineWalk(o && o.then, s, bl, [{ from: aid, ins: { sp: s, list: bl, i: 0 }, dead }], dead);
            lanes.push({ head: aid, block: sub.block });
            outs.push(...sub.outs);
          });
          block.push({ node: id, lanes });
        } else if ("ifFlag" in st) {
          mk({ id, kind: "if", ref, flag: st.ifFlag || "" });
          link(outs, id);
          const lanes = [];
          outs = [];
          for (const [side, yes] of [["then", true], ["else", false]]) {
            const cid = `${id}/${yes ? "y" : "n"}`, bl = path.concat(side);
            mk({ id: cid, kind: "case", ref, yes, text: yes ? "Is set" : "Is not set" });
            edges.push({ from: id, to: cid, kind: "answer", ins: null });
            const sub = mineWalk(st[side], s, bl, [{ from: cid, ins: { sp: s, list: bl, i: 0 }, dead }], dead);
            lanes.push({ head: cid, block: sub.block });
            outs.push(...sub.outs);
          }
          block.push({ node: id, lanes });
        } else {
          if (isSay(st)) mk({ id, kind: "say", ref, text: st.say, anim: st.anim || null });
          else if ("setFlag" in st) mk({ id, kind: "flag", ref, flag: st.setFlag || "", value: st.value !== false });
          else if ("give" in st) mk({ id, kind: "give", ref, item: st.give || "", once: st.once === true });
          else if ("play" in st) mk({ id, kind: "play", ref, anim: st.play || "", wait: !!st.wait });
          else mk({ id, kind: "note", ref, text: "Unknown step" });
          link(outs, id);
          block.push({ node: id });
          outs = [{ from: id, ins: { sp: s, list: lp, i: i + 1 }, dead }];
        }
      });
      return { block, outs };
  };
  if (src.kind === "mine") {
    // (a column's End is drawn only when some way runs out to it: a talk whose every way ends or goes on to a part has none)
    const column = (s, talk, startNode) => {
      const start = add(startNode);
      const r = mineWalk(talk, s, [], [{ from: start, ins: { sp: s, list: [], i: 0 } }]);
      const live = r.outs.filter((x) => !x.dead);
      const end = live.length ? add({ id: `${s}|end`, kind: "end", sp: s, ins: { sp: s, list: [], i: (talk || []).length } }) : null;
      if (end) link(live, end);
      cols.push({ start, block: r.block, end });
      return start;
    };
    const talks = src.speeches.slice(1), order = talkOrder(talks);
    src.speeches.forEach((sp, s) => column(s, sp.talk, { id: `${s}|start`, kind: "start", sp: s, when: sp.when || null, later: s > 0, last: s === src.speeches.length - 1,
      name: sp.name || "", conds: s > 0 ? condsOf(sp) : [], prio: s > 0 ? prioOf(sp, s - 1) : null, order: s > 0 ? order.indexOf(s - 1) : talks.length, of: talks.length + 1, once: onceIn(sp.talk) }));
    const starts = new Map();
    (src.parts || []).forEach((pt, k) => { starts.set(partKey(pt.name), column(`p${k}`, pt.talk, { id: `p${k}|start`, kind: "start", sp: `p${k}`, part: String(pt.name || ""), once: onceIn(pt.talk) })); });
    for (const j of partJumps) { const to = starts.get(partKey(j.name)); if (to) edges.push({ from: j.from, to, kind: "jump", ins: null }); else nodes.get(j.from).missing = true; }
    return { nodes, edges, cols };
  }

  // a game person: the steps of GET /api/words?file= (oot/words.py, oot/npc.py _conversation)
  const file = src.file, stem = String(file || "").split("/").pop().replace(/\.msbt$/, "");
  const says = (steps) => (steps || []).some((s) => "say" in s || "setFlag" in s || "call" in s || (s.choice || s.cases || []).some((o) => says(o.then)) || (s.together || []).some(says));
  const entries = new Map();      // entry name -> its start node (a "goes on to" is drawn to it)
  const jumps = [];
  // THE LEVEL'S STEPS IN THEIR TALK (oot/gametalk.py): each arrow of the game's is named by the step it leaves ({after: event, case?} or {entry}); an arrow the
  // level has steps on runs through them (drawn as your own person's are, speech k = the k-th list); an arrow with none has a + that starts a list there
  const edits = src.edits || [];
  const gk = (a) => (!a ? null : a.entry !== undefined && a.entry !== null ? `e:${a.entry}` : `a:${a.after}` + (a.case !== undefined && a.case !== null ? `#${a.case}` : ""));
  const editAt = new Map(edits.map((x, k) => [gk(x.at), k]));
  const placed = new Set();
  const splice = (outs, block) => {
    const res = [], groups = new Map();
    for (const x of outs) {
      const k = gk(x.g);
      if (k && editAt.has(k) && !placed.has(k)) { if (!groups.has(k)) groups.set(k, []); groups.get(k).push(x); } else res.push(x.g && !x.ins ? { from: x.from, ins: { g: x.g } } : x);
    }
    for (const [k, os] of groups) {
      placed.add(k);
      const ei = editAt.get(k), sub = mineWalk(edits[ei].steps, ei, [], os.map((x) => ({ from: x.from, ins: { sp: ei, list: [], i: 0 } })));
      block.push(...sub.block);
      res.push(...sub.outs);
    }
    return res;
  };
  const after = (st) => (st && st.ev ? { after: st.ev } : null);
  // WHAT COMES NEXT, ALWAYS (a design decision, 2026-11-16). The game's talk is not a tree: two questions can lead into the same steps. The server gives a step once and then
  // {goto: its name}; an arrow is drawn from there to the step drawn already. A step is known by its own name (`ev`, unique in the file); one that is not
  // drawn (a camera move) stands for the next one drawn after it. Two parts that run into the same steps: the second gets an arrow into the first's.
  const evNode = new Map(), gotos = [];
  const again = (outs, to) => { for (const x of outs) edges.push({ from: x.from, to, kind: x.kind || "next", ins: x.ins || null, again: true }); };
  const walk = (list, e, prefix, incoming) => {
    const block = [];
    let outs = splice(incoming, block);
    let carry = [], cut = false;
    const claim = (id, ev) => { for (const x of carry) if (!evNode.has(x)) evNode.set(x, id); carry = []; if (ev && !evNode.has(ev)) evNode.set(ev, id); };
    const one = (id, n, g = null, ev = null) => { add({ id, ...n }); claim(id, ev); link(outs, id); block.push({ node: id }); outs = splice([{ from: id, g }], block); };
    // (a step not drawn: an arrow past it is named after it, so a + there puts steps just before what is drawn next)
    const past = (st) => { if (st.ev) carry.push(st.ev); const a = after(st); if (a) outs = splice(outs.map((x) => ({ from: x.from, g: a })), block); };
    (list || []).forEach((st, i) => {
      if (cut) return;
      const id = `g${e}|${prefix}${i}`;
      if (st.ev && evNode.has(st.ev)) { again(outs, evNode.get(st.ev)); outs = []; cut = true; return; }      // (drawn already, in another part)
      if ("say" in st) {
        const f = st.file || file, lab = st.at;
        const known = st.say !== null && st.say !== undefined && !!lab;
        if (!st.choice) { one(id, known ? { kind: "say", game: true, file: f, label: lab, text: st.say, speaker: st.speaker || null } : { kind: "note", text: "Line from another file" }, after(st), st.ev); return; }
        add(known ? { id, kind: "ask", game: true, file: f, label: lab, text: st.say, answers: st.choice.length } : { id, kind: "note", text: "Question from another file" });
        claim(id, st.ev);
        if (st.sw && !evNode.has(st.sw)) evNode.set(st.sw, id);
        link(outs, id);
        const lanes = [];
        outs = [];
        st.choice.forEach((o, j) => {
          const aid = `${id}/a${j}`;
          const own = o.at && o.file && typeof o.label === "string";
          add({ id: aid, kind: "answer", game: true, j, file: own ? o.file : null, label: own ? o.at : null, text: o.label || "(an answer from another file)" });
          edges.push({ from: id, to: aid, kind: "answer", ins: null });
          const sub = walk(o.then, e, `${prefix}${i}/c${j}/`, [{ from: aid, g: st.sw && o.value !== undefined ? { after: st.sw, case: o.value } : null }]);
          lanes.push({ head: aid, block: sub.block });
          outs.push(...sub.outs);
          carry.push(...sub.carry);
        });
        block.push({ node: id, lanes });
      } else if ("setFlag" in st) {
        one(id, { kind: "flag", game: true, flag: st.setFlag, value: st.value !== false }, after(st), st.ev);
      } else if ("if" in st) {
        const flag = st.params && st.params.GameDataName;
        const cases = (st.cases || []).filter((c) => all || says(c.then));
        if (!cases.length) { if (st.ev) carry.push(st.ev); return; }
        add({ id, kind: "if", game: true, flag: flag || null, query: st.if, params: st.params || null });
        claim(id, st.ev);
        link(outs, id);
        const lanes = [];
        outs = [];
        const values = (st.cases || []).map((c) => c.value);
        cases.forEach((c, k) => {
          const text = caseWords(st.if, c.value, values);
          const cid = `${id}/k${k}`;
          add({ id: cid, kind: "case", game: true, yes: /^(Is set|Yes)$/.test(text) ? true : /^(Is not set|No)$/.test(text) ? false : null, text, value: c.value });
          edges.push({ from: id, to: cid, kind: "answer", ins: null });
          const sub = walk(c.then, e, `${prefix}${i}/k${k}/`, [{ from: cid, g: st.ev ? { after: st.ev, case: c.value } : null }]);
          lanes.push({ head: cid, block: sub.block });
          outs.push(...sub.outs);
          carry.push(...sub.carry);
        });
        block.push({ node: id, lanes });
      } else if ("call" in st) {
        const m = /^(.*)<(.*)>$/.exec(st.call) || [null, "", st.call];
        const same = m[1] === stem;
        if (!same && !all) { if (!st.switch) past(st); else if (st.ev) carry.push(st.ev); return; }
        one(id, { kind: "goto", game: true, entry: m[2], other: same ? null : m[1] }, st.switch ? null : after(st), st.ev);
        if (same) jumps.push({ from: id, entry: m[2] });
        if (st.cases) for (const c of st.cases) if (all || says(c.then)) { const sub = walk(c.then, e, `${prefix}${i}/r${c.value}/`, outs); outs = sub.outs; block.push(...sub.block); carry.push(...sub.carry); }
      } else if ("together" in st) {
        st.together.forEach((t, k) => { const sub = walk(t, e, `${prefix}${i}/g${k}/`, outs); outs = sub.outs; block.push(...sub.block); carry.push(...sub.carry); });
      } else if ("do" in st) { if (all) one(id, { kind: "note", text: tidyName(st.do) }, after(st), st.ev); else past(st); }
      else if ("play" in st) { if (all) one(id, { kind: "play", game: true, anim: String(st.play) }, after(st), st.ev); else past(st); }
      else if ("goto" in st) { gotos.push({ outs, ev: st.goto }); outs = []; carry = []; }
      else if (st.more) { one(id, { kind: "note", text: "More follows" }); outs = []; }
    });
    return { block, outs, carry };
  };
  const talks = src.talks || [];
  talks.forEach((t, e) => {
    if (!all && !says(t.steps)) return;
    const start = add({ id: `g${e}|start`, kind: "start", game: true, entry: t.entry, starts: !!t.starts, when: t.when || null });
    entries.set(t.entry, start);
    const r = walk(t.steps, e, "", [{ from: start, g: t.entry ? { entry: t.entry } : null }]);
    const end = add({ id: `g${e}|end`, kind: "end", game: true, truncated: !!t.truncated });
    link(r.outs, end);
    for (const x of r.carry) if (!evNode.has(x)) evNode.set(x, end);
    cols.push({ start, block: r.block, end });
  });
  for (const j of jumps) { const to = entries.get(j.entry); if (to) edges.push({ from: j.from, to, kind: "jump", ins: null }); }
  for (const j of gotos) { const to = evNode.get(j.ev); if (to) again(j.outs, to); }
  // (steps of the level's whose arrow is not drawn: the talk changed, or a part not shown. Shown on their own, so they can be seen and taken away)
  edits.forEach((x, k) => {
    if (placed.has(gk(x.at))) return;
    const start = add({ id: `lost${k}|start`, kind: "start", game: true, lost: true, entry: "" });
    const r = mineWalk(x.steps, k, [], [{ from: start }]);
    cols.push({ start, block: r.block, end: null });
  });
  // the lines no part of the talk says (shops, signs, other scenes): a column of their own, not joined
  const spoken = new Set();
  for (const n of nodes.values()) if (n.label && n.file === file) spoken.add(n.label);
  let rest = (src.lines || []).filter((l) => !spoken.has(l.label));
  // (Navi's tips: a section per enemy, named as her words name it, in the game's order: oot/words.py enemy_tips. The list opens one with tipTab(key))
  for (const part of src.parts || []) {
    const mine_ = new Set(part.labels), lines = rest.filter((l) => mine_.has(l.label));
    if (!lines.length) continue;
    rest = rest.filter((l) => !mine_.has(l.label));
    const start = add({ id: tipTab(part.key), kind: "start", game: true, rest: true, title: part.name, tip: part.kind || "enemy", count: lines.length });
    cols.push({ start, block: lines.map((l, i) => ({ node: add({ id: `${tipTab(part.key).slice(0, -6)}|${i}`, kind: "say", game: true, loose: true, file, label: l.label, text: l.text }) })), end: null });
  }
  if (rest.length) {
    const start = add({ id: "rest|start", kind: "start", game: true, rest: true, count: rest.length });
    cols.push({ start, block: rest.map((l, i) => ({ node: add({ id: `rest|${i}`, kind: "say", game: true, loose: true, file, label: l.label, text: l.text }) })), end: null });
  }
  return { nodes, edges, cols };
}

// a section of Navi's tips: one enemy's (the list's rows under Enemy Tips open it)
export const tipTab = (key) => `tip:${key}|start`;
const TIP_KIND = { boss: "Boss", mini: "Mini-boss", enemy: "Enemy" };

// SECTIONS (a design decision, 2026-11-16: a group's nodes fold into one node, and opening it shows a tab with only those nodes; not
// ComfyUI's names for it). A column (a talk, a part the talk goes on to) is a SECTION. The Overview tab shows each section
// as one node; a section opened is a tab of its own with only its nodes (and the sections it leads to or comes from, as one node each).
export function colNodes(c) {
  const out = [c.start];
  const walk = (b) => { for (const it of b) { out.push(it.node); for (const l of it.lanes || []) { out.push(l.head); walk(l.block); } } };
  walk(c.block);
  if (c.end) out.push(c.end);
  return out;
}
// the graph with the sections of `shut` (their start nodes' ids) folded to one node: only the start node stays (marked `shut`, with how many steps it hides); an arrow
// into or out of a hidden step goes to that node. `home`: every node of the whole graph -> its section's start
export function foldGraph(g, shut) {
  const home = new Map();
  for (const c of g.cols) for (const id of colNodes(c)) home.set(id, c.start);
  if (!shut || !shut.size) return { ...g, home };
  const nodes = new Map(g.nodes), gone = new Map();
  const cols = g.cols.map((c) => {
    if (!shut.has(c.start)) return c;
    const ids = colNodes(c);
    for (const id of ids) if (id !== c.start) { gone.set(id, c.start); nodes.delete(id); }
    nodes.set(c.start, { ...nodes.get(c.start), shut: true, count: ids.filter((id) => id !== c.start && id !== c.end && !/^(answer|case)$/.test(g.nodes.get(id).kind)).length });
    return { start: c.start, block: [], end: null };
  });
  const seen = new Set(), edges = [];
  for (const e of g.edges) {
    const a = gone.get(e.from) || e.from, b = gone.get(e.to) || e.to;
    if (a === e.from && b === e.to) { edges.push(e); continue; }
    if (a === b || seen.has(a + ">" + b)) continue;
    seen.add(a + ">" + b);
    edges.push({ from: a, to: b, kind: "jump", ins: null });
  }
  return { nodes, edges, cols, home };
}

// THE OVERVIEW: every section as one node. Your own person: "Link talks to them" on top, the talks under it in the order they are asked, the sections they go on
// to under those; a game person: the sections the talk starts in, then the ones they go on to. `rows`: the node ids, row by row
export function overviewGraph(g) {
  const f = foldGraph(g, new Set(g.cols.map((c) => c.start)));
  const nodes = new Map(f.nodes), edges = f.edges.filter((e) => e.from !== e.to && nodes.has(e.from) && nodes.has(e.to));
  const heads = g.cols.map((c) => nodes.get(c.start)).filter(Boolean);
  const talks = heads.filter((n) => !n.game && !n.lost && !n.rest && n.part === undefined && typeof n.sp === "number");
  let rows;
  if (talks.length) {
    nodes.set("pick|root", { id: "pick|root", kind: "pick", count: talks.length });
    const asked = talks.slice().sort((a, b) => a.order - b.order);
    for (const n of asked) edges.push({ from: "pick|root", to: n.id, kind: "next", ins: null });
    rows = [["pick|root"], asked.map((n) => n.id)];
  } else rows = [heads.filter((n) => n.starts).map((n) => n.id)];
  if (!rows[rows.length - 1].length) rows = [heads.slice(0, 1).map((n) => n.id)];
  const placed = new Set(rows.flat());
  for (let front = rows[rows.length - 1]; front.length;) {
    const next = [];
    for (const id of front) for (const e of edges) if (e.from === id && !placed.has(e.to)) { placed.add(e.to); next.push(e.to); }
    if (next.length) rows.push(next);
    front = next;
  }
  const left = heads.map((n) => n.id).filter((id) => !placed.has(id));
  if (left.length) rows.push(left);
  return { nodes, edges, cols: [], rows, home: f.home, overview: true };
}
// A SECTION'S TAB: that section open, the sections it goes on to or comes from as one node each
export function sectionGraph(g, id) {
  const col = g.cols.find((c) => c.start === id);
  if (!col) return overviewGraph(g);
  const f = foldGraph(g, new Set(g.cols.map((c) => c.start).filter((x) => x !== id)));
  const own = new Set(colNodes(col)), near = new Set();
  for (const e of f.edges) { if (own.has(e.from) && !own.has(e.to)) near.add(e.to); if (own.has(e.to) && !own.has(e.from)) near.add(e.from); }
  const nodes = new Map([...f.nodes].filter(([k]) => own.has(k) || near.has(k)));
  const edges = f.edges.filter((e) => nodes.has(e.from) && nodes.has(e.to));
  // (a section this one goes on to is drawn under it; one that only leads into it, above it)
  const above = [...near].filter((x) => !edges.some((e) => own.has(e.from) && e.to === x));
  return { nodes, edges, cols: f.cols.filter((c) => c.start === id || near.has(c.start)), home: f.home, tab: id, above: new Set(above) };
}
// the overview's layout: row by row, each centred, six to a line
export function layoutOverview(g, sizeOf) {
  const pos = new Map();
  let y = 0;
  const lines = [];
  for (const r of g.rows || []) for (let k = 0; k < r.length; k += 6) lines.push(r.slice(k, k + 6));
  for (const r of lines) {
    const ws = r.map((id) => sizeOf(id)[0]), tot = ws.reduce((a, b) => a + b, 0) + 60 * (r.length - 1);
    let x = -tot / 2, hh = 0;
    r.forEach((id, k) => { pos.set(id, [Math.round(x), Math.round(y)]); x += ws[k] + 60; hh = Math.max(hh, sizeOf(id)[1]); });
    y += hh + 90;
  }
  return pos;
}

// top to bottom; a question's answers side by side, each with its branch under it; the next step under the deepest branch; one column per speech
export function layoutGraph(g, sizeOf) {
  const pos = new Map();
  const wOf = (id) => sizeOf(id)[0], hOf = (id) => sizeOf(id)[1];
  const laneW = (l) => Math.max(wOf(l.head), wBlock(l.block));
  const lanesW = (it) => { const ws = it.lanes.map(laneW); return ws.reduce((a, b) => a + b, 0) + GAPX * Math.max(0, ws.length - 1); };
  const wItem = (it) => (it.lanes ? Math.max(wOf(it.node), lanesW(it)) : wOf(it.node));
  function wBlock(b) { return b.reduce((m, it) => Math.max(m, wItem(it)), 0); }
  const put = (id, cx, y) => { pos.set(id, [Math.round(cx - wOf(id) / 2), Math.round(y)]); return y + hOf(id); };
  const place = (b, cx, y) => {
    for (const it of b) {
      y = put(it.node, cx, y) + GAPY;
      if (!it.lanes) continue;
      const ws = it.lanes.map(laneW);
      let x = cx - lanesW(it) / 2, low = y;
      it.lanes.forEach((l, k) => {
        const lcx = x + ws[k] / 2;
        low = Math.max(low, place(l.block, lcx, put(l.head, lcx, y) + GAPY));
        x += ws[k] + GAPX;
      });
      y = low;
    }
    return y;
  };
  let x = 0;
  const shelf = [];      // (the sections shown as one node: stacked to the right of the open one)
  for (const c of g.cols) {
    if ((g.nodes.get(c.start) || {}).shut) { shelf.push(c); continue; }
    const w = Math.max(wOf(c.start), wBlock(c.block), c.end ? wOf(c.end) : 0), cx = x + w / 2;
    const y = place(c.block, cx, put(c.start, cx, FHEAD) + GAPY);
    if (c.end) put(c.end, cx, y);
    x += w + COLGAP;
  }
  if (g.tab) {      // (a section's tab: the sections it goes on to in a row under it, the ones that lead in over it)
    let top = Infinity, low = -Infinity, l = Infinity, r = -Infinity;
    for (const [id, q] of pos) { top = Math.min(top, q[1]); low = Math.max(low, q[1] + hOf(id)); l = Math.min(l, q[0]); r = Math.max(r, q[0] + wOf(id)); }
    if (top === Infinity) { top = 0; low = 0; l = 0; r = 0; }
    const row = (cs, yy) => {
      const tot = cs.reduce((a, c) => a + wOf(c.start), 0) + 60 * Math.max(0, cs.length - 1);
      let xx = (l + r) / 2 - tot / 2;
      for (const c of cs) { pos.set(c.start, [Math.round(xx), Math.round(yy(c))]); xx += wOf(c.start) + 60; }
    };
    const up = shelf.filter((c) => g.above && g.above.has(c.start)), down = shelf.filter((c) => !(g.above && g.above.has(c.start)));
    row(down, () => low + 90);
    row(up, (c) => top - 90 - hOf(c.start));
    return pos;
  }
  let y = 0, w = 0;
  shelf.forEach((c, k) => {
    if (k && k % 24 === 0) { x += w + COLGAP + 700; y = 0; w = 0; }      // (room for their names, drawn big when far out)
    put(c.start, x + wOf(c.start) / 2, y + FHEAD);
    y += hOf(c.start) + FHEAD + 2 * FPAD + 12;
    w = Math.max(w, wOf(c.start));
  });
  return pos;
}

// ---- the canvas ----
// o: {kind: "mine" | "game", key, read() → source, title?, lead?: element before the tools,
//     write(fn(character), label) (mine: one undo step), word: {now, changed, set(file, label, text, own), back(file, label)} (game),
//     anims(file) → [command] (game lines), get(url) → Promise, readOnly() → bool, toast(msg, kind), flagText(flag) → words}
export function dialogue(o) {
  const get = o.get || ((url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status))))));
  const toast = (m, k = "info") => { if (o.toast) o.toast(m, k); };
  const ro = () => !!(o.readOnly && o.readOnly());
  const flagText = (f) => (o.flagText ? o.flagText(f) : String(f || "").replace(/_/g, " "));
  const mine = o.kind === "mine";
  // THE GAME'S OWN NAMES (a design decision, 2026-11-18: a toggle, so what is renamed in words can still be matched to the files):
  // o.raw() true, a node shows the names the files use (Act_Talk_Hello, EventQueryIsGameDataBool, Item_Arrow_Light, a part's entry) instead of words
  const rawOn = () => !!(o.raw && o.raw());
  const nm = {
    id: (s) => (rawOn() ? String(s || "") : String(s || "").replace(/_/g, " ")),
    entry: (s) => (rawOn() ? String(s || "") : String(s || "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2")),
    anim: (s) => (rawOn() ? String(s || "") : animWords(s)),
    item: (s) => (rawOn() ? String(s || "") : itemWords(s)),
    query: (s) => (rawOn() ? String(s || "").split(".").pop() : tidyName(s)),
  };
  // what is kept of this canvas between visits: where each node was dragged to (from where the layout put it), the pan and zoom
  const storeKey = "zm.dialogue." + o.key;
  let kept = { offs: {} };
  try { kept = Object.assign(kept, JSON.parse(localStorage.getItem(storeKey) || "{}") || {}); } catch (e) { /* (a fresh start) */ }
  if (!kept.offs || typeof kept.offs !== "object") kept.offs = {};
  if (!kept.views || typeof kept.views !== "object") kept.views = {};      // (each tab's own pan and zoom)
  if (!Array.isArray(kept.tabs)) kept.tabs = [];      // (the sections open as tabs: their start nodes' ids; "all" is the Overview)
  delete kept.view; delete kept.shut; delete kept.folded;
  const save = () => { try { localStorage.setItem(storeKey, JSON.stringify(kept)); } catch (e) { /* (this session only) */ } };

  let g = { nodes: new Map(), edges: [], cols: [] }, auto = new Map(), pos = new Map(), src = null;
  let whole = g, home = new Map();      // the whole graph; every node of it -> its section's start
  const hts = new Map();                // each drawn node's height, read once for a drawing (reading it per arrow made a big talk crawl)
  let fitView = true;      // (the view is the one Fit made: it fits again when the canvas changes size, until it is panned or zoomed by hand)
  let sel = null, all = false, unlocked = false, fitted = false, drag = null, menu = null, forceInsp = false, inspFor = null, inspEditor = null;
  const els = new Map();
  let edgeEls = [];      // (the arrows of the drawing: lines() makes them)

  // ---- the parts
  const SVGNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(SVGNS, "svg");
  svg.setAttribute("class", "dg-lines");
  svg.innerHTML = '<defs><marker id="dg-arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 1.2 9 5 0 8.8z" fill="context-stroke"/></marker></defs>';
  const svgG = document.createElementNS(SVGNS, "g");
  svg.append(svgG);
  const nLayer = h("div.dg-nodes"), pLayer = h("div.dg-pluses"), fLayer = h("div.dg-frames");
  const world = h("div.dg-world", fLayer, svg, nLayer, pLayer);
  const zoomTxt = h("span.dg-zoom");
  const canvas = h("div.dg-canvas", { tabindex: "0", "aria-label": "Conversation" }, world, zoomTxt);
  const btn = (name, label, title, fn, cls = "") => h("button.z-btn.quiet.sm.dg-tool" + cls, { type: "button", title, "data-k": "dg-" + name, onclick: fn }, icon(name), label ? h("span", label) : null);
  const allBtn = mine ? null : h("button.z-btn.quiet.sm.dg-tool", { type: "button", "data-k": "dg-all", "aria-pressed": "false", title: "Steps that say nothing",
    onclick: () => { all = !all; allBtn.classList.toggle("on", all); allBtn.setAttribute("aria-pressed", String(all)); allBtn.lastChild.textContent = all ? "Fewer Steps" : "Every Step"; refresh(); fit(); } }, icon("note"), h("span", "Every Step"));
  const lockBtn = mine ? null : h("button.z-btn.quiet.sm.dg-tool.dg-lock", { type: "button", "data-k": "dg-lock", "aria-pressed": "false" });
  const banner = h("div.dg-banner", { hidden: true, role: "note" });
  function paintLock() {
    if (!lockBtn) return;
    lockBtn.replaceChildren(icon(unlocked ? "unlock" : "lock"), h("span", unlocked ? "Unlocked" : "Locked"));
    lockBtn.classList.toggle("open", unlocked);
    lockBtn.setAttribute("aria-pressed", String(unlocked));
    lockBtn.title = unlocked ? "Lock this talk again" : "Unlock to add steps of your own (new: not yet tried in the game)";
    banner.hidden = !unlocked;
    banner.replaceChildren(icon("warn"), h("span", "Safety off. " +
      "Steps of your own are new and not yet tried in the game: they may break this talk."));
  }
  if (lockBtn) {
    lockBtn.onclick = () => {
      if (!unlocked && !window.confirm("Unlock this talk? Steps of your own are not yet tried in the game and may break it.")) return;
      unlocked = !unlocked;
      paintLock();
      lines();      // (the + on the arrows come and go with it)
      renderInspector(true);
    };
    paintLock();
  }
  const tabsEl = h("div.dg-tabs", { role: "tablist", "aria-label": "Sections", "data-k": "dg-tabs" });
  const bar = h("div.dg-bar", o.lead || null, h("span.dg-grow"), allBtn, lockBtn,
    btn("tidy", "Tidy", "Reset node positions", () => tidy()),
    btn("fit", "Fit", "Show all (F)", () => fit()), o.tail || null);      // (tail: last on the right, NPC Dialogue's Lines | Chart, where the Lines view has it)
  const insp = h("div.dg-insp", { "aria-label": "The picked node" });
  const el = h("div.dg", { "data-k": "dialogue" }, bar, tabsEl, banner, h("div.dg-main", canvas, insp));

  // ---- the view
  const vkey = () => kept.tab || "all";
  const pan = () => (kept.views[vkey()] && kept.views[vkey()].pan) || [24, 24], zoom = () => (kept.views[vkey()] && kept.views[vkey()].zoom) || 1;
  function setView(p, z, keep = true) {
    if (keep) kept.views[vkey()] = { pan: p, zoom: z };      // (a tab's view is kept only once it was fitted or moved: a drawing before that is not its view)
    world.style.transform = `translate(${p[0]}px, ${p[1]}px) scale(${z})`;
    canvas.style.backgroundSize = `${GRID * z}px ${GRID * z}px`;
    canvas.style.backgroundPosition = `${p[0]}px ${p[1]}px`;
    zoomTxt.textContent = `${Math.round(z * 100)} %`;
    const far = z < FAR_Z;
    canvas.classList.toggle("far", far);
    canvas.classList.toggle("mid", !far && z < MID_Z);
    canvas.style.setProperty("--dg-inv", far ? String(Math.min(5, 0.8 / z)) : "1");      // (far out, the sections' names are drawn bigger so they still read)
    cull();
  }
  // ONLY WHAT IS IN VIEW IS DRAWN (a design decision, 2026-11-18): a node or an arrow wholly outside the canvas (plus a margin) is display: none (.dg-off), checked on each pan or zoom (a loop over the
  // drawing's boxes, far cheaper than drawing what is off the canvas; not once a frame: a page in the background gets no frames). Its
  // place and size are kept (pos, hts), so the arrows, Fit and the layout never read it. The picked node and one being dragged are always drawn.
  let culled = 0;
  function cull() {
    const cw = canvas.clientWidth, ch = canvas.clientHeight;
    if (!cw || !ch) return;
    const z = zoom(), p = pan(), m = CULL_PX / z;
    const x0 = -p[0] / z - m, y0 = -p[1] / z - m, x1 = (cw - p[0]) / z + m, y1 = (ch - p[1]) / z + m;
    const out = (l, t, r, b) => r < x0 || l > x1 || b < y0 || t > y1;
    let n = 0;
    for (const [id, e] of els) {
      const q = pos.get(id);
      if (!q) continue;
      const s = sizeOf(id), off = out(q[0], q[1], q[0] + s[0], q[1] + s[1]) && id !== sel && !e.classList.contains("dragging");
      if (off !== e.classList.contains("dg-off")) e.classList.toggle("dg-off", off);
      if (off) n++;
    }
    for (const x of edgeEls) {
      const b = x.box, off = !b || out(b[0], b[1], b[2], b[3]);
      if (off !== !!x.off) {
        x.off = off;
        const v = off ? "none" : "";
        x.path.style.display = v;
        if (x.hit) x.hit.style.display = v;
        if (x.plus) x.plus.style.display = v;
      }
      if (off) n++;
    }
    culled = n;
  }
  // (the box an arrow's curve stays inside: its two ends, and the bend out to the side of one that runs back up)
  function edgeBox(e) {
    const a = bottom(e.from), b = top(e.to), back = b[1] < a[1] - 4, side = back ? Math.max(a[0], b[0]) + 160 : Math.max(a[0], b[0]);
    return [Math.min(a[0], b[0]) - 12, Math.min(a[1], b[1]) - 12, side + 12, Math.max(a[1], b[1]) + (back ? 80 : 12)];
  }
  const sizeOf = (id) => { const n = g.nodes.get(id); return [SIZE[n.kind] || 230, hts.get(id) || H0[n.kind] || 50]; };
  function fit() {
    const rects = [...pos.entries()].map(([id, p]) => { const s = sizeOf(id); return [p[0] - FPAD, p[1] - FPAD, p[0] + s[0] + FPAD, p[1] + s[1] + FPAD]; });
    if (!rects.length) { setView([24, 24], 1); save(); return; }
    const l = Math.min(...rects.map((r) => r[0])), t = Math.min(...rects.map((r) => r[1])), r = Math.max(...rects.map((x) => x[2])), b = Math.max(...rects.map((x) => x[3]));
    const cw = canvas.clientWidth || 600, ch = canvas.clientHeight || 400;
    const z = Math.max(MIN_Z, Math.min(1, Math.min((cw - 48) / Math.max(1, r - l), (ch - 48) / Math.max(1, b - t))));
    // (a tall talk in a narrow panel: rather its top at a size that reads than all of it too small to read)
    const zz = z < 0.5 && (cw - 48) / Math.max(1, r - l) >= 0.5 ? Math.min(1, (cw - 48) / Math.max(1, r - l)) : z;
    setView([(cw - (r - l) * zz) / 2 - l * zz, zz === z ? (ch - (b - t) * z) / 2 - t * z : 24 - t * zz], zz);
    fitView = true;
    kept.views[vkey()].fit = true;      // (made by Fit: coming back to the tab fits again, to the canvas as it is then)
    save();
  }
  function centre(id) {
    const p = pos.get(id);
    if (!p) return;
    const z = zoom(), cw = canvas.clientWidth || 600, ch = canvas.clientHeight || 400, s = sizeOf(id);
    setView([cw / 2 - (p[0] + s[0] / 2) * z, ch / 3 - (p[1] + s[1] / 2) * z], z);
    save();
  }
  function tidy() { const before = JSON.stringify(kept.offs); kept.offs = {}; save(); place(); fit(); if (before !== "{}") movedStep(before); }
  // NODES MOVED ARE UNDONE TOO (a design decision, 2026-11-16). The editor's Undo asks this canvas first (step): a
  // move made since the level last changed is put back; any older one is forgotten, so Undo never jumps over a change of the level
  const mUndo = [], mRedo = [];
  function movedStep(before) { mUndo.push({ before, after: JSON.stringify(kept.offs), mark: o.lastStep ? o.lastStep() : null }); if (mUndo.length > 100) mUndo.shift(); mRedo.length = 0; if (o.onMoved) o.onMoved(); }
  function step(kind) {
    const from = kind === "undo" ? mUndo : kind === "redo" ? mRedo : [], to = kind === "undo" ? mRedo : mUndo, e = from[from.length - 1];
    if (!e) return false;
    if (o.lastStep && o.lastStep() !== e.mark) { mUndo.length = 0; mRedo.length = 0; return false; }
    from.pop(); to.push(e);
    kept.offs = JSON.parse(kind === "undo" ? e.before : e.after);
    save(); place();
    if (o.onMoved) o.onMoved();
    return true;
  }
  // SECTIONS AS TABS: the Overview ("all"), and each section opened
  const talkName = (n) => n.name || (n.when && n.when.flag ? `Later: ${n.when.not ? "not " : ""}${flagText(n.when.flag)}` : `Talk ${n.sp}`);
  const colName = (n) => (!n ? "" : n.lost ? "Steps of yours" : n.rest ? n.title || "Other lines" : n.game ? nm.entry(n.entry) : n.part !== undefined ? n.part || "(no name)" : n.sp === 0 ? "Usual talk" : talkName(n));
  function defaultTab() {
    const ids = whole.cols.map((c) => c.start);
    if (!ids.length) return "all";
    if (mine) return ids.length > 1 ? "all" : ids[0];
    if (whole.nodes.get(whole.cols[0].start).tip) return "all";      // (Navi's tips: every enemy on the Overview, not the first one's tab)
    return (whole.cols.find((c) => whole.nodes.get(c.start).starts) || whole.cols[0]).start;
  }
  function openTab(id, pick = null) {
    if (id !== "all" && !whole.cols.some((c) => c.start === id)) return;
    keepTyped();
    closeMenu();
    if (id !== "all" && !kept.tabs.includes(id)) kept.tabs.push(id);
    if (kept.tab !== id) { kept.tab = id; fitted = false; fitView = true; }
    sel = pick;
    save();
    refresh();
  }
  function closeTab(id) {
    kept.tabs = kept.tabs.filter((x) => x !== id);
    if (kept.tab === id) { kept.tab = kept.tabs[kept.tabs.length - 1] || "all"; fitted = false; sel = null; }
    save();
    refresh();
  }
  // (a section taken away, or the talks put in another order: the kept tabs follow their sections, as the kept drags do)
  function remapTabs(f) {
    const m = (id) => { const r = /^(p?)(\d+)\|start$/.exec(id); if (!r) return id; const n = f(r[1], +r[2]); return n === null ? null : `${r[1]}${n}|start`; };
    kept.tabs = kept.tabs.map(m).filter(Boolean);
    if (kept.tab && kept.tab !== "all") kept.tab = m(kept.tab) || "all";
    for (const k of Object.keys(kept.views)) { const n = k === "all" ? k : m(k); const v = kept.views[k]; delete kept.views[k]; if (n) kept.views[n] = v; }
    save();
  }
  function paintTabs() {
    const tab = (id, name, closable) => {
      const on = (kept.tab || "all") === id;
      const b = h("button.dg-tab" + (on ? ".on" : ""), { type: "button", role: "tab", "aria-selected": String(on), "data-k": "dg-tab", "data-tab": id, title: id === "all" ? "All sections" : ``, onclick: () => openTab(id) },
        icon(id === "all" ? "sub" : "say"), h("span", name));
      if (!closable) return b;
      const x = h("span.dg-tabx", { role: "button", title: "Close this tab", "aria-label": `Close ${name}`, "data-k": "dg-tab-close", onclick: (e) => { e.stopPropagation(); closeTab(id); } }, icon("x"));
      b.append(x);
      return b;
    };
    tabsEl.replaceChildren(tab("all", "Overview", false), ...kept.tabs.map((id) => tab(id, colName(whole.nodes.get(id)), true)));
  }

  // ---- drawing a node
  const chip = (text, cls = "", title = "") => h("span.dg-chip" + (cls ? "." + cls : ""), title ? { title } : {}, text);
  function nodeEl(n) {
    const changed = !!(n.game && n.label && o.word && o.word.changed(n.file, n.label));      // (a line of the game's you changed)
    const cls = `div.dg-node.k-${n.kind}` + (n.game ? ".game" : "") + (changed ? ".changed" : "") + (!mine && n.ref ? ".added" : "");
    const head = (ic, tag, ...rest) => h("div.dg-nh", icon(ic), h("span.dg-tag", tag), ...rest);
    let body = [];
    if (n.kind === "say" || n.kind === "ask") {
      const text = n.game && o.word ? o.word.now(n.file, n.label, n.text) : n.text;
      const boxes = String(text || "").split("{0.4}").length;
      body = [head(n.kind, n.kind === "ask" ? "Question" : n.speaker ? nm.id(n.speaker) : n.loose ? "A line" : "Box",
        h("span.dg-grow"), n.anim ? chip(nm.anim(n.anim), "anim", "Plays with this box") : null,
        boxes > 1 ? chip(`${boxes} boxes`, "", ``) : null, changed ? chip("changed", "changed") : null),
      h("div.dg-nb", pagesOf(text, { chips: !!n.game }))];
    } else if (n.kind === "answer") {
      const text = n.game && n.label && o.word ? o.word.now(n.file, n.label, n.text) : n.text;
      body = [icon("answer"), h("span.dg-one", { title: plain(text) }, plain(text) || "(no words yet)")];
    } else if (n.kind === "case") body = [icon(n.yes === true ? "on" : n.yes === false ? "off" : "if"), h("span.dg-one", n.text)];
    else if (n.kind === "flag") body = [head("flag", "Sets"), h("div.dg-nb.row", h("span.dg-flag", { title: n.flag }, flagText(n.flag) || "(pick a flag)"), chip(n.value ? "on" : "off", n.value ? "on" : "off"))];
    else if (n.kind === "if") {      // (what it checks in words, then the game's own names under it: the flag, or the check and its settings)
      const fn = String(n.query || "").split(".").pop();
      body = [head("if", "Checks"), h("div.dg-nb.col", h("span.dg-flag.wrap", { title: n.flag || n.query || "" }, n.flag ? flagText(n.flag) : n.game ? nm.query(n.query) : "(pick a flag)"),
        n.game && n.flag ? h("span.dg-fn", { title: `Game's flag name` }, n.flag) : null,
        n.game && !n.flag ? h("span.dg-fn", { title: "Game's check name" }, fn) : null,
        ...(n.game && !n.flag ? checkParams(n.params).map(([k, v]) => h("span.dg-fn.set", { title: `${k}: ${v}` }, `${k}: ${v}`)) : []))];
    }
    else if (n.kind === "give") body = [head("give", "Gives"), h("div.dg-nb.row", h("span.dg-flag", n.item ? nm.item(n.item) : "(pick an item)"),
      n.once ? chip("once", "on", "Given only once") : null)];
    else if (n.kind === "play") body = [head("play", "Plays"), h("div.dg-nb.row", h("span.dg-flag", nm.anim(n.anim) || "(pick an animation)"), n.wait ? chip("waits", "", "Talk waits") : null)];
    else if (n.kind === "goto") body = [head("goto", "Goes on to"), h("div.dg-nb.row", h("span.dg-flag", n.part ? (n.entry ? n.entry : "(pick a section)") : n.other ? `${n.other}: ${n.entry}` : nm.id(n.entry)),
      n.missing ? chip("no such section", "changed", "Pick a section") : null)];
    else if (n.kind === "stop") body = [icon("stop"), h("span.dg-one", "End the talk"), n.once ? chip("once", "on", "Said only once") : null];
    else if (n.kind === "pick") body = [icon("start"), h("div.dg-st", h("span.dg-one", "Link talks to them"), h("span.dg-sub", "First talk that fits is said"))];
    else if (n.kind === "note") body = [icon("note"), h("span.dg-one", n.text)];
    else if (n.kind === "start") {
      const conds = (n.conds || []).map((c) => (c.not ? "not " : "") + flagText(c.flag)).join(" and ");
      const words = n.lost ? "Steps of yours" : n.rest ? (n.title ? `${n.title} (${n.count})` : `Other lines (${n.count})`) : n.game ? nm.entry(n.entry) : n.part !== undefined ? n.part || "(no name)" : n.sp === 0 ? "Usual talk" : talkName(n);
      const sub = n.lost ? "Their arrow is gone" : n.game && !n.rest ? (n.starts ? (n.when ? `When ${flagText(n.when)}` : "Link talks to them") : "A section of the talk") : n.part !== undefined ? "Reached by Goes on to" :
        n.later ? (conds ? `When ${conds}` : n.once ? "No checks, said once" : "Always: it has no checks") : n.rest ? (n.tip ? `${TIP_KIND[n.tip]}: Navi's tips` : "Lines not in the talk") : n.of > 1 ? "When no other talk's checks hold" : "What they say";
      body = [icon(n.later ? "later" : n.part !== undefined ? "goto" : "start"), h("div.dg-st", h("span.dg-one", words), h("span.dg-sub", sub),
        n.shut ? h("span.dg-sub", `${n.count} step${n.count === 1 ? "" : "s"} · double-click to open`) : null),
        (n.order !== undefined && n.of > 1) || n.once ? h("div.dg-chips", n.order !== undefined && n.of > 1 ? chip(n.order === n.of - 1 ? "last" : `asked ${ordinal(n.order + 1)}`, "", "Highest priority first") : null,
          n.prio !== null && n.prio !== undefined ? chip(`priority ${n.prio}`, "") : null, n.once ? chip("once", "on", "Said only once") : null) : null];
    } else if (n.kind === "end") body = [icon("end"), h("span.dg-one", n.truncated ? "Rest not shown" : "End")];
    const e = h(cls, { "data-id": n.id, "data-k": "dg-node", "data-kind": n.kind, style: { width: `${SIZE[n.kind] || 230}px` } }, ...body);
    if (n.kind === "start" && n.later) e.classList.add("later");
    if (n.kind === "start" && n.part !== undefined) e.classList.add("part");
    if (n.shut) e.classList.add("shut");
    if (n.dead) { e.classList.add("dead"); e.title = "Never said"; }
    return e;
  }

  // ---- placing: the layout, then each node's own drag
  const offKey = (id) => (g.overview ? "o:" : "") + id;      // (the Overview's nodes are dragged apart from the same nodes in their tabs)
  function place() {
    auto = g.overview ? layoutOverview(g, sizeOf) : layoutGraph(g, sizeOf);
    pos = new Map();
    for (const [id, p] of auto) { const d = kept.offs[offKey(id)]; pos.set(id, d ? [p[0] + d[0], p[1] + d[1]] : p); }
    for (const [id, p] of pos) { const e = els.get(id); if (e) { e.style.left = `${p[0]}px`; e.style.top = `${p[1]}px`; } }
    lines();
  }
  const bottom = (id) => { const p = pos.get(id), s = sizeOf(id); return [p[0] + s[0] / 2, p[1] + s[1]]; };
  const top = (id) => { const p = pos.get(id), s = sizeOf(id); return [p[0] + s[0] / 2, p[1]]; };
  function curve(a, b) {
    const dy = Math.max(26, Math.abs(b[1] - a[1]) / 2);
    if (b[1] >= a[1] - 4) return { d: `M${a[0]} ${a[1]}C${a[0]} ${a[1] + dy} ${b[0]} ${b[1] - dy} ${b[0]} ${b[1] - 2}`, mid: [(a[0] + 3 * a[0] + 3 * b[0] + b[0]) / 8, (a[1] + 3 * (a[1] + dy) + 3 * (b[1] - dy) + b[1]) / 8] };
    // (back up the canvas: out to the side and round)
    const side = Math.max(a[0], b[0]) + 160;
    return { d: `M${a[0]} ${a[1]}C${a[0]} ${a[1] + 80} ${side} ${a[1] + 80} ${side} ${(a[1] + b[1]) / 2}S${b[0]} ${b[1] - 80} ${b[0]} ${b[1] - 2}`, mid: [side, (a[1] + b[1]) / 2] };
  }
  // the arrows (with the + on them). Made once for a drawing; a node dragged moves only its own arrows (moveLines)
  const SVG = (tag, attrs) => { const e = document.createElementNS(SVGNS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
  // (an arrow that leaves its section, or runs to a step drawn elsewhere: a click on it goes to its other end)
  const isFar = (e) => e.kind === "jump" || !!e.again || home.get(e.from) !== home.get(e.to);
  function lines() {
    svgG.replaceChildren();
    pLayer.replaceChildren();
    edgeEls = [];
    let x0 = 0, y0 = 0, x1 = 400, y1 = 400;
    for (const [id, p] of pos) { const s = sizeOf(id); x0 = Math.min(x0, p[0] - 300); y0 = Math.min(y0, p[1] - 300); x1 = Math.max(x1, p[0] + s[0] + 300); y1 = Math.max(y1, p[1] + s[1] + 300); }
    Object.assign(svg.style, { left: `${x0}px`, top: `${y0}px` });
    svg.setAttribute("width", String(x1 - x0)); svg.setAttribute("height", String(y1 - y0));
    svgG.setAttribute("transform", `translate(${-x0} ${-y0})`);
    const canAdd = (mine || unlocked) && !ro();
    const fs = document.createDocumentFragment(), fp = document.createDocumentFragment();
    g.edges.forEach((e, k) => {
      if (!pos.has(e.from) || !pos.has(e.to)) return;
      const c = curve(bottom(e.from), top(e.to));
      const path = SVG("path", { d: c.d, class: `dg-line ${e.kind}` + (e.again ? " again" : "") + (sel && (e.from === sel || e.to === sel) ? " lit" : ""), "marker-end": "url(#dg-arrow)" });
      fs.append(path);
      let hit = null, plus = null;
      if (isFar(e)) {
        hit = SVG("path", { d: c.d, class: "dg-hit", "data-e": String(k) });
        const tip = document.createElementNS(SVGNS, "title");
        tip.textContent = "Go to other end";
        hit.append(tip);
        fs.append(hit);
      }
      if (canAdd && e.ins) {
        plus = h("button.dg-plus", { type: "button", "data-k": "dg-plus", title: "Put a step here", "aria-label": "Put a step here", style: { left: `${c.mid[0] - 10}px`, top: `${c.mid[1] - 10}px` } }, icon("plus"));
        plus.onclick = (ev) => { ev.stopPropagation(); openMenu(plus, e.ins); };
        fp.append(plus);
      }
      edgeEls.push({ e, path, hit, plus, box: edgeBox(e), off: false });
    });
    svgG.append(fs);
    pLayer.append(fp);
    cull();
  }
  function moveLines(ids) {
    for (const x of edgeEls) {
      if (!ids.has(x.e.from) && !ids.has(x.e.to)) continue;
      const c = curve(bottom(x.e.from), top(x.e.to));
      x.path.setAttribute("d", c.d);
      if (x.hit) x.hit.setAttribute("d", c.d);
      if (x.plus) { x.plus.style.left = `${c.mid[0] - 10}px`; x.plus.style.top = `${c.mid[1] - 10}px`; }
      x.box = edgeBox(x.e);
    }
    cull();
  }
  // a click on a far line: to the end of it that is further from the click
  function hop(e, cx, cy) {
    const r = canvas.getBoundingClientRect(), z = zoom(), q = pan(), wx = (cx - r.left - q[0]) / z, wy = (cy - r.top - q[1]) / z;
    const a = bottom(e.from), b = top(e.to);
    select(Math.hypot(a[0] - wx, a[1] - wy) > Math.hypot(b[0] - wx, b[1] - wy) ? e.from : e.to, { show: true });
  }

  // ---- reading and drawing everything again (after any change: one rule, so the canvas and the data never part)
  function refresh() {
    src = o.read ? o.read() : null;
    whole = src ? buildGraph(src, { all }) : { nodes: new Map(), edges: [], cols: [] };
    const ids = new Set(whole.cols.map((c) => c.start));
    kept.tabs = kept.tabs.filter((x) => ids.has(x));
    if (kept.tab && kept.tab !== "all" && !ids.has(kept.tab)) kept.tab = null;
    if (mine && kept.tab === "all" && ids.size <= 1) kept.tab = null;      // (one talk and no sections: an Overview of one node says nothing)
    if (!kept.tab && ids.size) { kept.tab = defaultTab(); if (kept.tab !== "all" && !kept.tabs.includes(kept.tab)) kept.tabs.push(kept.tab); fitted = false; }      // (not before the talk has come: an empty first drawing chose the Overview)
    g = (kept.tab || "all") === "all" ? overviewGraph(whole) : sectionGraph(whole, kept.tab);
    home = g.home;
    paintTabs();
    nLayer.replaceChildren();
    fLayer.replaceChildren();
    els.clear();
    const fn = document.createDocumentFragment();
    for (const n of g.nodes.values()) { const e = nodeEl(n); els.set(n.id, e); fn.append(e); }
    nLayer.append(fn);
    hts.clear();
    const lod = ["far", "mid"].filter((c) => canvas.classList.contains(c));
    for (const c of lod) canvas.classList.remove(c);      // (measured as drawn up close: far out a node's insides are not laid out)
    for (const [id, e] of els) hts.set(id, e.offsetHeight);      // (all read in one go, before anything else is written)
    for (const c of lod) canvas.classList.add(c);
    for (const [id, e] of els) e.style.height = `${hts.get(id)}px`;
    place();
    if (sel && !g.nodes.has(sel)) sel = null;
    paintSel();
    if (!fitted && el.isConnected && canvas.clientWidth) { fitted = true; if (kept.views[vkey()] && !kept.views[vkey()].fit) { fitView = false; setView(pan(), zoom()); } else fit(); }
    else setView(pan(), zoom(), !!kept.views[vkey()]);
    renderInspector(forceInsp);
    forceInsp = false;
  }
  function paintSel() {
    for (const [id, e] of els) { e.classList.toggle("sel", id === sel); if (id === sel && e.classList.contains("dg-off")) e.classList.remove("dg-off"); }
    for (const x of edgeEls) x.path.classList.toggle("lit", !!sel && (x.e.from === sel || x.e.to === sel));
  }
  function select(id, { focus = false, show = false } = {}) {
    if (id !== sel) keepTyped();
    if (id && !g.nodes.has(id) && home.has(id)) openTab(home.get(id), id);      // (a step of another section: its tab opens)
    sel = id && g.nodes.has(id) ? id : null;
    paintSel();
    renderInspector(true);
    if (show && sel) centre(sel);
    if (focus && inspEditor && inspEditor.refocus) inspEditor.refocus();
    return sel;
  }
  // (what was typed in the box is kept when another node is picked: nothing typed is lost to a click)
  function keepTyped() {
    if (!inspEditor || !inspEditor.speech || !inspEditor.speech.dirty || !inspEditor.isConnected) return;
    try { inspEditor.speech.keep(); } catch (e) { /* (its own message) */ }
  }

  // ---- changing your own person's talk (every change: o.write, one undo step; the canvas is drawn again from what was written)
  const charOf = () => (src && src.char) || null;
  const stepOf = (ref) => { const c = charOf(); const L = c ? peek(c, ref.sp, ref.list) : null; return L ? L[ref.i] : null; };
  function write(label, fn, then) {
    if (ro()) { toast("This level is read only."); return false; }
    try {
      forceInsp = true;
      o.write((c) => fn(c), label);
      if (then) then();
      refresh();
      return true;
    } catch (e) { forceInsp = false; toast(String((e && e.message) || e), "error"); return false; }
  }
  // the kept drags follow a node when the steps before it move (a step put in, taken out, moved)
  function remap(sp, list, f) {
    const pre = `${sp}|` + (list.length ? pathKey(list) + "/" : "");
    const next = {};
    for (const [k, v] of Object.entries(kept.offs)) {
      if (!k.startsWith(pre)) { next[k] = v; continue; }
      const m = /^(\d+)(.*)$/.exec(k.slice(pre.length));
      if (!m) { next[k] = v; continue; }
      const n = f(+m[1]);
      if (n !== null) next[pre + n + m[2]] = v;
    }
    kept.offs = next;
    save();
  }
  const myFlags = () => {
    const out = new Set(), c = charOf();
    const walk = (list) => { for (const st of list || []) { if (!st) continue; if (st.setFlag) out.add(st.setFlag); if (st.ifFlag) out.add(st.ifFlag); for (const a of st.choice || []) walk(a.then); walk(st.then); walk(st.else); } };
    if (c) { walk(c.talk); for (const t of c.talks || []) { walk(t.talk); for (const q of condsOf(t)) if (q.flag && !/^(IsGet\.|.*_Exp$)/.test(q.flag)) out.add(q.flag); } for (const pt of c.parts || []) walk(pt && pt.talk); for (const e of c.edits || []) walk(e.steps); }
    return [...out];
  };
  const newFlag = () => { const have = new Set(myFlags()); const stem = String((charOf() && (charOf().name || charOf().id)) || "Person").replace(/[^A-Za-z0-9]+/g, ""); let i = 1; while (have.has(`Mk_${stem}_${i}`)) i++; return `Mk_${stem}_${i}`; };
  const KINDS = [
    ["say", "Box", "Message box", () => ({ say: "..." })],
    ["ask", "Question", "Link picks an answer", () => ({ say: "What do you say?", choice: [{ label: "Yes", then: [] }, { label: "No", then: [] }] })],
    ["flag", "Set a flag", "Remember something", () => ({ setFlag: newFlag(), value: true })],
    ["if", "Check a flag", "Split by a flag", () => ({ ifFlag: myFlags()[0] || newFlag(), then: [], else: [] })],
    ["give", "Give an item", "Hand Link an item", () => ({ give: "Obj_Rupee_Blue" })],
    ["play", "Animation", "Plays between boxes", () => ({ play: "" })],
    ["goto", "Go to section", "Continues there, never returns", () => ({ goto: ((charOf() && charOf().parts) || [])[0] ? charOf().parts[0].name : "" })],
    ["stop", "End the talk", "Closes the box", () => ({ end: true })],
  ];
  const GAME_KINDS = ["say", "ask", "flag", "if"];      // (in a game person's talk: no Give, their talk row would need its sub-flow list changed: oot/gametalk.py)
  const LABEL = { say: "Add a box", ask: "Add a question", flag: "Add a flag", if: "Add flag check", give: "Add a gift", play: "Add an animation", goto: "Go to section", stop: "End the talk" };
  // every list of steps of the person, nested ones too (the talk, the talks for later, the parts)
  const eachList = (c, fn) => {
    const walk = (L) => { if (!Array.isArray(L)) return; fn(L); for (const st of L) { if (!st) continue; for (const a of st.choice || []) walk(a && a.then); walk(st.then); walk(st.else); } };
    walk(c.talk); for (const t of c.talks || []) walk(t && t.talk); for (const pt of c.parts || []) walk(pt && pt.talk);
  };
  const newPartName = (c) => { const have = new Set((c.parts || []).map((x) => partKey(x.name))); let i = 1; while (have.has(partKey(`Section ${i}`))) i++; return `Section ${i}`; };
  // a new part (a tree of its own), with one box; `then(name)` after
  function addPart(then) {
    const c = charOf();
    if (!c) return;
    if ((c.parts || []).length >= PARTS_MAX) { toast(`At most ${PARTS_MAX} sections.`); return; }
    const name = newPartName(c), k = (c.parts || []).length;
    // (made on its own, it shows on the Overview; made by a Goes on to, it shows beside it in this tab)
    write("Add a section", (x) => { x.parts = (x.parts || []).concat([{ name, talk: [{ say: "..." }] }]); if (then) then(x, name); }, () => { if (!then && kept.tab !== "all") { kept.tab = "all"; fitted = false; } sel = `p${k}|start`; });
  }
  // a new talk, asked first (the highest priority), with no checks yet and one box
  function addTalk() {
    const c = charOf();
    if (!c) return;
    if ((c.talks || []).length >= 8) { toast("At most 8 extra talks."); return; }
    const have = new Set((c.talks || []).map((t) => partKey(t.name))), s = (c.talks || []).length + 1;
    let i = s + 1;
    while (have.has(partKey(`Talk ${i}`))) i++;
    const top = Math.max(0, ...(c.talks || []).map((t, j) => prioOf(t, j)));
    write("Add a talk", (x) => { x.talks = (x.talks || []).concat([{ name: `Talk ${i}`, priority: top + 1, all: [], talk: [{ say: "..." }] }]); delete x.says; }, () => { if (kept.tab !== "all") { kept.tab = "all"; fitted = false; } sel = `${s}|start`; });      // (shown on the Overview, in the order the talks are asked)
  }
  function insert(ins, kind) {
    const k = KINDS.find((x) => x[0] === kind);
    if (!k) return;
    const step = k[3]();
    if (ins.g) {      // (an arrow of the game's talk with no steps of yours yet: a list of its own there)
      const at = charOf() ? charOf().edits.length : 0;
      write(LABEL[kind], (c) => { c.edits.push({ at: ins.g, steps: [step] }); }, () => { sel = `${at}|0`; });
      if (kind === "say" || kind === "ask") setTimeout(() => { if (inspEditor && inspEditor.refocus) { inspEditor.refocus(); if (inspEditor.speech) inspEditor.speech.select(0, inspEditor.speech.raw.length); } }, 30);
      return;
    }
    if (kind === "if") {      // (what follows goes into its "Is not set" way: the talk as it was, said until the flag is set; "Is set" starts empty, a tree of its own)
      write(LABEL[kind], (c) => { const L = listAt(c, ins.sp, ins.list); step.else = L.splice(ins.i); L.push(step); }, () => {
        const pre = `${ins.sp}|` + (ins.list.length ? pathKey(ins.list) + "/" : ""), next = {};
        for (const [k, v] of Object.entries(kept.offs)) { const m = k.startsWith(pre) ? /^(\d+)(.*)$/.exec(k.slice(pre.length)) : null; next[m && +m[1] >= ins.i ? `${pre}${ins.i}/e/${+m[1] - ins.i}${m[2]}` : k] = v; }
        kept.offs = next; save();
        sel = `${ins.sp}|${pathKey(ins.list.concat(ins.i))}`;
      });
      return;
    }
    write(LABEL[kind], (c) => {
      if (kind === "goto" && !step.goto) {
        if ((c.parts || []).length >= PARTS_MAX) throw new Error(`At most ${PARTS_MAX} sections.`);
        step.goto = newPartName(c); c.parts = (c.parts || []).concat([{ name: step.goto, talk: [{ say: "..." }] }]);
      }
      listAt(c, ins.sp, ins.list).splice(ins.i, 0, step);
    }, () => {
      remap(ins.sp, ins.list, (n) => (n >= ins.i ? n + 1 : n));
      sel = `${ins.sp}|${pathKey(ins.list.concat(ins.i))}`;
    });
    if (kind === "say" || kind === "ask") setTimeout(() => { if (inspEditor && inspEditor.refocus) { inspEditor.refocus(); if (inspEditor.speech) inspEditor.speech.select(0, inspEditor.speech.raw.length); } }, 30);
  }
  function openMenu(anchor, ins) {
    closeMenu();
    menu = h("div.dg-menu", { role: "menu", "data-k": "dg-menu" }, ...KINDS.filter(([kind]) => mine || GAME_KINDS.includes(kind)).map(([kind, name, title]) => h("button.dg-mi", { type: "button", role: "menuitem", title, "data-kind": kind,
      onclick: (e) => { e.stopPropagation(); closeMenu(); insert(ins, kind); } }, icon(kind), h("span", name))));
    const r = anchor.getBoundingClientRect(), host = el.getBoundingClientRect();
    menu.style.left = `${Math.max(4, r.left - host.left - 8)}px`;
    menu.style.top = `${r.bottom - host.top + 4}px`;
    el.append(menu);
    const mr = menu.getBoundingClientRect();
    if (mr.bottom > host.bottom - 4) menu.style.top = `${Math.max(4, r.top - host.top - mr.height - 4)}px`;
    if (mr.right > host.right - 4) menu.style.left = `${Math.max(4, host.width - mr.width - 8)}px`;
  }
  function closeMenu() { if (menu) { menu.remove(); menu = null; } }
  const outside = (e) => { if (menu && !menu.contains(e.target) && !(e.target.closest && e.target.closest(".dg-plus, .dg-addafter"))) closeMenu(); };
  addEventListener("pointerdown", outside, true);
  function removeStep(ref) {
    const c = charOf();
    const L = c ? peek(c, ref.sp, ref.list) : null;
    if (!L) return;
    if (mine && typeof ref.sp === "string" && ref.list.length === 0 && L.length <= 1) { toast("A section needs one step."); return; }
    if (mine && typeof ref.sp === "number" && ref.list.length === 0 && !L.some((st, i) => i !== ref.i && (isSay(st) || "ifFlag" in st || "goto" in st))) { toast("A talk needs one box."); return; }
    write("Remove a step", (x) => { listAt(x, ref.sp, ref.list).splice(ref.i, 1); }, () => { remap(ref.sp, ref.list, (n) => (n === ref.i ? null : n > ref.i ? n - 1 : n)); sel = null; });
  }
  function moveStep(ref, d) {
    const c = charOf(), L = c ? peek(c, ref.sp, ref.list) : null, j = ref.i + d;
    if (!L || j < 0 || j >= L.length) return;
    write(d < 0 ? "Move step up" : "Move step down", (x) => { const M = listAt(x, ref.sp, ref.list); const [s] = M.splice(ref.i, 1); M.splice(j, 0, s); },
      () => { remap(ref.sp, ref.list, (n) => (n === ref.i ? j : n === j ? ref.i : n)); sel = `${ref.sp}|${pathKey(ref.list.concat(j))}`; });
  }
  const setStep = (ref, label, fn) => write(label, (c) => { const L = listAt(c, ref.sp, ref.list); fn(L[ref.i], L); });

  // ---- the panel under the canvas: the picked node
  const field = (name, ...ctl) => h("label.dg-field", h("span.dg-fname", name), ...ctl);
  const hint = (t) => h("div.dg-hint", t);
  function inspHead(n, title, sub, tools = []) {
    return h("div.dg-ih", h("div.dg-ihrow", icon(n.kind === "start" ? (n.later ? "later" : n.part !== undefined ? "goto" : "start") : n.kind === "case" ? "if" : n.kind), h("span.dg-ititle", title), h("span.dg-grow"), ...tools.filter(Boolean)),
      sub ? h("div.dg-isub", sub) : null);
  }
  const tool = (name, title, fn, disabled = false) => h("button.z-btn.quiet.sm.dg-itool", { type: "button", title, "aria-label": title, "data-k": "dg-i-" + name, disabled: disabled || ro(), onclick: fn }, icon(name));
  function addAfter(ref) {
    const b = h("button.z-btn.sm.dg-addafter", { type: "button", "data-k": "dg-i-after", title: "", disabled: ro() }, icon("plus"), h("span", "Add After"));
    b.onclick = () => openMenu(b, { sp: ref.sp, list: ref.list, i: ref.i + 1 });
    return b;
  }
  const stepTools = (n) => {
    const c = charOf(), L = c ? peek(c, n.ref.sp, n.ref.list) : null;
    return [n.kind === "stop" || n.kind === "goto" ? null : addAfter(n.ref), tool("up", "Move up", () => moveStep(n.ref, -1), !L || n.ref.i <= 0), tool("down", "Move down", () => moveStep(n.ref, 1), !L || n.ref.i >= L.length - 1),
      tool("x", n.kind === "ask" ? "Remove question and answers" : n.kind === "if" ? "Remove check, both ways" : "Remove this step", () => removeStep(n.ref))];
  };
  // the game's speech box, to type in (speech.js), with the time savers of the words panel; `own`: a box of your own person (its animation is the node's)
  function speechBox({ text, who, anims = [], changed = false, onKeep, onBack, own = false }) {
    const box = speechEditor({ text, who, anims, changed, onKeep, onCancel: () => renderInspector(true), onBack, file: "EventFlowMsg/" });      // (talk: its colours)
    if (own) { const eff = box.querySelector('select[aria-label="Animation…"]'); if (eff) (eff.closest(".sp-pick") || eff).remove(); }
    inspEditor = box;
    return box;
  }
  let gestures = null;      // the animations the look can play while it talks: [{command, loops, usable}] (people.js has the same list)
  function animSelect(st, onPick) {
    const sel2 = h("select.z-input.dg-select", { "aria-label": "Animation", "data-k": "dg-anim", disabled: true }, h("option", { value: "" }, "No animation"));
    if (st.anim) sel2.append(h("option", { value: st.anim, selected: true }, animWords(st.anim)));
    const base = charOf() && charOf().base;
    if (!gestures || gestures.base !== base) gestures = { base, list: get("/api/animations?actor=" + encodeURIComponent(base || "")).then((r) =>
      ((r && r.commands) || []).filter((x) => (x.usable === "yes" || x.usable === "partly") && !/^Face_/.test(x.command)).sort((p, q) => (p.loops === "loop") - (q.loops === "loop") || animWords(p.command).localeCompare(animWords(q.command))), () => []) };
    gestures.list.then((list) => {
      if (!sel2.isConnected && !insp.contains(sel2)) return;
      sel2.replaceChildren(h("option", { value: "" }, "No animation"), ...list.map((x) => h("option", { value: x.command, selected: x.command === st.anim || null }, animWords(x.command) + (x.loops === "loop" ? " (keeps going)" : "") + (x.usable === "partly" ? " (partly)" : ""))));
      if (st.anim && !list.some((x) => x.command === st.anim)) sel2.append(h("option", { value: st.anim, selected: true }, animWords(st.anim)));
      sel2.disabled = ro();
    });
    sel2.onchange = () => onPick(sel2.value || null);
    return sel2;
  }
  let story = null;
  const storyList = () => (story = story || get("/api/story").then((r) => ({ beats: (r && r.beats) || [], items: (r && r.items) || [], gives: (r && r.gives) || [] }), () => { story = null; return { beats: [], items: [], gives: [] }; }));
  // a flag: typed (your own flags are offered), or one of the game's story flags
  function flagInput(value, onPick) {
    const id = "dg-flags-" + Math.random().toString(36).slice(2, 8);
    const list = h("datalist", { id });
    const inp = h("input.z-input", { type: "text", value: value || "", list: id, spellcheck: "false", "aria-label": "Flag", "data-k": "dg-flag", disabled: ro(), placeholder: "A flag name" });
    const theirs = [...new Set([...g.nodes.values()].filter((n) => n.game && n.flag).map((n) => n.flag))].filter((f) => !myFlags().includes(f));
    const fill = (l) => list.replaceChildren(...myFlags().map((f) => h("option", { value: f }, "Yours")), ...theirs.map((f) => h("option", { value: f }, `In their talk: ${flagText(f)}`)), ...l.beats.map((b) => h("option", { value: b.flag }, b.label)), ...l.items.map((b) => h("option", { value: b.flag }, b.label)));
    fill({ beats: [], items: [] });
    storyList().then(fill);
    inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") inp.blur(); };
    inp.onchange = () => { const v = inp.value.trim(); if (v && v !== value) onPick(v); };
    return h("span.dg-flagin", inp, list);
  }
  const flagNote = (f) => (/^(IsGet\.|HaveTalked|.*_Exp$)/.test(f || "") || (story && false)) ? "Game flag, can change the story" :
    "Your flag, saved with the game";

  function renderInspector(force = false) {
    if (!force && inspEditor && inspEditor.isConnected && inspEditor.contains(document.activeElement) && inspFor === sel) return;
    inspEditor = null;
    inspFor = sel;
    const n = sel ? g.nodes.get(sel) : null;
    insp.replaceChildren(...(n ? (mine ? mineInsp(n) : n.ref ? (unlocked ? mineInsp(n) : shutInsp(n)) : gameInsp(n)) : [h("div.dg-empty", icon("say", "big"),
      h("div", mine ? "Click a node to change it" : "Click a box to change it"))]));
  }
  function mineInsp(n) {
    const c = charOf();
    if (!c) return [hint("This person is gone.")];
    const who = c.name || animWords(String(c.base || "").replace(/^Npc_/, ""));
    if (n.kind === "pick") {
      const more = h("button.z-btn.sm", { type: "button", "data-k": "dg-i-later", disabled: ro() || (c.talks || []).length >= 8, onclick: () => addTalk() }, icon("later"), h("span", "New Talk"));
      return [inspHead({ kind: "start" }, "Link talks to them", "Highest priority that fits is said"), h("div.dg-row", more)];
    }
    if (n.kind === "start") {
      const open = n.shut ? h("button.z-btn.sm", { type: "button", "data-k": "dg-i-open", onclick: () => openTab(n.id) }, icon("sub"), h("span", "Open")) : null;
      if (n.part !== undefined) return partInsp(n, c, open);
      if (n.sp === 0) {
        const more = h("button.z-btn.sm", { type: "button", "data-k": "dg-i-later", disabled: ro() || (c.talks || []).length >= 8, title: "Talk with own checks" }, icon("later"), h("span", "New Talk"));
        more.onclick = () => addTalk();
        const part = h("button.z-btn.sm", { type: "button", "data-k": "dg-i-part", disabled: ro() || (c.parts || []).length >= PARTS_MAX, title: "A separate tree" }, icon("goto"), h("span", "New Section"));
        part.onclick = () => addPart();
        return [inspHead(n, "Usual talk", (c.talks || []).length ? "Said when no other talk fits" : "What they say to Link"),
          h("div.dg-row", open, more, part), hint("First time only? Use New Talk.")].filter(Boolean);
      }
      return talkInsp(n, c, open);
    }
    if (n.kind === "end") {
      const b = h("button.z-btn.sm", { type: "button", "data-k": "dg-i-end", disabled: ro() }, icon("plus"), h("span", "Add Step"));
      b.onclick = () => openMenu(b, n.ins);
      const once = h("label.dg-check", h("input", { type: "checkbox", disabled: ro(), "data-k": "dg-once", onchange: (e) => { if (e.target.checked) write("Only once", (x) => { listAt(x, n.ins.sp, []).push({ end: true, once: true }); }); } }), h("span", "Only once"));
      return [inspHead(n, "End of talk", "The box closes, Link can move"), h("div.dg-row", b), once, hint(onceWords(n.sp))];
    }
    const st = stepOf(n.ref);
    if (!st) return [hint("This step is gone.")];
    const never = n.dead ? hint("Never said. An End comes first.") : null;
    if (n.kind === "stop") {
      const once = h("label.dg-check", h("input", { type: "checkbox", checked: st.once === true, disabled: ro(), "data-k": "dg-once", onchange: (e) => setStep(n.ref, "Only once", (s2) => { if (e.target.checked) s2.once = true; else delete s2.once; }) }), h("span", "Only once"));
      return [inspHead(n, "End the talk", "The box closes, Link can move", stepTools(n)), once, hint(onceWords(n.ref.sp)), never].filter(Boolean);
    }
    if (n.kind === "goto") {
      const parts = c.parts || [];
      const pick = h("select.z-input.dg-select", { "data-k": "dg-goto", "aria-label": "Section", disabled: ro() },
        ...(parts.some((x) => partKey(x.name) === partKey(st.goto)) ? [] : [h("option", { value: st.goto || "", selected: true }, st.goto ? `${st.goto} (not there)` : "Pick a section…")]),
        ...parts.map((x) => h("option", { value: x.name, selected: partKey(x.name) === partKey(st.goto) || null }, x.name)),
        h("option", { value: "\u0000new" }, "A new section…"));
      pick.onchange = () => {
        if (pick.value === "\u0000new") addPart((x, name) => { const L = listAt(x, n.ref.sp, n.ref.list); L[n.ref.i].goto = name; });
        else setStep(n.ref, "Which section", (s2) => { s2.goto = pick.value; });
      };
      const to = [...whole.nodes.values()].find((x) => x.kind === "start" && x.part !== undefined && partKey(x.part) === partKey(st.goto));
      const show = to ? h("button.z-btn.sm", { type: "button", "data-k": "dg-i-show", onclick: () => openTab(to.id) }, icon("goto"), h("span", "Open That Section")) : null;
      return [inspHead(n, "Goes on to", "Continues there, never comes back", stepTools(n)),
        field("Section", pick), show ? h("div.dg-row", show) : null, never].filter(Boolean);
    }
    if (n.kind === "say") {
      const ed = speechBox({ text: st.say, who, own: true,
        onKeep: (v) => {      // (a New box made in the speech box is a box of its own: each box can have its own animation)
          const parts = String(v).split("{0.4}").map((x) => x.replace(/^\n+|\n+$/g, "")).filter((x) => x.replace(/\{[^{}]*\}/g, "").trim());
          if (!parts.length) { toast("A box needs some words."); return false; }
          return write("What they say", (x) => { const L = listAt(x, n.ref.sp, n.ref.list); const old = L[n.ref.i]; L.splice(n.ref.i, 1, ...parts.map((say, k) => (k === 0 && old.anim ? { say, anim: old.anim } : { say }))); },
            () => { if (parts.length > 1) remap(n.ref.sp, n.ref.list, (k) => (k > n.ref.i ? k + parts.length - 1 : k)); });
        } });
      return [inspHead(n, "Message box", "Select words to colour them", stepTools(n)), ed,
        field("While it shows", animSelect(st, (a) => setStep(n.ref, "Box animation", (s2) => { if (a) s2.anim = a; else delete s2.anim; })))];
    }
    if (n.kind === "ask") {
      const ed = speechBox({ text: st.say, who, own: true, onKeep: (v) => (plain(v) ? setStep(n.ref, "The question", (s2) => { s2.say = v; }) : (toast("A question needs some words."), false)) });
      const rows = st.choice.map((a, j) => {
        const inp = h("input.z-input", { type: "text", value: a.label || "", maxLength: 60, spellcheck: "true", disabled: ro(), "aria-label": `Answer ${j + 1}`, "data-k": "dg-answer" });
        inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") inp.blur(); };
        inp.onchange = () => { const v = inp.value.trim(); if (!v) { inp.value = a.label || ""; toast("An answer needs some words."); return; } setStep(n.ref, "An answer's words", (s2) => { s2.choice[j].label = v; }); };
        return h("div.dg-ans", h("span.dg-ansn", String(j + 1)), inp, tool("x", "Remove answer and steps", () => dropAnswer(n, j), st.choice.length <= ANSWERS_MIN));
      });
      const more = h("button.z-btn.quiet.sm", { type: "button", "data-k": "dg-i-answer", disabled: ro() || st.choice.length >= ANSWERS_MAX, title: "Up to four answers" }, icon("plus"), h("span", "Answer"));
      more.onclick = () => setStep(n.ref, "Add an answer", (s2) => { s2.choice.push({ label: "Maybe", then: [] }); });
      return [inspHead(n, "Question", "Each answer leads its own way", stepTools(n)), ed,
        field("While it shows", animSelect(st, (a) => setStep(n.ref, "Question animation", (s2) => { if (a) s2.anim = a; else delete s2.anim; }))),
        h("div.dg-sec", h("span.dg-fname", "Answers"), h("span.dg-grow"), more), ...rows];
    }
    if (n.kind === "answer") {
      const a = st.choice && st.choice[n.j];
      if (!a) return [hint("This answer is gone.")];
      const inp = h("input.z-input", { type: "text", value: a.label || "", maxLength: 60, disabled: ro(), "aria-label": "The answer's words", "data-k": "dg-answer" });
      inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") inp.blur(); };
      inp.onchange = () => { const v = inp.value.trim(); if (v) setStep(n.ref, "An answer's words", (s2) => { s2.choice[n.j].label = v; }); };
      const move = (d) => setStep(n.ref, "Move an answer", (s2) => { const [x] = s2.choice.splice(n.j, 1); s2.choice.splice(n.j + d, 0, x); });
      const first = h("button.z-btn.sm", { type: "button", "data-k": "dg-i-branch", disabled: ro() }, icon("plus"), h("span", "Add Step"));
      first.onclick = () => openMenu(first, { sp: n.ref.sp, list: n.ref.list.concat(n.ref.i, "choice", n.j, "then"), i: 0 });
      return [inspHead(n, `Answer ${n.j + 1}`, "Its steps are under it",
        [tool("left", "Move left", () => move(-1), n.j <= 0), tool("right", "Move right", () => move(1), n.j >= st.choice.length - 1),
          tool("x", "Remove answer and steps", () => dropAnswer({ ref: n.ref }, n.j), st.choice.length <= ANSWERS_MIN)]),
      field("Words", inp), h("div.dg-row", first)];
    }
    if (n.kind === "case") {
      const b = h("button.z-btn.sm", { type: "button", "data-k": "dg-i-branch", disabled: ro() }, icon("plus"), h("span", "Add Step"));
      b.onclick = () => openMenu(b, { sp: n.ref.sp, list: n.ref.list.concat(n.ref.i, n.yes ? "then" : "else"), i: 0 });
      return [inspHead(n, n.yes ? "Flag set" : "Flag not set", "No End? It joins back below."), h("div.dg-row", b)];
    }
    if (n.kind === "flag") {
      const val = h("div.z-seg.dg-seg", { role: "group", "aria-label": "Set it" }, ...[["On", true], ["Off", false]].map(([w, v]) =>
        h("button" + ((st.value !== false) === v ? ".on" : ""), { type: "button", disabled: ro(), "aria-pressed": String((st.value !== false) === v), onclick: () => setStep(n.ref, "Flag on/off", (s2) => { s2.value = v; }) }, w)));
      return [inspHead(n, "Set a flag", "Other talks can check it", stepTools(n)),
        field("Flag", flagInput(st.setFlag, (v) => setStep(n.ref, "Which flag", (s2) => { s2.setFlag = v; }))), field("Set it", val), hint(flagNote(st.setFlag))];
    }
    if (n.kind === "if") {
      // (the steps after the Check, in its own list: taken into its "Is not set" way, so the two ways are two trees and never join)
      const L = peek(c, n.ref.sp, n.ref.list) || [], after = L.length - n.ref.i - 1;
      const split = after > 0 ? h("button.z-btn.sm", { type: "button", "data-k": "dg-i-split", disabled: ro(), title: "Into Is not set" },
        icon("if"), h("span", `Move ${after} Below`)) : null;
      if (split) split.onclick = () => write("Split at Check", (x) => { const M = listAt(x, n.ref.sp, n.ref.list); const rest = M.splice(n.ref.i + 1); const ck = M[n.ref.i]; ck.else = (ck.else || []).concat(rest); }, () => {
        const pre = `${n.ref.sp}|` + (n.ref.list.length ? pathKey(n.ref.list) + "/" : ""), next = {};
        for (const [k, v] of Object.entries(kept.offs)) { const m = k.startsWith(pre) ? /^(\d+)(.*)$/.exec(k.slice(pre.length)) : null; next[m && +m[1] > n.ref.i ? `${pre}${n.ref.i}/e/${+m[1] - n.ref.i - 1}${m[2]}` : k] = v; }
        kept.offs = next; save();
      });
      return [inspHead(n, "Check a flag", "Splits the talk by a flag", stepTools(n)),
        field("Flag", flagInput(st.ifFlag, (v) => setStep(n.ref, "Which flag", (s2) => { s2.ifFlag = v; }))), split ? h("div.dg-row", split) : null, hint(flagNote(st.ifFlag))].filter(Boolean);
    }
    if (n.kind === "give") {
      const pick = h("select.z-input.dg-select", { "data-k": "dg-give", "aria-label": "Item", disabled: true }, h("option", { value: st.give }, itemWords(st.give)));
      storyList().then((l) => {
        if (!l.gives.length) return;
        pick.replaceChildren(...l.gives.map((x) => h("option", { value: x.actor, selected: x.actor === st.give || null }, x.label)));
        if (!l.gives.some((x) => x.actor === st.give)) pick.prepend(h("option", { value: st.give, selected: true }, itemWords(st.give)));
        pick.disabled = ro();
      });
      pick.onchange = () => setStep(n.ref, "Which item", (s2) => { s2.give = pick.value; });
      // ONLY ONCE (a design decision, 2026-11-16: a give can be one time only): a saved flag of this person and item (oot/npc.py talk_flags)
      const once = mine ? h("label.dg-check", h("input", { type: "checkbox", checked: st.once === true, disabled: ro(), "data-k": "dg-give-once",
        onchange: (e) => setStep(n.ref, "Only once", (s2) => { if (e.target.checked) s2.once = true; else delete s2.once; }) }), h("span", "Only once")) : null;
      return [inspHead(n, "Give an item", "With the game's get animation", stepTools(n)), field("Item", pick), once,
        once ? hint("Given once, then skipped") : null,
        hint("Untested")].filter(Boolean);
    }
    if (n.kind === "play") {
      const wait = h("label.dg-check", h("input", { type: "checkbox", checked: !!st.wait, disabled: ro(), "data-k": "dg-wait", onchange: (e) => setStep(n.ref, "Wait for animation", (s2) => { if (e.target.checked) s2.wait = true; else delete s2.wait; }) }), h("span", "Talk waits"));
      return [inspHead(n, "Animation", "Plays between boxes", stepTools(n)), field("Plays", animSelect({ anim: st.play }, (a) => { if (a) setStep(n.ref, "Which animation", (s2) => { s2.play = a; }); })), wait];
    }
    return [inspHead(n, "A step", null, stepTools(n)), hint("Unknown kind of step")];
  }
  const onceWords = (sp) => (sp === 0 ? "Usual talk is said only once" :
    typeof sp === "number" ? "This talk is said only once" :
      "This section is said only once");
  function talkInsp(n, c, open) {
    const s = n.sp, t = (c.talks || [])[s - 1];
    if (!t) return [hint("This talk is gone.")];
    const name = h("input.z-input", { type: "text", value: talkName(n), maxLength: 31, spellcheck: "false", disabled: ro(), "aria-label": "The talk's name", "data-k": "dg-talk-name" });
    name.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") name.blur(); };
    name.onchange = () => {
      const v = name.value.trim().replace(/\s+/g, " ");
      if (!PART_NAME.test(v)) { name.value = talkName(n); toast("Use letters, digits, spaces. Start with a letter."); return; }
      if ((c.talks || []).some((x, j) => j !== s - 1 && partKey(x.name) === partKey(v))) { name.value = talkName(n); toast(`There is a talk called ${v} already.`); return; }
      write("Rename a talk", (x) => { x.talks[s - 1].name = v; });
    };
    const prio = h("input.z-input.dg-num", { type: "number", step: "1", value: String(prioOf(t, s - 1)), disabled: ro(), "aria-label": "Priority", "data-k": "dg-prio" });
    prio.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") prio.blur(); };
    prio.onchange = () => { const v = Math.round(+prio.value); if (!Number.isFinite(v)) { prio.value = String(prioOf(t, s - 1)); return; } write("A talk's priority", (x) => { x.talks[s - 1].priority = v; }); };
    const setConds = (label, fn) => write(label, (x) => { const T = x.talks[s - 1], L = condsOf(T).map((q) => ({ ...q })); fn(L); T.all = L; delete T.when; });
    const rows = condsOf(t).map((cd, j) => {
      const seg = h("div.z-seg.dg-seg", { role: "group", "aria-label": "Set or not" }, ...[["Is set", false], ["Is not set", true]].map(([w, v]) =>
        h("button" + (!!cd.not === v ? ".on" : ""), { type: "button", disabled: ro(), "aria-pressed": String(!!cd.not === v), onclick: () => setConds("Talk check", (L) => { if (v) L[j].not = true; else delete L[j].not; }) }, w)));
      const words = h("span.dg-condw", (cd.not ? "Not: " : "") + flagText(cd.flag));      // (in words; the game's own name is in the box)
      storyList().then((l) => { const r = [...l.beats, ...l.items].find((x) => x.flag === cd.flag && !x.not); if (r) words.textContent = (cd.not ? "Not: " : "") + r.label; });
      return h("div.dg-cond", { "data-k": "dg-cond" }, flagInput(cd.flag, (v) => setConds("Talk check", (L) => { L[j].flag = v; })), seg,
        tool("x", "Take this check away", () => setConds("Remove a check", (L) => { L.splice(j, 1); })), words);
    });
    const add = h("button.z-btn.quiet.sm", { type: "button", "data-k": "dg-i-cond", disabled: ro() || condsOf(t).length >= 6, title: "All checks must hold" }, icon("plus"), h("span", "Check"));
    add.onclick = () => storyList().then((l) => { const f = myFlags()[0] || (l.beats[0] && l.beats[0].flag); if (!f) { toast("No flag to check yet."); return; } setConds("Add a check", (L) => { L.push({ flag: f }); }); });
    const asked = n.order + 1, of = n.of;
    return [inspHead(n, talkName(n), `Asked ${ordinal(asked)} of ${of}`, [tool("x", "Delete this talk", () => dropTalk(s))]),
      open ? h("div.dg-row", open) : null,
      field("Name", name), field("Priority", prio), hint("Higher priority is asked first"),
      h("div.dg-sec", h("span.dg-fname", "Checks"), h("span.dg-grow"), add), ...rows,
      !rows.length ? hint(n.once ? "No checks. Said only once." : "No checks: later talks never play") : null].filter(Boolean);
  }
  function dropTalk(s) {
    const c = charOf(), t = c && (c.talks || [])[s - 1];
    if (!t) return;
    if (!window.confirm(`Delete the talk ${t.name || "Talk " + s} and its steps?`)) return;
    write("Delete a talk", (x) => { x.talks.splice(s - 1, 1); if (!x.talks.length) delete x.talks; }, () => {
      const next = {};
      for (const [k, v] of Object.entries(kept.offs)) { const m = /^(o:)?(\d+)\|(.*)$/.exec(k); const q = m ? +m[2] : -1; if (q === s) continue; next[q > s ? `${m[1] || ""}${q - 1}|${m[3]}` : k] = v; }
      kept.offs = next;
      remapTabs((p, q) => (p ? q : q === s ? null : q > s ? q - 1 : q));
      sel = null;
    });
  }
  function dropPart(k) {
    const c = charOf(), pt = c && (c.parts || [])[k];
    if (!pt) return;
    let u = 0;
    eachList(c, (L) => { for (const st of L) if (st && "goto" in st && partKey(st.goto) === partKey(pt.name)) u++; });
    const old = partKey(pt.name);
    if (!window.confirm(`Delete the section ${pt.name} and its steps?` + (u ? ` ${u} Goes on to lead${u === 1 ? "s" : ""} to it.` : "") + "")) return;
    write("Delete a section", (x) => {
      eachList(x, (L) => { for (let i = 0; i < L.length; i++) if (L[i] && "goto" in L[i] && partKey(L[i].goto) === old) L[i] = { end: true }; });
      x.parts.splice(k, 1); if (!x.parts.length) delete x.parts;
    }, () => {
      const next = {};
      for (const [key, v] of Object.entries(kept.offs)) { const m = /^(o:)?p(\d+)\|(.*)$/.exec(key); const q = m ? +m[2] : -1; if (q === k) continue; next[q > k ? `${m[1] || ""}p${q - 1}|${m[3]}` : key] = v; }
      kept.offs = next;
      remapTabs((p, q) => (!p ? q : q === k ? null : q > k ? q - 1 : q));
      sel = null;
    });
  }
  function partInsp(n, c, open) {
    const k = +String(n.sp).slice(1), pt = (c.parts || [])[k];
    if (!pt) return [hint("This section is gone.")];
    const uses = () => { let u = 0; eachList(c, (L) => { for (const st of L) if (st && "goto" in st && partKey(st.goto) === partKey(pt.name)) u++; }); return u; };
    const inp = h("input.z-input", { type: "text", value: pt.name || "", maxLength: 31, spellcheck: "false", disabled: ro(), "aria-label": "The section's name", "data-k": "dg-part-name" });
    inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") inp.blur(); };
    inp.onchange = () => {
      const v = inp.value.trim().replace(/\s+/g, " ");
      if (v === pt.name) return;
      if (!PART_NAME.test(v)) { inp.value = pt.name; toast("Use letters, digits, spaces. Start with a letter."); return; }
      if ((c.parts || []).some((x, j) => j !== k && partKey(x.name) === partKey(v))) { inp.value = pt.name; toast(`There is a section called ${v} already.`); return; }
      const old = partKey(pt.name);
      write("Rename a section", (x) => { x.parts[k].name = v; eachList(x, (L) => { for (const st of L) if (st && "goto" in st && partKey(st.goto) === old) st.goto = v; }); });
    };
    const u = uses();
    return [inspHead(n, "A section", "Reached by Goes on to", [tool("x", "Delete this section", () => dropPart(k))]),
      open ? h("div.dg-row", open) : null,
      field("Name", inp), hint(u ? `${u} Goes on to lead${u === 1 ? "s" : ""} here.` : "Nothing goes on to it yet")].filter(Boolean);
  }
  function dropAnswer(n, j) {
    const st = stepOf(n.ref);
    if (!st || st.choice.length <= ANSWERS_MIN) return;
    write("Remove an answer", (x) => { listAt(x, n.ref.sp, n.ref.list)[n.ref.i].choice.splice(j, 1); }, () => {
      const pre = `${n.ref.sp}|${pathKey(n.ref.list.concat(n.ref.i))}/`, next = {};
      for (const [k, v] of Object.entries(kept.offs)) {
        if (!k.startsWith(pre)) { next[k] = v; continue; }
        const m = /^([ac])(\d+)(.*)$/.exec(k.slice(pre.length));
        if (!m) { next[k] = v; continue; }
        const q = +m[2];
        if (q === j) continue;
        next[pre + m[1] + (q > j ? q - 1 : q) + m[3]] = v;
      }
      kept.offs = next; save();
      sel = `${n.ref.sp}|${pathKey(n.ref.list.concat(n.ref.i))}`;
    });
  }
  // a step of yours in a game person's talk, while the padlock is shut
  function shutInsp(n) {
    return [inspHead(n, "Your step", "Unlock to change it"),
      lockBtn ? h("div.dg-row", h("button.z-btn.sm", { type: "button", "data-k": "dg-i-unlock", onclick: () => lockBtn.click() }, icon("unlock"), h("span", "Unlock"))) : null].filter(Boolean);
  }
  function gameInsp(n) {
    const w = o.word;
    const who = (src && src.who) || "";
    if ((n.kind === "say" || n.kind === "ask" || (n.kind === "answer" && n.label)) && w) {
      const changed = w.changed(n.file, n.label);
      const ed = speechBox({ text: w.now(n.file, n.label, n.text), who: n.kind === "answer" ? "" : n.speaker ? n.speaker.replace(/_/g, " ") : who,
        anims: o.anims ? o.anims(n.file) : [], changed,
        onKeep: (v) => { try { forceInsp = true; w.set(n.file, n.label, v, n.text); refresh(); return true; } catch (e) { forceInsp = false; toast(String((e && e.message) || e), "error"); return false; } },
        onBack: () => { try { forceInsp = true; w.back(n.file, n.label); refresh(); } catch (e) { forceInsp = false; toast(String((e && e.message) || e), "error"); } } });
      const title = n.kind === "ask" ? "Question" : n.kind === "answer" ? `Answer ${n.j + 1}` : "Message box";
      return [inspHead(n, title, changed ? "Changed by you" : "The game's own words",
        unlocked && n.kind !== "answer" ? [h("span.dg-wip", { title: "Steps of your own are not yet tried in the game" }, icon("warn"), "New")] : []), ed,
        unlocked ? hint("Safety off: + adds your steps") : null].filter(Boolean);
    }
    if (n.kind === "goto") {
      const target = [...whole.nodes.values()].find((x) => x.kind === "start" && x.entry === n.entry);
      const b = target ? h("button.z-btn.sm", { type: "button", onclick: () => openTab(target.id) }, icon("goto"), h("span", "Open That Section")) : null;
      return [inspHead(n, "Goes on to", n.other ? `${n.other}: ${n.entry}` : n.entry), b ? h("div.dg-row", b) : null].filter(Boolean);
    }
    if (n.kind === "flag") return [inspHead(n, "Sets a flag", n.flag), hint(`Turns it ${n.value ? "on" : "off"}`)];
    if (n.kind === "if") {
      const ps = checkParams(n.params);
      return [inspHead(n, n.flag ? "Checks a flag" : `Checks: ${tidyName(n.query)}`, n.query),
        n.flag ? field("Flag", h("code.dg-code", n.flag)) : null,
        ...ps.map(([k, v]) => field(k, h("code.dg-code", String(v)))),
        hint("The game's own check")].filter(Boolean);
    }
    if (n.kind === "start") return [inspHead(n, n.rest ? n.title || "Other lines" : n.entry.replace(/_/g, " "), n.rest ? (n.tip ? `${TIP_KIND[n.tip]}: Navi's tips` : "Lines not in the talk") : n.starts ? "Where the talk starts" : "A section of the talk"),
      n.shut ? h("div.dg-row", h("button.z-btn.sm", { type: "button", "data-k": "dg-i-open", onclick: () => openTab(n.id) }, icon("sub"), h("span", "Open"))) : null].filter(Boolean);
    if (n.kind === "case") return [inspHead(n, n.text, n.value !== undefined ? `The check answers ${n.value}` : null)];
    return [inspHead(n, n.kind === "answer" ? "Answer" : "A step", n.text || null)];
  }

  // ---- the pointer: a node is picked and dragged; the empty canvas pans; the wheel zooms
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.button !== 1) return;
    const t = e.target;
    if (t.closest(".dg-plus, .dg-menu, button, input, select, textarea")) return;
    closeMenu();
    e.preventDefault();
    canvas.focus({ preventScroll: true });
    try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* (a synthetic press) */ }
    const node = e.button === 0 ? t.closest(".dg-node") : null, hit = e.button === 0 && !node ? t.closest(".dg-hit") : null;
    const before = JSON.stringify(kept.offs);
    drag = node ? { kind: "move", ids: [node.dataset.id], id: node.dataset.id, x0: e.clientX, y0: e.clientY, at: new Map([[node.dataset.id, (pos.get(node.dataset.id) || [0, 0]).slice()]]), moved: false, before }
      : { kind: "pan", x0: e.clientX, y0: e.clientY, at: pan().slice(), moved: false, hop: hit ? g.edges[+hit.getAttribute("data-e")] : null };
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x0, dy = e.clientY - drag.y0;
    if (!drag.moved && Math.hypot(dx, dy) < DRAG_PX) return;
    drag.moved = true;
    if (drag.kind === "pan") { fitView = false; setView([drag.at[0] + dx, drag.at[1] + dy], zoom()); return; }
    const z = zoom();
    for (const id of drag.ids) {
      const a = drag.at.get(id), p = [Math.round(a[0] + dx / z), Math.round(a[1] + dy / z)], e2 = els.get(id);
      pos.set(id, p);
      if (e2) { e2.style.left = `${p[0]}px`; e2.style.top = `${p[1]}px`; if (drag.ids.length === 1) e2.classList.add("dragging"); }
    }
    moveLines(new Set(drag.ids));
  });
  const up = (e) => {
    if (!drag) return;
    const d = drag;
    drag = null;
    try { canvas.releasePointerCapture(e.pointerId); } catch (err) { /* */ }
    if (d.kind === "move") {
      const e2 = els.get(d.id);
      if (e2) e2.classList.remove("dragging");
      if (d.moved) { for (const id of d.ids) { const a = auto.get(id) || [0, 0], p = pos.get(id); kept.offs[offKey(id)] = [p[0] - a[0], p[1] - a[1]]; } save(); movedStep(d.before); }
      else select(d.id);
    } else if (d.moved) save();
    else if (d.hop) hop(d.hop, e.clientX, e.clientY);
    else select(null);
  };
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);
  // a double click: a section's node opens its tab; a Goes on to opens the section it goes on to; any other node is picked with its box ready to type in
  const goesTo = (n) => (n && n.kind === "goto" ? (g.edges.find((x) => x.from === n.id && x.kind === "jump") || {}).to || null : null);
  const goOn = (to) => { if (home.get(to) && home.get(to) !== kept.tab) openTab(home.get(to)); else select(to, { show: true }); };
  // (the press holds the pointer on the canvas for a drag, so a real double click arrives on the canvas, not the node: the node is the one under the
  // pointer. Before, a double click on a node did not open it, only the Open button on the right did: a reported bug, 2026-11-18)
  canvas.addEventListener("dblclick", (e) => {
    const under = document.elementFromPoint(e.clientX, e.clientY);
    const node = e.target.closest(".dg-node") || (under && canvas.contains(under) ? under.closest(".dg-node") : null), n = node ? g.nodes.get(node.dataset.id) : null;
    if (!n) return;
    if (n.shut) openTab(n.id);
    else if (goesTo(n)) goOn(goesTo(n));
    else if (n.kind !== "pick") select(n.id, { focus: true });
  });
  // ---- the right-click menu (a design decision, 2026-11-16: add new nodes, delete nodes)
  function popMenu(x, y, items) {
    closeMenu();
    const rows = items.filter(Boolean).map((it) => (it.sep ? h("div.dg-msep") : it.head ? h("div.dg-mhead", it.head) :
      h("button.dg-mi", { type: "button", role: "menuitem", disabled: !!it.disabled, "data-k": it.k || "dg-ctx-item", onclick: (ev) => { ev.stopPropagation(); closeMenu(); it.run(); } }, icon(it.icon || "note"), h("span", it.label))));
    if (!rows.length) return;
    menu = h("div.dg-menu", { role: "menu", "data-k": "dg-ctx" }, ...rows);
    el.append(menu);
    const host = el.getBoundingClientRect(), mr = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(4, Math.min(x - host.left, host.width - mr.width - 6))}px`;
    menu.style.top = `${Math.max(4, Math.min(y - host.top, host.height - mr.height - 6))}px`;
  }
  const STEP_KINDS = ["say", "ask", "flag", "if", "give", "play", "note", "stop", "goto"];
  function menuFor(n) {
    const can = (mine || unlocked) && !ro(), items = [];
    const kinds = (ins, words) => { items.push({ head: words }); for (const [kind, name] of KINDS) if (mine || GAME_KINDS.includes(kind)) items.push({ label: name, icon: kind, k: "dg-ctx-" + kind, run: () => insert(ins, kind) }); };
    if (!n) {
      if (mine && !ro()) items.push({ label: "New Talk", icon: "later", k: "dg-ctx-talk", run: () => addTalk() }, { label: "New Section", icon: "sub", k: "dg-ctx-part", run: () => addPart() }, { sep: true });
      if (kept.tab !== "all") items.push({ label: "Overview", icon: "sub", k: "dg-ctx-overview", run: () => openTab("all") });
      items.push({ label: "Tidy", icon: "tidy", run: () => tidy() }, { label: "Fit", icon: "fit", run: () => fit() });
      return items;
    }
    const to = goesTo(n);
    if (to) items.push({ label: `Go to ${colName(whole.nodes.get(home.get(to) || to))}`, icon: "goto", k: "dg-ctx-go", run: () => goOn(to) });
    if (n.kind === "pick" && mine && !ro()) items.push({ label: "New Talk", icon: "later", k: "dg-ctx-talk", run: () => addTalk() });
    if (n.kind === "start" && n.shut) items.push({ label: `Open ${colName(n)}`, icon: "sub", k: "dg-ctx-open", run: () => openTab(n.id) });
    if (n.game && n.label && /^(say|ask|answer)$/.test(n.kind)) items.push({ label: "Change its words", icon: "say", k: "dg-ctx-words", run: () => select(n.id, { focus: true }) });
    if (can && n.ref && STEP_KINDS.includes(n.kind)) {
      const L = charOf() ? peek(charOf(), n.ref.sp, n.ref.list) : null;
      if (n.kind !== "stop" && n.kind !== "goto") kinds({ sp: n.ref.sp, list: n.ref.list, i: n.ref.i + 1 }, "Add after this");
      items.push({ sep: true }, { label: "Move up", icon: "up", disabled: !L || n.ref.i <= 0, run: () => moveStep(n.ref, -1) }, { label: "Move down", icon: "down", disabled: !L || n.ref.i >= L.length - 1, run: () => moveStep(n.ref, 1) },
        { label: "Delete", icon: "x", k: "dg-ctx-del", run: () => removeStep(n.ref) });
    } else if (can && n.ref && (n.kind === "answer" || n.kind === "case")) {
      kinds({ sp: n.ref.sp, list: n.ref.list.concat(n.ref.i, ...(n.kind === "answer" ? ["choice", n.j, "then"] : [n.yes ? "then" : "else"])), i: 0 }, "Add here");
      if (n.kind === "answer") items.push({ sep: true }, { label: "Delete this answer", icon: "x", run: () => dropAnswer(n, n.j) });
    } else if (can && mine && n.kind === "start" && !n.shut) kinds({ sp: n.sp, list: [], i: 0 }, "Add at start");
    else if (can && n.kind === "end" && n.ins) kinds(n.ins, "Add at end");
    if (can && mine && (n.kind === "stop" || n.kind === "give") && n.ref) {
      const st = stepOf(n.ref);
      items.push({ sep: true }, { label: st && st.once ? "Not only once" : "Only once", icon: "on", k: "dg-ctx-once", run: () => setStep(n.ref, "Only once", (s2) => { if (s2.once) delete s2.once; else s2.once = true; }) });
    }
    if (can && mine && n.kind === "start" && n.part !== undefined) items.push({ sep: true }, { label: "Delete this section", icon: "x", k: "dg-ctx-delsec", run: () => dropPart(+String(n.sp).slice(1)) });
    else if (can && mine && n.kind === "start" && typeof n.sp === "number" && n.sp > 0) items.push({ sep: true }, { label: "Delete this talk", icon: "x", k: "dg-ctx-delsec", run: () => dropTalk(n.sp) });
    return items;
  }
  canvas.addEventListener("contextmenu", (e) => {
    if (e.target.closest("input, textarea, select")) return;
    e.preventDefault();
    const nd = e.target.closest(".dg-node");
    const n = nd ? g.nodes.get(nd.dataset.id) : null;
    if (n) select(n.id);
    popMenu(e.clientX, e.clientY, menuFor(n || null));
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = canvas.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top, z0 = zoom();
    const z = Math.max(MIN_Z, Math.min(MAX_Z, z0 * Math.exp(-e.deltaY * 0.0015))), p = pan();
    fitView = false;
    setView([px - (px - p[0]) * z / z0, py - (py - p[1]) * z / z0], z);
    clearTimeout(wheelT); wheelT = setTimeout(save, 300);
  }, { passive: false });
  let wheelT = 0;
  canvas.addEventListener("keydown", (e) => {
    if (e.target !== canvas) return;
    // (the editor's own shortcuts, Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z / Ctrl+S, always reach it (Undo did not work here before, a reported bug, 2026-11-16); every
    // other key stays here, so a letter typed on the canvas never moves the camera behind it)
    if (keymap.match(e, ["undo", "redo", "save", "saveAs"])) return;      // (the user's keys for them: ../keymap.js)
    e.stopPropagation();
    if ((e.key === "f" || e.key === "F") && !e.ctrlKey && !e.metaKey) { e.preventDefault(); fit(); }
    else if (e.key === "Escape") { closeMenu(); select(null); }
    else if ((e.key === "Delete" || e.key === "Backspace") && (mine || unlocked) && sel) {
      e.preventDefault();
      const n = g.nodes.get(sel);
      if (n && n.ref && ["say", "ask", "flag", "if", "give", "play", "note", "stop", "goto"].includes(n.kind)) removeStep(n.ref);
      else if (n && n.kind === "answer" && n.ref) dropAnswer(n, n.j);
    } else if (e.key === "Enter" && sel) { e.preventDefault(); select(sel, { focus: true }); }
  });
  const ro2 = typeof ResizeObserver === "function" ? new ResizeObserver(() => { if (!canvas.clientWidth) return; if (!fitted) refresh(); else if (fitView) fit(); else cull(); }) : null;
  if (ro2) ro2.observe(canvas);

  return {
    el, refresh, select, fit, tidy, centre,
    get selected() { return sel; }, get graph() { return g; }, get positions() { return pos; }, get unlocked() { return unlocked; },
    insert, openMenu, keepTyped, step, menuFor, openTab, closeTab,
    get tab() { return kept.tab; }, get tabs() { return kept.tabs.slice(); },
    canStep: (kind) => (kind === "undo" ? mUndo : mRedo).length > 0,
    // a line of the game's (a search found it): its node picked and brought into view, its section's tab opened
    selectLine(file, label) { const n = [...whole.nodes.values()].find((x) => x.label === label && (!x.file || x.file === file)); return n ? select(n.id, { show: true }) : null; },
    get whole() { return whole; },
    get culled() { return culled; }, cull,
    dispose() { keepTyped(); closeMenu(); removeEventListener("pointerdown", outside, true); if (ro2) ro2.disconnect(); clearTimeout(wheelT); el.remove(); },
  };
}

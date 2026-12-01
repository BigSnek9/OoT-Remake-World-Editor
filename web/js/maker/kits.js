// YOUR OWN SECTIONS (a design decision, 2026-11-18). Kept in this browser (maker.kits), as plain data with no page: pieces.js reads it, maker/index.js's right-click menu and
// maker/kitlog.js's window change it.
//   moved    {pieceId: tabId}   a piece sent to one of the game's sections: it now sits there instead of its own (tabIdOf)
//   made     [{id, name}]       the sections you made, a tab each after the game's ("my:<id>")
//   inKit    {id: [pieceIds]}   what is in each of yours (a piece is added, not moved: it stays in its own section too, as Favourites)
//   log      [{n, at, kind, piece, name, from, to, sec, secName, pieces, undone}]   newest last, 300 at most
//            kind: "move" (from → to, a game section; null = its own), "add" / "remove" (sec), "make" / "rename" (from → to names) / "delete" (sec, pieces)
import { local } from "../state.js";

const KEY = "maker.kits", LOG_MAX = 300;
export const MY = "my:";
export const isMine = (tab) => typeof tab === "string" && tab.startsWith(MY);
const fresh = () => ({ v: 1, moved: {}, made: [], inKit: {}, log: [], next: 1 });
function read() {
  const s = local.get(KEY, null);
  if (!s || s.v !== 1) return fresh();
  const f = fresh();
  return {
    v: 1,
    moved: s.moved && typeof s.moved === "object" ? s.moved : f.moved,
    made: Array.isArray(s.made) ? s.made.filter((m) => m && m.id && m.name) : f.made,
    inKit: s.inKit && typeof s.inKit === "object" ? s.inKit : f.inKit,
    log: Array.isArray(s.log) ? s.log.slice(-LOG_MAX) : f.log,
    next: Number(s.next) > 0 ? Number(s.next) : 1,
  };
}
let st = read();
let movedAny = Object.keys(st.moved).length > 0;
const heard = new Set();
const save = () => { movedAny = Object.keys(st.moved).length > 0; local.set(KEY, st); for (const f of heard) { try { f(); } catch (e) { console.error(e); } } };
// (a change from here: the Pieces list repaints, the log window too)
export const onChange = (f) => { heard.add(f); return () => heard.delete(f); };

// ---- reading ----
export const movedTo = (id) => (movedAny ? st.moved[id] || null : null);
export const sections = () => st.made.map((m) => ({ id: MY + m.id, name: m.name, n: (st.inKit[m.id] || []).length }));
const own = (tab) => (isMine(tab) ? tab.slice(MY.length) : null);
export const sectionName = (tab) => { const m = st.made.find((x) => x.id === own(tab)); return m ? m.name : null; };
export const kitHas = (tab, pieceId) => { const l = st.inKit[own(tab)]; return !!l && l.includes(pieceId); };
export const kitList = (tab) => [...(st.inKit[own(tab)] || [])];
// the sets for one query (pieces.js: a tab's pieces looked up per piece)
export function kitSets() { const m = new Map(); for (const x of st.made) m.set(MY + x.id, new Set(st.inKit[x.id] || [])); return m; }
export const log = () => st.log.slice();

function note(e) {
  st.log.push({ n: st.next++, at: Date.now(), undone: false, ...e });
  if (st.log.length > LOG_MAX) st.log.splice(0, st.log.length - LOG_MAX);
}
const cleanName = (s) => String(s || "").replace(/\s+/g, " ").trim().slice(0, 40);

// ---- the changes, each logged (the doing part of each kept apart, so Undo and Redo use the same steps) ----
function setMoved(id, to) { if (to) st.moved[id] = to; else delete st.moved[id]; }
function kitAdd(sec, id) { const l = (st.inKit[sec] = st.inKit[sec] || []); if (!l.includes(id)) l.push(id); }
function kitDrop(sec, id) { const l = st.inKit[sec]; if (l) st.inKit[sec] = l.filter((x) => x !== id); }

// a piece to one of the game's sections (to: a tab id; its own section, or null: back home)
export function moveTo(piece, to, home) {
  const from = st.moved[piece.id] || null;
  const dest = to === home ? null : to || null;
  if (from === dest) return false;
  setMoved(piece.id, dest);
  note({ kind: "move", piece: piece.id, name: piece.name, from, to: dest, home: home || null });
  save();
  return true;
}
// a piece into one of yours (tab: "my:<id>")
export function addTo(piece, tab) {
  const sec = own(tab);
  if (!sec || !st.made.some((m) => m.id === sec) || kitHas(tab, piece.id)) return false;
  kitAdd(sec, piece.id);
  note({ kind: "add", piece: piece.id, name: piece.name, sec, secName: sectionName(tab) });
  save();
  return true;
}
export function removeFrom(piece, tab) {
  const sec = own(tab);
  if (!sec || !kitHas(tab, piece.id)) return false;
  kitDrop(sec, piece.id);
  note({ kind: "remove", piece: piece.id, name: piece.name, sec, secName: sectionName(tab) });
  save();
  return true;
}
// a new section of yours; its tab id ("my:<id>"), or null (no name)
export function make(name) {
  const nm = cleanName(name);
  if (!nm) return null;
  const id = "k" + Date.now().toString(36) + Math.random().toString(36).slice(2, 5);
  st.made.push({ id, name: nm });
  st.inKit[id] = [];
  note({ kind: "make", sec: id, secName: nm });
  save();
  return MY + id;
}
export function rename(tab, name) {
  const m = st.made.find((x) => x.id === own(tab)), nm = cleanName(name);
  if (!m || !nm || nm === m.name) return false;
  note({ kind: "rename", sec: m.id, from: m.name, to: nm, secName: nm });
  m.name = nm;
  save();
  return true;
}
export function remove(tab) {
  const i = st.made.findIndex((x) => x.id === own(tab));
  if (i < 0) return false;
  const m = st.made[i];
  note({ kind: "delete", sec: m.id, secName: m.name, at0: i, pieces: [...(st.inKit[m.id] || [])] });
  st.made.splice(i, 1);
  delete st.inKit[m.id];
  save();
  return true;
}

// ---- undo and redo, any entry (n), not only the last: each turns its own change round as far as it still can ----
function turn(e, back) {
  const sec = st.made.find((m) => m.id === e.sec);
  switch (e.kind) {
    case "move": setMoved(e.piece, back ? e.from : e.to); return true;
    case "add": if (!sec) return false; back ? kitDrop(e.sec, e.piece) : kitAdd(e.sec, e.piece); return true;
    case "remove": if (!sec) return false; back ? kitAdd(e.sec, e.piece) : kitDrop(e.sec, e.piece); return true;
    case "rename": if (!sec) return false; sec.name = back ? e.from : e.to; return true;
    case "make":
    case "delete": {
      // (making undone is deleting, deleting undone is making again, with the pieces it had)
      const gone = e.kind === "make" ? back : !back;
      if (gone) { if (!sec) return false; e.pieces = [...(st.inKit[e.sec] || [])]; st.made = st.made.filter((m) => m.id !== e.sec); delete st.inKit[e.sec]; return true; }
      if (sec) return false;
      st.made.splice(Math.min(e.at0 ?? st.made.length, st.made.length), 0, { id: e.sec, name: e.secName });
      st.inKit[e.sec] = [...(e.pieces || [])];
      return true;
    }
  }
  return false;
}
// what an entry can do now: "undo" | "redo" | null (its section is gone)
export function canTurn(n) {
  const e = st.log.find((x) => x.n === n);
  if (!e) return null;
  const has = st.made.some((m) => m.id === e.sec);
  if (e.kind === "move") return e.undone ? "redo" : "undo";
  if (e.kind === "make") return e.undone ? (has ? null : "redo") : has ? "undo" : null;
  if (e.kind === "delete") return e.undone ? (has ? "redo" : null) : has ? null : "undo";
  if (!has) return null;
  return e.undone ? "redo" : "undo";
}
export function undo(n) {
  const e = st.log.find((x) => x.n === n);
  if (!e || e.undone || canTurn(n) !== "undo" || !turn(e, true)) return false;
  e.undone = true;
  save();
  return true;
}
export function redo(n) {
  const e = st.log.find((x) => x.n === n);
  if (!e || !e.undone || canTurn(n) !== "redo" || !turn(e, false)) return false;
  e.undone = false;
  save();
  return true;
}
// the last that can still be undone
export function undoLast() { for (let i = st.log.length - 1; i >= 0; i--) if (canTurn(st.log[i].n) === "undo") return undo(st.log[i].n); return false; }
export function clearLog() { st.log = []; save(); }

// (tests: a clean start, or a given one)
export function _reset(s = null) { st = s ? { ...fresh(), ...s } : fresh(); save(); }

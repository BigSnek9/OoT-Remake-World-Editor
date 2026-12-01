// "Did it work?" after Play (MAKER.md 30, B4). Play remembers the level's experimental pieces (experimental.js);
// when the game closes, ONE small card lists every experimental piece of that play, each with Yes / No, and Skip all
// (MAKER 34 item 1). It goes when every row is answered or on Skip all; a newer play's card replaces it, never two. It
// never blocks anything, and other messages come and go above it. An answer goes to the server's feedback route,
// POST /api/feedback[?name=<project>] {piece, option, worked: "yes" | "no", note} (stored per project in
// projects/<name>/feedback.json). Until the server serves that route the answers wait in this browser (localStorage
// "mapeditor.maker.feedback.pending") and are sent when it answers (at start, and after each answer). The server's route
// (oot/feedback.py) needs the project's name: an answer given while the level is untitled waits here too, and goes
// with the level's name once it has one (it is the same level, saved). A 404 for a project that is gone drops it.
// How it knows the game closed: after Play, GET /api/session's `gameRunning` every 4 s (the server checks at most every
// 3 s); running and then not running is "closed". Nothing is polled while no Play is waiting.
//   initFeedback() once (maker/index.js); editor.maker.feedback = {pending(), flush(), ask(list), card(), watching()}
import { on, local } from "../state.js";
import { api } from "../api.js";
import { toast } from "../shell.js";
import { editorRef } from "../editorref.js";
import { maker } from "./api.js";
import { experimental } from "./experimental.js";

const KEY = "maker.feedback.pending";
const POLL_MS = 4000, WAIT_START_MS = 60 * 60 * 1000, WAIT_RUN_MS = 6 * 60 * 60 * 1000;
let card = null, watch = null, flushing = false;

const project = () => {
  const ch = editorRef.changes;
  const m = ch && typeof ch.mod === "string" ? ch.mod : ch && ch.mod && ch.mod.name;
  return m || null;
};
const pending = () => { const v = local.get(KEY, []); return Array.isArray(v) ? v : []; };
const keep = (list) => local.set(KEY, list.slice(-200));

// one entry per piece used: {piece (kit id or type), name, option (its experimental settings, or null)}
function snapshot() {
  const seen = new Map();
  for (const x of experimental()) {
    const option = x.items.filter((w) => w !== "the object").join(", ") || null;
    const id = `${x.piece}|${option || ""}`;
    if (!seen.has(id)) seen.set(id, { piece: x.piece, name: x.name, option });
  }
  return [...seen.values()];
}

async function send(entry) {
  const name = entry.project || project();
  if (!name) { const e = new Error("the level has no name yet"); e.code = "no-name"; throw e; }
  const body = { piece: entry.piece, option: entry.option, worked: entry.worked, note: entry.note || "" };
  await api.post(`/api/feedback?name=${encodeURIComponent(name)}`, body);
}
// (wait and send later: the route not there yet, or no name yet; anything else the server refuses is dropped)
const notYet = (e) => e && (e.code === "no-route" || e.code === "no-name" || e.status === 405 || (e.status === 404 && e.code === "http"));   // (http: a 404 that is not JSON, an older server)

// the answers kept in this browser, sent once the server's route answers
async function flush() {
  if (flushing) return 0;
  flushing = true;
  let sent = 0;
  try {
    const list = pending();
    while (list.length) {
      try { await send(list[0]); } catch (e) { if (notYet(e)) break; list.shift(); continue; }   // (a refused answer is dropped)
      list.shift();
      sent++;
    }
    keep(list);
  } finally { flushing = false; }
  return sent;
}

async function answer(entry, worked) {
  const full = { ...entry, worked, note: "", project: project(), at: new Date().toISOString() };
  try { await send(full); flush(); }
  catch (e) {
    if (notYet(e)) { keep([...pending(), full]); return; }   // (kept until A's route answers, or the level has a name)
    toast(`Couldn't save that answer: ${e.message}`, "warn");
  }
}

const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
function closeCard() { if (card) { const c = card; card = null; c.remove(); } }
// ask about these pieces now ([{piece, name, option}]): one card, a row each; the newest list replaces the card that was up
// (the card's words only: "Option: Spins" is "Spins", a path's button name "Edit path" is "Path"; what is sent stays as it was)
const shown = (s) => String(s).replace(/\bOption: /g, "").replace(/\b(?:Edit|Draw) path\b/g, "Path");
function ask(list) {
  closeCard();
  const items = (list || []).filter(Boolean);
  const box = document.getElementById("toasts");
  if (!items.length || !box) return null;
  const c = make("div", "toast askwork");
  c.dataset.stay = "1";   // (shell.js toast(): other messages replace each other, never this card)
  c.setAttribute("role", "status");
  c.append(make("div", "awhead", items.length === 1 ? `Did the ${items[0].name} work?` : "Did these work?"));
  let left = items.length;
  for (const entry of items) {
    const row = make("div", "awrow"), what = make("span", "awname", entry.name);
    if (entry.option) what.append(make("span", "awopt", shown(entry.option)));
    const reply = (worked) => {
      if (row.classList.contains("done")) return;
      row.classList.add("done");
      answer(entry, worked);
      for (const b of row.querySelectorAll("button")) b.remove();
      row.append(make("span", "awdone", worked === "yes" ? "✓ Yes" : "✗ No"));
      if (--left === 0) setTimeout(() => { if (card === c) closeCard(); }, 700);
    };
    const yes = make("button", "tact", "Yes"), no = make("button", "tact", "No");
    yes.onclick = () => reply("yes"); no.onclick = () => reply("no");
    row.append(what, yes, no);
    c.append(row);
  }
  const foot = make("div", "awfoot"), skip = make("button", "awskip", "Skip all");
  skip.onclick = () => { if (card === c) closeCard(); };
  foot.append(skip);
  c.append(foot);
  box.append(c);
  card = c;
  return c;
}

function stopWatch() { if (watch) { clearTimeout(watch.timer); watch = null; } }
async function tick() {
  if (!watch) return;
  let running = null;
  try { running = !!(await api.get("/api/session")).gameRunning; } catch (e) { running = null; }
  if (!watch) return;
  const now = Date.now();
  if (running === true) { if (!watch.ran) watch.ran = now; }
  else if (running === false && watch.ran) { const list = watch.list; stopWatch(); ask(list); return; }
  if (now - (watch.ran || watch.started) > (watch.ran ? WAIT_RUN_MS : WAIT_START_MS)) { stopWatch(); return; }
  watch.timer = setTimeout(tick, POLL_MS);
}
// after Play: remember what was experimental, then wait for the game to start and close
// OFF (a design decision, 2026-11-13: the cards kept popping up; what worked is reported by hand instead). `ask(list)` still works when called.
const ASK_AFTER_PLAY = false;
function afterPlay() {
  if (!ASK_AFTER_PLAY) return;
  const list = snapshot();
  stopWatch();
  if (!list.length) return;
  watch = { list, started: Date.now(), ran: 0, timer: 0 };
  watch.timer = setTimeout(tick, POLL_MS);
}

export const askWork = ask;   // (tests: the card, with no Play)
export function initFeedback() {
  on("play:started", afterPlay);
  maker.feedback = { pending, flush, ask, card: () => card, close: closeCard, watching: () => (watch ? { pieces: watch.list.length, ran: !!watch.ran } : null) };
  if (pending().length) setTimeout(flush, 3000);
}

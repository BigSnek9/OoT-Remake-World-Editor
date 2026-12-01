// Play's card (a design decision, 2026-11-18: a Play can take a long time, so a card like the one shown while a map loads
// breaks down what is going on, with the server providing it): each step of a Play as the server does it
// (POST /api/play?stream=1, oot/progress.py), in the view's bottom-left corner where the loading card sits. A row a step, added when the step
// starts: its name, what it is doing now (the server's words), and its time, counting while it runs. The bar under them is the time so far
// against the last Play's total (this browser's; the first time, a moving bar). Ready fades the card; a failure stays, its row red.
// A step's parts (the server's "stage" news: the build's placing pieces, ground, collision, enemy walk map, lighting, writing; nearly all of the
// stages come under Build, a design decision, 2026-11-19) each get a row of their own under it, with their own time. A part may name a
// heading (`group`, `order`: oot/build.py PARTS; a design decision, 2026-11-23): its parts go under that heading, headings in their order whatever order the parts run in, each with the sum of
// its parts' times.
// One small timer (5 a second) runs only while the card is up, writing the running row's time and the bar's transform; nothing else is redrawn.
import { $, el, local } from "./state.js";

const NAMES = {
  prepare: "Prepare", check: "Check", build: "Build", characters: "People", titleskip: "Title skip",
  install: "Install", merge: "Merge mods", sizetable: "Size table", start: "Start spot", launch: "Launch",
};
const WORDS = { prepare: "Options and checks", check: "Looking at your changes", build: "Building your level", characters: "Building your people",
  titleskip: "Skipping the title screen", install: "Putting it in the game's mods", merge: "Mixing mods that share files",
  sizetable: "Sizing the mods' files", start: "Setting where Link starts", launch: "Starting the game" };
const LAST = "playms";      // (the last good Play's total, ms: the bar's measure)
let card = null;      // {box, sub, time, rows, bar, all, steps: Map(step -> {row, val, text, at}), t0, last, timer, hide, busy}

const secs = (ms) => (ms < 10000 ? (ms / 1000).toFixed(1) : Math.round(ms / 1000)) + " s";

function build() {
  const box = el("div");
  box.id = "playcard";
  const c = el("div", "pc-card");
  const head = el("div", "pc-head");
  const time = el("span", "pc-time", "0.0 s");
  const x = el("button", "pc-x", "×");
  x.type = "button";
  x.title = "Close";
  x.onclick = () => closeCard();
  head.append(el("span", "pc-title", "Play"), time, x);
  const sub = el("div", "pc-sub", "");
  const rows = el("div", "pc-rows");
  const all = el("div", "pc-all");
  const bar = el("i");
  all.append(bar);
  c.append(head, sub, rows, all);
  box.append(c);
  ($("view") || document.body).append(box);
  return { box, sub, time, rows, bar, all };
}

// a new Play: the card up, empty, its clock started
export function openCard() {
  if (!card || !card.box.isConnected) card = { ...build(), steps: new Map() };
  clearTimeout(card.hide);
  card.steps.clear();
  card.rows.textContent = "";
  card.sub.textContent = "";
  card.box.className = "";
  card.t0 = performance.now();
  card.last = Number(local.get(LAST, 0)) || 0;
  card.all.classList.toggle("unknown", !card.last);
  card.bar.style.transform = "scaleX(0)";
  card.time.textContent = "0.0 s";
  card.busy = null;
  clearInterval(card.timer);
  card.timer = setInterval(tick, 200);
  void card.box.offsetWidth;      // (once, at open: the card slides in from its closed place)
  card.box.classList.add("on");
}

function tick() {
  if (!card) return;
  const now = performance.now(), ms = now - card.t0;
  card.time.textContent = secs(ms);
  const s = card.busy && card.steps.get(card.busy);
  if (s) s.val.textContent = secs(now - s.at);
  if (s && s.part && s.part.row.dataset.s === "busy") {
    s.part.val.textContent = secs(now - s.part.at);
    for (const x of [s.part.g, s.part.h]) if (x) x.val.textContent = secs(x.ms + now - s.part.at);
  }
  if (card.last) card.bar.style.transform = `scaleX(${Math.min(0.95, ms / card.last).toFixed(3)})`;
}

function row(step) {
  let s = card.steps.get(step);
  if (s) return s;
  const r = el("div", "pc-row");
  r.dataset.k = step;
  const text = el("span", "pc-text", "");
  const val = el("span", "pc-val", "");
  r.append(el("span", "pc-name", NAMES[step] || step[0].toUpperCase() + step.slice(1)), text, val);
  card.rows.append(r);
  const kids = el("div", "pc-kids");      // (its headings and parts)
  card.rows.append(kids);
  s = { row: r, text, val, at: performance.now(), kids, groups: new Map() };
  card.steps.set(step, s);
  return s;
}

// a step's heading (made the first time one of its parts names it, placed among the others by its order)
function heading(s, m) {
  if (!m.group) return null;
  let g = s.groups.get(m.group);
  if (g) return g;
  const box = el("div", "pc-group");
  const head = el("div", "pc-row pc-head2");
  const val = el("span", "pc-val", "");
  const name = el("span", "pc-text", m.group);
  name.title = m.group;
  head.append(name, val);
  box.append(head);
  const order = typeof m.order === "number" ? m.order : 1e9;
  const after = [...s.groups.values()].find((o) => o.order > order);      // (a handful of headings: no index needed)
  s.kids.insertBefore(box, after ? after.box : null);
  g = { box, head, val, order, ms: 0, subs: new Map() };
  s.groups.set(m.group, g);
  return g;
}

// a heading under a heading (`sub`: the build's Ground light, a place each), in the order they come
function subheading(g, m) {
  if (!g || !m.sub) return null;
  let h = g.subs.get(m.sub);
  if (h) return h;
  const box = el("div", "pc-group pc-subgroup");
  const head = el("div", "pc-row pc-head2 pc-head3");
  const val = el("span", "pc-val", "");
  const name = el("span", "pc-text", m.sub);
  name.title = m.sub;
  head.append(name, val);
  box.append(head);
  g.box.append(box);
  h = { box, head, val, ms: 0 };
  g.subs.set(m.sub, h);
  return h;
}

// a part of a step begins (state "stage", its name the text): the part before it ends, and it gets a row under the step (under its heading)
function stage(s, m) {
  const t = typeof m.t === "number" ? m.t : null;
  if (s.part) endPart(s.part, "done", t);
  const g = heading(s, m), h = subheading(g, m);
  const r = el("div", "pc-row pc-part");
  const val = el("span", "pc-val", "");
  const text = el("span", "pc-text", m.text || "");
  text.title = m.text || "";      // (a long place name is cut with an ellipsis: whole on hover)
  r.append(text, val);
  r.dataset.s = "busy";
  (h || g || { box: s.kids }).box.append(r);
  for (const x of [g, h]) if (x) x.head.dataset.s = "busy";
  s.part = { row: r, val, at: performance.now(), st: t, g, h };
  card.sub.textContent = `${WORDS[m.step] || NAMES[m.step] || m.step}: ${[m.group, m.sub, m.text].filter(Boolean).join(" · ")}…`;
  const box = card.rows;      // (the list scrolls when it is taller than the card: the running part kept in view. One layout read a part)
  if (box.scrollHeight > box.clientHeight) {
    const top = r.offsetTop;
    if (top < box.scrollTop || top + r.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTop = Math.max(0, top - box.clientHeight / 2);
  }
}
function endPart(p, state, t = null) {
  if (p.row.dataset.s !== "busy") return;
  p.row.dataset.s = state;
  const ms = t != null && p.st != null ? t - p.st : performance.now() - p.at;
  p.val.textContent = state === "fail" ? "Failed" : secs(ms);
  for (const x of [p.g, p.h]) {
    if (!x) continue;
    x.ms += ms;
    x.head.dataset.s = state;
    x.val.textContent = state === "fail" ? "Failed" : secs(x.ms);
  }
}

// a step's news: {step, state: start | detail | stage | done | fail, text, t} (the server's, or the page's own Prepare step)
export function step(m) {
  if (!card || !m || !m.step) return;
  const s = row(m.step);
  if (m.state === "stage") { stage(s, m); return; }
  if (m.state === "start") {
    if (card.busy && card.busy !== m.step) finishRow(card.busy, "done");      // (the step before it ended without saying so)
    s.at = performance.now();
    s.st = typeof m.t === "number" ? m.t : null;      // (the server's clock: a step's time is the server's, however the lines arrive)
    s.row.dataset.s = "busy";
    card.busy = m.step;
    card.sub.textContent = (WORDS[m.step] || NAMES[m.step] || m.step) + "…";
  }
  if (m.text) s.text.textContent = m.text;
  if (m.state === "done" || m.state === "fail") finishRow(m.step, m.state, s.st != null && typeof m.t === "number" ? m.t - s.st : null, m.t);
}

function finishRow(k, state, ms = null, t = null) {
  const s = card.steps.get(k);
  if (!s) return;
  if (s.part) endPart(s.part, state, typeof t === "number" ? t : null);      // (its last part ends with it)
  s.row.dataset.s = state;
  s.val.textContent = state === "fail" ? "Failed" : secs(ms != null ? ms : performance.now() - s.at);
  if (card.busy === k) card.busy = null;
}

// the end: ok, the game is starting (the card says so, then fades); or the step that was running failed, with the server's words
export function endCard(ok, text = "") {
  if (!card || !card.box.classList.contains("on")) return false;      // (false: no card up to say it)
  clearInterval(card.timer);
  card.timer = 0;
  const ms = performance.now() - card.t0;
  card.time.textContent = secs(ms);
  if (card.busy) finishRow(card.busy, ok ? "done" : "fail");
  card.all.classList.remove("unknown");
  if (ok) {
    local.set(LAST, Math.round(ms));
    card.bar.style.transform = "scaleX(1)";
    card.box.classList.add("ready");
    card.sub.textContent = text || "The game is starting";
    card.hide = setTimeout(closeCard, 3500);
  } else {
    card.box.classList.add("failed");
    card.sub.textContent = text || "Play stopped";
    card.hide = setTimeout(closeCard, 12000);
  }
  return true;
}

export function closeCard() {
  if (!card) return;
  clearInterval(card.timer);
  clearTimeout(card.hide);
  card.timer = 0;
  card.busy = null;
  card.box.classList.remove("on");
}

export const _test = { get card() { return card; }, tick };

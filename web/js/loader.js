// Switching area (MAKER.md 21): a loading card with real progress, and a smooth way out of one area and into the next.
// Leaving: the view dims and blurs (the old area stays visible, never a blank screen) and a card says where you are going,
// with each part's progress. Arriving: once the objects are in, the new area shows and the veil lifts; the card keeps
// counting until every part is in, then says Ready and fades.
// The card sits in the view's bottom-left corner (a design decision, 2026-11-17). Its look (a design decision, 2026-11-23: calm and professional, not
// flat, with a better breakdown, names and nesting): one calm colour for every bar (the tool's accent; green once a part is in), and each part's own
// steps on a small line under it, as the load really runs them (shell.js load):
//   Objects   GET /api/layout: every object and where it stands. The area shows when it, and the downloads of Models and Ground, are in.
//   Models    Download (GET /api/models, started with the layout) · Build (the shapes made on the page) · Pictures (each picture the
//             shapes ask for, materials.js, counted asked and in)
//   Ground    Download (GET /api/terrain + /api/terrain_parts, started with the layout) · Build (the ground's tiles) · Pictures (its
//             material layers, one array). An area with no ground of its own says none.
//   Light     Sky (GET /api/env: sky and fog) · Baked light (GET /api/bake: the lightmaps) · Probes (GET /api/probes), all three at once
// Progress is real: downloads count the bytes as they arrive (the total is the size this browser saw last time for that set; the first
// time, megabytes with a moving bar), Pictures the pictures asked for and in. The animations are CSS on transform and opacity, so they
// keep moving while the page is busy building shapes.
import { S, $, el, local } from "./state.js";

// [key, name, steps [id, name, share of the part's bar]] (the shares: roughly where the part's time goes on a usual load)
const PARTS = [
  ["objects", "Objects", []],
  ["models", "Models", [["get", "Download", 0.55], ["build", "Build", 0.15], ["pics", "Pictures", 0.3]]],
  ["terrain", "Ground", [["get", "Download", 0.6], ["build", "Build", 0.3], ["pics", "Pictures", 0.1]]],
  ["light", "Light", [["sky", "Sky", 1 / 3], ["bake", "Baked light", 1 / 3], ["probes", "Probes", 1 / 3]]],
];
const SETTLED = new Set(["done", "none", "fail"]);
const nice = (name) => String(name || "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/([A-Z]+)([A-Z][a-z])/g, "$1 $2");
let box = null, run = null, hideTimer = 0, cardH = 0;
const ui = { title: null, pct: null, sub: null, all: null, parts: {} };   // (the card's elements, found once)
// (while the card is up the view holds its height as --ld-h: the Play card, in the same corner, sits above it, the two
// stacked when both are up (a design decision, 2026-11-18). Measured once: the card is always the same height)
const room = (on) => { const v = $("view"); if (v) { if (on) v.style.setProperty("--ld-h", cardH + "px"); else v.style.removeProperty("--ld-h"); } };
const tex = { asked: 0, done: 0 };   // (the models' pictures: counted across the session, read relative to the run's start)

function build() {
  box = el("div", "ld");
  box.id = "loader";
  box.setAttribute("role", "status");
  box.setAttribute("aria-live", "polite");
  const veil = el("div", "ld-veil");
  const card = el("div", "ld-card");
  const head = el("div", "ld-head");
  ui.title = el("div", "ld-title");
  ui.pct = el("div", "ld-pct", "0%");
  head.append(ui.title, ui.pct);
  ui.sub = el("div", "ld-sub", "Loading");
  const rows = el("div", "ld-rows");
  for (const [k, label, steps] of PARTS) {
    const r = el("div", "ld-row");
    r.dataset.k = k;
    const bar = el("div", "ld-bar"), fill = el("i");
    bar.append(fill);
    const val = el("span", "ld-val");
    r.append(el("span", "ld-name", label), bar, val);
    const ref = { row: r, fill, val, steps: {} };
    if (steps.length) {
      const line = el("div", "ld-steps");
      for (const [id, name] of steps) {
        const s = el("span", "ld-step");
        const said = el("b");
        s.append(el("span", null, name), said);
        line.append(s);
        ref.steps[id] = { el: s, said };
      }
      r.append(line);
    }
    ui.parts[k] = ref;
    rows.append(r);
  }
  ui.all = el("div", "ld-all");
  ui.all.append(el("i"));
  card.append(head, ui.sub, rows, ui.all);
  box.append(veil, card);
  $("view").append(box);
}

// a new area is being opened: dim the old one and show the card
export function startLoad(area, set) {
  if (!box) build();
  clearTimeout(hideTimer);
  if (run && run.tick) clearInterval(run.tick);
  run = { area, set, t0: performance.now(), parts: {}, tex0: { ...tex }, arrived: false, done: false };
  run.tick = setInterval(paint, 500);   // (the waiting seconds keep counting, so it never looks stuck)
  for (const [k, , steps] of PARTS) {
    run.parts[k] = { state: "wait", got: 0, total: 0, steps: {} };
    for (const [id] of steps) run.parts[k].steps[id] = { state: "wait", text: "" };
  }
  run.parts.objects.state = "busy";
  // (the name a player knows, as GET /api/areas gives it: a scene that is a place of its own under its own name)
  const a = (S.areas || []).find((x) => x.name === area), x = a && a.sets.find((y) => y.name === set);
  ui.title.textContent = (x && x.kind === "Set" && x.title) || (a && a.title) || nice(area);
  ui.sub.textContent = "Loading the map…";
  box.className = "ld";
  void box.offsetWidth;   // (so the fade in starts from hidden)
  if (!cardH) cardH = box.querySelector(".ld-card").offsetHeight + 10;
  box.classList.add("on", "leaving");
  room(true);
  paint();
}
// the objects are in and the new area is on screen: lift the veil
export function arrived() {
  if (!run) return;
  run.arrived = true;
  run.parts.objects.state = "done";
  box.classList.remove("leaving");
  box.classList.add("arrived");
  const cv = $("view").querySelector("canvas");   // (the new area eases in)
  if (cv) { cv.classList.remove("ld-in"); void cv.offsetWidth; cv.classList.add("ld-in"); }
  paint();
}
// one part's progress, its steps run one after another (Models, Ground):
//   step: the step now running (the ones before it are done); got / total: the download's bytes (total 0: not known);
//   state: "done" (every step), "none" (this area has none of it), "fail" (the running step failed, the rest are not run)
export function part(k, { state, step, got, total } = {}) {
  if (!run || !run.parts[k]) return;
  const p = run.parts[k];
  if (step && p.steps[step]) {
    for (const [id, s] of Object.entries(p.steps)) {
      if (id === step) { if (!SETTLED.has(s.state)) s.state = "busy"; break; }
      if (!SETTLED.has(s.state)) s.state = "done";
    }
    if (!SETTLED.has(p.state)) p.state = "busy";
  }
  if (got !== undefined) p.got = got;
  if (total !== undefined) p.total = total;
  if (state) {
    p.state = state;
    for (const s of Object.values(p.steps)) if (!SETTLED.has(s.state))
      s.state = state === "fail" ? (s.state === "busy" ? "fail" : "none") : state;
  }
  paint();
}
// one step on its own (Light's three files run side by side): state "busy" | "done" | "none" | "fail"
export function step(k, id, state) {
  if (!run || !run.parts[k] || !run.parts[k].steps[id]) return;
  const p = run.parts[k];
  p.steps[id].state = state;
  const all = Object.values(p.steps);
  p.state = all.every((s) => SETTLED.has(s.state))
    ? (all.some((s) => s.state === "done") ? "done" : all.some((s) => s.state === "fail") ? "fail" : "none") : "busy";
  paint();
}
export function failLoad() {
  if (!run) return;
  clearInterval(run.tick);
  run = null;
  box.classList.remove("on", "leaving", "arrived");
  room(false);
}
// the models' pictures (materials.js): one asked, one in
export function texAsked() { tex.asked++; if (run) paint(); }
export function texDone() { tex.done++; if (run) paint(); }

// the remembered size of a set's download, to give a first-load-free fraction next time
export const knownSize = (what, set) => (local.get("loadsize", {})[what + ":" + set] || 0);
export function rememberSize(what, set, bytes) {
  const m = local.get("loadsize", {});
  m[what + ":" + set] = bytes;
  const keys = Object.keys(m);
  if (keys.length > 120) for (const k of keys.slice(0, keys.length - 120)) delete m[k];   // (kept small)
  local.set("loadsize", m);
}

// before the first byte: the server is still preparing it (the first visit of a set: seconds), so the seconds waited
const waited = (p) => { if (!p.since) p.since = performance.now(); const s = (performance.now() - p.since) / 1000;
  return s < 1.5 ? "" : `preparing ${Math.floor(s)} s`; };
const MB = (b) => (b / 1048576).toFixed(b < 10485760 ? 1 : 0) + " MB";
// a step's share done (0..1) and what it says while it runs
function stepNow(k, id, p, s) {
  if (SETTLED.has(s.state)) return [1, ""];
  if (s.state !== "busy") return [0, ""];
  if (id === "get") {
    if (!p.got) return [0, waited(p)];
    // (the bytes: the part's own bar already says its share; MB() when the size is not known yet)
    return p.total ? [Math.min(0.99, p.got / p.total), `${MB(p.got).replace(" MB", "")} / ${MB(p.total)}`] : [0, MB(p.got)];
  }
  if (k === "models" && id === "pics") {
    const a = tex.asked - run.tex0.asked, d = tex.done - run.tex0.done;
    return a ? [Math.min(1, d / a), `${d} / ${a}`] : [0, ""];
  }
  return [0, ""];
}
let raf = 0;
function paint() {
  if (raf) return;
  raf = requestAnimationFrame(() => { raf = 0; paintNow(); });
  setTimeout(() => { if (raf) { cancelAnimationFrame(raf); raf = 0; paintNow(); } }, 120);   // (a hidden page has no frames)
}
function paintNow() {
  if (!run || !box) return;
  // the models' pictures are in when the shapes are built and every picture they asked for has arrived
  const m = run.parts.models, pics = m.steps.pics, a = tex.asked - run.tex0.asked, d = tex.done - run.tex0.done;
  if (pics.state === "busy" && d >= a) { pics.state = a ? "done" : "none"; if (m.state === "busy") m.state = "done"; }
  let sum = 0, busy = null, failed = 0;
  for (const [k, label, steps] of PARTS) {
    const p = run.parts[k], ref = ui.parts[k];
    let f = SETTLED.has(p.state) ? 1 : 0, now = "", nowName = "";
    if (steps.length && !SETTLED.has(p.state)) {
      f = 0;
      for (const [id, name, share] of steps) {
        const s = p.steps[id], [sf, said] = stepNow(k, id, p, s);
        f += sf * share;
        if (s.state === "busy" && !nowName) { nowName = name; now = said; }
      }
    }
    for (const [id] of steps) {
      const s = p.steps[id], st = ref.steps[id];
      if (st.el.dataset.s !== s.state) st.el.dataset.s = s.state;
      const said = s.state === "busy" ? stepNow(k, id, p, s)[1] : "";
      if (st.said.textContent !== said) st.said.textContent = said;
    }
    sum += f;
    if (p.state === "fail") failed++;
    ref.row.dataset.s = p.state;
    // (a moving sheen while a part runs with no fraction to show yet: a download of unknown size, a build)
    ref.row.classList.toggle("unknown", p.state === "busy" && f < 0.02);
    ref.fill.style.transform = `scaleX(${f})`;
    ref.val.textContent = p.state === "done" ? "✓" : p.state === "none" ? "none" : p.state === "fail" ? "failed" :
      p.state === "busy" && f > 0 ? `${Math.round(f * 100)}%` : "";
    if (p.state === "busy" && !steps.length) waited(p);   // (its wait is timed for the first-visit line below, not shown in the row)
    if (!busy && p.state === "busy") busy = { label, step: nowName, now };
  }
  const total = sum / PARTS.length;
  ui.all.firstChild.style.transform = `scaleX(${total})`;
  ui.pct.textContent = `${Math.round(total * 100)}%`;
  const doneAll = PARTS.every(([k]) => SETTLED.has(run.parts[k].state));
  // (a part still being prepared by the server after 3 s: the first visit of this area, or the first since the editor changed how it
  // reads the game's files, when its kept copies are made again. Said plainly, so a long wait is not taken for a fault: a design
  // decision, 2026-11-18)
  const slow = PARTS.some(([k]) => { const p = run.parts[k]; return p.state === "busy" && !p.got && p.since && performance.now() - p.since > 3000; });
  ui.sub.textContent = doneAll ? (failed ? `Ready, ${failed} part${failed > 1 ? "s" : ""} failed` : "Ready") :
    slow ? "First visit: reading the game's files (once)" :   // (short: it fits the card's one line; the card takes no pointer, so no hover)
    !run.arrived ? "Loading the map…" :
    busy ? `${busy.label}${busy.step ? " · " + busy.step : ""}${busy.now ? " · " + busy.now : "…"}` : "Loading…";
  box.classList.toggle("failed", doneAll && !!failed);
  if (doneAll && !run.done) {
    run.done = true;
    clearInterval(run.tick);
    box.classList.add("ready");
    const me = run;   // (a failed part keeps the card up a little longer, to be read)
    hideTimer = setTimeout(() => { if (run === me) { box.classList.remove("on", "arrived", "ready", "failed"); run = null; room(false); } }, failed ? 4000 : 900);
  }
}

// a response's body, counting the bytes as they come (onBytes(got)); a plain arrayBuffer() when it can't stream
export async function readCounting(r, onBytes) {
  if (!r.body || !r.body.getReader) return r.arrayBuffer();
  const reader = r.body.getReader(), chunks = [];
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    got += value.length;
    onBytes(got);
  }
  const out = new Uint8Array(got);
  let at = 0;
  for (const c of chunks) { out.set(c, at); at += c.length; }
  return out.buffer;
}
// let the card paint before a long piece of work on the page (a hidden page has no frames: a short timeout then)
export const breathe = () => new Promise((ok) => { let d = false; const go = () => { if (!d) { d = true; ok(); } };
  requestAnimationFrame(() => setTimeout(go, 0)); setTimeout(go, 50); });

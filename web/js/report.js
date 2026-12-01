// REPORT A BUG (Options > Report a Bug; a design decision, 2026-12-01). A small window that says what makes a report useful, shows the
// technical details the editor can fill in by itself, and opens the bug form on GitHub with them already in it (the form's fields are filled from
// the link: .github/ISSUE_TEMPLATE/bug_report.yml, by field id). Copy details is there for anywhere else.
//
// WHAT IS SHARED is exactly what the window shows: the editor's version, the game's kind and version, the map and mod open, how many objects, the
// window, the browser, the graphics card, and the last errors (this page's, and the editor's server's: GET /api/report, oot/routes_report.py).
// NOTHING NAMES THE USER OR A FOLDER OF THEIRS (tidy() here, oot/errlog.py there), and nothing is sent anywhere: the user posts the form themself.
//
// THE PAGE'S OWN ERRORS: noteError(text) keeps the last few (a script error, a promise nobody caught, a red toast: shell.js toast calls it). The
// same one again is counted, not listed again. Kept in memory only.
//   initReport()            once, at the start (shell.js start)
//   openReport({exportMod}) the window; exportMod: Options > Export (passed in: share.js imports shell.js, which imports this)
//   detailsText(d), formUrl(base, d, text), tidy(text), noteError(text), noted(), clearNoted(): for the window and its tests
import { S, el } from "./state.js";
import { api } from "./api.js";
import { makeWindow } from "./win.js";
import { editorRef } from "./editorref.js";

const KEEP = 15;        // errors kept
const CLIP = 300;       // characters of one error
const LINK_MAX = 1800;  // characters of details put in the form's link (a link has a length limit; Copy details has all of it)
const MODS_MAX = 12;    // other mods named
export const HOME_FORM = "https://github.com/BigSnek9/OoT-Remake-World-Editor/issues/new?template=bug_report.yml";

const errors = [];      // [{when: "14:03:22", text, n}], newest last
const clock = () => new Date().toTimeString().slice(0, 8);

// an error's words with nothing of this PC in them: the page's own address goes (http://localhost:8783/js/x.js -> /js/x.js), a home folder is <home>
export function tidy(text) {
  let s = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
  if (typeof location !== "undefined" && location.origin && location.origin !== "null") s = s.split(location.origin).join("");
  s = s.replace(/[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s'"]+/gi, "<home>");
  return s.length > CLIP ? s.slice(0, CLIP - 1) + "…" : s;
}
export function noteError(text) {
  const t = tidy(text);
  if (!t) return;
  const last = errors[errors.length - 1];
  if (last && last.text === t) { last.n += 1; last.when = clock(); return; }
  errors.push({ when: clock(), text: t, n: 1 });
  if (errors.length > KEEP) errors.shift();
}
export const noted = () => errors.map((e) => ({ ...e }));
export function clearNoted() { errors.length = 0; }

let started = false;
export function initReport() {
  if (started) return;
  started = true;
  addEventListener("error", (e) => {
    const msg = (e && (e.message || (e.error && e.error.message))) || "";
    if (msg) noteError(msg + (e.filename ? ` (${e.filename}:${e.lineno || 0})` : ""));
  });
  addEventListener("unhandledrejection", (e) => { const r = e && e.reason; noteError(r && r.message ? r.message : String(r || "")); });
}

// ---- what this page knows ----
function browserName() {
  const u = navigator.userAgentData;
  if (u && Array.isArray(u.brands)) {
    const b = u.brands.filter((x) => !/not.?a.?brand/i.test(x.brand)).sort((x, y) => (/chromium/i.test(x.brand) ? 1 : 0) - (/chromium/i.test(y.brand) ? 1 : 0))[0];
    if (b) return `${b.brand} ${b.version}${u.platform ? ` on ${u.platform}` : ""}`;
  }
  return String(navigator.userAgent || "not known").slice(0, 140);
}
// the graphics card, from the 3D view's own context (asking a canvas for the kind of context it already has gives that same one: none is made)
function graphics() {
  try {
    const c = document.querySelector("#view canvas");
    const gl = c && (c.getContext("webgl2") || c.getContext("webgl"));
    const x = gl && gl.getExtension("WEBGL_debug_renderer_info");
    return x ? String(gl.getParameter(x.UNMASKED_RENDERER_WEBGL) || "").slice(0, 140) || null : null;
  } catch (e) { return null; }
}
function mapName() {
  const n = document.getElementById("areaname");
  if (!n) return "";
  return [...n.childNodes].filter((x) => x.nodeType === 3).map((x) => x.nodeValue).join("").trim();      // (its own words, not the age tag beside them)
}
export function pageFacts() {
  const ch = editorRef.changes;
  // (every change in the mod: its document's, not list(), which is one row per map)
  let changes = null, maps = null;
  try {
    const d = ch ? (typeof ch.doc === "function" ? ch.doc() : ch.doc) : null;
    if (d && Array.isArray(d.changes)) changes = d.changes.length;
    if (ch && typeof ch.list === "function") maps = ch.list().length;
  } catch (e) { changes = null; maps = null; }
  const zoom = window.devicePixelRatio && Math.abs(window.devicePixelRatio - 1) > 0.01 ? ` at ${Math.round(window.devicePixelRatio * 100)}%` : "";
  return {
    map: S.area ? { name: mapName() || S.area, id: `${S.area}/${S.set || ""}` } : null,
    mod: { name: S.mod || null, changes, maps, unsaved: !!(ch && ch.dirty), readOnly: !!(ch && ch.readOnly) },
    objects: Array.isArray(S.list) ? S.list.length : 0,
    window: `${window.innerWidth} x ${window.innerHeight}${zoom}`,
    browser: browserName(),
    graphics: graphics(),
    errors: noted(),
  };
}
const within = (p, ms) => Promise.race([p, new Promise((r) => setTimeout(() => r(null), ms))]);
// everything for the report: this page's facts at once, the server's as they come (either may fail: the report says so and goes on)
export async function gather() {
  const [server, mods] = await Promise.all([
    within(api.get("/api/report").catch(() => null), 6000),
    within(api.get("/api/mymods").then((m) => (m && Array.isArray(m.mods) ? m.mods.filter((x) => x.on).map((x) => String(x.name)) : null), () => null), 6000),
  ]);
  return { ...pageFacts(), server, mods };
}

// ---- the report's text ----
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
export function detailsText(d) {
  const L = [];
  const sv = d.server || null, ed = sv && sv.editor;
  if (!sv) L.push("Editor: the editor's server did not answer");
  else {
    const commit = ed && ed.commit ? `${ed.commit}${ed.date ? `, ${ed.date}` : ""}` : "";
    const v = ed && ed.version ? `v${ed.version}${commit ? ` (${commit})` : ""}` : commit;
    L.push(`Editor: ${v || "version not known"}`);
  }
  if (sv) L.push(`Game: ${sv.game && sv.game.kind ? `${sv.game.kind}${sv.game.version ? ` ${sv.game.version}` : ""}` : "none chosen"}`);
  L.push(`Map: ${d.map ? `${d.map.name}${d.map.id && d.map.id !== d.map.name ? ` (${d.map.id})` : ""}` : "none open"}`);
  const m = d.mod || {};
  const bits = [m.name ? `"${m.name}"` : "not saved yet"];
  if (typeof m.changes === "number") bits.push(plural(m.changes, "change") + (m.maps > 1 ? ` in ${m.maps} maps` : ""));
  if (m.unsaved) bits.push("unsaved changes");
  if (m.readOnly) bits.push("read-only");
  L.push(`Mod: ${bits.join(", ")}`);
  L.push(`Objects in the map: ${d.objects || 0}`);
  if (Array.isArray(d.mods)) {
    const shown = d.mods.slice(0, MODS_MAX), more = d.mods.length - shown.length;
    L.push(`Mods on: ${d.mods.length ? `${d.mods.length} (${shown.join(", ")}${more > 0 ? `, and ${more} more` : ""})` : "none"}`);
  }
  L.push(`Window: ${d.window || "not known"}`);
  L.push(`Browser: ${d.browser || "not known"}`);
  if (d.graphics) L.push(`Graphics: ${d.graphics}`);
  if (sv) L.push(`System: ${[sv.os, sv.python ? `Python ${sv.python}` : ""].filter(Boolean).join(", ") || "not known"}`);
  L.push("");
  const mine = d.errors || [];
  if (!mine.length) L.push("No errors noted in the editor.");
  else {
    L.push("Errors in the editor, newest last:");
    for (const e of mine) L.push(`  ${e.when}  ${e.text}${e.n > 1 ? ` (${e.n} times)` : ""}`);
  }
  const theirs = (sv && sv.errors) || [];
  if (sv && !theirs.length) L.push("No errors noted in the editor's server.");
  else if (theirs.length) {
    L.push("Errors in the editor's server, newest last:");
    for (const e of theirs) {
      L.push(`  ${e.when}  ${e.where}  ${e.what}`);
      if (Array.isArray(e.trace) && e.trace.length) L.push(`            ${e.trace.slice(-3).join(" > ")}`);
    }
  }
  return L.join("\n");
}
// the bug form with what is known already in it. The details are cut to what a link can carry, from the end (the newest errors are last)
export function formUrl(base, d, text) {
  const u = new URL(base || HOME_FORM);
  const sv = d.server || null;
  if (d.map) u.searchParams.set("map", d.map.name);
  if (sv && sv.game && ["Hookshot", "HeyListen", "Longshot"].includes(sv.game.kind)) u.searchParams.set("game", sv.game.kind);
  if (sv && sv.game && sv.game.version) u.searchParams.set("version", `${sv.game.kind || ""} ${sv.game.version}`.trim());
  let t = String(text || "");
  if (t.length > LINK_MAX) {
    const head = t.split("\n\n")[0], room = LINK_MAX - head.length - 60;
    t = `${head}\n\n(cut to fit a link: Copy details in the editor has all of it)\n…${room > 0 ? t.slice(-room) : ""}`;
  }
  u.searchParams.set("details", t);
  return u.toString();
}

// ---- the window ----
let win = null, asked = 0;
const TIPS = [
  "Say what you did, step by step, and what went wrong.",
  "Say what you expected to happen instead.",
  "Add your mod. Most bugs are found in minutes with it, and some can't be found without it.",
  "Add a screenshot or a short clip if it's something you can see.",
];
export function openReport({ exportMod = null } = {}) {
  if (!win) win = makeWindow({ id: "report", title: "Report a Bug", width: 560, height: 620, cls: "rp-win", resize: { min: () => [360, 380] } });
  const b = win.body, f = win.foot;
  b.textContent = ""; f.textContent = "";
  b.classList.add("rp");
  b.append(el("p", "rp-lead", "Thanks for reporting, it really helps. The bug form asks what happened; the editor fills in the technical bits for you."));
  const tips = el("div", "rp-tips");
  tips.append(el("div", "rp-h", "It really helps if you"));
  const ul = el("ul", "rp-list");
  for (const t of TIPS) ul.append(el("li", "", t));
  tips.append(ul);
  if (typeof exportMod === "function") {
    const ex = el("button", "z-btn", "Export My Mod");
    ex.type = "button";
    ex.title = "Saves your mod as a zip you can drag into the bug form";
    ex.dataset.k = "report-export";
    ex.onclick = () => exportMod();
    tips.append(ex);
  }
  b.append(tips);
  b.append(el("div", "rp-h", "What the editor adds"));
  const pre = el("pre", "rp-details", "Gathering…");
  pre.tabIndex = 0;
  pre.dataset.k = "report-details";
  b.append(pre);
  b.append(el("p", "rp-note", "Only what's shown above. It doesn't name you or your folders, and nothing is sent until you post the form yourself."));
  const say = el("div", "rp-say");
  say.setAttribute("role", "status");
  const go = el("a", "z-btn primary", "Open the Bug Form");
  go.href = HOME_FORM; go.target = "_blank"; go.rel = "noopener";
  go.dataset.k = "report-open";
  go.title = "Opens the bug form on GitHub with these details already filled in";
  const copy = el("button", "z-btn", "Copy Details");
  copy.type = "button";
  copy.dataset.k = "report-copy";
  copy.disabled = true;
  f.append(say, copy, go);
  win.open();
  const mine = ++asked;
  let text = "";
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(text); say.textContent = "Copied. Paste it into the form's last box."; }
    catch (e) {      // (no clipboard here: the text is selected, Ctrl+C copies it)
      const r = document.createRange(); r.selectNodeContents(pre);
      const s = getSelection(); s.removeAllRanges(); s.addRange(r);
      say.textContent = "Selected. Press Ctrl+C to copy it.";
    }
  };
  return gather().then((d) => {
    if (mine !== asked || !win || !win.isOpen) return d;
    text = detailsText(d);
    pre.textContent = text;
    go.href = formUrl(d.server && d.server.issues, d, text);
    copy.disabled = false;
    return d;
  });
}
export function closeReport() { if (win) win.close(); }

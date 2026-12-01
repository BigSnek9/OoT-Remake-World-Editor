// THE START PAGE (a design decision, 2026-11-17). Over the view (#view) until a map loads (shell.js load hides it; a first load that fails shows it again): Continue (the
// last map, and the last mod with it), Open a Map / Open a Mod (the top bar's own menus), the recent maps, and What's New: the editor's
// latest changes, GET /api/changelog (oot/routes_ui.py: the repository's commits, newest first).
import { S, $, el, local } from "./state.js";
import { api } from "./api.js";
import { friendly, openMod } from "./topbar.js";
import { TAB_ICONS } from "./tabs.js";
import { offerTour } from "./tour.js";
import * as keymap from "./keymap.js";
import { has as hasFeature } from "./features.js";

// (a design decision, 2026-11-17): no cards; Start sits top left in the top bar's look (raised,
// lit from above, each icon in its colour), and What's New fills the rest, each change marked with the tab it belongs to (its icon and colour).
const svg = (body) => `<svg viewBox="0 0 16 16" aria-hidden="true">${body}</svg>`;
const ICON = {
  map: svg('<path d="M1.8 3.6l4-1.6 4.4 1.6 4-1.6v10.4l-4 1.6-4.4-1.6-4 1.6z"/><path d="M5.8 2v10.4M10.2 3.6V14"/>'),
  mod: svg('<path d="M8 1.8l5.6 2.8v6.8L8 14.2l-5.6-2.8V4.6z"/><path d="M2.4 4.6L8 7.4l5.6-2.8M8 7.4v6.8"/><path d="M5.2 3.2l5.6 2.8"/>'),
  go: svg('<path d="M4.5 2.5l8 5.5-8 5.5z"/>'),
  pin: svg('<path d="M8 14.2s4.6-4.3 4.6-7.8a4.6 4.6 0 0 0-9.2 0c0 3.5 4.6 7.8 4.6 7.8z"/><circle cx="8" cy="6.4" r="1.6"/>'),
  live: svg('<path d="M8 13.6S1.8 9.9 1.8 5.6A3.2 3.2 0 0 1 8 4.2a3.2 3.2 0 0 1 6.2 1.4C14.2 9.9 8 13.6 8 13.6z"/><path d="M3.6 8.1h2.2l1-1.9 1.6 3.4 1-1.5h2.9"/>'),
};
const icon = (html, cls = "home-ic") => { const s = el("span", cls); s.innerHTML = html; return s; };

let box = null, news = null;
const LAST_MOD = "oot-editor:lastMod";      // (edit/index.js keeps the last mod's name here)

export const homeShown = () => !!(box && !box.hidden);
export function hideHome() { if (box) box.hidden = true; }      // (an unanswered tour offer stays: it is asked once)
export function showHome() {
  if (!box) build();
  box.hidden = false;
  paintStart();
  if (!news) loadNews();
  setTimeout(offerTour, 600);      // (a first start: the tour, if wanted: tour.js)
}

// a map's name as the Area menu says it: the area, and its age when it has one per age
function mapName(area, set) {
  const a = (S.areas || []).find((x) => x.name === area), s = a && a.sets.find((x) => x.name === set);
  const age = s && (s.kind === "Child" || s.kind === "Adult") && a.sets.some((x) => x.kind !== s.kind && (x.kind === "Child" || x.kind === "Adult")) ? s.kind : "";
  return { name: (s && s.kind === "Set" && s.title) || (a && a.title) || friendly(area), age };
}
const known = (area, set) => (S.areas || []).some((a) => a.name === area && (!set || a.sets.some((s) => s.name === set)));
async function go(area, set) {
  const sh = await import("./shell.js");
  return sh.load(area, set);
}
async function goArea(area) {
  const tb = await import("./topbar.js");
  return tb.openArea(area);
}

function build() {
  box = el("div", "home");
  box.id = "home";
  box.setAttribute("role", "region");
  box.setAttribute("aria-label", "Start");
  const inner = el("div", "home-in");
  const start = el("section", "home-start");
  start.id = "homestart";
  const what = el("section", "home-news");
  const head = el("div", "home-news-head");
  head.append(el("h2", "home-title", "What's New"), el("span", "home-lede", "The editor's latest changes, newest first"));
  what.append(head);
  const list = el("div", "home-news-list");
  list.id = "homenews";
  list.append(el("div", "home-note", "Loading…"));
  what.append(list);
  inner.append(start, what);
  box.append(inner);
  // (over the view, under its toasts and the loading card)
  const view = $("view");
  view.insertBefore(box, view.firstChild.nextSibling);
}

function paintStart() {
  const s = $("homestart");
  s.textContent = "";
  // (Load, the map button; a mod is opened from the top bar or Options' Quick Open: a design decision, 2026-11-18)
  s.append(el("h2", "home-title", "Load"));
  const last = local.get("last", null);
  const lastMod = (() => { try { return localStorage.getItem(LAST_MOD); } catch (e) { return null; } })();
  const mod = lastMod || null;      // (a plain string, edit/index.js)
  if (Array.isArray(last) && known(last[0], last[1])) {
    const m = mapName(last[0], last[1]);
    const b = el("button", "home-continue");
    b.type = "button";
    const body = el("span", "home-continue-b");
    body.append(el("span", "home-continue-k", "Continue"));
    const t = el("span", "home-continue-t");
    t.append(el("span", "home-continue-n", m.name));
    if (m.age) t.append(tag(m.age));
    body.append(t);
    if (mod) { const ml = el("span", "home-continue-m"); ml.append(icon(ICON.mod, "home-ic-s"), el("span", "", mod)); body.append(ml); }
    b.append(icon(TAB_ICONS.editorbtn, "home-continue-ic"), body, icon(ICON.go, "home-continue-go"));
    b.onclick = () => {
      b.disabled = true;
      // (the last mod first: its pieces then show on the map as it loads; topbar.js openMod asks about unsaved work)
      if (mod && S.mod !== mod) openMod(mod, { go: "none" });      // (Continue opens its own map, below)
      go(last[0], last[1]).catch(() => {}).finally(() => { b.disabled = false; });
    };
    s.append(b);
  }
  const row = el("div", "home-row");
  const map = el("button", "home-btn home-btn-map");
  map.type = "button";
  map.append(icon(ICON.map), el("span", "", "Load Map"));
  map.onclick = (e) => { e.stopPropagation(); $("areabtn").click(); };
  row.append(map);
  s.append(row);
  // the recent maps (the Area menu's Recent: "Area" or "Area/Set")
  const lastKey = Array.isArray(last) ? last.join("/") : "";      // (the one Continue opens is not listed twice)
  const recents = local.get("recentAreas", []).filter((n) => known(...n.split("/")) && n !== lastKey && !(Array.isArray(last) && n === last[0])).slice(0, 6);
  if (recents.length) {
    s.append(el("div", "home-sub", "Recent"));
    const ul = el("div", "home-recent");
    for (const r of recents) {
      const [area, set] = r.split("/");
      const m = set ? mapName(area, set) : { name: mapName(area).name, age: "" };
      const b = el("button", "home-ri");
      b.type = "button";
      b.append(icon(ICON.pin, "home-ic-s"), el("span", "home-ri-n", m.name));
      if (m.age) b.append(tag(m.age));
      b.onclick = () => (set ? go(area, set) : goArea(area));
      ul.append(b);
    }
    s.append(ul);
  }
}
const tag = (age) => el("span", "agetag " + age.toLowerCase(), age);      // (as the Area menu writes it, topbar.js ageTag)

// ---- What's New ------------------------------------------------------------------------------------------------------
// a commit's subject, short: its part before a quote in brackets at its end (the pattern below), and its area ("Logic graph: ...") as a tag
export function tidy(subject) {
  let s = String(subject || "").trim();
  s = s.replace(/\s*\((?:the owner|owner)\b[^)]*\)?\s*$/i, "").replace(/\s*\(the owner[\s\S]*$/i, "").trim();
  let area = "";
  const m = /^([A-Z][\w /&'+-]{1,28}?):\s+(.+)$/.exec(s);
  if (m) { area = m[1]; s = m[2]; }
  s = s.charAt(0).toUpperCase() + s.slice(1);
  return { area, text: s };
}
// the tab a change belongs to, by its area (or its words when it has none): its icon and colour as the top bar draws them (style.css #editorbtn ...)
const TABS = [
  { re: /logic|focus|gate|action|trigger|wire/i, name: "Logic", id: "graphbtn", color: "#3fc1b0" },
  { re: /ground|terrain|brush|grass/i, name: "Ground", id: "groundbtn", color: "#b98a5e" },
  { re: /brain|\bai\b|enemy think/i, name: "Brain", id: "brainbtn", color: "#4fae62" },
  { re: /dialogue|words|npc|talk|speech/i, name: "Dialogue", id: "wordsbtn", color: "#e8c84a" },
  { re: /\bmodels?\b|model viewer/i, name: "Models", id: "modelsbtn", color: "#f47c9b" },
  { re: /save manager|live save|save edit|trainer|teleport/i, name: "Save Manager", icon: ICON.live, color: "#f5a552" },
  { re: /object|piece|toolbox|tile|kit\b|seal|spider|door/i, name: "Objects", id: "toolboxbtn", color: "#f0943a" },
];
function tabOf(area, text) {
  const t = TABS.find((x) => x.re.test(area)) || (!area && TABS.find((x) => x.re.test(text.slice(0, 60)))) || { name: "Editor", id: "editorbtn", color: "#d98a50" };
  return { name: t.name, color: t.color, icon: t.icon || TAB_ICONS[t.id] || "" };
}
const dayOf = (iso) => {
  const d = new Date(iso);
  if (!Number.isFinite(d.getTime())) return "";
  const today = new Date(), y = new Date(Date.now() - 864e5);
  const same = (a, b) => a.toDateString() === b.toDateString();
  return same(d, today) ? "Today" : same(d, y) ? "Yesterday" : d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
};
// a commit's own subject made readable when it has no note: sentence case, its clauses as sentences, a full stop at the end
export function polish(text) {
  let s = String(text || "").replace(/\s+/g, " ").trim();
  if (!s) return "";
  s = s.replace(/;\s+(\w)/g, (m, c) => ". " + c.toUpperCase());
  s = s.charAt(0).toUpperCase() + s.slice(1);
  if (!/[.!?"')]$/.test(s)) s += ".";
  return s;
}
// when a change was made, under its words: "Today, 2:32 pm", "Yesterday, ..." or "Mon 16 Nov, ..."
function stampOf(iso) {
  const d = new Date(iso);
  if (!Number.isFinite(d.getTime())) return "";
  const time = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const date = d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
  return `${date} · ${time}`;
}
// KEYS IN THE WORDS (a design decision, 2026-11-17): a note says
// {key:redo} where a key goes, and shows the user's own key for it (keymap.js), again whenever Keybinds changes one
const keyed = (s) => String(s || "").replace(/\{key:(\w+)\}/g, (m, id) => { try { return keymap.wordsOf(id) || "(no key)"; } catch (e) { return "(no key)"; } });
let unkeys = null;
// a note written in a commit's own message, so a developer can write one with its commit: a line
//   What's New (logic): Title | One or two plain sentences.
// (the tab in brackets is optional: editor, pieces, dialogue, logic, ground, brain, live)
export function noteInBody(body) {
  const m = /^What's New(?:\s*\((\w+)\))?:\s*(.+?)\s*\|\s*(.+)$/im.exec(String(body || ""));
  return m ? { tab: m[1] ? m[1].toLowerCase() : null, title: m[2].trim(), text: m[3].trim() } : null;
}
const TAB_BY_KEY = { editor: "Editor", pieces: "Objects", objects: "Objects", dialogue: "Dialogue", logic: "Logic", ground: "Ground", brain: "Brain", live: "Save Manager" };
// THE PART OF THE TOOL, A TAG (a design decision, 2026-11-18: every note's title ends "- Section of Tool Changed"; each Section a tag on the
// headers, a little square in a colour of its own for that part of the tool): "Piece cards - Pieces" → the title, and a Pieces
// tag in the Pieces colour. A note without one: its tab's name. Each part its own colour; one not listed: a colour from its name.
const SECTION_COLORS = [
  [/^(objects?|object studio|pieces?|tiles?|toolbox)$/i, "#f0943a"],   // the Objects button's orange
  [/^(npc )?dialogue|^npcs?$|^words$/i, "#e8c84a"],     // NPC Dialogue's yellow
  [/^logic/i, "#3fc1b0"],                              // Logic's teal
  [/^ground/i, "#b98a5e"],                             // Ground's earth brown
  [/^(brain|ai)/i, "#4fae62"],                         // Brain's green
  [/^save manager|^live|save edit|teleport/i, "#f5a552"],   // Save Manager's orange (its button's; one colour per part, 2026-11-18)
  [/^models?|model viewer/i, "#f47c9b"],               // Models' pink (its tab's)
  [/^play|^export|^build|^mods?\b/i, "#56c3e8"],        // Play, Export, the mod: sky blue
  [/^(options|top bar|menus?|ui|start( page)?|what's new|keybinds?)$/i, "#7aa2ff"],   // the tool's own frame: blue
  [/^perf|speed/i, "#c3cf5a"],                         // Performance: lime
  [/^editor|^view|^camera/i, "#d98a50"],               // the editor itself: the Editor tab's copper
];
export function sectionOf(title) {
  const m = /^(.*\S)\s+[-–—]\s+([^-–—]{2,30})$/.exec(String(title || "").trim());
  return m ? { title: m[1], section: m[2].trim() } : { title: String(title || ""), section: "" };
}
export function sectionColor(name) {
  const hit = SECTION_COLORS.find(([re]) => re.test(String(name || "").trim()));
  if (hit) return hit[1];
  let h = 0;
  for (const c of String(name || "")) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `hsl(${h} 62% 64%)`;
}
// ONE COLUMN, AS FAR BACK AS IT GOES (a design decision, 2026-11-18): a page of commits at a time; the next is asked for when the end of the list comes near (an IntersectionObserver on a marker after the
// last row, so nothing runs while it is far off or the start page is hidden), and its rows are added under the others, nothing redrawn.
const PAGE = 40;
let feed = null;      // {list, notes, skip, day, busy, done, more, io}
async function loadNews() {
  news = { entries: [] };
  if (feed && feed.io) feed.io.disconnect();
  const list = $("homenews");
  if (!list) return;
  // (the written notes for the changelog: web/whatsnew.json, by the commit's first 7 letters; asked once)
  const notes = await fetch("whatsnew.json", { cache: "no-cache" }).then((x) => (x.ok ? x.json() : {})).catch(() => ({}));
  const more = el("div", "home-more", "Loading…");
  feed = { list, notes: notes || {}, skip: 0, day: null, busy: false, done: false, more, io: null };
  list.replaceChildren(more);
  const f = feed;
  if (typeof IntersectionObserver === "function") {
    f.io = new IntersectionObserver((es) => { if (es.some((x) => x.isIntersecting)) nextPage(f); }, { root: $("home"), rootMargin: "0px 0px 900px 0px" });
    f.io.observe(more);
  }
  await nextPage(f);
  if (!unkeys) unkeys = keymap.onChange(() => { for (const n of document.querySelectorAll("#homenews [data-keyed]")) n.textContent = keyed(n.dataset.keyed); });
}
// the next page of the changelog, under the rows already shown; then again at once while the marker is still in reach (a tall window, or hidden
// notes leaving a page short)
async function nextPage(f) {
  if (f.busy || f.done || f !== feed) return;
  f.busy = true;
  const r = await api.get(`/api/changelog?n=${PAGE}&skip=${f.skip}`).catch(() => null);
  f.busy = false;
  if (f !== feed) return;
  const got = (r && r.entries) || [];
  f.skip += got.length;
  if (got.length < PAGE) f.done = true;
  const entries = got.filter((e) => !(f.notes[String(e.hash || "").slice(0, 7)] || {}).hide && !/^What's New:\s*hide\s*$/im.test(e.body || ""));
  const frag = document.createDocumentFragment();
  addRows(f, entries, frag);
  f.list.insertBefore(frag, f.more);
  if (f.done) {
    if (f.io) f.io.disconnect();
    if (!f.list.querySelector(".home-ni")) f.more.replaceWith(el("div", "home-note", r ? "Nothing new to show." : "Couldn't load the changes."));
    else f.more.remove();
    return;
  }
  // (still in reach once the rows are in: one more, after this frame's layout)
  requestAnimationFrame(() => { if (f === feed && !f.done) { const h = $("home"); if (h && !h.hidden && f.more.getBoundingClientRect().top < h.getBoundingClientRect().bottom + 900) nextPage(f); } });
}
// [commit, its note] for each row What's New shows: a commit's note is whatsnew.json's (by its first 7 letters), else the line in its own message,
// else none (its heading is shown, tidied). whatsnew.json's may be a LIST of notes (a release commit holds many changes): a row for each
export function rowsOf(entries, notes) {
  const rows = [];
  for (const e of entries) {
    const own = (notes || {})[String(e.hash || "").slice(0, 7)];
    const list = Array.isArray(own) ? own.filter((x) => x && x.text) : [];
    if (list.length) for (const n of list) rows.push([e, n]);
    else rows.push([e, (!Array.isArray(own) && own) || noteInBody(e.body)]);
  }
  return rows;
}
function addRows(f, entries, list) {
  const notes = f.notes;
  for (const [e, n] of rowsOf(entries, notes)) {
    const raw = tidy(e.subject);
    const parts = sectionOf((n && n.title) || raw.area);
    const title = parts.title;
    const text = (n && n.text) || polish(raw.text);
    const t = tabOf((n && n.tab && TAB_BY_KEY[n.tab]) || parts.section || title, text);
    if (t.name === "Brain" && !hasFeature("brain")) continue;      // (news of a part this build leaves out: features.js)
    const d = dayOf(e.date);
    if (d !== f.day) { f.day = d; list.append(el("div", "home-day", d)); }
    const sec = parts.section || t.name;
    const item = el("div", "home-ni");
    item.style.setProperty("--tabc", t.color);
    const a = el("span", "home-ni-a");
    a.innerHTML = t.icon;
    a.append(el("span", "", title || t.name));
    const tag = el("span", "home-ni-sec", sec);
    tag.style.setProperty("--secc", sectionColor(sec));
    a.append(tag);
    const words = el("span", "home-ni-t", keyed(text));
    if (/\{key:/.test(text)) words.dataset.keyed = text;      // (filled again when a key changes)
    item.append(a, words);
    const when = stampOf(e.date);
    if (when) { const w = el("time", "home-ni-d", when); w.dateTime = e.date; item.append(w); }
    list.append(item);
  }
}

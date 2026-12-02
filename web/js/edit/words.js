// NPC DIALOGUE (the Words panel, renamed 2026-11-16. Its aim: every NPC's text in one place, easy to follow and change, with every edit undoable, showing
// where the multiple choice questions are, the dialogue trees, and which parts set flags).
// It fills the 3D view, like the Logic graph (a design decision, 2026-11-16): a bar on top (the tabs, Close), the tab's list on the left (it can be hidden), the open person's talk on the canvas, the picked node's
// panel on the right. The left rail's button opens and closes it; it closes the Toolbox and the Logic graph while it shows, and they close it. Views:
//   Find            everyone who speaks (GET /api/words?all=1), as a list laid out like the Pieces list: the groups down the left (People, Scenes,
//                   Minigames, Signs, Navi, Shared), a bar (search, Child / Adult, By place / A to Z), a row per speaker (a small picture,
//                   the name, where they stand, the age, how many lines); only the rows near the view are on the page. A click opens their talk on the
//                   canvas. Typed words filter the list at once; Lines shows every line of the game's text that has them, grouped by who speaks
//                   (GET /api/words?q=). While no talk is open the list fills the whole panel; a line found opens its speaker's talk at that line (a
//                   design decision, 2026-11-16: full screen, the node graph opening with the NPC; 2026-11-18: tidy lists and groups with a
//                   search, laid out as a list like the Pieces list).
//                   Game names (on the page's bar) shows the names the files use, in the list and on the canvas (a design decision, 2026-11-18).
//   A game person   their talk as nodes and arrows (dialogue.js; GET /api/words?file=): every part, its boxes, questions and answers, the flags it checks and
//                   sets. Words, animations and moods change through the level's `words` list; the shape is the game's (a padlock, WIP).
//   Your people     every character of the level as a tile; a tile opens their talk on the same canvas, where it is built: boxes, questions with 2 to 4
//                   answers, flags, flag checks, items given, talks for later in the story (a design decision, 2026-11-16). Written as the character (changes.upsertCharacter, one undo step each).
//   Your changes    every changed line of the level, with what the game had, and Put back on each (and on all).
// A line change is one entry of the level's `words` list (changes.setWord, edit/changes.js): Ctrl+Z undoes it like any other edit, and it is saved and
// built with the level (oot/words.py: the English text files). Nothing here has been seen in the game.
// `who(type)` opens the talk of a placed game person, `mine(hash)` of a person of your own (the Speech / Open in NPC Dialogue buttons of the piece panel).
//   installWords(editor, changes) → {open(), close(), toggle(), find(q), speaker(file), who(type), has(type), mine(hash?), isOpen, win, view, dialogue, dispose}
import { h } from "./dom.js";
import { windows } from "../win.js";
import { TAB_ICONS } from "../tabs.js";
import { pagesOf, editor as speechEditor, replaceIn } from "./speech.js";
import { dialogue, tipTab } from "./dialogue.js";
import { STARTS } from "./cutstudio.js";

const NAME = "NPC Dialogue";      // (2026-11-16: the Words panel, renamed)
const ICON = TAB_ICONS.wordsbtn;      // (its tab's icon, tabs.js: one icon per part of the tool, 2026-11-18)
const plain = (t) => String(t || "").replace(/\{[^}]*\}/g, " ").replace(/\s+/g, " ").trim();
// a line as it reads, its curly marks ({anim:Sad}, {pause:1}, a page break) kept apart so they are seen but stay out of the way
// (read as plain words: the marks are left out, a new page shows as a small sign, and the game's own line breaks as spaces. The box that changes a line shows
// everything, marks and breaks, as it is saved)
// (speech.js: colours and sizes shown as they are, a new page as a small sign, the other marks left out; `chips`: the animations as small chips)
const flagName = (n) => String(n || "").replace(/_/g, " ");
const stemOf = (file) => String(file || "").split("/").pop().replace(/\.msbt$/, "");
// small pictures (16 x 16, stroked: the same hand as the wire icons)
const circle = (cx, cy, r) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;
const ICONS = {
  talk: "M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z",
  ask: "M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2zM6.7 6.3a1.4 1.4 0 1 1 2 1.2c-.4.3-.7.5-.7 1",
  answer: "M4 3v4.5a2 2 0 0 0 2 2h6.5M10 7l2.5 2.5L10 12",
  place: `M8 14.2s4.2-4 4.2-7.5a4.2 4.2 0 0 0-8.4 0C3.8 10.2 8 14.2 8 14.2z${circle(8, 6.7, 1.4)}`,
  on: `${circle(8, 8, 5.6)}M5.4 8.2l1.8 1.8 3.4-3.7`,
  off: `${circle(8, 8, 5.6)}M6 6l4 4M10 6l-4 4`,
  part: "M3 4h10M3 8h10M3 12h6",
  boxes: "M2.5 3.5h9v6h-9zM5 12.5h8.5v-6",
  find: `${circle(7, 7, 4)}M10 10l3.5 3.5`,
  chevron: "M6 3.5 10.5 8 6 12.5",
  down: "M3.5 6 8 10.5 12.5 6",
  up: "M3.5 10 8 5.5 12.5 10",
  back: "M10 3.5 5.5 8l4.5 4.5",
  sign: "M3 3.5h10v5.5H3zM8 9v4.5M5.5 13.5h5",
  item: "M3.5 7h9a1 1 0 0 1 1 1v4.5a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1zM2.6 7.4 4 3.5h8l1.4 3.9M8 7v2.5",
  person: `${circle(8, 5.3, 2.5)}M3.2 13.5c.5-2.8 2.4-4.2 4.8-4.2s4.3 1.4 4.8 4.2`,
  flag: "M4 14V2.5M4 3h8l-1.8 2.7L12 8.5H4",
  swap: "M3 5.5h9M9.5 3 12 5.5 9.5 8M13 10.5H4M6.5 8 4 10.5 6.5 13",
  undo: "M5.5 4 3 6.5 5.5 9M3 6.5h6.5a3.5 3.5 0 0 1 0 7H7",
  redo: "M10.5 4 13 6.5 10.5 9M13 6.5H6.5a3.5 3.5 0 0 0 0 7H9",
  x: "M4 4l8 8M12 4l-8 8",
  film: "M2 4.5h8.5v7H2zM10.5 7l3.5-2v6l-3.5-2",
  side: "M2.5 3.5h11v9h-11zM6 3.5v9",
  all: "M3 3h4v4H3zM9 3h4v4H9zM3 9h4v4H3zM9 9h4v4H9z",
  scene: "M2.5 6h11v7.5h-11zM2.5 6l1-3h10l-1 3M6.5 3 5.5 6M10.5 3l-1 3",
  game: "M5 2.5h6v3.2a3 3 0 0 1-6 0zM5 3.5H3.2a2 2 0 0 0 2 3M11 3.5h1.8a2 2 0 0 1-2 3M8 8.7v3M5.5 13.5h5",
  navi: `${circle(8, 8.5, 2)}M6.3 7.3C4.5 4.3 2 5 2.5 7.5S5 9.6 6.1 9M9.7 7.3c1.8-3 4.3-2.3 3.8.2S11 9.6 9.9 9`,
  shared: "M8 2.5l5.5 3-5.5 3-5.5-3zM2.5 8.5 8 11.5l5.5-3M2.5 11 8 14l5.5-3",
  code: "M5.5 4.5 2 8l3.5 3.5M10.5 4.5 14 8l-3.5 3.5",
  sort: "M4.5 3v10M2.5 11l2 2 2-2M8.5 4h5M8.5 8h4M8.5 12h3",
  enemy: "M3.5 7.5a4.5 4.5 0 0 1 9 0v2l-1.5 1v2.5h-6V10.5l-1.5-1zM6 7.6h.01M10 7.6h.01M7 13v-1.5M9 13v-1.5",
  crown: "M2.5 12.5h11M3 11 2 5l3.5 2.5L8 3l2.5 4.5L14 5l-1 6z",
  lines: "M5.5 4h8M5.5 8h8M5.5 12h5M2.5 4h.01M2.5 8h.01M2.5 12h.01",
  chart: "M2.5 2.5h4.5v3H2.5zM9 10.5h4.5v3H9zM4.75 5.5v3.5a1.5 1.5 0 0 0 1.5 1.5H9",
};
// THE LIST OF EVERYONE (Find): the groups and regions the server sorts speakers into (oot/words.py GROUPS, REGIONS; from the files: a speaker's age from its
// name, the maps it stands in or a scene's cast), the row and heading heights the list is cut at, and the room above and below the view kept drawn
const GROUPS = [["all", "All", "all"], ["People", "People", "person"], ["Scenes", "Scenes", "scene"], ["Minigames", "Minigames", "game"], ["Signs", "Signs", "sign"],
  ["Navi", "Navi", "navi"], ["Shared", "Shared", "shared"]];
const GROUP_ICON = Object.fromEntries(GROUPS.map(([id, , i]) => [id, i]));
const REGIONS = ["Kokiri", "Hyrule Field", "Castle Town", "Kakariko", "Death Mountain", "Zora's", "Lake Hylia", "Gerudo", "Ganon's Castle", "Boss stages", "Sages"];
const AGES = [["all", "All"], ["child", "Child"], ["adult", "Adult"]];
export const ROW_H = 30, HEAD_H = 30;
const NEAR_PX = 360;
const collator = typeof Intl !== "undefined" ? new Intl.Collator(undefined, { numeric: true, sensitivity: "base" }) : { compare: (a, b) => (a < b ? -1 : a > b ? 1 : 0) };
// a speaker as the list wants it: an editor's server from before the sorting (2026-11-18) gives only file, who, kind and lines
export const normSpeaker = (x) => (x && x.group ? x : { ...x, name: x.who, stem: String(x.file || "").split("/").pop().replace(/\.msbt$/, ""), age: "",
  group: x.kind === "People" ? "People" : x.kind === "Navi" ? "Navi" : "Signs", region: "", area: "" });
// the speakers a list shows: in the picked group, of the picked age (one in both ages is in both), holding every word typed (in its name, its file's name,
// where it stands); sorted by name (Goron 2 before Goron 10), or by the file's name when the game's names are shown. counts: how many each group has so
export function pickSpeakers(all, { group = "all", age = "all", q = "", raw = false } = {}) {
  const terms = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  const hay = (x) => `${x.name} ${x.stem} ${String(x.stem).replace(/_/g, " ")} ${x.area} ${x.region} ${x.who} ${(x.subs || []).map((t) => t.name).join(" ")}`.toLowerCase();
  const base = (all || []).filter((x) => (age === "all" || x.age === age || x.age === "both") && (!terms.length || terms.every((t) => hay(x).includes(t))));
  const counts = new Map([["all", base.length]]);
  for (const x of base) counts.set(x.group, (counts.get(x.group) || 0) + 1);
  const key = (x) => (raw ? x.stem : x.name);
  const rows = base.filter((x) => group === "all" || x.group === group).sort((a, b) => collator.compare(key(a), key(b)) || collator.compare(a.file, b.file));
  return { rows, counts };
}
// A SPEAKER'S PARTS AS ROWS UNDER IT (a design decision, 2026-11-18): Enemy Tips' enemies, in the
// game's order, after its row while it is unfolded (open: the files unfolded); with words typed, only the enemies they name (Gohma: Gohma, Gohma Egg ...)
export function withSubs(entries, { open = new Set(), q = "" } = {}) {
  const terms = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  const out = [];
  for (const x of entries) {
    out.push(x);
    if (x.head || !(x.subs || []).length) continue;
    const subs = terms.length ? x.subs.filter((t) => terms.every((w) => `${t.name} ${t.key}`.toLowerCase().includes(w))) : open.has(x.file) ? x.subs : [];
    for (const t of subs) out.push({ sub: t, parent: x });
  }
  return out;
}
// A GAME PERSON'S LINES AS A SCRIPT (a design decision, 2026-11-19: an easier way to find and edit a line without digging through the flow
// charts, well grouped and spaced): {sections: [{key, entry?, when?, name?, kind?, rest?, labels}], kinds: Map label -> "ask" | "answer"}.
// One section per talk, the usual talk ("Talk") first and the others in the game's order, each line once, in the section that says it first, in the order
// it is said; Navi's tips one section per enemy instead; the lines no talk says last. Every line of the file is in exactly one section.
export function scriptOf(src) {
  const file = src && src.file, have = new Set(((src && src.lines) || []).map((l) => l.label));
  const used = new Set(), kinds = new Map(), sections = [];
  const take = (labels, l, kind) => { if (have.has(l) && !used.has(l)) { used.add(l); labels.push(l); if (kind) kinds.set(l, kind); } };
  const mine = (x) => !x.file || x.file === file;
  if (Array.isArray(src.parts) && src.parts.length) {
    for (const p of src.parts) { const labels = []; for (const l of p.labels || []) take(labels, l); if (labels.length) sections.push({ key: "tip:" + p.key, name: p.name, kind: p.kind || "", labels }); }
  } else {
    const talks = (src.talks || []).map((t, i) => [t, i]).sort((a, b) => (b[0].entry === "Talk") - (a[0].entry === "Talk") || a[1] - b[1]);
    for (const [t, i] of talks) {
      const labels = [];
      const walk = (steps) => {
        for (const s of steps || []) {
          if (!s || typeof s !== "object") continue;
          if (typeof s.at === "string" && mine(s)) take(labels, s.at, s.choice ? "ask" : null);
          for (const o of s.choice || []) { if (o && typeof o.at === "string" && mine(o)) take(labels, o.at, "answer"); walk(o && o.then); }
          for (const o of s.cases || []) walk(o && o.then);
          for (const g of s.together || []) walk(g);
          walk(s.then); walk(s.else);
        }
      };
      walk(t.steps);
      if (labels.length) sections.push({ key: `talk:${i}:${t.entry}`, entry: String(t.entry || ""), when: typeof t.when === "string" ? t.when : null, labels });
    }
  }
  // the lines no talk says: by the first word of their labels when there are many (Malon: Mask, Ocarina, Near), a word with few lines in Other lines
  const rest = [...have].filter((l) => !used.has(l));
  if (rest.length > 12) {
    const by = new Map();
    for (const l of rest) { const w = /^\d/.test(l) ? "#" : l.split(/_|(?=[A-Z][a-z])/).filter(Boolean)[0] || "#"; if (!by.has(w)) by.set(w, []); by.get(w).push(l); }
    const small = [];
    for (const [w, ls] of by) { if (ls.length >= 3 && w !== "#" && by.size > 1) sections.push({ key: "rest:" + w, rest: true, word: w, labels: ls }); else small.push(...ls); }
    if (small.length) sections.push({ key: "rest", rest: true, labels: rest.filter((l) => small.includes(l)) });
  } else if (rest.length) sections.push({ key: "rest", rest: true, labels: rest });
  return { sections, kinds };
}
// a section's name: the usual talk, a talk's own name without the person's file name before it (Npc_Hylia_Malon_Adult_Talk_Move: Talk Move), an enemy
export function sectionName(sec, stem = "", raw = false) {
  if (sec.rest) return sec.word ? sec.word : "Other lines";
  if (sec.name) return sec.name;
  if (raw) return sec.entry;
  if (sec.entry === "Talk") return "Usual talk";
  const e = stem && sec.entry.startsWith(stem + "_") ? sec.entry.slice(stem.length + 1) : sec.entry;
  return e.replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").trim() || sec.entry;
}
// rows under a heading per region, in the order the game's places come (Kokiri first), the unplaced last
export function byPlace(rows) {
  const by = new Map();
  for (const x of rows) { const k = x.region || ""; if (!by.has(k)) by.set(k, []); by.get(k).push(x); }
  const order = REGIONS.filter((r) => by.has(r)).concat([...by.keys()].filter((r) => r && !REGIONS.includes(r)).sort(), by.has("") ? [""] : []);
  const out = [];
  for (const r of order) { out.push({ head: r || "Elsewhere", n: by.get(r).length }); out.push(...by.get(r)); }
  return out;
}
// A SMALL PICTURE FOR A SMALL SQUARE (the Pieces list's way, maker/thumbs.js thumbAt, without its 3D renderer): the stored picture of a character, shrunk once
// per type and size to what the row shows, so a long list decodes and draws a few thousand pixels a row, not 192 x 192. No stored picture: the row keeps its
// sign. Asked for only when its row comes near the view.
const pics = new Map();
const picPx = (css) => { const want = css * Math.min(3, (typeof window !== "undefined" && window.devicePixelRatio) || 1); return [32, 48, 64, 96, 128].find((p) => p >= want) || 192; };
function smallPic(type, px) {
  const k = `${type}@${px}`;
  if (!pics.has(k)) {
    pics.set(k, fetch(`/api/thumb?type=${encodeURIComponent(type)}`)
      .then((r) => (r.ok && /png/.test(r.headers.get("Content-Type") || "") ? r.blob() : null))
      .then(async (b) => {
        if (!b) return null;
        if (typeof createImageBitmap !== "function") return URL.createObjectURL(b);
        const bmp = await createImageBitmap(b);
        const sc = px / Math.max(bmp.width, bmp.height);
        if (sc >= 1) { if (bmp.close) bmp.close(); return URL.createObjectURL(b); }
        const c = document.createElement("canvas");
        c.width = Math.max(1, Math.round(bmp.width * sc)); c.height = Math.max(1, Math.round(bmp.height * sc));
        const g = c.getContext("2d");
        g.imageSmoothingQuality = "high";
        g.drawImage(bmp, 0, 0, c.width, c.height);
        if (bmp.close) bmp.close();
        const out = await new Promise((ok) => c.toBlob(ok, "image/png"));
        return URL.createObjectURL(out || b);
      }).catch(() => null));
  }
  return pics.get(k);
}
const ico = (name, cls = "") => { const s = h("span.wd-ico" + (cls ? "." + cls : ""), { "aria-hidden": "true" }); s.innerHTML = `<svg viewBox="0 0 16 16"><path d="${ICONS[name] || ""}"/></svg>`; return s; };
const spaced = (s) => String(s || "").replace(/([a-z0-9])([A-Z])/g, "$1 $2");
// a flag of the game in fewer words: the speaker's own name taken off the front, "IsGet.Item X" as "Has X", "X IsCompleted Exp" as "X done"
export function flagWords(name, stem = "") {
  let n = String(name || "").replace(/_/g, " ").trim();
  const own = String(stem || "").replace(/_/g, " ");
  if (own) n = n.split(own + " ").join("").split(own).join("");      // (the speaker's own name, wherever it stands in the flag's)
  n = n.replace(/\bNPC \w+ \d{3}(?: (?:Child|Adult))?(?= |$)/gi, "").replace(/^HaveTalked Special\.?/, "Talked: ").replace(/ Event\d+$/, "");
  n = n.replace(/^IsGet\.(?:Item )?/, "Has ").replace(/\bIsCompleted\b/, "done").replace(/ Exp$/, "").replace(/^Get (?=.* done$)/, "");
  n = spaced(n.replace(/\./g, " ")).replace(/\s+/g, " ").trim();
  return n ? n[0].toUpperCase() + n.slice(1) : String(name || "");
}
// when a line is said, as chips: the crumbs of GET /api/words?context= (oot/words.py context) read back into what each is
export function whenChips(list, stem = "") {
  const out = [], seen = new Set();
  const add = (kind, icon, text, title) => { const k = kind + "|" + text; if (seen.has(k)) return; seen.add(k); out.push(h("span.wd-wchip." + kind, { title }, ico(icon), h("span", text))); };
  for (const s of list || []) {
    let m;
    if ((m = /^When Link talks to them(?:, once (.*) is set)?$/.exec(s))) { add("talk", "talk", "Link talks to them", ""); if (m[1]) add("on", "on", flagWords(m[1], stem), `Flag ${m[1]} is set`); }
    else if ((m = /^In the part "(.*)"$/.exec(s))) add("part", "part", spaced(m[1]), `Section ${m[1]}`);
    else if ((m = /^after answering "(.*)"$/.exec(s))) add("answer", "answer", `“${m[1]}”`, "After this answer");
    else if (s === "an answer to the question") add("answer", "answer", "An answer", "");
    else if ((m = /^(.*) is not set$/.exec(s))) add("off", "off", flagWords(m[1], stem), `Flag ${m[1]} not set`);
    else if ((m = /^(.*) is set$/.exec(s))) add("on", "on", flagWords(m[1], stem), `Flag ${m[1]} is set`);
    else add("part", "flag", s, s);
  }
  return out;
}
const tidy = (q) => String(q || "").split(".").pop().replace(/^Event(Query|Trigger)?/, "").replace(/([a-z])([A-Z])/g, "$1 $2");

export function installWords(editor, changes, { api = null } = {}) {
  const offs = [];
  const get = api || ((url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status))))));
  const toast = (m, k = "info") => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, { ms: 3000 }) : undefined);
  let win = null, railBtn = null;
  // tab: the list on the left (find | mine | changes); shown: what the canvas has (talk: a game person | person: your own | null)
  let foundFor = "";      // (the words the lines found were asked for: typed since, and they are not the answer yet)
  let tab = "find", shown = null, q = "", found = null, busy = false, open = null, openFile = null, editing = null;
  let editEl = null;          // {id, el}: the open speech box, kept over a repaint so what is being typed is not lost
  const own = new Map();      // "file\nlabel" -> the game's own text (as it is learnt from a search, a conversation or a look-up)
  const key = (f, l) => f + "\n" + l;
  const asking = new Set();   // keys whose game text has been asked for and not answered yet (the Changes tab)
  const animsOf = new Map();  // file -> the animations its lines name (the Animation list of the box that changes a line)
  const learn = (f, l, text) => {
    own.set(key(f, l), text);
    for (const m of String(text || "").matchAll(/\{anim:([^{}]+)\}/g)) { if (!animsOf.has(f)) animsOf.set(f, new Set()); animsOf.get(f).add(m[1]); }
  };
  // WHO, WHERE AND WHEN (a design decision, 2026-11-15): GET /api/words?context=<file>, asked once
  // per speaker: where the speaker stands, and for each line the way through the talk that leads to it
  const ctx = new Map();      // file -> {where: [...], when: {label: [crumb]}} | "asked"
  function context(file) {
    if (ctx.has(file)) return ctx.get(file) === "asked" ? null : ctx.get(file);
    ctx.set(file, "asked");
    get("/api/words?context=" + encodeURIComponent(file)).then((d) => { ctx.set(file, d || { where: [], when: {} }); paint(); }, () => { ctx.set(file, { where: [], when: {} }); });
    return null;
  }
  const whenOf = (file, label) => { const c = ctx.get(file); const w = c && c !== "asked" && c.when ? c.when[label] : null; return w && w.length ? w : null; };
  const now = (f, l, game) => { const m = changes.wordOf ? changes.wordOf(f, l) : null; return m === null || m === undefined ? game : m; };
  const changed = (f, l) => !!changes.wordOf && changes.wordOf(f, l) !== null && changes.wordOf(f, l) !== undefined;
  const count = () => (changes.words ? changes.words().length : 0);

  // ---- the stage: over the 3D view, as the Logic graph is ----
  // (before 2026-11-16 a panel of the left dock that could pop out as a window; a small side window was too small)
  let bar = null, side = null, main = null, sideBtn = null;
  let sideShut = false;
  try { sideShut = localStorage.getItem("zm.dialogue.side") === "0"; } catch (e) { /* */ }
  const viewEl = () => document.getElementById("view") || document.body;
  function make() {
    if (win) return win;
    bar = h("div.lg-bar.dgs-bar");
    side = h("aside.dgs-side.wd-body", { "aria-label": "List" });
    main = h("div.dgs-main");
    const stage = h("section.dgs", { hidden: true, "aria-label": NAME, "data-k": "dialogue", tabindex: "-1" }, bar, h("div.dgs-body", side, main));
    viewEl().append(stage);
    // (`win`: what the rest of the editor and the tests knew of the old window: its element, its body, open and close)
    win = { el: stage, body: stage, get isOpen() { return !stage.hidden; }, open: () => show(), close: () => close(), front() {}, dispose() { stage.remove(); } };
    return win;
  }
  // the panels of the left dock (the Toolbox, Wiring): one thing on the left at a time, as with the Logic graph
  const leftPanels = () => windows.list().map((id) => windows.get(id)).filter((w) => w && w.panel && w.isOpen && w.el.closest && w.el.closest("#dockleft"));
  const graph = () => changes.graph || null;
  const onDock = (e) => { if (isOpen() && e.detail && e.detail.side === "left" && leftPanels().length) close(); };
  addEventListener("dock:changed", onDock);
  offs.push(() => removeEventListener("dock:changed", onDock));
  // its keys are its own while it shows: the 3D view's actions are muted (its Delete never deletes a piece), but for Undo and Redo
  if (changes.input && changes.input.mute) offs.push(changes.input.mute((action) => isOpen() && action !== "undo" && action !== "redo"));
  function rail() {
    const r = document.getElementById("railleft");
    if (!r || railBtn) return;
    railBtn = h("button.railbtn", { type: "button", id: "wordsbtn", "aria-label": NAME });
    railBtn.innerHTML = ICON;
    railBtn.dataset.tip = `${NAME}`;
    railBtn.onclick = () => (isOpen() ? close() : show());
    r.append(railBtn);
  }
  const isOpen = () => !!win && win.isOpen;
  function paintRail() { if (railBtn) { railBtn.classList.toggle("on", isOpen()); railBtn.setAttribute("aria-expanded", String(isOpen())); railBtn.classList.toggle("has", count() > 0); } }
  function show() {
    make();
    if (!isOpen()) {
      for (const w of leftPanels()) w.close();      // (before it shows: their closing is not one opened beside it)
      const g = graph();
      if (g && g.isOpen && !g.popped) g.close();
      win.el.hidden = false;
      document.body.classList.add("dgs-open");
      // (Lines first, each time it opens: a design decision, 2026-11-19; Chart is a click away, for this visit)
      if (prefs.view !== "lines") { prefs.view = "lines"; savePrefs(); }
    }
    paint();
    paintRail();
    const inp = fv && fv.input;
    if (inp && tab === "find" && !shown) inp.focus({ preventScroll: true });
    else win.el.focus({ preventScroll: true });
    return api_;
  }
  function close() {
    if (win && isOpen()) {
      if (dlg) dlg.keepTyped();
      win.el.hidden = true;
      document.body.classList.remove("dgs-open");
    }
    paintRail();
    return api_;
  }
  function setSide(open) {
    sideShut = !open;
    try { localStorage.setItem("zm.dialogue.side", open ? "1" : "0"); } catch (e) { /* */ }
    paint();
  }

  // ---- asking the server ----
  let asked = 0;
  function find(text) {
    q = String(text || "");
    tab = "find";
    const mine = ++asked;
    if (!q.trim()) { found = null; busy = false; paint(); return Promise.resolve(null); }
    busy = true; paint();
    return get("/api/words?q=" + encodeURIComponent(q)).then((d) => {
      if (mine !== asked) return null;
      found = d; busy = false; foundFor = q;
      for (const g of d.groups || []) for (const l of g.lines) learn(g.file, l.label, l.text);
      if (hits === "names" && Array.isArray(everyone) && !pickSpeakers(everyone, { q }).rows.length && (d.groups || []).length) hits = "lines";      // (no one anywhere has the name: the lines)
      paint();
      return d;
    }, () => { if (mine === asked) { found = { groups: [], total: 0, error: true }; busy = false; paint(); } return null; });
  }
  function speaker(file) {
    if (shown === "talk" && openFile === file && open && !open.error) { paint(); return Promise.resolve(open); }      // (open already: kept as it is)
    shown = "talk"; openFile = file; open = null; personId = null;
    paint();
    return get("/api/words?file=" + encodeURIComponent(file)).then((d) => {
      if (openFile !== file) return null;
      open = d;
      for (const l of d.lines || []) learn(file, l.label, l.text);
      paint();
      return d;
    }, () => { if (openFile === file) { open = { file, who: file, lines: [], talks: [], error: true }; paint(); } return null; });
  }

  // ---- one line: as it reads, changed or not; a click opens its box ----
  function lineRow(file, label, game, { prefix = null, cls = "", chips = false, when = false, go = false } = {}) {
    learn(file, label, game);
    const text = now(file, label, game), isChanged = changed(file, label);
    const id = key(file, label);
    if (editing === id && !go) return editBox(file, label, game, text);
    const n = String(text || "").split("{0.4}").length;
    const row = h("button.wd-line" + (isChanged ? ".changed" : "") + (cls ? "." + cls : ""), { type: "button", dataset: { file, label },
      title: go ? "Open at this line" : isChanged ? "Changed by you" : "Change this line" },
      ico(cls === "ask" ? "ask" : cls === "answer" ? "answer" : "talk", "lead"),
      h("div.wd-linebody", prefix ? h("span.wd-pre", prefix) : null, pagesOf(text, { chips })),
      h("span.wd-side", n > 1 ? h("span.wd-boxes", { title: `${n} boxes` }, ico("boxes"), String(n)) : null,
        isChanged ? h("span.wd-badge", { "aria-label": "changed" }, "changed") : null));
    row.onclick = go ? () => openAt(file, label) : () => { editing = id; editEl = null; paint(); };
    const w = when ? whenOf(file, label) : null;
    return w ? h("div.wd-linewrap", row, h("div.wd-when", { "aria-label": "When it is said" }, ...whenChips(w, stemOf(file)))) : row;
  }
  // who speaks, as a picture: the game's own picture of the character where the editor has one, else a sign for what the file is
  function face(file, big = false) {
    const stem = stemOf(file);
    const other = () => ico(/^EventFlowMsg\/Npc_/.test(file) ? "person" : /^ActorMsg\//.test(file) ? "item" : /^EventFlowMsg\//.test(file) ? "sign" : "talk");
    const box = h("span.wd-face" + (big ? ".big" : ""));
    if (/^(Npc|Enemy|Animal)_/.test(stem)) {
      const img = h("img", { src: `/api/thumb?type=${encodeURIComponent(stem)}`, alt: "", loading: "lazy", draggable: "false" });
      img.onerror = () => box.replaceChildren(other());
      box.append(img);
    } else box.append(other());
    return box;
  }
  // a speaker as a tile: picture, name, where they stand, how many lines; a click opens the whole conversation
  function whoTile(file, name, where, n, placed = false) {
    const b = h("button.wd-who" + (shown === "talk" && openFile === file ? ".on" : ""), { type: "button", title: "Open the whole conversation", dataset: { file } }, face(file),
      h("span.wd-whotext", h("span.wd-name", name), where ? h("span.wd-kind", placed ? ico("place") : null, where) : null),
      n === null || n === undefined ? null : h("span.wd-n", { title: "Lines" }, String(n)), ico("chevron", "go"));
    b.onclick = () => {
      if (sv && sv.file !== file && !sv.canLeave()) return;
      const words = tab === "find" && hits === "lines" && q.trim() ? q : "";
      speaker(file).then(() => { if (words && sv && sv.file === file && prefs.view !== "chart") sv.setFilter(words); });
    };
    return b;
  }
  // the box that changes a line (speech.js): the game's own speech box with the words in it, how full each box is, the colour and effect buttons, the words
  function editBox(file, label, game, text) {
    const id = key(file, label);
    if (editEl && editEl.id === id) return editEl.el;
    const done = () => { editing = null; editEl = null; paint(); };
    const name = (open && open.file === file && open.who) || (found && (found.groups.find((g) => g.file === file) || {}).who) || "";
    const box = speechEditor({ text, file, who: /^EventFlowMsg\/Npc_/.test(file) ? name : "", anims: [...(animsOf.get(file) || [])].sort(), changed: changed(file, label),
      onKeep: (v) => {
        try { changes.setWord(file, label, v, { own: game, label: "Words: change a line" }); } catch (e) { toast(String(e.message || e), "error"); return false; }
        done();
        return true;
      },
      onCancel: done,
      onBack: () => { try { changes.setWord(file, label, null, { label: "Words: put back" }); } catch (e) { toast(String(e.message || e), "error"); } done(); } });
    box.dataset.file = file; box.dataset.label = label;
    editEl = { id, el: box };
    return box;
  }

  // ---- A GAME PERSON'S LINES (view "lines", the default; the chart is the other view): every line they say as a list in sections (scriptOf), a filter,
  // and the speech box beside the list for the line picked, with the line before and after one click away. Made once per person and kept: a change
  // draws again only the rows whose words changed ----
  let sv = null;
  const shutSecs = new Set();      // "file\nsection key": the sections folded
  function viewSeg() {
    const b = (id, label, icon, title) => {
      const on = (prefs.view === "chart") === (id === "chart");
      const x = h("button" + (on ? ".on" : ""), { type: "button", "data-k": "words-view-" + id, "aria-pressed": String(on), title }, ico(icon), label);
      x.onclick = () => { if (prefs.view === id) return; if (id === "chart" && sv && !sv.canLeave()) return; prefs.view = id; savePrefs(); paint(); };
      return x;
    };
    return h("div.z-seg.wl-view", { role: "group", "aria-label": "Show as" }, b("lines", "Lines", "lines", "Every line as a list"), b("chart", "Chart", "chart", "The talk as boxes and arrows"));
  }
  function speakerName(file) {
    const sp = Array.isArray(everyone) ? everyone.find((x) => x.file === file) : null;
    return raw() ? stemOf(file) : (sp && sp.name) || (open && open.file === file && open.who) || stemOf(file).replace(/_/g, " ");
  }
  function scriptView() {
    const file = openFile;
    if (!(open && open.file === file)) { if (sv) { sv.dispose(); sv = null; } return { el: h("div.dgs-empty", h("div", "Looking…")) }; }
    if (open.error) { if (sv) { sv.dispose(); sv = null; } return { el: h("div.dgs-empty", h("strong", "Couldn't read this talk"), h("p", "Try again.")) }; }
    if (sv && sv.file === file && sv.src === open && sv.raw === raw()) { sv.refresh(); return sv; }
    const keep = sv && sv.file === file ? { picked: sv.picked, filter: sv.filter } : null;
    if (sv) sv.dispose();
    sv = makeScript(file, keep);
    return sv;
  }
  function makeScript(file, keep) {
    const src = open, stem = stemOf(file), { sections, kinds } = scriptOf(src), isRaw = raw();
    const game = new Map((src.lines || []).map((l) => [l.label, l.text]));
    const order = sections.flatMap((s) => s.labels), num = new Map(order.map((l, i) => [l, i + 1])), secOf = new Map();
    for (const s of sections) for (const l of s.labels) secOf.set(l, s);
    const name = speakerName(file);
    const rows = new Map();      // label -> {el, t, low}
    let picked = null, filter = "", terms = [], paneEd = null;
    // the bar: who, a filter, Lines | Chart
    const fin = h("input", { type: "search", placeholder: "Filter these lines…", "aria-label": "Filter these lines", autocomplete: "off", spellcheck: "false", "data-k": "words-filter" });
    fin.oninput = () => setFilter(fin.value);
    fin.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Escape" && fin.value) { e.preventDefault(); setFilter(""); } };
    const shownN = h("span.wl-count");
    const head = h("div.wl-head", lead("Close this talk", () => { if (!canLeave()) return; shown = null; open = null; openFile = null; paint(); }, file, name, `${order.length} line${order.length === 1 ? "" : "s"}`),
      h("label.dgl-search.wl-filter", ico("find"), fin), shownN, viewSeg());
    const list = h("div.wl-list", { "data-k": "words-script" }), pane = h("aside.wl-pane", { "aria-label": "Change a line" });
    const el = h("div.wl", head, h("div.wl-body", list, pane));
    // the sections
    const secEls = new Map();
    for (const s of sections) {
      const sk = file + "\n" + s.key, shut = shutSecs.has(sk);
      const chev = ico(shut ? "chevron" : "down", "wl-chev"), cnt = h("span.wl-secn", String(s.labels.length));
      const icon = s.rest ? "part" : s.key.startsWith("tip:") ? (s.kind ? "crown" : "enemy") : "talk";
      const hd = h("button.wl-sechead", { type: "button", "data-k": "words-section", "aria-expanded": String(!shut) },      // (no Show / Hide box: the chevron says it, a design decision, 2026-11-19)
        chev, ico(icon, "wl-secic"), h("span.wl-secname", sectionName(s, stem, isRaw)),
        s.when ? h("span.wl-when", { title: isRaw ? "" : s.when }, ico("flag"), isRaw ? s.when : flagWords(s.when, stem)) : null,
        s.kind ? h("span.tbx-age.dgl-kind.dgl-" + s.kind, KIND_WORD[s.kind] || "") : null,
        s.rest ? h("span.wl-when.wl-loose", { title: "No talk in the chart says these lines" }, "Not in a talk") : null, h("span.wl-rule"), cnt);
      const body = h("div.wl-rows");
      for (const l of s.labels) { const r = makeRow(l); rows.set(l, r); body.append(r.el); }
      const sec = h("section.wl-sec" + (shut ? ".shut" : ""), { dataset: { sec: s.key } }, hd, body);
      hd.onclick = () => fold(s, !sec.classList.contains("shut"));
      list.append(sec);
      secEls.set(s.key, { el: sec, hd, chev, cnt, s });
    }
    function fold(s, shut) {
      const x = secEls.get(s.key), sk = file + "\n" + s.key;
      if (shut) shutSecs.add(sk); else shutSecs.delete(sk);
      x.el.classList.toggle("shut", shut);
      x.hd.setAttribute("aria-expanded", String(!shut));
      x.chev.replaceWith(x.chev = ico(shut ? "chevron" : "down", "wl-chev"));
    }
    // one line: its number, the words as the box shows them, how many boxes, changed or not
    function makeRow(l) {
      const el = h("button.wl-row", { type: "button", dataset: { label: l, file } });
      el.onclick = () => pick(l);
      const r = { el, t: null, low: "" };
      fillRow(l, r);
      return r;
    }
    function fillRow(l, r) {
      const t = now(file, l, game.get(l)), ch = changed(file, l), k = kinds.get(l) || "";
      r.t = t; r.low = plain(t).toLowerCase();
      const n = String(t || "").split("{0.4}").length;
      r.el.className = "wl-row" + (k ? " " + k : "") + (ch ? " changed" : "") + (picked === l ? " on" : "");
      r.el.title = ch ? "Changed by you" : "Change this line";
      r.el.replaceChildren(h("span.wl-num", k ? ico(k) : String(num.get(l))), h("div.wl-text", pagesOf(t)),
        h("span.wl-side", ch ? h("span.wd-badge", "changed") : null, n > 1 ? h("span.wd-boxes", { title: `${n} boxes` }, ico("boxes"), String(n)) : null));
    }
    // the filter: the lines that have every word typed; sections with none hide
    function setFilter(v) {
      filter = String(v || ""); if (fin.value !== filter) fin.value = filter;
      terms = filter.toLowerCase().split(/\s+/).filter(Boolean);
      let total = 0;
      for (const [, x] of secEls) {
        let n = 0;
        for (const l of x.s.labels) { const r = rows.get(l), hit = !terms.length || terms.every((w) => r.low.includes(w)); r.el.hidden = !hit; if (hit) n++; }
        x.el.hidden = !n; x.cnt.textContent = terms.length ? `${n} of ${x.s.labels.length}` : String(x.s.labels.length);
        if (terms.length && n && x.el.classList.contains("shut")) fold(x.s, false);
        total += n;
      }
      shownN.textContent = terms.length ? `${total} found` : "";
      el.classList.toggle("filtered", !!terms.length);
    }
    const visible = () => order.filter((l) => !rows.get(l).el.hidden);
    const canLeave = () => {
      if (!(paneEd && paneEd.el.speech && paneEd.el.speech.dirty)) return true;
      toast("Keep or Cancel the line you're changing first.");
      if (paneEd.el.refocus) paneEd.el.refocus();
      return false;
    };
    // pick a line: it opens in the speech box beside the list (a line being typed in is kept until it is kept or cancelled)
    function pick(l, { scroll = false } = {}) {
      if (!rows.has(l)) return false;
      if (picked !== l && !canLeave()) return false;
      if (picked && rows.has(picked)) rows.get(picked).el.classList.remove("on");
      picked = l;
      const r = rows.get(l);
      r.el.classList.add("on");
      const s = secOf.get(l);
      if (s && secEls.get(s.key).el.classList.contains("shut")) fold(s, false);
      if (r.el.hidden) setFilter("");
      fillPane();      // (first: on a narrow page the speech box takes the lower half, so the row is brought into view after)
      if (scroll) r.el.scrollIntoView({ block: "center" });
      return true;
    }
    function fillPane() {
      el.classList.toggle("picked", !!picked);
      if (!picked) {
        paneEd = null;
        pane.replaceChildren(h("div.wl-hint", ico("talk", "big"), h("strong", "Pick a line"), h("p", "Click any line to change it here.")));
        return;
      }
      const l = picked, t = now(file, l, game.get(l));
      if (paneEd && paneEd.label === l && (paneEd.t === t || (paneEd.el.speech && paneEd.el.speech.dirty))) return;
      const vis = visible(), i = vis.indexOf(l), s = secOf.get(l);
      const step = (d, icon, title) => {
        const to = vis[i + d], b = h("button.z-btn.quiet.sm", { type: "button", title, "aria-label": title, disabled: !to, "data-k": d < 0 ? "words-prev" : "words-next" }, ico(icon));
        b.onclick = () => { if (to) pick(to, { scroll: true }); };
        return b;
      };
      const ed = speechEditor({ text: t, file, who: /^EventFlowMsg\/Npc_/.test(file) ? name : "", anims: [...(animsOf.get(file) || [])].sort(), changed: changed(file, l),
        onKeep: (v) => {
          try { changes.setWord(file, l, v, { own: game.get(l), label: "Words: change a line" }); } catch (e) { toast(String(e.message || e), "error"); return false; }
          paneEd = null; refresh();
          return true;
        },
        onCancel: () => { paneEd = null; rows.get(l).el.classList.remove("on"); picked = null; fillPane(); },
        onBack: () => { try { changes.setWord(file, l, null, { label: "Words: put back" }); } catch (e) { toast(String(e.message || e), "error"); } paneEd = null; refresh(); } });
      pane.replaceChildren(h("div.wl-panehead",
        h("div.wl-where", h("span.wl-pname", s ? sectionName(s, stem, isRaw) : ""), h("span.wl-of", `Line ${num.get(l)} of ${order.length}`)),
        step(-1, "up", "Line before"), step(1, "down", "Line after")), ed);
      paneEd = { label: l, t, el: ed };
    }
    // a change (Keep, Put back, Undo): only the rows whose words changed are drawn again
    function refresh() {
      for (const [l, r] of rows) {
        const t = now(file, l, game.get(l));
        if (t !== r.t || r.el.classList.contains("changed") !== changed(file, l)) { const hid = r.el.hidden; fillRow(l, r); r.el.hidden = hid; }
      }
      if (terms.length) setFilter(filter);
      fillPane();
    }
    function showSec(key) {
      const x = secEls.get(key);
      if (!x) return false;
      if (terms.length) setFilter("");
      if (x.el.classList.contains("shut")) fold(x.s, false);
      x.el.scrollIntoView({ block: "start" });
      api.at = key;
      return true;
    }
    const api = { file, src, raw: isRaw, el, at: null, get picked() { return picked; }, get filter() { return filter; }, sections, rows, refresh, pick, setFilter, showSec, canLeave,
      dispose() { paneEd = null; } };
    if (keep && keep.filter) setFilter(keep.filter);
    if (keep && keep.picked && rows.has(keep.picked)) pick(keep.picked); else fillPane();
    return api;
  }

  // ---- NPC DIALOGUE: a person's talk as nodes and arrows (dialogue.js) ----
  // A game person (view "talk"): the game's tree, its words changed through the level's `words`. Your own person (view "person"): its `talk` and `talks`,
  // written as the character (one undo step each). One canvas at a time, kept while its person is open so pan, zoom and the picked node stay.
  const people = () => (changes.characters ? changes.characters() : []);
  const animWords = (cmd) => String(cmd || "").replace(/^Act_/, "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
  let dlg = null, dlgKey = null, personId = null;
  // (a node moved on the canvas is an undo step: the editor's Undo asks the canvas first, dialogue.js step)
  const moves = { lastStep: () => (changes.lastStep ? changes.lastStep() : null), onMoved: () => { if (isOpen()) paintBar(); } };
  if (changes.holdUndo) offs.push(changes.holdUndo((kind) => isOpen() && !!dlg && dlg.step(kind)));
  // a line a search found: its speaker's talk, at that line
  // (in the Lines view: the line opens beside the list, and the list shows only the lines with the words searched for; Show all is the filter's x)
  function openAt(file, label) {
    if (sv && sv.file !== file && !sv.canLeave()) return Promise.resolve(null);
    return speaker(file).then((d) => {
      if (!d) return d;
      if (prefs.view !== "chart") { if (sv && sv.file === file) { if (q.trim()) sv.setFilter(q); sv.pick(label, { scroll: true }); } }
      else if (dlg && dlg.selectLine) dlg.selectLine(file, label);
      return d;
    });
  }
  const dropDlg = () => { if (dlg) { dlg.dispose(); dlg = null; dlgKey = null; } };
  function lead(backTitle, onBack, file, name, sub) {
    const back = h("button.z-btn.quiet.sm.wd-back", { type: "button", title: backTitle, "data-k": "dg-back" }, ico("back"));
    back.onclick = onBack;
    return h("div.dg-lead", back, face(file), h("div.dg-who", h("span.dg-name", name), sub ? h("span.dg-kind", sub) : null));
  }
  function gameDialogue() {
    const file = openFile, k = "g:" + file;
    if (dlg && dlgKey === k) return dlg;
    dropDlg();
    const sp = Array.isArray(everyone) ? everyone.find((x) => x.file === file) : null;
    const name = raw() ? stemOf(file) : (sp && sp.name) || (open && open.file === file && open.who) || stemOf(file).replace(/_/g, " ");
    const gl = lead("Close this talk", () => { shown = null; open = null; openFile = null; paint(); }, file, name, "The game's own talk");
    dlg = dialogue({ kind: "game", key: "g." + stemOf(file), get, toast, flagText: (f) => (raw() ? String(f || "") : flagWords(f, stemOf(file))), raw, readOnly: () => !!changes.readOnly, ...moves,
      lead: gl,
      // (Lines | Chart top right in both views, a design decision, 2026-11-19)
      tail: viewSeg(),
      // (the level's steps in their talk, oot/gametalk.py: one list per arrow, the talk file named after the person's message file; `char` lets the canvas
      // change them as it changes your own person's talk)
      read: () => {
        if (!(open && open.file === file)) return null;
        const edits = changes.talkSteps ? changes.talkSteps(stemOf(file)).map((e) => ({ at: e.at, steps: e.steps })) : [];
        return { kind: "game", file, who: open.who, talks: open.talks || [], lines: open.lines || [], parts: open.parts || [], edits, char: { name: open.who, base: stemOf(file), edits } };
      },
      write: (fn, label) => {
        if (!changes.setTalkSteps) throw new Error("Can not save steps in this talk.");
        const c = { name: open && open.who, base: stemOf(file), edits: changes.talkSteps(stemOf(file)).map((e) => ({ at: e.at, steps: e.steps })) };
        fn(c);
        return changes.setTalkSteps(stemOf(file), c.edits, { label: `NPC Dialogue: ${label}` });
      },
      anims: (f) => [...(animsOf.get(f) || [])].sort(),
      word: { now: (f, l, game) => { learn(f, l, game); return now(f, l, game); }, changed,
        set: (f, l, text, game) => changes.setWord(f, l, text, { own: game, label: "NPC Dialogue: change a line" }),
        back: (f, l) => changes.setWord(f, l, null, { label: "NPC Dialogue: put back" }) } });
    dlgKey = k;
    return dlg;
  }
  const personOf = (id) => people().find((c) => c.id === id) || null;
  const speechesOf = (c) => [{ when: null, talk: Array.isArray(c.talk) ? c.talk : [] }].concat((Array.isArray(c.talks) ? c.talks : []).map((t) => ({ when: t.when || null, all: Array.isArray(t.all) ? t.all : undefined,
    name: t.name || "", priority: typeof t.priority === "number" ? t.priority : undefined, talk: Array.isArray(t.talk) ? t.talk : [] })));
  function personDialogue() {
    const id = personId, k = "p:" + id, c0 = personOf(id);
    if (dlg && dlgKey === k) return dlg;
    dropDlg();
    if (!c0) return null;
    const hash = changes.characterHash ? changes.characterHash(id) : null;
    // (the 3D view is under this: the button closes it, selects the person and frames them, as the Logic graph's Go to does)
    const pick = h("button.z-btn.quiet.sm", { type: "button", title: "Show in 3D view", "data-k": "dg-pick", onclick: () => {
      const hh = changes.characterHash ? changes.characterHash(id) : hash, a = hh && editor.objects ? editor.objects.get(hh) : null;
      if (!hh) return;
      close();
      if (editor.select) editor.select([hh]);
      if (a) import("../camera.js").then((m) => m.frame(a)).catch(() => {});
    } }, ico("place"));
    const ld = lead("Close this talk", () => { shown = null; personId = null; paint(); },`EventFlowMsg/${c0.base}.msbt`, c0.name || animWords(String(c0.base || "").replace(/^Npc_/, "")), "Your own person");
    ld.append(pick);
    dlg = dialogue({ kind: "mine", key: "p." + (changes.levelName ? changes.levelName() + "." : "") + id, get, toast, readOnly: () => !!changes.readOnly, ...moves,
      flagText: (f) => (raw() ? String(f || "") : flagWords(f)), raw, lead: ld,
      read: () => { const c = personOf(id); return c ? { kind: "mine", char: c, speeches: speechesOf(c), parts: Array.isArray(c.parts) ? c.parts : [] } : null; },
      // (the talk is written whole; `says`, the Says box's own copy of the words, is dropped: the talk is the one place they are kept, so nothing can part)
      write: (fn, label) => {
        const c = personOf(id);
        if (!c) throw new Error("This person is gone.");
        const n = JSON.parse(JSON.stringify(c));
        fn(n);
        delete n.says;
        for (const t of n.talks || []) delete t.says;
        return changes.gesture(label, () => changes.upsertCharacter(n));
      } });
    dlgKey = k;
    return dlg;
  }
  // a short count of what a person's talk has: boxes, questions
  function tally(c) {
    let boxes = 0, asks = 0;
    const walk = (list) => { for (const st of list || []) { if (!st) continue; if (typeof st.say === "string") { if (st.choice) asks++; else boxes++; } for (const a of st.choice || []) walk(a.then); walk(st.then); walk(st.else); } };
    for (const sp of speechesOf(c)) walk(sp.talk);
    for (const pt of Array.isArray(c.parts) ? c.parts : []) walk(pt && pt.talk);
    const later = (c.talks || []).length, parts = Array.isArray(c.parts) ? c.parts.length : 0;
    return [`${boxes} box${boxes === 1 ? "" : "es"}`, asks ? `${asks} question${asks === 1 ? "" : "s"}` : null, later ? `${later + 1} talks` : null, parts ? `${parts} section${parts === 1 ? "" : "s"}` : null].filter(Boolean).join(" · ");
  }
  let mineAt = null;      // a character to bring into view when the tab opens
  function mineView() {
    const list = people();
    if (!list.length) return [h("div.wd-empty", ico("person", "big"), h("div", "No people of your own yet"))];
    const out = [h("div.wd-head", ico("person"), `${list.length} ${list.length === 1 ? "person" : "people"} of your own`)];
    const tiles = h("div.wd-people");
    for (const c of list) {
      const tile = h("button.wd-who" + (shown === "person" && personId === c.id ? ".on" : ""), { type: "button", "data-k": "mine-who", dataset: { id: c.id, person: c.id }, title: "Open their talk" }, face(`EventFlowMsg/${c.base}.msbt`),
        h("span.wd-whotext", h("span.wd-name", c.name || animWords(String(c.base || "").replace(/^Npc_/, ""))), h("span.wd-kind", tally(c))), ico("chevron", "go"));
      tile.onclick = () => { shown = "person"; personId = c.id; open = null; openFile = null; paint(); };
      tiles.append(tile);
    }
    out.push(tiles);
    return out;
  }

  // ---- the views ----
  // the tabs pick the list on the left (the talk on the canvas stays open)
  function head() {
    const n = count();
    const tb = (id, k, label, num) => h("button.wd-tab" + (tab === id && !sideShut ? ".on" : ""), { type: "button", role: "tab", "aria-selected": String(tab === id && !sideShut), "data-k": k,
      onclick: () => { const again = tab === id && !sideShut; tab = id; editing = null; if (again) setSide(false); else if (sideShut) setSide(true); else paint(); } },
      label, num ? h("span.wd-n", String(num)) : null);
    return h("div.wd-tabs", { role: "tablist" }, tb("find", "words-find", "Find"), tb("mine", "words-mine", "Your people", people().length), tb("changes", "words-changes", "Your changes", n),
      changes.cutStudio && changes.cutStudioPanel ? tb("cuts", "words-cuts", "Cutscenes", cuts().length) : null);      // (no tab while the studio is left out: features.js)
  }
  function paintBar() {
    const x = h("button.z-btn.quiet.sm.dgs-x", { type: "button", "data-k": "words-close", title: "Close", "aria-label": "Close" }, ico("x"));
    x.onclick = () => close();
    sideBtn = h("button.z-btn.quiet.sm" + (sideShut ? "" : ".on"), { type: "button", "data-k": "words-side", "aria-pressed": String(!sideShut),
      title: sideShut ? "Show the list" : "Hide the list" }, ico("side"));
    sideBtn.onclick = () => setSide(sideShut);
    // the game's own names, everywhere on this page: the list, the talk's nodes (a design decision, 2026-11-18)
    const names = h("button.z-btn.quiet.sm" + (raw() ? ".on" : ""), { type: "button", "data-k": "words-raw", "aria-pressed": String(raw()),
      title: raw() ? "Show plain names" : "Show the files' names" }, ico("code"), "Game names");
    names.onclick = () => setRaw(!raw());
    // Undo and Redo of the whole editor, as on the Logic graph's bar (a design decision, 2026-11-16); Ctrl+Z and Ctrl+Y work here as well
    const step = (k, icon, label, keys, can, run) => { const b = h("button.z-btn.quiet.sm", { type: "button", "data-k": k, title: `${label} (${keys})`, "aria-label": label, disabled: !can }, ico(icon), label);
      b.onclick = () => { if (dlg) dlg.keepTyped(); run(); }; return b; };
    const undo = step("words-undo", "undo", "Undo", "Ctrl+Z", changes.canUndo !== false || !!(dlg && dlg.canStep("undo")), () => changes.undo && changes.undo());
    const redo = step("words-redo", "redo", "Redo", "Ctrl+Y", changes.canRedo !== false || !!(dlg && dlg.canStep("redo")), () => changes.redo && changes.redo());
    // (its title as its tab says it, "Dialogue", in its tab's icon and yellow; the long name stays its tip)
    const tic = h("span.wd-ico.dgs-tabic", { "aria-hidden": "true" });
    tic.innerHTML = ICON;
    bar.replaceChildren(h("span.lg-title", tic, "Dialogue"), h("span.lg-bsep"), head(), h("span.lg-grow"), names, h("span.lg-bsep"), undo, redo, h("span.lg-bsep"), sideBtn, h("span.lg-bsep"), x);
  }
  function emptyMain() {
    const showList = sideShut ? h("button.z-btn.sm", { type: "button", onclick: () => setSide(true) }, "Show the list") : null;
    return h("div.dgs-empty", ico("talk", "big"), h("strong", "Open someone's talk"),
      h("p", "Pick a person from the list"), showList);
  }
  // EVERYONE: asked once. null: not asked; "asked"; []: an editor's server from before this (the old hint shows); else the list
  let everyone = null;
  const folded = new Set();      // the speakers minimized in what a search found
  function allPeople() {
    if (everyone === null) {
      everyone = "asked";
      get("/api/words?all=1").then((d) => { everyone = d && Array.isArray(d.everyone) ? d.everyone.map(normSpeaker) : []; paint(); }, () => { everyone = []; paint(); });
    }
    return Array.isArray(everyone) ? everyone : null;
  }
  // the list fills the panel while no talk is open (full screen, a design decision)
  const wide = () => tab === "find" && !shown && !sideShut;
  // what the list shows, kept between visits (localStorage zm.dialogue.list): the group, the age, the order, the game's names
  const prefs = { group: "all", age: "all", sort: "place", raw: false, open: [], view: "lines" };      // (open: the files whose parts are unfolded; view: lines | chart)
  try { Object.assign(prefs, JSON.parse(localStorage.getItem("zm.dialogue.list") || "{}") || {}); } catch (e) { /* (a fresh start) */ }
  if (!GROUPS.some(([id]) => id === prefs.group)) prefs.group = "all";
  if (!AGES.some(([id]) => id === prefs.age)) prefs.age = "all";
  if (!Array.isArray(prefs.open)) prefs.open = [];
  if (prefs.view !== "chart") prefs.view = "lines";
  const savePrefs = () => { try { localStorage.setItem("zm.dialogue.list", JSON.stringify(prefs)); } catch (e) { /* (this session only) */ } };
  const raw = () => !!prefs.raw;
  function setRaw(on) {
    prefs.raw = !!on; savePrefs();
    dropDlg();      // (the open talk is drawn again with the names it now shows; its pan, zoom and tabs are kept)
    paint();
  }
  let hits = "names";      // with words typed: the speakers named so ("names"), or the lines that hold them ("lines")
  let fv = null;           // the Find view, made once: its parts are filled again by fillFind
  const ageChip = (a) => h("span.tbx-age.tbx-" + a, a === "child" ? "Child" : "Adult");
  function rowPic(x) {
    const box = h("span.dgl-pic", ico(GROUP_ICON[x.group] || "talk"));
    if (/^(Npc|Enemy|Animal)_/.test(x.stem)) smallPic(x.stem, picPx(22)).then((u) => { if (u) box.replaceChildren(h("img", { src: u, alt: "", draggable: "false", decoding: "async" })); });
    return box;
  }
  // a speaker as a row: picture, name (or the file's name), where they stand, the age, how many lines; a click opens the whole talk
  function speakerRow(x) {
    const ages = x.age === "both" ? [ageChip("child"), ageChip("adult")] : x.age ? [ageChip(x.age)] : [];
    const b = h("button.dgl-row" + (shown === "talk" && openFile === x.file ? ".on" : ""), { type: "button", dataset: { file: x.file }, title: raw() ? x.name : x.stem },
      rowPic(x), h("span.dgl-name.wd-name", raw() ? x.stem : x.name), h("span.dgl-sub", raw() ? x.name : x.area || ""),
      h("span.dgl-ages", { title: x.age ? "" : "Any age" }, ...ages), h("span.dgl-n", { title: "Lines" }, String(x.lines)));
    b.onclick = () => { if (sv && sv.file !== x.file && !sv.canLeave()) return; if ((x.subs || []).length) unfold(x.file, true); speaker(x.file); };
    if ((x.subs || []).length) {      // (a fold arrow before the name: the parts show or hide, the talk is not opened)
      const on = prefs.open.includes(x.file);
      const fold = h("span.dgl-fold" + (on ? ".on" : ""), { role: "button", "data-k": "words-fold-subs", title: on ? "Hide enemies" : "Show enemies", "aria-expanded": String(on) }, ico("chevron"));
      fold.onclick = (e) => { e.stopPropagation(); unfold(x.file, !prefs.open.includes(x.file)); };
      b.querySelector(".dgl-name").prepend(fold);
    }
    return b;
  }
  function unfold(file, on) {
    if (prefs.open.includes(file) === on) return;
    prefs.open = on ? [...prefs.open, file] : prefs.open.filter((f) => f !== file);
    savePrefs();
    fillFind();
  }
  // one enemy of Navi's tips: a click opens her tips at that enemy's section (the one opened before from the list is closed, so tabs don't pile up)
  const KIND_WORD = { boss: "Boss", mini: "Mini-boss" };
  function subRow(e) {
    const t = e.sub, file = e.parent.file;
    const b = h("button.dgl-row.dgl-subrow" + (tipOn(file, t.key) ? ".on" : ""), { type: "button", dataset: { file, part: t.key }, title: raw() ? t.name : t.key },
      h("span.dgl-pic", ico(t.kind ? "crown" : "enemy")), h("span.dgl-name.wd-name", raw() ? t.key : t.name), h("span.dgl-sub", ""),
      h("span.dgl-ages", t.kind ? h("span.tbx-age.dgl-kind.dgl-" + t.kind, KIND_WORD[t.kind]) : null), h("span.dgl-n", { title: "Tips" }, String(t.lines)));
    b.onclick = () => openTip(file, t.key);
    return b;
  }
  let lastTip = null;
  const tipOn = (file, key) => shown === "talk" && openFile === file && (prefs.view !== "chart" ? !!sv && sv.file === file && sv.at === "tip:" + key : !!dlg && dlg.tab === tipTab(key));
  function openTip(file, key) {
    if (sv && sv.file !== file && !sv.canLeave()) return Promise.resolve(null);
    return speaker(file).then((d) => {
      if (d && prefs.view !== "chart" && sv && sv.file === file) { sv.showSec("tip:" + key); if (fv && fv.list) fv.list.marks(); return d; }
      if (!d || !dlg || openFile !== file) return d;
      if (lastTip && lastTip !== tipTab(key) && dlg.tab === lastTip) dlg.closeTab(lastTip);
      lastTip = tipTab(key);
      dlg.openTab(lastTip);
      if (fv && fv.list) fv.list.marks();
      return d;
    });
  }
  // ONLY THE ROWS NEAR THE VIEW ARE ON THE PAGE (the Pieces list's rule; a design decision, 2026-11-17, as long lists cost frame rate): every row and heading
  // has one height, so where each sits is known without drawing it; on a scroll (once a frame) the rows that came near are made and the far ones dropped
  function vlist(entries) {
    const space = h("div.dgl-space", { "data-k": "words-everyone" });
    const scroll = h("div.dgl-scroll", space);
    const tops = [];
    let y = 0;
    for (const e of entries) { tops.push(y); y += e.head ? HEAD_H : ROW_H; }
    space.style.height = `${y}px`;
    const live = new Map();
    let queued = 0, at = 0;
    function draw() {
      queued = 0;
      if (!scroll.isConnected) return;
      at = scroll.scrollTop;
      const top = at - NEAR_PX, end = at + (scroll.clientHeight || 800) + NEAR_PX;
      let lo = 0, hi = entries.length;
      while (lo < hi) { const m = (lo + hi) >> 1; if (tops[m] + ROW_H < top) lo = m + 1; else hi = m; }
      const keep = new Set(), frag = document.createDocumentFragment();
      for (let i = lo; i < entries.length && tops[i] <= end; i++) {
        keep.add(i);
        if (live.has(i)) continue;
        const e = entries[i];
        const el = e.head ? h("div.dgl-head", { "data-k": "words-region" }, h("span", e.head), h("span.dgl-hn", String(e.n))) : e.sub ? subRow(e) : speakerRow(e);
        el.style.top = `${tops[i]}px`;
        live.set(i, el);
        frag.append(el);
      }
      for (const [i, el] of live) if (!keep.has(i)) { el.remove(); live.delete(i); }
      space.append(frag);
    }
    scroll.addEventListener("scroll", () => { if (!queued) queued = requestAnimationFrame(draw); }, { passive: true });
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(() => draw()) : null;
    if (ro) ro.observe(scroll);
    return { el: scroll, draw, count: entries.length,
      restore() { if (scroll.scrollTop !== at) scroll.scrollTop = at; draw(); },
      marks() { for (const el of live.values()) if (el.dataset.file) el.classList.toggle("on", el.dataset.part ? tipOn(el.dataset.file, el.dataset.part) : shown === "talk" && openFile === el.dataset.file); },
      get drawn() { return live.size; },
      dispose() { if (ro) ro.disconnect(); if (queued) cancelAnimationFrame(queued); } };
  }
  function makeFind() {
    const rail = h("nav.dgl-rail", { "aria-label": "Groups" });
    const input = h("input", { type: "search", placeholder: "Find a name or words…", "aria-label": "Find", autocomplete: "off", spellcheck: "false", value: q });
    let timer = 0;
    // (the list follows each letter at once; the lines are asked of the server once typing rests)
    input.oninput = () => {
      q = input.value;
      clearTimeout(timer);
      fillFind();
      const v = q;
      timer = setTimeout(() => { if (v === q) find(v); }, 350);
    };
    input.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Escape" && input.value) { e.preventDefault(); input.value = ""; input.oninput(); } };
    const age = h("div.z-seg.dgl-age", { role: "group", "aria-label": "Link's age" });
    const sort = h("button.dgl-btn", { type: "button", "data-k": "words-sort" });
    sort.onclick = () => { prefs.sort = prefs.sort === "place" ? "az" : "place"; savePrefs(); fillFind(); };
    const sub = h("div.z-seg.dgl-hits", { role: "group", "aria-label": "Show" });
    const body = h("div.dgl-body");
    const el = h("div.dgl", rail, h("div.dgl-main", h("div.dgl-bar", h("label.dgl-search", ico("find"), input), age, sort), sub, body));
    return { el, rail, input, age, sort, sub, body, list: null, key: null, lines: null };
  }
  function fillFind() {
    if (!fv) fv = makeFind();
    const all = allPeople();
    fv.el.classList.toggle("raw", raw());
    const typed = !!q.trim();
    const { rows, counts } = pickSpeakers(all || [], { group: prefs.group, age: prefs.age, q, raw: raw() });
    fv.rail.replaceChildren(...GROUPS.map(([id, label, icon]) => {
      const n = counts.get(id) || 0, on = prefs.group === id;
      const b = h("button.dgl-tab" + (on ? ".on" : "") + (n || id === "all" ? "" : ".none"), { type: "button", "data-k": "words-group", "data-group": id, title: label, "aria-pressed": String(on) },
        ico(icon), h("span.dgl-tl", label), h("span.dgl-tn", String(n)));
      b.onclick = () => { prefs.group = id; savePrefs(); fillFind(); };
      return b;
    }));
    fv.age.replaceChildren(...AGES.map(([id, label]) => {
      const b = h("button" + (id === "all" ? "" : "." + id), { type: "button", "data-k": "words-age", "data-age": id, "aria-pressed": String(prefs.age === id),
        title: id === "all" ? "Every age" : `${label} Link` }, label);
      b.onclick = () => { prefs.age = id; savePrefs(); fillFind(); };
      return b;
    }));
    fv.sort.replaceChildren(ico("sort"), h("span", prefs.sort === "place" ? "By place" : "A to Z"));
    fv.sort.title = prefs.sort === "place" ? "Grouped by place" : "Sorted by name";
    // with words typed: the speakers named so, or the lines that hold the words
    fv.sub.hidden = !typed;
    if (typed) {
      const nl = busy || foundFor !== q ? "…" : found && !found.error ? String(found.total) : "0";
      const seg = (id, label, n) => { const b = h("button", { type: "button", "data-k": "words-hits", "data-hits": id, "aria-pressed": String(hits === id) }, label, h("span.dgl-segn", n)); b.onclick = () => { hits = id; fillFind(); }; return b; };
      fv.sub.replaceChildren(seg("names", "Speakers", String(rows.length)), seg("lines", "Lines", nl));
    }
    if (!all) { fv.key = null; fv.body.replaceChildren(h("div.wd-empty", "Looking…")); return; }
    if (!all.length) {
      fv.key = null;
      const eg = (w) => h("button.wd-eg", { type: "button", onclick: () => { fv.input.value = w; fv.input.oninput(); hits = "lines"; } }, w);
      fv.body.replaceChildren(h("div.wd-empty", ico("talk", "big"), h("div", "Type a word or a name"), h("div.wd-egs", h("span", "Try"), eg("shield"), eg("Saria"), eg("Malon"), eg("rupees"))));
      return;
    }
    if (typed && hits === "lines") {
      if (fv.lines !== found || fv.key !== "lines" || fv.linesBusy !== busy || fv.linesFor !== (foundFor === q)) {
        if (fv.list) { fv.list.dispose(); fv.list = null; }
        fv.key = "lines"; fv.lines = found; fv.linesBusy = busy; fv.linesFor = foundFor === q;
        fv.body.replaceChildren(h("div.dgl-lines", ...linesView()));
      }
      return;
    }
    const key = JSON.stringify([prefs.group, prefs.age, prefs.sort, raw(), q.trim().toLowerCase(), all.length, prefs.open]);
    if (fv.key !== key || !fv.list) {
      if (fv.list) fv.list.dispose();
      fv.key = key;
      fv.list = rows.length ? vlist(withSubs(prefs.sort === "place" ? byPlace(rows) : rows, { open: new Set(prefs.open), q })) : null;
      // (none here, but some in another group or age: say how many, and a button that shows them)
      const elsewhere = rows.length || (prefs.group === "all" && prefs.age === "all") ? 0 : pickSpeakers(all, { q }).rows.length;
      const showAll = h("button.z-btn.sm", { type: "button", "data-k": "words-showall", onclick: () => { prefs.group = "all"; prefs.age = "all"; hits = "names"; savePrefs(); fillFind(); } }, "Show all");
      fv.body.replaceChildren(fv.list ? fv.list.el : h("div.wd-empty", h("div", typed ? "No one by that name here" : "No one here"),
        elsewhere ? h("div", `${elsewhere} in other groups or ages`) : null, elsewhere ? showAll : null));
      if (fv.list) fv.list.draw();
    } else fv.list.marks();
  }
  // the lines found, grouped by who speaks: beside an open talk only who has the words (their lines are in their talk); else every line
  function linesView() {
    const out = [];
    if (busy || (found && foundFor !== q)) return [h("div.wd-empty", "Looking…")];
    if (!found) return [h("div.wd-empty", q.trim() ? "Looking…" : "Type a word")];
    if (found.error) return [h("div.wd-empty", "Couldn't search. Try again.")];
    if (!found.groups.length) return [h("div.wd-empty", "No line has those words")];
    if (!wide()) {
      out.push(h("div.wd-head", ico("talk"), h("span", `${found.total} line${found.total === 1 ? "" : "s"} from ${found.groups.length} speaker${found.groups.length === 1 ? "" : "s"}`)));
      out.push(h("div.wd-people", { "data-k": "words-speakers" }, ...found.groups.map((g) => whoTile(g.file, g.who, g.kind, g.lines.length))));
      return out;
    }
    const swap = h("button.z-btn.quiet.sm" + (swapOpen ? ".on" : ""), { type: "button", "aria-pressed": String(swapOpen), title: "Replace in every line" }, ico("swap"), "Replace…");
    swap.onclick = () => { swapOpen = !swapOpen; fv.lines = null; fillFind(); };
    const allShut = found.groups.every((g) => folded.has(g.file));
    const foldAll = h("button.z-btn.quiet.sm", { type: "button", "data-k": "words-foldall", title: allShut ? "Show every speaker's lines" : "Show names only" }, allShut ? "Open All" : "Minimize All");
    foldAll.onclick = () => { for (const g of found.groups) { if (allShut) folded.delete(g.file); else folded.add(g.file); } fv.lines = null; fillFind(); };
    out.push(h("div.wd-head", ico("talk"), h("span", `${found.total} line${found.total === 1 ? "" : "s"} from ${found.groups.length} speaker${found.groups.length === 1 ? "" : "s"}` + (found.shown < found.total ? ` (the first ${found.shown} shown)` : "")), h("span.wd-grow"), foldAll, swap));
    if (swapOpen) out.push(replaceRow());
    const res = h("div.wd-results", { "data-k": "words-results" });
    found.groups.forEach((g, i) => {
      const c = i < 16 && /^EventFlowMsg\//.test(g.file) ? context(g.file) : null;      // (who, where and when: asked for the first speakers found)
      const placed = !!(c && c.where && c.where.length), shut = folded.has(g.file);
      const tog = h("button.z-btn.quiet.sm.wd-foldbtn", { type: "button", "data-k": "words-fold", "aria-expanded": String(!shut), title: shut ? "Show their lines" : "Show name only" }, ico(shut ? "chevron" : "down"));
      tog.onclick = () => { if (shut) folded.delete(g.file); else folded.add(g.file); fv.lines = null; fillFind(); };
      res.append(h("section.wd-group" + (shut ? ".shut" : ""), h("div.wd-ghead", tog, whoTile(g.file, g.who, placed ? c.where.join(", ") : g.kind, g.lines.length, placed)),
        shut ? null : h("div.wd-lines", ...g.lines.map((l) => lineRow(g.file, l.label, l.text, { when: true, go: true })))));
    });
    out.push(res);
    return out;
  }
  // ONE REPLACE FOR EVERY LINE FOUND (a time saver: "Deku Shield" → "Hylian Shield" in all 46 lines at once; one undo step). The phrase is found whatever
  // marks stand between its words (speech.js replaceIn)
  let swapTo = "", swapOpen = false;
  function replaceRow() {
    const to = h("input", { type: "text", placeholder: "Replace it with…", value: swapTo, "aria-label": "Replace with", autocomplete: "off" });
    to.oninput = () => { swapTo = to.value; };
    to.onkeydown = (e) => e.stopPropagation();
    const go = h("button.z-btn", { type: "button", title: "Undo with Ctrl+Z" }, `Replace all ${found.total}`);
    go.onclick = () => {
      if (!swapTo.trim()) { toast("Type what to replace it with first."); return; }
      const edits = [];
      for (const g of found.groups) for (const l of g.lines) {
        const t = replaceIn(now(g.file, l.label, l.text), q, swapTo);
        if (t !== null) edits.push({ file: g.file, label: l.label, text: t, own: l.text });
      }
      if (!edits.length) { toast("Nothing changed: no line has those words."); return; }
      try { changes.setWords(edits, { label: `Words: replace in ${edits.length} lines` }); toast(`${edits.length} line${edits.length === 1 ? "" : "s"} changed.`); }
      catch (e) { toast(String(e.message || e), "error"); }
    };
    return h("div.wd-replace", h("label.wd-search", to), go);
  }
  function changesView() {
    const list = changes.words ? changes.words() : [];
    if (!list.length) return [h("div.wd-empty", "No changed lines yet")];
    const backAll = h("button.z-btn.quiet.danger", { type: "button", title: "Game's own words" }, "Put all back");
    backAll.onclick = () => { try { changes.clearWords(); } catch (e) { toast(String(e.message || e), "error"); } };
    const out = [h("div.wd-bar", h("span.wd-count", `${list.length} line${list.length === 1 ? "" : "s"} changed`), backAll)];
    const by = new Map();
    for (const e of list) { if (!by.has(e.file)) by.set(e.file, []); by.get(e.file).push(e); }
    for (const [file, es] of by) {
      const name = (found && (found.groups.find((g) => g.file === file) || {}).who) || (open && open.file === file && open.who) || file.split("/").pop().replace(/\.msbt$/, "").replace(/_/g, " ");
      const sec = h("section.wd-group", whoTile(file, name, null, es.length)), list2 = h("div.wd-lines");
      sec.append(list2);
      for (const e of es) {
        const k = key(e.file, e.label), game = own.get(k);
        // (asked once while the answer is on its way: each answer paints again, and every paint asked again for all the lines still waiting)
        if (game === undefined && !asking.has(k)) {
          asking.add(k);
          get(`/api/words?line=${encodeURIComponent(e.file)}&label=${encodeURIComponent(e.label)}`).then((d) => { asking.delete(k); own.set(k, d && typeof d.text === "string" ? d.text : ""); if (tab === "changes") paint(); }, () => { asking.delete(k); });
        }
        const back = h("button.z-btn.quiet.sm", { type: "button", title: "Game's own words" + (game ? ":\n" + plain(game) : "") }, ico("undo"), "Put back");
        back.onclick = () => { try { changes.setWord(e.file, e.label, null, { label: "Words: put back" }); } catch (x) { toast(String(x.message || x), "error"); } };
        list2.append(h("div.wd-change", lineRow(e.file, e.label, game === undefined ? e.text : game), back));
      }
      out.push(sec);
    }
    return out;
  }
  // ---- the cutscenes of the mod's set (edit/cutstudio.js: Open shuts this page and opens the strip under the 3D view)
  const cuts = () => (changes.cutStudios ? changes.cutStudios() : []);
  function cutsView() {
    const studio = changes.cutStudioPanel, list = cuts();
    const add = h("button.z-btn.sm.primary", { type: "button", "data-k": "cuts-new", title: "A new cutscene, its first shot your 3D view", disabled: !studio }, "New");
    add.onclick = () => studio && studio.open(null);
    const out = [h("div.wd-bar", h("span.wd-count", list.length ? `${list.length} cutscene${list.length === 1 ? "" : "s"}` : "Cutscenes"), add)];
    if (!list.length) { out.push(h("div.wd-empty", ico("film", "big"), h("div", "No cutscenes yet"))); return out; }
    const tiles = h("div.wd-people");
    for (const c of list) {
      const s = c.studio || {}, n = Array.isArray(s.shots) ? s.shots.length : 0;
      const tile = h("button.wd-who", { type: "button", "data-k": "cuts-open", dataset: { id: c.id }, title: `Open ${s.name || "Cutscene"}` }, ico("film"),
        h("span.wd-whotext", h("span.wd-name", s.name || "Cutscene"), h("span.wd-kind", `${n} shot${n === 1 ? "" : "s"} · ${STARTS[c.when] || c.when}`)), ico("chevron", "go"));
      tile.onclick = () => studio && studio.open(c.id);
      const del = h("button.z-btn.quiet.sm.danger", { type: "button", "data-k": "cuts-remove", title: `Remove ${s.name || "Cutscene"}`, "aria-label": "Remove" }, ico("x"));
      del.onclick = () => { try { changes.cutStudio(c.id, null); } catch (e) { toast(String(e.message || e), "error"); } };
      tiles.append(h("div.wd-cutrow", tile, del));
    }
    out.push(tiles);
    return out;
  }
  function paint() {
    if (!isOpen()) { paintRail(); return; }
    if (shown === "person" && !personOf(personId)) { shown = null; personId = null; }
    paintBar();
    win.el.classList.toggle("wide", wide());
    // the list on the left (kept where it was scrolled to, and the line being typed in)
    side.hidden = sideShut;
    if (!sideShut) {
      const at = side.scrollTop;
      if (editEl && editEl.id !== editing) editEl = null;
      const typing = !!editEl && editEl.el.contains(document.activeElement);
      side.classList.toggle("dgl-on", tab === "find");
      if (tab === "find") {
        const typingFind = !!fv && document.activeElement === fv.input, ss = typingFind ? [fv.input.selectionStart, fv.input.selectionEnd] : null;
        fillFind();
        if (fv.el.parentNode !== side) side.replaceChildren(fv.el);
        if (fv.list) fv.list.restore();
        if (typingFind && document.activeElement !== fv.input) { fv.input.focus({ preventScroll: true }); try { fv.input.setSelectionRange(ss[0], ss[1]); } catch (e) { /* */ } }
      } else {
        const body = tab === "changes" ? changesView() : tab === "cuts" ? cutsView() : mineView();
        side.replaceChildren(h("div.wd-view." + tab, ...body.filter(Boolean)));
        side.scrollTop = at;
      }
      if (typing && editEl && editEl.el.isConnected && editEl.el.refocus) editEl.el.refocus();
      if (mineAt && tab === "mine") { const sec = side.querySelector(`[data-person="${CSS.escape(mineAt)}"]`); mineAt = null; if (sec) sec.scrollIntoView({ block: "start" }); }
    }
    // the talk on the canvas: kept (its pan, zoom, picked node and the words being typed) and only drawn again from the data
    // (a game person in the Lines view: their lines as a list; the chart of the same person is kept, so going back to it keeps its pan and zoom)
    const s = shown === "talk" && prefs.view !== "chart" ? scriptView() : null;
    if (!s && sv) { sv.dispose(); sv = null; }
    const d = s ? null : shown === "talk" ? gameDialogue() : shown === "person" ? personDialogue() : null;
    if (s) {
      if (dlg && dlgKey !== "g:" + openFile) dropDlg();
      if (!main.contains(s.el)) main.replaceChildren(s.el);
    } else if (d) {
      if (!main.contains(d.el)) main.replaceChildren(d.el);
      d.refresh();
    } else {
      dropDlg();
      main.replaceChildren(emptyMain());
    }
    paintRail();
  }
  if (changes.on) offs.push(changes.on("changes:updated", () => { paint(); }));

  // THE SPEECH OF A PLACED PERSON (a design decision, 2026-11-15): the game keeps a character's lines in the file of its own name, so a type has speech when that file has lines
  const fileOf = (type) => `EventFlowMsg/${type}.msbt`;
  const speaks = new Map();      // type -> true | false | a promise of it
  function hasSpeech(type) {
    if (!type || !/^[A-Za-z0-9_]+$/.test(String(type))) return Promise.resolve(false);
    if (speaks.has(type)) return Promise.resolve(speaks.get(type));
    const p = get("/api/words?speaker=" + encodeURIComponent(type)).then((d) => {
      const yes = d && "lines" in d && !("groups" in d) ? d.lines > 0 : /^Npc_/.test(type);      // (an editor started before this was added answers as a search: a person is then offered)
      speaks.set(type, yes);
      return yes;
    }, () => { speaks.set(type, /^Npc_/.test(type)); return speaks.get(type); });
    speaks.set(type, p);
    return p;
  }
  rail();
  const api_ = { open: show, close, toggle: () => (isOpen() ? close() : show()), find: (t) => { show(); return find(t); }, speaker: (f) => { show(); return speaker(f); },
    who: (type) => { show(); return speaker(fileOf(type)); },
    // (a person of your own: their talk on the canvas; no person: the list of them)
    mine: (hash) => { const c = hash && changes.characterOf ? changes.characterOf(hash) : null; editing = null; tab = "mine"; if (c) { shown = "person"; personId = c.id; open = null; openFile = null; } show(); return api_; },
    cuts: () => { editing = null; tab = "cuts"; if (sideShut) setSide(true); show(); return api_; },
    get dialogue() { return dlg; }, has: hasSpeech, known: (type) => (speaks.get(type) === true ? true : speaks.get(type) === false ? false : null),
    // (view: what the canvas has, else the list's tab: find | talk | mine | person | changes)
    get isOpen() { return isOpen(); }, get win() { return win; }, get view() { return shown || tab; }, get tab() { return tab; }, side: (on) => setSide(on !== false),
    get script() { return sv; }, setView: (v) => { prefs.view = v === "chart" ? "chart" : "lines"; savePrefs(); paint(); },
    get list() { return fv && fv.list; }, get prefs() { return { ...prefs }; }, setRaw, openTip: (f, k) => { show(); return openTip(f, k); },
    dispose() { close(); dropDlg(); for (const o of offs) { try { if (typeof o === "function") o(); } catch (e) { /* ignore */ } } if (railBtn) railBtn.remove(); if (win) win.dispose(); } };
  return api_;
}

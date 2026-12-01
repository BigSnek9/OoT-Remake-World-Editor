// SPEECH: how a line of the game's text is read, previewed and written in the editor (a design decision, 2026-11-15: a tidy view of the speech in its
// colours, with quick ways to set colours and effects, previewed in the game's own speech boxes to show how the text flows and how many boxes it fills).
// Used by the Words panel (words.js).
//
// THE MARKS IN A LINE (read from all 21,138 English lines, oot/msbt.py; FINDINGS "The marks in the game's text"). As the game's files hold them, and as they are
// typed here:
//   {0.3:0000} … {0.3:ffff}   {colour} … {/colour}     coloured words (five colours: {colour}, {colour2}, {colour4}, {colour5}, {colour6}; {/colour} ends it)
//   {0.2:5000} {0.2:7d00} {0.2:6400}   {small} {big} {normal}   the letters' size: 80 %, 125 %, 100 %
//   {0.4}                     {page}                   the next page of the box
//   {pause:0|1|2}             (the same)               a short, medium or long pause in the typing
//   {anim:Name}               (the same)               the speaker plays that animation; its voice clip of the same name plays with it
//   {3.0:0f0000} …            {mood:normal} …          the line's mood (normal, happy, angry, sad, surprised, worried; "+" where the game sets its second byte)
//   {201.13} …                {g13} …                  a grammar mark (which word a language's article agrees with): keep it by the word it stands before
// Anything else ({2.x} a number or a name filled in while playing, {1.x} timing) is kept as the game wrote it.
// The colours shown are the editor's own picks: which shade each is in the game is in its layout file, which is not read.
// WHICH COLOURS A BOX HAS (seen in testing, 2026-11-16: yellow text, {0.3:0500}, showed in the game as plain words). The
// game's own lines use each colour in one kind of text only (every {0.3} of the English files, by folder): 0000 in talk and signs (EventFlowMsg 2850, the
// challenge list 151, StaticMsg 64), 0100 in talk only (EventFlowMsg 668), 0300 in item descriptions only (ActorMsg 10), 0400 and 0500 in the staff roll only
// (17, 115). A box shows the colours its kind of text has; one it never has (Gold in a talk) showed as plain words. So a line is offered only the colours
// its file's kind uses (`in`, coloursFor(file)), and one already in a line that its kind never uses is pointed out under the box.
//
//   friendly(raw) / rawOf(friendly)        the two ways of writing the marks (exact both ways)
//   render(raw, {chips})                   a line as it reads: colours and sizes shown, the other marks left out (chips: the animations as small chips)
//   talkbox()                              the game's window art, font and measure, loaded once (GET /api/talkbox)
//   bubble(raw, {name, page})              the game's speech box with one page of the line in it; .pages, .fit (per line: how full)
//   fitText(friendlyText)                  the text re-wrapped to the box: lines no wider than the game's widest, three to a page
//   editor({text, who, anims, changed, onKeep, onCancel, onBack})   the box that changes a line: the game's speech box, typed in directly; colours, sizes
//                                          and effects from buttons (no mark is typed); .speech: what a test drives
//   toPages(raw) / toRaw(pages)            a line as pages of cells (a letter, a line break or a mark, each with its colour and size), and back
//   pagesOf(raw, {chips})                  a line as it reads, one block per box of the game (the Words panel's cards)
import { h } from "./dom.js";

// the box's own small icons (16 x 16, a line each)
const ICON = {
  prev: "M10 3.5 5.5 8l4.5 4.5", next: "M6 3.5 10.5 8 6 12.5",
  newbox: "M2.5 3h11v5.5h-11zM2.5 11.5h5M11 10v4.5M8.8 12.2h4.4",
  join: "M2.5 2.5h11v4h-11zM2.5 9.5h11v4h-11zM8 6.5v3",
  fit: "M2.5 4h11M2.5 8h8.5a2 2 0 0 1 0 4H8.5M10 10.5 8.5 12l1.5 1.5M2.5 12h3",
  pause: "M5.5 3.5v9M10.5 3.5v9",
  anim: "M5 3.3v9.4l7.5-4.7z",
  mood: "M8 2.5a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11zM5.8 9.4a2.8 2.8 0 0 0 4.4 0M6 6.6h.01M10 6.6h.01",
  code: "M5.5 4.5 2 8l3.5 3.5M10.5 4.5 14 8l-3.5 3.5",
  caret: "M4.5 6.5 8 10l3.5-3.5",
  back: "M5.5 3.5 3 6l2.5 2.5M3 6h6.5a3.5 3.5 0 0 1 0 7H7",
};
const ico = (name, cls = "") => { const s = h("span.sp-ico" + (cls ? "." + cls : ""), { "aria-hidden": "true" }); s.innerHTML = `<svg viewBox="0 0 16 16"><path d="${ICON[name] || ""}"/></svg>`; return s; };

export const COLOURS = [
  { id: "0000", token: "colour", name: "Highlight", css: "#ff8f6b", in: ["EventFlowMsg", "ChallengeMsg", "StaticMsg"] },
  { id: "0100", token: "colour2", name: "Quiet", css: "#aab3bf", in: ["EventFlowMsg"] },
  { id: "0300", token: "colour4", name: "Green", css: "#7fd18b", in: ["ActorMsg"] },
  { id: "0400", token: "colour5", name: "Blue", css: "#7db7ff", in: ["StaffRollMsg"] },
  { id: "0500", token: "colour6", name: "Gold", css: "#f0c95a", in: ["StaffRollMsg"] },
];
// the colours a line of this file can show (its folder: EventFlowMsg/... for talk and signs, the default: a person's own lines are talk)
const kindOf = (file) => String(file || "EventFlowMsg/").split("/")[0];
export const coloursFor = (file) => COLOURS.filter((c) => c.in.includes(kindOf(file)));
// the colours in a line that its file's kind never shows: [{id, name}]
export function strayColours(raw, file) {
  const ok = new Set(coloursFor(file).map((c) => c.id)), out = new Map();
  for (const m of String(raw || "").matchAll(/\{0\.3:([0-9a-f]{4})\}/g)) if (m[1] !== "ffff" && !ok.has(m[1])) { const c = COLOURS.find((x) => x.id === m[1]); out.set(m[1], { id: m[1], name: c ? c.name : m[1] }); }
  return [...out.values()];
}
const SIZES = { "5000": ["small", 0.8], "7d00": ["big", 1.25], "6400": ["normal", 1] };
export const MOODS = [["0f", "normal"], ["10", "happy"], ["11", "angry"], ["12", "sad"], ["13", "surprised"], ["14", "worried"]];
const TOKEN = /\{[^{}]*\}/g;

// ---- the two ways of writing a mark ----
export function friendly(raw) {
  return String(raw || "").replace(TOKEN, (t) => {
    let m;
    if ((m = /^\{0\.3:([0-9a-f]{4})\}$/.exec(t))) { if (m[1] === "ffff") return "{/colour}"; const c = COLOURS.find((x) => x.id === m[1]); return c ? `{${c.token}}` : t; }
    if ((m = /^\{0\.2:([0-9a-f]{4})\}$/.exec(t))) return SIZES[m[1]] ? `{${SIZES[m[1]][0]}}` : t;
    if (t === "{0.4}") return "{page}";
    if ((m = /^\{3\.0:([0-9a-f]{2})(00|01)00\}$/.exec(t))) { const md = MOODS.find((x) => x[0] === m[1]); return md ? `{mood:${md[1]}${m[2] === "01" ? "+" : ""}}` : t; }
    if ((m = /^\{201\.(\d+)\}$/.exec(t))) return `{g${m[1]}}`;
    return t;
  });
}
export function rawOf(text) {
  return String(text || "").replace(TOKEN, (t) => {
    let m;
    if (t === "{/colour}") return "{0.3:ffff}";
    const c = COLOURS.find((x) => t === `{${x.token}}`);
    if (c) return `{0.3:${c.id}}`;
    const s = Object.entries(SIZES).find(([, v]) => t === `{${v[0]}}`);
    if (s) return `{0.2:${s[0]}}`;
    if (t === "{page}") return "{0.4}";
    if ((m = /^\{mood:([a-z]+)(\+?)\}$/.exec(t))) { const md = MOODS.find((x) => x[1] === m[1]); return md ? `{3.0:${md[0]}${m[2] ? "01" : "00"}00}` : t; }
    if ((m = /^\{g(\d+)\}$/.exec(t))) return `{201.${m[1]}}`;
    return t;
  });
}

// ---- a line as it reads ----
// the runs of a page: [{text, colour (css | null), size (1 = normal)}], and the animations named in it
function runs(raw) {
  const out = [], anims = [];
  let colour = null, size = 1;
  for (const part of String(raw || "").split(/(\{[^{}]*\})/)) {
    if (!part) continue;
    let m;
    if ((m = /^\{0\.3:([0-9a-f]{4})\}$/.exec(part))) { const c = COLOURS.find((x) => x.id === m[1]); colour = m[1] === "ffff" ? null : c ? c.css : COLOURS[0].css; continue; }
    if ((m = /^\{0\.2:([0-9a-f]{4})\}$/.exec(part))) { size = SIZES[m[1]] ? SIZES[m[1]][1] : 1; continue; }
    if ((m = /^\{anim:(.*)\}$/.exec(part))) { anims.push(m[1]); continue; }
    if (/^\{2\.[^}]*\}$/.exec(part)) { out.push({ text: "###", colour, size, filled: true }); continue; }      // (a number or a name the game fills in)
    if ((m = /^\{201\.6:([0-9a-f]+)\}$/.exec(part))) { const w = plural(m[1]); if (w.length) out.push({ text: w[w.length - 1], colour, size, filled: true }); continue; }      // (one word or the other, by a number: shown as the many)
    if (/^\{[^{}]*\}$/.test(part)) continue;
    out.push({ text: part, colour, size });
  }
  return { runs: out, anims };
}
const animWords = (n) => String(n || "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
export function render(raw, { chips = false } = {}) {
  const out = h("span.wd-text");
  const pages = String(raw || "").split("{0.4}");
  pages.forEach((page, i) => {
    if (i) out.append(h("span.wd-mark", { title: "Next box" }, " ¶ "));
    const r = runs(page);
    if (chips) for (const a of r.anims) out.append(h("span.sp-anim", { title: `Animation and voice clip` }, animWords(a)), " ");
    for (const x of r.runs) {
      const t = x.text.replace(/\s*\n\s*/g, " ");
      if (x.colour || x.size !== 1 || x.filled) out.append(h("span", { style: { color: x.colour || "", fontSize: x.size !== 1 ? `${x.size}em` : "" }, title: x.filled ? "Filled in while playing" : null }, t));
      else out.append(t);
    }
  });
  return out;
}

// a line as it reads, one block for each box the game shows it in
export function pagesOf(raw, { chips = false } = {}) {
  const out = h("div.wd-say");
  for (const page of String(raw || "").split("{0.4}")) {
    const r = runs(page), row = h("div.wd-page");
    if (chips) for (const a of r.anims) row.append(h("span.sp-anim", { title: `Animation and voice clip` }, animWords(a)), " ");
    for (const x of r.runs) {
      const t = x.text.replace(/\s*\n\s*/g, " ");
      if (x.colour || x.size !== 1 || x.filled) row.append(h("span", { style: { color: x.colour || "", fontSize: x.size !== 1 ? `${x.size}em` : "" }, title: x.filled ? "Filled in while playing" : null }, t));
      else row.append(t);
    }
    out.append(row);
  }
  return out;
}

// ---- the game's own window, font and measure ----
let box = null;
export function talkbox() {
  if (box) return box;
  box = (async () => {
    const info = await fetch("/api/talkbox").then((r) => (r.ok ? r.json() : { lines: 3, longest: [], font: "ClarimoUDPE-Regular" }), () => ({ lines: 3, longest: [], font: "ClarimoUDPE-Regular" }));
    let family = "system-ui, sans-serif", own = false;
    try {
      const f = new FontFace("GameTalk", `url(/api/talkbox?font=${encodeURIComponent(info.font)})`);
      await f.load();
      document.fonts.add(f);
      family = "GameTalk, system-ui, sans-serif"; own = true;
    } catch (e) { /* (the game's font could not be read: the page's own font, and the preview says so) */ }
    const ctx = document.createElement("canvas").getContext("2d");
    const width = (text, size = 1) => { ctx.font = `${100 * size}px ${family}`; return ctx.measureText(text).width; };
    // "full" is the widest line the game itself has (measured in its own font)
    const full = Math.max(1, ...(info.longest || []).map((l) => width(l)));
    return { lines: info.lines || 3, family, own, width, full };
  })();
  return box;
}

// one page laid out as the game has it: its lines, each a list of runs, and how full each is (1 = as wide as the game's widest line)
function layout(raw, tb) {
  return String(raw || "").split("{0.4}").map((page) => {
    const lines = [[]];
    for (const x of runs(page).runs) {
      const bits = x.text.split("\n");
      bits.forEach((b, i) => { if (i) lines.push([]); if (b) lines[lines.length - 1].push({ ...x, text: b }); });
    }
    while (lines.length > 1 && !lines[lines.length - 1].length) lines.pop();
    return lines.map((ln) => ({ runs: ln, fill: tb ? ln.reduce((w, x) => w + tb.width(x.text, x.size), 0) / tb.full : 0 }));
  });
}

// the game's window (its art as three layers) with a place for the words and the speaker's name plate
function frame(name = "", kind = "Common") {
  const el = h("div.sp-bubble", { "aria-label": "Speech box preview" });
  const pic = (n) => `url(/api/talkbox?picture=${n})`;
  const layer = (cls, n) => h("div.sp-layer." + cls, { style: { maskImage: pic(n), webkitMaskImage: pic(n) } });
  el.append(layer("sh", `MessageWindow${kind}BaseSh_00`), layer("base", `MessageWindow${kind}Base_00`), layer("deco", `MessageWindow${kind}Deco_00`));
  const text = h("div.sp-lines");
  el.append(text);
  if (name) el.append(h("div.sp-name", name));
  return { el, text };
}

export function bubble(raw, { name = "", page = 0, kind = "Common" } = {}) {
  const { el, text } = frame(name, kind);
  const state = { el, pages: 1, page: 0, fit: [] };
  talkbox().then((tb) => {
    const pages = layout(raw, tb);
    state.pages = pages.length;
    state.page = Math.max(0, Math.min(pages.length - 1, page));
    const lines = pages[state.page] || [];
    state.fit = pages.map((p) => ({ lines: p.length, over: p.length > tb.lines, fills: p.map((l) => l.fill) }));
    text.style.fontFamily = tb.family;
    text.replaceChildren(...lines.map((ln) => h("div.sp-line" + (ln.fill > 1.001 ? ".over" : ""),
      ...ln.runs.map((x) => h("span", { style: { color: x.colour || "", fontSize: x.size !== 1 ? `${x.size}em` : "" } }, x.text)))));
    if (lines.length > tb.lines) text.classList.add("over");
    if (state.onReady) state.onReady(state);
  });
  return state;
}

// ---- the text re-wrapped to the box ----
// words with the marks that stand before them kept on them; a page of at most `lines` lines no wider than the game's widest
export async function fitText(text) {
  const tb = await talkbox();
  const pages = [];
  for (const page of rawOf(text).split("{0.4}")) {
    const words = page.replace(/\s+/g, " ").trim().split(" ").filter(Boolean);
    const lines = [];
    let cur = "", size = 1, curW = 0;
    for (const w of words) {
      const plainW = w.replace(TOKEN, "");
      const sz = /\{0\.2:([0-9a-f]{4})\}/.exec(w);
      if (sz && SIZES[sz[1]]) size = SIZES[sz[1]][1];
      const ww = tb.width(plainW, size), sp = cur ? tb.width(" ", size) : 0;
      if (cur && curW + sp + ww > tb.full) { lines.push(cur); cur = w; curW = ww; }
      else { cur = cur ? cur + " " + w : w; curW += sp + ww; }
    }
    if (cur) lines.push(cur);
    for (let i = 0; i < Math.max(1, lines.length); i += tb.lines) pages.push(lines.slice(i, i + tb.lines).join("\n"));
  }
  return friendly(pages.join("{0.4}"));
}

// ---- a line as cells: what the box that changes a line works on ----
// EDITED IN THE PREVIEW (a design decision, 2026-11-15: the text is clicked and edited in the preview box, and colour and the other effects are applied
// to selected words with buttons, never by typing tags). So the game's speech box IS the place the words are typed. A line is pages of cells; a cell is a letter ({ch}), a line break
// ({nl}) or a mark ({m: the mark as the game holds it}), each with the colour and size it stands in. A colour or a size is a property of the letters, so
// selecting words and clicking a swatch sets it: no tag is typed. The marks that are not letters (a pause, an animation, a mood, a filled-in number) are
// small chips in the text, deleted like a letter; the grammar marks the game puts before names are kept, unseen.
export function toPages(raw) {
  const pages = [[]];
  let c = null, s = null;
  for (const part of String(raw || "").split(/(\{[^{}]*\})/)) {
    if (!part) continue;
    let m;
    if ((m = /^\{0\.3:([0-9a-f]{4})\}$/.exec(part))) { c = m[1] === "ffff" ? null : m[1]; continue; }
    if ((m = /^\{0\.2:([0-9a-f]{4})\}$/.exec(part))) { s = m[1] === "6400" ? null : m[1]; continue; }
    if (part === "{0.4}") { pages.push([]); continue; }
    const page = pages[pages.length - 1];
    if (/^\{[^{}]*\}$/.test(part)) { page.push({ m: part, c, s }); continue; }
    for (let i = 0; i < part.length; i++) page.push(part[i] === "\n" ? { nl: true, c, s } : { ch: part[i], c, s });
  }
  return pages;
}
export function toRaw(pages) {
  let c = null, s = null, out = "";
  pages.forEach((page, i) => {
    if (i) out += "{0.4}";
    for (const x of page) {
      if (!x.nl) {
        if ((x.c || null) !== c) { c = x.c || null; out += `{0.3:${c || "ffff"}}`; }
        if ((x.s || null) !== s) { s = x.s || null; out += `{0.2:${s || "6400"}}`; }
      }
      out += x.nl ? "\n" : x.m ? x.m : x.ch;
    }
  });
  if (c) out += "{0.3:ffff}";
  if (s) out += "{0.2:6400}";
  return out;
}
const PAUSES = ["A short pause", "A medium pause", "A long pause"];
// what a mark is, for its chip: {k: kind, label, title}; k "hid": kept but not shown
export function markInfo(raw) {
  let m;
  if ((m = /^\{pause:(\d)\}$/.exec(raw))) return { k: "pause", label: "‖", title: `${PAUSES[+m[1]] || "A pause"}` };
  if ((m = /^\{anim:(.*)\}$/.exec(raw))) return { k: "anim", label: "▶", title: `Plays ${animWords(m[1])}` };
  if ((m = /^\{3\.0:([0-9a-f]{2})/.exec(raw))) { const md = MOODS.find((x) => x[0] === m[1]); return { k: "mood", label: "☺", title: `Mood: ${md ? md[1] : "another"}` }; }
  if ((m = /^\{201\.6:([0-9a-f]+)\}$/.exec(raw))) { const w = plural(m[1]); return { k: "fill", label: w.length ? w.join("/") : "###", title: "Singular or plural word" }; }
  if (/^\{2\./.test(raw)) return { k: "fill", label: "###", title: "Filled in while playing" };
  if (/^\{201\./.test(raw)) return { k: "hid", label: "", title: "" };
  return { k: "other", label: "•", title: `Game mark ${raw}` };
}
// the two words of a "one or many" mark ({201.6:<length, letters, length, letters>}): ["rupee", "rupees"]
function plural(hex) {
  const b = (hex.match(/../g) || []).map((x) => parseInt(x, 16)), out = [];
  let i = 0;
  while (i + 1 < b.length) { const n = b[i] | (b[i + 1] << 8); i += 2; if (!n || i + n > b.length) break; out.push(String.fromCharCode(...b.slice(i, i + n)).trim()); i += n; }
  return out;
}
const cssOf = (c) => { const k = COLOURS.find((x) => x.id === c); return c ? (k ? k.css : COLOURS[0].css) : ""; };
const scaleOf = (s) => (s && SIZES[s] ? SIZES[s][1] : 1);
// a page drawn into the box: runs of letters (a span per colour and size), the marks as chips, and a last empty break so the cursor has a line to stand on
function drawPage(root, cells) {
  const kids = [];
  let run = null;
  const flush = () => {
    if (!run) return;
    kids.push(h("span", { dataset: { run: "1", c: run.c || "", s: run.s || "" }, style: { color: cssOf(run.c), fontSize: scaleOf(run.s) !== 1 ? `${scaleOf(run.s)}em` : "" } }, run.text));
    run = null;
  };
  for (const x of cells) {
    if (x.m) {
      flush();
      const info = markInfo(x.m);
      const chip = h("span.sp-chip." + info.k, { dataset: { m: x.m, c: x.c || "", s: x.s || "" }, title: info.title || null }, info.label);
      chip.setAttribute("contenteditable", "false");
      kids.push(chip);
      continue;
    }
    if (!run || (!x.nl && ((x.c || null) !== run.c || (x.s || null) !== run.s))) { flush(); run = { c: x.c || null, s: x.s || null, text: "" }; }
    run.text += x.nl ? "\n" : x.ch;
  }
  flush();
  kids.push(h("br", { dataset: { pad: "1" } }));
  root.replaceChildren(...kids);
}
// the box read back: {cells, map}; map: where each piece of the page's text is in the cells ([{node, at, n, kind}]), for the cursor
function scan(root) {
  const cells = [], map = [];
  const walk = (el, c, s) => {
    for (const n of el.childNodes) {
      if (n.nodeType === 3) {
        map.push({ node: n, at: cells.length, n: n.data.length, kind: "text" });
        for (let i = 0; i < n.data.length; i++) { const ch = n.data[i]; cells.push(ch === "\n" ? { nl: true, c, s } : { ch: ch === " " ? " " : ch, c, s }); }
      } else if (n.nodeType === 1) {
        const d = n.dataset || {};
        if (d.m) { map.push({ node: n, at: cells.length, n: 1, kind: "chip" }); cells.push({ m: d.m, c: d.c || null, s: d.s || null }); }
        else if (n.tagName === "BR") {
          const pad = !!d.pad || (!n.nextSibling && n.parentNode === root);
          map.push({ node: n, at: cells.length, n: pad ? 0 : 1, kind: "br" });
          if (!pad) cells.push({ nl: true, c, s });
        } else {
          if (/^(DIV|P)$/.test(n.tagName) && cells.length) cells.push({ nl: true, c, s });      // (a block the browser made of a new line)
          walk(n, d.run ? d.c || null : c, d.run ? d.s || null : s);
        }
      }
    }
  };
  walk(root, null, null);
  return { cells, map };
}
const FOLLOWS = 4;      // (Node.DOCUMENT_POSITION_FOLLOWING)
// a place of the selection (a node and an offset in it) as a number of cells from the page's start
function toIndex(root, sc, node, off) {
  const total = sc.cells.length;
  const chip = node.nodeType === 1 ? (node.dataset && node.dataset.m ? node : null) : node.parentElement && node.parentElement.closest ? node.parentElement.closest("[data-m]") : null;
  if (chip && root.contains(chip)) { const e = sc.map.find((x) => x.node === chip); return e ? e.at + (off > 0 ? 1 : 0) : total; }
  if (node.nodeType === 3) { const e = sc.map.find((x) => x.node === node); return e ? e.at + Math.min(off, e.n) : total; }
  const kid = node.childNodes[off] || null;
  for (const e of sc.map) {
    if (kid ? (kid === e.node || kid.contains(e.node) || (kid.compareDocumentPosition(e.node) & FOLLOWS)) : ((node.compareDocumentPosition(e.node) & FOLLOWS) && !node.contains(e.node))) return e.at;
  }
  return total;
}
// ...and back: [node, offset]. Between two runs it is the end of the first, so typing goes on in the colour before the cursor
function toPoint(root, sc, idx) {
  for (const e of sc.map) if (e.kind === "text" && idx >= e.at && idx <= e.at + e.n) return [e.node, idx - e.at];
  const e = sc.map.find((x) => x.at === idx && x.kind !== "text");
  if (e) return [e.node.parentNode, [...e.node.parentNode.childNodes].indexOf(e.node)];
  const last = root.lastChild;
  return [root, root.childNodes.length - (last && last.tagName === "BR" ? 1 : 0)];
}

// ---- the box that changes a line ----
export function editor({ text, who = "", anims = [], changed = false, onKeep, onCancel, onBack, file = null }) {
  let pages = toPages(text), page = 0, dirty = false, tb = null, sizeBtns = null;
  let last = { a: 0, b: 0 };                       // (the selection, in cells of the page, kept while a list of the tool row has the focus)
  const hist = [], fwd = [];
  let histAt = 0;
  const { el: box, text: holder } = frame(who);
  const root = h("div.sp-text", { spellcheck: "true", role: "textbox", "aria-multiline": "true", "aria-label": "The words" });
  try { root.contentEditable = "plaintext-only"; } catch (e) { root.contentEditable = "true"; }
  if (root.contentEditable !== "plaintext-only") root.contentEditable = "true";
  holder.append(root);
  const stage = h("div.sp-stage", box), meter = h("div.sp-meter"), pagerSlot = h("span.sp-group.sp-pages", { role: "group", "aria-label": "Boxes of this line" });
  const area = h("textarea.wd-area", { rows: 4, spellcheck: "false", "aria-label": "Marks as text" });
  const rawBox = h("details.sp-raw", h("summary", { title: "The line with its marks written out" }, ico("code"), h("span", "Edit as text")), area,
    h("div.wd-hint", "Keep each {mark} whole"));

  const keepFocus = (el) => { el.addEventListener("mousedown", (e) => e.preventDefault()); return el; };
  const sync = () => { pages[page] = scan(root).cells; };
  const selNow = () => {
    const sel = getSelection();
    if (!sel || !sel.rangeCount) return null;
    const r = sel.getRangeAt(0);
    if (!root.contains(r.startContainer) || !root.contains(r.endContainer)) return null;
    const sc = scan(root);
    const a = toIndex(root, sc, r.startContainer, r.startOffset), b = toIndex(root, sc, r.endContainer, r.endOffset);
    return { a: Math.min(a, b), b: Math.max(a, b) };
  };
  const setSel = (a, b = a) => {
    const sc = scan(root), n = sc.cells.length;
    const [n1, o1] = toPoint(root, sc, Math.max(0, Math.min(n, a))), [n2, o2] = toPoint(root, sc, Math.max(0, Math.min(n, b)));
    const r = document.createRange();
    try { r.setStart(n1, o1); r.setEnd(n2, o2); } catch (e) { return; }
    const sel = getSelection();
    sel.removeAllRanges(); sel.addRange(r);
    last = { a, b };
  };
  const onSel = () => { if (!root.isConnected) { document.removeEventListener("selectionchange", onSel); return; } const s = selNow(); if (s) { last = s; paintSizes(); } };
  document.addEventListener("selectionchange", onSel);

  function meters() {
    if (!tb) return;
    const fit = layout(toRaw(pages), tb).map((p) => ({ lines: p.length, over: p.length > tb.lines, fills: p.map((l) => l.fill) }));
    const f = fit[page] || { lines: 0, fills: [] };
    const go = (to) => { sync(); page = to; draw(); root.focus({ preventScroll: true }); setSel(0); };
    pagerSlot.replaceChildren(
      keepFocus(h("button.sp-tool.sp-icon", { type: "button", disabled: page <= 0, title: "Box before", "aria-label": "Box before", onclick: () => go(page - 1) }, ico("prev"))),
      h("span.sp-count", { title: `Box ${page + 1} of ${pages.length}` }, `${page + 1} of ${pages.length}`),
      keepFocus(h("button.sp-tool.sp-icon", { type: "button", disabled: page >= pages.length - 1, title: "Next box", "aria-label": "Next box", onclick: () => go(page + 1) }, ico("next"))));
    const bars = h("div.sp-bars", ...[0, 1, 2].map((i) => {
      const v = f.fills[i];
      return h("div.sp-bar" + (v === undefined ? ".empty" : v > 1.001 ? ".over" : ""), { title: v === undefined ? `Line ${i + 1}: empty` : `Line ${i + 1}: ${Math.round(v * 100)} %` },
        h("i", { style: { width: `${Math.min(100, Math.round((v || 0) * 100))}%` } }));
    }));
    const bad = fit.map((p, i) => (p.over || p.fills.some((v) => v > 1.001) ? i + 1 : 0)).filter(Boolean);
    const say = bad.length ? h("span.sp-warn", `Box ${bad.join(", ")} ${bad.length === 1 ? "does" : "do"} not fit. Try Fit.`)
      : h("span.sp-ok", `${f.lines} of 3 lines`);
    const stray = strayColours(toRaw(pages), file);
    const odd = stray.length ? h("span.sp-warn", { "data-k": "sp-stray" }, `${stray.map((c) => c.name).join(" and ")} will not show in this box.`) : null;
    meter.replaceChildren(bars, say, ...(odd ? [odd] : []));
    holder.classList.toggle("over", !!f.over);
    joinBtn.disabled = page <= 0;
  }
  // Small and Big show when they are on (a design decision, 2026-11-15): lit while the selected words (or the
  // word at the cursor, or the letters typed there) have that size
  function paintSizes() {
    if (!sizeBtns) return;
    const cells = scan(root).cells, s = last, r = span(cells, { a: Math.max(0, Math.min(cells.length, s.a)), b: Math.max(0, Math.min(cells.length, s.b)) });
    const at = r ? cells.slice(r.a, r.b).filter((x) => !x.nl && !x.m) : [attrsAt(cells, s.a)];
    for (const [id, b] of Object.entries(sizeBtns)) { const on = at.length > 0 && at.every((x) => (x.s || null) === id); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
  }
  function draw() {
    page = Math.max(0, Math.min(pages.length - 1, page));
    drawPage(root, pages[page]);
    if (rawBox.open) area.value = friendly(toRaw(pages));
    meters();
    paintSizes();
  }
  // undo inside the box: what the line was before each button, and before each burst of typing
  const state = () => ({ raw: toRaw(pages), page, at: last.b });
  const snap = () => { sync(); const s = state(); if (!hist.length || hist[hist.length - 1].raw !== s.raw) { hist.push(s); if (hist.length > 100) hist.shift(); } fwd.length = 0; histAt = performance.now(); };
  const restore = (s) => { pages = toPages(s.raw); page = s.page; dirty = true; draw(); root.focus({ preventScroll: true }); setSel(s.at); };
  const undo = () => { sync(); const cur = state(); let s = hist.pop(); if (s && s.raw === cur.raw) s = hist.pop(); if (!s) return; fwd.push(cur); restore(s); };
  const redo = () => { const s = fwd.pop(); if (!s) return; sync(); hist.push(state()); restore(s); };
  // every button: the box is read, the change is made on the page's cells, the box is drawn again and the selection put back
  function op(fn) {
    const live = selNow();
    snap();
    const s = live || last, cells = pages[page];
    const to = fn(cells, { a: Math.max(0, Math.min(cells.length, s.a)), b: Math.max(0, Math.min(cells.length, s.b)) });
    if (!to) return;
    dirty = true;
    draw();
    root.focus({ preventScroll: true });
    setSel(to.a, to.b === undefined ? to.a : to.b);
  }
  // the selected cells, or the word the cursor is in (a click on a word, then a swatch, colours the word)
  const span = (cells, s) => {
    if (s.a < s.b) return s;
    const letter = (x) => x && x.ch !== undefined && /[\p{L}\p{N}'’-]/u.test(x.ch);
    let a = s.a, b = s.a;
    while (a > 0 && (letter(cells[a - 1]) || (cells[a - 1] && cells[a - 1].m && markInfo(cells[a - 1].m).k === "hid"))) a--;
    while (b < cells.length && letter(cells[b])) b++;
    return a < b ? { a, b } : null;
  };
  const say = (m) => { meter.querySelector(".sp-ok, .sp-warn")?.replaceWith(h("span.sp-warn", m)); };
  const colour = (id) => op((cells, s) => { const r = span(cells, s); if (!r) { say("Select the words to colour first."); return null; } for (let i = r.a; i < r.b; i++) cells[i].c = id; return r; });
  const size = (id) => op((cells, s) => {
    const r = span(cells, s);
    if (!r) { say("Select the words first."); return null; }
    const allSo = cells.slice(r.a, r.b).every((x) => x.nl || (x.s || null) === id);
    for (let i = r.a; i < r.b; i++) cells[i].s = allSo ? null : id;
    return r;
  });
  const attrsAt = (cells, i) => { const x = cells[i - 1] || cells[i]; return { c: x ? x.c || null : null, s: x ? x.s || null : null }; };
  const mark = (raw) => op((cells, s) => { cells.splice(s.b, 0, { m: raw, ...attrsAt(cells, s.b) }); return { a: s.b + 1 }; });
  const insert = (str) => op((cells, s) => {
    const at = attrsAt(cells, s.a), add = [];
    for (const ch of String(str || "").replace(/\r/g, "")) for (let i = 0; i < ch.length; i++) add.push(ch[i] === "\n" ? { nl: true, ...at } : { ch: ch[i], ...at });
    cells.splice(s.a, s.b - s.a, ...add);
    return { a: s.a + add.length };
  });
  const newPage = () => op((cells, s) => { pages.splice(page, 1, cells.slice(0, s.a), cells.slice(s.a)); page += 1; return { a: 0 }; });
  const joinPage = () => { if (page <= 0) return; op((cells) => { const at = pages[page - 1].length; pages.splice(page - 1, 2, pages[page - 1].concat(cells)); page -= 1; return { a: at }; }); };
  const fit = () => { snap(); fitText(friendly(toRaw(pages))).then((t) => { pages = toPages(rawOf(t)); dirty = true; draw(); root.focus({ preventScroll: true }); setSel(0); }); };

  // typing is the browser's own (so spelling, an input method and the arrow keys are as anywhere); Enter and a paste are put in as plain letters
  root.addEventListener("beforeinput", (e) => {
    const t = e.inputType || "";
    if (t === "insertParagraph" || t === "insertLineBreak") { e.preventDefault(); insert("\n"); }
    else if (t.startsWith("format")) e.preventDefault();
    else if (t === "historyUndo") { e.preventDefault(); undo(); }
    else if (t === "historyRedo") { e.preventDefault(); redo(); }
    else if (performance.now() - histAt > 900) snap();
  });
  root.addEventListener("paste", (e) => { e.preventDefault(); insert((e.clipboardData && e.clipboardData.getData("text/plain")) || ""); });
  root.addEventListener("drop", (e) => e.preventDefault());
  root.addEventListener("input", () => { sync(); dirty = true; if (rawBox.open) area.value = friendly(toRaw(pages)); meters(); });
  box.addEventListener("mousedown", (e) => { if (!root.contains(e.target)) { e.preventDefault(); root.focus({ preventScroll: true }); setSel(scan(root).cells.length); } });
  area.addEventListener("input", () => { pages = toPages(rawOf(area.value.replace(/\r\n/g, "\n"))); dirty = true; page = Math.min(page, pages.length - 1); drawPage(root, pages[page]); meters(); });
  rawBox.addEventListener("toggle", () => { if (rawBox.open) { sync(); area.value = friendly(toRaw(pages)); } });

  const btn = (label, title, fn, cls = "", icon = "") => keepFocus(h("button.sp-tool" + cls, { type: "button", title, onclick: fn }, icon ? ico(icon) : null, h("span", label)));
  // a list of marks to put in at the cursor: its icon in the colour its chips have in the box
  const pick = (label, title, options, fn, icon) => {
    const s = h("select", { title, "aria-label": label }, h("option", { value: "" }, label.replace("…", "")), ...options.map(([v, n]) => h("option", { value: v }, n)));
    s.onchange = () => { const v = s.value; s.value = ""; if (v) fn(v); };
    return h("label.sp-pick." + icon, { title }, ico(icon), s, ico("caret", "sp-caret"));
  };
  const swatches = coloursFor(file).map((c) => keepFocus(h("button.sp-swatch", { type: "button", title: `${c.name}`, "aria-label": c.name, style: { background: c.css },
    onclick: () => colour(c.id) })));
  swatches.push(keepFocus(h("button.sp-swatch.none", { type: "button", title: "No colour", "aria-label": "No colour", onclick: () => colour(null) })));
  const joinBtn = btn("Join", "Join with the box before", joinPage, "", "join");
  sizeBtns = { "5000": btn("Small", "Small letters", () => size("5000"), ".sz.small"),
    "7d00": btn("Big", "Big letters", () => size("7d00"), ".sz.big") };
  // THE TOOLS AS THREE ROWS (a design decision, 2026-11-18): Box (which box, a new one, join,
  // fit), Text (colour and size of the words selected), Add (a pause, an animation or a mood at the cursor), each a short name on the left
  const group = (name, cls, ...kids) => h("span.sp-group" + cls, { role: "group", "aria-label": name, title: name }, ...kids);
  const row = (name, ...kids) => h("div.sp-row", h("span.sp-rl", name), h("div.sp-rc", ...kids));
  const picks = h("div.sp-picks", { title: "Put in at the cursor. Backspace takes it out" },
    pick("Pause…", "Pause in the typing", PAUSES.map((n, i) => [String(i), n]), (v) => mark(`{pause:${v}}`), "pause"),
    pick("Animation…", "Animation and voice clip", anims.map((a) => [a, animWords(a)]), (v) => mark(`{anim:${v}}`), "anim"),
    pick("Mood…", "Mood from here on", MOODS.map(([, n]) => [n, n.charAt(0).toUpperCase() + n.slice(1)]), (v) => mark(rawOf(`{mood:${v}}`)), "mood"));
  const tools = h("div.sp-tools", { role: "toolbar", "aria-label": "Colour and effects" },
    row("Box", pagerSlot, group("Message boxes", "", btn("New Box", "Split at the cursor", newPage, "", "newbox"), joinBtn, btn("Fit", "Re-wrap to fit the box", fit, ".go", "fit"))),
    row("Text", group("Colour selected words", ".colours", ...swatches), group("Letter size", "", sizeBtns["5000"], sizeBtns["7d00"])),
    row("Add", picks));
  if (!anims.length) { const a = tools.querySelector('select[aria-label="Animation…"]'); a.disabled = true; a.closest(".sp-pick").classList.add("off"); }

  const done = () => onCancel && onCancel();
  const value = () => { sync(); if (!dirty) return text; const full = pages.filter((p) => p.length); return toRaw(full.length ? full : [[]]); };
  const save = () => { const v = value(); if (!v.replace(TOKEN, "").trim()) return false; return onKeep && onKeep(v); };
  const keys = (e) => {
    e.stopPropagation();
    const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
    if (e.key === "Escape") { e.preventDefault(); done(); }
    else if (e.key === "Enter" && mod) { e.preventDefault(); save(); }
    else if (e.key === "Enter" && !e.isComposing && e.currentTarget === root) { e.preventDefault(); insert("\n"); }
    else if (mod && k === "z" && !e.shiftKey && e.currentTarget === root) { e.preventDefault(); undo(); }
    else if (mod && (k === "y" || (k === "z" && e.shiftKey)) && e.currentTarget === root) { e.preventDefault(); redo(); }
    else if (e.key === "Backspace" && e.currentTarget === root && page > 0) { const s = selNow(); if (s && s.a === 0 && s.b === 0) { e.preventDefault(); joinPage(); } }
  };
  root.addEventListener("keydown", keys);
  area.addEventListener("keydown", keys);
  const el = h("div.wd-edit.sp-editor", stage, meter, tools, rawBox,
    h("div.wd-edit-row.sp-foot",
      changed ? h("button.z-btn.quiet.sm.sp-back", { type: "button", onclick: () => onBack && onBack(), title: "Back to the game's own words" }, ico("back"), h("span", "Put Back")) : null,
      h("span.sp-grow"),
      h("button.z-btn.quiet.sm", { type: "button", onclick: done, title: "Leave unchanged (Esc)" }, "Cancel"),
      h("button.z-btn.primary.sm", { type: "button", onclick: save, title: "Keep these words (Ctrl+Enter)" }, "Keep")));
  el.refocus = () => { if (root.isConnected) { root.focus({ preventScroll: true }); setSel(last.a, last.b); } };
  el.speech = { get raw() { sync(); return toRaw(pages); }, get page() { return page; }, get dirty() { return dirty; }, keep: save, root, select: setSel, colour, size, mark, insert, newPage, joinPage, undo, redo };
  draw();
  talkbox().then((t) => { tb = t; holder.style.fontFamily = t.family; meters(); });
  setTimeout(() => { if (root.isConnected) { root.focus({ preventScroll: true }); setSel(scan(root).cells.length); } }, 0);
  return el;
}

// a phrase replaced in a line, whatever marks stand between its words ("Deku Shield" also finds "{g13}Deku {g13}Shield"); null when the line has no such phrase
export function replaceIn(raw, from, to) {
  const ws = String(from || "").trim().split(/\s+/).filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!ws.length) return null;
  const marks = "(?:\\{[^{}]*\\})*";
  const rx = new RegExp(ws.map((w) => marks + w).join("\\s+"), "gi");
  const out = String(raw || "").replace(rx, (m) => {
    const lead = (m.match(/^(?:\{(?:0\.3|0\.2|3\.0|anim|pause)[^{}]*\})+/) || [""])[0];      // (a colour, size, mood or animation that started before the phrase stays; grammar marks go with the old words)
    return lead + to;
  });
  return out === raw ? null : out;
}

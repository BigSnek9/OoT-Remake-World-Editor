// Export and Import (MAKER.md 30; the level menu in topbar.js).
// oot/share.py makes and reads the files. Routes:
//   POST /api/share/mod {name, groundLight, walkMap} → Export: `<Mod>.zip`, the mod folder built again from the SAVED project, with
//                                           zz_SizeTable beside it and the level's .zmaker inside: unzipped into any game's
//                                           mods folder it plays; Import opens it in the editor
//   GET  /api/share?name=<project>        → the bare .zmaker (the change list, text and pictures, no game files)
//   POST /api/share/open {data: base64, name?} → {name, rev, modId, counts, pictures, problems}: a NEW project
// So Export saves first: an untitled level asks for a name (the editing tools' Save dialog), unsaved changes are saved, then the
// saved level is shared. Open a shared level opens the new project through the menu's own open (the editing tools ask about
// unsaved changes first). A 404 `no-route` (an older server) says "isn't ready yet" and changes nothing.
import { el } from "./state.js";
import { api } from "./api.js";
import { toast } from "./shell.js";
import { editorRef } from "./editorref.js";
import { h, dialog, clear } from "./edit/dom.js";
import { groundLightOn, walkRemakeOn } from "./playopts.js";

const MAX_BYTES = 12 * 1024 * 1024;   // (base64 of it stays under the server's 16 MB body limit)
const notYet = (e) => e && ((e.status === 404 && e.code === "no-route") || e.status === 405);

function base64(buf) {
  const b = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  return btoa(s);
}

// the level saved under a name, or null (the player cancelled the name, or the save failed: it says why itself)
async function savedName(ch) {
  if (ch.mod && !ch.dirty) return ch.mod;
  if (typeof ch.save !== "function") return ch.mod || null;
  const ok = await ch.save();
  return ok && ch.mod && !ch.dirty ? ch.mod : null;
}

// the mod's folder name in the game's mods folder: oot/share.py mod_folder (plain ASCII, no leading - _ or ., short)
export function modFolder(n) {
  let s = String(n || "").replace(/[^A-Za-z0-9 _-]+/g, "").replace(/ +/g, " ").trim().replace(/^[-_. ]+/, "").slice(0, 32).replace(/[ .]+$/, "");
  if (!s || /^(con|prn|aux|nul|com\d|lpt\d|zz_sizetable|zz_merged|editorplaytest)$/i.test(s)) s = "WorldEditorMod";
  return s;
}

function download(bytes, file) {
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/zip" }));
  const a = el("a");
  a.href = url; a.download = file; a.hidden = true;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

// what a level holds that the build makes into game files (oot/build.py): pieces and triggers (changes), people (characters), changed game text
// (words), talk steps of the game's own people (talkSteps) and shaped ground (ground). Labels and unlocked pieces are the editor's own: never built.
// (a reported bug, 2026-11-18: no export though characters were placed: only `changes` was counted)
export function hasWork(doc) {
  if (!doc) return false;
  const n = (v) => (Array.isArray(v) ? v.length : v && typeof v === "object" ? Object.values(v).some((x) => (Array.isArray(x) ? x.length : !!x)) : 0);
  return !!(n(doc.changes) || n(doc.characters) || n(doc.words) || n(doc.talkSteps) || n(doc.ground));
}

// (a design decision, 2026-11-17): Export is a .zip
// of the mod folder, built again from the saved level, with the size table beside it; the level's .zmaker rides inside it for Import
let exporting = false;
export async function shareLevel() {
  const ch = editorRef.changes;
  const doc = ch && typeof ch.doc === "function" ? ch.doc() : null;
  if (!hasWork(doc)) { toast("Nothing to export: place an object or a person, or shape the ground, first.", "warn", { ms: 8000 }); return; }   // (a warning: as a plain note it was missed)
  if (exporting) { toast("The Export window is already open.", "info"); return; }
  if (!ch.mod) toast("Name your mod to export it.", "info", { ms: 5000 });
  const name = await savedName(ch);
  if (!name) { toast("Not exported: save the mod first.", "warn", { ms: 8000 }); return; }
  exportWindow(name);
}

// ---- the Export window (a design decision, 2026-11-18). POST /api/share/mod/info (oot/share.py mod_info) fills it; Export as… asks where
// (the browser's Save As: showSaveFilePicker, asked first while the click still counts), then fetches the zip and writes it there.
const MB = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(n >= 104857600 ? 0 : 1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const plural = (n, one, many = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : many}`;

// (a design decision, 2026-11-18: styled as the Pieces list and What's New are: the file as the start page's Continue card; each part a heading
// as What's New's and the Pieces list's (a coloured icon, the name, a count, a hairline); what is in it as compact rows with the count on the right,
// as the Pieces list's tabs; the files with a bar for their size)
const XP_ICON = {
  changes: '<path d="M10.5 2.8l2.7 2.7-7.6 7.6H2.9v-2.7z"/>',
  maps: '<path d="M1.8 4l4-1.5 4.4 1.5 4-1.5v9.5l-4 1.5-4.4-1.5-4 1.5z"/><path d="M5.8 2.5V12M10.2 4v9.5"/>',
  pieces: '<rect x="2" y="8.5" width="5.5" height="5.5" rx="1"/><rect x="8.5" y="8.5" width="5.5" height="5.5" rx="1"/><rect x="5.2" y="2" width="5.5" height="5.5" rx="1"/>',
  people: '<circle cx="8" cy="5" r="2.6"/><path d="M3 14c.3-3.2 2.3-5 5-5s4.7 1.8 5 5"/>',
  ground: '<path d="M1.5 13.5l4-6 3 4 2-2.5 4 4.5z"/><circle cx="11.5" cy="4.5" r="1.5"/>',
  files: '<path d="M2 4.5a1 1 0 0 1 1-1h3.2l1.5 1.6H13a1 1 0 0 1 1 1v6.4a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z"/>',
  table: '<rect x="2" y="2.5" width="12" height="11" rx="1"/><path d="M2 6h12M2 9.5h12M6.5 6v7.5"/>',
  cube: '<path d="M8 1.8l5.7 3.2v6.1L8 14.2l-5.7-3.1V5z"/><path d="M2.3 5L8 8.1 13.7 5M8 8.1v6.1"/>',
  build: '<path d="M4.5 2.8l8 5.2-8 5.2z"/>',      // (Play's arrow: the mod is built as Play builds it)
};
const XP_COLOR = { changes: "#9aa8bb", maps: "#7aa2ff", pieces: "#f0943a", people: "#f47c9b", ground: "#b98a5e", files: "#56c3e8", table: "#9aa8bb", build: "#41c088" };
// EXPORT BUILDS THE MOD AS PLAY WOULD RIGHT NOW (a design decision, 2026-12-01): Play's two experimental options go with the Export window's
// requests, so what was tested is what is shared. Until then Export always baked the ground's light, whatever Play did.
export const buildOptions = () => ({ groundLight: groundLightOn(), walkMap: walkRemakeOn() });
// the Build card's two rows, from what the server says the build it will save holds (not from the switches: an older server builds its own way)
export const buildRows = (b) => [
  { label: "Ground light", sub: b && b.groundLight ? "Baked (experimental)" : "The game's own" },
  { label: "Enemy walk map", sub: b && b.walkMap ? "Remade (experimental)" : "The game's own" },
];
const xsvg = (k) => { const s = h("span.xp-ic"); s.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${XP_ICON[k]}</svg>`; return s; };
function card(kind, title, sub, ...kids) {
  const sec = h("section.xp-sec", h("header.xp-h", xsvg(kind), h("b", title), sub ? h("span.xp-sub", sub) : null, h("span.xp-line")), ...kids);
  sec.style.setProperty("--c", XP_COLOR[kind] || "#9aa8bb");
  return sec;
}
// rows [{name|label, count, sub?}] as the Pieces list's: the name, a quiet second word, the count on the right; past `cap`, "+N more"
function chips(rows, cap = 14, total = rows.length) {
  const out = rows.slice(0, cap).map((r) => h("div.xp-row", { title: r.sub ? `${r.name || r.label}, ${r.sub}` : (r.name || r.label) },
    h("span.xp-row-n", r.name || r.label), r.sub ? h("span.xp-row-s", r.sub) : null, r.count != null ? h("span.xp-row-c", "×" + r.count) : null));
  const shown = Math.min(cap, rows.length);
  if (total > shown) out.push(h("div.xp-row.more", `+${total - shown} more`));
  return h("div.xp-rows", out);
}
// (two rows that are each a name and its state: two columns across the window, so both read in full; style.css .xp-two)
const twoWide = (rows) => { rows.classList.add("xp-two"); return rows; };
function more(label, lines) {
  if (!lines.length) return null;
  return h("details.xp-more", h("summary", label), h("ul", lines.map((l) => h("li", l))));
}

// ---- WHAT IS IN IT, LOOKED AT AND GONE TO (a design decision, 2026-11-18: a hover on a character or an added piece shows its card, with Go To
// and the usual asking and saving before another map; +1 More opens the list part way, with a scroll bar and a search, drawing only so many at
// once, its page numbers fading in only after +1 More; the same for Maps and
// Pieces added). A row of People, Pieces added or Maps shows its card a moment after the mouse rests on it (or at once on a click, Enter or Space):
// its picture, what it is, where it is, and Go To. Go To shuts the Export window and goes there (maker/piecedata.js goToPlacement: another map only
// after asking, and asking to save first when something is unsaved). "+N more" opens the list where it is: a search box, a box of its own height that
// scrolls, a page of rows at a time, and the page numbers, faded in. ----
const PAGE = 40;
let peek = null, cardFor = null, cardT = 0, leaveT = 0, closeExport = null;
const cardOff = () => { clearTimeout(cardT); clearTimeout(leaveT); if (peek) peek.classList.remove("on"); cardFor = null; };
async function goTo(t, name) {
  const close = closeExport;
  cardOff();
  if (close) close();
  const [{ goToPlacement }, idx] = await Promise.all([import("./maker/piecedata.js"), t.person ? import("./edit/index.js") : null]);
  // (a piece placed in the editor keeps its hash in the save; one without: its map opens, nothing picked)
  const set = String(t.set || ""), hash = t.person && idx ? idx.characterHash(t.person) : t.hash || null;
  goToPlacement({ area: set.split("/")[0], set, hash }, name);
}
function showCard(row, r) {
  if (!peek) {
    peek = h("div.xp-card", { role: "dialog", "aria-label": "About it" });
    peek.addEventListener("pointerenter", () => clearTimeout(leaveT));
    peek.addEventListener("pointerleave", () => { leaveT = setTimeout(cardOff, 160); });
    document.body.append(peek);
  }
  cardFor = row;
  const pic = h("div.xp-card-pic", xsvg(r.kind));
  pic.style.setProperty("--c", XP_COLOR[r.kind] || "#9aa8bb");
  if (r.type) import("./maker/thumbs.js").then((m) => m.thumbAt(r.type, Math.round(76 * Math.min(2, window.devicePixelRatio || 1)))).then((url) => {
    if (!url || cardFor !== row) return;
    const img = h("img", { alt: "", src: url });
    pic.replaceChildren(img);
  }).catch(() => {});
  const ts = r.targets || [];
  const go = (t, label = "Go To") => h("button.z-btn.sm.xp-go", { type: "button", "data-k": "go-to", onclick: () => goTo(t, r.name) }, label);
  const places = ts.length > 1 ? h("div.xp-card-places", ts.slice(0, 50).map((t, n) => h("div.xp-card-place", h("span", t.where || "Here"),
    h("span.xp-card-n", `#${n + 1}`), go(t, "Go To")))) : null;
  peek.replaceChildren(pic, h("div.xp-card-main",
    h("b.xp-card-t", r.name), h("span.xp-card-s", r.what || ""),
    ts.length === 1 && ts[0].where && ts[0].where !== r.name ? h("span.xp-card-w", xsvg("maps"), ts[0].where) : null,
    places, ts.length === 1 ? go(ts[0]) : null,
    !ts.length ? h("span.xp-card-s", "Not placed in a map.") : null));
  peek.style.setProperty("--c", XP_COLOR[r.kind] || "#9aa8bb");
  peek.classList.add("on");
  const a = row.getBoundingClientRect(), c = peek.getBoundingClientRect();
  let x = a.right + 8, y = a.top + a.height / 2 - c.height / 2;
  if (x + c.width > innerWidth - 8) x = a.left - 8 - c.width;
  if (x < 8) { x = Math.max(8, Math.min(innerWidth - c.width - 8, a.left)); y = a.bottom + 6; }
  peek.style.left = `${Math.round(x)}px`;
  peek.style.top = `${Math.round(Math.max(8, Math.min(innerHeight - c.height - 8, y)))}px`;
}
function rowEl(r) {
  const has = !!r.kind;
  const row = h("div.xp-row" + (has ? ".has-card" : ""), { title: has ? null : r.sub ? `${r.name || r.label}, ${r.sub}` : (r.name || r.label) },
    h("span.xp-row-n", r.name || r.label), r.sub ? h("span.xp-row-s", r.sub) : null, r.count != null ? h("span.xp-row-c", "\u00d7" + r.count) : null);
  if (!has) return row;
  row.tabIndex = 0;
  row.setAttribute("role", "button");
  row.setAttribute("aria-label", `${r.name}${r.sub ? `, ${r.sub}` : ""}: its card`);
  row.addEventListener("pointerenter", () => { clearTimeout(leaveT); clearTimeout(cardT); cardT = setTimeout(() => showCard(row, r), cardFor ? 60 : 260); });
  row.addEventListener("pointerleave", () => { clearTimeout(cardT); leaveT = setTimeout(cardOff, 160); });
  row.addEventListener("click", () => { clearTimeout(cardT); showCard(row, r); });
  row.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); showCard(row, r); } if (e.key === "Escape" && cardFor) { e.stopPropagation(); cardOff(); } });
  return row;
}
// rows [{name|label, count?, sub?, kind?, type?, what?, targets?}]: the first `cap`, then "+N more" (N counts `total`, which may be more than the rows sent)
function rowList(rows, cap = 14, total = rows.length) {
  const box = h("div.xp-rows", rows.slice(0, cap).map(rowEl));
  const wrap = h("div.xp-list", box);
  if (total <= Math.min(cap, rows.length)) return wrap;
  const moreBtn = h("button.xp-row.more", { type: "button", "data-k": "more" }, `+${(total - Math.min(cap, rows.length)).toLocaleString()} more`);
  box.append(moreBtn);
  moreBtn.onclick = () => {
    cardOff();
    let page = 0, hits = rows;
    const find = h("input.z-input.xp-find", { type: "search", placeholder: `Search ${rows.length.toLocaleString()}`, "aria-label": "Search the list", spellcheck: "false" });
    const less = h("button.xp-less", { type: "button" }, "Show less");
    const pages = h("nav.xp-pages", { "aria-label": "Pages" });
    const cut = total > rows.length ? h("p.xp-note.xp-cut", `The first ${rows.length.toLocaleString()} of ${total.toLocaleString()}.`) : null;
    const paint = () => {
      const n = Math.max(1, Math.ceil(hits.length / PAGE));
      page = Math.min(page, n - 1);
      box.replaceChildren(...hits.slice(page * PAGE, page * PAGE + PAGE).map(rowEl));
      if (!hits.length) box.append(h("div.xp-none", "Nothing matches."));
      box.scrollTop = 0;
      const nums = [];
      for (let i = 0; i < n; i++) if (i === 0 || i === n - 1 || Math.abs(i - page) <= 1) nums.push(i); else if (nums[nums.length - 1] !== "…") nums.push("…");
      pages.replaceChildren(...(n > 1 ? [
        h("button.xp-pg.step", { type: "button", disabled: page === 0, "aria-label": "Page before", onclick: () => { page--; paint(); } }, "\u2039"),
        ...nums.map((i) => (i === "…" ? h("span.xp-pg-gap", "…") : h("button.xp-pg" + (i === page ? ".on" : ""), { type: "button", "aria-current": i === page ? "page" : null,
          onclick: () => { page = i; paint(); } }, String(i + 1)))),
        h("button.xp-pg.step", { type: "button", disabled: page === n - 1, "aria-label": "Next page", onclick: () => { page++; paint(); } }, "\u203a")] : []),
        h("span.xp-pg-n", `${hits.length.toLocaleString()} shown`));
    };
    find.addEventListener("input", () => {
      const q = find.value.trim().toLowerCase();
      hits = q ? rows.filter((r) => `${r.name || r.label} ${r.sub || ""}`.toLowerCase().includes(q)) : rows;
      page = 0; paint();
    });
    find.addEventListener("keydown", (e) => { if (e.key === "Escape" && find.value) { e.stopPropagation(); find.value = ""; find.dispatchEvent(new Event("input")); } });
    less.onclick = () => { cardOff(); wrap.replaceWith(rowList(rows, cap, total)); };
    wrap.classList.add("open");
    box.classList.add("xp-scroll");
    wrap.prepend(h("div.xp-findbar", find, less));
    wrap.append(pages);
    if (cut) wrap.append(cut);
    paint();
    find.focus({ preventScroll: true });
  };
  return wrap;
}

export function summary(i) {
  const f = i.files, t = i.sizeTable, c = i.changes;
  const top = Math.max(1, ...f.kinds.map((k) => k.bytes || 0));
  const kinds = h("div.xp-kinds", f.kinds.map((k) => {
    const r = h("div.xp-kind", h("span.xp-kind-n", k.label), h("span.xp-kind-c", plural(k.count, "file")), h("span.xp-kind-b", MB(k.bytes)));
    r.style.setProperty("--w", `${Math.max(2, Math.round((k.bytes || 0) / top * 100))}%`);
    return r;
  }));
  const grouped = {};
  for (const r of t.rows) (grouped[r.file] = grouped[r.file] || []).push(r);
  const tableLines = Object.entries(grouped).map(([file, rs]) => rs.length === 1 ? `${file}: ${rs[0].from.toLocaleString()} → ${rs[0].to.toLocaleString()} bytes`
    : `${file}: ${rs.length} entries raised`);
  const nPeople = c.characters || (i.people || []).length;
  return [
    h("div.xp-top",
      h("span.xp-cube", xsvg("cube")),
      h("div.xp-file", h("span.xp-k", "Your mod"), h("b", i.file), h("span", `for Ocarina of Time (Switch 2), game ${i.game}`)),
      h("div.xp-big", h("span", h("b", MB(f.zipBytes)), "about, zipped"), h("span", h("b", c.total.toLocaleString()), c.total === 1 ? "change" : "changes"))),
    card("changes", "Changes", null, chips(c.ops.map((o) => ({ label: o.label, count: o.count })), 10)),
    i.areas.length ? card("maps", "Maps", plural(i.areas.length, "map"), rowList(i.areas.map((a) => ({ name: a.name, count: a.changes, kind: "maps",
      what: plural(a.changes, "change"), targets: a.set ? [{ set: a.set, where: a.name }] : [] })), 8)) : null,
    i.pieces.length ? card("pieces", "Objects added", plural(i.pieces.reduce((s, p) => s + p.count, 0), "object"), rowList(i.pieces.map((p) => ({ name: p.name, count: p.count,
      kind: "pieces", type: p.type || null, what: `${plural(p.count, "placed", "placed")}`, targets: p.at || [] })))) : null,
    // (people and shaped ground are in the mod as much as pieces: a design decision, 2026-11-18)
    (i.people || []).length ? card("people", "People", plural(nPeople, "person", "people"),
      rowList(i.people.map((p) => ({ name: p.name, sub: p.area || "", kind: "people", type: p.type || null, what: p.area ? `Person in ${p.area}` : "Person",
        targets: p.set && p.id ? [{ set: p.set, person: p.id, where: p.area }] : [] })), 14, Math.max(nPeople, i.people.length))) : null,
    (i.ground || []).length ? card("ground", "Ground shaped", plural(i.ground.length, "place"), chips(i.ground.map((g) => ({ name: g })))) : null,
    card("build", "Build", "as Play builds it", twoWide(chips(buildRows(i.build))),
      h("p.xp-note", "Bake ground light and Remake enemy walk map are experimental, and Export follows them as they are set in Play options.")),
    card("files", "Files", `${plural(f.count, "file")}, ${MB(f.bytes)}`, kinds,
      h("p.xp-note", `${plural(f.own, "new file")} of its own; ${f.shared.toLocaleString()} replace${f.shared === 1 ? "s" : ""} the game's own. Another mod that changes the same game file can clash: My mods combines them in the editor.`),
      more("Game files it replaces", f.sharedNames)),
    card("table", "Size table", null,
      h("p.xp-note", `${plural(t.raised, "entry", "entries")} raised for files that grew` + (t.newRows ? `, ${plural(t.newRows, "new row")} for new models` : "") +
        (t.gameSized ? `; ${plural(t.gameSized, "new file")} the game sizes itself` : "") + ". The mod brings its own size table, plus a zz_SizeTable folder for HeyListen and older Hookshot."),
      more("Entries raised", tableLines)),
  ];
}

function exportWindow(name) {
  const body = h("div.xp", h("div.xp-wait", h("span.xp-spin"), h("span", "Reading your mod… If it changed since its last build, it is built again first, which can take a few minutes for a big level.")));
  const foot = h("p.xp-foot", "Untested: exported mods are checked from their files, but have not yet been tried on another PC, an emulator or a console. Let us know how it goes.");
  let info = null, busy = false;
  exporting = true;      // (one Export window at a time; closing it frees the button)
  const d = dialog({
    title: "Export",
    width: 620,
    cls: "xp-dialog",
    body: [body, foot],
    buttons: [
      { label: "Cancel", onclick: () => true },
      { label: "Export as…", primary: true, onclick: () => saveAs() },
    ],
    onClose: () => { exporting = false; closeExport = null; cardOff(); },
  });
  closeExport = () => d.close();
  const go = d.el.querySelector(".oe-primary");
  const set = (on) => { if (go) { go.disabled = !on; go.textContent = busy ? "Exporting…" : "Export as…"; } };
  set(false);
  const status = (text, warn) => { clear(body); body.append(h("div.xp-wait" + (warn ? ".warn" : ""), warn ? null : h("span.xp-spin"), h("span", text))); };

  const how = buildOptions();      // (once, as the window opens: what it shows and what it saves are the same build)
  api.post("/api/share/mod/info", { name, ...how }).then((r) => {
    info = r;
    clear(body);
    body.append(...summary(r).filter(Boolean));
    set(true);
    d.place();      // (centred again: it grew)
  }, (e) => {
    status(notYet(e) ? "This editor's server is out of date: restart the editor to export." : `Can't export: ${e.message}`, true);
    d.place();
  });

  async function saveAs() {
    if (!info || busy) return false;
    let handle = null;
    if (typeof window.showSaveFilePicker === "function") {
      try {      // (first, while the click still counts: the browser's own Save As, in the folder it last used)
        handle = await window.showSaveFilePicker({ suggestedName: info.file, startIn: "downloads", id: "zmaker-export",
          types: [{ description: "Mod for a game's mods folder", accept: { "application/zip": [".zip"] } }] });
      } catch (e) {
        if (e && e.name === "AbortError") return false;     // (Cancel in Save As: the Export window stays)
        handle = null;
      }
    }
    busy = true; set(false);
    let bytes;
    try { bytes = await api.postBin("/api/share/mod", { name, ...how }); }
    catch (e) {
      busy = false; set(true);
      toast(`Couldn't export your mod: ${e.message}`, "warn", { ms: 12000 });
      return false;
    }
    try {
      if (handle) {
        const w = await handle.createWritable();
        await w.write(new Blob([bytes], { type: "application/zip" }));
        await w.close();
      } else download(bytes, info.file);
    } catch (e) {
      busy = false; set(true);
      toast(`Couldn't save ${info.file}: ${e.message}`, "warn", { ms: 12000 });
      return false;
    }
    busy = false;
    toast(`Saved ${handle ? handle.name : info.file}${handle ? "" : " to your downloads"}. Unzip it into a game's mods folder to play it; "How to install" inside says the rest.`, "info", { ms: 14000 });
    return true;
  }
}

// the .zmaker inside an exported mod zip (<Mod>/<x>.zmaker or at the top), read in the page so a big mod's models never travel: → bytes or null
export async function innerZmaker(buf) {
  const d = new DataView(buf), n = buf.byteLength;
  let end = -1;
  for (let i = n - 22; i >= Math.max(0, n - 22 - 0xffff); i--) if (d.getUint32(i, true) === 0x06054b50) { end = i; break; }
  if (end < 0) return null;
  const count = d.getUint16(end + 10, true);
  let p = d.getUint32(end + 16, true);
  const dec = new TextDecoder();
  const hits = [];
  for (let k = 0; k < count && p + 46 <= n; k++) {
    if (d.getUint32(p, true) !== 0x02014b50) return null;
    const method = d.getUint16(p + 10, true), size = d.getUint32(p + 20, true), full = d.getUint32(p + 24, true);
    const nl = d.getUint16(p + 28, true), xl = d.getUint16(p + 30, true), cl = d.getUint16(p + 32, true), at = d.getUint32(p + 42, true);
    const name = dec.decode(new Uint8Array(buf, p + 46, nl)).replace(/\\/g, "/");
    if (/^(?:[^/]+\/)?[^/]+\.zmaker$/i.test(name) && full <= MAX_BYTES) hits.push({ method, size, at });
    p += 46 + nl + xl + cl;
  }
  if (hits.length !== 1) return null;
  const { method, size, at } = hits[0];
  if (at + 30 > n || d.getUint32(at, true) !== 0x04034b50) return null;
  const start = at + 30 + d.getUint16(at + 26, true) + d.getUint16(at + 28, true);
  const body = buf.slice(start, start + size);
  if (method === 0) return body;
  if (method !== 8 || typeof DecompressionStream !== "function") return null;
  try { return await new Response(new Blob([body]).stream().pipeThrough(new DecompressionStream("deflate-raw"))).arrayBuffer(); }
  catch { return null; }
}

let picker = null;
// read a picked exported mod (.zip) or .zmaker and open it as a new level: → the new project's name, or null (it said why)
export async function openSharedFile(f, openMod) {
  if (!f) return null;
  const zip = /\.zip$/i.test(f.name);
  if (!zip && !/\.zmaker$/i.test(f.name)) { toast("Pick a mod you exported (.zip) or a .zmaker file.", "warn"); return null; }
  let data;
  if (zip) {
    data = await innerZmaker(await f.arrayBuffer()).catch(() => null);
    if (!data) { toast(`${f.name} wasn't exported from this editor. To play it, unzip it into the game's mods folder.`, "warn", { ms: 10000 }); return null; }
  } else {
    if (f.size > MAX_BYTES) { toast("That file is too big: 12 MB is the most.", "warn"); return null; }
    data = await f.arrayBuffer();
  }
  let r;
  try { r = await api.post("/api/share/open", { data: base64(data) }); }
  catch (e) {
    if (notYet(e)) toast("This editor's server is out of date: restart the editor to import a mod.", "info", { ms: 8000 });
    else toast(`Couldn't open ${f.name}: ${e.message}`, "warn", { ms: 10000 });
    return null;
  }
  if (!r || !r.name) { toast(`Couldn't open ${f.name}: no mod was found in it.`, "warn"); return null; }
  const fixes = Array.isArray(r.problems) && r.problems.length ? `, ${r.problems.length} thing${r.problems.length === 1 ? "" : "s"} to check` : "";
  toast(`Opened ${f.name} as "${r.name}"${fixes}.`, "info", { ms: 8000 });
  if (openMod) openMod(r.name);
  return r.name;
}
// openMod(name): the level menu's own open (the editing tools ask about unsaved changes first)
export function openShared(openMod) {
  if (!picker) {
    picker = el("input");
    picker.type = "file"; picker.accept = ".zip,.zmaker"; picker.hidden = true;
    document.body.append(picker);
  }
  picker.value = "";
  picker.onchange = () => openSharedFile(picker.files && picker.files[0], openMod);
  picker.click();
}

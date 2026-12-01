// LIVE SAVE EDIT (oot/savegame.py; the top bar's orange button beside Play): one save slot of the game in pictures and plain words, changed by clicking.
//   Items / Equipment / Quest Status: the game's pause pages, its own slots (UI/Pouch/PouchTable) and icons. A faded slot is an item Link does not
//   have: click it to add it. Click an item to take it away; items with a number or a choice (ammo, the Hookshot's upgrade, masks, bottles) open
//   a small chooser instead.
//   Link: hearts, magic, rupees, age, where the save starts (map, arrival point, spot, facing; one click for the map being edited), what he holds, the
//   dungeons' keys and maps.
// The saves are down the side, each with the game's own picture of it and what the game's file screen shows (sideList).
//   Flags: every recovered flag, grouped (story steps, scenes seen, people talked to, places, rooms by place...), with toggles and plain words.
// Nothing is written until Save: then the editor keeps a backup of the slot first, and refuses while the game runs (it would write over it).
//   openSaveEditor()
import { el, S } from "./state.js";
import { api } from "./api.js";
import { makeWindow } from "./win.js";
import { toast } from "./shell.js";

let win = null, slots = [], key = null, model = null, tab = "items", pending = new Map(), busy = false, icons = null;
let storyGroup = "", storyFind = "", storyOnlyOn = false, flagsUnlocked = false;
// (Only what the save file holds: the game's own format, the same on any recomp or emulator. Changing the RUNNING game (its memory, the recomp's
// commands, Teleport) moved out of the editor into the separate testing trainer, trainer\ (a design decision, 2026-11-18).)

export async function openSaveEditor() {
  if (!win) {
    win = makeWindow({ id: "saveedit", title: "Save Manager", sub: "Items, hearts, rupees, flags", width: 1060, height: 720,
      cls: "sv-win", resize: { min: () => [560, 420] }, onClose: () => { if (popped) unpop(); } });
    // POP OUT (a design decision, 2026-11-17): the window moves
    // into a window of its own, beside or over the game; "On top" keeps it over every other window (the browser's own always-on-top window, Document
    // Picture-in-Picture), off: a plain window. Closing that window puts Save Manager back in the editor.
    const tb = el("button", "tbtn2 sv-ontop");
    tb.type = "button";
    tb.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 2h4l-.6 4.2 2.6 2.3H4l2.6-2.3zM8 8.5V14"/></svg><span>On top</span>';
    tb.onclick = () => popOut(!onTop());
    const pb = el("button", "tbtn2 sv-popbtn");
    pb.type = "button";
    pb.onclick = () => (popped ? unpop() : popOut(onTop()));
    win.actions.prepend(tb, pb);
    paintPop();
  }
  if (popped) { try { popped.win.focus(); } catch (e) { /* (gone) */ } return; }
  win.open();
  if (!icons) {
    // (the game's icons, UI/Tex/Icon, and the quest page's own pictures from its layout pack: medallions, stones, songs, hearts; /api/saveicons)
    Promise.all([api.get("/api/icons").catch(() => ({})), api.get("/api/saveicons").catch(() => ({}))]).then(([a, q]) => {
      icons = new Set(a.names || []);
      for (const g of Object.values(q || {})) for (const u of Object.values(g || {})) { const m = /name=([^&]+)/.exec(String(u)); if (m) icons.add(decodeURIComponent(m[1])); }
      if (model) render();
    });
  }
  await loadSlots();
}

async function loadSlots() {
  body().textContent = "";
  body().append(el("div", "sv-note", "Reading the saves…"));
  try {
    const r = await api.get("/api/saves");
    slots = r.slots || [];
    sideSig = "";
    if (!slots.length) { body().textContent = ""; body().append(el("div", "sv-note", "No saves in " + (r.folder || "the save folder") + ".")); return; }
    if (!key || !slots.some((s) => s.key === key)) key = slots[0].key;
    await loadSlot(key);
  } catch (e) { body().textContent = ""; body().append(el("div", "sv-note", "Couldn't read the saves: " + e.message)); }
}

async function loadSlot(k) {
  if (pending.size && k !== key && !win.el.ownerDocument.defaultView.confirm("Throw away your unsaved changes to this save?")) return;
  key = k; pending.clear();
  try {
    model = await api.get("/api/save?key=" + encodeURIComponent(k)); render();
  } catch (e) { say("Couldn't read that save: " + e.message, "error"); }
}

const body = () => win.body;
const cur = (name) => (pending.has(name) ? pending.get(name) : model.values[name]);
function set(name, value) {
  if (!(name in model.values)) return;        // (a flag this save does not have: never invented)
  const was = model.values[name];
  if (JSON.stringify(was) === JSON.stringify(value)) pending.delete(name); else pending.set(name, value);
}
const stockOf = (a) => cur(`PouchData.${a}.StockNum`);
function has(a) { const s = stockOf(a); if (s !== undefined && s !== null) return s > 0; return !!cur("IsGet." + a); }
function give(a, n = 1) { set("IsGet." + a, n > 0 ? true : cur("IsGet." + a)); if (`PouchData.${a}.StockNum` in model.values) set(`PouchData.${a}.StockNum`, n); else set("IsGet." + a, n > 0); }
function takeAway(a) { if (`PouchData.${a}.StockNum` in model.values) set(`PouchData.${a}.StockNum`, 0); set("IsGet." + a, false); }

// ------------------------------------------------------------------------------------------------ the window
function render() {
  if (!win || !model) return;
  const b = body();
  const keep = b.querySelector(".sv-page") ? b.querySelector(".sv-page").scrollTop : 0;
  b.textContent = "";
  b.classList.add("sv");
  const main = el("div", "sv-mainc");
  b.append(sideList(), main);
  main.append(tabsBar());
  // (a design decision, 2026-11-19): it saves; the open game sees it once the save is loaded again
  if (model.gameRunning) main.append(el("div", "sv-banner note", "Game open: after saving, load this save again from the game's title screen to see the changes."));
  const page = el("div", "sv-page");
  ({ items: itemsPage, equipment: equipmentPage, quest: questPage, link: linkPage, story: storyPage })[tab](page);
  main.append(page);
  page.scrollTop = keep;
  foot();
}

// THE SAVES, DOWN THE SIDE (a design decision, 2026-11-18): each slot a card with the game's own picture of it (GET /api/save/picture) and what its file screen shows (the slot's
// caption: where and when, hearts, magic, rupees, Gold Skulltulas, the stones and medallions, the songs; oot/savegame.py _caption). The list is built
// again only when the slots or the running game change: picking a slot only moves the lit card, so no picture is asked for or decoded again on a redraw.
let side = null, sideSig = "";
const QUEST_ICONS = ["Item_Stone_Forest", "Item_Stone_Fire", "Item_Stone_Water", "Item_Medal_Forest", "Item_Medal_Fire", "Item_Medal_Water",
  "Item_Medal_Spirit", "Item_Medal_Shadow", "Item_Medal_Light"];
function sideList() {
  const sig = JSON.stringify(slots.map((s) => [s.key, s.savedAt, s.pictureAt]));
  if (side && sig === sideSig) {
    for (const c of side.querySelectorAll(".sv-save")) c.classList.toggle("on", c.dataset.key === key);
    return side;
  }
  sideSig = sig;
  const list = el("div", "sv-saves");
  for (const s of slots) list.append(saveCard(s));
  const head = el("div", "sv-side-h");
  head.append(el("b", "", "Saves"), el("span", "", String(slots.length)));
  const keep = side ? side.scrollTop : 0;
  side = el("aside", "sv-side");
  side.append(head, list);
  requestAnimationFrame(() => { if (side) side.scrollTop = keep; });
  return side;
}
function saveCard(s) {
  const c = s.caption || {};
  const b = el("button", "sv-save" + (s.key === key ? " on" : ""));
  b.type = "button";
  b.dataset.key = s.key;
  b.title = c.set || s.area || s.key;
  const shot = el("div", "sv-shot");
  if (s.pictureAt) {
    const img = el("img");
    img.alt = ""; img.loading = "lazy"; img.decoding = "async"; img.draggable = false;
    img.src = `/api/save/picture?key=${encodeURIComponent(s.key)}&v=${Math.round(s.pictureAt)}`;      // (a new save, a new address: the old one stays cached)
    img.onerror = () => img.remove();
    shot.append(img);
  }
  shot.append(el("span", "sv-chip", "Slot " + (parseInt(s.slot.slice(5), 10) + 1)));
  const tags = el("span", "sv-tags");
  if (s.newest) tags.append(el("span", "sv-chip new", "Newest"));
  if (c.autosave) tags.append(el("span", "sv-chip", "Autosave"));
  if (c.cleared) tags.append(el("span", "sv-chip done", "Cleared"));
  if (tags.childElementCount) shot.append(tags);
  const info = el("div", "sv-save-b");
  const t = el("div", "sv-save-t");
  t.append(el("span", "", placeWords(c.location, s.area)), el("span", "sv-age", s.child ? "Child" : "Adult"));
  info.append(t, el("div", "sv-save-w", c.date ? dateWords(c.date) : ago(s.savedAt)));
  const life = c.life ?? s.hearts * 4, most = c.maxLife ?? s.maxHearts * 4;
  const stats = el("div", "sv-save-s");
  stats.append(el("span", "sv-h", `♥ ${fmt(life / 4)}/${fmt(most / 4)}`));
  if (c.maxMagic) {
    const m = el("span", "sv-mp");
    m.title = `Magic ${c.magic}/${c.maxMagic}`;
    const f = el("i");
    f.style.width = Math.round(100 * Math.max(0, Math.min(1, (c.magic || 0) / c.maxMagic))) + "%";
    m.append(f);
    stats.append(m);
  }
  stats.append(el("span", "sv-r", `◆ ${c.rupees ?? s.rupees ?? "?"}`));
  if (c.tokens != null) { const k = el("span", "sv-tk", `✦ ${c.tokens}`); k.title = "Gold Skulltula tokens"; stats.append(k); }
  info.append(stats);
  if (c.items) {
    const has = new Set(c.items);
    const q = el("div", "sv-save-q");
    for (const a of QUEST_ICONS) { const x = icon(a, 32); x.classList.add("sv-q"); if (!has.has(a)) x.classList.add("no"); q.append(x); }
    const songs = c.items.filter((x) => x.startsWith("Item_Melody_")).length;
    const n = el("span", "sv-songs-n", `♪ ${songs}`);
    n.title = `${songs} song${songs === 1 ? "" : "s"}`;
    q.append(n);
    info.append(q);
  }
  b.append(shot, info);
  b.onclick = () => { if (s.key !== key) loadSlot(s.key); };
  return b;
}
const areaWords = (a) => String(a || "").replace(/_(Child|Adult)$/, "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
// a map as the Area menu names it: an area's title, a place of its own by its own title, the age after it when the area has one per age
function mapWords(setName) {
  for (const a of S.areas || []) {
    const x = a.sets.find((y) => y.name === setName);
    if (!x) continue;
    const t = (x.kind === "Set" && x.title) || a.title || areaWords(a.name);
    return x.kind === "Child" || x.kind === "Adult" ? `${t} (${x.kind.toLowerCase()})` : t;
  }
  return areaWords(setName) + (/_Child$/.test(setName) ? " (child)" : /_Adult$/.test(setName) ? " (adult)" : "");
}
// the place a save's file screen names (its area), as the editor titles it
function placeWords(area, setName) {
  const a = area && (S.areas || []).find((x) => x.name === area);
  return (a && a.title) || (area ? areaWords(area) : mapWords(setName).replace(/ \((child|adult)\)$/, "")) || "?";
}
function dateWords([y, m, d, hh, mm]) {
  try { return new Date(y, m - 1, d, hh, mm).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }); }
  catch (e) { return `${d}/${m}/${y}`; }
}
const fmt = (n) => (Math.round(n * 4) / 4).toString();
function ago(t) { const s = Date.now() / 1000 - t; if (s < 90) return "just now"; if (s < 3600) return Math.round(s / 60) + " min ago"; if (s < 86400 * 2) return Math.round(s / 3600) + " h ago"; return new Date(t * 1000).toLocaleDateString(); }

function tabsBar() {
  const t = el("div", "sv-tabs");
  for (const [id, label] of [["items", "Items"], ["equipment", "Equipment"], ["quest", "Quest Status"], ["link", "Link"], ["story", "Flags"]]) {
    const x = el("button", "sv-tab" + (tab === id ? " on" : ""), label);
    x.dataset.t = id;
    x.onclick = () => { tab = id; closePop(); render(); };
    t.append(x);
  }
  return t;
}

function foot() {
  const f = win.foot;
  f.textContent = "";
  const n = pending.size;
  f.append(el("span", "sv-pend" + (n ? " on" : ""), n ? `${n} change${n === 1 ? "" : "s"} not saved yet` : "No changes"));
  f.append(el("span", "z-grow"));
  const bk = el("button", "z-btn", "Backups…");
  bk.title = "Restore a backup";
  bk.onclick = (e) => backupsMenu(e.currentTarget);
  const undo = el("button", "z-btn", "Undo all");
  undo.disabled = !n;
  undo.onclick = () => { pending.clear(); render(); };
  const save = el("button", "z-btn primary", "Save to slot");
  save.disabled = !n || busy;
  save.title = "Keeps a backup first";
  save.onclick = doSave;
  f.append(bk, undo, save);
}

async function doSave() {
  if (busy || !pending.size) return;
  busy = true; foot();
  try {
    const changes = [...pending].map(([name, value]) => (name[0] === "#" ? { hash: name.slice(1), value } : { name, value }));   // ("#": a bottle, known by its hash only)
    const r = await api.post("/api/save", { key, changes });
    model = r.model; pending.clear();
    const n = r.written.length, words = `Saved ${n} change${n === 1 ? "" : "s"}` + (r.backup ? `, backup ${r.backup}.` : ".");
    say(r.gameRunning ? `${words} Load the save again in the game to see ${n === 1 ? "it" : "them"}.` : words, "info");
    api.get("/api/saves").then((x) => { slots = x.slots || slots; render(); }).catch(() => {});
  } catch (e) { say(e.message, "error"); }
  busy = false; render();
}

function backupsMenu(anchor) {
  const list = model.backups || [];
  pop(anchor, (box) => {
    box.append(el("div", "sv-pop-h", "Slot backups"));
    if (!list.length) box.append(el("div", "sv-pop-note", "None yet."));
    for (const b of list.slice(0, 12)) {
      const r = el("button", "sv-pop-i", `${b.stamp.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d).*/, "$3/$2/$1 $4:$5")}  ·  put this back`);
      r.onclick = async () => {
        if (!confirm("Replace this save with the backup?")) return;
        try { await api.post("/api/save/restore", { key, stamp: b.stamp }); say("Backup put back.", "info"); pending.clear(); closePop(); await loadSlot(key); } catch (e) { say(e.message, "error"); }
      };
      box.append(r);
    }
  });
}

// ------------------------------------------------------------------------------------------------ icons and slots
const MEDAL = { Item_Medal_Light: "#f4e27a", Item_Medal_Forest: "#5fd36a", Item_Medal_Fire: "#ff6a4d", Item_Medal_Water: "#58a8ff", Item_Medal_Shadow: "#b06cff", Item_Medal_Spirit: "#ffa040" };
const STONE = { Item_Stone_Forest: "#3fdc7a", Item_Stone_Fire: "#ff4d5e", Item_Stone_Water: "#4db8ff" };
const SONG = { Item_Melody_ForestMinuet: "#5fd36a", Item_Melody_FireBolero: "#ff6a4d", Item_Melody_WaterSerenade: "#58a8ff", Item_Melody_SpiritRequiem: "#ffa040",
  Item_Melody_ShadowNocturne: "#b06cff", Item_Melody_LightPrelude: "#f4e27a", Item_Melody_ScarecrowSong: "#c9b48a" };

// the game's own pictures, medallions, stones and songs too (a design decision: the game's own icons, even for medallions); a drawn shape only while a picture is missing.
// A song's picture is a white note (the game colours it by its button): its colour is put behind it here
function icon(actor, size = 64) {
  const box = el("span", "sv-ic");
  const real = !!icons && icons.has(actor);
  if (!real && MEDAL[actor]) { box.classList.add("medal"); box.style.setProperty("--c", MEDAL[actor]); return box; }
  if (!real && STONE[actor]) { box.classList.add("stone"); box.style.setProperty("--c", STONE[actor]); return box; }
  if (!real && /^Item_Melody_/.test(actor)) { box.classList.add("note"); box.style.setProperty("--c", SONG[actor] || "#e8f0ff"); box.textContent = "♪"; return box; }
  if (!real && actor === "Obj_Heart_Piece") { box.classList.add("glyph"); box.textContent = "♥"; return box; }
  if (/^Item_Melody_/.test(actor)) { box.classList.add("song"); box.style.setProperty("--c", SONG[actor] || "#e8f0ff"); }
  const stem = actor;
  if (stem && (!icons || icons.has(stem))) {
    const img = el("img");
    img.loading = "lazy"; img.alt = ""; img.draggable = false;
    img.src = `/api/icon?name=${encodeURIComponent(stem)}&size=${size}`;
    img.onerror = () => { img.remove(); box.classList.add("glyph"); box.textContent = (actor.replace(/^[A-Za-z]+_/, "")[0] || "?"); };
    box.append(img);
  } else { box.classList.add("glyph"); box.textContent = (actor.replace(/^[A-Za-z]+_/, "")[0] || "?"); }
  return box;
}

const slotOf = (page, id) => (model.inventory[page] || []).find((s) => s.slot === id);
const child = () => !!cur("Sequence_IsChildhood");
const wordsOf = (s, a) => ((s.choices || []).find((c) => c.actor === a) || {}).words || a;

// what a slot shows now (pending changes included)
function now(s) {
  if (s.kind === "ammo") { const own = s.choices[0] ? s.choices[0].actor : s.ammo; return { actor: has(own) ? own : null, count: stockOf(s.ammo) ?? 0 }; }
  const owned = s.choices.filter((c) => has(c.actor)).map((c) => c.actor);
  return { actor: owned[0] || null, owned };
}

function slotEl(s, opts = {}) {
  if (!s) return el("span", "sv-cell empty-cell");
  const n = now(s);
  const shown = n.actor || (s.choices.length ? s.choices[s.choices.length - 1].actor : s.ammo);
  const c = el("button", "sv-cell" + (n.actor ? " have" : " missing") + (opts.big ? " big" : ""));
  c.append(icon(shown, opts.big ? 96 : 64));
  if (n.actor) {
    const use = (s.choices.find((x) => x.actor === n.actor) || {}).usable || "";
    if (use && !use.includes(child() ? "C" : "A")) c.classList.add("other-age");
  }
  if (s.kind === "ammo" && n.actor) {
    const badge = el("span", "sv-count" + (n.count >= s.max ? " full" : ""), String(n.count));
    c.append(badge);
  }
  if (s.kind === "levels" && n.owned && n.owned.length > 1) c.append(el("span", "sv-lvl", "★".repeat(Math.min(3, n.owned.length - 0))));
  const name = n.actor ? wordsOf(s, n.actor) : wordsOf(s, shown);
  c.title = n.actor ? `${name}${s.kind === "ammo" ? ` (${n.count})` : ""}` : `Add ${name}`;
  c.setAttribute("aria-label", c.title);
  c.onclick = (e) => clickSlot(s, e.currentTarget);
  return c;
}
const simple = (s) => s.kind === "single";

function clickSlot(s, anchor) {
  const n = now(s);
  if (!n.actor) {
    if (s.kind === "single") give(s.choices[0].actor, 1);
    else if (s.kind === "ammo") { give(s.choices[0].actor, 1); if (s.ammo !== s.choices[0].actor) give(s.ammo, s.max); else set(`PouchData.${s.ammo}.StockNum`, s.max); }
    else if (s.kind === "levels") levelTo(s, s.choices.length - 1);
    else if (s.kind === "one") { const real = choicesOf(s); if (real.length === 1) give(real[0].actor, 1); else { chooser(s, anchor); return; } }
    render();
    flash(s.slot);
    return;
  }
  if (s.kind === "single") { takeAway(n.actor); render(); return; }
  chooser(s, anchor);
}
const choicesOf = (s) => s.choices.filter((c) => !/^Pouch_Range_/.test(c.actor));

function levelTo(s, i) {         // (i: index in the slot's list, best first; owning one means the lesser ones too)
  s.choices.forEach((c, k) => { if (k >= i) give(c.actor, 1); else takeAway(c.actor); });
}

function chooser(s, anchor) {
  pop(anchor, (box) => {
    const n = now(s);
    box.append(el("div", "sv-pop-h", n.actor ? wordsOf(s, n.actor) : "Pick one"));
    if (s.kind === "ammo") {
      const row = el("div", "sv-amt");
      const r = el("input"); r.type = "range"; r.min = "0"; r.max = String(Math.max(s.max, n.count)); r.value = String(n.count);
      const v = el("input"); v.type = "number"; v.min = "0"; v.max = "999"; v.value = String(n.count);
      const apply = (x) => { x = Math.max(0, Math.min(999, Math.round(+x || 0))); r.value = v.value = String(x); set(`PouchData.${s.ammo}.StockNum`, x); render(); };
      r.oninput = () => apply(r.value); v.onchange = () => apply(v.value);
      row.append(r, v);
      box.append(row, el("div", "sv-pop-note", `Bag holds ${s.max}.`));
      const full = el("button", "sv-pop-i", `Fill up (${s.max})`); full.onclick = () => apply(s.max);
      box.append(full);
    } else if (s.kind === "levels" || s.kind === "one") {
      const list = s.kind === "levels" ? s.choices : choicesOf(s);
      list.forEach((c, i) => {
        const on = s.kind === "levels" ? c.actor === n.actor : has(c.actor);
        const it = el("button", "sv-pop-i pick" + (on ? " on" : ""));
        it.append(icon(c.actor, 32), el("span", "", c.words + (c.usable && c.usable.length === 1 ? (c.usable === "A" ? " (adult)" : " (child)") : "")));
        it.onclick = () => {
          if (s.kind === "levels") levelTo(s, s.choices.indexOf(c));
          else { for (const o of list) if (o !== c && has(o.actor)) set(`PouchData.${o.actor}.StockNum` in model.values ? `PouchData.${o.actor}.StockNum` : "IsGet." + o.actor, `PouchData.${o.actor}.StockNum` in model.values ? 0 : false); give(c.actor, 1); }
          closePop(); render();
        };
        box.append(it);
      });
      if (s.kind === "levels") box.append(el("div", "sv-pop-note", "Lesser ones come with it."));
    }
    if (n.actor) {
      const rm = el("button", "sv-pop-i danger", "Take it away");
      rm.onclick = () => { if (s.kind === "ammo") { takeAway(s.choices[0].actor); if (s.ammo !== s.choices[0].actor) set(`PouchData.${s.ammo}.StockNum`, 0); } else for (const c of s.choices) takeAway(c.actor); closePop(); render(); };
      box.append(rm);
    }
  });
}

function flash(id) { requestAnimationFrame(() => { const x = body().querySelector(`[data-slot="${id}"]`); if (x) { x.classList.add("pop"); setTimeout(() => x.classList.remove("pop"), 400); } }); }

// ------------------------------------------------------------------------------------------------ the pause pages
function panel(title, page) {
  const p = el("div", "sv-pause");
  p.append(el("div", "sv-plate", title));
  page.append(p);
  return p;
}
function grid(cols, cells, cls = "") {
  const g = el("div", "sv-grid " + cls);
  g.style.setProperty("--cols", String(cols));
  for (const c of cells) {
    if (!c) { g.append(el("span", "sv-cell empty-cell")); continue; }
    const x = c.el || slotEl(c.slot, c);
    if (c.slot) x.dataset.slot = c.slot.slot;
    g.append(x);
  }
  return g;
}
const I = (id, o = {}) => ({ slot: slotOf("items", id), ...o });
const E = (id) => ({ slot: slotOf("equipment", id) });
const C = (id) => ({ slot: slotOf("collect", id) });

function itemsPage(page) {
  const p = panel("Select Item", page);
  p.append(grid(6, [I("Pa_ItemIcon_00"), I("Pa_ItemIcon_03"), I("Pa_ItemIcon_04"), I("Pa_ItemIcon_08"), I("Pa_ItemIcon_09"), I("Pa_ItemIcon_14"),
    I("Pa_ItemIcon_01"), I("Pa_Ocarina"), I("Pa_ItemIcon_05"), I("Pa_ItemIcon_07"), I("Pa_ItemIcon_10"), I("Pa_ItemIcon_15"),
    I("Pa_ItemIcon_02"), I("Pa_ItemIcon_12"), I("Pa_ItemIcon_06"), I("Pa_ItemIcon_22"), I("Pa_ItemIcon_11"), I("Pa_ItemIcon_16"),
    { el: bottleEl(0) }, { el: bottleEl(1) }, { el: bottleEl(2) }, { el: bottleEl(3) }, { el: bottleEl(4) }, I("Pa_ItemIcon_23")]));
  const extra = el("div", "sv-extra");
  extra.append(el("span", "sv-lab", "amiibo"), grid(1, [I("Pa_ItemIcon_24")], "small"));
  p.append(extra);
  page.append(el("div", "sv-hint", "Faded items are missing. Click one to change it."));
}

function bottleEl(i) {
  const b = (model.bottles || [])[i];
  if (!b) return el("span", "sv-cell empty-cell");
  const nameOf = `#${b.hash}`;
  const v = pending.has(nameOf) ? pending.get(nameOf) : b.value;
  const opt = b.options.find((o) => o.value === v) || b.options[0];
  const c = el("button", "sv-cell have bottle");
  c.append(icon(opt.icon));
  c.title = `${opt.words}`;
  c.onclick = (e) => pop(e.currentTarget, (box) => {
    box.append(el("div", "sv-pop-h", "In the bottle"));
    for (const o of b.options) {
      const it = el("button", "sv-pop-i pick" + (o.value === v ? " on" : ""));
      it.append(icon(o.icon, 32), el("span", "", o.words));
      it.onclick = () => { if (o.value === b.value) pending.delete(nameOf); else pending.set(nameOf, o.value); closePop(); render(); };
      box.append(it);
    }
  });
  return c;
}

function equipmentPage(page) {
  const p = panel("Equipment", page);
  const wrap = el("div", "sv-equip");
  const up = el("div", "sv-upcol");
  up.append(grid(1, [C("Pa_Bag_03"), C("Pa_Bag_05"), C("Pa_Bag_04"), C(child() ? "Pa_Gauntlet_00" : "Pa_Gauntlet_01"), C("Pa_Scales_00")], "col"));
  const main = el("div", "sv-main");
  const rows = [["Swords", [E("Pa_Epuipment_02"), E("Pa_Epuipment_01"), E("Pa_Epuipment_00")]], ["Shields", [E("Pa_Epuipment_05"), E("Pa_Epuipment_04"), E("Pa_Epuipment_03")]],
    ["Tunics", [E("Pa_Epuipment_08"), E("Pa_Epuipment_07"), E("Pa_Epuipment_06")]], ["Boots", [E("Pa_FootEquip_01"), E("Pa_FootEquip_00")]]];      // (no Kokiri Boots: the game has none to give or take)
  for (const [label, cells] of rows) { const r = el("div", "sv-row"); r.append(el("span", "sv-lab", label), grid(3, cells)); main.append(r); }
  wrap.append(up, main);
  p.append(wrap);
  const head = el("div", "sv-row head");
  head.append(el("span", "sv-lab", "Head"), grid(4, [E("Pa_HeadEquip_02"), E("Pa_HeadEquip_01"), E("Pa_HeadEquip_00"), E("Pa_HeadEquip_03")]));
  p.append(head);
  const bags = el("div", "sv-row head");
  bags.append(el("span", "sv-lab", "Bags"), grid(4, [C("Pa_Bag_00"), C("Pa_Bag_01"), C("Pa_Bag_02"), C(child() ? "Pa_Gauntlet_01" : "Pa_Gauntlet_00")]));
  p.append(bags);
  page.append(el("div", "sv-hint", "Upgrades include the lesser ones."));
}

function questPage(page) {
  const p = panel("Quest Status", page);
  const top = el("div", "sv-quest");
  const med = el("div", "sv-medals");
  for (const id of ["N_Info_03", "N_Info_04", "N_Info_05", "N_Info_06", "N_Info_08", "N_Info_07"]) {
    const s = slotOf("medals", id);
    if (!s) continue;
    const c = slotEl(s);
    c.dataset.slot = id;
    c.classList.add("m-" + id);
    med.append(c);
  }
  const right = el("div", "sv-qright");
  const st = el("div", "sv-stones");
  for (const id of ["N_Info_00", "N_Info_01", "N_Info_02"]) { const s = slotOf("stones", id); if (s) st.append(slotEl(s)); }
  right.append(el("div", "sv-lab", "Spiritual Stones"), st);
  const hp = el("div", "sv-hp");
  const pieces = cur("PouchData.Obj_Heart_Piece.StockNum") ?? 0;
  const pie = el("button", "sv-pie p" + Math.max(0, Math.min(3, pieces)));
  const q4 = Math.max(0, Math.min(3, pieces | 0));
  if (icons && icons.has("HeartPiece_" + q4)) {      // (the game's own heart, with 0 to 3 quarters)
    const img = el("img", "sv-pie-img"); img.alt = ""; img.draggable = false; img.src = `/api/icon?name=HeartPiece_${q4}&size=96`;
    pie.classList.add("pic"); pie.append(img);
  }
  pie.title = `Add a Piece of Heart`;
  pie.onclick = () => { set("PouchData.Obj_Heart_Piece.StockNum", ((pieces | 0) + 1) % 4); render(); };
  hp.append(pie, el("span", "", `${pieces}/4 Pieces of Heart`));
  const tok = slotOf("collect", "Pa_SkullSign_00");
  const tk = el("div", "sv-tokens");
  if (tok) tk.append(slotEl(tok), el("span", "", "Gold Skulltulas"));
  right.append(hp, tk);
  top.append(med, right);
  p.append(top);
  const songs = el("div", "sv-songs");
  const list = model.inventory.songs || [];
  const r1 = el("div", "sv-songrow"), r2 = el("div", "sv-songrow");
  list.forEach((s, i) => { const c = slotEl(s); c.classList.add("song"); c.append(el("span", "sv-songname", s.choices[0].words)); (i < 6 ? r1 : r2).append(c); });
  songs.append(el("div", "sv-lab", "Songs"), r1, r2);
  p.append(songs);
  const more = el("div", "sv-row head");
  more.append(el("span", "sv-lab", "Gifts"), grid(4, [C("Pa_Membership_00"), C("Pa_Fairy_00"), C("Pa_Fairy_01"), C("Pa_Fairy_02")]));
  p.append(more);
}

// ------------------------------------------------------------------------------------------------ Link
function card(page, title, explain) {
  const c = el("div", "sv-card");
  c.dataset.t = title;
  c.append(el("div", "sv-ch", title));
  if (explain) c.append(el("div", "sv-cx", explain));
  page.append(c);
  return c;
}
function num(name, o = {}) {
  const v = el("input", "sv-num");
  v.type = "number"; if (o.min != null) v.min = String(o.min); if (o.max != null) v.max = String(o.max); if (o.step) v.step = String(o.step);
  const val = cur(name);
  v.value = o.show ? o.show(val) : String(val ?? "");
  v.disabled = !(name in model.values);
  v.onchange = () => { let x = Number(v.value); if (!Number.isFinite(x)) return; if (o.min != null) x = Math.max(o.min, x); if (o.max != null) x = Math.min(o.max, x); set(name, o.store ? o.store(x) : (o.float ? x : Math.round(x))); render(); };
  return v;
}

function linkPage(page) {
  const L = (k) => model.link[k] ? model.link[k].name : null;
  const grid2 = el("div", "sv-cards");
  page.append(grid2);
  // hearts: click a heart to make it the last one
  const hc = card(grid2, "Hearts", "Click a heart to set.");
  const max = (cur(L("maxLife")) || 0) / 4, life = (cur(L("life")) || 0) / 4;
  const hearts = el("div", "sv-hearts");
  for (let i = 1; i <= 20; i++) {
    const h = el("button", "sv-heart" + (i <= max ? (i <= Math.ceil(life) ? " full" : " empty") : " none"), "♥");
    h.title = `${i} heart${i === 1 ? "" : "s"}`;
    h.onclick = () => { set(L("maxLife"), i * 4); if ((cur(L("life")) || 0) > i * 4 || (cur(L("life")) || 0) === max * 4) set(L("life"), i * 4); render(); };
    hearts.append(h);
  }
  hc.append(hearts);
  const lr = el("div", "sv-line");
  lr.append(el("span", "", "Health now"), num(L("life"), { min: 0, max: 80, show: (v) => String((v || 0) / 4), store: (x) => Math.round(x * 4), step: 0.25 }), el("span", "sv-dim", "hearts"));
  hc.append(lr);
  // rupees
  const rc = card(grid2, "Rupees", null);
  const rl = el("div", "sv-line big");
  const wallet = has("Item_Wallet_Large") ? 999 : has("Item_Wallet_Medium") ? 500 : has("Item_Wallet_Small") ? 200 : 99;
  rl.append(icon(wallet >= 500 ? "Obj_Rupee_Red" : wallet >= 200 ? "Obj_Rupee_Blue" : "Obj_Rupee_Green", 48), num(L("rupees"), { min: 0, max: 9999 }));
  const rr = el("input"); rr.type = "range"; rr.min = "0"; rr.max = String(wallet); rr.value = String(Math.min(wallet, cur(L("rupees")) || 0));
  rr.oninput = () => { set(L("rupees"), +rr.value); const n = rc.querySelector(".sv-num"); if (n) n.value = rr.value; foot(); };
  rr.onchange = () => render();
  rc.append(rl, rr, el("div", "sv-cx", `Wallet holds about ${wallet}.`));
  // magic
  const mc = card(grid2, "Magic", "0 means no magic yet.");
  const ml = el("div", "sv-line");
  ml.append(el("span", "", "Now"), num(L("magic"), { min: 0, max: 9999 }), el("span", "", "Most"), num(L("maxMagic"), { min: 0, max: 9999 }));
  mc.append(ml);
  // age
  const ac = card(grid2, "Age", "Set it to match the map Link is on.");
  const seg = el("div", "sv-seg");
  for (const [v, label] of [[true, "Child"], [false, "Adult"]]) {
    const b = el("button", "sv-segb" + (!!cur("Sequence_IsChildhood") === v ? " on" : ""), label);
    b.onclick = () => { set("Sequence_IsChildhood", v); render(); };
    seg.append(b);
  }
  ac.append(seg);
  // where the save starts (a design decision, 2026-11-18)
  startCard(page, L);
  // holding
  const hcard = card(page, "What Link holds", "");
  const swords = ["", "Weapon_Sword_Kokiri", "Weapon_Sword_Master", "Weapon_Sword_Biggoron", "Weapon_Sword_Giant", "Weapon_Sword_BrokenGiant"];
  const shields = ["", "Weapon_Shield_Deku", "Weapon_Shield_Hylian", "Weapon_Shield_Mirror"];
  const hl = el("div", "sv-line wrap");
  for (const [k, label, list] of [["sword", "Sword", swords], ["shield", "Shield", shields], ["otherSword", "Other age's sword", swords], ["otherShield", "Other age's shield", shields]]) {
    const n = L(k); if (!n) continue;
    const s = el("select", "sv-sel");
    const v = cur(n) || "";
    if (!list.includes(v)) s.append(new Option(v, v));
    for (const a of list) s.append(new Option(a ? wordsAny(a) : "Nothing", a));
    s.value = v;
    s.onchange = () => { set(n, s.value); render(); };
    hl.append(el("span", "", label), s);
  }
  hcard.append(hl);
  // dungeons
  const dc = card(page, "Dungeons", "Maps, compasses and keys.");
  const t = el("div", "sv-dungeons");
  for (const d of model.dungeons || []) {
    const r = el("div", "sv-drow");
    r.append(el("span", "sv-dn", d.words));
    for (const [f, ic, label] of [["IsGetMap", "Item_Dungeon_Map", "Map"], ["IsGetCompass", "Item_Dungeon_Compass", "Compass"], ["IsGetBossKey", "Item_Dungeon_BossKey", "Boss key"]]) {
      const n = `DungeonInfo.${d.id}.${f}`;
      if ((d.none || []).includes(f)) {      // (this place has none in the game: crossed out, not a button)
        const x = el("span", "sv-dcell none");
        x.title = `${d.words} has no ${label.toLowerCase()}`;
        x.append(icon(ic, 32));
        r.append(x);
        continue;
      }
      if (!(n in model.values)) { r.append(el("span", "sv-dcell")); continue; }
      const b = el("button", "sv-dcell" + (cur(n) ? " on" : ""));
      b.append(icon(ic, 32)); b.title = `${label}, ${cur(n) ? "has it" : "doesn't have it"}`;
      b.onclick = () => { set(n, !cur(n)); render(); };
      r.append(b);
    }
    const kn = `DungeonInfo.${d.id}.SmallKeyNum`;
    if (kn in model.values) { const k = el("span", "sv-keys"); k.append(icon("Item_Dungeon_SmallKey", 24), num(kn, { min: 0, max: 30 })); r.append(k); }
    t.append(r);
  }
  dc.append(t);
}
function startCard(page, L) {
  if (!L("area") || !L("pos")) return;
  const wc = card(page, "Starts in", "Where Link is when this save loads.");
  const areas = model.areas || [];
  const area = cur(L("area")) || "", pos = cur(L("pos")) || [0, 0, 0];
  const first = (a) => (a && a.points.length ? a.points.find((p) => p.name === "EntrancePos") || a.points.find((p) => p.name) || a.points[0] : null);
  const goTo = (name, pt) => {
    set(L("area"), name);      // (Link's age stays as set: a design decision, 2026-11-18)
    if (pt) { set(L("pos"), pt.pos.map(Number)); if (pt.facing != null && L("facing")) set(L("facing"), pt.facing); }
    render();
  };
  const r1 = el("div", "sv-line sv-start");
  const sel = el("select", "sv-sel sv-start-map");
  const opts = areas.map((a) => [mapWords(a.name), a.name]).sort((x, y) => x[0].localeCompare(y[0]));
  if (!areas.some((a) => a.name === area)) sel.append(new Option(area ? mapWords(area) : "?", area));
  for (const [w, n] of opts) sel.append(new Option(w, n));
  sel.value = area;
  sel.onchange = () => goTo(sel.value, first(areas.find((a) => a.name === sel.value)));
  r1.append(el("span", "sv-pl", "Map"), sel);
  const editing = S.set || "";
  if (editing && editing === area) r1.append(el("span", "sv-start-tag", "The map you're editing"));
  else if (editing) {
    const b = el("button", "z-btn sm sv-start-here", "Use the map you're editing");
    b.title = mapWords(editing);
    b.onclick = () => goTo(editing, first(areas.find((a) => a.name === editing)));
    r1.append(b);
  }
  wc.append(r1);
  const here = areas.find((a) => a.name === area);
  if (here && here.points.length) {
    const r2 = el("div", "sv-line sv-start");
    const ps = el("select", "sv-sel");
    ps.append(new Option("Somewhere else", ""));
    here.points.forEach((pt, i) => ps.append(new Option(pointWords(pt.name, area), String(i))));
    const at = here.points.findIndex((p) => p.pos.every((v, j) => Math.abs(v - pos[j]) < 0.05));
    ps.value = at >= 0 ? String(at) : "";
    ps.onchange = () => { const pt = here.points[+ps.value]; if (pt) goTo(area, pt); };
    r2.append(el("span", "sv-pl", "Arrives at"), ps);
    wc.append(r2);
  } else wc.append(el("div", "sv-cx", "This map has no arrival points: set where Link stands below."));
  const r3 = el("div", "sv-line sv-start");
  r3.append(el("span", "sv-pl", "Spot"));
  ["X", "Y", "Z"].forEach((ax, i) => {
    const v = el("input", "sv-num sv-xyz");
    v.type = "number"; v.step = "0.1"; v.value = String(Math.round(pos[i] * 100) / 100); v.setAttribute("aria-label", ax);
    v.onchange = () => { const p2 = [...(cur(L("pos")) || pos)]; p2[i] = Number(v.value) || 0; set(L("pos"), p2); render(); };
    r3.append(el("span", "sv-ax", ax), v);
  });
  const fac = L("facing") ? cur(L("facing")) : null;
  if (fac !== null && fac !== undefined) {
    const f = el("input", "sv-num sv-deg");
    f.type = "number"; f.step = "15"; f.value = String(Math.round(fac * 180 / Math.PI)); f.setAttribute("aria-label", "Facing");
    f.onchange = () => { set(L("facing"), (Number(f.value) || 0) * Math.PI / 180); render(); };
    r3.append(el("span", "sv-ax", "Facing"), f, el("span", "sv-dim", "°"));
  }
  wc.append(r3, el("div", "sv-cx", "Arrival points are safe places to start. Link's age is set in the Age card. Save, then load this save in the game."));
}
// an arrival point's name in words: "HyruleField_FrontOfKakarikoVillage" in Hyrule Field is "Front of Kakariko Village"
function pointWords(name, setName) {
  if (!name) return "Default";
  const base = String(setName).replace(/_(Child|Adult)$/, "");
  const w = String(name).replace(new RegExp("^" + base + "_"), "").replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/\bOf\b/g, "of").replace(/\bTo\b/g, "to").replace(/\s*(Start\s*)?Pos$/, "").trim();
  return w || name;
}
function wordsAny(a) {
  for (const page of Object.values(model.inventory)) for (const s of page) for (const c of s.choices || []) if (c.actor === a) return c.words;
  return a.replace(/^[A-Za-z]+_/, "").replace(/_/g, " ");
}

// ------------------------------------------------------------------------------------------------ Story
// FLAGS (a design decision, 2026-11-17): one plain list of every named flag in the save, a search, a group to narrow it, and a lock: nothing can be
// changed until "Edit flags" is switched on.
function storyPage(page) {
  page.classList.add("flags");
  const bar = el("div", "sv-fbar");
  const find = el("input", "sv-find");
  find.type = "search"; find.placeholder = "Search flags"; find.value = storyFind;
  find.oninput = () => { storyFind = find.value; drawList(); };
  const grp = el("select", "sv-sel sv-fgroup");
  grp.append(new Option("All groups", ""));
  for (const g of model.groups) grp.append(new Option(`${g.title} (${g.flags.length})`, g.id));
  grp.value = storyGroup || "";
  grp.onchange = () => { storyGroup = grp.value; drawList(); };
  const only = el("label", "sv-only");
  const cb = el("input"); cb.type = "checkbox"; cb.checked = storyOnlyOn;
  cb.onchange = () => { storyOnlyOn = cb.checked; drawList(); };
  only.append(cb, el("span", "", "Only on"));
  const lock = el("label", "sv-lock mm-switch");
  const lk = el("input"); lk.type = "checkbox"; lk.checked = flagsUnlocked;
  lk.onchange = () => { flagsUnlocked = lk.checked; page.classList.toggle("locked", !flagsUnlocked); };
  lock.append(lk, el("span", ""));
  bar.append(find, grp, only, el("span", "z-grow"), el("span", "sv-lockw", "Edit flags"), lock);
  const all = model.groups.flatMap((g) => g.flags.map((f) => ({ ...f, group: g.title, gid: g.id })));
  const main = el("div", "sv-flist");
  page.classList.toggle("locked", !flagsUnlocked);
  page.append(bar, el("div", "sv-cx sv-fsum", `${all.length} flags · ${model.unnamed} without a name are hidden · changing these can break a save`), main);
  function drawList() {
    main.textContent = "";
    const q = storyFind.trim().toLowerCase();
    const shown = all.filter((f) => (!storyGroup || f.gid === storyGroup) && (!q || f.name.toLowerCase().includes(q) || f.words.toLowerCase().includes(q)) && (!storyOnlyOn || isOn(f)));
    const LIMIT = 300;
    for (const f of shown.slice(0, LIMIT)) main.append(flagRow(f, true));
    if (shown.length > LIMIT) { const more = el("button", "z-btn sv-more", `Show all ${shown.length}`); more.onclick = () => { more.remove(); for (const f of shown.slice(LIMIT)) main.append(flagRow(f, true)); }; main.append(more); }
    if (!shown.length) main.append(el("div", "sv-note", "No flags match."));
  }
  drawList();
}
const valOf = (f) => (pending.has(f.name) ? pending.get(f.name) : f.value);
const isOn = (f) => { const v = valOf(f); return f.type === "Bool" ? !!v : f.type === "Enum" ? v !== (f.options || [])[0] : !!v; };

function flagRow(f, withGroup) {
  const r = el("div", "sv-flag" + (pending.has(f.name) ? " changed" : ""));
  const txt = el("div", "sv-ft grow");
  txt.append(el("span", "sv-fw", f.words), el("span", "sv-fn", f.name + (withGroup && f.group ? "  ·  " + f.group : "")));
  if (f.explain) txt.append(el("span", "sv-fx", f.explain));
  if (f.lasts) txt.append(el("span", "sv-flast", f.lasts));
  r.append(txt);
  const v = valOf(f);
  const ensure = (name) => { if (!(name in model.values)) model.values[name] = f.value; };
  if (f.type === "Bool") {
    const sw = el("label", "mm-switch");
    const cb = el("input"); cb.type = "checkbox"; cb.checked = !!v;
    cb.onchange = () => { ensure(f.name); set(f.name, cb.checked); r.classList.toggle("changed", pending.has(f.name)); foot(); };
    sw.append(cb, el("span", ""));
    r.append(sw);
  } else if (f.type === "Enum") {
    const s = el("select", "sv-sel");
    (f.options || []).forEach((o, i) => s.append(new Option((f.optionWords || [])[i] || o, o)));
    if (!(f.options || []).includes(v)) s.append(new Option(String(v), String(v)));
    s.value = String(v);
    s.onchange = () => { ensure(f.name); set(f.name, s.value); r.classList.toggle("changed", pending.has(f.name)); foot(); };
    r.append(s);
  } else {
    const n = el("input", "sv-num"); n.type = "number"; n.value = String(v ?? 0); if (f.type === "Float") n.step = "any";
    n.onchange = () => { ensure(f.name); set(f.name, f.type === "Float" ? Number(n.value) : Math.round(Number(n.value) || 0)); r.classList.toggle("changed", pending.has(f.name)); foot(); };
    r.append(n);
  }
  return r;
}

// ------------------------------------------------------------------------------------------------ a small pop-over
let popEl = null;
let popDoc = null;
function closePop() { if (popEl) { popEl.remove(); popEl = null; if (popDoc) popDoc.removeEventListener("pointerdown", outside, true); popDoc = null; } }
function outside(e) { if (popEl && !popEl.contains(e.target)) closePop(); }
function pop(anchor, build) {
  closePop();
  popEl = el("div", "sv-popover");
  build(popEl);
  const doc = win.el.ownerDocument, view = doc.defaultView;
  doc.body.append(popEl);
  const r = anchor.getBoundingClientRect(), w = popEl.offsetWidth, h = popEl.offsetHeight;
  let x = r.left + r.width / 2 - w / 2, y = r.bottom + 6;
  if (y + h > view.innerHeight - 8) y = Math.max(8, r.top - h - 6);
  x = Math.max(8, Math.min(view.innerWidth - w - 8, x));
  popEl.style.left = x + "px"; popEl.style.top = y + "px";
  popDoc = doc;
  setTimeout(() => { if (popDoc === doc) doc.addEventListener("pointerdown", outside, true); }, 0);
}
const escPop = (e) => { if (e.key === "Escape" && popEl) { e.stopPropagation(); closePop(); } };
document.addEventListener("keydown", escPop, true);

// ------------------------------------------------------------------------------------------------ pop out
let popped = null;      // {win, pip, home, next}: the window Save Manager is in now, and where it goes back to
const ON_TOP = "maker.saveedit.ontop";
const canTop = () => typeof window.documentPictureInPicture !== "undefined";
function onTop() { try { return canTop() && localStorage.getItem(ON_TOP) !== "0"; } catch (e) { return canTop(); } }
function paintPop() {
  const pb = win && win.actions.querySelector(".sv-popbtn"), tb = win && win.actions.querySelector(".sv-ontop");
  if (!pb || !tb) return;
  pb.innerHTML = popped
    ? '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 10 2.5 13.5M2.5 9.5v4h4M9 2.5h4.5V7M13.5 2.5 9 7"/></svg><span>Put back</span>'
    : '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M9 2.5h4.5V7M13.5 2.5 8 8M12 10v3.5H2.5V4H6"/></svg><span>Pop out</span>';
  pb.title = popped ? "Back into the editor" : "Its own window, to keep beside or over the game";
  tb.hidden = !popped;
  tb.classList.toggle("on", !!(popped && popped.pip));
  tb.disabled = !canTop();
  tb.title = !canTop() ? "This browser can't keep a window on top (Chrome or Edge can)" : popped && popped.pip ? "On top of every window: click for a plain window" : "Keep it over every window, the game too";
}
// into a window of its own (onTop: the browser's always-on-top window); a click on Pop out or On top is the press the browser asks for
async function popOut(top) {
  if (!win) return;
  try { localStorage.setItem(ON_TOP, top ? "1" : "0"); } catch (e) { /* (private window) */ }
  const r = win.el.getBoundingClientRect();
  const width = Math.max(560, Math.round(r.width || 880)), height = Math.max(420, Math.round(r.height || 700));
  let w = null, pip = false;
  try {
    if (top && canTop()) { w = await window.documentPictureInPicture.requestWindow({ width, height }); pip = true; }
    else w = window.open("", "sv-live-save-edit", `popup,width=${width},height=${height}`);
  } catch (e) { w = null; }
  if (!w) { say("The browser would not open a window (allow pop-ups for the editor).", "warn", { ms: 6000 }); return; }
  const was = popped;
  if (!was) popped = { home: win.el.parentNode, next: win.el.nextSibling };
  popped = { ...popped, win: w, pip };
  const d = w.document;
  if (!pip) { d.open(); d.write("<!doctype html><html><head><meta charset=utf-8></head><body></body></html>"); d.close(); }
  d.title = "Save Manager";
  const base = d.createElement("base"); base.href = location.href; d.head.append(base);      // (the icons' and pictures' addresses)
  for (const n of document.querySelectorAll('link[rel="stylesheet"], style')) {
    if (n.tagName === "LINK") { const l = d.createElement("link"); l.rel = "stylesheet"; l.href = n.href; d.head.append(l); }
    else d.head.append(n.cloneNode(true));
  }
  for (const a of document.documentElement.attributes) if (a.name !== "lang") d.documentElement.setAttribute(a.name, a.value);
  d.body.className = "sv-popbody";
  closePop();
  d.body.append(win.el);
  win.el.classList.add("sv-popped");
  win.el.hidden = false;
  d.addEventListener("keydown", escPop, true);
  w.addEventListener("pagehide", () => { if (popped && popped.win === w) unpop(true); });
  if (was && was.win !== w) { was.win.__superseded = true; try { was.win.close(); } catch (e) { /* (gone) */ } }
  paintPop();
  if (model) render();
}
// back into the editor (closed: its window was closed, so Save Manager closes too)
function unpop(closed = false) {
  const p = popped;
  if (!p) return;
  popped = null;
  closePop();
  win.el.classList.remove("sv-popped");
  if (p.home && p.home.isConnected) p.home.insertBefore(win.el, p.next && p.next.parentNode === p.home ? p.next : null);
  if (!closed) { try { p.win.close(); } catch (e) { /* (gone) */ } }
  paintPop();
  if (closed) win.close(); else if (model) render();
}
// a message: a toast in the editor; popped out, a note at the window's foot (the editor's toasts are in the editor's window)
function say(text, level = "info", opts = {}) {
  if (!popped) return toast(text, level, opts);
  const n = el("div", "sv-say " + level, text);
  win.el.append(n);
  const t = setTimeout(() => n.remove(), opts.ms || 4000);
  n.onclick = () => { clearTimeout(t); n.remove(); };
}

// My mods (tasks/MODS_THAT_STACK.md 5): every mod in the game's mods folder as a card, in the order the game loads them. A switch turns one
// on or off (its folder gets or loses the "_" the game skips), dragging a card (or its arrows) changes the order, and the files two mods both
// ship are mixed into one copy (mods\zz_Merged, oot/mergemods.py): what could not be mixed is said in plain words with who wins.
// Play's slot is always last (what is being play-tested wins). Nothing changes while the game runs.
//   openMyMods()
import { el } from "./state.js";
import { api } from "./api.js";
import { makeWindow } from "./win.js";
import { toast } from "./shell.js";

let win = null, data = null, busy = false;

export function openMyMods() {
  if (!win) {
    win = makeWindow({ id: "mymods", title: "My mods", sub: "In load order", width: 560, height: 640,
      cls: "mm-win", resize: { min: () => [380, 320] } });
  }
  win.open();
  load();
}

async function load() {
  render(null, "Reading the mods folder…");
  try { data = await api.get("/api/mymods"); render(data); } catch (e) { render(null, "Couldn't read the mods folder: " + e.message); }
}

async function act(path, body, doing) {
  if (busy) return;
  busy = true;
  render(data, doing);
  try {
    const r = await api.post(path, body);
    data = r;
    if (r.sizeTableOk === false) toast("The game's size table couldn't be updated: don't play yet.", "error");
    render(data);
  } catch (e) {
    toast(e.code === "game-running" ? "Close the game first." : e.message, "error");
    render(data);
  } finally { busy = false; }
}

const locked = () => !data || data.gameRunning || !data.installAllowed || busy;

function render(d, doing) {
  if (!win) return;
  const b = win.body;
  b.textContent = "";
  b.classList.add("mm");
  if (!d) { b.append(el("div", "mm-note", doing || "")); return; }
  const on = d.mods.filter((m) => m.on), off = d.mods.filter((m) => !m.on);
  // (the state of things first: what stops a change, what needs doing)
  if (d.gameRunning) b.append(banner("warn", "Close the game to change mods."));
  else if (!d.installAllowed) b.append(banner("note", "Mod changes are off in settings."));
  if (!d.upToDate && !d.gameRunning) {
    const go = el("button", "z-btn primary", "Mix again");
    go.onclick = () => act("/api/mymods/merge", {}, "Mixing shared files…");
    go.disabled = locked();
    b.append(banner("warn", "Mods changed: mix again before playing.", go));
  }
  if (doing) b.append(el("div", "mm-doing", doing));
  const sum = el("div", "mm-sum");
  const n = (k, w) => `${k} ${w}${k === 1 ? "" : "s"}`;
  sum.append(el("span", "", `${on.length} on`), el("span", "", `${off.length} off`),
    el("span", d.merged.length ? "ok" : "", d.merged.length ? `${n(d.merged.length, "shared file")} mixed` : "nothing shared"),
    el("span", d.clashes.length ? "bad" : "", d.clashes.length ? n(d.clashes.length, "clash") : "no clashes"));
  b.append(sum);
  if (!d.mods.length) b.append(el("div", "mm-note", "No mods yet."));
  if (on.length) {
    b.append(head("On", "The top one loads first; lower ones win a clash."));
    const list = el("div", "mm-list");
    on.forEach((m, i) => list.append(card(m, i, on)));
    b.append(list);
  }
  if (off.length) {
    b.append(head("Off", "The game skips these."));
    const list = el("div", "mm-list");
    off.forEach((m) => list.append(card(m, -1, on)));
    b.append(list);
  }
  if (d.merged.length) {
    const det = el("details", "mm-merged");
    det.append(el("summary", "", `What was mixed (${d.merged.length})`));
    for (const m of d.merged) {
      const row = el("div", "mm-mrow" + (m.clashes ? " bad" : ""));
      row.append(el("span", "grow", cap(m.words)), el("span", "mm-who", m.mods.join(" + ")));
      row.title = m.file;
      det.append(row);
    }
    b.append(det);
  }
  b.append(el("div", "mm-foot", "" +
    "Mixed files go in mods\\zz_Merged."));
}

function head(title, hint) {
  const h = el("div", "mm-head");
  h.append(el("b", "", title), el("span", "", hint));
  return h;
}

const cap = (s) => s ? s[0].toUpperCase() + s.slice(1) : s;

function banner(kind, text, button) {
  const x = el("div", "mm-banner " + kind);
  x.append(el("span", "grow", text));
  if (button) x.append(button);
  return x;
}

function card(m, i, on) {
  const c = el("div", "mm-card" + (m.on ? "" : " off") + (m.play ? " play" : "") + (m.clashes.length ? " clash" : ""));
  c.dataset.folder = m.folder;
  const top = el("div", "mm-top");
  const grip = el("span", "mm-grip", m.on && !m.play ? "⠿" : "");
  const pic = el("span", "mm-pic", m.play ? "▶" : (m.name[0] || "?").toUpperCase());
  pic.style.setProperty("--h", String(hue(m.id)));
  const name = el("div", "mm-name grow");
  name.append(el("b", "", m.name));
  const tags = el("span", "mm-tags");
  if (m.play) tags.append(el("span", "mm-tag play", "Play's test mod · always last"));
  else if (m.madeHere) tags.append(el("span", "mm-tag", m.buildNo ? `Made here · build ${m.buildNo}` : "Made here"));
  else tags.append(el("span", "mm-tag ext", "From elsewhere"));
  if (m.on) tags.append(el("span", "mm-tag n", `#${m.place}`));
  name.append(tags);
  const moves = el("span", "mm-moves");
  if (m.on && !m.play) {
    const up = el("button", "mm-mv", "▲"), dn = el("button", "mm-mv", "▼");
    up.title = "Load earlier"; dn.title = "Load later";
    const movable = on.filter((x) => !x.play);
    const k = movable.indexOf(m);
    up.disabled = locked() || k <= 0; dn.disabled = locked() || k < 0 || k >= movable.length - 1;
    up.onclick = () => reorder(movable, k, k - 1); dn.onclick = () => reorder(movable, k, k + 1);
    moves.append(up, dn);
  }
  const sw = el("label", "mm-switch");
  const cb = el("input");
  cb.type = "checkbox"; cb.checked = m.on; cb.disabled = locked();
  cb.onchange = () => act("/api/mymods/switch", { folder: m.folder, on: cb.checked }, cb.checked ? `Turning ${m.name} on…` : `Turning ${m.name} off…`);
  sw.title = m.on ? "Turn off" : "Turn on";
  sw.append(cb, el("span", ""));
  top.append(grip, pic, name, moves, sw);
  c.append(top);
  const adds = (m.adds || []).join(" · ");
  if (m.description) c.append(el("div", "mm-desc", m.description));
  c.append(el("div", "mm-adds", adds || `${m.files} file${m.files === 1 ? "" : "s"}`));
  if (m.on && m.shared && !m.clashes.length) c.append(el("div", "mm-line ok", `Shares ${m.shared} file${m.shared === 1 ? "" : "s"}, mixed with no clash.`));
  for (const x of m.missing || []) c.append(el("div", "mm-line bad", `Needs ${x}, which is off or missing.`));
  if (m.clashes.length) {
    const shown = m.clashes.slice(0, 3);
    for (const t of shown) c.append(el("div", "mm-line bad", t));
    if (m.clashes.length > 3) {
      const more = el("button", "mm-more", `and ${m.clashes.length - 3} more`);
      more.onclick = () => { more.remove(); for (const t of m.clashes.slice(3)) c.append(el("div", "mm-line bad", t)); };
      c.append(more);
    }
  }
  if (m.on && !m.play && !locked()) dragging(c, on);
  return c;
}

function hue(s) { let h = 0; for (const ch of String(s)) h = (h * 31 + ch.charCodeAt(0)) % 360; return h; }

function reorder(movable, from, to) {
  const names = movable.map((x) => x.id);
  const [x] = names.splice(from, 1);
  names.splice(to, 0, x);
  act("/api/mymods/order", { order: names }, "Changing the order…");
}

// (drag a card by anywhere on it but its controls; dropped on another card, it takes that card's place)
function dragging(c, on) {
  c.draggable = true;
  c.addEventListener("dragstart", (e) => { c.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", c.dataset.folder); });
  c.addEventListener("dragend", () => c.classList.remove("dragging"));
  c.addEventListener("dragover", (e) => { e.preventDefault(); c.classList.add("over"); });
  c.addEventListener("dragleave", () => c.classList.remove("over"));
  c.addEventListener("drop", (e) => {
    e.preventDefault();
    c.classList.remove("over");
    const movable = on.filter((x) => !x.play);
    const from = movable.findIndex((x) => x.folder === e.dataTransfer.getData("text/plain"));
    const to = movable.findIndex((x) => x.folder === c.dataset.folder);
    if (from >= 0 && to >= 0 && from !== to) reorder(movable, from, to);
  });
}

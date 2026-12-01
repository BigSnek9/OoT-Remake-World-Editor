// THE KEYBINDS WINDOW (a design decision, 2026-11-17): every key of the editor, by group, each one
// changeable. A click on a key chip waits for the next key pressed (Esc: never mind) and gives it to that command; "+" adds one more key; the × on a
// chip takes it off; ↺ puts the command's own keys back; Reset all puts every key back. A key does one thing: given to one command, it leaves the
// command that had it, and the note at the top says so. The keys live in ../keymap.js (kept in this browser); the hint bar, the tooltips and the
// menus read them from there, so they change at once. What can't be changed (the mouse, Ctrl held for No Snap, Esc) is shown greyed.
// Opened by the bar's "?" (camtools.js) and by Options > Keybinds.
import { el } from "../state.js";
import { makeWindow } from "../win.js";
import * as keymap from "../keymap.js";

let win = null, choosing = null, noteTimer = 0, sure = false, find = "", open = false;   // choosing: {id, slot, chip, kind}; find: the search box's words;
// open: the padlock open, the mouse and the held keys can be changed too (this visit of the window)
const MAX_KEYS = 3;
// the padlock, shut and open (the app's 16 px line icons)
const PAD_SHUT = '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3.5" y="7" width="9" height="7" rx="1.6" fill="currentColor"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';
const PAD_OPEN = '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3.5" y="7" width="9" height="7" rx="1.6" fill="currentColor"/><path d="M5.5 7V5a2.5 2.5 0 0 1 4.9-.7" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>';

function windowOf() {
  if (win) return win;
  win = makeWindow({
    // (no line under the title: a design decision, 2026-11-17)
    id: "keybinds", title: "Keybinds", width: 600, height: 700, cls: "kb-win",
    place: (r, a) => [a.right - r.width - 16, a.top + 16],
    resize: { min: () => [440, 320] },
    onClose: () => { stop(); paintHelpBtn(); },
    escape: () => { if (choosing) { stop(); paint(); return true; } return false; },
  });
  keymap.onChange(() => { if (win && win.isOpen) paint(); });
  return win;
}
const paintHelpBtn = () => { const b = document.querySelector("#helptools .tbtn"); if (b && win) { b.classList.toggle("oe-on", win.isOpen); b.setAttribute("aria-expanded", String(win.isOpen)); } };

export function openKeybinds(on = true) {
  const w = windowOf();
  if (on) { paint(); w.open(); } else w.close();
  paintHelpBtn();
  return w;
}
export const keybindsWindow = () => windowOf();
// (tests) open or shut the padlock
export function setPadlock(on) { open = !!on; if (win && win.isOpen) paint(); }

// ---- choosing a key ---------------------------------------------------------------------------------------------------
// (drawn again first, so a key chosen elsewhere a moment ago shows as it is; then the chip in that place waits). A mouse command waits for its kind of
// gesture made anywhere in this window: a click, a double-click, a turn of the wheel, a drag; a hold waits for Ctrl, Alt or Shift on its own
const ASK = { click: "Click…", dbl: "Double-click…", wheel: "Scroll…", drag: "Drag…", hold: "Ctrl, Alt or Shift…" };
function start(id, slot) {
  stop();
  paint();
  const keys = win.body.querySelector(`.kb-row[data-cmd="${id}"] .kb-keys`), chip = keys && keys.children[slot];
  if (!chip) return;
  const kind = (keymap.command(id) || {}).mouse || null;
  choosing = { id, slot, chip, kind, down: null };
  keymap.setChoosing(true);
  chip.classList.add("kb-choosing");
  chip.textContent = kind ? ASK[kind] : "Press a key…";
  addEventListener("keydown", onKey, true);
  addEventListener("keyup", onUp, true);
  addEventListener("pointerdown", onAway, true);
  if (kind && kind !== "hold") {
    addEventListener("pointermove", onMove, true);
    addEventListener("pointerup", onPointerUp, true);
    addEventListener("dblclick", onDbl, true);
    addEventListener("wheel", onWheel, { capture: true, passive: false });
    addEventListener("contextmenu", noMenu, true);
  }
}
function stop() {
  if (!choosing) return;
  choosing = null;
  keymap.setChoosing(false);
  removeEventListener("keydown", onKey, true);
  removeEventListener("keyup", onUp, true);
  removeEventListener("pointerdown", onAway, true);
  removeEventListener("pointermove", onMove, true);
  removeEventListener("pointerup", onPointerUp, true);
  removeEventListener("dblclick", onDbl, true);
  removeEventListener("wheel", onWheel, { capture: true });
  // (the right button's menu comes just after its release: let that one go by, then the page's own again)
  setTimeout(() => removeEventListener("contextmenu", noMenu, true), 400);
}
const MOD = new Set(["Control", "Shift", "Alt", "Meta", "AltGraph", "OS"]);
const MODNAME = { Control: "Ctrl", Meta: "Ctrl", Alt: "Alt", AltGraph: "Alt", Shift: "Shift" };
function onKey(e) {
  if (!choosing) return;
  e.preventDefault(); e.stopImmediatePropagation();
  const c = choosing;
  if (e.key === "Escape" && !e.ctrlKey && !e.altKey && !e.shiftKey) { stop(); paint(); return; }
  if (c.kind === "hold") {      // (a hold: one modifier on its own)
    if (MODNAME[e.key]) give(MODNAME[e.key]); else say("Press Ctrl, Alt or Shift on its own.", "warn");
    return;
  }
  if (MOD.has(e.key)) {   // (a modifier on its own: shown, and the key or the mouse with it is waited for)
    const held = keymap.modsOf(e).join("+");
    c.chip.textContent = held ? held + "+" + (c.kind ? ASK[c.kind] : "…") : c.kind ? ASK[c.kind] : "Press a key…";
    return;
  }
  if (c.kind) { say(`${keymap.command(c.id).label} takes the mouse: ${ASK[c.kind].replace("…", "")}, with Ctrl, Alt or Shift if you like.`, "warn"); return; }
  let combo = keymap.comboOf(e);
  const cmd = keymap.command(c.id);
  if (cmd && cmd.plain && combo !== keymap.plainOf(combo)) { combo = keymap.plainOf(combo); say(`${cmd.label} takes a key on its own (${keymap.wordsOf("hFaster") || "Shift"} flies faster): ${keymap.words(combo)}.`); }
  const why = keymap.reservedWhy(combo);
  if (why) { say(why, "warn"); c.chip.textContent = "Press a key…"; return; }
  give(combo, cmd && cmd.plain && combo !== keymap.comboOf(e));
}
// the combo chosen: given to the command (the one that had it loses it, and the note says so)
function give(combo, quiet = false) {
  const c = choosing;
  if (!c) return;
  const cmd = keymap.command(c.id);
  stop();
  const was = keymap.bind(c.id, combo, c.slot);
  if (was) {
    const left = keymap.keysOf(was).length;
    say(`${keymap.words(combo)} was ${keymap.command(was).label}${left ? "" : ": it has nothing now"}.`, left ? "info" : "warn");
  } else if (!quiet) say(`${cmd ? cmd.label : c.id}: ${keymap.words(combo)}.`);
  paint();
}
function onUp(e) { if (choosing) { e.preventDefault(); e.stopImmediatePropagation(); } }   // (Alt let go: the browser's menu does not take the focus)
const inWin = (e) => !!(win && win.el.contains(e.target));
function onAway(e) {
  if (!choosing) return;
  // (a mouse command: a press in this window is the gesture being made, not a way out)
  if (choosing.kind && choosing.kind !== "hold" && inWin(e)) {
    e.preventDefault(); e.stopImmediatePropagation();
    choosing.down = { b: e.button, x: e.clientX, y: e.clientY, dragged: false };
    return;
  }
  if (choosing.chip.contains(e.target)) return;
  const other = e.target.closest && e.target.closest(".kb-key, .kb-x");   // (another chip: its own click draws the list again)
  stop();
  if (!other) paint();
}
const DRAG_PX = 6;
function onMove(e) {
  const c = choosing, d = c && c.down;
  if (!d || d.dragged || Math.hypot(e.clientX - d.x, e.clientY - d.y) < DRAG_PX) return;
  d.dragged = true;
  if (c.kind !== "drag") return;
  if (d.b === 0) { say("The left drag moves objects: drag with the right or the middle button.", "warn"); c.down = null; return; }
  give(keymap.gestureOf({ ...modsEvent(e), button: d.b }, "drag"));
}
function onPointerUp(e) {
  const c = choosing, d = c && c.down;
  if (!d || e.button !== d.b) return;
  e.preventDefault(); e.stopImmediatePropagation();
  c.down = null;
  if (d.dragged) return;
  if (c.kind === "click") give(keymap.gestureOf(e, "click"));
  else if (c.kind !== "dbl") say(`${keymap.command(c.id).label} takes ${ASK[c.kind].replace("…", "").toLowerCase()}.`, "warn");
}
function onDbl(e) {
  if (!choosing || choosing.kind !== "dbl" || !inWin(e)) return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (e.button !== 0) return;
  give(keymap.gestureOf(e, "dbl"));
}
function onWheel(e) {
  if (!choosing || !inWin(e)) return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (choosing.kind === "wheel") give(keymap.gestureOf(e, "wheel"));
}
function noMenu(e) { if (inWin(e) || choosing) e.preventDefault(); }
const modsEvent = (e) => ({ ctrlKey: e.ctrlKey, metaKey: e.metaKey, altKey: e.altKey, shiftKey: e.shiftKey });

function say(text, level = "info") {
  if (!win) return;
  const n = win.body.querySelector(".kb-note");
  if (!n) return;
  n.textContent = text;
  n.className = "kb-note " + level;
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => { n.textContent = ""; n.className = "kb-note"; }, 6000);
}

// ---- the list ---------------------------------------------------------------------------------------------------------
function chip(text, cls = "") { const b = el("button", "kb-key z-kbd " + cls, text); b.type = "button"; return b; }
function row(c) {
  if (c.mouse && !open) return lockedRow(c);
  const r = el("div", "kb-row" + (c.mouse ? " kb-mouse" : ""));
  r.dataset.cmd = c.id;
  const keys = el("span", "kb-keys");
  const list = keymap.keysOf(c.id);
  list.forEach((combo, slot) => {
    const b = chip(keymap.words(combo));
    b.dataset.combo = combo;
    b.title = "Click, then press the new key";
    b.onclick = () => start(c.id, slot);
    const x = el("span", "kb-x", "×");
    x.title = "Take this key off";
    x.onclick = (e) => { e.stopPropagation(); keymap.unbind(c.id, combo); say(`${c.label}: ${keymap.words(combo)} taken off.`); };
    b.append(x);
    keys.append(b);
  });
  if (!list.length) { const b = chip("None", "kb-none"); b.title = "Click, then press a key"; b.onclick = () => start(c.id, 0); keys.append(b); }
  else if (list.length < (c.mouse === "hold" ? 1 : MAX_KEYS)) { const b = chip("+", "kb-add"); b.title = "One more key for this"; b.onclick = () => start(c.id, list.length); keys.append(b); }
  const rs = el("button", "kb-reset", "↺");
  rs.type = "button";
  rs.title = "Its own keys back: " + (c.keys.map(keymap.words).join(" / ") || "none");
  rs.classList.toggle("kb-off", keymap.isDefault(c.id));      // (kept in its grid cell, unseen: the rows stay lined up)
  rs.onclick = () => { keymap.reset(c.id); say(`${c.label}: ${keymap.wordsOf(c.id, true) || "no key"} again.`); };
  r.append(el("span", "kb-what", c.label), keys, rs);
  return r;
}
function fixedRow([, what, words, why]) {
  const r = el("div", "kb-row kb-fixed kb-always");
  const keys = el("span", "kb-keys");
  keys.append(el("span", "kb-cap", words));
  const lock = el("span", "kb-lock", "");
  lock.dataset.tip = why || "Fixed";
  r.append(el("span", "kb-what", what), keys, lock);
  return r;
}
// a mouse command or a hold with the padlock shut: as it is now, greyed, with the lock
function lockedRow(c) {
  const r = el("div", "kb-row kb-fixed");
  r.dataset.cmd = c.id;
  const keys = el("span", "kb-keys");
  const list = keymap.keysOf(c.id);
  keys.append(el("span", "kb-cap", list.length ? list.map(keymap.words).join(" / ") : "None"));
  const lock = el("span", "kb-lock", "");
  lock.dataset.tip = "Open the padlock at the top to change it";
  r.append(el("span", "kb-what", c.label), keys, lock);
  return r;
}
// (the page's new look, a design decision, 2026-11-17: a search on top, each group a card, the keys as keycaps, "+" only on a row's hover)
function paint() {
  const w = windowOf();
  stop();
  const top = el("div", "kb-top"), bar = el("div", "kb-bar");
  const q = el("input", "kb-find");
  q.type = "search"; q.placeholder = "Search"; q.value = find;
  q.setAttribute("aria-label", "Search the keys");
  q.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Escape" && q.value) { e.preventDefault(); q.value = ""; filter(""); } });
  q.oninput = () => filter(q.value);
  // (Reset all is called Defaults, its Sure? box kept: a design decision, 2026-11-17)
  const all = el("button", "z-btn kb-resetall" + (sure ? " kb-sure" : ""), sure ? "Sure?" : "Defaults");
  all.type = "button";
  all.onclick = () => {
    if (!sure) { sure = true; all.textContent = "Sure?"; all.classList.add("kb-sure");
      setTimeout(() => { sure = false; if (all.isConnected) { all.textContent = "Defaults"; all.classList.remove("kb-sure"); } }, 3000); return; }
    sure = false; keymap.resetAll(); say("Every key is back as it was.");
  };
  // THE PADLOCK (a design decision, 2026-11-17): open, the mouse
  // and the held keys are rows like the rest; Esc, the arrows and 1 to 9 stay as they are
  const lockBtn = el("button", "z-btn kb-padlock" + (open ? " on" : ""));
  lockBtn.type = "button";
  lockBtn.innerHTML = open ? PAD_OPEN : PAD_SHUT;
  lockBtn.setAttribute("aria-pressed", String(open));
  lockBtn.setAttribute("aria-label", open ? "Lock the mouse and held keys" : "Unlock the mouse and held keys");
  lockBtn.dataset.tip = open ? "Lock the mouse and held keys" : "Unlock the mouse and held keys";
  lockBtn.onclick = () => { open = !open; paint(); say(open ? "The mouse and the held keys can be changed now." : ""); };
  bar.append(q, lockBtn, all);
  // THE SECTIONS' BAR (a design decision, 2026-11-17)
  const jump = el("div", "kb-jump");
  jump.setAttribute("role", "tablist");
  jump.setAttribute("aria-label", "Sections");
  for (const g of keymap.GROUPS) {
    const b = el("button", "kb-jumpb", g);
    b.type = "button";
    b.dataset.group = g;
    b.setAttribute("role", "tab");
    b.onclick = () => goTo(g);
    jump.append(b);
  }
  top.append(bar, jump, el("div", "kb-note"));
  const list = el("div", "kb-list");
  for (const g of keymap.GROUPS) {
    const card = el("div", "kb-card");
    for (const c of keymap.COMMANDS.filter((x) => x.group === g)) card.append(row(c));
    for (const f of keymap.FIXED.filter((x) => x[0] === g)) card.append(fixedRow(f));
    const group = el("section", "kb-group");
    group.dataset.group = g;
    group.append(el("div", "kb-h", g), card);
    list.append(group);
  }
  list.append(el("div", "kb-empty", "No key matches"));
  const keepNote = w.body.querySelector(".kb-note");
  w.body.replaceChildren(top, list);
  if (keepNote && keepNote.textContent) { const n = w.body.querySelector(".kb-note"); n.textContent = keepNote.textContent; n.className = keepNote.className; }
  filter(find);
  w.body.onscroll = markJump;
  markJump();
}
// the sections' bar: a press scrolls its section to just under the top; the one in view is lit
function goTo(g) {
  const sec = win && win.body.querySelector(`.kb-group[data-group="${g}"]`), top = win && win.body.querySelector(".kb-top");
  if (!sec || sec.hidden) return;
  win.body.scrollTo({ top: Math.max(0, sec.offsetTop - (top ? top.offsetHeight : 0) - 4), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}
function markJump() {
  if (!win) return;
  const top = win.body.querySelector(".kb-top"), y = win.body.scrollTop + (top ? top.offsetHeight : 0) + 12;
  let at = null;
  for (const sec of win.body.querySelectorAll(".kb-group")) if (!sec.hidden && sec.offsetTop <= y) at = sec.dataset.group;
  if (!at) { const f = win.body.querySelector(".kb-group:not([hidden])"); at = f && f.dataset.group; }
  if (win.body.scrollTop + win.body.clientHeight >= win.body.scrollHeight - 2) { const v = [...win.body.querySelectorAll(".kb-group:not([hidden])")].pop(); if (v) at = v.dataset.group; }
  for (const b of win.body.querySelectorAll(".kb-jumpb")) {
    const sec = win.body.querySelector(`.kb-group[data-group="${b.dataset.group}"]`);
    b.classList.toggle("on", b.dataset.group === at);
    b.setAttribute("aria-selected", String(b.dataset.group === at));
    b.disabled = !sec || sec.hidden;
  }
}
// the search: a row stays when its name or its keys hold every word typed
function filter(text) {
  find = text;
  if (!win) return;
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  let any = false;
  for (const g of win.body.querySelectorAll(".kb-group")) {
    let shown = 0;
    for (const r of g.querySelectorAll(".kb-row")) {
      const hay = (r.querySelector(".kb-what").textContent + " " + r.querySelector(".kb-keys").textContent + " " + g.querySelector(".kb-h").textContent).toLowerCase();
      r.hidden = !words.every((x) => hay.includes(x));
      if (!r.hidden) shown++;
    }
    g.hidden = !shown;
    if (shown) any = true;
  }
  const none = win.body.querySelector(".kb-empty");
  if (none) none.hidden = any;
  markJump();
}

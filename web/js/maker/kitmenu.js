// SEND TO, YOUR SECTIONS AND THEIR LOG (a design decision, 2026-11-18). The menus and the log window; the store is
// maker/kits.js.
//   sendMenu(box, piece, kit, {fav, isFav})   fills an open menu (maker/index.js's right-click) with Send to's rows
//   tabMenu(anchor, tab)                       right-click one of your own tabs: Rename, Delete, the log
//   openKitLog()                               the log window: every send, add, make, rename and delete, each with Undo (or Redo)
import { el } from "../state.js";
import { menuItem, menuHead, openMenu, closeMenu } from "../ui.js";
import { makeWindow } from "../win.js";
import { editorRef } from "../editorref.js";
import * as P from "./pieces.js";
import * as K from "./kits.js";
import { tabIcon, makePeek } from "./toolbox.js";
import { maker } from "./api.js";
// (thumbs.js and piecedata.js load the 3D view's renderer: asked for only when a picture or the Data page is wanted, so the tests page, which has no
// 3D view, can load this)
const thumbAt = (type, px) => import("./thumbs.js").then((m) => m.thumbAt(type, px));
const openPieceData = (...a) => import("./piecedata.js").then((m) => m.openPieceData(...a));

const toast = (...a) => { if (editorRef.ui && editorRef.ui.toast) editorRef.ui.toast(...a); };
const CHECK = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.8 8.4l2.6 2.6 5.8-6"/></svg>';
const PLUS = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3v10M3 8h10"/></svg>';
const tabLabel = (kit, id) => { if (!id) return null; const t = P.tabsOf(kit).find((x) => x.id === id); return t ? t.label : id; };

// a menu row: the section's icon in its colour (as its tab draws it), its name, a note, a tick when on
function row(label, on, fn, opts = {}) {
  const s = el("span", "kit-row");
  const ic = el("span", "kit-ic");
  if (opts.icon) ic.innerHTML = opts.icon;
  if (opts.kind) ic.dataset.kind = opts.kind;
  s.append(ic, el("span", "kit-l", label));
  if (opts.note) s.append(el("span", "kit-note", opts.note));
  const mark = el("span", "kit-tick");
  if (on) mark.innerHTML = CHECK;
  s.append(mark);
  return menuItem(s, fn, { cls: (on ? "kit-on" : "") + (opts.cls ? " " + opts.cls : ""), title: opts.title, keepOpen: opts.keepOpen });
}
// what was done, with an Undo on the toast
function done(text) {
  const last = K.log().slice(-1)[0];
  toast(text, "info", { actions: last ? [{ label: "Undo", fn: () => { if (K.undo(last.n)) toast("Undone."); } }] : [] });
}

export function sendMenu(box, p, kit, { fav, isFav, focus = true } = {}) {
  const home = P.homeTabOf(p, kit), now = P.tabIdOf(p, kit);
  box.replaceChildren();
  box.classList.add("kit-menu");
  box.append(menuHead(`Send ${p.name} to`));
  // Favourites (a piece is starred there, it stays in its own section too)
  if (fav) box.append(row("Favourites", !!(isFav && isFav(p.id)), () => fav(p.id), { note: "F", icon: tabIcon(P.TAB_FAV), cls: "kit-fav" }));
  // the game's sections: it moves there (its own is marked)
  const games = P.tabsOf(kit).filter((t) => t.id !== P.TAB_ALL && t.id !== P.TAB_FAV && t.id !== P.TAB_RECENT && !t.mine);
  if (games.length) box.append(el("div", "msep"), menuHead("The game's sections (it moves)"));
  for (const t of games) {
    box.append(row(t.label, t.id === now, () => {
      if (t.id === now) return;
      K.moveTo(p, t.id, home);
      done(t.id === home ? `${p.name} is back in ${t.label}.` : `${p.name} moved to ${t.label}.`);
    }, { note: t.id === home ? "its own" : "", icon: tabIcon(t.id), kind: t.id, title: t.id === home ? "Where the game's kit puts it" : `Show it under ${t.label} instead` }));
  }
  // yours: it is added (and taken out again)
  box.append(el("div", "msep"), menuHead("Your sections (it is added)"));
  for (const s of K.sections()) {
    const has = K.kitHas(s.id, p.id);
    box.append(row(s.name, has, () => {
      if (has) { K.removeFrom(p, s.id); done(`${p.name} taken out of ${s.name}.`); }
      else { K.addTo(p, s.id); done(`${p.name} added to ${s.name}.`); }
    }, { note: String(s.n), icon: tabIcon(s.id, true), cls: "kit-mine", title: has ? `Take it out of ${s.name}` : `Add it to ${s.name}` }));
  }
  // a new one, named right here
  const make = el("span", "kit-row");
  const plus = el("span", "kit-ic");
  plus.innerHTML = PLUS;
  make.append(plus, el("span", "kit-l", "New section…"));
  const mk = menuItem(make, () => askName(box, mk, "", (name) => {
    const id = K.make(name);
    if (!id) return;
    K.addTo(p, id);
    done(`Made ${K.sectionName(id)} with ${p.name} in it.`);
  }), { keepOpen: true, title: "Make a section of your own and add this object to it" });
  box.append(mk);
  box.append(el("div", "msep"), menuItem("Section log…", () => openKitLog(), { title: "Everything sent where, with Undo" }));
  const first = box.querySelector(".mi");
  if (first && focus) first.focus();
}

// a name box in place of a row; Enter keeps it, Esc puts the row back
function askName(box, rowEl, value, then, placeholder = "Name, e.g. Water temple kit") {
  const w = el("div", "kit-ask");
  const i = el("input");
  i.type = "text"; i.maxLength = 40; i.value = value; i.placeholder = placeholder;
  i.setAttribute("aria-label", "Section name");
  const ok = el("button", "kit-ok", "Make");
  ok.type = "button";
  const go = () => { const v = i.value.trim(); if (!v) { i.focus(); return; } closeMenu(); then(v); };
  ok.onclick = go;
  i.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") { e.preventDefault(); go(); }
    else if (e.key === "Escape") { e.preventDefault(); w.replaceWith(rowEl); rowEl.focus(); }
  });
  if (value) ok.textContent = "Rename";
  w.append(i, ok);
  rowEl.replaceWith(w);
  i.focus(); i.select();
}

// right-click one of your own tabs
export function tabMenu(anchor, tab) {
  const name = K.sectionName(tab);
  if (!name) return;
  openMenu(anchor, (box) => {
    box.classList.add("kit-menu");
    box.append(menuHead(name));
    const rn = menuItem("Rename…", () => askName(box, rn, name, (v) => { if (K.rename(tab, v)) done(`Renamed to ${v}.`); }), { keepOpen: true });
    box.append(rn);
    box.append(menuItem("Delete section", () => { if (K.remove(tab)) done(`${name} deleted. Its objects are still in their own sections.`); }, { cls: "danger", title: "Its objects stay where the game puts them; Undo brings it back" }));
    box.append(el("div", "msep"), menuItem("Section log…", () => openKitLog()));
  }, { width: 200 });
}

// ---- the log window ----
let win = null, kitOf = () => null, stop = null;
export const setKitSource = (f) => { kitOf = f; };
function words(e, kit) {
  const nm = e.name || e.piece;
  switch (e.kind) {
    case "move": return e.to ? `Moved ${nm} to ${tabLabel(kit, e.to)}` + (e.from ? ` (from ${tabLabel(kit, e.from)})` : "") : `Put ${nm} back in ${tabLabel(kit, e.home) || "its own section"}` + (e.from ? ` (from ${tabLabel(kit, e.from)})` : "");
    case "add": return `Added ${nm} to ${e.secName}`;
    case "remove": return `Took ${nm} out of ${e.secName}`;
    case "make": return `Made the section ${e.secName}`;
    case "rename": return `Renamed ${e.from} to ${e.to}`;
    case "delete": return `Deleted the section ${e.secName}` + (e.pieces && e.pieces.length ? ` (${e.pieces.length} object${e.pieces.length === 1 ? "" : "s"})` : "");
  }
  return e.kind;
}
const when = (t) => { const d = new Date(t), now = new Date(); const hm = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); return d.toDateString() === now.toDateString() ? hm : `${d.toLocaleDateString([], { day: "numeric", month: "short" })} ${hm}`; };
// THE LOG'S PIECES AS IN THE LIST (a design decision, 2026-11-18): each entry with its piece has its small picture; over it, the Pieces list's hover card (its size as set there); right-click: View
// model and Data, as the list's own menu has them
let peek = null;
const peekOf = () => (maker.toolbox && maker.toolbox.peek) || peek || (peek = makePeek());
function pieceMenu(r, p) {
  const ty = maker.typeOf(p) || p.type;
  openMenu(r, (box) => {
    box.append(menuHead(p.name));
    if (ty && editorRef.ui && editorRef.ui.viewModel) box.append(menuItem("View model", () => editorRef.ui.viewModel(ty, p.name)));
    box.append(menuItem("Data", () => { const img = r.querySelector(".pic img"); openPieceData(p, { type: ty, picture: img ? img.src : null }); }));
  }, { width: 200 });
}
function paintLog() {
  if (!win || !win.isOpen) return;
  const kit = kitOf();
  const byId = new Map(((kit && kit.pieces) || []).map((p) => [p.id, p]));
  const b = win.body;
  peekOf().hide();
  b.replaceChildren();
  const list = K.log().reverse();
  const head = el("div", "kit-loghead");
  head.append(el("span", null, list.length ? `${list.length} change${list.length === 1 ? "" : "s"}, newest first` : "Nothing sent anywhere yet."));
  if (list.length) {
    const clr = el("button", "kit-clear", "Clear log");
    clr.type = "button";
    clr.title = "Forget these entries (what they did stays)";
    clr.onclick = () => K.clearLog();
    head.append(clr);
  }
  b.append(head);
  if (!list.length) { b.append(el("p", "kit-empty", "Right-click an object and pick Send to to move it to another section, or to make a section of your own. Each change shows here, with Undo.")); return; }
  const ul = el("div", "kit-log");
  for (const e of list) {
    const r = el("div", "kit-entry" + (e.undone ? " undone" : ""));
    const p = e.piece ? byId.get(e.piece) : null;
    const pic = el("span", "pic kit-pic");
    if (p) {
      r.dataset.piece = p.id;
      const ty = maker.typeOf(p) || p.type;
      if (ty) thumbAt(ty, Math.round(28 * (devicePixelRatio || 1))).then((u) => { if (!u) return; const i = el("img"); i.alt = ""; i.src = u; pic.replaceChildren(i); }).catch(() => {});
      r.oncontextmenu = (ev) => { ev.preventDefault(); peekOf().hide(); pieceMenu(r, p); };
    }
    r.append(pic, el("span", "kit-when", when(e.at)), el("span", "kit-what", words(e, kit)));
    const can = K.canTurn(e.n);
    const btn = el("button", "kit-undo", can === "redo" ? "Redo" : "Undo");
    btn.type = "button";
    btn.disabled = !can;
    if (!can) btn.title = "Its section is gone";
    btn.onclick = () => (can === "redo" ? K.redo(e.n) : K.undo(e.n));
    r.append(btn);
    ul.append(r);
  }
  // (over an entry with its piece: its card by the mouse)
  ul.addEventListener("pointermove", (ev) => {
    const r = ev.target.closest && ev.target.closest(".kit-entry[data-piece]");
    const p = r && !(ev.target.closest && ev.target.closest("button")) ? byId.get(r.dataset.piece) : null;
    if (p) peekOf().show(p, r, ev.clientX, ev.clientY); else peekOf().hide();
  });
  ul.addEventListener("pointerleave", () => peekOf().hide());
  ul.addEventListener("pointerdown", () => peekOf().hide(), true);
  ul.addEventListener("scroll", () => peekOf().hide(), { passive: true });
  b.append(ul);
}
export function openKitLog() {
  if (!win) {
    win = makeWindow({ id: "kitlog", title: "Section log", width: 420, height: 460, cls: "kit-win", resize: { min: () => [320, 220] }, onClose: () => peekOf().hide() });
    stop = K.onChange(paintLog);
  }
  win.open();
  paintLog();
  return win;
}
export const _logWin = () => win;

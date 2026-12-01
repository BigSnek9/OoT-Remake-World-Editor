// THE ROOM PICKER (tasks/ROOMS_PLAN.md Step C0; a design decision, 2026-11-27). A room is not a shape: it is a number on each object you add, and a name (changes.js YOUR ROOMS).
// One chip at the top left of the 3D view while a map is open: the ACTIVE ROOM, its name and number ("Outside" when none). Everything placed takes it
// (changes.js add, _giveRoom). A click opens the list: Outside and each room with how many objects it has; pick one to make it active; New room (made
// active, named at once), Rename, Select its objects, Delete (its objects go Outside, one undo step). At the game's limit (ROOM_MAX) New room says so.
// While the map has rooms, your objects of other rooms draw dimmed (scene.js setRoomDim: their instance colours, once per switch, never per frame).
//   installRoomPick(editor, changes, {host}) → {el, open(), close(), paint(), dispose()}
import { h } from "./dom.js";
import { helpMark } from "../tips.js";
import { openMenu, closeMenu } from "../ui.js";
import { ROOM_MAX, ROOM_NAME_MAX } from "./changes.js";

const SVG = (inner, cls = "rp-ic") => `<svg class="${cls}" viewBox="0 0 16 16" aria-hidden="true">${inner}</svg>`;
// (the rooms' own icon, the dungeon Rooms button's: a floor plan, rooms.js `all`)
export const ROOM_ICON = '<rect x="2" y="2" width="12" height="12" rx="1.2"/><path d="M8 2v6.5M2 8.5h6M8 11v3M10.5 8.5H14"/>';
const IC = {
  room: ROOM_ICON,
  out: '<path d="M2 13.5h12"/><path d="M4.5 13.5V9.5a3.5 3.5 0 0 1 7 0v4"/><path d="M8 2v1.6M2.6 4.4l1.1 1.1M13.4 4.4l-1.1 1.1"/>',
  plus: '<path d="M8 3v10M3 8h10"/>',
  edit: '<path d="M10.5 2.8l2.7 2.7-7.6 7.6H2.9v-2.7z"/>',
  sel: '<path d="M3 2.5l9 4.2-3.9 1.3L6.8 12z"/><path d="M8.6 8.4l3.6 3.6"/>',
  del: '<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"/>',
  chev: '<path d="M4 6l4 4 4-4"/>',
};
export const HELP = "A room is a number on each object you place, and a name. Pick the active room here: everything you place goes into it. "
  + "Objects of other rooms are drawn dim, so you can see what belongs where. Outside is for what is in no room (the game's outdoors). "
  + `A map can have up to ${ROOM_MAX} rooms, as in the game. Deleting a room moves its objects Outside; Undo brings it back.`;
const plural = (n, one, many) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

export function installRoomPick(editor, changes, opts = {}) {
  const host = opts.host !== undefined ? opts.host : (typeof document !== "undefined" ? document.getElementById("view") : null);
  const offs = [];
  let box = null, menuOpen = false, renaming = null, sceneMod = null, queued = false;
  const ro = () => !!(changes.store && changes.store.readOnly);
  const toast = (t, lvl = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(t, lvl, o) : console.log(t));
  const mapOpen = () => !!(editor.state && editor.state.area && editor.state.set);

  // ---- the chip
  const el = h("div.rp", { id: "roompick", hidden: true });
  const btn = h("button.rp-btn", { type: "button", "aria-haspopup": "dialog", "aria-expanded": "false", "data-k": "roompick" });
  btn.innerHTML = SVG(IC.room) + '<span class="rp-lbl">Room</span><span class="rp-num"></span><span class="rp-name"></span>' + SVG(IC.chev, "rp-chev");
  btn.addEventListener("click", () => open());
  el.append(btn);
  if (host) host.append(el);

  // ---- the dimming: scene.js, loaded with the view (three.js is not loaded for the store's tests: then nothing is drawn anyway)
  function dim() {
    const on = mapOpen() && changes.rooms().length > 0, act = changes.activeRoom();
    if (sceneMod) return sceneMod.setRoomDim(on, act);
    if (opts.scene === false) return 0;
    import("../scene.js").then((m) => { sceneMod = m; m.setRoomDim(mapOpen() && changes.rooms().length > 0, changes.activeRoom()); }, () => {});
    return 0;
  }
  function paintChip() {
    el.hidden = !mapOpen();
    if (el.hidden) return;
    const n = changes.activeRoom(), name = changes.roomName(n);
    const num = btn.querySelector(".rp-num"), nm = btn.querySelector(".rp-name");
    num.textContent = n === null ? "" : String(n);
    num.hidden = n === null;
    nm.textContent = name;
    btn.dataset.room = n === null ? "outside" : String(n);
    btn.classList.toggle("rp-out", n === null);
    btn.setAttribute("aria-label", `Active room: ${n === null ? "Outside" : `${name}, room ${n}`}. Everything placed goes into it.`);
    btn.dataset.tip = n === null ? "Active room: Outside. Everything placed goes here. Click to pick a room or make one." : `Active room: ${name} (${n}). Everything placed goes into it.`;
  }
  function paint() {
    paintChip();
    dim();
    if (menuOpen && box && box.isConnected && !renaming) fill(box);
  }
  const later = () => { if (queued) return; queued = true; queueMicrotask(() => { queued = false; paint(); }); };

  // ---- the list
  function open() {
    if (!mapOpen()) return null;
    box = openMenu(btn, (b) => fill(b), { cls: "rp-menu", role: "dialog", focus: false, onClose: () => {
      const back = box && box.contains(document.activeElement);      // (closed from the keyboard, or after a pick in it: focus back on the chip)
      menuOpen = false; renaming = null; box = null;
      if (back && btn.isConnected) btn.focus({ preventScroll: true });
    } });
    menuOpen = !!box;
    if (box) { const cur = box.querySelector(".rp-row.on .rp-pick") || box.querySelector(".rp-pick"); if (cur) cur.focus(); }
    return box;
  }
  const close = () => { if (menuOpen) closeMenu(); };
  function row({ n, name, count, active }) {
    const out = n === null;
    const r = h("div.rp-row" + (active ? ".on" : "") + (out ? ".rp-outrow" : ""), { "data-room": out ? "outside" : String(n), role: "listitem" });
    const pick = h("button.rp-pick", { type: "button", "aria-current": active ? "true" : null, title: name,
      "aria-label": `${out ? "Outside" : `${name}, room ${n}`}: ${plural(count, "object", "objects")}${active ? " (active)" : ""}` });
    const badge = h("span.rp-badge");
    if (out) badge.innerHTML = SVG(IC.out); else badge.textContent = String(n);
    pick.append(badge, h("span.rp-rname", name), h("span.rp-count", count ? count.toLocaleString("en-US") : "–"));
    pick.addEventListener("click", () => { try { changes.setActiveRoom(n); } catch (e) { toast(e.message, "warn"); } close(); });
    r.append(pick);
    const tool = (ic, k, tip, fn, off = false) => { const b = h("button.rp-tool", { type: "button", "data-k": k, title: tip, "aria-label": tip, disabled: off }); b.innerHTML = SVG(IC[ic]); b.addEventListener("click", (e) => { e.stopPropagation(); fn(); }); return b; };
    r.append(tool("sel", "room-select", count ? `Select its ${plural(count, "object", "objects")} in this map` : "Nothing in it here", () => selectRoom(n), !count));
    if (!out) {
      r.append(tool("edit", "room-rename", "Rename", () => rename(n), ro()));
      r.append(tool("del", "room-delete", count ? `Delete: its ${plural(count, "object", "objects")} go Outside` : "Delete", () => del(n), ro()));
    }
    return r;
  }
  function fill(b) {
    const rooms = changes.rooms(), counts = changes.roomCounts(), act = changes.activeRoom();
    const list = h("div.rp-list", { role: "list" });
    list.append(row({ n: null, name: "Outside", count: counts.get(null) || 0, active: act === null }));
    for (const r of rooms) list.append(row({ n: r.n, name: r.name, count: counts.get(r.n) || 0, active: act === r.n }));
    const full = rooms.length >= ROOM_MAX;
    const make = h("button.z-btn.sm.rp-new", { type: "button", "data-k": "room-new", disabled: full || ro(), title: full ? `A map has at most ${ROOM_MAX} rooms, as in the game` : "A new room, made active" });
    make.innerHTML = SVG(IC.plus);
    make.append(h("span", "New room"));
    make.addEventListener("click", () => newRoom());
    const foot = h("div.rp-foot", make, h("span.rp-say", full ? `${ROOM_MAX} rooms: the game's most` : rooms.length ? plural(rooms.length, "room", "rooms") : "No rooms yet"));
    const at = b.querySelector(".rp-list") ? b.querySelector(".rp-list").scrollTop : 0;
    b.replaceChildren(h("div.rp-head", h("b", "Rooms"), helpMark(HELP)), list, foot);
    list.scrollTop = at;
    b.onkeydown = keys;
  }
  // arrows between rows, Home / End; F2 renames, Delete deletes the row with focus
  function keys(e) {
    if (renaming || !box) return;
    const picks = [...box.querySelectorAll(".rp-pick")], i = picks.indexOf(document.activeElement);
    const to = (j) => { const p = picks[Math.max(0, Math.min(picks.length - 1, j))]; if (p) { p.focus(); p.scrollIntoView({ block: "nearest" }); } e.preventDefault(); };
    if (e.key === "ArrowDown") to(i + 1);
    else if (e.key === "ArrowUp") to(i - 1);
    else if (e.key === "Home") to(0);
    else if (e.key === "End") to(picks.length - 1);
    else if (i > 0 && (e.key === "F2" || e.key === "Delete")) {
      const n = Number(picks[i].closest(".rp-row").dataset.room);
      e.preventDefault(); e.stopPropagation();
      if (e.key === "F2") rename(n); else del(n);
    }
  }

  function newRoom() {
    let n;
    try { n = changes.newRoom(""); } catch (e) { toast(e.message, "warn"); return null; }
    if (n === null || n === undefined) return null;
    if (box && box.isConnected) { fill(box); rename(n, true); }
    return n;
  }
  // rename in place: Enter (or leaving the box) keeps it, Escape closes the list and keeps the old name
  function rename(n, fresh = false) {
    if (ro() || !box) return;
    const r = box.querySelector(`.rp-row[data-room="${n}"]`);
    if (!r) return;
    const old = changes.roomName(n);
    const input = h("input.rp-input", { type: "text", value: old, maxlength: String(ROOM_NAME_MAX), spellcheck: "false", autocomplete: "off", "aria-label": `Name of room ${n}`, "data-k": "room-name" });
    renaming = n;
    let done = false;
    const commit = () => {
      if (done) return;
      done = true;
      renaming = null;
      if (!menuOpen) return;      // (Escape: the list closed, nothing kept)
      try { changes.renameRoom(n, input.value); } catch (e) { toast(e.message, "warn"); }
      if (box && box.isConnected) { fill(box); const p = box.querySelector(`.rp-row[data-room="${n}"] .rp-pick`); if (p) p.focus(); }
    };
    input.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); commit(); } });
    input.addEventListener("blur", () => commit());
    r.replaceChildren(h("span.rp-badge", String(n)), input);
    r.classList.add("rp-renaming");
    input.focus();
    input.select();
    if (fresh) r.scrollIntoView({ block: "nearest" });
  }
  function del(n) {
    if (ro()) return;
    const name = changes.roomName(n), k = changes.roomCounts().get(n) || 0;
    if (!changes.deleteRoom(n)) return;
    toast(`Room ${name} deleted${k ? `: ${plural(k, "object", "objects")} now Outside` : ""}. Undo brings it back.`, "info", { ms: 5000 });
    if (box && box.isConnected) { fill(box); const p = box.querySelector(".rp-row.on .rp-pick"); if (p) p.focus(); }
  }
  function selectRoom(n) {
    const hs = changes.roomObjects(n);
    if (!hs.length) return;
    close();
    if (editor.select) editor.select(hs);
  }

  offs.push(changes.on("changes:updated", later), changes.on("rooms:active", later));
  if (editor.on) offs.push(editor.on("layout:loaded", () => { close(); later(); }));
  paint();
  return {
    el, open, close, paint, newRoom, rename, del,
    get isOpen() { return menuOpen; },
    dispose() { for (const o of offs) if (typeof o === "function") o(); close(); el.remove(); if (sceneMod) sceneMod.setRoomDim(false, null); },
  };
}

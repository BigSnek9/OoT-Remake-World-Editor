// THE ROOM PICKER (tasks/ROOMS_PLAN.md Step C0; a design decision, 2026-11-27). A room is not a shape: it is a number on each object you add, and a name (changes.js YOUR ROOMS).
// One chip at the top left of the 3D view while a map is open: the ACTIVE ROOM, its name and number ("Outside" when none). Everything placed takes it
// (changes.js add, _giveRoom). A click opens the list: Outside and each room with how many objects it has; pick one to make it active; New room (made
// active, named at once), Rename, Select its objects, Delete (its objects go Outside, one undo step). At the game's limit (ROOM_MAX) New room says so.
// While the map has rooms, your objects of other rooms draw dimmed (scene.js setRoomDim: their instance colours, once per switch, never per frame).
// THE GAME'S ROOMS (a design decision, 2026-12-02): in a dungeon the list also has the game's own rooms, by themselves and in the game's order, with no
// setting up (../gamerooms.js, from the layout). Picking one shows that room alone, as the Rooms panel does, and what is placed goes into it; it is
// not renamed or deleted here (it is the game's), and picking Outside or one of yours shows every room again. Opening a map changes nothing in the mod.
//   installRoomPick(editor, changes, {host, game}) → {el, open(), close(), paint(), dispose()}   (game: the game rooms' source, ../gamerooms.js's)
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
  + `A map can have up to ${ROOM_MAX} rooms, as in the game. Deleting a room moves its objects Outside; Undo brings it back. `
  + "In a dungeon the game's own rooms are listed too, by the game's numbers: pick one to see it alone, and what you place goes into it.";
const plural = (n, one, many) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

export function installRoomPick(editor, changes, opts = {}) {
  const host = opts.host !== undefined ? opts.host : (typeof document !== "undefined" ? document.getElementById("view") : null);
  const offs = [];
  let box = null, menuOpen = false, renaming = null, sceneMod = null, queued = false;
  let game = opts.game || null;      // (the game's rooms: loaded with the view, as scene.js is; none in the store's tests)
  if (!game && opts.scene !== false) import("../gamerooms.js").then((m) => { game = m.gameRooms; later(); }, () => {});
  const gameShown = () => (game && mapOpen() ? game.shown() : { one: null, many: 0 });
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
    const g = n === null ? gameShown() : { one: null, many: 0 };      // (one of the game's rooms shown alone: that is where things go)
    btn.classList.toggle("rp-game", g.one !== null || g.many > 1);
    if (g.one !== null || g.many > 1) {
      const gn = g.one !== null ? game.name(g.one) : `${g.many} game rooms`;
      num.textContent = g.one !== null ? String(g.one) : "";
      num.hidden = g.one === null;
      nm.textContent = gn;
      btn.dataset.room = g.one !== null ? `game:${g.one}` : "game";
      btn.classList.remove("rp-out");
      btn.setAttribute("aria-label", `${gn}${g.one !== null ? `, the game's room ${g.one}` : ""}: shown alone.${g.one !== null ? " Everything placed goes into it." : ""}`);
      btn.dataset.tip = g.one !== null ? `The game's room: ${gn}${gn === `Room ${g.one}` ? "" : ` (${g.one})`}, shown alone. Everything placed goes into it.` : `${gn} shown (the Rooms panel). Click to pick one.`;
      return;
    }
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
  function row({ n, name, count, active, g }) {
    const out = n === null;
    const r = h("div.rp-row" + (active ? ".on" : "") + (out ? ".rp-outrow" : "") + (g ? ".rp-grow" : ""), { "data-room": out ? "outside" : g ? `game:${n}` : String(n), role: "listitem" });
    const what = g ? `${name}, the game's room ${n}${g.floors.length ? ` (${g.floors.join(", ")})` : ""}` : out ? "Outside" : `${name}, room ${n}`;
    const pick = h("button.rp-pick", { type: "button", "aria-current": active ? "true" : null, title: g ? what : name,
      "aria-label": `${what}: ${plural(count, "object", "objects")}${active ? " (active)" : ""}` });
    const badge = h("span.rp-badge");
    if (out) badge.innerHTML = SVG(IC.out); else badge.textContent = String(n);
    const nm = h("span.rp-rname", name);
    if (g && g.floors.length) nm.append(h("span.rp-floor", g.floors.join(" ")));      // (the map screen's floors, B1 1F)
    pick.append(badge, nm, h("span.rp-count", count ? count.toLocaleString("en-US") : "–"));
    pick.addEventListener("click", () => {
      try {
        if (g) { changes.setActiveRoom(null); game.show(n); }      // (one of the game's: Outside of yours, that room alone in view)
        else { changes.setActiveRoom(n); if (game) game.clear(); }
      } catch (e) { toast(e.message, "warn"); }
      close();
      paint();
    });
    r.append(pick);
    const tool = (ic, k, tip, fn, off = false) => { const b = h("button.rp-tool", { type: "button", "data-k": k, title: tip, "aria-label": tip, disabled: off }); b.innerHTML = SVG(IC[ic]); b.addEventListener("click", (e) => { e.stopPropagation(); fn(); }); return b; };
    r.append(tool("sel", "room-select", count ? `Select its ${plural(count, "object", "objects")} in this map` : "Nothing in it here", () => selectRoom(n, g), !count));
    if (!out && !g) {
      r.append(tool("edit", "room-rename", "Rename", () => rename(n), ro()));
      r.append(tool("del", "room-delete", count ? `Delete: its ${plural(count, "object", "objects")} go Outside` : "Delete", () => del(n), ro()));
    }
    return r;
  }
  function fill(b) {
    const rooms = changes.rooms(), counts = changes.roomCounts(), act = changes.activeRoom();
    const games = game && mapOpen() ? game.list() : [], gs = act === null ? gameShown() : { one: null, many: 0 };
    const list = h("div.rp-list", { role: "list" });
    list.append(row({ n: null, name: "Outside", count: counts.get(null) || 0, active: act === null && gs.one === null && !gs.many }));
    if (games.length) list.append(h("div.rp-sec", { role: "presentation" }, "Game rooms"));
    for (const x of games) list.append(row({ n: x.id, name: x.name, count: x.n, active: gs.one === x.id, g: x }));
    if (games.length && rooms.length) list.append(h("div.rp-sec", { role: "presentation" }, "Your rooms"));
    for (const r of rooms) list.append(row({ n: r.n, name: r.name, count: counts.get(r.n) || 0, active: act === r.n }));
    const full = rooms.length >= ROOM_MAX;
    const make = h("button.z-btn.sm.rp-new", { type: "button", "data-k": "room-new", disabled: full || ro(), title: full ? `A map has at most ${ROOM_MAX} rooms, as in the game` : "A new room, made active" });
    make.innerHTML = SVG(IC.plus);
    make.append(h("span", "New room"));
    make.addEventListener("click", () => newRoom());
    const foot = h("div.rp-foot", make, h("span.rp-say", full ? `${ROOM_MAX} rooms: the game's most` : games.length ? (rooms.length ? `${games.length} game, ${rooms.length} yours` : plural(games.length, "game room", "game rooms")) : rooms.length ? plural(rooms.length, "room", "rooms") : "No rooms yet"));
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
    else if (i > 0 && (e.key === "F2" || e.key === "Delete") && !picks[i].closest(".rp-grow")) {      // (not the game's rooms: they are the game's)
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
  function selectRoom(n, g) {
    const hs = g ? game.objects(n) : changes.roomObjects(n);
    if (!hs.length) return;
    close();
    if (editor.select) editor.select(hs);
  }

  offs.push(changes.on("changes:updated", later), changes.on("rooms:active", later));
  if (editor.on) offs.push(editor.on("layout:loaded", () => { close(); later(); }), editor.on("rooms:changed", later));      // (rooms:changed: the game's room shown, lens.js pickRoom)
  paint();
  return {
    el, open, close, paint, newRoom, rename, del,
    get isOpen() { return menuOpen; },
    dispose() { for (const o of offs) if (typeof o === "function") o(); close(); el.remove(); if (sceneMod) sceneMod.setRoomDim(false, null); },
  };
}

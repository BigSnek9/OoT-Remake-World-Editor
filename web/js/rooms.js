// THE ROOMS PANEL (a design decision, 2026-11-18): in a dungeon, the top left's Room button opens it, docked at the
// bottom of the left side as Ground is (win.js `stack`); the two take turns there, each shutting the other. Every room of the map as a card: its number,
// how many pieces, its enemies (named), chests, doors, switches and people, and how many of your changes are in it. A click shows that room alone and
// puts it in view; Shift+click adds it to (or takes it from) the rooms shown; All rooms shows every one again. The rooms come from the game's own
// Dynamic.DefaultDungeonRoomIndex on each piece (lens.js roomOf).
import * as THREE from "three";
import { S, el, on } from "./state.js";
import { makeWindow, windows } from "./win.js";
import { camera } from "./core.js";
import { cam, stopEasing } from "./camera.js";
import { roomOf, pickRoom } from "./lens.js";
import { fmtInt } from "./ui.js";
import { SECTION_ICON } from "./maker/pieces.js";
import { objName } from "./state.js";
import { ChangeStore } from "./edit/changes.js";
import { helpMark } from "./tips.js";

let win = null, offs = [], q = "", top = null;
const ICON = {
  enemy: SECTION_ICON.Enemies,
  chest: '<rect x="2" y="6.5" width="12" height="7" rx="1"/><path d="M2 9.5h12M3 6.5c0-2.2 2.2-4 5-4s5 1.8 5 4"/><rect x="7" y="8.6" width="2" height="2.2" rx=".4"/>',
  door: '<path d="M3 14V4.5a5 5 0 0 1 10 0V14M2 14h12M6 14V8M8 14V6.5M10 14V8"/>',
  switch: '<rect x="2.5" y="10" width="11" height="3.5" rx="1"/><path d="M5.5 10V8.2a2.5 2.5 0 0 1 5 0V10"/>',
  person: '<circle cx="8" cy="5" r="2.6"/><path d="M3 14c.3-3.2 2.3-5 5-5s4.7 1.8 5 5"/>',
  edit: '<path d="M10.5 2.8l2.7 2.7-7.6 7.6H2.9v-2.7z"/>',
  frame: '<path d="M2.5 5.5v-3h3M10.5 2.5h3v3M13.5 10.5v3h-3M5.5 13.5h-3v-3"/><circle cx="8" cy="8" r="1.6"/>',
  all: '<rect x="2" y="2" width="12" height="12" rx="1.2"/><path d="M8 2v6.5M2 8.5h6M8 11v3M10.5 8.5H14"/>',
  place: '<path d="M8 14.2s4.3-4 4.3-7.4a4.3 4.3 0 0 0-8.6 0c0 3.4 4.3 7.4 4.3 7.4z"/><circle cx="8" cy="6.8" r="1.5"/>',
  search: '<circle cx="7" cy="7" r="4.5"/><path d="M10.4 10.4l3.6 3.6"/>',      // (the Pieces bar's search and clear, maker/toolbox.js)
  x: '<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>',
};
const svg = (k) => `<svg viewBox="0 0 16 16" aria-hidden="true">${ICON[k]}</svg>`;
const KINDS = [
  ["enemy", "Enemies", (t) => /^Enemy_/.test(t)],
  ["chest", "Chests", (t) => /TBox|Chest/i.test(t)],
  ["door", "Doors and gates", (t) => /Door|Shutter|Gate|Bars/i.test(t)],
  ["switch", "Switches", (t) => /Switch/i.test(t) && !/Shutter/.test(t)],
  ["person", "People", (t) => /^Npc_/.test(t)],
];
// the rooms of the map open now: [{id, n, kinds: {enemy: n...}, enemies: [names], mine: n, centre, radius}], by number; "none" last
export function roomsNow() {
  const by = new Map();
  for (const a of S.list) {
    const r = roomOf(a), id = r === null ? "none" : r;
    let x = by.get(id);
    if (!x) by.set(id, (x = { id, n: 0, kinds: {}, enemies: new Map(), mine: 0, ps: [] }));
    x.n++;
    const t = String(a.type || "");
    for (const [k, , test] of KINDS) if (test(t)) { x.kinds[k] = (x.kinds[k] || 0) + 1; if (k === "enemy") { const nm = objName(a) || t; x.enemies.set(nm, (x.enemies.get(nm) || 0) + 1); } break; }
    const o = S.orig && S.orig.get(a.hash);
    if (!o || String(o.p) !== String(a.p)) x.mine++;
    if (Array.isArray(a.p)) x.ps.push(a.p);
  }
  const list = [...by.values()].sort((p, q) => (p.id === "none") - (q.id === "none") || p.id - q.id);
  for (const x of list) {
    const c = x.ps.reduce((s, p) => [s[0] + p[0], s[1] + p[1], s[2] + p[2]], [0, 0, 0]).map((v) => v / Math.max(1, x.ps.length));
    x.centre = c;
    x.radius = Math.max(3, ...x.ps.map((p) => Math.hypot(p[0] - c[0], p[2] - c[2])));
    x.enemies = [...x.enemies].sort((p, q) => q[1] - p[1]).map(([nm, n]) => (n > 1 ? `${nm} ×${n}` : nm));
    delete x.ps;
  }
  matchCentres(list.filter((x) => x.id !== "none"));
  return list;
}
// THE ROOM'S OWN CENTRE MARKER (a design decision, 2026-11-18: start from the room's own centre marker; ticket RM-1). The game puts one
// DungeonRoomCenterAnchor in each room, at about floor level in its middle, but the marker carries no room number (it is tied to its room by the
// map's groups, which the editor does not read). A room's marker is the one nearest the middle of its pieces, taken only when that marker's nearest
// room is this one too and the next marker is clearly further: in the Spirit Temple all 34 rooms match, 1 to 8 m off, the next marker 10 to 50 m
// away. A room with no sure marker gets none (x.anchor stays undefined) and is looked at the old way.
const CENTRE = "DungeonRoomCenterAnchor";
function matchCentres(rooms) {
  const marks = S.list.filter((o) => o.type === CENTRE && Array.isArray(o.p)).map((o) => o.p);
  if (!marks.length) return;
  const d = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  for (const x of rooms) {
    const by = marks.map((m, i) => [d(m, x.centre), i]).sort((p, q) => p[0] - q[0]);
    const [d1, i] = by[0], d2 = by[1] ? by[1][0] : Infinity;
    if (d1 > Math.max(12, x.radius) || d1 > d2 * 0.75) continue;      // (too far from the room, or two markers alike)
    const back = rooms.reduce((b, y) => { const e = d(marks[i], y.centre); return !b || e < b[0] ? [e, y] : b; }, null);
    if (back && back[1] === x) x.anchor = marks[i].slice();
  }
}
// the camera to a room: at the room's own centre marker, a little above the floor, facing as it was and looking a little down; a room with no
// sure marker: from where it faces, back far enough for the whole room, a little above it (which can end in a wall: RM-1)
export const EYE = 3;      // m over the marker
function frameRoom(x) {
  if (!x || !x.centre) return;
  if (x.anchor) {
    stopEasing();
    camera.position.set(x.anchor[0], x.anchor[1] + EYE, x.anchor[2]);
    cam.pitch = Math.min(-0.2, Math.max(cam.pitch, -0.6));
    camera.rotation.set(cam.pitch, cam.yaw, 0);
    return;
  }
  const dir = new THREE.Vector3(0, 0, -1).applyEuler(new THREE.Euler(Math.max(cam.pitch, -0.9), cam.yaw, 0, "YXZ"));
  const at = new THREE.Vector3(...x.centre);
  stopEasing();
  camera.position.copy(at.addScaledVector(dir, -Math.min(120, x.radius * 1.6 + 4)));
}
// the camera to room `id` of the game's (the Room picker's game rooms, gamerooms.js): as a click in this panel puts it; a room no piece carries stays put
export function lookAtRoom(id) { const x = roomsNow().find((r) => r.id === id); if (x) frameRoom(x); }
const shown = (id) => S.rooms.has(id);
// the one room shown, when only one is: what a new piece goes into
export const roomShown = () => { if (S.rooms.size !== 1) return null; const r = [...S.rooms][0]; return typeof r === "number" ? r : null; };
// (a design decision, 2026-11-18): a piece placed (or pasted) while
// one room is shown gets that room's Dynamic.DefaultDungeonRoomIndex, as the game's own pieces in it carry; otherwise the build gives it the room most
// of the game's five pieces nearest it are in (oot/build.py place_in_rooms). Never over a room the piece is given on purpose, and not for the editor's
// own markers (Camera, Link Spot, Cut Box, Load Zone).
export function roomForNew(spec) {
  const r = roomShown();
  if (r === null || !spec) return null;
  if (spec.spot || spec.cutBox || spec.walkBox || spec.loadZone || spec.lightZone || spec.oob || spec.camera) return null;
  if (spec.dynamic && Object.prototype.hasOwnProperty.call(spec.dynamic, "DefaultDungeonRoomIndex")) return null;
  return { DefaultDungeonRoomIndex: r };
}

// (a design decision, 2026-11-18: the menu in the look of everything else): rows as the Pieces list's tabs are, a small heading as Ground's,
// one line of what is in a room and its enemies under it, the count on the right)
function row(cls) { const r = el("div", "rm-row " + cls); r.tabIndex = 0; r.setAttribute("role", "button"); return r; }
// THE TOP, the Pieces panel's (a design decision, 2026-11-19): a search for a room by its number or what is in
// it, All, and the rooms shown as chips with their x. Made once each time the body is new; a letter typed hides rows, it does not count the map again
function makeTop() {
  const input = el("input", "rm-q");
  Object.assign(input, { type: "text", placeholder: "Find a room or enemy…", spellcheck: false, autocomplete: "off" });
  input.setAttribute("aria-label", "Find a room");
  input.dataset.k = "rooms-search";
  const clear = el("button", "tbx-clear");
  clear.type = "button"; clear.innerHTML = svg("x"); clear.setAttribute("aria-label", "Clear the search"); clear.dataset.tip = "Clear (Esc)";
  const search = el("label", "tbx-search rm-search");
  search.innerHTML = svg("search");
  search.append(input, clear);
  const all = el("button", "tbx-btn rm-all");
  all.type = "button"; all.innerHTML = svg("all"); all.append(el("span", null, "All")); all.dataset.k = "rooms-all"; all.dataset.tip = "Show every room";
  all.onclick = () => { pickRoom("all", false); paint(); };
  const chips = el("div", "tbx-active rm-chips");
  const set = (v) => { q = v; input.value = v; clear.hidden = !v; filter(); };
  input.addEventListener("input", () => set(input.value));
  input.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Escape" && input.value) { e.preventDefault(); set(""); } });
  clear.onclick = () => { set(""); input.focus(); };
  const bar = el("div", "tbx-bar rm-bar");
  bar.append(search, all);
  const root = el("div", "tbx rm-top");
  root.append(bar, chips);
  clear.hidden = !q; input.value = q;
  return { root, input, all, chips };
}
// the search: rows whose words have every word typed; the count under the list says how many
function filter() {
  if (!win || !top) return;
  const list = win.body.querySelector(".rm-list"), cnt = win.body.querySelector(".rm-count");
  if (!list) return;
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  let n = 0, of = 0;      // (the No room row is not a room: it is not counted)
  for (const r of list.children) {
    const hit = !words.length || words.every((w) => r._q.includes(w)), real = !r.classList.contains("rm-none");
    r.hidden = !hit; if (real) { of++; if (hit) n++; }
  }
  if (cnt) cnt.textContent = words.length ? `${n} of ${of} rooms` : cnt.dataset.all;
}
function paint() {
  if (!win || !win.isOpen) return;
  const b = win.body;
  const rooms = roomsNow();
  const real = rooms.filter((x) => x.id !== "none");
  const at = b.querySelector(".rm-list") ? b.querySelector(".rm-list").scrollTop : 0;      // (a repaint keeps your place in the list)
  if (real.length < 2) { top = null; b.replaceChildren(el("p", "rm-empty", "This map has no rooms. Dungeons have them: open one from the Map menu.")); return; }
  if (!top || !top.root.isConnected) { top = makeTop(); b.replaceChildren(top.root); }
  while (top.root.nextSibling) top.root.nextSibling.remove();
  const total = rooms.reduce((s, x) => s + x.n, 0);
  top.all.classList.toggle("on", !S.rooms.size);
  top.all.setAttribute("aria-pressed", String(!S.rooms.size));
  // (the rooms shown, as chips: an x takes one away)
  const chips = [...S.rooms].filter((id) => id !== "all").sort((p, r) => (p === "none") - (r === "none") || p - r).map((id) => {
    const c = el("button", "tbx-chip on rm-chip");
    c.type = "button"; c.dataset.k = "rooms-chip"; c.dataset.room = String(id); c.dataset.tip = "Stop showing it";
    c.append(el("span", null, id === "none" ? "No room" : `Room ${id}`));
    c.insertAdjacentHTML("beforeend", svg("x"));
    c.onclick = () => { pickRoom(id, true); paint(); };
    return c;
  });
  top.chips.replaceChildren(...chips);
  top.chips.hidden = !chips.length;
  const one = roomShown();
  const list = el("div", "rm-list");
  list.setAttribute("role", "list");
  for (const x of rooms) {
    const none = x.id === "none";
    const r = row((shown(x.id) ? " on" : "") + (none ? " rm-none" : ""));
    r.dataset.room = String(x.id);
    const num = el("span", "rm-num", none ? "–" : String(x.id));
    const main = el("span", "rm-main");
    const l1 = el("span", "rm-l1");
    l1.append(el("span", "rm-l", none ? "No room" : `Room ${x.id}`));
    for (const [k, label] of KINDS) {
      const n = x.kinds[k] || 0;
      if (!n) continue;
      const st = el("span", "rm-stat rm-" + k);
      st.innerHTML = svg(k);
      st.append(String(n));
      st.title = `${label}: ${n}`;
      l1.append(st);
    }
    main.append(l1);
    if (x.enemies.length) { const f = el("span", "rm-foes", x.enemies.join(", ")); f.title = x.enemies.join(", "); main.append(f); }
    const end = el("span", "rm-end");
    if (x.mine) { const m = el("span", "rm-mine"); m.innerHTML = svg("edit"); m.append(`${x.mine}`); m.title = `${x.mine} of your changes in this room`; end.append(m); }
    end.append(el("span", "rm-c", fmtInt(x.n)));
    const look = el("button", "rm-look");
    look.type = "button";
    look.innerHTML = svg("frame");
    look.title = "Look at this room";
    look.setAttribute("aria-label", `Look at ${none ? "the objects with no room" : `Room ${x.id}`}`);
    look.onclick = (e) => { e.stopPropagation(); frameRoom(x); };
    if (!none) end.append(look);
    r.append(num, main, end);
    r.title = none ? "Objects with no room number" : `Room ${x.id}: ${fmtInt(x.n)} object${x.n === 1 ? "" : "s"}`;
    r._q = `${none ? "no room none" : `room ${x.id} ${x.id}`} ${x.enemies.join(" ")}`.toLowerCase();      // (what the search looks in)
    const pick = (add) => { pickRoom(x.id, add); if (!add && !none) frameRoom(x); paint(); };
    r.onclick = (e) => pick(e.shiftKey);
    r.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(e.shiftKey); } };
    list.append(r);
  }
  const foot = el("div", "rm-foot");
  if (one !== null) {
    const into = el("div", "rm-into");
    into.innerHTML = svg("place");
    into.append(el("span", null, `New objects go into Room ${one}`));
    foot.append(into);
  }
  // (the counts, and how to pick in its (?): the tool's rule, explanations in a (?) card, not a sentence under the list)
  const cnt = el("span", "rm-count");
  cnt.dataset.all = `${real.length} rooms · ${fmtInt(total)} objects`;
  const line = el("div", "rm-tip");
  line.append(cnt, helpMark("Click a room to see it alone. Shift+click to add more, or take one away."));
  foot.append(line);
  b.append(list, foot);
  filter();
  list.scrollTop = at;
}

function make() {
  if (win && win.el.isConnected) return win;
  win = makeWindow({ id: "rooms", title: "Rooms", sub: "This dungeon's rooms", width: 320, cls: "rm-win", panel: "left", stack: true, popout: true,
    onClose: () => { const b = document.querySelector("#roomsbar .roomsbtn"); if (b) { b.setAttribute("aria-expanded", "false"); b.classList.remove("oe-on"); } } });
  return win;
}
export function openRoomsPanel() {
  // (it and Ground take turns at the bottom of the left side)
  const g = windows.get("ground");
  if (g && g.isOpen) g.close();
  make().open();
  const b = document.querySelector("#roomsbar .roomsbtn");
  if (b) { b.setAttribute("aria-expanded", "true"); b.classList.add("oe-on"); }
  paint();
  return win;
}
export const toggleRoomsPanel = () => (win && win.isOpen ? win.close() : openRoomsPanel());
export const roomsPanel = () => win;

export function initRooms() {
  for (const f of offs.splice(0)) f && f();
  ChangeStore.onAdd = (spec) => roomForNew(spec);
  // (Ground opened while this is open: this one goes; a map with no rooms: it goes too)
  const onDock = () => { const g = windows.get("ground"); if (win && win.isOpen && g && g.isOpen) win.close(); };
  addEventListener("dock:changed", onDock);
  offs.push(() => removeEventListener("dock:changed", onDock));
  offs.push(on("layout:loaded", () => { if (!win || !win.isOpen) return; const r = roomsNow().filter((x) => x.id !== "none"); if (r.length < 2) win.close(); else paint(); }));
  for (const ev of ["objects:changed", "lens:changed", "rooms:changed"]) offs.push(on(ev, () => { if (win && win.isOpen) paint(); }));
}
export const _paint = paint;

// How the view looks, never saved into the level: lighting on or off, the time of day (set from the status bar's
// 3D Render & Camera menu, maker/camtools.js), and a dungeon's Rooms button. (Detail Best/Fast was removed 2026-11-23: S.quality is
// always "full", state.js; setQuality stays for tests.)
import { S, ENV, $, el, emit, on, local } from "./state.js";
import { applyEnv, applyLook } from "./lighting.js";
import { applyTerrain } from "./terrain.js";
import { draw } from "./scene.js";
import { openMenu, closeMenu, fmtInt } from "./ui.js";
import { toggleRoomsPanel, initRooms, roomsPanel } from "./rooms.js";

export function setLook(look) {
  if (look === S.look) return;
  S.look = look;
  local.set("look", look);
  applyLook(); draw(); applyTerrain();
  emit("look:changed", { look });
}
export function setQuality(q) {
  S.quality = q;
  try { localStorage.setItem("mapeditor.quality", q); } catch (e) { /* (private mode) */ }
  applyLook(); draw();
  emit("quality:changed", { quality: q });
}
export function setHour(h, weather) {
  ENV.hour = Math.max(0, Math.min(23.99, h));
  if (weather) ENV.weather = weather;
  local.set("hour", ENV.hour); local.set("weather", ENV.weather);
  applyEnv();
}

// ---------- the Rooms button (dungeons: objects carry Dynamic.DefaultDungeonRoomIndex) ----------
export const roomOf = (a) => { const d = a.raw && a.raw.Dynamic; return d && typeof d.DefaultDungeonRoomIndex === "number" ? d.DefaultDungeonRoomIndex : null; };
export function inRoom(a) {
  if (!S.rooms.size) return true;
  const r = roomOf(a);
  return r === null ? S.rooms.has("none") : S.rooms.has(r);
}
// One compact "Room All ▾" button at the top left of the view; it opens a small grid of the room numbers, each one's
// count in its tip, and a quiet "No room" line under it. A pick repaints in place, so the grid stays open for more;
// Shift adds.
let roomCounts = new Map(), roomNone = 0, roomsMenu = null;
const roomKeyOf = (s) => (s === "all" || s === "none" ? s : Number(s));
function roomsLabel() {
  if (!S.rooms.size) return "All";
  const parts = [...S.rooms].filter((r) => r !== "none").sort((a, b) => a - b).map(String);
  if (S.rooms.has("none")) parts.push("No room");
  return parts.length > 3 ? `${parts.length} rooms` : parts.join(", ");
}
export function renderRooms() {
  const box = $("roomsbar");
  if (!box) return;
  roomCounts = new Map(); roomNone = 0;
  for (const a of S.list) { const r = roomOf(a); if (r === null) roomNone++; else roomCounts.set(r, (roomCounts.get(r) || 0) + 1); }
  if (roomsMenu && roomsMenu.isConnected) closeMenu();
  roomsMenu = null;
  const show = roomCounts.size > 1;
  box.hidden = !show;
  $("app").classList.toggle("has-rooms", show);
  if (!show) { S.rooms.clear(); return; }
  box.textContent = "";
  // (a design decision, 2026-11-18: the room button at the bottom left, the status bar's first button, as Hidden Boxes & Wires is)
  const b = el("button", "tbtn roomsbtn");
  b.type = "button";
  b.dataset.tip = "The dungeon's rooms: show one on its own and see what is in each";
  // (the Rooms panel, docked where Ground is: rooms.js; a design decision, 2026-11-18)
  b.onclick = () => toggleRoomsPanel();
  const p = roomsPanel();
  b.setAttribute("aria-expanded", String(!!(p && p.isOpen)));
  b.classList.toggle("oe-on", !!(p && p.isOpen));
  box.append(b);
  paintRooms();
}
function paintRooms() {
  const b = $("roomsbar") && $("roomsbar").querySelector(".roomsbtn");
  if (b) {
    b.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2" y="2" width="12" height="12" rx="1.2"/><path d="M8 2v6.5M2 8.5h6M8 11v3M10.5 8.5H14"/></svg>';
    b.append(el("span", "rl", "Room"), el("b", null, roomsLabel()));
  }
  if (roomsMenu && roomsMenu.isConnected) {
    for (const x of roomsMenu.querySelectorAll("button[data-room]")) {
      const k = roomKeyOf(x.dataset.room);
      x.setAttribute("aria-pressed", String(k === "all" ? !S.rooms.size : S.rooms.has(k)));
    }
  }
}
function openRooms(anchor) {
  const box = openMenu(anchor, (m) => {
    const mk = (label, key, title, cls) => {
      const x = el("button", cls || null, label);
      x.dataset.room = String(key);
      x.title = title;
      x.onclick = (e) => pickRoom(key, e.shiftKey);
      return x;
    };
    const g = el("div", "roomgrid");
    g.append(mk("All", "all", "Every room", "rall"));
    for (const r of [...roomCounts.keys()].sort((a, b) => a - b)) g.append(mk(String(r), r, `Room ${r} · ${fmtInt(roomCounts.get(r))} objects`));
    m.append(g, mk(`No room · ${fmtInt(roomNone)}`, "none", "Objects with no room", "rnone"));
  }, { cls: "roomsmenu", role: "dialog", focus: false });
  roomsMenu = box;
  paintRooms();
}
export function pickRoom(key, add) {
  if (key === "all") S.rooms.clear();
  else if (add) { S.rooms.has(key) ? S.rooms.delete(key) : S.rooms.add(key); }
  else { S.rooms.clear(); S.rooms.add(key); }
  paintRooms(); draw();
  emit("rooms:changed", { rooms: [...S.rooms] });
}
export function stepRoom(d) {
  const rooms = [...new Set(S.list.map(roomOf).filter((r) => r !== null))].sort((a, b) => a - b);
  if (!rooms.length) return;
  const cur = [...S.rooms].find((r) => r !== "none");
  const i = cur === undefined ? (d > 0 ? -1 : rooms.length) : rooms.indexOf(cur);
  const next = rooms[(i + d + rooms.length) % rooms.length];
  pickRoom(next, false);
}

export function initLens() {
  const look = local.get("look", "game");
  S.look = look === "game" ? "game" : "tex";   // (the Roles look went with the advanced editor: Lighting is on or off)
  ENV.hour = local.get("hour", 12);
  ENV.weather = local.get("weather", "bluesky");
  on("layout:loaded", renderRooms);
  initRooms();
}

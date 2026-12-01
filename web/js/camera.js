// The fly camera: placing it for an area, mouse look, keys, framing, the camera readout and #view= links, hover tips.
import * as THREE from "three";
import { S, ENV, $, typing, objects, shownObject, emit, objName, givesOf, itemName, local } from "./state.js";
import { camera, canvas, grid, scene } from "./core.js";
import { localBox, pick, clickPick } from "./scene.js";
import { applyEnv, hourText } from "./lighting.js";
import { load, select } from "./shell.js";
import { rightLook } from "./rightlook.js";
import * as keymap from "./keymap.js";

export const cam = { yaw: 0, pitch: -0.35 };
export const keys = new Set();      // (Shift held: faster)
// the fly keys held: code → its command (../keymap.js: the user's own keys, W A S D Space C by default)
export const flying = new Map();
const FLY = ["flyForward", "flyBack", "flyLeft", "flyRight", "flyUp", "flyDown"];
const flies = (id) => { for (const v of flying.values()) if (v === id) return true; return false; };

// A plain first-person fly camera (MAKER.md section 7). Hold the left button in the view and
// move the mouse to look (the camera turns in place); a left click without a drag still picks. W A S D fly where the
// camera looks, in full 3D (look down and press W: straight to that spot), Space / C straight up and down, Shift x3,
// at a steady speed in metres per second whatever the frame rate or the distance. The wheel steps forward and back
// along the view, unless a piece is held (the editing tools' raise / lower). No orbit, no panning. In the status bar: FOV and
// Speed sliders and a Recenter button (key H): back to the start view, at eye height at the area's arrival point with
// a level horizon.
const WHEEL_STEP = 2;        // m per wheel notch
const EYE = 1.6;             // m above the arrival point
const LOOK = 0.0025;         // radians per screen pixel (a 1000 px drag turns about 145 degrees)
const clampFov = (v) => Math.min(100, Math.max(40, Math.round(+v) || 70));
const clampSpeed = (v) => Math.min(30, Math.max(1, Math.round(+v) || 6));
let fov = clampFov(local.get("maker.fov", 70));
let speed = clampSpeed(local.get("maker.speed", 6));   // m/s
let wheelLeft = 0;           // metres still to go from wheel notches (spent over ~100 ms)
let home = null;             // {pos, yaw, pitch}: the start view, for Recenter
const held = () => !!(window.editor && window.editor.maker && window.editor.maker.held);
const fwd = (yaw, pitch) => new THREE.Vector3(0, 0, -1).applyEuler(new THREE.Euler(pitch, yaw, 0, "YXZ"));
export function look(dx, dy) {   // (screen pixels)
  cam.yaw -= dx * LOOK;
  cam.pitch = Math.max(-1.55, Math.min(1.55, cam.pitch - dy * LOOK));
}
export function step(n) { wheelLeft += n * WHEEL_STEP; }   // (n > 0 forward)
// the editing tools' action layer (edit/input.js): "look" {dx, dy} and "step" {n} drive this camera from any binding (a gamepad
// later); taken only in Maker. Returns off, or null while there is no action layer.
let actionsOff = null;
export function bindActions(input) {
  if (actionsOff || !input || typeof input.on !== "function") return actionsOff;
  const a = input.on("look", (d) => { if (!d) return false; look(+d.dx || 0, +d.dy || 0); return true; });
  const b = input.on("step", (d) => { if (!d || !+d.n) return false; step(Math.sign(+d.n) * Math.min(5, Math.abs(+d.n))); return true; });
  actionsOff = () => { a(); b(); actionsOff = null; };
  return actionsOff;
}
export function stopEasing() { wheelLeft = 0; }
export function recenter() {
  if (!home) return false;
  stopEasing();
  camera.position.copy(home.pos);
  cam.yaw = home.yaw; cam.pitch = home.pitch;
  camera.rotation.set(cam.pitch, cam.yaw, 0);
  return true;
}
export const fovOf = () => fov;
export const speedOf = () => speed;
export function setFov(deg) {
  fov = clampFov(deg);
  local.set("maker.fov", fov);
  paintCam();
}
export function setSpeed(mps) {
  speed = clampSpeed(mps);
  local.set("maker.speed", speed);
  paintCam();
}
// FOV and Speed are sliders in the Maker toolbar's Camera drop-down (maker/camtools.js: ids fovrange / fovtxt /
// speedrange / speedtxt); the slider's filled part is its --p
export function paintCam() {
  for (const [id, v, txt] of [["fov", fov, fov + "\u00b0"], ["speed", speed, speed + " m/s"]]) {
    const r = $(id + "range");
    if (r) { if (+r.value !== v) r.value = v; r.style.setProperty("--p", ((v - r.min) / (r.max - r.min) * 100).toFixed(1) + "%"); }
    const t = $(id + "txt"); if (t) t.textContent = txt;
  }
}
// where the area starts: its first arrival point (not an in-air, underwater or minigame one), facing the way Link does
function arrival() {
  const ok = (a) => a.type === "StartPos" && Array.isArray(a.p) && !/_Air|UnderWater|MiniGame|DreamWorld/i.test(a.label || "");
  const a = S.list.find(ok) || S.list.find((x) => x.type === "StartPos");
  if (!a) return null;
  const r = a.r || [0, 0, 0];
  const f = new THREE.Vector3(0, 0, 1).applyQuaternion(new THREE.Quaternion().setFromEuler(new THREE.Euler(r[0], r[1], r[2], "ZYX")));
  return { p: new THREE.Vector3(...a.p), yaw: Math.atan2(-f.x, -f.z) };
}

// `keep`: the camera stays where it is (the same place seen at the other age); the grid's height and the Home view are still the new set's
export function placeCamera({ keep = false } = {}) {
  const was = keep ? { pos: camera.position.clone(), yaw: cam.yaw, pitch: cam.pitch } : null;
  placeFresh();
  if (was) { stopEasing(); camera.position.copy(was.pos); cam.yaw = was.yaw; cam.pitch = was.pitch; camera.rotation.set(cam.pitch, cam.yaw, 0); }
}
function placeFresh() {
  const all = S.list;
  const list = all.filter((a) => a.role !== "Scenery" && a.role !== "Logic");
  const use = list.length ? list : all;
  const c = new THREE.Vector3();
  for (const a of use) c.add(new THREE.Vector3(...a.p));
  c.divideScalar(Math.max(1, use.length));
  const box = new THREE.Box3().setFromPoints(use.map((a) => new THREE.Vector3(...a.p)));
  const size = Math.max(20, use.length ? box.getSize(new THREE.Vector3()).length() * 0.45 : 20);
  stopEasing();
  grid.position.y = use.length ? Math.floor(box.min.y) : 0;
  const st = arrival();
  if (st) {   // (the start view: a few steps behind the arrival point at eye height, a level horizon, looking where Link looks)
    const pos = st.p.clone().addScaledVector(fwd(st.yaw, 0), -3);
    pos.y = st.p.y + EYE;
    home = { pos, yaw: st.yaw, pitch: 0 };
  } else home = null;
  if (home) { recenter(); return; }
  cam.yaw = 0; cam.pitch = -0.85;   // (no arrival point: an overview from above and south, looking north into the area)
  camera.position.set(c.x, c.y + size * 0.9, c.z + size * 0.8);
  home = { pos: camera.position.clone(), yaw: cam.yaw, pitch: cam.pitch };
}
// the camera readout: area, set, position, facing; editor.view(that text) or #view=<that text> puts the camera back there
const deg = (r) => ((r * 180 / Math.PI) % 360 + 540) % 360 - 180;
export function camText() {
  const p = camera.position;
  return `${S.area} ${S.set} x ${p.x.toFixed(2)} y ${p.y.toFixed(2)} z ${p.z.toFixed(2)} yaw ${deg(cam.yaw).toFixed(1)} pitch ${deg(cam.pitch).toFixed(1)} hour ${ENV.hour.toFixed(2)}`;
}
let camShown = "";
export function showCamPos() {
  if (!S.area) return;
  const s = camText();
  if (s !== camShown) { const e = $("campostext"); if (e) e.textContent = s; camShown = s; }
}
export async function view(text) {
  const m = String(text).match(/(\S+)\s+(\S+)\s+x\s+(-?[\d.]+)\s+y\s+(-?[\d.]+)\s+z\s+(-?[\d.]+)\s+yaw\s+(-?[\d.]+)\s+pitch\s+(-?[\d.]+)(?:\s+hour\s+([\d.]+))?/);
  if (!m) throw new Error("expected: <area> <set> x .. y .. z .. yaw .. pitch ..");
  if (m[1] !== S.area || m[2] !== S.set) await load(m[1], m[2]);
  stopEasing();
  camera.position.set(+m[3], +m[4], +m[5]);
  cam.yaw = +m[6] * Math.PI / 180; cam.pitch = +m[7] * Math.PI / 180;
  if (m[8] !== undefined) {
    ENV.hour = +m[8];
    const h = $("hour"); if (h) h.value = ENV.hour;
    const t = $("hourtxt"); if (t) t.textContent = hourText(ENV.hour);
    applyEnv();
  }
}
// put an object (or a hash) in front of the camera, keeping the camera's facing
export function frame(a) {
  if (typeof a === "string") a = objects.get(a);
  if (!a) return;
  a = shownObject(a);
  const { s } = localBox(a);
  const r = Math.max(2, s.clone().multiply(new THREE.Vector3(...a.s)).length());
  const dir = new THREE.Vector3(0, 0, -1).applyEuler(new THREE.Euler(cam.pitch, cam.yaw, 0, "YXZ"));
  stopEasing();
  camera.position.copy(new THREE.Vector3(...a.p).addScaledVector(dir, -r * 2.2));
}

// a level's own pieces in view (rough edge 5: a level opened from the Level menu left the camera at the area's start,
// far from its pieces): the pieces it adds or moves in the area open now. The camera comes from where it is, facing
// them, 6 m over their floor (else a little over eye height), far enough back for all of them; when the area's walls
// or a gate stand between (a view from above sat inside a corridor's ceiling, one from the doorway behind the room's
// bars), it turns round them (eight ways, lower, nearer) to the first spot with a clear line to them. Nothing when the level has no piece here.
const sight = new THREE.Raycaster();
function clearLine(from, to) {
  const d = to.clone().sub(from), n = d.length();
  sight.set(from, d.normalize());
  sight.far = n;
  for (const hit of sight.intersectObject(scene, true)) {
    const o = hit.object, m = Array.isArray(o.material) ? o.material[0] : o.material;
    if (!o.isMesh || !o.visible || !o.layers.isEnabled(0) || (m && m.transparent && m.opacity < 0.5)) continue;
    return false;
  }
  return true;
}
export function frameLevel() {
  const mine = objects.all().filter((a) => { const o = S.orig.get(a.hash); return Array.isArray(a.p) && (!o || String(o.p) !== String(a.p)); });
  if (!mine.length) return false;
  const ps = mine.map((a) => new THREE.Vector3(...shownObject(a).p));
  const c = ps.reduce((s, p) => s.add(p), new THREE.Vector3()).divideScalar(ps.length);
  const floor = Math.min(...ps.map((p) => p.y)), eye = new THREE.Vector3(c.x, floor + 1.5, c.z);
  const r = Math.max(3, ...ps.map((p) => Math.hypot(p.x - c.x, p.z - c.z)));
  const from = camera.position, dx = c.x - from.x, dz = c.z - from.z;
  const yaw0 = Math.hypot(dx, dz) > 0.5 ? Math.atan2(-dx, -dz) : cam.yaw;
  const at = (yaw, back, up) => new THREE.Vector3(c.x + Math.sin(yaw) * back, floor + up, c.z + Math.cos(yaw) * back);
  let best = null;
  try {
    for (const [back, up] of [[r * 1.3 + 3, 6], [r * 1.3 + 3, 2.5], [r * 0.8 + 2, 2.5]]) {
      for (const turn of [0, 1, -1, 2, -2, 3, -3, 4]) {
        const yaw = yaw0 + turn * Math.PI / 4, p = at(yaw, back, up);
        if (clearLine(eye, p)) { best = { yaw, p }; break; }
      }
      if (best) break;
    }
  } catch (e) { best = null; }
  if (!best) best = { yaw: yaw0, p: at(yaw0, r * 1.3 + 3, 2.5) };
  cam.yaw = best.yaw;
  cam.pitch = -Math.atan2(best.p.y - eye.y + 1, best.p.distanceTo(eye));
  stopEasing();
  camera.position.copy(best.p);
  camera.rotation.set(cam.pitch, cam.yaw, 0);
  return true;
}

// ---------- mouse and keys ----------
let drag = null, hoverAt = null, lastHover = null;
export function bindInput() {
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  canvas.addEventListener("mousedown", (e) => {
    drag = { x: e.clientX, y: e.clientY, b: e.button, moved: 0 };
    // (no autoscroll; and no text selection started from the view: a reported bug, 2026-11-17: a drag that highlighted text and left
    // the editor kept the camera moving across the map. A press on the view never highlights the panels' words)
    e.preventDefault();
    canvas.focus();
  });
  // RIGHT-DRAG LOOKS, and a look always ends, also when the mouse leaves the editor: rightlook.js
  seeing = rightLook(canvas, look, window, (e) => keymap.mouseIs("mLook", e, "drag"));   // (the user's Look gesture: Right-Drag by default)
  addEventListener("mouseup", (e) => {
    if (seeing.takeLooked()) { drag = null; return; }   // (a look, not a click)
    // (Select: the user's click, keymap.js mSelect, a plain left click by default)
    if (drag && drag.b === e.button && drag.moved < 4 && e.target === canvas && S.mode === "view" && keymap.mouseIs("mSelect", e, "click")) {
      // (a click again on the same spot: the next piece behind what it selected, scene.js clickPick; the tip says so)
      const c = clickPick(e.clientX, e.clientY, e.detail || 1, [...S.selection]);
      select(c.hash ? [c.hash] : [], "view");
      pickTip(e, c);
    }
    drag = null;
  });
  addEventListener("mousemove", (e) => {
    if (drag && e.buttons === 0) drag = null;   // (its mouse-up went elsewhere)
    if (drag) drag.moved += Math.abs(e.movementX) + Math.abs(e.movementY);
    hoverAt = e.target === canvas && !drag ? e : false;   // (false: off the view, the tip goes)
    // (at once: frames are drawn only when something changes, so a tip left by the mouse could stay up)
    if (hoverAt === false) { const tip = $("hover"); if (tip && !tip.hidden) tip.hidden = true; }
  });
  canvas.addEventListener("wheel", (e) => {
    const taken = e.defaultPrevented;   // (an earlier handler used it)
    e.preventDefault();
    const n = -Math.sign(e.deltaY);   // (a piece held: the wheel is the editing tools' raise / lower)
    // CTRL+WHEEL ZOOMS, ALSO WITH A PIECE HELD (a design decision, 2026-11-16: to see more while lining up a large piece such as a cliff): the camera steps back or forward; "zm:wheel-zoom" tells a held piece to stay put
    // (the user's wheels, keymap.js: Forward / back the Wheel, Zoom Ctrl+Wheel; the Keybinds window)
    const c = keymap.wheelCmd(e, ["mForward", "mZoom"]);
    const zoom = !!c && c.id === "mZoom";
    // RIGHT BUTTON HELD + WHEEL: FORWARD AND BACK, ALSO WITH A PIECE HELD (a design decision, 2026-11-17: moving fast without holding Ctrl): the right button down in the view and the wheel turned, the camera steps, the piece stays put. Its release
    // is no menu (edit/input.js)
    const rmb = !!(seeing && seeing.pressed) && !e.altKey && !e.shiftKey;
    if (n && (zoom || rmb || (!!c && !taken && !held()))) { step(n); dispatchEvent(new CustomEvent("zm:wheel-zoom")); }
  }, { passive: false });
  addEventListener("keydown", (e) => {
    if (typing()) return;
    if (keymap.holdsOfKey(e.key).includes("hFaster")) { keys.add("faster"); return; }   // (the Faster hold: Shift by default, keymap.js)
    // (the user's keys: ../keymap.js, the Keybinds window)
    const fly = keymap.match(e, FLY);
    if (fly) { if (!flying.has(e.code)) keymap.did(fly); flying.set(e.code, fly); e.preventDefault(); return; }
    const c = keymap.match(e, ["recenter", "frame", "roomPrev", "roomNext", "play"]);
    if (c) {
      if (c === "recenter" || c === "play") e.preventDefault();
      if (e.repeat) return;
      keymap.did(c);
      if (c === "recenter") recenter();
      else if (c === "frame") { if (S.sel) frame(S.sel); }
      else if (c === "roomPrev" || c === "roomNext") { if (S.data) import("./lens.js").then((m) => m.stepRoom(c === "roomPrev" ? -1 : 1)); }
      else if (c === "play") { const pb = $("playbtn"); if (pb && !pb.disabled) import("./play.js").then((m) => m.playKey(pb)); }   // (asks first: play.js playKey)
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
    if (e.code === "Escape" && S.mode === "view") select([], "view");
  });
  addEventListener("keyup", (e) => { keys.delete(e.code); flying.delete(e.code); if (keymap.holdsOfKey(e.key).includes("hFaster") || !keymap.holding("hFaster", e)) keys.delete("faster"); });
  // (nothing stays held when the window loses focus or the tab is hidden: keys, the fly button, a look)
  const letGo = () => { keys.clear(); flying.clear(); drag = null; seeing.stop(); seeing.forget(); stopEasing(); };
  addEventListener("blur", letGo);
  document.addEventListener("visibilitychange", () => { if (document.hidden) letGo(); });
}
let seeing = null;   // (the right-drag look: rightlook.js)
export { LOOK_PX } from "./rightlook.js";

// A CUTSCENE PREVIEW (edit/cutstudio.js) drives the camera while it plays: driveCamera(fn), fn(dt) → true while it has the camera this frame (it sets the
// position, the turn and the field of view itself); driveCamera(null) gives it back, and the fly camera's own view and FOV come back with the next frame
let driver = null;
export function driveCamera(fn) { driver = typeof fn === "function" ? fn : null; }
export function moveCamera(dt) {
  if (driver && driver(dt)) return;
  if (camera.fov !== fov) { camera.fov = fov; camera.updateProjectionMatrix(); }
  const v = new THREE.Vector3();
  if (!typing()) {   // (W / S where the camera looks, in 3D; A / D sideways on the level; Space / C straight up and down)
    const f = fwd(cam.yaw, cam.pitch), rt = new THREE.Vector3(Math.cos(cam.yaw), 0, -Math.sin(cam.yaw));
    if (flies("flyForward")) v.add(f);
    if (flies("flyBack")) v.sub(f);
    if (flies("flyRight")) v.add(rt);
    if (flies("flyLeft")) v.sub(rt);
    if (flies("flyUp")) v.y += 1;
    if (flies("flyDown")) v.y -= 1;
  }
  if (v.lengthSq()) camera.position.addScaledVector(v.normalize(), speed * dt * (keys.has("faster") ? 3 : 1));
  if (wheelLeft) {   // (the wheel's steps, eased over about 100 ms)
    const d = Math.abs(wheelLeft) < 0.01 ? wheelLeft : wheelLeft * (1 - Math.exp(-dt * 25));
    camera.position.addScaledVector(fwd(cam.yaw, cam.pitch), d);
    wheelLeft -= d;
  }
  camera.rotation.set(cam.pitch, cam.yaw, 0);
}

// after a click: what more lies behind it ("click again: behind it"), or which one of the pile a click again picked
function pickTip(e, c) {
  const tip = $("hover"), a = c.hash && objects.get(c.hash);
  if (!tip || !a || c.of < 2 || held()) return;
  const nm = objName(a) || a.label;
  tip.textContent = c.stepped || c.n > 1 ? `${nm} · ${c.n} of ${c.of} here · click again for the next one` : `${nm} · click again to pick what's behind it`;
  tip.hidden = false;
  const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, wd = tip.offsetWidth;
  tip.style.left = (x + 14 + wd > r.width - 8 ? Math.max(4, x - 14 - wd) : x + 14) + "px";
  tip.style.top = e.clientY - r.top + 10 + "px";
  hoverAt = null;   // (kept until the mouse moves)
}
// the tip under the mouse: picked again only when the mouse moved over the view
export function hover() {
  const tip = $("hover");
  if (!tip) return;
  if (hoverAt === null) return;   // (no move since the last frame)
  const e = hoverAt;
  hoverAt = null;
  const h = e && S.data ? pick(e) : null;
  if (h !== lastHover) emit("hover:changed", { hash: h });
  lastHover = h;
  const a = h && objects.get(h);
  if (!a || held()) { tip.hidden = true; return; }   // (none while a piece is being placed: it is in the way)
  const r = canvas.getBoundingClientRect();
  // (the plain name only, no file names)
  const nm = objName(a), gv = givesOf(a);
  tip.textContent = (nm || a.label) + (gv && nm ? ` · gives ${itemName(gv)}` : "");
  tip.hidden = false;
  // (kept inside the view: on the mouse's left near the right edge)
  const x = e.clientX - r.left, wd = tip.offsetWidth;
  tip.style.left = (x + 14 + wd > r.width - 8 ? Math.max(4, x - 14 - wd) : x + 14) + "px";
  tip.style.top = e.clientY - r.top + 10 + "px";
}

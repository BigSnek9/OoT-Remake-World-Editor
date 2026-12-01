// Enemy guides in the view (MAKER.md 24): a placed enemy's guard range as a ring on the ground, its patrol path
// as a line, and its model drawn at its Size. Read from the placed object's own `settings` (the editing tools' enemy card writes
// it through the store, so undo / redo carry it), one block per object:
//   settings: {behaviour: "guard" | "patrol", range: m (guard: Link within this wakes it), path: [[x, y, z], ...]
//              (patrol: world points, the first where it starts), closed: bool (a loop, else back and forth),
//              size: x (1 = the game's own; scene.js actorMatrix multiplies the drawn scale by it, 0.1 to 10)}
// The editing tools keep an enemy's settings in their store (editor.changes.tuneOf(hash): {behaviour, range, near, ...}, the server's
// "tune" values); those are read first, the object's own `settings` block after. Patrol paths from the store are drawn
// by the editing tools' rails.js, so only a `settings.path` is drawn here.
//   near (MAKER 27, the server's "When Link comes near"): appears when Link is within `near` m. The build makes a square
//   zone round the enemy, `near` m each way (2 x near wide: a square zone, not a circle), so the view draws
//   that square, dashed, in the near blue (UI_DESIGN.md 2.6), on the ground (a circle once the server's
//   appears.circle.shape is "round": the editing tools' changes.nearShape). Drawn while the store says
//   appears = "near" (or a `near` value with no `appears`).
// Only what is there is drawn: a guard with no range, or a path of fewer than 2 points, draws nothing. The ring follows
// the ground under it (terrain heightAt; else the enemy's own height) and moves with the enemy while it is dragged. The
// guides are overlays (never in the game look's shadows or post), brighter on the selected enemy.
//   initGuides() once; tickGuides() each frame (main.js); guideOf(hash) → the guide's group or null (tests)
import * as THREE from "three";
import { S, on, shownObject } from "./state.js";
import { scene, asOverlay } from "./core.js";
import { heightAt } from "./terrain.js";
import { editorRef } from "./editorref.js";
import { visual, onVisual } from "./visuals.js";

const LIFT = 0.08;          // m above the ground (no z-fight with it)
const SEGS = 72;            // ring segments
const COLOR = { guard: 0xffb347, patrol: 0x9cc2ff, near: 0x6fa8ff };
const DASH = 0.9, GAP = 0.55;   // m: the near zone's dashes
const live = new Map();     // hash -> {key, group}
let root = null, want = new Set();

// the settings block of an object, when it has something to draw
// the editing tools' stored values for a piece ({} when none or no store)
function tuneOf(h) {
  const ch = editorRef.changes;
  if (!ch || typeof ch.tuneOf !== "function") return {};
  try { return ch.tuneOf(h) || {}; } catch (e) { return {}; }
}
function settingsOf(a) {
  if (!a) return null;
  const own = a.settings && typeof a.settings === "object" ? a.settings : {};
  const s = { ...own, ...tuneOf(a.hash) };
  const ring = s.behaviour !== "patrol" && Number.isFinite(+s.range) && +s.range > 0 ? Math.min(+s.range, 200) : 0;
  const path = s.behaviour !== "guard" && Array.isArray(own.path)
    ? own.path.filter((q) => Array.isArray(q) && q.length === 3 && q.every(Number.isFinite)) : [];
  const nearOn = s.appears === "near" || (s.appears === undefined && s.near !== undefined);
  const near = nearOn && Number.isFinite(+s.near) && +s.near > 0 ? Math.min(+s.near, 200) : 0;
  if (!ring && !near && path.length < 2) return null;
  // (a raised enemy: its zone lies on the floor below it, the editing tools' tune `floor`, server commit 3c64497)
  const floor = near && Number.isFinite(+s.floor) && a.p[1] - +s.floor > 0.5 ? +s.floor : null;
  return { ring, near, floor, path: path.length >= 2 ? path : null, closed: !!own.closed };
}
// the scale a Size setting gives (scene.js actorMatrix)
export function sizeOf(a) {
  const k = a && a.settings && +a.settings.size;
  return Number.isFinite(k) && k > 0 ? Math.max(0.1, Math.min(10, k)) : 1;
}

const ground = (x, z, y) => { const h = heightAt(x, z, y + 1); return h == null || Math.abs(h - y) > 4 ? y : h; };
const mat = (color, on) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity: on ? 0.95 : 0.6,
  depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4, toneMapped: false, fog: false });   // (an overlay: its own colour in every look; the game look's fog colour is in HDR units)

// a flat band round (cx, cy, cz), radius r, laid on the ground point by point
function ringMesh(cx, cy, cz, r, on) {
  const w = Math.max(0.06, Math.min(0.25, r * 0.02)) * (on ? 1.6 : 1);
  const pos = [], idx = [];
  for (let i = 0; i <= SEGS; i++) {
    const t = (i / SEGS) * Math.PI * 2, c = Math.cos(t), s = Math.sin(t);
    for (const rr of [r - w / 2, r + w / 2]) {
      const x = cx + c * rr, z = cz + s * rr;
      pos.push(x, ground(x, z, cy) + LIFT, z);
    }
    if (i) { const a = 2 * (i - 1); idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  return new THREE.Mesh(g, mat(COLOR.guard, on));
}
// the near zone: a dashed band round (cx, cz) laid on the ground point by point: a square `half` m each way (the build's
// box), or a circle of radius `half` when the server's appears.circle.shape is "round" (the editing tools' changes.nearShape)
function zoneMesh(cx, cy, cz, half, on, round = false) {
  const w = Math.max(0.08, Math.min(0.3, half * 0.02)) * (on ? 1.6 : 1);
  const corners = round ? Array.from({ length: 96 }, (_, i) => { const t = (i / 96) * Math.PI * 2; return [cx + Math.cos(t) * half, cz + Math.sin(t) * half]; })
    : [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, z]) => [cx + x * half, cz + z * half]);
  const pos = [], idx = [];
  const quad = (ax, az, bx, bz, nx, nz) => {
    const n = pos.length / 3;
    for (const [x, z] of [[ax + nx, az + nz], [ax - nx, az - nz], [bx + nx, bz + nz], [bx - nx, bz - nz]]) pos.push(x, ground(x, z, cy) + LIFT, z);
    idx.push(n, n + 1, n + 2, n + 1, n + 3, n + 2);
  };
  // dashes along the outline, the pattern carried on round the corners, each cut into 1 m pieces so it follows the ground
  let along = 0;
  for (let i = 0; i < corners.length; i++) {
    const [ax, az] = corners[i], [bx, bz] = corners[(i + 1) % corners.length];
    const len = Math.hypot(bx - ax, bz - az);
    if (!(len > 1e-9)) continue;
    const ux = (bx - ax) / len, uz = (bz - az) / len, nx = -uz * w / 2, nz = ux * w / 2;
    for (let u = 0; u < len - 1e-9;) {
      const ph = (along + u) % (DASH + GAP);
      if (ph >= DASH) { u = Math.min(len, u + (DASH + GAP - ph) + 1e-9); continue; }
      const v = Math.min(len, u + Math.min(1, DASH - ph));
      quad(ax + ux * u, az + uz * u, ax + ux * v, az + uz * v, nx, nz);
      u = v + 1e-9;
    }
    along += len;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  return new THREE.Mesh(g, mat(COLOR.near, on));
}
// a flat band through the points (and back to the first when closed), with a dot at each point
function pathMesh(pts, closed, on) {
  const w = on ? 0.22 : 0.14;
  const list = closed ? [...pts, pts[0]] : pts;
  const pos = [], idx = [];
  for (let i = 0; i + 1 < list.length; i++) {
    const [a, b] = [list[i], list[i + 1]];
    const dx = b[0] - a[0], dz = b[2] - a[2], len = Math.hypot(dx, dz) || 1;
    const nx = (-dz / len) * (w / 2), nz = (dx / len) * (w / 2);
    const n = pos.length / 3;
    pos.push(a[0] + nx, a[1] + LIFT, a[2] + nz, a[0] - nx, a[1] + LIFT, a[2] - nz,
      b[0] + nx, b[1] + LIFT, b[2] + nz, b[0] - nx, b[1] + LIFT, b[2] - nz);
    idx.push(n, n + 1, n + 2, n + 1, n + 3, n + 2);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  const group = new THREE.Group();
  const m = mat(COLOR.patrol, on);
  group.add(new THREE.Mesh(g, m));
  const dot = new THREE.CircleGeometry(on ? 0.3 : 0.22, 20).rotateX(-Math.PI / 2);
  for (const p of pts) { const d = new THREE.Mesh(dot, m); d.position.set(p[0], p[1] + LIFT, p[2]); group.add(d); }
  return group;
}

function dispose(group) {
  const seen = new Set();
  group.traverse((o) => {
    if (o.geometry && !seen.has(o.geometry)) { seen.add(o.geometry); o.geometry.dispose(); }
    if (o.material && !seen.has(o.material)) { seen.add(o.material); o.material.dispose(); }
  });
  group.removeFromParent();
}
function drop(h) { const g = live.get(h); if (g) { dispose(g.group); live.delete(h); } }

// which objects have guides (asked again when objects change or an area loads)
function index() {
  want = new Set();
  const ch = editorRef.changes;
  for (const a of S.objs.values()) if (a.settings || (ch && /^Enemy_/.test(a.type || ""))) want.add(a.hash);
  for (const h of [...live.keys()]) if (!want.has(h)) drop(h);
}
// each frame: a guide is made again only when its enemy moved, its settings changed or the selection did
export function tickGuides() {
  if (!root || !want.size || !root.visible) return;   // (Visual Helpers: Enemy ranges off; brought up to date when it is back on)
  for (const h of want) {
    const base = S.objs.get(h);
    const a = base && shownObject(base);   // (a drag's preview position too)
    const s = a && settingsOf(a);
    if (!s) { drop(h); continue; }
    const on = S.selection.includes(h);
    const ch = editorRef.changes, round = !!(s.near && ch && ch.nearShape && ch.nearShape(h) === "round");
    const key = JSON.stringify([a.p, s, on, round]);
    const g = live.get(h);
    if (g && g.key === key) continue;
    if (g) dispose(g.group);
    const group = new THREE.Group();
    group.name = "guide:" + h;
    if (s.ring) group.add(ringMesh(a.p[0], a.p[1], a.p[2], s.ring, on));
    if (s.near) group.add(zoneMesh(a.p[0], s.floor !== null ? s.floor : a.p[1], a.p[2], s.near, on, round));
    if (s.path) group.add(pathMesh(s.path, s.closed, on));
    asOverlay(group);
    group.renderOrder = 3;
    root.add(group);
    live.set(h, { key, group });
  }
}
export function initGuides() {
  if (root) return;
  root = new THREE.Group();
  root.name = "guides";
  root.visible = visual("ranges");
  onVisual((id, v) => { if (id === "ranges") root.visible = v; });
  scene.add(root);
  on("objects:changed", index);
  on("layout:loaded", () => { for (const h of [...live.keys()]) drop(h); index(); });
  on("changes:attached", index);   // (the editing tools' store came: its enemies are looked at too)
  index();
}
export const guideOf = (h) => { const g = live.get(h); return g ? g.group : null; };

// THE HOVER GIZMO (a design decision, 2026-11-17: to help line pastes up): a toggle on the toolbar (toolbar.js, after Follow
// Ground; on or off kept in this browser). On, the spot under the mouse (scene.js groundAt: the same spot a paste lands on, edit/several.js)
// shows a faint ring lying on that surface and the move gizmo's three arrows (X red, Y green, Z blue, as TransformControls draws them), the
// same size on screen at any distance. Only a guide: it takes no clicks, never shows while a button is held (a look, a drag), off the view,
// with no map, or outside the plain view mode (placing and grabbing show their own piece).
import * as THREE from "three";
import { S, local } from "../state.js";
import { scene, camera, canvas, OVERLAY } from "../core.js";
import { groundAt } from "../scene.js";
import { gizmoSize, onGizmoSize } from "../gizmosize.js";

const KEY = "hoverGizmo";
let on = local.get(KEY, false) === true;
let group = null, ring = null, lastXY = null;
// (the mouse's spot, kept in place: no object per move)
let mx = 0, my = 0, has = false, frame = 0, rayAt = -1e9, rayMs = 0, doneX = NaN, doneY = NaN, rays = 0;
const listeners = new Set();

export const gizmoOn = () => on;
export function onGizmo(fn) { listeners.add(fn); return () => listeners.delete(fn); }
export function setGizmo(v) {
  on = !!v;
  local.set(KEY, on);
  if (!on) hide();
  else if (lastXY) update(lastXY.x, lastXY.y);
  for (const fn of listeners) { try { fn(on); } catch (e) { /* */ } }
}

const mat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthTest: false, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });
// one arrow along +Y of its own frame: a thin shaft and a cone (TransformControls' translate arrows)
function arrow(color) {
  const g = new THREE.Group();
  const m = mat(color, 0.9);
  const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.8, 6), m);
  shaft.position.y = 0.4;
  const head = new THREE.Mesh(new THREE.ConeGeometry(0.05, 0.18, 12), m);
  head.position.y = 0.89;
  g.add(shaft, head);
  return g;
}
function build() {
  group = new THREE.Group();
  group.name = "hover-gizmo";
  const x = arrow(0xff4d4d); x.rotation.z = -Math.PI / 2;
  const y = arrow(0x5ce65c);
  const z = arrow(0x4d8dff); z.rotation.x = Math.PI / 2;
  const dot = new THREE.Mesh(new THREE.SphereGeometry(0.035, 12, 8), mat(0xffffff, 0.9));
  // the ring lies on the surface (its normal), the arrows stay on the world's axes like the move gizmo's
  ring = new THREE.Group();
  const band = new THREE.Mesh(new THREE.RingGeometry(0.3, 0.335, 48), mat(0xffffff, 0.35));
  const halo = new THREE.Mesh(new THREE.RingGeometry(0.335, 0.37, 48), mat(0x000000, 0.18));
  band.rotation.x = halo.rotation.x = -Math.PI / 2;
  ring.add(band, halo);
  group.add(ring, x, y, z, dot);
  group.traverse((o) => { o.renderOrder = 999; o.raycast = () => {}; o.layers.set(OVERLAY); });      // (drawn over the lit frame, as the other guides: core.js OVERLAY)
  group.visible = false;
  scene.add(group);
}
function hide() { if (group) group.visible = false; }

const UP = new THREE.Vector3(0, 1, 0), N = new THREE.Vector3(), P = new THREE.Vector3();
function update(x, y) {
  if (!on || !S.area || (S.mode && S.mode !== "view")) { hide(); return; }
  let hit = null;
  try { hit = groundAt(x, y); } catch (e) { hit = null; }
  if (!hit) { hide(); return; }
  if (!group) build();
  P.fromArray(hit.point);
  group.position.copy(P);
  N.fromArray(hit.normal || [0, 1, 0]).normalize();
  ring.quaternion.setFromUnitVectors(UP, N);
  ring.position.copy(N).multiplyScalar(0.02);      // (just off the surface)
  // the same size on screen at any distance (as TransformControls sizes itself)
  const s = P.distanceTo(camera.position) * Math.tan((camera.fov * Math.PI) / 360) * 0.2;
  group.scale.setScalar(Math.max(0.05, s) * gizmoSize());      // (the user's Gizmo size: gizmosize.js)
  group.visible = true;
}

// FOLLOWS THE MOUSE AT THE FRAME (a reported bug, 2026-11-18: the gizmo lagged and jittered as the mouse moved
// over the ground, and should update at least 30 times a second; it was one ray 40 ms after a move, so at most 25 a second and always behind). Now the ray is cast at the
// next frame, for where the mouse is then: every frame while a ray is cheap, and at most every 33 ms (30 a second) while one costs more than 2 ms (a
// ray over Hyrule Field's big scenery is about 3 ms: tasks/PERF_FINDINGS.md proposal 1). No ray while the mouse hasn't moved.
const SLOW_MS = 2, SLOW_GAP = 33;
function tick(now) {
  frame = 0;
  if (!on || !has) return;
  if (mx === doneX && my === doneY) return;
  if (rayMs > SLOW_MS && now - rayAt < SLOW_GAP) { frame = requestAnimationFrame(tick); return; }      // (a slow ray: wait for its turn)
  const t0 = performance.now();
  doneX = mx; doneY = my;
  update(mx, my); rays++;
  rayAt = now; rayMs = performance.now() - t0;
}
export function initHoverGizmo() {
  onGizmoSize(() => { if (on && has && group && group.visible) update(mx, my); });
  canvas.addEventListener("pointermove", (e) => {
    mx = e.clientX; my = e.clientY; has = true;
    lastXY = lastXY || { x: 0, y: 0 };
    lastXY.x = mx; lastXY.y = my;      // (setGizmo's: the same object, filled again)
    if (!on) return;
    if (e.buttons) { hide(); doneX = NaN; return; }      // (a look or a drag: the camera or a piece is moving)
    if (!frame) frame = requestAnimationFrame(tick);
  });
  canvas.addEventListener("pointerleave", () => { lastXY = null; has = false; doneX = NaN; if (frame) { cancelAnimationFrame(frame); frame = 0; } hide(); });
  canvas.addEventListener("pointerdown", hide);
  // (the wheel moves the camera: the same spot on the screen is another spot on the ground, so asked again once the zoom has eased)
  canvas.addEventListener("wheel", () => { if (on && has) setTimeout(() => { if (has) { doneX = NaN; if (!frame) frame = requestAnimationFrame(tick); } }, 60); }, { passive: true });
}
export const _test = { update, tick, get group() { return group; }, get rayMs() { return rayMs; }, get rays() { return rays; } };

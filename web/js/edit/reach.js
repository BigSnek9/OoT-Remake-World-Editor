// Safer dragging (MAKER.md section 17): where a placed or dragged piece may go under the mouse.
// - never more than REACH (30 m) from the camera: a ground point further out is pulled back along the pointer ray;
// - never at the horizon or in the sky: a ray that misses (or is pulled back) puts the piece on the ground under that
//   point (the terrain's height map; else the last ground height seen, where the ray crosses it);
// - never below the height map: a point under the terrain is lifted onto it (Follow ground on or off).
// One per editor (reachOf); the height map is the viewer's terrain tiles (`editor.scene.heightAt` when the viewer offers it,
// else the same 257 x 257 samples read from `S.terrainTiles`, as terrain.js heightAt does).
import * as THREE from "three";

export const REACH = 30;
// A big piece is held from further back (seen in testing, 2026-11-19: a 22 m cliff was not centred on the mouse: with the camera 56 m from
// the ground it sat 22 m short of the mouse, pulled back to REACH): its own reach is SIZE_REACH times its largest side, never under REACH nor
// over REACH_MAX. Worked out once when it is picked or grabbed (reachFor), handed to ground / onPlane / dragOnPlane / nearGround.
export const SIZE_REACH = 4, REACH_MAX = 250;
// box: [[lo x, y, z], [hi x, y, z]] in its own space (or a size [x, y, z]); scale: its [x, y, z] scale, or none
export function reachFor(box, scale = null) {
  if (!Array.isArray(box)) return REACH;
  const side = (i) => (Array.isArray(box[0]) ? Math.abs(box[1][i] - box[0][i]) : Math.abs(box[i])) * (scale ? Math.abs(scale[i]) || 1 : 1);
  const big = Math.max(side(0), side(1), side(2));
  return Number.isFinite(big) ? Math.min(REACH_MAX, Math.max(REACH, SIZE_REACH * big)) : REACH;
}
// A drag never jumps (a reported bug, 2026-11-12: a chest shot across the map while dragged with the camera low):
// one move of the mouse carries a dragged piece at most STEP (at least STEP_MIN m, else that part of its distance from
// the camera), and one drag at most TOTAL from where it started (at least TOTAL_MIN m, else that many times its
// distance from the camera at the start). Below GRAZE (the sine of the angle between the pointer ray and a level
// plane) the plane is edge-on: the drag goes sideways on an upright plane facing the camera instead.
export const STEP = 0.35, STEP_MIN = 1.5, TOTAL = 2.5, TOTAL_MIN = 6, GRAZE = Math.sin(7 * Math.PI / 180);
// Ground snap while dragging (a second report: a piece went under the map, far away): the ground under the
// mouse is taken only NEAR the drag, within max(NEAR_MIN m, NEAR x the distance from the camera) of where the drag's
// own plane meets the mouse, never a sky / far fallback, and never below the area's floor (its own lowest piece, less
// FLOOR_SLACK m) or under the terrain. Else the piece stays on its drag plane.
export const NEAR = 0.25, NEAR_MIN = 4, FLOOR_SLACK = 5;
const made = new WeakMap();

export function reachOf(editor) {
  if (!made.has(editor)) made.set(editor, createReach(editor));
  return made.get(editor);
}

function createReach(editor) {
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  let lastY = null;   // (the last ground height under the mouse: the floor for a ray that finds none)
  const far = (m = 0) => Math.min(Math.max(R.max, m || 0), 10000);   // (Infinity: tests with a far fake camera; m: a big piece's own reach, reachFor)
  const R = { max: REACH, ground, onPlane, floor, heightAt, rayAt, dragOnPlane, limit, near, nearGround, areaFloor, eye, get lastY() { return lastY; } };

  function three() { return editor.scene && editor.scene.three; }
  // the pointer ray at a screen point: {o, d} (d unit), or null with no camera
  function rayAt(x, y) {
    const t = three(), cam = t && t.camera, cv = t && t.canvas;
    if (!cam || !cv || !cv.getBoundingClientRect) return null;
    const r = cv.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, cam);
    const o = ray.ray.origin, d = ray.ray.direction;
    if (![o.x, o.y, o.z, d.x, d.y, d.z].every(Number.isFinite)) return null;   // (a camera not set up yet: a view of 0 x 0)
    return { o: o.clone(), d: d.clone() };
  }
  // the terrain's height under (x, z), or null where there is none (or it is hidden)
  function heightAt(x, z) {
    try { if (editor.scene && typeof editor.scene.heightAt === "function") return editor.scene.heightAt(x, z); } catch (e) { /* (below) */ }
    const S = editor.debug && editor.debug.S;
    if (!S || (S.terrain && S.terrain.visible === false)) return null;
    for (const t of S.terrainTiles || []) {
      if (!t || !t.H) continue;
      const c = (x - t.x0) / t.size * 256, r = (z - t.z0) / t.size * 256;
      if (!(c >= 0 && r >= 0 && c <= 256 && r <= 256)) continue;
      const c0 = Math.min(255, Math.floor(c)), r0 = Math.min(255, Math.floor(r)), fc = c - c0, fr = r - r0;
      const h = (rr, cc) => t.H[rr * 257 + cc], g = (rr, cc) => !t.G || t.G[rr * 257 + cc];   // (G: 0 on the game's own holes; terrain.js groundMask)
      const a = h(r0, c0), b = h(r0, c0 + 1), d = h(r0 + 1, c0), e = h(r0 + 1, c0 + 1);
      if (!(a > 0 && b > 0 && d > 0 && e > 0 && g(r0, c0) && g(r0, c0 + 1) && g(r0 + 1, c0) && g(r0 + 1, c0 + 1))) continue;   // (0: no ground)
      return (a * (1 - fc) + b * fc) * (1 - fr) + (d * (1 - fc) + e * fc) * fr;
    }
    return null;
  }
  // a point lifted onto the height map when it is under it (a new array; the same values when it is not)
  function floor(p) {
    if (!p) return p;
    const h = heightAt(p[0], p[2]);
    return h !== null && p[1] < h ? [p[0], h, p[2]] : p.slice();
  }
  // the ground under the mouse for placing or dragging: the viewer's groundAt, kept within reach and above the height map;
  // {point, normal, hash, clamped?} or null (no camera and no ground)
  // ON WHAT YOU BUILT (a design decision, 2026-11-24): a hit on an object placed in this mod (a placed room's
  // floor, a custom or captured object: grab.js placedHere's rule) is where the mouse is out to REACH_MAX, and is never lifted onto the height map (a room
  // built under the field is stood in, not on the grass over it). Measured before: with the camera 40 m up over a room, a pot's ghost sat 13 to 72 m from
  // the floor under the mouse, pulled back to REACH. The game's own far scenery keeps REACH (the horizon, MAKER 17).
  const ownHit = (hash) => {
    if (!hash || !editor.objects || !editor.objects.get) return false;
    const a = editor.objects.get(hash);
    return !!a && (!!a.added || (!!editor.objects.original && !editor.objects.original(hash)));
  };
  function ground(x, y, ignore = [], reach = 0) {
    let g = null;
    try { g = editor.scene && editor.scene.groundAt ? editor.scene.groundAt(x, y, ignore) : null; } catch (e) { g = null; }
    const own = !!(g && g.point && ownHit(g.hash));
    const rr = rayAt(x, y);
    if (!rr) return g && g.point ? { ...g, point: own ? g.point.slice() : floor(g.point) } : null;
    const { o, d } = rr;
    if (g && g.point && o.distanceTo(new THREE.Vector3(...g.point)) <= (own ? Math.max(REACH_MAX, R.max, reach || 0) : Math.max(R.max, reach || 0))) {
      const p = own ? g.point.slice() : floor(g.point);
      if (p[1] !== g.point[1]) return { point: p, normal: [0, 1, 0], hash: null, under: true };   // (it was under the terrain)
      lastY = p[1];
      return { ...g, point: p };
    }
    // missed, or too far: pulled back along the ray, then down (or up) onto the ground there
    const q = o.clone().addScaledVector(d, far(reach));
    const h = heightAt(q.x, q.z);
    if (h !== null) return { point: [q.x, h, q.z], normal: [0, 1, 0], hash: null, clamped: true };
    const ref = lastY !== null ? lastY : g && g.point ? g.point[1] : o.y - 1.7;
    if (Math.abs(d.y) > 1e-6) {   // (where the ray crosses the last ground height, when that is within reach)
      const t = (ref - o.y) / d.y;
      if (t > 0 && t <= far(reach)) return { point: [o.x + d.x * t, ref, o.z + d.z * t], normal: [0, 1, 0], hash: null, clamped: true };
    }
    return { point: [q.x, ref, q.z], normal: [0, 1, 0], hash: null, clamped: true };
  }
  // where the pointer ray meets the level plane at height h, within reach: further out (or toward the sky), the point
  // at reach along the ray, brought to that height; then never below the height map. null with no camera.
  function onPlane(x, y, h, reach = 0) {
    const rr = rayAt(x, y);
    if (!rr) return null;
    const { o, d } = rr;
    const t = Math.abs(d.y) > 1e-9 ? (h - o.y) / d.y : Infinity;
    let p;
    if (t > 0 && t <= far(reach)) p = [o.x + d.x * t, h, o.z + d.z * t];
    else { const q = o.clone().addScaledVector(d, far(reach)); p = [q.x, h, q.z]; }
    return floor(p);
  }
  // the camera's place, or null
  function eye() { const t = three(), c = t && t.camera; if (!c) return null; c.updateMatrixWorld(); const v = new THREE.Vector3().setFromMatrixPosition(c.matrixWorld); return [v.x, v.y, v.z].every(Number.isFinite) ? v : null; }
  // a dragged point's next place, never a jump (see STEP, TOTAL): from prev toward next by at most a step, and within
  // the drag's total from start. A new array. (R.max = Infinity: a test's far fake camera, no limits.)
  // (steady: no STEP from prev, only TOTAL from start: the point then depends on the mouse and the start alone, the
  // same mouse giving the same point; a path point's drag, rails.js)
  function limit(prev, next, start = null, steady = false) {
    if (!prev || !next || R.max === Infinity) return next ? next.slice() : next;
    const c = eye();
    if (!c) return next.slice();
    const dist = (a) => Math.hypot(a[0] - c.x, a[1] - c.y, a[2] - c.z);
    const toward = (from, to, most) => { const v = [0, 1, 2].map((i) => to[i] - from[i]), n = Math.hypot(...v); return n > most ? from.map((x, i) => x + v[i] * most / n) : to.slice(); };
    let p = steady ? next.slice() : toward(prev, next, Math.max(STEP_MIN, STEP * dist(prev)));
    if (start) p = toward(start, p, Math.max(TOTAL_MIN, TOTAL * dist(start)));
    const lo = areaFloor();
    if (p[1] < lo) p[1] = lo;   // (never under the area)
    return p;
  }
  // the area's floor: its own pieces' lowest place (as the game has them), less FLOOR_SLACK; -Infinity with none.
  // Read once per area (the key: the set and how many pieces it has).
  let floorKey = null, floorY = -Infinity;
  function areaFloor() {
    const all = editor.objects && editor.objects.all ? editor.objects.all() : [];
    const key = `${editor.state && editor.state.set}|${all.length}`;
    if (key === floorKey) return floorY;
    let lo = Infinity;
    for (const a of all) {
      if (!a || a.added) continue;
      const o = editor.objects.original ? editor.objects.original(a.hash) : a;
      if (!o || !o.p) continue;   // (placed in this mod: not the area's own)
      if (Number.isFinite(o.p[1]) && o.p[1] < lo) lo = o.p[1];
    }
    floorKey = key; floorY = lo === Infinity ? -Infinity : lo - FLOOR_SLACK;
    return floorY;
  }
  // how far from a dragged point the ground under the mouse is still "near" it (m)
  function near(p) {
    const c = eye();
    if (R.max === Infinity) return Infinity;
    return c && p ? Math.max(NEAR_MIN, NEAR * Math.hypot(p[0] - c.x, p[1] - c.y, p[2] - c.z)) : NEAR_MIN;
  }
  // the ground under the mouse for a drag whose own plane meets the mouse at `at` (where the piece would go without
  // the ground): ground(x, y, ignore) when it is a real hit, near `at` and not under the area; else null (the caller
  // keeps the piece on its plane). R.max = Infinity (a test's far fake camera): any real hit.
  function nearGround(x, y, ignore = [], at = null, reach = 0) {
    const g = ground(x, y, ignore, reach);
    if (!g || !g.point || g.clamped) return null;
    if (g.point[1] < areaFloor()) return null;
    if (R.max === Infinity || !at) return g;
    return Math.hypot(g.point[0] - at[0], g.point[1] - at[1], g.point[2] - at[2]) <= near(at) ? g : null;
  }
  // where a piece dragged at height h goes under the pointer: the level plane, when the ray meets it at a fair angle
  // within reach; edge-on (the camera about level with it), behind or beyond reach: sideways on the upright plane
  // through prev that faces the camera, at height h; then limit(prev, ·, start). null with no camera.
  function dragOnPlane(x, y, h, prev = null, start = null, steady = false, reach = 0) {
    const rr = rayAt(x, y);
    if (!rr) return null;
    const { o, d } = rr;
    let p = null;
    if (Math.abs(d.y) >= GRAZE || !prev) {
      const t = Math.abs(d.y) > 1e-9 ? (h - o.y) / d.y : Infinity;
      if (t > 0 && t <= far(reach)) p = [o.x + d.x * t, h, o.z + d.z * t];
    }
    if (!p && prev) {
      const t3 = three(), f = new THREE.Vector3();
      t3.camera.getWorldDirection(f);
      f.y = 0;
      if (f.lengthSq() < 1e-9) f.set(d.x, 0, d.z);
      f.normalize();
      const den = f.x * d.x + f.z * d.z, t = den ? (f.x * (prev[0] - o.x) + f.z * (prev[2] - o.z)) / den : -1;
      p = t > 0 ? [o.x + d.x * t, h, o.z + d.z * t] : prev.slice();
    }
    if (!p) return onPlane(x, y, h, reach);
    return floor(limit(prev, p, start, steady));
  }
  return R;
}

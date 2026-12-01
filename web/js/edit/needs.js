// Where an enemy can go (MAKER.md section 23): placement rules from what it needs of its surroundings
// (tasks/ENEMIES.md "needs", carried on the kit piece by the server as `needs`).
//   piece.needs: "wall" | "ceiling" | "water" | "sand", or a list of them (strings or {kind}); other needs (darkness,
//   a spawner, a path, the Lens of Truth, a room trigger) don't decide the spot and are not checked here.
// - wall: on the wall under the mouse (a face within 30° of upright: terrain, the game's shapes, placed tiles), its
//   front out of the wall;
// - ceiling: hangs from the ceiling, its top against it: the underside under the mouse, else the first thing straight
//   above the ground there (within CEILING m);
// - water: on a water surface under the mouse: our Water piece (water.js) or the game's own water planes;
// - sand: on sand: ground whose model's textures or type say sand (Sand, Desert), or the terrain of a desert area.
// A spot that can't take it says so in plain words, with the fix (WHY). Placing (snap/index.js) and Maker's drag
// (grab.js) use it: the piece goes only where it can; elsewhere the plain line shows and it does not go there.
//   installNeeds(editor, changes) → {needsOf(piece), spot(piece, {x, y, g, ignore, yaw}) → null | {ok, p, r, why, need}}
import * as THREE from "three";
import { fromEuler, apply } from "./snap/magnets.js";

export const KINDS = ["wall", "ceiling", "water", "sand"];
export const WHY = {
  wall: "Needs a wall: drop it on a wall.",
  ceiling: "Needs a ceiling: drop it under a roof.",
  water: "Needs water: drop it on water.",
  sand: "Needs sand: drop it on sand.",
};
export const UPRIGHT = 0.5, CEILING = 30;
const SANDY = /sand|desert/i, SAND_AREAS = /Desert|Wasteland|Colossus/i;

// the placement needs of a kit piece, in KINDS order ([] for none)
export function needsOf(piece) {
  const raw = piece && piece.needs;
  if (!raw) return [];
  const list = (Array.isArray(raw) ? raw : [raw]).map((n) => String(n && typeof n === "object" ? n.kind || n.need || "" : n).toLowerCase());
  return KINDS.filter((k) => list.includes(k));
}

export function installNeeds(editor, changes) {
  // (the viewer's shared water material, read lazily: the viewer's module needs the whole viewer; the water planes'
  // own materials carry userData.water)
  let waterMat = null;
  import("../materials.js").then((m) => { waterMat = m.water || null; }, () => {});
  const three = () => editor.scene && editor.scene.three;
  const S = () => editor.debug && editor.debug.S;
  const r6 = (v) => Math.round(v * 1e6) / 1e6;
  const ray = new THREE.Raycaster();

  // the drawn shapes (the viewer's instanced meshes: userData.ids → the piece hashes), the ignored ones skipped
  function meshes() {
    const t = three(), out = [];
    if (!t || !t.scene) return out;
    for (const m of t.scene.children) if (m && m.isMesh && m.visible !== false && m.userData && Array.isArray(m.userData.ids)) out.push(m);
    return out;
  }
  // the meshes that carry a water material (the game's water planes), looked up again when the scene changes
  let wet = null, wetKey = "";
  function waterMeshes() {
    const t = three(), n = t && t.scene ? t.scene.children.length : 0, key = `${n}|${Math.floor(performance.now() / 2000)}`;
    if (wet && key === wetKey) return wet;
    wetKey = key;
    wet = meshes().filter((m) => (Array.isArray(m.material) ? m.material : [m.material]).some(isWaterMat));
    return wet;
  }
  function cast(o, d, ignore, far, keep = () => true, list = meshes()) {
    ray.set(new THREE.Vector3(...o), new THREE.Vector3(...d).normalize());
    ray.far = far;
    const skip = new Set(ignore || []);
    let best = null;
    for (const m of list) {
      for (const h of ray.intersectObject(m, false)) {
        const hash = h.instanceId !== undefined ? m.userData.ids[h.instanceId] : null;
        if (hash && skip.has(hash)) continue;
        if (!keep(m, h)) continue;
        if (!best || h.distance < best.distance) best = { ...h, hash, mesh: m };
        break;
      }
    }
    return best;
  }
  const isWaterMat = (mt) => !!mt && (mt === waterMat || !!(mt.userData && mt.userData.water));
  function waterFace(m, h) {
    const mt = Array.isArray(m.material) ? m.material[h.face ? h.face.materialIndex : 0] : m.material;
    return isWaterMat(mt);
  }
  // the pointer ray at a client point: {o, d} or null
  function pointer(x, y) {
    const t = three();
    if (!t || !t.camera || !t.canvas || x === undefined) return null;
    const b = t.canvas.getBoundingClientRect();
    if (!b.width || !b.height) return null;
    ray.setFromCamera(new THREE.Vector2((x - b.left) / b.width * 2 - 1, -((y - b.top) / b.height) * 2 + 1), t.camera);
    return { o: ray.ray.origin.toArray(), d: ray.ray.direction.toArray() };
  }
  const top = (piece) => (piece && Array.isArray(piece.bounds) && piece.bounds[1] ? Number(piece.bounds[1][1]) || 0 : piece && piece.size ? Number(piece.size[1]) || 0 : 0);

  function onWall(piece, g) {
    const n = g && g.normal;
    if (!g || !g.point || g.clamped || !n || Math.abs(n[1]) >= UPRIGHT) return null;
    const k = Math.hypot(n[0], n[2]) || 1, nx = n[0] / k, nz = n[2] / k;
    // A FLAT piece (the Skullwalltula and the Gold Skulltula: 0.38 m thick, over a metre across) lies with its underside ON the
    // wall, its back out and its head down: a quarter turn about x first, as the game turns its own (12 of its 32
    // Skullwalltulas are within 15 degrees of 90). Seen in testing, 2026-11-14: before the turn it lay on its belly,
    // sticking out of the wall.
    const s = Array.isArray(piece && piece.size) ? piece.size : null, flat = !!s && s[1] < 0.5 * Math.min(s[0], s[2]);
    return { p: [g.point[0] + nx * 0.02, g.point[1], g.point[2] + nz * 0.02].map(r6), r: [flat ? r6(Math.PI / 2) : 0, r6(Math.atan2(nx, nz)), 0] };
  }
  function underCeiling(piece, g, yaw, ignore) {
    if (!g || !g.point || g.clamped) return null;
    let c = null;
    if (g.normal && g.normal[1] <= -UPRIGHT) c = g.point;   // (the underside itself, under the mouse)
    else { const h = cast([g.point[0], g.point[1] + 0.05, g.point[2]], [0, 1, 0], ignore, CEILING); if (h) c = h.point.toArray(); }
    if (!c) return null;
    return { p: [c[0], c[1] - top(piece), c[2]].map(r6), r: [0, yaw, 0] };
  }
  function onWater(piece, x, y, yaw, ignore, g) {
    const pr = pointer(x, y);
    if (!pr) return null;
    // (water under solid ground is not this spot's: only water nearer than the ground under the mouse)
    const far = g && g.point && !g.clamped ? Math.hypot(g.point[0] - pr.o[0], g.point[1] - pr.o[1], g.point[2] - pr.o[2]) + 0.5 : 2000;
    let best = null;
    // our Water pieces: where the ray meets the surface, inside the rectangle
    const W = changes.water || (changes.tools && changes.tools.water);
    if (W && W.isWater) {
      for (const a of editor.objects.all ? editor.objects.all() : []) {
        if ((ignore || []).includes(a.hash) || !W.isWater(a) || pr.d[1] >= -1e-6) continue;
        const rc = W.rectOf(a);
        if (!rc) continue;
        const t = (rc.y - pr.o[1]) / pr.d[1];
        if (!(t > 0)) continue;
        const q = [pr.o[0] + pr.d[0] * t, rc.y, pr.o[2] + pr.d[2] * t];
        const R = fromEuler(rc.r), RT = [R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8]];
        const l = apply(RT, [q[0] - rc.p[0], 0, q[2] - rc.p[2]]);
        if (t <= far && Math.abs(l[0]) <= rc.width / 2 + 1e-6 && Math.abs(l[2]) <= rc.length / 2 + 1e-6 && (!best || t < best.t)) best = { t, q, on: a.hash };
      }
    }
    // the game's own water planes (their material is the viewer's water)
    const h = cast(pr.o, pr.d, ignore, far, waterFace, waterMeshes());
    if (h && (!best || h.distance < best.t)) best = { t: h.distance, q: h.point.toArray(), on: h.hash };
    return best ? { p: best.q.map(r6), r: [0, yaw, 0], on: best.on || null } : null;
  }
  function sandy(g) {
    if (!g || !g.point || g.clamped) return false;
    if (!g.hash) return SAND_AREAS.test(String(editor.state && editor.state.area || ""));   // (the terrain)
    const o = editor.objects.get(g.hash);
    if (!o) return false;
    if (SANDY.test(String(o.type))) return true;
    const geo = S() && S().geo && S().geo.get(o.type), tex = geo && geo.userData && geo.userData.textures;
    return Array.isArray(tex) && tex.some((x) => x && SANDY.test(String(x.tex || x.name || "")));
  }

  // where `piece` goes for the mouse at (x, y) over the ground hit g: null (no needs: the usual rules); else
  // {ok: true, p, r, need} or {ok: false, why, need}
  function spot(piece, { x, y, g = null, ignore = [], yaw = 0 } = {}) {
    const ns = needsOf(piece);
    if (!ns.length) return null;
    const need = ns[0];   // (one decides the spot; a second is checked there: water and sand don't mix)
    let at = null;
    if (need === "wall") at = onWall(piece, g);
    else if (need === "ceiling") at = underCeiling(piece, g, yaw, ignore);
    else if (need === "water") at = onWater(piece, x, y, yaw, ignore, g);
    else if (need === "sand") at = sandy(g) ? { p: g.point.map(r6), r: [0, yaw, 0] } : null;
    if (!at) return { ok: false, why: WHY[need], need };
    if (ns.includes("sand") && need !== "sand" && !sandy(g)) return { ok: false, why: WHY.sand, need: "sand" };
    return { ok: true, p: at.p, r: at.r, need, on: at.on || null };
  }
  return { needsOf, spot, WHY };
}

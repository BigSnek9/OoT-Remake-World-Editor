// Size boxes for kit pieces the view cannot draw yet (a type the open area does not have: the Dungeon door, a Red
// Tektite, the Spirit Temple tiles until their shapes arrive, or never when there are none). Placing, lining up and
// moving work from the kit piece's own box, so they never depend on a drawn model:
//   - the placing ghost is a dashed box ("≈": a stand-in, not the model) until the real shape is drawn;
//   - a placed piece with no drawn shape keeps a dashed outline and is picked by its box.
// The box is the kit's `bounds` ([[lo], [hi]] in the piece's own space, metres) when given, else `size` at `pivot`.
import * as THREE from "three";

export { boxOf } from "./magnets.js";   // (the box the magnets use too)

// A solid clone written by the build (`<base>_MkS`, the server's oot\solid.py) is the same piece as its base.
export const baseType = (t) => (typeof t === "string" && t.endsWith("_MkS") ? t.slice(0, -4) : t);

// The hashes the viewer draws with a real shape: its shape meshes carry userData.type and userData.ids (one per instance).
export function shapedHashes(scene) {
  const out = new Set();
  for (const m of scene.children) {
    const u = m.userData;
    if (u && u.type && Array.isArray(u.ids)) for (const hh of u.ids) out.add(hh);
  }
  return out;
}
export function typeShaped(scene, type) {
  for (const m of scene.children) { const u = m.userData; if (u && Array.isArray(u.ids) && (u.type === type || baseType(u.type) === baseType(type))) return true; }
  return false;
}

// the matrix for a piece at {p, yaw} (the game's turn about Y, as the magnets use)
// (rot: a turn about the vertical, or the game's Euler angles [x, y, z], applied Z·Y·X)
export const placeMatrix = (p, rot = 0) => (Array.isArray(rot)
  ? new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(rot[0] || 0, rot[1] || 0, rot[2] || 0, "ZYX"))
  : new THREE.Matrix4().makeRotationY(rot)).setPosition(p[0], p[1], p[2]);

const EDGES = [[0, 1], [1, 3], [3, 2], [2, 0], [4, 5], [5, 7], [7, 6], [6, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
const corner = (lo, hi, i) => new THREE.Vector3(i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]);

// Dashed outlines (and, with fill, a faint face) for a list of boxes: [{matrix, lo, hi}]. One draw call; rebuilt only
// when set() is called. Out of the scene while empty.
export function boxLayer(scene, { color = 0x9fd3ff, fill = 0, onTop = false, name = "tool boxes" } = {}) {
  const lineMat = new THREE.LineDashedMaterial({ color, dashSize: 0.25, gapSize: 0.15, transparent: true, opacity: 0.95, depthTest: !onTop });
  const geo = new THREE.BufferGeometry();
  const lines = new THREE.LineSegments(geo, lineMat);
  lines.frustumCulled = false;
  lines.renderOrder = onTop ? 9 : 1;
  const group = new THREE.Group();
  group.name = name;
  group.add(lines);
  let fills = [];
  const fillMat = fill ? new THREE.MeshBasicMaterial({ color, transparent: true, opacity: fill, depthWrite: false, depthTest: !onTop }) : null;
  const cube = fill ? new THREE.BoxGeometry(1, 1, 1) : null;
  const layer = {
    group, items: [],
    get shown() { return !!group.parent; },
    set(items) {
      layer.items = items || [];
      for (const f of fills) group.remove(f);
      fills = [];
      if (!layer.items.length) { if (group.parent) scene.remove(group); return; }
      const pos = new Float32Array(layer.items.length * 24 * 3);
      let k = 0;
      for (const it of layer.items) {
        for (const [a, b] of EDGES) for (const i of [a, b]) { const v = corner(it.lo, it.hi, i).applyMatrix4(it.matrix); pos[k++] = v.x; pos[k++] = v.y; pos[k++] = v.z; }
        if (fillMat) {
          const f = new THREE.Mesh(cube, fillMat);
          const size = it.hi.map((v, i) => Math.max(1e-3, v - it.lo[i])), mid = it.hi.map((v, i) => (v + it.lo[i]) / 2);
          f.matrixAutoUpdate = false;
          f.matrix.copy(it.matrix).multiply(new THREE.Matrix4().makeTranslation(mid[0], mid[1], mid[2])).multiply(new THREE.Matrix4().makeScale(...size));
          f.renderOrder = lines.renderOrder - 1;
          fills.push(f); group.add(f);
        }
      }
      geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geo.computeBoundingSphere();
      lines.computeLineDistances();
      if (!group.parent) scene.add(group);
    },
    dispose() { layer.set([]); geo.dispose(); lineMat.dispose(); if (fillMat) fillMat.dispose(); if (cube) cube.dispose(); },
  };
  return layer;
}

// The nearest box a ray goes through: items [{hash, matrix, lo, hi}] → {hash, distance, point} or null.
export function rayBoxes(ray, items) {
  let best = null;
  const inv = new THREE.Matrix4(), local = new THREE.Ray(), hit = new THREE.Vector3(), box = new THREE.Box3();
  for (const it of items) {
    inv.copy(it.matrix).invert();
    local.copy(ray).applyMatrix4(inv);
    box.min.set(...it.lo); box.max.set(...it.hi);
    // (a box the camera is inside, a big Trigger Box round where Link arrives: its far face would catch every click and
    // every wire drop, so the pieces in it could not be picked; it is skipped, the piece list still selects it)
    if (box.containsPoint(local.origin)) continue;
    if (!local.intersectBox(box, hit)) continue;
    const w = hit.clone().applyMatrix4(it.matrix);
    const d = w.distanceTo(ray.origin);
    if (!best || d < best.distance) best = { hash: it.hash, distance: d, point: [w.x, w.y, w.z] };
  }
  return best;
}

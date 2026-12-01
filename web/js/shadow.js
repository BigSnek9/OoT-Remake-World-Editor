// The grabbed piece's shadow (MAKER.md section 7, "lift and shadow under a held piece"): while the editing tools have a piece
// grabbed (its thick outline: editor.scene.highlight with width 3 px or more) a soft round shadow lies on the ground
// straight under it, and when it is off the ground a thin line drops from it to that spot, so you can see where it
// will stand and how high it is. The piece itself is not lifted: the editing tools' rule is that it shows exactly where it goes.
// One small mesh and one line; the ground under it is found again only when the piece moves (a downward ray).
import * as THREE from "three";
import { scene, asOverlay } from "./core.js";
import { objects } from "./state.js";
import { instancesOf, groundBelow } from "./scene.js";
import { grabbedHash } from "./highlight.js";
import { visual } from "./visuals.js";

let disc = null, drop = null, last = null;   // last: {hash, key, hit}
const _m = new THREE.Matrix4(), _b = new THREE.Box3(), _bb = new THREE.Box3();

function make() {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d"), grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grd.addColorStop(0, "rgba(0,0,0,0.55)"); grd.addColorStop(0.55, "rgba(0,0,0,0.3)"); grd.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = grd; g.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(c);
  disc = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2, toneMapped: false, fog: false }));
  disc.renderOrder = 5;
  disc.visible = false;
  const lg = new THREE.BufferGeometry();
  lg.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0, 0, 1, 0], 3));
  drop = new THREE.Line(lg, new THREE.LineDashedMaterial({ color: 0xffd400, dashSize: 0.15, gapSize: 0.1, transparent: true, opacity: 0.8, depthTest: false, toneMapped: false, fog: false }));
  drop.renderOrder = 998;
  asOverlay(drop);
  drop.visible = false;
  scene.add(disc, drop);
}

// the world box of the piece as drawn (its instances' boxes, previews included)
function boxOf(hash) {
  const ents = instancesOf(hash) || [];
  _b.makeEmpty();
  for (const e of ents) {
    if (!e.mesh || (e.mesh.material && e.mesh.material.colorWrite === false)) continue;
    const g = e.mesh.geometry;
    if (!g.boundingBox) g.computeBoundingBox();
    e.mesh.getMatrixAt(e.i, _m);
    _m.premultiply(e.mesh.matrixWorld);
    _b.union(_bb.copy(g.boundingBox).applyMatrix4(_m));
  }
  return _b.isEmpty() ? null : _b;
}

// before the frame is drawn (main.js)
export function tickShadow() {
  const hash = grabbedHash();
  if (!hash || !objects.get(hash)) {
    if (disc) { disc.visible = false; drop.visible = false; }
    last = null;
    return;
  }
  if (!disc) make();
  const b = boxOf(hash);
  if (!b) { disc.visible = drop.visible = false; return; }
  const cx = (b.min.x + b.max.x) / 2, cz = (b.min.z + b.max.z) / 2, bottom = b.min.y;
  const key = `${cx.toFixed(2)},${bottom.toFixed(2)},${cz.toFixed(2)}`;
  if (!last || last.hash !== hash || last.key !== key) last = { hash, key, hit: groundBelow([cx, bottom + 0.05, cz], [hash]) };
  const hit = last.hit;
  if (!hit) { disc.visible = drop.visible = false; return; }
  const h = Math.max(0, bottom - hit.point[1]);
  const w = Math.max(0.4, Math.max(b.max.x - b.min.x, b.max.z - b.min.z)) * (0.85 + Math.min(0.6, h * 0.08));
  disc.position.set(hit.point[0], hit.point[1] + 0.02, hit.point[2]);
  disc.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), new THREE.Vector3(...hit.normal).normalize());
  disc.scale.set(w, w, 1);
  disc.material.opacity = Math.max(0.35, 1 - h * 0.12);
  disc.visible = true;
  drop.visible = h > 0.25 && visual("drop");   // (Visual Helpers: Drop line; the shadow disc stays)
  if (drop.visible) {
    const a = drop.geometry.attributes.position;
    a.setXYZ(0, cx, bottom, cz); a.setXYZ(1, hit.point[0], hit.point[1], hit.point[2]);
    a.needsUpdate = true;
    drop.geometry.computeBoundingSphere();
    drop.computeLineDistances();
  }
}

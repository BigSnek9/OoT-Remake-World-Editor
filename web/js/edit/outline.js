// Outlines on pieces (MAKER.md sections 7 and 9): a thin pale outline on the piece under the mouse that can be
// grabbed, a clearly thicker bright yellow one on the grabbed piece. Each is the piece's box drawn as 12 bars whose
// width is kept in screen pixels every frame (three's fat lines are not vendored), seen through everything.
// When the viewer's editor.scene.highlight(hash, color, {width}) exists it is used instead (color null: off).
//   createOutlines(editor, changes, scene) → {show(kind, hash, w?), hide(kind), shown(kind), group(kind), dispose}
//   kind: "hover" | "grab" | "sel", or one of them plus ":n" for more of the same (a group: "grab:1", "sel:2");
//   w: {p, r, s} to draw at (default: the piece's current place)
import * as THREE from "three";
import { visual } from "../visuals.js";

export const KINDS = Object.freeze({
  hover: { color: 0xdff3ff, px: 1.5, opacity: 0.75 },
  grab: { color: 0xffd400, px: 4, opacity: 1 },
  sel: { color: 0xffe680, px: 2.5, opacity: 0.9 },   // (a piece of a multi-selection, Ctrl+click)
});
const baseKind = (k) => String(k).split(":")[0];
const EDGES = [[0, 1], [1, 3], [3, 2], [2, 0], [4, 5], [5, 7], [7, 6], [6, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
const X = new THREE.Vector3(1, 0, 0);

// the piece's box in its own space: the kit's bounds, else the kit's size, else the type's bounds, else 1 m
export function localBox(editor, changes, a) {
  const piece = changes.kitPieceOf ? changes.kitPieceOf(a.type) : null;
  if (piece && Array.isArray(piece.bounds)) return piece.bounds;
  if (piece && Array.isArray(piece.size)) { const [x, y, z] = piece.size; return piece.pivot === "center" ? [[-x / 2, -y / 2, -z / 2], [x / 2, y / 2, z / 2]] : [[-x / 2, 0, -z / 2], [x / 2, y, z / 2]]; }
  const b = editor.scene.boundsOf ? editor.scene.boundsOf(a.type) : null;
  return b && Array.isArray(b[0]) ? b : [[-0.5, 0, -0.5], [0.5, 1, 0.5]];
}
export const matrixOf = (w) => new THREE.Matrix4().compose(new THREE.Vector3(...w.p), new THREE.Quaternion().setFromEuler(new THREE.Euler(w.r[0], w.r[1], w.r[2], "ZYX")), new THREE.Vector3(...w.s));

// a bar px pixels wide on screen, seen through everything: placeBar(m, a, b) puts it from a to b (world, metres)
const UNIT = new THREE.BoxGeometry(1, 1, 1);
export function barMaterial(color, opacity = 1) { return new THREE.MeshBasicMaterial({ color, depthTest: false, depthWrite: false, transparent: true, opacity }); }
export function makeBar(mat, px) {   // (px: pixels, or a function giving them each frame: a pulse)
  const m = new THREE.Mesh(UNIT, mat);
  const v = new THREE.Vector3();
  m.renderOrder = 999;
  m.frustumCulled = false;
  // (just before it is drawn: its width in metres for px pixels at its distance; three takes the matrix after this)
  m.onBeforeRender = (renderer, scene, cam) => {
    const hgt = (renderer.domElement && renderer.domElement.clientHeight) || 600;
    const per = cam.isPerspectiveCamera ? 2 * m.getWorldPosition(v).distanceTo(cam.position) * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2) / hgt
      : (cam.top - cam.bottom) / (cam.zoom || 1) / hgt;
    m.scale.y = m.scale.z = Math.max(per * (typeof px === "function" ? px() : px), 1e-4);
    m.updateMatrixWorld(true);
  };
  return m;
}
export function placeBar(m, a, b) {
  const d = new THREE.Vector3().subVectors(b, a), len = d.length();
  m.position.copy(a).addScaledVector(d, 0.5);
  if (len > 1e-9) m.quaternion.setFromUnitVectors(X, d.normalize());
  m.scale.x = Math.max(len, 1e-4);
  m.updateMatrixWorld(true);
}

function bars(kind) {
  const { color, px, opacity } = KINDS[baseKind(kind)];
  const group = new THREE.Group();
  group.name = `tool ${kind} outline`;
  group.visible = false;
  group.userData = { color, px };
  const mat = barMaterial(color, opacity);
  for (let i = 0; i < EDGES.length; i++) group.add(makeBar(mat, px));
  return group;
}

export function createOutlines(editor, changes, scene) {
  const groups = { hover: bars("hover"), grab: bars("grab") };
  for (const g of Object.values(groups)) scene.add(g);
  const on = { hover: null, grab: null };   // the hash shown by each
  const ensure = (kind) => { if (!groups[kind]) { if (!KINDS[baseKind(kind)]) throw new Error(`no outline kind ${kind}`); groups[kind] = bars(kind); scene.add(groups[kind]); on[kind] = null; } return groups[kind]; };
  const lane = () => typeof editor.scene.highlight === "function";
  const corners = new Array(8).fill(0).map(() => new THREE.Vector3());

  function place(group, a, w) {
    const [lo, hi] = localBox(editor, changes, a);
    const M = matrixOf(w);
    for (let i = 0; i < 8; i++) corners[i].set(i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]).applyMatrix4(M);
    EDGES.forEach(([i, j], k) => placeBar(group.children[k], corners[i], corners[j]));
  }
  function show(kind, hash, w) {
    const a = hash && editor.objects.get(hash);
    if (!a || (kind === "hover" && !visual("hover"))) return hide(kind);   // (Visual Helpers: Hover outline off)
    ensure(kind);
    if (on[kind] && on[kind] !== hash) hide(kind);
    on[kind] = hash;
    if (lane()) { editor.scene.highlight(hash, `#${KINDS[baseKind(kind)].color.toString(16).padStart(6, "0")}`, { width: KINDS[baseKind(kind)].px }); return true; }
    const c = changes.current ? changes.current(hash) : null;
    const at = w || { p: (c && c.p) || a.p, r: (c && c.r) || a.r || [0, 0, 0], s: (c && c.s) || a.s || [1, 1, 1] };
    place(groups[kind], a, at);
    groups[kind].visible = true;
    return true;
  }
  function hide(kind) {
    if (!groups[kind]) return false;
    const h = on[kind];
    on[kind] = null;
    groups[kind].visible = false;
    if (h && lane() && !Object.values(on).includes(h)) editor.scene.highlight(h, null);
    return false;
  }
  return {
    show, hide,
    shown: (kind) => on[kind] || null,
    group: (kind) => groups[kind],
    // hide every outline of a kind and its numbered ones ("sel" hides "sel", "sel:1", ...)
    hideAll(kind) { for (const k of Object.keys(groups)) if (baseKind(k) === kind) hide(k); },
    dispose() {
      for (const k of Object.keys(groups)) hide(k);
      for (const g of Object.values(groups)) { scene.remove(g); g.children[0].material.dispose(); }
    },
  };
}

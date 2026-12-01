// THE GAME'S VOXEL CUBES (a design decision, 2026-11-18: the cubes seen in the editor while testing, a test layer in
// the Hidden Boxes & Wires list). The game keeps 1 m cubes over the surfaces of the part of an area a player
// can be in (Phive/VolumeStats; oot/voxels.py, tasks/RESEARCH.md 20 "THE VOXEL SHEET"): mostly one deep on the ground, but on walls, under arches
// and on what hangs there too (under the Colossus's Temple Gate, cubes at 1, 2, 5, 6, 7 and 11 m over the sand in one column). Link reads them
// every frame: left metres over lowered ground, they killed him. Play moves them with the level's ground, brings those on removed pieces down and
// lays copies on new ground (oot/voxels.py settle); this draws them where Play will put them, moved as you brush (voxelmove.js: live, as
// they will build) and then exactly as the build puts them once you stop (POST /api/voxels/moved), with
// the box the game's cubes end at (Game/VolumeStatsAABB: past it there are none; Play grows it to the cubes it lays). All in one soft colour,
// see-through (a design decision, 2026-11-19, after a colour for each thing that happened to them: too many colours, so the plain
// boxes, a little see-through and less bright): a cube is there or it is not. A test layer: off until switched on,
// nothing is fetched before that.
//
// Cost: two requests per area (GET /api/voxels 2.2 MB and /api/voxels/ground 0.5 MB for Hyrule Field, kept), one draw call, only the
// cubes near where the camera looks (whole squares of 64 x 64 columns, copied as blocks: no work per cube). The patch is made again only once the
// view has moved STEP metres; the check each frame is one distance, with nothing allocated. A brush step moves the cubes of the squares it reaches
// only, and sends those squares alone to the graphics card. The build's answer is asked for once, WAIT ms after the last brush step or removed
// piece (a newer one cancels it): about 0.1 to 0.8 s on the server, a byte and a short per cube back.
import * as THREE from "three";
import { S, ENV, local, on, emit, changesApi } from "./state.js";
import { scene, camera } from "./core.js";
import { addLayer } from "./boxkinds.js";
import { groundShown } from "./terrain.js";
import { readSheet, readFacts, readMoved, mover, drawnStates, ST, toM, sqLo, sqHi } from "./voxelmove.js";
import { getSession } from "./api.js";

const REACH = 120;        // (metres of cubes drawn around the point looked at)
const AHEAD = 70;         // (that point: this far along the view, less the steeper the camera looks down; straight down, under the camera)
const STEP = 25;          // (the patch is made again once that point has moved this far)
const MAX = 160000;       // (cubes drawn at most; Hyrule Field's densest patch is about 120,000)
const FADE = [45, 140];   // (metres from the camera: cubes fade out between these, so a far field of them is not a pink wall)
const WAIT = 500;         // (ms after the last brush step or edit before the build's answer is asked for)
// (the game's own pink, dimmed: lines EDGE and faces FILL see-through. A cube that gave way with the ground is not drawn)
const COLOR = new THREE.Color(0xc77bb3);
const EDGE = 0.45, FILL = 0.05;
const TIP = "Play moves them with your ground, lays them on new ground and on your Safe Boxes, and takes them away where an object you removed held them. "
  + "The pink box shows where the game's cubes end";

let shown = !!local.get("voxelsOn", false);
let cur = null;           // readSheet's {n, squares, count, cube, chunk, base, box, mk} and {key, zero (drawn as the game has them), placedAt}
let mv = null;            // the cubes moved with the level's ground (voxelmove.js mover), once the area's ground facts are in
let exactAns = null;      // the build's last answer put on mv (voxelmove.js readMoved): its laid cubes are drawn too
const sheets = new Map(); // "area/set" -> Promise of a sheet (the game's files do not change)
const facts = new Map();  // "area/set/scene" -> Promise of its ground facts
const counts = new Map(); // "area/set" -> number of cubes, once known
const keyNow = () => (S.area && S.set ? `${S.area}/${S.set}` : "");
const timing = { update: 0, patch: 0, fill: 0, attach: 0, ask: 0, exact: 0 };      // (ms: the last brush step's move, its upload; the last patch; the first move; the build's answer: asked, put on)

const cubeAttr = new THREE.InstancedBufferAttribute(new Int16Array(MAX * 3), 3);
cubeAttr.setUsage(THREE.DynamicDrawUsage);
const stateAttr = new THREE.InstancedBufferAttribute(new Uint8Array(MAX), 1);
stateAttr.setUsage(THREE.DynamicDrawUsage);
const geo = new THREE.InstancedBufferGeometry();
{ const box = new THREE.BoxGeometry(1, 1, 1).translate(0.5, 0.5, 0.5); geo.setIndex(box.index); geo.setAttribute("position", box.attributes.position); }
geo.setAttribute("aCube", cubeAttr);
geo.setAttribute("aState", stateAttr);
geo.instanceCount = 0;
// (uGrid: how the sheet counts its cubes, voxelmove.js toM: a block's cubes, the numbers it skips at a block's side, where its own part starts)
const uniforms = { uBase: { value: new THREE.Vector3() }, uCube: { value: 1 }, uGrid: { value: new THREE.Vector3(1 << 30, 0, 0) }, uMul: { value: 1 },
  uFade: { value: new THREE.Vector2(FADE[0], FADE[1]) }, uCol: { value: COLOR } };
// (one cube: a faint fill and its edges, about a pixel wide at any distance, unlit and out of the fog; one that gave way is not drawn)
const material = new THREE.ShaderMaterial({
  uniforms, transparent: true, depthWrite: false, fog: false, toneMapped: false,
  vertexShader: `attribute vec3 aCube; attribute float aState; uniform vec3 uBase; uniform float uCube; uniform vec3 uGrid; uniform vec2 uFade;
varying vec3 vLocal; varying float vFade;
void main() {
  if (int(aState + 0.5) == 2) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  vLocal = position;
  vec3 w = uBase + (aCube + uGrid.y * floor(aCube / uGrid.x) - uGrid.z + position) * uCube;
  vFade = 1.0 - smoothstep(uFade.x, uFade.y, distance(w, cameraPosition));
  gl_Position = projectionMatrix * viewMatrix * vec4(w, 1.0);
}`,
  fragmentShader: `uniform float uMul; uniform vec3 uCol; varying vec3 vLocal; varying float vFade;
void main() {
  vec3 a = abs(vLocal - 0.5) * 2.0, w = fwidth(a);
  vec3 near = step(1.0 - max(w, vec3(0.04)), a);
  float edge = step(2.0, near.x + near.y + near.z);
  float far = clamp(1.2 - 4.0 * max(w.x, max(w.y, w.z)), 0.2, 1.0);      // (a cube under about 20 pixels: its lines fade)
  float alpha = mix(${FILL.toFixed(3)}, ${EDGE.toFixed(3)} * far, edge) * vFade;
  if (alpha < 0.004) discard;
  gl_FragColor = vec4(uCol * uMul, alpha);
  #include <colorspace_fragment>
}`,
});
const mesh = new THREE.Mesh(geo, material);
mesh.name = "voxel cubes";
mesh.frustumCulled = false;      // (its cubes are placed in the shader; the patch is always around the view)
mesh.raycast = () => {};         // (never clicked)
mesh.visible = false;
scene.add(mesh);
// the box the game's cubes end at: its twelve edges
const edgeMat = new THREE.LineBasicMaterial({ color: COLOR, transparent: true, opacity: 0.5, depthWrite: false, fog: false, toneMapped: false });
const edges = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1).translate(0.5, 0.5, 0.5)), edgeMat);
edges.name = "voxel box";
edges.raycast = () => {};
edges.visible = false;
scene.add(edges);

const at = new THREE.Vector3(1e9, 0, 0), look = new THREE.Vector3();
let queued = false, placed = new Int32Array(0), nplaced = 0;
// the patch: every square of cubes within REACH of (x, z), copied whole into the buffers the mesh draws (moved, and their states, once the
// ground facts are in; as the game has them before)
function fill(x, z) {
  const t0 = performance.now();
  at.set(x, 0, z);
  const { squares, cube, chunk, placedAt } = cur, side = chunk * cube, lim = REACH + side * 0.71;
  const src = mv ? mv.m : cur.n, sts = mv ? mv.ds : cur.zero;
  const bx = uniforms.uBase.value.x, bz = uniforms.uBase.value.z, out = cubeAttr.array, so = stateAttr.array;
  const mid = (s) => (sqLo(cur, s) + sqHi(cur, s)) * 0.5 * cube;      // (a square's middle, from the base: of its own part)
  for (let k = 0; k < nplaced; k++) placedAt[placed[k]] = -1;
  nplaced = 0;
  let used = 0;
  for (let i = 0; i < squares.length; i += 4) {
    const dx = bx + mid(squares[i + 2]) - x, dz = bz + mid(squares[i + 3]) - z, c = squares[i + 1];
    if (dx * dx + dz * dz > lim * lim || used + c > MAX) continue;
    out.set(src.subarray(squares[i] * 3, (squares[i] + c) * 3), used * 3);
    so.set(sts.subarray(squares[i], squares[i] + c), used);
    placedAt[i / 4] = used; placed[nplaced++] = i / 4;
    used += c;
  }
  const L = exactAns;      // (the cubes the build lays, square by square as well: after the game's, untouched by a brush step's patch)
  if (L && L.count) for (let i = 0, q = L.squares; i < q.length; i += 4) {
    const dx = bx + mid(q[i + 2]) - x, dz = bz + mid(q[i + 3]) - z, c = q[i + 1];
    if (dx * dx + dz * dz > lim * lim || used + c > MAX) continue;
    out.set(L.laid.subarray(q[i] * 3, (q[i] + c) * 3), used * 3);
    if (L.lds) so.set(L.lds.subarray(q[i], q[i] + c), used); else so.fill(ST.LAID, used, used + c);      // (laid, painted by hand, or outside)
    used += c;
  }
  geo.instanceCount = used;
  for (const a of [cubeAttr, stateAttr]) { a.clearUpdateRanges(); a.needsUpdate = true; }
  cubeAttr.addUpdateRange(0, used * 3);
  stateAttr.addUpdateRange(0, used);
  timing.fill = performance.now() - t0;
}
const refill = () => { queued = false; if (cur && mesh.visible) fill(look.x, look.z); };
// the squares a brush step moved, into the patch where it holds them (those alone sent to the graphics card)
function patch() {
  if (!cur || !mv || !mesh.visible) return;
  const t0 = performance.now(), { squares, placedAt } = cur, d = mv.dirty;
  let any = false;
  for (let k = 0; k < mv.ndirty; k++) {
    const i = d[k], o = placedAt[i];
    if (o < 0) continue;
    const s = squares[i * 4], c = squares[i * 4 + 1];
    cubeAttr.array.set(mv.m.subarray(s * 3, (s + c) * 3), o * 3); cubeAttr.addUpdateRange(o * 3, c * 3);
    stateAttr.array.set(mv.ds.subarray(s, s + c), o); stateAttr.addUpdateRange(o, c);
    any = true;
  }
  if (any) { cubeAttr.needsUpdate = true; stateAttr.needsUpdate = true; }
  timing.patch = performance.now() - t0;
}
// each frame it is drawn: its colour for this look, and whether the view has moved far enough for a new patch
mesh.onBeforeRender = () => {
  // (the lit frame is multiplied by the exposure: undo it, core.js OVERLAY's reason. The game's exposure is about 5e-5 by day: no floor
  // under it, or the cubes drew at half their colour there)
  const lit = S.look === "game" && S.quality === "full" && ENV.light, ex = lit ? ENV.light.exposure : 0;
  uniforms.uMul.value = ex > 0 ? 1 / ex : 1;
  edgeMat.color.copy(COLOR).multiplyScalar(uniforms.uMul.value);
  camera.getWorldDirection(look);
  look.set(camera.position.x + look.x * AHEAD, 0, camera.position.z + look.z * AHEAD);
  if (queued || look.distanceToSquared(at) < STEP * STEP) return;
  queued = true;
  queueMicrotask(refill);      // (after this frame: the buffer being drawn is not written to under it)
};

function load(key) {
  if (sheets.has(key)) return sheets.get(key);
  const [area, set] = key.split("/");
  const p = fetch(`/api/voxels?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}`).then((r) => {
    if (!r.ok) throw new Error(`voxels: ${r.status}`);
    return r.arrayBuffer();
  }).then((buf) => {
    const sh = readSheet(buf);
    counts.set(key, sh.count);
    return Object.assign(sh, { key, zero: drawnStates(new Uint8Array(sh.count), sh.mk, new Uint8Array(sh.count)), placedAt: new Int32Array(sh.squares.length / 4).fill(-1) });
  });
  p.catch(() => sheets.delete(key));      // (a failed read can be asked for again)
  sheets.set(key, p);
  return p;
}
function loadFacts(sheet, scene) {
  const k = `${sheet.key}/${scene}`;
  if (facts.has(k)) return facts.get(k);
  const [area, set] = sheet.key.split("/");
  const p = fetch(`/api/voxels/ground?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}&scene=${encodeURIComponent(scene)}`).then((r) => {
    if (!r.ok) throw new Error(`voxels ground: ${r.status}`);
    return r.arrayBuffer();
  }).then((buf) => readFacts(buf, sheet));
  p.catch(() => facts.delete(k));
  facts.set(k, p);
  return p;
}
// the box the cubes end at: the game's, grown to every cube the build's answer moved or laid past it (as Play grows it: oot/ground.py voxels)
function edgesBox() {
  const sh = cur, b = sh && sh.box;
  if (!b) return;
  const lo = [b[0], b[1], b[2]], hi = [b[3], b[4], b[5]], A = exactAns, base = sh.base, cube = sh.cube;
  const take = (x, y, z) => {
    const w = [base[0] + toM(sh, x) * cube, base[1] + toM(sh, y) * cube, base[2] + toM(sh, z) * cube];
    for (let k = 0; k < 3; k++) { if (w[k] < lo[k]) lo[k] = w[k]; if (w[k] > hi[k]) hi[k] = w[k]; }
  };
  if (A) {
    for (let j = 0; j < sh.count; j++) if (A.how[j] && A.y[j] !== -32768) take(sh.n[j * 3], A.y[j], sh.n[j * 3 + 2]);
    for (let j = 0; j < A.count; j++) take(A.laid[j * 3], A.laid[j * 3 + 1], A.laid[j * 3 + 2]);
  }
  edges.position.set(lo[0], lo[1], lo[2]); edges.scale.set(Math.max(hi[0] - lo[0], 0.01), Math.max(hi[1] - lo[1], 0.01), Math.max(hi[2] - lo[2], 0.01));
}
// in one pass over the level's changes, for this set: `gone`, the Hashes (as numbers) of the game's pieces the level removes or moves (the
// cubes on them come down: the build's `kept` and `twins`, oot/build.py; a piece without a baked body counts for nothing there either), and
// `safe`, its Safe Boxes [x, z, yaw, half width, half length, y, half height] (the play area grows over them, their ground gets cubes and they are filled with them: oot/bounds.py)
function fromChanges(key) {
  const api = changesApi(), ch = api && (api.store || api), list = ch && ch.d && Array.isArray(ch.d.changes) ? ch.d.changes : [], gone = [], safe = [], sheets = [];      // (the editing tools' store, edit/changes.js)
  const r3 = (v) => Number(v) || 0;      // (as the build reads them: oot/bounds.py outline)
  const v3 = (v, d) => (Array.isArray(v) ? [0, 1, 2].map((i) => r3(v[i])) : typeof v === "number" ? [v, v, v] : [d, d, d]);
  for (const c of list) {
    const box = c.op === "add" && c.oob === "safe" && Array.isArray(c.translate);
    // (a lava sheet the level places: its liquid box, which a Safe Box's fill keeps out of, oot/voxels.py _dry. A game sheet the level moved is in
    // `gone` and its box goes with it here; where it went is not drawn with a box)
    if (c.op === "add" && LAVA_SHEET.test(String(c.type || "")) && Array.isArray(c.translate)) {
      let mine = c.set === key;
      try { if (typeof ch._in === "function") mine = ch._in(c, key); } catch (e) { /* as its own set says */ }
      if (mine) sheets.push([...v3(c.translate, 0), ...v3(c.rotate, 0), ...v3(c.scale, 1)]);
      continue;
    }
    if (!box && ((c.op !== "delete" && c.op !== "move") || typeof c.hash !== "string" || c.hash.startsWith("@"))) continue;
    if (c.op === "move" && !("translate" in c || "rotate" in c || "scale" in c)) continue;
    let mine = c.set === key;
    try { if (typeof ch._in === "function") mine = ch._in(c, key); } catch (e) { /* as its own set says */ }
    if (!mine) continue;
    if (box) {
      const s = Array.isArray(c.scale) ? c.scale : typeof c.scale === "number" ? [c.scale, c.scale, c.scale] : [1, 1, 1];
      safe.push([r3(c.translate[0]), r3(c.translate[2]), r3(Array.isArray(c.rotate) ? c.rotate[1] : 0), Math.abs(r3(s[0])), Math.abs(r3(s[2])), r3(c.translate[1]), Math.abs(r3(s[1]))]);      // (and its middle's height and half height: it is filled whole, oot/voxels.py _fill)
      continue;
    }
    try { gone.push(BigInt(c.hash).toString()); } catch (e) { /* not a hash */ }
  }
  return { gone: gone.sort(), safe, sheets };
}
const LAVA_SHEET = /^MinusObj_EldinHardLavaPlane_A_01(_MkS)?$/;      // (oot/lavabox.py TYPES)
const changesSig = (f) => `${f.gone.join(",")}|${f.safe.join(";")}|${f.sheets.join(";")}`;
// the cubes painted by hand in this set (the Ground panel's Cubes: edit/ground.js, the level's `cubes`), as the store keeps them; none without the
// panel's test switch, as Play builds them then alone (oot/build.py `testCubes`)
function paintHere(key) {
  const api = changesApi(), ch = api && (api.store || api), c = ch && ch.d && ch.d.cubes;
  try { if (localStorage.getItem("zm.testCubes") !== "1") return []; } catch (e) { return []; }
  return c && Array.isArray(c[key]) ? c[key] : [];
}
// (what the answer asked for was made with: dabs are only ever added at the end, taken away from it (undo) or all cleared, so their count and the
// last one tell them apart without going through them)
const paintSig = (p) => (p.length ? `${p.length}:${p[p.length - 1].join(",")}` : "");
let timer = 0, seq = 0, ctrl = null, changesAsked = "", paintAsked = "";
// something the build's answer hangs on changed (a brush step, a removed piece): an answer on its way no longer holds; a new one is asked for
// after WAIT
function ask() {
  seq++;
  if (ctrl) { ctrl.abort(); ctrl = null; }
  clearTimeout(timer);
  timer = cur && mv ? setTimeout(send, WAIT) : 0;
}
async function send() {
  timer = 0;
  const sh = cur, m = mv, gs = S.groundScene;
  if (!sh || !m || !mesh.visible) return;
  const stamps = groundShown() || [], fc = fromChanges(sh.key), { gone, safe, sheets } = fc, paint = paintHere(sh.key), my = seq;
  changesAsked = changesSig(fc); paintAsked = paintSig(paint);
  if (!stamps.length && !gone.length && !paint.length && !safe.length) {      // (nothing for the build to change: the rule here is all of it)
    if (exactAns) { exactAns = null; m.live(); edgesBox(); at.set(1e9, 0, 0); }
    return;
  }
  const c = (ctrl = new AbortController()), t0 = performance.now();
  try {
    const s = await getSession(), [area, set] = sh.key.split("/");
    const r = await fetch("/api/voxels/moved", { method: "POST", signal: c.signal,
      headers: { "Content-Type": "application/json", ...(s.token ? { "X-Editor-Token": s.token } : {}) },
      body: JSON.stringify({ area, set, scene: gs ? gs.name : "", stamps, gone, ...(paint.length ? { paint } : {}), ...(safe.length ? { safe, ...(sheets.length ? { sheets: sheets.slice(0, 1000) } : {}) } : {}) }) });
    if (!r.ok) throw new Error(`voxels moved: ${r.status}`);
    const buf = await r.arrayBuffer();
    if (my !== seq || cur !== sh || mv !== m) return;      // (brushed or removed since, or another area)
    const t1 = performance.now();
    const ans = readMoved(buf, sh);
    m.exact(ans);
    exactAns = ans;
    edgesBox();
    at.set(1e9, 0, 0);      // (the next frame makes the patch again, with them)
    timing.ask = t1 - t0; timing.exact = performance.now() - t1;
  } catch (e) { if (e.name !== "AbortError") console.warn(e); }
  finally { if (ctrl === c) ctrl = null; }
}
let unhookCh = null;
function hookChanges() {
  if (unhookCh) { try { unhookCh(); } catch (e) { /* */ } unhookCh = null; }
  const ch = changesApi();
  if (ch && typeof ch.on === "function") {
    const off = ch.on("changes:updated", () => { if (mv && cur && (changesSig(fromChanges(cur.key)) !== changesAsked || paintSig(paintHere(cur.key)) !== paintAsked)) ask(); });
    unhookCh = typeof off === "function" ? off : null;
  }
}
on("changes:attached", hookChanges);
hookChanges();

// once the area's ground is known: the cubes follow the level's ground from now on
function attach() {
  const gs = S.groundScene, sh = cur;
  if (!sh || mv || !gs) return;
  loadFacts(sh, gs.name).then((f) => {
    if (cur !== sh || mv || !f.scene || !S.groundScene || S.groundScene.name !== f.scene) return;
    const t0 = performance.now();
    mv = mover(sh, f);
    mv.update(groundShown());
    timing.attach = performance.now() - t0;
    at.set(1e9, 0, 0);      // (the next frame makes the patch, moved)
    ask();
  }).catch((e) => console.warn(e));
}
on("ground:shown", (list) => {
  if (!mv) return;
  const t0 = performance.now();
  if (mv.update(list)) patch();
  timing.update = performance.now() - t0;
  ask();
});
addEventListener("zm:terrain-ready", () => { if (cur && !mv) attach(); });
// show or hide for the area that is open now
function apply() {
  const key = keyNow();
  if (!shown || !key) { mesh.visible = false; edges.visible = false; cur = null; mv = null; exactAns = null; geo.instanceCount = 0; ask(); return; }
  if (cur && cur.key === key) { mesh.visible = cur.count > 0; edges.visible = !!cur.box; attach(); return; }
  mesh.visible = false; edges.visible = false; cur = null; mv = null; exactAns = null; ask();
  load(key).then((sheet) => {
    if (!shown || keyNow() !== key) return;
    cur = sheet;
    sheet.placedAt.fill(-1); placed = new Int32Array(sheet.squares.length / 4); nplaced = 0;      // (the sheet is kept: where an earlier patch put its squares is not)
    uniforms.uBase.value.fromArray(sheet.base); uniforms.uCube.value = sheet.cube;
    uniforms.uGrid.value.set(sheet.span, sheet.block - sheet.span, sheet.margin);
    mesh.visible = sheet.count > 0;
    edgesBox();
    edges.visible = !!sheet.box;
    at.set(1e9, 0, 0);      // (the first frame drawn makes the patch)
    attach();
    emit("boxlayers:changed", {});
  }).catch((e) => { console.warn(e); emit("boxlayers:changed", {}); });
}
// how many cubes the open area has (asked once per area, when the list first shows the row; null until known)
function countHere() {
  const key = keyNow();
  if (!key) return null;
  if (counts.has(key)) return counts.get(key);
  counts.set(key, null);
  const [area, set] = key.split("/");
  fetch(`/api/voxels?count=1&area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}`).then((r) => (r.ok ? r.json() : { count: 0 }))
    .then((j) => { counts.set(key, j.count | 0); emit("boxlayers:changed", {}); }).catch(() => counts.delete(key));
  return null;
}
export const voxelsOn = () => shown;
export function setVoxels(v) {
  shown = !!v;
  local.set("voxelsOn", shown);
  apply();
  emit("boxlayers:changed", {});
}
on("layout:loaded", apply);
addLayer({
  id: "voxels", name: "Voxel cubes", group: "play",      // (under Play area, with the Safe and Kill Boxes they are laid on: boxkinds.js GROUPS)
  tip: "The game's own map of where Link can be: 1 m cubes over its ground, walls and what stands there. " + TIP + ". Only the cubes near where you look are drawn.",
  here: () => countHere() !== 0,      // (not listed once the area is known to have none)
  count: countHere, on: voxelsOn, set: setVoxels,
});
// (tests and measuring: what is drawn now)
export const _state = () => {
  const by = [0, 0, 0, 0, 0, 0, 0, 0, 0];
  let out = 0, lout = 0;
  if (mv) for (let i = 0; i < mv.st.length; i++) { by[mv.st[i]]++; if (mv.ds[i] === ST.OUT) out++; }
  else if (cur) for (let i = 0; i < cur.count; i++) if (cur.zero[i] === ST.OUT) out++;
  if (exactAns && exactAns.lds) for (let j = 0; j < exactAns.count; j++) if (exactAns.lds[j] === ST.OUT) lout++;
  return { shown, key: cur && cur.key, total: cur ? cur.count : 0, drawn: geo.instanceCount, squares: cur ? cur.squares.length / 4 : 0, visible: mesh.visible,
    at: [at.x, at.z], moving: !!mv, states: { game: by[ST.GAME], moved: by[ST.MOVED], gone: by[ST.GONE], stays: by[ST.STAYS], high: by[ST.HIGH], fell: by[ST.FELL], outside: out, laidOutside: lout },
    laid: exactAns ? exactAns.count : 0, painted: exactAns && exactAns.lst ? exactAns.lst.reduce((n, v) => n + (v === ST.PAINT), 0) : 0, exact: !!exactAns, box: cur && cur.box, edges: [edges.position.toArray(), edges.scale.toArray()], timing: { ...timing } };
};
export const _fill = (x, z) => { if (cur) fill(x, z); };

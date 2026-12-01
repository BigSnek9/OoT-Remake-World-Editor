// editor.scene.highlight(hash, color, {width}) (asked for by the editing tools; MAKER.md sections 7 and 9): an outline around a
// piece's real silhouette, `width` CSS pixels wide, seen through everything (a hovered piece behind a wall still shows
// where it is). color null: off. The editing tools draw a thin pale one on the piece under the mouse and a thick yellow one on the
// grabbed piece; the outline follows the piece while it is previewed (dragged), as it reads the instances' matrices.
//
// How: the highlighted instances are drawn flat into a mask (their colour, and the width in alpha), then one pass over
// the screen rectangle they cover paints the pixels just outside the mask within each one's width. Nothing runs while
// nothing is highlighted; the pass is scissored to the pieces' own rectangle, so a small piece costs a small area.
//
// LINING A HELD PIECE UP (a design decision, 2026-11-13: depth is hard to judge on screen, so what clips through a wall must show):
// - the thick line is only the piece's OUTSIDE edge. The edge of a hole inside it (a web's gaps: mask on every side within
//   INNER_REACH px) is a thin faint line, so the piece itself shows;
// - while a piece is held (grabbedHash), its parts that are BEHIND OR INSIDE the level from where the camera looks are drawn
//   over the frame in see-through red (`clip`). The level's depth for that is drawn here, once a frame while a piece is held,
//   into our own target (the Game look's frame keeps its depth in its own target): the scene without the held piece, without
//   see-through things (water, Trigger Boxes, the arrows), only inside the piece's screen rectangle.
//
// TOUCH LINES (a design decision, 2026-11-24, of a Trigger Box held in a room: with no depth to see, lining boxes up is impossible without
// a line that shows where it touches room walls and floors): while a see-through shape is held (a box, sphere or cylinder: a Logic box, a wall,
// a volume; not a model, which is shaded and has the red tint), its faces are drawn once more over the frame against the same level depth: green where a
// face crosses the level's surface (where the face's depth is the level's under that pixel: a line about 4 px wide, its width from how fast the two depths
// part per pixel), and a faint green over a face lying flat on a wall or floor (within TOUCH_FLUSH). The level's slope per pixel is taken on the side
// with no edge (the smaller step), so a wall's silhouette inside the box draws no line. Its own Visual Helpers switch (visuals.js "touch"), apart from
// Clipping. The level depth pass runs while either is on and something is held, as before.
import * as THREE from "three";
import { objects, shownObject } from "./state.js";
import { instancesOf, outlineShape } from "./scene.js";
import { scene as world } from "./core.js";
import { boneTexture, LV_HEAD } from "./living.js";
import { visual } from "./visuals.js";

const MAXW = 12;   // CSS px
const INNER_REACH = 48;   // CSS px: a gap narrower than this on every side is a hole in the piece (its edge is drawn thin)
const CLIP_DEPTH = 0.03;  // m: a held piece's part this much behind the level is "behind or inside it" (red)
const TOUCH_FLUSH = 0.03; // m: a held shape's face this near the level (either side) lies on it (faint green); more far off, with the depth's precision
const marks = new Map();   // hash -> {rgb: [r, g, b] (0..1, as written), width}

function rgbOf(color) {
  if (Array.isArray(color)) return color.slice(0, 3).map((v) => (v > 1 ? v / 255 : v));
  if (typeof color === "number") return [(color >> 16 & 255) / 255, (color >> 8 & 255) / 255, (color & 255) / 255];
  const s = String(color).trim();
  const m = /^#?([0-9a-f]{6})$/i.exec(s) || /^#?([0-9a-f]{3})$/i.exec(s);
  if (m) {
    const h = m[1].length === 3 ? m[1].replace(/./g, "$&$&") : m[1];
    const n = parseInt(h, 16);
    return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255];
  }
  const c = new THREE.Color();
  try { c.setStyle(s, THREE.SRGBColorSpace); } catch (e) { return [1, 0.83, 0]; }
  const o = {}; c.getRGB(o, THREE.SRGBColorSpace);
  return [o.r, o.g, o.b];
}

export function highlight(hash, color, { width = 2 } = {}) {
  if (!hash) return false;
  if (color === null || color === undefined || color === false) { marks.delete(hash); return false; }
  marks.set(hash, { rgb: rgbOf(color), width: Math.max(0.5, Math.min(MAXW, +width || 2)) });
  return true;
}
export const highlighted = () => [...marks.keys()];
// the red tint on a held piece's hidden parts: on by default; off with the Visual Helpers menu's Clipping switch (visuals.js), or setClipTint(false)
// (a slow machine, or a test); off, its depth pass is not drawn
let clipOn = true, clipFailed = false;
export function setClipTint(on) { clipOn = !!on; }
export const clipTint = () => clipOn && !clipFailed && visual("clip");
let clipsDrawn = 0;
export const clipsLastFrame = () => clipsDrawn;   // (how many of the held piece's parts the last frame drew red: what the tests check, not the switch)
// the touch lines on a held see-through shape: the Visual Helpers menu's Touch lines switch (visuals.js)
let touchFailed = false, touchesDrawn = 0;
export const touchLines = () => !touchFailed && visual("touch");
export const touchesLastFrame = () => touchesDrawn;   // (how many of the held shape's solids the last frame drew touch lines on: what the tests check)
// the grabbed piece: the editing tools draw it with the thick outline (4 px; the hover one is 1.5 px)
export function grabbedHash() {
  let best = null, w = 3;
  for (const [h, m] of marks) if (m.width >= w) { best = h; w = m.width; }
  return best;
}
export function clearHighlights() { marks.clear(); }

// ---------- drawing ----------
let rt = null, maskScene = null, pool = [], quad = null, quadScene = null, quadCam = null;
const _m = new THREE.Matrix4(), _s = new THREE.Sphere(), _v = new THREE.Vector3(), _size = new THREE.Vector2();
const boxGeo = new THREE.BoxGeometry(1, 1, 1);

function setup() {
  maskScene = new THREE.Scene();
  quadScene = new THREE.Scene();
  quadCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    uniforms: { mask: { value: null }, px: { value: new THREE.Vector2() }, dpr: { value: 1 }, maxR: { value: 4 } },
    vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: `
      uniform sampler2D mask; uniform vec2 px; uniform float dpr; uniform float maxR;
      varying vec2 vUv;
      // a pixel outside the mask with the piece on every side of it (8 directions, within ${INNER_REACH} px): a hole in the piece
      bool inside(vec2 uv) {
        for (int k = 0; k < 8; k++) {
          float a = float(k) * 0.78539816;
          vec2 d = vec2(cos(a), sin(a)) * px * dpr;
          bool hit = false;
          for (int j = 1; j <= 6; j++) { if (texture2D(mask, uv + d * float(j) * ${(INNER_REACH / 6).toFixed(1)}).a > 0.0) { hit = true; break; } }
          if (!hit) return false;
        }
        return true;
      }
      void main() {
        if (texture2D(mask, vUv).a > 0.0) discard;   // (inside the piece: the piece shows)
        for (int r = 1; r <= ${MAXW * 3}; r++) {     // (rings outward: the nearest piece pixel within its width)
          float fr = float(r);
          if (fr > maxR) break;
          for (int k = 0; k < 16; k++) {
            float a = float(k) * 0.39269908 + fr * 0.2;
            vec4 s = texture2D(mask, vUv + vec2(cos(a), sin(a)) * fr * px);
            if (s.a > 0.0) {
              float w = s.a * 16.0 * dpr;
              if (fr > w + 0.5) continue;
              if (w >= 3.0 * dpr && inside(vUv)) {   // (the edge of a hole in a thick-lined piece: thin and faint)
                if (fr <= dpr + 0.5) { gl_FragColor = vec4(s.rgb, 0.4); return; }
                discard;
              }
              gl_FragColor = vec4(s.rgb, clamp(w + 1.0 - fr, 0.0, 1.0) * 0.96); return;
            }
          }
        }
        discard;
      }`,
    transparent: true, depthTest: false, depthWrite: false,
  }));
  quad.frustumCulled = false;
  quadScene.add(quad);
}
// (two looks per mask mesh: the shape as stored, and skinned like the living view draws it: an animated enemy's outline
// follows its pose. The skinned one reads the instance's row of the mesh's bone texture; gl_InstanceID is 0 here)
const maskMaterial = (skinned) => new THREE.ShaderMaterial({
  uniforms: { c: { value: new THREE.Vector4() }, uBones: { value: null }, uRow: { value: 0 } },
  vertexShader: skinned
    ? LV_HEAD.replace("int y = gl_InstanceID;", "int y = uRow;").replace("uniform highp sampler2D uBones;", "uniform highp sampler2D uBones; uniform int uRow;") +
      "void main() { gl_Position = projectionMatrix * modelViewMatrix * (lvSkin() * vec4(position, 1.0)); }"
    : "void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
  fragmentShader: "uniform vec4 c; void main() { gl_FragColor = c; }",
  depthTest: false, depthWrite: false, side: THREE.DoubleSide,
});
// ---- the held piece's parts behind or inside the level, in red
let depthRT = null, clipScene = null, clipPool = [];
const ZERO = new THREE.Matrix4().makeScale(0, 0, 0), depthOnly = new THREE.MeshBasicMaterial({ colorWrite: false, side: THREE.DoubleSide });
const clipMaterial = (skinned) => new THREE.ShaderMaterial({
  uniforms: { tDepth: { value: null }, size: { value: new THREE.Vector2() }, near: { value: 0.1 }, far: { value: 1000 }, uBones: { value: null }, uRow: { value: 0 } },
  vertexShader: skinned
    ? LV_HEAD.replace("int y = gl_InstanceID;", "int y = uRow;").replace("uniform highp sampler2D uBones;", "uniform highp sampler2D uBones; uniform int uRow;") +
      "void main() { gl_Position = projectionMatrix * modelViewMatrix * (lvSkin() * vec4(position, 1.0)); }"
    : "void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
  fragmentShader: `#include <packing>
    uniform sampler2D tDepth; uniform vec2 size; uniform float near; uniform float far;
    void main() {
      float zs = -perspectiveDepthToViewZ(texture2D(tDepth, gl_FragCoord.xy / size).x, near, far), zp = -perspectiveDepthToViewZ(gl_FragCoord.z, near, far);
      if (zp <= zs + ${CLIP_DEPTH.toFixed(3)}) discard;   // (in front of the level: the piece as it is)
      gl_FragColor = vec4(1.0, 0.12, 0.08, 0.5);
    }`,
  transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide,
});
// ---- a held see-through shape's touch lines (TOUCH LINES above): its solid drawn over the frame, green where it meets the level
const TOUCH_GEO = {};   // (the solids of scene.js outlineShape, made once and shared)
function touchGeo(shape) {
  if (!TOUCH_GEO[shape]) {
    TOUCH_GEO[shape] = shape === "box" ? boxGeo : shape === "sphere" ? new THREE.SphereGeometry(0.5, 48, 24) : shape === "ball" ? new THREE.SphereGeometry(1, 48, 24)
      : shape === "cylinder" ? new THREE.CylinderGeometry(0.5, 0.5, 1, 48) : null;
  }
  return TOUCH_GEO[shape];
}
const touchMaterial = new THREE.ShaderMaterial({
  uniforms: { tDepth: { value: null }, size: { value: new THREE.Vector2() }, near: { value: 0.1 }, far: { value: 1000 }, dpr: { value: 1 } },
  vertexShader: "void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
  fragmentShader: `#include <packing>
    uniform sampler2D tDepth; uniform vec2 size; uniform float near; uniform float far; uniform float dpr;
    float zAt(vec2 c) { return -perspectiveDepthToViewZ(texture2D(tDepth, c / size).x, near, far); }
    void main() {
      vec2 c = gl_FragCoord.xy;
      float zs = zAt(c);
      if (zs > far * 0.999) discard;   // (no level under this pixel: the sky)
      float zp = -perspectiveDepthToViewZ(gl_FragCoord.z, near, far), d = zp - zs;
      // (the level's step to the next pixel: the smaller of the two sides, so the edge of a wall in front is not a slope)
      float l = zAt(c - vec2(1.0, 0.0)), r = zAt(c + vec2(1.0, 0.0)), b = zAt(c - vec2(0.0, 1.0)), t = zAt(c + vec2(0.0, 1.0));
      float gx = abs(r - zs) < abs(zs - l) ? r - zs : zs - l, gy = abs(t - zs) < abs(zs - b) ? t - zs : zs - b;
      float g = length(vec2(dFdx(zp) - gx, dFdy(zp) - gy));   // (how far the face and the level part per pixel)
      float flushAt = ${TOUCH_FLUSH.toFixed(3)} + zs * 0.0004;
      float line = g > flushAt * 0.15 ? 1.0 - smoothstep(dpr * 1.6, dpr * 2.6, abs(d) / g) : 0.0;   // (a crossing: about 2 px either side, a bold line)
      float flush = abs(d) < flushAt ? 0.3 : 0.0;   // (lying on it)
      float a = max(line * 0.95, flush);
      if (a <= 0.0) discard;
      gl_FragColor = vec4(0.25, 1.0, 0.45, a);
    }`,
  transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide,
});
const touchPool = [];
function touchMesh(i) {
  if (!touchPool[i]) {
    const m = new THREE.Mesh(boxGeo, touchMaterial);
    m.matrixAutoUpdate = false;
    m.frustumCulled = false;
    m.renderOrder = 1;   // (over the red)
    touchPool[i] = m;
  }
  return touchPool[i];
}
// the held object's see-through solids, set on the pooled touch meshes: its outline's solid (scene.js outlineShape), else its see-through faint
// meshes (a box's fill). A model (an opaque mesh) has none. -> how many
const _tm = new THREE.Matrix4();
function touchSolids(hash, a0) {
  const ents = instancesOf(hash) || [];
  let n = 0;
  for (const e of ents) {
    if (!e.lines || !e.fn) continue;
    const geo = touchGeo(outlineShape(e.pts));
    if (!geo) continue;
    const m = touchMesh(n++);
    m.geometry = geo; m.matrix.copy(e.fn(shownObject(a0))); m.matrixWorld.copy(m.matrix);
  }
  if (n) return n;
  for (const e of ents) {
    const mat = e.mesh && e.mesh.material;
    if (!mat || Array.isArray(mat) || !mat.transparent || mat.colorWrite === false || mat.visible === false) continue;
    e.mesh.updateMatrixWorld();
    e.mesh.getMatrixAt(e.i, _tm);
    const m = touchMesh(n++);
    m.geometry = e.mesh.geometry; m.matrix.multiplyMatrices(e.mesh.matrixWorld, _tm); m.matrixWorld.copy(m.matrix);
  }
  return n;
}
function clipMesh(i) {
  if (!clipPool[i]) {
    const m = new THREE.Mesh(boxGeo, clipMaterial(false));
    m.userData.plain = m.material;
    m.userData.skinned = clipMaterial(true);
    m.matrixAutoUpdate = false;
    m.frustumCulled = false;
    clipPool[i] = m;
  }
  return clipPool[i];
}
// the level's depth inside the rectangle (drawing-buffer pixels), without the held instances and without see-through things
function levelDepth(renderer, camera, held, W, H, sx, sy, sw, sh) {
  if (!depthRT || depthRT.width !== W || depthRT.height !== H) {
    if (depthRT) depthRT.dispose();
    depthRT = new THREE.WebGLRenderTarget(W, H, { minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    depthRT.depthTexture = new THREE.DepthTexture(W, H);
  }
  const moved = [], hid = [], k = new THREE.Matrix4();
  for (const e of held) {
    if (!(e.mesh && e.mesh.isInstancedMesh)) continue;
    e.mesh.getMatrixAt(e.i, k);
    moved.push([e, k.clone()]);
    e.mesh.setMatrixAt(e.i, ZERO);
    e.mesh.instanceMatrix.needsUpdate = true;
  }
  world.traverse((o) => {
    if (o.name === "grass" && o.visible) { o.visible = false; hid.push(o); return; }   // (grass is not a wall: grass.js's group)
    if (!o.visible || !(o.isMesh || o.isLine || o.isPoints || o.isSprite)) return;
    const m = Array.isArray(o.material) ? o.material[0] : o.material;
    if (!o.isMesh || !m || m.visible === false || m.transparent || m.depthWrite === false || m.colorWrite === false || (o.userData && o.userData.pick)) { o.visible = false; hid.push(o); }   // (m.visible false: a shape only there to be clicked. The override material would draw it: a red cube seen inside a Crystal Switch)
  });
  const was = { target: renderer.getRenderTarget(), auto: renderer.autoClear, layers: camera.layers.mask, bg: world.background, over: world.overrideMaterial, shadows: renderer.shadowMap.autoUpdate };
  try {
    camera.layers.set(0);
    world.background = null; world.overrideMaterial = depthOnly; renderer.shadowMap.autoUpdate = false;
    depthRT.scissor.set(sx, sy, sw, sh); depthRT.scissorTest = true;
    renderer.setRenderTarget(depthRT);
    renderer.autoClear = true;
    renderer.render(world, camera);
  } finally {
    world.background = was.bg; world.overrideMaterial = was.over; renderer.shadowMap.autoUpdate = was.shadows;
    camera.layers.mask = was.layers;
    renderer.autoClear = was.auto;
    renderer.setRenderTarget(was.target);
    for (const o of hid) o.visible = true;
    for (const [e, m] of moved) { e.mesh.setMatrixAt(e.i, m); e.mesh.instanceMatrix.needsUpdate = true; }
  }
}
function maskMesh(i) {
  if (!pool[i]) {
    const m = new THREE.Mesh(boxGeo, maskMaterial(false));
    m.userData.plain = m.material;
    m.userData.skinned = maskMaterial(true);
    m.matrixAutoUpdate = false;
    m.frustumCulled = false;
    pool[i] = m;
  }
  return pool[i];
}

// after the frame is drawn (main.js): the outlines over it
export function renderHighlights(renderer, camera) {
  clipsDrawn = 0; touchesDrawn = 0;
  if (!marks.size) return;
  if (!maskScene) setup();
  renderer.getDrawingBufferSize(_size);
  const W = _size.x, H = _size.y, dpr = renderer.getPixelRatio();
  if (!rt || rt.width !== W || rt.height !== H) {
    if (rt) rt.dispose();
    rt = new THREE.WebGLRenderTarget(W, H, { minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false });
  }
  // the instances, and the screen rectangle they cover (with the outline's room)
  let n = 0, maxW = 0, x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  // (the Clipping switch, clipTint(): before, this read clipOn alone, so the Visual Helpers switch changed nothing drawn; a reported bug, 2026-11-24:
  // the red clipping glow could not be turned off, and it hid the view)
  const heldHash = clipTint() ? grabbedHash() : null, held = [];
  const touchHash = touchLines() ? grabbedHash() : null;   // (its own switch: the touch lines show with the red off)
  const cover = (mw, geo) => {
    if (!geo.boundingSphere) geo.computeBoundingSphere();
    _s.copy(geo.boundingSphere).applyMatrix4(mw);
    _v.copy(_s.center).applyMatrix4(camera.matrixWorldInverse);
    if (_v.z - _s.radius > -camera.near) return false;   // (all behind the camera)
    const d = -_v.z;
    if (d <= _s.radius) { x0 = 0; y0 = 0; x1 = W; y1 = H; return true; }   // (the camera inside it: everywhere)
    // (the camera's own projection, so a view offset (core.js: the canvas is part of a wider frame when a dock is out) is counted)
    const P = camera.projectionMatrix.elements, k = _s.radius / Math.sqrt(d * d - _s.radius * _s.radius);
    const cx = (P[0] * _v.x + P[8] * _v.z) / d, cy = (P[5] * _v.y + P[9] * _v.z) / d, rx = P[0] * k, ry = P[5] * k;
    x0 = Math.min(x0, (cx - rx + 1) / 2 * W); x1 = Math.max(x1, (cx + rx + 1) / 2 * W);
    y0 = Math.min(y0, (cy - ry + 1) / 2 * H); y1 = Math.max(y1, (cy + ry + 1) / 2 * H);
    return true;
  };
  for (const [hash, mk] of marks) {
    const a0 = objects.get(hash);
    if (!a0) { marks.delete(hash); continue; }
    const ents = instancesOf(hash) || [];
    const shapes = ents.filter((e) => e.mesh && e.mesh.material && !(e.mesh.material.colorWrite === false) && !(Array.isArray(e.mesh.material) ? false : e.mesh.material.userData && e.mesh.material.userData.noColor));
    const use = shapes.length ? shapes : ents.filter((e) => e.mesh || e.lines);
    for (const e of use) {
      const m = maskMesh(n);
      const bones = e.mesh && e.mesh.geometry.attributes.aBone ? boneTexture(e.mesh) : null;
      m.material = bones ? m.userData.skinned : m.userData.plain;
      if (bones) { m.material.uniforms.uBones.value = bones; m.material.uniforms.uRow.value = e.i; }
      if (e.mesh) {
        e.mesh.updateMatrixWorld();
        e.mesh.getMatrixAt(e.i, _m);
        m.geometry = e.mesh.geometry;
        m.matrix.multiplyMatrices(e.mesh.matrixWorld, _m);
      } else {   // (an object drawn as lines: its box)
        m.geometry = boxGeo;
        m.matrix.copy(e.fn(shownObject(a0)));
      }
      m.matrixWorld.copy(m.matrix);
      if (!cover(m.matrixWorld, m.geometry)) continue;
      m.material.uniforms.c.value.set(mk.rgb[0], mk.rgb[1], mk.rgb[2], mk.width / 16);
      maskScene.add(m);
      if (hash === heldHash && e.mesh) held.push({ mesh: e.mesh, i: e.i, bones, geometry: m.geometry, matrix: m.matrix.clone() });
      maxW = Math.max(maxW, mk.width);
      n++;
    }
  }
  for (let i = n; i < pool.length; i++) if (pool[i].parent) maskScene.remove(pool[i]);
  if (!n) return;
  // (the held see-through shape's solids; each one's screen rectangle counts too: a look zone's ball is wider than the box its outline is masked with)
  let touches = 0;
  const touchA = touchHash ? objects.get(touchHash) : null;
  if (touchA) {
    try { touches = touchSolids(touchHash, touchA); for (let i = 0; i < touches; i++) cover(touchPool[i].matrixWorld, touchPool[i].geometry); }
    catch (err) { touches = 0; touchFailed = true; console.warn("highlight: the touch lines are off", err); }
  }
  const pad = Math.ceil(maxW * dpr) + 2;
  const sx = Math.max(0, Math.floor(x0) - pad), sy = Math.max(0, Math.floor(y0) - pad);
  const sw = Math.min(W, Math.ceil(x1) + pad) - sx, sh = Math.min(H, Math.ceil(y1) + pad) - sy;
  if (sw <= 0 || sh <= 0) return;
  let clips = 0;
  if (held.length || touches) {   // (the level's depth under the held piece, then the piece's meshes over it)
    try {
      levelDepth(renderer, camera, held, W, H, sx, sy, sw, sh);
      if (!clipScene) clipScene = new THREE.Scene();
      const tu = touchMaterial.uniforms;
      tu.tDepth.value = depthRT.depthTexture; tu.size.value.set(W, H); tu.near.value = camera.near; tu.far.value = camera.far; tu.dpr.value = dpr;
      for (let i = 0; i < touches; i++) clipScene.add(touchPool[i]);
      for (const e of held) {
        const m = clipMesh(clips++);
        m.material = e.bones ? m.userData.skinned : m.userData.plain;
        const u = m.material.uniforms;
        if (e.bones) { u.uBones.value = e.bones; u.uRow.value = e.i; }
        u.tDepth.value = depthRT.depthTexture; u.size.value.set(W, H); u.near.value = camera.near; u.far.value = camera.far;
        m.geometry = e.geometry;
        m.matrix.copy(e.matrix); m.matrixWorld.copy(e.matrix);
        clipScene.add(m);
      }
    } catch (err) { clips = 0; touches = 0; if (!clipFailed) { clipFailed = true; console.warn("highlight: the behind-the-level tint is off", err); } }
  }
  if (clipScene) for (let i = clips; i < clipPool.length; i++) if (clipPool[i].parent) clipScene.remove(clipPool[i]);
  if (clipScene) for (let i = touches; i < touchPool.length; i++) if (touchPool[i].parent) clipScene.remove(touchPool[i]);
  const was = { target: renderer.getRenderTarget(), auto: renderer.autoClear, color: renderer.getClearColor(new THREE.Color()), alpha: renderer.getClearAlpha(),
    bg: maskScene.background };
  // (the scissor is in drawing-buffer pixels; three's setScissor takes CSS pixels and scales by the pixel ratio)
  const cs = (v) => v / dpr;
  rt.scissorTest = false;   // (all of it cleared: the pass reads a little past its rectangle)
  renderer.setRenderTarget(rt);
  renderer.setClearColor(0x000000, 0);
  renderer.clear(true, false, false);
  renderer.render(maskScene, camera);
  renderer.setRenderTarget(null);
  renderer.autoClear = false;
  quad.material.uniforms.mask.value = rt.texture;
  quad.material.uniforms.px.value.set(1 / W, 1 / H);
  quad.material.uniforms.dpr.value = dpr;
  quad.material.uniforms.maxR.value = Math.ceil(maxW * dpr) + 1;
  renderer.setScissorTest(true);
  renderer.setScissor(cs(sx), cs(sy), cs(sw), cs(sh));
  clipsDrawn = clips; touchesDrawn = touches;
  if (clips || touches) renderer.render(clipScene, camera);   // (red where the held piece is behind or inside the level; green where a held box touches it)
  renderer.render(quadScene, quadCam);
  renderer.setScissorTest(false);
  renderer.autoClear = was.auto;
  renderer.setClearColor(was.color, was.alpha);
  renderer.setRenderTarget(was.target);
}

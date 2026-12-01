// How logic is drawn (design section 5 "What is drawn"; B5): fixed-size family glyphs on thin stems, count bubbles where
// distant points crowd, rails as thin lines with chevrons, link colours by kind, always-on exit chips, and the near
// face of a selected volume. scene.draw() / drawSelection() build these; overlayTick() (every frame, from main.js) keeps
// the screen-space parts (chips, bubbles, near face) in step with the camera, and does nothing while nothing moved.
import * as THREE from "three";
import { S, $, el, ROLE_COLOR, objects, groupsOf, GROUP_LINES } from "./state.js";
import { scene, camera, canvas, renderer, asOverlay } from "./core.js";
import { familyOf } from "./families.js";
import { heightAt } from "./terrain.js";
import { wallShown } from "./walls.js";
import { boxHidden, oobDrawn } from "./boxkinds.js";

// ---------- which logic is drawn ----------
// Follow the selection (default): the selection's own logic and whatever it links to or is linked from. A family
// switched on in Layers is always drawn. A search or filter chip shows what it matches. The selection is always drawn.
export function touchedBySelection() {
  const t = new Set();
  for (const h of S.selection) {
    t.add(h);
    const a = objects.get(h);
    if (!a) continue;
    for (const l of a.links || []) t.add(l.to);
    for (const x of S.incoming.get(h) || []) t.add(x);
    for (const g of groupsOf(h)) if (g.members.length <= GROUP_LINES + 1) for (const m of g.members) t.add(m.hash);      // (the game's logic groups: the exit's walk-in box)
  }
  return t;
}
export function logicDrawn(a, touched) {
  if (a.role !== "Logic") return oobDrawn(a);      // (a Safe / Kill Box on a map with no Area of its own: its own switch, boxkinds.js)
  const fam = familyOf(a.type).id;
  // (a wall that does not stop Link: only with its own switch, walls.js; a kind switched off in the Hidden Boxes & Wires list: not, boxkinds.js)
  if (S.logicShow.has(fam) && (fam !== "walls" || wallShown(a)) && !boxHidden(a)) return true;
  if (S.search.trim() || S.chips.size) return true;
  return touched.has(a.hash) && (S.logicFollow || S.selection.includes(a.hash));
}

// ---------- link colours: one per link name (kind) ----------
const LINK_COLOURS = ["#A898FF", "#4DD4E6", "#FFA94D", "#F47C9B", "#46C487", "#D9C48A", "#9CC2FF"];
export function linkColour(name) { let h = 0; for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) | 0; return LINK_COLOURS[Math.abs(h) % LINK_COLOURS.length]; }

// ---------- glyph atlas: one 64 px cell per family, plus the selection ring and exits ----------
const CELLS = ["triggers", "walk", "walls", "camera", "spawn", "env", "other", "ring", "exit"];
let atlas = null;
function glyphAtlas() {
  if (atlas) return atlas;
  const N = CELLS.length, c = document.createElement("canvas");
  c.width = 64 * N; c.height = 64;
  const g = c.getContext("2d");
  CELLS.forEach((id, i) => {
    g.save();
    g.translate(i * 64 + 32, 32);
    const path = new Path2D();
    switch (id) {
      case "triggers": path.moveTo(0, -22); path.lineTo(20, 0); path.lineTo(0, 22); path.lineTo(-20, 0); path.closePath(); break;
      case "walk": path.arc(0, 0, 17, 0, Math.PI * 2); break;
      case "walls": path.rect(-8, -22, 16, 44); break;
      case "camera": path.rect(-19, -19, 38, 38); path.rect(-9, -9, 18, 18); break;
      case "spawn": path.rect(-6, -21, 12, 42); path.rect(-21, -6, 42, 12); break;
      case "env": for (let k = 0; k < 3; k++) { const a = k * Math.PI / 3, dx = Math.cos(a), dy = Math.sin(a); path.moveTo(-dx * 21 - dy * 5, -dy * 21 + dx * 5); path.lineTo(dx * 21 - dy * 5, dy * 21 + dx * 5); path.lineTo(dx * 21 + dy * 5, dy * 21 - dx * 5); path.lineTo(-dx * 21 + dy * 5, -dy * 21 - dx * 5); path.closePath(); } break;
      case "other": path.rect(-16, -16, 32, 32); break;
      case "ring": path.arc(0, 0, 25, 0, Math.PI * 2); path.arc(0, 0, 19, 0, Math.PI * 2, true); break;
      case "exit": path.moveTo(-14, -20); path.lineTo(18, 0); path.lineTo(-14, 20); path.closePath(); break;
    }
    // red = how much of the family colour; alpha = coverage (the dark rim keeps glyphs readable on any ground)
    g.lineJoin = "round";
    g.strokeStyle = "rgba(0,0,0,0.85)"; g.lineWidth = 8;
    g.stroke(path);
    g.fillStyle = "#fff";
    g.fill(path, "evenodd");
    g.restore();
  });
  atlas = new THREE.CanvasTexture(c);
  atlas.colorSpace = THREE.NoColorSpace;
  atlas.generateMipmaps = false;
  atlas.minFilter = atlas.magFilter = THREE.LinearFilter;
  return atlas;
}
export const GLYPH_PX = 16;   // css px on screen, whatever the distance
function glyphMaterial(size = GLYPH_PX) {
  const m = new THREE.ShaderMaterial({
    uniforms: { atlas: { value: glyphAtlas() }, cells: { value: CELLS.length }, size: { value: size * renderer.getPixelRatio() } },
    vertexShader: `attribute float glyph; attribute vec3 tint; attribute float gone;
      uniform float size; varying vec3 vTint; varying float vGlyph;
      void main() { vTint = tint; vGlyph = glyph; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_PointSize = gone > 0.5 ? 0.0 : size; }`,
    fragmentShader: `uniform sampler2D atlas; uniform float cells; varying vec3 vTint; varying float vGlyph;
      void main() { vec4 t = texture2D(atlas, vec2((vGlyph + gl_PointCoord.x) / cells, 1.0 - gl_PointCoord.y));
        if (t.a < 0.08) discard; gl_FragColor = vec4(mix(vec3(0.05), vTint, t.r), t.a); }`,
    transparent: true, depthWrite: false,
  });
  return m;
}
const cellOf = (a) => a.role === "Exits" ? CELLS.indexOf("exit") : Math.max(0, CELLS.indexOf(familyOf(a.type).id === "other" ? "other" : familyOf(a.type).id));

// ---------- the glyph layer (what scene.draw() calls for point-like logic and exits) ----------
let glyphs = null;   // {points, list, pos (Float32Array), gone (attribute)}
export function clearGlyphs() { glyphs = null; bubbleState.key = ""; for (const b of bubbles) b.remove(); bubbles.length = 0; }
// returns the three.js objects to add to the scene (the caller owns and disposes them)
export function glyphLayer(list) {
  if (!list.length) { glyphs = null; return []; }
  const n = list.length, pos = new Float32Array(n * 3), tint = new Float32Array(n * 3), gly = new Float32Array(n), gone = new Float32Array(n);
  list.forEach((a, i) => {
    pos.set(a.p, i * 3);
    const c = ROLE_COLOR[a.role] || ROLE_COLOR.Logic;
    tint.set([c.r, c.g, c.b], i * 3);
    gly[i] = cellOf(a);
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("tint", new THREE.BufferAttribute(tint, 3));
  g.setAttribute("glyph", new THREE.BufferAttribute(gly, 1));
  const goneAttr = new THREE.BufferAttribute(gone, 1);
  g.setAttribute("gone", goneAttr);
  g.computeBoundingSphere();
  const points = new THREE.Points(g, glyphMaterial());
  points.renderOrder = 4;
  points.frustumCulled = false;
  points.userData.ownMaterial = true;
  glyphs = { points, list, pos, gone: goneAttr };
  bubbleState.key = "";
  const out = [points];
  // thin stems to the ground (the heightmap; areas without one, such as dungeons, get none)
  const stem = [];
  if (S.terrainTiles && S.terrainTiles.length) for (const a of list) {
    const h = heightAt(a.p[0], a.p[2], a.p[1]);
    if (h !== null && a.p[1] - h > 0.3 && a.p[1] - h < 80) stem.push(a.p[0], a.p[1], a.p[2], a.p[0], h, a.p[2]);
  }
  if (stem.length) {
    const sg = new THREE.BufferGeometry();
    sg.setAttribute("position", new THREE.Float32BufferAttribute(stem, 3));
    const lines = new THREE.LineSegments(sg, new THREE.LineBasicMaterial({ color: ROLE_COLOR.Logic, transparent: true, opacity: 0.45, depthWrite: false }));
    lines.userData.ownMaterial = true;
    out.push(lines);
  }
  return out;
}
// a glyph's on-screen position follows a preview move
export function moveGlyph(hash, p) {
  if (!glyphs) return false;
  const i = glyphs.list.findIndex((a) => a.hash === hash);
  if (i < 0) return false;
  const attr = glyphs.points.geometry.attributes.position;
  attr.setXYZ(i, p[0], p[1], p[2]);
  attr.needsUpdate = true;
  glyphs.pos.set(p, i * 3);
  bubbleState.key = "";
  return true;
}

// ---------- picking glyphs: in screen space, as they are a fixed size ----------
const v3 = new THREE.Vector3();
export function pickGlyph(clientX, clientY, canPick) {
  if (!glyphs || !glyphs.points.visible) return null;
  const r = canvas.getBoundingClientRect();
  let best = null;
  for (let i = 0; i < glyphs.list.length; i++) {
    if (glyphs.gone.array[i] > 0.5) continue;
    v3.fromArray(glyphs.pos, i * 3);
    const d = v3.distanceTo(camera.position);
    v3.project(camera);
    if (v3.z > 1 || v3.z < -1) continue;
    const sx = (v3.x + 1) / 2 * r.width + r.left, sy = (1 - v3.y) / 2 * r.height + r.top;
    if (Math.hypot(sx - clientX, sy - clientY) > GLYPH_PX * 0.6) continue;
    const a = glyphs.list[i];
    if (canPick && !canPick(a)) continue;
    if (!best || d < best.distance) best = { hash: a.hash, distance: d };
  }
  return best;
}

// ---------- screen overlay: chips (exits, link kinds, badges) and count bubbles ----------
const chips = new Map();   // group -> [{p: Vector3, el, far}]
export function setChips(group, list) {
  for (const c of chips.get(group) || []) c.el.remove();
  const box = $("labels");
  const made = [];
  if (box) for (const c of list) {
    const e = el("div", "chip-label " + (c.cls || ""));
    if (c.colour) e.style.setProperty("--c", c.colour);
    e.textContent = c.text;
    box.append(e);
    made.push({ p: new THREE.Vector3(...c.p), el: e, far: c.far || 1e9 });
  }
  chips.set(group, made);
  bubbleState.key = "";
}
export function clearChips() { for (const g of [...chips.keys()]) setChips(g, []); }

const bubbles = [];
const bubbleState = { key: "", expanded: null, mouse: null };
const BUBBLE_FROM = 60;   // m: nearer than this, points never merge
const CELL = 44;          // px: points closer than this on screen merge into one bubble
addEventListener("pointermove", (e) => { bubbleState.mouse = [e.clientX, e.clientY]; });

// the near face of a selected volume fills at 16%
let face = null, faceBox = null;
export function setNearFace(matrix) {
  faceBox = matrix ? matrix.clone() : null;
  if (!face) {
    face = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.16, depthWrite: false, side: THREE.DoubleSide }));
    face.matrixAutoUpdate = false;
    face.renderOrder = 9;
    asOverlay(face);
  }
  if (faceBox && !face.parent) scene.add(face);
  if (!faceBox && face.parent) scene.remove(face);
  bubbleState.key = "";
}

const lastCam = new THREE.Matrix4();
export function overlayTick() {
  const r = canvas.getBoundingClientRect();
  const key = camera.matrixWorld.elements.join(",") + r.width + "x" + r.height + (bubbleState.expanded ? "e" : "");
  if (bubbleState.expanded && bubbleState.mouse) {   // (an expanded bubble folds again once the mouse leaves it)
    const [x, y] = bubbleState.expanded.at;
    if (Math.hypot(bubbleState.mouse[0] - x, bubbleState.mouse[1] - y) > 80) { bubbleState.expanded = null; bubbleState.key = ""; }
  }
  if (key === bubbleState.key) return;
  bubbleState.key = key;
  lastCam.copy(camera.matrixWorld);
  const hideHelpers = S.look === "game";
  // chips
  for (const list of chips.values()) for (const c of list) {
    const d = c.p.distanceTo(camera.position);
    v3.copy(c.p).project(camera);
    const on = v3.z < 1 && v3.z > -1 && Math.abs(v3.x) < 1.05 && Math.abs(v3.y) < 1.05 && d < c.far;      // (the game's look sets only the chips its list shows, scene.js)
    c.el.hidden = !on;
    if (on) { c.el.style.left = (v3.x + 1) / 2 * r.width + "px"; c.el.style.top = (1 - v3.y) / 2 * r.height + "px"; }
  }
  // the selected volume's face toward the camera
  if (face && faceBox) {
    const inv = faceBox.clone().invert();
    const c = camera.position.clone().applyMatrix4(inv);
    const ax = Math.abs(c.x) >= Math.abs(c.y) && Math.abs(c.x) >= Math.abs(c.z) ? "x" : Math.abs(c.y) >= Math.abs(c.z) ? "y" : "z";
    const s = Math.sign(c[ax]) || 1;
    const local = new THREE.Matrix4();
    if (ax === "x") local.makeRotationY(Math.PI / 2); else if (ax === "y") local.makeRotationX(-Math.PI / 2);
    local.setPosition(ax === "x" ? s * 0.5 : 0, ax === "y" ? s * 0.5 : 0, ax === "z" ? s * 0.5 : 0);
    face.matrix.copy(faceBox).multiply(local);
    face.matrixWorldNeedsUpdate = true;
    face.visible = !hideHelpers;
  }
  // count bubbles
  if (!glyphs) { for (const b of bubbles) b.hidden = true; return; }
  const n = glyphs.list.length, gone = glyphs.gone.array, cells = new Map();
  const sel = new Set(S.selection), exp = bubbleState.expanded ? bubbleState.expanded.members : null;
  const was = gone.slice();
  gone.fill(0);
  const sx = new Float32Array(n), sy = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    v3.fromArray(glyphs.pos, i * 3);
    const d = v3.distanceTo(camera.position);
    v3.project(camera);
    sx[i] = (v3.x + 1) / 2 * r.width; sy[i] = (1 - v3.y) / 2 * r.height;
    const h = glyphs.list[i].hash;
    if (d < BUBBLE_FROM || v3.z > 1 || v3.z < -1 || sel.has(h) || (exp && exp.has(h))) continue;
    if (sx[i] < 0 || sy[i] < 0 || sx[i] > r.width || sy[i] > r.height) continue;
    const k = Math.floor(sx[i] / CELL) + "," + Math.floor(sy[i] / CELL);
    if (!cells.has(k)) cells.set(k, []);
    cells.get(k).push(i);
  }
  let used = 0;
  const box = $("labels");
  for (const idx of cells.values()) {
    if (idx.length < 3) continue;      // (in either look: the glyphs show in the game's too, scene.js)
    let x = 0, y = 0;
    for (const i of idx) { gone[i] = 1; x += sx[i]; y += sy[i]; }
    x /= idx.length; y /= idx.length;
    let b = bubbles[used];
    if (!b && box) {
      b = el("div", "bubble");
      b.addEventListener("pointerenter", () => {
        const rr = canvas.getBoundingClientRect();
        bubbleState.expanded = { at: [rr.left + parseFloat(b.style.left), rr.top + parseFloat(b.style.top)], members: new Set(b._members) };
        bubbleState.key = "";
      });
      box.append(b);
      bubbles.push(b);
    }
    if (!b) break;
    b._members = idx.map((i) => glyphs.list[i].hash);
    b.textContent = String(idx.length);
    b.title = `${idx.length} logic points`;
    b.style.left = x + "px"; b.style.top = y + "px";
    b.hidden = false;
    used++;
  }
  for (let i = used; i < bubbles.length; i++) bubbles[i].hidden = true;
  let changed = false;
  for (let i = 0; i < n && !changed; i++) if (was[i] !== gone[i]) changed = true;
  if (changed) glyphs.gone.needsUpdate = true;
}

// ---------- rails: thin white lines with chevrons pointing along them ----------
export function railsFor(touched) {
  const rails = (S.data && S.data.rails) || [];
  if (!rails.length) return [];
  if (S.logicShow.has("walk")) return rails;
  const want = new Set();
  for (const h of touched) {
    const a = objects.get(h);
    if (a && a.raw && Array.isArray(a.raw.Rails)) for (const x of a.raw.Rails) if (x && x.Dst) want.add(String(x.Dst).toLowerCase());
  }
  return rails.filter((r) => want.has(String(r.Hash).toLowerCase()));
}
export function railLayer(rails) {
  const pts = [];
  const up = new THREE.Vector3(0, 1, 0), a = new THREE.Vector3(), b = new THREE.Vector3(), d = new THREE.Vector3(), side = new THREE.Vector3(), q = new THREE.Vector3();
  for (const rail of rails) {
    const P = (rail.Points || []).map((p) => p.Translate).filter(Boolean);
    const segs = P.length - 1 + (rail.IsClosed && P.length > 2 ? 1 : 0);
    for (let i = 0; i < segs; i++) {
      a.fromArray(P[i]); b.fromArray(P[(i + 1) % P.length]);
      pts.push(a.x, a.y, a.z, b.x, b.y, b.z);
      const len = a.distanceTo(b);
      if (len < 0.01) continue;
      d.subVectors(b, a).normalize();
      side.crossVectors(d, up);
      if (side.lengthSq() < 1e-4) side.set(1, 0, 0);
      side.normalize();
      const step = Math.max(2.5, len / 40), size = Math.min(0.6, len / 4);
      for (let t = step / 2; t < len; t += step) {
        q.copy(a).addScaledVector(d, t);
        const tip = q.clone().addScaledVector(d, size * 0.5);
        for (const s of [1, -1]) {
          const tail = q.clone().addScaledVector(d, -size * 0.5).addScaledVector(side, s * size * 0.6);
          pts.push(tail.x, tail.y, tail.z, tip.x, tip.y, tip.z);
        }
      }
    }
  }
  if (!pts.length) return [];
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  const lines = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.85, depthWrite: false }));
  lines.renderOrder = 3;
  lines.userData.ownMaterial = true;
  return [lines];
}

// ---------- the selection ring on point-like objects ----------
export function ringLayer(list, colour = null) {
  if (!list.length) return [];
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(list.flatMap((a) => a.p), 3));
  g.setAttribute("tint", new THREE.Float32BufferAttribute(list.flatMap(() => colour ? [colour.r, colour.g, colour.b] : [1, 1, 1]), 3));
  g.setAttribute("glyph", new THREE.Float32BufferAttribute(list.map(() => CELLS.indexOf("ring")), 1));
  g.setAttribute("gone", new THREE.Float32BufferAttribute(list.map(() => 0), 1));
  const m = glyphMaterial(GLYPH_PX + 12);
  m.depthTest = false;
  const p = new THREE.Points(g, m);
  p.renderOrder = 11;
  p.frustumCulled = false;
  return [p];
}

// ---------- exits: an always-on chip naming where they lead ----------
export function exitChips(list) {
  const out = [];
  for (const a of list) {
    const d = (a.raw && a.raw.Dynamic) || {};
    const k = Object.keys(d).find((x) => x.startsWith("NextBanc") && typeof d[x] === "string" && d[x]);
    const to = k ? String(d[k]).split("/").pop().replace(/\.bcett.*$/, "").replace(/_(Child|Adult)$/, "") : null;
    out.push({ p: [a.p[0], a.p[1] + 2, a.p[2]], text: to ? `Exit · ${to.replace(/([a-z])([A-Z])/g, "$1 $2")}` : "Exit", cls: "exit", far: 400 });
  }
  return out;
}

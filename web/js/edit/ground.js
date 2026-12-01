// YOUR OWN GROUND (a design decision, 2026-11-16; this is the second try): a brush that raises and lowers the area's own heightmap
// terrain. The Ground button on the left bar opens a small panel (docked under the Toolbox, both open at once). While its Raise or Lower is on, a drag
// on the view raises (lowers) the ground under the mouse, Shift the other way; Esc, picking a piece or starting to place one turns the brush off and
// the view picks, places and moves pieces as ever, the panel staying open (a design decision, 2026-11-16). Each stroke is one undo step: changes.addGround(scene, stamps), the level's `ground` (oot/ground.py builds it into the area's own
// terrain tiles, every level of detail). The view draws it as it goes (terrain.js showGround). Areas with no heightmap (rooms, dungeons) say so.
// Seen in the game (2026-11-16): the hill draws, but Link walked through it and the grass stayed low. The build now also moves the
// area's floor (its baked collision, oot/phive.py) and its grass (oot/ground.py plants). Seen next: Link walks up hills of every steepness and the grass
// is on them, but parts of a hill went see-through and flickered: the tiles' stored height boxes (the .tscb) were the old ground's, now widened by the
// build (oot/ground.py bounds); that fix is not seen in the game yet. Its light is the old ground's.
// FLATTEN (a design decision, 2026-11-16): a stroke takes the ground's height where it begins and brings
// the ground under the brush toward it, up or down, a share of the way each step (Pull), with a smooth edge: stamps [x, z, r, k, to]. While
// flattening, the ring lies flat at that height, so what stands above it and what lies below it can be seen.
// THE FACELIFT (a design decision, 2026-11-17: finer control and a tidier panel; a slider that made everything but the ground see-through was
// tried, then dropped, as it did not work): four tools in one row (Raise, Lower, Flatten, Smooth); every setting a slider and a box to type
// in, finer than before (Size from 0.5 m, Height from 5 cm); Flatten levels to where the stroke begins or to a height typed or picked in the view;
// SMOOTH pulls the ground toward a sloping surface fitted under the brush each step (a slope stamp [x, z, r, k, to, gx, gz], oot/ground.py), so bumps
// and pits ease out and an even slope stays. HARDNESS (a design decision, 2026-11-17): 0% the soft round edge, 100% a sheer wall at the ring; over 0
// a step is a hard stamp [x, z, r, a, to, gx, gz, hard, mode] (oot/ground.py). The ring shows the brush's edge and, faint, where it works at half
// strength (nearer the edge the harder it is).
// CUBES BY HAND (2026-11-19, from testing where Link dies or floats on a test level: painting cubes by hand might be quicker to test with):
// Add cubes lays copies of the game's own ground cubes (the voxel sheet, voxels.js) on what the mouse is over, the ground or a piece's top;
// Erase cubes takes them away, All from just under that point up, or Overhead only what hangs over it. A stroke is one undo step:
// changes.addCubes("Area/Set", [[mode, x, y, z, r], ...]) in world metres, the level's `cubes`; the build does them after its own rule
// (oot/voxels.py _paint), and the Voxel cubes layer (turned on with the tool) draws them white as the build will, half a second after the stroke.
// Cubes move in whole 4 m cubes, so a dab works on every 4 m column its circle reaches.
// HIDDEN since 2026-11-19 (painting cubes in a new mod was seen to fail, and was found convoluted, with its many colours, and buggy):
// the Safe Box (Toolbox, Logic Boxes; oot/bounds.py) keeps Link in bounds where he should be, and shaped ground is in bounds on its own.
// The tools show only with the test switch (localStorage "zm.testCubes" = "1"); a level that has painted cubes shows its count and Put back.
//   installGround(editor, changes) → {open(), close(), isOpen, win, arm("raise" | "lower" | "flatten" | "smooth" | "cubes" | "erase" | null), armed,
//   stroke(points, o) (tests), dispose()}
import * as THREE from "three";
import { h } from "./dom.js";
import { S } from "../state.js";
import { makeWindow } from "../win.js";
import { TAB_ICONS } from "../tabs.js";

const ICON = TAB_ICONS.groundbtn;      // (its tab's icon, tabs.js: one icon per part of the tool, 2026-11-18)
const SIZE = { min: 0.5, max: 80, step: 0.5, def: 12, fine: 0.1 }, STRENGTH = { min: 0.05, max: 4, step: 0.05, def: 0.5, fine: 0.01 };
const PULL = { min: 5, max: 100, step: 5, def: 50, fine: 1 }, SMOOTH = { min: 5, max: 100, step: 5, def: 35, fine: 1 }, HARD = { min: 0, max: 100, step: 5, def: 0, fine: 1 };
const KINDS = ["raise", "lower", "flatten", "smooth"];
const CUBE_KINDS = ["cubes", "erase"], ALL = [...KINDS, ...CUBE_KINDS];
const CSIZE = { min: 0.5, max: 40, step: 0.5, def: 4, fine: 0.1 };      // (a cube dab's reach, m: oot/voxels.py MAX_DAB_R)
const RING = { raise: 0xffd400, lower: 0x6fb7ff, flatten: 0x7be38a, smooth: 0xc79bff, cubes: 0xffffff, erase: 0xff6b6b };      // (painted cubes are white in the layer: voxels.js)
const CSS_C = { raise: "#ffd400", lower: "#6fb7ff", flatten: "#7be38a", smooth: "#c79bff", cubes: "#ffffff", erase: "#ff6b6b" };
const TOOL_ICON = {
  raise: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 16.5h16M3.5 16.5c2-4.5 3.6-7 6.5-7s4.5 2.5 6.5 7M10 2.5v4.5M7.8 4.6 10 2.5l2.2 2.1"/></svg>',
  lower: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 9.5h3.5c1.5 0 2 5 4.5 5s3-5 4.5-5H18M10 2.5v5M7.8 5.4 10 7.5l2.2-2.1"/></svg>',
  flatten: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 12.5h16M2 16.5c1.5-1 3-1 4.5 0s3 1 4.5 0 3-1 4.5 0 1.5.6 2.5.4M6 4.5h8M10 4.5v5.5M8.2 8.2 10 10l1.8-1.8"/></svg>',
  smooth: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 14.5c2-3 3-6 5-6s2.5 3 3.5 3 2-4.5 3.5-4.5 2.5 2 4 3" stroke-dasharray="1.6 1.8"/><path d="M2 16.5c3-1.8 5-3.2 8-3.2s5 1.4 8 3.2"/></svg>',
  cubes: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.5 16.5 6v7.5L10 17l-6.5-3.5V6zM3.5 6 10 9.5 16.5 6M10 9.5V17"/></svg>',
  erase: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.5 16.5 6v7.5L10 17l-6.5-3.5V6z" stroke-dasharray="1.6 1.8"/><path d="m6.5 7.5 7 6.5M13.5 7.5l-7 6.5"/></svg>',
};
const r2 = (v) => Math.round(v * 100) / 100, r3 = (v) => Math.round(v * 1000) / 1000;
const clamp = (v, s) => Math.max(s.min, Math.min(s.max, v));

export function installGround(editor, changes) {
  const scene3 = editor.scene && editor.scene.three, canvas = scene3 && scene3.canvas;
  const st = { lower: false, mode: "raise", size: SIZE.def, strength: STRENGTH.def, pull: PULL.def, ease: SMOOTH.def, hard: HARD.def, level: "start", levelTo: 0,
    csize: CSIZE.def, erase: "all" };
  try { Object.assign(st, JSON.parse(localStorage.getItem("zm.ground") || "{}")); } catch (e) { /* */ }
  if (!ALL.includes(st.mode)) st.mode = st.lower ? "lower" : "raise";      // (kept before Flatten: only `lower`)
  for (const [k, s] of [["size", SIZE], ["strength", STRENGTH], ["pull", PULL], ["ease", SMOOTH], ["hard", HARD], ["csize", CSIZE]]) if (!(st[k] >= s.min && st[k] <= s.max)) st[k] = s.def;
  if (st.level !== "height") st.level = "start";
  if (st.erase !== "over") st.erase = "all";
  if (!Number.isFinite(st.levelTo)) st.levelTo = 0;
  const keep = () => { try { localStorage.setItem("zm.ground", JSON.stringify(st)); } catch (e) { /* */ } };
  const gs = () => (editor.scene && editor.scene.groundScene ? editor.scene.groundScene() : null);
  const stored = () => { const s = gs(); return s && changes.groundOf ? changes.groundOf(s.name) : []; };
  const cubeKey = () => (S.area && S.set ? `${S.area}/${S.set}` : null);      // (the set the view shows: the voxel layer's, voxels.js)
  const paintedN = () => {      // (how many dabs the set has: counted where the store keeps them, not copied, on every redraw of the panel)
    const k = cubeKey(), d = changes.store && changes.store.d, c = d && d.cubes;
    if (!k) return 0;
    return c ? (Array.isArray(c[k]) ? c[k].length : 0) : changes.cubesOf ? changes.cubesOf(k).length : 0;
  };
  const isCube = (k) => CUBE_KINDS.includes(k);
  const ro = () => !!changes.readOnly;
  let win = null, railBtn = null, stroke = null, raf = 0, picking = false, readout = null;
  let brush = null;      // "raise" | "lower" | "flatten" | "smooth" | "cubes" | "erase" while the brush is on; null: the view's clicks are the view's own
  const offs = [];

  // ---- the ring under the mouse: the brush's edge, and faint inside it where it works at half strength (oot/ground.py weight, with the hardness) ----
  const ringN = 72, HALF = Math.sqrt(1 - Math.SQRT1_2);
  const makeRing = (opacity) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(ringN * 3), 3));
    const l = new THREE.LineLoop(g, new THREE.LineBasicMaterial({ color: 0xffd400, depthTest: false, transparent: true, opacity }));
    l.renderOrder = 999; l.visible = false; l.frustumCulled = false; l.material.fog = false;
    l.layers.set(2);      // (core.js OVERLAY: drawn over the lit frame in its own colour; on the game look's light it was near black. Not imported: core.js makes the renderer)
    if (scene3) scene3.scene.add(l);
    return l;
  };
  const ring = makeRing(1), inner = makeRing(0.4);
  function placeOne(l, p, r, flat) {
    const a = l.geometry.attributes.position.array;
    for (let i = 0; i < ringN; i++) {
      const t = (i / ringN) * Math.PI * 2, x = p[0] + Math.cos(t) * r, z = p[2] + Math.sin(t) * r;
      const y = flat !== null ? flat : editor.scene.heightAt ? editor.scene.heightAt(x, z, p[1] + st.size) : null;
      a[i * 3] = x; a[i * 3 + 1] = (y === null ? p[1] : y) + (flat !== null ? 0.05 : 0.15); a[i * 3 + 2] = z;
    }
    l.geometry.attributes.position.needsUpdate = true;
    l.geometry.computeBoundingSphere();
    l.material.color.set(RING[(stroke && stroke.kind) || brush] || RING.raise);
    l.visible = true;
  }
  function placeRing(p) {
    if (!p) { ring.visible = inner.visible = false; return; }
    if (isCube((stroke && stroke.kind) || brush)) { placeOne(ring, p, st.csize, p[1]); inner.visible = false; return; }      // (cubes: flat at the point, which a dab keeps)
    const s = gs();
    const flat = stroke && stroke.kind === "flatten" && s ? stroke.to + s.pos[1] : null;      // (flattening: the ring lies at the height it levels to)
    placeOne(ring, p, st.size, flat);
    const h = hardAt(p), half = st.size * (h + HALF * (1 - h));      // (the hardness the stamp will have here: the ground's grid caps it)
    if (st.size >= 1 && st.size - half > 0.2) placeOne(inner, p, half, flat); else inner.visible = false;
  }
  // (the ring asks for no redraw: the view draws every frame (main.js tick), and the ring is in the scene. scene.js requestDraw builds every piece of the area again:
  // asked for on each mouse move it took a 4 ms frame to 76 ms in Hyrule Field, dips to 15 fps seen in testing, 2026-11-18)
  const pointAt = (x, y) => { try { const g = editor.scene.groundAt(x, y); return g ? g.point : null; } catch (e) { return null; } };
  const groundY = (x, z, near) => { const y = editor.scene.heightAt ? editor.scene.heightAt(x, z, near) : null; return Number.isFinite(y) ? y : null; };

  // ---- strokes -----------------------------------------------------------------------------------------------------------------------------------
  // a stamp at a point of the view in the scene's own metres, rounded as the store keeps them (so what is drawn is what is kept): [x, z, r, dh],
  // flattening [x, z, r, k, to] (a share k of the way to the height `to`), smoothing [x, z, r, k, to, gx, gz] (toward the slope fitted there);
  // with a Hardness over 0, any of them as a hard stamp [x, z, r, a, to, gx, gz, hard, mode] (mode 0 raises a metres, 1 goes a share a toward the surface)
  // NO SAW TEETH (a test pit of 2026-11-18, dug at 100%: every wall a zigzag in the game). The ground is a grid of heights, and the game
  // draws a tile of it with a coarser mesh than its heights (2 m teeth seen on tiles with 0.49 m squares; its far copies are every other point of
  // the near one, read from its files). A round step is then drawn square by square. With the edge two of the drawn squares wide the wall comes
  // out round (its line wanders 0.18 m; at no width, 1.92 m: measured). So a hard stamp WORKS with no more Hardness than leaves its edge EDGE of the
  // ground's own squares wide where it stands (oot/ground.py `capped`, the same rule): 100% is "as sharp as the ground there can draw". The stamp
  // keeps the panel's number; the squares differ by place (terrain.js groundCell: 0.12 m to 0.49 m in Hyrule Field).
  const EDGE = 8;
  const mostHard = (x, z, r) => {      // (the view's metres)
    const cell = editor.scene.groundCell ? editor.scene.groundCell(x, z) : null;
    return cell ? Math.max(0, 1 - (EDGE * cell) / r) : 1;
  };
  const hardAt = (p) => Math.min(st.hard / 100, p ? mostHard(p[0], p[2], st.size) : 1);
  // a stamp as it is drawn: a hard one with its hardness capped (above). Kept per stamp (a level's stamps are drawn again on every brush step,
  // and the answer only changes with the area's tiles): measured in Hyrule Field with 3,000 hard stamps, 0.6 ms a redraw without it; a brush move there is 1.6 ms in all
  let capMemo = new WeakMap(), capScene = null;
  function capped(s) {
    if (s.length !== 9 || !(s[7] > 0)) return s;
    const g = gs();
    if (!g) return s;
    if (capScene !== g.name) { capScene = g.name; capMemo = new WeakMap(); }
    const had = capMemo.get(s);
    if (had) return had;
    const cell = editor.scene.groundCell ? editor.scene.groundCell(s[0] + g.pos[0], s[1] + g.pos[2]) : null;
    if (!cell) return s;      // (the ground not read yet: asked again)
    const most = Math.max(0, 1 - (EDGE * cell) / s[2]);
    const out = s[7] > most ? [s[0], s[1], s[2], s[3], s[4], s[5], s[6], most, s[8]] : s;
    capMemo.set(s, out);
    return out;
  }
  function stampAt(p, kind, to) {
    const s = gs(), at = [r2(p[0] - s.pos[0]), r2(p[2] - s.pos[2]), r2(st.size)], hard = r2(st.hard / 100);
    let pullTo = null;      // [a, to, gx, gz]
    if (kind === "flatten") pullTo = [r2(st.pull / 100), to, 0, 0];
    else if (kind === "smooth") {
      const f = fitSlope(p);
      if (!f) return null;
      pullTo = [r2(st.ease / 100), r2(f.y - s.pos[1]), r3(f.gx), r3(f.gz)];
    }
    const dh = r2((kind === "lower" ? -1 : 1) * st.strength);
    if (hard > 0) return pullTo ? [...at, ...pullTo, hard, 1] : [...at, dh, 0, 0, 0, hard, 0];
    if (!pullTo) return [...at, dh];
    return kind === "flatten" ? [...at, pullTo[0], pullTo[1]] : [...at, ...pullTo];
  }
  // the even slope that best fits the ground under the brush, as drawn now: a plane y = a + gx*dx + gz*dz through samples in the disk, each
  // weighted as the stamp works (more in the middle). Steps, bumps and pits are what it is not; a stroke pulls the ground toward it.
  function fitSlope(p) {
    const r = st.size, N = 6;
    let sw = 0, sx = 0, sz = 0, sy = 0, sxx = 0, szz = 0, sxz = 0, sxy = 0, szy = 0;
    for (let i = -N; i <= N; i++) for (let j = -N; j <= N; j++) {
      const dx = (i / N) * r, dz = (j / N) * r, q = (dx * dx + dz * dz) / (r * r);
      if (q > 1) continue;
      const y = groundY(p[0] + dx, p[2] + dz, p[1] + r);
      if (y === null) continue;
      const w = (1 - q) * (1 - q) + 0.05;
      sw += w; sx += w * dx; sz += w * dz; sy += w * y; sxx += w * dx * dx; szz += w * dz * dz; sxz += w * dx * dz; sxy += w * dx * y; szy += w * dz * y;
    }
    if (sw <= 0) return null;
    // (the weighted means taken off; then the 2x2 normal equations for gx, gz)
    const mx = sx / sw, mz = sz / sw, my = sy / sw;
    const cxx = sxx / sw - mx * mx, czz = szz / sw - mz * mz, cxz = sxz / sw - mx * mz, cxy = sxy / sw - mx * my, czy = szy / sw - mz * my;
    const det = cxx * czz - cxz * cxz;
    let gx = 0, gz = 0;
    if (Math.abs(det) > 1e-9) { gx = (cxy * czz - czy * cxz) / det; gz = (czy * cxx - cxy * cxz) / det; }
    gx = Math.max(-20, Math.min(20, gx)); gz = Math.max(-20, Math.min(20, gz));
    return { y: my - gx * mx - gz * mz, gx, gz };      // (the plane's height at the brush's middle)
  }
  // the ground's height (the scene's metres) where a flatten stroke begins: the view's ground there, as drawn now (your own strokes in it)
  function heightOf(p) {
    const s = gs(), y = groundY(p[0], p[2], p[1] + 1);
    return r2((y !== null ? y : p[1]) - s.pos[1]);
  }
  // a cube dab where the mouse is (world metres, as the voxel sheet): [mode, x, y, z, r], mode 1 adds, 0 erases from just under the point up, 2 over it
  const dabAt = (p, kind) => [kind === "cubes" ? 1 : st.erase === "over" ? 2 : 0, r2(p[0]), r2(p[1]), r2(p[2]), r2(st.csize)];
  function begin(p, kind) {
    if (!gs() || ro()) return false;
    if (isCube(kind)) {
      if (!cubeKey()) return false;
      stroke = { kind, cubes: true, dabs: [dabAt(p, kind)], last: p };      // (the ground is not redrawn: nothing to show until the build's answer)
      return true;
    }
    const to = kind === "flatten" ? (st.level === "height" ? r2(st.levelTo - gs().pos[1]) : heightOf(p)) : null;
    const first = stampAt(p, kind, to);
    stroke = { kind, to, stamps: first ? [first] : [], last: p };
    show();
    return true;
  }
  function moveTo(p) {
    if (!stroke || !p) return;
    if (stroke.cubes) {
      const gap = Math.max(0.5, st.csize * 0.5), L = stroke.last, d = Math.hypot(p[0] - L[0], p[2] - L[2]);
      if (d < gap) return;
      const n = Math.min(40, Math.floor(d / gap));
      for (let k = 1; k <= n; k++) { const t = k / n; stroke.dabs.push(dabAt([L[0] + (p[0] - L[0]) * t, L[1] + (p[1] - L[1]) * t, L[2] + (p[2] - L[2]) * t], stroke.kind)); }
      stroke.last = p;
      return;
    }
    const gap = Math.max(0.25, st.size * (stroke.kind === "smooth" ? 0.4 : 0.3)), d = Math.hypot(p[0] - stroke.last[0], p[2] - stroke.last[2]);
    if (d < gap) return;
    const n = Math.min(40, Math.floor(d / gap)), L = stroke.last;
    for (let k = 1; k <= n; k++) {
      const t = k / n, q = [L[0] + (p[0] - L[0]) * t, L[1] + (p[1] - L[1]) * t, L[2] + (p[2] - L[2]) * t];
      const s = stampAt(q, stroke.kind, stroke.to);
      if (s) stroke.stamps.push(s);
      if (stroke.kind === "smooth" && k < n) show();      // (the next step fits the ground as this one left it)
    }
    stroke.last = p;
    if (!raf) raf = requestAnimationFrame(() => { raf = 0; show(); });
  }
  function finish() {
    if (!stroke) return false;
    if (stroke.cubes) {
      const k = cubeKey(), dabs = stroke.dabs;
      stroke = null;
      let ok = false;
      try { ok = !!(k && dabs.length && changes.addCubes && changes.addCubes(k, dabs)); } catch (e) { console.warn(e); if (readout) readout.textContent = e.message; }
      paint();
      return ok;
    }
    const s = gs(), list = stroke.stamps;
    stroke = null;
    if (raf) { cancelAnimationFrame(raf); raf = 0; }
    const ok = !!(s && list.length && changes.addGround && changes.addGround(s.name, list));
    show();
    paint();
    return ok;
  }
  // what the view shows: the level's stamps, and the stroke being drawn on top
  function show() {
    if (!editor.scene || !editor.scene.showGround) return 0;
    return editor.scene.showGround((stroke ? stored().concat(stroke.stamps) : stored()).map(capped));
  }

  // ---- the mouse over the view, while the brush is on (left button: the brush; right: the camera, a right-drag looks: camera.js). Off, the view's clicks are untouched ----
  const active = () => !!brush && !!(win && win.isOpen) && !!gs() && !ro();
  const onDown = (e) => {
    if (picking && e.button === 0 && e.target === canvas && win && win.isOpen) {      // (Pick: this click sets the height Flatten levels to)
      const p = pointAt(e.clientX, e.clientY);
      e.preventDefault(); e.stopImmediatePropagation();
      picking = false;
      if (p) { const y = groundY(p[0], p[2], p[1] + 1); st.levelTo = r2(y !== null ? y : p[1]); st.level = "height"; keep(); }
      paint();
      return;
    }
    if (!active() || e.button !== 0 || e.target !== canvas || e.altKey || e.ctrlKey) return;
    const p = pointAt(e.clientX, e.clientY);
    const kind = isCube(brush) ? (e.shiftKey ? (brush === "cubes" ? "erase" : "cubes") : brush)      // (Shift: the other way; flatten and smooth go both)
      : brush === "flatten" || brush === "smooth" ? brush : (brush === "lower") !== e.shiftKey ? "lower" : "raise";
    if (!p || !begin(p, kind)) return;
    e.preventDefault(); e.stopImmediatePropagation();      // (no pick, no grab, no camera drag: preventDefault keeps the mouse events away)
    try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* */ }
  };
  const onMove = (e) => {
    if (!active() && !stroke && !picking) { if (ring.visible) placeRing(null); return; }
    if (e.target !== canvas && !stroke) { placeRing(null); say(null); return; }
    const p = pointAt(e.clientX, e.clientY);
    if (!picking) placeRing(p);
    say(p);
    if (stroke) { e.stopImmediatePropagation(); moveTo(p); }
  };
  // the ground's height under the mouse, in the panel (the view's metres, as Pick and the height box take it)
  function say(p) {
    if (!readout) return;
    const y = p ? groundY(p[0], p[2], p[1] + 1) : null;
    readout.textContent = p ? `ground ${(y !== null ? y : p[1]).toFixed(2)} m` : "";
  }
  const onUp = (e) => { if (stroke && e.button === 0) { e.stopImmediatePropagation(); finish(); } };
  const onCancel = () => { if (stroke) finish(); };
  // Esc stops a Pick, else turns the brush off (after a menu or a floating window, which take Esc first); the panel stays open
  const onKey = (e) => {
    if (e.key !== "Escape" || (!brush && !picking) || e.defaultPrevented) return;
    const t = e.target;
    if (t && t.matches && t.matches("input:not([type=range]):not([type=checkbox]), textarea, [contenteditable]")) return;
    if (picking) { picking = false; paint(); } else arm(null);
    e.preventDefault();
  };
  addEventListener("pointerdown", onDown, true);
  addEventListener("pointermove", onMove, true);
  addEventListener("pointerup", onUp, true);
  addEventListener("pointercancel", onCancel, true);
  addEventListener("keydown", onKey, true);
  addEventListener("blur", finish);
  offs.push(() => { removeEventListener("pointerdown", onDown, true); removeEventListener("pointermove", onMove, true); removeEventListener("pointerup", onUp, true);
    removeEventListener("pointercancel", onCancel, true); removeEventListener("keydown", onKey, true); removeEventListener("blur", finish); });
  // picking a piece in the Toolbox, placing one, a grab or any other mode of the view: the brush goes off, so the click is that mode's
  if (editor.on) {
    offs.push(editor.on("mode:changed", (d) => { if (d && d.mode && d.mode !== "view") arm(null); }));
    offs.push(editor.on("maker:held", (d) => { if (d && d.piece) arm(null); }));
  }
  function arm(which) {
    const next = ALL.includes(which) ? which : null;
    if (next && (!gs() || ro())) return brush;
    if (!next || next !== brush) finish();
    if (next) { st.mode = next; st.lower = next === "lower"; keep(); }
    // (on while a piece from the Toolbox is held: that placing stops first, so a click on the view is the brush's alone)
    const M = editor.maker;
    if (next && M && M.held && typeof M.cancel === "function") { try { M.cancel(); } catch (e) { console.error(e); } }
    // (and anything else in hand: the placer, a grabbed piece put down where it is. One thing at a time, so ground mode and picking a piece never glitch or run together: a design decision, 2026-11-17)
    if (next) {
      try {
        const pl = changes.snap && changes.snap.placer;
        if (pl && pl.active) pl.cancel();
        if (changes.grab && changes.grab.grabbed) changes.grab.release(true);
      } catch (e) { console.error(e); }
    }
    if (next === brush) return brush;
    if (isCube(next)) import("../voxels.js").then((m) => { if (!m.voxelsOn()) m.setVoxels(true); }).catch((e) => console.warn(e));      // (the cubes to paint on, seen)
    brush = next;
    if (!brush) placeRing(null);
    if (canvas) canvas.classList.toggle("gr-brush", !!brush);
    paint(); paintRail();
    return brush;
  }

  // ---- the level's ground drawn whenever it changes (undo, redo, another level) and when an area's terrain comes in -------------------------------
  const redo = () => { if (!stroke) { show(); paint(); } };
  if (changes.on) offs.push(changes.on("changes:updated", redo));
  const ready = () => { capMemo = new WeakMap(); redo(); };      // (another area's tiles: the caps are worked out again)
  addEventListener("zm:terrain-ready", ready);
  offs.push(() => removeEventListener("zm:terrain-ready", ready));

  // ---- the window -----------------------------------------------------------------------------------------------------------------------------------
  // a setting: its name, a slider, and a box to type an exact number in (finer than the slider's steps: Size to 0.1 m, Height to 1 cm)
  function row(key, s, label, unit, tip, onSet) {
    const r = h("input.z-slider", { type: "range", min: String(s.min), max: String(s.max), step: String(s.step), value: String(st[key]), "aria-label": label, "data-k": `ground-${key}` });
    const n = h("input", { type: "number", min: String(s.min), max: String(s.max), step: String(s.fine), value: String(st[key]), "aria-label": `${label} (${unit})`, "data-k": `ground-${key}-n` });
    const fill = () => r.style.setProperty("--p", `${((Number(r.value) - s.min) / (s.max - s.min)) * 100}%`);
    const set = (v, from) => {
      if (!Number.isFinite(v)) return;
      st[key] = Number((Math.round(clamp(v, s) / s.fine) * s.fine).toFixed(2));
      if (from !== r) r.value = String(st[key]);
      if (from !== n) n.value = String(st[key]);
      fill(); keep();
      if (onSet) onSet(st[key]);
    };
    fill();
    r.oninput = () => set(Number(r.value), r);
    n.oninput = () => { if (n.value !== "" && Number(n.value) >= s.min && Number(n.value) <= s.max) set(Number(n.value), n); };
    n.onchange = () => set(n.value === "" ? st[key] : Number(n.value), null);
    n.onkeydown = (e) => { if (e.key === "Enter") { n.blur(); e.preventDefault(); } };
    return h("div.gr-row", { title: tip || "" }, h("span.gr-name", label), r, h("label.gr-num", n, h("span.gr-unit", unit)));
  }
  const NAME = { raise: "Raise", lower: "Lower", flatten: "Flatten", smooth: "Smooth", cubes: "Add cubes", erase: "Erase cubes" };
  const TIP = { raise: "Drag to raise the ground", lower: "Drag to lower the ground", flatten: "Drag to level the ground", smooth: "Drag to ease steps and bumps into even slopes",
    cubes: "Drag to add the game's voxel cubes on what you point at (for testing where Link floats or dies). They show white in the Voxel cubes layer",
    erase: "Drag to erase voxel cubes (for testing)" };
  function how() {
    if (!brush) return ["Pick a tool, then drag on the ground."];
    const off = [h("b", "Right-drag"), " looks. ", h("b", "Esc"), " stops. ", h("b", "Ctrl+Z"), " undoes."];      // (a design decision, 2026-11-17: the left button paints, the right one looks, camera.js)
    if (brush === "flatten") return ["Drag to level", st.level === "height" ? " to the height below. " : " to where you start. ", ...off];
    if (brush === "smooth") return ["Drag to ease steps and bumps into slopes. ", ...off];
    if (brush === "cubes") return ["Drag to add cubes on what you point at. ", h("b", "Shift"), " erases. ", ...off];
    if (brush === "erase") return ["Drag to erase cubes", st.erase === "over" ? " over what you point at. " : " from where you point up. ", h("b", "Shift"), " adds. ", ...off];
    return ["Drag to ", brush, " it. ", h("b", "Shift"), " reverses. ", ...off];
  }
  const sec = (title, sub, ...rows) => h("div.gr-sec", h("div.gr-sec-t", title, sub || null), ...rows);
  const testCubes = () => { try { return localStorage.getItem("zm.testCubes") === "1"; } catch (e) { return false; } };      // (the test switch, above)
  function paint() {
    if (!win || !win.isOpen) return;
    const ct = testCubes() || isCube(brush);
    const s = gs(), n = stored().length, mode = brush || (isCube(st.mode) && !ct ? "raise" : st.mode), nc = paintedN();
    if (!s) {
      readout = null;
      win.body.replaceChildren(h("div.gr-body", h("div.gr-none", { "data-k": "ground-none" }, "No open ground here. Rooms and dungeons have none to shape.")));
      return;
    }
    const tool = (k) => {
      const b = h("button.gr-tool" + (brush === k ? ".on" : ""), { type: "button", "data-k": `ground-${k}`, title: TIP[k], "aria-pressed": String(brush === k), disabled: ro(),
        onclick: () => arm(brush === k ? null : k) }, NAME[k]);
      b.style.setProperty("--gr-c", CSS_C[k]);
      b.insertAdjacentHTML("afterbegin", TOOL_ICON[k]);
      return b;
    };
    readout = h("span.gr-sub", { "data-k": "ground-at", title: "The ground's height under the mouse" });
    const amount = mode === "flatten" ? row("pull", PULL, "Pull", "%", "How far each step goes toward the level height")
      : mode === "smooth" ? row("ease", SMOOTH, "Strength", "%", "How far each step goes toward an even slope")
      : row("strength", STRENGTH, "Height", "m", "How much each step raises or lowers the middle of the brush");
    const levelSeg = (k, label) => h("button", { type: "button", "aria-pressed": String(st.level === k), "data-k": `ground-level-${k}`,
      onclick: () => { st.level = k; picking = false; keep(); paint(); } }, label);
    const eraseSeg = (k, label, tip) => h("button", { type: "button", "aria-pressed": String(st.erase === k), "data-k": `ground-erase-${k}`, title: tip,
      onclick: () => { st.erase = k; keep(); paint(); } }, label);
    let eraseRow = null;
    if (mode === "erase") {
      const g = h("div.z-seg.wide", eraseSeg("all", "All", "Every cube from just under the point up"), eraseSeg("over", "Overhead", "Only cubes hanging over the point: the ground's own stay"));
      g.style.gridColumn = "2 / 4";
      eraseRow = h("div.gr-row", h("span.gr-name", "Erase"), g);
    }
    const brushRows = isCube(mode)
      ? [row("csize", CSIZE, "Size", "m", "The reach of a dab: every 4 m column of cubes its ring touches"), eraseRow]
      : [row("size", SIZE, "Size", "m", "The brush's reach: its edge is the ring, half strength the faint ring inside"),
        amount,
        row("hard", HARD, "Hardness", "%", "How sharp the edge is: 0% a soft round hill, 100% as sharp as the ground here can draw")];
    let flatten = null;
    if (mode === "flatten") {
      const box = h("input", { type: "number", step: "0.01", value: String(st.levelTo), "aria-label": "Level to height (m)", "data-k": "ground-level" });
      box.onchange = () => { const v = Number(box.value); if (box.value !== "" && Number.isFinite(v)) { st.levelTo = r2(v); keep(); } box.value = String(st.levelTo); };
      box.onkeydown = (e) => { if (e.key === "Enter") { box.blur(); e.preventDefault(); } };
      const segs = h("div.z-seg.wide", levelSeg("start", "Where I start"), levelSeg("height", "Set height"));
      segs.style.gridColumn = "2 / 4";
      const lv = h("div.gr-level", h("label.gr-num", box, h("span.gr-unit", "m")),
        h("button.z-btn.sm.gr-pick" + (picking ? ".on" : ""), { type: "button", "data-k": "ground-pick", title: "Click the ground in the view to take its height",
          onclick: () => { picking = !picking; paint(); } }, picking ? "Click ground" : "Pick"));
      lv.style.gridColumn = "2 / 4";
      flatten = sec("Level to", null, h("div.gr-row", h("span.gr-name", "Height"), segs), st.level === "height" ? h("div.gr-row", h("span.gr-name", ""), lv) : null);
    }
    win.body.replaceChildren(h("div.gr-body",
      h("div.gr-tools", { role: "group", "aria-label": "Ground tools" }, ...KINDS.map(tool)),
      h("div.gr-how", { "data-k": "ground-how" }, ...how()),
      sec("Brush", readout, ...brushRows),
      flatten,
      !ct && !nc ? null : sec("Test cubes", null,
        ct ? h("div.gr-tools.gr-ctools", { role: "group", "aria-label": "Cube tools" }, ...CUBE_KINDS.map(tool)) : null,
        h("div.gr-foot.gr-cfoot",
          h("span.gr-count", { "data-k": "ground-cube-count", title: ct ? null : "Play leaves out the cubes you painted unless the test switch is on" },
            nc ? `${nc} cube dab${nc === 1 ? "" : "s"}${ct ? "" : ", left out"}` : "The game's own cubes"),
          h("span", { style: { flex: "1" } }),
          h("button.z-btn.sm.quiet", { type: "button", "data-k": "ground-cube-clear", disabled: !nc || ro(), title: "Remove every cube you painted or erased in this area",
            onclick: () => { const k = cubeKey(); if (k && changes.clearCubes) changes.clearCubes(k); } }, "Put back"))),
      h("div.gr-foot",
        h("span.gr-count", { "data-k": "ground-count" }, n ? `${n} brush step${n === 1 ? "" : "s"}` : "The game's own ground"),
        h("span", { style: { flex: "1" } }),
        h("button.z-btn.sm.quiet", { type: "button", "data-k": "ground-clear", disabled: !n || ro(), title: "Remove every brush step in this area: the game's ground again",
          onclick: () => { if (changes.clearGround) changes.clearGround(s.name); } }, "Put back")),
      h("div.gr-note", "In the game, Link walks on it and the grass follows.")));
  }
  function make() {
    if (win && win.el.isConnected) return win;      // (made again where the page now docks it)
    // (docked under the Toolbox, sharing the left side with it: win.js `stack`; popped out, a window of its own)
    win = makeWindow({ id: "ground", title: "Ground", sub: "Raise, lower, flatten, smooth", width: 320, cls: "gr-win", panel: "left", stack: true, popout: true,
      escape: () => { if (picking) { picking = false; paint(); return true; } if (!brush) return false; arm(null); return true; },      // (popped out: its first Esc turns the brush off, the next closes it)
      onClose: () => { arm(null); finish(); picking = false; placeRing(null); paintRail(); } });
    return win;
  }
  // (opened from the rail: the brush on as it was last, Raise, Lower, Flatten or Smooth; Esc or a piece picked turns it off, the panel staying)
  function open() { make(); win.open(); if (!brush && gs() && !ro()) arm(st.mode); paint(); paintRail(); return win; }
  function close() { if (win) win.close(); paintRail(); }
  function paintRail() {
    if (!railBtn) return;
    railBtn.classList.toggle("on", !!(win && win.isOpen));
    railBtn.setAttribute("aria-expanded", String(!!(win && win.isOpen)));
    railBtn.dataset.tip = brush ? `${NAME[brush]} brush on` : "Ground: shape the land";
  }
  (function rail() {
    const r = document.getElementById("railleft");
    if (!r) return;
    railBtn = h("button.railbtn", { type: "button", id: "groundbtn", "aria-label": "Ground", "data-k": "ground-rail" });
    railBtn.innerHTML = ICON;
    railBtn.dataset.tip = "Ground: shape the land";
    railBtn.onclick = () => (win && win.isOpen ? close() : open());
    r.append(railBtn);
    offs.push(() => railBtn.remove());
  })();

  return {
    open, close, arm, get armed() { return brush; }, get isOpen() { return !!(win && win.isOpen); }, get win() { return win; },
    // (tests) a stroke through points of the view [[x, y, z], ...]: one undo step
    stroke(points, { lower = false, flatten = false, smooth = false, cubes = false, erase = false } = {}) {
      if (!points.length || !begin(points[0], cubes ? "cubes" : erase ? "erase" : smooth ? "smooth" : flatten ? "flatten" : lower ? "lower" : "raise")) return false;
      for (const p of points.slice(1)) moveTo(p);
      return finish();
    },
    dispose() {
      for (const o of offs) o();
      for (const l of [ring, inner]) { if (scene3) scene3.scene.remove(l); l.geometry.dispose(); l.material.dispose(); }
      if (win) win.dispose();
    },
  };
}

// A lift's path (a design decision, 2026-11-24: its path set in the editor, moving as smoothly as the game's own). The game's elevators
// (oot/lift.py: the Forest Temple's, Ganon's Castle's, the Fire Temple's rising floor, class ActorLogicElevatorLift_A_00) go from where they stand to where
// they stand + MoveDirection x MoveDistance (world axes), by their own motor at ForwardSpeed / BackSpeed, slowing into each end by themselves (their own AI:
// DecelDistance, LimitMinSpeed). So the editor sets only where it goes and how fast; how smoothly is the game's. On ONE selected lift:
//   - a see-through copy of the lift where it stops (its own drawn meshes, their geometry shared, one see-through material in Logic's colour), or its box
//     while its model is not drawn; a dashed line from where it stands to there;
//   - a round handle where it stops: drag it (Shift: finer). Up or down a lift going up or down (past where it stands: it turns round), across the floor a
//     lift going across. Letting go writes MoveDirection and MoveDistance, one undo step; Esc puts it back.
// The Properties window's Path tab: Direction (Up, Down, Across), Distance, Speed (ForwardSpeed and BackSpeed, as the game's lifts set both), Reset. A lift
// on the level's own rail follows the rail: only its Speed. The defaults and limits are the build's (oot/lift.py, through the kit's `lift`: multi.decorate).
// Built from the files, NOT seen in the game. While placing, grabbing, drawing a path or dragging a wire, a ring or a ladder's landing it hides.
//   installLifts(editor, changes, {canvas, scene, properties, busy}) → {handle, label, svg, ghost, get shown, get path ({dir, dist, speed, rail}),
//     get dragging, get parts, start(x, y), move(x, y, fine), letGo(x, y, fine) (written, or false), cancel(), place(force), isLift(a), setPath(hash, patch,
//     label), dispose}
import * as THREE from "three";
import { h } from "./dom.js";
import { COLOR } from "./falls.js";

// the build's defaults and limits when the kit has none (oot/lift.py DEFAULTS, DISTANCES, SPEEDS)
export const LIFT = Object.freeze({ distances: [0.5, 100], speeds: [0.5, 10], defaults: Object.freeze({ dir: [0, 1, 0], dist: 10, speed: 1 }),
  rail: "This lift follows the level's own rail: its path is the rail's first two points.", noPath: "This lift's path has no length: give it a direction and a distance." });
const KEYS = ["MoveDirection", "MoveDistance", "ForwardSpeed", "BackSpeed"];
const LOOK = { opacity: 0.3, step: 0.1, fine: 0.01, speedStep: 0.25, still: 3 };
const m2 = (v) => Math.round(v * 100) / 100;
const r4 = (v) => Math.round(v * 1e4) / 1e4 || 0;
const UP = Object.freeze([0, 1, 0]), DOWN = Object.freeze([0, -1, 0]);
// a direction the game reads ([x, y, z] or {X, Y, Z}), or null
function vec(v) {
  const a = Array.isArray(v) ? v : v && typeof v === "object" ? [v.X, v.Y, v.Z] : null;
  if (!a || a.length !== 3) return null;
  const n = a.map(Number);
  return n.every(Number.isFinite) ? n : null;
}
const num = (v, d) => (typeof v === "number" && Number.isFinite(v) ? v : d);
// "4 m up" / "2 m down" / "6 m across" (as oot/lift.py words)
export function pathWords(p) {
  if (!p) return "nowhere";
  if (p.rail) return "along its rail";
  if (!p.dir || !(p.dist > 0)) return "nowhere";
  const y = p.dir[1];
  const way = y > 0.99 ? "up" : y < -0.99 ? "down" : Math.abs(y) < 0.01 ? "across" : y > 0 ? "up and across" : "down and across";
  return `${m2(p.dist)} m ${way}`;
}
const wayOf = (dir) => (!dir ? null : dir[1] > 0.99 ? "up" : dir[1] < -0.99 ? "down" : Math.abs(dir[1]) < 0.01 ? "across" : null);

export function installLifts(editor, changes, { canvas, scene, properties = null, busy = () => false } = {}) {
  const obj = (x) => editor.objects.get(x);
  const cam = () => editor.scene && editor.scene.three && editor.scene.three.camera;
  const toast = (m, k = "info", o) => { try { editor.ui.toast(m, k, o); } catch (e) { /* (no toasts) */ } };
  const typeOf = (a) => ((a && a.type) || "").replace(/_MkS$/, "");
  const kitOf = (t) => { try { return changes.kitPieceOf ? changes.kitPieceOf(t) : null; } catch (e) { return null; } };
  // (the lift's own kit piece carries the build's `lift`; a lift with no kit piece of its own, e.g. Ganon's Castle's, is found in the list the kit's Lift
  // piece names: oot/lift.py kit_info `types`)
  function infoOf(a) {
    const t = typeOf(a);
    if (!t) return null;
    const k = kitOf(t);
    if (k && k.lift) return k.lift;
    const any = kitOf("lift");
    return any && any.lift && Array.isArray(any.lift.types) && any.lift.types.includes(t) ? any.lift : null;
  }
  const isLift = (a) => !!a && !a.ghost && !!infoOf(a);
  const shownOf = (x) => { const c = changes.current ? changes.current(x) : null, a = obj(x); return c && a ? { ...a, ...c } : c || a || null; };
  const dynOf = (a) => (a && a.raw && a.raw.Dynamic) || (a && a.dynamic) || {};
  const ours = (x) => typeof x === "string" && !(editor.objects.original && editor.objects.original(x));

  // ---- which lifts a wire starts ("Moves", platform_start): found once a change, for the Path tab's "nothing starts it yet" (never per frame)
  let started = new Set();
  function walk(v, out) {
    if (Array.isArray(v)) { for (const x of v) walk(x, out); return; }
    if (!v || typeof v !== "object") return;
    if (v.kind === "platform_start" && typeof v.target === "string") out.add(v.target);
    for (const k in v) { const x = v[k]; if (x && typeof x === "object") walk(x, out); }
  }
  function rewire() {
    const out = new Set(), st = changes.store;
    if (st && Array.isArray(st.changes)) {
      const set = st.scope;
      for (const c of st.changes) if (c && c.op === "trigger" && (c.set === set || (st._in && st._in(c, set)))) walk(c.then, out);
    }
    started = new Set();
    for (const s of out) started.add(s.startsWith("@") && changes.sceneHash ? changes.sceneHash(s) : s);
  }

  // ---- the one lift it is for (found on a selection or change, not a frame)
  let picked = null;
  function repick() {
    const sel = editor.selection ? editor.selection() : [];
    picked = sel.length === 1 && isLift(obj(sel[0])) ? sel[0] : null;
  }
  const target = () => (busy() ? null : picked);

  // ---- its path as the game reads it, and where it stands (kept until a change, the selection or the area changes)
  let memo = { x: null, p: null, f: null };
  const corner = new THREE.Vector3();
  function pathOf(x) {
    if (memo.x === x && memo.p) return memo.p;
    const a = shownOf(x);
    if (!a) return null;
    const d = dynOf(a), inf = infoOf(a) || LIFT, def = inf.defaults || LIFT.defaults;
    const raw = vec(d.MoveDirection !== undefined && d.MoveDirection !== null ? d.MoveDirection : def.dir);
    const n = raw ? Math.hypot(raw[0], raw[1], raw[2]) : 0;
    const dist = Number(d.MoveDistance !== undefined && d.MoveDistance !== null ? d.MoveDistance : def.dist);
    const speed = num(d.ForwardSpeed, def.speed), back = num(d.BackSpeed, def.speed);
    const rails = (a.raw && a.raw.Rails) || a.rails;
    // (the game multiplies: a longer vector goes further)
    const p = { dir: n > 1e-6 ? raw.map((c) => c / n) : null, dist: n > 1e-6 && Number.isFinite(dist) ? Math.max(0, dist * n) : 0, speed, back,
      rail: Array.isArray(rails) && rails.length > 0 };
    memo = { x, p, f: memo.x === x ? memo.f : null };
    return p;
  }
  function frameOf(x) {
    if (memo.x === x && memo.f) return memo.f;
    const a = shownOf(x);
    if (!a || !a.p) return null;
    const b = editor.scene && editor.scene.boundsOf ? editor.scene.boundsOf(a.type) || editor.scene.boundsOf(typeOf(a)) : null;
    const lo = b ? b[0] : [-0.5, 0, -0.5], hi = b ? b[1] : [0.5, 1, 0.5];
    let m = null;
    try { m = editor.scene && editor.scene.matrixOf ? editor.scene.matrixOf(a) : null; } catch (e) { m = null; }
    const f = { a, lo, hi, m, home: [Number(a.p[0]) || 0, Number(a.p[1]) || 0, Number(a.p[2]) || 0] };
    if (memo.x !== x) memo = { x, p: null, f };
    else memo.f = f;
    return f;
  }
  const forget = () => { memo = { x: null, p: null, f: null }; };
  function limitsOf(x) {
    const inf = infoOf(obj(x)) || LIFT;
    return { distances: Array.isArray(inf.distances) ? inf.distances : LIFT.distances, speeds: Array.isArray(inf.speeds) ? inf.speeds : LIFT.speeds,
      defaults: inf.defaults || LIFT.defaults, rail: inf.rail || LIFT.rail, noPath: inf.noPath || LIFT.noPath };
  }
  // what Reset goes back to: the game's own value for the level's lift, the kit piece's for one you placed (null: the lift's own default)
  function baseOf(x) {
    const o = editor.objects.original ? editor.objects.original(x) : null;
    const d = o ? (o.raw && o.raw.Dynamic) || {} : ((kitOf(typeOf(obj(x))) || {}).dynamic) || {};
    const out = {};
    for (const k of KEYS) out[k] = d[k] === undefined ? null : d[k];
    return out;
  }
  const sameVal = (a, b) => JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b);
  function saidOf(x, keys) {
    const b = baseOf(x), d = dynOf(shownOf(x));
    return keys.some((k) => !sameVal(d[k], b[k]));
  }
  // the facing of the lift across the floor (its own +Z, flat): where "Across" first points
  function facingOf(x) {
    const f = frameOf(x);
    if (f && f.m) {
      const e = f.m.elements, fx = e[8], fz = e[10], n = Math.hypot(fx, fz);
      if (n > 1e-6) return [r4(fx / n), 0, r4(fz / n)];
    }
    return [0, 0, 1];
  }

  // ---- what is drawn: the see-through copy (a mesh per drawn part, sharing the part's geometry) or its box
  const g = new THREE.Group();
  g.name = "lifts";
  g.visible = false;
  const mat = new THREE.MeshBasicMaterial({ color: COLOR, transparent: true, opacity: LOOK.opacity, depthWrite: false });
  const boxGeo = new THREE.BoxGeometry(1, 1, 1);
  const boxMesh = new THREE.Mesh(boxGeo, mat);
  boxMesh.matrixAutoUpdate = false; boxMesh.frustumCulled = false; boxMesh.renderOrder = 995; boxMesh.visible = false;
  boxMesh.raycast = () => {};   // (never hit by a ray: a click goes to what is behind it)
  g.add(boxMesh);
  const parts = [];   // [{mesh (ours), src: {mesh, i}}]
  let partsOf = null;
  const shift = new THREE.Matrix4(), tmp = new THREE.Matrix4(), boxLocal = new THREE.Matrix4();
  if (scene) scene.add(g);
  let partsTry = 0, triedOf = null;   // (frames its parts have been looked for while none were found, and for which piece)
  function partsFor(x) {
    if (partsOf === x) return;
    partsOf = x;
    if (triedOf !== x) { triedOf = x; partsTry = 0; }
    let src = [];
    try { src = (editor.scene && editor.scene.instancesOf ? editor.scene.instancesOf(x) : null) || []; } catch (e) { src = []; }
    src = src.filter((e) => e && e.mesh && e.mesh.isInstancedMesh && e.mesh.geometry);
    while (parts.length > src.length) { const p = parts.pop(); g.remove(p.mesh); }
    for (let i = 0; i < src.length; i++) {
      if (!parts[i]) {
        const mesh = new THREE.Mesh(src[i].mesh.geometry, mat);
        mesh.matrixAutoUpdate = false; mesh.frustumCulled = false; mesh.renderOrder = 995; mesh.raycast = () => {};
        g.add(mesh);
        parts[i] = { mesh, src: src[i] };
      }
      parts[i].src = src[i];
      parts[i].mesh.geometry = src[i].mesh.geometry;
    }
  }
  function showGhost(x, fr, ox, oy, oz) {
    partsFor(x);
    shift.makeTranslation(ox, oy, oz);
    for (const p of parts) {
      p.src.mesh.getMatrixAt(p.src.i, tmp);
      p.mesh.matrix.multiplyMatrices(p.src.mesh.matrixWorld, tmp).premultiply(shift);
      p.mesh.matrixWorld.copy(p.mesh.matrix);
      p.mesh.visible = true;
    }
    boxMesh.visible = !parts.length;
    if (!parts.length) {
      const { lo, hi } = fr;
      boxLocal.makeScale(Math.max(0.05, hi[0] - lo[0]), Math.max(0.05, hi[1] - lo[1]), Math.max(0.05, hi[2] - lo[2]));
      boxLocal.setPosition((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2);
      if (fr.m) boxMesh.matrix.multiplyMatrices(fr.m, boxLocal).premultiply(shift);
      else boxMesh.matrix.copy(boxLocal).premultiply(shift).premultiply(tmp.makeTranslation(fr.home[0], fr.home[1], fr.home[2]));
      boxMesh.matrixWorld.copy(boxMesh.matrix);
    }
    g.visible = true;
  }
  function hideGhost() { g.visible = false; partsOf = null; triedOf = null; }

  // ---- the line (an SVG over the view, as the falling ladder's) and the handle
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "oe-fallmarks oe-liftmarks");
  const line = document.createElementNS(NS, "path");
  line.setAttribute("class", "drop");
  svg.append(line);
  const handle = h("button.oe-fallhandle.oe-lifthandle", { type: "button", hidden: true, title: "Drag: where the lift stops (Shift: finer)", "aria-label": "Where the lift stops" });
  const label = h("div.oe-falllabel.oe-liftlabel", { hidden: true });

  const v = new THREE.Vector3();
  let rect = null;   // (the canvas's box, read at the start of a place, before anything is written; the drag uses it too)
  const S0 = [0, 0], S1 = [0, 0];
  function screen(x, y, z, out) {
    const c = cam();
    if (!c || !rect) return false;
    v.set(x, y, z).project(c);
    if (v.z > 1 || v.z < -1) return false;
    out[0] = rect.left + (v.x + 1) / 2 * rect.width; out[1] = rect.top + (1 - v.y) / 2 * rect.height;
    return true;
  }
  const seg = (a, b) => `M${a[0].toFixed(1)} ${a[1].toFixed(1)}L${b[0].toFixed(1)} ${b[1].toFixed(1)}`;

  let shown = null, drag = null, raf = 0;
  // (what the last place drew from: the same camera, lift and path need nothing drawn again)
  const lastCam = new THREE.Matrix4();
  const last = { x: null, ox: NaN, oy: NaN, oz: NaN, drag: false, w: 0, h: 0, flat: null };
  function clear() {
    shown = null; last.x = null; svg.remove(); handle.hidden = true; label.hidden = true; hideGhost();
  }
  // the path being shown: the drag's while dragging, else the lift's
  const nowOf = (x) => (drag && drag.x === x ? drag : pathOf(x));
  function place(force = false) {
    const x = target() || (drag ? drag.x : null);
    if (!x) { clear(); return; }
    const fr = frameOf(x), p = nowOf(x);
    if (!fr || !p || p.rail) { clear(); return; }   // (a lift on the level's rail: the rail is its path; its Path tab says so)
    shown = x;
    if (!parts.length && partsOf === x && !drag && ++partsTry % 30 === 0 && partsTry <= 600) { partsOf = null; force = true; }   // (its model drawn since? see partsFor)
    const dir = p.dir || UP, d = p.dir ? p.dist : 0;
    const ox = dir[0] * d, oy = dir[1] * d, oz = dir[2] * d, c = cam();
    rect = canvas && canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : null;
    if (!force && c && rect && last.x === x && last.ox === ox && last.oy === oy && last.oz === oz && last.drag === !!drag && last.w === rect.width && last.h === rect.height
      && lastCam.equals(c.matrixWorld)) return;
    if (c) lastCam.copy(c.matrixWorld);
    last.x = x; last.ox = ox; last.oy = oy; last.oz = oz; last.drag = !!drag; last.w = rect ? rect.width : 0; last.h = rect ? rect.height : 0;
    showGhost(x, fr, ox, oy, oz);
    const [hx, hy, hz] = fr.home;
    const s0 = screen(hx, hy, hz, S0), s1 = screen(hx + ox, hy + oy, hz + oz, S1);
    line.setAttribute("d", s0 && s1 ? seg(S0, S1) : "");
    svg.classList.toggle("drag", !!drag);
    if (!svg.isConnected) document.body.append(svg);
    if (!handle.isConnected) document.body.append(handle);
    if (!label.isConnected) document.body.append(label);
    const flat = wayOf(dir) !== "up" && wayOf(dir) !== "down";
    if (last.flat !== flat) { last.flat = flat; handle.classList.toggle("flat", flat); }
    handle.hidden = !s1; label.hidden = !s1;
    if (s1) {
      handle.style.transform = `translate(${S1[0]}px, ${S1[1]}px) translate(-50%, -50%)`;
      label.style.transform = `translate(${S1[0] + 16}px, ${S1[1] - 10}px)`;
      label.textContent = drag ? pathWords(p) : `${pathWords(p)} · ${m2(p.speed)} m/s`;
      label.classList.toggle("drag", !!drag);
    }
  }
  // (each frame while it shows: the camera moves, the handle is dragged)
  function loop() { raf = 0; place(); if (shown || drag) raf = requestAnimationFrame(loop); }
  function kick(force = false) { if (!raf) raf = requestAnimationFrame(loop); place(force); }

  // ---- the drag: up or down its line on an upright plane facing the camera; across, on the floor's level through where it stands
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), plane = new THREE.Plane(), hit = new THREE.Vector3(), facing = new THREE.Vector3();
  const axis = new THREE.Vector3(), home = new THREE.Vector3(), upV = new THREE.Vector3(0, 1, 0);
  function aim(x, y) {
    const c = cam();
    if (!c || !canvas) return false;
    const r = rect || canvas.getBoundingClientRect();   // (the box the last frame read: no layout read after the handle was moved)
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, c);
    return true;
  }
  // how far along `axis` from home the pointer is (null: the camera looks straight along the line)
  function along(x, y) {
    const c = cam();
    if (!aim(x, y)) return null;
    c.getWorldDirection(facing);
    facing.addScaledVector(axis, -facing.dot(axis));
    if (facing.lengthSq() < 1e-6) return null;
    facing.normalize();
    plane.setFromNormalAndCoplanarPoint(facing, home);
    return ray.ray.intersectPlane(plane, hit) ? hit.sub(home).dot(axis) : null;
  }
  // where on the floor's level through home the pointer is, from home (into out [dx, dz]; false: the camera looks flat along it)
  function flatAt(x, y, out) {
    if (!aim(x, y)) return false;
    plane.setFromNormalAndCoplanarPoint(upV, home);
    if (!ray.ray.intersectPlane(plane, hit)) return false;
    out[0] = hit.x - home.x; out[1] = hit.z - home.z;
    return true;
  }
  const F = [0, 0];
  function start(x, y) {
    const t = target();
    if (!t || drag || changes.readOnly) return false;
    const fr = frameOf(t), p = pathOf(t);
    if (!fr || !p || p.rail) return false;
    const lim = limitsOf(t);
    const dir = p.dir ? p.dir.slice() : UP.slice(), dist = p.dir ? p.dist : 0, way = wayOf(dir);
    const mode = way === "up" || way === "down" ? "updown" : way === "across" ? "flat" : "line";
    drag = { x: t, dir, dist, speed: p.speed, back: p.back, rail: false, dir0: dir.slice(), dist0: dist, mode, lim: lim.distances, grab: null, gx: 0, gz: 0,
      sx: x, sy: y, moved: x === undefined };
    home.set(fr.home[0], fr.home[1], fr.home[2]);
    if (mode === "updown") axis.copy(upV); else axis.set(dir[0], dir[1], dir[2]);
    document.documentElement.classList.add(mode === "updown" ? "oe-lifting-v" : "oe-lifting-h");
    if (x !== undefined) {   // (where on the handle it was taken: no jump)
      if (mode === "flat") { if (flatAt(x, y, F)) { drag.gx = dir[0] * dist - F[0]; drag.gz = dir[2] * dist - F[1]; drag.grab = 0; } }
      else { const s = along(x, y); if (s !== null) drag.grab = (mode === "updown" ? dir[1] * dist : dist) - s; }
    }
    kick();
    return true;
  }
  function move(x, y, fine = false) {
    if (!drag) return false;
    // (a press with no move is no change: the path keeps its own value until the mouse has gone a few pixels)
    if (!drag.moved) { if (Math.abs(x - drag.sx) + Math.abs(y - drag.sy) < LOOK.still) return true; drag.moved = true; }
    const st = fine ? LOOK.fine : LOOK.step, [lo, hi] = drag.lim;
    const clamp = (n) => m2(Math.max(lo, Math.min(hi, Math.round(n / st) * st)));   // (to the cm, as it is written: no 21.900000000000002)
    if (drag.mode === "flat") {
      if (!flatAt(x, y, F)) return false;
      if (drag.grab === null) { drag.grab = 0; drag.gx = 0; drag.gz = 0; }
      const dx = F[0] + drag.gx, dz = F[1] + drag.gz, n = Math.hypot(dx, dz);
      if (n > 1e-6) { drag.dir[0] = r4(dx / n); drag.dir[1] = 0; drag.dir[2] = r4(dz / n); }
      drag.dist = clamp(n);
    } else {
      const s0 = along(x, y);
      if (s0 === null) return false;
      if (drag.grab === null) drag.grab = 0;
      const s = s0 + drag.grab;
      if (drag.mode === "updown") {   // (past where it stands: it turns round, up becomes down)
        const d = s >= 0 ? UP : DOWN;
        drag.dir[0] = d[0]; drag.dir[1] = d[1]; drag.dir[2] = d[2];
        drag.dist = clamp(Math.abs(s));
      } else drag.dist = clamp(s);
    }
    place();
    return true;
  }
  function end_() {
    const d = drag;
    drag = null;
    document.documentElement.classList.remove("oe-lifting-v", "oe-lifting-h");
    place(true);
    return d;
  }
  // let go: the new path, one undo step (none when it is the same)
  function drop(x, y, fine) {
    if (!drag) return false;
    if (x !== undefined) move(x, y, fine);
    const d = end_();
    if (Math.abs(d.dist - d.dist0) < 1e-9 && d.dir.every((c, i) => Math.abs(c - d.dir0[i]) < 1e-9)) return false;
    return setPath(d.x, { dir: d.dir, dist: d.dist }, `Goes ${pathWords(d)}`);
  }
  function cancel() { if (!drag) return false; end_(); return true; }
  // write the path: {dir?: [x, y, z] (made unit), dist?, speed? (forward and back), reset?: [keys]} in one undo step
  function setPath(x, patch, lbl) {
    if (changes.readOnly) return false;
    const w = {};
    if (patch.dir) {
      const n = Math.hypot(patch.dir[0], patch.dir[1], patch.dir[2]);
      if (!(n > 1e-6)) return false;
      w.MoveDirection = patch.dir.map((c) => r4(c / n));
    }
    if (patch.dist !== undefined) w.MoveDistance = m2(patch.dist);
    if (patch.speed !== undefined) { w.ForwardSpeed = m2(patch.speed); w.BackSpeed = m2(patch.speed); }
    if (Array.isArray(patch.reset)) { const b = baseOf(x); for (const k of patch.reset) w[k] = b[k]; }
    const keys = Object.keys(w).filter((k) => !sameVal(dynOf(shownOf(x))[k], w[k]));
    if (!keys.length) return false;
    try {
      const run = () => { for (const k of keys) changes.set(x, k, w[k]); };
      if (changes.gesture) changes.gesture(lbl, run); else run();
    } catch (e) { toast(e.message, "warn"); return false; }
    return true;
  }

  handle.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    if (!start(e.clientX, e.clientY)) return;
    try { handle.setPointerCapture(e.pointerId); } catch (er) { /* (a test's synthetic pointer) */ }
  });
  handle.addEventListener("pointermove", (e) => { if (drag) move(e.clientX, e.clientY, e.shiftKey); });
  handle.addEventListener("pointerup", (e) => { if (drag) { e.stopPropagation(); drop(e.clientX, e.clientY, e.shiftKey); } });
  handle.addEventListener("pointercancel", () => cancel());
  handle.addEventListener("lostpointercapture", () => { if (drag) cancel(); });   // (let go outside the window: as Esc)

  // ---- the Path tab
  const offs = [];
  if (properties) offs.push(properties.addSection({ id: "liftpath", label: "Path", order: 43,
    when: (a) => isLift(a),
    untested: (a) => (isLift(a) ? [{ what: "Path", why: "made from the game's files, not yet tried in the game" }] : []),
    render: (host, a, ctx) => {
      const x = a.hash, p = pathOf(x), lim = limitsOf(x), ro = !!(ctx && ctx.readOnly) || !!changes.readOnly;
      if (!p) return;
      host.append(h("h3.oe-props-h", "Path"), h("p.oe-props-lead", "Where it goes when a Logic rule starts it."));
      if (p.rail) host.append(h("div.z-field-say", { "data-k": "lift-rail" }, lim.rail));
      else {
        const way = wayOf(p.dir);
        const pick = (w) => {
          if (w === way) return;
          const dist = p.dir && p.dist >= lim.distances[0] ? p.dist : lim.defaults.dist;
          setPath(x, { dir: w === "up" ? UP : w === "down" ? DOWN : facingOf(x), dist }, `Goes ${w}`);
        };
        const segs = h("div.z-seg", { role: "group", "aria-label": "Direction", "data-k": "lift-dir", style: { gridTemplateColumns: "repeat(3, minmax(0, 1fr))" } },
          ...[["up", "Up"], ["down", "Down"], ["across", "Across"]].map(([w, t]) => h("button", { type: "button", "data-way": w, "aria-pressed": String(way === w), class: way === w ? "on" : null,
            disabled: ro, onclick: () => pick(w) }, t)));
        host.append(h("div.z-field", { "data-setting": "lift-dir" }, h("div.z-field-top", h("span.z-field-name", "Direction")), segs,
          way ? null : h("div.z-field-sub", p.dir ? `Its own: ${p.dir.map((c) => m2(c)).join(", ")}` : "None")));
        host.append(field("Distance", "lift-dist", p.dist, lim.distances, LOOK.step, "m", ro, saidOf(x, ["MoveDistance"]), `Starts at ${m2(num(Number(baseOf(x).MoveDistance), lim.defaults.dist))} m`,
          (n) => setPath(x, { dist: n, ...(p.dir ? {} : { dir: UP }) }, `Goes ${m2(n)} m`), () => setPath(x, { reset: ["MoveDistance"] }, "Distance as it was")));
      }
      host.append(field("Speed", "lift-speed", p.speed, lim.speeds, LOOK.speedStep, "m/s", ro, saidOf(x, ["ForwardSpeed", "BackSpeed"]),
        `Starts at ${m2(num(Number(baseOf(x).ForwardSpeed), lim.defaults.speed))} m/s`,
        (n) => setPath(x, { speed: n }, `Goes at ${m2(n)} m/s`), () => setPath(x, { reset: ["ForwardSpeed", "BackSpeed"] }, "Speed as it was")));
      const say = p.rail ? `Goes along its rail at ${m2(p.speed)} m/s.` : p.dir && p.dist > 0 ? `Goes ${pathWords(p)} at ${m2(p.speed)} m/s.` : lim.noPath;
      host.append(h("div.z-field-say.oe-lift-say", say));
      host.append(h("div.z-field-sub", "It speeds up and slows down by itself, as the game's lifts do."));
      if (ours(x) && !started.has(x)) host.append(h("div.z-field-sub", { "data-k": "lift-unlinked" }, "Nothing starts it yet: connect a switch to it, or start it with a Logic rule."));
      if (!p.rail) host.append(h("div.z-field-sub", "Drag the round handle in the view to move where it stops."));
    },
    changed: (a) => !!a && isLift(a) && saidOf(a.hash, KEYS),
    reset: (a) => { if (a && isLift(a)) setPath(a.hash, { reset: KEYS }, "Path as it was"); } }));
  // a slider and a number to type, one undo step when let go or typed
  function field(name, key, cur, [lo, hi], step, unit, ro, said, sub, set, reset) {
    const val = h("input.z-input.oe-fall-num", { type: "number", min: String(lo), max: String(hi), step: String(step), value: String(m2(cur)), disabled: ro, "aria-label": name, "data-k": `${key}-num` });
    const r = h("input.z-slider", { type: "range", min: String(lo), max: String(hi), step: String(step), value: String(cur), "aria-label": name, disabled: ro, "data-k": key });
    const fill = () => r.style.setProperty("--p", `${((Math.max(lo, Math.min(hi, Number(r.value))) - lo) / (hi - lo)) * 100}%`);
    fill();
    const take = (n) => { if (!Number.isFinite(n)) return; n = Math.max(lo, Math.min(hi, m2(n))); if (Math.abs(n - cur) > 1e-9) set(n); else val.value = String(m2(cur)); };
    r.oninput = () => { val.value = String(m2(Number(r.value))); fill(); };
    r.onchange = () => take(Number(r.value));
    val.onchange = () => take(Number(val.value));
    return h("div.z-field", { "data-setting": key },
      h("div.z-field-top", h("span.z-field-name", name), val, h("span.oe-fall-unit", unit),
        h("button.z-btn.sm.quiet", { type: "button", "data-act": "reset", disabled: ro || !said, title: sub, onclick: reset }, "Reset")),
      r, h("div.z-field-sub", sub));
  }

  if (changes.input) offs.push(changes.input.on("cancel", () => cancel(), { priority: 60 }));
  offs.push(
    editor.on("selection:changed", () => { if (!drag) { forget(); repick(); kick(true); } }),
    editor.on("mode:changed", () => { cancel(); kick(true); }),
    editor.on("layout:loaded", () => { cancel(); forget(); partsOf = null; rewire(); repick(); kick(true); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => { rewire(); forget(); partsOf = null; repick(); kick(true); }));
  rewire();
  repick();
  kick();

  return {
    handle, svg, label, ghost: g, start, move, letGo: drop, cancel, place, isLift, setPath,
    get shown() { return shown; }, get path() { return shown ? nowOf(shown) : null; }, get dragging() { return !!drag; },
    get parts() { return parts.filter((p) => p.mesh.visible).length; },
    dispose() {
      cancel();
      if (raf) cancelAnimationFrame(raf);
      for (const off of offs) { try { off && off(); } catch (e) { /* */ } }
      svg.remove(); handle.remove(); label.remove();
      if (scene) scene.remove(g);
      mat.dispose(); boxGeo.dispose();   // (the copies share the drawn parts' geometry: theirs to keep)
    },
  };
}

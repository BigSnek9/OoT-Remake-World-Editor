// Water (MAKER.md section 19): one flat rectangle of the game's water, Obj_WaterPlane_A_01, from the server's kit
// piece `water` (its `water` block: unit, default, limits; the recipe below). Select one water piece and:
// - drag an edge handle (blue squares) to make it wider or longer: the opposite edge stays put; a corner handle does
//   both. The size steps by the piece's grid (0.5 m; Shift: 0.1 m) between the kit's limits (1 to 200 m).
// - drag the middle handle (the blue diamond) up or down to raise or lower the surface: "Depth" is how far it sits
//   above the ground under its middle (the ground is not dug), in 0.1 m steps within the kit's limits. The Properties
//   window's Water tab (MAKER 27 C6) shows the width and length and has a Depth slider.
// - two water rectangles join edge to edge: an edge dragged near another water piece's edge (turned the same way)
//   snaps onto it, and to its surface height when that is close; placing a Water piece next to one joins it there
//   too (the snap's face magnets; then the new piece takes that one's surface height, not its own depth).
// The recipe: scale = [width / unit, 1, length / unit], translate y = the surface, turned about y only.
// One undo step per drag. Right-click the ground → "Water here" places a default one.
//   installWater(editor, changes, {canvas, scene, addMenuItem, addGroundItem, busy, properties})
//     → {isWater(a), rectOf(a), setRect(hash, {width?, length?, depth?}), handles, dispose}
import * as THREE from "three";
import { fromEuler, apply } from "./snap/magnets.js";
import { modePill } from "./pill.js";
import { h } from "./dom.js";
import { reachOf } from "./reach.js";
import { onHoldExit } from "./holdexit.js";

// the piece when the server's kit has none (it does since a0d7a3c; the same numbers as its `water` block)
export const WATER = {
  id: "water", type: "Obj_WaterPlane_A_01", name: "Water", category: "Props", section: "Props", builtin: true,
  hint: "A pool of any size.", dynamic: {}, size: [10, 0, 10], bounds: [[-5, 0, -5], [5, 0, 5]],
  pivot: "bottom", grid: 0.5, turn: 45, solid: "no", surface: false, proven: "files",
  water: { type: "Obj_WaterPlane_A_01", unit: 10, default: { width: 10, length: 10, depth: 1.3 },
    limits: { width: [1, 200], length: [1, 200], depth: [0.2, 10] } },
};
export const WATER_TYPE = /^Obj_WaterPlane(_Field|Dynamic)?_A_01$/;   // (the flat 10 x 10 m planes: the game's variants)
// a kit piece's water block, filled in (an older form `{depth, min, max}` too)
export function waterOf(piece) {
  const w = (piece && piece.water) || null, d = WATER.water;
  if (!w) return null;
  const lim = w.limits || {};
  return {
    unit: Number(w.unit) || d.unit,
    depth: Number(w.default && w.default.depth) || Number(w.depth) || d.default.depth,
    width: Array.isArray(lim.width) ? lim.width : [Number(w.min) || 1, Number(w.max) || 200],
    length: Array.isArray(lim.length) ? lim.length : [Number(w.min) || 1, Number(w.max) || 200],
    depths: Array.isArray(lim.depth) ? lim.depth : d.limits.depth,
    swim: (w.swimDepth && Number(w.swimDepth.child)) || null,   // (m: child Link swims from this deep, his own game setting; oot/water.py CHILD_SWIM)
    kind: KINDS[w.kind] ? w.kind : "water",   // (the Lava and Poison Water pieces are stretched the same way: oot/water.py LAVA_BLOCK, POISON_BLOCK)
  };
}
// each kind's name (its Properties tab's too)
const KINDS = { water: "Water", lava: "Lava", poison: "Poison Water" };
// what Link does at a depth, in a line for the Water tab (adult Link's depth is not in the game's files)
export function swimSay(depth, swim) {
  if (!swim || depth === null || depth === undefined) return "";
  const m = String(Math.round(swim * 10) / 10);
  return depth >= swim ? `Child Link swims here. How deep adult Link swims is not known yet.`
    : `Child Link swims from ${m} m deep.`;
}
export const placingDepth = (piece) => { const w = waterOf(piece); return w ? w.depth : 0; };

const NEAR = 14;      // px: a handle under the mouse
const JOIN = 0.75;    // m: an edge this near another water edge snaps onto it
const LEVEL = 0.5;    // m: …and takes its surface height when within this
const clamp = (v, [lo, hi]) => Math.max(lo, Math.min(hi, v));
const r3 = (v) => Math.round(v * 1000) / 1000;
const snapTo = (v, st) => Math.round(v / st) * st;
const T = (M) => [M[0], M[3], M[6], M[1], M[4], M[7], M[2], M[5], M[8]];   // (a turn's inverse)

export function installWater(editor, changes, { canvas, scene = null, addMenuItem = null, addGroundItem = null, busy = () => false, properties = null } = {}) {
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  const specOf = (a) => waterOf((a && kitPiece(a.type)) || null) || (a && WATER_TYPE.test(String(a.type)) ? waterOf(WATER) : null);
  const isWater = (a) => !!a && Array.isArray(a.p) && !!specOf(a);
  const reach = () => reachOf(editor);

  // a water piece's rectangle: middle p, turn R, width (local x), length (local z), surface y, the ground, depth
  function rectOf(a, at = null) {
    const w = specOf(a);
    if (!w) return null;
    const p = (at && at.p) || a.p, r = (at && at.r) || a.r || [0, 0, 0], s = (at && at.s) || a.s || [1, 1, 1];
    const ground = groundUnder(p, a.hash);
    return { p: p.slice(), r: r.slice(), s: s.slice(), R: fromEuler(r), width: r3(w.unit * Math.abs(s[0])), length: r3(w.unit * Math.abs(s[2])),
      y: p[1], ground, depth: ground === null ? null : r3(p[1] - ground), w };
  }
  // the ground under a point: what the viewer's ground finds right under it (a bridge, a floor: not the water itself),
  // looked for where the view sees that spot; else the height map; null: none found
  function groundUnder(p, hash) {
    const hm = reach().heightAt(p[0], p[2]), H = hm === null || hm === undefined ? null : hm;
    const cam = editor.scene.three && editor.scene.three.camera, cv = editor.scene.three && editor.scene.three.canvas;
    if (!cam || !cv || !editor.scene.groundAt) return H;
    const b = cv.getBoundingClientRect();
    if (!b.width) return H;
    let y = H !== null ? H : p[1] - WATER.water.default.depth;   // (a first guess, then where the ground was hit)
    for (let i = 0; i < 4; i++) {
      const v = new THREE.Vector3(p[0], y, p[2]).project(cam);
      if (v.z > 1) break;
      let g = null;
      try { g = editor.scene.groundAt((v.x + 1) / 2 * b.width + b.left, (1 - v.y) / 2 * b.height + b.top, hash ? [hash] : []); } catch (e) { g = null; }
      if (!g || !g.point || g.point[1] > p[1] + 0.05) break;   // (above the surface: something in the way, a wall)
      if (Math.hypot(g.point[0] - p[0], g.point[2] - p[2]) < 0.3) return H !== null ? Math.max(H, g.point[1]) : g.point[1];
      y = g.point[1];
    }
    return H;
  }
  // the scale and middle for a rectangle (local x0..x1, z0..z1 around the old middle), surface y
  function placeOf(rc, x0, x1, z0, z1, y) {
    const m = apply(rc.R, [(x0 + x1) / 2, 0, (z0 + z1) / 2]), u = rc.w.unit;
    return { p: [r3(rc.p[0] + m[0]), r3(y), r3(rc.p[2] + m[2])], r: rc.r.slice(), s: [r3((x1 - x0) / u), rc.s[1], r3((z1 - z0) / u)] };
  }

  // ---- which water piece: exactly one selected, in the view mode, not while grabbed or placing ------------------
  function current() {
    if (changes.readOnly || busy() || (editor.state.mode || "view") !== "view") return null;
    const sel = editor.selection ? editor.selection() : [];
    if (sel.length !== 1) return null;
    const a = editor.objects.get(sel[0]);
    return isWater(a) ? a : null;
  }

  // ---- the handles ----------------------------------------------------------------------------------------------------
  const BLUE = 0x6fd0ff, HOT = 0xffd34d;
  const group = new THREE.Group();
  group.name = "tool water handles";
  group.visible = false;
  if (scene) scene.add(group);
  const geo = { edge: new THREE.BoxGeometry(1, 0.35, 1), corner: new THREE.SphereGeometry(0.6, 12, 8), depth: new THREE.OctahedronGeometry(0.7) };
  // (local x, z in halves of the width / length; kind)
  const SPOTS = [
    { id: "x+", sx: 1, sz: 0, kind: "edge" }, { id: "x-", sx: -1, sz: 0, kind: "edge" }, { id: "z+", sx: 0, sz: 1, kind: "edge" }, { id: "z-", sx: 0, sz: -1, kind: "edge" },
    { id: "x+z+", sx: 1, sz: 1, kind: "corner" }, { id: "x+z-", sx: 1, sz: -1, kind: "corner" }, { id: "x-z+", sx: -1, sz: 1, kind: "corner" }, { id: "x-z-", sx: -1, sz: -1, kind: "corner" },
    { id: "depth", sx: 0, sz: 0, kind: "depth" },
  ];
  const meshes = SPOTS.map((sp) => {
    const m = new THREE.Mesh(geo[sp.kind], new THREE.MeshBasicMaterial({ color: BLUE, depthTest: false, transparent: true, opacity: 0.95 }));
    m.renderOrder = 999;
    m.userData.spot = sp;
    m.onBeforeRender = (r, s, cam) => {   // (the same size on screen, near or far)
      const k = Math.max(0.05, cam.position.distanceTo(m.position) * 0.022);
      m.scale.setScalar(k);
      m.updateMatrixWorld(true);
    };
    group.add(m);
    return m;
  });
  let shown = null, hot = null, drag = null;   // shown: {hash, rc}; drag: {spot, hash, rc, id, at, pill, ...}
  const spotWorld = (rc, sp) => {
    const v = apply(rc.R, [sp.sx * rc.width / 2, 0, sp.sz * rc.length / 2]);
    return [rc.p[0] + v[0], rc.y + (sp.kind === "depth" ? 0.6 : 0.05), rc.p[2] + v[2]];
  };
  function paint(rc = null, hash = null) {
    if (!rc) { const a = current(); rc = a ? rectOf(a) : null; hash = a ? a.hash : null; }
    shown = rc ? { hash, rc } : null;
    group.visible = !!rc;
    if (!rc) { hot = null; return; }
    meshes.forEach((m) => {
      m.position.set(...spotWorld(rc, m.userData.spot));
      m.rotation.set(0, rc.r[1] || 0, 0);
      m.material.color.setHex(hot === m.userData.spot.id || (drag && drag.spot.id === m.userData.spot.id) ? HOT : BLUE);
    });
  }
  // the handle near a point of the view, or null
  function handleAt(x, y) {
    if (!shown) return null;
    const cam = editor.scene.three && editor.scene.three.camera, cv = editor.scene.three && editor.scene.three.canvas;
    if (!cam || !cv) return null;
    const b = cv.getBoundingClientRect(), v = new THREE.Vector3();
    let best = null, bd = NEAR;
    for (const m of meshes) {
      v.copy(m.position).project(cam);
      if (v.z > 1) continue;
      const d = Math.hypot((v.x + 1) / 2 * b.width + b.left - x, (1 - v.y) / 2 * b.height + b.top - y);
      if (d < bd) { bd = d; best = m.userData.spot; }
    }
    return best;
  }

  // ---- other water pieces' edges, in this one's frame (joins) -----------------------------------------------------------
  function neighbours(rc, hash) {
    const out = [], RT = T(rc.R);
    for (const o of editor.objects.all ? editor.objects.all() : []) {
      if (o.hash === hash || !isWater(o)) continue;
      const q = rectOf(o);
      if (!q || q.w.kind !== rc.w.kind) continue;   // (water joins water, lava joins lava)
      const turn = Math.abs(((q.r[1] - rc.r[1]) % (Math.PI / 2) + Math.PI / 2) % (Math.PI / 2));
      if (Math.min(turn, Math.PI / 2 - turn) > 0.01) continue;   // (turned the same way, or by a quarter turn)
      const xs = [], zs = [];
      for (const [sx, sz] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) {
        const c = apply(q.R, [sx * q.width / 2, 0, sz * q.length / 2]);
        const l = apply(RT, [q.p[0] + c[0] - rc.p[0], 0, q.p[2] + c[2] - rc.p[2]]);
        xs.push(l[0]); zs.push(l[2]);
      }
      out.push({ hash: o.hash, x: [Math.min(...xs), Math.max(...xs)], z: [Math.min(...zs), Math.max(...zs)], y: q.y });
    }
    return out;
  }
  // a moving edge at local v on axis ax ("x" | "z"), its span on the other axis: the nearest aligned neighbour edge
  function joinEdge(v, ax, span, nb) {
    const other = ax === "x" ? "z" : "x";
    let best = null;
    for (const n of nb) {
      if (n[other][1] < span[0] - JOIN || n[other][0] > span[1] + JOIN) continue;   // (side by side along the edge)
      for (const e of n[ax]) { const d = Math.abs(e - v); if (d < JOIN && (!best || d < best.d)) best = { v: e, d, y: n.y, hash: n.hash }; }
    }
    return best;
  }

  // ---- the drags --------------------------------------------------------------------------------------------------------
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const say = (rc) => `${KINDS[rc.w.kind]} ${fmt(rc.width)} × ${fmt(rc.length)} m · ${rc.depth === null ? `surface ${fmt(rc.y)}` : `Depth ${fmt(rc.depth)} m`}`;
  const fmt = (v) => String(Math.round(v * 10) / 10);
  // the pointer on the horizontal plane at height y, in this rectangle's frame (local x, z), or null
  function localAt(rc, x, y) {
    const rr = reach().rayAt(x, y);
    if (!rr || Math.abs(rr.d.y) < 1e-6) return null;
    const t = (rc.y - rr.o.y) / rr.d.y;
    if (!(t > 0)) return null;
    const l = apply(T(rc.R), [rr.o.x + rr.d.x * t - rc.p[0], 0, rr.o.z + rr.d.z * t - rc.p[2]]);
    return [l[0], l[2]];
  }
  // the pointer's height on the upright plane through the middle facing the camera, or null
  function heightOn(rc, x, y) {
    const rr = reach().rayAt(x, y);
    if (!rr) return null;
    const n = new THREE.Vector3(rr.d.x, 0, rr.d.z);
    if (n.lengthSq() < 1e-9) return null;
    n.normalize();
    const c = new THREE.Vector3(rc.p[0], rc.y, rc.p[2]), den = n.dot(rr.d);
    if (Math.abs(den) < 1e-6) return null;
    const t = n.dot(c.clone().sub(rr.o)) / den;
    return t > 0 ? rr.o.y + rr.d.y * t : null;
  }
  function sizeTo(d, x, y, fine) {
    const rc = d.rc, sp = d.spot, a0 = editor.objects.get(d.hash), st = fine ? 0.1 : Number(((a0 && kitPiece(a0.type)) || {}).grid) || 0.5;
    const l = localAt(rc, x, y);
    if (!l) return d.at;
    let x0 = -rc.width / 2, x1 = rc.width / 2, z0 = -rc.length / 2, z1 = rc.length / 2, yy = rc.y, joined = null;
    const one = (ax, sign, v) => {   // (the moving edge of one axis: snapped size, then onto a neighbour edge)
      const lim = ax === "x" ? rc.w.width : rc.w.length, fixed = sign > 0 ? (ax === "x" ? x0 : z0) : (ax === "x" ? x1 : z1);
      let size = clamp(snapTo(sign * (v - fixed), st), lim);
      const span = ax === "x" ? [z0, z1] : [x0, x1];
      const j = joinEdge(fixed + sign * size, ax, span, d.nb);
      if (j && sign * (j.v - fixed) >= lim[0] && sign * (j.v - fixed) <= lim[1]) { size = sign * (j.v - fixed); joined = j; }
      if (ax === "x") { if (sign > 0) x1 = x0 + size; else x0 = x1 - size; } else if (sign > 0) z1 = z0 + size; else z0 = z1 - size;
    };
    if (sp.sx) one("x", sp.sx, l[0]);
    if (sp.sz) one("z", sp.sz, l[1]);
    if (joined && Math.abs(joined.y - rc.y) <= LEVEL) yy = joined.y;   // (joined: the same surface height)
    const at = placeOf(rc, x0, x1, z0, z1, yy);
    at.width = r3(x1 - x0); at.length = r3(z1 - z0); at.joined = joined ? joined.hash : null;
    return at;
  }
  function depthTo(d, x, y, fine) {
    const rc = d.rc, h = heightOn(rc, x, y);
    if (h === null) return d.at;
    let yy = rc.y + (h - d.h0);
    if (rc.ground !== null) yy = rc.ground + clamp(snapTo(yy - rc.ground, fine ? 0.05 : 0.1), rc.w.depths);
    else yy = snapTo(yy, 0.1);
    return { p: [rc.p[0], r3(yy), rc.p[2]], r: rc.r.slice(), s: rc.s.slice(), width: rc.width, length: rc.length };
  }
  function show(d) {
    const v = d.at;
    editor.scene.preview(d.hash, { p: v.p, r: v.r, s: v.s });
    const rc = { ...d.rc, p: v.p, y: v.p[1], s: v.s, width: v.width, length: v.length, depth: d.rc.ground === null ? null : r3(v.p[1] - d.rc.ground) };
    paint(rc, d.hash);
    if (d.pill) d.pill.set(say(rc) + (v.joined ? " · joined" : ""));
  }
  function startDrag(spot, e) {
    const a = editor.objects.get(shown.hash), rc = rectOf(a);
    drag = { spot, hash: a.hash, rc, id: e.pointerId, at: { p: rc.p, r: rc.r, s: rc.s, width: rc.width, length: rc.length }, nb: neighbours(rc, a.hash) };
    if (spot.kind === "depth") { drag.h0 = heightOn(rc, e.clientX, e.clientY); if (drag.h0 === null) drag.h0 = rc.y; }
    drag.pill = modePill(changes, say(rc));
    try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* (a synthetic event) */ }
    canvas.style.cursor = "grabbing";
    paint(rc, a.hash);
  }
  function endDrag(keep) {
    const d = drag;
    if (!d) return false;
    drag = null;
    try { canvas.releasePointerCapture(d.id); } catch (x) { /* */ }
    canvas.style.cursor = "";
    if (d.pill) d.pill();
    editor.scene.preview(d.hash, null);
    const v = d.at, same = v.p.every((x, i) => x === d.rc.p[i]) && v.s.every((x, i) => x === d.rc.s[i]);
    if (keep && !same) changes.gesture(d.spot.kind === "depth" ? "Water depth" : "Water size", () => changes.move(d.hash, { p: v.p, s: v.s }));
    paint();
    return true;
  }
  const pd = (e) => {
    if (e.button !== 0 || e.target !== canvas || drag) return;
    if (!current()) return;
    if (!shown) paint();
    const sp = handleAt(e.clientX, e.clientY);
    if (!sp) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    startDrag(sp, e);
  };
  const pm = (e) => {
    if (drag) {
      if (e.pointerId !== drag.id) return;
      e.stopImmediatePropagation();
      try { drag.at = drag.spot.kind === "depth" ? depthTo(drag, e.clientX, e.clientY, e.shiftKey) : sizeTo(drag, e.clientX, e.clientY, e.shiftKey); show(drag); }
      catch (err) { console.error("editor: water handle", err); endDrag(false); }
      return;
    }
    if (e.buttons || !shown || e.target !== canvas) return;
    const sp = handleAt(e.clientX, e.clientY), id = sp ? sp.id : null;
    if (id !== hot) {
      hot = id;
      canvas.style.cursor = sp ? (sp.kind === "depth" ? "ns-resize" : "grab") : "";
      canvas.title = sp ? (sp.kind === "depth" ? "Drag to set depth" : "Drag to stretch") : "";
      paint();
    }
  };
  const swallowClick = (e) => { e.stopImmediatePropagation(); e.preventDefault(); };
  const pu = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    endDrag(true);
    addEventListener("click", swallowClick, { capture: true, once: true });   // (the click after a drag selects nothing)
    setTimeout(() => removeEventListener("click", swallowClick, true), 0);
  };
  const key = (e) => { if (drag && e.key === "Escape") { e.stopImmediatePropagation(); e.preventDefault(); endDrag(false); } };
  // (window, capture: before the camera, the grab and the viewer's picking)
  addEventListener("pointerdown", pd, true);
  addEventListener("pointermove", pm, true);
  addEventListener("pointerup", pu, true);
  addEventListener("keydown", key, true);
  const offExit = onHoldExit(() => !!drag, () => endDrag(false));

  // ---- set it by numbers (the menu; tests) ------------------------------------------------------------------------------
  function setRect(hash, { width, length, depth } = {}) {
    const a = editor.objects.get(hash), rc = a && rectOf(a);
    if (!rc || changes.readOnly) return false;
    const W = width === undefined ? rc.width : clamp(Number(width), rc.w.width), L = length === undefined ? rc.length : clamp(Number(length), rc.w.length);
    let y = rc.y;
    if (depth !== undefined) { if (rc.ground === null) return false; y = rc.ground + clamp(Number(depth), rc.w.depths); }
    const at = placeOf(rc, -W / 2, W / 2, -L / 2, L / 2, y);
    const out = changes.gesture(depth !== undefined ? "Water depth" : "Water size", () => changes.move(hash, { p: at.p, s: at.s }));
    paint();
    return out !== false;
  }

  const offs = [];
  if (editor.on) for (const ev of ["selection:changed", "objects:changed", "layout:loaded", "mode:changed"]) offs.push(editor.on(ev, () => { if (!drag) paint(); }));
  if (changes.on) offs.push(changes.on("changes:updated", () => { if (!drag) paint(); }));
  // the Water tab (MAKER 27 C6, UI_DESIGN 2.4): the size (stretch the blue handles in the view), a Depth slider; the Lava and Poison tabs, the same for those pieces
  const kindOf = (a) => { const w = specOf(a); return w ? w.kind : null; };
  const renderRect = (host, a, ctx) => {
      const rc = rectOf(a);
      if (!rc) return;
      host.append(h("h3.oe-props-h", KINDS[rc.w.kind]), h("p.oe-props-lead", rc.w.kind === "lava" ? "It burns Link." : rc.w.kind === "poison" ? "The game's poison bog." : ""));
      host.append(h("div.z-field", { "data-setting": "water-size" }, h("div.z-field-top", h("span.z-field-name", "Size"), h("span.z-grow"),
        h("span.z-field-val", `${fmt(rc.width)} × ${fmt(rc.length)} m`)), h("div.z-field-say", "Drag the blue handles.")));
      if (rc.ground === null) { host.append(h("div.z-field", { "data-setting": "depth" }, h("div.z-field-top", h("span.z-field-name", "Depth")), h("div.z-field-say", "No ground below. Drag middle handle."))); return; }
      const [lo, hi] = rc.w.depths, pct = (v) => `${Math.round(((v - lo) / (hi - lo || 1)) * 100)}%`;
      const val = h("span.z-field-val", `${fmt(rc.depth)} m`);
      const s = h("input.z-slider", { type: "range", min: String(lo), max: String(hi), step: "0.1", value: String(rc.depth), "data-k": "depth", "aria-label": "Depth",
        disabled: !!changes.readOnly || !!ctx.readOnly, style: `--p:${pct(rc.depth)}` });
      const swim = h("div.z-field-sub", { "data-k": "swim" }, swimSay(rc.depth, rc.w.swim));
      s.oninput = () => { val.textContent = `${fmt(Number(s.value))} m`; s.style.setProperty("--p", pct(Number(s.value))); swim.textContent = swimSay(Number(s.value), rc.w.swim); };
      s.onchange = () => { setRect(a.hash, { depth: Number(s.value) }); ctx.rerender(); };
      host.append(h("div.z-field", { "data-setting": "depth" }, h("div.z-field-top", h("span.z-field-name", "Depth"), h("span.z-grow"), val), s,
        h("div.z-field-sub", "Surface height above the ground."), ...(rc.w.swim ? [swim] : [])));
    };
  if (properties) offs.push(properties.addSection({ id: "water", label: "Water", order: 40, when: (a) => isWater(a) && kindOf(a) === "water", render: renderRect }));
  if (properties) offs.push(properties.addSection({ id: "lava", label: "Lava", order: 40, when: (a) => isWater(a) && kindOf(a) === "lava", render: renderRect }));
  if (properties) offs.push(properties.addSection({ id: "poison", label: "Poison", order: 40, when: (a) => isWater(a) && kindOf(a) === "poison", render: renderRect }));
  if (addGroundItem) offs.push(addGroundItem({ id: "water-here", label: "Water here",
    when: () => !changes.readOnly && !!(changes.snap && changes.snap.placer),
    run: async (at) => {
      const k = await changes.snap.placer.kit().catch(() => null);
      const piece = ((k && k.pieces) || []).find((p) => p.id === "water") || ((k && k.pieces) || []).find((p) => p.water) || WATER;
      const hash = await changes.snap.placer.drop(piece, { x: at.x, y: at.y });
      if (hash && editor.select) editor.select([hash]);
      if (hash) toast("Drag the handles to stretch it.", "info", { ms: 4000 });
    } }));
  paint();

  return {
    isWater, rectOf, setRect, paint, handleAt,
    get handles() { return shown ? meshes.map((m) => ({ id: m.userData.spot.id, p: m.position.toArray() })) : []; },
    get dragging() { return drag ? drag.spot.id : null; },
    dispose() {
      endDrag(false);
      removeEventListener("pointerdown", pd, true); removeEventListener("pointermove", pm, true);
      removeEventListener("pointerup", pu, true); removeEventListener("keydown", key, true);
      offExit();
      for (const o of offs) { try { o(); } catch (e) { /* ignore */ } }
      if (scene) scene.remove(group);
      for (const m of meshes) m.material.dispose();
      for (const g of Object.values(geo)) g.dispose();
    },
  };
}

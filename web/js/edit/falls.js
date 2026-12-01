// Where a falling ladder lands (a design decision, 2026-11-23: a clear picture to set the ladder's top and bottom and so its height; the bottom may clip). On ONE selected ladder you placed
// that an "A ladder falls" wire moves:
//   - a see-through copy of the ladder where it lands (its own drawn meshes, their geometry shared, one see-through material in Logic's colour), or its box
//     while its model is not drawn;
//   - a dashed line from where its foot stands to where it lands, a mark across the landing top ("Top") and bottom ("Bottom": how far over, on or into the
//     floor under it its foot ends up);
//   - a round handle on the landing top: drag it up or down (Shift: finer). The copy, the marks and the numbers follow the drag; letting go writes the
//     ladder's `fall` (changes.fall: {drop, speed}), one undo step ("Falls 4.5 m"); Esc puts it back.
// The Properties window's Fall tab: Distance and Speed (sliders, a number to type), Reset (its own height, so its top lands where its foot was; the Deku Tree's
// ladder as far as its own clip took it, 10.53 m). The defaults and limits are the build's (oot/falls.py, through the kit's `fall`: multi.decorate).
// The build makes it fall as the game moves its lifts and cages, a placement group of its own (oot/movegroup.py): built from the files, NOT seen in the game.
// While placing, grabbing, drawing a path or dragging a wire or the range ring it hides.
//   installFalls(editor, changes, {canvas, scene, properties, busy}) → {handle, labels, svg, ghost, get shown, get drop (how far, m), get dragging, start(x, y),
//     move(x, y), letGo(x, y) (written, or false), cancel(), place(), isFalling(hash), dispose}
import * as THREE from "three";
import { h } from "./dom.js";

export const COLOR = 0x3fc1b0;   // (Logic's colour: the top bar's Logic tab)
// the build's limits and defaults when the kit has none (oot/falls.py DROP_RANGE, SPEED_RANGE, SPEED)
export const FALL = Object.freeze({ drops: [0.1, 100], speeds: [0.5, 20], speed: 7.5 });
const LOOK = { opacity: 0.3, step: 0.05, fine: 0.01, speedStep: 0.25, onFloor: 0.05, still: 3 };
const m2 = (v) => Math.round(v * 100) / 100;
const words = (v) => `${m2(v)} m`;

export function installFalls(editor, changes, { canvas, scene, properties = null, busy = () => false } = {}) {
  const obj = (x) => editor.objects.get(x);
  const cam = () => editor.scene && editor.scene.three && editor.scene.three.camera;
  const toast = (m, k = "info", o) => { try { editor.ui.toast(m, k, o); } catch (e) { /* (no toasts) */ } };
  const typeOf = (a) => ((a && a.type) || "").replace(/_MkS$/, "");
  const kitFall = (a) => { try { const k = changes.kitPieceOf ? changes.kitPieceOf(typeOf(a)) : null; return (k && k.fall) || null; } catch (e) { return null; } };
  const shownOf = (x) => { const c = changes.current ? changes.current(x) : null, a = obj(x); return c && a ? { ...a, ...c } : c || a || null; };

  // ---- which ladders fall: those an "A ladder falls" wire (or a step of one) of this map moves, found once a change (never per frame or per selection);
  // kept as the scene's hashes, and only pieces you placed (the store's "@" ones)
  let falling = new Set();
  function walk(v, out) {
    if (Array.isArray(v)) { for (const x of v) walk(x, out); return; }
    if (!v || typeof v !== "object") return;
    if (v.kind === "ladder_fall" && typeof v.target === "string") out.add(v.target);
    for (const k in v) { const x = v[k]; if (x && typeof x === "object") walk(x, out); }
  }
  function rewire() {
    const out = new Set(), st = changes.store;
    if (st && Array.isArray(st.changes)) {
      const set = st.scope;
      for (const c of st.changes) if (c && c.op === "trigger" && (c.set === set || (st._in && st._in(c, set)))) walk(c.then, out);
    }
    falling = new Set();
    for (const s of out) if (s.startsWith("@")) falling.add(changes.sceneHash ? changes.sceneHash(s) : s);
  }
  const isFalling = (x) => typeof x === "string" && falling.has(x);

  // the one ladder it is for, or null
  function target() {
    if (busy()) return null;
    const sel = editor.selection ? editor.selection() : [];
    return sel.length === 1 && isFalling(sel[0]) && obj(sel[0]) ? sel[0] : null;
  }

  // ---- the ladder where it stands: its box's lowest and highest points in the world, its middle, its own height (kept until a change, the selection or the
  // area changes: one matrix then, nothing a frame)
  let frameMemo = { x: null, f: null };
  const corner = new THREE.Vector3();
  function frameOf(x) {
    if (frameMemo.x === x) return frameMemo.f;
    const a = shownOf(x);
    if (!a || !a.p) return null;
    const b = editor.scene && editor.scene.boundsOf ? editor.scene.boundsOf(a.type) || editor.scene.boundsOf(typeOf(a)) : null;
    const lo = b ? b[0] : [-0.5, 0, -0.5], hi = b ? b[1] : [0.5, 1, 0.5];
    const sy = Array.isArray(a.s) ? Number(a.s[1]) || 1 : 1;
    let m = null;
    try { m = editor.scene && editor.scene.matrixOf ? editor.scene.matrixOf(a) : null; } catch (e) { m = null; }
    let y0 = Infinity, y1 = -Infinity, cx = 0, cz = 0;
    for (let i = 0; i < 8; i++) {
      corner.set(i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]);
      if (m) corner.applyMatrix4(m); else corner.set(a.p[0] + corner.x, a.p[1] + corner.y * sy, a.p[2] + corner.z);
      y0 = Math.min(y0, corner.y); y1 = Math.max(y1, corner.y); cx += corner.x / 8; cz += corner.z / 8;
    }
    const kf = kitFall(a);
    // (how far it falls when its change does not say, as the build reckons it: the kit's (the Deku Tree's ladder: its clip), else its own height, times its scale)
    const own = (kf && Number(kf.drop) > 0 ? Number(kf.drop) : (hi[1] - lo[1])) * sy;
    const f = { a, lo, hi, m, y0, y1, cx, cz, own };
    frameMemo = { x, f };
    floorMemo = { x: null, d: null, y: null };
    return f;
  }
  const forget = () => { frameMemo = { x: null, f: null }; floorMemo = { x: null, d: null, y: null }; };
  function limitsOf(x) {
    const kf = kitFall(obj(x)) || {};
    return { drops: Array.isArray(kf.drops) ? kf.drops : FALL.drops, speeds: Array.isArray(kf.speeds) ? kf.speeds : FALL.speeds, speed: Number(kf.speed) || FALL.speed };
  }
  const fallOf = (x) => { try { return (changes.fallOf && changes.fallOf(x)) || null; } catch (e) { return null; } };
  function dropOf(x) {
    if (drag && drag.x === x) return drag.d;
    const f = fallOf(x), fr = frameOf(x);
    return f && Number(f.drop) > 0 ? Number(f.drop) : fr ? fr.own : 0;
  }
  const speedOf = (x) => { const f = fallOf(x); return f && Number(f.speed) > 0 ? Number(f.speed) : limitsOf(x).speed; };

  // ---- the floor under where its foot lands: a ray down from just over it, past the ladder (editor.scene.groundBelow); kept per place and fall, and not
  // asked while dragging (a ray is many meshes; it is asked again when let go)
  let floorMemo = { x: null, d: null, y: null };
  function floorUnder(x, fr, d) {
    if (floorMemo.x === x && floorMemo.d === d) return floorMemo.y;
    let y = null;
    try { const q = editor.scene && editor.scene.groundBelow ? editor.scene.groundBelow([fr.cx, fr.y0 - d + 0.3, fr.cz], [x]) : null; if (q && q.point && Number.isFinite(q.point[1])) y = q.point[1]; } catch (e) { y = null; }
    floorMemo = { x, d, y };
    return y;
  }
  function footWords(x, fr, d) {
    const fy = floorUnder(x, fr, d);
    if (fy === null) return "no floor under it";
    const gap = fr.y0 - d - fy;
    if (Math.abs(gap) < LOOK.onFloor) return "on the floor";
    return gap > 0 ? `${words(gap)} over the floor` : `${words(-gap)} into the floor`;
  }

  // ---- what is drawn: the see-through copy (a mesh per drawn part, sharing the part's geometry) or its box
  const g = new THREE.Group();
  g.name = "falls";
  const mat = new THREE.MeshBasicMaterial({ color: COLOR, transparent: true, opacity: LOOK.opacity, depthWrite: false });
  const boxGeo = new THREE.BoxGeometry(1, 1, 1);
  const boxMesh = new THREE.Mesh(boxGeo, mat);
  boxMesh.matrixAutoUpdate = false; boxMesh.frustumCulled = false; boxMesh.renderOrder = 995; boxMesh.visible = false;
  boxMesh.raycast = () => {};   // (never hit by a ray: a click goes to what is behind it)
  g.add(boxMesh);
  const parts = [];   // [{mesh (ours), src: {mesh, i}}]
  let partsOf = null;
  const down = new THREE.Matrix4(), tmp = new THREE.Matrix4(), boxLocal = new THREE.Matrix4();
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
  function showGhost(x, fr, d) {
    partsFor(x);
    down.makeTranslation(0, -d, 0);
    for (const p of parts) {
      p.src.mesh.getMatrixAt(p.src.i, tmp);
      p.mesh.matrix.multiplyMatrices(p.src.mesh.matrixWorld, tmp).premultiply(down);
      p.mesh.matrixWorld.copy(p.mesh.matrix);
      p.mesh.visible = true;
    }
    boxMesh.visible = !parts.length;
    if (!parts.length) {
      const { lo, hi } = fr;
      boxLocal.makeScale(Math.max(0.05, hi[0] - lo[0]), Math.max(0.05, hi[1] - lo[1]), Math.max(0.05, hi[2] - lo[2]));
      boxLocal.setPosition((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2);
      if (fr.m) boxMesh.matrix.multiplyMatrices(fr.m, boxLocal).premultiply(down);
      else boxMesh.matrix.copy(boxLocal).premultiply(down).premultiply(tmp.makeTranslation(fr.a.p[0], fr.a.p[1], fr.a.p[2]));
      boxMesh.matrixWorld.copy(boxMesh.matrix);
    }
    g.visible = true;
  }
  function hideGhost() { g.visible = false; partsOf = null; triedOf = null; }

  // ---- the marks (an SVG over the view, as the range ring's) and the handle
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "oe-fallmarks");
  const drop_ = document.createElementNS(NS, "path"), ticks = document.createElementNS(NS, "path");
  drop_.setAttribute("class", "drop"); ticks.setAttribute("class", "ticks");
  svg.append(drop_, ticks);
  const handle = h("button.oe-fallhandle", { type: "button", hidden: true, title: "Drag up or down: where the ladder lands (Shift: finer)", "aria-label": "Where the ladder lands" });
  const topLabel = h("div.oe-falllabel", { hidden: true }), footLabel = h("div.oe-falllabel.foot", { hidden: true });

  const v = new THREE.Vector3();
  let rect = null;   // (the canvas's box, read at the start of a place, before anything is written; the drag uses it too)
  // a world point on screen (client px) into `out`; false behind the camera (no new arrays: it runs a frame)
  const S0 = [0, 0], S1 = [0, 0], ST = [0, 0], SQ = [0, 0], L = [0, 0], R = [0, 0];
  function screen(x, y, z, out) {
    const c = cam();
    if (!c || !rect) return false;
    v.set(x, y, z).project(c);
    if (v.z > 1 || v.z < -1) return false;
    out[0] = rect.left + (v.x + 1) / 2 * rect.width; out[1] = rect.top + (1 - v.y) / 2 * rect.height;
    return true;
  }
  const seg = (a, b) => `M${a[0].toFixed(1)} ${a[1].toFixed(1)}L${b[0].toFixed(1)} ${b[1].toFixed(1)}`;
  // a mark across the box at its landing top or bottom (the world corners of that face, the leftmost to the rightmost on screen)
  function tick(fr, top, d) {
    let any = false;
    for (let i = 0; i < 4; i++) {
      corner.set(i & 1 ? fr.hi[0] : fr.lo[0], top ? fr.hi[1] : fr.lo[1], i & 2 ? fr.hi[2] : fr.lo[2]);
      if (fr.m) corner.applyMatrix4(fr.m); else corner.set(corner.x + fr.a.p[0], corner.y + fr.a.p[1], corner.z + fr.a.p[2]);
      if (!screen(corner.x, corner.y - d, corner.z, SQ)) return "";
      if (!any || SQ[0] < L[0]) { L[0] = SQ[0]; L[1] = SQ[1]; }
      if (!any || SQ[0] > R[0]) { R[0] = SQ[0]; R[1] = SQ[1]; }
      any = true;
    }
    return seg(L, R);
  }

  let shown = null, drag = null, raf = 0;
  // (what the last place drew from: the same camera, ladder and fall need nothing drawn again)
  const lastCam = new THREE.Matrix4();
  let last = { x: null, d: null, w: 0, h: 0, drag: false };
  function clear() {
    shown = null; last.x = null; svg.remove(); handle.hidden = true; topLabel.hidden = true; footLabel.hidden = true; hideGhost();
  }
  function place(force = false) {
    const x = target() || (drag ? drag.x : null);
    if (!x) { clear(); return; }
    const fr = frameOf(x);
    if (!fr) { clear(); return; }
    shown = x;
    if (!parts.length && partsOf === x && !drag && ++partsTry % 30 === 0 && partsTry <= 600) { partsOf = null; force = true; }   // (its model drawn since? see partsFor)
    const d = dropOf(x), c = cam();
    rect = canvas && canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : null;
    if (!force && c && rect && last.x === x && last.d === d && last.drag === !!drag && last.w === rect.width && last.h === rect.height && lastCam.equals(c.matrixWorld)) return;
    if (c) lastCam.copy(c.matrixWorld);
    last.x = x; last.d = d; last.drag = !!drag; last.w = rect ? rect.width : 0; last.h = rect ? rect.height : 0;
    showGhost(x, fr, d);
    const s0 = screen(fr.cx, fr.y0, fr.cz, S0), sb = screen(fr.cx, fr.y0 - d, fr.cz, S1), st = screen(fr.cx, fr.y1 - d, fr.cz, ST);
    drop_.setAttribute("d", s0 && sb ? seg(S0, S1) : "");
    ticks.setAttribute("d", tick(fr, true, d) + tick(fr, false, d));
    svg.classList.toggle("drag", !!drag);
    if (!svg.isConnected) document.body.append(svg);
    if (!handle.isConnected) document.body.append(handle);
    if (!topLabel.isConnected) document.body.append(topLabel);
    if (!footLabel.isConnected) document.body.append(footLabel);
    handle.hidden = !st; topLabel.hidden = !st; footLabel.hidden = !sb;
    if (st) {
      handle.style.transform = `translate(${ST[0]}px, ${ST[1]}px) translate(-50%, -50%)`;
      topLabel.style.transform = `translate(${ST[0] + 16}px, ${ST[1] - 10}px)`;
      topLabel.textContent = `Top · falls ${words(d)}`;
      topLabel.classList.toggle("drag", !!drag);
    }
    if (sb) {
      footLabel.style.transform = `translate(${S1[0] + 16}px, ${S1[1] - 10}px)`;
      footLabel.textContent = drag ? "Bottom" : `Bottom · ${footWords(x, fr, d)}`;
    }
  }
  // (each frame while it shows: the camera moves, the ladder is dragged)
  function loop() { raf = 0; place(); if (shown || drag) raf = requestAnimationFrame(loop); }
  function kick(force = false) { if (!raf) raf = requestAnimationFrame(loop); place(force); }

  // ---- the drag: the mouse on an upright plane through the ladder, facing the camera; the landing top follows it
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), plane = new THREE.Plane(), hit = new THREE.Vector3(), facing = new THREE.Vector3();
  function heightAt(x, y, fr) {
    const c = cam();
    if (!c || !canvas) return null;
    const r = rect || canvas.getBoundingClientRect();   // (the box the last frame read: no layout read after the handle was moved)
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, c);
    c.getWorldDirection(facing);
    facing.y = 0;
    if (facing.lengthSq() < 1e-6) return null;   // (straight down at it: no upright plane faces the camera)
    facing.normalize();
    plane.setFromNormalAndCoplanarPoint(facing, v.set(fr.cx, fr.y1, fr.cz));
    return ray.ray.intersectPlane(plane, hit) ? hit.y : null;
  }
  function start(x, y) {
    const t = target();
    if (!t || drag || changes.readOnly) return false;
    const fr = frameOf(t);
    if (!fr) return false;
    const d = dropOf(t);
    drag = { x: t, d0: d, d, lim: limitsOf(t).drops, grab: null, fr, sx: x, sy: y, moved: x === undefined };
    document.documentElement.classList.add("oe-falling");
    if (x !== undefined) { const yy = heightAt(x, y, fr); drag.grab = yy === null ? null : (fr.y1 - d) - yy; }   // (where on the handle it was taken: no jump)
    kick();
    return true;
  }
  function move(x, y, fine = false) {
    if (!drag) return false;
    // (a press with no move is no change: the fall keeps its own value until the mouse has gone a few pixels, then takes the 5 cm steps)
    if (!drag.moved) { if (Math.abs(x - drag.sx) + Math.abs(y - drag.sy) < LOOK.still) return true; drag.moved = true; }
    const yy = heightAt(x, y, drag.fr);
    if (yy === null) return false;
    if (drag.grab === null) drag.grab = 0;
    const st = fine ? LOOK.fine : LOOK.step, [lo, hi] = drag.lim;
    drag.d = Math.max(lo, Math.min(hi, Math.round((drag.fr.y1 - (yy + drag.grab)) / st) * st));
    place();
    return true;
  }
  function end_() { const d = drag; drag = null; document.documentElement.classList.remove("oe-falling"); place(true); return d; }
  // let go: the new fall, one undo step (none when it is the same)
  function drop(x, y, fine) {
    if (!drag) return false;
    if (x !== undefined) move(x, y, fine);
    const d = end_();
    if (Math.abs(d.d - d.d0) < 1e-9) return false;
    return write(d.x, { drop: m2(d.d) }, `Falls ${words(d.d)}`);
  }
  function cancel() { if (!drag) return false; end_(); return true; }
  // (the fall as it is with `patch` on it: what is not said stays as set; null takes it back to the default)
  function write(x, patch, label) {
    const was = fallOf(x) || {}, n = { ...was, ...patch };
    for (const k of Object.keys(n)) if (n[k] === null || n[k] === undefined) delete n[k];
    try { changes.fall(x, Object.keys(n).length ? n : null, { label }); } catch (e) { toast(e.message, "warn"); return false; }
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

  // ---- the Fall tab
  const offs = [];
  if (properties) offs.push(properties.addSection({ id: "fall", label: "Fall", order: 42,
    when: (a) => !!a && isFalling(a.hash),
    untested: (a) => (a && isFalling(a.hash) ? [{ what: "Fall", why: "made from the game's files, not yet tried in the game" }] : []),
    render: (host, a, ctx) => {
      const x = a.hash, fr = frameOf(x), lim = limitsOf(x), d = dropOf(x), sp = speedOf(x), f = fallOf(x) || {}, ro = !!(ctx && ctx.readOnly) || !!changes.readOnly;
      host.append(h("h3.oe-props-h", "Fall"), h("p.oe-props-lead", "Where it lands when a Logic rule makes it fall."));
      host.append(field("Distance", "fall-drop", d, lim.drops, LOOK.step, " m", ro, f.drop !== undefined, fr ? `Starts at ${words(fr.own)}` : "",
        (n) => write(x, { drop: n }, `Falls ${words(n)}`), () => write(x, { drop: null }, "Falls its own height")));
      host.append(field("Speed", "fall-speed", sp, lim.speeds, LOOK.speedStep, " m/s", ro, f.speed !== undefined, `Starts at ${lim.speed} m/s`,
        (n) => write(x, { speed: n }, `Falls at ${n} m/s`), () => write(x, { speed: null }, `Falls at ${lim.speed} m/s`)));
      if (fr) host.append(h("div.z-field-say.oe-fall-say", `Its foot lands ${footWords(x, fr, d)}.`));
      host.append(h("div.z-field-sub", "Drag the top of the see-through ladder in the view to move where it lands."));
    },
    changed: (a) => !!(a && fallOf(a.hash)),
    reset: (a) => { if (a && fallOf(a.hash)) write(a.hash, { drop: null, speed: null }, "Falls as it was"); } }));
  // a slider and a number to type, one undo step when let go or typed
  function field(name, key, cur, [lo, hi], step, unit, ro, said, sub, set, reset) {
    const val = h("input.z-input.oe-fall-num", { type: "number", min: String(lo), max: String(hi), step: String(step), value: String(m2(cur)), disabled: ro, "aria-label": name, "data-k": `${key}-num` });
    const r = h("input.z-slider", { type: "range", min: String(lo), max: String(hi), step: String(step), value: String(cur), "aria-label": name, disabled: ro, "data-k": key });
    const fill = () => r.style.setProperty("--p", `${((Number(r.value) - lo) / (hi - lo)) * 100}%`);
    fill();
    const take = (n) => { if (!Number.isFinite(n)) return; n = Math.max(lo, Math.min(hi, m2(n))); if (Math.abs(n - cur) > 1e-9) set(n); };
    r.oninput = () => { val.value = String(m2(Number(r.value))); fill(); };
    r.onchange = () => take(Number(r.value));
    val.onchange = () => take(Number(val.value));
    return h("div.z-field", { "data-setting": key },
      h("div.z-field-top", h("span.z-field-name", name), val, h("span.oe-fall-unit", unit.trim()),
        h("button.z-btn.sm.quiet", { type: "button", "data-act": "reset", disabled: ro || !said, title: sub, onclick: reset }, "Reset")),
      r, h("div.z-field-sub", sub));
  }

  if (changes.input) offs.push(changes.input.on("cancel", () => cancel(), { priority: 60 }));
  offs.push(
    editor.on("selection:changed", () => { if (!drag) { forget(); kick(true); } }),
    editor.on("mode:changed", () => { cancel(); kick(true); }),
    editor.on("layout:loaded", () => { cancel(); forget(); partsOf = null; rewire(); kick(true); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => { rewire(); forget(); partsOf = null; kick(true); }));
  rewire();
  kick();

  return {
    handle, svg, ghost: g, labels: { top: topLabel, foot: footLabel }, start, move, letGo: drop, cancel, place, isFalling,
    get shown() { return shown; }, get drop() { return shown ? dropOf(shown) : null; }, get dragging() { return !!drag; },
    get parts() { return parts.filter((p) => p.mesh.visible).length; },
    dispose() {
      cancel();
      if (raf) cancelAnimationFrame(raf);
      for (const off of offs) { try { off && off(); } catch (e) { /* */ } }
      svg.remove(); handle.remove(); topLabel.remove(); footLabel.remove();
      if (scene) scene.remove(g);
      mat.dispose(); boxGeo.dispose();   // (the copies share the drawn parts' geometry: theirs to keep)
    },
  };
}

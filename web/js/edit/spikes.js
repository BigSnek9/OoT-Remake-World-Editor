// The circling spike disc (Obj_MoveSpike_A_02; oot/movespike.py, tasks/atlas/movespike.md; a design decision, 2026-11-27: working in full, with the way it turns chosen in the editor). The game sends it round the object its "Reference" link names (a DestinationAnchor in all 6 of its placements), at
// the distance across it stands from that centre when it starts, at MoveSpeed m/s; IsReverseMove picks the way (true: anticlockwise seen from above)
// [program + files]. The server's `orbit` change keeps it: {"op": "orbit", "set", "hash", "center", "reverse"?, "speed"?}. The sliding spikes are rails.js's.
// While one circling spike is selected (Visual Helpers: Platform paths on) its circle shows: a ring at its height, the centre (an orb on a post),
// arrows going round its way at its speed, and a ghost of the disc going round. A game spike's own circle shows as the game has it.
// The right-click menu and the Properties window's Circle tab: Set circle / Edit circle, Way (Clockwise / Anticlockwise), Speed (Slow 2.5, Normal 5:
// the game's own default, Fast 10 m/s), Size (how far from the centre), Remove circle. Edit circle puts arrows on the centre (drag it; the prompt bar
// says the size and has the way and Done); Enter or Esc ends it. Moving the spike moves its circle (changes.js _carryOrbit); a copy keeps its own
// (index.js add). Every change is one undo step. Not run in game yet (the build's info line says so).
//   installSpikes(editor, changes, {canvas, scene, addMenuItem, properties, input}) → {isCircler(a), circleOf(h), setCircle(h, spec),
//     start(h), finish(), editing, ring, flow, ghost, centreMarker, dispose}
import * as THREE from "three";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { brightGizmo } from "./glow.js";
import { barMaterial, makeBar, placeBar, localBox } from "./outline.js";
import { h as mk } from "./dom.js";
import { mountPrompt } from "./pill.js";
import { pieceName } from "./labels.js";
import { visual, onVisual } from "../visuals.js";
import { helpMark } from "../tips.js";
import { SPIKES } from "./rails.js";

const typeOf = (a) => ((a && a.type) || "").replace(/_MkS$/, "");
const SEGS = 40;            // (the ring's bars)
const NEW_RADIUS = 3;       // m: Set circle's centre, to the camera's right (the game's are 2.5 to 6.9)
const MIN_RADIUS = 0.2;     // m across (oot/movespike.py MIN_RADIUS)
const SIZES = [1.5, 2.5, 3.5, 5, 7, 10];
const GAP = 2.5;            // m between the arrows going round
const LOOK = { ring: 0xffb347, centre: 0xffd400 };
const r6 = (v) => Math.round(v * 1e6) / 1e6;
const fmt = (v) => (Math.round(v * 10) / 10).toFixed(1).replace(/\.0$/, "");
const SPEEDS = [["slow", "Slow"], ["normal", "Normal"], ["fast", "Fast"]];
export const CIRCLE_CARD = "A circling spike disc goes round its centre, at the distance it stands from it, for as long as the area is loaded. It " +
  "turns back when it bumps into a wall, a block or another spike. Way: which way round, seen from above. Two spikes round one point share it, as " +
  "the Shadow Temple's do. It hurts Link and knocks him back; ice freezes it for a while and fire melts the ice. Turning the disc itself does not " +
  "change its way.";

export function installSpikes(editor, changes, { canvas, scene, addMenuItem = null, properties = null, input = changes.input } = {}) {
  const toast = (t, l = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(t, l, o) : undefined);
  let spikes = SPIKES;
  try {
    const p = editor.maker && editor.maker.kitRaw ? editor.maker.kitRaw() : editor.api && editor.api.get ? editor.api.get("/api/kit") : null;
    if (p && p.then) p.then((k) => { const sp = k && k.spikes; if (sp && Array.isArray(sp.circle)) spikes = Object.freeze({ ...SPIKES, ...sp, speed: { ...SPIKES.speed, ...(sp.speed || {}) } }); paint(); }).catch(() => {});
  } catch (e) { /* (the defaults) */ }
  const obj = (h) => editor.objects.get(h);
  const isCircler = (a) => !!a && spikes.circle.includes(typeOf(a));
  const cur = (h) => { try { return changes.current ? changes.current(h) : null; } catch (e) { return null; } };
  const placeOf = (h) => { const a = obj(h), c = cur(h); return { p: (c && c.p) || a.p, s: (c && c.s) || a.s || [1, 1, 1] }; };
  const nameOf = (h) => { try { return pieceName(editor, changes, obj(h)); } catch (e) { return "object"; } };
  const across = (a, b) => Math.hypot(a[0] - b[0], a[2] - b[2]);

  // the circle: yours (the orbit change), else the game's own (the anchor its Reference link names, moved by how far the spike stands from where the
  // game placed the spike it is or was copied from: what the build gives it, oot/movespike.py follow). {center, reverse, speed, game?} or null
  function circleOf(h) {
    const a = obj(h);
    if (!isCircler(a)) return null;
    const own = changes.orbitOf ? changes.orbitOf(h) : null;
    const c = cur(h), raw = (c && c.raw) || a.raw || {}, dyn = raw.Dynamic || {};
    const sp = Number(dyn.MoveSpeed), speed = Number.isFinite(sp) && sp > 0 ? sp : spikes.speed.default;
    if (own) return { center: own.center, reverse: own.reverse, speed: own.speed !== null ? own.speed : speed };
    let g = h, x = c, n = 0;
    while (x && x.template && n++ < 16) { g = changes.sceneHash ? changes.sceneHash(x.template) : x.template; x = cur(g); }
    const home = (editor.objects.original && editor.objects.original(g)) || obj(g), links = (home && home.links) || [];   // (where the game placed it, not where it is shown)
    const ref = links.find((l) => l && l.name === "Reference");
    if (!ref || !home || !Array.isArray(home.p)) return null;
    const anchor = cur(ref.to) || obj(ref.to);
    if (!anchor || !Array.isArray(anchor.p)) return null;
    const now = placeOf(h).p, d = [0, 1, 2].map((i) => now[i] - home.p[i]);
    return { center: anchor.p.map((v, i) => r6(v + d[i])), reverse: dyn.IsReverseMove === true, speed, game: true };
  }
  function setCircle(h, spec, label = "Circle") {
    let out = false;
    try { out = changes.gesture ? changes.gesture(label, () => changes.orbit(h, spec)) : changes.orbit(h, spec); }
    catch (err) { toast("Can't keep that circle", "error"); console.error("spikes: circle", err); }
    paint();
    return out;
  }
  // (one setting changed: the rest as they are, a game circle made yours)
  function patch(h, fields, label) {
    const c = circleOf(h);
    if (!c) return false;
    const spec = { center: c.center.slice(), reverse: c.reverse, speed: c.speed, ...fields };
    return setCircle(h, spec, label);
  }
  // Set circle: the centre NEW_RADIUS m to the camera's right, at the spike's height (the game's centres stand level with their spikes)
  function newCentre(h) {
    const here = placeOf(h).p, cam = editor.scene.three && editor.scene.three.camera;
    const v = cam ? new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion) : new THREE.Vector3(1, 0, 0);
    let dx = v.x, dz = v.z, len = Math.hypot(dx, dz);
    if (len < 1e-6) { dx = 1; dz = 0; len = 1; }
    return [r6(here[0] + dx / len * NEW_RADIUS), r6(here[1]), r6(here[2] + dz / len * NEW_RADIUS)];
  }
  // Size: the centre moved along the line from the spike through it, so the spike stands `r` m from it
  function sizeTo(h, r) {
    const c = circleOf(h), here = placeOf(h).p;
    if (!c) return false;
    let dx = c.center[0] - here[0], dz = c.center[2] - here[2], len = Math.hypot(dx, dz);
    if (len < 1e-6) { dx = 1; dz = 0; len = 1; }
    return patch(h, { center: [r6(here[0] + dx / len * r), c.center[1], r6(here[2] + dz / len * r)] }, "Circle size");
  }

  // ---- what is drawn ---------------------------------------------------------------------------------------------------
  const g = new THREE.Group();
  g.name = "circling spike";
  g.visible = false;
  scene.add(g);
  const NO_HIT = () => {};
  const ringMat = barMaterial(LOOK.ring, 0.9), postMat = barMaterial(0xdfe8f0, 0.75);
  const ring = new THREE.Group();
  for (let i = 0; i < SEGS; i++) ring.add(makeBar(ringMat, 3));
  const post = makeBar(postMat, 1.5);
  const ball = new THREE.SphereGeometry(1, 16, 12);
  const centreMat = new THREE.MeshBasicMaterial({ color: LOOK.centre, depthTest: false, depthWrite: false, transparent: true, opacity: 0.9 });
  const centre = new THREE.Mesh(ball, centreMat);
  centre.renderOrder = 999;
  centre.scale.setScalar(0.25);
  const flowMat = new THREE.MeshBasicMaterial({ color: 0xfff1d6, depthTest: false, depthWrite: false, transparent: true, opacity: 0.9 });
  const cone = new THREE.ConeGeometry(0.42, 1, 12);
  cone.rotateX(Math.PI / 2);
  const flow = new THREE.Group();
  const ghostMat = new THREE.MeshBasicMaterial({ color: LOOK.ring, transparent: true, opacity: 0.22, depthWrite: false });
  const ghost = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), ghostMat);
  ghost.renderOrder = 995;
  ghost.frustumCulled = false;
  g.add(ring, post, centre, flow, ghost);
  g.traverse((o) => { o.raycast = NO_HIT; });
  // the circle as shown: {h, c (centre at the spike's height), r, a0 (the spike's angle), dir (+1 anticlockwise from above), speed, lo, hi, key}
  let shown = null, t0 = performance.now();
  const reduceMotion = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fv = new THREE.Vector3(), fq = new THREE.Quaternion(), fs = new THREE.Vector3(), fm = new THREE.Matrix4(), fz = new THREE.Vector3(0, 0, 1), fd = new THREE.Vector3();
  // the place round the circle after s metres from the spike's own place: the game's angle sign (oot/movespike.py: +angle turns x toward -z,
  // anticlockwise seen from above with +x right and +z toward you)
  function at(f, s, out) {
    const ang = f.a0 + f.dir * s / f.r;
    out.set(f.c[0] + f.r * Math.cos(ang), f.c[1], f.c[2] - f.r * Math.sin(ang));
    return out;
  }
  function makeArrow(k) {
    const m = new THREE.Mesh(cone, flowMat);
    m.renderOrder = 999;
    m.frustumCulled = false;
    m.matrixAutoUpdate = false;
    m.raycast = NO_HIT;
    m.onBeforeRender = (renderer, sc, cam) => {
      const f = shown;
      if (!f || k >= f.n) return;
      const t = reduceMotion ? 0 : (performance.now() - t0) / 1000;
      const s = t * f.speed + k * (2 * Math.PI * f.r / f.n);
      at(f, s, fv);
      const ang = f.a0 + f.dir * s / f.r;
      fd.set(-Math.sin(ang) * f.dir, 0, -Math.cos(ang) * f.dir);   // (d/ds of at(): the way it goes)
      fq.setFromUnitVectors(fz, fd);
      fv.y += 0.15;
      const hgt = (renderer.domElement && renderer.domElement.clientHeight) || 600;
      const per = cam.isPerspectiveCamera ? 2 * fv.distanceTo(cam.position) * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2) / hgt : 0.01;
      const size = Math.max(0.35, per * 11);
      fs.set(size * 0.7, size * 0.7, size);
      m.matrix.copy(fm.compose(fv, fq, fs));
      m.matrixWorld.copy(m.matrix);
    };
    return m;
  }
  const gv = new THREE.Vector3();
  ghost.onBeforeRender = () => {
    const f = shown;
    if (!f) return;
    at(f, reduceMotion ? 0 : (performance.now() - t0) / 1000 * f.speed, gv);
    ghost.position.set(gv.x + (f.lo[0] + f.hi[0]) / 2, gv.y + (f.lo[1] + f.hi[1]) / 2, gv.z + (f.lo[2] + f.hi[2]) / 2);
    ghost.updateMatrix(); ghost.updateMatrixWorld(true);
  };
  const va = new THREE.Vector3(), vb = new THREE.Vector3();
  function shownHash() {
    if (editing) return editing;
    if (!visual("paths")) return null;
    const sel = editor.selection ? editor.selection() : [];
    return sel.length === 1 && isCircler(obj(sel[0])) ? sel[0] : null;
  }
  function paint() {
    const h = shownHash(), c = h ? circleOf(h) : null;
    if (!c) { g.visible = false; shown = null; if (arrows) arrows.detach(); return; }
    const here = placeOf(h).p, r = across(here, c.center);
    const cc = [c.center[0], here[1], c.center[2]];
    const key = JSON.stringify([h, cc, here, c.reverse, c.speed]);
    if (!shown || shown.key !== key) t0 = performance.now();
    let lo = [-0.75, 0, -0.75], hi = [0.75, 0.65, 0.75];
    try { const b = localBox(editor, changes, obj(h)), sc = placeOf(h).s; lo = b[0].map((x, i) => x * sc[i]); hi = b[1].map((x, i) => x * sc[i]); } catch (e) { /* (the disc's size) */ }
    shown = { key, h, c: cc, r: Math.max(r, 1e-3), a0: Math.atan2(-(here[2] - cc[2]), here[0] - cc[0]), dir: c.reverse ? 1 : -1, speed: c.speed,
      n: Math.min(40, Math.max(3, Math.round(2 * Math.PI * r / GAP))), lo, hi };
    ring.children.forEach((m, i) => {
      const a0 = i / SEGS * 2 * Math.PI, a1 = (i + 1) / SEGS * 2 * Math.PI;
      placeBar(m, va.set(cc[0] + r * Math.cos(a0), cc[1], cc[2] + r * Math.sin(a0)), vb.set(cc[0] + r * Math.cos(a1), cc[1], cc[2] + r * Math.sin(a1)));
    });
    centre.position.set(c.center[0], c.center[1], c.center[2]);
    centre.updateMatrixWorld(true);
    post.visible = Math.abs(c.center[1] - here[1]) > 0.05;
    if (post.visible) placeBar(post, va.set(...c.center), vb.set(...cc));
    while (flow.children.length < shown.n) flow.add(makeArrow(flow.children.length));
    flow.children.forEach((m, i) => { m.visible = i < shown.n; });
    ghost.scale.set(...[0, 1, 2].map((i) => Math.max(0.05, hi[i] - lo[i])));
    ghost.visible = r >= MIN_RADIUS;
    g.visible = true;
    if (editing && prompt) paintPrompt();
  }

  // ---- Edit circle: arrows on the centre (level: no up / down), the prompt bar ---------------------------------------------
  let editing = null;   // the spike's hash
  let prompt = null;
  const pin = new THREE.Object3D();
  pin.name = "circling spike centre";
  scene.add(pin);
  const cam0 = editor.scene.three && editor.scene.three.camera;
  const arrows = cam0 ? brightGizmo(new TransformControls(cam0, canvas), "spike circle arrows") : null;
  let dragFrom = null;
  if (arrows) {
    arrows.size = 0.7;
    arrows.setMode("translate");
    arrows.setSpace("world");
    arrows.showY = false;
    scene.add(arrows);
    arrows.addEventListener("mouseDown", () => { dragFrom = editing ? pin.position.toArray() : null; });
    arrows.addEventListener("objectChange", () => {   // (live: the ring follows; written when the drag ends)
      if (!editing || !shown) return;
      const here = placeOf(editing).p;
      const p = [pin.position.x, pin.position.y, pin.position.z];
      const live = { ...circleOf(editing), center: p };
      liveOverride = live;
      paintLive(here, live);
    });
    arrows.addEventListener("mouseUp", () => {
      if (!editing) return;
      const p = pin.position.toArray().map(r6), was = dragFrom;
      dragFrom = null;
      liveOverride = null;
      if (!was || was.every((x, i) => Math.abs(x - p[i]) < 1e-6)) { paint(); return; }
      if (across(placeOf(editing).p, p) < MIN_RADIUS) { toast("The centre must stand apart from the spike.", "warn"); pin.position.set(...was); paint(); return; }
      patch(editing, { center: p }, "Move circle centre");
    });
  }
  let liveOverride = null;
  function paintLive(here, live) {
    const cc = [live.center[0], here[1], live.center[2]], r = across(here, live.center);
    ring.children.forEach((m, i) => {
      const a0 = i / SEGS * 2 * Math.PI, a1 = (i + 1) / SEGS * 2 * Math.PI;
      placeBar(m, va.set(cc[0] + r * Math.cos(a0), cc[1], cc[2] + r * Math.sin(a0)), vb.set(cc[0] + r * Math.cos(a1), cc[1], cc[2] + r * Math.sin(a1)));
    });
    centre.position.set(...live.center); centre.updateMatrixWorld(true);
    if (shown) { shown.c = cc; shown.r = Math.max(r, 1e-3); shown.a0 = Math.atan2(-(here[2] - cc[2]), here[0] - cc[0]); }
    if (prompt) prompt.size.textContent = `${fmt(r)} m from the centre`;
  }
  function paintPrompt() {
    if (!editing || !prompt) return;
    const c = circleOf(editing);
    if (!c) return;
    prompt.size.textContent = `${fmt(across(placeOf(editing).p, c.center))} m from the centre`;
    for (const b of prompt.way.children) { const on = (b.dataset.rev === "true") === !!c.reverse; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
  }
  function start(h) {
    if (!isCircler(obj(h))) return false;
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    if (changes.rails && changes.rails.editing) changes.rails.cancel(true);
    if (changes.chestLinks && changes.chestLinks.linking) changes.chestLinks.stop(true);
    if (changes.grab && changes.grab.grabbed) changes.grab.release(true);
    finish(true);
    if (!circleOf(h) && !setCircle(h, { center: newCentre(h) }, "Set circle")) return false;
    editing = h;
    const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
    const box = el("div", "oe-linkprompt oe-pathprompt");
    box.setAttribute("role", "status");
    const say = el("span", "z-say oe-path-say", `Circle for ${nameOf(h)}`), size = el("span", "z-say oe-path-len");
    const way = el("div", "z-seg oe-circle-way");
    way.setAttribute("role", "group");
    way.setAttribute("aria-label", "Way");
    for (const [rev, text] of [[false, "Clockwise"], [true, "Anticlockwise"]]) {
      const b = el("button", null, text);
      b.type = "button"; b.dataset.rev = String(rev); b.onclick = () => patch(h, { reverse: rev }, "Circle way");
      way.append(b);
    }
    const hint = el("span", "z-say oe-path-hint", "Drag the centre: the circle follows");
    const done = el("button", "z-btn sm primary oe-linkprompt-done", "Done");
    done.type = "button"; done.title = "Done (Enter)"; done.dataset.act = "done"; done.onclick = () => finish();
    box.append(say, size, way, hint, done);
    box.oeOff = mountPrompt(changes, box);
    void box.offsetWidth;
    box.classList.add("on");
    prompt = { box, size, way };
    try { if (editor.select) editor.select([h]); } catch (e) { /* */ }
    const c = circleOf(h);
    pin.position.set(...c.center);
    pin.updateMatrixWorld(true);
    if (arrows) { const st = changes.grab && changes.grab.steps; arrows.setTranslationSnap(st && st.move ? st.move : null); arrows.attach(pin); }
    paint();
    return true;
  }
  function finish(quick = false) {
    if (!editing) return false;
    editing = null;
    liveOverride = null;
    if (arrows) arrows.detach();
    if (prompt) { const b = prompt.box; b.classList.remove("on"); const off = b.oeOff || (() => b.remove()); if (quick) off(); else setTimeout(off, 220); prompt = null; }
    paint();
    return true;
  }
  const offs = [];
  if (input) offs.push(
    input.on("cancel", () => (editing ? (finish(), true) : false), { priority: 46 }),
    input.on("pick", (d) => (editing && d.source !== "mouse" ? (finish(), true) : false), { priority: 46 }),
  );

  // ---- Properties → Circle, and the right-click menu -----------------------------------------------------------------------
  const spikeSpeedName = (v) => { const w = SPEEDS.find(([k]) => Math.abs(spikes.speed[k] - v) < 1e-6); return w ? w[1] : `${fmt(v)} m/s`; };
  const one = (objs) => objs.length === 1 && isCircler(objs[0]);
  const withCircle = (objs) => one(objs) && !!circleOf(objs[0].hash);
  if (properties) offs.push(properties.addSection({ id: "circle", label: "Circle", order: 40,
    when: (a) => isCircler(a),
    render: (host, a, ctx) => {
      host.append(mk("h3.oe-props-h", "Circle", helpMark(CIRCLE_CARD)), mk("p.oe-props-lead", "Where it goes round, and how fast."));
      const c = circleOf(a.hash);
      if (c) {
        const r = across(placeOf(a.hash).p, c.center);
        host.append(mk("div.z-field.oe-circle", { "data-setting": "circle" },
          mk("div.z-field-top", mk("span.z-field-name", c.game ? "Game's circle" : "Your circle"), mk("span.z-grow"), mk("span.z-field-val", c.reverse ? "Anticlockwise" : "Clockwise")),
          mk("div.z-field-say", `${fmt(r)} m from the centre · ${spikeSpeedName(c.speed)} · about ${Math.max(1, Math.round(2 * Math.PI * r / c.speed))} s round`)));
      }
      const rows = (ctx.rows || []).filter((r) => r.section === "circle");
      if (rows.length && ctx.renderRows) { const box = mk("div.oe-props-rows"); ctx.renderRows(box, rows); host.append(box); }
      if (!c) host.append(mk("div.z-field-say", "No centre: it stays still. Set circle to send it round."));
    },
    changed: (a) => !!(changes.orbitOf && changes.orbitOf(a.hash)), reset: (a) => { if (changes.orbitOf && changes.orbitOf(a.hash)) setCircle(a.hash, null, "No circle"); } }));
  if (addMenuItem) offs.push(
    addMenuItem({ id: "circle", quick: true, section: "circle", tag: null, label: (objs) => (circleOf(objs[0].hash) ? "Edit circle" : "Set circle"), when: one, run: ([h]) => start(h) }),
    addMenuItem({ id: "circle-way", section: "circle", when: withCircle,
      label: (objs) => `Way: ${circleOf(objs[0].hash).reverse ? "Anticlockwise" : "Clockwise"}`,
      choices: (objs) => [[false, "Clockwise"], [true, "Anticlockwise"]].map(([rev, name]) => ({ label: name, on: circleOf(objs[0].hash).reverse === rev, run: () => patch(objs[0].hash, { reverse: rev }, "Circle way") })) }),
    addMenuItem({ id: "circle-speed", section: "circle", when: withCircle,
      label: (objs) => `Speed: ${spikeSpeedName(circleOf(objs[0].hash).speed)}`,
      choices: (objs) => SPEEDS.map(([k, name]) => ({ label: `${name} (${fmt(spikes.speed[k])} m/s)`, on: spikeSpeedName(circleOf(objs[0].hash).speed) === name, run: () => patch(objs[0].hash, { speed: spikes.speed[k] }, "Circle speed") })) }),
    addMenuItem({ id: "circle-size", section: "circle", when: withCircle,
      label: (objs) => { const h = objs[0].hash; return `Size: ${fmt(across(placeOf(h).p, circleOf(h).center))} m`; },
      choices: (objs) => SIZES.map((m) => ({ label: `${m} m`, on: Math.abs(across(placeOf(objs[0].hash).p, circleOf(objs[0].hash).center) - m) < 0.05, run: () => sizeTo(objs[0].hash, m) })) }),
    addMenuItem({ id: "circle-remove", section: "circle", label: "Remove circle", when: (objs) => one(objs) && !!(changes.orbitOf && changes.orbitOf(objs[0].hash)),
      run: ([h]) => { if (editing === h) finish(true); setCircle(h, null, "No circle"); } }),
  );
  offs.push(
    editor.on("selection:changed", () => { if (editing && !(editor.selection ? editor.selection() : []).includes(editing)) finish(); else paint(); }),
    editor.on("layout:loaded", () => { finish(true); paint(); }),
    onVisual((id) => { if (id === "paths") paint(); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => {   // (written, undone, redone; the spike moved: its circle with it; the spike gone: Edit circle ends)
    if (editing && (!obj(editing) || !circleOf(editing))) finish(true);
    if (editing && !liveOverride) { const c = circleOf(editing); pin.position.set(...c.center); pin.updateMatrixWorld(true); }
    paint();
  }));

  return {
    isCircler, circleOf, setCircle, start, finish, sizeTo,
    get editing() { return editing; },
    get ring() { return g.visible ? ring : null; },
    get flow() { return g.visible ? flow : null; },
    get ghost() { return g.visible && ghost.visible ? ghost : null; },
    get centreMarker() { return g.visible ? centre : null; },
    get shown() { return shown ? { h: shown.h, center: shown.c.slice(), radius: shown.r, dir: shown.dir, speed: shown.speed } : null; },
    at: (s) => (shown ? at(shown, s, new THREE.Vector3()).toArray() : null),
    get prompt() { return prompt ? prompt.box : null; },
    get arrows() { return arrows; },
    dispose() {
      finish(true);
      for (const o of offs) o();
      if (arrows) { arrows.detach(); scene.remove(arrows); arrows.dispose(); }
      scene.remove(pin); scene.remove(g);
      ringMat.dispose(); postMat.dispose(); centreMat.dispose(); flowMat.dispose(); ghostMat.dispose(); ball.dispose(); cone.dispose(); ghost.geometry.dispose();
    },
  };
}

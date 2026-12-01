// Grabbing and moving (MAKER.md section 7 "Grabbing and moving", the design rules of 2026-11-12):
// - a double-click on a piece grabs it (a single click never does); the grabbed piece has a yellow outline;
// - press on it and drag: it follows the mouse exactly; with Follow ground on (the default, snap's toolbar) it sits on
//   the ground under it (the terrain and the game's own objects, never a placed piece), off it keeps its height;
//   the magnets or the grid act only when their toggle is on; the wheel raises and lowers it either way;
// - a piece that can be grabbed shows a thin outline under the mouse (outline.js; MAKER.md section 9);
// - the arrows (gizmo) are on it, where it was double-clicked (placePivot: the handle); R cycles Move → Turn → Size; each mode drags its arrows in its
//   snap step (by default: Move 0.25 m, Turn 1°, Size 0.1; per browser). The prompt bar while held (MAKER 27 C6): its
//   name, Move / Turn / Size, Snap: Small / Medium / Big / Off (the mode's step), the wheel hint, Done, Put back;
// - each drag (the piece itself or an arrow) is one undo step when the mouse is let go, the piece still held; Enter,
//   a click elsewhere (the selection changes) or a double-click lets go (what the wheel or Q / E did since: one more
//   step); Esc puts back what moved since the last drag. Undo while holding does the same as Esc (it never reaches an
//   earlier change); a drag never jumps (reach.js limit / dragOnPlane: a bug seen in testing, 2026-11-12).
// - X lines the Move arrows up with the camera, Shift+X puts them back on the world's axes (aimArrows, below);
//   installGrab(editor, changes, {canvas, camera, scene, renderer, locked, hoveredHash, boxAt, input, addMenuItem})
//     → {grab(hash, {at, spot}), release(commit = true), get grabbed, get handle, get mode, cycle(), setStep(mode, v), steps, aimArrows(on), get aimed, gizmo, dispose}
import * as THREE from "three";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { modePill } from "./pill.js";
import { h } from "./dom.js";
import { createOutlines, matrixOf, localBox } from "./outline.js";
import { onHoldExit, once } from "./holdexit.js";
import { brightGizmo } from "./glow.js";
import { reachOf, reachFor } from "./reach.js";
import { wordsOf, keysOf, holding } from "../keymap.js";
import { visual } from "../visuals.js";

// what a locked piece says when it is grabbed or moved, with the way to unlock it in the user's own binding, "Use the <Menu binding> Menu to Unlock it." (a design decision, 2026-11-18). Read when said, so a key changed in Keybinds is the one named.
export function lockedSay() {
  const k = wordsOf("mMenu");
  return "The game's own scenery is locked. " + (k ? `Use the ${k} Menu to Unlock it.` : "Unlock it from the object's menu.");
}


const MODES = ["move", "rotate", "scale"];
const GIZMO = { move: "translate", rotate: "rotate", scale: "scale" };
const NAMES = { move: "Move", rotate: "Turn", scale: "Size" };   // (the words a player sees; MAKER.md 13)
// The arrows' snap steps, in words (no metres or degrees on screen): Small / Medium / Big / Off, in that order.
// (Turn: Small is 1 degree and the default, so the ring lines a room up by hand (a larger set step
// made a room impossible to line up: a design decision, 2026-11-24). Big is a square turn, as Q / E)
export const STEP_CHOICES = { move: [0.1, 0.25, 1, 0], rotate: [1, 15, 90, 0], scale: [0.05, 0.1, 0.25, 0] };
const STEP_WORDS = ["Small", "Medium", "Big", "Off"];
export const STEP_DEFAULTS = Object.freeze({ move: 0.25, rotate: 1, scale: 0.1 });
// Alt+wheel: 1 degree a notch, 0.1 with the Fine hold (smooth turns: a design decision, 2026-11-24; 5 before). A wheel
// that sends parts of a notch (a touchpad, a free-spinning wheel) turns by that part: the action's `notch` (input.js wheelNotch).
export const WHEEL_DEG = 1, WHEEL_FINE = 0.1;
// FINE MOVE (a design decision, 2026-11-25): the Precise hold (Shift) as an arrow drag starts: the piece goes a tenth of the mouse's way, in 1 cm steps from where it stood (1 cm:
// the Properties' last place, metres to 2 decimals), along the arrows' own lines. The Move snap is off for that drag; it comes back as it ends.
export const FINE_MOVE = 0.1, FINE_STEP = 0.01;
const fineOf = (c) => Math.round((c * FINE_MOVE) / FINE_STEP) * FINE_STEP;
// the degrees one wheel action turns: the step times the part of a notch it is (an action with no notch, a key or a test: a whole step)
export const wheelDeg = (d) => (d && d.precise ? WHEEL_FINE : WHEEL_DEG) * (d && Number.isFinite(d.notch) ? d.notch : 1);
// (the wheel's turns and raises are shown at once and written once the wheel rests this long after its last notch: one change, one undo step.
// Writing every notch made each panel and label in the view redraw on every tick: turning lagged and the panels
// over the 3D view flickered each tick (seen in testing, 2026-11-17). Undo, a click elsewhere, letting go: written first)
export const WHEEL_REST_MS = 350;   // (Alt+wheel: degrees a notch; with Ctrl: the fine step)
const STEPS_KEY = "oot-editor:grabSteps";
const r6 = (v) => Math.round(v * 1e6) / 1e6;
// GUIDES (v1.0, "moving and lining up"): a dragged piece that comes within GUIDE_TOL of another placed piece's X or Z
// (pieces within GUIDE_REACH of it) takes that X or Z exactly, and a line shows which piece it lined up with. Alt
// (the "free" hold) drags without it; with Grid snap on, or when a magnet has joined the piece to another, the grid or
// the join decides instead. guideSnap(p, others) → {p, x, z}: the place to use, and the piece it took X / Z from (or null).
export const GUIDE_TOL = 0.12, GUIDE_REACH = 20;
export function guideSnap(p, others, tol = GUIDE_TOL, reach = GUIDE_REACH) {
  let bx = null, bz = null, ex = tol, ez = tol;
  for (const o of others) {
    const far = Math.hypot(o[0] - p[0], o[2] - p[2]);
    if (far > reach || far < 1e-6) continue;
    const dx = Math.abs(o[0] - p[0]), dz = Math.abs(o[2] - p[2]);
    if (dx <= ex) { ex = dx; bx = o; }
    if (dz <= ez) { ez = dz; bz = o; }
  }
  const out = p.slice();
  if (bx) out[0] = bx[0];
  if (bz) out[2] = bz[2];
  return { p: out, x: bx, z: bz };
}

function loadSteps() {
  let s = {};
  try { s = JSON.parse(localStorage.getItem(STEPS_KEY) || "{}") || {}; } catch (e) { /* ignore */ }
  const o = { ...STEP_DEFAULTS };
  for (const m of MODES) if (STEP_CHOICES[m].includes(s[m])) o[m] = s[m];
  return o;
}

export function installGrab(editor, changes, { canvas, camera, scene, renderer, locked = () => false, hoveredHash = () => null, boxAt = () => null, input = changes.input, addMenuItem = null } = {}) {
  const toast = (t, l = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(t, l, o) : undefined);
  const M = () => editor.maker || null;
  const steps = loadSteps();
  let mode = "move", g = null;   // g: {hash, a, start {p,r,s}, w {p,r,s}, pill, free}

  // ---- the arrows and the outline --------------------------------------------------------------------------------
  const pivot = new THREE.Object3D();
  pivot.name = "tool grab";
  scene.add(pivot);
  const gizmo = new TransformControls(camera, renderer.domElement);
  gizmo.size = 0.9;
  brightGizmo(gizmo, "tool arrows (grab)");
  scene.add(gizmo);
  const outlines = createOutlines(editor, changes, scene);
  // ARROWS LINED UP WITH YOU (a design decision, 2026-11-16, so moving one way needs one arrow, not two). X turns the Move arrows about the upright to where the camera faces:
  // red to your right, blue toward you, green up; Shift+X puts them back on the world's axes. Only the arrows turn, never the piece: in Move they sit on
  // `aim`, a stand-in at the piece's place turned like the camera, and what it is dragged by moves the piece. They stay so until the piece is let go.
  const aim = new THREE.Object3D();
  aim.name = "tool grab aim";
  scene.add(aim);
  let aimYaw = null;      // (null: the world's axes)
  function cameraYaw() {
    const d = camera.getWorldDirection(new THREE.Vector3());
    if (Math.hypot(d.x, d.z) < 1e-3) d.copy(new THREE.Vector3(0, 1, 0).applyQuaternion(camera.quaternion));      // (looking straight down: the top of the screen is ahead)
    return Math.atan2(-d.x, -d.z);
  }
  // ON THE WORLD'S AXES WHEN THEY APPEAR (a design decision, 2026-11-25: arrows turned to the camera's angle left pieces misaligned;
  // from 2026-11-17 they had turned to the camera each time they appeared): a grabbed piece's Move arrows are the world's
  // north, east and up, so a drag keeps it on the world's lines. Only X turns them to the camera, until Shift+X or the piece is let go.
  function aimArrows(on = true) {
    if (!g) return false;
    aimYaw = on ? cameraYaw() : null;
    if (mode !== "move") { mode = "move"; paintPill(); }
    placePivot(); setGizmo();
    return true;
  }

  // (a group, MAKER 16: the other selected pieces keep where they stand to the grabbed one: rel = its matrix in the
  // grabbed piece's space at the grab; each frame their place is the grabbed piece's matrix × rel)
  const wOf = (M) => {
    const p = new THREE.Vector3(), q = new THREE.Quaternion(), s = new THREE.Vector3();
    M.decompose(p, q, s);
    const e = new THREE.Euler().setFromQuaternion(q, "ZYX");
    return { p: [p.x, p.y, p.z].map(r6), r: [e.x, e.y, e.z].map(r6), s: [s.x, s.y, s.z].map(r6) };
  };
  // (a Full Room is held by its middle (oot/fullrooms.py; a design decision, 2026-11-23): while it is
  // held, g.w is the middle's frame, turned and sized as the room model; the model stands at that frame x T(-pv), pv = the middle in the
  // model's own space (changes.pivotOf: the placed room's editor.pivot). It moves, turns, follows the ground and is shown from its middle.)
  const T = new THREE.Matrix4();
  const _v = new THREE.Vector3(), _q = new THREE.Quaternion(), _e = new THREE.Euler(), _m = new THREE.Matrix4(), _p = new THREE.Vector3(), _s = new THREE.Vector3();
  const UP = new THREE.Vector3(0, 1, 0);
  const frameOf =(w, pv) => (pv ? wOf(matrixOf(w).multiply(T.makeTranslation(pv[0], pv[1], pv[2]))) : w);
  const ownOf = (d) => (d.pv ? wOf(matrixOf(d.w).multiply(T.makeTranslation(-d.pv[0], -d.pv[1], -d.pv[2]))) : d.w);
  function previewOne(hash, v, carried) {
    editor.scene.preview(hash, v);
    if (changes.companionMoves) for (const m of changes.companionMoves(hash, v)) { editor.scene.preview(m.hash, { p: m.p, r: m.r, ...(m.s ? { s: m.s } : {}) }); carried.add(m.hash); }
  }
  function show() {
    if (!g) return;
    const own = ownOf(g);
    previewOne(g.hash, { p: own.p.slice(), r: own.r.slice(), s: own.s.slice() }, g.carried);
    outlines.show("grab", g.hash, own);
    if (g.members.length) {
      const P = matrixOf(g.w);
      g.members.forEach((m, i) => {
        m.w = wOf(P.clone().multiply(m.rel));
        previewOne(m.hash, { p: m.w.p.slice(), r: m.w.r.slice(), s: m.w.s.slice() }, m.carried);
        outlines.show(`grab:${i + 1}`, m.hash, m.w);
      });
    }
  }
  const allHeld = () => (g ? [g.hash, ...g.carried, ...g.members.flatMap((m) => [m.hash, ...m.carried])] : []);
  const changed = (d) => JSON.stringify(d.w) !== JSON.stringify(d.start) || d.members.some((m) => JSON.stringify(m.w) !== JSON.stringify(m.start));
  const whatOf = (d) => (d.members.length ? `${d.members.length + 1} objects` : d.a.label || d.a.type);
  // every held piece written where it is now: one undo step
  function writeAll(d) {
    const hs = [d.hash, ...d.members.map((m) => m.hash)];
    changes.gesture(`Move ${whatOf(d)}`, () => {
      const own = ownOf(d);
      changes.move(d.hash, { p: own.p, r: own.r, s: own.s }, { skip: hs });
      for (const m of d.members) if (JSON.stringify(m.w) !== JSON.stringify(m.start)) changes.move(m.hash, { p: m.w.p, r: m.w.r, s: m.w.s }, { skip: hs });
    });
  }
  // THE HANDLE WHERE YOU PRESSED (a design decision, 2026-11-24, so the handle is never out of reach in a room's middle behind the camera): `pivot`, what the arrows and rings sit on, is the held frame g.w times T(g.at), g.at the spot double-clicked in
  // the frame's own space; it turns and sizes as the object. The frame itself (the origin, a Full Room's middle) is unchanged, so the ground, magnets, walls and
  // what is written work as before; the arrows' drag, the wheel and Q / E turn about the handle. No spot (a key, the Move it button, a box): the frame, as before.
  // (the handle's place now, kept in one array per hold: placePivot runs on every mouse move)
  const keepHandle = () => { const v = g.hp || (g.hp = [0, 0, 0]); v[0] = pivot.position.x; v[1] = pivot.position.y; v[2] = pivot.position.z; };
  function placePivot() {
    if (!g) return;
    pivot.position.set(g.w.p[0], g.w.p[1], g.w.p[2]);
    pivot.quaternion.setFromEuler(_e.set(g.w.r[0], g.w.r[1], g.w.r[2], "ZYX"));
    pivot.scale.set(g.w.s[0], g.w.s[1], g.w.s[2]);
    if (g.at) { pivot.updateMatrix(); pivot.position.copy(_v.set(g.at[0], g.at[1], g.at[2]).applyMatrix4(pivot.matrix)); }
    pivot.updateMatrixWorld(true);
    keepHandle();
    aim.position.copy(pivot.position);
    aim.quaternion.setFromAxisAngle(new THREE.Vector3(0, 1, 0), aimYaw || 0);
    aim.updateMatrixWorld(true);
  }
  function setGizmo() {
    gizmo.setMode(GIZMO[mode]);
    const onAim = mode === "move" && aimYaw !== null;
    gizmo.setSpace(onAim ? "local" : mode === "move" ? "world" : "local");
    if (g && gizmo.object !== (onAim ? aim : pivot)) gizmo.attach(onAim ? aim : pivot);
    gizmo.setTranslationSnap(steps.move || null);
    gizmo.setRotationSnap(steps.rotate ? THREE.MathUtils.degToRad(steps.rotate) : null);
    gizmo.setScaleSnap(steps.scale || null);
  }
  // the prompt bar: the name; Move / Turn / Size (R); Snap: the mode's step; the wheel; Done, Put back
  const pillText = () => (g ? whatOf(g) : "");
  function promptParts() {
    const modes = h("div.z-seg.oe-grab-modes", { role: "group", "aria-label": "Move, turn or size (R)" },
      MODES.map((m) => h("button", { type: "button", "data-mode": m, title: `${NAMES[m]} (R)`, onclick: () => { while (mode !== m) cycle(); } }, NAMES[m])));
    const snap = h("span.oe-grab-snap", h("span.z-label", "Snap"), h("div.z-seg", { role: "group", "aria-label": "Snap" },
      STEP_WORDS.map((w, i) => h("button", { type: "button", "data-step": String(i), onclick: () => setStep(mode, STEP_CHOICES[mode][i]) }, w))));
    const hint = h("span.oe-grab-hint", `Alt+wheel: spin · Shift+wheel: up / down · ${wordsOf("hPrecise") || "Shift"}+arrow: 1 cm`);
    return [modes, snap, hint];
  }
  function paintPill() {
    if (!g || !g.pill) return;
    g.pill.set(pillText());
    for (const b of g.pill.el.querySelectorAll("[data-mode]")) { const on = b.dataset.mode === mode; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    const i = STEP_CHOICES[mode].indexOf(steps[mode]);
    for (const b of g.pill.el.querySelectorAll("[data-step]")) { const on = Number(b.dataset.step) === i; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
  }

  gizmo.addEventListener("objectChange", () => {
    if (!g) return;
    if (gizmo.object === aim) pivot.position.copy(aim.position);      // (the arrows lined up with you: their stand-in moves the piece)
    if (mode === "move" && g.arrow && g.arrow.fine) fineStep(g.arrow.start);
    if (mode === "move" && g.arrow) {   // (an arrow's plane nearly edge-on: never a jump; reach.js. The handle's own places: where it was, where it went)
      const at = [pivot.position.x, pivot.position.y, pivot.position.z], ok = reachOf(editor).limit(g.hp || g.w.p, at, g.arrow.start);
      if (ok.some((v, i) => Math.abs(v - at[i]) > 1e-9)) { pivot.position.set(...ok); if (gizmo.object === aim) aim.position.copy(pivot.position); }
    }
    pivot.updateMatrixWorld(true);
    keepHandle();
    _m.copy(pivot.matrixWorld);
    if (g.at) _m.multiply(T.makeTranslation(-g.at[0], -g.at[1], -g.at[2]));   // (the frame: the handle less its spot)
    _m.decompose(_p, _q, _s);
    _e.setFromQuaternion(_q, "ZYX");
    g.w = { p: [_p.x, _p.y, _p.z].map(r6), r: [_e.x, _e.y, _e.z].map(r6), s: [_s.x, _s.y, _s.z].map(r6) };
    show();
  });
  // (an arrow drag: one undo step when it ends; the piece stays held)
  gizmo.addEventListener("dragging-changed", (e) => {
    if (!g) return;
    if (e.value) {
      g.arrow = { start: (g.hp || g.w.p).slice(), fine: mode === "move" && !!g.fineAsk };   // (the handle's place: reach.js limits the handle's drag)
      g.fineAsk = false;
      if (g.arrow.fine) gizmo.setTranslationSnap(null);   // (fine: its own 1 cm steps, from where it stood)
    } else {
      const fine = g.arrow && g.arrow.fine;
      g.arrow = null;
      if (fine) setGizmo();   // (the Move snap back)
      if (!g.putBack) flush();
    }
  });
  // (a fine drag: the way the mouse took the handle from s, a tenth of it, each arrow's part in whole cm; on the arrows' lines: the world's, or X's turned ones)
  function fineStep(s) {
    const turned = gizmo.object === aim && aimYaw;
    _v.set(pivot.position.x - s[0], pivot.position.y - s[1], pivot.position.z - s[2]);
    if (turned) _v.applyAxisAngle(UP, -aimYaw);
    _v.set(fineOf(_v.x), fineOf(_v.y), fineOf(_v.z));
    if (turned) _v.applyAxisAngle(UP, aimYaw);
    pivot.position.set(s[0] + _v.x, s[1] + _v.y, s[2] + _v.z);
    if (gizmo.object === aim) aim.position.copy(pivot.position);
  }

  // ---- grab and let go -------------------------------------------------------------------------------------------
  // at: the world spot pressed on it (pick: a double-click), where the arrows appear; spot: one in its own space (`handle`, kept over a let go and grab
  // again, tools.js bring); neither: at its frame
  function grab(hash, { at = null, spot: keep = null } = {}) {
    if (editor.maker && editor.maker.active && changes.ownerOf) hash = changes.ownerOf(hash) || hash;   // (a part of a merged piece: the piece)
    const a = editor.objects.get(hash);
    if (!a) return false;
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    if (locked(a)) { toast(lockedSay(), "info", { ms: 4500 }); return false; }
    if ((changes.chestLinks && changes.chestLinks.linking) || (changes.rails && changes.rails.editing)) return false;   // (one thing at a time)
    if (g) release(true);
    // (one thing in hand: a piece being placed from Pieces stops when one is grabbed; snap/index.js lets go of a held one the other way round)
    { const pl = changes.snap && changes.snap.placer; if (pl && pl.active) pl.cancel(); }
    const c = changes.current ? changes.current(hash) : null;
    const now = (h, o) => { const cc = changes.current ? changes.current(h) : null; return { p: ((cc && cc.p) || o.p).slice(), r: ((cc && cc.r) || o.r || [0, 0, 0]).slice(), s: ((cc && cc.s) || o.s || [1, 1, 1]).slice() }; };
    const pv = changes.pivotOf ? changes.pivotOf(hash) : null;   // (a Full Room: held by its middle)
    const w = frameOf({ p: ((c && c.p) || a.p).slice(), r: ((c && c.r) || a.r || [0, 0, 0]).slice(), s: ((c && c.s) || a.s || [1, 1, 1]).slice() }, pv);
    // (grabbed inside a multi-selection, Ctrl+click: the others come along, as one group)
    const owner = (h) => (editor.maker && editor.maker.active && changes.ownerOf ? changes.ownerOf(h) || h : h);
    const sel = [...new Set((editor.selection ? editor.selection() : []).map(owner))];
    const inv = matrixOf(w).invert();
    const members = sel.length > 1 && sel.includes(hash) ? sel.filter((h) => h !== hash).map((h) => editor.objects.get(h)).filter((o) => o && !locked(o)).map((o) => {
      const mw = now(o.hash, o);
      return { hash: o.hash, a: o, start: JSON.parse(JSON.stringify(mw)), w: mw, rel: inv.clone().multiply(matrixOf(mw)), carried: new Set(changes.companionsOf ? changes.companionsOf(o.hash) : []) };
    }) : [];
    // (the spot pressed in the frame's own space: the handle; a spot not finite, or a frame with no size, none)
    let spot = Array.isArray(keep) && keep.length === 3 && keep.every(Number.isFinite) ? keep.slice() : null;
    if (!spot && Array.isArray(at) && at.length === 3 && at.every(Number.isFinite) && Math.abs(inv.determinant()) > 1e-12) {
      _v.set(at[0], at[1], at[2]).applyMatrix4(inv);
      if ([_v.x, _v.y, _v.z].every(Number.isFinite)) spot = [_v.x, _v.y, _v.z];
    }
    g = { hash, a, pv, at: spot, start: JSON.parse(JSON.stringify(w)), w, carried: new Set(changes.companionsOf ? changes.companionsOf(hash) : []), free: null, lift: 0, members };   // (lift: the wheel's, above the ground)
    if (!members.length && (!(editor.selection ? editor.selection() : []).includes(hash) || editor.selection().length !== 1)) editor.select([hash]);
    aimYaw = null;      // (the world's axes, every time: X turns them to the camera)
    placePivot(); setGizmo();
    g.pill = modePill(changes, pillText(), [{ label: "Done", primary: true, title: "Done (Enter)", onclick: () => release(true) }, { label: "Put back", quiet: true, title: "Put back (Esc)", onclick: () => release(false) }],
      { nodes: promptParts(), cls: "oe-grab-prompt" });
    paintPill();
    show(); paintHover();
    return true;
  }
  function release(commit = true) {
    const d = g;
    if (!d) return false;
    clearTimeout(wheelTimer); wheelTimer = 0;   // (what the wheel did is written below, with the rest, or put back)
    if (d.free) endFree(false);
    g = null;
    quick = null;
    gizmo.enabled = true;
    gizmo.visible = true;
    gizmo.detach();
    outlines.hideAll("grab");
    if (d.pill) d.pill();
    if (d.needPill) { d.needPill(); d.needPill = null; }
    editor.scene.preview(d.hash, null);
    for (const hh of d.carried) editor.scene.preview(hh, null);
    for (const m of d.members) { editor.scene.preview(m.hash, null); for (const hh of m.carried) editor.scene.preview(hh, null); }
    if (commit && changed(d)) {
      try { writeAll(d); }
      catch (e) { toast(`Not moved: ${e.message}`, "error"); }
    }
    paintHover();
    return true;
  }
  function cycle() {
    mode = MODES[(MODES.indexOf(mode) + 1) % 3];
    if (mode === "move" && g) placePivot();   // (the Move arrows again: as they were, the world's axes unless X turned them)
    setGizmo(); paintPill();
    return mode;
  }
  function setStep(m, v) {
    if (!STEP_CHOICES[m] || !STEP_CHOICES[m].includes(v)) return false;
    steps[m] = v;
    try { localStorage.setItem(STEPS_KEY, JSON.stringify(steps)); } catch (e) { /* ignore */ }
    setGizmo(); paintPill();
    return true;
  }

  // ---- free drag: press on the grabbed piece and drag; it follows the mouse on its own height ---------------------
  // (within 30 m of the camera along the ray, never below the height map: reach.js, MAKER 17)
  function onPlane(x, y, h) { return reachOf(editor).onPlane(x, y, h); }
  // the piece under a point: an undrawn piece's box, else the viewer's ray hit at that point, else the viewer's hover (which
  // is a frame behind the mouse, so only the last resort)
  // (a Camera piece in front of a tree could not be turned, a reported bug of 2026-11-15. The ray hit only real shapes, so the tree behind won and its scenery
  // lock refused the grab. Whatever is drawn nearest wins: a real shape, or a piece drawn as a pin, a glyph or a Camera cone, scene.js pickAt)
  const under = (x, y) => {
    const b = boxAt(x, y);
    if (b) return b.hash;
    let gh = null, ph = null;
    try { gh = editor.scene.groundAt ? editor.scene.groundAt(x, y) : null; } catch (e) { gh = null; }
    try { ph = editor.scene.pickAt ? editor.scene.pickAt(x, y, { shapes: false }) : null; } catch (e) { ph = null; }   // (real shapes: groundAt's exact hit)
    if (gh && !(gh.hash && editor.objects.get(gh.hash))) gh = { distance: gh.distance, hash: null };   // (the ground: nothing to grab, but it hides what is behind it)
    const near = (o) => (o && typeof o.distance === "number" ? o.distance : Infinity);
    const hit = ph && ph.hash && editor.objects.get(ph.hash) && (!gh || near(ph) <= near(gh)) ? ph.hash : gh && gh.hash;
    return hit || hoveredHash();   // (else the hover, a frame behind the mouse: the last resort)
  };
  // the arrow you can see under the point, by name ("X", "XY", "E" ...), or null (three's pick zones are much fatter than the
  // arrows and cover a small piece whole, so on the piece only the drawn arrows count; a few rays 3 px apart make a thin
  // shaft easy to press; the nearest drawn arrow wins)
  const HANDLES = new Set(["X", "Y", "Z", "XY", "YZ", "XZ", "E"]);
  function drawnArrow(x, y) {
    const shown = gizmo._gizmo && gizmo._gizmo.gizmo && gizmo._gizmo.gizmo[gizmo.mode];
    if (!shown) return null;
    const parts = [];
    shown.traverse((o) => { if ((o.isMesh || o.isLine) && o.visible && HANDLES.has(o.name)) parts.push(o); });
    const r = canvas.getBoundingClientRect(), rc = new THREE.Raycaster();
    let best = null;
    for (const [dx, dy] of [[0, 0], [3, 0], [-3, 0], [0, 3], [0, -3]]) {
      rc.setFromCamera(new THREE.Vector2((x + dx - r.left) / r.width * 2 - 1, -((y + dy - r.top) / r.height) * 2 + 1), camera);
      const hit = rc.intersectObjects(parts, false)[0];
      if (hit && (!best || hit.distance < best.distance)) best = hit;
    }
    return best ? best.object.name : null;
  }
  const onHeld = (x, y) => {
    if (!g) return false;
    const at = under(x, y), own = at && changes.ownerOf ? changes.ownerOf(at) || at : at;
    return at === g.hash || own === g.hash || g.members.some((m) => m.hash === at || m.hash === own);   // (any piece of the group)
  };
  // HOLD M AND DRAG (a design decision, 2026-11-20): while the Move key (keymap hMove, M by default) is down, no ring or arrow lights or takes a press, and a press
  // anywhere in the view drags the held piece; with nothing held, a press on any piece picks it up and drags it (as a selected piece's drag does)
  let moveKey = false;
  const isMoveKey = (e) => keysOf("hMove").includes(e.code);
  const typingIn = (e) => { const t = e.target; return !!(t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))); };
  const kd = (e) => { if (moveKey || e.ctrlKey || e.metaKey || e.altKey || !isMoveKey(e) || typingIn(e)) return; moveKey = true; if (!gizmo.dragging) gizmo.axis = null; };
  const ku = (e) => { if (moveKey && isMoveKey(e)) moveKey = false; };
  const kblur = () => { moveKey = false; };
  addEventListener("keydown", kd, true);
  addEventListener("keyup", ku, true);
  addEventListener("blur", kblur);
  // ONE rule for the white highlight and for what a press takes (a design decision, 2026-11-16): three lit an arrow by its fat zones while this file's press went by the drawn
  // arrows, so the two disagreed. Now three's own hover asks here: the middle is the piece's; a drawn arrow is that arrow; elsewhere on
  // the held piece, the piece; off it, three's zone (nothing to mix it up with there). Its press asks the same way, so what is lit is
  // what moves, and nothing lit means the arrows take nothing
  // EASIER RINGS AND ARROWS (a design decision, 2026-11-20: the thin lines took a pixel-perfect press): three's own pick
  // zones (a band about a tenth of the gizmo's size round each ring and arrow) count on the piece too, not only the thin drawn line; the zones that
  // cover the middle whole (the free turn's ball, the move's centre) never do: the middle is the piece's, and M held is the piece's anywhere
  const WHOLE = new Set(["XYZE", "XYZ"]);
  function arrowAt(x, y, fat) {
    if (moveKey || !fat || !gizmo.visible || !g) return null;
    if (nearMiddle(x, y)) return null;
    const drawn = drawnArrow(x, y);
    if (drawn) return drawn;
    return !WHOLE.has(fat) || !onHeld(x, y) ? fat : null;
  }
  const hover0 = gizmo.pointerHover.bind(gizmo);
  gizmo.pointerHover = (pointer) => {
    hover0(pointer);
    if (gizmo.dragging || gizmo.object === undefined) return;
    const r = canvas.getBoundingClientRect();
    try { gizmo.axis = arrowAt(r.left + (pointer.x + 1) / 2 * r.width, r.top + (1 - pointer.y) / 2 * r.height, gizmo.axis); } catch (e) { gizmo.axis = null; }
  };
  // the end of a free drag, whatever ended it: the piece stays where it is (still grabbed), the join marks go; the drag
  // is one undo step (keep), unless the grab is being put back
  // the guide lines: one from each piece the dragged one lined up with, to it (a scene child named "tool …": glow.js
  // keeps it bright in the lit view)
  const guideLines = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0xff5fd2, depthTest: false, depthWrite: false, transparent: true }));
  guideLines.name = "tool guides";
  guideLines.renderOrder = 998;
  guideLines.frustumCulled = false;
  guideLines.visible = false;
  scene.add(guideLines);
  function showGuides(gs, p) {
    const pts = [];
    if (gs) for (const o of [gs.x, gs.z]) if (o) pts.push(o[0], p[1] + 0.05, o[2], p[0], p[1] + 0.05, p[2]);
    guideLines.visible = pts.length > 0 && visual("lineup");   // (Visual Helpers: Line-up guides off: it still lines up, unseen)
    if (pts.length) { guideLines.geometry.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3)); guideLines.geometry.computeBoundingSphere(); }
  }
  function endFree(keep = true) {
    const f = g && g.free;
    showGuides(null);
    if (g) { g.free = null; needLine(null); }
    gizmo.enabled = true;
    if (f) { try { canvas.releasePointerCapture(f.id); } catch (x) { /* (not captured) */ } }
    if (f && changes.snap && changes.snap.dragEnded) changes.snap.dragEnded();
    if (f && keep) flush();
  }
  // ---- Follow ground: the ground is the terrain and the game's own objects (a bridge, a floor); a placed piece never is
  const followGround = () => !(changes.snap && changes.snap.followGround) || changes.snap.followGround.on;
  const placedHere = (a) => !!a && (a.added || (editor.objects.original && !editor.objects.original(a.hash)));
  const notGround = () => (editor.objects.all ? editor.objects.all() : []).filter(placedHere).map((a) => a.hash);
  function groundHit(x, y, ign) { try { const h = editor.scene.groundAt && editor.scene.groundAt(x, y, ign); return h && h.point ? h.point : null; } catch (e) { return null; } }
  function toScreen(p) { const r = canvas.getBoundingClientRect(), v = new THREE.Vector3(...p).project(camera); return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height]; }
  // the ground's height under (x, z): the camera's ray through the point at the last ground height. Only ground near
  // the drag counts (within reach.near of that height, never under the area's floor): a hole in the ground, a gap
  // in a bridge or the terrain far below give null, and the piece keeps its height (the "under the map" bug)
  function groundUnder(x, y0, z, ign) {
    const R = reachOf(editor), [sx, sy] = toScreen([x, y0, z]);
    const q = groundHit(sx, sy, ign), hm = R.heightAt(x, z), lo = R.areaFloor(), nr = R.near([x, y0, z]);
    const ok = (v) => v !== null && v !== undefined && v >= lo && Math.abs(v - y0) <= nr;
    const y = q && Math.hypot(q[0] - x, q[2] - z) < 2 && ok(q[1]) ? q[1] : null;
    if (hm !== null && hm !== undefined && (y === null || y < hm)) return y !== null || ok(hm) ? hm : null;   // (never below the height map)
    return y;
  }
  // ---- A PIECE ON A WALL (a reported bug, 2026-11-13: a Hookshot Target dragged by its face was pulled toward the camera and could not go back).
  // A free drag slides the piece on the LEVEL plane at its height; seen level, a mouse moving down crosses that plane ever nearer
  // the camera and a mouse moving up never crosses it. So with Follow ground on, a piece that HANGS on a wall (a wall close behind
  // it under the press, no ground just under it) follows the WALL under the mouse instead: the same side of it stays against the
  // wall, the spot pressed stays under the mouse, its turn is kept. Off the wall (the mouse on a floor or the sky) it waits.
  const WALL_UP = 0.5, WALL_NEAR = 1.0, HANG = 0.3;   // (a wall: its face no more than 30 degrees from upright; the piece within 1 m of it; no ground within 0.3 m under it)
  function wallAt(x, y, ign) {
    let q = null;
    try { q = editor.scene.groundAt ? editor.scene.groundAt(x, y, ign) : null; } catch (e) { q = null; }
    if (!(q && q.point && q.normal) || Math.abs(q.normal[1]) >= WALL_UP) return null;
    const n = new THREE.Vector3(...q.normal).normalize(), eye = reachOf(editor).eye();
    if (eye && n.dot(eye.clone().sub(new THREE.Vector3(...q.point))) < 0) n.negate();   // (toward the camera)
    return { point: new THREE.Vector3(...q.point), n };
  }
  function wallHold(x, y, ign) {
    const q = wallAt(x, y, ign);
    if (!q) return null;
    const v = new THREE.Vector3(...g.w.p).sub(q.point), out = v.dot(q.n);
    if (Math.abs(out) > WALL_NEAR) return null;
    if (standsOnGround(ign)) return null;   // (the usual drag)
    return { out, along: v.addScaledVector(q.n, -out) };
  }
  // ground right under the piece: a face that looks UP (never the wall behind it, which `groundUnder`'s ray also meets), or the height map
  function standsOnGround(ign) {
    const b = [g.w.p[0], g.w.p[1] - g.lift, g.w.p[2]], [sx, sy] = toScreen(b);
    let q = null;
    try { q = editor.scene.groundAt ? editor.scene.groundAt(sx, sy, ign, { floor: true }) : null; } catch (e) { q = null; }
    if (q && q.point && Math.hypot(q.point[0] - b[0], q.point[2] - b[2]) < 1 && Math.abs(q.point[1] - b[1]) <= HANG) return true;
    const hm = reachOf(editor).heightAt(b[0], b[2]);
    return hm !== null && hm !== undefined && Math.abs(b[1] - hm) <= HANG;
  }
  // a press on the grabbed piece drags it freely; on an arrow it drags by the arrow (capture: before three's arrows)
  const MIDDLE = 28;   // px around the arrows' centre: always the free drag (an arrow pointing at you crosses it)
  function nearMiddle(x, y) {
    const r = canvas.getBoundingClientRect(), v = pivot.getWorldPosition(new THREE.Vector3()).project(camera);
    return Math.hypot(r.left + (v.x + 1) / 2 * r.width - x, r.top + (1 - v.y) / 2 * r.height - y) <= MIDDLE;
  }
  // v1.0 (a design decision, 2026-11-14): a SELECTED piece is moved by pressing on it and dragging,
  // with no double-click first: the press is kept (so the camera does not look), and once it has moved 5 px the piece is
  // picked up, dragged like a held one (the ground, magnets, the grid, walls), and put down where the button comes up:
  // one undo step. A press that does not move is a click, as before. A piece that is not selected is never moved this
  // way: a drag across the world still looks around.
  let quick = null;   // {x, y, id, hash}: a press on a selected piece, not yet a drag
  const QUICK_PX = 5;
  function armQuick(e) {
    if (g || changes.readOnly || e.target !== canvas || e.ctrlKey || e.metaKey || e.shiftKey || (editor.state.mode || "view") !== "view") return;
    if ((changes.chestLinks && changes.chestLinks.linking) || (changes.rails && changes.rails.editing) || (changes.snap && changes.snap.placer && changes.snap.placer.active)) return;
    const sel = editor.selection ? editor.selection() : [];
    if (!sel.length && !moveKey) return;
    const at = under(e.clientX, e.clientY), own = at && changes.ownerOf ? changes.ownerOf(at) || at : at;
    const hash = sel.includes(own) ? own : sel.includes(at) ? at : moveKey ? own : null;      // (M held: any piece, selected or not)
    const a = hash && editor.objects.get(hash);
    if (!a || locked(a)) return;
    quick = { x: e.clientX, y: e.clientY, id: e.pointerId, hash };
    e.preventDefault();   // (the camera must not look: this press is the piece's)
  }
  const pd = (e) => {
    if (e.button !== 0) return;
    if (!g) { armQuick(e); return; }
    if (g.free) return;   // (one hold at a time)
    // (the arrows' answer for this point, by the rule above: three's own press, next, asks the same and gets the same arrow, or none)
    let arrow = false;
    if (gizmo.enabled && gizmo.object) { try { gizmo.pointerHover(gizmo._getPointer(e)); } catch (x) { gizmo.axis = null; } arrow = gizmo.axis !== null; }
    g.fineAsk = arrow && holding("hPrecise", e);   // (Shift as an arrow drag starts: fine, FINE_MOVE)
    if (arrow) { e.preventDefault(); return; }   // (the arrows: the camera must not look)
    if (!moveKey && !onHeld(e.clientX, e.clientY)) return;   // (off the piece and off the arrows: the camera's; M held: anywhere is the piece's)
    // the point pressed (on the piece when the ray says so, else on the level plane through it) keeps under the mouse
    let P = null;
    try { const q = editor.scene.groundAt && editor.scene.groundAt(e.clientX, e.clientY); if (q && q.hash === g.hash && q.point) P = q.point; } catch (x) { /* (the plane) */ }
    P = P || onPlane(e.clientX, e.clientY, g.w.p[1]);
    if (!P) return;
    const ground = followGround();
    g.free = { dy: P[1] - g.w.p[1], off: [g.w.p[0] - P[0], g.w.p[2] - P[2]], id: e.pointerId, ground, last: P.slice(), start: g.w.p.slice(),
      ign: ground ? [...allHeld(), ...notGround()] : null, gy: g.w.p[1] - g.lift,
      r0: g.w.r.slice(), reach: g.members.length ? 0 : reachFor(localBox(editor, changes, g.a), g.w.s) };   // (a big piece is held from further back: reach.js SIZE_REACH)
    // (the other placed pieces a guide can line it up with: where they are now)
    { const held = new Set(allHeld());
      g.free.others = notGround().filter((h) => !held.has(h)).map((h) => { const o = editor.objects.get(h), c = changes.current ? changes.current(h) : null; return ((c && c.p) || (o && o.p) || null); }).filter(Boolean); }   // (r0: how it was held; a magnet turns it from there, never from its own last turn)
    g.free.wall = ground ? wallHold(e.clientX, e.clientY, g.free.ign) : null;   // (a piece on a wall: it follows the wall)
    gizmo.enabled = false; gizmo.axis = null;   // (this press is not the arrows')
    e.preventDefault();
    try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* (a synthetic event) */ }
  };
  // the plain line while a dragged enemy can't go where the mouse is (MAKER 23, needs.js; null: take it away)
  function needLine(why) {
    if (!g) return;
    if (!why) { if (g.needPill) { g.needPill(); g.needPill = null; } return; }
    if (g.needPill) g.needPill.set(why); else g.needPill = modePill(changes, why);
  }
  // an enemy that needs a wall, a ceiling, water or sand goes only where it can: {ok, p, r} there, else null and the
  // line says why (it stays where it last could go); undefined: no such need (the usual drag)
  function needSpot(x, y) {
    let kp = null;
    try { kp = g && !g.members.length && changes.needs && changes.kitPieceOf ? changes.kitPieceOf(g.a.type) || null : null; } catch (e) { kp = null; }
    if (!kp || !changes.needs.needsOf(kp).length) return undefined;
    const ign = allHeld(), nd = changes.needs.spot(kp, { x, y, g: reachOf(editor).ground(x, y, ign), ignore: ign, yaw: g.w.r[1] || 0 });
    needLine(nd && !nd.ok ? nd.why : null);
    return nd && nd.ok ? nd : null;
  }
  // (once: the snap moving the piece never starts another freeTo inside this one)
  const freeTo = once(function freeTo(x, y) {
    if (!g || !g.free) return;
    const f = g.free;
    // (the camera zoomed while the piece is held, camera.js "zm:wheel-zoom": the piece stays where it is and the mouse holds it from its new spot on
    // the screen; moves while the zoom eases in, about 100 ms, only take it up again)
    if (f.zoomed) {
      const at = reachOf(editor).dragOnPlane(x, y, g.w.p[1] + f.dy, null, null, false, f.reach);
      if (at) { f.off = [g.w.p[0] - at[0], g.w.p[2] - at[2]]; f.last = at; }
      if (performance.now() - f.zoomed > 200) f.zoomed = 0;
      return;
    }
    const nd = needSpot(x, y);
    if (nd !== undefined) {
      if (nd) { g.w.p = reachOf(editor).limit(g.w.p, nd.p, f.start).map(r6); g.w.r = nd.r.map(r6); placePivot(); show(); }
      return;
    }
    if (f.wall) {   // (a piece on a wall follows the wall under the mouse; off the wall it waits)
      const q = wallAt(x, y, f.ign);
      if (q) {
        const a = f.wall.along.clone().addScaledVector(q.n, -f.wall.along.dot(q.n)), p = q.point.clone().add(a).addScaledVector(q.n, f.wall.out);
        g.w.p = reachOf(editor).limit(g.w.p, [p.x, p.y, p.z], f.start).map(r6);
        placePivot(); show();
      }
      return;
    }
    const hit = reachOf(editor).dragOnPlane(x, y, g.w.p[1] + f.dy, f.last, null, false, f.reach);   // (edge-on: sideways; never a jump)
    if (!hit) return;
    f.last = hit;
    let p = [hit[0] + f.off[0], g.w.p[1], hit[2] + f.off[1]];
    if (f.ground) {   // (on the ground under it, plus what the wheel added)
      const gy = groundUnder(p[0], f.gy, p[2], f.ign);
      if (gy !== null) { f.gy = gy; p[1] = gy + g.lift; }
    }
    const S = M() && M().settings;
    let joined = false;
    if (changes.snap && changes.snap.ground && S && (S.magnets || S.gridSnap)) {   // (only with a toggle on)
      const r = changes.snap.ground({ items: [{ a: { ...g.a, p: g.w.p, r: f.r0, s: g.w.s } }], ignore: allHeld(), turn: 0 }, p, { alt: input && input.held("free"), x, y, ground: p });
      if (r && r.p) { joined = Math.abs(r.p[0] - p[0]) > 1e-6 || Math.abs(r.p[2] - p[2]) > 1e-6; p = [r.p[0], S.magnets && r.p[1] !== p[1] ? r.p[1] : p[1], r.p[2]]; }
      g.w.r = (r && r.r ? r.r : f.r0).map(r6);   // (pulled away from a join: back as it was held)
    }
    // (guides: in line with another placed piece's X or Z; not with the grid on, a magnet's join, or Ctrl held: No Snap)
    if (!joined && !(S && S.gridSnap) && !(input && input.held("free")) && f.others && f.others.length) {
      const gs = guideSnap(p, f.others);
      p = gs.p;
      showGuides(gs, p);
    } else showGuides(null);
    g.w.p = reachOf(editor).limit(g.w.p, p, f.start).map(r6);   // (whatever the ground or a magnet says: never a jump)
    placePivot(); show();
  }, "grab: free drag");
  const pm = (e) => {
    if (quick && e.pointerId === quick.id && !g) {
      if (e.buttons === 0) { quick = null; return; }   // (the button came up elsewhere)
      if (Math.hypot(e.clientX - quick.x, e.clientY - quick.y) < QUICK_PX) return;
      const q = quick;
      quick = null;
      if (!grab(q.hash)) return;
      g.quick = true;
      gizmo.visible = false;   // (no arrows for a drag: they are for a piece held with a double-click)
      pd({ button: 0, clientX: q.x, clientY: q.y, pointerId: q.id, target: canvas, preventDefault() {} });
      if (!g || !g.free) { release(true); return; }   // (nothing to hold it by: put down)
    }
    if (!(g && g.free && e.pointerId === g.free.id)) return;
    try { freeTo(e.clientX, e.clientY); } catch (x) { console.error("editor: free drag", x); endFree(); }   // (an error ends the hold)
  };
  const pu = (e) => {
    if (quick && e.pointerId === quick.id) quick = null;   // (a click on a selected piece: the selection stays as it is)
    if (!(g && g.free && e.pointerId === g.free.id)) return;
    try { freeTo(e.clientX, e.clientY); } catch (x) { console.error("editor: free drag", x); }
    endFree();
    if (g && g.quick) release(true);   // (a drag that began on a selected piece: put down where it is)
  };
  // every other way out of a hold (blur, the page hidden, a lost pointer, a release outside, a right press) ends it
  const offExit = onHoldExit(() => !!(g && g.free), () => { endFree(); if (g && g.quick) release(true); });
  // (three's arrows: a drag of theirs ends the same ways)
  const offArrowExit = onHoldExit(() => !!gizmo.dragging, () => { try { gizmo.pointerUp({ button: 0 }); } catch (x) { gizmo.dragging = false; } });
  canvas.addEventListener("pointerdown", pd, true);
  addEventListener("pointermove", pm);
  const onZoom = () => { if (g && g.free) g.free.zoomed = performance.now(); };
  addEventListener("zm:wheel-zoom", onZoom);
  addEventListener("pointerup", pu);
  // a double-click on a piece grabs it (input.js's "pick"); on the grabbed piece or empty view it lets go
  const dbl = (e) => { if (!input) pick({ x: e.clientX, y: e.clientY, source: "mouse" }); };
  canvas.addEventListener("dblclick", dbl);
  function pick(d) {
    if ((editor.state.mode || "view") !== "view") return false;
    if (d.source === "mouse" && d.grab === false) return false;   // (not the user's Pick up gesture, input.js / ../keymap.js mGrab)
    const hit = d.x === undefined ? null : under(d.x, d.y);
    if (g && (d.x === undefined || !hit || hit === g.hash || g.members.some((m) => m.hash === hit))) return release(true);
    if (!hit) return false;
    return grab(hit, { at: d.x === undefined ? null : spotOn(hit, d.x, d.y) });
  }
  // the spot under (x, y) on the object hit (or another part of the same merged object, a Full Room's wall), else null: what the ray meets
  // first there is something else, or the object is drawn as a pin or a box with no faces (its frame then, as before)
  function spotOn(hit, x, y) {
    let q = null;
    try { q = editor.scene.groundAt ? editor.scene.groundAt(x, y) : null; } catch (e) { q = null; }
    if (!q || !q.point || !q.hash) return null;
    const own = (h) => (changes.ownerOf ? changes.ownerOf(h) || h : h);
    return q.hash === hit || own(q.hash) === own(hit) ? q.point.slice() : null;
  }
  // the arrow keys on a held piece: one step over the ground along a world axis (tools.js works out which)
  function nudge(dx, dz) {
    if (!g || g.free) return false;
    g.w.p = [r6(g.w.p[0] + dx), g.w.p[1], r6(g.w.p[2] + dz)];
    placePivot(); show();
    return true;
  }
  function vertical(sign, precise) {
    if (!g) return false;
    const st = (((M() && M().settings && M().settings.vStep) || 0.25) / (precise ? 4 : 1)) * sign;
    g.w.p = [g.w.p[0], r6(g.w.p[1] + st), g.w.p[2]];
    g.lift = r6(g.lift + st);
    placePivot(); show();
    return true;
  }
  // wheel: the wheel's action (its part of a notch), or false for Q / E
  function turn(sign, precise, wheel = false) {
    if (!g) return false;
    const ms = (editor.maker && editor.maker.settings) || {}, mine = ms.turnStep || 0;      // (the Grid snap menu's Turn step, when one is picked)
    // (the wheel: 1 degree a notch, wheelDeg, so a turn can be fine adjusted (design decisions, 2026-11-17 and
    // 2026-11-24). Q / E: the Turn step, else a square turn, as a selected object's (tools.js turnSelected); never the ring's snap, which is 1 degree by default)
    const deg = wheel ? wheelDeg({ precise, notch: wheel.notch }) : precise ? (mine && mine <= 5 ? 1 : 5) : mine || ms.turn || 90;
    const ang = sign * deg * Math.PI / 180;
    _q.setFromAxisAngle(UP, ang).multiply(pivot.quaternion);
    _e.setFromQuaternion(_q, "ZYX");
    g.w.r = [_e.x, _e.y, _e.z].map(r6);
    // (about the handle, where the arrows are: the spot pressed stays where it is, the rest turns round it)
    if (g.at) { _v.set(g.w.p[0], g.w.p[1], g.w.p[2]).sub(pivot.position).applyAxisAngle(UP, ang).add(pivot.position); g.w.p = [_v.x, _v.y, _v.z].map(r6); }
    placePivot(); show();
    return true;
  }
  // ---- the hover outline: a piece that can be grabbed, under the mouse (not the grabbed one) -----------------------
  let hoverHash = null;
  const grabbable = (h) => { const a = h && editor.objects.get(h); return !!a && !changes.readOnly && !locked(a) && (editor.state.mode || "view") === "view"; };
  function paintHover() {   // (none while picking a switch: link mode draws its own)
    const linking = (changes.chestLinks && changes.chestLinks.linking) || (changes.rails && changes.rails.editing);
    if (!linking && hoverHash && hoverHash !== (g && g.hash) && grabbable(hoverHash)) outlines.show("hover", hoverHash); else outlines.hide("hover");
  }

  const offs = [];
  if (input) offs.push(
    input.on("pick", pick, { priority: 20 }),
    input.on("cycleMode", () => (g ? (cycle(), true) : false), { priority: 20 }),
    input.on("aimArrows", () => aimArrows(true), { priority: 20 }),
    input.on("worldArrows", () => aimArrows(false), { priority: 20 }),
    input.on("cancel", () => (g ? release(false) : false), { priority: 20 }),
    input.on("raise", (d) => byWheel(d, "raise", () => vertical(1, d.precise)), { priority: 20 }),
    input.on("lower", (d) => byWheel(d, "raise", () => vertical(-1, d.precise)), { priority: 20 }),
    // (the wheel spins it about the upright and the handle, never a flip: 1 degree a notch, Ctrl 0.1)
    input.on("spinLeft", (d) => byWheel(d, "spin", () => turn(1, d.precise, d)), { priority: 20 }),
    input.on("spinRight", (d) => byWheel(d, "spin", () => turn(-1, d.precise, d)), { priority: 20 }),
    input.on("turnLeft", (d) => turn(1, d.precise), { priority: 20 }),
    input.on("turnRight", (d) => turn(-1, d.precise), { priority: 20 }),
    // (a right click on the grabbed piece or its arrows: its menu, with Snap ▸)
    input.on("menu", (d) => {
      if (!g || d.x === undefined || !(gizmo.axis || under(d.x, d.y) === g.hash) || !changes.openPieceMenu) return false;
      changes.openPieceMenu({ x: d.x, y: d.y }, [g.hash]);
      return true;
    }, { priority: 20 }),
  );
  // (another change to the grabbed piece while it is held, e.g. the menu's Rotate or Delete: what was moved so far is
  // written first, then the grab goes on from the new state; deleted: the grab ends)
  let writing = false;
  function settle() {
    if (!g || writing) return;
    // (a piece of the group deleted meanwhile: it leaves the group)
    const gone = (h) => !editor.objects.get(h) || (changes.isDeleted && changes.isDeleted(h));
    if (g.members.some((m) => gone(m.hash))) { g.members.filter((m) => gone(m.hash)).forEach((m) => editor.scene.preview(m.hash, null)); g.members = g.members.filter((m) => !gone(m.hash)); outlines.hideAll("grab"); show(); paintPill(); }
    const c = changes.current ? changes.current(g.hash) : null;
    if (!editor.objects.get(g.hash) || (changes.isDeleted && changes.isDeleted(g.hash))) { const d = g; g = null; gizmo.detach(); outlines.hideAll("grab"); if (d.pill) d.pill(); editor.scene.preview(d.hash, null); for (const m of d.members) editor.scene.preview(m.hash, null); paintHover(); return; }
    const now = c ? frameOf({ p: c.p.slice(), r: (c.r || [0, 0, 0]).slice(), s: (c.s || [1, 1, 1]).slice() }, g.pv) : null;
    if (!now || JSON.stringify(now) === JSON.stringify(g.start)) return;
    g.start = JSON.parse(JSON.stringify(now));
    g.w = now;
    placePivot(); show();
  }
  if (changes.on) offs.push(changes.on("changes:updated", () => { settle(); paintHover(); }));
  // (Undo while holding: what moved since the last drag goes back, and that is the undo; nothing moved: let go, then the
  // ordinary undo. Redo while holding: what moved is written first.)
  if (changes.holdUndo) offs.push(changes.holdUndo((kind) => {
    if (!g) return false;
    if (kind === "undo") {
      if (g.free) endFree(false);
      if (gizmo.dragging) { g.putBack = true; try { gizmo.pointerUp({ button: 0 }); } catch (x) { gizmo.dragging = false; } g.putBack = false; g.arrow = null; }
      if (changed(g)) { g.w = JSON.parse(JSON.stringify(g.start)); for (const m of g.members) m.w = JSON.parse(JSON.stringify(m.start)); placePivot(); show(); return true; }
      return false;
    }
    flush();
    return false;
  }));
  // (the menu opens on it: what was moved so far is written first, so the menu acts on where it is)
  if (input) offs.push(input.on("menu", (d) => { if (g && d.x !== undefined && (gizmo.axis || under(d.x, d.y) === g.hash)) flush(); return false; }, { priority: 30 }));
  // the wheel on the held piece: shown at once, written once the wheel rests (WHEEL_REST_MS), one undo step; a key's turn or raise is written
  // when the piece is let go, as before
  let wheelTimer = 0;
  function byWheel(d, kind, fn) {
    if (!g) return false;
    if (d.source !== "wheel" || g.free || gizmo.dragging) return fn();
    const ok = fn();
    if (ok) { clearTimeout(wheelTimer); wheelTimer = setTimeout(() => { wheelTimer = 0; flush(); }, WHEEL_REST_MS); }
    return ok;
  }
  function wheelRest() { if (!wheelTimer) return false; clearTimeout(wheelTimer); wheelTimer = 0; flush(); return true; }
  // (Undo before it rests: holdUndo below puts the unwritten turn back, and that is the undo)
  function flush() {
    if (!g || g.free || !changed(g)) return;
    writing = true;
    try { writeAll(g); g.start = JSON.parse(JSON.stringify(g.w)); for (const m of g.members) m.start = JSON.parse(JSON.stringify(m.w)); }
    catch (e) { toast(`Not moved: ${e.message}`, "error"); }
    finally { writing = false; }
  }
  offs.push(
    // (the selection changed: a click elsewhere lets go; so does a piece of the group Ctrl+clicked away)
    editor.on("selection:changed", () => {
      if (!g) return;
      const sel = editor.selection ? editor.selection() : [];
      if (!sel.includes(g.hash) || g.members.some((m) => !sel.includes(m.hash))) release(true);
    }),
    editor.on("layout:loaded", () => { hoverHash = null; outlines.hide("hover"); if (g) { endFree(); gizmo.detach(); outlines.hideAll("grab"); if (g.pill) g.pill(); g = null; } }),
    editor.on("hover:changed", (h) => { hoverHash = h ? h.hash : null; paintHover(); }),
    editor.on("mode:changed", () => paintHover()),
  );

  return {
    grab, release, cycle, setStep, pick, nudge, aimArrows, gizmo, outlines, wheelRest,
    get aimed() { return aimYaw; },
    get quick() { return !!(g && g.quick); }, get moveHeld() { return moveKey; },
    get grabbed() { return g ? g.hash : null; },
    get handle() { return g && g.at ? g.at.slice() : null; },   // (the arrows' spot in the held object's own space, null: at its frame)
    get value() { return g ? JSON.parse(JSON.stringify(ownOf(g))) : null; },   // (the held piece's own place; a Full Room's model, not its middle)
    get mode() { return mode; },
    get steps() { return { ...steps }; },
    get dragging() { return !!(g && g.free); },
    // (for tests: x, y are points on the canvas, from its top left)
    _free: {
      start: (x, y) => { const r = canvas.getBoundingClientRect(); pd({ button: 0, clientX: r.left + x, clientY: r.top + y, pointerId: 1, preventDefault() {} }); },
      to: (x, y) => { const r = canvas.getBoundingClientRect(); freeTo(r.left + x, r.top + y); },
      end: () => endFree(),
    },
    dispose() {
      if (g) release(false);
      for (const o of offs) o();
      canvas.removeEventListener("pointerdown", pd, true); removeEventListener("pointermove", pm); removeEventListener("pointerup", pu); canvas.removeEventListener("dblclick", dbl);
      removeEventListener("keydown", kd, true); removeEventListener("keyup", ku, true); removeEventListener("blur", kblur);
      removeEventListener("zm:wheel-zoom", onZoom);
      offExit(); offArrowExit();
      gizmo.detach(); scene.remove(gizmo); scene.remove(pivot); scene.remove(aim); gizmo.dispose(); outlines.dispose();
      scene.remove(guideLines); guideLines.geometry.dispose(); guideLines.material.dispose();
    },
  };
}

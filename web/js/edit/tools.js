// Tools in the view (C3): Select Q, Move W, Rotate E, Scale R with three.js TransformControls; snap to ground (drag
// the object itself over terrain and shapes); grid and angle snap; Ctrl+D and Alt-drag duplicate; Delete (confirms
// once when other objects link to what is deleted); box select (drag in Select) that respects the scenery lock.
// While dragging, only editor.scene.preview is called; one change (one undo step) is recorded on release. Esc cancels.
//
// Rotations: the viewer draws an object with compose(p, quaternion(Euler(r0, r1, r2, "ZYX")), s) (editor.scene
// .matrixOf). A drag computes each object's new matrix as (pivot now · pivot at start⁻¹) · matrix at start, and
// decomposes it back with the same order, so nothing jumps on release.
import * as keymap from "../keymap.js";      // (No Snap: the user's hold, Ctrl by default)
import * as THREE from "three";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { h, dialog, typing } from "./dom.js";
import { isScenery, noCollisionText } from "./scenery.js";
import { modePill } from "./pill.js";
import { perFrame } from "./snap/frame.js";
import { installRotate } from "./rotate.js";
import { installPieceMenu } from "./piecemenu.js";
import { installProperties } from "./props.js";
import { installGrab, lockedSay, wheelDeg, WHEEL_REST_MS } from "./grab.js";
import { installChestLinks } from "./chestlinks.js";
import { installTriggerCard } from "./triggers.js";
import { installRails } from "./rails.js";
import { installSpikes } from "./spikes.js";
import { installWireHandle } from "./wirehandle.js";
import { installWireCard } from "./wirecard.js";
import { installNearRing } from "./nearring.js";
import { installFalls } from "./falls.js";
import { installLifts } from "./lifts.js";
import { installSeveral } from "./several.js";
import { onHoldExit, once } from "./holdexit.js";
import { brightGizmo } from "./glow.js";
import { reachOf } from "./reach.js";
import { installMakePiece } from "./makepiece.js";
import { installLocks } from "./locks.js";
import { installLogicBoxes } from "./logicbox.js";
import { installLoadZones } from "./loadzone.js";
import { installLightZones } from "./lightzone.js";
import { installWater } from "./water.js";
import { installFireRow } from "./firerow.js";
import { installSpoutLift } from "./spoutlift.js";
import { installTimeBlock } from "./timeblock.js";
import { installWarps } from "./warp.js";
import { installPieceInfo } from "./pieceinfo.js";
import { installEnemyCard } from "./enemycard.js";
import { installChestMemory } from "./chestmemory.js";
import { installObjLight } from "./objlight.js";
import { installGameTies } from "./gameties.js";
import { installShop } from "./shop.js";
import { installWords } from "./words.js";
import { installCutStudio } from "./cutstudio.js";
import { installStory } from "./story.js";
import { installLogicPage } from "./logicpage.js";
import { installGround } from "./ground.js";
import { installCutView } from "./cutview.js";
import { installBrain } from "./brain.js";
import { has as hasFeature } from "../features.js";
import { installModels } from "./models.js";
import { installStudio } from "./studio.js";
import { repeatAt } from "./repeatstep.js";
import { installSpotNotes } from "./spotnotes.js";
import { installPeople } from "./people.js";
import { installAnimView } from "./animview.js";
import { installEncounter } from "./encounter.js";
import { createBurst } from "./wheelburst.js";
import { floorAnchored, clampScale, keepBottom, areaOf } from "./area.js";
import { bringHere } from "./bring.js";
export { isScenery, noCollisionText };

const PREFS = "oot-editor:tools";
const TOOLS = [
  ["select", "Select", "Q", "M3 2l9.5 5-4 1.4L7 12.5z"],
  ["move", "Move", "W", "M8 1.5v13M1.5 8h13M8 1.5L6 3.5M8 1.5l2 2M8 14.5l-2-2M8 14.5l2-2M1.5 8l2-2M1.5 8l2 2M14.5 8l-2-2M14.5 8l-2 2"],
  ["rotate", "Rotate", "E", "M13 8a5 5 0 11-1.6-3.7M13 2v3h-3"],
  ["scale", "Scale", "R", "M2.5 9.5h4v4h-4z M6.5 9.5L13 3M9 3h4v4"],
];
const GRID = [0, 0.25, 0.5, 1, 2], ANGLE = [0, 5, 15, 45];

function icon(d) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("width", "16"); svg.setAttribute("height", "16"); svg.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", d); p.setAttribute("fill", "none"); p.setAttribute("stroke", "currentColor"); p.setAttribute("stroke-width", "1.4");
  svg.append(p);
  return svg;
}


// world matrix <-> {p, r, s}
const _q = new THREE.Quaternion(), _e = new THREE.Euler();
export function toPRS(m) {
  const p = new THREE.Vector3(), s = new THREE.Vector3();
  m.decompose(p, _q, s);
  _e.setFromQuaternion(_q, "ZYX");
  return { p: [p.x, p.y, p.z], r: [_e.x, _e.y, _e.z], s: [s.x, s.y, s.z] };
}
export function fromPRS(a) {
  return new THREE.Matrix4().compose(new THREE.Vector3(...a.p), new THREE.Quaternion().setFromEuler(new THREE.Euler(a.r[0], a.r[1], a.r[2], "ZYX")),
    new THREE.Vector3(...(a.s || [1, 1, 1])));
}

export function installTools(editor, changes) {
  const { scene, camera, renderer, canvas } = editor.scene.three;
  const prefs = (() => { try { return { tool: "select", snap: true, grid: 0, angle: 0, space: "world", scenery: "locked", ...JSON.parse(localStorage.getItem(PREFS) || "{}") }; } catch (e) { return { tool: "select", snap: true, grid: 0, angle: 0, space: "world", scenery: "locked" }; } })();
  const save = () => { try { localStorage.setItem(PREFS, JSON.stringify(prefs)); } catch (e) { /* ignore */ } };
  const toast = (t, l = "info", o) => editor.ui.toast(t, l, o);
  const sceneryLocked = () => {
    const st = editor.state.locked;   // (the viewer's role locks, when it exposes them)
    return Array.isArray(st) ? st.includes("Scenery") : prefs.scenery === "locked";
  };
  // (a piece placed in this editor is never locked: the lock keeps the game's own scenery still. A Spirit Temple wall
  // placed in Maker mode is Land_*, so it counted as locked scenery and could be selected but not moved.)
  const placedHere = (a) => !!a && (a.added || !editor.objects.original(a.hash));
  // (Maker, MAKER 20: a piece of the game's scenery chosen from the right-click menu, "<name> ▸", is editable from then
  // on in this area; the lock keeps the rest still, so the ground stays the ground under the mouse)
  const unlocked = new Set();
  // (a Wall Crack of the game's could not be moved or removed, only refused with an error, 2026-11-14. A piece the
  // Toolbox offers that is not ground or walls (Land_ / Tree_) is something the maker works with, whatever the game's files call it:
  // the Wall Crack counts as scenery only because the game bakes its collision. It is never locked.)
  // (Kokiri Forest's ladder should move and delete like any piece, 2026-11-14. A Land_ piece that
  // one of the Toolbox's working tabs offers (a ladder, climbing vines: its kit `tab`, not Props, not shelved) as a solid piece (the
  // kit's solid "recipe" or "clone") is one too: the build rebuilds a moved one as its solid copy, oot/build.py `move`. Rocks,
  // ground and walls stay locked: they are what a click on the world should not pick up.)
  // (a ladder by the game's own collision is one too, kit or not: the Sacred Forest Meadow's stone ladder, 2026-11-15. oot/climb.py)
  const worked = (a) => {
    try {
      if (a && editor.scene.isLadder && editor.scene.isLadder(a.type)) return true;
      if (a && editor.scene.isBreakable && editor.scene.isBreakable(a.type)) return true;      // (a bomb cover: the game gives it a life. oot/breakable.py)
      const kp = a && changes.kitPieceOf ? changes.kitPieceOf(a.type) : null;
      if (!kp) return false;
      if (!/^(Land_|Tree_)/.test(a.type || "")) return true;
      return !!kp.tab && kp.tab !== "props" && !kp.makerHidden && (kp.solid === "recipe" || kp.solid === "clone");
    } catch (e) { return false; }
  };
  // (a design decision, 2026-11-16: a locked piece has an Unlock button, with a small warning icon. A piece the user unlocked is in the
  // level's own list (changes.isUnlocked, saved with the level, one undo step): no lock of the editor's holds it, scenery or "can't be removed")
  const freed = (a) => { try { return !!a && !!changes.isUnlocked && changes.isUnlocked(a.hash); } catch (e) { return false; } };
  // (a piece the user locked by hand, Lock in its right-click menu (changes.isHeld; 2026-11-24, for the Safe Boxes that took every click):
  // locked whatever it is, placed here or the game's)
  const held = (a) => { try { return !!a && !!changes.isHeld && changes.isHeld(a.hash); } catch (e) { return false; } };
  const locked = (a) => held(a) || (isScenery(a) && !worked(a) && sceneryLocked() && !placedHere(a) && !unlocked.has(a.hash) && !freed(a));
  const inMaker = () => !!(editor.maker && editor.maker.active);
  // a plain left-drag on the selected piece moves it over the ground (magnets, grid): in the Editor with the Move tool
  // and "drag on the ground" on. (Maker grabs with a double-click instead: grab.js)
  const groundGrab = () => !inMaker() && prefs.tool === "move" && prefs.snap;

  // ---- the gizmo ---------------------------------------------------------------------------------------------------
  const pivot = new THREE.Object3D();
  pivot.name = "tool pivot";
  scene.add(pivot);
  const gizmo = new TransformControls(camera, renderer.domElement);
  gizmo.size = 0.85;
  brightGizmo(gizmo, "tool arrows (tools)");
  scene.add(gizmo);
  let drag = null;       // {kind: "gizmo" | "ground", items: [{hash, start: Matrix4, a}], P0, dup, cancelled, good}
  let altDown = false, ctrlDown = false, rightDown = false, hovered = null;   // (Alt: an Alt-drag copies; Ctrl: no snap, input.js HOLDS)

  function targets() {
    return editor.selection().map((hh) => editor.objects.get(hh)).filter(Boolean);
  }
  function editable() { return targets().filter((a) => !locked(a)); }

  function attach() {
    if (drag) return;
    const items = editable();
    if (inMaker() || prefs.tool === "select" || !items.length || changes.readOnly) { gizmo.detach(); return; }   // (Maker: no gizmo, pieces are carried)
    if (items.length === 1) {
      editor.scene.matrixOf(items[0]).decompose(pivot.position, pivot.quaternion, pivot.scale);
      const pv = changes.pivotOf ? changes.pivotOf(items[0].hash) : null;   // (a Full Room: about the room's own middle; oot/fullrooms.py)
      if (pv) pivot.position.set(...pv).applyMatrix4(editor.scene.matrixOf(items[0]));
    } else {
      const c = new THREE.Vector3();
      for (const a of items) c.add(new THREE.Vector3(...a.p));
      pivot.position.copy(c.divideScalar(items.length));
      pivot.quaternion.identity();
      pivot.scale.set(1, 1, 1);
    }
    pivot.updateMatrixWorld(true);
    gizmo.setMode({ move: "translate", rotate: "rotate", scale: "scale" }[prefs.tool]);
    gizmo.setSpace(items.length > 1 ? "world" : prefs.space);
    gizmo.setTranslationSnap(changes.snap ? null : prefs.grid || null);   // (with the Maker grid, dragged() snaps to the world grid)
    gizmo.setRotationSnap(prefs.angle ? THREE.MathUtils.degToRad(prefs.angle) : null);
    gizmo.setScaleSnap(prefs.grid ? 0.05 : null);
    gizmo.showX = gizmo.showY = gizmo.showZ = true;
    if (gizmo.object !== pivot) gizmo.attach(pivot);
  }

  function startDrag(kind) {
    const items = editable().map((a) => ({ hash: a.hash, a, start: editor.scene.matrixOf(a).clone() }));
    if (!items.length) return null;
    pivot.updateMatrixWorld(true);
    drag = { kind, items, P0: pivot.matrixWorld.clone(), P0inv: pivot.matrixWorld.clone().invert(), dup: altDown, cancelled: false, good: kind === "gizmo", last: null };
    if (drag.dup) drag.pill = modePill(changes, "Release to place · Esc cancels");
    return drag;
  }
  // the new {p, r, s} of each dragged object, from the pivot now
  function dragged() {
    pivot.updateMatrixWorld(true);
    const D = pivot.matrixWorld.clone().multiply(drag.P0inv);
    const group = drag.items.length > 1;
    return drag.items.map((it) => {
      if (prefs.tool === "scale" && group) {   // (a group scales uniformly about the pivot, each about its own axes)
        const k = (pivot.scale.x + pivot.scale.y + pivot.scale.z) / 3;
        const c = new THREE.Vector3().setFromMatrixPosition(drag.P0);
        const p = new THREE.Vector3(...it.a.p).sub(c).multiplyScalar(k).add(c);
        return { hash: it.hash, a: it.a, v: { p: [p.x, p.y, p.z], r: it.a.r.slice(), s: it.a.s.map((x) => x * k) } };
      }
      if (prefs.tool === "move" || drag.kind === "ground") {   // (a move adds the pivot's offset: no float noise from the matrices)
        const dp = new THREE.Vector3().setFromMatrixPosition(pivot.matrixWorld).sub(new THREE.Vector3().setFromMatrixPosition(drag.P0));
        const sn = drag.kind === "gizmo" && changes.snap && changes.snap.settings.value.gridSnap && !ctrlDown ? changes.snap.settings.value : null;
        if (sn) {   // (the Maker grid: the first object lands on the world grid, the rest keep their offsets)
          const a0 = drag.items[0].a, q = (v, st) => Math.round(v / st) * st;
          const to = [a0.p[0] + dp.x, a0.p[1] + dp.y, a0.p[2] + dp.z];
          dp.set(q(to[0], sn.step) - a0.p[0], Math.abs(dp.y) > 1e-9 ? q(to[1], sn.vstep) - a0.p[1] : 0, q(to[2], sn.step) - a0.p[2]);
        }
        const r = drag.kind === "ground" && drag.rot && !group ? drag.rot.slice() : it.a.r.slice();   // (a magnet or R turned it)
        return { hash: it.hash, a: it.a, v: { p: [it.a.p[0] + dp.x, it.a.p[1] + dp.y, it.a.p[2] + dp.z].map((x) => Math.round(x * 1e6) / 1e6), r, s: it.a.s.slice() } };
      }
      const v = toPRS(D.clone().multiply(it.start));
      // (a Trigger Box stretched: within the kit's limits, its bottom stays on the floor, area.js)
      if (prefs.tool === "scale" && drag.kind === "gizmo") {
        let kp = null;
        try { kp = changes.kitPieceOf ? changes.kitPieceOf(it.a.type) : null; } catch (e) { kp = null; }
        if (floorAnchored(kp)) { v.s = clampScale(kp, v.s); v.p = keepBottom(kp, it.a.p, it.a.s, v.s); v.keepFloor = true; }
        else if (areaOf(kp) && areaOf(kp).limits) v.s = clampScale(kp, v.s);   // (an Enemy Floor: its top is its origin, so it stays where it is; only the limits)
      }
      return { hash: it.hash, a: it.a, v };
    });
  }
  // the components a tool changes (a group's rotate and scale also move each member about the pivot)
  const parts = (v, tool, n) => tool === "rotate" ? (n > 1 ? { p: v.p, r: v.r } : { r: v.r })
    : tool === "scale" ? (n > 1 || v.keepFloor ? { p: v.p, s: v.s } : { s: v.s }) : { p: v.p };

  // what a drag writes: a ground drag that turned also writes the rotation
  const dragParts = (d, v, n) => (d.kind === "ground" && d.rot && n === 1 ? { p: v.p, r: v.r } : parts(v, d.kind === "ground" ? "move" : prefs.tool, n));
  function previewDrag() {
    if (!drag || drag.cancelled) return;
    const all = dragged();
    const moving = new Set(all.map((d) => d.hash));
    for (const d of all) {
      const v = dragParts(drag, d.v, drag.items.length);
      editor.scene.preview(d.hash, v);
      if (changes.companionMoves && (v.p || v.r || v.s)) for (const m of changes.companionMoves(d.hash, v)) {   // (a door's air wall, a merged piece's parts go with it)
        if (moving.has(m.hash)) continue;
        editor.scene.preview(m.hash, { p: m.p, r: m.r, ...(m.s ? { s: m.s } : {}) });
        (drag.carried || (drag.carried = new Set())).add(m.hash);
      }
    }
    if (changes.snap && all[0]) changes.snap.work(all[0].v.p);
  }
  // Q / E (or R) while dragging a piece over the ground: turn it (radians)
  function turnGround(dyaw) {
    if (!drag || drag.kind !== "ground" || drag.items.length !== 1) return false;
    drag.turn = (drag.turn || 0) + dyaw;
    if (drag.lastE) groundMove(drag.lastE);
    return true;
  }
  // the wheel while dragging: up or down by dy metres (on top of the ground or magnet place under the mouse)
  function raiseGround(dy) {
    if (!drag || drag.kind !== "ground") return false;
    drag.dy = Math.round(((drag.dy || 0) + dy) * 1e6) / 1e6;
    if (drag.lastE) groundMove(drag.lastE); else { pivot.position.y += dy; previewDrag(); }
    return true;
  }
  function endDrag(commit) {
    const d = drag;
    if (!d) return;
    const result = commit && !d.cancelled && d.good ? dragged() : null;
    drag = null;
    if (d.loop) { d.loop(); d.loop = null; }
    if (d.pill) d.pill();
    if (d.groundPill) d.groundPill();
    if (d.kind === "ground") cursor(null);
    if (changes.snap) changes.snap.dragEnded();
    const tool = d.kind === "ground" ? "move" : prefs.tool;
    let made = [];
    if (result) {
      const n = result.length, what = n === 1 ? (result[0].a.label || result[0].a.type) : `${n} objects`;
      try {
        if (d.dup) {
          changes.gesture(`Duplicate ${what}`, () => {
            for (const r of result) made.push(changes.add(copySpec(r.a, { ...r.a, ...dragParts(d, r.v, result.length), p: r.v.p })));
          });
        } else {
          const verb = { move: "Move", rotate: "Rotate", scale: "Scale" }[tool];
          const skip = result.map((r) => r.hash);   // (a companion dragged with its piece is moved once, by its own drag)
          changes.gesture(`${verb} ${what}`, () => { for (const r of result) changes.move(r.hash, dragParts(d, r.v, result.length), { skip }); });
        }
      } catch (e) { toast(`Not changed: ${e.message}`, "error"); }
      const scen = result.filter((r) => isScenery(r.a));
      if (scen.length && !changes.readOnly) toast(noCollisionText(scen[0].a) + (scen.length > 1 ? ` (${scen.length} objects)` : ""), "warn", { ms: 9000 });
    }
    for (const it of d.items) editor.scene.preview(it.hash, null);
    if (d.carried) for (const hh of d.carried) editor.scene.preview(hh, null);
    made = made.filter(Boolean);
    if (made.length) editor.select(made);
    attach();
  }

  gizmo.addEventListener("dragging-changed", (e) => {
    if (e.value) { if (!startDrag("gizmo")) gizmo.detach(); }
    else if (drag && drag.kind === "gizmo") { const c = drag.cancelled; endDrag(true); if (c) attach(); }
  });
  gizmo.addEventListener("objectChange", () => { if (drag && drag.kind === "gizmo") { if (prefs.tool === "move") bound(); previewDrag(); } });
  // a dragged pivot never jumps: an edge-on arrow plane, a ground hit far off (reach.js limit; a reported bug of
  // 2026-11-12)
  function bound() {
    const start = new THREE.Vector3().setFromMatrixPosition(drag.P0).toArray();
    const at = pivot.position.toArray(), ok = reachOf(editor).limit(drag.lastP || start, at, start);
    if (ok.some((v, i) => Math.abs(v - at[i]) > 1e-9)) { pivot.position.set(...ok); pivot.updateMatrixWorld(true); }
    drag.lastP = ok;
  }

  // ---- drag on the ground (Move with snap on: grab the object itself) -------------------------------------------
  function snapGrid(p) { return prefs.grid ? [Math.round(p[0] / prefs.grid) * prefs.grid, p[1], Math.round(p[2] / prefs.grid) * prefs.grid] : p; }
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button === 2) rightDown = true;
    if (e.button !== 0 || drag || gizmo.axis || (editor.state.mode || "view") !== "view") return;   // (another tool owns the clicks)
    const sel = editor.selection();
    const hv = grabbable(e.clientX, e.clientY);
    if (groundGrab() && hv && !changes.readOnly) {
      const prim = editor.objects.get(hv);
      if (!prim || locked(prim)) return;
      pivot.position.set(...prim.p); pivot.quaternion.identity(); pivot.scale.set(1, 1, 1);
      if (!startDrag("ground")) return;
      drag.good = false;
      drag.dy = 0;
      drag.ignore = drag.items.flatMap((it) => [it.hash, ...(changes.companionsOf ? changes.companionsOf(it.hash) : [])]);   // (its parts too)
      // where it was grabbed: the piece keeps that offset from the ground point under the mouse, so a wall grabbed
      // near its top does not jump to the terrain behind it
      const g0 = reachOf(editor).ground(e.clientX, e.clientY, drag.ignore);
      drag.grab = g0 ? [prim.p[0] - g0.point[0], prim.p[2] - g0.point[2]] : [0, 0];
      const sky = !g0 || g0.clamped || Math.hypot(drag.grab[0], drag.grab[1]) > 50;
      if (sky) drag.grab = [0, 0];   // (grabbed against the sky: no offset)
      drag.lastG = sky ? prim.p.slice() : g0.point.slice();   // (the ground the drag is on)
      cursor("grabbing");
      try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* (no such pointer: a synthetic event) */ }
      e.preventDefault();
    } else if (prefs.tool === "select" && !e.altKey && !inMaker()) {   // (Maker: a drag on empty view looks; no select box)
      box = { x0: e.clientX, y0: e.clientY, add: e.shiftKey || e.ctrlKey, el: null };
    }
  });
  // (once: the snap moving the piece never starts another groundMove inside this one)
  const groundMove = once(function groundMove(e) {
    drag.lastE = { clientX: e.clientX, clientY: e.clientY };
    // the ground under the mouse only near the drag (reach.nearGround: never a far hit, under the area or the sky);
    // else the drag's own level plane at the last ground height (the piece follows the mouse, never jumps)
    const R = reachOf(editor), at = drag.lastG ? R.dragOnPlane(e.clientX, e.clientY, drag.lastG[1], drag.lastG) : null;
    let g0 = R.nearGround(e.clientX, e.clientY, drag.ignore, at);
    if (g0) drag.lastG = g0.point.slice();
    else if (at) { g0 = { point: at, normal: [0, 1, 0], hash: null, plane: true }; drag.lastG = at.slice(); }
    const g = g0 && drag.grab ? { ...g0, point: [g0.point[0] + drag.grab[0], g0.point[1], g0.point[2] + drag.grab[1]] } : g0;
    if (g) {
      drag.good = true;
      if (changes.snap) {   // (magnets, else the Maker grid; Ctrl places freely)
        // (the mouse, the piece it is on and the grab offset: magnets stand it where the mouse points on a top)
        const r = changes.snap.ground(drag, g.point, { alt: ctrlDown, x: e.clientX, y: e.clientY, on: g0.hash || null, normal: g0.normal || null, ground: g0.point, grab: drag.grab });
        pivot.position.set(...r.p);
        drag.rot = r.r || null;
      } else pivot.position.set(...snapGrid(g.point));
      if (drag.dy) pivot.position.y = Math.round((pivot.position.y + drag.dy) * 1e6) / 1e6;   // (the wheel raised or lowered it)
      bound();
      previewDrag();
    }
    return g;
  }, "tools: ground drag");
  // a ground drag follows the mouse once per animation frame (a ground pick is the costly part), the release at once
  const groundFrame = perFrame((x, y) => {
    if (!drag || drag.kind !== "ground" || drag.cancelled) return;
    let g;
    try { g = groundMove({ clientX: x, clientY: y }); } catch (e) { console.error("editor: ground drag", e); cancelDrag(); return; }   // (an error ends the hold)
    if (!g) {
      if (!drag.groundPill) drag.groundPill = modePill(changes, drag.good ? "No ground: stays at last place" : "No ground: nothing moves");
      return;
    }
    if (drag.groundPill) { drag.groundPill(); drag.groundPill = null; }
  });
  canvas.addEventListener("pointermove", (e) => {
    if (drag && drag.kind === "ground") groundFrame(e.clientX, e.clientY);
    else if (box) dragBox(e);
    else if (!drag) hoverCursor(e.clientX, e.clientY);
  });
  addEventListener("pointerup", (e) => {
    if (e.button === 2) rightDown = false;
    if (drag && drag.kind === "ground" && e.button === 0) { groundFrame.cancel(); if (!drag.cancelled) { try { groundMove(e); } catch (x) { console.error("editor: ground drag", x); } } endDrag(true); }
    if (box && e.button === 0) finishBox(e);
  });
  editor.on("hover:changed", (p) => { hovered = p ? p.hash : null; if (!drag) cursor(hovered && canGrab(hovered) ? "grab" : null); });

  // ---- what a plain left-drag would grab, and the cursor that says so ------------------------------------------
  // the selected, editable piece under the mouse (the viewer's hover; else, for a piece with no drawn shape, its size box)
  // (Maker: a part of a merged piece, or a companion, stands for its piece)
  const ownerIn = (hash) => (hash && inMaker() && changes.ownerOf && changes.ownerOf(hash)) || hash;
  function canGrab(hash) {
    hash = ownerIn(hash);
    if (!groundGrab() || changes.readOnly || !editor.selection().includes(hash)) return false;
    const a = editor.objects.get(hash);
    return !!a && !locked(a);
  }
  function grabbable(x, y) {
    if (hovered && canGrab(hovered)) return ownerIn(hovered);
    if (!groundGrab() || !editor.selection().length || !changes.snap || !changes.snap.boxAt) return null;
    const b = changes.snap.boxAt(x, y);
    return b && canGrab(b.hash) ? ownerIn(b.hash) : null;
  }
  let cursorSet = null;
  function cursor(kind) {   // ("grab" over the selected piece, "grabbing" while dragging it; only ever undoes its own)
    if (kind === cursorSet) return;
    if (kind) canvas.style.cursor = kind; else if (canvas.style.cursor === cursorSet) canvas.style.cursor = "";
    cursorSet = kind;
  }
  const hoverBoxFrame = perFrame((x, y) => { if (!drag && !hovered) cursor(grabbable(x, y) ? "grab" : null); });
  function hoverCursor(x, y) {
    if (hovered) return;   // (the viewer's hover:changed sets it)
    if (changes.snap && changes.snap.boxes && changes.snap.boxes.items.length && editor.selection().length) hoverBoxFrame(x, y);
    else if (cursorSet) cursor(null);
  }
  editor.on("selection:changed", () => { if (!drag) cursor(hovered && canGrab(hovered) ? "grab" : null); });

  // ---- box select -------------------------------------------------------------------------------------------------
  let box = null;
  function dragBox(e) {
    const dx = e.clientX - box.x0, dy = e.clientY - box.y0;
    if (!box.el && Math.abs(dx) + Math.abs(dy) < 6) return;
    if (!box.el) { box.el = h("div.oe-box"); document.body.append(box.el); }
    Object.assign(box.el.style, { left: Math.min(e.clientX, box.x0) + "px", top: Math.min(e.clientY, box.y0) + "px", width: Math.abs(dx) + "px", height: Math.abs(dy) + "px" });
  }
  function finishBox(e) {
    const b = box;
    box = null;
    if (!b.el) return;
    b.el.remove();
    const r = canvas.getBoundingClientRect();
    const x0 = Math.min(b.x0, e.clientX), x1 = Math.max(b.x0, e.clientX), y0 = Math.min(b.y0, e.clientY), y1 = Math.max(b.y0, e.clientY);
    const v = new THREE.Vector3(), out = [];
    let skipped = 0;
    for (const a of editor.objects.all()) {
      v.set(...a.p).project(camera);
      if (v.z < -1 || v.z > 1) continue;
      const sx = r.left + (v.x + 1) / 2 * r.width, sy = r.top + (1 - v.y) / 2 * r.height;
      if (sx < x0 || sx > x1 || sy < y0 || sy > y1) continue;
      if (locked(a)) { skipped++; continue; }
      out.push(a.hash);
    }
    editor.select(b.add ? [...new Set([...editor.selection(), ...out])] : out);
    if (skipped) toast(`${skipped} locked object${skipped === 1 ? "" : "s"} left out.`, "info", { ms: 3500 });
  }

  // ---- duplicate and delete ----------------------------------------------------------------------------------------
  // an add that copies a placement (keeping its condition and its edited settings)
  function copySpec(src, at) {
    const spec = { type: src.type, p: at.p.slice(), r: (at.r || src.r).slice(), from: src.hash };
    if (src.hasScale || (at.s && at.s.some((x) => Math.abs(x - 1) > 1e-6))) spec.s = (at.s || src.s).slice();
    const dyn = {};   // (the store's current() shows the source with its edits; build copies the placement as it is
    for (const c of changes.of(src.hash)) if (c.op === "set" && c.in !== "") dyn[c.key] = c.now;   //  at that point)
    // (a copy never runs the original's event: copying the Kokiri Forest big chest must not copy the sword cutscene;
    // the same rule as the viewer's own strip's Duplicate; null removes the key in the build)
    const rawDyn = src.raw && (src.raw.Dynamic || src.raw.dynamic);
    if ((rawDyn && rawDyn.GetEventName !== undefined) || dyn.GetEventName !== undefined) dyn.GetEventName = null;
    if (Object.keys(dyn).length) spec.dynamic = dyn;
    // (a Warp Corridor or a Warp Door: its copy is made fresh by edit/warp.js, from the kit when the copied one has gone since (a cut and paste))
    const w = src.warp;
    if (w && w.side === "corridor" && !w.part) spec.warpPiece = "warp_corridor";
    else if (w && w.side === "door" && w.part === "box") spec.warpPiece = "warp_door";
    return spec;
  }
  // (a warp member whose Warp Corridor or Warp Door is in the same list: that one's copy brings it, edit/warp.js)
  const withoutWarpParts = (items) => {
    const has = new Set(items.map((a) => a.hash));
    return items.filter((a) => !(a.warp && a.warp.part && !(a.warp.side === "door" && a.warp.part === "box") && changes.ownerOf && has.has(changes.ownerOf(a.hash))));
  };
  function duplicate() {
    wheelRest();   // (a wheel turn not written yet: written first, so this acts where the piece is shown)
    const items = withoutWarpParts(targets());
    if (!items.length) return;
    const step = prefs.grid || 1;
    // (one fence: its own step along its side, so the bars carry on evenly; repeatstep.js, oot/repeat.py)
    let kp = null;
    try { kp = items.length === 1 && changes.kitPieceOf ? changes.kitPieceOf(items[0].type) : null; } catch (e) { kp = null; }
    const along = items.length === 1 ? repeatAt(kp, items[0]) : null;
    const made = [];
    changes.gesture(`Duplicate ${items.length === 1 ? items[0].label || items[0].type : items.length + " objects"}`, () => {
      for (const a of items) made.push(changes.add(copySpec(a, { p: along || [a.p[0] + step, a.p[1], a.p[2]] })));
    });
    const ok = made.filter(Boolean);
    if (!ok.length) return;
    editor.select(ok);
    const conds = [...new Set(items.filter((a) => a.cond).map((a) => a.cond.flag))];
    toast(`${ok.length === 1 ? "Copy" : ok.length + " copies"} made.`, "info", { ms: 5000 });
    if (items.some(isScenery)) toast(noCollisionText(items.find(isScenery)), "warn", { ms: 9000 });
  }
  function dependantsOf(hashes) {
    const set = new Set(hashes), out = [];
    // (a piece's own parts and companions go with it: their links to it are not left broken. The falling log's stub links the log back)
    if (changes.companionsOf) for (const h of hashes) for (const c of changes.companionsOf(h) || []) set.add(c);
    for (const o of editor.objects.all()) {
      if (set.has(o.hash)) continue;
      const l = (o.links || []).find((x) => set.has(x.to));
      if (l) out.push({ o, name: l.name, to: editor.objects.get(l.to) });
    }
    return out;
  }
  // Does an AI group name any of these objects? The viewer's layout data has no AI groups, so the server's validate is
  // asked about the deletes before they are made (a dry run: nothing is saved). [{a, message}], or null when it
  // could not tell (no server, too slow).
  // (the question is put together before the delete, from the level as it was; only the answer comes after)
  function aiRefsOf(items) {
    const set = editor.state.area && editor.state.set ? `${editor.state.area}/${editor.state.set}` : null;
    if (!set || !editor.api || !editor.api.post) return Promise.resolve(null);
    const probe = [];
    items.forEach((a, i) => { const sh = changes.storeHash(a.hash); if (!String(sh).startsWith("@")) probe.push({ id: `zzdelprobe${i}`, op: "delete", set, hash: sh, a }); });
    if (!probe.length) return Promise.resolve([]);
    const doc = changes.store.toJSON();
    doc.changes = [...doc.changes, ...probe.map(({ a, ...c }) => c)];
    return ask(doc, probe);
  }
  async function ask(doc, probe) {
    try {
      const r = await Promise.race([editor.api.post("/api/validate", { doc, name: changes.mod || undefined }),
        new Promise((_, no) => setTimeout(() => no(new Error("slow")), 4000))]);
      const byId = new Map(probe.map((p) => [p.id, p.a]));
      return (r.problems || []).filter((p) => p.code === "ai-reference" && byId.has(p.change)).map((p) => ({ a: byId.get(p.change), message: p.message, level: p.level }));
    } catch (e) { return null; }
  }
  function del() {
    wheelRest();   // (a wheel turn not written yet: written first, so this acts where the piece is shown)
    let items = targets();
    if (!items.length) return;
    // (locked by hand (Lock in its right-click menu): it stays until it's unlocked from that menu, a design decision, 2026-11-24)
    const kept = items.filter((a) => held(a));
    if (kept.length) {
      toast(`${kept.length === 1 ? `${kept[0].label || kept[0].type} is` : `${kept.length} objects are`} locked. Right-click to unlock.`, "info", { ms: 4500 });
      items = items.filter((a) => !held(a));
      if (!items.length) return;
    }
    // (the server says the build can't take these away, MAKER 20: they stay, and the reason is said; the rest go)
    const no = items.map((a) => [a, pieceInfo.refused(a, "delete")]).filter(([, why]) => why);
    if (no.length) {
      toast(`${no.length === 1 ? `${no[0][0].label || no[0][0].type} stays` : `${no.length} objects stay`}: ${no[0][1]}`, "warn", { ms: 6000 });
      items = items.filter((a) => !no.some(([b]) => b === a));
      if (!items.length) return;
    }
    const hashes = items.map((a) => a.hash);
    const what = items.length === 1 ? items[0].label || items[0].type : items.length + " objects";
    // GONE AT ONCE (a design decision, 2026-11-17: deleting must feel quick). The AI check asks the server (its validate of the
    // whole level: 3 to 5 s on a level of 280 changes, measured 2026-11-17) and the delete used to wait for it. Now the piece goes at once and the
    // check runs after: when the game's AI logic names it, a box says so and offers to bring it back (the delete's own undo step)
    const run = () => {
      const asking = aiRefsOf(items);   // (the question first, from the level as it was)
      changes.gesture(`Delete ${what}`, () => { for (const hh of hashes) changes.remove(hh); });
      editor.select([]);
      const step = changes.lastStep ? changes.lastStep() : null;
      asking.then((ai) => {
        if (ai === null && changes.mod) toast("Could not check if the game uses it.", "info", { ms: 4000 });
        if (ai && ai.length) aiWarn(ai, what, step);
      }, () => {});
    };
    const deps = dependantsOf(hashes);
    if (!deps.length) return run();
    dialog({ title: `Delete ${what}?`, buttons: [{ label: "Cancel" }, { label: "Delete", danger: true, onclick: run }], body: [
      h("p", `${deps.length === 1 ? "This object links" : `These ${deps.length} objects link`} to ${items.length === 1 ? "it" : "them"}. Links break:`),
      h("ul.oe-deps", deps.slice(0, 12).map((d) => h("li", h("b", d.o.label || d.o.type), ` (${d.name}) → ${d.to ? d.to.label || d.to.type : ""}`))),
      deps.length > 12 ? h("p.oe-muted", `and ${deps.length - 12} more.`) : null,
      h("p.oe-muted", "Undo brings everything back.")] });
  }
  // (after a delete: the game's AI logic names what went. Bring it back: the delete's own undo step, while it is still the last one)
  function aiWarn(ai, what, step) {
    const back = () => {
      if (step && changes.lastStep && changes.lastStep() === step && changes.undoLast) changes.undoLast();
      else toast("Use Undo or History to bring it back.", "warn", { ms: 5000 });
    };
    dialog({ title: `${what} deleted`, buttons: [{ label: "Bring it back", primary: true, onclick: back }, { label: "Keep it deleted", danger: true }], body: [
      h("p.oe-warnbox", h("b", "The game uses " + (ai.length === 1 ? "this object" : `${ai.length} of these`) + ". "),
        "Deleting it can leave the area black." +
          (ai.some((x) => x.level === "blocks") ? " The build refuses it." : "")),
      h("ul.oe-deps", ai.slice(0, 8).map((x) => h("li", h("b", x.a.label || x.a.type), " · ", x.message))),
      h("p.oe-muted", "You could move it out of the way instead, but that is not yet tried in the game.")] });
  }

  // ---- keys -------------------------------------------------------------------------------------------------------
  // the actions (input.js) the tools take: cancel a drag or a select box, duplicate, delete
  function cancelDrag() {   // (the viewer's Esc (deselect) does not run)
    if (!drag && !box) return false;
    if (box) { if (box.el) box.el.remove(); box = null; }
    if (drag) {
      drag.cancelled = true;
      for (const it of drag.items) editor.scene.preview(it.hash, null);
      pivot.matrixWorld.copy(drag.P0); drag.P0.decompose(pivot.position, pivot.quaternion, pivot.scale);
      if (drag.kind === "ground") endDrag(false);
    }
    return true;
  }
  // BRING (bring.js; a design decision, 2026-11-17): the menu's Bring here puts the piece on the ground right under the camera; the B key puts the
  // SELECTED piece (double-clicked, highlighted) on the surface under the mouse. A piece held (picked up, its arrows showing) is put down where it
  // is first and picked up again at the new spot; the game's locked scenery stays.
  let mouseAt = null;
  canvas.addEventListener("pointermove", (e) => { mouseAt = { x: e.clientX, y: e.clientY }; });
  canvas.addEventListener("pointerleave", () => { mouseAt = null; });
  function bring(hs, where = "camera") {
    hs = (hs || []).filter((x) => editor.objects.get(x));
    if (!hs.length) return false;
    if (hs.some((x) => locked(editor.objects.get(x)))) { toast(lockedSay(), "info", { ms: 4500 }); return false; }
    const held = grabber.grabbed, spot = grabber.handle;
    if (held) grabber.release(true);
    const ok = bringHere(editor, changes, hs, where);
    if (held && editor.objects.get(held)) grabber.grab(held, { spot });   // (the arrows where they were on it)
    return ok;
  }
  function bringToMouse() {
    if (drag) return false;
    const hs = editor.selection();
    if (!hs.length) { toast("Select an object first (double-click it), then B puts it where the mouse points.", "info", { ms: 3000 }); return true; }
    if (!mouseAt) { toast("Point at the ground in the view, then press B.", "info", { ms: 2500 }); return true; }
    bring(hs, { ...mouseAt });
    return true;
  }
  const input = changes.input || null;
  const offActs = input ? [
    input.on("cancel", cancelDrag, { priority: 5 }),
    input.on("duplicate", () => { if (!drag) duplicate(); return true; }),
    // (Del on a held piece, the double-click's full selection: let go first (put back, no extra step), then delete it; a design decision, 2026-11-17)
    input.on("delete", () => { if (!drag) { if (grabber.grabbed) grabber.release(false); del(); } return true; }),
    input.on("bringToMouse", bringToMouse),
    // CUT (a design decision, 2026-11-17): copied, then deleted (the delete's own checks and its one undo step); Paste
    // (several.js) puts it back where the mouse is
    input.on("cut", () => cut()),
  ] : [];
  function cut() {
    if (drag) return true;
    if (!several.copy({ verb: "Cut" })) return false;
    if (grabber.grabbed) grabber.release(false);
    del();
    return true;
  }
  const keydown = (e) => {
    if (e.key === "Alt") altDown = true;
    if (keymap.holdsOfKey(e.key).includes("hNoSnap")) ctrlDown = true;
    if (!input) {   // (no action layer: the keys directly)
      if (changes.snap && changes.snap.key(e)) return;   // (placing, turning, G and Shift+G)
      if (e.key === "Escape" && cancelDrag()) { e.stopImmediatePropagation(); e.preventDefault(); return; }
    }
    if (typing(e) || rightDown || e.repeat) return;
    if (input || (changes.graph && changes.graph.ownsKeys)) return;   // (the Logic graph over the view: its Delete takes a node off, never a piece)
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.code === "KeyD") { e.preventDefault(); if (!drag) duplicate(); return; }
    if (e.key === "Delete" && !e.ctrlKey && !drag) { e.preventDefault(); del(); }
  };
  const keyup = (e) => { if (e.key === "Alt") altDown = false; if (keymap.holdsOfKey(e.key).includes("hNoSnap")) ctrlDown = false; };
  addEventListener("keydown", keydown, true);
  addEventListener("keyup", keyup);
  addEventListener("blur", () => { altDown = false; ctrlDown = false; rightDown = false; });
  // every other way out of a ground drag (blur, the page hidden, a lost pointer, a release outside the window, a right
  // press) ends it where it is, as a release would; an arrow drag the same
  const offExit = onHoldExit(() => !!(drag && drag.kind === "ground"), () => { groundFrame.cancel(); endDrag(true); });
  const offArrowExit = onHoldExit(() => !!gizmo.dragging, () => { try { gizmo.pointerUp({ button: 0 }); } catch (x) { gizmo.dragging = false; } });

  // ---- the palette (view:tools) -----------------------------------------------------------------------------------
  const btns = {};
  const palette = h("div.oe-tools", { role: "toolbar", "aria-label": "Tools" },
    TOOLS.map(([id, name, key, d]) => (btns[id] = h("button.oe-tool", { type: "button", "aria-label": `${name} (${key})`, title: `${name} (${key})`, onclick: () => setTool(id) }, icon(d)))),
    h("span.oe-tools-sep"),
    (btns.snap = h("button.oe-tool", { type: "button", onclick: () => { prefs.snap = !prefs.snap; save(); paint(); } }, icon("M8 2v7M5 6.5L8 9.5l3-3M2 13h12"))),
    (btns.more = h("button.oe-tool", { type: "button", title: "Snap settings", "aria-label": "Snap settings", onclick: () => toggleMenu() }, icon("M3 8h.01M8 8h.01M13 8h.01"))));
  const menu = h("div.oe-toolmenu", { hidden: true });
  const wrap = h("div.oe-toolwrap", palette, menu);
  function seg(label, values, cur, fmt, set) {
    return h("div.oe-seg", h("span.oe-muted", label), values.map((v) => h("button.oe-btn.oe-small" + (v === cur ? ".oe-on" : ""), { type: "button", onclick: () => { set(v); save(); paint(); attach(); } }, fmt(v))));
  }
  function paintMenu() {
    menu.textContent = "";
    menu.append(...[
      changes.snap ? null : seg("Grid", GRID, prefs.grid, (v) => (v ? `${v} m` : "Off"), (v) => { prefs.grid = v; }),
      seg("Angle", ANGLE, prefs.angle, (v) => (v ? `${v}°` : "Off"), (v) => { prefs.angle = v; }),
      seg("Axes", ["world", "local"], prefs.space, (v) => (v === "world" ? "World" : "Object"), (v) => { prefs.space = v; }),
      Array.isArray(editor.state.locked) ? null : seg("Scenery", ["locked", "unlocked"], prefs.scenery, (v) => (v === "locked" ? "Locked" : "Unlocked"), (v) => { prefs.scenery = v; }),
      h("p.oe-muted.oe-note", "Moved or new scenery isn't solid.")].filter(Boolean));
  }
  function toggleMenu(force) { menu.hidden = force === undefined ? !menu.hidden : !force; if (!menu.hidden) paintMenu(); paint(); }
  const note = h("div.oe-toolnote", { hidden: true });
  wrap.append(note);
  function paint() {
    for (const [id] of TOOLS) { btns[id].classList.toggle("oe-on", prefs.tool === id); btns[id].setAttribute("aria-pressed", String(prefs.tool === id)); }
    btns.snap.classList.toggle("oe-on", prefs.snap);
    btns.snap.setAttribute("aria-pressed", String(prefs.snap));
    btns.snap.title = btns.snap.ariaLabel = `Snap to ground`;
    btns.more.classList.toggle("oe-on", !menu.hidden);
    if (!menu.hidden) paintMenu();
    // a selection the gizmo can't take
    const t = targets(), lockedOnes = t.filter(locked);
    note.textContent = "";
    note.hidden = !(prefs.tool !== "select" && lockedOnes.length);
    if (!note.hidden) note.append(`${lockedOnes.length === t.length ? "Scenery is locked" : `${lockedOnes.length} locked scenery object${lockedOnes.length === 1 ? "" : "s"} stay${lockedOnes.length === 1 ? "s" : ""} put`}. `,
      Array.isArray(editor.state.locked) ? "" : h("button.oe-btn.oe-small", { type: "button", onclick: () => { prefs.scenery = "unlocked"; save(); paint(); attach(); } }, "Unlock scenery"));
  }
  function setTool(id) { prefs.tool = id; save(); paint(); attach(); }
  const offMount = () => wrap.remove();   // (v1.0: the tool palette is not on the page; pieces are carried, grab.js)
  paint(); attach();

  // the right-click menu (piecemenu.js: a piece's items, Rotate ▸ opens rotate.js's panel; empty ground: recent pieces);
  // editor.changes.rotate / openRotateMenu / resetRotation / openPieceMenu / openGroundMenu for the viewer
  const boxAt = (x, y) => (changes.snap && changes.snap.boxAt ? changes.snap.boxAt(x, y) : null);
  const rot = installRotate(editor, changes, { canvas, locked, hoveredHash: () => hovered, boxAt, rightClick: false });
  changes.rotate = rot.rotate;
  changes.resetRotation = rot.reset;
  changes.openRotateMenu = rot.open;
  // what the server says the build can't do to a game piece (pieceinfo.js, MAKER 20): read per area, shown up front
  const pieceInfo = installPieceInfo(editor, changes);
  changes.pieceInfo = pieceInfo;
  const unlockPiece = (hh) => { const a = editor.objects.get(hh); if (!a) return false; unlocked.add(a.hash); return true; };
  // every lock a piece can be under, one rule for all (the right-click menu's Unlock): {kind, why} or null
  //   "scenery"  the game's scenery stays still so the ground stays the ground (`locked` above)
  //   "logic"    the build says it can't take it away or move it (the server's reasons, pieceinfo.js)
  //   "hand"     the user locked it (Lock, `hold`): Unlock frees it with no warning
  function lockOf(a) {
    if (!a || changes.readOnly) return null;
    if (held(a)) return { kind: "hand", why: "Locked by you" };
    if (freed(a)) return null;
    if (locked(a)) return { kind: "scenery", why: "The game's own scenery" };
    const why = pieceInfo.refused(a, "delete") || pieceInfo.refused(a, "move");
    return why ? { kind: "logic", why } : null;
  }
  // Unlock: a short warning first, then the locked ones among these pieces are free (one undo step; Undo locks them again). after(): once unlocked
  function unlockAsk(hashes, { after = null } = {}) {
    // (locked by hand: freed at once, one undo step, no warning: the user's own lock)
    const mine = (hashes || []).filter((x) => held(editor.objects.get(x)));
    if (mine.length) {
      const what = nameOfMany(mine);
      changes.gesture(`Unlock ${what}`, () => { for (const x of mine) changes.setHeld(x, false, `Unlock ${what}`); });
      paint(); attach();
      toast(`${what} unlocked.`, "info", { ms: 2500 });
      if (after) after(mine);
      return null;
    }
    const hs = (hashes || []).filter((x) => lockOf(editor.objects.get(x)));
    if (!hs.length) return null;
    const objs = hs.map((x) => editor.objects.get(x));
    const name = (a) => (changes.labelOf && changes.labelOf(a.hash)) || a.label || a.type;
    const what = objs.length === 1 ? name(objs[0]) : `${objs.length} objects`, it = objs.length === 1 ? "it" : "them";
    // (this wording: a design decision, 2026-11-17)
    const body = [h("p.oe-warnbox", h("b", "Base Game Scenery. "),
      "Moving or deleting base-game scenery, enemies and NPCs can break things. Keep an eye on what you're changing and don't remove anything essential.")];
    const run = () => {
      changes.gesture(`Unlock ${what}`, () => { for (const x of hs) changes.setUnlocked(x, true, `Unlock ${what}`); });
      paint(); attach();
      toast(`${what} unlocked. Undo locks ${it} again.`, "info", { ms: 3500 });
      if (after) after(hs);
    };
    return dialog({ title: `Unlock ${what}?`, body, buttons: [{ label: "Cancel", primary: true }, { label: "Unlock", danger: true, onclick: run }] });
  }
  const nameOfMany = (hs) => {
    const objs = hs.map((x) => editor.objects.get(x)).filter(Boolean);
    const name = (a) => (changes.labelOf && changes.labelOf(a.hash)) || a.label || a.type;
    return objs.length === 1 ? name(objs[0]) : `${objs.length} objects`;
  };
  // LOCK BY HAND (a design decision, 2026-11-24: so they are not picked by accident; Unlock in the right-click menu frees them): these pieces locked, one undo step, no question. They are let go of (a click can't pick them now)
  function hold(hashes) {
    const hs = (hashes || []).filter((x) => editor.objects.get(x) && !held(editor.objects.get(x)));
    if (!hs.length || changes.readOnly) return false;
    const what = nameOfMany(hs);
    changes.gesture(`Lock ${what}`, () => { for (const x of hs) changes.setHeld(x, true, `Lock ${what}`); });
    const shut = new Set(hs);
    editor.select(editor.selection().filter((x) => !shut.has(x)));
    paint(); attach();
    toast(`${what} locked. Right-click it to unlock.`, "info", { ms: 3000 });
    return true;
  }
  // Lock (a design decision, 2026-11-16): the unlocked ones among these pieces locked again, one
  // undo step, no question (it only makes things safer). Where it stands now is kept: a moved piece stays where it was put.
  function relock(hashes) {
    const hs = (hashes || []).filter((x) => editor.objects.get(x) && freed(editor.objects.get(x)));
    if (!hs.length || changes.readOnly) return false;
    const objs = hs.map((x) => editor.objects.get(x));
    const name = (a) => (changes.labelOf && changes.labelOf(a.hash)) || a.label || a.type;
    const what = objs.length === 1 ? name(objs[0]) : `${objs.length} objects`;
    changes.gesture(`Lock ${what}`, () => { for (const x of hs) changes.setUnlocked(x, false, `Lock ${what}`); });
    // (locked scenery can't be picked: let go of it)
    const shut = new Set(hs.filter((x) => locked(editor.objects.get(x))));
    if (shut.size) editor.select(editor.selection().filter((x) => !shut.has(x)));
    paint(); attach();
    toast(`${what} locked again.`, "info", { ms: 3000 });
    return true;
  }
  const pmenu = installPieceMenu(editor, changes, { canvas, locked, hoveredHash: () => hovered, boxAt, rot, tools: { duplicate: () => duplicate(), del: () => del(), cut: () => cut(), unlock: unlockPiece, lockOf: (a) => lockOf(a), unlockAsk, relock, hold, isHeld: (a) => held(a), isFreed: (a) => freed(a) } });
  changes.openPieceMenu = pmenu.open;
  changes.openGroundMenu = pmenu.openGround;
  changes.addMenuItem = pmenu.addItem;
  // the Properties window (props.js, MAKER 27 C2): the quick menu's Properties…, P, the selection chip's button; the
  // trigger, lock and settings tabs below add to it
  const props = installProperties(editor, changes, { menu: pmenu, rot, locked, tools: { duplicate: () => duplicate(), del: () => del(), unlockAsk: (hs, o) => unlockAsk(hs, o) } });
  changes.properties = props;
  for (const s of pmenu.contentsSections()) props.addSection(s);   // (Contents / Drops, MAKER 27 C5)
  // Maker's grabbing (grab.js): a double-click grabs a piece; free drag, the wheel, the arrows (R: Move / Rotate / Scale)
  const grabber = installGrab(editor, changes, { canvas, camera, scene, renderer, locked, hoveredHash: () => hovered, boxAt, addMenuItem: pmenu.addItem });
  changes.grab = grabber;
  // "When … then …" (triggers.js): the card on a chest, a gate or a platform; link mode and the lines (chestlinks.js)
  const chests = installChestLinks(editor, changes, { canvas, scene, boxAt, hoveredHash: () => hovered });
  changes.chestLinks = chests;
  const triggerCard = installTriggerCard(editor, changes, { links: chests, properties: props });
  changes.triggerCard = triggerCard;
  // moving platforms on a path (rails.js): "Set path…" in the menu, path mode, the path and a ghost while selected
  const rails = installRails(editor, changes, { canvas, scene, addMenuItem: pmenu.addItem, properties: props });
  changes.rails = rails;
  // the circling spike disc round its centre (spikes.js): Set circle / Edit circle, Way, Speed, Size; its circle while selected
  changes.spikes = installSpikes(editor, changes, { canvas, scene, addMenuItem: pmenu.addItem, properties: props });
  // drag a wire (wirehandle.js, MAKER 30 C1): a handle on one selected switch, torch, enemy, chest or zone, dragged onto
  // a chest, gate, platform, door or enemy, makes the same When … then … link as the tab (the viewer draws the wires)
  const wireHandle = installWireHandle(editor, changes, { canvas, backend: triggerCard.backend,
    pieceAt: (x, y) => { const b = boxAt(x, y); if (b) return b.hash; let hit = null; try { hit = pmenu.pickAt(x, y); } catch (e) { hit = null; } return hit || hovered; },
    busy: () => !!drag || !!grabber.grabbed || !!chests.linking || !!rails.editing || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  changes.wireHandle = wireHandle;
  // (a right click on the handle, which sits on the piece: the piece's own menu, as on the piece)
  wireHandle.handle.addEventListener("contextmenu", (e) => { e.preventDefault(); e.stopPropagation(); if (!wireHandle.dragging) pmenu.open({ x: e.clientX, y: e.clientY }); });
  // a wire you can read and take away (wirecard.js; a design decision, 2026-11-13): point at a wire for its sentence, click it
  // for a card (Change…, Remove; Delete), and the Sets off / Reacts to lists in Properties' General tab
  const wireCard = installWireCard(editor, changes, { canvas, backend: triggerCard.backend, triggerCard, properties: props,
    busy: () => !!drag || !!grabber.grabbed || !!chests.linking || !!rails.editing || wireHandle.dragging || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  changes.wireCard = wireCard;
  // the Encounter tab (encounter.js): every wire of the selected piece's group in one list, by what happens
  changes.encounter = installEncounter(editor, changes, { backend: triggerCard.backend, wireCard, properties: props });
  // the range ring (nearring.js, MAKER 35 item 2): on one selected enemy that appears when Link comes near, a ring at that
  // distance with a handle to drag it and the number beside it
  changes.nearRing = installNearRing(editor, changes, { canvas,
    busy: () => !!drag || !!grabber.grabbed || !!chests.linking || !!rails.editing || wireHandle.dragging || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  // where a falling ladder lands (falls.js; a design decision, 2026-11-23): on one selected ladder a wire makes fall, a see-through copy where it lands, its Top and
  // Bottom marks and a handle to drag it up or down; the Properties window's Fall tab
  changes.falls = installFalls(editor, changes, { canvas, scene, properties: props,
    busy: () => !!drag || !!grabber.grabbed || !!chests.linking || !!rails.editing || wireHandle.dragging || changes.nearRing.dragging || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  // where a lift goes (lifts.js; a design decision, 2026-11-24): on one selected lift the game runs as an elevator, a see-through copy where
  // it stops, the line to there and a handle to drag; the Properties window's Path tab (Direction, Distance, Speed). oot/lift.py
  changes.lifts = installLifts(editor, changes, { canvas, scene, properties: props,
    busy: () => !!drag || !!grabber.grabbed || !!chests.linking || !!rails.editing || wireHandle.dragging || changes.nearRing.dragging || changes.falls.dragging || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  // several pieces (several.js): Ctrl+click adds or removes one; Ctrl+C / Ctrl+V copy and paste the selection
  const several = installSeveral(editor, changes, { canvas, locked, hoveredHash: () => hovered, boxAt, pickAt: (x, y) => pmenu.pickAt(x, y), copySpec, outlines: grabber.outlines, step: () => prefs.grid || 1 });
  changes.several = several;
  // Make a piece (makepiece.js, MAKER 17): a box or a room → My pieces; Break apart
  const makePiece = installMakePiece(editor, changes, { canvas, scene, addMenuItem: pmenu.addItem, addGroundItem: pmenu.addGroundItem });
  changes.makePiece = makePiece;
  // locked doors (locks.js, MAKER 18): Lock it / Unlock on a door, a lock icon on each locked one
  const locks = installLocks(editor, changes, { scene, addMenuItem: pmenu.addItem, properties: props });
  changes.locks = locks;
  // a placed Logic Box (Trigger Box, Link Spot, Invisible Wall, Horse Wall) changed into another where it stands: its menu's "Logic Box: …" (logicbox.js)
  // a Load Zone's "Leads to: …" (loadzone.js): before the Logic Box row, so it is a Load Zone's own row on the quick menu
  changes.loadZones = installLoadZones(editor, changes, { addMenuItem: pmenu.addItem });
  // a Light Zone's "Look: …" (lightzone.js): its Look tab in Properties, the game's looks, its own settings and saved presets
  changes.lightZones = installLightZones(editor, changes, { addMenuItem: pmenu.addItem, properties: props });
  changes.logicBoxes = installLogicBoxes(editor, changes, { addMenuItem: pmenu.addItem });
  // (no Child / Adult dot over pieces in the 3D view any more, agemarks.js: a design decision, 2026-11-19. A piece's age
  // is in its Properties and on its Logic node)
  // water (water.js, MAKER 19): stretch a Water piece by its edges and corners, raise or lower it, join two edge to edge
  const water = installWater(editor, changes, { canvas, scene, addMenuItem: pmenu.addItem, addGroundItem: pmenu.addGroundItem, properties: props,
    busy: () => !!drag || !!grabber.grabbed || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  changes.water = water;
  // the Fire Wall Row (firerow.js; a design decision, 2026-11-24): drag its ends to add or take away the game's fire-wall segments
  changes.fireRow = installFireRow(editor, changes, { canvas, scene, properties: props,
    busy: () => !!drag || !!grabber.grabbed || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  // the Lava Spout Lift's Geyser tab and where its floor stops (spoutlift.js; a design decision, 2026-11-24)
  changes.spoutLift = installSpoutLift(editor, changes, { scene, properties: props,
    busy: () => !!drag || !!grabber.grabbed || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  // where a Time Block moves: drag the handle on its other spot (timeblock.js; a design decision, 2026-11-24)
  changes.timeBlock = installTimeBlock(editor, changes, { canvas, scene, properties: props,
    busy: () => !!drag || !!grabber.grabbed || !!(changes.snap && changes.snap.placer && changes.snap.placer.active) });
  // the Warp Corridor and the Warp Door: where a door leads, the corridor ends' wires written from their marks (warp.js; a design decision, 2026-12-01)
  changes.warps = installWarps(editor, changes, { properties: props });
  // a piece's settings as Properties tabs (enemycard.js, MAKER 24, 25 and 27 C3): Options, Behaviour, Appears, Stats
  const enemyCard = installEnemyCard(editor, changes, { properties: props });
  changes.enemyCard = enemyCard;
  // a chest's "When Link comes back": Stays opened / Refills (chestmemory.js, the server's /api/memory; MAKER 36)
  changes.chestMemory = installChestMemory(editor, changes, { properties: props });
  // an object's Light: Auto / Live / Baked / None (objlight.js, oot/objlight.py; a design decision, 2026-11-24)
  changes.objLight = installObjLight(editor, changes, { properties: props });
  // the game's own ties in words: a piece's other spot (one enemy, two places), its logic groups, what its links are for (gameties.js, oot/ties.py; a design decision, 2026-11-17)
  changes.gameTies = installGameTies(editor, changes, { properties: props });
  // a shop: its keeper's shelves in menu order, what each sells and for how much (shop.js, oot/shops.py; a design decision, 2026-11-15)
  changes.shop = installShop(editor, changes, { properties: props });
  // the game's words in one place: find a line, see the conversation it belongs to, change it (words.js, oot/words.py; a design decision, 2026-11-15)
  changes.wordsPanel = installWords(editor, changes);
  // a cutscene as a track strip under the 3D view: shots from the view, words, Link, people, sound, screen side by side (cutstudio.js, oot/cutstudio.py; a design decision, 2026-11-23)
  changes.cutStudioPanel = hasFeature("cutscenes") ? installCutStudio(editor, changes) : null;      // (left out of a release until it has been tried in the game: features.js)
  // (the old Wiring panel, wiring.js, is not put in any more: a design decision, 2026-11-15. The Logic panel below is the one place)
  // every wire of the area as short stories, "When … then …", in a panel beside the 3D view (story.js; a design decision, 2026-11-25: rules read as stories, not nodes). It took the place of the node graph (graph.js, 2026-11-15 to 2026-11-25); `changes.graph` is still its name for the panels that open it
  changes.graph = installStory(editor, changes, { backend: triggerCard.backend, wireCard, outlines: grabber.outlines });
  // ...and since 2026-11-28 the rules live on a page of their own over the 3D view (logicpage.js; a design decision: a whole page of its own again): an index
  // grouped by room or Trigger on the left, the rule on the right; story.js draws the rules inside it (its host)
  changes.logicPage = installLogicPage(editor, changes, changes.graph);
  // the area's own ground raised and lowered with a brush (ground.js, oot/ground.py; a design decision, 2026-11-16)
  changes.ground = installGround(editor, changes);
  // the pieces a Cut Box reaches, drawn cut (cutview.js, oot/cut.py)
  changes.cutView = installCutView(editor, changes, { properties: props });
  // how an enemy fights, as blocks: its states and the plans it picks between (brain.js, oot/brainview.py; a design decision, 2026-11-16)
  // (off for v1: features.js. Nothing else names the page without asking `changes.brain &&` first)
  changes.brain = hasFeature("brain") ? installBrain(editor, changes, { properties: props }) : null;
  // the game's people, each one's model turning with its animations: a page whose tab is right after the Brain's (models.js; a design decision, 2026-11-18)
  changes.models = installModels(editor, changes);
  changes.studio = installStudio(editor, changes);
  // edit-time checks (spotnotes.js): a Trigger Box raised off the floor or over a drop; an enemy you add
  // outside the game's rooms (its room check is off)
  changes.spotNotes = installSpotNotes(editor, changes, { properties: props });
  changes.people = installPeople(editor, changes, props);   // (a character's Name, Says and Idle in the piece panel)
  changes.animView = installAnimView(editor, changes, props);   // (Animations: any of the model's clips, played on the piece in the view)
  // the wheel over a selected piece (not held, nothing being placed or dragged; a design decision, 2026-11-12): spins the
  // selection about the upright, each piece about its own middle (rotate.js), never a flip; Shift+wheel raises or
  // lowers it; Ctrl: the fine steps. Each burst of notches is one undo step (wheelburst.js). Elsewhere the wheel is
  // the camera's, as before.
  const wheelBurst = createBurst(changes);
  function selectedUnder(d) {
    if (d.source !== "wheel" || d.x === undefined || changes.readOnly || grabber.grabbed || drag || (editor.state.mode || "view") !== "view") return null;
    if ((changes.snap && changes.snap.placer && changes.snap.placer.active) || rails.editing || chests.linking) return null;
    const sel = editor.selection ? editor.selection() : [];
    if (!sel.length) return null;
    // (wherever the mouse is over the view, not only over the piece: seen 2026-11-17, Alt+wheel did nothing on a one-click selection
    // until a double-click. The camera keeps the plain wheel)
    const hs = sel.filter((x) => { const a = editor.objects.get(x); return a && !locked(a); });
    return hs.length ? hs : null;
  }
  // (the notches are shown at once and written once the wheel rests, WHEEL_REST_MS after the last: one change, one undo step. Written on every
  // notch, each panel and label in the view redrew on every tick: seen 2026-11-17, rotating lagged and the UI over
  // the 3D view flickered on each rotation tick. Anything else written, the selection changing, Undo: written first)
  let wheelHeld = null;   // {key, hs, deg, up, timer}
  function wheelRest() {
    const w = wheelHeld;
    if (!w) return false;
    wheelHeld = null;
    clearTimeout(w.timer);
    for (const hh of w.hs) editor.scene.preview(hh, null);
    if (changes.readOnly) return true;
    if (Math.abs(w.deg) > 1e-9) wheelBurst.write(w.key, () => changes.gesture(w.hs.length === 1 ? "Spin" : `Spin ${w.hs.length} objects`, () => rot.rotate("y", w.deg, w.hs)));
    if (Math.abs(w.up) > 1e-9) wheelBurst.write(w.key, () => changes.gesture(w.up > 0 ? "Raise" : "Lower", () => {
      for (const hh of w.hs) {
        const a = editor.objects.get(hh);
        if (!a) continue;
        const c = changes.current ? changes.current(hh) : null, p = ((c && c.p) || a.p).slice();
        changes.move(hh, { p: [p[0], Math.round((p[1] + w.up) * 1e6) / 1e6, p[2]] }, { skip: w.hs });
      }
    }));
    return true;
  }
  function wheelShow(hs, kind, amount) {
    const key = `${kind}:${hs.join(",")}`;
    if (wheelHeld && wheelHeld.key !== key) wheelRest();
    if (!wheelHeld) wheelHeld = { key, hs, deg: 0, up: 0, timer: 0 };
    const w = wheelHeld;
    if (kind === "spin") w.deg += amount; else w.up = Math.round((w.up + amount) * 1e6) / 1e6;
    const turned = Math.abs(w.deg) > 1e-9 ? new Map(rot.plan("y", w.deg, hs).map((m) => [m.hash, m])) : new Map();
    for (const hh of hs) {
      const a = editor.objects.get(hh), c = changes.current ? changes.current(hh) : null, m = turned.get(hh);
      if (!a) continue;
      const p = (m ? m.p : (c && c.p) || a.p).slice(), r = (m ? m.r : (c && c.r) || a.r || [0, 0, 0]).slice();
      p[1] = Math.round((p[1] + w.up) * 1e6) / 1e6;
      editor.scene.preview(hh, { p, r });
    }
    clearTimeout(w.timer);
    w.timer = setTimeout(wheelRest, WHEEL_REST_MS);
  }
  function spinSelected(d, sign) {
    const hs = selectedUnder(d);
    if (!hs) return false;
    wheelShow(hs, "spin", sign * wheelDeg(d));   // (small steps, as a held piece's: a design decision, 2026-11-17)
    return true;
  }
  function raiseSelected(d, sign) {
    const hs = selectedUnder(d);
    if (!hs) return false;
    wheelShow(hs, "raise", (((editor.maker && editor.maker.settings && editor.maker.settings.vStep) || 0.25) / (d.precise ? 4 : 1)) * sign);
    return true;
  }
  // Q / E on a selected piece (not held, nothing being placed): turn it by the Maker turn step, one undo step a press
  // (the quick menu's "Turn 90° (E)")
  function turnSelected(sign) {
    if (changes.readOnly || grabber.grabbed || drag || (editor.state.mode || "view") !== "view") return false;
    if ((changes.snap && changes.snap.placer && changes.snap.placer.active) || rails.editing || chests.linking) return false;
    const hs = (editor.selection ? editor.selection() : []).filter((x) => { const a = editor.objects.get(x); return a && !locked(a); });
    if (!hs.length) return false;
    const ms = (editor.maker && editor.maker.settings) || {};
    const step = ms.turnStep || ms.turn || 90;      // (the Grid snap menu's Turn step, when one is picked)
    rot.rotate("y", sign * step, hs);
    return true;
  }
  // The arrow keys nudge (v1.0, "moving and lining up"): the selection, or the held piece, one grid step over the ground
  // along the world axis nearest to where the arrow points on screen (Up: away from the camera). Shift: a fifth of a
  // step. A run of presses is one undo step (wheelburst.js).
  const ARROWS = { ArrowUp: [1, 0], ArrowDown: [-1, 0], ArrowRight: [0, 1], ArrowLeft: [0, -1] };
  function nudgeKey(e) {
    const d = ARROWS[e.code];
    if (!d || e.ctrlKey || e.metaKey || e.altKey || typing(e) || changes.readOnly || drag || (editor.state.mode || "view") !== "view") return;
    if ((changes.snap && changes.snap.placer && changes.snap.placer.active) || rails.editing || chests.linking) return;
    if (document.querySelector(".menu:not(.leaving), .oe-pmenu, .oe-rotmenu")) return;   // (a menu's own arrows)
    const hs = (editor.selection ? editor.selection() : []).filter((x) => { const a = editor.objects.get(x); return a && !locked(a); });
    if (!grabber.grabbed && !hs.length) return;
    const f = camera.getWorldDirection(new THREE.Vector3());
    const fwd = Math.abs(f.x) > Math.abs(f.z) ? [Math.sign(f.x) || 1, 0] : [0, Math.sign(f.z) || 1], right = [-fwd[1], fwd[0]];
    const S = (editor.maker && editor.maker.settings) || {};
    const st = (Number(S.gridStep) || 0.5) / (e.shiftKey ? 5 : 1);
    const dx = (fwd[0] * d[0] + right[0] * d[1]) * st, dz = (fwd[1] * d[0] + right[1] * d[1]) * st;
    e.preventDefault(); e.stopPropagation();
    if (grabber.grabbed) { grabber.nudge(dx, dz); return; }
    wheelBurst.write(`nudge:${hs.join(",")}`, () => changes.gesture(hs.length === 1 ? "Nudge" : `Nudge ${hs.length} objects`, () => {
      for (const hh of hs) {
        const a = editor.objects.get(hh), c = changes.current ? changes.current(hh) : null, p = ((c && c.p) || a.p).slice();
        changes.move(hh, { p: [Math.round((p[0] + dx) * 1e6) / 1e6, p[1], Math.round((p[2] + dz) * 1e6) / 1e6] }, { skip: hs });
      }
    }));
  }
  addEventListener("keydown", nudgeKey);
  const offWheel = input ? [
    input.on("turnLeft", () => turnSelected(1), { priority: 5 }),
    input.on("turnRight", () => turnSelected(-1), { priority: 5 }),
    input.on("spinLeft", (d) => spinSelected(d, 1), { priority: 5 }),
    input.on("spinRight", (d) => spinSelected(d, -1), { priority: 5 }),
    input.on("raise", (d) => raiseSelected(d, 1), { priority: 5 }),
    input.on("lower", (d) => raiseSelected(d, -1), { priority: 5 }),
  ] : [];
  // (the wheel's turn not written yet: Undo puts it back, and that is the undo; Redo writes it first; another selection writes it)
  if (changes.holdUndo) offWheel.push(changes.holdUndo((kind) => {
    if (!wheelHeld) return false;
    if (kind === "undo") { const w = wheelHeld; wheelHeld = null; clearTimeout(w.timer); for (const hh of w.hs) editor.scene.preview(hh, null); return true; }
    wheelRest();
    return false;
  }));
  offWheel.push(editor.on("selection:changed", () => { wheelRest(); }));
  offWheel.push(() => { if (wheelHeld) clearTimeout(wheelHeld.timer); wheelHeld = null; });

  const offs = [
    editor.on("selection:changed", () => { paint(); attach(); }),
    editor.on("objects:changed", () => { if (!drag) attach(); }),
    editor.on("layout:loaded", () => { if (drag) endDrag(false); unlocked.clear(); attach(); }),
    changes.on("changes:updated", () => { if (!drag) attach(); }),
  ];
  return {
    el: wrap, setTool, duplicate, del, cut, bring, bringToMouse, wheelRest, several, makePiece, locks, water, enemyCard, pieceInfo, unlockPiece, lockOf, unlockAsk, relock, hold, dependantsOf, turnGround, raiseGround, rotate: rot, menu: pmenu, get grabbed() { return grabber.grabbed; }, grab: grabber, get tool() { return prefs.tool; }, get dragging() { return !!drag; }, get draggedType() { return drag && drag.items.length === 1 ? drag.items[0].a.type : null; }, gizmo, pivot,
    // (for tests: a drag without the mouse)
    _drag: { start: (kind) => startDrag(kind), pivot, preview: previewDrag, end: endDrag },
    dispose() {
      for (const o of offs) o();
      removeEventListener("keydown", keydown, true); removeEventListener("keyup", keyup); removeEventListener("keydown", nudgeKey);
      gizmo.detach(); scene.remove(gizmo); scene.remove(pivot); gizmo.dispose(); offMount(); groundFrame.cancel();
      if (changes.logicPage) { changes.logicPage.dispose(); delete changes.logicPage; } if (changes.graph && changes.graph.dispose) changes.graph.dispose();      // (the Logic page and its rules)
      offExit(); offArrowExit(); props.dispose(); if (changes.ground) changes.ground.dispose(); if (changes.brain) changes.brain.dispose(); if (changes.models) changes.models.dispose(); if (changes.studio) changes.studio.dispose(); if (changes.cutStudioPanel) changes.cutStudioPanel.dispose();if (changes.properties === props) delete changes.properties; enemyCard.dispose(); changes.chestMemory.dispose(); changes.objLight.dispose(); changes.spotNotes.dispose(); changes.people.dispose(); changes.animView.dispose(); changes.encounter.dispose(); water.dispose(); if (changes.fireRow) changes.fireRow.dispose(); if (changes.spoutLift) changes.spoutLift.dispose(); if (changes.timeBlock) changes.timeBlock.dispose(); if (changes.warps) { changes.warps.dispose(); delete changes.warps; } pieceInfo.dispose(); locks.dispose(); makePiece.dispose(); several.dispose(); wireCard.dispose(); wireHandle.dispose(); rails.dispose(); if (changes.spikes) changes.spikes.dispose(); if (changes.falls) changes.falls.dispose(); if (changes.lifts) changes.lifts.dispose(); triggerCard.dispose(); chests.dispose(); grabber.dispose(); rot.dispose(); pmenu.dispose(); for (const o of offActs) o(); for (const o of offWheel) o();
      if (changes.grab === grabber) delete changes.grab;
      if (changes.rotate === rot.rotate) { delete changes.rotate; delete changes.resetRotation; delete changes.openRotateMenu; }
      if (changes.openPieceMenu === pmenu.open) { delete changes.openPieceMenu; delete changes.openGroundMenu; delete changes.addMenuItem; }
    },
  };
}

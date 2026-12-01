// Where a Time Block moves (a design decision, 2026-11-24). The kit's `block_time_pair` (experiments/time_blocks_1124.py) is the Spirit Temple's room 16 pair: two spots, each a sign
// Obj_SongOfTimeSign_A_01 with its block Obj_SongOfTimeBlock_A_01 and the block's safe spot (a DestinationAnchor), the signs linking each other; the
// song moves the block from the first spot to the other [files]. The scene (EventProxyRequestActor) between them looks at both.
// Select the pair (any part of it) and:
// - a handle (the Props colour) stands on the other spot: drag it across the floor to choose where the block moves. Its sign, block and safe spot
//   move together, the scene stays half way between; one undo step; Escape, or letting go outside the window, leaves it. Within the kit's `most`.
// - Properties, Time Block tab: how far it moves.
//   installTimeBlock(editor, changes, {canvas, scene, properties, busy}) → {pairOf(hash), moveSpot(hash, p), handle, dragging, dispose}
import * as THREE from "three";
import { h } from "./dom.js";
import { reachOf } from "./reach.js";
import { modePill } from "./pill.js";
import { onHoldExit } from "./holdexit.js";

const SIGN = "Obj_SongOfTimeSign_A_01", BLOCK = "Obj_SongOfTimeBlock_A_01", SAFE = "DestinationAnchor", SCENE = "EventProxyRequestActor";
const NEAR = 16;      // px: the handle under the mouse
const LEAST = 2.5;      // m: the two spots never closer than a block's own width (the kit's block_time, 2.5 m), so the blocks never overlap
const COLOR = 0x9aa3b2, HOT = 0xe6ebf2;      // (the Props colour, web/style.css --k-props: the pair's tab)
const r3 = (v) => Math.round(v * 1000) / 1000;
const fmt = (v) => String(Math.round(v * 10) / 10);

export function installTimeBlock(editor, changes, { canvas, scene = null, properties = null, busy = () => false } = {}) {
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  const spec = () => { const k = kitPiece(SIGN); return k && k.timePair ? k : null; };
  const obj = (x) => (x && editor.objects.get(x)) || null;
  const cur = (x) => (changes.current ? changes.current(x) : null) || obj(x);
  const linksOf = (x) => ((cur(x) || {}).links || []);
  const linked = (x, type, name = "Reference") => linksOf(x).filter((l) => (!name || l.name === name) && obj(l.to) && obj(l.to).type === type).map((l) => l.to);

  // ---- the pair a piece belongs to: {anchor, a: {sign, block, safe}, b: {sign, block, safe}, scene, spot, gap, most} or null ----------------------
  function pairOf(hash) {
    const k = spec();
    if (!k || !obj(hash)) return null;
    const anchor = (changes.ownerOf && changes.ownerOf(hash)) || hash;
    const A = obj(anchor);
    if (!A || A.type !== SIGN) return null;
    const mates = new Set(changes.companionsOf ? changes.companionsOf(anchor) : []);
    const signB = linked(anchor, SIGN).find((x) => mates.has(x));
    if (!signB) return null;
    const spot = (s) => { const b = linked(s, BLOCK).find((x) => mates.has(x) || x === anchor) || null; return { sign: s, block: b, safe: b ? linked(b, SAFE)[0] || null : null }; };
    const a = spot(anchor), b = spot(signB);
    const sc = [...mates].find((x) => obj(x) && obj(x).type === SCENE && linksOf(x).some((l) => l.to === signB)) || null;
    const scSpot = sc ? linked(sc, SAFE).find((x) => x !== a.safe && x !== b.safe) || null : null;
    const pa = cur(anchor).p, pb = cur(signB).p;
    return { anchor, a, b, scene: sc, spot: scSpot, pa: pa.slice(), pb: pb.slice(), gap: Math.hypot(pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]), most: Number(k.timePair.most) || 40 };
  }
  function current() {
    if (changes.readOnly || busy() || (editor.state.mode || "view") !== "view") return null;
    const sel = editor.selection ? editor.selection() : [];
    if (!sel.length) return null;
    const o = obj(sel[0]);
    if (!o || ![SIGN, BLOCK, SAFE, SCENE].includes(o.type)) return null;      // (cheap first)
    const P = pairOf(sel[0]);
    if (!P) return null;
    for (const s of sel) if (s !== P.anchor && !(changes.ownerOf && changes.ownerOf(s) === P.anchor)) return null;
    return P;
  }

  // ---- the handle and the ghost block ------------------------------------------------------------------------------------------------------------------
  const group = new THREE.Group();
  group.name = "time block handle";
  group.visible = false;
  if (scene) scene.add(group);
  const geo = { knob: new THREE.SphereGeometry(0.5, 16, 12), block: new THREE.BoxGeometry(2.5, 2.5, 2.5) };
  const knobMat = new THREE.MeshBasicMaterial({ color: COLOR, depthTest: false, transparent: true, opacity: 0.95 });
  const ghostMat = new THREE.MeshBasicMaterial({ color: COLOR, transparent: true, opacity: 0.25, depthWrite: false });
  const knob = new THREE.Mesh(geo.knob, knobMat), ghost = new THREE.Mesh(geo.block, ghostMat);
  knob.renderOrder = 999; ghost.renderOrder = 998; ghost.visible = false;
  knob.onBeforeRender = (r, s, cam) => { knob.scale.setScalar(Math.max(0.05, cam.position.distanceTo(knob.position) * 0.03)); knob.updateMatrixWorld(true); };
  group.add(knob, ghost);
  const at = new THREE.Vector3();
  let shown = null, hot = false, drag = null;      // drag: {P, id, to: [x, y, z], pill}
  function paint(P = undefined, to = null) {
    if (P === undefined) P = current();
    shown = P;
    group.visible = !!P;
    if (!P) { hot = false; return; }
    const at = to || P.pb;
    knob.position.set(at[0], at[1] + 2.5 + 0.6, at[2]);      // (over the block: its 2.5 m)
    knobMat.color.setHex(hot || drag ? HOT : COLOR);
    ghost.visible = !!to;
    if (to) { ghost.position.set(to[0], to[1] + 1.25, to[2]); ghost.rotation.set(...(cur(P.b.sign).r || [0, 0, 0])); }
  }
  function handleAt(x, y) {
    if (!shown) return false;
    const cam = editor.scene.three && editor.scene.three.camera, cv = editor.scene.three && editor.scene.three.canvas;
    if (!cam || !cv) return false;
    const b = cv.getBoundingClientRect(), v = at.copy(knob.position).project(cam);      // (no new vector per move)
    if (v.z > 1) return false;
    return Math.hypot((v.x + 1) / 2 * b.width + b.left - x, (1 - v.y) / 2 * b.height + b.top - y) < NEAR;
  }
  // the floor point under the pointer, on the level plane of the other spot, kept within `most` of the first spot, on a 0.5 m grid
  function pointAt(P, x, y) {
    const rr = reachOf(editor).rayAt(x, y);
    if (!rr || Math.abs(rr.d.y) < 1e-6) return null;
    const t = (P.pb[1] - rr.o.y) / rr.d.y;
    if (!(t > 0)) return null;
    let q = [Math.round((rr.o.x + rr.d.x * t) * 2) / 2, P.pb[1], Math.round((rr.o.z + rr.d.z * t) * 2) / 2];
    const dx = q[0] - P.pa[0], dz = q[2] - P.pa[2], d = Math.hypot(dx, dz);
    if (d < 1e-6) return null;
    const k = d > P.most ? P.most / d : d < LEAST ? LEAST / d : 1;
    if (k !== 1) q = [P.pa[0] + dx * k, P.pb[1], P.pa[2] + dz * k];
    return q.map(r3);
  }

  // ---- the move: the other spot's sign, block and safe spot by the same step, the scene and its spot by half of it; one undo step --------------------
  function moveSpot(hash, to) {
    const P = pairOf(hash);
    if (!P || changes.readOnly || !Array.isArray(to)) return false;
    const d = [to[0] - P.pb[0], to[1] - P.pb[1], to[2] - P.pb[2]];
    const far = Math.hypot(to[0] - P.pa[0], to[2] - P.pa[2]);
    if (far > P.most + 0.01 || far < LEAST - 0.01) return false;
    if (Math.hypot(...d) < 1e-6) return false;
    const by = (x, f) => { if (!x) return; const p = cur(x).p; changes.move(x, { p: [r3(p[0] + d[0] * f), r3(p[1] + d[1] * f), r3(p[2] + d[2] * f)] }); };
    changes.gesture("Time block spot", () => { by(P.b.sign, 1); by(P.b.block, 1); by(P.b.safe, 1); by(P.scene, 0.5); by(P.spot, 0.5); });
    paint();
    return true;
  }

  function startDrag(e) {
    drag = { P: shown, id: e.pointerId, to: null };
    drag.pill = modePill(changes, `Time Block · moves ${fmt(shown.gap)} m`);
    try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* (a synthetic event) */ }
    canvas.style.cursor = "grabbing";
    paint(shown, shown.pb);
  }
  function endDrag(keep) {
    const d = drag;
    if (!d) return false;
    drag = null;
    try { canvas.releasePointerCapture(d.id); } catch (x) { /* */ }
    canvas.style.cursor = "";
    if (d.pill) d.pill();
    if (keep && d.to) moveSpot(d.P.anchor, d.to);
    paint();
    return true;
  }
  const pd = (e) => {
    if (e.button !== 0 || e.target !== canvas || drag) return;
    if (!shown) paint();
    if (!shown || !handleAt(e.clientX, e.clientY)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    startDrag(e);
  };
  const pm = (e) => {
    if (drag) {
      if (e.pointerType === "mouse" && e.buttons === 0) { endDrag(false); return; }      // (let go outside the window: as it was)
      if (e.pointerId !== drag.id) return;
      e.stopImmediatePropagation();
      const q = pointAt(drag.P, e.clientX, e.clientY);
      if (q && (!drag.to || q[0] !== drag.to[0] || q[2] !== drag.to[2])) {      // (only when the grid point changes)
        drag.to = q;
        paint(drag.P, q);
        if (drag.pill) drag.pill.set(`Time Block · moves ${fmt(Math.hypot(q[0] - drag.P.pa[0], q[1] - drag.P.pa[1], q[2] - drag.P.pa[2]))} m`);
      }
      return;
    }
    if (e.buttons || !shown || e.target !== canvas) return;
    const on = handleAt(e.clientX, e.clientY);
    if (on !== hot) {
      hot = on;
      canvas.style.cursor = on ? "grab" : "";
      canvas.title = on ? "Drag to choose where the block moves" : "";
      paint();
    }
  };
  const swallowClick = (e) => { e.stopImmediatePropagation(); e.preventDefault(); };
  const pu = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    endDrag(true);
    addEventListener("click", swallowClick, { capture: true, once: true });
    setTimeout(() => removeEventListener("click", swallowClick, true), 0);
  };
  const key = (e) => { if (drag && e.key === "Escape") { e.stopImmediatePropagation(); e.preventDefault(); endDrag(false); } };
  addEventListener("pointerdown", pd, true);
  addEventListener("pointermove", pm, true);
  addEventListener("pointerup", pu, true);
  addEventListener("keydown", key, true);
  const offExit = onHoldExit(() => !!drag, () => endDrag(false));

  const offs = [];
  if (editor.on) for (const ev of ["selection:changed", "objects:changed", "layout:loaded", "mode:changed"]) offs.push(editor.on(ev, () => { if (!drag) paint(); }));
  if (changes.on) offs.push(changes.on("changes:updated", () => { if (!drag) paint(); }));
  if (properties) offs.push(properties.addSection({ id: "timeblock", label: "Time Block", order: 40,
    when: (a) => !!(a && [SIGN, BLOCK, SAFE, SCENE].includes(a.type) && pairOf(a.hash)),
    render: (host, a) => {
      const P = pairOf(a.hash);
      if (!P) return;
      host.append(h("h3.oe-props-h", "Time Block"), h("p.oe-props-lead", "The Song of Time moves the block to its other spot, and back."),
        h("div.z-field", { "data-setting": "time-gap" }, h("div.z-field-top", h("span.z-field-name", "Moves"), h("span.z-grow"), h("span.z-field-val", `${fmt(P.gap)} m`)),
          h("div.z-field-say", "Drag the handle over the other spot to choose where.")));
    } }));
  paint();

  return {
    pairOf, moveSpot, paint, handleAt,
    get handle() { return shown ? knob.position.toArray() : null; },
    get dragging() { return !!drag; },
    dispose() {
      endDrag(false);
      removeEventListener("pointerdown", pd, true); removeEventListener("pointermove", pm, true);
      removeEventListener("pointerup", pu, true); removeEventListener("keydown", key, true);
      offExit();
      for (const o of offs) { try { o(); } catch (e) { /* ignore */ } }
      if (scene) scene.remove(group);
      knobMat.dispose(); ghostMat.dispose(); geo.knob.dispose(); geo.block.dispose();
    },
  };
}

// The Fire Wall Row (a design decision, 2026-11-24: short or long rows of fire wall, sized by a drag). The Fire Temple's own fire walls are segments, each a piece of its own:
// Obj_FireTemple_FireWallTrap_A_01, 3.75 m wide (its attack box: x ±1.875, y -1 to 2.2, z ±0.3) with no links and no settings, lit by its own program
// as Link comes near (FireWallTrapParam BurnSignDistance 7: the warning flames; BurnDistance 1.8: it burns) [files]. Room 10 lines 40 of them up
// side by side along their own width, 4 m apart (e.g. (-44.5, 17.7) and (-48.5, 17.7), turned the same) [files: the room's layout].
// So a row here is that: the kit piece `tr_fire_wall_row` (its `row`: {step, most}) placed as one merged piece (the anchor and its parts, index.js
// partSpecs), every segment at a whole number of steps along the anchor's own x. Select it and:
// - drag an end handle (the orange squares) out or in: segments are added or taken away at that end, a step at a time; the other end stays put.
//   One undo step per drag; Escape, or letting go outside the window, leaves it as it was. The anchor's segment always stays (one segment at least).
// - Properties, Fire Wall tab: its length, and Shorter / Longer (a segment at the far end) for the keyboard.
// A row broken apart (Break apart) is lone segments: no handles.
//   installFireRow(editor, changes, {canvas, scene, busy, properties}) → {rowOf(hash), setCount(hash, n), handles, dragging, dispose}
import * as THREE from "three";
import { fromEuler, apply } from "./snap/magnets.js";
import { modePill } from "./pill.js";
import { h } from "./dom.js";
import { reachOf } from "./reach.js";
import { onHoldExit } from "./holdexit.js";

const NEAR = 14;      // px: a handle under the mouse
const r3 = (v) => Math.round(v * 1000) / 1000;
const fmt = (v) => String(Math.round(v * 10) / 10);

export function installFireRow(editor, changes, { canvas, scene = null, busy = () => false, properties = null } = {}) {
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  // the row's settings: the kit piece of this type that has them (the single Fire Wall Segment shares the type and comes first, so it names the type);
  // found once per type (kitPiecesOfType walks the whole kit), not kept while the kit has not come yet
  const specs = new Map();
  const rowSpec = (type) => {
    if (specs.has(type)) return specs.get(type);
    const isRow = (k) => !!(k && k.row && Number(k.row.step) > 0);
    if (!kitPiece(type)) return null;      // (no kit piece of this type at all: a map lookup, before any walk)
    let all = [];
    try { all = changes.kitPiecesOfType ? changes.kitPiecesOfType(type) : []; } catch (e) { all = []; }
    const k = all.find(isRow) || (isRow(kitPiece(type)) ? kitPiece(type) : null);
    if (k || all.length) specs.set(type, k || null);
    return k || null;
  };
  const reach = () => reachOf(editor);
  const addOf = (hash) => {
    const sh = changes.storeHash ? changes.storeHash(hash) : null;
    if (typeof sh !== "string" || !sh.startsWith("@")) return null;
    return changes.store.changes.find((c) => c.op === "add" && "@" + c.id === sh) || null;
  };

  // ---- the row a piece belongs to: {hash (the anchor), type, p, r, R, axis, step, half, most, ks: Map(k → hash), kmin, kmax, width} or null ----------
  function rowOf(hash) {
    const o = hash && editor.objects.get(hash);
    if (!o || !rowSpec(o.type)) return null;
    const anchor = (changes.ownerOf && changes.ownerOf(hash)) || hash;
    const a = editor.objects.get(anchor), add = addOf(anchor);
    // (a row is a merged piece: its anchor an add that heads its own group; a game segment, or a broken-apart one, is not)
    if (!a || !add || !add.editor || add.editor.group !== "@" + add.id || a.type !== o.type) return null;
    const k = rowSpec(a.type), step = Number(k.row.step), most = Math.max(1, Number(k.row.most) || 40), half = Number(k.row.half) || step / 2;
    const b = Array.isArray(k.bounds) ? k.bounds : [[0, -1, 0], [0, 1, 0]], y0 = Number(b[0][1]), y1 = Number(b[1][1]);      // (one segment's height: the kit's box)
    const r = (a.r || [0, 0, 0]).slice(), R = fromEuler(r), axis = apply(R, [1, 0, 0]);
    const ks = new Map([[0, anchor]]);
    for (const m of (changes.companionsOf ? changes.companionsOf(anchor) : [])) {
      const q = editor.objects.get(m);
      if (!q || q.type !== a.type) continue;
      const d = [q.p[0] - a.p[0], q.p[1] - a.p[1], q.p[2] - a.p[2]];
      const kk = Math.round((d[0] * axis[0] + d[1] * axis[1] + d[2] * axis[2]) / step);
      if (!ks.has(kk)) ks.set(kk, m);
    }
    const all = [...ks.keys()];
    const kmin = Math.min(...all), kmax = Math.max(...all);
    return { hash: anchor, type: a.type, p: a.p.slice(), r, R, axis, step, half, most, y0, y1, ks, kmin, kmax, count: ks.size, width: r3((kmax - kmin) * step + 2 * half) };
  }
  const say = (n, w) => `Fire Wall · ${n} segment${n === 1 ? "" : "s"} · ${fmt(w)} m`;

  // ---- which row: one selected (a part picks its row), in the view mode, not while placing or grabbing ----------------------------------------
  function current() {
    if (changes.readOnly || busy() || (editor.state.mode || "view") !== "view") return null;
    const sel = editor.selection ? editor.selection() : [];
    if (!sel.length) return null;
    const o = editor.objects.get(sel[0]);
    if (!o || !rowSpec(o.type)) return null;      // (cheap first: most selections are not a fire wall)
    const row = rowOf(sel[0]);
    if (!row) return null;
    for (const s of sel) if (s !== row.hash && !(changes.ownerOf && changes.ownerOf(s) === row.hash)) return null;      // (the row, and nothing else)
    return row;
  }

  // ---- the handles and the ghost segments while dragging -----------------------------------------------------------------------------------------
  const FIRE = 0xff8f55, HOT = 0xffd34d;      // (the Hazards colour, web/style.css --k-hazards)
  const group = new THREE.Group();
  group.name = "fire wall row handles";
  group.visible = false;
  if (scene) scene.add(group);
  const geo = { end: new THREE.BoxGeometry(1, 1, 1), ghost: new THREE.BoxGeometry(1, 1, 1) };
  const ghostMat = new THREE.MeshBasicMaterial({ color: FIRE, transparent: true, opacity: 0.28, depthWrite: false });
  const SPOTS = [{ id: "x+", sx: 1 }, { id: "x-", sx: -1 }];
  const meshes = SPOTS.map((sp) => {
    const m = new THREE.Mesh(geo.end, new THREE.MeshBasicMaterial({ color: FIRE, depthTest: false, transparent: true, opacity: 0.95 }));
    m.renderOrder = 999;
    m.userData.spot = sp;
    m.onBeforeRender = (r, s, cam) => {   // (the same size on screen, near or far)
      m.scale.setScalar(Math.max(0.05, cam.position.distanceTo(m.position) * 0.022));
      m.updateMatrixWorld(true);
    };
    group.add(m);
    return m;
  });
  const ghosts = [];      // (a pool, grown to the longest row dragged, reused: nothing made per pointer move)
  const ghostAt = (i) => {
    while (ghosts.length <= i) { const g = new THREE.Mesh(geo.ghost, ghostMat); g.renderOrder = 998; g.visible = false; group.add(g); ghosts.push(g); }
    return ghosts[i];
  };
  let shown = null, hot = null, drag = null;   // shown: the row; drag: {spot, row, id, lo, hi, pill}
  const endWorld = (row, k, sx) => {
    const d = k * row.step + sx * row.half;
    return [row.p[0] + row.axis[0] * d, row.p[1] + (row.y0 + row.y1) / 2, row.p[2] + row.axis[2] * d];
  };
  function paint(row = undefined, lo = null, hi = null) {
    if (row === undefined) row = current();
    shown = row;
    group.visible = !!row;
    for (const g of ghosts) g.visible = false;
    if (!row) { hot = null; return; }
    const a = lo === null ? row.kmin : lo, b = hi === null ? row.kmax : hi;
    meshes.forEach((m) => {
      const sp = m.userData.spot;
      m.position.set(...endWorld(row, sp.sx > 0 ? b : a, sp.sx));
      m.rotation.set(row.r[0] || 0, row.r[1] || 0, row.r[2] || 0);
      m.material.color.setHex(hot === sp.id || (drag && drag.spot.id === sp.id) ? HOT : FIRE);
    });
    if (lo === null) return;
    for (let k = a, i = 0; k <= b; k++, i++) {      // (while dragging: each segment the row will have, where it will stand)
      const g = ghostAt(i), d = k * row.step;
      g.position.set(row.p[0] + row.axis[0] * d, row.p[1] + row.axis[1] * d + (row.y0 + row.y1) / 2, row.p[2] + row.axis[2] * d);
      g.rotation.set(row.r[0] || 0, row.r[1] || 0, row.r[2] || 0);
      g.scale.set(2 * row.half, row.y1 - row.y0, 0.6);
      g.visible = true;
    }
  }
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

  // ---- the drag ------------------------------------------------------------------------------------------------------------------------------------
  // the pointer along the row: its distance from the anchor along the row's own x, on the level plane through the row's middle height; or null
  function alongAt(row, x, y) {
    const rr = reach().rayAt(x, y);
    const yy = row.p[1] + (row.y0 + row.y1) / 2;
    if (!rr || Math.abs(rr.d.y) < 1e-6) return null;
    const t = (yy - rr.o.y) / rr.d.y;
    if (!(t > 0)) return null;
    return (rr.o.x + rr.d.x * t - row.p[0]) * row.axis[0] + (rr.o.z + rr.d.z * t - row.p[2]) * row.axis[2];
  }
  // the row's new ends for the pointer: the dragged end moves a whole step at a time, never past the anchor, at most `most` segments
  function endsFor(d, x, y) {
    const row = d.row, l = alongAt(row, x, y);
    if (l === null) return [d.lo, d.hi];
    if (d.spot.sx > 0) return [row.kmin, Math.min(row.kmin + row.most - 1, Math.max(0, Math.round((l - row.half) / row.step)))];
    return [Math.max(row.kmax - row.most + 1, Math.min(0, Math.round((l + row.half) / row.step))), row.kmax];
  }
  function startDrag(spot, e) {
    const row = shown;
    drag = { spot, row, id: e.pointerId, lo: row.kmin, hi: row.kmax };
    drag.pill = modePill(changes, say(row.count, row.width));
    try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* (a synthetic event) */ }
    canvas.style.cursor = "grabbing";
    paint(row, drag.lo, drag.hi);
  }
  function endDrag(keep) {
    const d = drag;
    if (!d) return false;
    drag = null;
    try { canvas.releasePointerCapture(d.id); } catch (x) { /* */ }
    canvas.style.cursor = "";
    if (d.pill) d.pill();
    if (keep && (d.lo !== d.row.kmin || d.hi !== d.row.kmax)) setEnds(d.row, d.lo, d.hi);
    paint();
    return true;
  }
  // the row from k = lo to hi: the missing segments added (turned as the anchor, its parts), the ones outside taken away; one undo step
  function setEnds(row, lo, hi) {
    if (changes.readOnly || lo > 0 || hi < 0 || hi - lo + 1 > row.most) return false;
    const out = changes.gesture("Fire wall length", () => {
      for (let k = lo; k <= hi; k++) {
        if (row.ks.has(k)) continue;
        const d = k * row.step;
        const p = [r3(row.p[0] + row.axis[0] * d), r3(row.p[1] + row.axis[1] * d), r3(row.p[2] + row.axis[2] * d)];
        if (!changes.add({ type: row.type, p, r: row.r.slice(), dynamic: {}, replace_dynamic: true, group: row.hash }, { alone: true })) return false;
      }
      for (const [k, hash] of row.ks) if (k !== 0 && (k < lo || k > hi)) changes.remove(hash);
      return true;
    });
    return out !== false;
  }
  // (Properties, tests) the row at n segments: added or taken away at its far (+x) end, the anchor's side kept
  function setCount(hash, n) {
    const row = rowOf(hash);
    if (!row) return false;
    n = Math.max(1, Math.min(row.most, Math.round(Number(n))));
    if (!(n > 0) || n === row.count && row.kmax - row.kmin + 1 === n) return false;
    let lo = row.kmin, hi = lo + n - 1;      // (from the -x end: the far end grows or shrinks)
    if (hi < 0) { hi = 0; lo = 1 - n; }      // (never past the anchor's own segment)
    const ok = setEnds(row, lo, hi);
    paint();
    return ok;
  }

  const pd = (e) => {
    if (e.button !== 0 || e.target !== canvas || drag) return;
    if (!shown) paint();
    if (!shown) return;
    const sp = handleAt(e.clientX, e.clientY);
    if (!sp) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    startDrag(sp, e);
  };
  const pm = (e) => {
    if (drag) {
      if (e.pointerType === "mouse" && e.buttons === 0) { endDrag(false); return; }      // (let go outside the window: as it was; onHoldExit's own move comes after this one)
      if (e.pointerId !== drag.id) return;
      e.stopImmediatePropagation();
      try {
        const [lo, hi] = endsFor(drag, e.clientX, e.clientY);
        if (lo !== drag.lo || hi !== drag.hi) {      // (only when a segment comes or goes: no work on the moves between)
          drag.lo = lo; drag.hi = hi;
          paint(drag.row, lo, hi);
          if (drag.pill) drag.pill.set(say(hi - lo + 1, (hi - lo) * drag.row.step + 2 * drag.row.half));
        }
      } catch (err) { console.error("fire wall row: handle", err); endDrag(false); }
      return;
    }
    if (e.buttons || !shown || e.target !== canvas) return;
    const sp = handleAt(e.clientX, e.clientY), id = sp ? sp.id : null;
    if (id !== hot) {
      hot = id;
      canvas.style.cursor = sp ? "ew-resize" : "";
      canvas.title = sp ? "Drag to make the fire wall longer or shorter" : "";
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
  // (window, capture: before the camera, the grab and the picking)
  addEventListener("pointerdown", pd, true);
  addEventListener("pointermove", pm, true);
  addEventListener("pointerup", pu, true);
  addEventListener("keydown", key, true);
  const offExit = onHoldExit(() => !!drag, () => endDrag(false));

  const offs = [];
  if (editor.on) for (const ev of ["selection:changed", "objects:changed", "layout:loaded", "mode:changed"]) offs.push(editor.on(ev, () => { if (!drag) paint(); }));
  if (changes.on) offs.push(changes.on("changes:updated", () => { if (!drag) paint(); }));
  // the Fire Wall tab: its length, and a segment more or less for the keyboard
  if (properties) offs.push(properties.addSection({ id: "firerow", label: "Fire Wall", order: 40,
    when: (a) => !!(a && rowSpec(a.type) && rowOf(a.hash)),
    render: (host, a, ctx) => {
      const row = rowOf(a.hash);
      if (!row) return;
      const ro = !!changes.readOnly || !!ctx.readOnly;
      const by = (dn) => { const now = rowOf(a.hash); if (now) setCount(now.hash, now.count + dn); ctx.rerender(); };      // (the length when pressed: a double press is two segments)
      host.append(h("h3.oe-props-h", "Fire Wall"), h("p.oe-props-lead", "Flares up as Link comes near."),
        h("div.z-field", { "data-setting": "fire-length" }, h("div.z-field-top", h("span.z-field-name", "Length"), h("span.z-grow"),
          h("span.z-field-val", `${row.count} segment${row.count === 1 ? "" : "s"} · ${fmt(row.width)} m`)),
        h("div.z-field-say", "Drag the orange end handles."),
        h("div.z-field-sub",
          h("button.z-btn.sm.quiet", { type: "button", "data-act": "shorter", disabled: ro || row.count <= 1, onclick: () => by(-1) }, "Shorter"),
          h("button.z-btn.sm.quiet", { type: "button", "data-act": "longer", disabled: ro || row.count >= row.most, onclick: () => by(1) }, "Longer"))));
    } }));
  paint();

  return {
    rowOf, setCount, paint, handleAt,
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
      ghostMat.dispose();
      for (const g of Object.values(geo)) g.dispose();
    },
  };
}

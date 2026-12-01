// Make a piece (MAKER.md section 17): a room, or anything in a box, becomes one piece of
// "My pieces" that places, moves and turns as one.
// - Right-click the ground (Maker) → "Piece from box…": a left drag on the ground draws the box (the mouse
//   wheel makes it taller or lower; Esc stops). Or right-click in a dungeon room → "Make a piece from this room…": the
//   box around every piece of that room (the game's room index, DefaultDungeonRoomIndex) and a little more.
// - A dialog: the name, the box in the game's coordinates (typed numbers work too), how many game pieces are inside;
//   Make → the server's POST /api/capture {area, set, min, max, name} (kit/mine/<id>.json), then the kit reloads and the
//   piece is in the palette's "My pieces". The server's `linksNote` says what wiring is not carried (switches inside).
// - Placed, a captured piece is a merged piece (index.js partSpecs / anchorOf): every part at its exact place, turn and
//   size; it moves, turns, duplicates and deletes as one; right-click → "Break apart" (changes.breakApart).
//   installMakePiece(editor, changes, {canvas, scene, input, addMenuItem, addGroundItem})
//     → {boxMode(), fromRoom(at | hash), roomAt(at), ask({min, max, name?}), active, dispose}
import * as THREE from "three";
import { h, dialog } from "./dom.js";
import { modePill } from "./pill.js";
import { reachOf } from "./reach.js";

const TALL = 8;    // m: the box's height above the ground dragged on, at first (the wheel: ±1 m)
const PAD = 3;     // m: around a room's pieces (its walls and floor stand beyond them)
const MAX_SIDE = 300;   // m (the server's limit: a room, not an area)
const r2 = (v) => Math.round(v * 100) / 100;
const roomIndex = (a) => { const d = a && a.raw && a.raw.Dynamic; return d && typeof d.DefaultDungeonRoomIndex === "number" ? d.DefaultDungeonRoomIndex : null; };

export function installMakePiece(editor, changes, { canvas, scene, input = changes.input, addMenuItem = null, addGroundItem = null } = {}) {
  const toast = (m, k = "info", o) => editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : console.log(m);
  const original = (a) => !!a && !a.added && !(a.hash && String(a.hash).startsWith("@")) && !(editor.objects.original && !editor.objects.original(a.hash));
  const gamePieces = () => (editor.objects.all ? editor.objects.all() : []).filter((a) => original(a) && Array.isArray(a.p));
  const inside = (p, b) => [0, 1, 2].every((i) => p[i] >= b.min[i] && p[i] <= b.max[i]);
  const countIn = (b) => gamePieces().filter((a) => inside(a.p, b)).length;
  // the ground under a point of the view, as far as it is (a room may be bigger than placing's 30 m), else within reach
  function groundPt(x, y) {
    try { const g = editor.scene.groundAt && editor.scene.groundAt(x, y); if (g && g.point) return { point: g.point.slice(), hash: g.hash || null }; } catch (e) { /* (reach) */ }
    const g = reachOf(editor).ground(x, y);
    return g ? { point: g.point.slice(), hash: null } : null;
  }

  // ---- the box drawn while dragging ----------------------------------------------------------------------------------
  const line = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1)),
    new THREE.LineBasicMaterial({ color: 0xffd34d, depthTest: false, transparent: true, opacity: 0.95 }));
  line.name = "tool capture box";
  line.renderOrder = 999;
  line.visible = false;
  if (scene) scene.add(line);
  function showBox(b) {
    if (!b) { line.visible = false; return; }
    line.position.set((b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2);
    line.scale.set(Math.max(0.05, b.max[0] - b.min[0]), Math.max(0.05, b.max[1] - b.min[1]), Math.max(0.05, b.max[2] - b.min[2]));
    line.visible = true;
  }

  // ---- box mode ---------------------------------------------------------------------------------------------------------
  let mode = null;   // {a, b, tall, pill, id, was}
  const boxOf = (m) => {
    if (!m || !m.a || !m.b) return null;
    const lo = [Math.min(m.a[0], m.b[0]), Math.min(m.a[1], m.b[1]) - 1, Math.min(m.a[2], m.b[2])];
    const hi = [Math.max(m.a[0], m.b[0]), Math.max(m.a[1], m.b[1]) + m.tall, Math.max(m.a[2], m.b[2])];
    return { min: lo.map(r2), max: hi.map(r2) };
  };
  function paintPill() {
    if (!mode) return;
    const b = boxOf(mode);
    mode.pill.set(b ? `${r2(b.max[0] - b.min[0])} × ${r2(b.max[2] - b.min[2])} m, ${r2(b.max[1] - b.min[1])} m tall · ${countIn(b)} objects`
      : "Drag a box on the ground");
  }
  function boxMode() {
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    stop();
    if (changes.snap && changes.snap.placer && changes.snap.placer.cancel) changes.snap.placer.cancel();
    mode = { a: null, b: null, tall: TALL, id: null, was: editor.state.mode || "view" };
    mode.pill = modePill(changes, "", [{ label: "Stop (Esc)", onclick: () => stop() }]);
    paintPill();
    if (editor.setMode) editor.setMode("capture");   // (the viewer: no look and no select while not "view")
    return true;
  }
  function stop() {
    const m = mode;
    if (!m) return;
    mode = null;
    showBox(null);
    try { if (m.id !== null) canvas.releasePointerCapture(m.id); } catch (e) { /* (not captured) */ }
    m.pill();
    if (editor.setMode && editor.state.mode === "capture") editor.setMode("view");
  }
  const pd = (e) => {
    if (!mode || e.button !== 0) return;
    const g = groundPt(e.clientX, e.clientY);
    if (!g) { toast("No ground there.", "info", { ms: 2000 }); return; }
    mode.a = g.point; mode.b = g.point; mode.id = e.pointerId;
    e.preventDefault(); e.stopPropagation();
    try { canvas.setPointerCapture(e.pointerId); } catch (x) { /* (a synthetic event) */ }
    showBox(boxOf(mode)); paintPill();
  };
  const pm = (e) => {
    if (!mode || !mode.a || mode.id !== e.pointerId) return;
    const g = groundPt(e.clientX, e.clientY);
    if (g) { mode.b = g.point; showBox(boxOf(mode)); paintPill(); }
  };
  const pu = (e) => {
    if (!mode || !mode.a || mode.id !== e.pointerId) return;
    pm(e);
    const b = boxOf(mode);
    mode.a = mode.b = null; mode.id = null;
    if (!b || b.max[0] - b.min[0] < 0.5 || b.max[2] - b.min[2] < 0.5) { showBox(null); paintPill(); return; }   // (a click: drag a box)
    stop();
    showBox(b);
    ask({ ...b });
  };
  // (move and up on the window: a release off the view, or where capture did not take, still ends the box)
  if (canvas) { canvas.addEventListener("pointerdown", pd, true); addEventListener("pointermove", pm); addEventListener("pointerup", pu); }
  const tallBy = (d) => () => { if (!mode) return false; mode.tall = Math.max(1, Math.min(60, mode.tall + d)); showBox(boxOf(mode)); paintPill(); return true; };
  const offActs = input ? [
    input.on("raise", tallBy(1), { priority: 60 }),
    input.on("lower", tallBy(-1), { priority: 60 }),
    input.on("spinLeft", tallBy(1), { priority: 60 }),    // (a box has no facing: the plain wheel makes it taller too)
    input.on("spinRight", tallBy(-1), { priority: 60 }),
    input.on("cancel", () => { if (!mode) return false; stop(); return true; }, { priority: 60 }),
  ] : [];

  // ---- a room ------------------------------------------------------------------------------------------------------------
  // the room at a point of the view (or of a piece): {room, min, max, count} or null where the area has no rooms
  function roomAt(at) {
    const all = gamePieces(), roomed = all.filter((a) => roomIndex(a) !== null);
    if (!roomed.length) return null;
    let room = null;
    if (typeof at === "string") { room = roomIndex(editor.objects.get(at)); at = null; }
    let p = null;
    if (room === null && at) {
      const g = groundPt(at.x, at.y);
      if (!g) return null;
      p = g.point;
      if (g.hash) room = roomIndex(editor.objects.get(g.hash));
      if (room === null) {   // (the floor and walls have no room index: the nearest piece that has one, close by)
        let best = null, bd = 25;
        for (const a of roomed) { const d = Math.hypot(a.p[0] - p[0], a.p[1] - p[1], a.p[2] - p[2]); if (d < bd) { bd = d; best = a; } }
        room = best ? roomIndex(best) : null;
      }
    }
    if (room === null) return null;
    const mem = roomed.filter((a) => roomIndex(a) === room);
    const min = [0, 1, 2].map((i) => Math.min(...mem.map((a) => a.p[i])) - (i === 1 ? 2 : PAD));
    const max = [0, 1, 2].map((i) => Math.max(...mem.map((a) => a.p[i])) + (i === 1 ? 6 : PAD));
    const b = { room, min: min.map(r2), max: max.map(r2) };
    b.count = countIn(b);
    return b;
  }
  function fromRoom(at) {
    const b = roomAt(at);
    if (!b) { toast("No room here: drag a box instead.", "info", { ms: 3500 }); return false; }
    showBox(b);
    ask({ min: b.min, max: b.max, name: `${editor.state.area || "Room"} room ${b.room}` });
    return true;
  }

  // ---- the dialog: name, box, Make ------------------------------------------------------------------------------------
  let asking = null;
  function ask({ min, max, name = "" }) {
    if (asking) asking.close("again");
    const area = editor.state.area, set = editor.state.set;
    if (!area) { toast("Open an area first.", "warn"); showBox(null); return null; }
    const nameIn = h("input.oe-input", { type: "text", maxlength: "40", value: name || `${area} object`, "aria-label": "Name", placeholder: "Name" });
    const num = (v, label) => h("input.oe-input.oe-num", { type: "number", step: "0.5", value: String(r2(v)), "aria-label": label });
    const lo = min.map((v, i) => num(v, `From ${"xyz"[i]}`)), hi = max.map((v, i) => num(v, `To ${"xyz"[i]}`));
    const count = h("div.oe-muted"), err = h("div.oe-warn", { hidden: true });
    const box = () => ({ min: lo.map((x) => Number(x.value)), max: hi.map((x) => Number(x.value)) });
    const recount = () => {
      const b = box();
      if (![...b.min, ...b.max].every(Number.isFinite)) { count.textContent = "Type numbers for the box."; return; }
      showBox(b);
      const n = countIn(b);
      count.textContent = `${n} game object${n === 1 ? "" : "s"} inside`;
    };
    for (const x of [...lo, ...hi]) x.addEventListener("input", recount);
    recount();
    const row = (label, ins) => h("div.oe-mp-row", h("span.oe-mp-label", label), ...ins);
    const body = h("div.oe-makepiece",
      h("p", "Game objects inside become one object."),
      h("label.oe-mp-row", h("span.oe-mp-label", "Name"), nameIn),
      row("From", lo), row("To", hi), count, err);
    const make = async () => {
      const b = box(), nm = nameIn.value.trim();
      const bad = !nm ? "Give it a name." : ![...b.min, ...b.max].every(Number.isFinite) ? "Type numbers for the box."
        : [0, 1, 2].some((i) => b.min[i] >= b.max[i]) ? "Each \"To\" must be more than its \"From\"."
          : [0, 1, 2].some((i) => b.max[i] - b.min[i] > MAX_SIDE) ? `At most ${MAX_SIDE} m on a side.` : null;
      if (bad) { err.textContent = bad; err.hidden = false; return false; }
      err.hidden = true;
      let r;
      try { r = await editor.api.post("/api/capture", { area, set, min: b.min, max: b.max, name: nm }); }
      catch (e) { err.textContent = e.status === 404 && e.code !== "empty" ? `The server can't make objects yet: ${e.message}` : e.message; err.hidden = false; return false; }
      made(r);
      return true;
    };
    asking = dialog({ title: "Make an object", body, buttons: [{ label: "Cancel" }, { label: "Make", primary: true, onclick: make }],
      onClose: () => { asking = null; showBox(null); } });
    nameIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); make().then((ok) => { if (ok && asking) asking.close("made"); }); } });
    setTimeout(() => { try { nameIn.focus(); nameIn.select(); } catch (e) { /* ignore */ } }, 0);
    return asking;
  }
  async function made(r) {
    const piece = r && r.piece, s = (r && r.summary) || {};
    if (!piece) { toast("The server answered without an object.", "error"); return; }
    const n = s.count || (piece.captured && piece.captured.count) || (piece.parts ? piece.parts.length + 1 : 1);
    const note = s.linksNote || piece.linksNote || "";
    toast(`Made “${piece.name}”: ${n} game objects, in My objects.${note && !/^Nothing inside/.test(note) ? " " + note : ""}`, note && !/^Nothing inside/.test(note) ? "warn" : "info", { ms: 9000 });
    try {
      if (changes.snap && changes.snap.placer && changes.snap.placer.reloadKit) await changes.snap.placer.reloadKit();
      else if (editor.maker && editor.maker.loadKit) await editor.maker.loadKit(true);
    } catch (e) { toast(`The kit did not reload: ${e.message}`, "warn"); }
    if (editor.emit) editor.emit("lanec:piece-made", { piece });
  }

  // ---- menu items ---------------------------------------------------------------------------------------------------------
  const offs = [];
  if (addGroundItem) {
    offs.push(addGroundItem({ id: "make-room", label: (at) => { const b = roomAt(at); return b ? `Object from room ${b.room}…` : null; }, run: (at) => fromRoom(at) }));
    offs.push(addGroundItem({ id: "make-box", label: "Object from box…", run: () => boxMode() }));
  }
  if (addMenuItem) {
    offs.push(addMenuItem({ id: "make-room", label: (objs) => `Object from room ${roomIndex(objs[0])}…`,
      when: (objs) => objs.length === 1 && original(objs[0]) && roomIndex(objs[0]) !== null, run: ([hh]) => fromRoom(hh) }));
    offs.push(addMenuItem({ id: "break-apart", quick: true, label: (objs) => { const g = changes.groupOf && changes.groupOf(objs[0].hash); return `Break apart (${g ? changes.companionsOf(g).length + 1 : 0} objects)`; },
      when: (objs) => objs.length === 1 && !!(changes.groupOf && changes.groupOf(objs[0].hash)),
      // (in Properties: a fold of the pieces it is made of, with Break Apart inside it: a design decision, 2026-11-18, as a button that looked like a list was clicked to see the pieces and broke them apart)
      list: (objs) => { const g = changes.groupOf(objs[0].hash); return g ? [g, ...changes.companionsOf(g)] : []; }, listLabel: "Objects", action: "Break Apart",
      run: ([hh]) => {
        const free = changes.breakApart(hh);
        if (free) { toast(`Broken apart: ${free.length} objects.`, "info", { ms: 3500 }); editor.select([hh]); }
      } }));
  }

  return {
    boxMode, fromRoom, roomAt, ask, stop,
    get active() { return !!mode; },
    get box() { return line.visible ? { p: line.position.toArray(), s: line.scale.toArray() } : null; },
    _pointer: { pd, pm, pu },
    dispose() {
      stop();
      if (asking) asking.close("dispose");
      for (const o of [...offs, ...offActs]) { try { o(); } catch (e) { /* ignore */ } }
      if (canvas) { canvas.removeEventListener("pointerdown", pd, true); removeEventListener("pointermove", pm); removeEventListener("pointerup", pu); }
      if (scene) scene.remove(line);
      line.geometry.dispose(); line.material.dispose();
    },
  };
}

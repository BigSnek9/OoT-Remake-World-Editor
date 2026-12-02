// THE STUDIO (a design decision, 2026-11-19): a tab of its own where any tile is dragged into a 3D space and any number of pieces are lined up
// precisely, with zoom and helpers to get surfaces pixel perfect. Magnets go anywhere on the objects and two are linked by pairing them by hand:
// the objects, turned as they are, then line their magnets up. Each object's exact turn and size numbers, snap step sliders and typed
// co-ordinates give precise edits. Saved as a tile (My objects); its look and handling reworked, 2026-11-23.
//
// A page over the 3D view, as Models is (one page at a time), with its own canvas and renderer, made when it opens and let go when it closes: nothing
// of the level is drawn in it and nothing in the level changes. The Objects menu stays beside it: an object dragged in (or clicked) lands in the
// Studio while it is open (the maker's placer then, maker/api.js attach; the editor's own placer is put back on close).
//   - The head: the tile's name ("Untitled" before its first save) and a dot while the bench differs from what was saved (studio.saved: its id,
//     name and a hash of the bench), how many objects, Undo / Redo, Open (the tiles made here; a bin on each, asked in the app's dialog), Save As
//     (a name another tile has, any case, is said and the button reads Replace: the same name is the same tile, oot/capture.py studio_piece) and
//     Save (over the opened tile; Ctrl+S, the user's key). Clear and Open take the bench at once, said with Undo in the notice.
//   - The strip: Move, Turn, Size | Magnet, Pair. Over the view: 3D / Top / Front / Side, Fly / Orbit, Frame; the pairing steps in a banner
//     (Esc: a step back); a card while the bench is empty.
//   - The side, its sections folding (kept, studio.folds): Bench (a row per object, kept by id: click, Ctrl+click, Shift+click, double-click
//     frames, arrows), Object (place, turn in degrees in the game's Z-Y-X order, size: typed (a comma is a point; words go back), up and down
//     arrows step by Snap (Shift: a tenth), Esc puts back; the axis letter dragged left or right changes it, one undo step, Esc while dragging
//     puts it back; Even sizes keeps X Y Z together, studio.sizeLock; Reset turn, Reset size, To floor), Magnets, Pairs (Stays / Moves cards,
//     how far apart, Align, Unpair), Snap (the switch is the user's snap key; steps typed or from a list) and Gap (two picked: the gap between
//     their boxes on each axis, minus where they overlap, drawn in the view where they are apart).
//   - The mouse: what is under it lit with its row (a panel row lights its object); a right click opens a menu for the magnet, the object or the
//     empty space there (Pair from Here, Magnet Here, Frame, Pick Up, Copy, Paste, Duplicate, Remove ...). The status bar says the keys for what
//     is going on (hint(), read by maker/status.js while the Studio is open).
//   - What is on the bench is kept per browser (studio.bench) as well as in saved tiles.
// Performance: drawn only when something changed (no frame loop); one geometry per type and one material per picture, shared; magnets share one
// geometry and material; the mouse is read at most once a frame and its ray tries the nearest objects first; the panel's rows and cards are kept
// and filled in place (1,000 objects, 500 pairs: a pick 1.6 ms, a hover 2.0 ms, a drag frame 0.3 ms); everything is disposed on close.
//   installStudio(editor, changes) -> {open(), close(), toggle(), isOpen, add(pieceId, p?), bench, select(ids), setField, addMagnet, pair, align,
//     unpair, undo, redo, view(name), save(), saveAs(), menuAt({x, y}), hint(), dispose() ...} (the list at the end of the file)
import * as THREE from "three";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { h } from "./dom.js";
import { local } from "../state.js";
import { maker } from "../maker/api.js";
import * as keymap from "../keymap.js";
import { api, fetchBig } from "../api.js";
import { dialog } from "./dom.js";
import { createInput } from "./input.js";
import { rightLook } from "../rightlook.js";
import { helpMark } from "../tips.js";
import { openMenu, closeMenu } from "../ui.js";
import { refreshStatus as statusPaint } from "../maker/status.js";
// (models.js and materials.js are loaded when the Studio first opens: they take the editor's renderer, core.js, which a page without the editor's
// canvas (the tests) has not got, and the editor need not load them for a page not opened)
let lib = null, libLoad = null;
const loadLib = () => libLoad || (libLoad = Promise.all([import("../models.js"), import("../materials.js")]).then(([m, t]) => (lib = { ...m, ...t })));

const KEY = "studio.bench";
const SNAPKEY = "studio.snap";
const CAMKEY = "studio.cam";
const SAVEDKEY = "studio.saved";      // (the tile the bench was saved as or opened from: {id, name, tab, sig})
const FOLDKEY = "studio.folds";       // (the side panel's sections folded shut: {key: false})
const LOCKKEY = "studio.sizeLock";    // (Size kept even on all three axes)
const LOOK = 0.0025;      // radians per pixel of a look (camera.js LOOK)
const FLY = ["flyForward", "flyBack", "flyLeft", "flyRight", "flyUp", "flyDown"];
const DEG = Math.PI / 180;
const r6 = (v) => Math.round(v * 1e6) / 1e6;
const UNDO_MAX = 100;
const MAG_R = 0.06;       // m: a magnet's ball
const CORNER_PX = 16;     // px: Corners on, a face's corner this near the mouse is taken
const ORDER = "ZYX";      // (the game's turn order, as the editor's matrixOf)
// the editor's own steps, the same controls as the main editor, unchanged (a design decision, 2026-11-19):
// Alt+wheel 1° a notch, 0.1° fine, a part of a notch a part of that (grab.js WHEEL_DEG / WHEEL_FINE, the action's notch); Q / E the Maker turn step, 90° when none is picked (tools.js turnSelected);
// raise the Maker's height step, 0.25 m, a quarter of it fine. A wheel's turns are written once it rests (grab.js WHEEL_REST_MS): one undo step
const WHEEL_DEG = 1, WHEEL_FINE = 0.1, WHEEL_REST_MS = 350;
const wheelDeg = (d) => (d.precise ? WHEEL_FINE : WHEEL_DEG) * (Number.isFinite(d.notch) ? d.notch : 1);
const ONE = new THREE.Vector3(1, 1, 1);
// the axes' colours, as the gizmo's arrows and the editor's turn menu (edit.css .oe-rot-x / y / z): X red, Y green, Z blue
const AXIS_HEX = ["#ff7a7a", "#6fd38f", "#6fa8ff"];
const AXIS_RGB = AXIS_HEX.map((c) => new THREE.Color(c).toArray());
const settingsOf = () => (maker && maker.settings) || {};

// the tools' icons (16 px, drawn with the line colour)
const icon = (d) => `<svg viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const TOOL_ICONS = {
  move: icon('<path d="M8 1.6v12.8M1.6 8h12.8M8 1.6 6.2 3.4M8 1.6l1.8 1.8M8 14.4l-1.8-1.8M8 14.4l1.8-1.8M1.6 8l1.8-1.8M1.6 8l1.8 1.8M14.4 8l-1.8-1.8M14.4 8l-1.8 1.8"/>'),
  turn: icon('<path d="M13.2 8.6A5.3 5.3 0 1 1 11.6 4"/><path d="M12 1.4V4.4H9"/>'),
  size: icon('<rect x="1.8" y="7.2" width="7" height="7" rx=".6"/><path d="M8.2 7.8 14 2M10 2h4v4"/>'),
  // (a horseshoe magnet: its two poles at the top)
  magnet: icon('<path d="M3.2 2v6.2a4.8 4.8 0 0 0 9.6 0V2"/><path d="M6.4 2v6.2a1.6 1.6 0 0 0 3.2 0V2"/><path d="M3.2 2h3.2M9.6 2h3.2M3.2 4.8h3.2M9.6 4.8h3.2"/>'),
  pair: icon('<path d="M6.2 9.8l3.6-3.6"/><path d="M7.4 4.4l1.3-1.3a2.6 2.6 0 0 1 3.7 3.7L11.1 8.1M8.6 11.6l-1.3 1.3a2.6 2.6 0 0 1-3.7-3.7L4.9 7.9"/>'),
};
// the page's other icons (16 px, the same line): the Studio's own (tabs.js studiobtn), undo, redo, frame, the floor, a reset, the size lock, align
const ICONS = {
  studio: icon('<rect x="1.6" y="7.4" width="6.4" height="6.4" rx=".7"/><rect x="8" y="2.2" width="6.4" height="6.4" rx=".7"/><path d="M8 9.6v1.6M6.4 7.4h1.6"/>'),
  undo: icon('<path d="M5.2 3.2 2.2 6.2l3 3"/><path d="M2.4 6.2h7a4 4 0 0 1 0 8H7.2"/>'),
  redo: icon('<path d="m10.8 3.2 3 3-3 3"/><path d="M13.6 6.2h-7a4 4 0 0 0 0 8h2.2"/>'),
  frame: icon('<path d="M1.8 5.2V1.8h3.4M10.8 1.8h3.4v3.4M14.2 10.8v3.4h-3.4M5.2 14.2H1.8v-3.4"/><circle cx="8" cy="8" r="1.8"/>'),
  floor: icon('<path d="M8 1.8v8.4M5 7.4l3 3 3-3"/><path d="M1.8 13.6h12.4"/>'),
  reset: icon('<path d="M2.6 8a5.4 5.4 0 1 0 1.6-3.8"/><path d="M4 1.6v2.8h2.8"/>'),
  lock: icon('<rect x="3.4" y="7.2" width="9.2" height="6.8" rx="1"/><path d="M5.4 7.2V5a2.6 2.6 0 0 1 5.2 0v2.2"/>'),
  unlock: icon('<rect x="3.4" y="7.2" width="9.2" height="6.8" rx="1"/><path d="M5.4 7.2V5a2.6 2.6 0 0 1 5-1"/>'),
  align: icon('<circle cx="4.4" cy="8" r="2.2"/><circle cx="11.6" cy="8" r="2.2"/><path d="M6.6 8h2.8"/>'),
  trash: icon('<path d="M2.6 4.2h10.8M6.2 4.2V2.6h3.6v1.6M4 4.2l.7 9.2h6.6l.7-9.2"/>'),
  chev: '<svg viewBox="0 0 10 10" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M2 3.5l3 3 3-3"/></svg>',
};
const svgSpan = (markup, cls = "std-i") => { const s = document.createElement("span"); s.className = cls; s.innerHTML = markup; return s; };
// a magnet's face, as the views name them (Front looks from +z, Side from +x): the biggest part of its direction, on the object as it stands
export function faceOf(n) {
  const a = [0, 1, 2].map((i) => Math.abs(Number(n && n[i]) || 0));
  const i = a[1] >= a[0] && a[1] >= a[2] ? 1 : a[0] >= a[2] ? 0 : 2;
  const s = (Number(n && n[i]) || 0) >= 0;
  return i === 1 ? (s ? "Top" : "Bottom") : i === 0 ? (s ? "Right" : "Left") : (s ? "Front" : "Back");
}
// a length for people: 1 cm and over in cm with one place, under it in mm
export const cm = (m) => { const a = Math.abs(m); return a >= 0.01 ? `${(a * 100).toFixed(1)} cm` : `${(a * 1000).toFixed(1)} mm`; };
// (a short sum of a text: the bench's state, to tell whether it changed since it was saved)
function hashOf(s) { let x = 2166136261; for (let i = 0; i < s.length; i++) { x ^= s.charCodeAt(i); x = Math.imul(x, 16777619); } return (x >>> 0).toString(36) + "." + s.length.toString(36); }

// ---- the sums (exported for the tests) ------------------------------------------------------------------------------------------------------
// a piece's matrix from {p, r (radians), s}
export function matrixOf(it, m = new THREE.Matrix4()) {
  return m.compose(new THREE.Vector3(...it.p), new THREE.Quaternion().setFromEuler(new THREE.Euler(it.r[0], it.r[1], it.r[2], ORDER)), new THREE.Vector3(...it.s));
}
// a magnet's place in the world: [x, y, z]
export function magnetWorld(it, mag) { return new THREE.Vector3(...mag.p).applyMatrix4(matrixOf(it)).toArray(); }
// where piece b goes so its magnet mb sits on piece a's magnet ma, b turned as it is: b's new place [x, y, z]
export function alignedPlace(a, ma, b, mb) {
  const wa = magnetWorld(a, ma), wb = magnetWorld(b, mb);
  return [0, 1, 2].map((i) => r6(b.p[i] + wa[i] - wb[i]));
}
// the gap between two boxes ({min, max} arrays) on each axis: over 0 apart, under 0 overlapping
export function gapOf(A, B) { return [0, 1, 2].map((i) => r6(Math.max(B.min[i] - A.max[i], A.min[i] - B.max[i]))); }

// ---- the page --------------------------------------------------------------------------------------------------------------------------------
export function installStudio(editor, changes) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : console.log(m));
  const viewEl = () => document.getElementById("view") || document.body;
  const offs = [];
  let stage = null, ui = null, railBtn = null;
  let three = null;      // {renderer, scene, persp, ortho, cam, gizmo, ...}: made on open, let go on close
  const isOpen = () => !!(stage && !stage.hidden);

  // the bench: {items: [{id, kit, type, name, p, r, s, magnets: [{id, p, n}]}], pairs: [{a: [item, mag], b: [item, mag]}], next}
  let bench = clean(local.get(KEY, null));
  let sel = [];          // (item ids, the first is the gizmo's)
  let selMag = null;     // [item id, magnet id]
  let mode = "move";     // move | turn | size | magnet | pair
  let pairFirst = null;  // [item, mag] while pairing
  let corners = true;
  let camMode = local.get(CAMKEY, "fly") === "orbit" ? "orbit" : "fly";      // (the usual free camera; Orbit one click away)
  const snap = { move: 0.1, turn: 15, size: 0.1, ...(local.get(SNAPKEY, {}) || {}) };
  const undoList = [], redoList = [];
  // the tile the bench was saved as or opened from, and the bench's sum then (the head's name and its unsaved dot); kept per browser with the bench
  const savedOk = (s) => (s && typeof s.id === "string" && typeof s.name === "string" ? { id: s.id, name: s.name, tab: String(s.tab || "structures"), sig: String(s.sig || "") } : null);
  let savedAs = savedOk(local.get(SAVEDKEY, null));
  let rev = 0, sigRev = -1, sigNow = "";      // (rev: bumped on every bench change; the sum is taken again only when it moved)
  let sizeLock = !!local.get(LOCKKEY, false);
  const folds = { ...(local.get(FOLDKEY, {}) || {}) };
  const sigOf = () => hashOf(JSON.stringify([bench.items, bench.pairs]));
  function benchSig() { if (sigRev !== rev) { sigNow = sigOf(); sigRev = rev; } return sigNow; }
  function setSaved(s) { savedAs = savedOk(s); local.set(SAVEDKEY, savedAs); }
  const dirty = () => (savedAs ? benchSig() !== savedAs.sig : bench.items.length > 0);
  function clean(b) {
    const out = { items: [], pairs: [], next: 1 };
    if (!b || !Array.isArray(b.items)) return out;
    const n3 = (v, d) => (Array.isArray(v) && v.length === 3 && v.every(Number.isFinite) ? v.slice() : d.slice());
    for (const it of b.items) {
      if (!it || typeof it.type !== "string" || typeof it.id !== "string") continue;
      out.items.push({ id: it.id, kit: it.kit || null, type: it.type, name: String(it.name || it.type), p: n3(it.p, [0, 0, 0]), r: n3(it.r, [0, 0, 0]), s: n3(it.s, [1, 1, 1]),
        magnets: (Array.isArray(it.magnets) ? it.magnets : []).filter((m) => m && typeof m.id === "string").map((m) => ({ id: m.id, p: n3(m.p, [0, 0, 0]), n: n3(m.n, [0, 1, 0]) })) });
    }
    const has = (ref) => Array.isArray(ref) && out.items.some((it) => it.id === ref[0] && it.magnets.some((m) => m.id === ref[1]));
    out.pairs = (Array.isArray(b.pairs) ? b.pairs : []).filter((q) => q && has(q.a) && has(q.b)).map((q) => ({ a: q.a.slice(), b: q.b.slice() }));
    out.next = Math.max(Number.isFinite(b.next) ? b.next : 1, 1 + out.items.length);
    return out;
  }
  // (an index of where each id sits on the bench: a look is checked against the bench itself, so it is never stale; a miss looks once and indexes
  // again. 1,000 objects: one look, not one walk of the bench each)
  const itemIdx = new Map();
  function itemOf(id) {
    if (id == null) return null;
    const at = itemIdx.get(id), hit = at === undefined ? null : bench.items[at];
    if (hit && hit.id === id) return hit;
    const k = bench.items.findIndex((it) => it.id === id);
    if (k < 0) return null;
    itemIdx.clear();
    for (let i = 0; i < bench.items.length; i++) itemIdx.set(bench.items[i].id, i);
    return bench.items[k];
  }
  const magOf = (ref) => { const it = ref && itemOf(ref[0]); return it ? it.magnets.find((m) => m.id === ref[1]) || null : null; };
  const newId = (pre) => `${pre}${bench.next++}`;
  let saveT = 0;
  function keep() { rev++; clearTimeout(saveT); saveT = setTimeout(() => local.set(KEY, bench), 300); }
  // one undoable step: the bench before it is kept
  function step(fn) {
    flushLive();
    const before = JSON.stringify(bench);
    const r = fn();
    if (JSON.stringify(bench) === before) return r;
    undoList.push(before); if (undoList.length > UNDO_MAX) undoList.shift();
    redoList.length = 0;
    keep(); sync(); paint();
    return r;
  }
  function undo() { flushLive(); if (!undoList.length) return false; redoList.push(JSON.stringify(bench)); bench = clean(JSON.parse(undoList.pop())); after(); return true; }
  function redo() { flushLive(); if (!redoList.length) return false; undoList.push(JSON.stringify(bench)); bench = clean(JSON.parse(redoList.pop())); after(); return true; }
  function after() { sel = sel.filter(itemOf); if (selMag && !magOf(selMag)) selMag = null; keep(); sync(); paint(); }

  // ---- groups: pieces paired by magnets go together, so a move never breaks a pair (a design decision, 2026-11-19) -------------------
  // these pieces and every piece joined to them through pairs (skip: a pair left out of the walk)
  function joined(ids, skip = null) {
    const out = new Set(ids), todo = [...out];
    while (todo.length) {
      const id = todo.pop();
      for (const q of bench.pairs) {
        if (q === skip) continue;
        const o = q.a[0] === id ? q.b[0] : q.b[0] === id ? q.a[0] : null;
        if (o && !out.has(o)) { out.add(o); todo.push(o); }
      }
    }
    return out;
  }
  // (the move the lead made, from p0 / r0 to where it is now, made by the others too: they keep their places to it. Bench values, one edit)
  const mA = new THREE.Matrix4(), mB = new THREE.Matrix4(), mD = new THREE.Matrix4(), qT = new THREE.Quaternion(), eT = new THREE.Euler(0, 0, 0, ORDER);
  const vT = new THREE.Vector3(), vS = new THREE.Vector3();
  function rigid(p, r, out) { eT.set(r[0], r[1], r[2], ORDER); qT.setFromEuler(eT); return out.compose(vT.fromArray(p), qT, ONE); }
  function carry(lead, p0, r0, others) {
    rigid(lead.p, lead.r, mD).multiply(rigid(p0, r0, mA).invert());
    for (const it of others) {
      if (it === lead) continue;
      rigid(it.p, it.r, mB).premultiply(mD).decompose(vT, qT, vS);
      eT.setFromQuaternion(qT, ORDER);
      it.p[0] = r6(vT.x); it.p[1] = r6(vT.y); it.p[2] = r6(vT.z); it.r[0] = r6(eT.x); it.r[1] = r6(eT.y); it.r[2] = r6(eT.z);      // (in place: a scrub calls it every frame)
    }
  }
  const groupOf = (ids = sel) => [...joined(ids)].map(itemOf).filter(Boolean);
  // LIVE MOVES (the wheel, keys held, a piece picked up): the drawn pieces move at once and the bench is written when they rest, one undo step,
  // the panel drawn once (the editor's lesson: writing every notch made the panels flicker and lag, grab.js)
  let live = null;      // {ids: Set, before, t}
  function liveMove(ids, m) {      // (m: a world move, made by every piece in ids)
    if (!three) return;
    if (!live) live = { ids: new Set(), before: JSON.stringify(bench), t: 0 };
    for (const id of ids) {
      const o = objs.get(id);
      if (!o) continue;
      live.ids.add(id);
      mB.compose(o.position, o.quaternion, ONE).premultiply(m).decompose(o.position, o.quaternion, vS);
    }
    three.pairLines.visible = false;
    paintFields(true); placeSelBoxes(); draw();
  }
  function liveRest(ms = WHEEL_REST_MS) { if (!live) return; clearTimeout(live.t); live.t = setTimeout(flushLive, ms); }
  function flushLive() {
    if (!live) return;
    const l = live; live = null;
    clearTimeout(l.t);
    for (const id of l.ids) {
      const o = objs.get(id), it = itemOf(id);
      if (!o || !it) continue;
      it.p = o.position.toArray().map(r6); eT.setFromQuaternion(o.quaternion, ORDER); it.r = [eT.x, eT.y, eT.z].map(r6);
    }
    if (three) three.pairLines.visible = true;
    if (JSON.stringify(bench) !== l.before) { undoList.push(l.before); if (undoList.length > UNDO_MAX) undoList.shift(); redoList.length = 0; keep(); }
    sync(); paint();
  }
  const mT = new THREE.Matrix4(), mR = new THREE.Matrix4();
  // turn the picked pieces (and theirs) about the upright through the first one, by deg
  function spin(deg, rest = WHEEL_REST_MS) {
    const lead = sel[0] && objs.get(sel[0]);
    if (!lead) return false;
    const c = lead.position;
    mD.makeTranslation(-c.x, -c.y, -c.z).premultiply(mR.makeRotationY(deg * DEG)).premultiply(mT.makeTranslation(c.x, c.y, c.z));
    liveMove(joined(sel), mD); liveRest(rest);
    return true;
  }
  function shift(dx, dy, dz, rest = WHEEL_REST_MS) {
    if (!sel.length) return false;
    liveMove(joined(sel), mD.makeTranslation(dx, dy, dz)); liveRest(rest);
    return true;
  }

  // ---- models: one request for the types not yet here, one geometry per type, one material per picture ------------------------------------
  const geos = new Map();     // type → geometry (null: none)
  const asked = new Map();    // type → promise
  const pics = new Map();     // picture name → promise of {t, cut}
  const mats = new Map();     // key → material
  const plainMat = new THREE.MeshStandardMaterial({ color: 0x9a9a9a, roughness: 0.9, metalness: 0 });
  const boxMat = new THREE.MeshBasicMaterial({ color: 0x9b7cf0, wireframe: true });
  const unitBox = new THREE.BoxGeometry(1, 1, 1);
  function picture(name) {
    if (!pics.has(name)) pics.set(name, lib.ownTexture(name).catch(() => null));
    return pics.get(name);
  }
  function materialOf(x) {
    if (!x || !x.tex || x.tex.startsWith("@")) return plainMat;
    const key = x.tex + "|" + (x.mode || "");
    if (mats.has(key)) return mats.get(key);
    const m = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.88, metalness: 0 });
    mats.set(key, m);
    if (lib.isPicture(x.tex)) {
      picture(x.tex).then((r) => {
        if (!r || !three) return;
        m.map = r.t;
        if (r.cut && !lib.keepsAlpha(x.mode)) { m.alphaTest = lib.alphaRef(x.mode); m.side = THREE.DoubleSide; }
        const tint = lib.tintOf(x.tex)[1];
        if (tint) m.color.set("#" + tint);
        m.needsUpdate = true; draw();
      });
    }
    return m;
  }
  function need(types) {
    const ask = [...new Set(types)].filter((t) => !asked.has(t));
    if (!ask.length) return Promise.all(types.map((t) => asked.get(t)));
    const p = (async () => {
      try {
        await loadLib();
        const r = await fetchBig(`/api/models?types=${encodeURIComponent(ask.join(","))}`);
        if (!r.ok) return;
        const got = lib.parseModels(await r.arrayBuffer()).geos;
        lib.setModes(got, await lib.materialModes([...got.keys()]));
        for (const [t, g] of got) { g.computeBoundingBox(); geos.set(t, g); }
      } catch (e) { console.warn("studio: models", e); }
      for (const t of ask) if (!geos.has(t)) geos.set(t, null);
    })();
    for (const t of ask) asked.set(t, p);
    return Promise.all(types.map((t) => asked.get(t)));
  }

  // ---- the 3D space -------------------------------------------------------------------------------------------------------------------------
  const v1 = new THREE.Vector3(), v2 = new THREE.Vector3(), ndc = new THREE.Vector2(), ray = new THREE.Raycaster(), box = new THREE.Box3(), box2 = new THREE.Box3();
  const objs = new Map();     // item id → THREE.Group (its mesh the first child)
  const magGeo = new THREE.SphereGeometry(MAG_R, 14, 10);
  const magMat = new THREE.MeshBasicMaterial({ color: 0xff4fd8, depthTest: false, transparent: true });
  const magSelMat = new THREE.MeshBasicMaterial({ color: 0xffe14d, depthTest: false, transparent: true });
  const magPairMat = new THREE.MeshBasicMaterial({ color: 0x4fe0ff, depthTest: false, transparent: true });
  function make() {
    const canvas = h("canvas.std-canvas", { "data-place-view": "1", "aria-label": "Object Studio space", tabindex: "0" });
    const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x24262c);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x50505a, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6); sun.position.set(30, 60, 20); scene.add(sun);
    const grid = new THREE.GridHelper(200, 200, 0x6a6f7c, 0x3a3e47); scene.add(grid);
    const grid10 = new THREE.GridHelper(200, 20, 0x8a90a0, 0x8a90a0); grid10.position.y = 0.001; scene.add(grid10);
    const axes = new THREE.AxesHelper(2); axes.position.y = 0.002; scene.add(axes);
    const persp = new THREE.PerspectiveCamera(50, 1, 0.05, 5000);
    const ortho = new THREE.OrthographicCamera(-10, 10, 10, -10, -5000, 5000);
    const pairLines = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: 0x4fe0ff, depthTest: false, transparent: true }));
    pairLines.renderOrder = 998; pairLines.frustumCulled = false; scene.add(pairLines);
    const hover = new THREE.Mesh(magGeo, new THREE.MeshBasicMaterial({ color: 0xffffff, depthTest: false, transparent: true, opacity: 0.8 }));
    hover.visible = false; hover.renderOrder = 999; scene.add(hover);
    // (what the mouse is over, in the view or on a row of the panel: a faint violet box round each, two at most (a pair's); made once, moved)
    const hoverBoxes = [0, 1].map(() => {
      const b = new THREE.Box3Helper(new THREE.Box3(), 0xc4b2ff);
      b.material.transparent = true; b.material.opacity = 0.7; b.material.depthTest = false; b.renderOrder = 997; b.visible = false; scene.add(b);
      return b;
    });
    // (the Gap measured: a line on each axis between the two picked objects' boxes, in the axis's colour; named in the view by gapLabels)
    const gapGeo = new THREE.BufferGeometry();
    gapGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(18), 3).setUsage(THREE.DynamicDrawUsage));
    const gapCol = new Float32Array(18);
    AXIS_RGB.forEach((c, i) => { gapCol.set(c, i * 6); gapCol.set(c, i * 6 + 3); });
    gapGeo.setAttribute("color", new THREE.BufferAttribute(gapCol, 3));
    const gapLines = new THREE.LineSegments(gapGeo, new THREE.LineBasicMaterial({ vertexColors: true, depthTest: false, transparent: true }));
    gapLines.renderOrder = 998; gapLines.frustumCulled = false; gapLines.visible = false; scene.add(gapLines);
    const gizmo = new TransformControls(persp, canvas);
    gizmo.setSpace("local");
    scene.add(gizmo);
    persp.rotation.order = "YXZ";
    // (orbit: around target at dist; fly: the editor's own free camera, at pos looking yaw / pitch. The target and dist are kept in both: where Top /
    // Front / Side look, and how far a pan carries)
    three = { canvas, renderer, scene, persp, ortho, cam: persp, gizmo, grid, selBoxes: [], pairLines, hover, hoverBoxes, gapLines, w: 1, h: 1, view: "3d",
      orbit: { target: new THREE.Vector3(0, 1, 0), yaw: 0.7, pitch: 0.5, dist: 14 }, fly: { pos: new THREE.Vector3(), yaw: 0.7, pitch: -0.5 } };
    three.look = rightLook(canvas, lookBy, window, lookWants);
    gizmo.addEventListener("change", draw);
    let before = null;
    // (the other picked pieces and every piece paired to them go with the one dragged, as one (moving in groups: a design decision, 2026-11-19). Their
    // start places are kept once when the drag starts; each move only multiplies them, nothing is made)
    let riders = [];      // [{o, it, m: start matrix}]
    const leadInv = new THREE.Matrix4(), mNow = new THREE.Matrix4(), mOne = new THREE.Matrix4(), scl = new THREE.Vector3(), scale0 = new THREE.Vector3();
    gizmo.addEventListener("dragging-changed", (e) => {
      const o = gizmo.object, lead = o && itemOf(o.userData.item);
      if (e.value) {
        if (live) flushLive();
        before = JSON.stringify(bench);
        riders = [];
        if (o) scale0.copy(o.scale);
        setHover(null);
        if (!lead || mode === "size") return;
        leadInv.compose(o.position, o.quaternion, ONE).invert();
        for (const id of joined([...sel, lead.id])) {
          const ro = id !== lead.id && objs.get(id), it = ro && itemOf(id);
          if (it) riders.push({ o: ro, it, m: new THREE.Matrix4().compose(ro.position, ro.quaternion, ONE) });
        }
        if (riders.length) three.pairLines.visible = false;
        return;
      }
      if (!lead) return;
      lead.p = o.position.toArray().map(r6);
      const e2 = new THREE.Euler().setFromQuaternion(o.quaternion, ORDER);
      lead.r = [e2.x, e2.y, e2.z].map(r6);
      lead.s = o.scale.toArray().map(r6);
      for (const r of riders) { r.it.p = r.o.position.toArray().map(r6); e2.setFromQuaternion(r.o.quaternion, ORDER); r.it.r = [e2.x, e2.y, e2.z].map(r6); }
      riders = []; three.pairLines.visible = true;
      if (before !== JSON.stringify(bench)) { undoList.push(before); if (undoList.length > UNDO_MAX) undoList.shift(); redoList.length = 0; keep(); }
      sync(); paint();
    });
    gizmo.addEventListener("objectChange", () => {
      // (Size kept even: the handle dragged most sets the size on all three, from where the drag began)
      if (mode === "size" && sizeLock && gizmo.object && gizmo.dragging) {
        const s = gizmo.object.scale;
        let k = 1, most = -1;
        for (let i = 0; i < 3; i++) { const s0 = scale0.getComponent(i); if (!s0) continue; const r = s.getComponent(i) / s0; if (Math.abs(r - 1) > most) { most = Math.abs(r - 1); k = r; } }
        s.copy(scale0).multiplyScalar(k);
      }
      if (riders.length) {
        const o = gizmo.object;
        mNow.compose(o.position, o.quaternion, ONE).multiply(leadInv);      // (how far the dragged one moved and turned since the drag began)
        for (const r of riders) { mOne.multiplyMatrices(mNow, r.m).decompose(r.o.position, r.o.quaternion, scl); }
      }
      paintFields(true); placeSelBoxes();
    });
    applySnap();
    return canvas;
  }
  function draw() {
    if (!three || three.raf) return;
    // (the frame is for THIS space: closing lets the space go, and a step of closing, the gizmo let off its object, may ask for one more frame
    // before it is gone. That frame must find its own space, not `three`, which is null by then)
    const t = three;
    t.raf = requestAnimationFrame(() => { t.raf = 0; if (three !== t || !isOpen()) return; render(); });
  }
  // a frame: the space, then the Gap's names put where their lines are (the canvas's size kept by resize(): no layout read here)
  function render() {
    three.renderer.render(three.scene, three.cam);
    placeGapLabels();
  }
  function placeGapLabels() {
    if (!ui || !ui.gapLabels) return;
    const on = three.gapLines.visible;
    let row = 0;      // (two or three named near one spot: each a line below the last)
    for (let i = 0; i < 3; i++) {
      const el = ui.gapLabels[i];
      if (!on || !gapShow[i]) { if (!el.hidden) el.hidden = true; continue; }
      v1.copy(gapMid[i]).project(three.cam);
      const off = v1.z > 1 || v1.x < -1.1 || v1.x > 1.1 || v1.y < -1.1 || v1.y > 1.1;
      if (off) { if (!el.hidden) el.hidden = true; continue; }
      if (el.hidden) el.hidden = false;
      const t = gapText[i];
      if (el._t !== t) { el._t = t; el.lastChild.nodeValue = t; el.classList.toggle("over", gapV[i] < -GAP_EPS); }
      el.style.transform = `translate(${Math.round((v1.x + 1) / 2 * three.w)}px, ${Math.round((1 - v1.y) / 2 * three.h) + row * 22}px) translate(-50%, -50%)`;
      row++;
    }
  }
  function resize() {
    if (!three) return;
    const r = three.canvas.parentElement.getBoundingClientRect(), w = Math.max(1, r.width | 0), hh = Math.max(1, r.height | 0);
    three.w = w; three.h = hh;
    placeRect();
    three.renderer.setSize(w, hh, false);
    three.persp.aspect = w / hh; three.persp.updateProjectionMatrix();
    placeCamera();
  }
  // the way the fly camera looks (as camera.js fwd: yaw about Y, then pitch)
  const fwdOf = (yaw, pitch, out) => out.set(-Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), -Math.cos(yaw) * Math.cos(pitch));
  // the fly camera put where the orbit one is (the same view), or the orbit one around what the fly camera looks at
  function orbitToFly() {
    const o = three.orbit, f = three.fly;
    f.yaw = o.yaw; f.pitch = -o.pitch;
    f.pos.copy(o.target).addScaledVector(fwdOf(f.yaw, f.pitch, v1), -o.dist);
  }
  function flyToOrbit() {
    const o = three.orbit, f = three.fly;
    o.yaw = f.yaw; o.pitch = -f.pitch;
    o.target.copy(f.pos).addScaledVector(fwdOf(f.yaw, f.pitch, v1), o.dist);
  }
  function setCam(m) {
    if (!three || (m !== "fly" && m !== "orbit") || m === camMode) return;
    if (three.view === "3d") { if (m === "fly") orbitToFly(); else flyToOrbit(); }
    camMode = m; local.set(CAMKEY, m);
    flyKeys.clear();
    placeCamera(); paint();
  }
  function placeCamera(drawIt = true) {
    if (!three) return;
    const o = three.orbit, t = o.target;
    const cw = three.canvas.clientWidth || 1, ch = three.canvas.clientHeight || 1;
    if (three.view === "3d") {
      three.cam = three.persp;
      if (camMode === "fly") {
        three.persp.position.copy(three.fly.pos);
        three.persp.rotation.set(three.fly.pitch, three.fly.yaw, 0, "YXZ");
      } else {
        three.persp.position.set(t.x + o.dist * Math.cos(o.pitch) * Math.sin(o.yaw), t.y + o.dist * Math.sin(o.pitch), t.z + o.dist * Math.cos(o.pitch) * Math.cos(o.yaw));
        three.persp.lookAt(t);
      }
    } else {
      const c = three.ortho, half = o.dist * 0.45;
      c.left = -half * cw / ch; c.right = half * cw / ch; c.top = half; c.bottom = -half; c.updateProjectionMatrix();
      const dir = three.view === "top" ? [0, 1, 0] : three.view === "front" ? [0, 0, 1] : [1, 0, 0];
      c.up.set(...(three.view === "top" ? [0, 0, -1] : [0, 1, 0]));
      c.position.set(t.x + dir[0] * 500, t.y + dir[1] * 500, t.z + dir[2] * 500);
      c.lookAt(t);
      three.cam = c;
    }
    three.cam.updateMatrixWorld();
    three.gizmo.camera = three.cam;
    if (drawIt) draw();
  }
  function view(name) {
    if (!three || !["3d", "top", "front", "side"].includes(name) || name === three.view) return;
    if (three.view === "3d" && camMode === "fly") flyToOrbit();      // (Top / Front / Side look at what the fly camera looked at)
    else if (name === "3d" && camMode === "fly") orbitToFly();
    three.view = name;
    flyKeys.clear();
    placeCamera(); paint();
  }
  function frame(ids = sel) {
    if (!three) return;
    box.makeEmpty();
    for (const id of ids.length ? ids : bench.items.map((it) => it.id)) { const o = objs.get(id); if (o) box.expandByObject(o); }
    if (box.isEmpty()) box.set(v1.set(-2, 0, -2), v2.set(2, 2, 2));
    if (camMode === "fly" && three.view === "3d") { three.orbit.yaw = three.fly.yaw; three.orbit.pitch = -three.fly.pitch; }      // (looked at the way it looks now)
    box.getCenter(three.orbit.target);
    three.orbit.dist = Math.max(2, box.getSize(v1).length() * 1.4);
    if (camMode === "fly" && three.view === "3d") orbitToFly();
    placeCamera();
  }
  // FLY (the editor's free camera, camera.js, a design decision, 2026-11-19): the user's fly keys (W A S D Space C by
  // default, keymap.js) at the editor's speed, Shift faster; a frame loop only while a key is held
  const flyKeys = new Map();      // code → command
  const mv = new THREE.Vector3(), rt = new THREE.Vector3();
  let flyRaf = 0, flyLast = 0, flyFast = false, flySpeed = 6;
  function flyTick(now) {
    flyRaf = 0;
    if (!three || !flyKeys.size || camMode !== "fly" || three.view !== "3d") return;
    const dt = Math.min(0.25, Math.max(0, (now - flyLast) / 1000)), f = three.fly;      // (as camera.js: a slow frame still moves its full way)
    flyLast = now;
    fwdOf(f.yaw, f.pitch, v1); rt.set(Math.cos(f.yaw), 0, -Math.sin(f.yaw)); mv.set(0, 0, 0);
    for (const c of flyKeys.values()) {
      if (c === "flyForward") mv.add(v1); else if (c === "flyBack") mv.sub(v1);
      else if (c === "flyRight") mv.add(rt); else if (c === "flyLeft") mv.sub(rt);
      else if (c === "flyUp") mv.y += 1; else if (c === "flyDown") mv.y -= 1;
    }
    if (mv.lengthSq()) f.pos.addScaledVector(mv.normalize(), flySpeed * dt * (flyFast ? 3 : 1));
    placeCamera(false);
    render();
    flyRaf = requestAnimationFrame(flyTick);
  }
  function flyKey(e, down) {
    flyFast = e.shiftKey;
    if (!down) { flyKeys.delete(e.code); return false; }
    if (camMode !== "fly" || three.view !== "3d" || e.ctrlKey || e.metaKey || e.altKey) return false;
    const c = keymap.match(e, FLY);
    if (!c) return false;
    if (!flyKeys.size) flySpeed = Math.min(30, Math.max(1, Number(local.get("maker.speed", 6)) || 6));      // (the editor's Speed slider, camera.js)
    flyKeys.set(e.code, c);
    if (!flyRaf) { flyLast = performance.now(); flyRaf = requestAnimationFrame(flyTick); }
    return true;
  }

  // the pieces drawn as the bench says (made, moved, or taken away)
  function sync() {
    if (!three) return;
    if (live) { flushLive(); return; }      // (a live move written first: it draws again from the bench)
    const want = new Set(bench.items.map((it) => it.id)), pairedMag = new Set();      // (the paired magnets, once: not a walk of the pairs per magnet)
    for (const q of bench.pairs) { pairedMag.add(q.a[0] + "|" + q.a[1]); pairedMag.add(q.b[0] + "|" + q.b[1]); }
    for (const [id, o] of objs) if (!want.has(id)) { meshList = null; ballList = null; three.scene.remove(o); objs.delete(id); if (three.gizmo.object === o) three.gizmo.detach(); }
    for (const it of bench.items) {
      let o = objs.get(it.id);
      if (!o) {
        o = new THREE.Group(); o.userData.item = it.id; o.rotation.order = ORDER;
        objs.set(it.id, o); three.scene.add(o); meshList = null;
        meshFor(it, o);
      }
      o.position.set(...it.p); o.rotation.set(it.r[0], it.r[1], it.r[2], ORDER); o.scale.set(...it.s);
      // (its magnets: one ball each, the shared ball and material)
      for (let i = o.children.length - 1; i >= 0; i--) { const b = o.children[i]; if (b.userData.mag && !it.magnets.some((m) => m.id === b.userData.mag)) { o.remove(b); ballList = null; } }
      for (const m of it.magnets) {
        let b = o.children.find((c) => c.userData.mag === m.id);
        if (!b) { b = new THREE.Mesh(magGeo, magMat); b.userData.mag = m.id; b.renderOrder = 999; o.add(b); ballList = null; }
        b.position.set(...m.p);
        b.scale.set(1 / (Math.abs(it.s[0]) || 1), 1 / (Math.abs(it.s[1]) || 1), 1 / (Math.abs(it.s[2]) || 1));      // (the ball stays its size on a sized piece)
        const paired = pairedMag.has(it.id + "|" + m.id);
        b.material = selMag && selMag[0] === it.id && selMag[1] === m.id ? magSelMat : paired ? magPairMat : magMat;
      }
    }
    placePairLines();
    if (hover && hover.items.some((id) => !objs.has(id))) hover = null;
    const o0 = sel[0] && objs.get(sel[0]);
    if (o0 && ["move", "turn", "size"].includes(mode)) { if (three.gizmo.object !== o0) three.gizmo.attach(o0); three.gizmo.setMode(mode === "turn" ? "rotate" : mode === "size" ? "scale" : "translate"); three.gizmo.visible = true; }
    else { three.gizmo.detach(); }
    placeSelBoxes();
    draw();
  }
  function meshFor(it, o) {
    need([it.type]).then(() => {
      if (!three || objs.get(it.id) !== o) return;
      const g = geos.get(it.type);
      let mesh;
      if (g) {
        const list = (g.userData.textures || []).map(materialOf);
        mesh = new THREE.Mesh(g, list.length > 1 ? list : list[0] || plainMat);
      } else {      // (no model: the kit's box, as wires)
        const p = it.kit ? maker.piece(it.kit) : null, b = p && Array.isArray(p.bounds) ? p.bounds : [[-0.5, 0, -0.5], [0.5, 1, 0.5]];
        mesh = new THREE.Mesh(unitBox, boxMat);
        mesh.scale.set(...[0, 1, 2].map((i) => Math.max(0.05, b[1][i] - b[0][i])));
        mesh.position.set(...[0, 1, 2].map((i) => (b[0][i] + b[1][i]) / 2));
      }
      mesh.userData.item = it.id;
      o.add(mesh); meshList = null;
      placeSelBoxes(); draw(); listSoon();
    });
  }
  function placeSelBoxes() {
    if (!three) return;
    // (a box per picked piece, the first in yellow: kept and reused, made only when more are picked than ever before)
    const bs = three.selBoxes;
    let n = 0;
    for (const id of sel) {
      const o = objs.get(id);
      if (!o) continue;
      if (!bs[n]) { const b = new THREE.Box3Helper(new THREE.Box3(), n ? 0x4fe0ff : 0xffe14d); three.scene.add(b); bs.push(b); }
      bs[n].visible = true; meshBox(o, bs[n].box); n++;
    }
    for (let i = n; i < bs.length; i++) bs[i].visible = false;
    placeHover();
    placeGap();
    paintGap();
  }
  // an object's box as drawn, without its magnets' balls (into out)
  function meshBox(o, out) {
    out.makeEmpty();
    o.updateMatrixWorld(true);
    for (const c of o.children) if (c.isMesh && !c.userData.mag) out.expandByObject(c);
    if (out.isEmpty()) out.setFromCenterAndSize(o.position, ONE);      // (its model still on the way: a metre's box where it stands)
    return out;
  }
  // the pairs' lines (between the two magnets: a line of no length when aligned), written into one buffer made bigger only when more pairs come
  function placePairLines() {
    const pl = three.pairLines, n = bench.pairs.length * 2;
    let attr = pl.geometry.getAttribute("position");
    if (!attr || attr.count < n) {
      pl.geometry.dispose();
      pl.geometry = new THREE.BufferGeometry();
      attr = new THREE.BufferAttribute(new Float32Array(Math.max(16, n * 2) * 3), 3).setUsage(THREE.DynamicDrawUsage);
      pl.geometry.setAttribute("position", attr);
    }
    let k = 0;
    for (const q of bench.pairs) { if (magWorldInto(q.a, v1) && magWorldInto(q.b, v2)) { attr.setXYZ(k++, v1.x, v1.y, v1.z); attr.setXYZ(k++, v2.x, v2.y, v2.z); } }
    pl.geometry.setDrawRange(0, k);
    attr.needsUpdate = true;
  }
  function magWorldInto(ref, out) {
    const o = objs.get(ref[0]), m = magOf(ref);
    if (!o || !m) return false;
    o.updateMatrixWorld();
    out.fromArray(m.p).applyMatrix4(o.matrixWorld);
    return true;
  }
  // WHAT THE MOUSE IS OVER: {items: [ids], mag: [item, mag] | null, from: "view" | "panel"}; lit in the view (a box, the magnet's white ball) and on its row
  let hover = null;
  function setHover(hv) {
    const same = hover === hv || (hover && hv && hover.from === hv.from && hover.items.join() === hv.items.join() && String(hover.mag) === String(hv.mag));
    if (same) return;
    hover = hv;
    if (!three) return;
    placeHover(); paintHoverRows(); draw();
  }
  function placeHover() {
    if (!three) return;
    const hb = three.hoverBoxes, its = hover && !grab ? hover.items : [];
    for (let i = 0; i < hb.length; i++) {
      const o = i < its.length && !sel.includes(its[i]) ? objs.get(its[i]) : null;      // (a picked one has its own box)
      hb[i].visible = !!o;
      if (o) meshBox(o, hb[i].box);
    }
    if (mode !== "magnet") {
      const ok = hover && hover.mag && magWorldInto(hover.mag, v1);
      three.hover.visible = !!ok;
      if (ok) three.hover.position.copy(v1);
    }
    three.canvas.classList.toggle("over", !!(hover && hover.from === "view" && (hover.items.length || hover.mag)));
  }
  // THE GAP between the first two picked: its value on each axis (over 0 apart, under 0 overlapping) and a line on each in the view
  const GAP_EPS = 0.0005;      // (under half a millimetre: touching)
  const gapA = new THREE.Box3(), gapB = new THREE.Box3(), gapMid = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()];
  const gapV = [0, 0, 0], gapText = ["", "", ""], gapShow = [false, false, false];
  let gapOn = false;
  function placeGap() {
    if (!three) return;
    const a = sel[0] && objs.get(sel[0]), b = sel[1] && objs.get(sel[1]), gl = three.gapLines;
    gapOn = !!(a && b && !grab);
    gl.visible = gapOn;
    if (!gapOn) return;
    meshBox(a, gapA); meshBox(b, gapB);
    const pos = gl.geometry.attributes.position;
    for (let i = 0; i < 3; i++) {
      const aLo = gapA.min.getComponent(i), aHi = gapA.max.getComponent(i), bLo = gapB.min.getComponent(i), bHi = gapB.max.getComponent(i);
      const g = Math.max(bLo - aHi, aLo - bHi);
      gapV[i] = r6(g);
      const from = bLo >= aHi ? aHi : aLo >= bHi ? bHi : Math.max(aLo, bLo), to = bLo >= aHi ? bLo : aLo >= bHi ? aLo : Math.min(aHi, bHi);
      // (across the other two axes: the middle of where the boxes are side by side, else halfway between their middles)
      for (let s = 0; s < 2; s++) {
        v1.set(0, 0, 0);
        for (let j = 0; j < 3; j++) {
          if (j === i) { v1.setComponent(j, s ? to : from); continue; }
          const lo = Math.max(gapA.min.getComponent(j), gapB.min.getComponent(j)), hi = Math.min(gapA.max.getComponent(j), gapB.max.getComponent(j));
          v1.setComponent(j, lo <= hi ? (lo + hi) / 2 : (gapA.min.getComponent(j) + gapA.max.getComponent(j) + gapB.min.getComponent(j) + gapB.max.getComponent(j)) / 4);
        }
        pos.setXYZ(i * 2 + s, v1.x, v1.y, v1.z);
        if (s) gapMid[i].copy(v1); else v2.copy(v1);
      }
      gapMid[i].add(v2).multiplyScalar(0.5);
      const t = Math.abs(g) < GAP_EPS ? "touching" : g > 0 ? cm(g) : `${cm(g)} over`;
      gapText[i] = `${"XYZ"[i]} ${t}`;
    }
    // (drawn in the view: the axes they are apart or touching on, where the gap is; an axis they overlap on would cross the others in the middle of the
    // gap, so it is the panel's alone. Overlapping on all three (one in the other): the axis of least overlap, the way out)
    let any = false, least = 0;
    for (let i = 0; i < 3; i++) { gapShow[i] = gapV[i] >= -GAP_EPS; any = any || gapShow[i]; if (gapV[i] > gapV[least]) least = i; }
    if (!any) gapShow[least] = true;
    for (let i = 0; i < 3; i++) if (!gapShow[i]) { pos.setXYZ(i * 2, 0, 0, 0); pos.setXYZ(i * 2 + 1, 0, 0, 0); }
    pos.needsUpdate = true;
  }

  // ---- adding pieces ----------------------------------------------------------------------------------------------------------------------
  // a kit piece (its id or the piece) onto the bench at p (its bottom on the floor when p is left out: next to the others); its parts too
  function add(piece, p = null, { select = true } = {}) {
    const k = typeof piece === "string" ? maker.piece(piece) : piece;
    if (!k || !k.type) return null;
    // (a Warp Corridor or a Warp Door is placed on a map, never made into a tile: its ends find each other by its marks, which a tile would not keep. edit/warp.js)
    if (k.warp === "corridor" || k.warp === "door") { toast(`A ${k.name || "warp"} goes straight onto the map, not onto the bench.`, "info", { ms: 4500 }); return null; }
    const type = maker.typeOf ? maker.typeOf(k) || k.type : k.type;
    const b = Array.isArray(k.bounds) ? k.bounds : [[-0.5, 0, -0.5], [0.5, 1, 0.5]];
    let at = p ? p.slice() : null;
    if (!at) {      // (to the right of what is there: its drawn box, or its kit box while its model is still on the way)
      let right = -Infinity;
      for (const it of bench.items) {
        const o = objs.get(it.id);
        if (o && o.children.some((c) => c.isMesh && !c.userData.mag)) { box.setFromObject(o); right = Math.max(right, box.max.x); continue; }
        const kp = it.kit ? maker.piece(it.kit) : null, kb = kp && Array.isArray(kp.bounds) ? kp.bounds : [[-0.5, 0, -0.5], [0.5, 1, 0.5]];
        right = Math.max(right, it.p[0] + Math.max(Math.abs(kb[0][0]), Math.abs(kb[1][0]), Math.abs(kb[0][2]), Math.abs(kb[1][2])) * Math.max(Math.abs(it.s[0]), Math.abs(it.s[2])));
      }
      at = Number.isFinite(right) ? [right + 0.5 - b[0][0], 0, 0] : [0, 0, 0];
    }
    at[1] = r6(at[1] - b[0][1]);      // (its bottom on the spot)
    at = at.map(r6);
    const made = step(() => {
      const it = { id: newId("p"), kit: k.id || null, type, name: k.name || type, p: at, r: [0, 0, 0], s: [1, 1, 1], magnets: [] };
      bench.items.push(it);
      const out = [it.id];
      for (const part of Array.isArray(k.parts) ? k.parts : []) {      // (a merged piece's parts, at their own offsets: each its own piece here)
        if (!part || typeof part.type !== "string" || !Array.isArray(part.p)) continue;
        const rot = Array.isArray(part.rotate) ? part.rotate.slice() : [0, Number(part.yaw) || 0, 0];
        const q = { id: newId("p"), kit: null, type: part.type, name: part.type, p: part.p.map((v, i) => r6(at[i] + v)), r: rot.map(r6),
          s: Array.isArray(part.scale) ? part.scale.slice() : [1, 1, 1], magnets: [] };
        bench.items.push(q); out.push(q.id);
      }
      return out;
    });
    if (made && select) { sel = [made[0]]; selMag = null; sync(); paint(); }
    return made ? made[0] : null;
  }
  // the floor (or a piece's top) under a screen point: [x, y, z] or null
  function spotAt(x, y) {
    if (!three) return null;
    const hit = hitAt(x, y);
    if (hit) return hit.point.toArray().map(r6);
    setRay(x, y);
    const d = ray.ray.direction, o = ray.ray.origin;
    if (Math.abs(d.y) < 1e-6) return null;
    const t = -o.y / d.y;
    return t > 0 ? [o.x + d.x * t, 0, o.z + d.z * t].map(r6) : null;
  }
  // the Pieces panel's placer while the Studio is open (maker/api.js attach): a click adds beside the others, a drag drops where it is let go
  const placer = {
    pick(p) { add(p); maker.done(); return true; },      // (the view stays where it is when a tile is put in: a design decision, 2026-11-19)
    drag() { return null; },
    drop(p, ev) { add(p, ev ? spotAt(ev.x, ev.y) : null); maker.done(); return true; },
    cancel() { maker.done(); },
    get active() { return false; },
  };
  let prevPlacer = null, detach = null;

  // ---- picking ------------------------------------------------------------------------------------------------------------------------------
  // (the canvas's place is kept: read on resize, on entering it and on a press, never on every move: a ray each frame reads no layout)
  function placeRect() { if (three) { const r = three.canvas.getBoundingClientRect(); three.rect = { left: r.left, top: r.top, width: r.width || 1, height: r.height || 1 }; } }
  function setRay(x, y) {
    const r = three.rect || (placeRect(), three.rect);
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, three.cam);
  }
  // (the pieces' meshes, listed again only when a piece or its model comes or goes: not on every ray)
  let meshList = null;
  const meshes = () => { if (!meshList) { meshList = []; for (const o of objs.values()) for (const c of o.children) if (c.isMesh && !c.userData.mag) meshList.push(c); } return meshList; };
  // the nearest mesh under a screen point: each mesh's box in the world met by the ray, nearest first, its triangles tried only while it could be
  // nearer than the best hit so far (1,000 objects in a row: the front few, not every one the ray passes through). Nothing made per call but
  // three's own hit
  const hits = [], near = [], nearPool = [], wBox = new THREE.Box3(), wHit = new THREE.Vector3();
  const byD = (a, b) => a.d - b.d;
  function hitAt(x, y) {
    setRay(x, y);
    const list = meshes(), o = ray.ray.origin;
    near.length = 0;
    for (let i = 0; i < list.length; i++) {
      const m = list[i], g = m.geometry;
      if (!g.boundingBox) g.computeBoundingBox();
      wBox.copy(g.boundingBox).applyMatrix4(m.matrixWorld);
      let d;
      if (wBox.containsPoint(o)) d = 0;
      else if (ray.ray.intersectBox(wBox, wHit)) d = wHit.distanceTo(o);
      else continue;
      if (d > ray.far) continue;
      const c = nearPool[near.length] || (nearPool[near.length] = { d: 0, m: null });
      c.d = d; c.m = m; near.push(c);
    }
    near.sort(byD);
    let best = null;
    for (let i = 0; i < near.length; i++) {
      if (best && near[i].d > best.distance) break;
      hits.length = 0;
      ray.intersectObject(near[i].m, false, hits);
      if (hits.length && (!best || hits[0].distance < best.distance)) best = hits[0];
    }
    for (let i = 0; i < near.length; i++) near[i].m = null;      // (let the meshes go)
    hits.length = 0;
    return best;
  }
  // (the magnets' balls, listed again only when a magnet or a piece comes or goes)
  let ballList = null;
  const balls = () => { if (!ballList) { ballList = []; for (const o of objs.values()) for (const c of o.children) if (c.userData.mag) ballList.push(c); } return ballList; };
  const magHits = [];
  function ballAt(x, y) {
    setRay(x, y);
    magHits.length = 0;
    ray.intersectObjects(balls(), false, magHits);
    return magHits.length ? magHits[0].object : null;
  }
  function magnetAt(x, y) { const b = ballAt(x, y); return b ? [b.parent.userData.item, b.userData.mag] : null; }
  // where a magnet goes for a screen point: {item, p (local), n (local)} or null; Corners on: the face's nearest corner when it is near the mouse.
  // spotInto(x, y, out) puts the spot in the world into out and gives the hit (the hover asks it each frame: it makes nothing); magnetSpot, on a
  // click, makes the answer
  const spotW = new THREE.Vector3(), spotM = new THREE.Matrix4(), FACE = ["a", "b", "c"];
  function spotInto(x, y, out) {
    const hit = hitAt(x, y);
    if (!hit || !hit.face) return null;
    const mesh = hit.object;
    out.copy(hit.point);
    if (corners) {
      const pos = mesh.geometry.attributes.position, r = three.rect;
      let bd = CORNER_PX;
      for (const f of FACE) {
        v1.fromBufferAttribute(pos, hit.face[f]).applyMatrix4(mesh.matrixWorld);
        v2.copy(v1).project(three.cam);
        const d = Math.hypot((v2.x + 1) / 2 * r.width + r.left - x, (1 - v2.y) / 2 * r.height + r.top - y);
        if (d < bd) { bd = d; out.copy(v1); }
      }
    }
    return hit;
  }
  function magnetSpot(x, y) {
    const hit = spotInto(x, y, spotW);
    if (!hit) return null;
    const mesh = hit.object, o = mesh.parent, world = spotW.clone();
    const lp = o.worldToLocal(world.clone());
    const n = hit.face.normal.clone().applyMatrix4(spotM.makeRotationFromEuler(mesh.rotation)).normalize();      // (the face's direction in the piece)
    return { item: o.userData.item, p: lp.toArray().map(r6), n: n.toArray().map(r6), world };
  }

  // ---- the edits --------------------------------------------------------------------------------------------------------------------------
  // how: false (only these), true (added), "toggle" (Ctrl+click, as the editor: in, or out when already picked). As many as you like: they move
  // together; the first carries the arrows, the first two are the Gap's
  function select(ids, how = false) {
    ids = (Array.isArray(ids) ? ids : [ids]).filter(itemOf);
    if (how === "toggle") sel = [...sel.filter((x) => !ids.includes(x)), ...ids.filter((x) => !sel.includes(x))];
    else sel = how ? [...sel.filter((x) => !ids.includes(x)), ...ids] : ids;
    if (selMag && !sel.includes(selMag[0])) selMag = null;
    sync(); paint();
  }
  // a field typed: what ("p" | "r" | "s" | "m"), axis 0-2, value (r in degrees)
  function setField(what, axis, value) {
    const v = Number(value);
    if (!Number.isFinite(v)) return false;
    if (what === "m") {
      const m = magOf(selMag);
      if (!m) return false;
      return step(() => { m.p[axis] = r6(v); }) !== false;
    }
    const it = itemOf(sel[0]);
    if (!it || !["p", "r", "s"].includes(what)) return false;
    step(() => {
      const p0 = it.p.slice(), r0 = it.r.slice();
      if (what === "s") { setSizeInto(it, axis, v, it.s.slice()); return; }      // (Even sizes: all three)
      it[what][axis] = r6(what === "r" ? v * DEG : v);
      carry(it, p0, r0, groupOf());      // (a place or a turn typed: the others go with it; a size is its own)
    });
    return true;
  }
  function nudge(axis, dir, fine) {
    const d = fine ? 0.01 : snap.move || 0.01;
    shift(axis === 0 ? dir * d : 0, axis === 1 ? dir * d : 0, axis === 2 ? dir * d : 0);
  }

  // ---- copy and paste (a design decision, 2026-11-19): the picked pieces, their
  // magnets and the pairs between them; pasted at the mouse (the editor's Paste), or beside the copied ones when the mouse is off the space
  let clip = null;      // {items, pairs, width, n}
  let mouseX = 0, mouseY = 0, mouseIn = false;
  function copy(ids = sel) {
    const set = new Set(ids.filter(itemOf));
    if (!set.size) return false;
    const items = bench.items.filter((it) => set.has(it.id));
    box.makeEmpty();
    for (const it of items) { const o = objs.get(it.id); if (o) box.expandByObject(o); }
    const width = box.isEmpty() ? 1 : box.max.x - box.min.x;
    clip = { items: JSON.parse(JSON.stringify(items)), pairs: JSON.parse(JSON.stringify(bench.pairs.filter((q) => set.has(q.a[0]) && set.has(q.b[0])))), width, n: 0,
      bottom: box.isEmpty() ? items[0].p[1] : box.min.y };
    return true;
  }
  // a copy of c (the clipboard, or another like it) onto the bench, moved by `by`: the new ones picked
  function pasteOf(c, by) {
    if (!c || !c.items.length) return null;
    const ids = step(() => {
      const idMap = new Map(), magMap = new Map();
      for (const src of c.items) {
        const it = JSON.parse(JSON.stringify(src));
        it.id = newId("p"); idMap.set(src.id, it.id);
        it.p = it.p.map((v, i) => r6(v + by[i]));
        for (const m of it.magnets) { const nid = newId("m"); magMap.set(src.id + "|" + m.id, nid); m.id = nid; }
        bench.items.push(it);
      }
      for (const q of c.pairs) {
        const a = [idMap.get(q.a[0]), magMap.get(q.a[0] + "|" + q.a[1])], b = [idMap.get(q.b[0]), magMap.get(q.b[0] + "|" + q.b[1])];
        if (a[0] && a[1] && b[0] && b[1]) bench.pairs.push({ a, b });
      }
      return c.items.map((src) => idMap.get(src.id));
    });
    if (ids) { selMag = null; select(ids); }
    return ids;
  }
  function paste() {
    if (!clip) return null;
    const s = mouseIn ? spotAt(mouseX, mouseY) : null, lead = clip.items[0];
    if (s) return pasteOf(clip, [s[0] - lead.p[0], s[1] - clip.bottom, s[2] - lead.p[2]]);
    clip.n++;
    return pasteOf(clip, [r6((clip.width + 0.5) * clip.n), 0, 0]);
  }
  // Duplicate (Ctrl+D, Copy): the picked ones again, just beside them; what was copied before stays copied
  function duplicate() {
    const keepClip = clip;
    if (!copy()) return null;
    const c = clip; clip = keepClip;
    const ids = pasteOf(c, [r6(c.width + 0.5), 0, 0]);
    return ids ? ids[0] : null;
  }
  function remove(ids = sel) {
    if (!ids.length) return;
    step(() => {
      bench.items = bench.items.filter((it) => !ids.includes(it.id));
      bench.pairs = bench.pairs.filter((q) => !ids.includes(q.a[0]) && !ids.includes(q.b[0]));
    });
    sel = []; selMag = null; sync(); paint();
  }
  function addMagnet(itemId, p, n = [0, 1, 0]) {
    const it = itemOf(itemId);
    if (!it) return null;
    const id = step(() => { const m = { id: newId("m"), p: p.map(r6), n: n.map(r6) }; it.magnets.push(m); return m.id; });
    if (id) { selMag = [itemId, id]; if (!sel.includes(itemId)) sel = [itemId]; sync(); paint(); }
    return id;
  }
  function removeMagnet(ref) {
    const it = itemOf(ref[0]);
    if (!it) return;
    step(() => {
      it.magnets = it.magnets.filter((m) => m.id !== ref[1]);
      bench.pairs = bench.pairs.filter((q) => !(q.a[0] === ref[0] && q.a[1] === ref[1]) && !(q.b[0] === ref[0] && q.b[1] === ref[1]));
    });
    if (selMag && selMag[0] === ref[0] && selMag[1] === ref[1]) selMag = null;
    sync(); paint();
  }
  // pair: a stays, b's piece is moved (as it is turned) so its magnet sits on a's
  function pair(a, b) {
    if (!magOf(a) || !magOf(b)) return false;
    if (a[0] === b[0]) { toast("Pick a magnet on another object.", "info"); return false; }
    let alone = false;
    step(() => {
      bench.pairs = bench.pairs.filter((q) => !(q.b[0] === b[0] && q.b[1] === b[1]));      // (a magnet follows one other at a time)
      alone = !moveTo(a, b, null);
      bench.pairs.push({ a: a.slice(), b: b.slice() });
    });
    if (alone) toast("These two were already joined through other pairs: only this object moved.", "info");
    return true;
  }
  // b's piece moved so its magnet sits on a's, and every piece paired to it with it (they keep their pairs). False: a's piece is among
  // them (already joined another way), so b's piece went alone
  function moveTo(a, b, skip) {
    const ib = itemOf(b[0]), ia = itemOf(a[0]);
    const group = joined([b[0]], skip);
    const p = alignedPlace(ia, magOf(a), ib, magOf(b));
    const d = [0, 1, 2].map((i) => p[i] - ib.p[i]);
    if (group.has(a[0])) { ib.p = p; return false; }
    for (const id of group) { const it = itemOf(id); it.p = it.p.map((v, i) => r6(v + d[i])); }
    return true;
  }
  function align(q) {
    const ib = itemOf(q.b[0]), ia = itemOf(q.a[0]);
    if (!ia || !ib) return;
    step(() => { moveTo(q.a, q.b, q); });
  }
  function unpair(q) { step(() => { bench.pairs = bench.pairs.filter((x) => x !== q); }); }
  function setMode(m) {
    if (!["move", "turn", "size", "magnet", "pair"].includes(m)) return false;
    mode = m; pairFirst = null;
    closeCtx();
    if (three) three.hover.visible = false;
    setHover(null);
    sync(); paint();
    return true;
  }
  let snapOff = false;      // (G, the editor's Grid snap: every step off, or back on)
  function applySnap() {
    if (!three) return;
    three.gizmo.setTranslationSnap(!snapOff && snap.move > 0 ? snap.move : null);
    three.gizmo.setRotationSnap(!snapOff && snap.turn > 0 ? snap.turn * DEG : null);
    three.gizmo.setScaleSnap(!snapOff && snap.size > 0 ? snap.size : null);
  }
  function setSnap(k, v) { snap[k] = Math.max(0, Number(v) || 0); local.set(SNAPKEY, snap); applySnap(); paintSnap(); }

  // ---- the mouse ----------------------------------------------------------------------------------------------------------------------------
  let hoverRaf = 0, hoverOn = false;
  function onDown(e) {
    if (!three) return;
    placeRect();
    closeCtx();
    three.canvas.focus({ preventScroll: true });
    if (e.button === 2 || e.button === 1) { e.preventDefault(); return; }      // (the view's: rightLook, make() above)
    if (e.button !== 0 || three.gizmo.dragging || three.gizmo.axis) return;
    const x = e.clientX, y = e.clientY;
    if (mode === "magnet") {
      const s = magnetSpot(x, y);
      if (s) addMagnet(s.item, s.p, s.n);
      return;
    }
    if (grab) { putDown(); return; }      // (a picked-up piece: a click puts it down)
    const m = magnetAt(x, y);
    const how = keymap.mouseIs("mAdd", e, "click") ? "toggle" : e.shiftKey;      // (the editor's Ctrl+click: in or out of the picked ones)
    if (mode === "pair") {
      if (!m) { toast(pairFirst ? "Click the magnet that moves (a ball on another object)." : "Click a magnet (a ball on an object). Magnet adds them.", "info", { ms: 2200 }); return; }
      if (!pairFirst) { pairFirst = m; selMag = m; sync(); paint(); return; }
      if (pairFirst[0] === m[0] && pairFirst[1] === m[1]) { pairFirst = null; paint(); return; }      // (the same one again: back to the first step)
      if (pairFirst[0] === m[0]) { toast("Pick a magnet on another object.", "info", { ms: 2000 }); return; }
      const a = pairFirst; pairFirst = null;
      if (pair(a, m)) { selMag = m; sel = [m[0]]; sync(); paint(); }
      return;
    }
    if (m) { selMag = m; select([m[0]], how); return; }
    const hit = hitAt(x, y);
    // (a plain click on one of several picked: they stay picked, it leads; so a double-click picks them all up, as the editor's)
    if (hit) {
      const id = hit.object.parent.userData.item;
      if (!how && sel.length > 1 && sel.includes(id)) select([id, ...sel.filter((x) => x !== id)]);
      else select([id], how);
    }
    else if (!how) { selMag = null; select([]); }
  }

  // ---- picked up (the editor's Pick up: a double-click on a piece, or Enter): the picked pieces and theirs follow the mouse over the level
  // they are at, on the Move step unless No Snap (Ctrl) is held; a click puts them down, one undo step; Esc puts them back
  let grab = null;      // {ids, off: [x, z] from the lead to the mouse's spot, y}
  let grabRaf = 0;
  function pickUp(x, y) {
    if (!three) return false;
    if (grab) { putDown(); return true; }
    if (!sel.length) { const hit = hitAt(x, y); if (!hit) return false; select([hit.object.parent.userData.item]); }
    const lead = objs.get(sel[0]);
    if (!lead) return false;
    flushLive();
    const ids = joined(sel);
    grab = { ids, y: lead.position.y, off: null };
    three.gizmo.detach();
    if (floorAt(x, y, grab.y, v2)) grab.off = [lead.position.x - v2.x, lead.position.z - v2.z];
    paint();
    return true;
  }
  // (the spot on the flat at height y under a screen point, into out: false when the line never meets it)
  function floorAt(x, y, h0, out) {
    setRay(x, y);
    const d = ray.ray.direction, o = ray.ray.origin;
    if (Math.abs(d.y) < 1e-6) return false;
    const t = (h0 - o.y) / d.y;
    if (t <= 0) return false;
    out.set(o.x + d.x * t, h0, o.z + d.z * t);
    return true;
  }
  function grabFollow() {
    grabRaf = 0;
    if (!grab || !three) return;
    const lead = objs.get(sel[0]);
    if (!lead) return;
    grab.y = lead.position.y;      // (raised or lowered while held: it stays at its new height)
    if (!floorAt(mouseX, mouseY, grab.y, v2)) return;
    if (!grab.off) grab.off = [lead.position.x - v2.x, lead.position.z - v2.z];
    let nx = v2.x + grab.off[0], nz = v2.z + grab.off[1];
    const st = snap.move;
    if (st > 0 && !snapOff && !(input && input.held("free"))) { nx = Math.round(nx / st) * st; nz = Math.round(nz / st) * st; }
    liveMove(grab.ids, mD.makeTranslation(nx - lead.position.x, 0, nz - lead.position.z));
  }
  function putDown() { if (!grab) return; grab = null; if (grabRaf) cancelAnimationFrame(grabRaf), grabRaf = 0; flushLive(); }
  function putBack() {
    if (!grab) return;
    grab = null; if (grabRaf) cancelAnimationFrame(grabRaf), grabRaf = 0;
    if (live) { clearTimeout(live.t); live = null; if (three) three.pairLines.visible = true; }      // (the bench never changed: drawn from it again)
    sync(); paint();
  }
  // B (the editor's Move to the mouse): the picked ones, their bottom on the spot under the mouse
  function bringToMouse() {
    const lead = sel[0] && objs.get(sel[0]);
    if (!lead || !mouseIn) return false;
    const s = spotAt(mouseX, mouseY);
    if (!s) return false;
    box.makeEmpty();
    for (const id of joined(sel)) { const o = objs.get(id); if (o) box.expandByObject(o); }
    shift(s[0] - lead.position.x, s[1] - box.min.y, s[2] - lead.position.z, 0);
    return true;
  }
  // THE EDITOR'S ACTIONS (edit/input.js, the user's own keys from keymap.js), taken here while the Studio shows; the editor's own are muted
  let input = null, inputOffs = [];
  function startInput() {
    if (input) return;
    input = createInput({ view: () => (three ? three.canvas : null) });
    const turnStep = () => { const ms = settingsOf(); return ms.turnStep || ms.turn || 90; };
    const vStep = (d) => (settingsOf().vStep || 0.25) / (d.precise ? 4 : 1);
    const wheelRest = (d) => (d.source === "wheel" ? WHEEL_REST_MS : 120);
    const on = (a, fn) => inputOffs.push(input.on(a, (d) => (isOpen() && three ? fn(d) === true : false)));
    on("turnLeft", (d) => spin(d.precise ? 5 : turnStep(), 120));
    on("turnRight", (d) => spin(-(d.precise ? 5 : turnStep()), 120));
    on("spinLeft", (d) => spin(wheelDeg(d)));
    on("spinRight", (d) => spin(-wheelDeg(d)));
    on("raise", (d) => shift(0, vStep(d), 0, wheelRest(d)));
    on("lower", (d) => shift(0, -vStep(d), 0, wheelRest(d)));
    on("cycleMode", () => { setMode(mode === "move" ? "turn" : mode === "turn" ? "size" : "move"); return true; });
    on("pick", (d) => pickUp(d.x ?? mouseX, d.y ?? mouseY));
    on("cancel", () => { if (grab) { putBack(); return true; } return false; });
    on("delete", () => { if (selMag) removeMagnet(selMag); else remove(); return true; });
    on("duplicate", () => { duplicate(); return true; });
    on("bringToMouse", () => bringToMouse());
    on("menu", (d) => menuAt(d));
    if (input.mute) inputOffs.push(input.mute((action, e) => !!(e && e.target && e.target.closest && e.target.closest(AWAY))));
    on("gridSnap", () => { snapOff = !snapOff; applySnap(); paintSnap(); toast(snapOff ? "Snap off" : "Snap on", "info", { ms: 1200 }); return true; });
    on("aimArrows", () => { three.gizmo.setSpace("world"); draw(); toast("Arrows face the world", "info", { ms: 1200 }); return true; });
    on("worldArrows", () => { three.gizmo.setSpace("local"); draw(); toast("Arrows follow the object", "info", { ms: 1200 }); return true; });
  }
  function stopInput() { for (const off of inputOffs) off(); inputOffs = []; if (input) input.dispose(); input = null; }

  function onMove(e) {
    if (!three) return;
    mouseX = e.clientX; mouseY = e.clientY; mouseIn = true;
    if (grab) { if (!grabRaf) grabRaf = requestAnimationFrame(grabFollow); return; }      // (once a frame at most)
    hoverOn = true;
    if (!hoverRaf) hoverRaf = requestAnimationFrame(hoverTick);      // (once a frame at most: a big object's ray costs)
  }
  // what is under the mouse, once a frame while it moves: lit in the view and on its row. Nothing is made unless what is under it changed
  function hoverTick() {
    hoverRaf = 0;
    if (!three || !hoverOn || !isOpen() || grab || scrub || three.look.on || three.gizmo.dragging) return;
    if (mode === "magnet") {
      const hit = spotInto(mouseX, mouseY, three.hover.position);
      three.hover.visible = !!hit;
      hoverView(hit ? hit.object.parent.userData.item : null, null);
      draw();
      return;
    }
    if (three.gizmo.axis) { hoverView(null, null); return; }      // (over the arrows: they light up themselves)
    const ball = ballAt(mouseX, mouseY);
    if (ball) { hoverView(ball.parent.userData.item, ball.userData.mag); return; }
    const hit = hitAt(mouseX, mouseY);
    hoverView(hit ? hit.object.parent.userData.item : null, null);
  }
  function hoverView(id, magId) {
    if (!id) { if (hover && hover.from === "view") setHover(null); return; }
    if (hover && hover.from === "view" && hover.items[0] === id && (hover.mag ? hover.mag[1] : null) === magId) return;
    setHover({ items: [id], mag: magId ? [id, magId] : null, from: "view" });
  }
  function onUp() { /* (a look's release: rightLook) */ }
  // THE VIEW'S DRAG (right: look in Fly, turn around in Orbit; Shift+right or the middle button: move the view) is the editor's own rightLook
  // (../rightlook.js), so it ends as the editor's does: the mouse leaving the window, the button let go anywhere, focus lost. It held the pointer
  // before, the editor's old bug: moving with W A S D while dragging the view, the mouse leaving the window locked movement in
  // that direction (seen in testing, 2026-11-19)
  let panning = false;
  const lookWants = (e) => {
    if (!three || (e.button !== 2 && e.button !== 1)) return false;
    panning = e.button === 1 || e.shiftKey || three.view !== "3d";
    return true;
  };
  function lookBy(dx, dy) {
    if (!three) return;
    const o = three.orbit;
    if (panning) {      // (the view moves with the mouse: as far as the mouse moved, at the target's distance)
      const per = three.view === "3d" ? 2 * o.dist * Math.tan(25 * DEG) / (three.canvas.clientHeight || 1) : (three.cam.top - three.cam.bottom) / (three.canvas.clientHeight || 1);
      three.cam.updateMatrixWorld();
      v1.setFromMatrixColumn(three.cam.matrixWorld, 0).multiplyScalar(-dx * per);
      v2.setFromMatrixColumn(three.cam.matrixWorld, 1).multiplyScalar(dy * per);
      (camMode === "fly" && three.view === "3d" ? three.fly.pos : o.target).add(v1).add(v2);
    } else if (camMode === "fly") {      // (the editor's look: turns in place, camera.js LOOK)
      three.fly.yaw -= dx * LOOK; three.fly.pitch = Math.max(-1.55, Math.min(1.55, three.fly.pitch - dy * LOOK));
    } else { o.yaw -= dx * 0.008; o.pitch = Math.max(-1.5, Math.min(1.5, o.pitch + dy * 0.008)); }
    if (!flyRaf) placeCamera();      // (while flying, the fly frame draws it)
  }
  function onWheel(e) {
    if (!three) return;
    e.preventDefault();
    const o = three.orbit, k = Math.exp(Math.sign(e.deltaY) * (e.ctrlKey ? 0.04 : 0.12));
    const s = spotAt(e.clientX, e.clientY);
    if (camMode === "fly" && three.view === "3d") {      // (fly: along the mouse's line, a share of the way to what is under it: fine close up, quick far off)
      const f = three.fly.pos, d = s ? Math.hypot(s[0] - f.x, s[1] - f.y, s[2] - f.z) : o.dist;
      const by = Math.max(0.02, d * (e.ctrlKey ? 0.05 : 0.15)) * (e.deltaY < 0 ? 1 : -1);
      setRay(e.clientX, e.clientY);
      f.addScaledVector(ray.ray.direction, by);
      o.dist = Math.max(0.5, Math.min(2000, d - by));      // (what a pan carries, near what is looked at)
      placeCamera();
      return;
    }
    // (toward the mouse: the target slides toward the spot under it as the view closes in)
    if (s && k < 1) { v1.set(...s); o.target.lerp(v1, 1 - k); }
    o.dist = Math.max(0.2, Math.min(2000, o.dist * k));
    placeCamera();
  }
  function onKeyUp(e) { if (flyKeys.has(e.code)) { e.stopPropagation(); } flyKey(e, false); }
  function letGo() { flyKeys.clear(); if (flyRaf) cancelAnimationFrame(flyRaf); flyRaf = 0; if (three && three.look) three.look.stop(); }
  const onHidden = () => { if (document.hidden) letGo(); };
  // (a dialog or a menu over the page has its own keys: Esc shuts it, arrows move in it, Delete is never an object's)
  const AWAY = ".oe-dialog, [role=dialog], .menu, .std-ctx";
  function onKey(e) {
    if (!isOpen() || !three) return;
    const t = e.target, k = e.key, ctrl = e.ctrlKey || e.metaKey;
    if (t && t.closest && t.closest(AWAY)) return;
    if (k === "Escape" && scrub) { cancelScrub(); e.preventDefault(); e.stopPropagation(); return; }
    if (k === "Escape" && ctx) { closeCtx(); e.preventDefault(); e.stopPropagation(); return; }
    if (keymap.match(e, ["save"])) { e.preventDefault(); e.stopPropagation(); if (!e.repeat) save(); return; }      // (Ctrl+S: the tile, while the Studio shows)
    if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
    const inList = !!(t && t.closest && t.closest(".std-list"));      // (the Bench list: its arrows pick, it takes them itself)
    let done = true;
    if (flyKey(e, true)) done = true;      // (the editor's camera under the page does not fly too: the key stops here)
    else {
      // (the editor's Edit and Camera keys, the user's own (keymap.js); Q / E, Page Up / Down, R, G, B, X, Delete, Ctrl+D, Enter are the action
      // layer's, startInput above, and never get here when taken)
      const c = keymap.match(e, ["undo", "redo", "copy", "cut", "paste", "frame", "recenter"]);
      if (c === "undo") undo();
      else if (c === "redo" || (ctrl && (k === "y" || k === "Y"))) redo();
      else if (c === "copy") { if (copy()) toast(`Copied ${sel.length === 1 ? "1 object" : sel.length + " objects"}`, "info", { ms: 1200 }); }
      else if (c === "cut") { if (copy()) remove(); }
      else if (c === "paste") paste();
      else if (c === "frame") frame(sel);
      else if (c === "recenter") frame([]);
      else if (k === "Backspace") { if (selMag) removeMagnet(selMag); else remove(); }
      else if (k === "Escape") {
        if (grab) putBack();
        else if (mode === "pair" && pairFirst) { pairFirst = null; paint(); }      // (back a step)
        else if (mode === "magnet" || mode === "pair") setMode("move");
        else if (selMag) { selMag = null; sync(); paint(); }
        else select([]);
      }
      else if (inList) done = false;
      else if (k === "ArrowLeft") nudge(0, -1, e.shiftKey);
      else if (k === "ArrowRight") nudge(0, 1, e.shiftKey);
      else if (k === "ArrowUp") nudge(2, -1, e.shiftKey);
      else if (k === "ArrowDown") nudge(2, 1, e.shiftKey);
      else done = false;
    }
    if (done) { e.preventDefault(); e.stopPropagation(); }
  }

  // ---- save as a tile (stage 2; a design decision, 2026-11-19: a group saved as a new named tile for any category, with its
  // own Save as button): the bench becomes one of My pieces (oot/capture.py studio_piece), in the Pieces tab picked, with a picture taken here. It places as
  // one merged piece (the biggest is its anchor, the rest its parts) and breaks apart as one; Open brings it back onto the bench as it was saved.
  const SAVE_TABS = ["structures", "props", "platforms", "climbing", "doors", "hazards", "switches", "treasure", "plants", "cliffs", "enemies"];
  // pieces a tile cannot hold yet (they need more than a place: their own companions, a character, a box's own rules): left out, and said so
  const special = (k) => !!(k && ((Array.isArray(k.companions) && k.companions.length) || k.character || k.loadZone || k.lightZone || k.cutBox || k.walkBox || k.oob || k.spot));
  function tileItems() {
    const ok = [], left = [];
    for (const it of bench.items) {
      const k = it.kit ? maker.piece(it.kit) : null;
      if (special(k)) { left.push(it.name); continue; }
      ok.push(it);
    }
    return { ok, left };
  }
  // the world box of an item as drawn (its kit box, turned and sized, while its model is still on the way)
  function itemBox(it, out) {
    const o = objs.get(it.id);
    if (o && o.children.some((c) => c.isMesh && !c.userData.mag)) {
      out.makeEmpty();
      for (const c of o.children) if (c.isMesh && !c.userData.mag) out.expandByObject(c);
      return out;
    }
    const k = it.kit ? maker.piece(it.kit) : null, b = k && Array.isArray(k.bounds) ? k.bounds : [[-0.5, 0, -0.5], [0.5, 1, 0.5]];
    return out.set(v1.fromArray(b[0]), v2.fromArray(b[1])).applyMatrix4(matrixOf(it));
  }
  // the picture: the pieces alone (no grid, boxes, magnets or arrows) from a three-quarter view, on nothing, 192 px as the Pieces tiles' (thumbs.js)
  async function shootTile(items) {
    if (!three) return null;
    const RT = 384, OUT = 192;
    box.makeEmpty();
    for (const it of items) box.union(itemBox(it, box2));
    if (box.isEmpty()) return null;
    const c = box.getCenter(new THREE.Vector3()), radius = Math.max(0.05, box.getSize(new THREE.Vector3()).length() / 2);
    const cam = new THREE.PerspectiveCamera(30, 1, radius / 50, radius * 50);
    cam.position.copy(c).addScaledVector(new THREE.Vector3(0.75, 0.6, 1).normalize(), (radius / Math.sin(15 * DEG)) * 1.02);
    cam.lookAt(c); cam.updateMatrixWorld();
    const keep = new Set(items.map((it) => it.id)), hidden = [];
    for (const ch of three.scene.children) {
      if (ch.isLight || (ch.userData.item && keep.has(ch.userData.item)) || !ch.visible) continue;
      ch.visible = false; hidden.push(ch);
    }
    const balls = []; for (const id of keep) { const o = objs.get(id); if (o) for (const ch of o.children) if (ch.userData.mag && ch.visible) { ch.visible = false; balls.push(ch); } }
    const r = three.renderer, bg = three.scene.background, rt = new THREE.WebGLRenderTarget(RT, RT);      // (drawn at twice the size, then shrunk: smooth edges, as thumbs.js)
    rt.texture.colorSpace = THREE.SRGBColorSpace;
    const px = new Uint8Array(RT * RT * 4), was = r.getClearAlpha();
    try {
      three.scene.background = null;
      r.setRenderTarget(rt); r.setClearColor(0x000000, 0); r.clear(); r.render(three.scene, cam);
      r.readRenderTargetPixels(rt, 0, 0, RT, RT, px);
    } finally {
      r.setRenderTarget(null); r.setClearColor(0x000000, was); three.scene.background = bg;
      for (const ch of hidden) ch.visible = true;
      for (const ch of balls) ch.visible = true;
      rt.dispose(); draw();
    }
    const img = new ImageData(RT, RT), row = RT * 4;
    for (let y = 0; y < RT; y++) img.data.set(px.subarray((RT - 1 - y) * row, (RT - y) * row), y * row);
    const big = document.createElement("canvas"); big.width = big.height = RT; big.getContext("2d").putImageData(img, 0, 0);
    const out = document.createElement("canvas"); out.width = out.height = OUT;
    const ctx = out.getContext("2d"); ctx.imageSmoothingQuality = "high"; ctx.drawImage(big, 0, 0, OUT, OUT);
    const url = out.toDataURL("image/png");
    return url.slice(url.indexOf(",") + 1);
  }
  // the body POST /api/mine/studio takes, for the bench as it is
  async function tileBody(name, tab) {
    const { ok, left } = tileItems();
    if (!ok.length) return { left, body: null };
    let anchor = 0, best = -1;
    ok.forEach((it, i) => { itemBox(it, box2); const s = box2.getSize(v1), vol = s.x * s.y * s.z; if (vol > best + 1e-9) { best = vol; anchor = i; } });
    const at = ok[anchor].p;
    box.makeEmpty();
    for (const it of ok) box.union(itemBox(it, box2));
    const bounds = [box.min.toArray().map((v, i) => r6(v - at[i])), box.max.toArray().map((v, i) => r6(v - at[i]))];
    const items = ok.map((it) => {
      const k = it.kit ? maker.piece(it.kit) : null;
      return { type: it.type, p: it.p, r: it.r, s: it.s, dynamic: k && k.dynamic ? JSON.parse(JSON.stringify(k.dynamic)) : {}, kit: it.kit || undefined };
    });
    return { left, body: { name, tab, items, anchor, bounds, studio: { items: JSON.parse(JSON.stringify(bench.items)), pairs: JSON.parse(JSON.stringify(bench.pairs)) },
      png: await shootTile(ok).catch(() => null) } };
  }
  async function saveTile(name, tab) {
    const sig = benchSig();      // (the bench as it is sent: tileBody takes it before its picture is drawn)
    const { left, body } = await tileBody(name, tab);
    if (!body) throw new Error(left.length ? "Those objects can't go in a tile yet." : "Put some objects on the bench first.");
    const r = await api.post("/api/mine/studio", body);
    setSaved({ id: r.piece.id, name: r.piece.name, tab: r.piece.tab, sig });
    try {
      if (changes.snap && changes.snap.placer && changes.snap.placer.reloadKit) await changes.snap.placer.reloadKit();
      else await maker.loadKit(true);
    } catch (e) { toast(`The Objects list did not reload: ${e.message}`, "warn"); }
    const tabName = ((maker.kit && maker.kit.tabs) || []).find((t) => t.id === r.piece.tab);
    toast(`Saved “${r.piece.name}” in ${tabName ? tabName.label : r.piece.tab}: ${body.items.length} object${body.items.length === 1 ? "" : "s"}.`
      + (left.length ? ` Left out (not in tiles yet): ${[...new Set(left)].join(", ")}.` : ""), left.length ? "warn" : "info", { ms: 7000 });
    paint();
    return r.piece;
  }
  // Save (Ctrl+S): over the tile the bench came from, else Save as. One at a time: a second press while it saves waits for the first
  let saving = null;
  function save() {
    if (saving) return saving;
    if (!bench.items.length) { toast("Put some objects on the bench first.", "info"); return Promise.resolve(null); }
    if (!savedAs) { saveAs(); return Promise.resolve(null); }
    saving = saveTile(savedAs.name, savedAs.tab).catch((e) => { toast(`Not saved: ${e.message}`, "error"); return null; }).finally(() => { saving = null; paint(); });
    paint();
    return saving;
  }
  let asking = null;
  function saveAs() {
    if (asking) asking.close("again");
    if (!bench.items.length) { toast("Put some objects on the bench first.", "info"); return null; }
    const tabs = ((maker.kit && maker.kit.tabs) || []).filter((t) => SAVE_TABS.includes(t.id));
    const nameIn = h("input.oe-input", { type: "text", maxlength: "40", value: savedAs ? savedAs.name : "", placeholder: "Name", "aria-label": "Name", "data-k": "studio-save-name" });
    const tabIn = h("select.oe-input", { "aria-label": "Objects tab", "data-k": "studio-save-tab" },
      ...(tabs.length ? tabs : SAVE_TABS.map((id) => ({ id, label: id }))).map((t) => h("option", { value: t.id }, t.label)));
    tabIn.value = savedAs ? savedAs.tab : "structures";
    const { left } = tileItems();
    const err = h("div.oe-warn", { hidden: true, role: "alert" });
    const over = h("div.std-over", { hidden: true, "data-k": "studio-save-over" });      // (a name another tile has: said before Save, and Save says Replace)
    const body = h("div.oe-makepiece",
      h("p", `${bench.items.length - left.length} object${bench.items.length - left.length === 1 ? "" : "s"} become one tile in Objects.`),
      h("label.oe-mp-row", h("span.oe-mp-label", "Name"), nameIn),
      h("label.oe-mp-row", h("span.oe-mp-label", "Tab"), tabIn), over,
      ...(left.length ? [h("div.oe-muted", `Left out, not in tiles yet: ${[...new Set(left)].join(", ")}.`)] : []),
      h("div.oe-muted", "Logic connections between them are not kept yet."), err);
    const sameAs = (nm) => (nm && maker.kit ? maker.kit.pieces.find((p) => p.studioTile && String(p.name).toLowerCase() === nm.toLowerCase()) : null);
    let busy = false;
    const go = async () => {
      if (busy) return false;
      const nm = nameIn.value.trim();
      if (!nm) { err.textContent = "Give it a name."; err.hidden = false; nameIn.focus(); return false; }
      busy = true;
      const btn = asking && asking.el.querySelector(".oe-primary");
      if (btn) { btn.disabled = true; btn.textContent = "Saving…"; }
      try { await saveTile(nm, tabIn.value); } catch (e) { err.textContent = e.message; err.hidden = false; busy = false; check(); if (btn) btn.disabled = false; return false; }
      return true;
    };
    asking = dialog({ title: "Save as tile", body, buttons: [{ label: "Cancel" }, { label: "Save", primary: true, onclick: go }], onClose: () => { asking = null; } });
    const primary = asking.el.querySelector(".oe-primary");
    function check() {
      const same = sameAs(nameIn.value.trim()), other = !!(same && (!savedAs || same.id !== savedAs.id));
      over.hidden = !other;
      if (other) over.textContent = `A tile called “${same.name}” is there already: saving replaces it.`;
      if (primary && !busy) primary.textContent = other ? "Replace" : "Save";
      err.hidden = true;
    }
    nameIn.addEventListener("input", check);
    nameIn.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); go().then((ok) => { if (ok && asking) asking.close("saved"); }); } });
    check();
    setTimeout(() => { try { nameIn.focus(); nameIn.select(); } catch (e) { /* */ } }, 0);
    return asking;
  }
  // the tiles made here, to open again: a menu under the Open button
  const studioTiles = () => ((maker.kit && maker.kit.pieces) || []).filter((p) => p.studioTile && p.studio && Array.isArray(p.studio.items));
  function openTile(id) {
    const p = studioTiles().find((x) => x.id === id);
    if (!p) return false;
    step(() => { const b = clean({ items: p.studio.items, pairs: p.studio.pairs, next: bench.next }); bench.items = b.items; bench.pairs = b.pairs; bench.next = Math.max(bench.next, b.next); });
    setSaved({ id: p.id, name: p.name, tab: p.tab, sig: sigOf() });
    sel = []; selMag = null; sync(); paint();
    need(bench.items.map((it) => it.type)).then(() => { if (three) frame([]); });
    return true;
  }
  // a change that takes the whole bench (Open, Clear): done at once, said in a notice with Undo, which also puts back the name it had. Undo there
  // only while nothing else changed after it (else Ctrl+Z, step by step)
  function wholeBench(fn, said) {
    const had = bench.items.length, prev = savedAs ? { ...savedAs } : null;
    if (fn() === false) return false;
    if (!had) return true;
    const at = rev;
    toast(said, "info", { ms: 8000, actions: [{ label: "Undo", fn: () => {
      if (rev !== at) { toast("Other changes came after it: use Undo on the bar, step by step.", "info"); return; }
      undo(); setSaved(prev); paint();
    } }] });
    return true;
  }
  function openTileAsked(id) {
    const p = studioTiles().find((x) => x.id === id);
    if (!p) return false;
    return wholeBench(() => openTile(id), `Opened “${p.name}”. What was on the bench is one Undo away.`);
  }
  function clearBench() {
    if (!bench.items.length) return false;
    return wholeBench(() => { step(() => { bench.items = []; bench.pairs = []; }); setSaved(null); sel = []; selMag = null; sync(); paint(); }, "Bench cleared.");
  }
  function deleteTile(p) {
    const d = dialog({ title: "Delete tile", body: h("div", h("p", h("b", p.name)), h("p", "The tile goes from Objects. Objects already placed from it stay. This can't be undone.")),
      buttons: [{ label: "Cancel" }, { label: "Delete", danger: true, onclick: async () => {
        try {
          await api.post("/api/mine/delete", { id: p.id });
          await maker.loadKit(true);
          if (savedAs && savedAs.id === p.id) setSaved(null);
          toast(`Deleted “${p.name}”.`, "info");
          paint();
        } catch (e) { toast(e.message, "error"); return false; }
        return true;
      } }] });
    return d;
  }
  function showOpen(btn) {
    openMenu(btn, (box) => {
      const list = studioTiles().slice().sort((a, b) => String(a.name).localeCompare(String(b.name)));
      box.append(h("div.mh", list.length ? `Tiles made here · ${list.length}` : "Tiles made here"));
      if (!list.length) { box.append(h("div.std-onone", "None yet. Save as makes one from the bench.")); return; }
      const scroll = h("div.std-oscroll");
      for (const p of list) {
        const n = p.studio.items.length, tab = ((maker.kit && maker.kit.tabs) || []).find((t) => t.id === p.tab);
        const cur = savedAs && savedAs.id === p.id;
        scroll.append(h("div.std-orow" + (cur ? ".on" : ""),
          h("button.mi.std-oname", { type: "button", role: "menuitem", "data-k": "studio-open-tile", "data-tip": `${p.name}\n${n} object${n === 1 ? "" : "s"} · ${tab ? tab.label : p.tab}${cur ? " · on the bench now" : ""}`,
            onclick: () => { closeMenu(); openTileAsked(p.id); } },
            h("span.std-oname-t", p.name), h("span.r", String(n))),
          h("button.std-x", { type: "button", "aria-label": `Delete ${p.name}`, "data-tip": "Delete this tile", "data-k": "studio-del-tile",
            onclick: () => { closeMenu(); deleteTile(p); } }, svgSpan(ICONS.trash))));
      }
      box.append(scroll);
    }, { alignRight: true, cls: "std-openmenu", width: 280 });
  }

  // ---- the right-click menu (the editor's: edit/input.js "menu", a right click that does not move; Shift+F10 or the Menu key in the middle) --------
  let ctx = null;
  function closeCtx() { if (!ctx) return; ctx.remove(); ctx = null; removeEventListener("pointerdown", ctxAway, true); }
  const ctxAway = (e) => { if (ctx && !ctx.contains(e.target)) closeCtx(); };
  function ctxItem(label, fn, { cmd = null, danger = false, off = false, k } = {}) {
    const key = cmd ? keymap.wordsOf(cmd) : "";
    return h("button.oe-pm-item" + (danger ? ".oe-pm-danger" : ""), { type: "button", role: "menuitem", disabled: off, "data-k": k ? `studio-ctx-${k}` : undefined,
      onclick: () => { closeCtx(); fn(); } }, h("span.oe-pm-label", label), key ? h("span.oe-pm-key", key) : null);
  }
  function menuAt(d) {
    if (!three || !isOpen()) return false;
    closeCtx(); closeMenu();
    const r = three.rect || (placeRect(), three.rect);
    const x = d && d.x !== undefined ? d.x : r.left + r.width / 2, y = d && d.y !== undefined ? d.y : r.top + r.height / 2;
    const byMouse = d && d.x !== undefined;
    if (grab) return false;
    const m = byMouse ? magnetAt(x, y) : null;
    const hit = byMouse && !m ? hitAt(x, y) : null;
    const id = m ? m[0] : hit ? hit.object.parent.userData.item : null;
    if (id && !sel.includes(id)) { selMag = m; select([id]); }
    else if (m) { selMag = m; sync(); paint(); }
    const items = [];
    let head = null;
    if (m) {
      const it = itemOf(m[0]), i = it ? it.magnets.findIndex((q) => q.id === m[1]) : -1;
      head = `Magnet ${i + 1} · ${it ? it.name : ""}`;
      items.push(ctxItem("Pair from Here", () => { setMode("pair"); pairFirst = m.slice(); selMag = m.slice(); sync(); paint(); }, { k: "pair" }));
      items.push(ctxItem("Remove Magnet", () => removeMagnet(m), { cmd: "delete", danger: true, k: "unmagnet" }));
      items.push(h("div.oe-pm-sep"));
    }
    if (sel.length && (id || !byMouse)) {
      const lead = itemOf(sel[0]), grp = joined(sel);
      head = head || (sel.length === 1 ? lead.name : `${sel.length} objects`);
      if (hit && !m) {
        const spot = magnetSpot(x, y);
        if (spot) items.push(ctxItem("Magnet Here", () => addMagnet(spot.item, spot.p, spot.n), { k: "magnet" }));
      }
      items.push(ctxItem("Frame", () => frame(sel), { cmd: "frame", k: "frame" }));
      items.push(ctxItem("Pick Up", () => pickUp(x, y), { cmd: "pick", k: "pickup" }));
      if (grp.size > sel.length) items.push(ctxItem(`Pick Joined (${grp.size})`, () => select([...grp]), { k: "joined" }));
      items.push(h("div.oe-pm-sep"));
      items.push(ctxItem("Copy", () => copy(), { cmd: "copy", k: "copy" }));
      if (clip) items.push(ctxItem("Paste", () => paste(), { cmd: "paste", k: "paste" }));
      items.push(ctxItem("Duplicate", () => duplicate(), { cmd: "duplicate", k: "dup" }));
      items.push(h("div.oe-pm-sep"));
      items.push(ctxItem(sel.length === 1 ? "Remove" : `Remove ${sel.length}`, () => remove(), { cmd: "delete", danger: true, k: "remove" }));
    } else if (!m) {
      if (!bench.items.length && !clip) return false;
      head = "Bench";
      if (clip) items.push(ctxItem("Paste Here", () => paste(), { cmd: "paste", k: "paste" }));
      if (bench.items.length) {
        items.push(ctxItem("Frame All", () => frame([]), { cmd: "recenter", k: "frameall" }));
        items.push(ctxItem("Pick All", () => select(bench.items.map((it) => it.id)), { k: "all" }));
      }
    }
    while (items.length && items[items.length - 1].classList.contains("oe-pm-sep")) items.pop();
    if (!items.length) return false;
    ctx = h("div.oe-pmenu.std-ctx", { role: "menu", "aria-label": head || "Object Studio", tabindex: "-1", "data-k": "studio-ctx", oncontextmenu: (e) => e.preventDefault(),
      onkeydown: (e) => {
        const list = [...ctx.querySelectorAll(".oe-pm-item:not([disabled])")], i = list.indexOf(document.activeElement);
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); e.stopPropagation(); const n = list.length; (list[((i < 0 ? (e.key === "ArrowDown" ? -1 : 0) : i) + (e.key === "ArrowDown" ? 1 : -1) + n) % n] || list[0]).focus(); }
        else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeCtx(); if (three) three.canvas.focus({ preventScroll: true }); }
      } },
      h("div.oe-pm-top", h("div.oe-pm-title", { "data-tip": head || "" }, head || "")), h("div.oe-pm-list", ...items));
    document.body.append(ctx);
    const W = innerWidth, H = innerHeight, b = ctx.getBoundingClientRect();
    ctx.style.left = `${Math.max(8, Math.min(x + 4, W - b.width - 8))}px`;
    ctx.style.top = `${Math.max(8, Math.min(y + 4, H - b.height - 8))}px`;
    const first = ctx.querySelector(".oe-pm-item:not([disabled])");
    if (first && !byMouse) first.focus(); else ctx.focus({ preventScroll: true });
    setTimeout(() => { if (ctx) addEventListener("pointerdown", ctxAway, true); }, 0);
    return true;
  }

  // ---- typed numbers and dragged letters ---------------------------------------------------------------------------------------------------
  // what: "p" place (m), "r" turn (°), "s" size (×), "m" the picked magnet's place (m). A field shows its value; typing and Enter (or leaving it) sets it;
  // Esc puts back what it showed; ↑ / ↓ step it by the Snap step (a tenth with Shift). The axis letter beside it drags the value (a scrub): left and
  // right, on the Snap step unless No Snap (Ctrl) is held, a tenth as fast with Shift; one undo step, Esc while dragging puts it back
  const DIGITS = { p: 3, r: 2, s: 3, m: 3 };
  const UNIT = { p: "m", r: "°", s: "×", m: "m" };
  const num = (v, d) => { const x = Math.round(v * 10 ** d) / 10 ** d; return (Object.is(x, -0) ? 0 : x).toString(); };
  const stepOf = (what) => (what === "r" ? (snap.turn && !snapOff ? snap.turn : 1) : what === "s" ? (snap.size && !snapOff ? snap.size : 0.01) : (snap.move && !snapOff ? snap.move : 0.01));
  const parseNum = (s) => { const t = String(s).trim().replace(",", ".").replace(/^\+/, ""); return t === "" || t === "-" ? NaN : Number(t); };
  function valuesOf(what) {      // (the value as it is now: drawn (it may be moving), else the bench's)
    if (what === "m") { const m = magOf(selMag); return m ? m.p : null; }
    const it = itemOf(sel[0]);
    if (!it) return null;
    return what === "r" ? it.r.map((v) => v / DEG) : it[what];
  }
  const fieldIn = { p: [], r: [], s: [], m: [] };      // (the fields shown now, by what and axis: set as they are made)
  function axisField(what, i) {
    const inp = h("input.std-num", { type: "text", inputmode: "decimal", autocomplete: "off", spellcheck: "false", "data-k": `studio-${what}${i}`, "aria-label": `${{ p: "Place", r: "Turn", s: "Size", m: "Magnet" }[what]} ${"XYZ"[i]}` });
    let shown = "";
    inp.addEventListener("focus", () => { shown = inp.value; inp.select(); });
    inp.addEventListener("change", () => {
      const v = parseNum(inp.value);
      if (!Number.isFinite(v)) { inp.value = shown; inp.classList.add("bad"); setTimeout(() => inp.classList.remove("bad"), 600); return; }
      if (setField(what, i, v)) { const vals = valuesOf(what); if (vals) inp.value = num(vals[i], DIGITS[what]); }      // (as it is kept: "1,25" reads 1.25)
      shown = inp.value;
    });
    inp.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter") { e.preventDefault(); inp.blur(); }
      else if (e.key === "Escape") { e.preventDefault(); inp.value = shown; inp.blur(); }
      else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        e.preventDefault();
        const v = parseNum(inp.value), st = stepOf(what) / (e.shiftKey ? 10 : 1), base = Number.isFinite(v) ? v : 0;
        const next = r6((Math.round(base / st) + (e.key === "ArrowUp" ? 1 : -1)) * st);
        if (setField(what, i, next)) { const vals = valuesOf(what); inp.value = vals ? num(vals[i], DIGITS[what]) : num(next, DIGITS[what]); shown = inp.value; inp.select(); }
      }
    });
    inp.addEventListener("blur", () => { if (!Number.isFinite(parseNum(inp.value))) inp.value = shown; });
    fieldIn[what][i] = inp;
    const letter = h("b.std-axl", { "data-axis": "xyz"[i], "data-k": `studio-scrub-${what}${i}`, "data-tip": `Drag left or right to change ${"XYZ"[i]}. Shift: finer` }, "XYZ"[i]);
    letter.addEventListener("pointerdown", (e) => startScrub(e, what, i, letter));
    return h("label.std-ax", letter, inp);
  }
  // a row of three: its head (the label, its unit, its buttons) over the X Y Z fields
  function fieldGroup(what, label, help, ...btns) {
    return h("div.std-grp", { "data-k": `studio-grp-${what}` },
      h("div.std-grp-h", h("span.std-grp-t", label), h("span.std-unit", UNIT[what]), help ? helpMark(help) : null, h("span.std-grow"), ...btns),
      h("div.std-xyz", axisField(what, 0), axisField(what, 1), axisField(what, 2)));
  }
  let scrub = null;      // {what, axis, x, v0, before, start, want, raf, el, id}
  function startScrub(e, what, axis, el) {
    if (e.button !== 0 || scrub) return;
    const vals = valuesOf(what);
    if (!vals) return;
    e.preventDefault();
    flushLive();
    const grp = what === "m" ? [] : groupOf();
    scrub = { what, axis, x: e.clientX, v0: vals[axis], before: JSON.stringify(bench), want: vals[axis], raf: 0, el, id: e.pointerId,
      start: grp.map((it) => ({ it, p: it.p.slice(), r: it.r.slice(), s: it.s.slice() })), m0: what === "m" ? magOf(selMag).p.slice() : null };
    try { el.setPointerCapture(e.pointerId); } catch (er) { /* */ }
    el.classList.add("on");
    document.body.classList.add("std-scrubbing");
    el.addEventListener("pointermove", scrubMove);
    el.addEventListener("pointerup", scrubEnd);
    el.addEventListener("lostpointercapture", scrubEnd);
    setHover(null);
  }
  function scrubMove(e) {
    if (!scrub || e.pointerId !== scrub.id) return;
    const per = { p: 0.01, r: 0.5, s: 0.01, m: 0.005 }[scrub.what] / (e.shiftKey ? 10 : 1);
    let v = scrub.v0 + (e.clientX - scrub.x) * per;
    const st = scrub.what === "m" ? 0 : stepOf(scrub.what), free = (input && input.held("free")) || e.ctrlKey || snapOff;
    const snapped = scrub.what === "r" ? snap.turn : scrub.what === "s" ? snap.size : snap.move;
    if (!free && snapped > 0 && st > 0 && !e.shiftKey) v = Math.round(v / st) * st;
    scrub.want = r6(v);
    if (!scrub.raf) scrub.raf = requestAnimationFrame(scrubFrame);      // (once a frame at most)
  }
  // (the scrub's value onto the bench as it moves, without an undo step: from where it began each frame, so the group never drifts)
  function scrubFrame() {
    if (!scrub) return;
    scrub.raf = 0;
    const { what, axis, want } = scrub;
    if (what === "m") { const m = magOf(selMag); if (!m) return; m.p[axis] = want; }
    else {
      for (const s0 of scrub.start) { for (let i = 0; i < 3; i++) { s0.it.p[i] = s0.p[i]; s0.it.r[i] = s0.r[i]; s0.it.s[i] = s0.s[i]; } }
      const lead = scrub.start.length ? scrub.start[0].it : null;
      if (!lead) return;
      if (what === "s") setSizeInto(lead, axis, want, scrub.start[0].s);
      else {
        lead[what][axis] = r6(what === "r" ? want * DEG : want);
        carry(lead, scrub.start[0].p, scrub.start[0].r, scrub.start.map((s0) => s0.it));
      }
    }
    if (three) {
      for (const s0 of scrub.start) placeObj(s0.it);
      if (what === "m") { const it = itemOf(selMag[0]); if (it) placeObj(it); }
      placePairLines(); placeSelBoxes(); draw();
    }
    if (what === "m") { const m = magOf(selMag); if (m) for (let i = 0; i < 3; i++) setNum("m", i, m.p[i]); }
    else paintFields(true);
  }
  function scrubEnd(e) {
    if (!scrub || (e && e.pointerId !== undefined && e.pointerId !== scrub.id)) return;
    const s = scrub;
    if (s.raf) { cancelAnimationFrame(s.raf); scrubFrame(); }
    scrub = null;
    s.el.removeEventListener("pointermove", scrubMove);
    s.el.removeEventListener("pointerup", scrubEnd);
    s.el.removeEventListener("lostpointercapture", scrubEnd);
    s.el.classList.remove("on");
    document.body.classList.remove("std-scrubbing");
    try { s.el.releasePointerCapture(s.id); } catch (er) { /* */ }
    if (JSON.stringify(bench) !== s.before) { undoList.push(s.before); if (undoList.length > UNDO_MAX) undoList.shift(); redoList.length = 0; keep(); }
    sync(); paint();
  }
  function cancelScrub() {      // (Esc while dragging a letter: back where it began, no step)
    if (!scrub) return false;
    const s = scrub;
    if (s.raf) cancelAnimationFrame(s.raf);
    s.raf = 0;
    for (const s0 of s.start) { s0.it.p = s0.p; s0.it.r = s0.r; s0.it.s = s0.s; }
    if (s.m0) { const m = magOf(selMag); if (m) m.p = s.m0.slice(); }
    s.before = JSON.stringify(bench);      // (now equal: its end writes no step)
    scrubEnd();
    return true;
  }
  // (an item's drawn object put where the bench says, alone: a scrub frame)
  function placeObj(it) {
    const o = objs.get(it.id);
    if (!o) return;
    o.position.fromArray(it.p); o.rotation.set(it.r[0], it.r[1], it.r[2], ORDER); o.scale.fromArray(it.s);
    for (const c of o.children) if (c.userData.mag) { const m = it.magnets.find((q) => q.id === c.userData.mag); if (m) c.position.fromArray(m.p); }
  }
  // a size on one axis; Size kept even (the lock): the other two by as much, from s0 (its size before)
  function setSizeInto(it, axis, v, s0 = it.s) {
    const nv = v === 0 ? 0.001 : v;
    if (!sizeLock) { it.s[axis] = r6(nv); return; }
    const k = s0[axis] ? nv / s0[axis] : 0;
    for (let i = 0; i < 3; i++) it.s[i] = r6(k ? s0[i] * k : nv);
  }
  function setSizeLock(v) { sizeLock = !!v; local.set(LOCKKEY, sizeLock); paintFields(); }
  // the picked object's bottom on the floor (its group with it)
  function toFloor() {
    const it = itemOf(sel[0]);
    if (!it || !three) return false;
    box.makeEmpty();
    for (const id of joined(sel)) { const o = objs.get(id); if (o) box.union(meshBox(o, box2)); }
    if (box.isEmpty() || Math.abs(box.min.y) < 1e-6) return false;
    const dy = -box.min.y;
    step(() => { for (const id of joined(sel)) { const x = itemOf(id); if (x) x.p[1] = r6(x.p[1] + dy); } });
    return true;
  }
  function resetTurn() { const it = itemOf(sel[0]); if (!it) return false; step(() => { const p0 = it.p.slice(), r0 = it.r.slice(); it.r = [0, 0, 0]; carry(it, p0, r0, groupOf()); }); return true; }
  function resetSize() { const it = itemOf(sel[0]); if (!it) return false; step(() => { it.s = [1, 1, 1]; }); return true; }

  // ---- the page ---------------------------------------------------------------------------------------------------------------------------
  // head: the Studio's name, the tile on the bench (its unsaved dot), Undo / Redo, Open, Save as, Save. Left: the tools. The space, with its view bar,
  // the step banner, the empty bench's card and the Gap's names over it. Right: Bench, Object, Magnets, Pairs, Snap, Gap, each folding
  function iconBtn(k, ic, label, onclick, { cmd = null, tip = null, cls = "" } = {}) {
    const b = h("button.std-ib" + cls, { type: "button", "data-k": `studio-${k}`, "aria-label": label, "data-tip": tip || label, "data-keycmd": cmd || undefined, onclick });
    b.append(svgSpan(ic));
    return b;
  }
  function section(key, title, help, tools = []) {
    const count = h("span.std-sec-n");
    const sum = h("summary.std-sec-h", h("span.std-sec-chev", { "aria-hidden": "true" }), h("span.std-sec-t", title), count, help ? helpMark(help) : null, h("span.std-grow"), ...tools);
    const body = h("div.std-sec-b");
    const el = h("details.std-sec", { open: folds[key] !== false, "data-k": `studio-sec-${key}` }, sum, body);
    el.addEventListener("toggle", () => { if ((folds[key] !== false) === el.open) return; folds[key] = el.open; local.set(FOLDKEY, folds); });
    // (a button or a label in the heading takes its own click (its activation, not the summary's): the section does not fold. The (?) is not
    // one of those: its click is kept from folding it)
    const q = sum.querySelector(".z-help");
    if (q) q.addEventListener("click", (e) => e.preventDefault());
    return { el, body, count };
  }
  function build() {
    if (stage && stage.isConnected) return;
    fieldsFor = magsFor = pairsFor = gapFor = bannerFor = "";
    // the tools down the left of the space, the magnet button a magnet icon (a design decision, 2026-11-19): Move, Turn and
    // Size work the arrows; Magnet and Pair are steps of their own (the banner says each), a second press or Esc ends them
    const tool = ([m, n, tip]) => { const b = h("button.std-tool", { type: "button", "data-mode": m, "data-k": `studio-mode-${m}`, "aria-label": n, "aria-pressed": "false", "data-tip": `${n}: ${tip}`,
      onclick: () => setMode(mode === m && (m === "magnet" || m === "pair") ? "move" : m) }); b.innerHTML = TOOL_ICONS[m]; return b; };
    const strip = h("div.std-strip", { role: "toolbar", "aria-orientation": "vertical", "aria-label": "Tool" },
      ...[["move", "Move", "drag the arrows"], ["turn", "Turn", "drag the rings"], ["size", "Size", "drag the handles"]].map(tool),
      h("span.std-strip-sep"),
      ...[["magnet", "Magnet", "click anywhere on an object to put one there"], ["pair", "Pair", "click the magnet that stays, then the one that moves onto it"]].map(tool));
    // the head
    const fileName = h("span.std-fname", { "data-k": "studio-name" });
    const dot = h("span.std-dirty", { hidden: true, role: "img", "aria-label": "Unsaved changes", "data-tip": "Changed since it was saved" });
    const countEl = h("span.std-count", { "data-k": "studio-count" });
    const undoB = iconBtn("undo", ICONS.undo, "Undo", () => undo(), { cmd: "undo" }), redoB = iconBtn("redo", ICONS.redo, "Redo", () => redo(), { cmd: "redo" });
    const openB = h("button.std-btn", { type: "button", "data-k": "studio-open", "aria-haspopup": "menu", "data-tip": "Open a tile made here", onclick: (e) => showOpen(e.currentTarget) }, "Open", svgSpan(ICONS.chev, "std-chev"));
    const saveAsB = h("button.std-btn", { type: "button", "data-k": "studio-saveas", "data-tip": "Save the bench as a new tile in Objects", onclick: () => saveAs() }, "Save As");
    const saveB = h("button.std-btn.std-save", { type: "button", "data-k": "studio-save", "data-keycmd": "save", onclick: () => save() }, "Save");
    const head = h("header.std-head",
      h("div.std-brand", svgSpan(ICONS.studio, "std-i std-logo"), h("h2.std-h", "Object Studio")),
      h("span.std-vsep"),
      h("div.std-file", fileName, dot),
      countEl,
      h("span.std-grow"),
      h("div.std-group", undoB, redoB),
      h("span.std-vsep"),
      h("div.std-group", openB, saveAsB, saveB));
    // over the space: the view bar (views, camera, Frame), the banner, the empty bench's card, the Gap's names
    const viewSeg = h("div.std-seg", { role: "group", "aria-label": "View" },
      ...[["3d", "3D", "In perspective"], ["top", "Top", "From above, straight on"], ["front", "Front", "From the front, straight on"], ["side", "Side", "From the right side, straight on"]]
        .map(([v, n, tip]) => h("button", { type: "button", "data-view": v, "data-k": `studio-view-${v}`, "aria-pressed": "false", "data-tip": tip, onclick: () => view(v) }, n)));
    const camSeg = h("div.std-seg", { role: "group", "aria-label": "Camera", "data-k": "studio-cam" },
      h("button", { type: "button", "data-cam": "fly", "data-k": "studio-cam-fly", "aria-pressed": "false", "data-tip": "Fly: W A S D to fly, right drag looks", onclick: () => setCam("fly") }, "Fly"),
      h("button", { type: "button", "data-cam": "orbit", "data-k": "studio-cam-orbit", "aria-pressed": "false", "data-tip": "Orbit: right drag turns around what you look at, Shift + right drag moves", onclick: () => setCam("orbit") }, "Orbit"));
    const viewbar = h("div.std-viewbar", { role: "toolbar", "aria-label": "View" }, viewSeg, camSeg,
      iconBtn("frame", ICONS.frame, "Frame", () => frame(sel), { cmd: "frame", tip: "Frame: the picked objects, or all of them" }));
    const banner = h("div.std-banner", { hidden: true, "data-k": "studio-banner", role: "status" });
    const empty = h("div.std-empty", { hidden: true, "data-k": "studio-empty" },
      svgSpan(ICONS.studio, "std-i std-empty-i"),
      h("h3", "Empty Bench"),
      h("p", "Drag objects here from the Objects list, or click one there. Line them up, pair their magnets, then save them as one tile."),
      h("div.std-empty-acts",
        h("button.std-btn", { type: "button", "data-k": "studio-empty-open", onclick: (e) => showOpen(e.currentTarget) }, "Open a Tile")));
    const gapLabels = [0, 1, 2].map((i) => { const l = h("div.std-gaplbl", { hidden: true, "data-k": `studio-gaplbl-${i}` }, h("i"), ""); l.style.setProperty("--ax", AXIS_HEX[i]); return l; });
    const host = h("div.std-host");
    const over = h("div.std-over-view", viewbar, banner, empty, ...gapLabels);
    // the side panel
    const bench_ = section("bench", "Bench", "Everything in the Studio now. Click picks; Ctrl+click adds or takes away; Shift+click picks a run; double-click frames it.",
      [iconBtn("clear", ICONS.trash, "Clear", () => clearBench(), { tip: "Clear: take everything off the bench (Undo puts it back)", cls: ".std-ib-s" })]);
    const list = h("div.std-list", { role: "listbox", "aria-label": "Bench", "aria-multiselectable": "true", tabindex: "0", "data-k": "studio-list" });
    const listNone = h("div.std-none", { "data-k": "studio-list-none" }, "Nothing yet.");
    bench_.body.append(list, listNone);
    const obj = section("object", "Object", null);
    const fields = h("div.std-fields", { "data-k": "studio-fields" });
    obj.body.append(fields);
    const cornersIn = h("input", { type: "checkbox", checked: corners, "data-k": "studio-corners", onchange: (e) => { corners = e.target.checked; paint(); } });
    const mags = section("magnets", "Magnets", "A magnet is a point on an object. Pair two (on two objects) and the second object moves so its magnet sits on the first's.",
      [h("label.std-check", { "data-tip": "Corners: a magnet goes on the face's nearest corner when the mouse is near one" }, cornersIn, "Corners"),
        h("button.std-mini", { type: "button", "data-k": "studio-add-magnet", "data-tip": "Add a magnet: then click on the object", onclick: () => setMode(mode === "magnet" ? "move" : "magnet") }, "Add")]);
    const magBox = h("div.std-mags", { "data-k": "studio-magnets" });
    mags.body.append(magBox);
    const pairs = section("pairs", "Pairs", "Each pair keeps two magnets together: the one that stays, and the one whose object moves onto it. After a turn or a size, Align puts them together again.",
      [h("button.std-mini", { type: "button", "data-k": "studio-add-pair", "data-tip": "Pair two magnets: click the one that stays, then the one that moves", onclick: () => setMode(mode === "pair" ? "move" : "pair") }, "Pair")]);
    const pairBox = h("div.std-pairs", { "data-k": "studio-pairs" });
    const pairNone = h("div.std-none", "None yet. Pair two magnets on two objects.");
    pairs.body.append(pairNone, pairBox);
    const snapSwitch = h("button.std-switch", { type: "button", role: "switch", "aria-checked": "true", "data-k": "studio-snap-on", "data-keycmd": "gridSnap", "data-tip": "Snap: steps for the arrows, the letters and the keys",
      onclick: () => { snapOff = !snapOff; applySnap(); paintSnap(); paint(); } }, h("i"));
    const snap_ = section("snap", "Snap", "The steps the arrows, the dragged letters and the arrow keys move by. Hold Ctrl for none, or switch them off here.", [snapSwitch]);
    const snapBox = h("div.std-snap", { "data-k": "studio-snap" });
    snap_.body.append(snapBox);
    const gap = section("gap", "Gap", "The space between the first two picked objects' boxes on each axis: apart, touching, or how far they overlap.");
    const gapBox = h("div.std-gap", { "data-k": "studio-gap" });
    gap.body.append(gapBox);
    const side = h("aside.std-side", { "aria-label": "Object Studio" }, bench_.el, obj.el, mags.el, pairs.el, snap_.el, gap.el);
    stage = h("section.std", { hidden: true, "aria-label": "Object Studio", "data-k": "studio", tabindex: "-1" }, head, h("div.std-body", strip, h("div.std-stagebox", host, over), side));
    viewEl().append(stage);
    ui = { strip, host, fileName, dot, countEl, undoB, redoB, saveB, saveAsB, openB, viewSeg, camSeg, banner, empty, gapLabels, list, listNone, fields, magBox, pairBox, snapBox, gapBox, snapSwitch,
      cornersIn, secs: { bench: bench_, object: obj, magnets: mags, pairs, snap: snap_, gap }, rows: new Map(), lit: [], paintedSnap: "", pairNone, pairRows: new Map() };
    wireList();
    paintSnap();
  }

  // ---- Bench: one row per object, kept (made once, changed in place: a bench of hundreds does not draw again on each click) -------------------
  let anchorId = null;      // (where a Shift+click's run starts)
  function wireList() {
    const L = ui.list;
    const idOf = (e) => { const r = e.target.closest && e.target.closest(".std-item"); return r && L.contains(r) ? r.dataset.id : null; };
    L.addEventListener("click", (e) => {
      const id = idOf(e);
      if (!id) return;
      if (e.shiftKey && anchorId && itemOf(anchorId)) {
        const ids = bench.items.map((it) => it.id), a = ids.indexOf(anchorId), b = ids.indexOf(id);
        const run = ids.slice(Math.min(a, b), Math.max(a, b) + 1);
        select([id, ...run.filter((x) => x !== id)], keymap.mouseIs("mAdd", e, "click"));
        return;
      }
      anchorId = id;
      if (keymap.mouseIs("mAdd", e, "click")) select([id], "toggle");
      else select([id]);
    });
    L.addEventListener("dblclick", (e) => { const id = idOf(e); if (id) frame([id]); });
    L.addEventListener("contextmenu", (e) => {
      const id = idOf(e);
      e.preventDefault();
      if (!id) return;
      if (!sel.includes(id)) select([id]);
      menuAt({ x: e.clientX, y: e.clientY, rowId: id });
    });
    L.addEventListener("pointerover", (e) => { const id = idOf(e); if (id && !(hover && hover.from === "panel" && hover.items[0] === id && hover.items.length === 1)) setHover({ items: [id], mag: null, from: "panel" }); });
    L.addEventListener("pointerleave", () => { if (hover && hover.from === "panel") setHover(null); });
    L.addEventListener("keydown", (e) => {
      const ids = bench.items.map((it) => it.id);
      if (!ids.length) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Home" || e.key === "End") {
        e.preventDefault(); e.stopPropagation();
        const at = ids.indexOf(sel[0]);
        const i = e.key === "Home" ? 0 : e.key === "End" ? ids.length - 1 : Math.max(0, Math.min(ids.length - 1, (at < 0 ? (e.key === "ArrowDown" ? -1 : ids.length) : at) + (e.key === "ArrowDown" ? 1 : -1)));
        anchorId = ids[i];
        select([ids[i]]);
        const row = ui.rows.get(ids[i]);
        if (row) row.scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); if (sel.length) frame(sel); }
    });
  }
  let listRaf = 0;
  function listSoon() { if (!listRaf && ui) listRaf = requestAnimationFrame(() => { listRaf = 0; if (ui) paintList(); }); }
  function rowOf(it) {
    const r = h("div.std-item", { role: "option", "data-id": it.id, "data-k": "studio-item", "aria-selected": "false" },
      h("span.std-item-s"), h("span.std-item-n"), h("span.std-item-b"));
    r._sig = "";
    return r;
  }
  function paintList() {
    const L = ui.list, rows = ui.rows;
    const want = new Set(), paired = new Set(), at = new Map();      // (one pass over the pairs and the picked: not one per row)
    for (const q of bench.pairs) { paired.add(q.a[0]); paired.add(q.b[0]); }
    for (let i = 0; i < sel.length; i++) at.set(sel[i], i);
    let prev = null;
    for (const it of bench.items) {
      want.add(it.id);
      let r = rows.get(it.id);
      if (!r) { r = rowOf(it); rows.set(it.id, r); }
      // (in the bench's order: moved only when out of it)
      if ((prev ? prev.nextSibling : L.firstChild) !== r) { if (prev) prev.after(r); else L.prepend(r); }
      prev = r;
      const g = geos.has(it.type) ? (geos.get(it.type) ? "ok" : "none") : asked.has(it.type) ? "wait" : "ok";
      const pd = paired.has(it.id), on = at.has(it.id) ? at.get(it.id) : -1;
      const s = `${it.name}|${it.magnets.length}|${pd}|${g}|${on === 0 ? "lead" : on > 0 ? "on" : ""}`;
      if (r._sig === s) continue;
      r._sig = s;
      r.classList.toggle("on", on >= 0); r.classList.toggle("lead", on === 0);
      r.setAttribute("aria-selected", String(on >= 0));
      const [st, nm, bd] = r.children;
      st.className = "std-item-s " + g;
      st.dataset.tip = g === "wait" ? "Its model is on the way" : g === "none" ? "No model for it here: drawn as its box" : "";
      if (!st.dataset.tip) delete st.dataset.tip;
      nm.textContent = it.name; nm.dataset.tip = it.name; nm.dataset.tipname = "";
      bd.replaceChildren(...(it.magnets.length ? [h("span.std-badge", { "data-tip": `${it.magnets.length} magnet${it.magnets.length === 1 ? "" : "s"}` }, svgSpan(TOOL_ICONS.magnet), String(it.magnets.length))] : []),
        ...(pd ? [h("span.std-badge.pair", { "data-tip": "Paired: moves with what it is paired to" }, svgSpan(TOOL_ICONS.pair))] : []));
    }
    for (const [id, r] of rows) if (!want.has(id)) { r.remove(); rows.delete(id); }
    ui.listNone.hidden = bench.items.length > 0;
    L.hidden = !bench.items.length;
    ui.secs.bench.count.textContent = bench.items.length ? String(bench.items.length) : "";
    paintHoverRows();
  }
  function paintHoverRows() {
    if (!ui) return;
    for (const r of ui.lit) r.classList.remove("hov");
    ui.lit.length = 0;
    if (!hover) return;
    for (const id of hover.items) { const r = ui.rows.get(id); if (r) { r.classList.add("hov"); ui.lit.push(r); } }
  }

  // ---- Object ----------------------------------------------------------------------------------------------------------------------------------
  let fieldsFor = "";      // (the panel drawn for: its object and lock; the numbers alone change while it stays)
  function paintFields(live = false) {
    if (!ui) return;
    const it = itemOf(sel[0]);
    const key = it ? `${it.id}|${sizeLock}|${sel.length}|${joined(sel).size}|${it.name}` : `none|${bench.items.length}`;
    if (key !== fieldsFor || !ui.fields.firstChild) {
      fieldsFor = key;
      if (!it) {
        ui.fields.replaceChildren(h("div.std-none", bench.items.length ? "Pick an object in the space or on the Bench." : "Add an object first."));
        ui.secs.object.count.textContent = "";
        return;
      }
      const grp = joined(sel).size - sel.length;
      const lockB = iconBtn("size-lock", sizeLock ? ICONS.lock : ICONS.unlock, sizeLock ? "Even sizes on" : "Even sizes off", () => setSizeLock(!sizeLock),
        { tip: sizeLock ? "Even: X, Y and Z change together (click for each on its own)" : "Each axis on its own (click to keep them even)", cls: ".std-ib-s" + (sizeLock ? ".on" : "") });
      ui.fields.replaceChildren(
        h("div.std-name", { "data-tip": it.name, "data-tipname": "" }, it.name),
        ...(sel.length > 1 || grp > 0 ? [h("div.std-sub", { "data-k": "studio-group" },
          [sel.length > 1 ? `${sel.length} picked: the first leads` : "", grp > 0 ? `${grp} paired moving with ${sel.length > 1 ? "them" : "it"}` : ""].filter(Boolean).join(" · "))] : []),
        fieldGroup("p", "Place", null, iconBtn("floor", ICONS.floor, "To floor", () => toFloor(), { tip: "To floor: its bottom on the floor (with what moves with it)", cls: ".std-ib-s" })),
        fieldGroup("r", "Turn", "Degrees, turned in the game's order: Z, then Y, then X.", iconBtn("turn-reset", ICONS.reset, "Reset turn", () => resetTurn(), { tip: "Back to no turn", cls: ".std-ib-s" })),
        fieldGroup("s", "Size", null, lockB, iconBtn("size-reset", ICONS.reset, "Reset size", () => resetSize(), { tip: "Back to its own size (1)", cls: ".std-ib-s" })),
        h("div.std-acts",
          h("button.std-btn", { type: "button", "data-k": "studio-dup", "data-keycmd": "duplicate", "data-tip": "Duplicate: a copy beside it, magnets and pairs too", onclick: () => duplicate() }, "Duplicate"),
          h("button.std-btn.std-danger", { type: "button", "data-k": "studio-del", "data-keycmd": "delete", "data-tip": "Remove from the bench", onclick: () => remove() }, "Remove")));
      ui.secs.object.count.textContent = sel.length > 1 ? String(sel.length) : "";
    }
    if (!it) return;
    // (the numbers: from the drawn object while it moves, else the bench; a field being typed in is left alone)
    const o = live && three ? objs.get(it.id) : null;
    let p = it.p, r = it.r, s = it.s;
    if (o) { p = o.position; eT.setFromQuaternion(o.quaternion, ORDER); s = o.scale; }
    for (let i = 0; i < 3; i++) {
      setNum("p", i, o ? p.getComponent(i) : p[i]);
      setNum("r", i, (o ? (i === 0 ? eT.x : i === 1 ? eT.y : eT.z) : r[i]) / DEG);
      setNum("s", i, o ? s.getComponent(i) : s[i]);
    }
  }
  function setNum(what, i, v) {
    const inp = fieldIn[what][i];
    if (!inp || !inp.isConnected || document.activeElement === inp) return;
    const t = num(v, DIGITS[what]);
    if (inp.value !== t) inp.value = t;
  }

  // ---- Magnets, Pairs, Snap, Gap --------------------------------------------------------------------------------------------------------------
  const pairOfMag = (id, mid) => bench.pairs.find((q) => (q.a[0] === id && q.a[1] === mid) || (q.b[0] === id && q.b[1] === mid)) || null;
  let magsFor = "";
  function paintMagnets() {
    if (!ui) return;
    const it = itemOf(sel[0]);
    const key = `${it ? it.id : ""}|${rev}|${selMag}|${mode}|${bench.pairs.length}`;
    if (key === magsFor) return;
    magsFor = key;
    ui.secs.magnets.count.textContent = it && it.magnets.length ? String(it.magnets.length) : "";
    if (!it) { ui.magBox.replaceChildren(h("div.std-none", "Pick an object to see its magnets.")); return; }
    if (!it.magnets.length) { ui.magBox.replaceChildren(h("div.std-none", mode === "magnet" ? "Click on the object to put one there." : "None yet. Add, then click on the object.")); return; }
    const rows = it.magnets.map((m, i) => {
      const on = !!(selMag && selMag[0] === it.id && selMag[1] === m.id), q = pairOfMag(it.id, m.id);
      const other = q ? itemOf(q.a[0] === it.id && q.a[1] === m.id ? q.b[0] : q.a[0]) : null;
      const ref = [it.id, m.id];
      return h("div.std-mag" + (on ? ".on" : ""), { "data-k": "studio-mag", onpointerenter: () => setHover({ items: [it.id], mag: ref, from: "panel" }), onpointerleave: () => { if (hover && hover.from === "panel") setHover(null); } },
        h("button.std-link", { type: "button", "aria-pressed": String(on), onclick: () => { selMag = on ? null : ref; sync(); paint(); } },
          h("span.std-dotm" + (on ? ".on" : q ? ".pair" : "")), h("span.std-mag-n", `Magnet ${i + 1}`), h("span.std-mag-f", faceOf(m.n)),
          other ? h("span.std-mag-w", { "data-tip": `Paired with ${other.name}` }, svgSpan(TOOL_ICONS.pair), other.name) : null),
        h("button.std-x", { type: "button", "aria-label": `Remove magnet ${i + 1}`, "data-tip": q ? "Remove the magnet (and its pair)" : "Remove the magnet", "data-k": "studio-mag-x", onclick: () => removeMagnet(ref) }, "×"));
    });
    const m = magOf(selMag);
    ui.magBox.replaceChildren(...rows, ...(m && selMag[0] === it.id ? [fieldGroup("m", "At", "Where the picked magnet sits on its object, from the object's own middle at its foot, as it stands unturned.")] : []));
    if (m && selMag[0] === it.id) for (let i = 0; i < 3; i++) setNum("m", i, m.p[i]);
  }
  let pairsFor = "";
  // the pair cards: one per pair, made once and kept by its pair (its two magnets); a pick or a move fills them again in place, only those that change
  const pairKey = (q) => `${q.a[0]}:${q.a[1]}>${q.b[0]}:${q.b[1]}`;
  const pairNow = (k) => bench.pairs.find((x) => pairKey(x) === k) || null;      // (the pair as the bench has it now: undo makes them anew)
  function pairCard(k) {
    const line = (role, tip) => {
      const n = h("span.std-pair-n"), mg = h("span.std-pair-m");
      return { el: h("div.std-pair-l", h("span.std-role", { "data-tip": tip }, role), n, mg), n, mg };
    };
    const A = line("Stays", "This one stays where it is"), B = line("Moves", "This one moves onto the other");
    const apart = h("span.std-apart");
    const alignB = iconBtn("align", ICONS.align, "Align", () => { const q = pairNow(k); if (q) align(q); }, { tip: "Align: move it onto the other again", cls: ".std-ib-s" });
    const x = h("button.std-x", { type: "button", "aria-label": "Unpair", "data-tip": "Unpair: they stay where they are", "data-k": "studio-unpair", onclick: () => { const q = pairNow(k); if (q) unpair(q); } }, "×");
    const el = h("div.std-pair", { "data-k": "studio-pair",
      onpointerenter: () => { const q = pairNow(k); if (q) setHover({ items: [q.a[0], q.b[0]], mag: null, from: "panel" }); },
      onpointerleave: () => { if (hover && hover.from === "panel") setHover(null); },
      onclick: (e) => { if (e.target.closest("button")) return; const q = pairNow(k); if (q) select([q.b[0], q.a[0]]); } },
      h("div.std-pair-t", A.el, B.el), h("div.std-pair-a", apart, alignB, x));
    return { el, A, B, apart, alignB, sig: "" };
  }
  function paintPairs() {
    if (!ui) return;
    const key = `${rev}|${sel.join()}|${bench.pairs.length}`;
    if (key === pairsFor) return;
    pairsFor = key;
    ui.secs.pairs.count.textContent = bench.pairs.length ? String(bench.pairs.length) : "";
    ui.pairNone.hidden = bench.pairs.length > 0;
    const picked = new Set(sel), want = new Set(), box = ui.pairBox, cards = ui.pairRows;
    let prev = null;
    for (const q of bench.pairs) {
      const k = pairKey(q);
      want.add(k);
      let c = cards.get(k);
      if (!c) { c = pairCard(k); cards.set(k, c); }
      if ((prev ? prev.nextSibling : box.firstChild) !== c.el) { if (prev) prev.after(c.el); else box.prepend(c.el); }
      prev = c.el;
      const a = itemOf(q.a[0]), b = itemOf(q.b[0]);
      const ia = a ? a.magnets.findIndex((m) => m.id === q.a[1]) : -1, ib = b ? b.magnets.findIndex((m) => m.id === q.b[1]) : -1;
      let off = 0;
      if (a && b && ia >= 0 && ib >= 0) { const wa = magnetWorld(a, a.magnets[ia]), wb = magnetWorld(b, b.magnets[ib]); off = Math.hypot(wa[0] - wb[0], wa[1] - wb[1], wa[2] - wb[2]); }
      const far = off > GAP_EPS, mine = picked.has(q.a[0]) || picked.has(q.b[0]);
      const sig = `${a ? a.name : "?"}|${ia}|${b ? b.name : "?"}|${ib}|${far ? cm(off) : ""}|${mine}`;
      if (c.sig === sig) continue;
      c.sig = sig;
      c.el.classList.toggle("mine", mine);
      c.A.n.textContent = a ? a.name : "?"; c.A.n.dataset.tip = a ? a.name : "";
      c.B.n.textContent = b ? b.name : "?"; c.B.n.dataset.tip = b ? b.name : "";
      c.A.mg.textContent = `Magnet ${ia + 1}`; c.B.mg.textContent = `Magnet ${ib + 1}`;
      c.apart.hidden = !far;
      c.apart.textContent = far ? cm(off) : "";
      if (far) c.apart.dataset.tip = `The magnets are ${cm(off)} apart: Align puts them together`; else delete c.apart.dataset.tip;
      c.alignB.classList.toggle("warn", far);
    }
    for (const [k, c] of cards) if (!want.has(k)) { c.el.remove(); cards.delete(k); }
  }
  const SNAP_PRESETS = { move: [0, 0.01, 0.05, 0.1, 0.25, 0.5, 1], turn: [0, 1, 5, 15, 22.5, 45, 90], size: [0, 0.01, 0.05, 0.1, 0.25, 0.5] };
  const SNAP_UNIT = { move: "m", turn: "°", size: "×" };
  const snapWords = (k, v) => (!v ? "Free" : k === "move" ? (v < 1 ? `${r6(v * 100)} cm` : `${r6(v)} m`) : k === "turn" ? `${v}°` : `${v}×`);
  function paintSnap() {
    if (!ui) return;
    const key = `${snap.move}|${snap.turn}|${snap.size}|${snapOff}`;
    ui.snapSwitch.setAttribute("aria-checked", String(!snapOff));
    ui.snapSwitch.classList.toggle("on", !snapOff);
    ui.snapBox.classList.toggle("off", snapOff);
    if (ui.paintedSnap === key) return;
    ui.paintedSnap = key;
    const row = (k, label, max) => {
      const inp = h("input.std-num", { type: "text", inputmode: "decimal", autocomplete: "off", value: snap[k] ? String(snap[k]) : "", placeholder: "Free", "data-k": `studio-snap-${k}`, "aria-label": `${label} step` });
      let shown = inp.value;
      const commit = () => {
        const t = inp.value.trim();
        const v = t === "" || /^free$/i.test(t) ? 0 : parseNum(t);
        if (!Number.isFinite(v) || v < 0 || v > max) { inp.value = shown; inp.classList.add("bad"); setTimeout(() => inp.classList.remove("bad"), 600); return; }
        setSnap(k, v);
      };
      inp.addEventListener("focus", () => { shown = inp.value; inp.select(); });
      inp.addEventListener("change", commit);
      inp.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); inp.blur(); } else if (e.key === "Escape") { e.preventDefault(); inp.value = shown; inp.blur(); } });
      const pre = h("button.std-ib.std-ib-s", { type: "button", "aria-label": `${label} steps`, "aria-haspopup": "menu", "data-tip": `${label}: pick a step`, "data-k": `studio-snap-${k}-pick` }, svgSpan(ICONS.chev, "std-chev"));
      pre.onclick = () => openMenu(pre, (box) => { for (const v of SNAP_PRESETS[k]) box.append(h("button.mi" + (v === snap[k] ? ".on" : ""), { type: "button", role: "menuitem", onclick: () => { closeMenu(); setSnap(k, v); } }, snapWords(k, v))); },
        { alignRight: true, width: 120 });
      return h("div.std-snaprow", h("span.std-l", label), h("label.std-snapin", inp, h("span.std-unit", SNAP_UNIT[k])), pre);
    };
    ui.snapBox.replaceChildren(row("move", "Move", 100), row("turn", "Turn", 180), row("size", "Size", 10));
  }
  let gapFor = "";
  function paintGap() {
    if (!ui) return;
    if (!gapOn) {
      const t = sel.length === 1 ? "Ctrl+click a second object to measure the gap." : "Pick two objects (Ctrl+click the second) to measure the gap.";
      if (gapFor !== t) { gapFor = t; ui.gapBox.replaceChildren(h("div.std-none", t)); ui.gapRows = null; }
      return;
    }
    const a = itemOf(sel[0]), b = itemOf(sel[1]), names = `${a ? a.name : "?"} · ${b ? b.name : "?"}`;
    if (!ui.gapRows || gapFor !== names) {
      gapFor = names;
      ui.gapRows = [0, 1, 2].map((i) => h("span.std-gapv"));
      ui.gapBox.replaceChildren(h("div.std-sub", { "data-tip": names }, names),
        ...ui.gapRows.map((v, i) => h("div.std-gaprow", { "data-k": `studio-gap-${"xyz"[i]}` }, h("b", { style: { color: AXIS_HEX[i] } }, "XYZ"[i]), v)));
    }
    for (let i = 0; i < 3; i++) {
      const v = gapV[i], el = ui.gapRows[i];
      const t = Math.abs(v) < GAP_EPS ? "Touching" : v > 0 ? `${cm(v)} apart` : `${cm(v)} overlap`;
      if (el.textContent !== t) { el.textContent = t; el.className = "std-gapv" + (v < -GAP_EPS ? " over" : Math.abs(v) < GAP_EPS ? " touch" : ""); }
    }
  }

  // ---- paint: what changed shows; called after each change (never per frame: a scrub or a move paints its numbers only) --------------------------
  function paint() {
    if (!ui) return;
    for (const b of ui.strip.querySelectorAll("[data-mode]")) { const on = b.dataset.mode === mode; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    for (const b of ui.camSeg.children) { const on = b.dataset.cam === camMode; b.setAttribute("aria-pressed", String(on)); b.classList.toggle("on", on); b.disabled = !!(three && three.view !== "3d"); }
    ui.camSeg.dataset.tip = three && three.view !== "3d" ? "Top, Front and Side look straight on: right drag moves the view" : "";
    if (!ui.camSeg.dataset.tip) delete ui.camSeg.dataset.tip;
    for (const b of ui.viewSeg.children) { const on = !!(three && b.dataset.view === three.view); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    // the head: the tile's name (Untitled before its first save), the unsaved dot, how many, Undo / Redo, Save
    const nm = savedAs ? savedAs.name : "Untitled";
    if (ui.fileName.textContent !== nm) ui.fileName.textContent = nm;
    ui.fileName.classList.toggle("untitled", !savedAs);
    ui.fileName.dataset.tip = savedAs ? `${savedAs.name}: the tile this bench was saved as or opened from` : "Not saved as a tile yet";
    const d = dirty();
    ui.dot.hidden = !d || !bench.items.length && !savedAs;
    const n = bench.items.length;
    ui.countEl.textContent = n ? `${n} object${n === 1 ? "" : "s"}` : "";
    ui.undoB.disabled = !undoList.length; ui.redoB.disabled = !redoList.length;
    ui.saveB.disabled = !n || !!saving; ui.saveAsB.disabled = !n || !!saving;
    ui.saveB.textContent = saving ? "Saving…" : "Save";
    ui.saveB.dataset.tip = !n ? "Put objects on the bench first" : savedAs ? `Save over “${savedAs.name}”` : "Save the bench as a tile in Objects";
    ui.saveAsB.dataset.tip = !n ? "Put objects on the bench first" : "Save the bench as a new tile in Objects";
    paintList(); paintFields(); paintMagnets(); paintPairs(); paintGap(); paintSnap(); paintBanner();
    ui.empty.hidden = n > 0;
    const tiles = studioTiles().length;
    const eo = ui.empty.querySelector('[data-k="studio-empty-open"]');
    if (eo) eo.hidden = !tiles;
    if (ui.cornersIn.checked !== corners) ui.cornersIn.checked = corners;
    if (railBtn) { railBtn.classList.toggle("on", isOpen()); railBtn.setAttribute("aria-pressed", String(isOpen())); }
    refreshStatus();
  }
  // the banner at the foot of the space: the step in hand (Magnet, Pair, an object held), with its way out
  let bannerFor = "";
  function paintBanner() {
    const key = grab ? `grab|${grab.ids.size}` : mode === "magnet" ? `magnet|${corners}` : mode === "pair" ? `pair|${pairFirst ? pairFirst.join() : ""}` : "";
    if (key === bannerFor) return;
    bannerFor = key;
    const B = ui.banner;
    if (!key) { B.hidden = true; B.replaceChildren(); return; }
    const out = (label, fn, k) => h("button.std-btn", { type: "button", "data-k": `studio-banner-${k}`, onclick: fn }, label);
    if (grab) {
      B.replaceChildren(svgSpan(TOOL_ICONS.move), h("span", h("b", grab.ids.size === 1 ? "Holding 1 object" : `Holding ${grab.ids.size} objects`), " · click to put down"),
        out("Put Back", () => putBack(), "putback"));
    } else if (mode === "magnet") {
      B.replaceChildren(svgSpan(TOOL_ICONS.magnet), h("span", h("b", "Magnet"), ` · click an object to put one there${corners ? " (Corners on: it takes a corner near the mouse)" : ""}`),
        out("Done", () => setMode("move"), "done"));
    } else {
      const it = pairFirst && itemOf(pairFirst[0]);
      B.replaceChildren(svgSpan(TOOL_ICONS.pair),
        h("span.std-steps",
          h("span.std-stepc" + (pairFirst ? ".done" : ".now"), h("i", pairFirst ? "✓" : "1"), pairFirst ? `Stays: ${it ? it.name : "?"}` : "Click the magnet that stays"),
          h("span.std-stepc" + (pairFirst ? ".now" : ""), h("i", "2"), "Click the magnet that moves")),
        out(pairFirst ? "Back" : "Cancel", () => { if (pairFirst) { pairFirst = null; paint(); } else setMode("move"); }, "cancel"));
    }
    B.hidden = false;
  }
  // THE STATUS BAR (maker/status.js) shows the Studio's own keys while it is open: [key, mode name, rows]. The rows' "@id" are the user's keys
  function hint() {
    const fly = three && three.view === "3d" && camMode === "fly";
    const look = !three || three.view !== "3d" ? [["@mLook", "Move View"], ["Wheel", "Zoom"]]
      : fly ? [["@mLook", "Look"], ["@fly", "Fly"], ["Wheel", "Zoom"]] : [["@mLook", "Orbit"], ["Shift+Right-Drag", "Move View"], ["Wheel", "Zoom"]];
    const v = three ? three.view + camMode : "";
    if (grab) return [`std:grab|${v}`, "Holding", [["Click", "Put Down"], ["@mRotate", "Spin"], ["@mRaise", "Raise"], ["@hNoSnap", "No Snap"], ["Esc", "Put Back"]]];
    if (mode === "magnet") return [`std:magnet|${v}`, "Magnet", [["Click Object", "Add Magnet"], ...look, ["Esc", "Done"]]];
    if (mode === "pair") return [`std:pair|${!!pairFirst}|${v}`, pairFirst ? "Pair 2 of 2" : "Pair 1 of 2", [["Click Magnet", pairFirst ? "Moves" : "Stays"], ...look, ["Esc", pairFirst ? "Back" : "Cancel"]]];
    const paste_ = clip ? [["@paste", "Paste"]] : [];
    if (!bench.items.length) return [`std:empty|${v}|${!!clip}`, "Object Studio", [["Drag from Objects", "Add"], ...look, ["@togglePieces", "Objects Menu"], ...paste_]];
    if (!sel.length) return [`std:none|${v}|${!!clip}`, "Object Studio", [["@mSelect", "Select"], ...look, ["@mMenu", "Menu"], ...paste_, ["@undo", "Undo"]]];
    return [`std:sel|${sel.length}|${v}`, sel.length === 1 ? "Selected" : `${sel.length} Selected`, [["@mAdd", "Add / Remove"], ["@turnLeft @turnRight", "Turn"], ["@mRotate", "Spin"],
      ["@mRaise", "Raise"], ["Arrows", "Nudge"], ["@pick", "Pick Up"], ["@frame", "Frame"], ["@duplicate", "Duplicate"], ["@delete", "Delete"], ["@mMenu", "Menu"]]];
  }
  function refreshStatus() { try { statusPaint(); } catch (e) { /* (no status bar: the tests' page) */ } }

  // ---- open and close: one page over the view at a time -----------------------------------------------------------------------------------
  let ro = null;
  function open() {
    build();
    if (isOpen()) return api_;
    if (changes.graph && changes.graph.isOpen && !changes.graph.popped) changes.graph.close();
    if (changes.wordsPanel && changes.wordsPanel.isOpen) changes.wordsPanel.close();
    if (changes.brain && changes.brain.isOpen) changes.brain.close();
    if (changes.models && changes.models.isOpen) changes.models.close();
    const canvas = make();
    ui.host.replaceChildren(canvas);
    stage.hidden = false;
    document.body.classList.add("std-open");
    canvas.addEventListener("pointerdown", onDown);
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerup", onUp);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    canvas.addEventListener("contextmenu", (e) => e.preventDefault());
    canvas.addEventListener("pointerleave", () => { mouseIn = false; hoverOn = false; if (mode === "magnet" && three) { three.hover.visible = false; draw(); } hoverView(null, null); });
    canvas.addEventListener("pointerenter", placeRect);
    startInput();      // (before the Studio's own keys: an action taken stops the key there)
    addEventListener("keydown", onKey, true);
    addEventListener("keyup", onKeyUp, true);
    addEventListener("blur", letGo);
    document.addEventListener("visibilitychange", onHidden);
    ro =new ResizeObserver(() => resize());
    ro.observe(ui.host);
    prevPlacer = maker.placer;
    detach = maker.attach(placer);
    resize(); sync(); frame([]); paint();
    if (bench.items.length) need(bench.items.map((it) => it.type)).then(() => { if (three) frame([]); });      // (again once the models are in)
    maker.loadKit().then(() => {
      if (savedAs && maker.kit && !studioTiles().some((p) => p.id === savedAs.id)) setSaved(null);      // (its tile was deleted: the bench is untitled now)
      if (three) sync();
      paint();
    }).catch(() => {});
    return api_;
  }
  function close() {
    if (!isOpen()) { paint(); return api_; }
    stage.hidden = true;
    document.body.classList.remove("std-open");
    closeCtx(); closeMenu(); cancelScrub();
    if (asking) asking.close("closed");
    hover = null; hoverOn = false;
    putDown(); flushLive();      // (a piece held or a wheel's turn not yet written: written now)
    stopInput();
    removeEventListener("keydown", onKey, true);
    removeEventListener("keyup", onKeyUp, true);
    removeEventListener("blur", letGo);
    document.removeEventListener("visibilitychange", onHidden);
    letGo();
    if (ro) { ro.disconnect(); ro = null; }
    if (detach) { detach(); detach = null; }
    if (prevPlacer && !maker.placer) maker.attach(prevPlacer);      // (the editor's own placer back)
    prevPlacer = null;
    unrender();
    clearTimeout(saveT); local.set(KEY, bench);
    paint();
    return api_;
  }
  // (shut: nothing is kept on the GPU; the bench stays, and is drawn again on open)
  function unrender() {
    if (hoverRaf) cancelAnimationFrame(hoverRaf), hoverRaf = 0;
    if (!three) return;
    three.look.dispose();
    three.gizmo.detach(); three.gizmo.dispose();
    three.pairLines.geometry.dispose(); three.pairLines.material.dispose();
    three.hover.material.dispose();
    for (const o of [three.grid, ...three.selBoxes]) { o.geometry.dispose(); o.material.dispose(); }
    three.scene.traverse((o) => { if ((o.isGridHelper || o.isAxesHelper) && o.geometry) { o.geometry.dispose(); o.material.dispose(); } });
    for (const g of geos.values()) if (g) g.dispose();
    geos.clear(); asked.clear();
    for (const m of mats.values()) m.dispose();
    mats.clear();
    for (const p of pics.values()) p.then((r) => { if (r) { r.t.dispose(); if (r.t.image && r.t.image.close) r.t.image.close(); } });
    pics.clear();
    objs.clear(); meshList = null; ballList = null; hover = null;
    three.renderer.dispose();
    try { three.renderer.forceContextLoss(); } catch (e) { /* */ }
    three.canvas.remove();
    if (three.raf) cancelAnimationFrame(three.raf);      // (last: the steps above may have asked for a frame)
    three = null;
  }
  const toggle = () => (isOpen() ? close() : open());

  // (another page over the view opened while this shows: this one closes)
  const pages = new MutationObserver(() => {
    const b = document.body.classList;
    if (isOpen() && (b.contains("lg-open") || b.contains("dgs-open") || b.contains("brn-open") || b.contains("mdl-open"))) close();
  });
  pages.observe(document.body, { attributes: true, attributeFilter: ["class"] });
  offs.push(() => pages.disconnect());
  // its keys are its own while it shows: the 3D view's actions are muted
  if (changes.input && changes.input.mute) offs.push(changes.input.mute(() => isOpen()));
  (function rail() {
    const r = document.getElementById("railleft");
    if (!r) return;
    railBtn = h("button.railbtn", { type: "button", id: "studiobtn", "aria-label": "Object Studio", "data-k": "studio-rail" });
    railBtn.dataset.tip = "Object Studio: line objects up exactly and pair their magnets";
    railBtn.onclick = () => toggle();
    const after = document.getElementById("modelsbtn");
    if (after && after.parentNode === r) after.after(railBtn); else r.append(railBtn);
    offs.push(() => railBtn.remove());
  })();

  const api_ = {
    saveAs, save, saveTile, tileBody, openTile, openTileAsked, deleteTile, clearBench, studioTiles, get savedAs() { return savedAs ? { ...savedAs } : null; }, get dirty() { return dirty(); },
    menuAt, closeMenu: closeCtx, hint, setCam, toFloor, resetTurn, resetSize, setSizeLock, get sizeLock() { return sizeLock; }, get hover() { return hover ? { ...hover } : null; },
    hoverAt(x, y) { placeRect(); mouseX = x; mouseY = y; hoverOn = true; hoverTick(); return hover ? { ...hover } : null; },      // (tests: what the mouse is over at a point)
    get gap() { return gapOn ? gapV.slice() : null; },
    open, close, toggle, add, select, setField, addMagnet, removeMagnet, pair, align, unpair, undo, redo, view, frame, setMode, setSnap, duplicate, remove, spotAt, magnetSpot, copy, paste, pickUp, putDown, putBack, spin, shift, joined, flushLive, bringToMouse,
    get isOpen() { return isOpen(); }, get bench() { return bench; }, get selected() { return sel.slice(); }, get selectedMagnet() { return selMag ? selMag.slice() : null; },
    get mode() { return mode; }, get three() { return three; }, get snap() { return { ...snap }; },
    set corners(v) { corners = !!v; }, get corners() { return corners; },
    // (tests) a bench of its own
    load(b) { bench = clean(b); sel = []; selMag = null; undoList.length = redoList.length = 0; keep(); sync(); paint(); },
    dispose() {
      close();
      for (const o of offs.splice(0)) { try { o(); } catch (e) { /* */ } }
      magGeo.dispose(); magMat.dispose(); magSelMat.dispose(); magPairMat.dispose(); plainMat.dispose(); boxMat.dispose(); unitBox.dispose();
      if (stage) stage.remove();
      stage = null; ui = null;
    },
  };
  cssOnce();
  return api_;
}

function cssOnce() {
  if (document.querySelector("link[data-std-css]")) return;
  const l = document.createElement("link");
  l.rel = "stylesheet"; l.href = new URL("../../studio.css", import.meta.url).href; l.dataset.stdCss = "";
  document.head.append(l);
}

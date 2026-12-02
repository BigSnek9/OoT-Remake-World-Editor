// Wires in 3D (MAKER.md 30; untested in the game: only a picture of the document's links). Each "When … then …"
// link (the editing tools' trigger change, read through editor.changes.triggerOf(target) → {when, on: [hashes], then}, the same
// data the When tiles show) is a wire: a dashed line from each piece it waits for (switch, torch, enemy, chest, zone) to
// the piece it acts on (chest, gate, platform, door, enemy), with a small numbered badge at both ends. One colour per
// wire. Drawn on a 2D layer over the view, so it reads over any scene and never touches the 3D look.
// Shown while either end is selected or hovered; Graphics' "Show all wires" shows every wire of the area. Off while
// nothing is selected (and the switch is off). The dashes run from the trigger to its target.
//   initWires() once; tickWires() each frame (main.js).
//   editor.maker.wires: {list() → [{n, target, on, when, then, color}], all (get), setAll(on), refresh(),
//     at(clientX, clientY) → {target, from} | null (the drawn wire or badge there), selected (get / set {target, from})}
//   (the editing tools: refresh() after a change that does not come through changes:updated; nothing else is needed)
// A selected wire (the editing tools' wire card, edit/wirecard.js) is drawn whatever is selected, thicker and with a glow.
import * as THREE from "three";
import { S, on, emit, local, objects, shownObject } from "./state.js";
import { camera, canvas } from "./core.js";
import { drawMode } from "./scene.js";
import { roomOf, inRoom } from "./lens.js";
import { editorRef } from "./editorref.js";
import { maker } from "./maker/api.js";
import { PATH, fxOf, COLOR, WHEN_KINDS } from "./edit/wireicons.js";

const KEY = "maker.wires.all";
// v1.0 (a design decision, 2026-11-14): a wire's colour says what it does, not which
// one it is: one colour for what turns a thing on (appear, open, unlock), one for what takes it away. Each end has a
// small round badge: what sets it off at the source (a switch, a torch, an enemy, a chest, a Trigger Box), what it
// does at the target (a flame, a lock, an eye), filled; an arrow on the line points at the target; a target that
// waits for two or more says ALL or ANY beside its badge.
const LIFT = 0.8;    // m above the piece's own point: the wire's end, where its badge sits
let wires = [], dirty = true, allOn = !!local.get(KEY, false), hovered = null;
let picked = null;   // the selected wire {target, from}
// THE LOGIC PAGE'S LINES (a design decision, 2026-12-02: only the rule picked, or the object whose sheet is open, never every rule at once): a set of
// "target|then" keys; while it is set, only those wires are drawn, whatever is selected, and without the ALL / ANY words (the card says it)
let only = null;
let hits = { segs: [], badges: [] };   // what the last frame drew, in the view's css px (for at())
const SEG_PX = 7, BADGE_PX = 12;
const paths = new Map();   // icon name -> Path2D
const pathOf = (name) => { if (!paths.has(name)) paths.set(name, new Path2D(PATH[name] || PATH.arrow)); return paths.get(name); };
let layer = null, ctx2d = null, drawn = false, unhook = null;

export const wiresApi = {
  list: () => wires.slice(),
  get all() { return allOn; },
  setAll(v) { allOn = !!v; local.set(KEY, allOn); emit("wires:changed", { all: allOn }); },
  refresh() { dirty = true; },
  get selected() { return picked; },
  set selected(v) { picked = v && v.target && v.from ? { target: v.target, from: v.from } : null; },
  get only() { return only; },
  set only(v) { only = v && v.size ? new Set(v) : null; },
  // the wire under a point (client px): a badge first, then the line itself
  at(cx, cy) {
    if (!canvas || !canvas.getBoundingClientRect) return null;
    const r = canvas.getBoundingClientRect(), x = cx - r.left, y = cy - r.top;
    let best = null, bd = BADGE_PX;
    for (const b of hits.badges) { const d = Math.hypot(b[0] - x, b[1] - y); if (d <= bd) { bd = d; best = { target: b[2], from: b[3] }; } }
    if (best) return best;
    bd = SEG_PX;
    for (const s of hits.segs) { const d = toSegment(x, y, s); if (d <= bd) { bd = d; best = { target: s[4], from: s[5] }; } }
    return best;
  },
};
function toSegment(x, y, s) {
  const dx = s[2] - s[0], dy = s[3] - s[1], L = dx * dx + dy * dy;
  const t = L ? Math.max(0, Math.min(1, ((x - s[0]) * dx + (y - s[1]) * dy) / L)) : 0;
  return Math.hypot(s[0] + t * dx - x, s[1] + t * dy - y);
}

export function initWires() {
  const mark = () => { dirty = true; };
  for (const ev of ["layout:loaded", "object:changed", "objects:changed"]) on(ev, mark);
  on("hover:changed", (e) => { hovered = e && e.hash ? e.hash : null; });
  const hook = () => {
    if (unhook) { try { unhook(); } catch (e) { /* */ } unhook = null; }
    const ch = editorRef.changes;
    if (ch && typeof ch.on === "function") { const off = ch.on("changes:updated", mark); unhook = typeof off === "function" ? off : null; }
    mark();
  };
  on("changes:attached", hook);
  hook();
  maker.wires = wiresApi;
}

// every wire of the area: the targets the document gives a trigger to, numbered in a steady order
function rebuild() {
  dirty = false;
  const ch = editorRef.changes;
  const out = [];
  if (ch && typeof ch.triggerOf === "function") {
    for (const a of objects.all()) {
      // (MAKER 36: several wires into one piece, one per slot or joined into one: every one of them; else the one)
      let ts = [];
      try { ts = typeof ch.triggersOf === "function" ? ch.triggersOf(a.hash) : [ch.triggerOf(a.hash)].filter(Boolean); } catch (e) { ts = []; }
      for (const t of ts) {
        if (!t || !Array.isArray(t.on) || !t.on.length) continue;
        const ons = t.on.filter((h) => objects.get(h));
        if (ons.length) out.push({ target: a.hash, on: ons, when: t.when, then: t.then });
      }
    }
  }
  out.sort((x, y) => (x.target < y.target ? -1 : x.target > y.target ? 1 : 0));   // (stable: a piece's wires keep their order)
  // (how a slot joins its wires, for the ALL / ANY beside the target's badge: the trigger backend's own answer)
  const be = ch && ch.triggerCard && ch.triggerCard.backend;
  const joinOf = (w) => {
    try {
      const a = objects.get(w.target), sl = be && be.slotsOf ? be.slotsOf(a).find((x) => x.then === w.then) : null;
      const now = sl ? be.slotNow(w.target, sl) : null;
      return now && now.n > 1 ? now.needs : null;
    } catch (e) { return null; }
  };
  // (a wire's colour: its trigger's kind, one colour per kind everywhere, wireicons.js WHEN_KINDS (a design decision, 2026-12-02); what it does is its target's badge)
  out.forEach((w, i) => { const fx = fxOf(w.then); w.n = i + 1; w.slot = fx.off ? "off" : "on"; w.color = (WHEN_KINDS[w.when] || [null, COLOR[w.slot]])[1]; w.icon = fx.icon; w.join = joinOf(w); });
  wires = out;
}

// a piece's wire end in the world, or null while it is not drawn (another age's set, another room, hidden)
function endOf(h) {
  const base = objects.get(h);
  if (!base) return null;
  const a = shownObject(base);   // (a drag's preview position too)
  if (!a.p || !S.data || !drawMode(a) || (roomOf(a) !== null && !inRoom(a) && !S.selection.includes(h))) return null;
  return new THREE.Vector3(a.p[0], a.p[1] + LIFT, a.p[2]);
}

function ensureLayer() {
  if (layer && layer.isConnected) return true;
  const view = canvas && canvas.parentElement;
  if (!view) return false;
  layer = document.createElement("canvas");
  layer.className = "wirelayer";
  layer.setAttribute("aria-hidden", "true");
  view.append(layer);
  ctx2d = layer.getContext("2d");
  return !!ctx2d;
}

const _a = new THREE.Vector3(), _b = new THREE.Vector3();
// a world segment on screen (css px), clipped to the camera's near plane; null when wholly behind
function segment(p, q, w, h) {
  _a.copy(p).applyMatrix4(camera.matrixWorldInverse);
  _b.copy(q).applyMatrix4(camera.matrixWorldInverse);
  const zn = -camera.near - 0.01;
  if (_a.z > zn && _b.z > zn) return null;
  if (_a.z > zn) _a.lerp(_b, (_a.z - zn) / (_a.z - _b.z));
  else if (_b.z > zn) _b.lerp(_a, (_b.z - zn) / (_b.z - _a.z));
  const pa = _a.applyMatrix4(camera.projectionMatrix), pb = _b.applyMatrix4(camera.projectionMatrix);
  return [(pa.x + 1) / 2 * w, (1 - pa.y) / 2 * h, (pb.x + 1) / 2 * w, (1 - pb.y) / 2 * h];
}
function screenOf(p, w, h) {
  _a.copy(p).applyMatrix4(camera.matrixWorldInverse);
  if (_a.z > -camera.near) return null;
  _a.applyMatrix4(camera.projectionMatrix);
  return [(_a.x + 1) / 2 * w, (1 - _a.y) / 2 * h];
}

// a round badge with an icon: at a source (dark, ringed in the wire's colour) or at a target (filled with it)
const R = 10;
function badge(x, y, icon, color, k, filled) {
  const ox = k * (R * 2 + 3);   // (a piece at the end of several wires: its badges side by side)
  ctx2d.beginPath();
  ctx2d.arc(x + ox, y, R, 0, Math.PI * 2);
  ctx2d.fillStyle = filled ? color : "rgba(16,16,18,.92)";
  ctx2d.fill();
  ctx2d.lineWidth = filled ? 1.5 : 1.75;
  ctx2d.strokeStyle = filled ? "rgba(16,16,18,.9)" : color;
  ctx2d.stroke();
  ctx2d.save();
  ctx2d.translate(x + ox - 6.5, y - 6.5);
  ctx2d.scale(13 / 16, 13 / 16);
  ctx2d.lineWidth = 1.7;
  ctx2d.lineCap = "round"; ctx2d.lineJoin = "round";
  ctx2d.strokeStyle = filled ? "#101012" : "#fff";
  ctx2d.stroke(pathOf(icon));
  ctx2d.restore();
}
function joinMark(x, y, word, color) {
  ctx2d.font = "700 9.5px system-ui, sans-serif";
  const w = ctx2d.measureText(word).width + 10;
  ctx2d.beginPath();
  ctx2d.roundRect(x, y - 7.5, w, 15, 7.5);
  ctx2d.fillStyle = "rgba(16,16,18,.92)";
  ctx2d.fill();
  ctx2d.lineWidth = 1;
  ctx2d.strokeStyle = color;
  ctx2d.stroke();
  ctx2d.fillStyle = "#fff";
  ctx2d.textAlign = "left";
  ctx2d.textBaseline = "middle";
  ctx2d.fillText(word, x + 5, y + 0.5);
}
function arrowHead(s, color, big) {
  const dx = s[2] - s[0], dy = s[3] - s[1], L = Math.hypot(dx, dy);
  if (L < 70) return;
  const ux = dx / L, uy = dy / L, x = s[0] + dx * 0.55, y = s[1] + dy * 0.55, a = big ? 7 : 5.5;
  ctx2d.beginPath();
  ctx2d.moveTo(x + ux * a, y + uy * a);
  ctx2d.lineTo(x - ux * a - uy * a * 0.8, y - uy * a + ux * a * 0.8);
  ctx2d.lineTo(x - ux * a + uy * a * 0.8, y - uy * a - ux * a * 0.8);
  ctx2d.closePath();
  ctx2d.fillStyle = color;
  ctx2d.strokeStyle = "rgba(8,10,14,.7)";
  ctx2d.lineWidth = 1;
  ctx2d.fill(); ctx2d.stroke();
}

export function tickWires(now = performance.now()) {
  if (dirty) rebuild();
  const focus = new Set(S.selection);
  if (hovered) focus.add(hovered);
  if (picked && !wires.some((w) => w.target === picked.target && w.on.includes(picked.from))) picked = null;   // (gone: undone, removed)
  const shown = !wires.length ? [] : only ? wires.filter((w) => only.has(`${w.target}|${w.then}`)) : allOn ? wires : wires.filter((w) => focus.has(w.target) || w.on.some((h) => focus.has(h)) || (picked && picked.target === w.target));
  hits = { segs: [], badges: [] };
  if (!shown.length) {
    if (drawn && ctx2d) { ctx2d.clearRect(0, 0, layer.width, layer.height); drawn = false; }
    return;
  }
  if (!ensureLayer()) return;
  const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(2, devicePixelRatio || 1);
  if (layer.width !== Math.round(w * dpr) || layer.height !== Math.round(h * dpr)) { layer.width = Math.round(w * dpr); layer.height = Math.round(h * dpr); }
  ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx2d.clearRect(0, 0, w, h);
  drawn = true;
  camera.updateMatrixWorld();
  void now;
  const badges = [];   // [x, y, icon, color, hash it sits on, target, from, filled, join word]
  const targetDone = new Set(), sourceDone = new Set();
  for (const wire of shown) {
    const t = endOf(wire.target);
    if (!t) continue;
    const ts = screenOf(t, w, h);
    const tk = `${wire.target}|${wire.then}`;
    if (ts && !targetDone.has(tk)) {   // (one badge per slot of the target, however many wires feed it)
      targetDone.add(tk);
      badges.push([ts[0], ts[1], wire.icon, wire.color, wire.target, wire.target, wire.on.find((o) => endOf(o)) || wire.on[0], true, wire.join && !only ? wire.join.toUpperCase() : null]);
    }
    for (const o of wire.on) {
      const p = endOf(o);
      if (!p) continue;
      const s = segment(p, t, w, h);
      if (!s) continue;
      const sel = !!picked && picked.target === wire.target && picked.from === o;
      hits.segs.push([s[0], s[1], s[2], s[3], wire.target, o]);
      // (a dark band under the line: readable over snow and over night)
      ctx2d.lineCap = "round";
      ctx2d.lineWidth = sel ? 7 : 5;
      ctx2d.strokeStyle = "rgba(8,10,14,.6)";
      ctx2d.beginPath(); ctx2d.moveTo(s[0], s[1]); ctx2d.lineTo(s[2], s[3]); ctx2d.stroke();
      ctx2d.lineWidth = sel ? 3.5 : 2;
      ctx2d.strokeStyle = sel ? "#fff" : wire.color;
      ctx2d.beginPath(); ctx2d.moveTo(s[0], s[1]); ctx2d.lineTo(s[2], s[3]); ctx2d.stroke();
      arrowHead(s, sel ? "#fff" : wire.color, sel);
      const ps = screenOf(p, w, h), sk = `${o}|${wire.when}|${wire.slot}`;
      if (ps && !sourceDone.has(sk)) { sourceDone.add(sk); badges.push([ps[0], ps[1], wire.when, wire.color, o, wire.target, o, false, null]); }
    }
  }
  const per = new Map();   // hash -> how many badges it has so far
  for (const [x, y, icon, color, hh, target, from, filled, join] of badges) {
    const k = per.get(hh) || 0;
    per.set(hh, k + 1);
    badge(x, y, icon, color, k, filled);
    if (join) { joinMark(x + k * (R * 2 + 3) + R + 4, y, join, color); per.set(hh, k + 2.2); }
    hits.badges.push([x + k * (R * 2 + 3), y, target, from]);
  }
}

// A DOOR HAS TWO SIDES (tasks/ROOMS_PLAN.md Step C; a design decision, 2026-11-27). A door you placed, or a Room Change box, keeps the room on its Front (the door's own +z side) and on its Back
// (changes.js DOOR SIDES); the build writes the game's own doorway boxes from them (oot/roomdoors.py), one each side, where the game's own doors of that
// kind have theirs (GET /api/roomdoors, read once).
//   - Properties: a Sides row instead of the Room row: Front and Back pickers (Outside or one of the map's rooms), a colour dot per room, Swap.
//   - The view: with a door selected, a label on each side where its doorway box stands, "Front · 2 Crypt" / "Back · Outside", in the room's colour.
//     Drawn again only when the selection, the level or a room changes (sprites in the scene; nothing per frame, no layout read).
//   - Placing a door: the side nearer the camera takes the active room; the other side the room of your nearest object behind the door (within
//     BEHIND_M, in another room), else Outside (ChangeStore.doorSides, called inside the add: one undo step).
//   installRoomDoors(editor, changes, {scene}) → {row(hash) → element | null, ready: Promise, isDoor(hash), labels: [sprites], paint(), dispose()}
import * as THREE from "three";
import { h } from "./dom.js";
import { helpMark } from "../tips.js";
import { ChangeStore } from "./changes.js";
import { fromEuler, apply } from "./snap/magnets.js";

export const HELP = "A door sets the room Link is in as he walks through it, like the game's own doors: the Front side's room as he steps out on "
  + "the front, the Back side's as he steps out on the back. The labels in the view show which side is which while the door is selected. "
  + "Outside is the map itself. It works whichever way he comes, even after falling in from somewhere else.";
const BEHIND_M = 40;      // (how far behind a new door your objects decide its other side)
const MAX_LABELLED = 8;   // (doors labelled at once: a selection of many shows the first few)
const LABEL_W = 3.2, LABEL_H = 0.8;      // (metres)
const OUT_COLOR = "#8a93a3";

// one colour per room, the same everywhere it is shown (the golden angle round the colour wheel: neighbours never look alike)
export const roomColor = (n) => (n ? `hsl(${Math.round((n * 137.508) % 360)}, 70%, 58%)` : OUT_COLOR);

let modelP = null, model = null;      // (GET /api/roomdoors: {type: {front, back}}, once a page)
export function loadModel(api) {
  if (!modelP) {
    const get = api && api.get ? api.get("/api/roomdoors") : fetch("/api/roomdoors").then((r) => (r.ok ? r.json() : Promise.reject(new Error(`/api/roomdoors: ${r.status}`))));
    modelP = Promise.resolve(get).then((r) => {
      model = (r && r.doors) || {};
      ChangeStore.doorTypes = new Set(Object.keys(model));
      return model;
    });
    modelP.catch(() => { modelP = null; });
  }
  return modelP;
}
// (tests) the door model as GET /api/roomdoors gives it, or null to forget it
export function setModel(m) {
  model = m || null;
  modelP = m ? Promise.resolve(m) : null;
  ChangeStore.doorTypes = m ? new Set(Object.keys(m)) : null;
}

// where each side's box stands, its middle: [front, back] world points, or null
function sideSpots(a) {
  if (!a || !Array.isArray(a.p)) return null;
  const R = fromEuler(a.r || [0, 0, 0]);
  if (a.roomChange === true) {      // (a Room Change box: its two halves, oot/roomdoors.py marker_boxes)
    const hz = Math.abs((a.s || [1, 1, 1])[2]) / 2;
    return [hz, -hz].map((z) => { const v = apply(R, [0, 0, z]); return [a.p[0] + v[0], a.p[1] + v[1], a.p[2] + v[2]]; });
  }
  const m = model && model[a.type];
  if (!m) return null;
  return [m.front, m.back].map((g) => {      // (the box rises from its Translate: its middle is Scale y up, in its own turn)
    const at = apply(R, g.at), up = apply(fromEuler(g.rot || [0, 0, 0]), [0, (g.scale || [1, 1, 1])[1], 0]), u = apply(R, up);
    return [a.p[0] + at[0] + u[0], a.p[1] + at[1] + u[1], a.p[2] + at[2] + u[2]];
  });
}

const texCache = new Map();      // "side|n|name" -> texture (kept while the page lives; cleared past TEX_MAX)
const TEX_MAX = 256;
function labelTexture(side, n, name) {
  const key = `${side}|${n}|${name}`;
  let t = texCache.get(key);
  if (t) return t;
  if (texCache.size >= TEX_MAX) { for (const x of texCache.values()) x.dispose(); texCache.clear(); }
  const c = document.createElement("canvas");
  c.width = 512; c.height = 128;
  const g = c.getContext("2d");
  if (g) {
    g.fillStyle = "rgba(16,18,22,0.88)";
    g.beginPath(); g.roundRect ? g.roundRect(4, 14, 504, 100, 22) : g.rect(4, 14, 504, 100); g.fill();
    g.fillStyle = roomColor(n);
    g.beginPath(); g.roundRect ? g.roundRect(4, 14, 30, 100, [22, 0, 0, 22]) : g.rect(4, 14, 30, 100); g.fill();
    g.font = "600 34px system-ui, sans-serif"; g.fillStyle = "#c9ced6"; g.textBaseline = "middle";
    const head = side === "front" ? "▲ Front" : "▼ Back";
    g.fillText(head, 50, 46);
    g.font = "700 40px system-ui, sans-serif"; g.fillStyle = "#fff";
    let txt = n ? `${n} · ${name}` : "Outside";
    const room = 450;
    if (g.measureText(txt).width > room) { while (txt.length > 1 && g.measureText(txt + "…").width > room) txt = txt.slice(0, -1); txt += "…"; }
    g.fillText(txt, 50, 88);
  }
  t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  texCache.set(key, t);
  return t;
}

export function installRoomDoors(editor, changes, { scene = null, camera = null } = {}) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const ro = () => !!(changes.store && changes.store.readOnly);
  const offs = [];
  const ready = loadModel(editor.api).then(() => { paint(); if (changes.properties && changes.properties.rerender) changes.properties.rerender(); }, () => {});
  const isDoor = (hash) => !!(changes.roomSidesOf && changes.roomSidesOf(hash) !== undefined);

  // ---- defaults for a door being placed (inside the add: one undo step)
  ChangeStore.doorSides = (c, set, store) => {
    const act = store.roomActive(set) || 0;
    const cam = camera && camera.position ? [camera.position.x, camera.position.y, camera.position.z] : null;
    const fwd = apply(fromEuler(c.rotate || [0, 0, 0]), [0, 0, 1]), p = c.translate;
    const dot = (q) => (q[0] - p[0]) * fwd[0] + (q[1] - p[1]) * fwd[1] + (q[2] - p[2]) * fwd[2];
    const camFront = cam ? dot(cam) >= 0 : true;
    let other = 0, best = BEHIND_M * BEHIND_M;
    const sets = store._roomSets(store.roomKey(set));
    for (const x of store.d.changes) {      // (once, when a door is placed: never per frame)
      if (x === c || x.op !== "add" || !sets.has(x.set) || !Number.isInteger(x.roomNo) || x.roomNo === act || !Array.isArray(x.translate)) continue;
      if (store._isDoorAdd(x)) continue;
      const q = x.translate, d = dot(q);
      if (camFront ? d >= 0 : d <= 0) continue;      // (on the camera's side: not behind)
      const dd = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2;
      if (dd < best) { best = dd; other = x.roomNo; }
    }
    return camFront ? [act, other] : [other, act];
  };

  // ---- the labels
  const group = new THREE.Group();
  group.name = "door sides";
  if (scene) scene.add(group);
  const sprites = [];
  function sprite(i) {
    if (!sprites[i]) {
      const s = new THREE.Sprite(new THREE.SpriteMaterial({ depthTest: false, transparent: true }));
      s.scale.set(LABEL_W, LABEL_H, 1);
      s.renderOrder = 997;
      group.add(s);
      sprites[i] = s;
    }
    return sprites[i];
  }
  function paint() {
    const sel = (editor.selection ? editor.selection() : []).slice(0, MAX_LABELLED);
    let k = 0;
    if (model && changes.rooms && changes.rooms().length) for (const hash of sel) {
      const sides = changes.roomSidesOf ? changes.roomSidesOf(hash) : undefined;
      if (!sides) continue;
      const spots = sideSpots(editor.objects.get(hash));
      if (!spots) continue;
      ["front", "back"].forEach((side, i) => {
        const s = sprite(k++), n = sides[i];
        const t = labelTexture(side, n, n ? changes.roomName(n) : "Outside");
        if (s.material.map !== t) { s.material.map = t; s.material.needsUpdate = true; }
        s.position.set(spots[i][0], spots[i][1], spots[i][2]);
        s.userData.hash = hash; s.userData.side = side; s.userData.room = n;
        s.visible = true;
      });
    }
    for (let i = k; i < sprites.length; i++) sprites[i].visible = false;
    return k;
  }
  let queued = false;
  const later = () => { if (queued) return; queued = true; queueMicrotask(() => { queued = false; paint(); }); };
  if (editor.on) for (const ev of ["selection:changed", "objects:changed", "layout:loaded"]) offs.push(editor.on(ev, later));
  if (changes.on) offs.push(changes.on("changes:updated", later), changes.on("rooms:active", later));

  // ---- Properties: Front, Back, Swap
  function picker(hash, which, sides, rooms) {
    const cur = sides[which];
    const label = (n) => (n ? `${n} · ${changes.roomName(n)}` : "Outside");
    const sel = h("select.z-input.oe-side-sel", { "data-k": which ? "side-back" : "side-front", "aria-label": which ? "Room on the back side" : "Room on the front side", disabled: ro(), title: label(cur) });
    for (const n of [0, ...rooms.map((r) => r.n)]) sel.append(h("option", { value: String(n), selected: cur === n }, label(n)));
    sel.addEventListener("change", () => {
      const s = changes.roomSidesOf(hash).slice();
      s[which] = Number(sel.value);
      try { changes.setRoomSides(hash, s); } catch (e) { toast(e.message, "warn"); }
    });
    const dot = h("span.oe-side-dot", { "aria-hidden": "true" });
    dot.style.background = roomColor(cur);
    return h("label.oe-side", h("span.oe-side-l", which ? "▼ Back" : "▲ Front"), dot, sel);
  }
  function row(hash) {
    const sides = changes.roomSidesOf ? changes.roomSidesOf(hash) : undefined;
    if (!sides) return null;
    const rooms = changes.rooms();
    const swap = h("button.z-btn.sm.oe-side-swap", { type: "button", "data-k": "side-swap", disabled: ro() || sides[0] === sides[1], title: "Swap the two sides", "aria-label": "Swap the two sides" }, "⇄ Swap");
    swap.addEventListener("click", () => { try { changes.swapRoomSides(hash); } catch (e) { toast(e.message, "warn"); } });
    const old = changes.roomSidesOld && changes.roomSidesOld(hash);
    const say = sides[0] === sides[1] && sides[0] ? h("div.z-field-say.oe-side-say", { "data-k": "side-same" },
      old ? "Both sides are its room, as it was placed. Pick the room on each side." : "Both sides are the same room: going through changes nothing.") : null;
    return h("div.oe-sides", { "data-k": "sides-row" },
      h("div.oe-sides-h", h("span.oe-room-l", "Sides"), helpMark(HELP)),
      picker(hash, 0, sides, rooms), picker(hash, 1, sides, rooms), swap, say);
  }

  later();
  return {
    row, ready, isDoor, paint,
    get labels() { return sprites.filter((s) => s.visible); },
    dispose() {
      for (const o of offs) if (typeof o === "function") o();
      if (ChangeStore.doorSides) ChangeStore.doorSides = null;
      for (const s of sprites) s.material.dispose();
      group.removeFromParent();
    },
  };
}

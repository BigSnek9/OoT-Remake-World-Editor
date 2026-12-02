// Drawing the layout's objects: instanced meshes per type (real shapes, boxes, pins, volumes, ghosts), the selection
// outline and its links, picking, on-screen previews of moves, and the ground under the mouse.
import * as THREE from "three";
import { attach as livingAttach } from "./living.js";
import { S, $, ROLE_COLOR, shownInState, eyeHidden, matches, shownObject, objects, on, groupsOf, GROUP_LINES, changesApi } from "./state.js";
import { scene, camera, canvas, asOverlay, OVERLAY } from "./core.js";
import { shapeMaterial, texMaterial, gameMaterial, isWater } from "./materials.js";
import { isFlame, shineFlames } from "./flame.js";
import { isPoison } from "./poison.js";
import { bakeOn, bakeMaterial, bakeGeometry, probesOn, probeMaterial, probeGeometry, BAKE } from "./lighting.js";
import { roomOf, inRoom } from "./lens.js";
import { heightAt } from "./terrain.js";
import { sizeOf } from "./guides.js";
import { visual, onVisual } from "./visuals.js";
import { stopsLink } from "./walls.js";
import { logicBoxOf, BOX_M } from "./logicbox.js";
import { touchedBySelection, logicDrawn, glyphLayer, clearGlyphs, moveGlyph, pickGlyph, setChips, setNearFace, railsFor,
  railLayer, exitChips, linkColour, ringLayer } from "./logic.js";

const boxGeo = new THREE.BoxGeometry(1, 1, 1);
const pinGeo = new THREE.OctahedronGeometry(0.35);
// an Event trigger (EventRequestActor): a map-pin drop 0.9 m wide and 1.5 m tall with its tip on the spot (a design decision, 2026-11-13: larger, and
// a shape of its own, as it went unnoticed: it was the same 0.35 m pin as every other helper)
const EVENT_TYPE = "EventRequestActor";
const eventGeo = new THREE.LatheGeometry([[0, 0], [0.16, 0.45], [0.38, 0.85], [0.45, 1.05], [0.4, 1.27], [0.24, 1.44], [0, 1.5]].map(([x, y]) => new THREE.Vector2(x, y)), 20);
eventGeo.userData.keep = true;   // (shared: never disposed with a layer)
// a CAMERA PIECE (web/js/edit/camerapiece.js; an added DestinationAnchor whose add says what it films): a see-through four-sided cone, its tip where the camera stands,
// opening 1.6 m along the piece's own +z (the way the camera looks) at the game's 50 degrees, with a small solid body behind the tip. Plain anchors stay helpers.
const CAM_LEN = 1.6, CAM_R = CAM_LEN * Math.tan(25 * Math.PI / 180) * Math.SQRT2;
const cameraGeo = new THREE.ConeGeometry(CAM_R, CAM_LEN, 4, 1, true).rotateY(Math.PI / 4).rotateX(-Math.PI / 2).translate(0, 0, CAM_LEN / 2);
const cameraBodyGeo = new THREE.BoxGeometry(0.36, 0.28, 0.42).translate(0, 0, -0.21);
cameraGeo.userData.keep = cameraBodyGeo.userData.keep = true;
const CAMERA_COLOR = 0x7fd8ff;
export const isCameraPiece = (a) => !!(a && a.camera);
// a LINK SPOT (changes.js SPOT; an added DestinationAnchor whose add says spot "link"): where Teleport Link puts Link. A see-through box 0.6 x 1.7 x 0.6 m
// (Link's size, about; the kit's own `size`) standing on the spot, as the other Logic Boxes are see-through boxes (logicbox.js), in its own colour, and a
// solid arrow on the floor along the piece's own +z, the way Link will face
const SPOT_COLOR = logicBoxOf({ id: "link_spot" }).color;
// (a cube of adult Link's height, as every Logic Box: a design decision, 2026-11-17)
const spotGeo = new THREE.BoxGeometry(BOX_M, BOX_M, BOX_M).translate(0, BOX_M / 2, 0);
const spotEdgePts = (() => { const g = new THREE.EdgesGeometry(spotGeo), a = g.attributes.position, p = []; for (let i = 0; i < a.count; i++) p.push(new THREE.Vector3().fromBufferAttribute(a, i)); g.dispose(); return p; })();
const spotArrowGeo = new THREE.ConeGeometry(0.22, 0.55, 3).rotateX(Math.PI / 2).translate(0, 0.06, BOX_M / 2 + 0.32);
spotGeo.userData.keep = spotArrowGeo.userData.keep = true;
export const isLinkSpot = (a) => !!(a && a.spot === "link");
const cameraMatrix = (a) => new THREE.Matrix4().compose(new THREE.Vector3(...a.p), new THREE.Quaternion().setFromEuler(new THREE.Euler(a.r[0], a.r[1], a.r[2], "ZYX")), new THREE.Vector3(1, 1, 1));
const edgePts = (() => {   // the 12 edges of the unit box, as 24 points
  const c = [-0.5, 0.5], p = [];
  for (const a of c) for (const b of c) {
    p.push([-0.5, a, b], [0.5, a, b], [a, -0.5, b], [a, 0.5, b], [a, b, -0.5], [a, b, 0.5]);
  }
  return p.map((v) => new THREE.Vector3(...v));
})();
// a box whose model is not decoded: only the ends of each edge (dashed corners), so it does not pass for a real object
const cornerPts = (() => {
  const p = [];
  for (let i = 0; i < edgePts.length; i += 2) {
    const a = edgePts[i], b = edgePts[i + 1];
    p.push(a, a.clone().lerp(b, 0.28), b.clone().lerp(a, 0.28), b);
  }
  return p;
})();
// unit sphere (three great circles) and unit cylinder (two rims, four sides): diameter 1, as the unit box
const ring = (axis, y = 0, r = 0.5, n = 32) => {
  const p = [];
  for (let i = 0; i < n; i++) for (const k of [i, i + 1]) {
    const t = k / n * Math.PI * 2, c = Math.cos(t) * r, s = Math.sin(t) * r;
    p.push(axis === "y" ? new THREE.Vector3(c, y, s) : axis === "x" ? new THREE.Vector3(y, c, s) : new THREE.Vector3(c, s, y));
  }
  return p;
};
const spherePts = [...ring("y"), ...ring("x"), ...ring("z")];
const ballPts = [...ring("y", 0, 1), ...ring("x", 0, 1), ...ring("z", 0, 1)];      // (radius 1: a look zone drawn from its own matrix)
// A LOOK ZONE (the game's palette zones, and the Light Zone placed as one: oot/lightzone.py) is the Sphere primitive with its Scale the radius
// (its ActorParam's BancPrimitiveModelComponent/Sphere [files]): drawn as that ball, in a box of [-1, 1] (the type info's) or from its own matrix
export const isLookZone = (a) => /^(EnvPaletteTimeTableChangeArea|FixedEnvPaletteChangeArea|WeatherPaletteChangeArea)$/.test(String((a && a.type) || "").replace(/_MkS$/, ""));
const cylinderPts = [...ring("y", -0.5), ...ring("y", 0.5),
  ...[0, 1, 2, 3].flatMap((k) => { const t = k * Math.PI / 2, x = Math.cos(t) * 0.5, z = Math.sin(t) * 0.5; return [new THREE.Vector3(x, -0.5, z), new THREE.Vector3(x, 0.5, z)]; })];
// a volume's shape from Dynamic.RigidBodyShapeType: 3 box (most), 0 sphere, 2 cylinder (0 and 2: probably; not confirmed)
export function volumeShape(a) {
  const d = (a.raw && a.raw.Dynamic) || {};
  const code = typeof d.RigidBodyShapeType === "number" ? d.RigidBodyShapeType : null;
  const name = code === 0 ? "sphere" : code === 2 ? "cylinder" : code === null || code === 3 ? "box" : `box (shape ${code} not known)`;
  return { code, name, pts: code === 0 ? spherePts : code === 2 ? cylinderPts : edgePts };
}
// THE TYPE AN OBJECT IS DRAWN AS: its own, or the actor its option answers lead to (`look`, set by the editing layer: the Torch's Model list picks another
// actor, and the editor shows that model too: a design decision, 2026-11-15). Its shape and its size follow this; what it IS stays `type`.
// A PIECE A CUT REACHES (the Wall Eraser, edit/eraser.js; oot/cut.py view_names) is drawn as its cut copy's model, as the build makes it: S.cutLook,
// the shown map's {scene hash: copy name}, set only once that model is loaded.
export const shapeType = (a) => (S.cutLook && S.cutLook.get(a.hash)) || a.look || a.type;
// what an object's outline is drawn with, in its outline space
const outlinePts = (a) => isLookZone(a) ? (kindOf(a) === "vol" ? ballPts : spherePts) : kindOf(a) === "vol" ? volumeShape(a).pts : undecoded(a) ? cornerPts : edgePts;
// the solid an outline's points are the edges of (an outline entry's `pts`, in its `fn` space), or null: the unit box, the sphere of radius 0.5, the ball
// of radius 1, the upright cylinder of radius 0.5 and height 1 (highlight.js: a held one's touch lines)
export const outlineShape = (pts) => (pts === edgePts || pts === cornerPts ? "box" : pts === spherePts ? "sphere" : pts === ballPts ? "ball" : pts === cylinderPts ? "cylinder" : null);
// a box drawn from the type's size because its real model is not decoded (or not loaded yet)
export const undecoded = (a) => !!S.data && kindOf(a) === "box" && !S.geo.get(shapeType(a));
// A model only partly drawn: its decoded shapes cover less than 75% of its type's size in the actor database along some
// axis (shapes this reader skips or cannot place). The view must say so (rule 7) rather than look complete.
export const PARTLY = 0.75;
export function coverOf(geo, lo, hi) {
  if (!geo || !lo || !hi) return 1;
  if (!geo.boundingBox) geo.computeBoundingBox();
  const b = geo.boundingBox;
  let c = 1;
  for (const [k, i] of [["x", 0], ["y", 1], ["z", 2]]) { const want = hi[i] - lo[i]; if (want > 0.2) c = Math.min(c, (b.max[k] - b.min[k]) / want); }
  return c;
}
export function partlyDrawn(a) {
  if (a.role === "Characters" || S.provisional.has(a.type)) return false;   // (a character's rest pose is not the pose its database box was taken in; a stand-in size is not a database box)
  const g = S.data && S.geo.get(shapeType(a)), db = g && S.data.bounds[shapeType(a)];
  if (!g || !db) return false;
  if (g.userData.cover === undefined) g.userData.cover = coverOf(g, db[0], db[1]);
  return g.userData.cover < PARTLY;
}
let layers = [];        // what draw() made: removed on the next draw
const pickables = [];   // {mesh, ids: hash per instance}
const placed = new Map();   // hash -> [{mesh, i, fn} | {lines, at, fn, color}]: where each object's instances are (previews)
const shapedMeshes = [];    // the real-shape meshes (groundAt)

// rotation order: the game's Rotate is radians about x, y, z applied as Euler "ZYX" (the editing tools must match this). An
// enemy's Size setting (MAKER.md 24: settings.size, guides.js) multiplies the drawn scale.
export function actorMatrix(a) {
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(a.r[0], a.r[1], a.r[2], "ZYX"));
  m.compose(new THREE.Vector3(...a.p), q, new THREE.Vector3(...a.s).multiplyScalar(sizeOf(a)));
  return m;
}
// A locked layer (Scenery by default) cannot be clicked in 3D, except for what was added in this editor: anything placed
// must stay selectable (a placed Spirit Temple wall is Scenery); and a ladder, which Link climbs: the game's own collision says so
// (the layout's `ladders`, oot/climb.py). The Sacred Forest Meadow's stone ladder could not be clicked, nor Kokiri Forest's (seen in testing).
export const isLadder = (t) => !!(S.data && S.data.ladders && S.data.ladders.includes(String(t || "").replace(/_MkS$/, "")));
// And scenery the game gives a life (the layout's `breakables`, oot/breakable.py): a bomb cover over a hole in Hyrule Field, an archery target.
export const isBreakable = (t) => !!(S.data && S.data.breakables && S.data.breakables.includes(String(t || "").replace(/_MkS$/, "")));
// And a piece the user locked by hand (its right-click menu's Lock: changes.isHeld, the level's `held`): never clicked in 3D, whatever it is.
const heldHere = (a) => { const api = changesApi(), ch = api && (api.isHeld ? api : api.store); try { return !!(ch && ch.isHeld && ch.isHeld(a.hash)); } catch (e) { return false; } };
export const lockedObj = (a) => heldHere(a) || (S.locked.has(a.role) && S.orig.has(a.hash) && !isLadder(a.type) && !isBreakable(a.type));
// The box an object is drawn as, in its own space: its type's model bounds, a unit volume, or a pin.
export function kindOf(a) {
  if (S.data.bounds[shapeType(a)]) return "box";
  return a.hasScale ? "vol" : "pin";
}
export function localBox(a) {
  const b = S.data.bounds[shapeType(a)];
  if (!b) return { c: new THREE.Vector3(0, 0, 0), s: new THREE.Vector3(1, 1, 1) };
  const lo = new THREE.Vector3(...b[0]), hi = new THREE.Vector3(...b[1]);
  const s = hi.clone().sub(lo).max(new THREE.Vector3(0.05, 0.05, 0.05));
  return { c: lo.add(hi).multiplyScalar(0.5), s };
}
export function boxMatrix(a) {
  const { c, s } = localBox(a);
  return actorMatrix(a).multiply(new THREE.Matrix4().compose(c, new THREE.Quaternion(), s));
}
const pinMatrix = (a) => new THREE.Matrix4().makeTranslation(...a.p);
const ghostMatrix = (a) => kindOf(a) === "box" ? boxMatrix(a) : kindOf(a) === "vol" ? actorMatrix(a)
  : new THREE.Matrix4().makeTranslation(...a.p).multiply(new THREE.Matrix4().makeScale(0.7, 0.7, 0.7));
const outlineMatrix = (a) => kindOf(a) === "box" ? boxMatrix(a) : actorMatrix(a);

const HUGE = 60;   // m: a scenery box bigger than this is drawn as its outline (sky boxes, backdrops, whole-room meshes)
function huge(a) {
  const { s } = localBox(a);
  return Math.max(s.x * Math.abs(a.s[0]), s.y * Math.abs(a.s[1]), s.z * Math.abs(a.s[2])) > HUGE;
}
// types hidden when an area opens: the sky box and the distant backdrop cards
export const START_HIDDEN = /CubemapModel|FarView|SkyBox|_Sky_/;

// the colour of a piece the game draws as an effect, not a model (oot/markers.py: its box is its own shape's): fire orange, a lava spout red, blue fire blue
const MARKER_COLOR = { fire: new THREE.Color(0xff8a2a), lava: new THREE.Color(0xff3b1f), bluefire: new THREE.Color(0x5fb4ff), airwall: new THREE.Color(0xb59cff), enemyfloor: new THREE.Color(0x49c43a) };   // (an invisible wall: pale violet; an Enemy Floor grass green, apart from the Teleport Spot's mint since 2026-11-24)
const OTHER_WALL = new THREE.Color(0x8c96a8);   // (a wall that stops a horse, an enemy, the camera ..., not Link: grey. walls.js)
export const markerOf = (a) => (S.data && S.data.markers && S.data.markers[String(shapeType(a)).replace(/_MkS$/, "")]) || null;
export function colorOf(a) {
  const lb = logicBoxOf(a);      // (a Logic Box: its own colour, the one its Toolbox tile shows; logicbox.js)
  if (lb) return new THREE.Color(lb.color);
  const mk = markerOf(a);
  if (mk === "airwall" && !stopsLink(a)) return OTHER_WALL.clone();
  if (mk && MARKER_COLOR[mk]) return MARKER_COLOR[mk].clone();
  const c = (ROLE_COLOR[a.role] || ROLE_COLOR.Scenery).clone();
  if (a.role === "Scenery") {   // (types told apart by a slight shade)
    let h = 0;
    for (const ch of a.type) h = (h * 31 + ch.charCodeAt(0)) | 0;
    c.offsetHSL(0, 0, ((h & 255) / 255 - 0.5) * 0.12);
  }
  return c;
}

// "solid", "ghost" or null (not drawn)
const GAME_SHOWN = /FarView/;   // (hidden while editing; the Game view shows them, as the game does)
export function drawMode(a) {
  if (S.look === "game" && GAME_SHOWN.test(a.type) && matches(a)) return shownInState(a) ? "solid" : null;
  if (eyeHidden(a) || !matches(a)) return null;
  if (shownInState(a) || S.ghost === "all") return "solid";
  return S.ghost === "ghost" ? "ghost" : null;
}

// YOUR ROOMS (tasks/ROOMS_PLAN.md Step C0; a design decision, 2026-11-27): while the map has rooms (S.roomDim.on),
// an object you added whose room is not the active one is drawn at ROOM_DIM of its colour; the game's own objects never dim. The cost: an instance colour
// on the meshes that hold your objects (the materials are the same shared ones; no new material, no extra pass), written once per draw and once per
// switch of the active room for your objects only (mineDrawn), never per frame.
export const ROOM_DIM = 0.3;
const WHITE = new THREE.Color(1, 1, 1), DIM_GREY = new THREE.Color(ROOM_DIM, ROOM_DIM, ROOM_DIM), roomCol = new THREE.Color();
const mineDrawn = new Set();      // your objects drawn with a room tint (draw() fills it)
const mine = (a) => !S.orig.has(a.hash);
export const roomDimmed = (a) => !!(S.roomDim.on && a && mine(a) && (a.roomNo || null) !== S.roomDim.active);
// the active room changed (or rooms came or went): repaint your objects' tints; a redraw only when the map's rooms come or all go (the meshes
// then need their instance colours). Returns how many of your objects were repainted, -1 for a redraw
export function setRoomDim(on, active) {
  const was = S.roomDim;
  on = !!on; active = on ? active ?? null : null;
  if (was.on === on && was.active === active) return 0;
  S.roomDim = { on, active };
  if (was.on !== on) { requestDraw(); return -1; }
  const bufs = new Set();
  let n = 0;
  for (const h of mineDrawn) {
    const a = S.objs.get(h);
    if (!a) continue;
    const dim = roomDimmed(a);
    for (const e of placed.get(h) || []) {
      const o = e.mesh || e.lines, t = o && o.userData.roomTint;
      if (t === undefined) continue;
      if (t === "white") roomCol.copy(dim ? DIM_GREY : WHITE);
      else { if (t === "role") roomCol.copy(colorOf(a)); else roomCol.set(t); if (dim) roomCol.multiplyScalar(ROOM_DIM); }
      if (e.mesh) { if (!e.mesh.instanceColor) continue; e.mesh.setColorAt(e.i, roomCol); bufs.add(e.mesh.instanceColor); }
      else if (e.pts) {
        const col = e.lines.geometry.getAttribute("color");
        if (!col) continue;
        for (let j = 0; j < e.pts.length; j++) col.setXYZ(e.at + j, roomCol.r, roomCol.g, roomCol.b);
        bufs.add(col);
      }
    }
    n++;
  }
  for (const b of bufs) b.needsUpdate = true;
  return n;
}

function disposeLayer(l) {
  scene.remove(l);
  if (l.geometry !== boxGeo && l.geometry !== pinGeo && !l.geometry.userData.keep) l.geometry.dispose();
  if (l.isInstancedMesh) l.dispose();   // (its instance matrix and colour buffers)
  if (l.userData.ownMaterial) l.material.dispose();
}
export function clearScene() {
  for (const l of layers) disposeLayer(l);
  layers = [];
  pickables.length = 0;
  shapedMeshes.length = 0;
  placed.clear();
  clearGlyphs();
  for (const l of selLayers) { scene.remove(l); l.geometry.dispose(); l.material.dispose(); }
  selLayers = [];
  setNearFace(null);
  setChips("exit", []); setChips("link", []);
  clearHover();
}

// a redraw at the next frame (many changes in one go draw once)
let drawQueued = false;
export function requestDraw() {
  if (drawQueued) return;
  drawQueued = true;
  requestAnimationFrame(() => { drawQueued = false; draw(); });
}

export function draw() {
  clearScene();
  if (!S.data) return;
  const solid = [], ghost = [], vols = [], pins = [], shaped = [], points = [], exits = [], cams = [], spots = [];
  const touched = touchedBySelection();
  for (const a0 of S.list) {
    const a = shownObject(a0);
    const mode = drawMode(a);
    if (!mode) continue;
    // (added in this editor: always drawn as itself and clickable, whatever the Scenery switch says; a placed
    // Spirit Temple wall in a dungeon, where scenery is shown as outlines, was otherwise an unclickable outline)
    const added = !S.orig.has(a.hash);
    if (a.role === "Scenery" && S.scenery === "hidden" && !added && !S.selection.includes(a.hash)) continue;
    // (rooms bar: an object in a room not shown is left out; objects with no room, such as all scenery, stay)
    if (roomOf(a) !== null && !inRoom(a) && !S.selection.includes(a.hash)) continue;
    if (!isCameraPiece(a) && !isLinkSpot(a) && !logicDrawn(a, touched)) continue;   // (a Camera piece or a Link Spot is placed by hand, not a logic helper: its own rule below)
    if (a.role === "Exits" && mode !== "ghost") exits.push(a);
    if (mode === "ghost") ghost.push(a);
    else if (isCameraPiece(a)) cams.push(a);   // (a Camera piece: its cone, cameraGeo)
    else if (isLinkSpot(a)) spots.push(a);   // (a Link Spot: its upright and arrow, spotGeo)
    else if (kindOf(a) === "box" && a.role === "Scenery" && S.scenery === "outline" && !added) vols.push(a);
    else if (kindOf(a) === "box" && S.geo.get(shapeType(a))) shaped.push(a);   // its real shape
    else if (kindOf(a) === "box" && a.role === "Scenery" && !added && S.packed && S.packed.has(a.type)) vols.push(a);   // (no shape: a solid box would hide what's around it)
    // (a box that would swallow the view: its outline. Not an invisible wall: those are see-through on both sides and must stay pickable, however big; the
    // big ones could not be moved or removed: a reported bug, 2026-11-16)
    else if (kindOf(a) === "box" && huge(a) && markerOf(a) !== "airwall") vols.push(a);
    else if (kindOf(a) === "box") solid.push(a);
    else if (kindOf(a) === "vol") vols.push(a);
    else if ((a.role === "Logic" || a.role === "Exits") && a.type !== EVENT_TYPE) points.push(a);   // (fixed-size family glyphs; an Event trigger is a pin with its own big shape: eventGeo)
    else pins.push(a);
  }
  const note = (hash, entry) => { if (!placed.has(hash)) placed.set(hash, []); placed.get(hash).push(entry); };
  mineDrawn.clear();
  const inst = (geo, mat, list, matrixOf, pick, ownMaterial = false) => {
    if (!list.length) { if (ownMaterial) mat.dispose(); return null; }
    const mesh = new THREE.InstancedMesh(geo, mat, list.length);
    // (YOUR ROOMS: a mesh with one of your objects, while the map has rooms, gets a colour per instance even with a textured material (white, or
    // ROOM_DIM grey for one dimmed): the material's own instance colour, no new material. roomDim() repaints only these on a switch)
    const colour = mat.vertexColors !== undefined && !mat.userData.noColor;
    const roomy = !colour && !(mat.userData && mat.userData.noColor) && S.roomDim.on && list.some(mine);
    if (colour || roomy) mesh.userData.roomTint = colour ? "role" : "white";
    list.forEach((a, i) => {
      mesh.setMatrixAt(i, matrixOf(a));
      if (colour) mesh.setColorAt(i, roomDimmed(a) ? colorOf(a).multiplyScalar(ROOM_DIM) : colorOf(a));
      else if (roomy) mesh.setColorAt(i, roomDimmed(a) ? DIM_GREY : WHITE);
      note(a.hash, { mesh, i, fn: matrixOf });
      if (mine(a) && (colour || roomy)) mineDrawn.add(a.hash);
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere();
    mesh.userData.ownMaterial = ownMaterial;
    scene.add(mesh);
    layers.push(mesh);
    if (pick) pickables.push({ mesh, ids: list.map((a) => a.hash) });
    return mesh;
  };
  const pickRoles = (list) => list.filter((a) => !lockedObj(a));
  // real shapes: one instanced mesh per type; clicks go to an invisible box each (triangle tests are slow)
  const byType = new Map();
  for (const a of shaped) { const t = shapeType(a); if (!byType.has(t)) byType.set(t, []); byType.get(t).push(a); }
  for (const [t, all] of byType) {
    const g = S.geo.get(t);
    // (baked light: one mesh per bake cell, the instances with no lightmap in one more)
    const groups = new Map();
    if (bakeOn() && g.userData.bakeSlots.length) {
      for (const a of all) {
        const ci = BAKE.data.inst[a.hash] ? BAKE.data.inst[a.hash][0] : -1;
        if (!groups.has(ci)) groups.set(ci, []);
        groups.get(ci).push(a);
      }
    } else groups.set(-1, all);
    for (const [ci, list] of groups) {
      const probe = ci < 0 && probesOn();   // (no lightmap: the probes)
      const mats = S.look === "role" && !g.userData.textures.some((x) => isFlame(x.tex)) ? shapeMaterial   // (a fire wall stays flame in every look: flame.js)
        : ci >= 0 ? g.userData.textures.map((x) => bakeMaterial(x, ci))
        : probe ? g.userData.textures.map(probeMaterial)
        : g.userData.textures.map(S.look === "game" ? gameMaterial : (x) => texMaterial(x.tex, x.mode));
      const mesh = inst(ci >= 0 ? bakeGeometry(t, ci, list) : probe ? probeGeometry(t, list) : g, mats, list, actorMatrix, false);
      if (mesh) {
        mesh.userData.type = t;
        mesh.userData.ids = list.map((a) => a.hash);
        shapedMeshes.push(mesh);
        if (g.userData.textures.some((x) => isFlame(x.tex))) { delete mesh.userData.roomTint; shineFlames(mesh, mesh.userData.ids); }   // (a segment that starts Off: faint, flame.js; its instance colour is the flame's own, never your room's dimming)
        livingAttach(mesh, t, list);   // (the living view: characters play their idle when the server has it)
      }
      if (mesh && S.look === "game") {
        mesh.receiveShadow = true;
        mesh.castShadow = S.quality === "full" && !g.userData.textures.every((x) => isWater(x.tex) || isPoison(x.tex) || isFlame(x.tex) || x.tex === "@watervol");
      }
    }
  }
  const hitMaterial = () => {
    const m = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false, colorWrite: false });
    m.userData.noColor = true;
    return m;
  };
  const shapeBoxes = inst(boxGeo, hitMaterial(), pickRoles(shaped), boxMatrix, true, true);
  if (shapeBoxes) shapeBoxes.userData.shapeBox = true;   // (pickAt {shapes: false} leaves these out: groundAt tests the real shape)
  const counts = shaped.length + solid.length + vols.length + pins.length + points.length;
  // THE GAME'S LOOK (Lighting on): what the Hidden Boxes & Wires list switches on is drawn, over the lit frame as the Camera pieces are; the rest of the
  // helpers (the boxes of shapes not decoded, the state lens's ghosts) are not. Only walls and trigger boxes were kept before, so the list's other switches did
  // nothing with Lighting on (a reported bug, 2026-11-19: event anchors, the game's triggers, entrances and exits
  // all unseen). Entrances and exits show while anything in the list does.
  if (S.look === "game") {
    const mine = (a) => a.role === "Logic", exitsOn = S.logicShow.size > 0;      // (a Logic piece here passed logicDrawn: its family and its kind are on)
    const keep = (arr, f) => { let j = 0; for (const a of arr) if (f(a)) arr[j++] = a; arr.length = j; };
    keep(solid, mine); keep(vols, mine); keep(pins, mine);
    keep(points, (a) => mine(a) || (exitsOn && a.role === "Exits"));
    if (!exitsOn) exits.length = 0;
    ghost.length = 0;
  }
  const over = (o) => { if (o && S.look === "game") { o.traverse((c) => { if (c.material && !c.material.isShaderMaterial) c.material.fog = false; }); asOverlay(o); } return o; };
  const lift = (o) => {      // (unlit and out of the fog, in their own violet: the game's sun and fog over the frame turned them white)
    if (!o || S.look !== "game") return o;
    if (o.isInstancedMesh) { o.material.dispose(); o.material = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.22, depthWrite: false, fog: false, side: THREE.DoubleSide }); }
    else o.material.fog = false;
    return asOverlay(o);
  };
  // boxes standing in for a model that is not decoded: a faint fill (pickable; locked ones apart, so they never take a
  // click) and dashed corners, so they do not pass for the real object (rule 7; design section 5)
  // (both sides: a box the camera stands inside, as a wall stretched over a field, is seen and picked from within too; the walls round a
  // camera inside them could not be moved or removed: a reported bug, 2026-11-16)
  const faint = () => new THREE.MeshLambertMaterial({ transparent: true, opacity: 0.22, depthWrite: false, side: THREE.DoubleSide });
  lift(inst(boxGeo, faint(), pickRoles(solid), boxMatrix, true, true));
  lift(inst(boxGeo, faint(), solid.filter(lockedObj), boxMatrix, false, true));
  const isEvent = (a) => a.type === EVENT_TYPE, plainPin = (a) => !isEvent(a);
  over(inst(pinGeo, new THREE.MeshBasicMaterial(), pickRoles(pins).filter(plainPin), pinMatrix, true, true));
  over(inst(pinGeo, new THREE.MeshBasicMaterial(), pins.filter(lockedObj).filter(plainPin), pinMatrix, false, true));
  over(inst(eventGeo, new THREE.MeshBasicMaterial(), pickRoles(pins).filter(isEvent), pinMatrix, true, true));
  over(inst(eventGeo, new THREE.MeshBasicMaterial(), pins.filter(lockedObj).filter(isEvent), pinMatrix, false, true));
  // (Camera pieces: the see-through cone and its edges, and the body; clickable. In the game's look, where helpers are hidden, only while it or what it films is
  // selected: it is placed by hand, so it must be seen then)
  if (S.look === "game") { const sel = new Set(S.selection); cams.splice(0, cams.length, ...cams.filter((a) => sel.has(a.hash) || sel.has(a.camera.for))); }
  if (cams.length) {
    const see = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.22, depthWrite: false, side: THREE.DoubleSide });
    const edges = new THREE.MeshBasicMaterial({ wireframe: true, transparent: true, opacity: 0.95 });
    const body = new THREE.MeshBasicMaterial();
    // (its own colour; and drawn only over the game look's lit frame, which darkens what has no light of its own: core.js OVERLAY, as the selection outline.
    // Clicks still find it: the pick ray sees that layer too, rayAt)
    const tint = (mesh) => { if (!mesh) return mesh; const c = new THREE.Color(CAMERA_COLOR), d = c.clone().multiplyScalar(ROOM_DIM); for (let i = 0; i < mesh.count; i++) mesh.setColorAt(i, roomDimmed(cams[i]) ? d : c); mesh.userData.roomTint = CAMERA_COLOR; mesh.instanceColor.needsUpdate = true; mesh.layers.set(OVERLAY); return mesh; };
    const cone = tint(inst(cameraGeo, see, cams, cameraMatrix, true, true));
    if (cone) cone.userData.camera = true;
    tint(inst(cameraGeo, edges, cams, cameraMatrix, false, true));
    tint(inst(cameraBodyGeo, body, cams, cameraMatrix, true, true));
  }
  // (Teleport Spots: the see-through upright and the arrow, clickable, in every look. They were shown in the game's look only while selected, so with
  // Lighting on one could never be clicked to select it: a reported bug, 2026-11-18)
  if (spots.length) {
    const tint = (mesh) => { if (!mesh) return mesh; const c = new THREE.Color(SPOT_COLOR), d = c.clone().multiplyScalar(ROOM_DIM); for (let i = 0; i < mesh.count; i++) mesh.setColorAt(i, roomDimmed(spots[i]) ? d : c); mesh.userData.roomTint = SPOT_COLOR; mesh.instanceColor.needsUpdate = true; mesh.layers.set(OVERLAY); return mesh; };
    tint(inst(spotGeo, new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.25, depthWrite: false, side: THREE.DoubleSide }), spots, cameraMatrix, true, true));
    // (its edges: the box's twelve, not the triangles' diagonals)
    const edges = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: SPOT_COLOR, transparent: true, opacity: 0.9 }));
    const pos = [], w = new THREE.Vector3();
    spots.forEach((a, k) => { const m = cameraMatrix(a); for (const v of spotEdgePts) { w.copy(v).applyMatrix4(m); pos.push(w.x, w.y, w.z); } note(a.hash, { lines: edges, at: k * spotEdgePts.length, pts: spotEdgePts, fn: cameraMatrix }); });
    edges.geometry.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    edges.userData.ownMaterial = true;
    edges.layers.set(OVERLAY);
    scene.add(edges); layers.push(edges);
    tint(inst(spotArrowGeo, new THREE.MeshBasicMaterial(), spots, cameraMatrix, true, true));
  }
  // outlines: volumes (box, sphere or cylinder edges), scenery in Outline, and the corners of the boxes above;
  // volumes get an invisible box each for clicking
  const outlined = [...vols, ...solid];
  if (outlined.length) {
    const shapes = outlined.map(outlinePts);
    const total = shapes.reduce((n, p) => n + p.length, 0);
    const pos = new Float32Array(total * 3), col = new Float32Array(total * 3);
    const w = new THREE.Vector3();
    let at = 0;
    const offs = [];
    outlined.forEach((a, k) => {
      const m = outlineMatrix(a), c = roomDimmed(a) ? colorOf(a).multiplyScalar(ROOM_DIM) : colorOf(a), pts = shapes[k];
      if (mine(a)) mineDrawn.add(a.hash);
      pts.forEach((v, j) => {
        w.copy(v).applyMatrix4(m);
        pos.set([w.x, w.y, w.z], (at + j) * 3);
        col.set([c.r, c.g, c.b], (at + j) * 3);
      });
      offs[k] = at;
      at += pts.length;
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const lines = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ vertexColors: true }));
    lines.userData.ownMaterial = true;
    lines.userData.roomTint = "role";
    outlined.forEach((a, k) => note(a.hash, { lines, at: offs[k], pts: shapes[k], fn: outlineMatrix }));
    lift(lines);
    scene.add(lines);
    layers.push(lines);
    inst(boxGeo, hitMaterial(), pickRoles(vols.filter((a) => kindOf(a) === "vol")), actorMatrix, true, true);
  }
  // hidden in this state: a dashed white outline at 60%, never clicked in 3D (select them from the outliner)
  if (ghost.length) {
    const pos = new Float32Array(ghost.length * 24 * 3), w = new THREE.Vector3();
    ghost.forEach((a, k) => { const m = ghostMatrix(a); edgePts.forEach((v, j) => { w.copy(v).applyMatrix4(m); pos.set([w.x, w.y, w.z], (k * 24 + j) * 3); }); });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const lines = new THREE.LineSegments(g, new THREE.LineDashedMaterial({ color: 0xffffff, dashSize: 0.35, gapSize: 0.25, transparent: true, opacity: 0.6, depthWrite: false }));
    lines.computeLineDistances();
    lines.userData.ownMaterial = true;
    ghost.forEach((a, k) => note(a.hash, { lines, at: k * 24, fn: ghostMatrix }));
    scene.add(lines);
    layers.push(lines);
  }
  // point-like logic and exits: a glyph per family, a fixed size on screen, on a stem to the ground
  for (const o of glyphLayer(points)) { scene.add(over(o)); layers.push(o); }
  points.forEach((a) => note(a.hash, { glyph: true }));
  // rails: the walk family's paths (the selection's own, or all with Walk points switched on)
  for (const o of railLayer(railsFor(touched))) { scene.add(over(o)); layers.push(o); }      // (the walk paths: with Walk points on, in either look)
  setChips("exit", exitChips(exits));
  drawSelection();
  const st = $("status");
  if (st) st.textContent = `${S.list.length} objects · ${counts} drawn` +
    (S.modelsLoading ? " · loading shapes…" : "") +
    (ghost.length ? ` · ${ghost.length} ghosts` : "");
}

let selLayers = [];
const GROUP_COLOUR = 0xE8DFA0;   // (a logic group's dotted lines: one colour, apart from the link colours)
const MANY_LINKS = 12;   // more than this on one object: rings on the targets and a count, a line only for the hovered row
export function drawSelection() {
  for (const l of selLayers) { scene.remove(l); l.geometry.dispose(); l.material.dispose(); }
  selLayers = [];
  setNearFace(null);
  if (!S.data) return;
  const keep = (o) => { o.renderOrder = o.renderOrder || 10; scene.add(asOverlay(o)); selLayers.push(o); };
  const lines = (pts, color, opts = {}) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    if (opts.colors) g.setAttribute("color", new THREE.Float32BufferAttribute(opts.colors, 3));
    const base = { color: opts.colors ? 0xffffff : color, vertexColors: !!opts.colors, depthTest: false, transparent: true, opacity: opts.opacity || 1 };
    const l = new THREE.LineSegments(g, opts.dashed ? new THREE.LineDashedMaterial({ ...base, dashSize: opts.dot ? 0.12 : 0.6, gapSize: opts.dot ? 0.3 : 0.4 }) : new THREE.LineBasicMaterial(base));
    if (opts.dashed) l.computeLineDistances();
    keep(l);
  };
  const box = [], rings = [];
  for (const h of S.selection) {
    const a0 = objects.get(h);
    if (!a0) continue;
    const a = shownObject(a0);
    if (kindOf(a) === "pin" && (a.role === "Logic" || a.role === "Exits")) { rings.push(a); continue; }   // (a white ring)
    const m = kindOf(a) === "box" ? boxMatrix(a) : kindOf(a) === "vol" ? actorMatrix(a)
      : new THREE.Matrix4().makeTranslation(...a.p).multiply(new THREE.Matrix4().makeScale(0.9, 0.9, 0.9));
    for (const v of (isLookZone(a) ? outlinePts(a) : kindOf(a) === "vol" ? volumeShape(a).pts : edgePts)) { const w = v.clone().applyMatrix4(m); box.push(w.x, w.y, w.z); }
    if (h === S.sel && kindOf(a) === "vol" && volumeShape(a).pts === edgePts) setNearFace(m);   // (its near face fills at 16%)
  }
  if (box.length && visual("selbox")) lines(box, 0xffffff);   // (Visual Helpers: Selection box)
  for (const o of ringLayer(rings)) keep(o);
  // links: solid = this points at that, dashed = that points at this; colour and midpoint chip by the link's kind
  const chipList = [];
  const col = new THREE.Color();
  const linkLines = (pairs, dashed) => {
    if (!pairs.length) return;
    const pts = [], colors = [];
    for (const [p, q, name] of pairs) {
      pts.push(...p, ...q);
      col.set(linkColour(name));
      colors.push(col.r, col.g, col.b, col.r, col.g, col.b);
    }
    lines(pts, 0xffffff, { colors, dashed });
  };
  if (S.links === "kind" && S.linkKind != null) {
    const pairs = [];
    for (const a0 of S.list) {
      for (const l of a0.links || []) {
        if (l.name !== S.linkKind) continue;
        const b = objects.get(l.to);
        if (b) pairs.push([shownObject(a0).p, shownObject(b).p, l.name]);
      }
      if (pairs.length >= 3000) break;
    }
    linkLines(pairs, false);
  } else if (S.links === "selection" && S.sel && objects.get(S.sel)) {
    const a = shownObject(objects.get(S.sel));
    const out = (a.links || []).map((l) => [l, objects.get(l.to)]).filter(([, b]) => b);
    const inc = (S.incoming.get(a.hash) || []).map((h) => objects.get(h)).filter(Boolean);
    const many = out.length + inc.length > MANY_LINKS;
    const outPairs = [], inPairs = [], halo = [];
    const mid = (b) => a.p.map((v, i) => (v + b.p[i]) / 2);
    for (const [l, b0] of out) {
      const b = shownObject(b0);
      if (!many || S.linkHover === b.hash) outPairs.push([a.p, b.p, l.name]);
      if (many) halo.push([b, l.name]);
      else chipList.push({ p: mid(b), text: l.says || l.name || "(no name)", cls: "link", colour: linkColour(l.name) });      // (says: what the link is for, oot/ties.py)
    }
    for (const b0 of inc) {
      const b = shownObject(b0), lk = (b0.links || []).find((x) => x.to === a.hash) || {}, name = lk.name;
      if (!many || S.linkHover === b.hash) inPairs.push([b.p, a.p, name]);
      if (many) halo.push([b, name]);
      else chipList.push({ p: mid(b), text: lk.says || name || "(no name)", cls: "link in", colour: linkColour(name) });
    }
    linkLines(outPairs, false);
    linkLines(inPairs, true);
    // the game's logic groups (oot/ties.py): a dotted line to each other piece of the group, one chip per group saying what it is
    for (const g of groupsOf(a.hash)) {
      const others = g.members.map((m) => objects.get(m.hash)).filter((b) => b && b.hash !== a.hash);
      if (!others.length || others.length > GROUP_LINES) continue;
      const pts = [];
      for (const b0 of others) { const b = shownObject(b0); pts.push(...a.p, ...b.p); }
      lines(pts, GROUP_COLOUR, { dashed: true, dot: true, opacity: 0.85 });
      chipList.push({ p: mid(shownObject(others[0])), text: g.title, cls: "link group", colour: "#E8DFA0" });
    }
    if (many) {   // (each target gets a box in its link's colour; the count sits over the selection)
      const pts = [], colors = [];
      for (const [b, name] of halo) {
        const m = kindOf(b) === "box" ? boxMatrix(b) : kindOf(b) === "vol" ? actorMatrix(b)
          : new THREE.Matrix4().makeTranslation(...b.p).multiply(new THREE.Matrix4().makeScale(1.2, 1.2, 1.2));
        col.set(linkColour(name));
        for (const v of edgePts) { const w = v.clone().applyMatrix4(m); pts.push(w.x, w.y, w.z); colors.push(col.r, col.g, col.b); }
      }
      lines(pts, 0xffffff, { colors, opacity: 0.8 });
      chipList.push({ p: [a.p[0], a.p[1] + 1.5, a.p[2]], text: `${out.length} out · ${inc.length} in`, cls: "badge" });
    }
  }
  setChips("link", S.look === "game" ? [] : chipList);
}

// hover: what is under the mouse brightens (its outline in its role colour, lighter; a glyph gets a ring in its colour)
let hovLayers = [];
function clearHover() { for (const l of hovLayers) { scene.remove(l); l.geometry.dispose(); l.material.dispose(); } hovLayers = []; }
export function drawHover(hash) {
  clearHover();
  if (!hash || !S.data || S.look === "game" || S.selection.includes(hash) || !visual("hover")) return;
  const a0 = objects.get(hash);
  if (!a0) return;
  const a = shownObject(a0), c = colorOf(a).lerp(new THREE.Color(1, 1, 1), 0.45);
  const keep = (o) => { o.renderOrder = 9; scene.add(asOverlay(o)); hovLayers.push(o); };
  if (kindOf(a) === "pin" && (a.role === "Logic" || a.role === "Exits")) { for (const o of ringLayer([a], c)) keep(o); return; }
  const m = kindOf(a) === "box" ? boxMatrix(a) : kindOf(a) === "vol" ? actorMatrix(a)
    : new THREE.Matrix4().makeTranslation(...a.p).multiply(new THREE.Matrix4().makeScale(0.9, 0.9, 0.9));
  const pts = [];
  for (const v of (isLookZone(a) ? outlinePts(a) : kindOf(a) === "vol" ? volumeShape(a).pts : edgePts)) { const w = v.clone().applyMatrix4(m); pts.push(w.x, w.y, w.z); }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  keep(new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: c, depthTest: false, transparent: true, opacity: 0.95 })));
}
on("hover:changed", ({ hash }) => drawHover(hash));
on("selection:changed", () => clearHover());
onVisual((id) => { if (id === "hover") clearHover(); else if (id === "selbox") drawSelection(); });

// where an object's instances are drawn ([{mesh, i, fn} | {lines, at, fn}]): highlight.js outlines them
export const instancesOf = (hash) => placed.get(hash) || null;

// move objects on screen only (nothing recorded): {p, r, s} each optional; null clears the preview
export function preview(hash, t) {
  if (t) S.preview.set(hash, { ...(S.preview.get(hash) || {}), ...t });
  else S.preview.delete(hash);
  const a0 = objects.get(hash);
  if (!a0) return;
  const a = shownObject(a0);
  const w = new THREE.Vector3();
  for (const e of placed.get(hash) || []) {
    if (e.glyph) { moveGlyph(hash, a.p); continue; }
    const m = e.fn(a);
    if (e.mesh) {
      e.mesh.setMatrixAt(e.i, m);
      e.mesh.instanceMatrix.needsUpdate = true;
      e.mesh.boundingSphere = null;   // (recomputed when next needed: culling and picking)
      e.mesh.computeBoundingSphere();
    } else {
      const arr = e.lines.geometry.attributes.position;
      (e.pts || edgePts).forEach((v, j) => { w.copy(v).applyMatrix4(m); arr.setXYZ(e.at + j, w.x, w.y, w.z); });
      arr.needsUpdate = true;
      e.lines.geometry.computeBoundingSphere();
    }
  }
  if (S.selection.includes(hash)) drawSelection();
}

const ray = new THREE.Raycaster();
ray.layers.enable(OVERLAY);   // (the Camera pieces are drawn on the overlay layer; only the meshes asked about are tried)
// the nearest of these objects' boxes (as a click would pick a volume: its unit box by actorMatrix; a box piece by boxMatrix) that the ray at a screen
// point meets or starts in: {hash, distance} or null. For pieces a click goes through (locked by hand), so their own right-click menu can still offer
// Unlock (edit/piecemenu.js). Only on a right click, over the few objects asked about
const unitBox = new THREE.Box3(new THREE.Vector3(-0.5, -0.5, -0.5), new THREE.Vector3(0.5, 0.5, 0.5));
export function boxUnder(clientX, clientY, objs) {
  rayAt(clientX, clientY);
  const inv = new THREE.Matrix4(), r = new THREE.Ray(), p = new THREE.Vector3();
  let best = null;
  for (const a of objs || []) {
    if (!a || !drawMode(a)) continue;
    const box = kindOf(a) === "box";
    const m = box ? boxMatrix(a) : actorMatrix(a);
    inv.copy(m).invert();
    r.copy(ray.ray).applyMatrix4(inv);
    const hit = unitBox.containsPoint(r.origin) ? r.origin : r.intersectBox(unitBox, p);
    if (!hit) continue;
    const d = hit === r.origin ? 0 : p.applyMatrix4(m).distanceTo(ray.ray.origin);
    if (!best || d < best.distance) best = { hash: a.hash, distance: d };
  }
  return best;
}
function rayAt(clientX, clientY) {
  const r = canvas.getBoundingClientRect();
  ray.setFromCamera(new THREE.Vector2(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1), camera);
  return ray;
}
// Where a ray meets the terrain: marched along the heightmap (steps shrink as the ray nears the ground), then halved down
// to a millimetre. The terrain mesh is drawn from the same 257 x 257 samples per tile, so the point is the drawn ground.
let terrainBox = null;   // {tiles, x0, x1, y0, y1, z0, z1, cell}
function terrainBounds() {
  const tiles = S.terrainTiles;
  if (!tiles || !tiles.length) return null;
  if (terrainBox && terrainBox.tiles === tiles) return terrainBox;
  const b = { tiles, x0: Infinity, x1: -Infinity, y0: Infinity, y1: -Infinity, z0: Infinity, z1: -Infinity, cell: Infinity };
  for (const t of tiles) {
    b.x0 = Math.min(b.x0, t.x0); b.x1 = Math.max(b.x1, t.x0 + t.size);
    b.z0 = Math.min(b.z0, t.z0); b.z1 = Math.max(b.z1, t.z0 + t.size);
    b.cell = Math.min(b.cell, t.size / 256);
    const y = t.y || 0;   // (an actor's scene: its heights add its y)
    if (!t.yr) {   // (each tile's own lowest and highest ground, kept: a brush step measures only the tiles it changed, terrain.js reshapeTile)
      let lo = Infinity, hi = -Infinity;
      for (let i = 0; i < t.H.length; i++) { const h = t.H[i]; if (t.G[i]) { if (h < lo) lo = h; if (h > hi) hi = h; } }   // (G: ground, not one of the game's holes; terrain.js groundMask)
      t.yr = [lo, hi];
    }
    if (t.yr[0] + y < b.y0) b.y0 = t.yr[0] + y;
    if (t.yr[1] + y > b.y1) b.y1 = t.yr[1] + y;
  }
  if (!(b.y1 >= b.y0)) return null;
  return (terrainBox = b);
}
function terrainHit(r) {
  const b = terrainBounds();
  if (!b) return null;
  const o = r.origin, d = r.direction;
  let t0 = 0, t1 = 20000;   // (the ray clipped to the terrain's box)
  for (const [oo, dd, lo, hi] of [[o.x, d.x, b.x0, b.x1], [o.y, d.y, b.y0 - 0.01, b.y1 + 0.01], [o.z, d.z, b.z0, b.z1]]) {
    if (Math.abs(dd) < 1e-9) { if (oo < lo || oo > hi) return null; continue; }
    let a = (lo - oo) / dd, c = (hi - oo) / dd;
    if (a > c) [a, c] = [c, a];
    t0 = Math.max(t0, a); t1 = Math.min(t1, c);
    if (t0 > t1) return null;
  }
  const at = (t) => { const x = o.x + d.x * t, y = o.y + d.y * t, z = o.z + d.z * t, h = heightAt(x, z, y); return h === null ? null : y - h; };
  let tp = t0, gp = at(t0), t = t0;
  for (let k = 0; k < 6000 && t < t1; k++) {
    t = Math.min(t1, t + (gp === null ? b.cell * 2 : Math.max(b.cell * 0.5, Math.min(24, gp * 0.5))));
    const g = at(t);
    if (g !== null && g <= 0 && gp !== null && gp > 0) {
      let lo = tp, hi = t;
      for (let i = 0; i < 30 && hi - lo > 0.001; i++) { const m = (lo + hi) / 2, gm = at(m); if (gm !== null && gm <= 0) hi = m; else lo = m; }
      const p = new THREE.Vector3().copy(o).addScaledVector(d, hi);
      const e = b.cell, hy = p.y + 0.3, hx = (heightAt(p.x + e, p.z, hy) ?? p.y) - (heightAt(p.x - e, p.z, hy) ?? p.y), hz = (heightAt(p.x, p.z + e, hy) ?? p.y) - (heightAt(p.x, p.z - e, hy) ?? p.y);
      return { d: hi, point: p, normal: new THREE.Vector3(-hx / (2 * e), 1, -hz / (2 * e)).normalize() };
    }
    tp = t; gp = g;
  }
  return null;
}
// the hash of the clickable object under the mouse, or null
export function pick(e) { const b = pickAt(e.clientX, e.clientY); return b ? b.hash : null; }
// the drawn piece under a screen point, nearest first: {hash, distance} (m along the view's ray) or null. Every drawn piece counts here, a pin, a glyph, a Camera
// piece's cone, not only real shapes (groundAt): a grab asks both and takes the nearer (edit/grab.js under). opts.shapes false: leave out the real-shape pieces'
// rough click boxes (groundAt hits their real shape)
// WHAT IS SEEN IS WHAT IS PICKED (a reported bug, 2026-11-17: a green rock that could not be picked, as the pieces behind it were; and a rock
// behind a wall picked on a click on the wall). A real shape is clicked by a box round it, and a big cliff's box reaches in front of a rock standing before
// the cliff. Now the first solid surface under the pointer (the terrain or any real shape, the game's locked scenery too; see-through cards and water are
// passed) decides: a box counts only for the piece that surface belongs to, or when the ray goes right through the box before meeting that surface; a pin
// or a plain box counts only in front of it. What is drawn over the frame (a Camera piece's cone: core.js OVERLAY) is seen through walls, and picked so.
const _m = new THREE.Matrix4(), _inv = new THREE.Matrix4(), _lr = new THREE.Ray(), _v = new THREE.Vector3();
function frontAt() {   // (the ray set by rayAt): {distance, hash | null} or null
  let best = null;
  if (S.terrain && S.terrain.visible) { const t = terrainHit(ray.ray); if (t) best = { distance: t.d, hash: null }; }
  for (const mesh of shapedMeshes) {
    if (!mesh.visible) continue;
    for (const h of ray.intersectObject(mesh, false)) {
      if (best && h.distance >= best.distance) break;
      if (seeThrough(h)) continue;
      best = { distance: h.distance, hash: mesh.userData.ids[h.instanceId] };
      break;
    }
  }
  return best;
}
function boxExit(mesh, i) {   // (where the ray leaves a unit box instance, m from the eye)
  mesh.getMatrixAt(i, _m);
  _m.premultiply(mesh.matrixWorld);
  _lr.copy(ray.ray).applyMatrix4(_inv.copy(_m).invert());
  let t1 = Infinity;
  for (const k of ["x", "y", "z"]) {
    const o = _lr.origin[k], d = _lr.direction[k];
    if (Math.abs(d) < 1e-12) continue;
    t1 = Math.min(t1, Math.max((-0.5 - o) / d, (0.5 - o) / d));
  }
  if (!Number.isFinite(t1)) return Infinity;
  return _lr.at(t1, _v).applyMatrix4(_m).distanceTo(ray.ray.origin);
}
let cyc = null;   // (the click cycle, clickPick below) {x, y, list, i, was}: the last click's spot, what lies there, which one is selected, the one before the last step
const CYCLE_PX = 4;
const nearCyc = (x, y) => !!cyc && Math.hypot(x - cyc.x, y - cyc.y) <= CYCLE_PX;
export function pickAt(clientX, clientY, opts = {}) {
  // (a click cycle on this spot (clickPick): the one it is on is what is here, for a double-click's grab, the quick menu, the hover tip; the mouse gone
  // from the spot ends the cycle)
  if (cyc && !opts.all) {
    if (!nearCyc(clientX, clientY)) cyc = null;
    else if (cyc.i > 0 && [...S.selection].includes(cyc.list[cyc.i])) return { hash: cyc.list[cyc.i], distance: 0 };
  }
  rayAt(clientX, clientY);
  let front;
  const surface = () => (front === undefined ? (front = frontAt()) : front);
  let best = null;
  for (const p of pickables) {
    const box = !!p.mesh.userData.shapeBox;
    if (opts.shapes === false && box) continue;
    const over = !p.mesh.layers.isEnabled(0);
    for (const h of ray.intersectObject(p.mesh, false)) {
      if (best && h.distance >= best.distance) break;
      const hash = p.ids[h.instanceId];
      if (box) {
        const f = surface();
        if (f && f.hash === hash) { if (!best || f.distance < best.distance) best = { distance: f.distance, hash }; break; }
        if (f && f.distance < boxExit(p.mesh, h.instanceId)) continue;   // (another surface inside or in front of its box: not this one)
      } else if (!over) {
        const f = surface();
        if (f && f.hash !== hash && f.distance < h.distance - 0.05) break;   // (behind a wall: nothing of this mesh further on is seen either)
      }
      best = { distance: h.distance, hash };
      break;
    }
  }
  // glyphs are a fixed size on screen: picked within their drawn size, in front of what is right behind them
  const g = pickGlyph(clientX, clientY, (a) => !lockedObj(a));
  if (g && (!best || g.distance < best.distance + 2)) best = g;
  return best ? { hash: best.hash, distance: best.distance } : null;
}
// PICK WHAT IS BEHIND (a design decision, 2026-11-17): every piece along the ray, the one pickAt chooses first, then the rest nearest first, walls and
// water passed. A click again on the same spot, on what the last click there selected, selects the next one behind it (then round to the first);
// a double-click there keeps the one the cycle is on (its first click does not step on), and grabbing it there takes that one (pickCycle).
export function pickAllAt(clientX, clientY) {
  const first = pickAt(clientX, clientY, { all: true });
  if (!first) return [];
  rayAt(clientX, clientY);
  const hits = [];
  for (const mesh of shapedMeshes) {
    if (!mesh.visible) continue;
    for (const h of ray.intersectObject(mesh, false)) if (!seeThrough(h)) hits.push({ distance: h.distance, hash: mesh.userData.ids[h.instanceId] });
  }
  for (const p of pickables) if (p.mesh.visible) for (const h of ray.intersectObject(p.mesh, false)) hits.push({ distance: h.distance, hash: p.ids[h.instanceId] });
  hits.sort((a, b) => a.distance - b.distance);
  const out = [first.hash];
  for (const h of hits) if (h.hash && !out.includes(h.hash) && objects.get(h.hash)) out.push(h.hash);
  return out;
}
// a click at (x, y): the hash to select (or null) and {behind: how many more lie behind it, n: its place, of: how many, stepped}. clicks: the event's
// count (2: the second click of a double-click); current: the selection now
export function clickPick(x, y, clicks = 1, current = []) {
  if (nearCyc(x, y) && clicks >= 2) { cyc.i = cyc.was; return { hash: cyc.list[cyc.i] ?? null, n: cyc.i + 1, of: cyc.list.length, stepped: false }; }
  if (nearCyc(x, y) && cyc.list.length > 1 && current.length === 1 && current[0] === cyc.list[cyc.i]) {
    cyc.was = cyc.i;
    cyc.i = (cyc.i + 1) % cyc.list.length;
    return { hash: cyc.list[cyc.i], n: cyc.i + 1, of: cyc.list.length, stepped: true };
  }
  cyc = null;
  const list = pickAllAt(x, y);
  cyc = { x, y, list, i: 0, was: 0 };
  return { hash: list[0] ?? null, n: 1, of: list.length, stepped: false };
}
// the piece a click cycle at (x, y) is on, when it stepped past the front one (grab.js, the quick menu: that one, not the front one), else null
export function pickCycle(x, y) { return nearCyc(x, y) && cyc.i > 0 && [...S.selection].includes(cyc.list[cyc.i]) ? cyc.list[cyc.i] : null; }
// the ground straight below a world point [x, y, z] (terrain or a real shape, not the ignored hashes): {point, normal,
// hash} or null (shadow.js: the shadow under a grabbed piece)
export function groundBelow(p, ignore = []) {
  ray.set(new THREE.Vector3(p[0], p[1], p[2]), new THREE.Vector3(0, -1, 0));
  ray.far = 500;
  const skip = new Set(ignore);
  let best = null;
  if (S.terrain && S.terrain.visible) { const t = terrainHit(ray.ray); if (t && t.d <= 500) best = { d: t.d, point: t.point, normal: t.normal, hash: null }; }
  for (const mesh of shapedMeshes) {
    if (!mesh.visible) continue;
    for (const h of ray.intersectObject(mesh, false)) {
      const hash = mesh.userData.ids[h.instanceId];
      if (skip.has(hash)) continue;
      if (!best || h.distance < best.d) best = { d: h.distance, point: h.point, normal: new THREE.Vector3(0, 1, 0), hash };
      break;
    }
  }
  ray.far = Infinity;
  if (!best) return null;
  return { point: [best.point.x, best.point.y, best.point.z], normal: [best.normal.x, best.normal.y, best.normal.z], hash: best.hash };
}
// EVERY SURFACE ALONG A LINE (the Wall Eraser: how thick a wall is where it is clicked): from a world point along a direction, up to `far` metres, every
// face of a real shape (and the terrain's first) it passes: [{d, hash, normal: [x,y,z] (the face's own, not turned), back: seen from behind}], nearest first
export function hitsAlong(p, dir, far = 12) {
  const d = new THREE.Vector3(dir[0], dir[1], dir[2]).normalize();
  ray.set(new THREE.Vector3(p[0], p[1], p[2]), d);
  ray.far = far;
  const out = [];
  if (S.terrain && S.terrain.visible) { const t = terrainHit(ray.ray); if (t && t.d <= far) out.push({ d: t.d, hash: null, normal: [t.normal.x, t.normal.y, t.normal.z], back: t.normal.dot(d) > 0 }); }
  for (const mesh of shapedMeshes) {
    if (!mesh.visible) continue;
    for (const h of ray.intersectObject(mesh, false)) {
      if (seeThrough(h)) continue;      // (grass cards, hanging roots: not the wall)
      const n = faceNormal(h);
      out.push({ d: h.distance, hash: mesh.userData.ids[h.instanceId], normal: [n.x, n.y, n.z], back: n.dot(d) > 0 });
    }
  }
  ray.far = Infinity;
  return out.sort((a, b) => a.d - b.d);
}
// the world point under the mouse on terrain or a real shape (locked or not): {point: [x,y,z], normal: [x,y,z], hash}
// (hash: the object hit, null for terrain), or null. ignore: hashes to see through (what is being dragged).
// opts.floor (the editing tools, a walker's path point; a design decision, 2026-11-13: without it the point flew all over): only a floor
// counts, the first face along the ray turned up at least `floor` (normal y, toward the camera; true: 0.5) that is not
// a see-through card (alpha-cut or transparent: grass, hanging roots); walls, roots seen edge-on and cards are passed.
const faceNormal = (h) => {   // (a hit's face normal in world space)
  const n = h.face ? h.face.normal.clone() : new THREE.Vector3(0, 1, 0);
  if (h.face) {
    const m = new THREE.Matrix4();
    if (h.instanceId !== undefined && h.object.isInstancedMesh) h.object.getMatrixAt(h.instanceId, m);
    m.premultiply(h.object.matrixWorld);
    n.transformDirection(m);
  }
  return n;
};
const seeThrough = (h) => { const ms = h.object.material, m = Array.isArray(ms) ? ms[h.face ? h.face.materialIndex : 0] : ms; return !!m && (m.alphaTest > 0 || m.transparent); };
export function groundAt(clientX, clientY, ignore = [], opts = {}) {
  rayAt(clientX, clientY);
  const skip = new Set(ignore);
  const up = opts.floor === true ? 0.5 : typeof opts.floor === "number" ? opts.floor : null;
  const d = ray.ray.direction;
  const toward = (n) => (n.dot(d) > 0 ? n.negate() : n);   // (a face seen from its back: its normal toward the camera)
  let best = null;
  if (S.terrain && S.terrain.visible) {   // (the heightmap the terrain is drawn from: 70 ms a ray as triangles, ~0.1 ms marched)
    const t = terrainHit(ray.ray);
    if (t && (up === null || toward(t.normal.clone()).y >= up)) best = { d: t.d, h: { point: t.point }, hash: null, normal: t.normal };
  }
  for (const mesh of shapedMeshes) {
    if (!mesh.visible) continue;
    for (const h of ray.intersectObject(mesh, false)) {
      if (best && h.distance >= best.d) break;
      const hash = mesh.userData.ids[h.instanceId];
      if (skip.has(hash)) continue;
      if (up !== null) {
        if (seeThrough(h)) continue;
        const n = toward(faceNormal(h));
        if (n.y < up) continue;
        best = { d: h.distance, h, hash, normal: n };
        break;
      }
      best = { d: h.distance, h, hash };
      break;
    }
  }
  if (!best) return null;
  const n = best.normal ? best.normal : faceNormal(best.h);
  const p = best.h.point;
  return { point: [p.x, p.y, p.z], normal: [n.x, n.y, n.z], hash: best.hash, distance: best.d };
}

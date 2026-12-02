// The public editor object (tasks\README.md 2.3; exact API in web\js\README.md). The editing tools (edit/) build on this only.
import { S, ENV, on, emit, objects, kindOfSet, setChangesGetter, flagValue, groupsOf } from "./state.js";
import { api } from "./api.js";
import { scene as threeScene, camera, renderer, canvas } from "./core.js";
import { preview, groundAt, hitsAlong, pickAt, pickCycle, boxUnder, actorMatrix, isLadder, isBreakable, requestDraw, instancesOf } from "./scene.js";
import { heightAt, groundScene, showGround, groundCell } from "./terrain.js";
import "./voxels.js";      // (the game's voxel cubes: a row of the Hidden Boxes & Wires list, drawn over the ground)
import { highlight } from "./highlight.js";
import { ensureModels } from "./models.js";
import { openModelViewer } from "./modelview.js";
import { previewClips } from "./living.js";
import { select, upsert, remove, mount, toast, load, reload, requestRefresh, needTypes, setFlag } from "./shell.js";
import { frame, view, camText, cam, look, step, setFov, fovOf, setSpeed, speedOf, recenter, stopEasing, driveCamera } from "./camera.js";
import { renderTopbar, renderUndo } from "./topbar.js";
import { editorRef } from "./editorref.js";
import { maker } from "./maker/api.js";
import { makeWindow, windows } from "./win.js";

const state = Object.freeze({
  get mod() { return S.mod; },
  get area() { return S.area; },
  get set() { return S.set; },
  get areas() { return S.areas; },      // (every area and its sets with their kind: the editing tools' Both ages pieces, edit/index.js)
  get kind() { return kindOfSet(); },
  get look() { return S.look; },
  get quality() { return S.quality; },
  get hour() { return ENV.hour; },
  get weather() { return ENV.weather; },
  get mode() { return S.mode; },
  get viewAs() { return S.viewAs; },
  get locked() { return [...S.locked]; },
  get selection() { return [...S.selection]; },
  get overrides() { return Object.fromEntries(S.overrides); },
  get loading() { return !!S.modelsLoading; },
});

// the editing tools (edit/) assign editor.changes; when it has on(), the undo buttons, tree marks and inspector follow it
let changes = null, unhook = null;
function hookChanges(c) {
  if (unhook) { try { unhook(); } catch (e) { /* */ } unhook = null; }
  changes = c || null;
  if (changes && typeof changes.on === "function") {
    const offs = ["changes:updated", "changes:saved", "changes:error"].map((n) => changes.on(n, () => { renderUndo(); requestRefresh(); }));
    unhook = () => offs.forEach((f) => typeof f === "function" && f());
  }
  renderUndo(); requestRefresh();
  emit("changes:attached", { present: !!changes });
}
setChangesGetter(() => changes);

export const editor = Object.assign(editorRef, {
  state,
  on,
  objects,
  select: (hashes) => select(hashes, "api"),
  selection: () => [...S.selection],
  scene: {
    three: { scene: threeScene, camera, renderer, canvas },
    preview,
    // an outline around a piece's silhouette, seen through everything: color null turns it off (README "Highlight")
    highlight,
    upsert,
    remove,
    groundAt,
    // every real-shape face along a line from a world point, nearest first (scene.js hitsAlong: the Wall Eraser measures a wall's thickness)
    hitsAlong,
    // the drawn piece under a screen point, nearest first: {hash, distance} or null (scene.js pickAt: pins, glyphs and Camera cones too, not only real shapes)
    pickAt,
    // the piece a click cycle at a screen point is on (a click again on the same spot: the next one behind), or null (scene.js clickPick)
    pickCycle,
    // the nearest of these objects' boxes under a screen point, a click going through them or not: {hash, distance} or null (scene.js boxUnder)
    boxUnder,
    // the height map's ground under (x, z), or null (none, or the ground is hidden). Terrain scenes can lie above each
    // other (the Deku Tree's floors): with y, the highest ground at or below y + 0.5; without, the lowest
    heightAt: (x, z, y) => (S.terrain && S.terrain.visible === false ? null : heightAt(x, z, y)),
    // the level's own ground (terrain.js showGround, oot/ground.py): the set's own terrain scene {name, pos} or null; its stamps drawn (tiles changed)
    groundScene: () => groundScene(),
    // (no requestDraw: the tiles are reshaped in place and the next frame draws them; the pieces of the area do not change with the ground)
    showGround: (stamps) => showGround(stamps),
    // the edge of one square of the ground's own grid under (x, z), or null (terrain.js groundCell)
    groundCell: (x, z) => groundCell(x, z),
    requestDraw: () => requestDraw(),
    ensureModels,
    // a short look at clips on a type's pieces in the view (a character's Idle, people.js), then its own idle again
    previewClips: (type, names) => previewClips(type, names),
    matrixOf: (obj) => actorMatrix(obj),
    // a piece's drawn parts: [{mesh (an InstancedMesh), i (its instance)}, ...] (lines and glyphs too), or null: what a see-through copy of it shares (falls.js)
    instancesOf: (hash) => instancesOf(hash),
    // a type's size in its own space, [[lo], [hi]] in metres, or null; provisional: a stand-in (the kit size, else 1 m)
    // until the real one arrives (needTypes fetches size, role and shapes for types the open area does not have)
    boundsOf: (type) => (S.data && S.data.bounds[type]) || null,
    isProvisional: (type) => S.provisional.has(type),
    // is this type a ladder by the game's own collision (oot/climb.py)? The scenery lock leaves ladders out: a click picks them
    isLadder,
    // does the game give this scenery type a life (oot/breakable.py: a bomb cover)? Left out of the lock too
    isBreakable,
    needTypes,
  },
  // windows (win.js; README "Windows"): editor.ui.window({id, title, width, ...}) and editor.ui.windows
  // viewModel(type, title): the model viewer (modelview.js), one model on its own with its animations
  ui: { mount, toast, window: makeWindow, windows, viewModel: (type, title) => openModelViewer(type, title) },
  api,
  maker,   // Maker mode: kit, settings, the palette's hand-off to the editing tools' placing (README "editor.maker")
  // the mod being edited (the top bar's Mod menu calls it; the editing tools open the mod's document on "mod:changed")
  setMod(name) { const was = S.mod; S.mod = name || null; if (was !== S.mod) { renderTopbar(); emit("mod:changed", { mod: S.mod, was }); } },
  // a mode for the view (e.g. "view", "place", "path"): while not "view", clicks in the view do not select
  setMode(mode) { const was = S.mode; S.mode = mode || "view"; if (was !== S.mode) emit("mode:changed", { mode: S.mode, was }); },
  load, reload, frame, view, camText,
  // the view's state: a flag's value as the view shows it, a flag set by hand for the view only (null: the game's start), and the game's own
  // logic groups a piece is in (oot/ties.py)
  lens: { flagValue: (flag) => flagValue(flag), setFlag: (flag, value) => setFlag(flag, value), isSet: (flag) => S.overrides.has(flag), groupsOf: (hash) => groupsOf(hash) },
  // the Maker camera (first person), for the editing tools' action layer (README "Camera")
  camera: { look, step, recenter, setFov, get fov() { return fovOf(); }, setSpeed, get speed() { return speedOf(); }, stop: stopEasing,
    // (a cutscene preview takes the camera while it plays: drive(fn), fn(dt) → true while it has it; drive(null) gives it back. camera.js driveCamera)
    drive: (fn) => driveCamera(fn), get yaw() { return cam.yaw; }, get pitch() { return cam.pitch; }, turn: (yaw, pitch) => { cam.yaw = +yaw || 0; cam.pitch = Math.max(-1.55, Math.min(1.55, +pitch || 0)); } },
  // (for the console only; not part of the contract)
  debug: { S, ENV, cam, camera, renderer },
});
Object.defineProperty(editor, "changes", { get: () => changes, set: hookChanges, enumerable: true });

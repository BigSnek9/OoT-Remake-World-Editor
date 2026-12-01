// "Bring here" (a lost piece seen in testing, 2026-11-12: it went under the map far away and could not be got back): the piece
// menu and the Piece panel put a piece (or the selected group, kept as it is) on the ground RIGHT UNDER THE CAMERA
// (since 2026-11-17, spotUnderCamera; it was in front of the camera, spotAhead, still offered as "ahead"), one undo step.
// The B key (tools.js) puts the selected piece on the surface under the mouse instead (spotUnderMouse).
//   spotAhead(editor) / spotUnderCamera(editor) / spotUnderMouse(editor, x, y) → [x, y, z] | null
//   bringHere(editor, changes, hashes, where = "camera" | "ahead" | {x, y}) → true when it moved
// (spotAhead: the ground under the lower middle of the view when that is a real hit 2 to 20 m away and not under the
// area; else 6 m ahead of the camera on the level, on the terrain there, or the last ground height seen, or a person's
// height below the eye; never under the area's floor)
import * as THREE from "three";
import { reachOf } from "./reach.js";

export const AHEAD = 6, NEAR_SPOT = 2, FAR_SPOT = 20;

export function spotAhead(editor, ignore = []) {
  const R = reachOf(editor), t = editor.scene && editor.scene.three, cam = t && t.camera, cv = t && t.canvas;
  const c = R.eye();
  if (!cam || !c) return null;
  if (cv && cv.getBoundingClientRect) {
    const b = cv.getBoundingClientRect();
    if (b.width && b.height) {
      let g = null;
      try { g = R.ground(b.left + b.width / 2, b.top + b.height * 0.65, ignore); } catch (e) { g = null; }
      const d = g && g.point ? Math.hypot(g.point[0] - c.x, g.point[1] - c.y, g.point[2] - c.z) : -1;
      if (g && !g.clamped && d >= NEAR_SPOT && d <= FAR_SPOT && g.point[1] >= R.areaFloor()) return g.point.map(r6);
    }
  }
  const f = new THREE.Vector3();
  cam.getWorldDirection(f);
  f.y = 0;
  if (f.lengthSq() < 1e-9) f.set(0, 0, -1);
  f.normalize();
  const x = c.x + f.x * AHEAD, z = c.z + f.z * AHEAD;
  const hm = R.heightAt(x, z);
  let y = hm !== null && hm !== undefined ? hm : R.lastY !== null && Math.abs(R.lastY - c.y) < 30 ? R.lastY : c.y - 1.7;
  y = Math.max(y, R.areaFloor());
  return [x, y, z].map(r6);
}

// RIGHT UNDER THE CAMERA (a design decision, 2026-11-17): the
// camera's own x and z, on the first ground straight below the eye (terrain or a real shape: editor.scene.groundBelow), else the height map
// there, else a person's height below the eye; never under the area's floor. Looked for from HEADROOM above the eye: a camera
// flown low sits a little inside a hill, and the hill is the ground it means (the first try, in Hyrule Field, went 20 m under it)
export const HEADROOM = 2;
export function spotUnderCamera(editor, ignore = []) {
  const R = reachOf(editor), c = R.eye();
  if (!c) return null;
  const top = { x: c.x, y: c.y + HEADROOM, z: c.z };
  let y = null;
  try {
    const q = editor.scene && editor.scene.groundBelow ? editor.scene.groundBelow([top.x, top.y, top.z], ignore) : null;
    if (q && q.point && Number.isFinite(q.point[1])) y = q.point[1];
  } catch (e) { y = null; }
  if (y === null && !(editor.scene && editor.scene.groundBelow)) y = downThrough(editor, top, ignore);   // (the editor does not offer groundBelow yet)
  if (y === null) { const hm = R.heightAt(c.x, c.z); if (hm !== null && hm !== undefined && Number.isFinite(hm) && hm <= top.y) y = hm; }
  if (y === null) y = c.y - 1.7;
  y = Math.max(y, R.areaFloor());
  return [c.x, y, c.z].map(r6);
}
// THE SURFACE UNDER THE MOUSE (a design decision, the same day: a key that moves the selected piece, and only a selected one, to the surface
// under the mouse): the first terrain or real shape under the point x, y on the screen, the piece itself seen through.
export function spotUnderMouse(editor, x, y, ignore = []) {
  let g = null;
  try { g = editor.scene && editor.scene.groundAt ? editor.scene.groundAt(x, y, ignore) : null; } catch (e) { g = null; }
  if (!g || !g.point || !g.point.every(Number.isFinite)) return null;
  return [g.point[0], Math.max(g.point[1], reachOf(editor).areaFloor()), g.point[2]].map(r6);
}

// where: "camera" (the menu's Bring here), "ahead" (the ground in front of the camera, spotAhead), or {x, y} (the mouse on the screen: the B key)
export function bringHere(editor, changes, hashes, where = "camera") {
  const toast = (m, k = "info") => { try { editor.ui.toast(m, k, { ms: 3000 }); } catch (e) { /* (no toasts) */ } };
  if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
  const hs = (Array.isArray(hashes) ? hashes : [hashes]).filter((x) => x && editor.objects.get(x));
  if (!hs.length) return false;
  const info = changes.pieceInfo || null;
  const no = info ? hs.map((x) => info.refused(editor.objects.get(x), "move")).find(Boolean) : null;
  if (no) { toast(`It stays: ${no}`, "warn"); return false; }
  const ignore = hs.flatMap((x) => [x, ...(changes.companionsOf ? changes.companionsOf(x) : [])]);
  const mouse = where && typeof where === "object";
  const at = mouse ? spotUnderMouse(editor, where.x, where.y, ignore) : where === "ahead" ? spotAhead(editor, ignore) : spotUnderCamera(editor, ignore);
  if (!at) { if (mouse) toast("No ground under the mouse: point at the ground or a surface."); return false; }
  const cur = (x) => { const c = changes.current ? changes.current(x) : null; return ((c && c.p) || editor.objects.get(x).p).slice(); };
  const p0 = cur(hs[0]), d = at.map((v, i) => v - p0[i]);
  const to = hs.map((x) => [x, cur(x).map((v, i) => r6(v + d[i]))]);   // (the group kept as it is)
  const label = mouse ? "Move to the mouse" : hs.length > 1 ? `Bring ${hs.length} objects here` : "Bring here";
  changes.gesture(label, () => { for (const [x, p] of to) changes.move(x, { p }, { skip: hs }); });
  try { editor.select(hs); } catch (e) { /* (no selection) */ }
  if (!mouse) toast(where === "ahead" ? "Brought here, in front of you." : "Brought here, under the camera.");
  return true;
}

function r6(v) { return Math.round(v * 1e6) / 1e6; }
// the first drawn, solid face straight below the eye (as nearring.js does without groundBelow): terrain or a shape, the pieces brought seen
// through; the height of the hit, or null
const down = new THREE.Raycaster();
function downThrough(editor, c, ignore) {
  const t = editor.scene && editor.scene.three;
  if (!t || !t.scene) return null;
  down.set(new THREE.Vector3(c.x, c.y, c.z), new THREE.Vector3(0, -1, 0));
  down.far = 500;
  const skip = new Set(ignore);
  try {
    for (const hit of down.intersectObject(t.scene, true)) {
      const o = hit.object, ids = o.userData && o.userData.ids;
      if (!o.isMesh || !shown(o) || !solid(o)) continue;
      const id = Array.isArray(ids) ? ids[hit.instanceId === undefined ? 0 : hit.instanceId] : null;
      if (id && skip.has(id)) continue;
      return hit.point.y;
    }
  } catch (e) { return null; }
  return null;
}
const shown = (o) => { for (let x = o; x; x = x.parent) if (!x.visible) return false; return true; };
// (a see-through volume, a Trigger Box or water, or a face turned inward, a sky, is not ground)
const solid = (o) => { const m = Array.isArray(o.material) ? o.material[0] : o.material; return !m || (!(m.transparent && m.opacity < 0.99) && m.side !== THREE.BackSide); };

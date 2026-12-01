// Two edit-time trigger checks, as plain notes in
// Properties' General tab under the piece's name:
//   - a Trigger Box (a placed one: changes.floorBoxOf) is put with its bottom on the floor already (snap/index.js); raised
//     off it (Shift+wheel) more than RAISED m, "floats … m above the floor" with "Drop to floor"; with no floor
//     under its middle within PIT m, "over a drop" (Link would have to fall into it); a floor inside the box more than
//     RAISED m over its bottom, "sunk … m into the floor" (Proving Ground rev 4: boxes 2 m under the entry platform
//     never fired), "Drop to floor" lifting it.
//   - an enemy you add in a dungeon where the game's room is not certain gets its room check turned off by the build
//     (IsDungeonRoomCheckDisable), the server's Builder.place_in_rooms rule copied: a spot the game's own pieces don't surround
//     (outside every room: pieces with a room index within SURROUND m in fewer than three of the four quarters round it),
//     the five nearest of them in different rooms (a border), or a Dodongo / Baby Dodongo (always). So it doesn't wait
//     for Link to be in its room. That key is harmless (finding g3); the enemy awake from another room is not seen yet.
//   installSpotNotes(editor, changes, {properties, groundBelow}) → {boxSay(hash), roomSay(hash), dispose}
//   boxSay → null | {k: "raised" | "sunk" | "pit", text, gap?, floor?}; roomSay → null | {text}
import * as THREE from "three";
import { h } from "./dom.js";
import { areaOf, bottomOf } from "./area.js";
import { boxOf } from "./snap/magnets.js";

export const RAISED = 0.5, PIT = 3;
export const SURROUND = 12, MIN_ROOMS = 8, DONORS = 5;
const CHECK_OFF = /^Enemy_(Baby)?Dodongo(_|$)/;
const UNTESTED = "Untested";
const roomOf = (a) => { const d = a && a.raw && a.raw.Dynamic; return d && typeof d.DefaultDungeonRoomIndex === "number" ? d.DefaultDungeonRoomIndex : null; };
const cap = (s) => String(s).replace(/^./, (c) => c.toUpperCase());
const topOf = (piece) => boxOf(piece).hi[1];

export function installSpotNotes(editor, changes, { properties = changes.properties || null, groundBelow = null } = {}) {
  const obj = (x) => (editor.objects && editor.objects.get(x)) || null;
  const all = () => (editor.objects && typeof editor.objects.all === "function" ? editor.objects.all() : editor.objects ? [...editor.objects.values()] : []);
  const kit = (t) => { try { return changes.kitPieceOf ? changes.kitPieceOf(t) || null : null; } catch (e) { return null; } };
  // the floor straight below a point: given, else the drawn scene's first visible mesh not ignored (as nearring.js
  // floorUnder), else the height map; {point} or null
  const ray = new THREE.Raycaster();
  function ownBelow(p, ignore) {
    const t = editor.scene && editor.scene.three, skip = new Set(ignore);
    if (t && t.scene) {
      ray.set(new THREE.Vector3(p[0], p[1], p[2]), new THREE.Vector3(0, -1, 0));
      ray.far = 200;
      for (const hit of ray.intersectObject(t.scene, true)) {
        const o = hit.object, ids = o.userData && o.userData.ids;
        if (!o.visible || !o.isMesh) continue;
        const id = Array.isArray(ids) ? ids[hit.instanceId === undefined ? 0 : hit.instanceId] : null;
        if (!id || skip.has(id)) continue;
        return { point: [hit.point.x, hit.point.y, hit.point.z] };
      }
    }
    const hm = editor.scene && editor.scene.heightAt ? editor.scene.heightAt(p[0], p[2], p[1]) : null;
    return hm !== null && hm !== undefined && hm <= p[1] ? { point: [p[0], hm, p[2]] } : null;
  }
  const down = () => groundBelow || (editor.scene && editor.scene.groundBelow) || (editor.scene ? ownBelow : null);
  const added = (a) => !!a && (!!a.added || String(changes.storeHash ? changes.storeHash(a.hash) : a.hash).startsWith("@"));

  // ---- the Trigger Box and its floor ----
  function boxSay(hash) {
    const a = obj(hash), kp = a ? kit(a.type) : null, gb = down();
    if (!a || !kp || !areaOf(kp) || !Array.isArray(a.p) || !gb || !(changes.floorBoxOf && changes.floorBoxOf(hash))) return null;
    const sy = Array.isArray(a.s) ? a.s[1] || 1 : 1, bottom = a.p[1] + bottomOf(kp) * sy;
    // (a floor inside the box, over its bottom: the box is sunk into it, Link walks over it; looked for from the box's top)
    const top = a.p[1] + topOf(kp) * sy;
    let up = null;
    try { up = top > bottom + RAISED ? gb([a.p[0], top, a.p[2]], [hash]) : null; } catch (e) { up = null; }
    const over = up && up.point && Number.isFinite(up.point[1]) ? up.point[1] : null;
    if (over !== null && over > bottom + RAISED) {
      const g = over - bottom;
      return { k: "sunk", gap: -g, floor: over, text: `Sunk ${g.toFixed(1)} m into the floor.` };
    }
    let q = null;
    try { q = gb([a.p[0], bottom + RAISED, a.p[2]], [hash]); } catch (e) { q = null; }
    const floor = q && q.point && Number.isFinite(q.point[1]) ? q.point[1] : null;
    const gap = floor === null ? Infinity : bottom - floor;
    if (gap > PIT) return { k: "pit", text: "Over a drop: no floor below." };
    if (gap > RAISED) return { k: "raised", gap, floor, text: `Floats ${gap.toFixed(1)} m above the floor.` };
    return null;
  }
  function toFloor(hash) {
    const b = boxSay(hash), a = obj(hash);
    if (!b || (b.k !== "raised" && b.k !== "sunk") || !a) return false;
    return changes.move(hash, { p: [a.p[0], Math.round((a.p[1] - b.gap) * 1e6) / 1e6, a.p[2]] }, { label: "Drop to floor" });
  }

  // ---- an enemy outside every room (the server's rule for a new space) ----
  function roomSay(hash) {
    const a = obj(hash);
    if (!a || !/^Enemy_/.test(a.type || "") || !added(a) || !Array.isArray(a.p)) return null;
    if (a.raw && a.raw.Dynamic && a.raw.Dynamic.IsDungeonRoomCheckDisable === false) return null;   // (set by hand: kept)
    const donors = all().filter((o) => o !== a && !added(o) && roomOf(o) !== null && Array.isArray(o.p));
    if (donors.length < MIN_ROOMS) return null;   // (not a dungeon)
    const quarters = new Set();
    for (const o of donors) {
      const dx = o.p[0] - a.p[0], dz = o.p[2] - a.p[2];
      if (dx * dx + dz * dz <= SURROUND * SURROUND) quarters.add(`${dx >= 0}${dz >= 0}`);
    }
    const d2 = (o) => (o.p[0] - a.p[0]) ** 2 + (o.p[1] - a.p[1]) ** 2 + (o.p[2] - a.p[2]) ** 2;
    const five = donors.map((o) => [d2(o), roomOf(o)]).sort((x, y) => x[0] - y[0]).slice(0, DONORS);
    const why = quarters.size < 3 ? "outside" : new Set(five.map((x) => x[1])).size > 1 ? "border" : CHECK_OFF.test(a.type) ? "always" : null;
    if (!why) return null;
    return { why, text: why === "always" ? "Room check is always off."
      : `Room unclear: room check off.` };
  }

  const mark = () => h("span.z-mark", { title: UNTESTED, "aria-label": UNTESTED });
  function render(host, a) {
    const b = boxSay(a.hash);
    if (b) host.append(h("div.z-field-sub.oe-spot-note", { "data-k": `box-${b.k}` }, `${b.text} `,
      (b.k === "raised" || b.k === "sunk") && !changes.readOnly ? h("button.z-btn.sm", { type: "button", "data-act": "box-floor", onclick: () => toFloor(a.hash) }, "Drop to floor") : null));
    const r = roomSay(a.hash);
    if (r) host.append(h("div.z-field-sub.oe-spot-note", { "data-k": "outside-rooms" }, mark(), ` ${cap(r.text)}`));
  }
  const offs = [];
  if (properties && properties.addGeneral) offs.push(properties.addGeneral(render));
  return { boxSay, roomSay, toFloor, dispose() { for (const o of offs) o(); offs.length = 0; } };
}

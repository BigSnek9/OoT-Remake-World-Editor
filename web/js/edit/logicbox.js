// CHANGE TO… on a placed Logic Box (a design decision, 2026-11-16: the Horse Wall, Invisible Wall, Trigger Box and Link Spot as one family with a
// drop-down for which it is, without breaking the node system; then kept as four tiles in one family, ../logicbox.js, with this as the drop-down): a Trigger Box, Link Spot, Invisible Wall or Horse Wall you placed becomes another of the four where it stands. The store changes its add in
// place (changes.js retype): the same id, so its Logic graph node, its wires and any cutscene shot of it stay. Its size carries over where both stretch
// (clamped to the new one's limits), else the new one's own size; its bottom stays on the same floor. A wire the new kind can't take (the Trigger Box sets
// things off, the Link Spot is teleported onto, a wall takes no wire) is taken away, after asking; one undo step brings it all back.
//   installLogicBoxes(editor, changes, {addMenuItem}) → {kindsOf(hash), changeTo(hash, id, {ask}) → Promise<bool>, dropsFor(hash, id) → n}
import { LOGIC_BOXES, logicBoxOf } from "../logicbox.js";
import { boxOf } from "./snap/magnets.js";
import { areaOf, clampScale, defaultScale } from "./area.js";

const round = (v) => Math.round(v * 1e6) / 1e6;
const OOB_BOXES = ["safe_box", "kill_box", "walk_box", "light_zone", "room_change", "warp_corridor", "warp_door"];      // (nor into a Warp Corridor or a Warp Door: whole pieces placed from their own tiles, warp.js)      // (nor into a Room Change box: its two sides are its own, roomdoors.js)      // (nor into a Walk Map Box: the build makes the walk map in it, oot/navbake.py)      // (nor into a Light Zone: a look, not a wire piece, oot/lightzone.py)      // (nothing is changed into a Safe or Kill Box: the build does its own thing with them, oot/bounds.py)

export function installLogicBoxes(editor, changes, { addMenuItem = null } = {}) {
  const toast = (m, k = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, o) : undefined);
  const obj = (h) => editor.objects.get(h);
  const B = () => (changes.triggerCard && changes.triggerCard.backend) || null;
  // (one of yours: the game's own walls and Areas are not changed into anything)
  // (nor a warp member: its corridor's ends and its door find each other by what they are, edit/warp.js)
  const mine = (a) => !!a && a.added === true && !!a.storeHash && !!logicBoxOf(a) && a.cutBox !== true && a.walkBox !== true && !a.oob && !a.lightZone && a.roomChange !== true && !a.warp;      // (nor a Room Change box: its sides are its own, edit/roomdoors.js)      // (a Cut Box, a Safe Box, a Kill Box: what the build does with them is their own: they stay one)
  const kitOf = async () => {
    const pl = changes.placeKit || (changes.snap && changes.snap.placer) || null;      // (the placer's kit: GET /api/kit, cached)
    const k = pl && pl.kit ? await pl.kit() : null;
    return (k && k.pieces) || [];
  };
  // the object it would be: what the wire rules read (its type and its marks)
  const as = (a, box) => ({ ...a, type: box.type, spot: box.id === "link_spot" ? "link" : undefined, floorBox: box.id === "trigger_area" ? true : a.floorBox,
    loadZone: box.id === "load_zone" ? (a.loadZone || {}) : undefined });
  // a wire the new kind still takes (triggers.js: a source by its When kinds, a target by its slots); with no rules loaded, none
  function fitsFor(a, box) {
    const b = B(), next = as(a, box);
    if (!b) return () => false;
    const kinds = b.kindsOf(next), thens = new Set(b.slotsOf(next).map((s) => s.then));
    return (c, role) => (role === "source" ? kinds.includes(c.when.kind) : thens.has(c.then.kind));
  }
  // the wires that would go: [{change, role}]
  function drops(hash, id) {
    const a = obj(hash), box = LOGIC_BOXES.find((x) => x.id === id), st = changes.store;
    if (!mine(a) || !box || !st) return [];
    const h = a.storeHash, fits = fitsFor(a, box), out = [];
    for (const c of st.changes || []) {
      if (c.op !== "trigger" || !c.when) continue;
      if (c.then && c.then.target === h) { if (!fits(c, "target")) out.push({ change: c, role: "target" }); continue; }
      if ((c.when.on || []).includes(h) && !fits(c, "source")) out.push({ change: c, role: "source" });
    }
    return out;
  }
  // the new add's fields: as the placer writes them for that tile (snap/index.js placeHere), at the old one's size and floor
  function specFor(a, from, to) {
    const sOld = (a.s || [1, 1, 1]).map(Math.abs), lo = boxOf(from).lo, hi = boxOf(from).hi, lo2 = boxOf(to).lo, hi2 = boxOf(to).hi;
    let s = null;
    if (areaOf(to)) {
      const world = [0, 1, 2].map((i) => (hi[i] - lo[i]) * sOld[i]);
      s = areaOf(from) ? clampScale(to, world.map((w, i) => w / ((hi2[i] - lo2[i]) || 1))) : defaultScale(to);
    }
    const s1 = s || [1, 1, 1], bottom = a.p[1] + lo[1] * sOld[1];
    const spec = { type: to.type, p: [a.p[0], round(bottom - lo2[1] * s1[1]), a.p[2]], s: s ? s.map(round) : null,
      dynamic: JSON.parse(JSON.stringify(to.dynamic || {})), replace_dynamic: to.replace !== false };
    if (areaOf(to)) spec.floorBox = true;
    if (to.spot === "link") spec.spot = "link";
    if (to.loadZone === true) spec.loadZone = a.loadZone || {};      // (a Load Zone: where it leads is picked after)
    return spec;
  }
  async function changeTo(hash, id, { ask = true } = {}) {
    const a = obj(hash), was = logicBoxOf(a), box = LOGIC_BOXES.find((x) => x.id === id);
    if (!mine(a) || !box || was.id === id) return false;
    const pieces = await kitOf(), from = pieces.find((p) => p.id === was.id), to = pieces.find((p) => p.id === box.id);
    if (!from || !to) { toast(`The ${box.name} is not in the kit.`, "warn"); return false; }
    const gone = drops(hash, id);
    if (gone.length && ask) {
      const n = gone.length, its = n === 1 ? "Its Logic connection" : `Its ${n} Logic connections`;
      const why = box.id === "link_spot" ? "a Teleport Spot is only teleported onto" : box.id === "trigger_area" ? "a Trigger Box only sets things off" : box.id === "load_zone" ? "a Load Zone takes no Logic connections" : "a wall takes no Logic connections";
      if (!window.confirm(`Change to ${box.name}?\n\n${its} will be removed.`)) return false;
    }
    const fits = fitsFor(a, box);
    try { changes.gesture(`Change to ${box.name}`, () => changes.store.retype(a.storeHash, specFor(a, from, to), { fits })); }
    catch (e) { toast(`Not changed: ${e.message}`, "error"); return false; }
    toast(`Now a ${box.name}.${gone.length ? ` ${gone.length} Logic connection${gone.length === 1 ? "" : "s"} taken away.` : ""}`, "info", { ms: 3500 });
    return true;
  }
  const offs = [];
  // (a design decision, 2026-11-17: the kind is not changed in the Properties panel; each kind is a tile of its own: no "Logic Box: …"
  // row on a placed box any more; changeTo stays for code that needs it, nothing on screen offers it)
  return { kindsOf: (hash) => (mine(obj(hash)) ? LOGIC_BOXES.filter((b) => !OOB_BOXES.includes(b.id)) : []), changeTo, dropsFor: (hash, id) => drops(hash, id).length,
    dispose: () => { for (const f of offs) if (typeof f === "function") f(); } };
}

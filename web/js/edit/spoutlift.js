// The Lava Spout Lift's Geyser tab (a design decision, 2026-11-24: the Fire Temple's floors that fire moves, placed and given their paths in the
// editor). The kit's `lift_spout_lava` (experiments/spout_lift_1124.py) is the game's floor Obj_FireTemple_RiseFloor_A_01 and its geyser
// Obj_FireTemple_Lava_A_03 21 m under it, linked (`SpoutLava`, `Reference`). How far it goes is the geyser's own: the geyser's pillar grows to its
// FirePillarMaxLength at its FirePillarShootSpeed and carries the floor, whose top (0.5 m above its foot) stops at geyser + length + 0.5 [files: the
// geyser's AI and blackboard, the floor's shape; room 24: 150 + 24.1 + 0.5 = its upper floor at 174.5]. oot/spoutlift.py builds who starts it.
// Select the floor (or the geyser) of one placed as a whole piece and:
// - a see-through floor shows where it stops (one mesh, made once);
// - Properties, Geyser tab: Height (where the top stops, above the geyser: Lower / Higher a metre), Speed (Slower / Faster), each one undo step,
//   within the kit's `spout` limits. A geyser broken apart from its floor has no tab.
//   installSpoutLift(editor, changes, {scene, properties, busy}) → {liftOf(hash), setHeight(hash, m), setSpeed(hash, v), paint, get ghost, dispose}
import * as THREE from "three";
import { h } from "./dom.js";

const GEYSER = "Obj_FireTemple_Lava_A_";
const LOOK = { color: 0xff8f55, opacity: 0.3, metre: 1, speed: 0.05 };      // (the Hazards colour: it is fire)
const r2 = (v) => Math.round(v * 100) / 100;
const fmt = (v) => String(Math.round(v * 10) / 10);

export function installSpoutLift(editor, changes, { scene = null, properties = null, busy = () => false } = {}) {
  const kitPiece = (type) => { try { return changes.kitPieceOf ? changes.kitPieceOf(type) || null : null; } catch (e) { return null; } };
  const specOf = (type) => { const k = kitPiece(type); return k && k.spout ? k : null; };
  const obj = (x) => (x && editor.objects.get(x)) || null;
  const shownOf = (x) => { const c = changes.current ? changes.current(x) : null, a = obj(x); return c && a ? { ...a, ...c } : c || a || null; };
  const dynOf = (a) => ({ ...((a && a.raw && a.raw.Dynamic) || {}), ...((a && a.dynamic) || {}) });
  const toast = (m, k = "info") => { try { editor.ui.toast(m, k); } catch (e) { /* (no toasts) */ } };

  // ---- the lift a piece belongs to: {floor, geyser, spec, p (the geyser's place), length, speed, top (the floor's top: y), lengths, speeds} or null --
  function liftOf(hash) {
    const o = obj(hash);
    if (!o) return null;
    const owner = (changes.ownerOf && changes.ownerOf(hash)) || hash;
    const f = obj(owner), spec = f && specOf(f.type);
    if (!spec) return null;
    const g = (changes.companionsOf ? changes.companionsOf(owner) : []).find((m) => { const q = obj(m); return q && String(q.type).startsWith(GEYSER); });
    if (!g || (hash !== owner && hash !== g)) return null;
    const gy = shownOf(g), d = dynOf(gy), s = spec.spout;
    const length = Number(d.FirePillarMaxLength), speed = Number(d.FirePillarShootSpeed);
    if (!Number.isFinite(length) || !gy || !Array.isArray(gy.p)) return null;
    return { floor: owner, geyser: g, spec, p: gy.p.slice(), length, speed: Number.isFinite(speed) ? speed : 0.25, top: gy.p[1] + length + Number(s.top || 0),
      lengths: s.lengths || [2, 60], speeds: s.speeds || [0.05, 1] };
  }
  function current() {
    if (busy() || (editor.state.mode || "view") !== "view") return null;
    const sel = editor.selection ? editor.selection() : [];
    if (sel.length < 1 || sel.length > 2) return null;
    const o = obj(sel[0]);
    if (!o || !(specOf(o.type) || String(o.type).startsWith(GEYSER))) return null;      // (cheap first: most selections are not one)
    return liftOf(sel[0]);
  }

  // ---- the ghost: the floor where it stops ---------------------------------------------------------------------------------------------------------
  const geo = new THREE.BoxGeometry(1, 1, 1), mat = new THREE.MeshBasicMaterial({ color: LOOK.color, transparent: true, opacity: LOOK.opacity, depthWrite: false });
  const ghost = new THREE.Mesh(geo, mat);
  ghost.name = "lava spout lift top";
  ghost.visible = false;
  ghost.renderOrder = 998;
  if (scene) scene.add(ghost);
  function paint() {
    const L = current();
    ghost.visible = !!L;
    if (!L) return;
    const b = L.spec.bounds || [[-2, 0, -2], [2, 0.5, 2]], w = b[1][0] - b[0][0], dz = b[1][2] - b[0][2], t = Number(L.spec.spout.top || 0.5);
    ghost.scale.set(w, t, dz);
    ghost.position.set(L.p[0], L.top - t / 2, L.p[2]);
    ghost.updateMatrixWorld(true);
  }

  // ---- the settings: on the geyser, one undo step each -------------------------------------------------------------------------------------------------
  function write(hash, key, v, label) {
    if (changes.readOnly) return false;
    const L = liftOf(hash);
    if (!L) return false;
    try {
      const run = () => changes.set(L.geyser, key, v);
      if (changes.gesture) changes.gesture(label, run); else run();
    } catch (e) { toast(e.message, "warn"); return false; }
    paint();
    return true;
  }
  // the top's height above the geyser (m): the geyser's length + the floor's own thickness, within the kit's limits
  function setHeight(hash, m) {
    const L = liftOf(hash);
    if (!L) return false;
    const t = Number(L.spec.spout.top || 0), len = r2(Math.min(L.lengths[1], Math.max(L.lengths[0], m - t)));
    return len !== r2(L.length) && write(hash, "FirePillarMaxLength", len, "Lava spout height");
  }
  function setSpeed(hash, v) {
    const L = liftOf(hash);
    if (!L) return false;
    const s = r2(Math.min(L.speeds[1], Math.max(L.speeds[0], v)));
    return s !== r2(L.speed) && write(hash, "FirePillarShootSpeed", s, "Lava spout speed");
  }

  const offs = [];
  if (editor.on) for (const ev of ["selection:changed", "objects:changed", "layout:loaded", "mode:changed"]) offs.push(editor.on(ev, paint));
  if (changes.on) offs.push(changes.on("changes:updated", paint));
  if (properties) offs.push(properties.addSection({ id: "geyser", label: "Geyser", order: 41,
    when: (a) => !!(a && (specOf(a.type) || String(a.type).startsWith(GEYSER)) && liftOf(a.hash)),
    render: (host, a, ctx) => {
      const L = liftOf(a.hash);
      if (!L) return;
      const ro = !!changes.readOnly || !!ctx.readOnly, t = Number(L.spec.spout.top || 0);
      const by = (fn, key, d) => { const now = liftOf(a.hash); if (now) fn(a.hash, now[key] + d); ctx.rerender(); };      // (read when pressed: a double press is two steps)
      const height = L.length + t;
      host.append(h("h3.oe-props-h", "Geyser"), h("p.oe-props-lead", "Carries the floor up when Link stands on it, or calls it when he waits at the top."),
        h("div.z-field", { "data-setting": "spout-height" }, h("div.z-field-top", h("span.z-field-name", "Height"), h("span.z-grow"), h("span.z-field-val", `${fmt(height)} m`)),
          h("div.z-field-say", "Where the floor stops, above the geyser."),
          h("div.z-field-sub",
            h("button.z-btn.sm.quiet", { type: "button", "data-act": "lower", disabled: ro || L.length <= L.lengths[0], onclick: () => by(setHeight, "length", t - LOOK.metre) }, "Lower"),
            h("button.z-btn.sm.quiet", { type: "button", "data-act": "higher", disabled: ro || L.length >= L.lengths[1], onclick: () => by(setHeight, "length", t + LOOK.metre) }, "Higher"))),
        h("div.z-field", { "data-setting": "spout-speed" }, h("div.z-field-top", h("span.z-field-name", "Speed"), h("span.z-grow"), h("span.z-field-val", String(r2(L.speed)))),
          h("div.z-field-sub",
            h("button.z-btn.sm.quiet", { type: "button", "data-act": "slower", disabled: ro || L.speed <= L.speeds[0], onclick: () => by(setSpeed, "speed", -LOOK.speed) }, "Slower"),
            h("button.z-btn.sm.quiet", { type: "button", "data-act": "faster", disabled: ro || L.speed >= L.speeds[1], onclick: () => by(setSpeed, "speed", LOOK.speed) }, "Faster"))));
    } }));
  paint();

  return {
    liftOf, setHeight, setSpeed, paint,
    get ghost() { return ghost.visible ? { p: ghost.position.toArray(), s: ghost.scale.toArray() } : null; },
    dispose() {
      for (const o of offs) { try { o(); } catch (e) { /* ignore */ } }
      if (scene) scene.remove(ghost);
      geo.dispose(); mat.dispose();
    },
  };
}

// The range ring (MAKER.md 35 item 2): on ONE selected enemy set to appear "When Link is
// within X m", a flat ring on the ground round it at X m (a square of half side X, the build's box, while the server's
// appears.circle.shape is "square"; a circle once it is "round"), a round handle on the ring to drag the distance, and the
// number beside it ("20 m"). The ring and the number follow the drag; letting go writes it, one undo step ("How close
// Link gets 30 m"); Esc puts it back. The distance is kept in the store as tune `near` (KEY), as the server asks. Its limits
// and step are the server's circle (oot/spawn.py `circle`: the enemy's appears.circle {radius, min, max, step, unit, handle,
// explain}), else its appears.near {min, max, step}, else 2 to 100 m in half metres. guides.js draws the build's zone (the dashed square) for every such enemy; this is the selected one's.
// While placing, grabbing, drawing a path or dragging a wire it hides.
// A raised enemy (MAKER 36 item 4, server commit 3c64497: a ceiling Skulltula, a hanging Keese; more than the server's
// appears.circle.floor.raisedOver, 0.5 m, over the floor under it): the ring lies on that floor, with a dashed line up
// to the enemy. The floor is the viewer's own ray straight down, past the enemy (editor.scene.groundBelow where offered,
// else the drawn scene, as the Properties window's "2.5 m up" reads it, props.js heightOf), else the height map; it goes to the server with the distance as tune `floor` (circle.floor.param), null when the enemy stands on it
// (changes.nearFloorPatch: the enemy card and the clash card write it too).
//   installNearRing(editor, changes, {canvas, busy}) → {handle, label, svg, get shown, get radius, get dragging, start(x, y),
//     move(x, y), drop(x, y), cancel(), place(), dispose}
import * as THREE from "three";
import { h } from "./dom.js";
import { specOf } from "./enemycard.js";
import { isEnemy } from "./chestlinks.js";
import { reachOf } from "./reach.js";

export const KEY = "near";   // (the tune key the distance is kept in: the server's circle is drawn from it)
const LOOK = { segs: 96, lift: 0.05, color: "#6FA8FF", min: 2, max: 100, step: 0.5 };
export const RAISED = 0.5;   // (m: the server's raisedOver when its circle gives none)

export function installNearRing(editor, changes, { canvas, busy = () => false } = {}) {
  const obj = (x) => editor.objects.get(x);
  const cam = () => editor.scene && editor.scene.three && editor.scene.three.camera;
  const pointOf = (x) => { const c = changes.current ? changes.current(x) : null, a = obj(x); return (c && c.p) || (a && a.p) || null; };
  const tuneOf = (x) => { try { return (changes.tuneOf && changes.tuneOf(x)) || {}; } catch (e) { return {}; } };
  const toast = (m, k = "info", o) => { try { editor.ui.toast(m, k, o); } catch (e) { /* (no toasts) */ } };

  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "oe-nearring");
  const band = document.createElementNS(NS, "path"), line = document.createElementNS(NS, "path"), up = document.createElementNS(NS, "path");
  band.setAttribute("class", "band"); line.setAttribute("class", "line"); up.setAttribute("class", "up");
  svg.append(band, line, up);
  const handle = h("button.oe-nearhandle", { type: "button", hidden: true, title: "How close Link gets", "aria-label": "How close Link gets" });
  const label = h("div.oe-nearlabel", { hidden: true });

  // the one enemy it is for, or null
  function target() {
    if (busy()) return null;
    const sel = editor.selection ? editor.selection() : [];
    if (sel.length !== 1) return null;
    const a = obj(sel[0]);
    if (!a || !isEnemy(a)) return null;
    const n = Number(tuneOf(a.hash)[KEY]);
    return Number.isFinite(n) && n > 0 ? a.hash : null;
  }
  // [min, max, step] (the server's circle, else its near slider, else LOOK) and the circle's explain for the handle
  function circleOf(x) {
    const s = specOf(editor, changes, obj(x)), ap = (s && s.settings && s.settings.appears) || {};
    return [ap.circle, ap.near].find((c) => c && typeof c === "object" && Number.isFinite(+c.min) && +c.max > +c.min) || null;
  }
  // the zone's shape, the server's appears.circle.shape: "square" (the build's box, half side X: what is built today) or
  // "round" (radius X, once a round zone is seen to fire in the game); the ring, the handle and guides.js draw it so
  const shapeOf = (x) => { const s = specOf(editor, changes, obj(x)), c = s && s.settings && s.settings.appears && s.settings.appears.circle; return c && c.shape === "round" ? "round" : "square"; };
  changes.nearShape = (x) => { try { return obj(x) ? shapeOf(x) : "square"; } catch (e) { return "square"; } };
  // the edge at angle t, r m from the middle: on the circle, or on the square (half side r)
  const edge = (round, t, r) => { const c = Math.cos(t), s = Math.sin(t), k = round ? r : r / Math.max(Math.abs(c), Math.abs(s)); return [c * k, s * k]; };
  function limits(x) {
    const n = circleOf(x), lo = n ? +n.min : LOOK.min, hi = n ? +n.max : LOOK.max, st = n && +n.step > 0 ? +n.step : LOOK.step;
    return [lo, hi, st];
  }

  // the floor under the enemy: a ray down from just above it, past the enemy and its companions (editor.scene.groundBelow
  // where offered, else the drawn scene's first visible mesh, as props.js heightOf), else the height map under it; null
  // with none. Kept per enemy and place (a ray a frame is many meshes).
  const down = new THREE.Raycaster();
  const floorSpec = (x) => { const s = specOf(editor, changes, obj(x)), c = s && s.settings && s.settings.appears && s.settings.appears.circle; return c && c.floor && typeof c.floor === "object" ? c.floor : null; };
  let floorMemo = { key: null, y: null };
  function floorUnder(x) {
    const p = pointOf(x);
    if (!p) return null;
    const key = `${x}:${p.join(",")}`;
    if (floorMemo.key === key) return floorMemo.y;
    const top = p[1] + 0.5, ign = [x, ...(changes.companionsOf ? changes.companionsOf(x) : [])];
    let y = null;
    try { const q = editor.scene && editor.scene.groundBelow ? editor.scene.groundBelow([p[0], top, p[2]], ign) : null; if (q && q.point && Number.isFinite(q.point[1])) y = q.point[1]; } catch (e) { y = null; }
    const t = editor.scene && editor.scene.three;
    if (y === null && !(editor.scene && editor.scene.groundBelow) && t && t.scene) {
      down.set(new THREE.Vector3(p[0], top, p[2]), new THREE.Vector3(0, -1, 0));
      down.far = 200;
      const skip = new Set(ign);
      try {
        for (const hit of down.intersectObject(t.scene, true)) {
          const o = hit.object, ids = o.userData && o.userData.ids;
          if (!o.visible || !o.isMesh) continue;
          const id = Array.isArray(ids) ? ids[hit.instanceId === undefined ? 0 : hit.instanceId] : null;
          if (id && skip.has(id)) continue;
          y = hit.point.y; break;
        }
      } catch (e) { y = null; }
    }
    if (y === null) { try { const hm = reachOf(editor).heightAt(p[0], p[2]); if (hm !== null && hm !== undefined && hm <= top) y = hm; } catch (e) { y = null; } }
    floorMemo = { key, y };
    return y;
  }
  // {floor, raised, y (the ring's level), param (the server's tune key for it, or null: a server without it)}
  function groundOf(x) {
    const p = pointOf(x), f = floorUnder(x), fs = floorSpec(x);
    const over = fs && Number.isFinite(+fs.raisedOver) ? +fs.raisedOver : RAISED;
    const raised = !!p && f !== null && p[1] - f > over;
    return { floor: f, raised, y: raised ? f : p ? p[1] : null, param: fs ? (fs.param || "floor") : null };
  }
  changes.nearFloor = (x) => { try { return obj(x) ? groundOf(x) : null; } catch (e) { return null; } };
  // the tune values that go with a distance: the floor under a raised enemy, else none (null takes an old one off)
  changes.nearFloorPatch = (x) => {
    const g = changes.nearFloor(x);
    if (!g || !g.param) return {};
    return { [g.param]: g.raised ? Math.round(g.floor * 100) / 100 : null };
  };

  const v = new THREE.Vector3();
  // a world point on screen (client px), or null behind the camera
  function screen(p) {
    const c = cam();
    if (!c || !p || !canvas || !canvas.getBoundingClientRect) return null;
    const r = canvas.getBoundingClientRect();
    v.set(p[0], p[1], p[2]).project(c);
    if (v.z > 1 || v.z < -1) return null;
    return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height];
  }
  // the mouse on the ground's level at the enemy (its feet): a world point, or null
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), plane = new THREE.Plane(), hit = new THREE.Vector3();
  function onLevel(x, y, level) {
    const c = cam();
    if (!c || !canvas) return null;
    const r = canvas.getBoundingClientRect();
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, c);
    plane.set(new THREE.Vector3(0, 1, 0), -level);
    return ray.ray.intersectPlane(plane, hit) ? [hit.x, hit.y, hit.z] : null;
  }

  let shown = null, drag = null, angle = null, raf = 0;
  const radiusOf = (x) => (drag && drag.x === x ? drag.r : Number(tuneOf(x)[KEY]));
  // the handle's side of the ring: toward the camera's right (on screen, the ring's right edge), unless dragged
  function sideAngle() {
    const c = cam();
    if (!c) return 0;
    const right = new THREE.Vector3(1, 0, 0).applyQuaternion(c.quaternion);
    return Math.atan2(right.z, right.x);
  }
  function place() {
    const x = target() || (drag ? drag.x : null);
    shown = x;
    if (!x) { svg.remove(); handle.hidden = true; label.hidden = true; return; }
    const p = pointOf(x), r = radiusOf(x);
    if (!p || !(r > 0)) { svg.remove(); handle.hidden = true; label.hidden = true; return; }
    const g = groundOf(x), y = g.y + LOOK.lift, round = shapeOf(x) === "round";
    // the ring: a polyline through the projected points, broken where a point is behind the camera (a square: its four
    // sides, LOOK.segs / 4 points each, so a side behind the camera breaks too)
    const pts = [];
    if (round) for (let i = 0; i <= LOOK.segs; i++) { const t = (i / LOOK.segs) * Math.PI * 2; pts.push([Math.cos(t) * r, Math.sin(t) * r]); }
    else {
      const C = [[r, -r], [r, r], [-r, r], [-r, -r], [r, -r]], n = LOOK.segs / 4;
      for (let k = 0; k < 4; k++) for (let i = 0; i < n + (k === 3 ? 1 : 0); i++) pts.push([C[k][0] + (C[k + 1][0] - C[k][0]) * i / n, C[k][1] + (C[k + 1][1] - C[k][1]) * i / n]);
    }
    let d = "", pen = false;
    for (const [ex, ez] of pts) {
      const s = screen([p[0] + ex, y, p[2] + ez]);
      if (!s) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${s[0].toFixed(1)} ${s[1].toFixed(1)}`;
      pen = true;
    }
    band.setAttribute("d", d); line.setAttribute("d", d);
    // a raised enemy: the dashed line from the ring's floor up to it
    const s0 = g.raised ? screen([p[0], g.floor, p[2]]) : null, s1 = g.raised ? screen(p) : null;
    up.setAttribute("d", s0 && s1 ? `M${s0[0].toFixed(1)} ${s0[1].toFixed(1)}L${s1[0].toFixed(1)} ${s1[1].toFixed(1)}` : "");
    svg.classList.toggle("raised", g.raised);
    svg.classList.toggle("drag", !!drag);
    if (!svg.isConnected) document.body.append(svg);
    const a = drag ? drag.a : angle === null ? sideAngle() : angle, e = edge(round, a, r);
    const s = screen([p[0] + e[0], y, p[2] + e[1]]);
    if (!s) { handle.hidden = true; label.hidden = true; return; }
    if (!handle.isConnected) document.body.append(handle);
    if (!label.isConnected) document.body.append(label);
    handle.hidden = false; label.hidden = false;
    handle.style.left = `${s[0]}px`; handle.style.top = `${s[1]}px`;
    label.style.left = `${s[0] + 18}px`; label.style.top = `${s[1] - 10}px`;
    label.textContent = `${Number(r.toFixed(1))} m`;
    label.classList.toggle("drag", !!drag);
  }
  // (each frame while it shows: the camera moves, the enemy is dragged)
  function loop() { raf = 0; place(); if (shown || drag) raf = requestAnimationFrame(loop); }
  function kick() { if (!raf) raf = requestAnimationFrame(loop); place(); }

  function start(x, y) {
    const t = target();
    if (!t || drag || changes.readOnly) return false;
    const p = pointOf(t), r = Number(tuneOf(t)[KEY]);
    drag = { x: t, r0: r, r, a: angle === null ? sideAngle() : angle, lim: limits(t), level: groundOf(t).y, round: shapeOf(t) === "round" };
    const c = circleOf(t);
    if (c && c.explain) handle.title = c.explain;
    document.documentElement.classList.add("oe-nearing");
    if (x !== undefined) move(x, y);
    kick();
    return true;
  }
  function move(x, y) {
    if (!drag) return false;
    const p = pointOf(drag.x), q = onLevel(x, y, drag.level);
    if (!p || !q) return false;
    const dx = q[0] - p[0], dz = q[2] - p[2], [lo, hi, st] = drag.lim;
    // (the handle stays under the mouse: on a square, the larger of the two distances along its sides)
    const far = drag.round ? Math.hypot(dx, dz) : Math.max(Math.abs(dx), Math.abs(dz));
    drag.r = Math.max(lo, Math.min(hi, Math.round(far / st) * st));
    if (Math.hypot(dx, dz) > 0.01) drag.a = Math.atan2(dz, dx);
    place();
    return true;
  }
  function end_() { const d = drag; drag = null; document.documentElement.classList.remove("oe-nearing"); if (d) angle = d.a; place(); return d; }
  // let go: the new distance, one undo step (none when it is the same)
  function drop(x, y) {
    if (!drag) return false;
    if (x !== undefined) move(x, y);
    const d = end_();
    if (Math.abs(d.r - d.r0) < 1e-9) return false;
    try { changes.tune(d.x, { [KEY]: d.r, ...changes.nearFloorPatch(d.x) }, { label: `How close Link gets ${d.r} m` }); } catch (e) { toast(e.message, "warn"); return false; }
    return true;
  }
  function cancel() { if (!drag) return false; end_(); return true; }

  handle.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    if (!start()) return;
    try { handle.setPointerCapture(e.pointerId); } catch (er) { /* (a test's synthetic pointer) */ }
  });
  handle.addEventListener("pointermove", (e) => { if (drag) move(e.clientX, e.clientY); });
  handle.addEventListener("pointerup", (e) => { if (drag) { e.stopPropagation(); drop(e.clientX, e.clientY); } });
  handle.addEventListener("pointercancel", () => cancel());

  const offs = [];
  if (changes.input) offs.push(changes.input.on("cancel", () => cancel(), { priority: 60 }));
  offs.push(
    editor.on("selection:changed", () => { if (!drag) { angle = null; kick(); } }),
    editor.on("mode:changed", () => { cancel(); kick(); }),
    editor.on("layout:loaded", () => { cancel(); kick(); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => kick()));
  kick();

  return {
    handle, label, svg, start, move, drop, cancel, place,
    get shown() { return shown; }, get radius() { return shown ? radiusOf(shown) : null; }, get dragging() { return !!drag; },
    get raised() { return shown ? groundOf(shown).raised : false; },
    dispose() {
      cancel();
      if (raf) cancelAnimationFrame(raf);
      for (const off of offs) { try { off && off(); } catch (e) { /* */ } }
      svg.remove(); handle.remove(); label.remove();
    },
  };
}

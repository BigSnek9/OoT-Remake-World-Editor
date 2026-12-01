// Moving platforms on a path (MAKER.md 12, 28). The server's `rail` change puts a platform on the game's own rail:
// today only the game's two movers that run by themselves (kit `rails.movers`: the Fire Temple moving floor and the
// Shadow Temple lift); more pieces come by data only (the kit's list, or a kit piece with `mover: "rail"`). An enemy set
// to Patrol (MAKER 24) has one too (enemycard.js: its Behaviour tab).
// The quick menu's own row: "Draw path" ("Edit path" once it has one). The Properties window's Path tab (a patrolling
// enemy's Behaviour tab) lists the points (a click edits the path with that point selected), has Edit path and, with a
// path, Moves: Back and forth / Loop, Speed: Slow / Normal / Fast, Pause: None / Short / Long (at each point), and
// "Remove path": the only way to delete a path (one undo step).
// Path mode (MAKER 28, a path tool easy to use by hand):
//   - "Draw path" makes ONE point right on top of the piece (the path's start is the piece itself), already selected
//     with its move arrows; "Edit path" selects the last point (or the one picked in the list);
//   - every point is a 3D marker: an orb at its real size (it reads near or far; a faint copy shows through walls), a
//     line dropped to the ground and a shadow there. The selected one is yellow and always has the arrows (x, y, z: height
//     too; in the Move snap step);
//   - a click on a marker selects it; dragging a marker moves it by the drag rules (never a jump; Follow ground: the
//     ground near the drag; reach.js); the wheel (or Page Up / Down) raises or lowers the selected one (Shift: finer);
//   - THE POINTS AND THE LINE COME FIRST, NO EDIT PATH NEEDED (a design decision, 2026-11-17: adding points
//     must be plain, a point must move at any time without Edit Path first, and a point over water was taking the water instead). While a piece's path shows, a press on one of its
//     points takes it (path mode starts there, the drag goes on), never what is behind it; a click on its line keeps the piece selected; a
//     double-click on the line adds a point right there (path mode starts, when it was not on). A point is pressed anywhere on its orb as drawn
//     (a near one is big), or within `near` px of a small one;
//   - a single click never adds points. "Add point" (the prompt bar, or N) adds one after the selected point, a step further
//     along (half-way to the next one; at the end, 2 m on the way the path goes); "Remove point" (or Delete) removes
//     the selected one (a path keeps 2 points at least; the start is the piece: move the piece to move it);
//   - the prompt bar: "Path for Moblin · 3 points", Add point, Remove point, Loop / Back and forth, Done;
//   - Done or Enter finishes; Esc steps out (a drag in progress goes back first). Neither deletes anything;
//   - every change is written at once, one undo step each (a burst of the wheel is one); Undo works while drawing.
// While a piece with a path is selected its path shows (the markers and a line) and a ghost of it slides along at its
// speed, pausing as set. Kept as the server's {"op": "rail", "set", "hash", "points", "closed"?, "wait"?, "speed"?};
// untested in the game. No switch start or Lens of Truth yet (the server refuses them).
// MAKER 30 C3, path extras: small arrows run along the path at its speed (a platform's Speed; an enemy's walk: the server's
// `stats.speed.base` m/s when it gives one, else WALK, times its Speed setting), and the path says "14 m · about 5 s"
// (the prompt bar, the Properties list). A segment through a wall (a drawn solid piece in the way, or a cliff of the
// height map) is drawn red, with "Blocked by a wall". A walker's points sit on the floor (moved,
// added: they drop to it; no up/down arrow, the wheel does not raise them); a flyer (the server's `flies`, else FLYERS) and
// a platform keep the up/down arrow and the wheel.
//   installRails(editor, changes, {canvas, scene, addMenuItem, input, properties}) → {start(piece, i?), finish(), cancel(),
//     editing, points, held (the selected point), isMover(a), canPath(a), railOf(piece), setRail(piece, {...}),
//     addPoint(p?), removePoint(i?), movePoint(i, p), setLoop(on), handleAt(x, y), grabPoint(i), dropPoint(),
//     pointsList(piece, ctx, {head}) (the Properties list), arrows, ghost, markers, kit, howMoves(piece), speedOf(piece),
//     lengthWords(piece), blocked(piece) → [segment indexes], flow, dispose}
import * as THREE from "three";
import { TransformControls } from "three/addons/controls/TransformControls.js";
import { brightGizmo } from "./glow.js";
import { barMaterial, makeBar, placeBar, localBox } from "./outline.js";
import { onHoldExit } from "./holdexit.js";
import { reachOf } from "./reach.js";
import { h as mk } from "./dom.js";
import { mountPrompt } from "./pill.js";
import { pieceName } from "./labels.js";
import { createBurst } from "./wheelburst.js";
import { visual, onVisual } from "../visuals.js";
import { S } from "../state.js";
import { helpMark } from "../tips.js";

// THE SPIKE DISCS THAT SLIDE (Obj_MoveSpike_A_01 / _A_03; oot/movespike.py, tasks/atlas/movespike.md; a design decision, 2026-11-27: fully working, with the user picking which way it bounces). The game puts every one on a 2-point open rail; it heads for the far end first (the editor's path starts where the
// spike stands), turns back at each end, and early when it bumps into a wall or another spike ahead [program]. So a spike's path is 2 ends: no Add point,
// no Loop, no Pause; Speed is the game's m/s (Slow 2.5, Normal 5: the game's own default, Fast 10); "Turn path" points it the other way, left or right;
// "Length" sets how far it goes. A wall across the path is no error for a spike: the line turns amber, "Turns at the wall", and the ghost turns there.
// A game spike's own path (its rail in the layout) is shown as it is; Edit path makes it yours (the spike steps onto its near end, where the game sends
// it first). Kept as the server's `rail` change with a numeric speed (up to 12 m/s).
export const SPIKES = Object.freeze({ slide: ["Obj_MoveSpike_A_01", "Obj_MoveSpike_A_03"], circle: ["Obj_MoveSpike_A_02"],
  speed: { min: 0.5, max: 12, default: 5, slow: 2.5, normal: 5, fast: 10 } });
const SPIKE_LEN = 4;          // m: a new spike path's far end, to the camera's right
const SPIKE_HALF = 0.75;      // m: half the disc across (its model is 1.51 m): where it turns short of a wall
const SPIKE_LENGTHS = [2, 4, 6, 8, 12, 16];
const TURN_SAY = "Turns at the wall";

// the server's kit block `rails` (GET /api/kit) replaces this when it loads
export const RAILS = Object.freeze({
  movers: ["Obj_FireTemple_MoveFloor_A_01", "Obj_ShadowTemple_MoveFloor_A_03"],
  speeds: { slow: 1.5, normal: 3.5, fast: 5 },
  modes: { "back-and-forth": { closed: false }, loop: { closed: true } },
  wait: { min: 0, max: 3600, default: 0, perSecond: 60 },
  points: { min: 2, max: 32 },
});
export const PAUSES = Object.freeze({ none: 0, short: 60, long: 180 });   // frames at each point (60 = 1 s)
const MIN_GAP = 0.2;   // m between points (the server's)
const STEP_ON = 2;     // m: "Add point" at the end of a path
const ABOVE = 0.5;     // m: "Draw path"'s point over the top of the piece
const typeOf = (a) => ((a && a.type) || "").replace(/_MkS$/, "");
// orb: its radius (m); minPx: never smaller on screen than this (px); near: how close the mouse must be (px)
const LOOK = { line: 0x6ff3ff, handle: 0xffffff, start: 0x8dffb0, hot: 0xffc83d, held: 0xffd400, ghost: 0x6ff3ff, stem: 0xdfe8f0,
  near: 16, orb: 0.22, minPx: 6, shadow: 0.32 };
// (MAKER 30 C3) m/s an enemy walks when the server gives no `stats.speed.base`; the enemies that fly (the server's kit `flies`
// wins); what a path may pass through (not a wall); the arrows' spacing (m)
const WALK = 2;
const FLYERS = /^Enemy_(Keese|Guay|Peahat|Bubble|Biri|Bari|Poe|Shabom|Anubis|Fairy)/;
const NOT_SOLID = /Area|Volume|Sensor|Trigger|Location|Camera|Spawn|Sound|Light|Effect|Fog|Tag|Point|^Enemy_|^Item_|^Npc_/;
const GAP = 2.5;
const WALL_SAY = "Blocked by a wall";
const r6 = (v) => Math.round(v * 1e6) / 1e6;
const fmt = (v) => (Math.round(v * 10) / 10).toFixed(1).replace(/\.0$/, "");

export function installRails(editor, changes, { canvas, scene, addMenuItem = null, input = changes.input, properties = null } = {}) {
  const toast = (t, l = "info", o) => (editor.ui && editor.ui.toast ? editor.ui.toast(t, l, o) : undefined);
  let kit = RAILS, spikes = SPIKES;
  try {
    // (the Maker's own copy when it is there: one request, not two)
    const p = editor.maker && editor.maker.kitRaw ? editor.maker.kitRaw() : editor.api && editor.api.get ? editor.api.get("/api/kit") : null;
    if (p && p.then) p.then((k) => {
      const sp = k && k.spikes;
      if (sp && Array.isArray(sp.slide)) spikes = Object.freeze({ ...SPIKES, ...sp, speed: { ...SPIKES.speed, ...(sp.speed || {}) } });
      const r = k && k.rails;
      if (r && Array.isArray(r.movers)) kit = Object.freeze({ ...RAILS, ...r, movers: r.movers.slice() });
      const extra = ((k && k.pieces) || []).filter((x) => x && x.mover === "rail" && x.type).map((x) => x.type);
      if (extra.length) kit = Object.freeze({ ...kit, movers: [...new Set([...kit.movers, ...extra])] });
      paint();
    }).catch(() => {});
  } catch (e) { /* (the defaults) */ }
  const obj = (h) => editor.objects.get(h);
  const isMover = (a) => !!a && kit.movers.includes(typeOf(a));
  // (a path for a piece that is no mover: an enemy set to Patrol, MAKER 24; enemycard.js answers changes.patrols(a))
  const canPath = (a) => isMover(a) || (!!a && typeof changes.patrols === "function" && !!changes.patrols(a));
  // proven in the game on a rail (kit `rails.proven`, from game test runs; carrying Link is still untested)
  const provenOf = (a) => (a && kit.proven && kit.proven[typeOf(a)]) || "no";
  const placeOf = (h) => {
    const a = obj(h), c = changes.current ? changes.current(h) : null;
    return { p: (c && c.p) || a.p, r: (c && c.r) || a.r || [0, 0, 0], s: (c && c.s) || a.s || [1, 1, 1] };
  };
  const railOf = (h) => (changes.railOf ? changes.railOf(h) : null);
  const isSpike = (a) => !!a && spikes.slide.includes(typeOf(a));
  const spikeAt = (h) => isSpike(obj(h));
  // a sliding spike's game path, when no path of yours is kept: the rail its layout names (oot/level.py `rails`), moved by how far the spike stands
  // from where the game placed the spike it is (or was copied from): what the build gives it (oot/movespike.py follow). The near end first (where the
  // game sends it first). {points, closed: false, wait: 0, speed, game: true} or null
  function gamePathOf(h) {
    const a = obj(h);
    if (!isSpike(a) || railOf(h)) return null;
    let cur = null;
    try { cur = changes.current ? changes.current(h) : null; } catch (e) { cur = null; }
    const raw = (cur && cur.raw) || a.raw;
    const ref = raw && Array.isArray(raw.Rails) ? raw.Rails[0] : null;
    if (!ref || ref.Dst === undefined) return null;
    const want = String(ref.Dst).toLowerCase();
    const rail = ((S.data && S.data.rails) || []).find((x) => String(x.Hash).toLowerCase() === want);
    const pts = rail && Array.isArray(rail.Points) ? rail.Points.map((q) => q && q.Translate).filter((q) => Array.isArray(q) && q.length === 3) : [];
    if (pts.length < 2) return null;
    let g = h, c = cur, n = 0;
    while (c && c.template && n++ < 16) { g = changes.sceneHash ? changes.sceneHash(c.template) : c.template; try { c = changes.current(g); } catch (e) { c = null; } }
    const home = (editor.objects.original && editor.objects.original(g)) || obj(g);   // (where the game placed it, not where it is shown)
    if (!home || !Array.isArray(home.p)) return null;
    const now = placeOf(h).p, d = [0, 1, 2].map((i) => now[i] - home.p[i]);
    const moved = pts.map((q) => q.map((x, i) => r6(Number(x) + d[i])));
    const near = moved.reduce((best, q, i) => (dist(q, now) < dist(moved[best], now) ? i : best), 0);
    const order = near === 0 ? moved : [...moved.slice(near), ...moved.slice(0, near).reverse()];
    const sp = Number(raw.Dynamic && raw.Dynamic.MoveSpeed);
    return { points: order, closed: !!rail.IsClosed, wait: 0, speed: Number.isFinite(sp) && sp > 0 ? sp : spikes.speed.default, game: true };
  }
  const pathOf = (h) => railOf(h) || gamePathOf(h);
  const speedOf = (r) => (typeof r.speed === "number" ? r.speed : kit.speeds[r.speed] || kit.speeds.normal || 3.5);
  const waitOf = (r) => (Array.isArray(r.wait) ? Math.max(0, ...r.wait) : r.wait || 0);
  const pauseOf = (r) => { const w = waitOf(r); return w === 0 ? "none" : w <= PAUSES.short ? "short" : "long"; };
  function setRail(h, spec) { const out = changes.rail(h, spec); paint(); return out; }
  // (a spike's game path made yours: the spike steps onto its near end, the path is kept as a rail change; inside the caller's undo step)
  function ownPath(h) {
    const gp = gamePathOf(h);
    if (!gp) return null;
    const here = placeOf(h).p;
    if (dist(here, gp.points[0]) > 1e-4) changes.move(h, { p: gp.points[0].slice() });
    changes.rail(h, { points: gp.points, speed: Math.min(spikes.speed.max, Math.max(spikes.speed.min, gp.speed)) });
    return railOf(h);
  }
  function patch(h, fields, label = "Path") {
    const run = () => { const r = railOf(h) || ownPath(h); return r ? changes.rail(h, { ...r, ...fields }) : false; };
    let out = false;
    try { out = changes.gesture ? changes.gesture(label, run) : run(); } catch (err) { toast("Can't keep that path", "error"); console.error("editor: path", err); }
    paint();
    return out;
  }
  // a spike's path turned ("back": the far end goes to the other side; "left" / "right": a quarter turn, seen from above, as it goes) or made
  // `len` m long; the near end is the spike itself and stays
  function turnSpike(h, how = "back", len = null) {
    const r = railOf(h) || gamePathOf(h);
    if (!r || r.points.length < 2) return false;
    const [p0, p1] = r.points;
    let dx = p1[0] - p0[0], dy = p1[1] - p0[1], dz = p1[2] - p0[2];
    if (how === "back") { dx = -dx; dy = -dy; dz = -dz; } else if (how === "left") { [dx, dz] = [dz, -dx]; } else if (how === "right") { [dx, dz] = [-dz, dx]; }
    if (len !== null) { const L = Math.hypot(dx, dy, dz) || 1; dx *= len / L; dy *= len / L; dz *= len / L; }
    const words = { back: "Turn path around", left: "Turn path left", right: "Turn path right", len: "Path length" };
    return patch(h, { points: [p0.slice(), [p0[0] + dx, p0[1] + dy, p0[2] + dz].map(r6)] }, words[len !== null ? "len" : how]);
  }
  const nameOf = (h) => { try { return pieceName(editor, changes, obj(h)); } catch (e) { return "object"; } };

  // ---- what is drawn: the path (a line and 3D markers) and a ghost sliding along it --------------------------------
  const g = new THREE.Group();
  g.name = "tool rails";
  scene.add(g);
  // (nothing the path draws is ever hit by a ray: the markers, the line, the ghost, the arrows along it; a drag hitting
  // them sent the point flying all over, seen in testing, 2026-11-13)
  const NO_HIT = () => {};
  const deaf = (o) => o.traverse((c) => { if (c.raycast !== NO_HIT) c.raycast = NO_HIT; });
  const lineMat = barMaterial(LOOK.line, 0.95);
  const wallMat = barMaterial(0xff5a5a, 0.95);   // (a segment through a wall, MAKER 30 C3)
  const stemMat = barMaterial(LOOK.stem, 0.75);
  const bars = new THREE.Group(), markers = new THREE.Group();
  g.add(bars, markers);
  const ball = new THREE.SphereGeometry(1, 20, 14);
  const disc = new THREE.CircleGeometry(1, 28);
  const shadowMat = new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.38, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  const wv = new THREE.Vector3();
  // (an orb's size: its real radius, so nearer looks bigger, never under minPx on screen; bigger when selected / hot)
  function orbScale(m, cam, renderer) {
    const hgt = (renderer.domElement && renderer.domElement.clientHeight) || 600;
    const per = cam.isPerspectiveCamera ? 2 * m.getWorldPosition(wv).distanceTo(cam.position) * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2) / hgt : 0.01;
    const i = m.parent ? m.parent.userData.i : -1, k = i === held ? 1.35 : i === hot ? 1.18 : i === 0 ? 1.1 : 1;
    return Math.max(LOOK.orb, per * LOOK.minPx) * k;
  }
  // a marker: {orb (solid, lit), through (faint, seen through walls), stem (down to the ground), shadow (on the ground)}
  function makeMarker() {
    const m = new THREE.Group();
    const mat = new THREE.MeshLambertMaterial({ color: LOOK.handle, emissive: 0x000000 });
    const orb = new THREE.Mesh(ball, mat);
    const through = new THREE.Mesh(ball, new THREE.MeshBasicMaterial({ color: LOOK.handle, depthTest: false, depthWrite: false, transparent: true, opacity: 0.32 }));
    through.renderOrder = 998;
    for (const o of [orb, through]) {
      o.frustumCulled = false;
      o.onBeforeRender = (renderer, sc, cam) => { o.scale.setScalar(orbScale(o, cam, renderer)); o.updateMatrix(); o.updateMatrixWorld(true); };   // (three takes the matrix after this)
    }
    const stem = makeBar(stemMat, 1.5);
    const shadow = new THREE.Mesh(disc, shadowMat);
    shadow.rotation.x = -Math.PI / 2;
    shadow.scale.setScalar(LOOK.shadow);
    shadow.renderOrder = 994;
    m.add(orb, through, stem, shadow);
    m.userData = { orb, through, stem, shadow };
    return m;
  }
  // the ground straight under a point: the viewer's groundBelow when it offers it, else the height map, else the path's
  // start (the piece's own height). Cached per point.
  const groundCache = new Map();
  function groundY(p, start) {
    const key = p.join(",");
    if (groundCache.has(key)) return groundCache.get(key);
    let y = null;
    const ign = editing ? [...actorSkip(editing.piece)] : [];
    try { const q = editor.scene.groundBelow ? editor.scene.groundBelow([p[0], p[1] + 0.05, p[2]], ign) : null; if (q && q.point) y = q.point[1]; } catch (e) { y = null; }
    if (y === null) { try { const hm = reachOf(editor).heightAt(p[0], p[2]); if (hm !== null && hm !== undefined && hm <= p[1] + 0.05) y = hm; } catch (e) { /* */ } }
    if (y === null && start && start[1] <= p[1]) y = start[1];
    if (groundCache.size > 256) groundCache.clear();
    groundCache.set(key, y);
    return y;
  }
  // the ghost: the platform's box, see-through, at its place along the path now
  const ghostMat = new THREE.MeshBasicMaterial({ color: LOOK.ghost, transparent: true, opacity: 0.22, depthWrite: false });
  const ghost = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), ghostMat);
  ghost.renderOrder = 995;
  ghost.frustumCulled = false;   // (it moves in onBeforeRender: culling would test where it was)
  ghost.visible = false;
  g.add(ghost);
  let ghostOf = null, t0 = performance.now();   // {h, pts, closed, speed, wait, lo, hi}
  ghost.onBeforeRender = () => {
    if (!ghostOf) return;
    const q = along(ghostOf, (performance.now() - t0) / 1000);
    const { lo, hi } = ghostOf;
    ghost.position.set(q[0] + (lo[0] + hi[0]) / 2, q[1] + (lo[1] + hi[1]) / 2, q[2] + (lo[2] + hi[2]) / 2);
    ghost.updateMatrix(); ghost.updateMatrixWorld(true);
  };
  ghost.matrixAutoUpdate = true;
  deaf(ghost);

  // where a platform is after t seconds: the path's legs at its speed, pausing at each point; back and forth or a loop
  function along({ pts, closed, speed, wait }, t) {
    const n = pts.length;
    if (n < 2) return pts[0];
    const order = closed ? [...pts.keys(), 0] : [...pts.keys(), ...[...pts.keys()].reverse().slice(1)];
    const legs = [];
    let total = 0;
    for (let i = 0; i < order.length - 1; i++) {
      const a = pts[order[i]], b = pts[order[i + 1]], d = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
      legs.push({ a, b, wait, move: d / speed });
      total += wait + d / speed;
    }
    if (total <= 0) return pts[0];
    let s = t % total;
    for (const l of legs) {
      if (s < l.wait) return l.a;
      s -= l.wait;
      if (s < l.move) { const f = s / l.move; return [0, 1, 2].map((i) => l.a[i] + (l.b[i] - l.a[i]) * f); }
      s -= l.move;
    }
    return pts[0];
  }

  // ---- MAKER 30 C3: how it moves, how fast, how far; walls in the way; the floor under a walker's point ------------
  // "rail" (a platform: free height) | "fly" (free height) | "walk" (its points sit on the floor)
  function howMoves(h) {
    const a = obj(h);
    if (!a || isMover(a)) return "rail";
    let k = null;
    try { k = changes.kitPieceOf ? changes.kitPieceOf(typeOf(a)) : null; } catch (e) { k = null; }
    if (k && (k.flies === true || (Array.isArray(k.needs) && k.needs.includes("air")))) return "fly";
    if (k && k.flies === false) return "walk";
    return FLYERS.test(typeOf(a)) ? "fly" : "walk";
  }
  // m/s along the path: a platform's Speed; an enemy's walk (the server's base, else WALK) times its Speed setting
  function pathSpeed(h, r = pathOf(h)) {
    const a = obj(h);
    if (!a) return WALK;
    if (isMover(a) || !(changes.patrols && changes.patrols(a))) return speedOf(r || {});
    let st = null;
    try { st = changes.enemyCard && changes.enemyCard.specOf ? (((changes.enemyCard.specOf(a).settings || {}).stats) || {}).speed : null; } catch (e) { st = null; }
    const base = st && typeof st.base === "number" && st.base > 0 ? st.base : WALK;
    let mult = 1;
    if (st && st.available !== false) {
      const t = changes.tuneOf ? changes.tuneOf(h) || {} : {};
      mult = t.speed !== undefined && t.speed !== null ? Number(t.speed) : typeof st.default === "number" ? st.default : 1;
    }
    return Math.max(0.1, base * (Number.isFinite(mult) && mult > 0 ? mult : 1));
  }
  const segsOf = (pts, closed) => { const s = []; for (let i = 0; i + 1 < pts.length; i++) s.push([pts[i], pts[i + 1]]); if (closed && pts.length > 2) s.push([pts[pts.length - 1], pts[0]]); return s; };
  const dist = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
  const pathLength = (pts, closed) => segsOf(pts, closed).reduce((n, [a, b]) => n + dist(a, b), 0);
  function lengthWords(h, pts = null, closed = null) {
    const r = pathOf(h);
    const p = pts || (r && r.points), c = closed === null ? !!(r && r.closed) : closed;
    if (!p || p.length < 2) return "";
    const len = pathLength(p, c), secs = Math.max(1, Math.round(len / pathSpeed(h, r)));
    return `${len < 10 ? fmt(len) : Math.round(len)} m · about ${secs} s`;
  }
  // a drawn solid piece along a ray (not the path's own piece; not a zone, an enemy or an item): {distance, point, hash}
  const rc = new THREE.Raycaster(), DOWN = new THREE.Vector3(0, -1, 0);
  function solidHit(from, dir, far, ignore) {
    const three = editor.scene && editor.scene.three;
    if (!three || !three.scene || !(far > 0)) return null;
    rc.set(from, dir);
    rc.far = far;
    let best = null;
    three.scene.traverseVisible((o) => {
      const ids = o.isMesh && o.userData && o.userData.ids;
      if (!Array.isArray(ids) || !ids.length) return;
      for (const x of rc.intersectObject(o, false)) {
        const hash = ids[x.instanceId === undefined ? 0 : x.instanceId];
        if (!hash || ignore.has(hash)) continue;
        const a = obj(hash);
        if (a && NOT_SOLID.test(typeOf(a))) continue;
        if (!best || x.distance < best.distance) best = { distance: x.distance, point: x.point.clone(), hash };
        break;
      }
    });
    rc.far = Infinity;
    return best;
  }
  const ignoreOf = (h) => new Set([h]);
  // what a walker never stands on: the piece itself and every actor (enemies, items, people, zones: NOT_SOLID), only
  // the floor (the height map and solid level pieces). Read once per piece and number of pieces.
  let skipKey = null, skipSet = null;
  function actorSkip(h) {
    const all = editor.objects && editor.objects.all ? editor.objects.all() : [];
    const key = `${h}|${all.length}`;
    if (key !== skipKey) {
      skipSet = new Set([h]);
      for (const a of all) if (a && a.hash && NOT_SOLID.test(typeOf(a))) skipSet.add(a.hash);
      skipKey = key;
    }
    return skipSet;
  }
  // the floor under a walker's point (from `lift` m above it, 2: a step up is found too): the viewer's groundBelow, the
  // height map, a solid piece; or null
  function floorY(h, p, lift = 2) {
    const top = p[1] + lift, ign = actorSkip(h);
    let y = null;
    try { const q = editor.scene.groundBelow ? editor.scene.groundBelow([p[0], top, p[2]], [...ign]) : null; if (q && q.point) y = q.point[1]; } catch (e) { y = null; }
    try { const hm = reachOf(editor).heightAt(p[0], p[2]); if (hm !== null && hm !== undefined && hm <= top && (y === null || hm > y)) y = hm; } catch (e) { /* */ }
    const s = solidHit(new THREE.Vector3(p[0], top, p[2]), DOWN, 60, ign);
    if (s && (y === null || s.point.y > y)) y = s.point.y;
    return y;
  }
  // a walker's point drops to the floor; anything else stays where it is put
  const settle = (h, p) => { if (howMoves(h) !== "walk") return p; const y = floorY(h, p); return y === null ? p : [p[0], r6(y), p[2]]; };
  // a segment through a wall: a solid piece on the way (a walker: 0.6 m above its floor), or the height map (a walker:
  // a cliff, more than 0.8 m up in half a metre; a flyer or a platform: ground above the line; not where an end itself
  // is under the height map: it is then another layer, a cave or an overhang). Cached per segment; `quick` (a drag
  // going on: hundreds of meshes per ray) only reads the cache, the rest is checked when the drag ends.
  const wallCache = new Map();
  function blockedSeg(h, a, b, how, quick = false) {
    const key = `${h}|${a}|${b}|${how}`;
    if (wallCache.has(key)) return wallCache.get(key);
    if (quick) return false;
    const lift = how === "walk" ? 0.6 : 0;
    const A = new THREE.Vector3(a[0], a[1] + lift, a[2]), d = new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]), len = d.length();
    let out = false;
    if (len > 0.05) {
      out = !!solidHit(A, d.clone().normalize(), len, ignoreOf(h));
      if (!out) {
        const R = reachOf(editor), n = Math.min(400, Math.ceil(len / 0.5));
        const hAt = (x, z) => { try { const v = R.heightAt(x, z); return v === undefined ? null : v; } catch (e) { return null; } };
        const ha = hAt(a[0], a[2]), hb = hAt(b[0], b[2]);
        const layered = (ha !== null && ha > a[1] + 0.5) || (hb !== null && hb > b[1] + 0.5);
        let prev = null;
        for (let i = 1; i < n && !out && !layered; i++) {
          const f = i / n, x = A.x + d.x * f, z = A.z + d.z * f, y = A.y + d.y * f;
          let hm = null;
          try { hm = R.heightAt(x, z); } catch (e) { hm = null; }
          if (hm === null || hm === undefined) { prev = null; continue; }
          if (how === "walk") { if (prev !== null && hm - prev > 0.8) out = true; } else if (hm > y) out = true;
          prev = hm;
        }
      }
    }
    if (wallCache.size > 512) wallCache.clear();
    wallCache.set(key, out);
    return out;
  }
  const blockedOf = (h, pts, closed, quick = false) => { const how = howMoves(h); return segsOf(pts, closed).map(([a, b], i) => (blockedSeg(h, a, b, how, quick) ? i : -1)).filter((i) => i >= 0); };
  // a spike's 2-point path as it really runs: it turns back SPIKE_HALF m short of the first solid object across it (a wall, a block, another
  // spike: the game's IsRefrect bump [program]). The height map is not read here (the amber line still shows it). Cached per path; `quick` (a drag
  // going on) only reads the cache
  const turnCache = new Map();
  function spikeReach(h, pts, quick = false) {
    if (!spikeAt(h) || pts.length !== 2) return pts;
    const key = `${h}|${pts[0]}|${pts[1]}`;
    if (turnCache.has(key)) return turnCache.get(key);
    if (quick) return pts;
    const [a, b] = pts, d = new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]), len = d.length();
    let out = pts;
    if (len > 0.05) {
      const hit = solidHit(new THREE.Vector3(...a), d.clone().normalize(), len, ignoreOf(h));
      if (hit) { const f = Math.max(0, hit.distance - SPIKE_HALF) / len; out = [a, a.map((x, i) => r6(x + (b[i] - x) * f))]; }
    }
    if (turnCache.size > 256) turnCache.clear();
    turnCache.set(key, out);
    return out;
  }
  const turnMat = barMaterial(0xffb347, 0.95);   // (a spike's path across a wall: it turns there, no error)
  // the arrows: small cones running along the path at its speed, GAP m apart (a loop round; otherwise start to end)
  const reduceMotion = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const flowMat = new THREE.MeshBasicMaterial({ color: 0xeaffff, depthTest: false, depthWrite: false, transparent: true, opacity: 0.9 });
  const cone = new THREE.ConeGeometry(0.42, 1, 12);
  cone.rotateX(Math.PI / 2);   // (it points along +z)
  const flow = new THREE.Group();
  g.add(flow);
  let flowOf = null;   // {key, legs: [{a, b, len, at}], total, speed, n}
  const fv = new THREE.Vector3(), fq = new THREE.Quaternion(), fs = new THREE.Vector3(), fm = new THREE.Matrix4(), fz = new THREE.Vector3(0, 0, 1), fd = new THREE.Vector3();
  let flowT0 = performance.now();
  function makeArrow(k) {
    const m = new THREE.Mesh(cone, flowMat);
    m.renderOrder = 999;
    m.frustumCulled = false;
    m.matrixAutoUpdate = false;
    m.onBeforeRender = (renderer, sc, cam) => {
      const f = flowOf;
      if (!f || k >= f.n) return;
      const t = reduceMotion ? 0 : (performance.now() - flowT0) / 1000;
      let s = (t * f.speed + k * (f.total / f.n)) % f.total;
      let l = f.legs[f.legs.length - 1];
      for (const x of f.legs) if (s < x.at + x.len) { l = x; break; }
      const u = l.len > 0 ? Math.min(1, Math.max(0, (s - l.at) / l.len)) : 0;
      fv.set(l.a[0] + (l.b[0] - l.a[0]) * u, l.a[1] + (l.b[1] - l.a[1]) * u + 0.15, l.a[2] + (l.b[2] - l.a[2]) * u);
      fd.set(l.b[0] - l.a[0], l.b[1] - l.a[1], l.b[2] - l.a[2]).normalize();
      fq.setFromUnitVectors(fz, fd);
      const hgt = (renderer.domElement && renderer.domElement.clientHeight) || 600;
      const per = cam.isPerspectiveCamera ? 2 * fv.distanceTo(cam.position) * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2) / hgt : 0.01;
      const size = Math.max(0.35, per * 11);
      fs.set(size * 0.7, size * 0.7, size);
      m.matrix.copy(fm.compose(fv, fq, fs));
      m.matrixWorld.copy(m.matrix);
    };
    return m;
  }
  function paintFlow(h, pts, closed) {
    const route = closed && pts.length > 2 ? [...pts, pts[0]] : pts;
    const legs = [];
    let total = 0;
    for (let i = 0; i + 1 < route.length; i++) { const len = dist(route[i], route[i + 1]); legs.push({ a: route[i], b: route[i + 1], len, at: total }); total += len; }
    if (total < 0.05) { flowOf = null; flow.visible = false; return; }
    const n = Math.min(40, Math.max(2, Math.round(total / GAP)));
    const key = JSON.stringify([h, route]);
    if (!flowOf || flowOf.key !== key) flowT0 = performance.now();
    flowOf = { key, legs, total, speed: pathSpeed(h), n };
    while (flow.children.length < n) flow.add(makeArrow(flow.children.length));
    flow.children.forEach((m, i) => { m.visible = i < n; });
    flow.visible = true;
  }

  let hot = null;    // the marker under the mouse (index)
  let lastWalls = [];   // (the segments through a wall, as last drawn)
  let held = null, heldFrom = null;   // the selected point (index; the arrows are on it) and where an arrow drag began
  function shownPath() {
    if (editing) return { h: editing.piece, pts: editing.points, closed: editing.closed };   // (drawing a path: always shown)
    if (!visual("paths")) return null;   // (Visual Helpers: Platform paths off)
    const sel = editor.selection ? editor.selection() : [];
    if (sel.length !== 1 || !canPath(obj(sel[0]))) return null;
    const r = pathOf(sel[0]);   // (a spike's game path too: shown as it is)
    return r ? { h: sel[0], pts: r.points, closed: r.closed, rail: r } : null;
  }
  function paint() {
    deaf(g);
    const s = shownPath();
    const pts = s ? s.pts : [];
    const segs = [];
    for (let i = 0; i + 1 < pts.length; i++) segs.push([pts[i], pts[i + 1]]);
    if (s && s.closed && pts.length > 2) segs.push([pts[pts.length - 1], pts[0]]);
    while (bars.children.length < segs.length) bars.add(makeBar(lineMat, 3));
    const quick = !!(editing && (editing.drag || (arrows && arrows.dragging)));
    const walls = s ? blockedOf(s.h, pts, s.closed, quick) : [];
    const spike = !!(s && spikeAt(s.h));
    const runs = spike ? spikeReach(s.h, pts, quick) : pts;   // (a spike turns at a wall: its arrows and ghost too)
    bars.children.forEach((m, i) => {
      m.visible = i < segs.length;
      if (!m.visible) return;
      m.material = walls.includes(i) ? (spike ? turnMat : wallMat) : lineMat;
      placeBar(m, new THREE.Vector3(...segs[i][0]), new THREE.Vector3(...segs[i][1]));
    });
    if (s && pts.length >= 2) paintFlow(s.h, runs, s.closed); else { flowOf = null; flow.visible = false; }
    lastWalls = walls;
    if (editing && editing.len) {
      editing.len.textContent = lengthWords(editing.piece, editing.points, editing.closed);
      editing.warn.hidden = !walls.length;
      editing.warn.textContent = spike ? TURN_SAY : WALL_SAY;
    }
    while (markers.children.length < pts.length) markers.add(makeMarker());
    markers.children.forEach((m, i) => {
      m.visible = i < pts.length;
      if (!m.visible) return;
      const { orb, through, stem, shadow } = m.userData;
      m.userData.i = i;
      orb.position.set(...pts[i]); through.position.set(...pts[i]);
      const c = i === held ? LOOK.held : i === hot ? LOOK.hot : i === 0 ? LOOK.start : LOOK.handle;
      orb.material.color.setHex(c); orb.material.emissive.setHex(c).multiplyScalar(0.55); through.material.color.setHex(c);
      const gy = groundY(pts[i], pts[0]);
      const drop = gy !== null && pts[i][1] - gy > 0.05;
      stem.visible = drop;
      if (drop) placeBar(stem, new THREE.Vector3(...pts[i]), new THREE.Vector3(pts[i][0], gy, pts[i][2]));
      shadow.visible = gy !== null;
      if (gy !== null) { shadow.position.set(pts[i][0], gy + 0.02, pts[i][2]); shadow.updateMatrixWorld(true); }
    });
    g.visible = !!s;
    // the ghost: while a platform with a path is selected (not while editing it)
    const show = !!(s && s.rail && pts.length >= 2);
    if (show) {
      const [lo, hi] = localBox(editor, changes, obj(s.h)), sc = placeOf(s.h).s;
      const key = JSON.stringify([s.h, s.rail, runs]);
      if (!ghostOf || ghostOf.key !== key) t0 = performance.now();
      ghostOf = { key, h: s.h, pts: runs, closed: s.closed, speed: speedOf(s.rail), wait: waitOf(s.rail) / (kit.wait.perSecond || 60), lo: lo.map((x, i) => x * sc[i]), hi: hi.map((x, i) => x * sc[i]) };
      ghost.scale.set(...[0, 1, 2].map((i) => Math.max(0.05, ghostOf.hi[i] - ghostOf.lo[i])));
    } else ghostOf = null;
    ghost.visible = show;
  }

  // ---- path mode --------------------------------------------------------------------------------------------------
  let editing = null;   // {piece, points, closed, prompt, drag, back}: points as written (one undo step per change)
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const viewRect = () => canvas.getBoundingClientRect();
  const show = (e) => { void e.offsetWidth; e.classList.add("on"); };
  const hideAndDrop = (e, quick = false) => { if (!e) return; e.classList.remove("on"); e.classList.add("oe-leaving"); const off = e.oeOff || (() => e.remove()); if (quick) off(); else setTimeout(off, 220); };
  function placePrompt() {}   // (the viewer's prompt bar places it: MAKER 27 C6)
  const tip = el("div", "oe-linktip");
  tip.setAttribute("role", "tooltip");
  function showTip(text, x, y) {
    if (!text) { tip.classList.remove("on"); return; }
    tip.textContent = text;
    if (!tip.isConnected) document.body.append(tip);
    Object.assign(tip.style, { left: `${x + 14}px`, top: `${y + 16}px` });
    tip.classList.add("on");
  }
  let tipTimer = 0;
  const flashTip = (text, x, y) => { showTip(text, x, y); clearTimeout(tipTimer); tipTimer = setTimeout(() => showTip(null), 1400); };
  const START_TIP = "Start is the object";
  const ADD_TIP = "Double-click: add a point here";
  const SPIKE_TIP = "Drag the far end: where it goes";
  const addTip = (h) => (h && spikeAt(h) ? SPIKE_TIP : ADD_TIP);   // (a spike has 2 ends: no point is added)
  const WALK_TIP = "Points stay on floor";

  // the point right on top of a piece: over its middle, ABOVE its box
  function topOf(h) {
    const at = placeOf(h);
    let top = at.p[1] + 1;
    try { const [, hi] = localBox(editor, changes, obj(h)); top = at.p[1] + Math.max(0.2, hi[1] * Math.abs(at.s[1])); } catch (e) { /* (1 m) */ }
    return [r6(at.p[0]), r6(top + ABOVE), r6(at.p[2])];
  }
  // a walker's first point: a step to the camera's right, on the floor (MAKER 30 C3)
  function besideOf(h) {
    const here = placeOf(h).p, cam = editor.scene.three && editor.scene.three.camera;
    const v3 = cam ? new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion) : new THREE.Vector3(1, 0, 0);
    let dx = v3.x, dz = v3.z, len = Math.hypot(dx, dz);
    if (len < 1e-6) { dx = 1; dz = 0; len = 1; }
    return settle(h, [r6(here[0] + dx / len * STEP_ON), here[1], r6(here[2] + dz / len * STEP_ON)]).map(r6);
  }
  // a new spike path's far end: SPIKE_LEN m to the camera's right, at the spike's own height (the game's rails run level with the disc)
  function spikeFar(h) {
    const here = placeOf(h).p, cam = editor.scene.three && editor.scene.three.camera;
    const v3 = cam ? new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion) : new THREE.Vector3(1, 0, 0);
    let dx = v3.x, dz = v3.z, len = Math.hypot(dx, dz);
    if (len < 1e-6) { dx = 1; dz = 0; len = 1; }
    return [r6(here[0] + dx / len * SPIKE_LEN), r6(here[1]), r6(here[2] + dz / len * SPIKE_LEN)];
  }
  // write the path now (one undo step, named), then read it back: what is drawn is what is kept
  function write(label, fields) {
    const e = editing;
    if (!e) return false;
    const r = railOf(e.piece);
    const spec = { ...(r || {}), points: e.points, closed: e.closed, ...fields };
    let out = false;
    try { out = changes.gesture ? changes.gesture(label, () => changes.rail(e.piece, spec)) : changes.rail(e.piece, spec); }
    catch (err) { toast("Can't keep that path", "error"); console.error("editor: path", err); }
    sync();
    return out;
  }
  // the path as written (after a change, an undo or a redo); the path gone (undone): path mode ends
  function sync() {
    const e = editing;
    if (!e) { paint(); return; }
    if (!obj(e.piece)) { stop(); return; }
    const r = railOf(e.piece);
    if (!r) { stop(); return; }
    if (e.drag || (arrows && arrows.dragging)) { paint(); return; }   // (a drag in progress: written when it ends)
    e.points = r.points.map((q) => q.slice());
    e.closed = !!r.closed;
    if (held !== null) {
      if (held >= e.points.length) held = e.points.length - 1;
      if (held <= 0) dropPoint();
      else { pin.position.set(...e.points[held]); pin.updateMatrixWorld(true); }
    }
    paint();
    paintPrompt();
  }

  function start(h, at = null) {
    if (!canPath(obj(h))) return false;
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    cancel(true);
    if (changes.chestLinks && changes.chestLinks.linking) changes.chestLinks.stop(true);   // (one thing at a time)
    if (changes.grab && changes.grab.grabbed) changes.grab.release(true);
    if (changes.placeKit && changes.placeKit.active) changes.placeKit.cancel();
    const spike = spikeAt(h);
    if (spike && !railOf(h) && gamePathOf(h)) {   // (a game spike's own path, made yours: one undo step)
      try { if (changes.gesture) changes.gesture("Edit path", () => ownPath(h)); else ownPath(h); } catch (err) { toast("Can't keep that path", "error"); console.error("editor: path", err); }
    }
    const r = railOf(h), here = placeOf(h).p.slice();
    editing = { piece: h, points: r ? r.points.map((q) => q.slice()) : [here], closed: r ? !!r.closed : false, drag: null, back: false, spike };
    if (!r) {   // "Draw path": one point right on top of the piece (one undo step); a walker's: on the floor beside it; a spike's far end, level, to the camera's right
      if (spike) write("Draw path", { points: [here, spikeFar(h)], closed: false, speed: spikes.speed.default });
      else write("Draw path", { points: [here, howMoves(h) === "walk" ? besideOf(h) : topOf(h)], closed: false });
      if (!editing || !railOf(h)) { editing = null; paint(); return false; }
    }
    const prompt = el("div", "oe-linkprompt oe-pathprompt");
    prompt.setAttribute("role", "status");
    const say = el("span", "z-say oe-path-say");
    const btn = (cls, text, title, act, onclick) => { const b = el("button", `z-btn sm ${cls}`.trim(), text); b.type = "button"; b.title = title; b.dataset.act = act; b.onclick = onclick; return b; };
    const add = btn("", "Add point", "Add point (N) · or double-click the line", "add-point", () => addPoint());
    const rem = btn("", "Remove point", "Remove point (Delete)", "remove-point", () => removePoint());
    const seg = el("div", "z-seg oe-path-moves");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", "Moves");
    for (const [closed, text] of [[true, "Loop"], [false, "Back and forth"]]) {
      const b = el("button", null, text);
      b.type = "button"; b.dataset.closed = String(closed); b.onclick = () => setLoop(closed);
      seg.append(b);
    }
    const done = btn("primary oe-linkprompt-done", "Done", "Done (Enter)", "done", () => finish());
    const len = el("span", "z-say oe-path-len"), warn = el("span", "oe-path-warn", WALL_SAY);
    const hint = el("span", "z-say oe-path-hint", spike ? "Drag the far end: where it goes" : "Double-click the line: add point");
    warn.setAttribute("role", "status");
    warn.hidden = true;
    // (a spike: 2 ends, back and forth, as every spike of the game's; Turn around in place of the point buttons)
    const turn = btn("", "Turn around", "Send it the other way first", "turn-path", () => { const p = editing && editing.piece; if (p) { turnSpike(p, "back"); sync(); } });
    if (spike) { add.hidden = true; rem.hidden = true; seg.hidden = true; }
    prompt.append(say, len, warn, hint, add, rem, seg, ...(spike ? [turn] : []), done);   // (a platform's bar as it was)
    prompt.oeOff = mountPrompt(changes, prompt);
    Object.assign(editing, { prompt, say, add, rem, seg, len, warn, turn });
    show(prompt);
    try { if (editor.select) editor.select([h]); } catch (e) { /* */ }
    const pts = editing.points, want = at !== null && at !== undefined ? at : pts.length - 1;
    grabPoint(Math.min(Math.max(1, want), pts.length - 1));
    paintPrompt();
    return true;
  }
  function paintPrompt() {
    const e = editing;
    if (!e || !e.prompt) return;
    const n = e.points.length;
    e.say.textContent = e.spike && n === 2 ? `Path for ${nameOf(e.piece)} · 2 ends` : `Path for ${nameOf(e.piece)} · ${n} point${n === 1 ? "" : "s"}`;
    const full = n >= (kit.points.max || 32);
    e.add.disabled = full;
    e.add.title = full ? `${kit.points.max || 32} points at most` : "Add point (N) · or double-click the line";
    const why = held === null || held <= 0 ? "Select a point first" : n <= (kit.points.min || 2) ? "Needs 2 points" : null;
    e.rem.disabled = !!why;
    e.rem.title = why || "Remove point (Delete)";
    for (const b of e.seg.children) { const on = (b.dataset.closed === "true") === !!e.closed; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    e.len.textContent = lengthWords(e.piece, e.points, e.closed);
    e.warn.hidden = !blockedOf(e.piece, e.points, e.closed).length;
    e.warn.textContent = e.spike ? TURN_SAY : WALL_SAY;
  }
  // Done / Enter: the path is kept (it was written as it went); leave path mode
  function finish() {
    if (!editing) return false;
    const h = editing.piece;
    stop();
    try { if (editor.select) editor.select([h]); } catch (err) { /* */ }
    paint();
    return true;
  }
  // Esc (and anything that ends path mode): step out; the path stays as written
  function cancel(quick = false) { if (!editing) return false; stop(quick); paint(); return true; }
  function stop(quick = false) {
    const e = editing;
    if (!e) return;
    if (e.drag) endHandleDrag();   // (a drag in progress is kept)
    if (arrows && arrows.dragging) { try { arrows.pointerUp({ button: 0 }); } catch (err) { /* */ } }
    dropPoint();
    editing = null;
    hot = null;
    burst.end();
    hideAndDrop(e.prompt, quick);
    showTip(null);
    canvas.style.cursor = "";
    paint();
  }

  // the point for the mouse at (x, y) in a drag: the drag rules (reach.js: never a jump, within reach); with Follow
  // ground on, the ground near the drag (as placing puts a piece), else at the point's own height
  const followGround = () => !(changes.snap && changes.snap.followGround) || changes.snap.followGround.on;
  function dragTo(x, y, d) {
    if (howMoves(editing.piece) === "walk") { const w = walkerAt(x, y, d); if (w) d.asIs = true; return w ? w.p : null; }
    // (a flyer's or a platform's point: steady too, from the mouse and where the drag began only (the drag's plane
    // through the start; edge-on, the upright one through it), within the drag's total reach; Follow ground: the floor
    // near it, never an actor)
    const R = reachOf(editor);
    const at = R.dragOnPlane(x, y, d.from[1], d.from, d.from, true);
    if (!at) return null;
    if (followGround()) { const q = R.nearGround(x, y, [...actorSkip(editing.piece)], at); if (q && q.point) return R.limit(d.from, q.point, d.from, true); }
    return at;
  }

  // a walker's point under the mouse (written as it is: {p, asIs: true}): the first floor along the mouse ray (the viewer's
  // groundAt with `floor`: the height map or a solid level piece, a face turned up at least FLOOR_UP; never an actor
  // (actorSkip), a wall, a root seen edge-on or a see-through card), within reach: it sits right under the mouse, behind
  // a wall too (its faint copy shows through). No floor under the mouse: the ray at the height the drag began, dropped
  // to the floor below. Only the mouse decides it (no step from the last frame's point): the same mouse, the same
  // point; the mouse held still, no drift.
  const FLOOR_UP = 0.5;
  function walkerAt(x, y, d) {
    const R = reachOf(editor), h = editing.piece;
    let q = null;
    try { q = editor.scene.groundAt ? editor.scene.groundAt(x, y, [...actorSkip(h)], { floor: FLOOR_UP }) : null; } catch (e) { q = null; }
    const eye = R.eye();
    if (q && q.point && (R.max === Infinity || !eye || eye.distanceTo(new THREE.Vector3(...q.point)) <= R.max)) return { p: q.point.map(r6), asIs: true };
    const p = R.onPlane(x, y, d.from[1]);
    return p ? { p: settle(h, p).map(r6), asIs: true } : null;
  }
  const tooClose = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) < MIN_GAP;
  // a step further along from point i: half-way to the next one; at the end, STEP_ON m on the way the path goes (level;
  // a path going straight up: to the camera's right)
  function stepAfter(i) {
    const pts = editing.points, n = pts.length;
    const next = i + 1 < n ? i + 1 : editing.closed && n > 2 ? 0 : null;
    if (next !== null) return pts[i].map((v, k) => r6((v + pts[next][k]) / 2));
    const prev = pts[i - 1] || pts[i];
    let dx = pts[i][0] - prev[0], dz = pts[i][2] - prev[2], len = Math.hypot(dx, dz);
    if (len < 0.05) {
      const cam = editor.scene.three && editor.scene.three.camera;
      const v = cam ? new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion) : new THREE.Vector3(1, 0, 0);
      dx = v.x; dz = v.z; len = Math.hypot(dx, dz);
      if (len < 1e-6) { dx = 1; dz = 0; len = 1; }
    }
    return [r6(pts[i][0] + dx / len * STEP_ON), pts[i][1], r6(pts[i][2] + dz / len * STEP_ON)];
  }
  // Add point: after the selected point (none: the last; `after`: that one, a double-click on the line), a step further along (or at p); it is
  // then selected
  function addPoint(p = null, after = null) {
    if (!editing) return false;
    const pts = editing.points;
    if (editing.spike && pts.length >= 2) { toast("A spike's path has 2 ends: drag the far end.", "info"); return false; }   // (the game's own: oot/movespike.py)
    if (pts.length >= (kit.points.max || 32)) { toast(`${kit.points.max || 32} points at most`, "warn"); return "full"; }
    const i = after !== null && after >= 0 && after < pts.length ? after : held !== null && held >= 0 ? held : pts.length - 1;
    const q = settle(editing.piece, p ? p.map(r6) : stepAfter(i)).map(r6);
    if (tooClose(pts[i], q) || (pts[i + 1] && tooClose(pts[i + 1], q))) { toast("Too close to the next point.", "warn"); return false; }
    const out = write("Add path point", { points: [...pts.slice(0, i + 1), q, ...pts.slice(i + 1)] });
    if (out && editing) grabPoint(i + 1);
    return !!out;
  }
  // Remove point: the selected one (or i); never the start, never below 2 points
  function removePoint(i = held) {
    if (!editing || i === null || i === undefined) return false;
    if (i <= 0 || i >= editing.points.length) { if (i === 0) toast(START_TIP, "info"); return false; }
    if (editing.points.length <= (kit.points.min || 2)) { toast("A path needs 2 points.", "info"); return false; }
    const pts = editing.points.filter((_, k) => k !== i);
    const out = write("Remove path point", { points: pts });
    if (out && editing) grabPoint(Math.max(1, i - 1));
    return !!out;
  }
  // a point moved (written: one undo step)
  // (asIs: a walker's drag already put it on the floor: written where it is shown)
  function movePoint(i, p, asIs = false) {
    if (!editing || i <= 0 || i >= editing.points.length) return false;
    const at = (asIs ? p : settle(editing.piece, p)).map(r6);
    const pts = editing.points.map((q, k) => (k === i ? at : q));
    return !!write("Move path point", { points: pts });
  }
  // (live, while a drag goes on: written when it ends)
  function liveMove(i, p, asIs = false) {
    if (!editing || i <= 0 || i >= editing.points.length) return false;
    editing.points[i] = (asIs ? p : settle(editing.piece, p)).map(r6);
    if (i === held) { pin.position.set(...editing.points[i]); pin.updateMatrixWorld(true); }   // (the arrows stay on it)
    paint();
    return true;
  }
  function setLoop(on) { if (!editing) return false; return !!write(on ? "Path: Loop" : "Path: Back and forth", { closed: !!on }); }
  // the marker near a point on screen (index), or null
  const v = new THREE.Vector3();
  // (an orb's radius on screen, px: orbScale's own sum, so the whole drawn orb is pressed, a near one too)
  function orbPx(p, i, cam, r) {
    if (!cam.isPerspectiveCamera) return LOOK.minPx;
    const per = 2 * v.set(...p).distanceTo(cam.position) * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2) / (r.height || 600);
    const k = i === held ? 1.35 : i === hot ? 1.18 : i === 0 ? 1.1 : 1;
    return Math.max(LOOK.orb / Math.max(per, 1e-9), LOOK.minPx) * k;
  }
  function handleAt(x, y) {
    const s = shownPath(), cam = editor.scene.three && editor.scene.three.camera;
    if (!s || !cam) return null;
    const r = viewRect();
    let best = null, bd = Infinity;
    s.pts.forEach((p, i) => {
      const reach = Math.max(LOOK.near, orbPx(p, i, cam, r) + 4);
      v.set(...p).project(cam);
      if (v.z > 1) return;
      const d = Math.hypot((v.x + 1) / 2 * r.width + r.left - x, (1 - v.y) / 2 * r.height + r.top - y);
      if (d < reach && d / reach < bd) { bd = d / reach; best = i; }
    });
    return best;
  }
  // the path's line under (x, y), off its points: {i: the segment's first point, p: the spot on the line (world)}, or null. The mouse ray's nearest
  // spot on each segment, kept when it is within LINE_PX on screen
  const LINE_PX = 9;
  const sa = new THREE.Vector3(), sb = new THREE.Vector3(), sq = new THREE.Vector3(), sd = new THREE.Vector3(), lineRay = new THREE.Raycaster();
  function lineAt(x, y) {
    const s = shownPath(), cam = editor.scene.three && editor.scene.three.camera;
    if (!s || !cam || s.pts.length < 2 || handleAt(x, y) !== null) return null;
    const r = viewRect();
    if (!r.width || !r.height) return null;
    lineRay.setFromCamera(new THREE.Vector2((x - r.left) / r.width * 2 - 1, -((y - r.top) / r.height) * 2 + 1), cam);
    const n = s.pts.length, segs = [];
    for (let i = 0; i + 1 < n; i++) segs.push([i, i + 1]);
    if (s.closed && n > 2) segs.push([n - 1, 0]);
    let best = null;
    for (const [i, j] of segs) {
      sa.set(...s.pts[i]); sb.set(...s.pts[j]);
      const L2 = sa.distanceToSquared(sb);
      if (L2 < 1e-9) continue;
      lineRay.ray.distanceSqToSegment(sa, sb, null, sq);
      const t = sd.copy(sq).sub(sa).dot(sv.copy(sb).sub(sa)) / L2;
      if (t <= 0.02 || t >= 0.98) continue;
      v.copy(sq).project(cam);
      if (v.z > 1) continue;
      const d = Math.hypot((v.x + 1) / 2 * r.width + r.left - x, (1 - v.y) / 2 * r.height + r.top - y);
      if (d <= LINE_PX && (!best || d < best.d)) best = { d, i, p: [sq.x, sq.y, sq.z].map(r6) };
    }
    return best ? { i: best.i, p: best.p } : null;
  }
  const sv = new THREE.Vector3();

  // ---- the selected point: the arrows on it --------------------------------------------------------------------------
  const pin = new THREE.Object3D();
  pin.name = "tool path point";
  scene.add(pin);
  const cam0 = editor.scene.three && editor.scene.three.camera;
  const arrows = cam0 ? brightGizmo(new TransformControls(cam0, canvas), "tool arrows (path)") : null;
  if (arrows) {
    arrows.size = 0.7;
    arrows.setMode("translate");
    arrows.setSpace("world");
    scene.add(arrows);
    arrows.addEventListener("mouseDown", () => { if (editing && held !== null) { heldFrom = editing.points[held].slice(); editing.back = false; } });
    arrows.addEventListener("objectChange", () => {
      if (!editing || held === null || editing.back) return;
      pin.updateMatrixWorld(true);
      const p = [pin.position.x, pin.position.y, pin.position.z];
      if (arrows.dragging) liveMove(held, p);
      else movePoint(held, p);   // (moved without a drag: written at once)
    });
    arrows.addEventListener("mouseUp", () => {   // (an arrow drag ends: one undo step)
      if (!editing || held === null) return;
      const was = heldFrom;
      heldFrom = null;
      if (editing.back) { editing.back = false; sync(); return; }
      const p = editing.points[held];
      if (was && was.some((x, k) => x !== p[k])) movePoint(held, p);
      else sync();
    });
  }
  // select a point: the arrows on it (never the start: that is the piece)
  function grabPoint(i) {
    if (!editing || i === null || i === undefined || i <= 0 || i >= editing.points.length) return false;
    held = i;
    pin.position.set(...editing.points[i]);
    pin.updateMatrixWorld(true);
    if (arrows) {
      const st = changes.grab && changes.grab.steps;   // (the Move snap step, as a grabbed piece's arrows)
      arrows.setTranslationSnap(st && st.move ? st.move : null);
      arrows.showY = howMoves(editing.piece) !== "walk";   // (a walker's points sit on the floor: no up/down arrow)
      arrows.attach(pin);
    }
    paint(); paintPrompt();
    return true;
  }
  function dropPoint() {
    if (held === null) return false;
    held = null; heldFrom = null;
    if (arrows) arrows.detach();
    paint(); paintPrompt();
    return true;
  }
  // Esc during a drag: the point goes back to where the drag began (nothing written)
  function putBack() {
    const e = editing;
    if (!e) return false;
    if (e.drag) {
      const d = e.drag;
      liveMove(d.i, d.from, true);   // (where it was, exactly)
      e.drag = null;
      try { canvas.releasePointerCapture(d.id); } catch (err) { /* */ }
      canvas.style.cursor = "";
      sync();
      return true;
    }
    if (arrows && arrows.dragging && held !== null && heldFrom) {
      e.back = true;
      liveMove(held, heldFrom);
      try { arrows.pointerUp({ button: 0 }); } catch (err) { /* */ }
      if (e.back) { e.back = false; sync(); }
      return true;
    }
    return false;
  }

  // ---- the mouse in path mode ---------------------------------------------------------------------------------------
  // a press on a marker selects it and drags it (the camera does not look: the press is taken); the selected one's
  // arrows (not their middle) drag by the arrow; a click elsewhere does nothing (it never adds a point)
  // (no path mode yet, a piece's path showing: a press on one of its points starts path mode there and drags it; the start is the piece)
  const canEdit = (s) => !!(s && s.rail && !changes.readOnly && (editor.state.mode || "view") === "view");
  const pdown = (e) => {
    if (e.target !== canvas || e.button !== 0) return;
    if (!editing) {
      const s = shownPath();
      if (!canEdit(s)) return;
      const i = handleAt(e.clientX, e.clientY);
      if (i === null || i === 0 || !start(s.h, i) || !editing) return;
    }
    if (arrows && held !== null && arrows.axis && arrows.axis !== "XYZ") { e.preventDefault(); return; }   // (an arrow: three's arrows drag it)
    const i = handleAt(e.clientX, e.clientY);
    if (i === null) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (i === 0) { flashTip(START_TIP, e.clientX, e.clientY); return; }
    if (held !== i) grabPoint(i);
    editing.drag = { i, id: e.pointerId, from: editing.points[i].slice(), x: e.clientX, y: e.clientY, moved: false };
    try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* */ }
    canvas.style.cursor = "grabbing";
  };
  const pmove = (e) => {
    const d = editing && editing.drag;
    if (!d || e.pointerId !== d.id) return;
    e.stopImmediatePropagation();
    if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 4) return;   // (a click, not yet a drag)
    d.moved = true;
    try { const p = dragTo(e.clientX, e.clientY, d); if (p) liveMove(d.i, p, !!d.asIs); }
    catch (err) { console.error("editor: path marker", err); endHandleDrag(); }   // (an error ends the hold)
  };
  // a marker drag ends: written (one undo step) when it moved
  function endHandleDrag() {
    const d = editing && editing.drag;
    if (!d) return;
    editing.drag = null;
    try { canvas.releasePointerCapture(d.id); } catch (err) { /* */ }
    canvas.style.cursor = hot !== null ? "grab" : "";
    const p = editing.points[d.i];
    if (d.moved && p.some((x, k) => x !== d.from[k])) movePoint(d.i, p, !!d.asIs);
    else sync();
  }
  const pup = (e) => {
    const d = editing && editing.drag;
    if (!d || e.pointerId !== d.id) return;
    e.stopImmediatePropagation();
    endHandleDrag();
  };
  // every other way out of a marker drag (blur, the page hidden, a lost pointer, a release outside) ends it there
  const offExit = onHoldExit(() => !!(editing && editing.drag), () => endHandleDrag());
  let down = null;
  const md = (e) => { down = e.button === 0 && (editing || (canEdit(shownPath()) && lineAt(e.clientX, e.clientY))) ? { x: e.clientX, y: e.clientY, path: !editing } : null; };
  const mu = (e) => {
    const d = down;
    down = null;
    if (!d || e.button !== 0 || Math.hypot(e.clientX - d.x, e.clientY - d.y) >= 4) return;
    if (d.path) {   // (a click on a shown path's line: the piece stays selected, not what is behind the line)
      if (editing || !lineAt(e.clientX, e.clientY)) return;
      e.stopPropagation(); e.preventDefault();
      flashTip(addTip((shownPath() || {}).h), e.clientX, e.clientY);
      return;
    }
    if (!editing) return;
    e.stopPropagation();   // (a click in path mode never selects another piece, and never adds a point)
    e.preventDefault();
    if (handleAt(e.clientX, e.clientY) !== null) return;
    if (arrows && held !== null && (arrows.axis || arrows.dragging)) return;   // (a click on the arrows)
    flashTip(lineAt(e.clientX, e.clientY) ? addTip(editing.piece) : editing.spike ? "Drag the far end · Enter: done" : "Double-click the line: add point · Enter: done", e.clientX, e.clientY);
  };
  let moveQueued = null;
  let pathHot = false;   // (the mouse on a shown path's point or line: the view's own name tip steps aside, edit.css .oe-path-hot)
  function coolPath() { if (pathHot) { pathHot = false; document.body.classList.remove("oe-path-hot"); } }
  const mm = (e) => {
    if ((editing && editing.drag) || e.buttons) return;
    if (!editing && !canEdit(shownPath())) {
      if (pathHot || hot !== null) { coolPath(); hot = null; showTip(null); canvas.style.cursor = ""; paint(); }
      return;
    }
    const at = { x: e.clientX, y: e.clientY };
    if (moveQueued) { moveQueued = at; return; }
    moveQueued = at;
    setTimeout(() => {
      const q = moveQueued;
      moveQueued = null;
      if (editing && editing.drag) return;
      const s = shownPath();
      if (!editing && !canEdit(s)) return;
      const i = handleAt(q.x, q.y), line = i === null ? lineAt(q.x, q.y) : null;
      if (i !== hot) { hot = i; paint(); }
      pathHot = i !== null || !!line;
      document.body.classList.toggle("oe-path-hot", pathHot);
      canvas.style.cursor = i !== null && i > 0 ? "grab" : line ? "copy" : "";
      // (a tiny hint on a marker or the line, so nobody needs a manual: what it can do)
      const walk = howMoves(s.h) === "walk";
      showTip(line ? addTip(s.h) : i === null ? null : i === 0 ? START_TIP : editing && i === held ? (walk ? "Drag · Stays on floor" : "Drag · Shift+Wheel: up / down") : "Drag: move · Click: select", q.x, q.y);
    }, 16);
  };
  addEventListener("pointerdown", pdown, true);
  addEventListener("pointermove", pmove, true);
  addEventListener("pointerup", pup, true);
  canvas.addEventListener("mousedown", md, true);
  canvas.addEventListener("mouseup", mu, true);
  canvas.addEventListener("mousemove", mm, true);
  addEventListener("resize", placePrompt);

  const offs = [];
  // the wheel (or Page Up / Down) raises the selected point; a burst of notches is one undo step (wheelburst.js)
  const burst = createBurst(changes);
  const raise = (sign) => (d) => {
    if (!editing) return false;
    let i = held;
    if (i === null && d.x !== undefined) i = handleAt(d.x, d.y);
    if (i === null || i === undefined || i <= 0) return d.source === "wheel" ? false : true;
    if (held !== i) grabPoint(i);
    if (howMoves(editing.piece) === "walk") { if (d.x !== undefined) flashTip(WALK_TIP, d.x, d.y); return true; }
    const p = editing.points[i];
    burst.write(`raise:${editing.piece}:${i}`, () => movePoint(i, [p[0], p[1] + sign * (d.precise ? 0.1 : 0.5), p[2]]));
    return true;
  };
  if (input) offs.push(
    input.on("cancel", () => { if (!editing) return false; if (!putBack()) cancel(); return true; }, { priority: 45 }),
    input.on("pick", (d) => {
      if (!editing) {   // (a double-click on a shown path: on its line, path mode and a point right there; on a point, path mode on it)
        const s = shownPath();
        if (d.source !== "mouse" || d.x === undefined || !canEdit(s)) return false;
        const i = handleAt(d.x, d.y), line = i === null ? lineAt(d.x, d.y) : null;
        if (line) { if (start(s.h) && !editing.spike) addPoint(line.p, line.i); return true; }
        if (i !== null && i > 0) { start(s.h, i); return true; }
        return false;
      }
      if (d.source === "mouse") {   // (a double-click on a marker selects it; on the line, a new point there; elsewhere nothing)
        const i = d.x !== undefined ? handleAt(d.x, d.y) : null;
        const line = i === null && d.x !== undefined ? lineAt(d.x, d.y) : null;
        if (line) { if (editing.spike) flashTip(SPIKE_TIP, d.x, d.y); else addPoint(line.p, line.i); }
        else if (i === 0) flashTip(START_TIP, d.x, d.y);
        else if (i !== null) grabPoint(i);
        return true;
      }
      finish();   // (Enter: Done)
      return true;
    }, { priority: 45 }),
    input.on("addPoint", () => (editing ? (addPoint(), true) : false), { priority: 45 }),
    input.on("delete", () => (editing ? (removePoint(), true) : false), { priority: 45 }),
    input.on("menu", (d) => {   // (in path mode a right click on a marker selects it, and opens no menu)
      if (!editing) return false;
      const i = d.x !== undefined ? handleAt(d.x, d.y) : null;
      if (i === 0) flashTip(START_TIP, d.x, d.y);
      else if (i !== null) grabPoint(i);
      return true;
    }, { priority: 45 }),
    input.on("raise", raise(1), { priority: 45 }),
    input.on("lower", raise(-1), { priority: 45 }),
    input.on("spinLeft", raise(1), { priority: 45 }),    // (a path point has no facing: the plain wheel raises it too)
    input.on("spinRight", raise(-1), { priority: 45 }),
  );

  // ---- Properties → Path: the points (a click edits the path with that point selected) -----------------------------
  function pointsList(h, ctx = null, { head = true } = {}) {
    const r = pathOf(h);   // (a spike's game path too: a click makes it yours)
    if (!r) return null;
    const pts = r.points, spike = spikeAt(h);
    const words = (i) => {
      if (i === 0) return r.game ? "Near end: it goes here first" : "Start: the object itself";
      const a = pts[i - 1], b = pts[i], up = b[1] - pts[0][1];
      const on = `${fmt(Math.hypot(b[0] - a[0], b[2] - a[2]))} m on`;
      return Math.abs(up) < 0.05 ? `${on}, level` : `${on}, ${fmt(Math.abs(up))} m ${up > 0 ? "up" : "down"}`;
    };
    const go = (i) => { const f = () => { if (!start(h, i)) toast("Can't edit this path.", "warn"); }; if (ctx && ctx.run) ctx.run(f); else f(); };
    return mk(head ? "div.z-field.oe-path-points" : "div.oe-path-points", { "data-setting": "path-points" },
      head ? mk("div.z-field-top", mk("span.z-field-name", r.game ? "Game's path" : spike && pts.length === 2 ? "2 ends" : `${pts.length} points`), mk("span.z-grow"), mk("span.z-field-val", r.closed ? "Loop" : "Back and forth")) : null,
      mk("ol.oe-path-list", pts.map((p, i) => mk("li", mk("button.oe-path-pt", { type: "button", "data-i": String(i), disabled: !!(changes.readOnly || (ctx && ctx.readOnly) || i === 0),
        title: i === 0 ? START_TIP : "Edit from this point", onclick: () => go(i) }, mk("span.oe-path-n", String(i + 1)), mk("span.oe-path-w", words(i)))))),
      pts.length >= 2 ? mk("div.z-field-say.oe-path-len", lengthWords(h)) : null,
      pts.length >= 2 ? mk("div.z-field-sub.oe-path-hint", spike ? "Drag the far end in the view: where it goes" : "Drag a point in the view to move it · double-click the line to add one") : null,
      blockedOf(h, pts, r.closed).length ? mk("div.z-field-sub.oe-path-warn", { role: "status" }, spike ? TURN_SAY : WALL_SAY) : null);
  }
  // (?) card: how a spike moves, in the game's own terms (tasks/atlas/movespike.md)
  const SPIKE_CARD = "A spike disc slides back and forth between the two ends of its path. It sets off toward the far end, and turns back at " +
    "each end, or sooner when it bumps into a wall, a block or another spike ahead. Turn path sends it another way; Length is how far it goes. " +
    "It hurts Link and knocks him back; ice freezes it for a while and fire melts the ice. Turning the disc itself does not change its way.";

  // ---- the right-click menu -----------------------------------------------------------------------------------------
  const one = (objs) => objs.length === 1 && canPath(objs[0]);   // (a mover, or an enemy set to Patrol: its Behaviour tab)
  const withRail = (objs) => one(objs) && !!pathOf(objs[0].hash);
  const notSpike = (objs) => withRail(objs) && !isSpike(objs[0]);
  const spikeRail = (objs) => withRail(objs) && isSpike(objs[0]);
  const MODES = [["back-and-forth", "Back and forth", false], ["loop", "Loop", true]];
  const SPEEDS = [["slow", "Slow"], ["normal", "Normal"], ["fast", "Fast"]];
  const PAUSE_WORDS = [["none", "None"], ["short", "Short"], ["long", "Long"]];
  const speedName = (r) => { const k = typeof r.speed === "string" ? r.speed : Object.keys(kit.speeds).find((x) => kit.speeds[x] === r.speed); const w = SPEEDS.find((x) => x[0] === k); return w ? w[1] : "Custom"; };
  // (a spike's speeds: the game's m/s, written as numbers; an old mod's "slow" / "normal" / "fast" reads as the platform's m/s it builds with)
  const spikeSpeed = (r) => speedOf(r || {});
  const spikeSpeedName = (r) => { const v = spikeSpeed(r), w = SPEEDS.find(([k]) => Math.abs(spikes.speed[k] - v) < 1e-6); return w ? w[1] : `${fmt(v)} m/s`; };
  const spikeLen = (r) => (r && r.points.length >= 2 ? dist(r.points[0], r.points[1]) : 0);
  const TURNS = [["back", "Turn around"], ["left", "Turn left"], ["right", "Turn right"]];
  // (the Properties tab the path rows go on: a patrolling enemy's Behaviour, enemycard.js; a mover's own Path tab)
  const tabOf = (objs) => (objs.length === 1 && changes.patrols && changes.patrols(objs[0]) ? "behaviour" : "path");
  // the Path tab (MAKER 27 C6, MAKER 28, UI_DESIGN 2.4): the points, Draw path / Edit path, Moves, Speed, Pause, Remove path
  if (properties) offs.push(properties.addSection({ id: "path", label: "Path", order: 40,
    when: (a) => isMover(a) && !(changes.patrols && changes.patrols(a)),
    render: (host, a, ctx) => {
      const spike = isSpike(a);
      host.append(mk("h3.oe-props-h", "Path", spike ? helpMark(SPIKE_CARD) : null), mk("p.oe-props-lead", spike ? "Where it slides, and how fast." : "Where it moves, and how."));
      const list = pointsList(a.hash, ctx);
      if (list) host.append(list);
      const rows = (ctx.rows || []).filter((r) => r.section === "path");
      if (rows.length && ctx.renderRows) { const box = mk("div.oe-props-rows"); ctx.renderRows(box, rows); host.append(box); }
      if (!pathOf(a.hash)) host.append(mk("div.z-field-say", spike ? "No path: it stays still. Draw path to send it sliding." : "Draw path to add points."));
    },
    changed: (a) => !!railOf(a.hash), reset: (a) => { if (railOf(a.hash)) setRail(a.hash, null); } }));
  if (addMenuItem) offs.push(
    addMenuItem({ id: "path", quick: true, section: tabOf, tag: (objs) => (provenOf(objs[0]) === "game" ? null : "untested"),   // (a mover's own row)
      label: (objs) => (pathOf(objs[0].hash) ? "Edit path" : "Draw path"),
      when: one, run: ([h]) => start(h) }),
    addMenuItem({ id: "path-mode", tag: null, section: tabOf,
      label: (objs) => `Moves: ${railOf(objs[0].hash).closed ? "Loop" : "Back and forth"}`,
      when: notSpike,
      choices: (objs) => MODES.map(([, name, closed]) => ({ label: name, on: railOf(objs[0].hash).closed === closed, run: () => patch(objs[0].hash, { closed }) })) }),
    addMenuItem({ id: "path-speed", section: tabOf,
      label: (objs) => `Speed: ${isSpike(objs[0]) ? spikeSpeedName(pathOf(objs[0].hash)) : speedName(railOf(objs[0].hash))}`,
      when: withRail,
      choices: (objs) => (isSpike(objs[0])
        ? SPEEDS.map(([k, name]) => ({ label: `${name} (${fmt(spikes.speed[k])} m/s)`, on: spikeSpeedName(pathOf(objs[0].hash)) === name, run: () => patch(objs[0].hash, { speed: spikes.speed[k] }, "Path speed") }))
        : SPEEDS.map(([k, name]) => ({ label: name, on: speedName(railOf(objs[0].hash)) === name, run: () => patch(objs[0].hash, { speed: k }) }))) }),
    addMenuItem({ id: "path-pause", section: tabOf,
      label: (objs) => `Pause: ${PAUSE_WORDS.find((x) => x[0] === pauseOf(railOf(objs[0].hash)))[1].replace(/ \(.*/, "")}`,
      when: notSpike,
      choices: (objs) => PAUSE_WORDS.map(([k, name]) => ({ label: name, on: pauseOf(railOf(objs[0].hash)) === k, run: () => patch(objs[0].hash, { wait: PAUSES[k] }) })) }),
    // (a spike: which way it sets off, and how far it goes; the near end, the spike itself, stays)
    addMenuItem({ id: "path-turn", section: tabOf, label: "Turn path", when: spikeRail,
      choices: (objs) => TURNS.map(([how, name]) => ({ label: name, on: false, run: () => turnSpike(objs[0].hash, how) })) }),
    addMenuItem({ id: "path-length", section: tabOf, when: spikeRail,
      label: (objs) => `Length: ${fmt(spikeLen(pathOf(objs[0].hash)))} m`,
      choices: (objs) => SPIKE_LENGTHS.map((m) => ({ label: `${m} m`, on: Math.abs(spikeLen(pathOf(objs[0].hash)) - m) < 0.05, run: () => turnSpike(objs[0].hash, "none", m) })) }),
    addMenuItem({ id: "path-remove", section: tabOf, label: "Remove path", when: (objs) => one(objs) && !!railOf(objs[0].hash), run: ([h]) => { if (editing && editing.piece === h) cancel(true); setRail(h, null); } }),
  );
  offs.push(
    editor.on("selection:changed", () => { if (editing && !(editor.selection ? editor.selection() : []).includes(editing.piece)) cancel(); else paint(); }),
    editor.on("layout:loaded", () => { cancel(true); paint(); }),
    onVisual((id) => { if (id === "paths") paint(); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => { groundCache.clear(); wallCache.clear(); turnCache.clear(); skipKey = null; sync(); }));   // (written, undone, redone; the piece moved: its start with it)

  return {
    start, finish, cancel, addPoint, movePoint, removePoint, setLoop, handleAt, railOf, isMover, canPath, grabPoint, dropPoint, pointsList,
    get held() { return held; },
    get arrows() { return arrows; },
    setRail, along, pauseOf, isSpike, gamePathOf, pathOf, turnSpike, spikeReach,
    get spikes() { return spikes; },
    get editing() { return editing ? editing.piece : null; },
    get points() { return editing ? editing.points.map((q) => q.slice()) : []; },
    get closed() { return editing ? !!editing.closed : null; },
    get hot() { return hot; },
    get ghost() { return ghost.visible ? ghost : null; },
    get group() { return g; },
    get markers() { return markers.children.filter((m) => m.visible); },
    get prompt() { return editing ? editing.prompt : null; },
    get kit() { return kit; },
    howMoves, lengthWords, speedOf: (h) => pathSpeed(h), blocked: (h) => { const r = railOf(h); return r ? blockedOf(h, r.points, r.closed) : []; },
    get walls() { return lastWalls.slice(); },
    get flow() { return flow.visible ? flow : null; },
    dispose() {
      cancel(true);
      for (const o of offs) o();
      offExit();
      coolPath(); removeEventListener("pointerdown", pdown, true); removeEventListener("pointermove", pmove, true); removeEventListener("pointerup", pup, true);
      canvas.removeEventListener("mousedown", md, true); canvas.removeEventListener("mouseup", mu, true); canvas.removeEventListener("mousemove", mm, true);
      removeEventListener("resize", placePrompt);
      tip.remove();
      if (arrows) { arrows.detach(); scene.remove(arrows); arrows.dispose(); }
      scene.remove(pin);
      scene.remove(g); lineMat.dispose(); stemMat.dispose(); shadowMat.dispose(); ghostMat.dispose(); ghost.geometry.dispose(); ball.dispose(); disc.dispose(); wallMat.dispose(); turnMat.dispose(); flowMat.dispose(); cone.dispose();
      for (const m of markers.children) { m.userData.orb.material.dispose(); m.userData.through.material.dispose(); }
    },
  };
}

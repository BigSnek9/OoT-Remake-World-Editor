// Maker placing (tasks\MAKER.md 5, M1): place a kit piece from the palette, magnets that pull it onto the pieces around
// it, the world grid (snap and visible, two switches) and the small Maker toolbar. Installed by edit\index.js after the
// view tools; the tools call `ground()` and `key()` while they drag, so a piece dragged in the view gets the same pull.
//
// Hand-off to the viewer's palette (until `editor.maker` is documented): `editor.changes.placeKit`, the placer:
//   placeKit.pick(piece | id)                  click-to-place: a ghost follows the mouse; click places; Shift keeps placing; Esc stops
//   placeKit.drag(piece, {x, y, alt})          a palette drag over the view: the ghost follows (x, y: client coordinates)
//   placeKit.drop(piece, {x, y, alt})          places it there; resolves to the new object's hash, or null
//   placeKit.cancel()                          takes the ghost away, places nothing
//   placeKit.kit()                             the kit (GET /api/kit), cached
// An HTML5 drag whose dataTransfer carries "application/x-oot-kit-piece" (the piece as JSON, or its id) works too.
// With the viewer's `editor.maker` (web\js\README.md): the placer is attached to it, its settings are the shared ones, it is
// told `done()` when a click-to-place ends and `placed(piece, hash)` after each piece, and the toolbar goes in `view:maker`.
import * as keymap from "../../keymap.js";
import * as THREE from "three";
import { h, typing } from "../dom.js";
import { modePill } from "../pill.js";
import { settingsStore, snapToGrid, STEPS } from "./settings.js";
import { solve, pullFor, magnetsOf, worldMagnet, pointsOf, magnetic, fromEuler, toEuler, mul, rotY, apply } from "./magnets.js";
import { gridLayer } from "./grid.js";
import { perFrame, SpatialHash } from "./frame.js";
import { once } from "../holdexit.js";
import { wheelDeg } from "../grab.js";
import { wheelNotch } from "../input.js";
import { setTypeNames } from "../labels.js";
import { boxOf, baseType, shapedHashes, typeShaped, placeMatrix, boxLayer, rayBoxes } from "./boxes.js";
import { reachOf, reachFor } from "../reach.js";
import { WATER, placingDepth, WATER_TYPE } from "../water.js";
import { installNeeds, needsOf } from "../needs.js";
import { defaultScale, floorAnchored, bottomOf, areaOf } from "../area.js";
import { cubeScaleOf } from "../../logicbox.js";
import { needsParts, filled, withParts } from "../fullrooms.js";

export const DRAG_TYPE = "application/x-oot-kit-piece";
const GHOST_PARTS = 120;   // (ghosts shown while placing a captured room: the rest come when it is placed)
const NEAR = 20;   // (m: pieces further than this from the point take no part in magnets)
const round = (v, k = 1000) => Math.round(v * k) / k;
const rad = (deg) => deg * Math.PI / 180;

// the viewer's shared Maker settings (editor.maker.settings / set / "maker:settings"), under this module's names
function sharedSettings(editor, M) {
  const NAMES = { step: "gridStep", vstep: "vStep", fade: "gridFade" };
  const from = (b) => ({ magnets: !!b.magnets, gridSnap: !!b.gridSnap, gridVisible: !!b.gridVisible, step: b.gridStep, vstep: b.vStep, fade: b.gridFade, turn: b.turn, turnStep: b.turnStep || 0 });
  const st = {
    get value() { return from(M.settings); },
    set(patch) { const o = {}; for (const [k, v] of Object.entries(patch)) o[NAMES[k] || k] = v; M.set(o); return st.value; },
    on(fn) { return editor.on("maker:settings", () => fn(st.value)); },
  };
  return st;
}

function randomGhostHash() {
  const b = new Uint8Array(7);
  crypto.getRandomValues(b);
  return "0x7e" + [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

export function installSnap(editor, changes, tools, opts = {}) {
  const three = editor.scene.three, canvas = three.canvas;
  const M = editor.maker && typeof editor.maker.set === "function" && editor.maker.settings ? editor.maker : null;   // (the viewer's Maker mode)
  const settings = opts.settings || (M ? sharedSettings(editor, M) : settingsStore({ remember: opts.remember !== false }));
  const tellB = (fn, ...a) => { if (M && typeof M[fn] === "function") { try { M[fn](...a); } catch (e) { console.error(`editor: editor.maker.${fn}`, e); } } };
  const S = () => settings.value;
  const fine = () => !!(changes.input && changes.input.held("precise"));   // (Shift held: precise)
  // (the default, MAKER.md 7 of 2026-11-12: magnets and grid snap start off; once per browser, then the toggles
  // on screen remember what you chose)
  if (M && opts.remember !== false) { try { if (!localStorage.getItem("oot-editor:snapsOff")) { localStorage.setItem("oot-editor:snapsOff", "1"); M.set({ magnets: false, gridSnap: false }); } } catch (e) { /* ignore */ } }
  // (magnets removed, a design decision, 2026-11-16: the Maker has no Magnets button and no M key, and they are off in every editor, whatever a browser
  // remembered; the pull itself stays in this file, unused, for a piece that may want it back)
  if (M) { try { M.set({ magnets: false }); } catch (e) { /* ignore */ } }
  // Follow ground (MAKER.md 7): a grabbed piece dragged sits on the ground under it; on by default, its own
  // toggle on the toolbar, remembered per browser (grab.js reads snap.followGround.on)
  const FOLLOW_KEY = "oot-editor:followGround";
  const followGround = (() => {
    let on = true;
    if (opts.remember !== false) { try { const v = localStorage.getItem(FOLLOW_KEY); if (v !== null) on = v === "1"; } catch (e) { /* ignore */ } }
    return {
      get on() { return on; },
      set(v) { on = !!v; if (opts.remember !== false) { try { localStorage.setItem(FOLLOW_KEY, on ? "1" : "0"); } catch (e) { /* ignore */ } } paintBar(); return on; },
    };
  })();
  const toast = (t, l = "info", o) => editor.ui.toast(t, l, o);
  // where an enemy can go (MAKER 23, needs.js): a wall, a ceiling, water, sand; a spot that can't take it says why
  const needs = installNeeds(editor, changes);
  changes.needs = needs;
  // the plain line while placing or dragging a piece that can't go where the mouse is (null: take it away)
  function sayNeed(st, why) {
    if (!why) { if (st.needPill) { st.needPill(); st.needPill = null; } return; }
    if (st.needPill) st.needPill.set(why);
    else st.needPill = modePill(changes, why, [], { cls: "warn" });
  }
  const isWaterHash = (h) => { const o = h && editor.objects.get(h); return !!o && (WATER_TYPE.test(String(o.type)) || !!(kitByType.get(o.type) || {}).water); };

  // ---- the kit ----------------------------------------------------------------------------------------------------
  let kitP = null, kitByType = new Map(), kitById = new Map();
  function kit() {
    if (!kitP) {
      kitP = (M && M.loadKit ? M.loadKit() : editor.api.get("/api/kit")).then((k) => {
        const pieces = [...((k && k.pieces) || [])];
        if (!pieces.some((p) => p.water || p.type === WATER.type)) pieces.push(WATER);   // (until the server's Water piece: water.js)
        const own = pieces.filter((p) => !p.mine);
        // (a captured piece, My pieces: by its id only; its anchor's type is a plain piece of the game, not the room)
        // (several pieces of one type: the first, the plain one, as the names below; a Small Chest was found as the
        // Key Chest, the last of Obj_TBox_A_01, and read as not tried in the game)
        // (a People tile is not found by type: one of the game's own characters standing in an area is not a kit piece)
        // (nor the Link Spot: its type is the game's DestinationAnchor, every camera point and anchor of the game; it is told by its add's `spot`, changes.js SPOT)
        // (nor a Game Scene tile (kit/scene.json, 2026-11-17): the game's own rocks, walls and ground stay the game's, locked and unnamed, as before
        // there was a tile for every type; a scene tile is found by its id)
        kitByType = new Map(own.filter((p) => !p.character && !p.spot && !p.scene).reverse().map((p) => [p.type, p]));
        kitById = new Map(pieces.map((p) => [p.id, p]));
        // (the ledger says "Added Pot", as the palette did; several pieces of one type: the first, the plain one, names it)
        setTypeNames(own.filter((p) => !p.spot && !p.scene).reverse().map((p) => [p.type, p.name]), { kit: true });
        indexDirty = true;
        if (typeof boxesFrame === "function") boxesFrame();
        return k;
      }).catch((e) => { kitP = null; throw e; });
    }
    return kitP;
  }
  kit().catch(() => {});   // (magnets on pieces already in the view need it; a failure is retried on the next pick)
  // (a solid room piece may come back from the build as its clone, <type>_MkS: the same kit piece, the same size)
  const pieceOfType = (t) => kitByType.get(t) || kitByType.get(baseType(t)) || null;
  const pieceOf = (x) => (typeof x === "string" ? kitById.get(x) || pieceOfType(x) : x);
  changes.kitPieceOf = pieceOf;   // (editor.changes finds a piece's companions with it)
  // every kit piece of a type (several pieces can share one, e.g. a pillar and the merged pillar built on it)
  changes.kitPiecesOfType = (t) => [...kitById.values()].filter((p) => !p.scene && (p.type === t || p.type === baseType(t)));

  // The kit pieces in the view, in a spatial hash (8 m cells): rebuilt only after the objects change, never per move.
  // others() then looks at the few cells around the point, not at every object.
  const index = new SpatialHash(8);
  let indexDirty = true;
  function reindex() {
    index.clear();
    if (kitByType.size) {
      for (const o of editor.objects.all()) {
        const piece = pieceOfType(o.type);
        if (!piece || !o.p || !o.r || o.ghost) continue;
        index.add(o.p, { key: o.hash, piece, at: { p: o.p, r: o.r, s: o.s } });   // (tilted too: its faces as they lie)
      }
    }
    indexDirty = false;
  }
  function others(p, exclude) {
    if (indexDirty) reindex();
    return index.near(p, NEAR).filter((o) => !exclude.has(o.key) && Math.hypot(o.at.p[0] - p[0], o.at.p[2] - p[2]) <= NEAR);
  }
  const camDist = (p) => three.camera.position.distanceTo(new THREE.Vector3(...p));

  // ---- the joining magnets: two rings and a line between them -------------------------------------------------------
  // Drawn over everything, a fixed size on screen whatever the distance and the view's size (RING_PX: the bright ring's
  // radius, 11 px): a bright ring on a dark rim on the point it joins (with a dot), the same on the piece's own point,
  // and a line about 3.5 px wide on a dark rim between them while they are apart. (A GL line is one pixel wide whatever is
  // asked: the line is a thin cylinder.)
  const GOLD = 0xffd166, RIM = 0x1b1b1b;
  const mat = (color, opacity) => new THREE.MeshBasicMaterial({ color, depthTest: false, depthWrite: false, transparent: true, opacity, side: THREE.DoubleSide });
  const rimMat = mat(RIM, 0.75), goldMat = mat(GOLD, 1);
  const rimGeo = new THREE.RingGeometry(0.55, 1.2, 32), ringGeo = new THREE.RingGeometry(0.7, 1.02, 32), dotGeo = new THREE.CircleGeometry(0.28, 20);
  const stickGeo = new THREE.CylinderGeometry(1, 1, 1, 10, 1, true);
  const marks = new THREE.Group();
  marks.name = "tool magnets";
  const part = (geo, m, order, name) => { const x = new THREE.Mesh(geo, m); x.renderOrder = order; x.frustumCulled = false; x.name = name; marks.add(x); return x; };
  const lineRim = part(stickGeo, rimMat, 20, "line rim"), line = part(stickGeo, goldMat, 21, "line");
  const rims = [part(rimGeo, rimMat, 22, "target rim"), part(rimGeo, rimMat, 22, "piece rim")];
  const rings = [part(ringGeo, goldMat, 23, "target ring"), part(ringGeo, goldMat, 23, "piece ring")];
  const dot = part(dotGeo, goldMat, 23, "target dot");
  const UP = new THREE.Vector3(0, 1, 0), A = new THREE.Vector3(), B = new THREE.Vector3();
  const RING_PX = 11;
  // metres per screen pixel at distance d
  const perPixel = (d) => {
    const cam = three.camera, hPx = canvas.clientHeight || canvas.height || 600;
    return cam.isPerspectiveCamera ? 2 * d * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2) / hPx : (cam.top - cam.bottom) / (cam.zoom || 1) / hPx;
  };
  // (a new join tells the viewer, for its flash and click: editor.maker.snapped(p, "magnet") → "maker:snap {p, kind}".
  // Once when a join is made, never again while it holds: a join that breaks and comes back within JOIN_GAP ms, or
  // flips between two near points as the mouse moves, does not tell again; and never more than once per JOIN_GAP.)
  const JOIN_GAP = 250, stats = { told: 0, held: 0 };   // (stats: for tests, how often a join told the viewer or was held back)
  let joined = null, lastTold = { key: null, t: -Infinity }, brokeAt = -Infinity;
  const joinKey = (mag) => (mag && Array.isArray(mag.target) ? mag.target.map((v) => (Math.round(v * 50) / 50).toFixed(2)).join() : null);
  function showJoin(mag) {
    const key = joinKey(mag), now = performance.now();
    if (key && key !== joined) {
      const back = key === lastTold.key && now - brokeAt < JOIN_GAP;   // (the same join, broken only for a moment)
      if (!back && now - lastTold.t >= JOIN_GAP) { lastTold = { key, t: now }; tellB("snapped", mag.target.slice(), "magnet"); stats.told++; }
      else stats.held++;
    }
    if (!key && joined) brokeAt = now;
    joined = key;
    if (!mag) { if (marks.parent) three.scene.remove(marks); return; }
    if (!marks.parent) three.scene.add(marks);
    const k = Math.max(0.02, RING_PX * perPixel(camDist(mag.target)));
    A.set(...mag.target); B.set(...mag.from);
    const q = three.camera.quaternion;
    for (const [m, at] of [[rims[0], A], [rings[0], A], [dot, A], [rims[1], B], [rings[1], B]]) { m.position.copy(at); m.quaternion.copy(q); m.scale.setScalar(k); }
    const len = A.distanceTo(B), apart = len > k * 0.8;
    for (const [m, r] of [[lineRim, 0.32], [line, 0.16]]) {
      m.visible = apart;
      if (!apart) continue;
      m.position.copy(A).add(B).multiplyScalar(0.5);
      m.quaternion.setFromUnitVectors(UP, B.clone().sub(A).normalize());
      m.scale.set(k * r, len, k * r);
    }
    rims[1].visible = rings[1].visible = apart;   // (joined: one ring, the piece's point is on it)
    marks.updateMatrixWorld(true);
  }
  // The points the piece could join, faintly, on the few pieces nearest it (corners, edge midpoints, face middles):
  // small dots a fixed size on screen, over everything. Rebuilt only when that set of pieces changes.
  const DOTS = 8, DOT_PX = 6;
  const dots = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({ color: 0xfff1c4, size: DOT_PX, sizeAttenuation: false,
    transparent: true, opacity: 0.5, depthTest: false, depthWrite: false }));
  dots.name = "tool magnet points";
  dots.renderOrder = 19;
  dots.frustumCulled = false;
  let dotsSig = "";
  function showDots(piece, p, exclude) {
    if (!piece || !p || !S().magnets) { if (dots.parent) three.scene.remove(dots); dotsSig = ""; return; }
    const near = others(p, exclude || new Set()).filter((o) => magnetic(o.piece)).map((o) => [o, Math.hypot(o.at.p[0] - p[0], o.at.p[1] - p[1], o.at.p[2] - p[2])])
      .sort((a, b) => a[1] - b[1]).slice(0, DOTS).map((x) => x[0]);
    const sig = near.map((o) => `${o.key}@${o.at.p.join()}/${(o.at.r || []).join()}`).join("|");
    if (sig !== dotsSig) {
      dotsSig = sig;
      const xyz = [];
      for (const o of near) for (const q of pointsOf(o.piece, o.at)) xyz.push(q[0], q[1], q[2]);
      dots.geometry.dispose();
      dots.geometry = new THREE.BufferGeometry();
      dots.geometry.setAttribute("position", new THREE.Float32BufferAttribute(xyz, 3));
    }
    if (!dots.parent && dotsSig) three.scene.add(dots);
    else if (dots.parent && !dotsSig) three.scene.remove(dots);
  }

  // ---- the grid ---------------------------------------------------------------------------------------------------
  const grid = gridLayer(three.scene);
  let work = null, overView = false;
  function paintGrid() {
    const active = !!(placing || (tools && tools.dragging));
    const on = S().gridVisible && !!work && (active || overView);
    grid.show(on);
    if (on) grid.update(work, S());
  }
  function setWork(p) { work = p ? p.slice() : work; paintGrid(); }
  // Hovering with the grid shown: each frame, where the mouse ray meets the plane at the working height (no ground
  // pick: that is the costly part); one ground pick 150 ms after the mouse stops sets the height again.
  const ray = new THREE.Raycaster(), plane = new THREE.Plane(), ndc = new THREE.Vector2(), hit = new THREE.Vector3();
  function planePoint(x, y, h) {
    const r = canvas.getBoundingClientRect();
    ndc.set((x - r.left) / r.width * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, three.camera);
    plane.set(new THREE.Vector3(0, 1, 0), -h);
    return ray.ray.intersectPlane(plane, hit) ? [hit.x, hit.y, hit.z] : null;
  }
  const hoverFrame = perFrame((x, y) => {
    const p = work ? planePoint(x, y, work[1]) : null;
    if (p) setWork(S().gridSnap ? snapToGrid(p, S()) : p);
    clearTimeout(settle);
    settle = setTimeout(() => {
      const g = editor.scene.groundAt(x, y);
      if (g && !placing && !(tools && tools.dragging)) setWork(S().gridSnap ? snapToGrid(g.point, S()) : g.point);
    }, work ? 150 : 0);
  });
  let settle = 0;
  const hoverMove = (e) => {
    overView = true;
    if (!S().gridVisible || placing || (tools && tools.dragging)) return;
    hoverFrame(e.clientX, e.clientY);
  };
  const hoverLeave = () => { overView = false; hoverFrame.cancel(); clearTimeout(settle); paintGrid(); };
  canvas.addEventListener("pointermove", hoverMove);
  canvas.addEventListener("pointerleave", hoverLeave);

  // ---- size boxes: kit pieces the view has no shape for (boxes.js) ----------------------------------------------------
  // The placing ghost is a dashed box of the piece's size until the viewer draws its real shape; a placed piece with no drawn
  // shape keeps a dashed outline and is picked by its box, so it can always be seen, lined up, selected and moved.
  const ghostLayer = boxLayer(three.scene, { fill: 0.12, onTop: true, name: "tool placing box" });
  const placedLayer = boxLayer(three.scene, { name: "tool undrawn pieces" });
  const objMatrix = (o) => {
    const m = editor.scene.matrixOf ? editor.scene.matrixOf(o) : null;
    if (m && m.isMatrix4) return m.clone();
    const r = o.r || [0, 0, 0];
    return new THREE.Matrix4().compose(new THREE.Vector3(...o.p), new THREE.Quaternion().setFromEuler(new THREE.Euler(r[0], r[1], r[2], "ZYX")), new THREE.Vector3(...(o.s || [1, 1, 1])));
  };
  let boxItems = [], boxSig = "";
  function refreshBoxes() {
    const items = [];
    if (kitByType.size) {
      const shaped = shapedHashes(three.scene);
      for (const o of editor.objects.all()) {
        if (o.ghost || (placing && o.hash === placing.ghost) || !o.p || shaped.has(o.hash)) continue;
        const piece = pieceOfType(o.type);
        if (!piece || editor.objects.original(o.hash)) continue;   // (placed in this editor only: the game's own are drawn)
        items.push({ hash: o.hash, matrix: objMatrix(o), ...boxOf(piece) });
      }
    }
    const sig = items.map((it) => it.hash + it.matrix.elements.map((v) => v.toFixed(3)).join(",")).join("|");
    boxItems = items;
    if (sig !== boxSig) { boxSig = sig; placedLayer.set(items); }
  }
  const boxesFrame = perFrame(refreshBoxes);
  // (shapes arrive with no event: look again now and then, only while a piece is waiting for one)
  const boxPoll = setInterval(() => { if (boxItems.length) refreshBoxes(); }, 700);
  function paintGhostBox(st) {
    if (!st) { ghostLayer.set([]); return; }
    if (!st.drawn) {
      const now = performance.now();
      if (now - (st.checkAt || 0) > 150) { st.checkAt = now; st.drawn = shapedHashes(three.scene).has(st.ghost); }
    }
    if (st.drawn || !st.at || !st.shown) { ghostLayer.set([]); return; }
    const m = placeMatrix(st.at.p, st.at.r);
    if (st.s) m.multiply(new THREE.Matrix4().makeScale(...st.s));   // (a Trigger Box: at its own size)
    ghostLayer.set([{ hash: st.ghost, matrix: m, ...boxOf(st.piece) }]);
  }
  function rayAt(x, y) {
    const r = canvas.getBoundingClientRect();
    ndc.set((x - r.left) / r.width * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, three.camera);
    return ray.ray.clone();
  }
  // the undrawn placed piece under the mouse, by its box, unless terrain or a real shape is in front: {hash, distance}
  function boxAt(x, y) {
    if (!boxItems.length) return null;
    const hit = rayBoxes(rayAt(x, y), boxItems);
    if (!hit) return null;
    const g = editor.scene.groundAt(x, y, [hit.hash]);
    if (g && g.hash !== hit.hash && three.camera.position.distanceTo(new THREE.Vector3(...g.point)) < hit.distance - 0.05) return null;
    return hit;
  }
  // a click in the view (after the viewer's own pick, which cannot see what it did not draw): the box selects the piece
  let boxDown = null;
  const boxMd = (e) => { boxDown = e.button === 0 ? { x: e.clientX, y: e.clientY } : null; };
  const boxMu = (e) => {
    const d = boxDown;
    boxDown = null;
    if (!d || e.button !== 0 || e.target !== canvas || placing || (editor.state.mode || "view") !== "view") return;
    if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) >= 4) return;
    const hit = boxAt(e.clientX, e.clientY);
    if (!hit) return;
    const sel = editor.selection ? editor.selection() : [];
    if (sel.includes(hit.hash)) return;
    if (sel.length === 1) {   // (the viewer picked something: keep it when it is the nearer, roughly by its middle)
      const o = editor.objects.get(sel[0]);
      if (o && o.p && three.camera.position.distanceTo(new THREE.Vector3(...o.p)) < hit.distance) return;
    }
    editor.select([hit.hash]);
  };
  canvas.addEventListener("mousedown", boxMd);
  addEventListener("mouseup", boxMu);

  // the mouse ray for magnets (a top is stood on where the ray meets it): x, y client coordinates; ground: the ground
  // point under the mouse (nothing on a top beyond it counts); grab: the drag's grab offset [dx, dz]
  function magnetRay(x, y, ground, grab) {
    if (x === undefined || y === undefined) return null;
    const r = rayAt(x, y);
    // (a ground point off this ray: the view's pick and the camera disagree; no ray then)
    if (ground && r.distanceSqToPoint(new THREE.Vector3(...ground)) > 0.25) return null;
    return { origin: r.origin.toArray(), dir: r.direction.toArray(), ground: ground ? r.origin.distanceTo(new THREE.Vector3(...ground)) : Infinity, offset: grab || [0, 0] };
  }
  // the kit piece (of near) whose box the mouse ray (magnetRay()) meets first, before the ground: {o, ny: the up part of
  // the normal of the face it meets there} or null
  const rayPieces = (r, near) => {
    const items = near.filter((o) => magnetic(o.piece)).map((o) => ({ hash: o.key, o, ...boxOf(o.piece),
      matrix: new THREE.Matrix4().compose(new THREE.Vector3(...o.at.p), new THREE.Quaternion().setFromEuler(new THREE.Euler(...(o.at.r || [0, 0, 0]), "ZYX")), new THREE.Vector3(...(o.at.s || [1, 1, 1]))) }));
    if (!items.length) return null;
    const R3 = new THREE.Ray(new THREE.Vector3(...r.origin), new THREE.Vector3(...r.dir));
    const h = rayBoxes(R3, items);
    if (!h || h.distance > r.ground + 0.05) return null;
    const it = items.find((x) => x.hash === h.hash);
    const L = new THREE.Vector3(...h.point).applyMatrix4(it.matrix.clone().invert());
    // (the face it meets: the box side the local point lies on; its normal in the world)
    let best = null;
    for (let i = 0; i < 3; i++) for (const [v, sg] of [[it.lo[i], -1], [it.hi[i], 1]]) {
      const d = Math.abs(L.getComponent(i) - v);
      if (!best || d < best.d) best = { d, i, sg };
    }
    const n = new THREE.Vector3().setComponent(best.i, best.sg).transformDirection(it.matrix);
    return { o: it.o, ny: n.y, point: h.point };
  };
  // where a piece goes for a ground point: magnets, else the grid. {p, r (Euler), yaw, mag}
  // rot: its rotation (Euler) without magnets; on, normal: the piece the mouse is on and the face's normal there (on a
  // kit piece's side: it stands on that piece's floor; on its top: its top wins over its sides); ray: magnetRay()
  // (no door to door join for Full Rooms: removed as it barely worked, a design decision, 2026-11-24; tasks/atlas/areas/tiles.md)
  function resolve(piece, point, rot, { alt = false, fine = false, exclude = new Set(), prev = null, prefer = null, on = null, normal = null, ray = null, s = null } = {}) {
    let p = point.slice(), mag = null;
    const gstep = fine ? S().step / 4 : S().step;   // (Shift, precise: quarter steps)
    if (!alt && S().magnets && piece) {
      const near = others(p, exclude);
      let hit = on && near.find((o) => o.key === on), ny = normal ? normal[1] : 1, q = p;
      if (!hit && ray) {   // (a piece not drawn, or not picked by the ground: its box, where the mouse ray meets it first)
        const bh = rayPieces(ray, near);
        if (bh) { hit = bh.o; ny = bh.ny; const off = ray.offset || [0, 0]; q = [bh.point[0] + off[0], bh.point[1], bh.point[2] + off[1]]; }
      }
      mag = solve(piece, s ? { p: q, r: rot, s } : { p: q, r: rot }, near, { pull: pullFor(camDist(p), piece), turn: piece.turn || S().turn, prev, prefer, ray,
        step: S().gridSnap ? gstep : 0, onSide: hit && Math.abs(ny) < 0.5 ? hit.key : null, over: hit && ny > 0.7 ? hit.key : null });
    }
    if (mag) return { p: mag.p.map((v) => round(v)), r: mag.r.map((v) => round(v, 1e6)), yaw: mag.yaw, mag };
    if (!alt && S().gridSnap) {   // (a room tile lands on its own tile grid when that is coarser than the step; the height
      const step = fine ? gstep : Math.max(S().step, (piece && piece.grid) || 0);   //  stays the ground's under the mouse: no second pick)
      p = snapToGrid(p, { ...S(), step });
    }
    return { p: p.map((v) => round(v)), r: rot.slice(), yaw: rot[1], mag: null };
  }

  // ---- placing ----------------------------------------------------------------------------------------------------
  let placing = null;   // {piece, yaw, ghost, shown, at: {p, yaw}, mag, pill, click: bool, x, y}
  function begin(piece, { click }) {
    if (changes.readOnly) { toast(`Read only: ${changes.readOnly}`, "warn"); return null; }
    if (placing && placing.piece.id === piece.id && (placing.click || !click)) return placing;
    const keepYaw = placing && placing.piece.id === piece.id ? placing.yaw : 0;
    cancel();
    // (a Full Room: its parts first, edit/fullrooms.js; then the room held is a copy with them, the kit's own piece being frozen)
    if (needsParts(piece)) { const full = filled(piece); if (!full) { awaitParts(piece, click); return null; } piece = full; }
    // (one thing at a time: placing ends link mode and path mode)
    if (changes.chestLinks && changes.chestLinks.linking) changes.chestLinks.stop(true);
    if (changes.rails && changes.rails.editing) changes.rails.cancel(true);
    // (picking a piece to place lets go of a held one, a design decision, 2026-11-17): a held piece is put
    // down where it is first, so only one thing is ever in hand
    if (changes.grab && changes.grab.grabbed) changes.grab.release(true);
    placing = { piece, yaw: keepYaw, ghost: randomGhostHash(), shown: false, at: null, mag: null, click,
      dy: placingDepth(piece),   // (water: its surface that far above the ground, MAKER 19)
      s: cubeScaleOf(piece) || defaultScale(piece) };  // (a Logic Box: a cube of adult Link's height, logicbox.js; else the kit's own size, area.default)
    placing.reach = reachFor(piece.bounds || piece.size, placing.s);   // (a big piece is held from further back: reach.js SIZE_REACH)
    // (a merged piece: one more ghost per part, where it will stand; a big captured room: its first GHOST_PARTS and
    // its box)
    placing.parts = Array.isArray(piece.parts) && changes.partSpecs ? piece.parts.slice(0, GHOST_PARTS).map(() => randomGhostHash()) : [];
    placing.ghosts = [placing.ghost, ...placing.parts];
    // (no shape for this type in the view yet: the dashed box stands in until the viewer draws one)
    placing.drawn = typeShaped(three.scene, piece.type);
    const st0 = placing;
    if (!placing.drawn) st0.poll = setInterval(() => { if (placing !== st0 || st0.drawn) { clearInterval(st0.poll); return; } st0.checkAt = 0; paintGhostBox(st0); }, 250);
    if (click) {
      // (Maker: short, the rest in its tooltip, and it keeps placing (MAKER 32 item 14); the advanced editor:
      // everything, Shift keeps placing)
      const short = !!(M && M.active);
      placing.keep = short;
      placing.pill = modePill(changes, short ? keepSay(piece, false) : `Placing ${piece.name || piece.type} · double-click to place`, [{ label: "Stop (Esc)", onclick: () => cancel() }]);
      if (short) placing.pill.el.title = `Esc or right-click stops`;
      editor.setMode("place");
    }
    const types = [...new Set([piece.type, ...(placing.parts.length ? piece.parts.map((q) => q.type) : [])])];
    const all = editor.objects.all();
    if (types.some((t) => !all.some((o) => o.type === t)) && editor.scene.ensureModels) {
      placing.models = editor.scene.ensureModels(types).catch(() => {});
    }
    return placing;
  }
  // (a Full Room picked before its parts have come: they are asked for once; a click-pick starts when they come, if that room is still the one
  // picked (a pick of something else, Esc or a drag let go in the meantime: not). A palette drag starts at its next move after.)
  let waiting = null;
  function awaitParts(piece, click) {
    if (waiting === piece.id) return;
    waiting = piece.id;
    withParts(piece).then(() => {
      if (waiting !== piece.id) return;
      waiting = null;
      if (click && (!M || !M.held || M.held.id === piece.id)) begin(piece, { click: true });
    }).catch((e) => {
      if (waiting === piece.id) waiting = null;
      toast(`The ${piece.name || "room"} could not be loaded: ${e.message}`, "error");
    });
  }
  // the Maker's bar while click-placing: what a double-click does, and how to stop (MAKER 32 item 14)
  function keepSay(piece, again) {
    return `Placing ${piece.name || piece.type} · ${again ? "click to place another" : "double-click to place"}`;
  }
  // (once: the snap moving the ghost never starts another follow inside this one)
  const follow = once(function follow(x, y, alt) {
    if (followFrame.pending()) followFrame.cancel();   // (a newer follow than the one waiting for its frame: that one is stale)
    const st = placing;
    if (!st) return null;
    st.x = x; st.y = y; st.alt = alt;
    const g = reachOf(editor).ground(x, y, st.ghosts, st.reach);   // (within 30 m, more for a big piece, never below the height map: MAKER 17)
    if (!g) return st.at;   // (no ground: it stays where it was)
    const r = resolve(st.piece, g.point, [0, st.yaw, 0], { alt, fine: fine(), exclude: new Set(st.ghosts), prev: st.mag, prefer: st.last, on: g.hash || null, normal: g.normal || null, ray: magnetRay(x, y, g.point), s: st.s });
    // (an enemy that needs a wall, a ceiling, water or sand: only where it can go; elsewhere it stays and says why)
    const nd = needs.spot(st.piece, { x, y, g, ignore: st.ghosts, yaw: st.yaw });
    st.bad = nd && !nd.ok ? nd.why : null;
    sayNeed(st, st.bad);
    if (st.bad) return st.at;
    if (nd) { r.p = nd.p; r.r = nd.r; r.mag = null; }
    // (a piece the kit says stands on the floor, its origin at its centre: its bottom on the ground, not its middle)
    if (!r.mag && !nd && floorAnchored(st.piece)) r.p[1] = round(r.p[1] - bottomOf(st.piece) * (st.s ? st.s[1] : 1), 1e6);
    // (raised or lowered with the wheel; water's depth, except joined to other water: its surface height, MAKER 19)
    const onWater = st.piece.water && r.mag && r.mag.key && isWaterHash(String(r.mag.key).split("/")[0]);
    if (st.dy && !onWater && !nd) r.p[1] = round(r.p[1] + st.dy, 1e6);
    st.mag = r.mag;
    st.at = { p: r.p, r: r.r, yaw: r.yaw };
    const obj = { p: r.p, r: r.r };
    showDots(st.piece, r.p, new Set(st.ghosts));
    const partAt = st.parts.length ? changes.partSpecs({ ...st.piece, parts: st.piece.parts.slice(0, st.parts.length) }, r.p, r.r) : [];
    const own = changes.anchorOf ? changes.anchorOf(st.piece, r.r, r.p) : { r: r.r };   // (a captured piece: the anchor's own turn and size; a Full Room: its place, the room's middle at the cursor)
    obj.r = own.r.slice();
    if (own.p) obj.p = own.p;
    if (!st.shown) {
      st.shown = true;
      const lp = own.p || r.p;
      try {
        editor.scene.upsert({ hash: st.ghost, type: st.piece.type, p: lp, r: own.r.slice(), s: own.s || st.s || [1, 1, 1], label: `${st.piece.name || st.piece.type} (placing)`,
          raw: { Gyaml: st.piece.type, Translate: lp }, ghost: true });
        partAt.forEach((q, i) => editor.scene.upsert({ hash: st.parts[i], type: q.type, p: q.p, r: q.r, s: q.s || [1, 1, 1], label: `${st.piece.name || st.piece.type} (placing)`,
          raw: { Gyaml: q.type, Translate: q.p }, ghost: true }));
      } catch (e) { console.error("editor: ghost", e); }
    } else if (editor.scene.preview) {
      editor.scene.preview(st.ghost, obj);
      partAt.forEach((q, i) => editor.scene.preview(st.parts[i], { p: q.p, r: q.r }));
    }
    paintGhostBox(st);
    showJoin(r.mag);
    setWork(r.p);
    return st.at;
  }, "snap: placing follow");
  function hideGhost(st) {
    if (st && st.shown) { st.shown = false; for (const gh of st.ghosts) { try { editor.scene.remove(gh); } catch (e) { /* (already gone) */ } } }
    paintGhostBox(null);
    showJoin(null);
    showDots(null);
  }
  function cancel() {
    waiting = null;   // (a Full Room still loading: it does not start after all)
    const st = placing;
    if (!st) return;
    placing = null;
    if (st.poll) clearInterval(st.poll);
    if (typeof followFrame === "function") followFrame.cancel();
    hideGhost(st);
    if (st.pill) st.pill();
    sayNeed(st, null);
    if (st.click && editor.state.mode === "place") editor.setMode("view");
    if (st.click) tellB("done");
    paintGrid();
  }
  // place the piece where the ghost is; one undo step; keep: stay in placing
  function placeHere(keep) {
    if (followFrame.pending()) followFrame.flush();   // (a turn or a move still waiting for its frame: placed as last shown)
    const st = placing;
    if (st && st.bad) { toast(st.bad, "warn", { ms: 3000 }); return null; }   // (MAKER 23: not there; the line says the fix)
    if (!st || !st.at) { toast("No ground there.", "info", { ms: 2500 }); return null; }
    const piece = st.piece;
    const spec = { type: piece.type, p: st.at.p.slice(), r: st.at.r.map((v) => round(v, 1e6)) };
    if (st.s) spec.s = st.s.slice();   // (a Trigger Box: at the kit's own size)
    if (areaOf(piece)) spec.floorBox = true;   // (and marked so: the build puts its centre on the floor, server commit 0b4eea6)
    if (piece.walkBox === true) spec.walkBox = true;   // (a Walk Map Box: the build makes the walk map inside it and never places it, oot/navbake.py)
    if (piece.roomChange === true) spec.roomChange = true;   // (a Room Change box: its two halves set Link's room, never placed itself. oot/roomdoors.py)
    if (piece.cutBox === true) spec.cutBox = true;   // (a Cut Box: the build cuts what reaches into it and never places it, oot/cut.py)
    if (piece.cutBox === true && piece.cutShape) spec.cutShape = JSON.parse(JSON.stringify(piece.cutShape));   // (a door's Cut Box: its door's outline, through every layer)
    if (piece.oob === "safe" || piece.oob === "kill") spec.oob = piece.oob;   // (a Safe Box, a Kill Box: oot/bounds.py)
    if (piece.loadZone === true) spec.loadZone = {};   // (a Load Zone: where it leads is picked after, edit/loadzone.js)
    if (piece.lightZone === true) spec.lightZone = { look: "place/Default", full: 0.6 };   // (a Light Zone: the game's plain dungeon look until another is picked, edit/lightzone.js)
    if (piece.spot === "link") spec.spot = "link";   // (a Link Spot: where Teleport Link puts Link, changes.js SPOT)
    if (piece.warp === "corridor" || piece.warp === "door") spec.warp = { side: piece.warp, ...(piece.warp === "door" ? { part: "box" } : {}) };   // (a Warp Corridor's anchor, a Warp Door's box: edit/warp.js)
    // A kit piece is a clean copy: its own complete Dynamic block replaces the template's, so nothing the copied
    // placement carried comes along (a big chest copied from Kokiri Forest brought the Kokiri Sword's GetEventName).
    // (Until the server's rule in tasks\STATUS_A.md: every kit piece; the kit's blocks are meant to be complete.)
    spec.dynamic = JSON.parse(JSON.stringify(piece.dynamic || {}));
    spec.replace_dynamic = piece.replace !== false;
    // companions (kit version 2): each first, as its own clean add at the piece's matrix x its own place, turn and
    // scale; then the piece, linking to them (build.py resolves the change ids). One undo step for all of them.
    const comps = Array.isArray(piece.companions) ? piece.companions : [];
    let made = null, links = [], partFail = false;
    try { changes.gesture(`Add ${piece.name || piece.type}`, () => {
      // (a People tile: not a layout change but a character of the level, a copy of the game's with its own lines)
      if (piece.character) { made = changes.addCharacter ? changes.addCharacter({ base: piece.type, name: piece.name, p: spec.p, r: spec.r }) : null; return; }
      const RP = fromEuler(st.at.r);   // (the piece's rotation: a companion keeps its place and turn on a tilted piece too)
      for (const comp of comps) {
        const w = apply(RP, comp.p || [0, 0, 0]);
        const cs = { type: comp.type, p: [st.at.p[0] + w[0], st.at.p[1] + w[1], st.at.p[2] + w[2]].map((v) => round(v, 1e6)),
          r: toEuler(mul(RP, rotY(rad(comp.yaw || 0)))).map((v) => round(v, 1e6)), dynamic: JSON.parse(JSON.stringify(comp.dynamic || {})), replace_dynamic: true };
        if (comp.scale) cs.s = comp.scale.slice();
        const ch = changes.add(cs, { alone: true });
        if (!ch) throw new Error(`the ${comp.type} could not be added`);
        links.push({ to: ch, type: comp.link || "Reference" });
      }
      if (links.length) spec.links = links;
      // a merged piece (kit `parts`): the anchor is the piece itself, then each part where it belongs to it
      const parts = Array.isArray(piece.parts) && piece.parts.length && changes.partSpecs ? changes.partSpecs(piece, spec.p, spec.r) : [];
      if (parts.length) spec.group = true;
      if (piece.anchor && changes.anchorOf) Object.assign(spec, changes.anchorOf(piece, spec.r, spec.p));   // (a captured piece: the anchor as it was; a Full Room: where its middle is)
      made = changes.add(spec, { alone: true });
      if (made && parts.length && !changes.addParts(parts, made, {}, piece.anchor && piece.anchor.hash ? { [piece.anchor.hash]: made } : {}, piece.anchor && piece.anchor.links)) { partFail = true; throw new Error("a part could not be added"); }
      // (a Warp Corridor or a Warp Door: its number, and its warp boxes set to fire every time, in this same step. edit/warp.js)
      if (made && (piece.warp === "corridor" || piece.warp === "door") && changes.warps && !changes.warps.fill(made, piece)) { partFail = true; throw new Error("its warp could not be set up"); }
    }); } catch (e) { toast(`The ${piece.name || piece.type} was not placed: ${e.message}`, "error"); }
    if (partFail && made) { changes.undoLast(); return null; }   // (half a merged piece: the whole piece goes again, one step)
    if (!made) { if (links.length) changes.undoLast(); return null; }   // (half placed: its companions go again, one step)
    tellB("placed", piece, made);
    indexDirty = true;   // (a magnet target from now on, whether or not the viewer says the objects changed)
    if (!keep) {
      cancel();
      setTimeout(() => editor.select([made]), 0);   // (after this click: the viewer's own mouseup would select what is under it)
    } else {
      st.mag = null;   // (the new piece is a magnet target from now on, and the preferred one: a row grows from the last)
      st.last = made;
      // (no "click to place another": every piece is a double-click, the first and the rest; a design decision, 2026-11-17)
      if (st.x !== undefined) follow(st.x, st.y, st.alt);
    }
    return made;
  }
  // (wheel: the Alt+wheel, always small steps, WHEEL_DEG, Ctrl WHEEL_FINE, as for a held piece (grab.js), so a piece being placed
  // can be turned finely too, not 90 degrees a notch (a design decision, 2026-11-17). Q / E / R keep the piece's own step (90 for most), or the Turn step picked)
  function turn(sign, precise = fine(), wheel = false) {
    const st = placing;
    // (the piece's own step: the one placed, or the one dragged in the view; Shift, precise: 5 degrees)
    const dp = !st && tools && tools.draggedType ? pieceOfType(tools.draggedType) : null;
    const mine = S().turnStep;      // (the user's own Turn step, when one is picked: it rules over each piece's own)
    const step = rad(wheel ? wheelDeg({ precise, notch: wheel.notch }) : precise ? (mine && mine <= 5 ? 1 : 5) : mine || (st && st.piece.turn) || (dp && dp.turn) || S().turn);
    // (by the wheel, the piece is drawn turned on the next frame, not at once: a wheel sends many notches a frame and each follow is a full place,
    // ground, magnets and preview; a key's turn is drawn at once; turning by the wheel lagged before, 2026-11-17. The turn itself adds up)
    if (st) { st.yaw = ((st.yaw + sign * step) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI); st.mag = null; if (st.x !== undefined) (wheel ? followFrame : follow)(st.x, st.y, st.alt); return true; }
    if (tools && tools.turnGround) return tools.turnGround(sign * step);
    return false;
  }
  // the wheel (or PageUp / PageDown) while holding: up or down by the vertical step (Shift: a quarter of it)
  function vertical(sign, precise = fine(), wheel = false) {
    const step = (S().vstep || 0.25) / (precise ? 4 : 1);
    const st = placing;
    if (st) { st.dy = round(st.dy + sign * step, 1e6); if (st.x !== undefined) (wheel ? followFrame : follow)(st.x, st.y, st.alt); return true; }
    if (tools && tools.raiseGround) return tools.raiseGround(sign * step);
    return false;
  }

  // click-to-place on the canvas (MAKER 16): a double-click places (input.js's "pick"; Shift keeps placing; in the
  // Maker every double-click places another, MAKER 32 item 14); a single click or a left drag still turns the camera
  // (the viewer's look stops outside "view" mode, so the placer drives it through the "look" action); Esc or a right click
  // stops.
  let down = null;
  const pd = (e) => { if (placing && placing.click && e.button === 0) down = { x: e.clientX, y: e.clientY, id: e.pointerId, on: false }; };
  // (one follow per animation frame, however many moves arrive; the place itself follows at once)
  const followFrame = perFrame((x, y, alt) => follow(x, y, alt));
  const pm = (e) => { if (placing && placing.click) followFrame(e.clientX, e.clientY, keymap.holding("hNoSnap", e)); };   // (no snap: Ctrl held, input.js HOLDS)
  const lookMove = (e) => {
    if (!down || !placing || !placing.click) return;
    if (e.buttons === 0) { lookEnd(); return; }   // (its up went elsewhere)
    // (a left drag is not a click, so it places nothing; it no longer looks: the right button looks everywhere, camera.js, a design decision, 2026-11-17)
    if (!down.on && Math.hypot(e.clientX - down.x, e.clientY - down.y) >= 4) down.on = true;
  };
  const lookEnd = () => { down = null; };
  // (keep placing, MAKER 32 item 14: it stays picked; each piece after the first is a double-click too, never a plain click (a design
  // decision, 2026-11-17). st.again is never set now, so pu places nothing)
  const CLICK2_MS = 450, CLICK2_PX = 6;
  const pu = (e) => {
    if (e.button !== 0) return;
    const d = down, st = placing;
    lookEnd();
    if (!d || d.on || !st || !st.click || !st.again) return;
    const prev = st.lastClick;
    st.lastClick = { t: e.timeStamp, x: e.clientX, y: e.clientY };
    if (prev && e.timeStamp - prev.t < CLICK2_MS && Math.hypot(e.clientX - prev.x, e.clientY - prev.y) <= CLICK2_PX) return;
    follow(e.clientX, e.clientY, keymap.holding("hNoSnap", e));
    placeHere(true);
  };
  const placeAt = (d) => {
    if (!placing || !placing.click || d.x === undefined) return false;
    if (placing.again && d.source === "mouse") return true;   // (its two clicks have placed already)
    follow(d.x, d.y, !!d.free);
    placeHere(!!d.precise || !!placing.keep);
    return true;
  };
  // (no action layer: the browser's own double-click)
  const dblAlone = (e) => { if (!input && e.button === 0 && placeAt({ source: "mouse", x: e.clientX, y: e.clientY, free: keymap.holding("hNoSnap", e), precise: keymap.holding("hPrecise", e) })) e.preventDefault(); };
  // (a right click, not a drag, while click-placing: stop, and no menu; without the action layer, the browser's own)
  const ctxAlone = (e) => { if (!input && placing && placing.click) { e.preventDefault(); cancel(); } };
  canvas.addEventListener("contextmenu", ctxAlone);
  canvas.addEventListener("pointerdown", pd);
  canvas.addEventListener("pointermove", pm);
  canvas.addEventListener("dblclick", dblAlone);
  addEventListener("pointermove", lookMove);
  addEventListener("pointerup", pu);

  // an HTML5 drag from the palette (the piece is read at dragstart: dragover cannot read the data)
  let dragPiece = null;
  const dragstart = (e) => {
    const dt = e.dataTransfer;
    if (!dt || ![...dt.types].includes(DRAG_TYPE)) return;
    const raw = dt.getData(DRAG_TYPE);
    try { dragPiece = raw.trim().startsWith("{") ? JSON.parse(raw) : raw; } catch (x) { dragPiece = null; }
    if (typeof dragPiece === "string") kit().then(() => { if (typeof dragPiece === "string") dragPiece = pieceOf(dragPiece); }).catch(() => {});
  };
  const over = (e) => {
    if (!e.dataTransfer || ![...e.dataTransfer.types].includes(DRAG_TYPE)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    const piece = pieceOf(dragPiece);
    if (piece && piece.type) placer.drag(piece, { x: e.clientX, y: e.clientY, alt: keymap.holding("hNoSnap", e) });
  };
  const leave = (e) => { if (placing && !placing.click && e.target === canvas) { hideGhost(placing); paintGrid(); } };
  const drop = (e) => {
    if (!e.dataTransfer || ![...e.dataTransfer.types].includes(DRAG_TYPE)) return;
    e.preventDefault();
    let piece = pieceOf(dragPiece);
    if (!piece) { try { const raw = e.dataTransfer.getData(DRAG_TYPE); piece = pieceOf(raw.trim().startsWith("{") ? JSON.parse(raw) : raw); } catch (x) { piece = null; } }
    dragPiece = null;
    if (piece && piece.type) placer.drop(piece, { x: e.clientX, y: e.clientY, alt: keymap.holding("hNoSnap", e), shift: e.shiftKey });
  };
  const dragend = () => { dragPiece = null; if (placing && !placing.click) cancel(); };
  document.addEventListener("dragstart", dragstart);
  canvas.addEventListener("dragover", over);
  canvas.addEventListener("dragleave", leave);
  canvas.addEventListener("drop", drop);
  document.addEventListener("dragend", dragend);

  // ---- actions (input.js: editor.changes.input); each returns true when it took the action ------------------------------
  const holding = () => !!(placing || (tools && tools.dragging));
  const acts = {
    cancel: () => { if (!placing) return false; cancel(); return true; },
    turnLeft: (d) => holding() && turn(-1, !!d.precise),
    turnRight: (d) => holding() && turn(1, !!d.precise),
    // (the wheel spins what is being placed or dragged; Shift+wheel raises it: input.js)
    spinLeft: (d) => holding() && turn(-1, !!d.precise, d.source === "wheel" && d),   // (the wheel: d, its part of a notch)
    spinRight: (d) => holding() && turn(1, !!d.precise, d.source === "wheel" && d),
    // (the wheel while placing or dragging raises and lowers it, before the camera's step)
    raise: (d) => holding() && vertical(1, !!d.precise, d.source === "wheel"),
    lower: (d) => holding() && vertical(-1, !!d.precise, d.source === "wheel"),
    gridSnap: () => { settings.set({ gridSnap: !S().gridSnap }); toast(`Grid Snap ${S().gridSnap ? "on" : "off"} (G).`, "info", { ms: 1500 }); return true; },
    gridShow: () => { settings.set({ gridVisible: !S().gridVisible }); toast(`Grid ${S().gridVisible ? "shown" : "hidden"} (Shift+G).`, "info", { ms: 1500 }); return true; },
    magnets: () => { settings.set({ magnets: !S().magnets }); toast(`Magnets ${S().magnets ? "on" : "off"} (M).`, "info", { ms: 1500 }); return true; },
    followGround: () => { followGround.set(!followGround.on); toast(`Follow Ground ${followGround.on ? "on" : "off"} (T).`, "info", { ms: 1500 }); return true; },
  };
  const input = changes.input || null;
  const offActs = input ? Object.entries(acts).map(([a, fn]) => input.on(a, fn, { priority: 10 })) : [];
  // (a double-click while placing places: before grab.js (20) and the path editor (45) could take it)
  if (input) offActs.push(input.on("pick", (d) => placeAt(d), { priority: 50 }));
  // (a right click while click-placing stops it, before any menu: MAKER 32 item 14)
  if (input) offActs.push(input.on("menu", () => { if (!placing || !placing.click) return false; cancel(); return true; }, { priority: 60 }));
  // key(e): a key as the action layer would read it (kept for callers and tests without the layer)
  function key(e) {
    if (typing(e) || e.ctrlKey || e.metaKey) return false;
    const a = e.key === "Escape" ? "cancel" : e.code === "KeyR" ? (e.shiftKey ? "turnLeft" : "turnRight") : e.code === "KeyG" && !e.altKey ? (e.shiftKey ? "gridShow" : "gridSnap") : e.code === "KeyT" ? "followGround" : null;
    if (!a || (e.repeat && a !== "cancel") || acts[a]({}) !== true) return false;
    e.preventDefault();
    if (a === "cancel") e.stopImmediatePropagation();
    return true;
  }
  // (no action layer: the keys and the wheel directly)
  const keyAlone = (e) => { if (!input) key(e); };
  const wheel = (e) => {
    const dy = e.deltaY || (e.shiftKey ? e.deltaX : 0), c = !input && e.target === canvas && dy ? keymap.wheelCmd(e, ["mRotate", "mRaise"]) : null;
    if (c && acts[c.id === "mRaise" ? (dy < 0 ? "raise" : "lower") : (dy < 0 ? "spinLeft" : "spinRight")]({ source: "wheel", precise: c.precise, notch: wheelNotch(e) })) { e.preventDefault(); e.stopImmediatePropagation(); }
  };
  addEventListener("keydown", keyAlone, true);
  addEventListener("wheel", wheel, { capture: true, passive: false });

  // ---- a piece dragged in the view by the tools (ground drag): the same pull --------------------------------------------
  // drag: the tools' drag ({items, ignore, turn}); point: the ground point; normal: the face's normal under the mouse.
  // Returns {p, r?} for the pivot: r (Euler) when the piece's rotation changed (R, or a magnet turned it).
  let viewMag = null;
  const ground = once(function ground(drag, point, { alt = false, x, y, on = null, normal = null, ground: gp = null, grab = null } = {}) {
    const a = drag.items[0].a;
    const one = drag.items.length === 1;
    const piece = one ? pieceOfType(a.type) : null;
    const a0 = a.r || [0, 0, 0];
    const rot0 = drag.turn ? toEuler(mul(rotY(drag.turn), fromEuler(a0))) : a0.slice();   // (R turns it about the vertical)
    const r = resolve(piece, point, rot0, { alt, fine: fine(), exclude: new Set(drag.ignore || []), prev: viewMag, on, normal, ray: magnetRay(x, y, gp || point, grab) });
    viewMag = r.mag;
    showJoin(r.mag);
    if (piece) showDots(piece, r.p, new Set(drag.ignore || [])); else showDots(null);
    setWork(r.p);
    const it = one && boxItems.find((b) => b.hash === a.hash);
    if (it) { it.matrix = placeMatrix(r.p, r.r); boxSig = ""; placedLayer.set(boxItems); }   // (its box goes with it)
    const changed = one && r.r.some((v, i) => Math.abs(v - a0[i]) > 1e-9);
    return { p: r.p, r: changed ? r.r : undefined, yaw: changed ? r.yaw : undefined };
  }, "snap: drag");
  function dragEnded() { viewMag = null; showJoin(null); showDots(null); paintGrid(); boxesFrame(); }

  // ---- the Maker toolbar ------------------------------------------------------------------------------------------------
  // the toggles, for the viewer's toolbar (maker/toolbar.js dresses these buttons; MAKER.md 10): each button carries
  // data-tool, data-key and a title "Name: what it does (key)"; snap.toggles lists them with their action and state
  const TOGGLES = [
    { tool: "gridSnap", name: "Grid Snap", action: "gridSnap", get key() { return keymap.wordsOf("gridSnap"); }, what: "", get on() { return S().gridSnap; } },
    { tool: "follow", name: "Follow Ground", action: "followGround", get key() { return keymap.wordsOf("followGround"); }, what: "Objects sit on terrain", get on() { return followGround.on; } },
    { tool: "showGrid", name: "Show Grid", action: "gridShow", get key() { return keymap.wordsOf("gridShow"); }, what: "", get on() { return S().gridVisible; } },
  ];
  const flip = { magnets: () => settings.set({ magnets: !S().magnets }), gridSnap: () => settings.set({ gridSnap: !S().gridSnap }),
    followGround: () => followGround.set(!followGround.on), gridShow: () => settings.set({ gridVisible: !S().gridVisible }) };
  for (const t of TOGGLES) t.toggle = () => { flip[t.action](); return t.on; };   // (the button shows its state: no toast; the keys toast)
  const btn = (t) => h("button.oe-btn.oe-small", { type: "button", title: `${t.name}: ${t.what}`, "aria-label": t.name, "data-tool": t.tool, "data-keycmd": t.action, onclick: () => t.toggle() }, t.name);
  const [bSnap, bFollow, bShow] = TOGGLES.map(btn);
  const step = h("select.oe-input.oe-small", { title: "Grid step", "aria-label": "Grid step", onchange: (e) => settings.set({ step: +e.target.value }) },
    STEPS.map((v) => new Option(`${v} m`, String(v))));
  // (how far a turn goes: a design decision, 2026-11-15. "Each piece's own" is the way it was)
  const turnSel = h("select.oe-input.oe-small.oe-turnstep", { title: "Turn step", "aria-label": "Turn step", onchange: (e) => settings.set({ turnStep: +e.target.value }) },
    [0, 5, 10, 15, 30, 45, 90].map((v) => new Option(v ? `${v}°` : "Each object's own", String(v))));
  const fadeLabel = h("span.oe-muted");
  const fade = h("input", { type: "range", min: 4, max: 40, step: 1, title: "Grid fade range", "aria-label": "Grid fade range",
    oninput: (e) => settings.set({ fade: +e.target.value }) });
  const bar = h("div.oe-makerbar", { role: "toolbar", "aria-label": "Maker: grid" }, bSnap, bFollow, bShow, step, turnSel, h("label.oe-fade", "Fade ", fade, fadeLabel));
  function paintBar() {
    const s = S();
    for (const [b, on] of [[bSnap, s.gridSnap], [bFollow, followGround.on], [bShow, s.gridVisible]]) { b.classList.toggle("oe-on", on); b.setAttribute("aria-pressed", String(on)); }
    step.value = String(s.step);
    turnSel.value = String(s.turnStep || 0);
    fade.value = String(s.fade);
    fadeLabel.textContent = ` ${s.fade} m`;
  }
  const offBar = changes.mountSlot("view:maker", bar);   // (the status bar's left end; maker/toolbar.js dresses it)
  const offSettings = settings.on(() => { paintBar(); paintGrid(); if (placing && placing.x !== undefined) follow(placing.x, placing.y, placing.alt); });
  paintBar();

  const offs = [
    editor.on("layout:loaded", () => { cancel(); work = null; indexDirty = true; paintGrid(); boxesFrame(); }),
    editor.on("objects:changed", () => { indexDirty = true; boxesFrame(); }),
    editor.on("mode:changed", ({ mode }) => { if (mode !== "place" && placing && placing.click) cancel(); }),
  ];

  // ---- the placer ----------------------------------------------------------------------------------------------------
  const placer = {
    kit,
    pieceOf,
    pick(x) {
      const piece = pieceOf(x);
      if (!piece) { kit().then(() => { const p = pieceOf(x); if (p) placer.pick(p); else toast(`No kit object ${x}.`, "warn"); }).catch((e) => toast(`Could not load the kit: ${e.message}`, "error")); return false; }
      return !!begin(piece, { click: true });
    },
    // a palette drag: the ghost follows while over the view (inView false: hidden)
    drag(piece, { x, y, alt = false, inView = true } = {}) {
      piece = pieceOf(piece);
      if (!piece || !begin(piece, { click: false })) return null;
      if (!inView) { followFrame.cancel(); hideGhost(placing); paintGrid(); return null; }
      followFrame(x, y, alt);
      return placing.at;
    },
    async drop(piece, { x, y, alt = false } = {}) {
      piece = pieceOf(piece);
      if (needsParts(piece)) { try { piece = await withParts(piece); } catch (e) { toast(`The ${piece.name || "room"} could not be loaded: ${e.message}`, "error"); return null; } }
      if (!piece || !begin(piece, { click: false })) return null;
      if (placing.models) await placing.models;
      follow(x, y, alt);
      return placeHere(false);
    },
    cancel,
    // the kit again (a piece was just made: My pieces); the viewer's Maker kit reloads first when it can
    reloadKit() { kitP = null; return (M && M.loadKit ? M.loadKit(true) : Promise.resolve()).then(() => kit()); },
    get active() { return placing ? { piece: placing.piece, at: placing.at, joined: !!placing.mag, click: placing.click } : null; },
    _place: placeHere, _follow: follow,
  };
  let detach = null;
  if (editor.maker && typeof editor.maker.attach === "function") { try { detach = editor.maker.attach(placer); } catch (e) { console.error("editor: editor.maker.attach", e); } }

  return {
    get joinStats() { return { ...stats }; },
    settings, followGround, toggles: TOGGLES, placer, grid, key, ground, dragEnded, work: setWork, turn, bar, magnetsOf, worldMagnet,
    boxAt, boxes: { ghost: ghostLayer, placed: placedLayer, refresh: refreshBoxes, get items() { return boxItems; } },
    dispose() {
      cancel();
      if (typeof detach === "function") detach();
      for (const o of offs) o();
      offSettings(); offBar(); grid.dispose(); showJoin(null); showDots(null); dots.geometry.dispose(); dots.material.dispose();
      canvas.removeEventListener("pointermove", hoverMove); canvas.removeEventListener("pointerleave", hoverLeave);
      canvas.removeEventListener("pointerdown", pd); canvas.removeEventListener("pointermove", pm); removeEventListener("pointerup", pu);
      canvas.removeEventListener("dblclick", dblAlone); canvas.removeEventListener("contextmenu", ctxAlone); removeEventListener("pointermove", lookMove); lookEnd();
      document.removeEventListener("dragstart", dragstart); canvas.removeEventListener("dragover", over); canvas.removeEventListener("dragleave", leave);
      canvas.removeEventListener("drop", drop); document.removeEventListener("dragend", dragend);
      removeEventListener("wheel", wheel, { capture: true }); removeEventListener("keydown", keyAlone, true); for (const o of offActs) o();
      hoverFrame.cancel(); followFrame.cancel(); clearTimeout(settle);
      boxesFrame.cancel(); clearInterval(boxPoll); ghostLayer.dispose(); placedLayer.dispose();
      if (changes.kitPieceOf === pieceOf) { changes.kitPieceOf = null; changes.kitPiecesOfType = null; }
      canvas.removeEventListener("mousedown", boxMd); removeEventListener("mouseup", boxMu);
    },
  };
}

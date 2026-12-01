// Link mode and the link lines (MAKER.md 10, 11 and 15 C). The "When … then …" card (triggers.js) drives it:
//   pick(piece, {kind, many, can, links, prompt, empty, done, cancel}) lights every piece `can(x)` says yes to and
//   waits for clicks:
//   - every piece that can be picked pulses (a gold frame, a soft fill and a beacon above it, seen from afar); the rest of
//     the view dims a little; one short centred prompt ("Pick a switch!") with ✕ (and Done when several can be picked);
//   - pointing at a lit piece brightens it (it is found near the mouse, not only exactly under it); pointing at another
//     piece shows a tiny tooltip with `can(x)`'s reason (why, in plain words: "This gate needs a Floor Switch", "Already used by another chest here");
//   - a click (no drag) on a lit piece picks it: with one to pick, link mode ends at once and `done([x])` runs; with
//     several, a click picks or unpicks it (shown cyan), and Done or Enter ends with `done(links)`. Esc or ✕: `cancel()`.
//   - a double-click grabs nothing meanwhile; the click never selects. Everything fades in and out.
// The lines: while picking (link mode only), a cyan line joins the piece to each piece picked so far. The links come
// from `linksOf(piece)` (the card's backend: the document's trigger change). Outside link mode the saved links are
// the viewer's dashed wires (wires.js): a second, solid line from a selected piece read as a stray wire (a design decision, 2026-11-13).
//   installChestLinks(editor, changes, {canvas, scene, boxAt, hoveredHash, input, linksOf})
//     → {pick, stop, finish, get(piece) → {on, links}, linksOf(fn), linking, compatible, hot, picked, why(x), lines, fx, dispose}
import * as THREE from "three";
import { mountPrompt } from "./pill.js";
import { barMaterial, makeBar, placeBar, localBox, matrixOf } from "./outline.js";

export const typeOf = (a) => ((a && a.type) || "").replace(/_MkS$/, "");   // (a solid clone <type>_MkS is the same piece)
export const isChest = (a) => !!a && /^Obj_TBox_[A-Z]_\d/.test(typeOf(a));
export const isEnemy = (a) => !!a && /^Enemy_/.test(typeOf(a));
export const isTorch = (a) => !!a && /CandleStick/.test(typeOf(a));
export const isPlatform = (a) => !!a && /MoveFloor|ElevatorLift|ExtendingPlatform/.test(typeOf(a));
// (any case: the game spells some plates "Stepswitch", Obj_Stepswitch_A_03, the stone plate; Proving Ground s3)
export const isSwitchy = (a) => !!a && /switch/i.test(typeOf(a)) && !/shutter/i.test(typeOf(a));

const LOOK = {
  pulse: 0xffc83d, hot: 0xfff3b0, linked: 0x6ff3ff, line: 0x6ff3ff,
  dim: 0.3,        // how much the rest of the view darkens
  near: 26,        // px: a lit piece this near the mouse counts as under it
  beacon: 2.6,     // m above the piece
};

export function installChestLinks(editor, changes, { canvas, scene, boxAt = () => null, hoveredHash = () => null, input = changes.input, linksOf = null } = {}) {
  const obj = (h) => editor.objects.get(h);
  let source = linksOf || ((h) => { const t = changes.triggerOf ? changes.triggerOf(h) : null; return t ? t.on : []; });
  const placeOf = (h) => {
    const a = obj(h), c = changes.current ? changes.current(h) : null;
    return { p: (c && c.p) || a.p, r: (c && c.r) || a.r || [0, 0, 0], s: (c && c.s) || a.s || [1, 1, 1] };
  };
  // the pieces a piece waits for (the ones still there)
  function get(h) {
    let links = [];
    try { links = (source(h) || []).filter((x) => obj(x) && !(changes.isDeleted && changes.isDeleted(x))); } catch (e) { /* (none) */ }
    return { on: links.length > 0, links };
  }

  // ---- the lines: piece → what it waits for, in link mode only -------------------------------------------------------
  const lines = new THREE.Group();
  lines.name = "tool condition links";
  scene.add(lines);
  const lineMat = barMaterial(LOOK.line, 0.9);
  const centre = (h) => { const p = placeOf(h).p; return new THREE.Vector3(p[0], p[1] + 0.5, p[2]); };
  function paint() {
    const pairs = [];
    if (linking) for (const l of linking.links) pairs.push([linking.piece, l]);
    while (lines.children.length < pairs.length) lines.add(makeBar(lineMat, 3));
    lines.children.forEach((m, i) => { m.visible = i < pairs.length && !!obj(pairs[i][0]) && !!obj(pairs[i][1]); if (m.visible) placeBar(m, centre(pairs[i][0]), centre(pairs[i][1])); });
    lines.visible = pairs.length > 0;
  }

  // ---- the look of link mode: a dim over the view, a pulse on each lit piece ----------------------------------------
  const fx = new THREE.Group();
  fx.name = "tool link mode";
  scene.add(fx);
  let fade = 0, fadeTo = 0, last = 0, pulse = 0;
  const dimMat = new THREE.ShaderMaterial({
    uniforms: { a: { value: 0 } }, transparent: true, depthTest: false, depthWrite: false,
    vertexShader: "void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: "uniform float a; void main() { gl_FragColor = vec4(0.02, 0.03, 0.05, a); }",
  });
  const dim = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), dimMat);
  dim.frustumCulled = false;
  dim.renderOrder = 996;
  // (each frame, while link mode shows: the fade and the pulse move on)
  dim.onBeforeRender = () => {
    const now = performance.now(), dt = last ? Math.min(0.1, (now - last) / 1000) : 0;
    last = now;
    fade += (fadeTo - fade) * Math.min(1, dt * 9);
    if (Math.abs(fade - fadeTo) < 0.002) fade = fadeTo;
    pulse = 0.5 + 0.5 * Math.sin(now / 1000 * Math.PI * 2 * 0.9);
    dimMat.uniforms.a.value = LOOK.dim * fade;
    for (const m of marks) m.tick();
    if (fade === 0 && fadeTo === 0) { fx.visible = false; last = 0; clearMarks(); }
  };
  fx.add(dim);
  fx.visible = false;
  const marks = [];   // {hash, group, tick()}
  const fillGeo = new THREE.BoxGeometry(1, 1, 1);
  const EDGES = [[0, 1], [1, 3], [3, 2], [2, 0], [4, 5], [5, 7], [7, 6], [6, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
  function mark(h) {
    const state = () => (!linking ? "pulse" : linking.hot === h ? "hot" : linking.links.includes(h) ? "linked" : "pulse");
    const bar = barMaterial(LOOK.pulse, 1), fillMat = new THREE.MeshBasicMaterial({ color: LOOK.pulse, transparent: true, opacity: 0, depthTest: false, depthWrite: false });
    const g = new THREE.Group();
    const w = placeOf(h), M = matrixOf(w), [lo, hi] = localBox(editor, changes, obj(h));
    const px = () => { const s = state(); return s === "hot" ? 6 : s === "linked" ? 4 : 2.5 + 2.5 * pulse; };
    const corners = new Array(8).fill(0).map((_, i) => new THREE.Vector3(i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]).applyMatrix4(M));
    for (const [i, j] of EDGES) { const m = makeBar(bar, px); placeBar(m, corners[i], corners[j]); g.add(m); }
    // the beacon: a line straight up from the top, seen from far away
    const top = corners.reduce((a, c) => (c.y > a.y ? c : a), corners[0]).y, mid = new THREE.Vector3(w.p[0], 0, w.p[2]);
    const beacon = makeBar(bar, () => px() * 0.8);
    placeBar(beacon, new THREE.Vector3(mid.x, top + 0.15, mid.z), new THREE.Vector3(mid.x, top + LOOK.beacon, mid.z));
    g.add(beacon);
    const fill = new THREE.Mesh(fillGeo, fillMat);
    fill.matrixAutoUpdate = false;
    fill.matrix.copy(M).multiply(new THREE.Matrix4().compose(new THREE.Vector3((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2), new THREE.Quaternion(), new THREE.Vector3(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])));
    fill.renderOrder = 998;
    fill.frustumCulled = false;
    g.add(fill);
    fx.add(g);
    return {
      hash: h, group: g,
      tick() {
        const s = state();
        bar.color.setHex(s === "hot" ? LOOK.hot : s === "linked" ? LOOK.linked : LOOK.pulse);
        fillMat.color.setHex(bar.color.getHex());
        bar.opacity = fade * (s === "pulse" ? 0.6 + 0.4 * pulse : 1);
        fillMat.opacity = fade * (s === "hot" ? 0.32 : 0.1 + 0.12 * pulse);
      },
      dispose() { fx.remove(g); bar.dispose(); fillMat.dispose(); },
    };
  }
  function clearMarks() { while (marks.length) marks.pop().dispose(); }
  function paintMarks() {
    clearMarks();
    if (!linking) return;
    linking.compatible = editor.objects.all().map((a) => a.hash).filter((x) => pickable(x));
    for (const x of linking.compatible) marks.push(mark(x));
  }
  // can this piece be picked? (a picked one can: to unpick it)
  function pickable(x) {
    if (!linking || x === linking.piece || !obj(x) || (changes.isDeleted && changes.isDeleted(x))) return false;
    if (linking.links.includes(x)) return true;
    try { return linking.can(x) === true; } catch (e) { return false; }
  }
  // why a piece cannot be picked, in a few words (the tiny tooltip), or null
  function why(x) {
    if (!linking || !x || pickable(x)) return null;
    try { const r = linking.can(x); return typeof r === "string" && r ? r : null; } catch (e) { return null; }
  }

  // ---- the prompt and the tooltip (DOM over the view) ---------------------------------------------------------------
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const viewRect = () => canvas.getBoundingClientRect();
  const show = (e) => { void e.offsetWidth; e.classList.add("on"); };   // (laid out first, so the fade in runs)
  // (gone from the prompt bar after its fade)
  const hideAndDrop = (e, quick = false) => { if (!e) return; e.classList.remove("on"); e.classList.add("oe-leaving"); const off = e.oeOff || (() => e.remove()); if (quick) off(); else setTimeout(off, 220); };
  // (MAKER 16, MAKER 27 C6: the pick bar is the viewer's prompt bar, bottom middle; it places itself)
  function placePrompt() {}
  const tip = el("div", "oe-linktip");
  tip.setAttribute("role", "tooltip");
  function showTip(text, x, y) {
    if (!text) { tip.classList.remove("on"); return; }
    tip.textContent = text;
    if (!tip.isConnected) document.body.append(tip);
    Object.assign(tip.style, { left: `${x + 14}px`, top: `${y + 16}px` });
    tip.classList.add("on");
  }
  function paintPrompt() {
    if (!linking || !linking.prompt) return;
    const { text, count, done, place } = linking.promptParts;
    const n = linking.links.length, none = !linking.compatible.length;
    text.textContent = none ? (typeof linking.empty === "function" ? linking.empty() : linking.empty) : linking.text;
    count.textContent = `${n} picked`;
    count.hidden = none || !linking.many;   // (one to pick: the pick itself ends it)
    if (done) done.hidden = none;
    if (place) place.hidden = !none;   // (nothing to pick: the next step, one click away)
    placePrompt();
  }

  // ---- link mode ----------------------------------------------------------------------------------------------------
  let linking = null;   // {piece, kind, many, can, links, compatible, hot, text, empty, done, cancel, prompt, promptParts}
  // pick(piece, {kind, many, can(x) → true | "reason" | false, links, prompt, empty, place: {label, run()}, done(links),
  // cancel()}); `place`: a button shown while nothing fits ("Place a Floor Switch"); it ends link mode without cancel()
  function pick(h, o = {}) {
    if (!obj(h) || typeof o.can !== "function") return false;
    if (changes.readOnly) { if (editor.ui && editor.ui.toast) editor.ui.toast(`Read only: ${changes.readOnly}`, "warn"); return false; }
    stop(true);
    if (changes.grab && changes.grab.grabbed) changes.grab.release(true);   // (one thing at a time)
    if (changes.rails && changes.rails.editing) changes.rails.cancel(true);
    if (changes.placeKit && changes.placeKit.active) changes.placeKit.cancel();
    linking = { piece: h, kind: o.kind || "switch", many: !!o.many, can: o.can, links: [...(o.links || [])].filter((x) => obj(x)),
      compatible: [], hot: null, text: o.prompt || "Pick one!", empty: o.empty || "Nothing to pick here yet!",
      done: o.done || (() => {}), cancel: o.cancel || (() => {}), place: o.place || null };
    const prompt = el("div", "oe-linkprompt oe-pickbar");
    prompt.setAttribute("role", "status");
    const text = el("span", "oe-pick-what z-say", linking.text);
    const count = el("span", "oe-pick-count", "0 picked");
    prompt.append(text, count);
    let done = null;
    if (linking.many) {
      done = el("button", "oe-linkprompt-done z-btn sm primary", "Done");
      done.type = "button";
      done.title = "Done (Enter)";
      done.onclick = () => finish();
      prompt.append(done);
    }
    let place = null;
    if (linking.place) {
      place = el("button", "oe-linkprompt-done oe-linkprompt-place z-btn sm primary", linking.place.label);
      place.type = "button";
      place.hidden = true;
      const run = linking.place.run;
      place.onclick = () => { const d = linking; if (d) d.cancel = () => {}; end(false); try { run(); } catch (e) { console.error("editor: link mode place", e); } };
      prompt.append(place);
    }
    // (`endLabel`: what the way out is called when every click already took effect, "Finish": there is nothing to cancel)
    const x = el("button", "oe-linkprompt-x oe-linkprompt-cancel z-btn sm quiet", o.endLabel || "Cancel");
    x.type = "button";
    x.title = `${o.endLabel || "Cancel"} (Esc)`;
    x.onclick = () => stop();
    prompt.append(x);
    prompt.oeOff = mountPrompt(changes, prompt);
    linking.prompt = prompt;
    linking.promptParts = { text, count, done, place };
    placePrompt();
    show(prompt);
    fx.visible = true;
    fadeTo = 1;
    paintMarks();
    paintPrompt();
    paint();
    return true;
  }
  // end link mode: keep (several: Done / Enter) or cancel (Esc, ✕; quick: no fade)
  function end(keep, quick = false) {
    if (!linking) return false;
    const d = linking;
    linking = null;
    hideAndDrop(d.prompt, quick);
    showTip(null);
    canvas.style.cursor = "";
    fadeTo = 0;
    if (quick) { fade = 0; fx.visible = false; clearMarks(); }
    paint();
    try { if (keep) d.done(d.links.slice()); else d.cancel(); } catch (e) { console.error("editor: link mode", e); }
    paint();
    return true;
  }
  const finish = () => end(true);
  const stop = (quick = false) => end(false, quick);
  // a click on a lit piece: one to pick → picked, link mode ends; several → picked or unpicked
  function choose(x) {
    if (!linking || !pickable(x)) return false;
    if (!linking.many) { linking.links = [x]; return finish(); }
    const i = linking.links.indexOf(x);
    if (i >= 0) linking.links.splice(i, 1); else linking.links.push(x);
    paintPrompt();
    paint();
    return true;
  }
  // the lit piece at a point: the nearest one on screen within LOOK.near px (or its box), else what is under it
  const v = new THREE.Vector3();
  function pieceNear(cx, cy) {
    if (!linking) return null;
    const cam = editor.scene.three && editor.scene.three.camera, r = viewRect();
    let best = null, bd = Infinity;
    if (cam) for (const x of linking.compatible) {
      const p = placeOf(x).p;
      v.set(p[0], p[1] + 0.4, p[2]).project(cam);
      if (v.z > 1) continue;
      const d = Math.hypot((v.x + 1) / 2 * r.width + r.left - cx, (1 - v.y) / 2 * r.height + r.top - cy);
      if (d < LOOK.near && d < bd) { bd = d; best = x; }
    }
    if (best) return best;
    const h = pieceAt(cx, cy);
    return h && linking.compatible.includes(h) ? h : null;
  }
  // the piece under a point: an undrawn piece's box, else the viewer's ray hit, else the hover
  const pieceAt = (x, y) => {
    const b = boxAt(x, y);
    if (b) return b.hash;
    try { const g = editor.scene.groundAt && editor.scene.groundAt(x, y); if (g && g.hash && obj(g.hash)) return g.hash; } catch (e) { /* (the hover) */ }
    return hoveredHash();
  };
  // hover: a lit piece brightens (and the cursor says so); another piece may get a tiny tooltip saying why not
  let moveQueued = null;
  const mm = (e) => {
    if (!linking || e.buttons) return;
    const at = { x: e.clientX, y: e.clientY };
    if (moveQueued) { moveQueued = at; return; }
    moveQueued = at;
    setTimeout(() => {   // (at most one look per frame or so)
      const q = moveQueued;
      moveQueued = null;
      if (!linking) return;
      const x = pieceNear(q.x, q.y);
      linking.hot = x;
      canvas.style.cursor = x ? "pointer" : "";
      showTip(x ? null : why(pieceAt(q.x, q.y)), q.x, q.y);
    }, 16);
  };
  // a click (no drag: a look stays a look) on a lit piece picks it; it never selects (the viewer picks on mouseup)
  let down = null;
  const md = (e) => { down = linking && e.button === 0 ? { x: e.clientX, y: e.clientY } : null; };
  const mu = (e) => {
    const d = down;
    down = null;
    if (!linking || !d || e.button !== 0 || Math.hypot(e.clientX - d.x, e.clientY - d.y) >= 4) return;
    e.stopPropagation();
    e.preventDefault();
    const x = pieceNear(e.clientX, e.clientY);
    if (x) choose(x);
  };
  canvas.addEventListener("mousedown", md, true);
  canvas.addEventListener("mouseup", mu, true);
  canvas.addEventListener("mousemove", mm, true);
  addEventListener("resize", placePrompt);

  const offs = [];
  if (input) offs.push(
    input.on("cancel", () => stop(), { priority: 50 }),
    input.on("pick", (d) => {
      if (!linking) return false;
      if (d.source !== "mouse" && linking.many) finish();   // (Enter: done)
      return true;   // (no grabbing while linking; a double click is two clicks here)
    }, { priority: 50 }),
    input.on("menu", () => !!linking, { priority: 50 }),   // (no menu while picking)
  );
  offs.push(
    editor.on("selection:changed", () => paint()),
    editor.on("layout:loaded", () => { stop(true); paint(); }),
  );
  if (changes.on) offs.push(changes.on("changes:updated", () => { if (linking && !obj(linking.piece)) stop(); paint(); }));

  return {
    pick, stop, finish, choose, get, why, lines, paint,
    linksOf(fn) { source = fn; paint(); },
    get linking() { return linking ? linking.piece : null; },
    get compatible() { return linking ? linking.compatible.slice() : []; },
    get picked() { return linking ? linking.links.slice() : []; },
    get hot() { return linking ? linking.hot : null; },
    get fx() { return fx; },
    dispose() {
      stop(true);
      for (const o of offs) o();
      canvas.removeEventListener("mousedown", md, true); canvas.removeEventListener("mouseup", mu, true); canvas.removeEventListener("mousemove", mm, true);
      removeEventListener("resize", placePrompt);
      tip.remove();
      scene.remove(lines); scene.remove(fx); lineMat.dispose(); dimMat.dispose(); dim.geometry.dispose(); fillGeo.dispose();
    },
  };
}

// The model viewer (a design decision, 2026-11-14: a viewer of its own to see a model full screen, turn and examine it
// against a plain black or white background, with lighting that can be switched off, and the animation
// list in it). One model on its own: its own canvas and renderer, nothing of the level behind it, and nothing in the
// level changes. Opened from a piece's panel (View model) and from a Toolbox tile's right-click menu.
//
//   - Background: black, white, green (a green screen) or the light card's scene (remembered). Lighting: on (a soft sky light and one key light)
//     or off (the model's own colours, flat); remembered.
//   - The light card (under the animations): a small scene (Studio, Daylight, Sunset, Night, Torch light), the sun turned, raised and made
//     stronger by hand, and a floor with a soft shadow; it lights the Game shaders too. Remembered.
//   - Drag turns the model, the wheel zooms, a right-drag or Shift-drag moves it, a double-click puts the view back. Those and Play / pause
//     (Space) are the user's to change in Keybinds (keymap.js, its Models group): read from there, and again when one is changed.
//   - Animations: every clip the game has for the model (GET /api/anim), with a find box; click one to play it. Play /
//     pause (Space), speed, and a bar to step through its frames. Between a clip's keys the pose is blended in straight
//     lines (oot/anim.py), so it is close to, not exactly, the game's motion.
//   - Full screen: the browser's own; Esc leaves it, Esc again closes the viewer.
//   openModelViewer(type, title?) → {close()}       (one at a time: opening another replaces it)
//   openModelViewer(type, title, {host}) → {close(), show(type, title), sleep(onOff)}: the same viewer inside a page of the editor (the Models tab,
//     edit/models.js): no close button, no window over the screen, the keys only while the page holds them; show() swaps the model in the same
//     canvas (one WebGL context for the page, however many are looked at), sleep() stops drawing while the page is hidden. Not one of the "one at a time".
import * as THREE from "three";
import { api as server, fetchBig } from "./api.js";      // (server: inside the viewer `api` is the viewer's own controls)
import { parseModels, materialModes, setModes } from "./models.js";
import { ownTexture, keepsAlpha, alphaRef, isPicture, isWater, tintOf, redAlpha, layerOf, placed } from "./materials.js";
import { isPoison, poisonCardColor } from "./poison.js";
import { clipList, makeRig } from "./living.js";
import { gameShaderStatus, makeGameLook } from "./gameshade.js";
import { local, nameOf } from "./state.js";
import { makeLoadCard } from "./modelcard.js";
import * as keymap from "./keymap.js";
import { helpMark } from "./tips.js";

const SVG = (d) => `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="${d}"/></svg>`;
const ICON = {
  full: SVG("M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10"),
  close: SVG("M4 4l8 8M12 4l-8 8"),
  play: SVG("M5 3.2v9.6l8-4.8z"),
  pause: SVG("M5 3.2v9.6M11 3.2v9.6"),
  reset: SVG("M3 8a5 5 0 1 0 1.6-3.7M3 3v2.8h2.8"),
};
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const words = (n) => String(n || "").replace(/_/g, " ");
const secs = (frames, fps) => { const s = frames / (fps || 30); return s < 10 ? `${s.toFixed(1)} s` : `${Math.round(s)} s`; };

let open = null;
// the animation list's three layers, played together (living.js): [layer, heading, its (?) card]
const LAYERS = [
  ["body", "Body", ""],
  ["face", "Face", "Face animations play over the body's animation. One body, one face and one eyes animation can play at once, and Mood picks a face too. Click a lit face again to go back to the game's own."],
  ["eyes", "Eyes", "Where the eyes look, over the body and the face. Click a lit one again to stop it."],
];
export let lastViewer = null;      // (the newest viewer, the Models page's too: for its numbers in the console, as gameshade.js lastLook)
// the user's gestures for a viewer command (keymap.js), each {base: "Wheel", mask: Ctrl 1 | Alt 2 | Shift 4}: read when a key is changed, so a
// wheel turn or a press is matched with no allocation
const MASK = { Ctrl: 1, Alt: 2, Shift: 4 };
const DRAGS = ["Drag", "Middle-Drag", "Right-Drag"];      // (e.button 0 / 1 / 2)
const gestures = (id) => keymap.keysOf(id).map((g) => { const p = g.split("+"); return { base: p.pop(), mask: p.reduce((m, x) => m | (MASK[x] || 0), 0) }; });
const maskOf = (e) => (e.ctrlKey || e.metaKey ? 1 : 0) | (e.altKey ? 2 : 0) | (e.shiftKey ? 4 : 0);
function hits(list, e, base) {
  const m = maskOf(e);
  for (let i = 0; i < list.length; i++) if (list[i].base === base && list[i].mask === m) return true;
  return false;
}
// the backgrounds: black, white, and a green screen (a design decision, 2026-11-18: green for green screens; chroma-key green);
// "scene": the light card's sky behind the model
const BG = { black: 0x000000, white: 0xffffff, green: 0x00b140, scene: 0x000000 };
// THE LIGHT CARD (a design decision, 2026-11-18): a few small scenes, each a sun
// (its colour, how strong, where it starts), a sky and a ground that light the model from above and below, a backdrop and a floor. The sun is
// turned and raised by hand. It lights the viewer's own look (three's lights) and the game's shaders (gameshade.js look.light) the same way.
// Colours: 0..1, linear. power: the sun's strength, 1 = the studio's.
const SCENES = {
  studio: { name: "Studio", turn: 38, height: 41, key: [1, 0.96, 0.9], power: 1, sky: [0.42, 0.46, 0.55], ground: [0.2, 0.18, 0.16], fill: [0.35, 0.4, 0.5], exposure: 1, back: ["#2b2e34", "#0c0d0f"], floor: "#4a4a4f" },
  day: { name: "Daylight", turn: 30, height: 58, key: [1, 0.95, 0.86], power: 1.35, sky: [0.45, 0.62, 0.95], ground: [0.26, 0.24, 0.16], fill: [0.3, 0.42, 0.62], exposure: 1, back: ["#6fa3e0", "#dce8f2"], floor: "#5f7a3c" },
  sunset: { name: "Sunset", turn: 300, height: 10, key: [1, 0.55, 0.28], power: 1.2, sky: [0.38, 0.3, 0.45], ground: [0.22, 0.13, 0.08], fill: [0.25, 0.25, 0.45], exposure: 1.1, back: ["#3b2f5e", "#ee8a4c"], floor: "#5a4636" },
  night: { name: "Night", turn: 200, height: 45, key: [0.5, 0.6, 1], power: 0.45, sky: [0.05, 0.07, 0.15], ground: [0.02, 0.02, 0.03], fill: [0.06, 0.08, 0.16], exposure: 1.4, back: ["#04060d", "#161c30"], floor: "#20242c" },
  torch: { name: "Torch light", turn: 70, height: 20, key: [1, 0.6, 0.3], power: 1, sky: [0.07, 0.05, 0.04], ground: [0.1, 0.07, 0.05], fill: [0.05, 0.05, 0.08], exposure: 1.2, back: ["#1c130c", "#050302"], floor: "#3b2c22" },
};
// a soft round spot: the floor's fading edge and the shadow under the model
function softSpot() {
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const x = c.getContext("2d"), g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "#fff"); g.addColorStop(0.55, "#fff"); g.addColorStop(1, "#000");
  x.fillStyle = g; x.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c); return t;
}
function shadowSpot() {
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const x = c.getContext("2d"), g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "rgba(0,0,0,0.8)"); g.addColorStop(0.45, "rgba(0,0,0,0.5)"); g.addColorStop(1, "rgba(0,0,0,0)");
  x.fillStyle = g; x.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

// Tangents worked out from the UVs, for a shape the file gives none. three's computeTangents reads the normals' numbers as they are stored,
// and these are whole numbers to 127 (Int8, "normalized"): taken as lengths of 127 its answer came out along the normal itself, on every
// vertex (measured: 0.998 of each tangent lay along its normal, 2026-11-18). So it is given the normals as plain numbers for the sum.
function workOutTangents(g) {
  const packed = g.attributes.normal, n = packed.count, plain = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { plain[i * 3] = packed.getX(i); plain[i * 3 + 1] = packed.getY(i); plain[i * 3 + 2] = packed.getZ(i); }
  g.setAttribute("normal", new THREE.BufferAttribute(plain, 3));
  try { g.computeTangents(); } finally { g.setAttribute("normal", packed); }
}

// the file's tangents (POST /api/tangents' answer) into a geometry's tangent attribute, by its draw order (models.js userData.order: the
// shape's number in the server's list, its first vertex, its vertices). w as the file has it.
function fileTangents(g, type, buf) {
  const n = new DataView(buf).getUint32(0, true);
  const recs = (JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))).tangents || {})[type];
  if (!recs) return;
  const out = g.attributes.tangent.array, base = 4 + n;
  for (const [k, vo, v] of g.userData.order || []) {
    const r = recs[k];
    if (!r || r.v !== v) continue;
    const src = new Int8Array(buf, base + r.at, v * 4);
    for (let i = 0; i < v; i++) {
      const o = (vo + i) * 4, x = src[i * 4] / 127, y = src[i * 4 + 1] / 127, z = src[i * 4 + 2] / 127, l = Math.hypot(x, y, z) || 1;
      out[o] = x / l; out[o + 1] = y / l; out[o + 2] = z / l; out[o + 3] = src[i * 4 + 3] < 0 ? -1 : 1;
    }
  }
  g.attributes.tangent.needsUpdate = true;
}

export function openModelViewer(type, title, { host = null } = {}) {
  const inPage = !!host;
  if (open && !inPage) open.close();
  const st = { bg: BG[local.get("modelview.bg", "black")] !== undefined ? local.get("modelview.bg", "black") : "black", lit: local.get("modelview.lit", true) !== false, game: false, folded: new Set(),      // (game: off for every model picked, never remembered: a design decision, 2026-11-18)
    playing: true, speed: 1, frame: 0, find: "", clips: null, idle: null, now: null, closed: false, asleep: false };

  // ---------- the window ----------
  const root = el("div", inPage ? "mv mv-in" : "mv");
  if (!inPage) root.setAttribute("role", "dialog");
  root.setAttribute("aria-label", "Model viewer");
  root.tabIndex = -1;
  const top = el("header", "mv-top");
  const tt = el("div", "mv-title");
  const ttName = el("b", ""), ttType = el("span", "mono");
  const paintTitle = () => { ttName.textContent = title || nameOf(type) || words(type); ttType.textContent = ""; };
  paintTitle();
  tt.append(ttName, ttType);
  const btn = (cls, html, tip, fn) => { const b = el("button", cls); b.type = "button"; b.innerHTML = html; b.title = tip; b.setAttribute("aria-label", tip); b.onclick = fn; return b; };
  const seg = el("div", "seg small neutral");
  seg.setAttribute("role", "group");
  seg.setAttribute("aria-label", "Background");
  const bgBtn = (v, label) => { const b = el("button", "", label); b.type = "button"; b.dataset.bg = v; b.onclick = () => { st.bg = v; local.set("modelview.bg", v); paintBg(); }; return b; };
  seg.append(bgBtn("black", "Black"), bgBtn("white", "White"), bgBtn("green", "Green"), bgBtn("scene", "Scene"));
  seg.lastChild.title = "The light scene's sky, behind the model";
  const lit = el("label", "mv-lit");
  const litBox = el("input");
  litBox.type = "checkbox"; litBox.checked = st.lit; litBox.dataset.k = "mv-lit";
  litBox.onchange = () => { st.lit = litBox.checked; local.set("modelview.lit", st.lit); paintLit(); };
  lit.append(litBox, "Lighting");
  // the game's own shaders (gameshade.js): only when the chosen game folder's recomp keeps a program cache; off until asked for
  const gameLbl = el("label", "mv-lit");
  const gameBox = el("input");
  gameBox.type = "checkbox"; gameBox.checked = st.game; gameBox.dataset.k = "mv-game";
  gameBox.onchange = () => { st.game = gameBox.checked; paintLit(); };
  gameLbl.append(gameBox, "Game shaders");
  gameLbl.title = "Draw the model with the game's own shaders. They come from your recomp's shader cache, so only materials the game has already drawn on this PC can show.";
  gameLbl.hidden = true;
  gameShaderStatus().then((s) => { if (!st.closed && s && s.ok) { gameLbl.hidden = false; if (st.game) paintLit(); } });
  const full = btn("tbtn mv-ico", ICON.full, "Full screen", () => { if (document.fullscreenElement) document.exitFullscreen(); else if (root.requestFullscreen) root.requestFullscreen().catch(() => {}); });
  const reset = btn("tbtn mv-ico", ICON.reset, "Reset view", () => frameView());
  const shut = btn("tbtn mv-ico", ICON.close, "Close (Esc)", () => close());
  shut.dataset.k = "mv-close";
  top.append(tt, el("span", "mv-grow"), el("span", "mv-l", "Background"), seg, lit, gameLbl, reset, full, ...(inPage ? [] : [shut]));

  const stage = el("div", "mv-stage");
  const canvas = el("canvas", "mv-canvas");
  const msg = el("div", "mv-msg", "Loading the model…");
  const hint = el("div", "mv-hint");
  let keys = null;
  const readKeys = () => {
    keys = { move: gestures("mvMove"), zoom: gestures("mvZoom"), home: gestures("mvHome") };
    const say = (id, what) => { const w = keymap.wordsOf(id); return w ? ` · ${w}: ${what}` : ""; };
    hint.textContent = `Drag: turn${say("mvZoom", "zoom")}${say("mvMove", "move")}`;
  };
  readKeys();
  const offKeys = keymap.onChange(readKeys);
  stage.append(canvas, msg, hint);
  // the loading card, bottom left (modelcard.js): each part's progress and the seconds taken, for a model's load and for its Game shaders
  const card = makeLoadCard(stage);
  const cardName = () => title || nameOf(type) || words(type);
  const cardSaid = {};      // (what each part of the last load came to: shown again beside the Game shaders' progress)

  const side = el("aside", "mv-side");
  const head = el("div", "mv-h", "Animations");
  const count = el("span", "mv-n");
  head.append(count);
  const find = el("input", "mv-find");
  find.type = "search"; find.placeholder = "Find an animation"; find.spellcheck = false; find.dataset.k = "mv-find";
  find.oninput = () => { st.find = find.value; paintList(); };
  const list = el("div", "mv-list");
  list.setAttribute("role", "listbox");
  list.dataset.k = "mv-list";
  const bar = el("div", "mv-bar");
  const playBtn = btn("tbtn mv-ico", ICON.pause, "Play / pause (Space)", () => { st.playing = !st.playing; paintBar(); });
  playBtn.dataset.keycmd = "mvPlay";      // (the tip names the user's key, tips.js)
  playBtn.dataset.k = "mv-play";
  const speed = el("select", "mv-speed");
  speed.title = "Speed";
  for (const v of [0.25, 0.5, 1, 2]) { const o = el("option", "", `${v}×`); o.value = String(v); if (v === 1) o.selected = true; speed.append(o); }
  speed.onchange = () => { st.speed = Number(speed.value) || 1; };
  const scrub = el("input", "mv-scrub");
  scrub.type = "range"; scrub.min = "0"; scrub.max = "1"; scrub.step = "1"; scrub.value = "0"; scrub.dataset.k = "mv-scrub";
  scrub.oninput = () => { st.playing = false; st.frame = Number(scrub.value) || 0; if (rig) rig.pose(st.frame); paintBar(); };
  const at = el("span", "mv-at mono", "");
  const stop = el("button", "mv-stop", "Rest pose");
  stop.type = "button";
  stop.title = "No animation";
  stop.dataset.k = "mv-stop";
  stop.onclick = () => { if (rig) rig.stop(); st.now = null; paintList(); paintBar(); };
  bar.append(playBtn, speed, scrub, at);
  // MOOD (a design decision, 2026-11-18: the face changes as well as the pose, under the name Mood):
  // the face laid over whatever the body plays, as the game does (living.js setFace). The game's own: the face its clip comes with. The
  // rest: each mood the model has a face for (Face_Def_<mood>_Wait). A face clip picked in the list is the face too, the body going on.
  const mood = el("select", "mv-mood");
  mood.title = "The face over the animation";
  mood.dataset.k = "mv-mood";
  mood.onchange = () => setFace(mood.value || null);
  const moodBox = el("label", "mv-mood-l");
  moodBox.append(el("span", "", "Mood"), mood);
  const acts = el("div", "mv-acts");
  acts.append(stop, moodBox);
  side.append(head, find, list, bar, acts);

  // the light card (see SCENES): remembered as modelview.light
  const saved = local.get("modelview.light", null) || {};
  const L = { scene: SCENES[saved.scene] ? saved.scene : "studio", turn: 0, height: 0, strength: 100, floor: saved.floor === true };
  const sceneDefaults = () => { const S = SCENES[L.scene]; L.turn = S.turn; L.height = S.height; L.strength = 100; };
  sceneDefaults();
  for (const k of ["turn", "height", "strength"]) if (Number.isFinite(saved[k])) L[k] = saved[k];
  const lightBox = el("div", "mv-light");
  lightBox.dataset.k = "mv-light";
  const lightHead = el("div", "mv-h", "Light");
  const sceneSel = el("select", "mv-light-scene");
  sceneSel.title = "A small scene: its sun, sky, backdrop and floor";
  sceneSel.dataset.k = "mv-light-scene";
  for (const [k, S] of Object.entries(SCENES)) { const o = el("option", "", S.name); o.value = k; sceneSel.append(o); }
  sceneSel.value = L.scene;
  const slider = (label, k, min, max, tip, unit) => {
    const row = el("label", "mv-light-row");
    row.title = tip;
    const r = el("input");
    r.type = "range"; r.min = String(min); r.max = String(max); r.step = "1"; r.dataset.k = "mv-light-" + k;
    const out = el("span", "mv-light-v mono");
    const show = () => { r.value = String(L[k]); out.textContent = `${Math.round(L[k])}${unit}`; };
    r.oninput = () => { L[k] = Number(r.value); show(); applyLight(); };
    row.append(el("span", "mv-light-l", label), r, out);
    return { row, show };
  };
  const turnS = slider("Turn", "turn", 0, 360, "Where the sun is, around the model", "°");
  const heightS = slider("Height", "height", 2, 88, "How high the sun is", "°");
  const powerS = slider("Strength", "strength", 0, 250, "How strong the sun is", "%");
  const floorLbl = el("label", "mv-lit");
  const floorBox = el("input");
  floorBox.type = "checkbox"; floorBox.checked = L.floor; floorBox.dataset.k = "mv-light-floor";
  floorBox.onchange = () => { L.floor = floorBox.checked; applyLight(); };
  floorLbl.append(floorBox, "Floor");
  floorLbl.title = "A small floor under the model, with a soft shadow";
  const paintSliders = () => { turnS.show(); heightS.show(); powerS.show(); };
  sceneSel.onchange = () => { L.scene = sceneSel.value; sceneDefaults(); paintSliders(); applyLight(); };
  paintSliders();
  lightBox.append(lightHead, sceneSel, turnS.row, heightS.row, powerS.row, floorLbl);
  side.append(lightBox);

  const body = el("div", "mv-body");
  body.append(stage, side);
  root.append(top, body);
  (host || document.body).append(root);

  // ---------- the scene ----------
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  const scene = new THREE.Scene();
  const hemi = new THREE.HemisphereLight(0xeef2ff, 0x5a5048, 2.0);
  scene.add(hemi);
  const key = new THREE.DirectionalLight(0xffffff, 1.6);
  key.position.set(0.7, 1, 0.9);
  scene.add(key);
  // the light card's small scene: a floor that fades at its edge, a soft shadow on it, and a backdrop
  const spot = softSpot(), shade = shadowSpot();
  const floorMat = new THREE.MeshStandardMaterial({ color: 0x4a4a4f, roughness: 0.95, metalness: 0, alphaMap: spot, transparent: true, depthWrite: false });
  const floor = new THREE.Mesh(new THREE.CircleGeometry(1, 64), floorMat);
  floor.rotation.x = -Math.PI / 2;
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: shade, transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2;
  const ground = new THREE.Group();
  ground.add(floor, shadow);
  ground.visible = false;
  floor.renderOrder = -2; shadow.renderOrder = -1;      // (drawn before the model: they write no depth)
  scene.add(ground);
  const backCanvas = document.createElement("canvas"); backCanvas.width = 2; backCanvas.height = 256;
  const backTex = new THREE.CanvasTexture(backCanvas);
  backTex.colorSpace = THREE.SRGBColorSpace;
  let groundFor = null;   // (the model the floor was sized to)
  function placeGround() {
    if (!geo || groundFor === geo) return;
    groundFor = geo;
    const box = geo.boundingBox, c = box.getCenter(new THREE.Vector3()), sz = box.getSize(new THREE.Vector3());
    const r = Math.max(sz.x, sz.z, sz.y * 0.35) * 1.4 + 0.05;
    ground.position.set(c.x, box.min.y, c.z);
    floor.scale.setScalar(r);
    shadow.userData.size = Math.max(sz.x, sz.z) * 1.3 + 0.02;
    shadow.userData.tall = sz.y;
    shadow.position.y = r * 0.002;
  }
  function applyLight() {
    const S = SCENES[L.scene];
    const t = THREE.MathUtils.degToRad(L.turn), h = THREE.MathUtils.degToRad(L.height), p = S.power * L.strength / 100;
    const pos = [Math.cos(h) * Math.sin(t), Math.sin(h), Math.cos(h) * Math.cos(t)];
    key.position.set(...pos);
    key.color.setRGB(...S.key);
    key.intensity = 1.6 * p * S.exposure;
    hemi.color.setRGB(...S.sky.map((v) => v * 3.6 * S.exposure));
    hemi.groundColor.setRGB(...S.ground.map((v) => v * S.exposure));
    hemi.intensity = 1;
    floorMat.color.set(S.floor);
    ground.visible = L.floor && !!mesh;
    if (ground.visible) {
      placeGround();
      // (the shadow falls away from the sun, longer as it sinks)
      const lean = Math.min(1.2, Math.cos(h) / Math.max(0.25, Math.sin(h))) * 0.25 * (shadow.userData.tall || 0);
      shadow.position.x = -pos[0] / (Math.hypot(pos[0], pos[2]) || 1) * lean;
      shadow.position.z = -pos[2] / (Math.hypot(pos[0], pos[2]) || 1) * lean;
      shadow.scale.set((shadow.userData.size || 1) + lean * 1.2, (shadow.userData.size || 1), 1);
      shadow.rotation.z = Math.atan2(-pos[2], pos[0]);      // (its long side along the sun's way: the plane lies flat by its x turn, so its y is the world's -z)
    }
    const x = backCanvas.getContext("2d"), g = x.createLinearGradient(0, 0, 0, 256);
    g.addColorStop(0, S.back[0]); g.addColorStop(1, S.back[1]);
    x.fillStyle = g; x.fillRect(0, 0, 2, 256);
    backTex.needsUpdate = true;
    if (look) look.light({ dir: pos.map((v) => -v), key: S.key.map((v) => v * 2.2 * p), fill: S.fill, sky: S.sky, ground: S.ground, exposure: S.exposure });
    if (st.bg === "scene") paintBg();
    local.set("modelview.light", { scene: L.scene, turn: L.turn, height: L.height, strength: L.strength, floor: L.floor });
  }
  const camera = new THREE.PerspectiveCamera(30, 1, 0.01, 1000);
  let mesh = null, geo = null, rig = null, litMats = [], flatMats = [];
  const pics = new Map();   // name -> Promise<{t, cut} | null>: this viewer's own pictures (freed when it closes)
  const picCount = { asked: 0, done: 0 };      // (this load's pictures, for the card)
  const picture = (name) => {
    if (!pics.has(name)) {
      picCount.asked++;
      const p = ownTexture(name, true);
      pics.set(name, p);
      const one = () => { picCount.done++; card.part("pictures", "busy", `${picCount.done} / ${picCount.asked}`, picCount.done / picCount.asked); };
      p.then(one, one);
    }
    return pics.get(name);
  };      // (true: at the game's own size, not the level's 256 px copy)
  const view = { target: new THREE.Vector3(), radius: 4, theta: 0.6, phi: 1.15, home: null };
  function placeCamera() {
    const s = Math.sin(view.phi);
    camera.position.set(view.target.x + view.radius * s * Math.sin(view.theta), view.target.y + view.radius * Math.cos(view.phi), view.target.z + view.radius * s * Math.cos(view.theta));
    camera.near = Math.max(0.005, view.radius / 200); camera.far = view.radius * 200;
    camera.updateProjectionMatrix();
    camera.lookAt(view.target);
  }
  function frameView() {
    if (view.home) { view.target.copy(view.home.target); view.radius = view.home.radius; view.theta = 0.6; view.phi = 1.15; }
    placeCamera();
  }
  function paintBg() {
    const c = BG[st.bg];
    const back = SCENES[L.scene].back;
    stage.style.background = st.bg === "scene" ? `linear-gradient(${back[0]}, ${back[1]})` : "#" + c.toString(16).padStart(6, "0");      // (under the canvas too, while it is sized)
    renderer.setClearColor(c, 1);
    scene.background = st.bg === "scene" ? backTex : null;
    root.dataset.bg = st.bg;
    for (const b of seg.children) b.setAttribute("aria-pressed", String(b.dataset.bg === st.bg));
  }
  let look = null, lookFor = null;   // (the game's shaders for the model shown, made when first asked for)
  const noDraw = () => {};
  function paintLit() {
    const game = st.game && !gameLbl.hidden;
    litBox.disabled = game;
    if (!mesh) return;
    if (game && look && look.count) { mesh.material = look.materials.map((m, i) => m || litMats[i] || litMats[0]); mesh.onBeforeRender = look.before; return; }
    mesh.onBeforeRender = noDraw;
    mesh.material = st.lit ? litMats : flatMats;
    if (game && lookFor !== mesh) {
      const my = mesh;
      lookFor = my;
      // (the first time for a model the browser builds each of the game's programs, 10 to 45 s; after that, a few seconds. Said while it
      // waits, the viewer's own look showing meanwhile: a design decision, 2026-11-18)
      // (built a few at a time so the PC stays free, gameshade.js; the card counts them and the seconds. Unticked, closed or another model
      // picked meanwhile: the build stops)
      const wanted = () => !st.closed && mesh === my && st.game;
      card.begin(cardName(), "Game shaders");
      for (const k of ["model", "pictures", "anims"]) card.part(k, cardSaid[k] ? "done" : "none", cardSaid[k] || "none");      // (as the load left them)
      card.part("shaders", "busy", "reading the game's");
      makeGameLook(type, geo, renderer, rig, {
        stopped: () => !wanted(),
        onProgress: (n, of) => { if (wanted()) card.part("shaders", "busy", `${n} / ${of}`, n / of); },
      }).catch(() => null).then((l) => {
        if (!l) { if (lookFor === my) lookFor = null; if (mesh === my && !st.closed) { card.part("shaders", "none", "stopped"); card.end("Stopped"); } return; }      // (stopped, or nothing to run: asked for again when next ticked)
        if (mesh === my && !st.closed) { card.part("shaders", l.count ? "done" : "fail", l.count ? `${l.count} of ${(l.groups || []).length} parts` : "none"); card.end(l.count ? "Game shaders ready" : "No game shaders"); }
        if (st.closed || mesh !== my) { l.dispose(); return; }
        look = l;
        applyLight();      // (the light card's light into its blocks)
        if (!l.count) { msg.textContent = l.why || "No game shaders for this model."; msg.hidden = false; setTimeout(() => { if (mesh === my) msg.hidden = true; }, 3500); }
        paintLit();
      });
    }
  }
  function size() {
    const w = Math.max(1, stage.clientWidth), hgt = Math.max(1, stage.clientHeight);
    renderer.setSize(w, hgt, false);
    camera.aspect = w / hgt;
    camera.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(size);
  ro.observe(stage);

  // ---------- turning, zooming, moving ----------
  let drag = null;
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  const panR = new THREE.Vector3(), panU = new THREE.Vector3();
  canvas.addEventListener("pointerdown", (e) => {
    // (Move the view's drag moves; the left drag otherwise turns; another button does nothing)
    const pan = hits(keys.move, e, DRAGS[e.button]);
    if (!pan && e.button !== 0) return;
    drag = { x: e.clientX, y: e.clientY, pan };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    drag.x = e.clientX; drag.y = e.clientY;
    if (drag.pan) {
      const k = (view.radius * 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2))) / Math.max(1, stage.clientHeight);
      panR.setFromMatrixColumn(camera.matrixWorld, 0); panU.setFromMatrixColumn(camera.matrixWorld, 1);
      view.target.addScaledVector(panR, -dx * k).addScaledVector(panU, dy * k);
    } else {
      view.theta -= dx * 0.008;
      view.phi = Math.min(Math.PI - 0.05, Math.max(0.05, view.phi - dy * 0.008));
    }
    placeCamera();
  });
  const drop = () => { drag = null; };
  canvas.addEventListener("pointerup", drop);
  canvas.addEventListener("pointercancel", drop);
  canvas.addEventListener("wheel", (e) => { e.preventDefault(); if (!hits(keys.zoom, e, "Wheel")) return; view.radius = Math.min(500, Math.max(0.05, view.radius * Math.exp(e.deltaY * 0.0012))); placeCamera(); }, { passive: false });
  canvas.addEventListener("dblclick", (e) => { if (hits(keys.home, e, "Double-Click")) frameView(); });

  // ---------- the animations ----------
  function paintList() {
    paintMood();
    if (!st.clips) { list.replaceChildren(el("div", "mv-note", "Loading…")); return; }
    count.textContent = st.clips.length ? String(st.clips.length) : "";
    if (!rig) { list.replaceChildren(el("div", "mv-note", "No skeleton, so no animations.")); return; }
    if (!st.clips.length) { list.replaceChildren(el("div", "mv-note", "No animations for this model.")); return; }
    const s = st.find.trim().toLowerCase();
    const rows = st.clips.filter((c) => !s || c.name.toLowerCase().includes(s) || words(c.name).toLowerCase().includes(s));
    // (three layers that play together, each under its heading as the Pieces list has them: one of each can be lit at once)
    const lit = (n) => n === st.now || n === st.face || n === st.eyes;
    const row = (c) => {
      const b = el("button", "mv-row" + (lit(c.name) ? " on" : ""));
      b.type = "button"; b.dataset.clip = c.name; b.dataset.k = "mv-row";
      b.setAttribute("role", "option");
      b.setAttribute("aria-selected", String(lit(c.name)));
      b.title = `${c.name}: ${c.frames} frames${c.loop ? ", loops" : ""}`;
      b.append(el("span", "mv-row-n", words(c.name)));
      if (c.name === st.idle) b.append(el("span", "mv-tag", "idle"));
      b.append(el("span", "mv-row-t", secs(c.frames, 30)));
      // (a lit face or eyes clicked again lets go: the game's own face, no eyes clip)
      b.onclick = () => (c.name === st.face ? setFace(null) : c.name === st.eyes ? setEyes(null) : play(c.name));
      return b;
    };
    // (the headings are the Pieces list's own, toolbox.js tbx-group: an arrow, the name, the count, a line; a click folds one. While
    // searching every heading is open, so a find is never hidden)
    const out = [];
    for (const [k, label, help] of LAYERS) {
      const of = rows.filter((c) => animLayer(c.name) === k);
      if (!of.length) continue;
      const shut = !s && st.folded.has(k);
      const h = el("div", "tbx-group mv-group" + (shut ? " folded" : s ? " nofold" : ""));
      const chev = el("span", "tbx-chev");
      chev.innerHTML = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M3.5 2l3 3-3 3"/></svg>';
      h.append(chev, el("span", "tbx-gl", label), el("span", "tbx-gn", String(of.length)));
      if (help) h.append(helpMark(help));
      if (!s) {
        h.setAttribute("role", "button"); h.tabIndex = 0;
        h.setAttribute("aria-expanded", String(!shut));      // (no Open / Fold box: the chevron says it; a design decision, 2026-11-19)
        const flip = () => { if (st.folded.has(k)) st.folded.delete(k); else st.folded.add(k); paintList(); };
        h.onclick = (e) => { if (!e.target.closest(".z-help")) flip(); };
        h.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); } };
      }
      out.push(h);
      if (!shut) out.push(...of.map(row));
    }
    list.replaceChildren(...(out.length ? out : [el("div", "mv-note", "None by that name.")]));
  }
  function paintBar() {
    const c = rig && rig.clip;
    bar.classList.toggle("off", !c);
    stop.disabled = !c;
    playBtn.innerHTML = st.playing && c ? ICON.pause : ICON.play;
    if (!c) { at.textContent = ""; return; }
    scrub.max = String(Math.max(1, c.frames - 1));
    scrub.value = String(Math.floor(st.frame));
    at.textContent = `${Math.floor(st.frame) + 1} / ${c.frames}`;
  }
  const animLayer = (n) => (/^Face_/.test(n) ? "face" : /^EyeScroll_/.test(n) ? "eyes" : "body");      // (not materials.js layerOf: a picture's layer)
  const unread = (name) => { msg.textContent = `${words(name)} could not be read.`; msg.hidden = false; setTimeout(() => { msg.hidden = true; }, 3000); };
  async function play(clipName) {
    const my = rig;
    if (!my) return;
    const r = await my.play(clipName);
    if (st.closed || rig !== my) return;      // (closed, or another model shown since)
    if (!r) { unread(clipName); return; }
    if (r.name !== clipName) { st.face = r.face; st.eyes = r.eyes; paintMood(); paintList(); return; }      // (a face or eyes over the body playing: the body goes on)
    st.now = clipName; st.frame = 0; st.playing = true; st.face = r.face; st.eyes = r.eyes;
    paintMood(); paintList(); paintBar();
  }
  // the moods this model has a face for, and the face chosen (a face clip from the list that is no mood: shown by its own name)
  function paintMood() {
    const has = (st.clips || []).map((c) => /^Face_Def_(\w+)_Wait$/.exec(c.name)).filter(Boolean);
    const opts = [["", "Game's own"], ...has.map((m) => [m[0], words(m[1])])];
    if (st.face && !opts.some(([v]) => v === st.face)) opts.push([st.face, words(st.face.replace(/^Face_/, ""))]);
    const key = opts.map(([v]) => v).join("|");
    if (mood.dataset.opts !== key) {
      mood.dataset.opts = key;
      mood.replaceChildren(...opts.map(([v, label]) => { const o = el("option", "", label); o.value = v; return o; }));
    }
    mood.value = st.face || "";
    moodBox.hidden = !rig || has.length === 0;
  }
  async function setFace(name) {
    const my = rig;
    if (!my) return;
    const r = await my.setFace(name);
    if (st.closed || rig !== my) return;
    if (!r) { unread(name); paintMood(); return; }
    st.face = r.face;
    if (!my.clip && st.idle) { await play(st.idle); return; }      // (in the rest pose a face shows on nothing: she stands as she stands)
    paintMood(); paintList();
  }
  async function setEyes(name) {
    const my = rig;
    if (!my) return;
    const r = await my.setEyes(name);
    if (st.closed || rig !== my) return;
    if (!r) { unread(name); return; }
    st.eyes = r.eyes;
    if (!my.clip && st.idle) { await play(st.idle); return; }
    paintList();
  }

  // ---------- the model ----------
  // (gen: the model being shown; a load for one no longer shown lets go of what it made and stops)
  let gen = 0, baseMats = [];
  const freeMats = (ms) => { for (const m of ms) { try { m.dispose(); } catch (e) { /* (a view of a shared one) */ } } };
  const freePics = (ps) => { for (const p of ps) p.then((r) => { if (r) { r.t.dispose(); if (r.t.image && r.t.image.close) r.t.image.close(); } }, () => {}); };
  async function load() {
    const my = ++gen, live = () => !st.closed && my === gen, t = type;
    let g = null;
    picCount.asked = picCount.done = 0;
    card.begin(cardName());
    card.part("model", "busy", "reading");
    card.part("shaders", "none", "off");
    msg.hidden = true;      // (the card says it is loading)
    try {
      const r = await fetchBig(`/api/models?types=${encodeURIComponent(t)}`);
      if (r.ok) { const geos = parseModels(await r.arrayBuffer(), { byMaterial: true }).geos; setModes(geos, await materialModes([...geos.keys()])); g = geos.get(t) || null; }      // (a group per material: each runs its own program with Game shaders)
    } catch (e) { g = null; }
    if (!live()) { if (g) g.dispose(); return; }
    // (each corner's surface direction for the normal maps: without it three works one out per triangle from the screen, and a skin's
    // muscles came out in flat blotches, 2026-11-18; living.js turns it with the bones)
    if (g && !g.attributes.tangent && g.index && g.attributes.uv && g.attributes.normal) { try { workOutTangents(g); } catch (e) { /* (no tangents: per triangle) */ } }
    // (then the model file's OWN tangents over those, shape by shape, POST /api/tangents: a normal map is made for exactly the directions the
    // file keeps. Worked out from the UVs they were up to 20 degrees off where the map corrects most, the sides of Nabooru's nose, an armpit,
    // and the skin showed dark creases there (seen in testing, 2026-11-18). A shape the file gives none for keeps the worked-out ones.)
    if (g && g.attributes.tangent) {
      // (the side of the bitangent, w: three works it out for UVs that run up the picture; the game's run down it, so its answer is the
      // other side from the file's on every vertex checked. Turned over to the file's: with three's the normal maps' up was down, which
      // doubled each map's correction where it should have cancelled it. Measured at UV seams, where both sides must agree: 2.1 degrees
      // apart the file's way, 4.3 the other, on a Gerudo guard's skin; 6.2 against 11.7 on Nabooru's.)
      const tw = g.attributes.tangent.array;
      for (let i = 3; i < tw.length; i += 4) tw[i] = -tw[i];
      try { fileTangents(g, t, await server.postBin("/api/tangents", { types: [t] })); } catch (e) { console.warn("model viewer: the file's tangents were not read", e); }
      if (!live()) { g.dispose(); return; }
    }
    if (!g) { card.part("model", "fail", "none"); card.end("No model"); msg.textContent = "No model to show."; msg.hidden = false; st.clips = []; paintList(); paintBar(); return; }
    cardSaid.model = `${Math.round((g.index ? g.index.count : 0) / 3).toLocaleString()} triangles`; cardSaid.pictures = cardSaid.anims = "";
    card.part("model", "done", cardSaid.model);
    card.part("pictures", "busy", "0 / 0");
    // Drawn as the level's Game look draws it (materials.js gameMaterial, eyeLayer), from this viewer's own pictures:
    // each part's colour picture and, lit, its normal map; an eye's highlight added over it and its shadow laid over it.
    const make = async (Kind, lit) => Promise.all(g.userData.textures.map(async (x) => {
      const layer = layerOf(x.tex);
      if (layer) {
        const add = layer.add;
        const m = new THREE.MeshBasicMaterial({ color: add ? new THREE.Color().setScalar(layer.strength) : 0x000000, transparent: true, depthWrite: false,
          blending: add ? THREE.AdditiveBlending : THREE.NormalBlending, visible: false });
        const r = await picture(layer.name);
        if (r) { if (add) m.map = placed(r.t, layer); else { m.alphaMap = r.t; redAlpha(m); } m.visible = true; }
        return m;
      }
      const m = new Kind({ color: x.tex === "@terrain" ? 0x7d7350 : isWater(x.tex) ? 0x1d5868 : isPoison(x.tex) ? poisonCardColor(x.tex) : x.tex ? 0xffffff : 0x9a9a9a, ...(lit ? { roughness: 0.88, metalness: 0 } : {}) });
      if (x.tex === "@watervol") m.visible = false;
      if (lit && x.nmap) { const n = await picture(x.nmap); if (n) m.normalMap = n.t; }
      if (isPicture(x.tex)) {
        const r = await picture(x.tex);
        if (r) { m.map = r.t; if (r.cut && !keepsAlpha(x.mode)) { m.alphaTest = alphaRef(x.mode); m.side = THREE.DoubleSide; } }
        const tint = tintOf(x.tex)[1];
        if (tint) m.color.set("#" + tint);
      }
      return m;
    }));
    let lm = await make(THREE.MeshStandardMaterial, true);
    let fm = await make(THREE.MeshBasicMaterial, false);
    if (!live()) { freeMats([...lm, ...fm]); g.dispose(); return; }
    if (!lm.length) { lm = [new THREE.MeshLambertMaterial({ color: 0x9a9a9a })]; fm = [new THREE.MeshBasicMaterial({ color: 0x9a9a9a })]; }
    cardSaid.pictures = picCount.asked ? `${picCount.asked}` : "";
    card.part("pictures", picCount.asked ? "done" : "none", cardSaid.pictures || "none");
    card.part("anims", "busy", "reading");
    const r = await makeRig(t, g, [...lm, ...fm]).catch(() => null);
    if (!live()) { if (r) r.dispose(); freeMats([...lm, ...fm, ...(r ? r.materials : [])]); g.dispose(); return; }
    geo = g; rig = r; baseMats = r ? [...lm, ...fm] : [];
    litMats = r ? r.materials.slice(0, lm.length) : lm;
    flatMats = r ? r.materials.slice(lm.length) : fm;
    mesh = new THREE.Mesh(geo, st.lit ? litMats : flatMats);
    mesh.frustumCulled = false;   // (a posed model reaches outside the box it was stored with)
    scene.add(mesh);
    if (st.game) paintLit();   // (the game's shaders, when they are on)
    geo.computeBoundingBox();
    applyLight();      // (the floor sized to this model, when it is on)
    const box = geo.boundingBox, c = box.getCenter(new THREE.Vector3()), sz = box.getSize(new THREE.Vector3());
    const radius = Math.max(0.05, sz.length() / 2);
    view.home = { target: c.clone(), radius: (radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2))) * 1.1 };
    frameView();
    msg.hidden = true;
    const l = rig ? await clipList(t) : { idle: null, clips: [] };
    if (!live()) return;
    st.clips = l.clips; st.idle = l.idle; st.face = st.eyes = null;
    paintMood(); paintList(); paintBar();
    if (rig && l.idle) await play(l.idle);   // (it opens standing as it stands in the game: its idle, listed or not)
    if (!live()) return;
    cardSaid.anims = l.clips.length ? `${l.clips.length} clips` : "";
    card.part("anims", l.clips.length ? "done" : "none", cardSaid.anims || "none");
    if (!st.game) card.end("Ready");
  }
  // let go of the model shown (its rig, materials, pictures and shape): the canvas, the renderer and the choices stay
  function unload() {
    gen++;
    if (mesh) scene.remove(mesh);
    if (rig) rig.dispose();
    if (look) look.dispose();
    look = null; lookFor = null;
    freeMats([...litMats, ...flatMats, ...baseMats]);
    if (geo) geo.dispose();
    freePics([...pics.values()]);
    pics.clear();
    mesh = null; geo = null; rig = null; litMats = []; flatMats = []; baseMats = [];
    groundFor = null; ground.visible = false;
    st.clips = null; st.idle = null; st.now = null; st.frame = 0; st.playing = true;
  }
  // another model in the same viewer (the Models page: a click on another person)
  function show(t, ttl) {
    if (st.closed || !t) return;
    if (t === type && (mesh || gen)) { title = ttl || title; paintTitle(); return; }
    unload();
    st.game = false; gameBox.checked = false; litBox.disabled = false;      // (another model: its Game shaders are asked for again, they are heavy to get ready)
    type = t; title = ttl || null;
    paintTitle();
    msg.textContent = "Loading the model…"; msg.hidden = false;
    find.value = ""; st.find = "";
    paintList(); paintBar();
    load();
  }

  // ---------- the loop ----------
  let raf = 0, last = performance.now(), shown = -1;
  function tick(now) {
    raf = requestAnimationFrame(tick);
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    const c = rig && rig.clip;
    if (c && st.playing) {
      st.frame += dt * c.fps * st.speed;
      if (!c.loop && st.frame >= c.frames - 1) st.frame = 0;   // (a clip that plays once starts again: it is being looked at)
      st.frame = rig.pose(st.frame);
    }
    if (c && Math.floor(st.frame) !== shown) { shown = Math.floor(st.frame); scrub.value = String(shown); at.textContent = `${shown + 1} / ${c.frames}`; }
    renderer.render(scene, camera);
  }
  // (in a page: nothing drawn while the page is hidden)
  function sleep(onOff = true) {
    if (st.closed || st.asleep === !!onOff) return;
    st.asleep = !!onOff;
    if (st.asleep) { cancelAnimationFrame(raf); raf = 0; }
    else { last = performance.now(); size(); raf = requestAnimationFrame(tick); }
  }

  // ---------- keys, closing ----------
  const typingIn = (e) => /^(INPUT|SELECT|TEXTAREA)$/.test((e.target && e.target.tagName) || "") && e.target.type !== "range" && e.target.type !== "checkbox";
  const onKey = (e) => {
    e.stopPropagation();   // (the editor's own keys, the camera's W A S D among them, do not act behind the viewer)
    if (e.key === "Escape" && !document.fullscreenElement) { e.preventDefault(); close(); return; }
    if (keymap.pressed("mvPlay", e) && !typingIn(e)) { e.preventDefault(); if (rig && rig.clip) { st.playing = !st.playing; paintBar(); } }
  };
  // (in a page the page owns its keys: Play / pause (Space) while the viewer has the focus; Esc is the page's)
  const onPageKey = (e) => {
    if (keymap.pressed("mvPlay", e) && !typingIn(e)) { e.preventDefault(); e.stopPropagation(); if (rig && rig.clip) { st.playing = !st.playing; paintBar(); } }
  };
  const stopKey = (e) => e.stopPropagation();
  if (inPage) {
    root.addEventListener("keydown", onPageKey);
    canvas.addEventListener("pointerdown", () => root.focus({ preventScroll: true }));
  } else { addEventListener("keydown", onKey, true); addEventListener("keyup", stopKey, true); }
  function close() {
    if (st.closed) return;
    unload();
    card.dispose();
    offKeys();
    st.closed = true;
    cancelAnimationFrame(raf);
    removeEventListener("keydown", onKey, true);
    removeEventListener("keyup", stopKey, true);
    root.removeEventListener("keydown", onPageKey);
    ro.disconnect();
    if (document.fullscreenElement === root) document.exitFullscreen().catch(() => {});
    for (const x of [floor.geometry, floorMat, shadow.geometry, shadow.material, spot, shade, backTex]) x.dispose();
    renderer.dispose();
    renderer.forceContextLoss();      // (its WebGL context let go now, not when the page is gone)
    root.remove();
    if (open === api) open = null;
  }
  const api = {
    close, show, sleep, play, get el() { return root; }, get type() { return type; },
    look(o) { Object.assign(view, o); if (o.target) view.target = new THREE.Vector3(...o.target); placeCamera(); return { target: view.target.toArray(), radius: view.radius, theta: view.theta, phi: view.phi, home: view.home && { target: view.home.target.toArray(), radius: view.home.radius } }; },
    get state() { return { ...st, rig: !!rig, clip: rig && rig.clip ? rig.clip.name : null, model: !!mesh }; },
    get debug() { return { renderer, scene, camera, mesh, look }; },      // (for timing a frame from the console: tasks/PERF_FINDINGS.md)
  };
  if (!inPage) open = api;
  lastViewer = api;

  applyLight(); paintBg(); size(); placeCamera(); paintList(); paintBar();
  raf = requestAnimationFrame(tick);
  if (type) load();
  else { msg.textContent = "Pick one to see it."; st.clips = []; paintList(); }
  return api;
}

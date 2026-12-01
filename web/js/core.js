// The three.js objects everyone shares: renderer, scene, camera, the editor's lights, the grid, the game's sky.
// No other app module is imported here, so any module can import this one first.
import * as THREE from "three";
import { GameSky, Post } from "../sky.js";
import { $ } from "./state.js";

export const canvas = $("canvas");
export const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
// Resolution, per browser. "auto" (default): a pixel budget, at most about 1440p's 3.7 million pixels however big the
// window and screen (a 4K view at 150% scaling would otherwise draw 4800 x 3000; it is drawn at about 2560 x 1440 and
// scaled up), never above the screen's own scale. 50% / 75% / 100%: that share of the window's (CSS) pixels.
// "sharp": the screen's own scale (up to 2x): every screen pixel, most work. "fast": a smaller budget, about 900p's
// pixels. A number (0.25 to 1): that share of the sharp resolution, each way: Camera ▸ Resolution, the slider (a design decision, 2026-11-18: lower it for speed on a slower machine).
export const RES_SCALES = ["auto", 0.5, 0.75, 1, "sharp", "fast"];
export const PIXEL_BUDGET = 2560 * 1440, FAST_BUDGET = 1600 * 900;
const okScale = (v) => v === "auto" || v === "sharp" || v === "fast" || (typeof v === "number" && v >= 0.25 && v <= 1);
let resScale = (() => { try { const v = JSON.parse(localStorage.getItem("mapeditor.resScale")); return okScale(v) ? v : "auto"; } catch (e) { return "auto"; } })();
export const getResScale = () => resScale;
const sharpRatio = () => Math.min(devicePixelRatio || 1, 2);
function pixelRatio() {
  if (resScale === "sharp") return sharpRatio();
  if (typeof resScale === "number") return resScale * sharpRatio();
  const r = canvas.parentElement.getBoundingClientRect(), css = Math.max(1, r.width * r.height);
  return Math.max(0.35, Math.min(devicePixelRatio, 2, Math.sqrt((resScale === "fast" ? FAST_BUDGET : PIXEL_BUDGET) / css)));
}
// the share of the sharp resolution drawn now (the slider's place: Auto's share depends on the window)
export const resShare = () => Math.min(1, pixelRatio() / sharpRatio());
export function setResScale(v) {
  if (typeof v === "number") v = Math.round(Math.min(1, Math.max(0.25, v)) * 20) / 20;
  if (!okScale(v)) return;
  resScale = v;
  try { localStorage.setItem("mapeditor.resScale", JSON.stringify(v)); } catch (e) { /* (private mode) */ }
  resize();
}
renderer.setPixelRatio(pixelRatio());
export const scene = new THREE.Scene();
scene.background = new THREE.Color(0x15171b);
scene.fog = new THREE.Fog(0x15171b, 0.0007, 4000);   // (near: haze per metre; far: the view distance, gfx.js)
export const camera = new THREE.PerspectiveCamera(60, 1, 0.1, 5000);
// Overlays (selection lines and rings, a volume's near face, the drop line): on their own layer, so the lit view
// (post.render: exposure and tone mapping) leaves them out and main.js draws them after it, in their own colours
// (they were black there). Any module's unlit marks can use it: asOverlay(object).
export const OVERLAY = 2;
camera.layers.enable(OVERLAY);
export const asOverlay = (o) => { o.traverse((c) => c.layers.set(OVERLAY)); return o; };
camera.rotation.order = "YXZ";
export const editorFog = scene.fog, editorBackground = scene.background;
export const hemi = new THREE.HemisphereLight(0xdfe8ff, 0x3a3328, 1.6);
scene.add(hemi);
export const sun = new THREE.DirectionalLight(0xffffff, 1.4);
sun.position.set(0.4, 1, 0.3);
scene.add(sun, sun.target);
// the game's sky (sky.js), in the Textured and Game views. The Game view also lights the area like the game at the
// chosen hour (the area's palettes: sun in lux, sky light, exposure, white balance, haze), with sun shadows that
// follow the camera (main.js tick()), rendered through post (sky.js Post).
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
sun.shadow.mapSize.set(2048, 2048);   // (VRAM: one 2048 map)
Object.assign(sun.shadow.camera, { left: -90, right: 90, top: 90, bottom: -90, near: 1, far: 800 });
sun.shadow.bias = -0.0004;
sun.shadow.normalBias = 0.04;
export const gameSky = new GameSky(renderer), post = new Post();
export const sky = gameSky.mesh;
sky.visible = false;
scene.add(sky);
export const sunDir = new THREE.Vector3(0.4, 1, 0.3).normalize();
// One fog for every look: haze (the game's scatter fog, approximated as exponential haze of the sky's colour along the
// view; `near` is its density per metre) and the view distance's edge (`far`, gfx.js), faded out over its last third.
THREE.ShaderChunk.fog_fragment = THREE.ShaderChunk.fog_fragment.replace(
  "float fogFactor = smoothstep( fogNear, fogFar, vFogDepth );",
  "float fogFactor = max( 1.0 - exp( - fogNear * vFogDepth ), smoothstep( fogFar * 0.66, fogFar, vFogDepth ) );");
export const gameFog = new THREE.Fog(0x000000, 0, 4000);
export const grid = new THREE.GridHelper(2000, 200, 0x2a2f37, 0x22262c);
scene.add(grid);

// (true when the size changed: setting a canvas's size clears it, so the same size is never set again; main.js draws at once after a change, so a
// dock coming out never leaves the view black for a frame)
// THE PICTURE NEVER MOVES FOR A DOCK (a design decision, 2026-11-17): the camera frames the whole middle of the window
// (#body: the view and the docks' room), and the canvas draws only the view's part of that frame (camera.setViewOffset). A dock coming out or going
// changes which part is drawn, never what the camera sees: nothing jumps, and nothing under a dock is drawn. (While a panel slides, style.css lays it
// over the view, so the view keeps its size until the slide ends.)
let sized = "";
export function resize() {
  const r = canvas.parentElement.getBoundingClientRect();
  const all = canvas.parentElement.parentElement ? canvas.parentElement.parentElement.getBoundingClientRect() : r;
  const pr = Math.round(pixelRatio() * 100) / 100;
  const fw = Math.max(r.width, all.width), fh = Math.max(1, r.height), x = Math.max(0, r.left - all.left);
  const key = `${Math.round(r.width)}x${Math.round(r.height)}@${pr}|${Math.round(fw)}+${Math.round(x)}`;
  if (key === sized) return false;
  sized = key;
  if (renderer.getPixelRatio() !== pr) renderer.setPixelRatio(pr);
  renderer.setSize(r.width, r.height, false);
  camera.aspect = fw / fh;
  if (Math.round(fw) > Math.round(r.width)) camera.setViewOffset(fw, fh, x, 0, r.width, fh);
  else camera.clearViewOffset();
  camera.updateProjectionMatrix();
  return true;
}

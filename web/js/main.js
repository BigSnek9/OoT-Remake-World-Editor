// Entry point: the editor object, the frame loop, resizing and a lost WebGL context.
import * as THREE from "three";
import { S, ENV } from "./state.js";
import { renderer, scene, camera, canvas, sun, sky, sunDir, gameSky, gameFog, post, resize, OVERLAY } from "./core.js";
import { water } from "./materials.js";
import { moveCamera, showCamPos, hover } from "./camera.js";
import { start, reload, toast } from "./shell.js";
import { editor } from "./editor.js";
import { overlayTick } from "./logic.js";
import { initMaker } from "./maker/index.js";
import { initDocks } from "./docks.js";
import { perfFrame, initPerf } from "./perf.js";
import { tick as livingTick, living } from "./living.js";
import { tickFlame } from "./flame.js";
import { initTips } from "./tips.js";
import { renderHighlights } from "./highlight.js";
import { tickShadow } from "./shadow.js";
import { gfxTick } from "./gfx.js";
import { tickGrass } from "./grass.js";
import { initGuides, tickGuides } from "./guides.js";
import { initContents, tickContents } from "./contents.js";
import { initWires, tickWires } from "./wires.js";
import { dungeonHaze } from "./lighting.js";

window.editor = editor;

let last = performance.now(), lost = false;
// A PAGE OVER THE VIEW (Logic in place, NPC Dialogue, Brain, Models, Studio: each solid, each sets its body class while it shows): the level under
// it is not drawn. It was, every frame: 96 ms a frame for Hyrule Field child under the Studio, 2026-11-19. Kept as one flag, set when the body's
// classes change, not looked up each frame. (The Logic graph popped out into a window sets no class: the view shows, and is drawn)
const COVERS = ["lg-open", "dgs-open", "brn-open", "mdl-open", "std-open"];
let covered = false;
new MutationObserver(() => { covered = COVERS.some((k) => document.body.classList.contains(k)); }).observe(document.body, { attributes: true, attributeFilter: ["class"] });
function tick(now) {
  requestAnimationFrame(tick);
  const dt = Math.min(0.25, (now - last) / 1000);   // (a slow frame still moves the camera its full way; a stall does not jump)
  last = now;
  if (lost) return;
  moveCamera(dt);
  showCamPos();
  if (water.normalMap) water.normalMap.offset.set(now * 0.000012, now * 0.000007);
  gfxTick(dt);   // (time running: Graphics ▸ Time)
  if (covered) return;   // (a page over the whole view: the level is not drawn under it, nor its overlays, grass or characters moved)
  if (S.look !== "game" && sky.visible && ENV.light && ENV.light.hasSky) fogFromSky(true);   // (the view distance's edge fades to the sky)
  if (S.look === "game") {   // (the sun's shadow box follows what the camera looks at, snapped to its texels)
    const c = camera.position.clone().addScaledVector(camera.getWorldDirection(new THREE.Vector3()), 55);
    const texel = 180 / 2048;
    c.set(Math.round(c.x / texel) * texel, Math.round(c.y / texel) * texel, Math.round(c.z / texel) * texel);
    sun.target.position.copy(c);
    sun.position.copy(c).addScaledVector(sunDir, 400);
    if (ENV.light && ENV.light.hasSky) fogFromSky(false);   // (the haze takes the sky's colour along the view, near the horizon)
    else dungeonHaze();   // (no sky: the haze takes the baked light around the camera)
  }
  sky.position.copy(camera.position);
  camera.updateMatrixWorld();
  overlayTick();   // (chips, count bubbles, a selected volume's near face: only when the camera moved)
  hover();
  tickShadow();   // (the grabbed piece's shadow and drop line)
  tickGuides();   // (enemies' guard rings and patrol lines: made again only when one changed)
  tickContents();   // (the badge over each chest: what it holds)
  tickWires(now);   // (the When … then … wires of the selected or hovered piece, or all: MAKER 30)
  tickGrass();   // (the grass near the camera)
  livingTick(now);   // (characters' idle poses: bone textures for this moment)
  tickFlame(now, living.on);   // (the fire walls' flame clock: runs with the Living switch, else still)
  const t0 = performance.now();
  drawFrame();
  perfFrame(now, performance.now() - t0);
}
function drawFrame() {
  if (S.look === "game" && ENV.light && S.quality === "full") {
    camera.layers.disable(OVERLAY);
    post.render(renderer, scene, camera, ENV.light.exposure, ENV.light.wb);
    overlaysAfterPost();
  } else renderer.render(scene, camera);
  renderHighlights(renderer, camera);   // (the editing tools' hover / grab outlines, over the frame)
}
// (a new size clears the canvas: drawn again at once, not on the next frame, so a dock coming out or going never shows a black view)
// (covered by a page: drawn when it goes)
function resized() { if (resize() && !lost && !covered) { try { camera.updateMatrixWorld(); drawFrame(); } catch (e) { /* (the next frame draws it) */ } } }
// the overlays over the lit frame, as they are (core.js OVERLAY): no clearing, no background, no shadow pass
function overlaysAfterPost() {
  camera.layers.set(OVERLAY);
  const bg = scene.background, shadows = renderer.shadowMap.autoUpdate, clear = renderer.autoClear;
  scene.background = null; renderer.shadowMap.autoUpdate = false; renderer.autoClear = false;
  renderer.render(scene, camera);
  scene.background = bg; renderer.shadowMap.autoUpdate = shadows; renderer.autoClear = clear;
  camera.layers.set(0);
  camera.layers.enable(OVERLAY);
}
// the fog's colour: the sky's light along the view, just above the horizon; outside the Game look the sky draws itself
// tone-mapped (sky.js toDisplay), so the fog takes the same curve (before the output's sRGB step)
const aces = (x) => Math.min(1, Math.max(0, x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14)));
function fogFromSky(display) {
  const f = camera.getWorldDirection(new THREE.Vector3());
  f.y = 0.04;
  const L = gameSky.radiance(f.normalize());
  if (!display) { gameFog.color.setRGB(L.x, L.y, L.z); return; }
  const e = ENV.light.exposure, wb = ENV.light.wb || { x: 1, y: 1, z: 1 };
  gameFog.color.setRGB(aces(L.x * e * wb.x), aces(L.y * e * wb.y), aces(L.z * e * wb.z));
}
addEventListener("resize", resized);
new ResizeObserver(resized).observe(canvas.parentElement);
// (a dock's panel in, or about to slide out: the view's part of the frame changes then; said outright, not only by the observer, which waits for a frame)
addEventListener("dock:settled", resized);
addEventListener("dock:changed", resized);

// The GPU can be taken away (the game running beside the editor, a driver reset): stop drawing, and load the area
// again when it comes back, rather than leaving a black view.
canvas.addEventListener("webglcontextlost", (e) => {
  e.preventDefault();
  lost = true;
  toast("Graphics card reset: the view will come back.", "warn", { ms: 8000 });
});
canvas.addEventListener("webglcontextrestored", () => {
  lost = false;
  if (post.dispose) post.dispose();
  reload();
});

requestAnimationFrame(tick);
// the editing modules (web\js\edit\index.js) load first when present, so they hear the first layout:loaded;
// without them the app is a complete read-only viewer
async function boot() {
  let edit = null;
  try { edit = await import("./edit/index.js"); } catch (e) {
    if (!/Failed to fetch|Importing a module script failed|404|error loading dynamically imported module/i.test(String(e && e.message))) {
      console.error("editing modules failed to load:", e);
      toast(`Editing tools didn't load: ${e.message}`, "warn", { ms: 10000 });
    }
  }
  if (edit && typeof edit.install === "function") {
    try { edit.install(editor); } catch (e) {
      console.error("editing tools failed to start:", e);
      toast(`Editing tools didn't start: ${e.message}`, "warn", { ms: 10000 });
    }
  }
  initDocks();
  initPerf();
  initTips();
  initGuides();
  initContents();
  initWires();
  try { initMaker(editor); } catch (e) { console.error("The Maker failed to start:", e); }
  await start();
}
boot().catch((e) => {
  console.error(e);
  toast("The editor couldn't start. Reload it to try again.", "error", { detail: e && e.message, actions: [{ label: "Reload", fn: () => location.reload() }] });
});

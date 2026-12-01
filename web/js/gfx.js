// Graphics settings (MAKER.md 15), per browser: how far you can see, shadows, and time running. The Graphics drop-down
// (maker/camtools.js paintView) shows them with the sharpness, lighting and live-world switches.
// - View distance: Far / Normal / Near. The camera stops drawing at that distance (whatever is beyond is skipped: less
//   work), and the fog fades the last third out to the sky's colour so the edge is never seen (core.js's fog chunk).
// - Shadows: the sun's shadows in the Game look at Best detail (off: no shadow map is drawn).
// - Time: the hour runs (one game hour every 20 seconds) or stands still; the sky and light follow twice a second.
import { ENV, local, emit } from "./state.js";
import { camera, editorFog, gameFog, gameSky } from "./core.js";
import { applyEnv } from "./lighting.js";

export const VIEW = { far: 4000, normal: 1500, near: 600 };
const SECS_PER_HOUR = 20;
export const gfx = {
  view: VIEW[local.get("gfx.view", "far")] ? local.get("gfx.view", "far") : "far",
  shadows: local.get("gfx.shadows", true) !== false,
  timeRun: local.get("gfx.timeRun", false) === true,
};
export function applyView() {
  const d = VIEW[gfx.view];
  camera.far = d * 1.05;
  camera.updateProjectionMatrix();
  editorFog.far = gameFog.far = d;
}
export function setView(v) {
  if (!VIEW[v] || v === gfx.view) return;
  gfx.view = v;
  local.set("gfx.view", v);
  applyView();
  emit("gfx:changed", { view: v });
}
export function setShadows(on) {
  gfx.shadows = !!on;
  local.set("gfx.shadows", gfx.shadows);
  applyEnv();
  emit("gfx:changed", { shadows: gfx.shadows });
}
export function setTimeRun(on) {
  gfx.timeRun = !!on;
  local.set("gfx.timeRun", gfx.timeRun);
  if (!on) local.set("hour", ENV.hour);
  emit("gfx:changed", { timeRun: gfx.timeRun });
}
// (each frame, from main.js)
let since = 0, saved = 0;
export function gfxTick(dt) {
  if (!gfx.timeRun || !gameSky.hasTimes()) return;
  ENV.hour = (ENV.hour + dt / SECS_PER_HOUR) % 24;
  since += dt; saved += dt;
  if (since >= 0.5) { since = 0; applyEnv(); emit("time:tick", { hour: ENV.hour }); }
  if (saved >= 5) { saved = 0; local.set("hour", ENV.hour); }
}
applyView();

// The Maker toolbar's view, camera and help (once messy, out of style FOV and speed controls, then the view options folded into
// one tidy View button): square icon buttons beside the editing tools' Magnets / Grid / Follow ground, in the
// same style, in two clusters: 3D Render & Camera (#camtools) and ? (#helptools).
// - 3D Render & Camera (2026-11-23: the Shaders and Camera drop-downs made one): hovering opens a drop-down (like Grid's) with the camera's FOV,
//   Speed and Resolution as sliders in the toolbar's colours, then Time, Picture (Distance, Lighting, Sun shadows) and Live world.
// - (no Recenter button: H still recenters, camera.recenter)
// - "?": the Controls window (UI_DESIGN.md B1, win.js): movable, remembers its place, Esc closes it. Camera and piece
//   bar keys are the viewer's own list; the editing keys come from the editing tools' input.bindings() (editor.changes.input), so
//   the window always says what the keys do now. It opens once by itself for 6 s the first time Maker opens.
// The values live in camera.js (setFov / setSpeed / paintCam; per browser "maker.fov", "maker.speed").
import { $, el, local, S, ENV, on } from "../state.js";
import { canvas, setResScale, resShare, gameSky } from "../core.js";
import { setLook, setHour } from "../lens.js";
import { gfx, setView, setShadows, setTimeRun } from "../gfx.js";
import { living } from "../living.js";
import { grassReady, grassOn, setGrass } from "../grass.js";
import { hourText } from "../lighting.js";
import { perfReadout, setReadout } from "../perf.js";
import { makeWindow } from "../win.js";
import { editorRef } from "../editorref.js";
import { setFov, setSpeed, paintCam } from "../camera.js";
import { hoverGroup, pinOnClick } from "./toolbar.js";
import { openKeybinds, keybindsWindow } from "./keybinds.js";
import { helpMark } from "../tips.js";

const ICONS = {
  camera: '<rect x="1.5" y="4.5" width="9.5" height="7.5" rx="1.6"/><path d="M11 7.2l3.5-2v6.1L11 9.3"/><circle cx="6.2" cy="8.25" r="1.7"/>',
  recenter: '<circle cx="8" cy="8" r="4.6"/><circle cx="8" cy="8" r="1.3" fill="currentColor"/><path d="M8 1v2.4M8 12.6V15M1 8h2.4M12.6 8H15"/>',
  layers: '<path d="M8 1.8l6.3 3.4L8 8.6 1.7 5.2z"/><path d="M1.7 8.2L8 11.6l6.3-3.4"/><path d="M1.7 11.1L8 14.5l6.3-3.4"/>',
  help: '<circle cx="8" cy="8" r="6.5"/><path d="M6.1 6.2a1.95 1.95 0 1 1 2.75 1.8c-.55.25-.85.65-.85 1.2v.55"/><circle cx="8" cy="11.6" r=".75" fill="currentColor" stroke="none"/>',
};
// the "?" button: the Keybinds window (keybinds.js: every key, each one changeable; it was the Controls window, read only)
export const openControls = (on = true) => openKeybinds(on);
const controlsWindow = () => keybindsWindow();
const SEEN = "maker.helpSeen";

// a square icon button of the status bar
export function btn(icon, name, tip, key) {
  const b = el("button", "tbtn oe-btn");
  b.type = "button";
  b.setAttribute("aria-label", name);
  b.dataset.tip = tip;
  if (key) b.dataset.key = key;
  b.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${ICONS[icon]}</svg><span class="tbl">${name}</span>`;
  return b;
}
// (no tooltips that only repeat what the setting already says: a design decision, 2026-11-17. The rows of the
// Graphics and Camera drop-downs have none, only a greyed row says why)
function slider(id, label, min, max, set) {
  const row = el("label", "tsub-row tslider");
  const r = el("input");
  r.type = "range"; r.id = id + "range"; r.min = min; r.max = max; r.step = 1;
  r.setAttribute("aria-label", label);
  r.oninput = () => set(+r.value);
  r.addEventListener("keydown", (e) => e.stopPropagation());   // (arrow keys move the slider, not the camera)
  const v = el("span", "tval");
  v.id = id + "txt";
  row.append(el("span", "tname", label), r, v);
  return row;
}
// Resolution: the share of the screen's sharp resolution the view is drawn at, 25 to 100% (core.js setResScale). While it is dragged the picture
// follows once a frame (a new size of the drawing buffer each time, not each input event); until it is first moved it shows Auto's share.
function resRow() {
  const row = slider("res", "Resolution", 25, 100, () => {});
  const r = row.querySelector("input"), v = row.querySelector(".tval");
  r.step = 5;
  let want = 0, raf = 0;
  const show = (pct) => { r.style.setProperty("--p", ((pct - 25) / 75 * 100).toFixed(1) + "%"); v.textContent = pct + "%"; };
  r.oninput = () => {
    want = +r.value;
    show(want);
    if (!raf) raf = requestAnimationFrame(() => { raf = 0; setResScale(want / 100); });
  };
  r.onchange = () => { if (raf) { cancelAnimationFrame(raf); raf = 0; } setResScale(+r.value / 100); };      // (the last place, even when no frame came)
  const paint = () => { if (document.activeElement === r) return; const pct = Math.round(resShare() * 100); r.value = pct; show(pct); };
  paint();
  return { row, paint };
}
const back = (e) => { e.currentTarget.blur(); canvas.focus(); };
// a row of choices in a drop-down (the toolbar's own segmented control)
function choices(label, items, value, pick) {
  const row = el("div", "tsub-row tchoice");
  const seg = el("div", "tseg");
  seg.setAttribute("role", "group");
  seg.setAttribute("aria-label", label);
  for (const [v, text] of items) {
    const b = el("button", v === value ? "on" : "", text);
    b.type = "button";
    b.setAttribute("aria-pressed", String(v === value));
    b.onclick = () => pick(v);
    seg.append(b);
  }
  row.append(el("span", "tname", label), seg);
  return row;
}
// ---------- the Graphics drop-down (MAKER.md 15): Time, Picture, Live world ----------
// (this menu once had big hover boxes with walls of text; everything is kept short, one or two words where it
// can be, the tooltips basic: a design decision, 2026-11-17. A label of one or two words; a tooltip only where the label does not say it, a few words)
// a switch row (the toolbar's own switch)
function switchRow(icon, label, on, flip, tip, disabled) {
  const b = el("button", "tbtn oe-btn tswitch" + (on ? " oe-on" : ""));
  b.type = "button";
  b.setAttribute("aria-pressed", String(!!on));
  if (tip && disabled) b.dataset.tip = tip;      // (only a greyed row says why)
  else b.dataset.notip = "1";
  b.disabled = !!disabled;
  b.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${SW[icon]}</svg><span class="tbl">${label}</span>`;
  b.onclick = flip;
  const row = el("div", "tsub-row");
  row.append(b);
  return row;
}
const SW = {
  shadows: '<circle cx="8" cy="8" r="5.6"/><path d="M8 2.4a5.6 5.6 0 0 1 0 11.2z" fill="currentColor"/>',
  anim: '<circle cx="8" cy="3.4" r="1.6"/><path d="M8 5.4v4.2M8 9.6l-2.6 4.4M8 9.6l2.6 4.4M4.4 7.2l3.6-1.2 3.6 1.2"/>',
  grass: '<path d="M2 14.2h12M4 14.2C4 10.6 3 8.4 1.8 7M6.4 14.2c0-4.4.4-7.6 1.6-10.4M9.6 14.2c0-3.4.8-5.8 2.6-7.6M12.4 14.2c0-2 .6-3.4 1.8-4.4"/>',
  fps: '<path d="M1.5 12.5h13M3.5 10l2.6-3 2.4 2 3.9-5"/>',
  walls: '<rect x="2.5" y="3" width="11" height="10" rx="0.6" stroke-dasharray="2 1.6"/><path d="M2.5 8h11M8 3v5M5.2 8v5M10.8 8v5" opacity="0.55"/>',
  triggers: '<rect x="2.5" y="3.5" width="11" height="9" rx="0.8"/><path d="M5.2 8h4.2M7.6 6l2 2-2 2"/>',
  wires: '<circle cx="3.2" cy="12.2" r="1.8"/><circle cx="12.8" cy="3.8" r="1.8"/><path d="M4.6 10.8l1.4-1.4M7.4 8l1.2-1.2M10 5.4l1.4-1.4"/>',
};
// the time row: a play / pause button, the hour slider and the time
const PLAY = '<path d="M5 3.2l8 4.8-8 4.8z" fill="currentColor"/>', PAUSE = '<path d="M5.2 3.5v9M10.8 3.5v9"/>';
function timeRow() {
  const row = el("div", "tsub-row ttime");
  const run = el("button", "tbtn oe-btn ttplay" + (gfx.timeRun ? " oe-on" : ""));
  run.type = "button";
  run.dataset.tip = gfx.timeRun ? "Stop" : "Run";
  run.setAttribute("aria-label", run.dataset.tip);
  run.innerHTML = `<svg viewBox="0 0 16 16" aria-hidden="true">${gfx.timeRun ? PAUSE : PLAY}</svg>`;
  run.onclick = () => setTimeRun(!gfx.timeRun);
  const r = el("input", "ttrange");
  r.type = "range"; r.min = 0; r.max = 23.75; r.step = 0.25; r.value = ENV.hour;
  r.setAttribute("aria-label", "Time of day");
  r.addEventListener("keydown", (e) => e.stopPropagation());
  const v = el("span", "tval ttval", hourText(ENV.hour));
  const paint = () => { r.style.setProperty("--p", (ENV.hour / 23.75 * 100).toFixed(1) + "%"); v.textContent = hourText(ENV.hour); };
  r.oninput = () => { setHour(+r.value); paint(); };
  paint();
  row.append(run, r, v);
  return row;
}
// (the time moves while it runs: every open time row follows)
function followTime() {
  for (const r of document.querySelectorAll(".ttime .ttrange")) {
    if (document.activeElement === r) continue;
    r.value = ENV.hour;
    r.style.setProperty("--p", (ENV.hour / 23.75 * 100).toFixed(1) + "%");
    const v = r.parentElement.querySelector(".ttval");
    if (v) v.textContent = hourText(ENV.hour);
  }
}
// the Graphics drop-down's rows, made again whenever it opens or a choice changes (also the advanced editor's: lens.js)
export function paintView(sub) {
  const again = () => paintView(sub);
  const rows = [];
  if (gameSky.hasTimes()) rows.push(el("div", "tsub-h", "Time"), timeRow());
  rows.push(el("div", "tsub-h", "Picture"),      // (no Sharpness row: Camera ▸ Resolution, the slider, sets it)
    choices("Distance", [["far", "Far"], ["normal", "Normal"], ["near", "Near"]],
      gfx.view, (v) => { setView(v); again(); }));
  const lit = choices("Lighting", [["game", "On"], ["tex", "Off"]],
    S.look === "game" ? "game" : "tex", (v) => { setLook(v); again(); });
  // (it was a line "≈ Not exact yet." under Sun shadows, which read as the shadows': now a (?) on Lighting, a design decision, 2026-11-18)
  lit.querySelector(".tname").append(helpMark("The game's own lighting as the editor draws it: close to the game, but not exact."));
  rows.push(lit);
  // (no Detail row, Best / Fast: a design decision, 2026-11-23, as Fast did not work. The lit look is always the full
  // one, state.js S.quality)
  if (S.look === "game") {
    // (the sun's shadows only, lighting.js: a map with no sun (indoors: a dungeon, a house) has none to cast, so the row is greyed there and says
    // why; a design decision, 2026-11-18)
    const noSun = !!(ENV.light && !(ENV.light.sunLux > 0));
    rows.push(switchRow("shadows", "Sun shadows", gfx.shadows && !noSun, () => { setShadows(!gfx.shadows); again(); },
      "No sun in this map (indoors), so nothing casts a sun shadow here.", noSun));
  }
  const ls = living.state();
  rows.push(el("div", "tsub-h", "Live world"),
    switchRow("anim", "Animations", living.on && ls.animServed !== false, () => { living.set(!living.on); again(); },
      ls.animServed === false ? "Not available yet" : "", ls.animServed === false));
  // (no Grass row: the drawn grass is off for everyone, grass.js says why. grassReady / grassOn / setGrass stay for when it comes back)
  rows.push(switchRow("fps", "Show FPS", perfReadout(), () => { setReadout(!perfReadout()); again(); }, ""));
  // (Wires, Triggers, Walls, Other walls: one switch on the status bar now, Hidden Boxes & Wires, toolbar.js; a design decision, 2026-11-17)
  sub.replaceChildren(...rows);
}

export function initCamTools() {
  const bar = $("camtools"), hbar = $("helptools");
  if (!bar || bar.childElementCount) return;
  // 3D RENDER & CAMERA: one drop-down (a design decision, 2026-11-23; they were Shaders and
  // Camera). The camera's FOV, Speed and Resolution on top (made once), then Time, Picture and Live world below (paintView: made again when it
  // opens or a choice changes)
  const cg = el("div", "tgroup");
  const cb = btn("camera", "3D Render & Camera", "");
  cb.dataset.k = "render-camera";
  const sub = el("div", "tsub tview");
  sub.setAttribute("role", "group");
  sub.setAttribute("aria-label", "3D Render & Camera");
  const res = resRow();
  const vsub = el("div", "tview-body");
  sub.append(el("div", "tsub-h", "Camera"),
    slider("fov", "FOV", 40, 100, setFov),
    slider("speed", "Speed", 1, 30, setSpeed),
    res.row, vsub);
  cg.append(cb, sub);
  paintView(vsub);
  const opened = () => { res.paint(); paintView(vsub); };      // (Auto's share follows the window's size: read when the drop-down opens)
  cg.addEventListener("pointerenter", opened);
  cg.addEventListener("focusin", res.paint);
  hoverGroup(cg, cb);
  pinOnClick(cg, cb, opened);
  for (const ev of ["look:changed", "quality:changed", "env:loaded", "living:changed", "grass:changed"]) on(ev, () => paintView(vsub));
  on("gfx:changed", (e) => { if (e && "timeRun" in e) for (const s of document.querySelectorAll(".tview-body")) paintView(s); });
  on("time:tick", followTime);
  // (no Recenter button: a design decision, 2026-11-17. Its key (H, Keybinds) still does it)
  // ?: the Controls window
  const hg = el("div", "tgroup thelpg");
  const hb = btn("help", "Keybinds", "");
  hb.setAttribute("aria-expanded", "false");
  hb.setAttribute("aria-haspopup", "dialog");
  hb.onclick = (e) => { openControls(!controlsWindow().isOpen); back(e); };
  hg.append(hb);
  bar.append(cg);
  (hbar || bar).append(hg);
  paintCam();
  // the first time: the Controls window opens by itself for 6 s (unless the mouse is on it or it was moved)
  if (!local.get(SEEN, false)) {
    local.set(SEEN, true);
    setTimeout(() => {
      const w = openControls(true);
      setTimeout(() => { if (w.isOpen && !w.el.matches(":hover, :focus-within") && !w.state.user) openControls(false); }, 6000);
    }, 900);
  }
}

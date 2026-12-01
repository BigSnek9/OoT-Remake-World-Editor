// The frame readout (optional, per browser): frames a second, frame time, the CPU time of the draw call, draw calls and
// triangles, so a user can say what they see. And the Display menu: resolution and the readout switch.
import { $, el, local } from "./state.js";
import { renderer, RES_SCALES, getResScale, setResScale } from "./core.js";
import { openMenu, segmented, fmtInt } from "./ui.js";

let on = local.get("perfReadout", false), frames = [], renders = [], last = 0, shown = 0, worst = 0;
export function perfFrame(now, renderMs) {
  if (!on) return;
  if (last) { const dt = now - last; frames.push(dt); if (dt > worst) worst = dt; }
  last = now;
  renders.push(renderMs);
  if (now - shown < 500) return;
  shown = now;
  const n = frames.length || 1, avg = frames.reduce((a, b) => a + b, 0) / n, rnd = renders.reduce((a, b) => a + b, 0) / (renders.length || 1);
  const i = renderer.info.render, gl = renderer.getContext();
  const box = $("perf");
  if (box) box.textContent = `${Math.round(1000 / avg)} fps · ${avg.toFixed(1)} ms (worst ${worst.toFixed(0)}) · draw ${rnd.toFixed(1)} ms · ${fmtInt(i.calls)} calls · ${(i.triangles / 1e6).toFixed(2)} M tris · ${gl.drawingBufferWidth}×${gl.drawingBufferHeight}`;
  frames = []; renders = []; worst = 0;
}
export const perfReadout = () => on;
export function setReadout(v) {
  on = !!v;
  local.set("perfReadout", on);
  const box = $("perf");
  if (box) { box.hidden = !on; box.textContent = on ? "measuring…" : ""; }
  last = 0; frames = []; renders = [];
}
const LABEL = { auto: "Auto", 0.5: "50%", 0.75: "75%", 1: "100%", sharp: "Sharp", fast: "Fast" };
export function displayMenu(anchor) {
  openMenu(anchor, (box) => {
    box.append(el("div", "mh", "Resolution"));
    const seg = segmented(RES_SCALES.map((v) => ({ label: LABEL[v], value: v, title: v === "sharp" ? `Full resolution` : v === "auto" ? "Up to 1440p" : `${LABEL[v]} resolution` })),
      getResScale(), (v) => { setResScale(v); for (const b of seg.children) b.setAttribute("aria-pressed", String(b === seg.children[RES_SCALES.indexOf(v)])); }, "seg neutral small");   // (it stays open: a setting)
    seg.style.margin = "4px 8px 8px";
    box.append(seg);
    const gl = renderer.getContext();
    box.append(el("div", "qd dispnote", `Now ${gl.drawingBufferWidth} × ${gl.drawingBufferHeight}`));
    const row = el("label", "disprow");
    const cb = el("input");
    cb.type = "checkbox";
    cb.checked = on;
    cb.onchange = () => setReadout(cb.checked);
    row.append(cb, document.createTextNode(" Frame readout"));
    box.append(row);
  }, { role: "dialog", width: 300, focus: false, alignRight: true });
}
export function initPerf() { setReadout(on); }

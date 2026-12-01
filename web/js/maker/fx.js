// Round 2 (MAKER.md section 7): short game-like feedback in Maker mode, none of it costing a frame. A placed piece pops
// in (its own instance scaled for 220 ms through the scene's on-screen preview, nothing redrawn), a deleted one leaves a
// poof, a snap flashes a ring (the editing tools' "maker:snap" event, when it sends it). Rings and poofs are DOM over the view
// (CSS animations, no WebGL work). No sounds (removed).
import * as THREE from "three";
import { S, el, local, on, objects } from "../state.js";
import { camera, canvas } from "../core.js";
import { maker } from "./api.js";
import { editorRef } from "../editorref.js";

export const fx = { pop, poof, flash };

export function initFx() {
  const where = new Map();   // hash -> last known position (a deleted piece is gone before its event)
  const remember = (h) => { const a = objects.get(h); if (a && a.p) where.set(h, a.p.slice()); };
  on("selection:changed", () => { for (const h of S.selection) remember(h); });
  on("maker:placed", (e) => { if (!maker.active || !e || !e.hash) return; remember(e.hash); pop(e.hash); });
  on("object:changed", (e) => {
    if (!e || !e.hash) return;
    if (e.removed) { const p = where.get(e.hash); where.delete(e.hash); if (maker.active && p) poof(p); }
    else if (where.has(e.hash)) remember(e.hash);
  });
  // (the editing tools' placer: {p: [x,y,z], kind: "magnet" | "grid"} when the held piece locks onto a magnet)
  on("maker:snap", (e) => { if (!maker.active || !e || !Array.isArray(e.p)) return; flash(e.p); });
}

// ---------- the piece pops in ----------
function pop(hash) {
  const sc = editorRef.scene;
  const a = objects.get(hash);
  if (!sc || !sc.preview || !a) return;
  const s0 = (a.s || [1, 1, 1]).slice(), t0 = performance.now(), ms = 220;
  const step = (now) => {
    const k = Math.min(1, (now - t0) / ms);
    if (k >= 1 || !objects.get(hash)) { sc.preview(hash, null); return; }
    // (ease out with a little overshoot: 0.6 -> 1.06 -> 1)
    const c = 1.7, e = 1 + (c + 1) * Math.pow(k - 1, 3) + c * Math.pow(k - 1, 2), f = 0.6 + 0.4 * e;
    sc.preview(hash, { s: s0.map((v) => v * f) });
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---------- DOM effects at a world point ----------
const _v = new THREE.Vector3();
function screenOf(p) {
  _v.set(p[0], p[1], p[2]).project(camera);
  if (_v.z > 1 || _v.z < -1) return null;
  const r = canvas.getBoundingClientRect();
  return [(_v.x + 1) / 2 * r.width, (1 - _v.y) / 2 * r.height];
}
function overlay(cls, p, ms, n = 0) {
  const at = screenOf(p);
  if (!at) return;
  const d = el("div", "fx " + cls);
  d.style.left = at[0] + "px"; d.style.top = at[1] + "px";
  for (let i = 0; i < n; i++) {
    const b = el("i");
    const ang = (i / n) * Math.PI * 2 + Math.random() * 0.5, dist = 26 + Math.random() * 18;
    b.style.setProperty("--dx", Math.cos(ang) * dist + "px");
    b.style.setProperty("--dy", Math.sin(ang) * dist * 0.7 - 10 + "px");
    d.append(b);
  }
  const view = canvas.parentElement;
  view.append(d);
  setTimeout(() => d.remove(), ms);
}
function poof(p) { overlay("poof", [p[0], p[1] + 0.4, p[2]], 600, 8); }
function flash(p) { overlay("snapflash", p, 380); }


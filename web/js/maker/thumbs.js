// Palette pictures: each piece's real model rendered in a small offscreen scene (three-quarter view, soft light,
// transparent background), one per idle moment so the view never stutters. Kept in memory, posted to the server
// (POST /api/thumb, the server) and read from it first next time (GET /api/thumb). A type whose model is not decoded
// resolves to null (the palette then shows the dashed ≈ tile).
import * as THREE from "three";
import { renderer } from "../core.js";
import { api, fetchBig } from "../api.js";
import { parseModels, materialModes, setModes } from "../models.js";
import { loadTexture, keepsAlpha, alphaRef, isPicture, isWater, tintOf } from "../materials.js";
import { isPoison, poisonCardColor } from "../poison.js";

const RT = 384, OUT = 192;   // (rendered at twice the stored size, then shrunk: smooth edges without MSAA)
const cache = new Map();     // type -> Promise<url | null>
const waiting = new Map();   // type -> resolve, still to render
let pumping = false;

export function thumb(type) {
  if (!cache.has(type)) {
    cache.set(type, new Promise((resolve) => {
      fetch(`/api/thumb?type=${encodeURIComponent(type)}`)
        .then((r) => (r.ok && /png/.test(r.headers.get("Content-Type") || "") ? r.blob() : null))
        .catch(() => null)
        .then((b) => {
          if (b) resolve(URL.createObjectURL(b));
          else { waiting.set(type, resolve); pump(); }
        });
    }));
  }
  return cache.get(type);
}

// A SMALL COPY FOR A SMALL SQUARE (a design decision, 2026-11-17): thumbAt(type, px) → the picture at most px across, made once per type and size from the stored one (a resize off the
// page, then a small PNG), so a list row of 22 px decodes and draws a few thousand pixels, not the stored 192 x 192. px at or over the stored size,
// or a browser that cannot resize: the stored picture.
export const THUMB_PX = OUT;
const small = new Map();     // `${type}@${px}` -> Promise<url | null>
export function thumbAt(type, px) {
  px = Math.round(px);
  if (!(px > 0) || px >= OUT) return thumb(type);
  const k = `${type}@${px}`;
  if (!small.has(k)) small.set(k, thumb(type).then((url) => (url ? shrink(url, px).catch(() => url) : null)));
  return small.get(k);
}
async function shrink(url, px) {
  if (typeof createImageBitmap !== "function") return url;
  const blob = await (await fetch(url)).blob();
  const bmp = await createImageBitmap(blob);
  const s = px / Math.max(bmp.width, bmp.height);
  if (s >= 1) { bmp.close && bmp.close(); return url; }
  const w = Math.max(1, Math.round(bmp.width * s)), h = Math.max(1, Math.round(bmp.height * s));
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(bmp, 0, 0, w, h);
  bmp.close && bmp.close();
  const out = await new Promise((ok) => c.toBlob(ok, "image/png"));
  return out ? URL.createObjectURL(out) : url;
}

const idle = (fn) => (window.requestIdleCallback ? requestIdleCallback(fn, { timeout: 1500 }) : setTimeout(fn, 60));

// the shapes of every waiting type in one request, then one render per idle moment
async function pump() {
  if (pumping) return;
  pumping = true;
  try {
    await new Promise((ok) => setTimeout(ok, 30));   // (gather the tiles shown together)
    while (waiting.size) {
      const batch = [...waiting.keys()].slice(0, 24);
      let geos = new Map();
      try {
        const r = await fetchBig(`/api/models?types=${encodeURIComponent(batch.join(","))}`);
        if (r.ok) { geos = parseModels(await r.arrayBuffer()).geos; setModes(geos, await materialModes([...geos.keys()])); }
      } catch (e) { console.warn("thumbnail shapes", e); }
      for (const t of batch) {
        const resolve = waiting.get(t);
        waiting.delete(t);
        const g = geos.get(t);
        if (!g) { resolve(null); continue; }
        await new Promise((ok) => idle(ok));
        let url = null;
        try { url = await render(t, g); } catch (e) { console.warn("thumbnail", t, e); }
        g.dispose();
        resolve(url);
      }
    }
  } finally { pumping = false; }
}

let rt = null;
// the model in a small scene of its own: its textures, soft light, a camera in three-quarter view. The model turns about its middle (pivot.rotation.y)
async function sceneOf(geo) {
  // materials: the model's own textures (alpha-cut ones cut out), soft hemisphere and key light
  const mats = await Promise.all(geo.userData.textures.map(async (x) => {
    const m = new THREE.MeshLambertMaterial({ color: x.tex === "@terrain" ? 0x7d7350 : isWater(x.tex) ? 0x1d5868 : isPoison(x.tex) ? poisonCardColor(x.tex) : x.tex ? 0xffffff : 0x9a9a9a });
    if (/^@(add|shade):/.test(x.tex) || x.tex === "@watervol") m.visible = false;   // (an eye's shell and shadow: too small to show on a card; a water volume box)
    if (isPicture(x.tex)) {
      const r = await loadTexture(x.tex);
      if (r) { m.map = r.t; if (r.cut && !keepsAlpha(x.mode)) { m.alphaTest = alphaRef(x.mode); m.side = THREE.DoubleSide; } }
      const tint = tintOf(x.tex)[1];   // (a kind in its own colour: a Blue Bubble. oot/variant.py)
      if (tint) m.color.set("#" + tint);
    }
    return m;
  }));
  const scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xeef2ff, 0x5a5048, 2.0));
  const key = new THREE.DirectionalLight(0xffffff, 1.6);
  key.position.set(0.7, 1, 0.9);
  scene.add(key);
  const mesh = new THREE.Mesh(geo, mats.length ? mats : new THREE.MeshLambertMaterial({ color: 0x9a9a9a }));
  geo.computeBoundingBox();
  const box = geo.boundingBox, c = box.getCenter(new THREE.Vector3()), size = box.getSize(new THREE.Vector3());
  const pivot = new THREE.Group();
  pivot.position.copy(c);
  mesh.position.copy(c).negate();
  pivot.add(mesh);
  scene.add(pivot);
  const radius = Math.max(0.05, size.length() / 2);
  const cam = new THREE.PerspectiveCamera(30, 1, radius / 50, radius * 50);
  const dir = new THREE.Vector3(0.75, 0.6, 1).normalize();   // (three-quarter view from the front right, a little above)
  cam.position.copy(c).addScaledVector(dir, (radius / Math.sin(THREE.MathUtils.degToRad(15))) * 1.02);
  cam.lookAt(c);
  return { scene, cam, pivot, mats };
}
// one frame of a scene into a render target, read back as rows top first (GL rows start at the bottom)
function shoot(target, n, scene, cam) {
  const was = { target: renderer.getRenderTarget(), color: renderer.getClearColor(new THREE.Color()), alpha: renderer.getClearAlpha(), shadows: renderer.shadowMap.autoUpdate };
  const px = new Uint8Array(n * n * 4);
  try {
    renderer.shadowMap.autoUpdate = false;
    renderer.setRenderTarget(target);
    renderer.setClearColor(0x000000, 0);
    renderer.clear();
    renderer.render(scene, cam);
    renderer.readRenderTargetPixels(target, 0, 0, n, n, px);
  } finally {
    renderer.setRenderTarget(was.target);
    renderer.setClearColor(was.color, was.alpha);
    renderer.shadowMap.autoUpdate = was.shadows;
  }
  const img = new ImageData(n, n), row = n * 4;
  for (let y = 0; y < n; y++) img.data.set(px.subarray((n - 1 - y) * row, (n - y) * row), y * row);
  return img;
}
async function render(type, geo) {
  const { scene, cam, mats } = await sceneOf(geo);

  if (!rt) { rt = new THREE.WebGLRenderTarget(RT, RT); rt.texture.colorSpace = THREE.SRGBColorSpace; }   // (sRGB target: the bytes come out as shown)
  let img;
  try { img = shoot(rt, RT, scene, cam); } finally { for (const m of mats) m.dispose(); }   // (textures stay: the area's cache owns them)
  // shrink, PNG
  const big = document.createElement("canvas");
  big.width = big.height = RT;
  big.getContext("2d").putImageData(img, 0, 0);
  const out = document.createElement("canvas");
  out.width = out.height = OUT;
  const ctx = out.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(big, 0, 0, OUT, OUT);
  const blob = await new Promise((ok) => out.toBlob(ok, "image/png"));
  if (!blob) return null;
  store(type, blob);
  return URL.createObjectURL(blob);
}

// THE TURNING MODEL (a design decision, 2026-11-17): spinner(type) → a
// promise of {draw(canvas, angle), size} or null (no model). draw puts one frame, the model turned by angle (radians), on a canvas of `size` px. The last
// few are kept, so going back over a row is instant; older ones give their shapes back.
const SPIN = 256, spins = new Map();      // type -> Promise<spinner | null>
let srt = null;
export function spinner(type) {
  if (spins.has(type)) { const p = spins.get(type); spins.delete(type); spins.set(type, p); return p; }   // (the newest last)
  const made = (async () => {
    const r = await fetchBig(`/api/models?types=${encodeURIComponent(type)}`);
    if (!r.ok) return null;
    const geos = parseModels(await r.arrayBuffer()).geos;
    setModes(geos, await materialModes([...geos.keys()]));
    const geo = geos.get(type);
    for (const [t, g] of geos) if (t !== type) g.dispose();
    if (!geo) return null;
    const s = await sceneOf(geo);
    return {
      size: SPIN,
      draw(canvas, angle) {
        if (!srt) { srt = new THREE.WebGLRenderTarget(SPIN, SPIN); srt.texture.colorSpace = THREE.SRGBColorSpace; }
        s.pivot.rotation.y = angle;
        canvas.getContext("2d").putImageData(shoot(srt, SPIN, s.scene, s.cam), 0, 0);
      },
      dispose() { geo.dispose(); for (const m of s.mats) m.dispose(); },
    };
  })().catch((e) => { console.warn("model window", type, e); return null; });
  spins.set(type, made);
  while (spins.size > 8) { const [old, p] = spins.entries().next().value; spins.delete(old); p.then((x) => x && x.dispose()); }
  return made;
}

// (to the server's picture cache; a refusal only means it is rendered again next session)
async function store(type, blob) {
  try {
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    await api.post(`/api/thumb?type=${encodeURIComponent(type)}`, { png: btoa(s) });
  } catch (e) { /* (no thumb route, or refused) */ }
}

// Lighting: the hour's sky and light (sky.js palettes), the Game view's look, baked lightmaps and light probes.
import * as THREE from "three";
import { S, ENV, $, emit } from "./state.js";
import { renderer, scene, camera, hemi, sun, sky, sunDir, gameSky, gameFog, grid, editorFog, editorBackground } from "./core.js";
import { waterMaterial, waterVolume, isWater, litMaterial, eyeLayer, modeKey, plainMaterial } from "./materials.js";
import { isPoison, poisonMaterial } from "./poison.js";
import { fetchBig } from "./api.js";
import { draw } from "./scene.js";
import { gfx } from "./gfx.js";

const hide = (id, h) => { const e = $(id); if (e) e.hidden = h; };

export function applyEnv() {   // the hour's palette -> sky, lights, haze (and the light it gives, when the Game view is on)
  const game = S.look === "game";
  const L = (ENV.light = gameSky.update(ENV.hour, ENV.weather, camera.position.y));
  sunDir.copy(L.sunDir);
  sky.visible = S.look !== "role" && L.hasSky;
  gameSky.u.uDisplay.value = game ? 0 : 1;
  hide("qualitybox", !game);
  renderer.toneMapping = THREE.NoToneMapping;
  if (!game) { gameFog.near = 0; emit("env:changed", { hour: ENV.hour, weather: ENV.weather }); return; }
  const full = S.quality === "full";
  const fill = L.sunLux <= 0;   // (no sun: lit by its baked light (Full quality), and a plain fill for the rest)
  sun.color.copy(L.sunColor);
  sun.intensity = L.sunLux;
  sun.castShadow = !fill && full && gfx.shadows;
  // baked light: the sky's component per unit of the sky's light on level ground (from the sky's radiance), the sun's
  // bounce per unit of the sun's light (lux, its colour)
  BAKE_U.uBakeK1.value.copy(L.hasSky ? skyIrradiance() : new THREE.Vector3());
  PROBE_U.uSkyL.value.copy(BAKE_U.uBakeK1.value).multiplyScalar(1 / Math.PI);
  BAKE_U.uBakeK2.value.set(L.sunColor.r, L.sunColor.g, L.sunColor.b).multiplyScalar(L.sunLux);
  gameSky.u.uDisplay.value = full ? 0 : 1;   // (Fast: the sky tone-maps itself; no HDR pass)
  renderer.toneMapping = full ? THREE.NoToneMapping : THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = L.exposure;
  hemi.color.copy(fill ? new THREE.Color(1, 1, 1) : L.hemiTop);
  hemi.groundColor.copy(fill ? new THREE.Color(0.4, 0.4, 0.4) : L.hemiBottom);
  hemi.intensity = fill ? 0.5 * Math.PI / L.exposure : L.hemiLux;
  scene.environment = L.hasSky && full ? gameSky.envMap() : null;
  scene.background = L.hasSky ? null : new THREE.Color(0, 0, 0);
  // (the haze: the atmosphere's scattering at the camera x SfParam_density x SfParam_attenuation. Inferred: attenuation as
  // the scatter fog's distance scale (15 at noon, 30 at dusk, 45-50 at night); without it the haze was about 1/15 of
  // the game's: none to see in Hyrule Field, and the Desert Colossus statue at 160 m was clear where the game hides half)
  gameFog.near = L.hasSky ? gameSky.hazePerMetre() * L.fog.density * L.fog.atten : hazeDensity(L.palette);
  haze.at.set(1e9, 0, 0);
  hide("hourbox", !L.hasSky);
  emit("env:changed", { hour: ENV.hour, weather: ENV.weather });
}
// ---------- a dungeon's haze (no sky): the game's volume fog, lit by the baked probes ----------
// The area's palette turns on volume fog (VolumeFogIsEnabled, VolumeFogParams1) and lights it with the baked probes
// (VolumeFogProbeBakeLightScale). Here: exponential haze whose colour is the average light at the camera (the probes of
// the nearest pieces, component A: the area's own lights) x that scale x the fog's scattered share, so torch-lit rooms haze warm and dark ones stay
// dark. Inferred: the density (2/3 of the view hazed at the fog's FarFadeEnd; the game's density units are not decoded),
// isotropic scattering, its brightness (the scattered share MieDensity / (MieDensity + AbsorptionDensity)), and
// EmissionColor, MieColor, Fog2 and the near / far densities unused.
const haze = { at: new THREE.Vector3(1e9, 0, 0), c: new THREE.Vector3(), has: false };
function hazeDensity(p) {
  const f = p && p.VolumeFogIsEnabled && p.VolumeFogEnableFog1 !== false && p.VolumeFogParams1;
  if (!f) return 0;
  const end = f.FarFadeEnd > 1 ? f.FarFadeEnd : 30;
  return Math.log(3) / end;
}
export function dungeonHaze() {   // (each frame in the Game look without a sky, from main.js; works when the camera moved)
  const L = ENV.light;
  if (!L || L.hasSky || !(gameFog.near > 0)) return;
  const cp = camera.position;
  if (haze.has && cp.distanceToSquared(haze.at) < 1) return;
  haze.at.copy(cp);
  const near = [];   // (the 8 nearest pieces with probes)
  if (PROBE.data) for (const a of S.list) {
    const v = PROBE.data[a.hash];
    if (!v || !a.p) continue;
    const d2 = (a.p[0] - cp.x) ** 2 + (a.p[1] - cp.y) ** 2 + (a.p[2] - cp.z) ** 2;
    if (near.length < 8 || d2 < near[near.length - 1].d2) {
      near.push({ d2, v });
      near.sort((x, y) => x.d2 - y.d2);
      if (near.length > 8) near.pop();
    }
  }
  if (!near.length) { gameFog.color.setRGB(0, 0, 0); return; }
  const c = new THREE.Vector3();
  let w = 0;
  for (const n of near) { const k = 1 / (1 + n.d2); c.x += n.v[0] * k; c.y += n.v[1] * k; c.z += n.v[2] * k; w += k; }
  // (SH band 0 -> the average radiance; x the scattered share of the fog's density: Mie / (Mie + absorption), inferred)
  const f = L.palette.VolumeFogParams1 || {}, mie = f.MieDensity ?? 1, ab = f.AbsorptionDensity ?? 0;
  const scale = 0.282095 * (L.palette.VolumeFogProbeBakeLightScale ?? 1) * (mie / Math.max(1e-3, mie + ab)) / w;
  c.multiplyScalar(scale).max(new THREE.Vector3());
  if (haze.has) haze.c.lerp(c, 0.25); else haze.c.copy(c);
  haze.has = true;
  gameFog.color.setRGB(haze.c.x, haze.c.y, haze.c.z);
}
export function skyIrradiance() {   // the sky's light on level ground: cosine-weighted samples of its radiance (x pi / n)
  const e = new THREE.Vector3();
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
    const u1 = (i + 0.5) / 4, u2 = (j + 0.5) / 4, r = Math.sqrt(u1), ph = 2 * Math.PI * u2;
    e.add(gameSky.radiance(new THREE.Vector3(r * Math.cos(ph), Math.sqrt(1 - u1), r * Math.sin(ph))));
  }
  return e.multiplyScalar(Math.PI / 16);
}
export function applyLook() {
  const game = S.look === "game";
  grid.visible = !game;
  scene.environment = null;
  scene.background = editorBackground;
  renderer.toneMapping = THREE.NoToneMapping;
  hemi.color.set(0xdfe8ff); hemi.groundColor.set(0x3a3328);
  hemi.intensity = 1.6;
  sun.intensity = 1.4;
  sun.color.set(0xffffff);
  sun.castShadow = false;
  if (!game) { sun.position.set(0.4, 1, 0.3); sun.target.position.set(0, 0, 0); }
  applyEnv();
  scene.fog = game || sky.visible ? gameFog : editorFog;   // (with the sky: no haze outside the Game look, only the view distance's edge in the sky's colour)
}
// (each of the three says how it went, for the loading card's Light steps: "done", "none" (this set has none) or "fail")
export async function loadEnv(set, signal) {
  let r;
  try { r = await fetchBig(`/api/env?set=${encodeURIComponent(set)}`, { signal }); } catch (e) { if (e.name !== "AbortError") console.warn("env", e); return "fail"; }
  if (set !== S.set) return;
  gameSky.setData(r.status === 200 ? await r.json() : null);
  if (set !== S.set) return;
  hide("hourbox", !gameSky.hasTimes());
  const w = $("weather");
  if (w) w.disabled = !(gameSky.data && gameSky.data.cloudy && gameSky.data.cloudy.entries.length
    && gameSky.data.cloudy.file !== gameSky.data.bluesky?.file);
  applyLook();
  emit("env:loaded", { set });
  return r.status === 200 ? "done" : r.status === 204 ? "none" : "fail";
}
export const hourText = (h) => `${String(Math.floor(h)).padStart(2, "0")}:${String(Math.round((h % 1) * 60)).padStart(2, "0")}`;

// ---------- baked light (server.py /api/bake, oot/bake.py) ----------
// The game's lightmaps: per bake cell an atlas, each object instance a patch of it per material. Three light components,
// each an HDR colour (L0) and a direction (L1, mono SH): 0 the area's own lights (absolute), 1 the sky's light, 2 the
// sun's bounced light (both per unit of that light, scaled here by the hour's sky and sun). Approximate: what each
// component is (read from their values), the L1 weighting (1 + 2 d.n) and the units; the game's shader is not decoded.
// Plus the cell's ambient occlusion, used to darken reflections. Only in the Game view at Full quality.
export const BAKE_SLOTS = 4;
export const BAKE = { data: null, set: null, cells: new Map(), geos: new Map() };
const bakeMats = new Map();
// (K0, the area's own lights: x 1, the scale the probes use for the same component. It was x pi, never matched to the
// game: dungeons came out about three times too bright; the Spirit Temple entrance now matches a shot of the game)
export const BAKE_U = { uBakeK0: { value: new THREE.Vector3(1, 1, 1) }, uBakeK1: { value: new THREE.Vector3() },
  uBakeK2: { value: new THREE.Vector3() } };
export function disposeBake() {
  for (const c of BAKE.cells.values()) c.then((t) => t && Object.values(t).forEach((x) => x && x.dispose()));
  for (const m of bakeMats.values()) m.dispose();
  for (const e of BAKE.geos.values()) disposeOwnGeo(e.geo, "bakeST");
  Object.assign(BAKE, { data: null, set: null, cells: new Map(), geos: new Map() });
  bakeMats.clear();
}
export async function loadBake(set, signal) {
  disposeBake();
  BAKE.set = set;
  let d;
  try {
    const r = await fetchBig(`/api/bake?set=${encodeURIComponent(set)}`, { signal });
    if (set !== S.set) return;
    if (!r.ok) return r.status === 404 || r.status === 204 ? "none" : "fail";
    d = await r.json();
  } catch (e) { if (e.name !== "AbortError") console.warn("bake", e); return "fail"; }
  if (set !== S.set || BAKE.set !== set) return;
  BAKE.info = { gpuBytes: d.gpuBytes || 0, cells: d.cells.length };
  emit("bake:loaded", { set, gpuBytes: d.gpuBytes || 0, cells: d.cells.length });
  if (!d.cells.length) return "none";
  BAKE.data = d;
  if (S.look === "game") draw();
  return "done";
}
const BAKE_FORMAT = { bc5: THREE.RED_GREEN_RGTC2_Format, bc6h: THREE.RGB_BPTC_UNSIGNED_Format, bc7: THREE.RGBA_BPTC_Format };
async function bakeTexture(name) {   // the GPU blocks as they are: the GPU decodes them (no loss)
  if (!name) return null;
  const buf = await (await fetchBig(`/api/baketex?name=${encodeURIComponent(name)}`)).arrayBuffer();
  const n = new DataView(buf).getUint32(0, true);
  const h = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  const data = new Uint8Array(buf, 4 + n, h.layerBytes * h.layers);
  const mip = [{ data, width: h.width, height: h.height }];
  const t = h.layers > 1 ? new THREE.CompressedArrayTexture(mip, h.width, h.height, h.layers, BAKE_FORMAT[h.format])
    : new THREE.CompressedTexture(mip, h.width, h.height, BAKE_FORMAT[h.format]);
  t.minFilter = t.magFilter = THREE.LinearFilter;
  t.generateMipmaps = false;
  t.colorSpace = THREE.NoColorSpace;
  t.needsUpdate = true;
  return t;
}
function bakeCell(ci) {
  if (!BAKE.cells.has(ci)) {
    const tex = BAKE.data.cells[ci].tex, set = BAKE.set;
    BAKE.cells.set(ci, Promise.all([bakeTexture(tex.uf), bakeTexture(tex.un), bakeTexture(tex.d0)])
      .then(([l0, l1, ao]) => {
        const t = { l0, l1, ao };
        if (BAKE.set !== set) { Object.values(t).forEach((x) => x && x.dispose()); return null; }   // (the area was left)
        return t;
      }).catch((e) => { console.warn("bake cell", ci, e); return null; }));
  }
  return BAKE.cells.get(ci);
}
const BAKE_VERT_HEAD = `attribute vec2 bakeUv; attribute float bakeMat; attribute vec4 bakeST0, bakeST1, bakeST2, bakeST3;
varying vec2 vBakeUv; varying float vBakeOn;
`;
const BAKE_VERT = `
  vec4 bst = bakeMat < 0.5 ? bakeST0 : bakeMat < 1.5 ? bakeST1 : bakeMat < 2.5 ? bakeST2 : bakeST3;
  vBakeOn = (bakeMat > -0.5 && bst.z > 0.0) ? 1.0 : 0.0;
  vBakeUv = bakeUv * bst.zw + bst.xy;
`;
const BAKE_FRAG_HEAD = `precision highp sampler2DArray;
uniform sampler2DArray uBakeL0, uBakeL1; uniform sampler2D uBakeAO; uniform float uBakeReady;
uniform vec3 uBakeK0, uBakeK1, uBakeK2; varying vec2 vBakeUv; varying float vBakeOn;
`;
const BAKE_FRAG = `
#if defined( RE_IndirectDiffuse )
  if (vBakeOn * uBakeReady > 0.5) {   // (the baked light replaces the sky and fill light; the sun stays live)
    vec3 wn = inverseTransformDirection(geometryNormal, viewMatrix), e = vec3(0.0);
    for (int c = 0; c < 3; c++) {
      vec3 l0 = texture(uBakeL0, vec3(vBakeUv, float(c))).rgb;
      vec3 d = texture(uBakeL1, vec3(vBakeUv, float(c))).rgb * 2.0 - 1.0;
      e += l0 * max(0.0, 1.0 + 2.0 * dot(d, wn)) * (c == 0 ? uBakeK0 : c == 1 ? uBakeK1 : uBakeK2);
    }
    irradiance = e;
    iblIrradiance = vec3(0.0);
    radiance *= texture(uBakeAO, vBakeUv).r;
  }
#endif
`;
const whiteTex = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1);
whiteTex.needsUpdate = true;
const emptyArrayTex = new THREE.DataArrayTexture(new Uint8Array(4 * 3), 1, 1, 3);
emptyArrayTex.needsUpdate = true;
export function bakeMaterial(x, ci) {   // a gameMaterial() lit by cell ci's lightmaps
  if (x.tex === "@watervol" || x.tex === "@none") return waterVolume;   // ("@none": no picture in the game's files and no stand-in: not drawn)
  if (isWater(x.tex)) return waterMaterial(x);
  if (isPoison(x.tex)) return poisonMaterial(x.tex) || plainMaterial;   // (the poison bog: its own sum and light, poison.js)
  const layer = eyeLayer(x.tex);
  if (layer) return layer;   // (an eye's shell or shadow: unlit, its own blending)
  const key = x.tex + "|" + x.nmap + "|" + ci + modeKey(x.mode);
  if (bakeMats.has(key)) return bakeMats.get(key);
  const m = litMaterial(x);
  // (until the cell's textures arrive: placeholders, so no sampler is ever empty)
  const own = { uBakeL0: { value: emptyArrayTex }, uBakeL1: { value: emptyArrayTex }, uBakeAO: { value: whiteTex },
    uBakeReady: { value: 0 } };
  bakeCell(ci).then((t) => {
    if (!t || !t.l0 || !t.l1) return;
    own.uBakeL0.value = t.l0; own.uBakeL1.value = t.l1; own.uBakeAO.value = t.ao || whiteTex;
    own.uBakeReady.value = 1;
  });
  m.customProgramCacheKey = () => "bake";
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, own, BAKE_U);
    sh.vertexShader = BAKE_VERT_HEAD + sh.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\n" + BAKE_VERT);
    sh.fragmentShader = BAKE_FRAG_HEAD + sh.fragmentShader.replace("#include <lights_fragment_maps>", "#include <lights_fragment_maps>\n" + BAKE_FRAG);
  };
  bakeMats.set(key, m);
  return m;
}
const typeCount = (t) => { let n = 0; for (const a of S.list) if (a.type === t) n++; return n; };
// a geometry sharing the type's own attributes (they stay the type's), for per-instance extras
function sharedGeometry(base) {
  const geo = new THREE.BufferGeometry();
  for (const [k, a] of Object.entries(base.attributes)) geo.setAttribute(k, a);
  geo.setIndex(base.index);
  for (const gr of base.groups) geo.addGroup(gr.start, gr.count, gr.materialIndex);
  geo.boundingSphere = base.boundingSphere;
  geo.userData = { ...base.userData, keep: true };
  return geo;
}
// a type's geometry for one cell: the type's own attributes (shared) plus each instance's patches (bakeST0-3: offset
// xy, scale zw, per material slot), refilled for the instances drawn
export function bakeGeometry(t, ci, list) {
  const key = t + "|" + ci, base = S.geo.get(t);
  let e = BAKE.geos.get(key);
  if (!e || e.cap < list.length || e.base !== base) {
    if (e) disposeOwnGeo(e.geo, "bakeST");
    const geo = sharedGeometry(base);
    const cap = Math.max(list.length, typeCount(t));
    for (let k = 0; k < BAKE_SLOTS; k++) geo.setAttribute("bakeST" + k, new THREE.InstancedBufferAttribute(new Float32Array(cap * 4), 4));
    e = { geo, cap, base };
    BAKE.geos.set(key, e);
  }
  const slots = base.userData.bakeSlots;
  for (let k = 0; k < BAKE_SLOTS; k++) {
    const arr = e.geo.attributes["bakeST" + k];
    arr.array.fill(0);
    if (k < slots.length) list.forEach((a, i) => {
      const p = BAKE.data.inst[a.hash][1].find((q) => q[0] === slots[k]);
      if (p) arr.array.set([p[1], p[2], p[3], p[4]], i * 4);
    });
    arr.needsUpdate = true;
  }
  return e.geo;
}
export const bakeOn = () => S.look === "game" && S.quality === "full" && BAKE.data && BAKE.set === S.set;

// ---------- light probes (server.py /api/probes, oot/bake.py probes_at) ----------
// Things with no lightmap (characters, most interactive objects) take the baked probes at their centre: order-1 SH of
// three components like the lightmaps' (A the area's own lights, B the sky's visibility x the sky's radiance, C the
// sun's bounce x the sun), evaluated per pixel with its normal. Game view, Full quality.
export const PROBE = { data: null, set: null, geos: new Map() };
const probeMats = new Map();
export function disposeProbes() {
  haze.has = false;
  for (const e of PROBE.geos.values()) disposeOwnGeo(e.geo, "probe");
  // (their pictures are freed with the area's: a kept material would bring the freed pictures back to the GPU)
  for (const m of probeMats.values()) m.dispose();
  probeMats.clear();
  Object.assign(PROBE, { data: null, set: null, geos: new Map() });
}
export async function loadProbes(area, set, signal) {
  disposeProbes();
  PROBE.set = set;
  let d;
  try {
    const r = await fetchBig(`/api/probes?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}`, { signal });
    if (set !== S.set) return;
    if (!r.ok) return r.status === 404 || r.status === 204 ? "none" : "fail";
    d = await r.json();
  } catch (e) { if (e.name !== "AbortError") console.warn("probes", e); return "fail"; }
  if (set !== S.set || PROBE.set !== set) return;
  if (!Object.keys(d).length) return "none";
  PROBE.data = d;
  if (S.look === "game") draw();
  return "done";
}
export const PROBE_U = { uSkyL: { value: new THREE.Vector3() } };   // (the sky's radiance: its light on level ground / pi)
const PROBE_VERT_HEAD = `attribute vec4 probe0, probe1, probe2, probe3, probe4, probe5, probe6; attribute float probeOn;
varying vec4 vP0, vP1, vP2, vP3, vP4, vP5, vP6; varying float vProbeOn;
`;
const PROBE_VERT = `
  vP0 = probe0; vP1 = probe1; vP2 = probe2; vP3 = probe3; vP4 = probe4; vP5 = probe5; vP6 = probe6; vProbeOn = probeOn;
`;
const PROBE_FRAG_HEAD = `uniform vec3 uBakeK2, uSkyL;
varying vec4 vP0, vP1, vP2, vP3, vP4, vP5, vP6; varying float vProbeOn;
vec3 shIrr(vec3 c0, vec3 cy, vec3 cz, vec3 cx, vec3 n) {   // (order-1 SH projections -> irradiance; Ramamoorthi)
  return max(vec3(0.0), 0.886227 * c0 + 1.023328 * (cy * n.y + cz * n.z + cx * n.x));
}
`;
const PROBE_FRAG = `
#if defined( RE_IndirectDiffuse )
  if (vProbeOn > 0.5) {   // (the probes replace the sky and fill light; the sun stays live)
    vec3 wn = inverseTransformDirection(geometryNormal, viewMatrix);
    vec3 a = shIrr(vP0.rgb, vP1.rgb, vP2.rgb, vP3.rgb, wn);
    float b = shIrr(vec3(vP0.a), vec3(vP1.a), vec3(vP2.a), vec3(vP3.a), wn).r;
    vec3 c = shIrr(vP4.rgb, vec3(vP4.a, vP5.rg), vec3(vP5.ba, vP6.r), vP6.gba, wn);
    irradiance = a + b * uSkyL + c * uBakeK2;
    iblIrradiance = vec3(0.0);
  }
#endif
`;
export function probeMaterial(x) {   // a gameMaterial() lit by the probes
  if (x.tex === "@watervol" || x.tex === "@none") return waterVolume;   // ("@none": no picture in the game's files and no stand-in: not drawn)
  if (isWater(x.tex)) return waterMaterial(x);
  if (isPoison(x.tex)) return poisonMaterial(x.tex) || plainMaterial;   // (the poison bog: its own sum and light, poison.js)
  const layer = eyeLayer(x.tex);
  if (layer) return layer;   // (an eye's shell or shadow: unlit, its own blending)
  const key = x.tex + "|" + x.nmap + modeKey(x.mode);
  if (probeMats.has(key)) return probeMats.get(key);
  const m = litMaterial(x);
  m.customProgramCacheKey = () => "probe";
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, PROBE_U, { uBakeK2: BAKE_U.uBakeK2 });
    sh.vertexShader = PROBE_VERT_HEAD + sh.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\n" + PROBE_VERT);
    sh.fragmentShader = PROBE_FRAG_HEAD + sh.fragmentShader.replace("#include <lights_fragment_maps>", "#include <lights_fragment_maps>\n" + PROBE_FRAG);
  };
  probeMats.set(key, m);
  return m;
}
// a type's geometry with each drawn instance's probe values (probe0-6: the 28 values in file order; probeOn 0: none)
export function probeGeometry(t, list) {
  const base = S.geo.get(t);
  let e = PROBE.geos.get(t);
  if (!e || e.cap < list.length || e.base !== base) {
    if (e) disposeOwnGeo(e.geo, "probe");
    const geo = sharedGeometry(base);
    const cap = Math.max(list.length, typeCount(t));
    for (let k = 0; k < 7; k++) geo.setAttribute("probe" + k, new THREE.InstancedBufferAttribute(new Float32Array(cap * 4), 4));
    geo.setAttribute("probeOn", new THREE.InstancedBufferAttribute(new Float32Array(cap), 1));
    e = { geo, cap, base };
    PROBE.geos.set(t, e);
  }
  const on = e.geo.attributes.probeOn;
  on.array.fill(0);
  for (let k = 0; k < 7; k++) e.geo.attributes["probe" + k].array.fill(0);
  list.forEach((a, i) => {
    const v = PROBE.data[a.hash];
    if (!v) return;
    on.array[i] = 1;
    for (let k = 0; k < 7; k++) e.geo.attributes["probe" + k].array.set(v.slice(k * 4, k * 4 + 4), i * 4);
  });
  for (let k = 0; k < 7; k++) e.geo.attributes["probe" + k].needsUpdate = true;
  on.needsUpdate = true;
  return e.geo;
}
// (only a geometry's own per-instance buffers: the rest belong to the type's geometry)
export function disposeOwnGeo(geo, prefix) {
  for (const k of Object.keys(geo.attributes)) if (!k.startsWith(prefix)) geo.deleteAttribute(k);
  geo.setIndex(null);
  geo.dispose();
}
export const probesOn = () => S.look === "game" && S.quality === "full" && PROBE.data && PROBE.set === S.set;

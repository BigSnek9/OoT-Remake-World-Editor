// Grass (Graphics ▸ Grass): the game's own turf, from its foliage files (GET /api/grass, oot/routes_b.py).
// What is the game's: where every tuft stands (to the centimetre, on the ground or on placed meshes), which turf it uses
// and that turf's pictures and colours (ResTurf ColorScale, Weight), the blade picture (Foliage_Turf_Alb, 4 layers),
// the scene's blade density and blades per tuft (TurfDensity, TurfMinBlades).
// What is inferred (STATUS_B "Grass"): the blade's shape (the engine builds it; a card narrowing to a point here), its
// height and width (the file header's 2nd and 3rd numbers), the tuft's size (TurfMinBlades / TurfDensity m²), the
// height scale per tuft (record byte 7) and the choice of picture per tuft (record byte 10 as the weighted pick).
// Only tufts near the camera are drawn (in 16 m chunks; they shrink away at the edge), so it stays in the frame budget.
// Light, in the Game view at Full quality: the area's baked light probes at each tuft (the server evaluates them for
// level ground), in place of the open sky's light, as for every unbaked thing (lighting.js probeMaterial); the sun stays
// live. Without that, in Zora's Domain's cave the blades took the outdoor sky and came out twice as bright as the floor.
import * as THREE from "three";
import { S, local, on, emit } from "./state.js";
import { scene, camera } from "./core.js";
import { gfx } from "./gfx.js";
import { probesOn, PROBE_U, BAKE_U } from "./lighting.js";

const CHUNK = 16;
const REACH = { far: 80, normal: 60, near: 40 };   // (metres of grass around the camera, per view distance)
const group = new THREE.Group();
group.name = "grass";
scene.add(group);
// OFF, and no switch (a design decision, 2026-11-14, on Death Mountain Trail: no made-up grass): the tufts stand where the game's
// do, but their shape, lean and size are inferred, and what came out was fields of dark spikes. Nothing is fetched or drawn
// until the blades can be drawn as the game draws them. (The old "gfx.grass" setting is not read: it was on by default.)
let enabled = false;
let cur = null;        // { key, head, xyz, ex, chunks: Map(key -> {idx, mesh, cx, cz}), geo }
let ctl = null, lastPos = new THREE.Vector3(1e9, 0, 0), lastReach = 0;
const uReach = { value: 60 }, uLit = { value: 0 };

// the four blade pictures side by side in one texture (each 64 x 128; layer i at u in [i/4, (i+1)/4])
let atlas = null;
function loadAtlas() {
  if (atlas) return atlas;
  atlas = Promise.all([0, 1, 2, 3].map(async (i) => {
    const r = await fetch(`/api/tex?name=${encodeURIComponent("Foliage_Turf_Alb#" + i)}`);
    return r.ok ? createImageBitmap(await r.blob()) : null;
  })).then((ims) => {
    const w = (ims.find(Boolean) || { width: 64 }).width, h = (ims.find(Boolean) || { height: 128 }).height;
    const c = document.createElement("canvas");
    c.width = w * 4; c.height = h;
    const g = c.getContext("2d");
    ims.forEach((im, i) => { if (im) { g.drawImage(im, i * w, 0); im.close(); } });
    const t = new THREE.CanvasTexture(c);   // (flipY: v = 0 is the picture's bottom row, the blade's dark root)
    t.colorSpace = THREE.SRGBColorSpace;
    t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
    t.anisotropy = 4;
    return t;
  }).catch(() => null);
  return atlas;
}

const material = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9, metalness: 0, side: THREE.DoubleSide });
material.onBeforeCompile = (sh) => {
  Object.assign(sh.uniforms, { uReach, uLit, uSkyL: PROBE_U.uSkyL, uBakeK2: BAKE_U.uBakeK2 });
  sh.vertexShader = "attribute float aLayer;\nattribute vec4 aLA, aLC;\nvarying vec4 vLA, vLC;\nuniform float uReach;\n" + sh.vertexShader
    .replace("#include <uv_vertex>", `#include <uv_vertex>
      vLA = aLA; vLC = aLC;
      #ifdef USE_MAP
        vMapUv.x = (clamp(vMapUv.x, 0.03, 0.97) + aLayer) * 0.25;
      #endif`)
    .replace("#include <begin_vertex>", `#include <begin_vertex>
      vec3 gRoot = (modelMatrix * instanceMatrix * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
      transformed *= 1.0 - smoothstep(uReach * 0.7, uReach, distance(gRoot, cameraPosition));`);
  // (vLA: the area's own light RGB and the sky's share; vLC: the sun's bounce RGB and 1 where the tuft has probes)
  sh.fragmentShader = "uniform float uLit;\nuniform vec3 uSkyL, uBakeK2;\nvarying vec4 vLA, vLC;\n" + sh.fragmentShader
    .replace("#include <lights_fragment_maps>", `#include <lights_fragment_maps>
      #if defined( RE_IndirectDiffuse )
        if (uLit * vLC.a > 0.5) {
          irradiance = vLA.rgb + vLA.a * uSkyL + vLC.rgb * uBakeK2;
          iblIrradiance = vec3(0.0);
        }
      #endif`);
};
material.customProgramCacheKey = () => "grass";
loadAtlas().then((t) => { if (t) { material.map = t; material.needsUpdate = true; } });

// One tuft: TurfMinBlades blades on a disc of TurfMinBlades / TurfDensity m², leaning out a little (inferred shape)
function tuftGeometry(head) {
  const n = Math.max(3, Math.min(24, head.minBlades || 10));
  const area = head.density > 0 ? n / head.density : 0.08;
  const rad = Math.sqrt(area / Math.PI);
  const H = head.consts[1] > 0.05 ? head.consts[1] : 0.6, W = head.consts[2] > 0.01 ? head.consts[2] : 0.08;
  const pos = [], uv = [], nrm = [], idx = [];
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let b = 0; b < n; b++) {
    const a = rnd() * Math.PI * 2, r = rad * Math.sqrt(rnd()), yaw = rnd() * Math.PI;
    const x = Math.cos(a) * r, z = Math.sin(a) * r, h = H * (0.7 + 0.3 * rnd()), w = W * 0.5;
    const dx = Math.cos(yaw) * w, dz = Math.sin(yaw) * w, lean = 0.25 * h;
    const lx = Math.cos(a) * lean, lz = Math.sin(a) * lean, o = pos.length / 3;
    pos.push(x - dx, 0, z - dz, x + dx, 0, z + dz, x + lx + dx * 0.15, h, z + lz + dz * 0.15, x + lx - dx * 0.15, h, z + lz - dz * 0.15);
    uv.push(0, 0, 1, 0, 0.6, 1, 0.4, 1);
    for (let k = 0; k < 4; k++) nrm.push(0, 1, 0);   // (lit like the ground they stand on)
    idx.push(o, o + 1, o + 2, o, o + 2, o + 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(nrm, 3));
  g.setIndex(idx);
  return g;
}

// a tuft's picture and colour: its turf (byte 5) and that turf's entry picked by weight (byte 10, inferred)
function pick(head, type, seed) {
  const list = (head.turfs && head.turfs[type]) || [];
  if (!list.length) return { layer: 0, color: [1, 1, 1] };
  const total = list.reduce((s, e) => s + (e.weight > 0 ? e.weight : 0), 0) || 1;
  let x = (seed / 256) * total;
  for (const e of list) { x -= e.weight > 0 ? e.weight : 0; if (x < 0) return e; }
  return list[list.length - 1];
}

function buildChunk(ch) {
  const { head, xyz, ex, geo } = cur, n = ch.idx.length;
  const g = new THREE.BufferGeometry();
  for (const k of ["position", "uv", "normal"]) g.setAttribute(k, geo.getAttribute(k));
  g.setIndex(geo.getIndex());
  const layer = new Float32Array(n), la = new Float32Array(n * 4), lc = new Float32Array(n * 4);
  const mesh = new THREE.InstancedMesh(g, material, n);
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), p = new THREE.Vector3(), s = new THREE.Vector3(), c = new THREE.Color();
  const up = new THREE.Vector3(0, 1, 0);
  for (let j = 0; j < n; j++) {
    const i = ch.idx[j], t = ex[i * 4], h = ex[i * 4 + 1], sd = ex[i * 4 + 2];
    const e = pick(head, t, sd);
    p.set(xyz[i * 3], xyz[i * 3 + 1], xyz[i * 3 + 2]);
    q.setFromAxisAngle(up, ((sd * 37 + i) % 256) / 256 * Math.PI * 2);
    const hs = Math.max(0.25, h / 255);
    s.set(1, hs, 1);
    mesh.setMatrixAt(j, m.compose(p, q, s));
    mesh.setColorAt(j, c.setRGB(e.color[0], e.color[1], e.color[2]));
    layer[j] = e.layer || 0;
    const li = cur.lix ? cur.lix[i] : -1;
    if (li >= 0) {
      la.set(cur.pal.subarray(li * 7, li * 7 + 4), j * 4);
      lc.set(cur.pal.subarray(li * 7 + 4, li * 7 + 7), j * 4);
      lc[j * 4 + 3] = 1;
    }
  }
  g.setAttribute("aLayer", new THREE.InstancedBufferAttribute(layer, 1));
  g.setAttribute("aLA", new THREE.InstancedBufferAttribute(la, 4));
  g.setAttribute("aLC", new THREE.InstancedBufferAttribute(lc, 4));
  mesh.instanceMatrix.needsUpdate = true;
  if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  mesh.computeBoundingSphere();
  mesh.matrixAutoUpdate = false;
  mesh.castShadow = false; mesh.receiveShadow = true;
  group.add(mesh);
  ch.mesh = mesh;
}

function clear() {
  if (!cur) return;
  // (each chunk's geometry shares the tuft's buffers: they are only freed here, all together, never one chunk alone)
  for (const ch of cur.chunks.values()) if (ch.mesh) { group.remove(ch.mesh); ch.mesh.geometry.dispose(); ch.mesh.dispose(); }
  if (cur.geo) cur.geo.dispose();
  cur = null;
  lastPos.set(1e9, 0, 0);
}

async function fetchGrass(area, set) {
  const key = `${area}/${set}`;
  if (cur && cur.key === key) return;
  if (ctl) ctl.abort();
  const my = (ctl = new AbortController());
  clear();
  try {
    const r = await fetch(`/api/grass?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}`, { signal: my.signal });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const buf = await r.arrayBuffer();
    if (my !== ctl || S.area !== area || S.set !== set) return;
    const hl = new DataView(buf).getUint32(0, true);
    const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, hl)));
    const n = head.count | 0;
    const xyz = new Float32Array(buf, 4 + hl, n * 3), ex = new Uint8Array(buf, 4 + hl + n * 12, n * 4);
    const m = head.light | 0;   // (the baked light per tuft: an index into a palette of 7 numbers each)
    const lix = m ? new Int32Array(buf, 4 + hl + n * 16, n) : null;
    const pal = m ? new Float32Array(buf, 4 + hl + n * 20, m * 7) : null;
    const chunks = new Map();
    for (let i = 0; i < n; i++) {
      const cx = Math.floor(xyz[i * 3] / CHUNK), cz = Math.floor(xyz[i * 3 + 2] / CHUNK), k = cx * 65536 + cz;
      let ch = chunks.get(k);
      if (!ch) chunks.set(k, (ch = { idx: [], cx, cz, mesh: null }));
      ch.idx.push(i);
    }
    cur = { key, head, xyz, ex, lix, pal, chunks, geo: n && head.enabled !== false ? tuftGeometry(head) : null };
  } catch (e) {
    if (e.name !== "AbortError") console.warn("grass", e);
    cur = { key, head: { count: 0 }, chunks: new Map(), geo: null };
  }
  emit("grass:changed", { count: cur.head.count || 0 });
}

// each frame (main.js): the chunks near the camera are drawn, built the first time they come near
export function tickGrass() {
  const show = enabled && S.look !== "role" && cur && cur.geo;
  group.visible = !!show;
  if (!show) return;
  uLit.value = probesOn() ? 1 : 0;
  const reach = REACH[gfx.view] || 60;
  if (reach === lastReach && camera.position.distanceToSquared(lastPos) < 4) return;
  lastPos.copy(camera.position); lastReach = reach; uReach.value = reach;
  const px = camera.position.x, pz = camera.position.z, lim = reach + CHUNK * 0.75;
  let built = 0;
  for (const ch of cur.chunks.values()) {
    const dx = (ch.cx + 0.5) * CHUNK - px, dz = (ch.cz + 0.5) * CHUNK - pz;
    const near = dx * dx + dz * dz < lim * lim;
    if (near && !ch.mesh) {
      if (built++ >= 12) { lastPos.set(1e9, 0, 0); continue; }   // (a few new chunks a frame: no hitch flying in)
      buildChunk(ch);
    }
    if (ch.mesh) ch.mesh.visible = near;
  }
}

// the Graphics ▸ Grass switch (shown when the area has grass)
export const grassReady = () => !!(cur && cur.geo && cur.key === `${S.area}/${S.set}`);
export const grassOn = () => enabled;
export function setGrass(v) {
  enabled = !!v;
  if (enabled && S.area && S.set) fetchGrass(S.area, S.set);
  emit("grass:changed", { on: enabled });
}
// (the switch only shows once an area's grass is known, so the file is read even with the switch off)
on("layout:loaded", ({ area, set }) => { if (enabled && area && set) fetchGrass(area, set); });   // (off: nothing fetched)

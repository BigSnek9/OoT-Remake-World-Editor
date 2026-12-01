// The set's heightmap terrain (server.py terrain_data(), oot/terrain.py): the ground under many overworld areas, which
// no placed model draws, and the terrain scenes the layout's TerrainSceneManual actors place (GET /api/terrain_parts:
// the Deku Tree's floors, the Fire Temple's upper floors, Kakariko's upper ground...), each at its actor. Full resolution, one mesh per tile with four levels of detail (as the game thins it with
// distance). Colour: per pixel, the four material indices and weights of the four nearest samples, each material's
// layer of MaterialAlb tiled at its own scale over the world (the game's terrain data; its exact shader is not known).
import * as THREE from "three";
import { S, ROLE_COLOR, emit } from "./state.js";
import { renderer, scene } from "./core.js";
import { fetchBig } from "./api.js";
import { part, readCounting, knownSize, rememberSize, breathe } from "./loader.js";

const TERRAIN_LAYERS = 128;
const terrainShared = {
  uArr: { value: null }, uHasTex: { value: 0 },
  uLayer: { value: new Float32Array(TERRAIN_LAYERS) }, uScale: { value: new Float32Array(TERRAIN_LAYERS) },
  uAvg: { value: Array.from({ length: TERRAIN_LAYERS }, () => new THREE.Vector3()) },
};
const terrainPlain = new THREE.MeshStandardMaterial({ color: ROLE_COLOR.Scenery || 0x8a8f99, roughness: 1, metalness: 0,
  polygonOffset: true, polygonOffsetFactor: 3, polygonOffsetUnits: 8 });
function terrainMaterial(tile, idsTex, wtsTex) {
  // (pushed back in depth: paving and paths lie on the ground almost exactly, and must win)
  const m = new THREE.MeshStandardMaterial({ roughness: 0.95, metalness: 0, polygonOffset: true, polygonOffsetFactor: 3, polygonOffsetUnits: 8 });
  m.customProgramCacheKey = () => "terrain";
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, terrainShared, { uIds: { value: idsTex }, uWts: { value: wtsTex }, uTile: { value: new THREE.Vector3(tile.x0, tile.z0, tile.size) } });
    sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vWorld;")
      .replace("#include <worldpos_vertex>", "#include <worldpos_vertex>\nvWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;");
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>
precision highp sampler2DArray;
varying vec3 vWorld;
uniform sampler2DArray uArr; uniform int uHasTex;
uniform float uLayer[${TERRAIN_LAYERS}]; uniform float uScale[${TERRAIN_LAYERS}]; uniform vec3 uAvg[${TERRAIN_LAYERS}];
uniform sampler2D uIds; uniform sampler2D uWts; uniform vec3 uTile;
vec3 terrainSample(ivec2 p) {
  p = clamp(p, ivec2(0), ivec2(256));
  vec4 id = texelFetch(uIds, p, 0) * 255.0;
  vec4 w = texelFetch(uWts, p, 0);
  vec3 c = vec3(0.0); float sum = 0.0;
  for (int k = 0; k < 4; k++) {
    int i = int(id[k] + 0.5);
    if (i >= 127 || w[k] <= 0.0) continue;
    vec3 t = (uHasTex == 1 && uLayer[i] >= 0.0) ? texture(uArr, vec3(vWorld.xz * uScale[i], uLayer[i])).rgb : uAvg[i];
    c += t * w[k]; sum += w[k];
  }
  return sum > 0.0 ? c / sum : vec3(0.2);
}`).replace("#include <map_fragment>", `
{ vec2 g = (vWorld.xz - uTile.xy) / uTile.z * 256.0; ivec2 g0 = ivec2(floor(g)); vec2 f = fract(g);
  vec3 c = mix(mix(terrainSample(g0), terrainSample(g0 + ivec2(1, 0)), f.x),
               mix(terrainSample(g0 + ivec2(0, 1)), terrainSample(g0 + ivec2(1, 1)), f.x), f.y);
  diffuseColor.rgb *= c; }`);
  };
  return m;
}
async function terrainTextures(layers, signal) {   // MaterialAlb layers, as one array texture (only the layers this scene uses)
  const imgs = await Promise.all(layers.map((l) => fetch(`/api/tex?name=MaterialAlb%23${l}`, { signal }).then((r) => (r.ok ? r.blob() : null))
    .then((b) => b && createImageBitmap(b)).catch(() => null)));
  const size = 256, data = new Uint8Array(size * size * 4 * Math.max(1, layers.length));
  const cv = new OffscreenCanvas(size, size), cx = cv.getContext("2d", { willReadFrequently: true });
  imgs.forEach((im, k) => {
    if (!im) return;
    cx.clearRect(0, 0, size, size);
    cx.drawImage(im, 0, 0, size, size);
    const px = cx.getImageData(0, 0, size, size).data;
    for (let i = 3; i < px.length; i += 4) px[i] = 255;   // (its alpha is blend data, not transparency)
    data.set(px, k * size * size * 4);
    if (im.close) im.close();
  });
  const t = new THREE.DataArrayTexture(data, size, size, Math.max(1, layers.length));
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.magFilter = THREE.LinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  t.needsUpdate = true;
  return t;
}
// (a sample is ground where its height is above 0: the set's own scene marks none with 0. An actor's scene also dips a
// little below 0 at its edges, so there any height but 0 is ground)
const above = (h) => h > 0, nonZero = (h) => h !== 0;
// THE GAME'S OWN HOLES (seen in testing, 2026-11-14: an odd white pane on Death Mountain Trail, glitched textures stretched over the map, the
// white sheet in the Temple of Time, the patches in Kakariko and Goron City). A sample's first material index carries a flag in
// its high bit (the index itself is the low seven: 127 none, 255 none with the flag). Read from the files, the flagged samples
// are where the game cuts the ground away: in Hyrule Field they sit on every grotto hole (Land_HidingHole) and inside Lake
// Hylia's house, in Kakariko on the well, the windmill's floor and the houses you can enter, in Death Mountain Trail on a flat
// sheet at one height that runs through the path's own models (35% of Goron City's samples carry it). The viewer read the flag
// as "no material" and drew those samples plain. A flagged sample is no ground: 1 = ground in the mask below.
const HOLE = 0x80;
function groundMask(H, M, solid) {
  const G = new Uint8Array(257 * 257);
  for (let i = 0; i < G.length; i++) G[i] = solid(H[i]) && !(M[i * 8] & HOLE) ? 1 : 0;
  return G;
}
// SHEETS THAT ARE NOT GROUND (seen in testing, 2026-11-13, the Fire Temple's stretched textures). A height map has one height per spot, so:
// 1. where the ground stops it does not stop: it runs down to 0 ("no ground") over a few samples, and a floor at 100 m drew a sheet
//    100 m tall with the floor's texture pulled down it. In every area, a run of steep cells that touches a cell with no ground is that edge;
// 2. in a DUNGEON two floors at different heights are joined by such a sheet (the Fire Temple's floors at 80, 99 and 105 m). There
//    (`walls`), a run of steep cells that spans more than WALL_M is a sheet too. Not in the overworld: its cliffs are real ground
//    (measured: this would cut 275,000 cells out of Hyrule Field's cliffs).
// Steep = steeper than EDGE_SLOPE (about 76 degrees). A low steep face (a kerb, a step) is kept. This is the VIEWER's rule: what the game
// itself does with these samples is not known (in a dungeon the room's own models stand in front of them).
const EDGE_SLOPE = 4, WALL_M = 3;
function holeEdges(H, step, G, cell, walls) {
  const m = 256 / step, limit = EDGE_SLOPE * cell * step;
  const ok = new Uint8Array(m * m), steep = new Uint8Array(m * m), lo = new Float32Array(m * m), hi = new Float32Array(m * m);
  for (let r = 0; r < m; r++) for (let c = 0; c < m; c++) {
    const ia = r * step * 257 + c * step, ib = ia + step, id = (r + 1) * step * 257 + c * step, ie = id + step;
    if (!(G[ia] && G[ib] && G[id] && G[ie])) continue;
    const a = H[ia], b = H[ib], d = H[id], e = H[ie];
    const i = r * m + c;
    ok[i] = 1; lo[i] = Math.min(a, b, d, e); hi[i] = Math.max(a, b, d, e);
    if (hi[i] - lo[i] > limit) steep[i] = 1;
  }
  const edge = new Uint8Array(m * m), seen = new Uint8Array(m * m);
  for (let s = 0; s < m * m; s++) {   // (each run of steep cells that touch: its lowest and highest point, and whether it touches no-ground)
    if (!steep[s] || seen[s]) continue;
    const run = [s], todo = [s];
    let mn = Infinity, mx = -Infinity, hole = false;
    seen[s] = 1;
    while (todo.length) {
      const i = todo.pop(), r = (i / m) | 0, c = i % m;
      if (lo[i] < mn) mn = lo[i];
      if (hi[i] > mx) mx = hi[i];
      for (const k of [r > 0 ? i - m : -1, r < m - 1 ? i + m : -1, c > 0 ? i - 1 : -1, c < m - 1 ? i + 1 : -1]) {
        if (k < 0) continue;
        if (!ok[k]) hole = true;
        else if (steep[k] && !seen[k]) { seen[k] = 1; run.push(k); todo.push(k); }
      }
    }
    if (hole || (walls && mx - mn > WALL_M)) for (const i of run) edge[i] = 1;
  }
  return edge;
}
function terrainGeometry(tile, H, step, finer, G, walls = false) {
  const n = 256 / step + 1, cell = tile.size / 256, half = tile.size / 2;
  const pos = new Float32Array(n * n * 3), nrm = new Float32Array(n * n * 3);
  const h = (r, c) => H[Math.min(256, Math.max(0, r)) * 257 + Math.min(256, Math.max(0, c))];
  for (let r = 0, v = 0; r < n; r++) for (let c = 0; c < n; c++, v++) {
    const R = r * step, C = c * step;
    pos[v * 3] = C * cell - half; pos[v * 3 + 1] = h(R, C); pos[v * 3 + 2] = R * cell - half;
    const dx = (h(R, C + 1) - h(R, C - 1)) / (2 * cell), dz = (h(R + 1, C) - h(R - 1, C)) / (2 * cell), l = Math.hypot(dx, 1, dz);
    nrm[v * 3] = -dx / l; nrm[v * 3 + 1] = 1 / l; nrm[v * 3 + 2] = -dz / l;
  }
  const idx = [], edge = holeEdges(H, step, G, cell, walls);
  for (let r = 0; r < n - 1; r++) for (let c = 0; c < n - 1; c++) {
    const R = r * step, C = c * step;
    if (!(G[R * 257 + C] && G[(R + step) * 257 + C] && G[R * 257 + C + step] && G[(R + step) * 257 + C + step])) continue;   // (no ground, or one of the game's holes: groundMask)
    if (edge[r * (n - 1) + c]) continue;   // (the edge of a hole: holeEdges)
    const x = tile.x0 + (C + step / 2) * cell, z = tile.z0 + (R + step / 2) * cell;
    if (finer.some((f) => x >= f.x0 && x < f.x0 + f.size && z >= f.z0 && z < f.z0 + f.size)) continue;   // (a finer tile's)
    const a = r * n + c;
    idx.push(a, a + n, a + 1, a + 1, a + n, a + n + 1);
  }
  if (!idx.length) return null;
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(nrm, 3));
  g.setIndex(idx);
  g.computeBoundingSphere();
  return g;
}
// The finest tiles (62.5 m and 31.25 m in Hyrule Field) carry heights but mostly no material (all four ids "none"): the
// ground's material there is the next coarser tile's. Without this they drew flat grey (terrainSample's vec3(0.2)): the
// big grey patch in front of the Kokiri Forest exit. Each empty sample takes the nearest sample of the finest coarser
// tile that has one, in place (buf is ours).
function inheritMaterials(list, buf, base) {
  const tiles = list.map((t) => ({ t, M: new Uint8Array(buf, base + t.m, 257 * 257 * 8) }))
    .sort((a, b) => a.t.size - b.t.size);
  const has = (M, i) => { for (let k = 0; k < 4; k++) if (M[i * 8 + k] < 127 && M[i * 8 + 4 + k] > 0) return true; return false; };
  for (const [j, f] of tiles.entries()) {
    const { t } = f;
    const coarser = tiles.slice(j + 1).filter((c) => c.t.size > t.size && c.t.x0 <= t.x0 && c.t.x0 + c.t.size >= t.x0 + t.size
      && c.t.z0 <= t.z0 && c.t.z0 + c.t.size >= t.z0 + t.size);
    if (!coarser.length) continue;
    for (let r = 0; r < 257; r++) for (let c = 0; c < 257; c++) {
      const i = r * 257 + c;
      if (!t.G[i] || has(f.M, i)) continue;   // (not ground, a hole, or it has its own)
      const x = t.x0 + (c / 256) * t.size, z = t.z0 + (r / 256) * t.size;
      for (const k of coarser) {   // (already filled itself, finest first)
        const cc = Math.round(((x - k.t.x0) / k.t.size) * 256), rr = Math.round(((z - k.t.z0) / k.t.size) * 256), ki = rr * 257 + cc;
        if (!has(k.M, ki)) continue;
        f.M.set(k.M.subarray(ki * 8, ki * 8 + 8), i * 8);
        break;
      }
    }
  }
}
export function disposeTerrain() {
  if (S.terrain) {
    scene.remove(S.terrain);
    const mats = new Set();
    S.terrain.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.userData.own) mats.add(o.userData.own); });
    for (const m of mats) m.dispose();
    S.terrain = null;
  }
  for (const t of S.terrainTex || []) t.dispose();
  S.terrainTex = [];
  S.terrainTiles = [];
  S.groundScene = null; shownGround = [];
  if (terrainShared.uArr.value) { terrainShared.uArr.value.dispose(); terrainShared.uArr.value = null; }
  terrainShared.uHasTex.value = 0;
}
// the set's ground, downloaded: {status, buf, parts} (buf: /api/terrain's body, null when the set has no scene of its
// own; parts: /api/terrain_parts' body, or null); started with the layout (shell.js load)
const readHead = (buf) => { const n = new DataView(buf).getUint32(0, true); return { head: JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))), base: 4 + n }; };
export async function fetchTerrain(area, set, signal) {
  part("terrain", { step: "get", got: 0, total: knownSize("terrain", set) });
  const got = [0, 0], count = (i) => (n) => { got[i] = n; if (!signal || !signal.aborted) part("terrain", { got: got[0] + got[1] }); };
  const [own, parts] = await Promise.all([
    fetchBig(`/api/terrain?set=${encodeURIComponent(set)}`, { signal })
      .then(async (r) => (r.status === 200 ? { status: 200, buf: await readCounting(r, count(0)) } : { status: r.status, buf: null })),
    fetch(`/api/terrain_parts?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}`, { signal })
      .then((r) => (r.ok ? readCounting(r, count(1)) : null))
      .catch((e) => { if (e.name === "AbortError") throw e; console.warn("terrain parts", e); return null; }),
  ]);
  const ph = parts && parts.byteLength >= 8 ? readHead(parts).head : null;
  if (own.status !== 200 && !(ph && ph.tiles.length)) return { status: own.status, buf: null, parts: null };
  return { status: 200, buf: own.buf, parts: ph ? parts : null };
}
// pre: fetchTerrain's promise when it was started earlier
export async function loadTerrain(area, set, signal, pre = null) {
  const token = (S.terrainToken = (S.terrainToken || 0) + 1);
  disposeTerrain();
  let got;
  try {
    got = await (pre || fetchTerrain(area, set, signal));
    if (token !== S.terrainToken) return;
    if (got.status !== 200) { part("terrain", { state: got.status === 204 ? "none" : "fail" }); return; }
  } catch (e) {
    if (e.name !== "AbortError") { console.warn("terrain", e); if (token === S.terrainToken) part("terrain", { state: "fail" }); }
    return;
  }
  if (token !== S.terrainToken) return;
  const bytes = (got.buf ? got.buf.byteLength : 0) + (got.parts ? got.parts.byteLength : 0);
  rememberSize("terrain", set, bytes);
  part("terrain", { step: "build", got: bytes, total: bytes });
  await breathe();
  if (token !== S.terrainToken) return;
  // The scenes: the set's own (at its TerrainScenePosition) and each terrain actor's (at the actor). Each keeps its own
  // tiles (a finer tile hides a coarser one of the same scene only) and material list; the lists merge into one.
  const scenes = [], ph = got.parts ? readHead(got.parts) : null;
  if (got.buf) {
    const { head, base } = readHead(got.buf);
    scenes.push({ buf: got.buf, base, tiles: head.tiles, materials: head.materials, solid: above,
      pos: (ph && ph.head.base && ph.head.base.pos) || [0, 0, 0] });
    S.groundScene = head.scene ? { name: head.scene, pos: scenes[0].pos.slice() } : null;      // (what the level's own ground is kept by: showGround)
  }
  if (ph) ph.head.scenes.forEach((sc, k) => scenes.push({ buf: got.parts, base: ph.base, tiles: ph.head.tiles.filter((t) => t.scene === k),
    materials: sc.materials, pos: sc.pos, solid: nonZero }));
  const materials = [], matKey = new Map();
  for (const sc of scenes) sc.remap = sc.materials.map((m) => {
    const key = `${m.layer}|${m.scale}|${m.rgb}`;
    if (!matKey.has(key)) { matKey.set(key, materials.length); materials.push(m); }
    return Math.min(126, matKey.get(key));
  });
  const dungeon = ((S.areas || []).find((a) => a.name === area) || {}).group === "Dungeons";   // (holeEdges: floors joined by sheets)
  const used = new Set(), group = new THREE.Group(), tiles = [];
  for (const [si, sc] of scenes.entries()) {
    for (const t of sc.tiles)   // (the holes first: inheritMaterials writes over the samples that have no material of their own)
      t.G = groundMask(new Float32Array(sc.buf, sc.base + t.h, 257 * 257), new Uint8Array(sc.buf, sc.base + t.m, 257 * 257 * 8), sc.solid);
    inheritMaterials(sc.tiles, sc.buf, sc.base);
    const world = sc.tiles.map((t) => ({ ...t, x0: t.x0 + sc.pos[0], z0: t.z0 + sc.pos[2], y: sc.pos[1] }));
    for (const tile of world) {
      const H = new Float32Array(sc.buf, sc.base + tile.h, 257 * 257), M = new Uint8Array(sc.buf, sc.base + tile.m, 257 * 257 * 8);
      const entry = { x0: tile.x0, z0: tile.z0, size: tile.size, H, G: tile.G, y: tile.y, scene: si };
      tiles.push(entry);
      const ids = new Uint8Array(257 * 257 * 4), wts = new Uint8Array(257 * 257 * 4);
      for (let i = 0; i < 257 * 257; i++) for (let k = 0; k < 4; k++) {
        const raw = M[i * 8 + k] & ~HOLE, w = M[i * 8 + 4 + k], id = raw < sc.remap.length ? sc.remap[raw] : 127;
        ids[i * 4 + k] = id; wts[i * 4 + k] = w;
        if (id < 127 && w > 0) used.add(id);
      }
      const tex = (d) => { const t = new THREE.DataTexture(d, 257, 257); t.minFilter = t.magFilter = THREE.NearestFilter; t.needsUpdate = true; S.terrainTex.push(t); return t; };
      const mat = terrainMaterial(tile, tex(ids), tex(wts));
      const finer = world.filter((f) => f.size < tile.size && f.x0 < tile.x0 + tile.size && f.x0 + f.size > tile.x0
        && f.z0 < tile.z0 + tile.size && f.z0 + f.size > tile.z0);
      const lod = new THREE.LOD();
      lod.position.set(tile.x0 + tile.size / 2, tile.y, tile.z0 + tile.size / 2);
      const cell = tile.size / 256;
      for (const [k, step] of [1, 2, 4, 8].entries()) {
        const g = terrainGeometry(tile, H, step, finer, tile.G, dungeon);
        if (!g) break;
        const mesh = new THREE.Mesh(g, mat);
        mesh.userData.own = mat;
        mesh.receiveShadow = mesh.castShadow = true;
        lod.addLevel(mesh, k ? cell * step * 120 + tile.size * 0.5 : 0);   // (a level holds until it is about 120 of its cells away)
      }
      if (lod.levels.length) group.add(lod);
      if (si === 0 && got.buf) Object.assign(entry, { own: true, lod, tile, finer, walls: dungeon });      // (the set's own scene: the level's ground can reshape it)
    }
  }
  if (token !== S.terrainToken) return;
  S.terrainTiles = tiles.sort((x, y) => x.size - y.size);
  const layers = [...used].sort((a, b) => a - b);
  terrainShared.uLayer.value.fill(-1);
  materials.forEach((m, i) => {
    if (i >= TERRAIN_LAYERS) return;
    terrainShared.uScale.value[i] = m.scale[0];
    terrainShared.uAvg.value[i].set(...m.rgb.map((x) => Math.max(0, x)));
  });
  terrainShared.uHasTex.value = 0;
  S.terrain = group;
  scene.add(group);
  applyTerrain();
  dispatchEvent(new CustomEvent("zm:terrain-ready", { detail: { scene: S.groundScene } }));      // (the level's own ground is drawn on it: edit/ground.js)
  part("terrain", { step: "pics" });
  let arr;
  try { arr = await terrainTextures(layers.map((i) => materials[i].layer), signal); }
  catch (e) { if (token === S.terrainToken) part("terrain", { state: e.name === "AbortError" ? undefined : "fail" }); throw e; }
  if (token !== S.terrainToken) { arr.dispose(); return; }
  part("terrain", { state: "done" });
  layers.forEach((i, k) => { terrainShared.uLayer.value[i] = k; });
  if (terrainShared.uArr.value) terrainShared.uArr.value.dispose();
  terrainShared.uArr.value = arr;
  terrainShared.uHasTex.value = 1;
}
// the terrain's height under (x, z) (each scene's finest tile there), or null where there is none. Scenes can lie above
// each other (the Deku Tree's floors): with y, the highest ground at or below y + 0.5 (else the lowest); without, the
// lowest (so lifting a point that is under the ground never lifts it to a floor above).
export function heightAt(x, z, y) {
  let best = null, low = null;
  const seen = new Set();
  for (const t of S.terrainTiles || []) {
    if (seen.has(t.scene)) continue;
    const c = (x - t.x0) / t.size * 256, r = (z - t.z0) / t.size * 256;
    if (c < 0 || r < 0 || c > 256 || r > 256) continue;
    const c0 = Math.min(255, Math.floor(c)), r0 = Math.min(255, Math.floor(r)), fc = c - c0, fr = r - r0;
    const i0 = r0 * 257 + c0, i1 = i0 + 257;
    if (!(t.G[i0] && t.G[i0 + 1] && t.G[i1] && t.G[i1 + 1])) {   // (no ground there, or one of the game's holes)
      if (t.H[i0] > 0 && t.H[i0 + 1] > 0 && t.H[i1] > 0 && t.H[i1 + 1] > 0) seen.add(t.scene);   // (a hole: no coarser tile of this scene shows through it, as none is drawn there)
      continue;
    }
    const a = t.H[i0], b = t.H[i0 + 1], d = t.H[i1], e = t.H[i1 + 1];
    seen.add(t.scene);
    const v = (a * (1 - fc) + b * fc) * (1 - fr) + (d * (1 - fc) + e * fc) * fr + (t.y || 0);
    if (low === null || v < low) low = v;
    if (y !== undefined && v <= y + 0.5 && (best === null || v > best)) best = v;
  }
  return best !== null ? best : low;
}
// YOUR OWN GROUND (oot/ground.py; a design decision, 2026-11-16): the level's stamps [[x, z, r, dh]] in the set's own terrain scene's metres (the view's,
// less its TerrainScenePosition), drawn on that scene's tiles, every level of detail, by the build's own rule: dh at the middle, a smooth bump to
// nothing at r, only where there is ground, never down to none. A flatten stamp [x, z, r, k, to] brings the ground a share k of the way to the
// height `to` (the scene's metres), up or down, by the same smooth weight; a slope stamp [x, z, r, k, to, gx, gz] the same to a surface through
// `to` rising gx a metre in x and gz in z (the Smooth brush). A hard stamp [x, z, r, a, to, gx, gz, hard, mode] is either (mode 0: raise a metres;
// 1: a share a of the way to that surface) with a sharper edge: full strength out to hard x r, the fall only past that (a design decision, 2026-11-17). A list that only grows on what is shown is drawn on top of it (a brush stroke);
// any other is drawn again from the game's heights. Returns how many tiles changed (the caller redraws the view).
// Only the samples a stamp reaches are written again into the meshes (measured, 2026-11-17, of the brush: a step rebuilt every touched tile at all four
// levels of detail, 33 ms; now the patch under the brush, each level's own vertices).
let shownGround = [];
const GROUND_LOW = 0.008;      // (m: ground lowered to the bottom stays just above it, as the build's)
const STAMP_LEN = new Set([4, 5, 7, 9]);
const sameStamp = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
// a stamp on a tile's heights: the rows and columns it changed {r0, r1, c0, c1}, or null
function stampTile(t, s, pos) {
  const x = s[0] + pos[0], z = s[1] + pos[2], r = s[2], dh = s[3], cell = t.size / 256;
  const pull = s.length === 9 ? s[8] === 1 : s.length >= 5;      // (oot/ground.py parts)
  const to = pull ? s[4] : null, gx = s.length >= 7 ? s[5] : 0, gz = s.length >= 7 ? s[6] : 0;
  const inner = (s.length === 9 ? Math.max(0, Math.min(1, s[7])) : 0) * r, fall = Math.max(r - inner, 1e-9);
  if (x + r < t.x0 || x - r > t.x0 + t.size || z + r < t.z0 || z - r > t.z0 + t.size) return null;
  if (!t.H0) t.H0 = t.H.slice();
  const c0 = Math.max(0, Math.floor((x - r - t.x0) / cell)), c1 = Math.min(256, Math.ceil((x + r - t.x0) / cell));
  const r0 = Math.max(0, Math.floor((z - r - t.z0) / cell)), r1 = Math.min(256, Math.ceil((z + r - t.z0) / cell));
  let hit = false;
  for (let row = r0; row <= r1; row++) for (let c = c0; c <= c1; c++) {
    const i = row * 257 + c;
    if (!(t.H0[i] > 0)) continue;
    const wx = t.x0 + c * cell, wz = t.z0 + row * cell, d = Math.hypot(wx - x, wz - z);
    if (d >= r) continue;
    const u = Math.max(0, (d - inner) / fall), q = 1 - u * u;      // (oot/ground.py weight: 1 out to the hard part, then smooth to 0 at r)
    const goal = to === null ? null : to + gx * (wx - x) + gz * (wz - z);
    t.H[i] = Math.max(GROUND_LOW, t.H[i] + (goal === null ? dh : dh * (goal - t.H[i])) * q * q);
    hit = true;
  }
  return hit ? { r0, r1, c0, c1 } : null;
}
const ALL = { r0: 0, r1: 256, c0: 0, c1: 256 };
const grow = (a, b) => (a ? { r0: Math.min(a.r0, b.r0), r1: Math.max(a.r1, b.r1), c0: Math.min(a.c0, b.c0), c1: Math.max(a.c1, b.c1) } : b);
// a tile's meshes after its heights changed in `rect` (samples): each level of detail's vertices there, and their normals (terrainGeometry's rule)
function reshapeTile(t, rect = ALL) {
  const H = t.H, cell = t.size / 256;
  const h = (r, c) => H[Math.min(256, Math.max(0, r)) * 257 + Math.min(256, Math.max(0, c))];
  t.lod.levels.forEach((lv, k) => {
    const step = [1, 2, 4, 8][k], n = 256 / step + 1, g = lv.object.geometry;
    const P = g.attributes.position, N = g.attributes.normal;
    if (!P || !N) return;
    const pos = P.array, nrm = N.array;
    const ra = Math.max(0, Math.floor((rect.r0 - 1) / step)), rb = Math.min(n - 1, Math.ceil((rect.r1 + 1) / step));
    const ca = Math.max(0, Math.floor((rect.c0 - 1) / step)), cb = Math.min(n - 1, Math.ceil((rect.c1 + 1) / step));
    for (let r = ra; r <= rb; r++) for (let c = ca; c <= cb; c++) {
      const R = r * step, C = c * step, v = r * n + c;
      pos[v * 3 + 1] = h(R, C);
      const dx = (h(R, C + 1) - h(R, C - 1)) / (2 * cell), dz = (h(R + 1, C) - h(R - 1, C)) / (2 * cell), l = Math.hypot(dx, 1, dz);
      nrm[v * 3] = -dx / l; nrm[v * 3 + 1] = 1 / l; nrm[v * 3 + 2] = -dz / l;
    }
    P.needsUpdate = true; N.needsUpdate = true;
    g.computeBoundingSphere();
  });
  t.yr = null;      // (scene.js keeps each tile's lowest and highest ground for the mouse's ray: this one's is measured again)
}
export function groundScene() { return S.groundScene || null; }
// the ground's own grid under (x, z): the edge of one square of the finest tile of the set's own scene there (metres), or null where it has none.
// Hyrule Field's tiles go from 31 m (0.12 m squares) to 500 m and more (2 m squares): how sharp an edge the ground can draw differs from place to
// place (edit/ground.js caps the brush's Hardness by it)
export function groundCell(x, z) {
  let best = null;
  for (const t of S.terrainTiles || []) {
    if (!t.own || x < t.x0 || z < t.z0 || x > t.x0 + t.size || z > t.z0 + t.size) continue;
    const c = t.size / 256;
    if (best === null || c < best) best = c;
  }
  return best;
}
export function showGround(stamps = []) {
  const gs = S.groundScene, own = (S.terrainTiles || []).filter((t) => t.own);
  if (!gs || !own.length) { shownGround = []; return 0; }
  const list = (stamps || []).filter((s) => Array.isArray(s) && STAMP_LEN.has(s.length) && s[2] > 0);
  const grows = list.length >= shownGround.length && shownGround.every((s, i) => sameStamp(s, list[i]));
  const changed = new Map();
  if (!grows) {
    for (const t of own) if (t.H0) { t.H.set(t.H0); changed.set(t, ALL); }
    for (const s of list) for (const t of own) { const d = stampTile(t, s, gs.pos); if (d) changed.set(t, grow(changed.get(t), d)); }
  } else for (const s of list.slice(shownGround.length)) for (const t of own) { const d = stampTile(t, s, gs.pos); if (d) changed.set(t, grow(changed.get(t), d)); }
  shownGround = list.map((s) => s.slice());
  for (const [t, rect] of changed) reshapeTile(t, rect);
  if (changed.size) S.terrainTiles = S.terrainTiles.slice();      // (a new list: scene.js measures the ground's box again, for the mouse's ray)
  emit("ground:shown", shownGround);      // (the game's voxel cubes follow it as the build will: voxels.js)
  return changed.size;
}
// the stamps the view draws now (the scene's metres, hardness capped), as showGround last had them
export const groundShown = () => shownGround;
export function applyTerrain() {
  if (!S.terrain) return;
  S.terrain.visible = S.scenery !== "hidden";
  S.terrain.traverse((o) => { if (o.isMesh) o.material = S.look === "role" ? terrainPlain : o.userData.own; });
}

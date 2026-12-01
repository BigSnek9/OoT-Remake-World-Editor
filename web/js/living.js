// The living view (tasks\MAKER.md section 8, "creative mode"): characters and enemies play their idle clip on a loop,
// from the game's own data only. Skins come from the server's POST /api/skin (oot.bfres: bone indices and weights per
// vertex, the skeleton's rest pose); clips from the server's GET /api/anim (sampled tracks per bone). Nothing is imitated:
// a type with no clip from the server stands still in its rest pose, as before.
//
// Drawing: GPU skinning on the instanced meshes scene.js already draws. Each skinned mesh gets its own bone texture
// (one row per instance: that instance's skin matrices, world(bone, frame) x inverse(world(bone, rest))) and its own
// view of each material (Object.create of the shared one, so textures that arrive later still show), whose vertex
// shader skins position and normal. Shadows skin the same way. Instances fall into 8 phase groups (from their hash),
// so a frame costs at most 8 poses per type however many there are.
//
// Material animations (the server's GET /api/anim?mat=1, the game's FMAA clips): water, waterfalls and flowing textures
// slide by the game's own texture-matrix tracks. Which clip plays: the ones the actor table names for the type
// (ActorInfo `ASInfoAutoPlayMaterials`, the list's "auto"; 177 types: the five poison bog planes share one anim file of
// five clips and each names its own); for a type it names none, the server's rule: a clip plays on a model whose material
// names it lists (POST /api/matnames), the clip named like the type first, else the first one per material. Not played: "_Color" clips (a colour variant chosen once, not an animation),
// and "other values" tracks (shader parameters the game names by hash: their meaning is not decoded). The viewer's water
// samples one normal map, so a water material follows its first texture matrix only, with the model's own normal map.
// Water planes with no texture coordinates (their material maps world x / z: materials.js waterMaterial) slide by the
// clip's ns_tex_mtx0 translate, read as metres on world x / z (an inference: the shader graph is not decoded); the
// planes with no clip (Kokiri Forest, Zora's Domain flow maps) stay still.
import * as THREE from "three";
import { S, local, emit } from "./state.js";
import { api } from "./api.js";
import { loadTexture, water } from "./materials.js";

const redraw = () => import("./scene.js").then((m) => m.requestDraw());

const PHASES = 8;
const TEX_MTX0 = "5e0f8e359deb7624";   // (ns_tex_mtx0 by its name hash: oot.bfres.TEX_MTX)
const MTX = [TEX_MTX0, "50c1cd846e0ac918", "90b8a4f549d4833d", "6c1ce8c59b7933be"];   // (ns_tex_mtx0 … 3: oot.bfres.POISON_MTX)
const KEY = "living";
let on = local.get(KEY, true) !== false;
const skins = new Map();    // type -> {nb, parent, rest (10 per bone: t3 r4 s3), inv (16 per bone)} | null
const clips = new Map();    // type -> {fps, frames, loop, data (frames x nb x 10, in the skin's bone order)} | null
const asked = new Set();    // types whose skin and clip were asked for
const live = new Set();     // {mesh, type, ids, tex, data, phase (Uint8Array per row)}
let animServed = null;      // null: not known yet; false: GET /api/anim not served (by the server)
let probing = null;         // the first request, while the route is not known

export const living = {
  get on() { return on; },
  set(v) {
    v = !!v;
    if (v === on) return;
    on = v;
    local.set(KEY, on);
    emit("living:changed", { on });
    redraw();   // (off: the meshes are drawn again without skinning, in the rest pose, at no cost)
  },
  // what is running, for the status line and tests
  state: () => ({ on, animServed, skins: [...skins.values()].filter(Boolean).length, clips: [...clips.values()].filter(Boolean).length, meshes: live.size,
    matTypes: [...mats.values()].filter(Boolean).length, matMeshes: matLive.size }),
};

// ---------- data ----------
const isCharacter = (t) => /^(Npc_|Enemy_|Animal_|EnvironmentalAnimal_)/.test(t);

// The skins and idle clips of these types (characters only), once each. Redraws when something arrives.
export async function prepare(types) {
  const want = [...new Set(types)].filter((t) => isCharacter(t) && !asked.has(t) && S.geo.has(t));
  if (!want.length || animServed === false) return;
  for (const t of want) asked.add(t);
  // (clips first: without the server's route there is nothing to play, so the skins are not even fetched; one type asks
  // first, so a missing route costs one request, not one per type)
  const idle = new Map(), face = new Map();
  const ask = async (t) => {
    try {
      const r = await api.get(`/api/anim?type=${encodeURIComponent(t)}`);
      animServed = true;
      if (r && typeof r.idle === "string" && r.idle) {
        idle.set(t, r.idle);
        // (the face: the game layers a face clip over the body's; without it the eyelids stay in the rest pose, shut.
        // The one named for the idle, else the neutral one; it moves only face bones, none of the body's)
        const has = new Set((r.clips || []).map((c) => c && c.name));
        const f = [`Face_${r.idle}`, "Face_Def_Normal_Wait"].find((n) => has.has(n));
        if (f) face.set(t, f);
      } else clips.set(t, null);
    } catch (e) {
      if (e.status === 404 && (e.code === "no-route" || e.code === "http")) animServed = false;
      clips.set(t, null);
    }
  };
  if (animServed !== true) { probing = probing || ask(want[0]); await probing; probing = null; }
  if (animServed === false) return;
  await Promise.all(want.filter((t) => !clips.has(t) && !idle.has(t)).map(ask));
  if (!idle.size) return;
  await loadSkins([...idle.keys()]);
  const get = (t, clip) => fetch(`/api/anim?type=${encodeURIComponent(t)}&clip=${encodeURIComponent(clip)}&compact=1`)
    .then((r) => (r.ok ? r.arrayBuffer() : null)).catch(() => null);
  await Promise.all([...idle].filter(([t]) => skins.get(t)).map(async ([t, clip]) => {
    try {
      const [body, f] = await Promise.all([get(t, clip), face.has(t) ? get(t, face.get(t)) : null]);
      if (!body) { clips.set(t, null); return; }
      clips.set(t, withFace(clipOf(body, t), f ? clipOf(f, t) : null));
    } catch (e) { clips.set(t, null); }
  }));
  emit("living:changed", { on });
  redraw();
}

async function loadSkins(types) {
  let buf;
  try { buf = await api.postBin("/api/skin", { types }); } catch (e) { return; }
  const n = new DataView(buf).getUint32(0, true);
  const index = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))).skins || {};
  for (const t of types) {
    const sk = index[t];
    if (!sk || !S.geo.has(t)) { skins.set(t, null); continue; }
    skins.set(t, skinOf(sk, buf, 4 + n));
  }
}

// the skin: each shape's bone influences, the rest pose and its inverse world matrices
function skinOf(sk, buf, base) {
  // (one value per influence, bone x 256 + weight, exact in float32: the probe-lit materials already use 15 of
  // WebGL's 16 vertex attributes)
  // (wide: 8 influences a vertex, POST /api/skin {wide}: the Model Viewer's. The first four as ever; the other four in parts2, a second
  // attribute. A face is on up to 8 bones: with its 4 largest alone Nabooru's nose and cheeks went out of shape as she moved)
  const parts = new Map(), parts2 = new Map();
  let wide = false;
  for (const [k, s] of Object.entries(sk.shapes || {})) {
    if (!s) continue;
    const n = s.k === 8 ? 8 : 4;
    const ix = new Uint16Array(buf, base + s.ix, s.v * n), wt = new Uint8Array(buf, base + s.wt, s.v * n), bw = new Float32Array(s.v * 4);
    if (n === 4) { for (let i = 0; i < s.v * 4; i++) bw[i] = ix[i] * 256 + wt[i]; }
    else {
      const bw2 = new Float32Array(s.v * 4);
      for (let v = 0; v < s.v; v++) for (let j = 0; j < 4; j++) {
        bw[v * 4 + j] = ix[v * 8 + j] * 256 + wt[v * 8 + j];
        bw2[v * 4 + j] = ix[v * 8 + 4 + j] * 256 + wt[v * 8 + 4 + j];
      }
      parts2.set(k, bw2); wide = true;
    }
    parts.set(k, bw);
  }
  const nb = sk.bones.length, parent = new Int16Array(nb), restv = new Float32Array(nb * 10);
  sk.bones.forEach((b, i) => { parent[i] = b.p; restv.set([...b.t, ...b.r, ...b.s], i * 10); });
  const world = worldOf(restv, parent, nb), inv = new Float32Array(nb * 16), m = new THREE.Matrix4();
  for (let i = 0; i < nb; i++) { m.fromArray(world, i * 16).invert(); m.toArray(inv, i * 16); }
  return { nb, parent, rest: restv, inv, names: sk.bones.map((b) => b.n), parts, parts2, wide };
}
// the bone attribute on a geometry of the type, in its draw order (each area load brings new geometries, so it is
// built for whichever one is drawn)
function boneAttr(sk, g) {
  const nv = g.attributes.position.count, bw = new Float32Array(nv * 4);
  for (let v = 0; v < nv; v++) bw[v * 4] = 255;   // (a shape not read: on the root bone, still)
  for (const [k, vo, v] of g.userData.order || []) {
    const p = sk.parts.get(String(k));
    if (p && p.length === v * 4) bw.set(p, vo * 4);
  }
  g.setAttribute("aBone", new THREE.BufferAttribute(bw, 4));
  if (!sk.wide) return;
  const bw2 = new Float32Array(nv * 4);      // (zeros: no weight)
  for (const [k, vo, v] of g.userData.order || []) {
    const p = sk.parts2.get(String(k));
    if (p && p.length === v * 4) bw2.set(p, vo * 4);
  }
  g.setAttribute("aBone2", new THREE.BufferAttribute(bw2, 4));
}

// the server's clip: u32 length of a JSON header, the header {fps, frames, loop, bones [names], data offset}, float32 data
// frames x bones x 10 (t3, quaternion x y z w, s3), local to the parent. Put in the skin's bone order by name; bones
// the clip does not name keep their rest values.
function clipOf(buf, t, sk = skins.get(t)) {
  const n = new DataView(buf).getUint32(0, true);
  const h = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  const frames = Math.max(1, h.frames | 0), names = Array.isArray(h.bones) ? h.bones : [];
  // (the server's `data` is the offset from the start of the body; older drafts gave it after the header)
  const off = (h.data | 0) >= 4 + n ? h.data | 0 : 4 + n + (h.data | 0);
  const at = new Map(sk.names.map((b, i) => [b, i]));   // (the clip's bones to the skin's, by name)
  const base = Float32Array.from(sk.rest);
  // compact=1 (server commit d838a81): frames x moving x 10, then held x 10; every other bone keeps its rest pose
  const moving = h.compact ? (h.moving || []) : names.map((_, i) => i), held = h.compact ? (h.held || []) : [];
  const src = new Float32Array(buf, off, frames * moving.length * 10 + held.length * 10);
  held.forEach((ci, j) => { const b = at.get(names[ci]); if (b !== undefined) base.set(src.subarray((frames * moving.length + j) * 10, (frames * moving.length + j + 1) * 10), b * 10); });
  const keep = moving.map((ci, j) => [at.get(names[ci]), j]).filter(([b]) => b !== undefined);
  const mv = Int16Array.from(keep.map(([b]) => b)), m = mv.length, data = new Float32Array(frames * m * 10);
  for (let f = 0; f < frames; f++) keep.forEach(([, j], k) => data.set(src.subarray((f * moving.length + j) * 10, (f * moving.length + j + 1) * 10), (f * m + k) * 10));
  const hb = Int16Array.from(held.map((ci) => at.get(names[ci])).filter((b) => b !== undefined));
  return { fps: Number(h.fps) || 30, frames, loop: h.loop !== false, base, mv, data, held: hb };
}
// the face clip over the body's: its held bones into the base, its moving ones a second layer with its own length
function withFace(c, f) {
  if (!f || !f.mv.length) return c;
  for (const b of f.held) c.base.set(f.base.subarray(b * 10, b * 10 + 10), b * 10);
  c.face = { fps: f.fps, frames: f.frames, loop: f.loop, mv: f.mv, data: f.data };
  return c;
}
// the eyes' clip (EyeScroll_: where the eyes look, the brows and lids with them) over both: a third layer, the same way. One that only holds
// (EyeScroll_Front: looking ahead) is its held bones alone
function withEyes(c, e) {
  if (!e) return c;
  for (const b of e.held) c.base.set(e.base.subarray(b * 10, b * 10 + 10), b * 10);
  if (e.mv.length) c.eyes = { fps: e.fps, frames: e.frames, loop: e.loop, mv: e.mv, data: e.data };
  return c;
}
// (a clip in the skin's own bone order, every bone moving: the tests' shape)
function fullClip(sk, c) {
  return c.mv ? c : { ...c, base: Float32Array.from(sk.rest), mv: Int16Array.from({ length: sk.nb }, (_, i) => i) };
}

// ---------- poses ----------
const _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _t = new THREE.Vector3(), _s = new THREE.Vector3();
const _pm = new THREE.Matrix4(), _sm = new THREE.Matrix4(), _inv = new THREE.Matrix4();   // (kept: thousands of bones are posed every frame)
function worldOf(local10, parent, nb, out = new Float32Array(nb * 16)) {
  for (let i = 0; i < nb; i++) {
    const o = i * 10;
    _t.set(local10[o], local10[o + 1], local10[o + 2]);
    _q.set(local10[o + 3], local10[o + 4], local10[o + 5], local10[o + 6]).normalize();
    _s.set(local10[o + 7], local10[o + 8], local10[o + 9]);
    _m.compose(_t, _q, _s);
    const p = parent[i];
    if (p >= 0 && p < i) _pm.fromArray(out, p * 16).multiply(_m).toArray(out, i * 16);
    else _m.toArray(out, i * 16);
  }
  return out;
}
// the skin matrices at a (fractional) frame: tracks blended between the two frames around it
const _a = new THREE.Quaternion(), _b = new THREE.Quaternion();
function poseAt(sk, clip, frame, out, faceFrame = 0, eyeFrame = 0) {
  const loc = poseAt.tmp && poseAt.tmp.length >= sk.nb * 10 ? poseAt.tmp : (poseAt.tmp = new Float32Array(sk.nb * 10));
  loc.set(clip.base);   // (the bones that do not move: rest, or the pose the clip holds)
  layer(loc, clip, frame);
  if (clip.face) layer(loc, clip.face, faceFrame);
  if (clip.eyes) layer(loc, clip.eyes, eyeFrame);
  const world = worldOf(loc, sk.parent, sk.nb, poseAt.w && poseAt.w.length >= sk.nb * 16 ? poseAt.w : (poseAt.w = new Float32Array(sk.nb * 16)));
  for (let i = 0; i < sk.nb; i++) _sm.fromArray(world, i * 16).multiply(_inv.fromArray(sk.inv, i * 16)).toArray(out, i * 16);
  return out;
}
// a clip's moving bones at a (fractional) frame into the local pose
const LERPED = [0, 1, 2, 7, 8, 9];   // (of a bone's ten numbers: where it is and its size; its turn, 3 to 6, is slerped)
function layer(loc, clip, frame) {
  const f0 = Math.floor(frame) % clip.frames, f1 = clip.loop ? (f0 + 1) % clip.frames : Math.min(clip.frames - 1, f0 + 1), k = frame - Math.floor(frame);
  const A = clip.data, mv = clip.mv, nm = mv.length, a0 = f0 * nm * 10, a1 = f1 * nm * 10;
  for (let j = 0; j < nm; j++) {
    const i = mv[j] * 10, o = j * 10;
    for (const c of LERPED) loc[i + c] = A[a0 + o + c] + (A[a1 + o + c] - A[a0 + o + c]) * k;
    _a.set(A[a0 + o + 3], A[a0 + o + 4], A[a0 + o + 5], A[a0 + o + 6]);
    _b.set(A[a1 + o + 3], A[a1 + o + 4], A[a1 + o + 5], A[a1 + o + 6]);
    _a.slerp(_b, k);
    loc[i + 3] = _a.x; loc[i + 4] = _a.y; loc[i + 5] = _a.z; loc[i + 6] = _a.w;
  }
}

// ---------- the meshes scene.js draws ----------
const byMesh = new WeakMap();   // mesh -> its entry in live
// highlight.js: a skinned mesh's bone texture (a row per instance, as LV_HEAD reads it), null when it is not skinned now
export const boneTexture = (mesh) => { const e = on && byMesh.get(mesh); return e && live.has(e) ? e.tex : null; };
export { LV_HEAD };
const LV_HEAD = `
uniform highp sampler2D uBones;
attribute vec4 aBone;
mat4 lvBone(float v) { float b = floor(v / 256.0); float w = (v - b * 256.0) / 255.0; int x = int(b) * 4; int y = gl_InstanceID;
  if (w <= 0.0) return mat4(0.0);
  return w * mat4(texelFetch(uBones, ivec2(x, y), 0), texelFetch(uBones, ivec2(x + 1, y), 0), texelFetch(uBones, ivec2(x + 2, y), 0), texelFetch(uBones, ivec2(x + 3, y), 0)); }
#ifdef LV_WIDE
attribute vec4 aBone2;
mat4 lvSkin() { return lvBone(aBone.x) + lvBone(aBone.y) + lvBone(aBone.z) + lvBone(aBone.w) + lvBone(aBone2.x) + lvBone(aBone2.y) + lvBone(aBone2.z) + lvBone(aBone2.w); }
#else
mat4 lvSkin() { return lvBone(aBone.x) + lvBone(aBone.y) + lvBone(aBone.z) + lvBone(aBone.w); }
#endif
`;
function inject(sh, uniforms) {
  sh.uniforms.uBones = uniforms.uBones;
  sh.vertexShader = (uniforms.lvWide ? "#define LV_WIDE" + String.fromCharCode(10) : "") + LV_HEAD + sh.vertexShader
    .replace("#include <beginnormal_vertex>", "#include <beginnormal_vertex>\nobjectNormal = mat3(lvSkin()) * objectNormal;\n#ifdef USE_TANGENT\nobjectTangent = mat3(lvSkin()) * objectTangent;\n#endif")
    .replace("#include <begin_vertex>", "#include <begin_vertex>\ntransformed = (lvSkin() * vec4(transformed, 1.0)).xyz;");
}
// a view of a shared material for one skinned mesh: everything (textures, version, its own shader hooks) read live from
// the original, plus the skinning
let ids = 1 << 30;
function derive(orig, uniforms) { return deriveWith(orig, (sh) => inject(sh, uniforms), uniforms.lvWide ? "lv8" : "lv"); }
function deriveWith(orig, hook, tag) {
  const m = Object.create(orig);
  Object.defineProperty(m, "id", { value: ids++ });
  m.uuid = THREE.MathUtils.generateUUID();
  m._listeners = {};
  m.onBeforeCompile = (sh, r) => { orig.onBeforeCompile.call(orig, sh, r); hook(sh); };
  const key = orig.customProgramCacheKey.bind(orig);
  m.customProgramCacheKey = () => key() + "|" + tag;
  return m;
}
const depthBase = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
const distBase = new THREE.MeshDistanceMaterial();

// scene.js: a mesh of a type was drawn (list: its instances in row order)
export function attach(mesh, type, list) {
  if (!on) return;
  attachMat(mesh, type);
  if (!isCharacter(type)) return;
  if (!asked.has(type)) { prepare([type]); return; }   // (asked once per type; a redraw follows when it arrives)
  const sk = skins.get(type), clip = clips.get(type);
  if (!sk || !clip || !mesh.isInstancedMesh) return;
  const base = S.geo.get(type);
  if (!base) return;
  if (!base.attributes.aBone) boneAttr(sk, base);
  if (!mesh.geometry.attributes.aBone) mesh.geometry.setAttribute("aBone", base.attributes.aBone);
  const rows = list.length, data = new Float32Array(sk.nb * 4 * rows * 4);
  const tex = new THREE.DataTexture(data, sk.nb * 4, rows, THREE.RGBAFormat, THREE.FloatType);
  tex.needsUpdate = true;
  const uniforms = { uBones: { value: tex } };
  mesh.material = Array.isArray(mesh.material) ? mesh.material.map((m) => derive(m, uniforms)) : derive(mesh.material, uniforms);
  mesh.customDepthMaterial = derive(depthBase, uniforms);
  mesh.customDistanceMaterial = derive(distBase, uniforms);
  const phase = new Uint8Array(rows);
  list.forEach((a, i) => { phase[i] = parseInt(String(a.hash).slice(-4), 16) % PHASES || 0; });
  const e = { mesh, type, tex, data, phase, rows };
  live.add(e);
  byMesh.set(mesh, e);
  mesh.addEventListener("removed", () => detach(e));
}
function detach(e) {
  if (!live.delete(e)) return;
  byMesh.delete(e.mesh);
  e.tex.dispose();
  const m = e.mesh;   // (its own material views: the shared originals stay)
  for (const x of [...(Array.isArray(m.material) ? m.material : [m.material]), m.customDepthMaterial, m.customDistanceMaterial]) if (x) x.dispose();
}

// ---------- material animations ----------
const mats = new Map();       // type -> [{index: material index, track}] | null (no clip that plays)
const matAsked = new Set();
const matClipCache = new Map();   // "file|clip" -> Promise of {frames, loop, step, fps, srt: [[material name, samples]]}
const matLive = new Set();    // {mesh, views}
const matWanted = new Set();
let matFlush = null;
// the clip list of every type drawn, a few requests at a time; then the material names and the clips that play
function askMat(type) {
  if (matAsked.has(type) || animServed === false) return;
  matAsked.add(type);
  matWanted.add(type);
  matFlush = matFlush || Promise.resolve().then(flushMat);
}
async function flushMat() {
  const types = [...matWanted];
  matWanted.clear();
  matFlush = null;
  const lists = new Map();
  let i = 0;
  const worker = async () => {
    while (i < types.length) {
      const t = types[i++];
      try {
        const r = await fetch(`/api/anim?type=${encodeURIComponent(t)}&mat=1`);
        if (!r.ok) { mats.set(t, null); continue; }
        const all = ((await r.json()).clips || []).filter((c) => (c.kinds || []).includes("texture matrix") && !/_Color$/i.test(c.name));
        const play = all.some((c) => c.auto) ? all.filter((c) => c.auto) : all;   // (the ones the actor table plays, where it names any)
        if (play.length) lists.set(t, play); else mats.set(t, null);
      } catch (e) { mats.set(t, null); }
    }
  };
  await Promise.all(Array.from({ length: 6 }, worker));
  if (!lists.size) return;
  let names = {};
  try { names = await api.post("/api/matnames", { types: [...lists.keys()] }); } catch (e) { /* (an old server: nothing plays) */ }
  await Promise.all([...lists].map(async ([t, list]) => {
    const own = names[t] || [];
    // the clip named like the type first, then the others; per material the first clip that moves it
    list.sort((a, b) => (b.name === t) - (a.name === t));
    const out = [], taken = new Set();
    for (const c of list) {
      if (!c.materials.some((n) => own.includes(n) && !taken.has(n))) continue;
      const key = c.file + "|" + c.name;
      if (!matClipCache.has(key)) matClipCache.set(key, fetch(`/api/anim?type=${encodeURIComponent(t)}&mat=1&clip=${encodeURIComponent(c.name)}`)
        .then((r) => (r.ok ? r.json() : null)).then(trackOf).catch(() => null));
      const clip = await matClipCache.get(key);
      if (!clip) continue;
      for (const [name, values, tex0, each] of clip.srt) {
        if (taken.has(name) || !own.includes(name)) continue;
        const time = { frames: clip.frames, loop: clip.loop, step: clip.step, fps: clip.fps };
        const mtx = MTX.map((h) => (each[h] ? { ...time, values: each[h] } : null));
        own.forEach((n, index) => { if (n === name) out.push({ index, track: { ...time, values }, tex0: tex0 ? { ...time, values: tex0 } : null, mtx }); });
        taken.add(name);
      }
    }
    mats.set(t, out.length ? out : null);
  }));
  emit("living:changed", { on });
  redraw();
}
// a clip's first moving texture matrix per material: samples of su, sv, rot, tu, tv
function trackOf(j) {
  if (!j || !Array.isArray(j.materials)) return null;
  const srt = [];
  for (const m of j.materials) {
    // (mode 0 only, the one formula below; the game animates no other)
    const e = (m.srt || []).find((x) => x.moves && Array.isArray(x.values) && x.values.length && !x.mode);
    // (and ns_tex_mtx0's own track, the water planes' ripple matrix: materials.js waterMaterial)
    const w = (m.srt || []).find((x) => x.param === TEX_MTX0 && x.moves && Array.isArray(x.values) && x.values.length && !x.mode);
    // (and every moving one by its name: the poison bog moves four, poison.js)
    const each = {};
    for (const x of m.srt || []) if (MTX.includes(x.param) && x.moves && Array.isArray(x.values) && x.values.length && !x.mode) each[x.param] = Float32Array.from(x.values.flat());
    if (e) srt.push([m.material, Float32Array.from(e.values.flat()), w ? Float32Array.from(w.values.flat()) : null, each]);
  }
  return srt.length ? { frames: Math.max(1, j.frames | 0), loop: j.loop !== false, step: Math.max(1, j.step | 0), fps: Number(j.fps) || 30, srt } : null;
}
// the texture coordinates through the game's matrix. Every matrix the game animates is mode 0 (server commit e3f2c44), the
// BFRES format's "Maya" texture matrix: turned about the texture's centre, translated, then scaled, so the slide in tiles
// is translate x scale (the clips loop on whole tiles only that way)
const MA_HEAD = `
uniform vec2 uMaS; uniform float uMaR; uniform vec2 uMaT;
vec2 maSrt(vec2 uv) { float c = cos(uMaR), n = sin(uMaR);
  return uMaS * vec2(c * uv.x + n * uv.y + 0.5 - 0.5 * c - 0.5 * n - uMaT.x, -n * uv.x + c * uv.y + 0.5 + 0.5 * n - 0.5 * c + uMaT.y); }
`;
const MA_UV = `#include <uv_vertex>
#ifdef USE_MAP
vMapUv = maSrt(MAP_UV);
#endif
#ifdef USE_NORMALMAP
vNormalMapUv = maSrt(NORMALMAP_UV);
#endif`;
function attachMat(mesh, type) {
  if (!matAsked.has(type)) { askMat(type); return; }
  const list = mats.get(type), g = S.geo.get(type);
  if (!list || !g || !Array.isArray(mesh.material)) return;
  const tex = g.userData.textures || [], views = [];
  mesh.material = mesh.material.map((orig, gi) => {
    const x = tex[gi], hit = x && list.find((e) => e.index === x.m);
    if (orig && orig.userData && orig.userData.poison) {   // (the poison bog: its four texture matrices' translates, poison.js uPT)
      if (!hit || !hit.mtx.some(Boolean)) return orig;
      const base = orig.userData.poison.u.uPT.value;
      const u = { uPT: { value: base.map((v) => v.clone()) } };
      const v = deriveWith(orig, (sh) => { Object.assign(sh.uniforms, u); }, "pt");
      views.push({ v, u, mtx: hit.mtx });
      return v;
    }
    if (orig && orig.userData && orig.userData.water) {   // (a water plane: its ripples on world x / z, moved by ns_tex_mtx0)
      if (!hit || !hit.tex0) return orig;
      const u = { uWT: { value: new THREE.Vector2() } };
      const v = deriveWith(orig, (sh) => { Object.assign(sh.uniforms, u); }, "wt");
      views.push({ v, u, track: hit.tex0, world: true });
      return v;
    }
    if (!hit || !hasUv(g, gi)) return orig;   // (no texture coordinates: the game makes them in its shader, not decoded)
    const u = { uMaS: { value: new THREE.Vector2(1, 1) }, uMaR: { value: 0 }, uMaT: { value: new THREE.Vector2() } };
    const v = deriveWith(orig, (sh) => {
      Object.assign(sh.uniforms, u);
      sh.vertexShader = MA_HEAD + sh.vertexShader.replace("#include <uv_vertex>", MA_UV);
    }, "ma");
    // (water: the model's own ripple normals, moved by its own track, instead of the shared common one)
    if (orig === water && x.nmap) loadTexture(x.nmap).then((r) => { if (r) { v.normalMap = r.t; v.needsUpdate = true; } });
    views.push({ v, u, track: hit.track });
    return v;
  });
  if (!views.length) return;
  const e = { mesh, views };
  matLive.add(e);
  mesh.addEventListener("removed", () => { if (matLive.delete(e)) for (const w of e.views) w.v.dispose(); });
}
// whether a group of the geometry has texture coordinates that vary (the water planes have none: all 0, 0)
function hasUv(g, gi) {
  const k = g.userData.uvVaries || (g.userData.uvVaries = new Map());
  if (k.has(gi)) return k.get(gi);
  const grp = g.groups.find((x) => x.materialIndex === gi), uv = g.attributes.uv, ix = g.index;
  let yes = false;
  if (grp && uv && ix) {
    const u0 = uv.getX(ix.getX(grp.start)), v0 = uv.getY(ix.getX(grp.start));
    for (let i = grp.start; i < grp.start + grp.count && !yes; i++) { const j = ix.getX(i); yes = uv.getX(j) !== u0 || uv.getY(j) !== v0; }
  }
  k.set(gi, yes);
  return yes;
}
function tickMat(now) {
  const sec = now / 1000;
  for (const e of matLive) for (const { u, track, world, mtx } of e.views) {
    if (mtx) { for (let j = 0; j < 4; j++) if (mtx[j]) slide(mtx[j], sec, u.uPT.value[j]); continue; }
    const k = track;
    let f = sec * k.fps;
    f = k.loop ? f % k.frames : Math.min(f, k.frames - 1);
    const n = k.values.length / 5, s = f / k.step, i0 = Math.floor(s) % n, i1 = k.loop ? (i0 + 1) % n : Math.min(n - 1, i0 + 1), w = s - Math.floor(s);
    const at = (j) => k.values[i0 * 5 + j] + (k.values[i1 * 5 + j] - k.values[i0 * 5 + j]) * w;
    // (across the loop's end the last sample is held: blending back to the first would slide many tiles at once)
    if (world) {   // (a water plane: only the translate, in metres on world x / z; its scale is the material's)
      if (i1 < i0) u.uWT.value.set(k.values[i0 * 5 + 3], k.values[i0 * 5 + 4]); else u.uWT.value.set(at(3), at(4));
      continue;
    }
    u.uMaS.value.set(at(0), at(1)); u.uMaR.value = at(2);
    if (i1 < i0) u.uMaT.value.set(k.values[i0 * 5 + 3], k.values[i0 * 5 + 4]); else u.uMaT.value.set(at(3), at(4));
  }
}

// a track's translate at this moment into v (as the water planes': across the loop's end the last sample is held)
function slide(k, sec, v) {
  let f = sec * k.fps;
  f = k.loop ? f % k.frames : Math.min(f, k.frames - 1);
  const n = k.values.length / 5, s = f / k.step, i0 = Math.floor(s) % n, i1 = k.loop ? (i0 + 1) % n : Math.min(n - 1, i0 + 1), w = s - Math.floor(s);
  if (i1 < i0) { v.set(k.values[i0 * 5 + 3], k.values[i0 * 5 + 4]); return; }
  v.set(k.values[i0 * 5 + 3] + (k.values[i1 * 5 + 3] - k.values[i0 * 5 + 3]) * w, k.values[i0 * 5 + 4] + (k.values[i1 * 5 + 4] - k.values[i0 * 5 + 4]) * w);
}

// main.js, every frame: each skinned mesh's bone texture at this moment
// (a pose's array is kept from frame to frame and filled again, not made new each frame: `at` says which frame filled it)
const poses = new Map();   // "type|phase" -> {p: Float32Array, at: the frame it was worked out in}
let frameNo = 0;
export function tick(now) {
  if (on && matLive.size) tickMat(now);
  if (!on || !live.size) return;
  frameNo++;
  if (poses.size > 2048) poses.clear();   // (types long gone: start again)
  const sec = now / 1000;
  for (const e of live) {
    const sk = skins.get(e.type), clip = clips.get(e.type);
    if (!sk || !clip) continue;
    const len = clip.frames;
    for (let r = 0; r < e.rows; r++) {
      const ph = e.phase[r], key = e.type + "|" + ph;
      let c = poses.get(key);
      if (!c || c.p.length !== sk.nb * 16) poses.set(key, c = { p: new Float32Array(sk.nb * 16), at: 0 });
      if (c.at !== frameNo) {
        c.at = frameNo;
        // (a previewed clip starts at its first frame for every piece: clip.t0, previewClips)
        const f = (clip.t0 !== undefined ? Math.max(0, sec - clip.t0) * clip.fps : sec * clip.fps + (ph / PHASES) * len) % len, F = clip.face;
        const ff = F ? (F.loop ? (sec * F.fps + (ph / PHASES) * F.frames) % F.frames : Math.min(sec * F.fps, F.frames - 1)) : 0;
        poseAt(sk, clip, clip.loop ? f : Math.min(f, len - 1), c.p, ff);
      }
      e.data.set(c.p, r * sk.nb * 16);
    }
    e.tex.needsUpdate = true;
  }
}

// ---------- a model on its own (the model viewer, modelview.js) ----------
// The model viewer (a design decision, 2026-11-14): a model to see full screen, turn and examine. The
// viewer draws ONE copy of a type in its own scene; this gives it the same skinning the level view uses, apart from the
// level's meshes: the type need not be in the open area, and nothing in the level moves.
//   clipList(type) -> {idle, clips: [{name, frames, loop}]}   the game's own clips for the type (GET /api/anim)
//   makeRig(type, geometry, materials) -> null (no skeleton the server can read) | {materials, bones, play(name) ->
//     {name, frames, fps, loop} | null, stop(), pose(frame) -> the frame shown, get clip, dispose()}
//     materials: views of the ones given, with the skinning in their vertex shader (use these on the mesh)
const lists = new Map();      // type -> Promise<{idle, clips}>
const rigSkins = new Map();   // type -> Promise<skin | null>
export function clipList(type) {
  if (!lists.has(type)) lists.set(type, api.get(`/api/anim?type=${encodeURIComponent(type)}`).then(
    (r) => ({ idle: (r && r.idle) || null, clips: (r && Array.isArray(r.clips) ? r.clips : []).filter((c) => c && c.name) }),
    () => { lists.delete(type); return { idle: null, clips: [] }; }));
  return lists.get(type);
}
function rigSkin(type) {
  if (!rigSkins.has(type)) rigSkins.set(type, (async () => {
    try {
      const buf = await api.postBin("/api/skin", { types: [type], wide: true });      // (wide: all 8 influences a vertex, see skinOf)
      const n = new DataView(buf).getUint32(0, true);
      const sk = (JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))).skins || {})[type];
      return sk ? skinOf(sk, buf, 4 + n) : null;
    } catch (e) { return null; }
  })());
  return rigSkins.get(type);
}
const clipBytes = (type, name) => fetch(`/api/anim?type=${encodeURIComponent(type)}&clip=${encodeURIComponent(name)}&compact=1`)
  .then((r) => (r.ok ? r.arrayBuffer() : null)).catch(() => null);
export async function makeRig(type, geometry, materials) {
  const sk = await rigSkin(type);
  if (!sk || !geometry) return null;
  boneAttr(sk, geometry);
  const data = new Float32Array(sk.nb * 16), tex = new THREE.DataTexture(data, sk.nb * 4, 1, THREE.RGBAFormat, THREE.FloatType);
  const rest = () => { data.fill(0); for (let i = 0; i < sk.nb; i++) for (const d of [0, 5, 10, 15]) data[i * 16 + d] = 1; tex.needsUpdate = true; };
  rest();   // (no clip: every bone where the model was made, the pose it is stored in)
  const uniforms = { uBones: { value: tex }, lvWide: sk.wide };      // (lvWide: not a uniform, a note for inject and derive)
  // THREE LAYERS, as the game plays them (a design decision, 2026-11-18): the body (any clip), the face over it (Face_)
  // and the eyes over both (EyeScroll_). clip: what is drawn; body: the body's clip as read (its base not yet the others'); faceName: the face
  // chosen, null: the game's own for the body (its own face clip, Face_<clip>, else the idle's, else the neutral one); eyesName: null, none
  let clip = null, body = null, faceName = null, eyesName = null, names;
  // (the face's and the eyes' own clock, in the body's frames: they run on past the body's loop, each looping at its own length)
  let run = 0, last = 0;
  const faces = new Map();      // (name -> the face clip, read once)
  const faceOf = (name) => {
    if (!faces.has(name)) faces.set(name, clipBytes(type, name).then((buf) => (buf ? clipOf(buf, type, sk) : null)));
    return faces.get(name);
  };
  // (the face: the game layers a face clip over the body's; without it the eyelids keep their rest pose, shut)
  const gameFace = async (bodyName) => {
    if (!names) { const l = await clipList(type); names = { idle: l.idle, has: new Set(l.clips.map((c) => c.name)) }; }
    const f = [bodyName && `Face_${bodyName}`, names.idle && `Face_${names.idle}`, "Face_Def_Normal_Wait"].find((n) => n && names.has.has(n));
    return f ? faceOf(f) : null;
  };
  // the body's clip with this face and these eyes over it (on a copy of its base: their held bones go there, and others may come later)
  const dress = async (b, name) => {
    const [f, e] = await Promise.all([faceName ? faceOf(faceName) : gameFace(name), eyesName ? faceOf(eyesName) : null]);
    const c = withEyes(withFace({ ...b, base: Float32Array.from(b.base), face: undefined, eyes: undefined }, f), e);
    c.name = name;
    return c;
  };
  const info = () => ({ name: clip.name, frames: clip.frames, fps: clip.fps, loop: clip.loop, face: faceName, eyes: eyesName });
  const layerOf = (name) => (/^Face_/.test(name) ? "face" : /^EyeScroll_/.test(name) ? "eyes" : null);
  return {
    materials: materials.map((m) => derive(m, uniforms)), bones: sk.nb, boneTexture: tex,   // (boneTexture: gameshade.js skins with it too)
    get clip() { return clip; },
    get face() { return faceName; },
    get eyes() { return eyesName; },
    // a clip from the list. A face clip (Face_...) or an eyes clip (EyeScroll_...) while a body clip plays goes over it, the body going on
    // (a design decision, 2026-11-18); with no body clip it plays on its own, as before
    async play(name) {
      const k = layerOf(name);
      if (k && body) return k === "face" ? this.setFace(name) : this.setEyes(name);
      const buf = await clipBytes(type, name);
      if (!buf) return null;
      const c = clipOf(buf, type, sk);
      if (k) { body = null; faceName = eyesName = null; clip = c; clip.name = name; return info(); }
      body = c;
      clip = await dress(c, name);
      return info();
    },
    // the face over the body's clip: a Face_ clip's name, or null for the game's own; -> info, or null when it can't be read
    async setFace(name) {
      if (name && !(await faceOf(name))) return null;
      faceName = name || null;
      if (body) clip = await dress(body, clip ? clip.name : "");
      return clip ? info() : { face: faceName, eyes: eyesName };
    },
    // the eyes over both: an EyeScroll_ clip's name, or null for none
    async setEyes(name) {
      if (name && !(await faceOf(name))) return null;
      eyesName = name || null;
      if (body) clip = await dress(body, clip ? clip.name : "");
      return clip ? info() : { face: faceName, eyes: eyesName };
    },
    stop() { clip = null; body = null; rest(); },
    // the pose at a (fractional) frame of the clip playing; the frame really shown (wrapped into the clip)
    pose(frame) {
      if (!clip) return 0;
      const f = ((frame % clip.frames) + clip.frames) % clip.frames, F = clip.face, E = clip.eyes;
      let d = f - last;
      if (d < -clip.frames / 2) d += clip.frames; else if (d > clip.frames / 2) d -= clip.frames;      // (the body looped)
      run = Math.max(0, run + d); last = f;
      poseAt(sk, clip, f, data, F ? (run * (F.fps / clip.fps)) % F.frames : 0, E ? (run * (E.fps / clip.fps)) % E.frames : 0);
      tex.needsUpdate = true;
      return f;
    },
    dispose() { tex.dispose(); },
  };
}

// ---------- a short look at clips on a type's pieces in the level view ----------
// A clip picked for a placed character plays as a preview at least once (a design decision, 2026-11-14). A character's Idle is one of the game's named poses, which strings clips together (a start,
// then a loop: GET /api/animations `plays`): previewClips plays those clips in order, each once from its first frame
// (a long loop for at most `hold` seconds), on every piece of the type in the view, then puts the type's own idle back.
// A newer preview takes over from an older one. → true when it played to the end.
const keptIdle = new Map();   // type -> its own clip (or null) while a preview shows
let previewRun = 0;
export async function previewClips(type, names, { hold = 10 } = {}) {
  const run = ++previewRun;
  const back = () => { if (keptIdle.has(type)) { clips.set(type, keptIdle.get(type)); keptIdle.delete(type); emit("living:changed", { on }); redraw(); } };
  if (!isCharacter(type) || !Array.isArray(names) || !names.length) { back(); return false; }
  if (!on) living.set(true);
  if (!asked.has(type)) await prepare([type]);
  if (!skins.get(type)) await loadSkins([type]);
  const sk = skins.get(type);
  if (!sk) return false;
  const list = [];
  for (const n of names) { const buf = await clipBytes(type, n); if (buf) list.push(clipOf(buf, type, sk)); }
  if (!list.length || run !== previewRun) return false;
  if (!keptIdle.has(type)) keptIdle.set(type, clips.get(type) || null);
  const own = keptIdle.get(type);
  for (const c of list) {
    if (own && own.face) c.face = own.face;
    c.t0 = performance.now() / 1000;   // (from its first frame, every piece together: tick reads it)
    clips.set(type, c);
    emit("living:changed", { on });
    redraw();
    await new Promise((r) => setTimeout(r, Math.min(hold, c.frames / c.fps) * 1000));
    if (run !== previewRun) return false;
  }
  back();
  return true;
}

// (tests only: a clip given directly, in the skin's own bone order: {fps, frames, loop, data})
export const _test = { mats, matLive, matAsked, skins, clips, live, asked, loadSkins, setClip(type, clip) { clips.set(type, skins.get(type) ? fullClip(skins.get(type), clip) : clip); asked.add(type); }, redraw };

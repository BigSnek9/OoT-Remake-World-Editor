// THE GAME'S OWN SHADERS IN THE MODEL VIEWER (a design decision, 2026-11-18).
//
// GET /api/gameshaders?type= (oot/gameshaders.py) gives, per material of a model, the game's own program for it, already turned into WebGL2's
// GLSL from the player's own recomp cache, with what it reads: its blocks (the game's constant buffers), storage buffers and textures. This file
// feeds them and draws with them; a material the page cannot run keeps the viewer's own look (null in `materials`).
//
// What the programs are given (the game's renderer fills these each frame; here a studio stands in for the level):
//   gsys_context      the camera: view matrix (3x4 rows, bytes 0..47), projection (4x4 rows, 112..175), the camera's own matrix (3x4 rows,
//                     176..223), 1 / screen size (296, 300); the light grid (2368..2416) says one cell and no lights
//   gsys_shape        where the part is (0..47: its matrix, 3 rows: none, the viewer's bones have placed it; 64..75: none), its light probe (224: probe 0)
//   gsys_material     the material's own numbers (the server: the archive's defaults with the model's parameters over them)
//   gsys_environment  two lights (key 112.., fill 1392..), the sky and ground colours (1168.., 1184..); see ENV
//   gsys_scene_material  exposure and the ambient strengths, by name (the archive names them)
//   gsys_skeleton     one bone that does nothing: the viewer skins the model itself (living.js's bones), before the program sees it
//   storage buffers   all zero: no lights in the grid, no probe light
//   scene textures    stand-ins: nothing in front (depth far), lit everywhere (shadow white), a grey sky to reflect; the picture already drawn
//                     behind (gsys_color_buffer) is the real one, copied once a frame where a material reads it (see behind)
// The program's last step (`/*POST*/`): the vertex stage's depth range put back to WebGL's; the colour tone mapped and made sRGB here (the game
// does that in a later pass).
import * as THREE from "three";
import { alphaRef } from "./materials.js";

const BYTES = 65536;   // (each block the translator declares: 64 KB)
const LOOP_CAP = 256;   // (spvglsl: the most turns any loop of the game's takes here)
const POINT = { gsys_context: 0, gsys_shape: 1, gsys_environment: 2, gsys_scene_material: 3, gsys_skeleton: 4, driver: 5, handles: 6,
  gsys_view_proj_data: 7, gsys_env_obj_data: 8, gsys_user1: 9, gsys_user6: 10, gsys_material: 11, other: 12 };
const SHARED = Object.keys(POINT).filter((k) => k !== "gsys_material");

// The studio's light, as the game's environment block holds it (byte offset: numbers): THE ONLY numbers of that block the page writes. Every
// other fixed number of the studio (the rest of the environment, the scene block, the shape block, the context's light grid) is the
// server's (oot/gameshaders.py STUDIO) and arrives as each block's starting bytes: each material's programs are made smaller for exactly
// those numbers, so the page must not write them differently.
export const ENV = {
  112: [-0.45, -0.75, -0.5],     // key light: its direction
  128: [2.2, 2.1, 1.95],         // key light: its colour
  1392: [0.6, -0.2, 0.7],        // fill light: its direction
  1376: [0.35, 0.4, 0.5],        // fill light: its colour
  1120: [0.25, 0.27, 0.3],       // between the sky's and the ground's
  1168: [0.42, 0.46, 0.55],      // sky colour (lit from above)
  1184: [0.2, 0.18, 0.16],       // ground colour (lit from below)
};

export async function gameShaderStatus() {
  try { const r = await fetch("/api/gameshaders/status"); return r.ok ? await r.json() : { ok: false }; } catch (e) { return { ok: false }; }
}

// ---------- the program text ----------
const IN_FOR = { 0: "vec4(gsP, 1.0)", 1: "vec4(gsN, 1.0)", 2: "vec4(gsT, tangent.w)", 4: "vec4(1.0, 0.0, 0.0, 0.0)", 5: "vec4(0.0)",
  6: "vec4(0.0)", 7: "vec4(0.0)", 8: "vec4(uv, 0.0, 1.0)", 9: "vec4(uv, 0.0, 1.0)", 10: "vec4(uv, 0.0, 1.0)", 11: "vec4(uv, 0.0, 1.0)",
  12: "vec4(1.0)", 13: "vec4(1.0)" };
// The game raises to a power as exp2(y * log2(x)). Where x is 0 (a surface seen edge-on, under a nose) and y is 0 too, the Switch's GPU takes
// 0 x infinity as 0 and gets 1; WebGL gets NaN, and the program's last step turns NaN into black (black cut-outs on Nabooru's face and arms,
// 2026-11-18). log2 here stops at a very large negative number instead of infinity: 0 to the power 0 is 1 again, and 0 to any power above 0 still 0.
const SAFE_LOG = `
float gsLog2(float x) { return max(log2(x), -1e30); }
vec2 gsLog2(vec2 x) { return max(log2(x), vec2(-1e30)); }
vec3 gsLog2(vec3 x) { return max(log2(x), vec3(-1e30)); }
vec4 gsLog2(vec4 x) { return max(log2(x), vec4(-1e30)); }
`;
const safeLog = (src) => src.replace(/\blog2\(/g, "gsLog2(");
// wide: the geometry has a second four bone influences (aBone2: living.js skinOf)
function vertexText(src, skinned, wide = false) {
  src = safeLog(src);
  const locs = [];
  src = src.replace(/^layout\(location = (\d+)\) in highp vec4 attr(\d+);$/gm, (all, loc) => { locs.push(+loc); return `highp vec4 attr${loc};`; });
  const head = SAFE_LOG + `
in vec3 position; in vec3 normal; in vec4 tangent; in vec2 uv;
${skinned ? `in vec4 aBone; ${wide ? "in vec4 aBone2; " : ""}uniform highp sampler2D uBones;
mat4 gsBone(float v) { float b = floor(v / 256.0); float w = (v - b * 256.0) / 255.0; int x = int(b) * 4;
  if (w <= 0.0) return mat4(0.0);
  return w * mat4(texelFetch(uBones, ivec2(x, 0), 0), texelFetch(uBones, ivec2(x + 1, 0), 0), texelFetch(uBones, ivec2(x + 2, 0), 0), texelFetch(uBones, ivec2(x + 3, 0), 0)); }` : ""}
uniform float gsFlipT;
void gsInputs() {
  mat4 S = ${skinned ? "gsBone(aBone.x) + gsBone(aBone.y) + gsBone(aBone.z) + gsBone(aBone.w)" + (wide ? " + gsBone(aBone2.x) + gsBone(aBone2.y) + gsBone(aBone2.z) + gsBone(aBone2.w)" : "") : "mat4(1.0)"};
  vec3 gsP = (S * vec4(position, 1.0)).xyz, gsN = normalize(mat3(S) * normal), gsT = normalize(mat3(S) * tangent.xyz);
${locs.map((l) => `  attr${l} = ${(IN_FOR[l] || "vec4(0.0)").replace("tangent.w", "tangent.w * gsFlipT")};`).join("\n")}
}
`;
  src = src.replace("void main() {", head + "void main() {\n    gsInputs();");
  return src.split("/*POST*/").join("gl_Position.z = gl_Position.z * 2.0 - gl_Position.w;");
}
// cut: a line run just before the end (the material's cut-out, see makeGameLook), or ""
function fragmentText(src, cut = "") {
  src = safeLog(src);
  const head = SAFE_LOG + `
uniform float gsExposure; uniform int gsDebug; uniform float gsBlend;
vec3 gsAces(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
// (the picture behind as the game keeps it, before its colour is finished: the screen's sRGB undone, then the tone curve above, then the exposure)
vec4 gsBehind(vec4 c) {
  vec3 y = clamp(mix(c.rgb / 12.92, pow((c.rgb + 0.055) / 1.055, vec3(2.4)), step(0.04045, c.rgb)), 0.0, 0.999);
  vec3 a = 2.43 * y - 2.51, b = 0.59 * y - 0.03, k = 0.14 * y;
  return vec4((-b - sqrt(max(b * b - 4.0 * a * k, 0.0))) / (2.0 * a) / max(gsExposure, 1e-4), c.a);
}
vec4 gsFinish(vec4 c) {
  float a = gsBlend > 0.5 ? clamp(c.a, 0.0, 1.0) : 1.0;      // (a blended material keeps the program's own alpha: see renderState)
  if (gsDebug == 1) return vec4(c.rgb, 1.0);
  if (gsDebug == 2) return vec4(1.0, 0.0, 1.0, 1.0);
  if (gsDebug == 3) return vec4(isnan(c.r) || isinf(c.r) ? 1.0 : 0.0, c.r == 0.0 ? 1.0 : 0.0, c.r < 0.0 ? 1.0 : 0.0, 1.0);
  vec3 x = gsAces(max(c.rgb, 0.0) * gsExposure);
  x = mix(12.92 * x, 1.055 * pow(x, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, x));
  return vec4(x, a);
}
`;
  src = src.replace("void main() {", head + "void main() {");
  return src.split("/*POST*/").join(cut + "frag0 = gsFinish(frag0);");
}

// ---------- pictures the studio has none of, as numbers in the text ----------
// WebGL gives a stage 16 pictures; an NPC's skin program reads 17 (its own 8 and the level's depth, shadow, g-buffer and sky pictures), and
// over the limit the program does not build at all (the body vanished, 2026-11-18). Every read of a stand-in becomes its one colour instead:
// fewer pictures to bind, and the program builds. (The sky's cube stays a picture while there is room: the light card paints it.)
// (lit: a shadow map's answer, "nothing in the way": the studio casts no shadows)
const STAND_VALUE = { lit: "1.0", dim: "vec4(0.06, 0.06, 0.07, 1.0)", white: "vec4(1.0)", black: "vec4(0.0)", grey: "vec4(0.50196, 0.50196, 0.50196, 1.0)", flat: "vec4(0.50196, 0.50196, 1.0, 0.50196)",
  vol: "vec4(0.0)", arr: "vec4(0.0)", cube: "vec4(0.42, 0.43, 0.45, 1.0)", unbound: "vec4(0.0)" };
// A PICTURE THE MATERIAL NAMES THAT THE GAME'S FILES DO NOT HAVE (the child Cucco Lady's eye shadow, Mt_EyeShadow_Npc_Hylia_WN_001_Alb: in no
// file, so her eyes were solid black here, 2026-11-23). What the game does, read from its program (tasks/atlas/program.md "A missing texture"):
// an actor's model is bound with its load argument's "dummy" flag off (ModelComponent fn 0x3b14ea0), so the miss is not swapped for the
// engine's grey DummyTextureForEvent (agl Gray2D: that is for models of actors two event classes own); gsys ModelResource fn 0x4373cc keeps
// handle -1, and the engine's bind code skips an id of -1 (fn 0x2867c0, 0x278a70, 0x26ffc0, 0x41cbf0: no nvnCommandBufferBindTexture). So in
// game the slot still holds what the draw before it bound there; both known misses are slot 0 (fs_tex2_20), every program's first picture.
// Which picture that is depends on the game's draw order and is not in the files: still to be captured from the game (the runner's
// RX_VK_WATCH_PROG, tasks/atlas/program.md). What is known: a slot never bound reads 0 in the runner (its dummy images, cleared to 0 0 0 0,
// hookshot_vk make_dummies). So: 0, folded in, until the capture says what the game's draw order leaves there.
const SIZE_OF = { sampler2D: "ivec2(1)", sampler3D: "ivec3(1)", samplerCube: "ivec2(1)", sampler2DArray: "ivec3(1)", sampler2DShadow: "ivec2(1)",
  sampler2DArrayShadow: "ivec3(1)", samplerCubeShadow: "ivec2(1)" };
const KINDS = Object.keys(SIZE_OF);
function foldSampler(src, uniform, value, type) {
  const re = new RegExp(String.raw`\b(texture\w*|texelFetch\w*)\(\s*${uniform}\b`, "g");
  let out = "", at = 0, m;
  while ((m = re.exec(src))) {
    let i = m.index + m[1].length, depth = 0;      // (from its "(" to the one that closes it)
    for (; i < src.length; i++) { const c = src[i]; if (c === "(") depth++; else if (c === ")" && --depth === 0) break; }
    out += src.slice(at, m.index) + (m[1] === "textureSize" ? SIZE_OF[type] : m[1] === "textureQueryLevels" ? "1" : value);
    at = i + 1; re.lastIndex = at;
  }
  out += src.slice(at);
  return out.replace(new RegExp(String.raw`^uniform highp \w+ ${uniform};$`, "m"), "");
}
// every read of a real picture put through fn(...) (in main only: fn is declared just before it); a size asked for stays as it is
function wrapSampler(src, uniform, fn) {
  const start = src.indexOf("void main() {");
  if (start < 0) return src;
  const re = new RegExp(String.raw`\b(texture(?:Lod|Grad|Offset|LodOffset|GradOffset|Proj|ProjLod)?|texelFetch(?:Offset)?)\(\s*${uniform}\b`, "g");
  re.lastIndex = start;
  let out = src.slice(0, start), at = start, m;
  while ((m = re.exec(src))) {
    let i = m.index + m[1].length, depth = 0;
    for (; i < src.length; i++) { const c = src[i]; if (c === "(") depth++; else if (c === ")" && --depth === 0) break; }
    out += src.slice(at, m.index) + fn + "(" + src.slice(m.index, i + 1) + ")";
    at = i + 1; re.lastIndex = at;
  }
  return out + src.slice(at);
}

// ---------- stand-in textures ----------
function px2D(r, g, b, a) { const t = new THREE.DataTexture(new Uint8Array([r, g, b, a]), 1, 1); t.needsUpdate = true; return t; }
function standIns() {
  const vol = new THREE.Data3DTexture(new Uint8Array(4), 1, 1, 1); vol.needsUpdate = true;
  const arr = new THREE.DataArrayTexture(new Uint8Array(4), 1, 1, 1); arr.needsUpdate = true;
  const faces = [0, 1, 2, 3, 4, 5].map(() => { const c = document.createElement("canvas"); c.width = c.height = 16; return c; });
  const cube = new THREE.CubeTexture(faces);
  paintSky(cube, [0.42, 0.46, 0.55], [0.36, 0.37, 0.39], [0.2, 0.18, 0.16]);
  return { white: px2D(255, 255, 255, 255), black: px2D(0, 0, 0, 0), grey: px2D(128, 128, 128, 255), flat: px2D(128, 128, 255, 128), vol, arr, cube };
}
// the sky the programs reflect: a cube of the light card's sky (above), horizon and ground (below) colours, linear 0..1
function paintSky(cube, top, mid, low) {
  const css = (c) => `rgb(${c.map((v) => Math.round(255 * Math.min(1, Math.max(0, v)))).join(",")})`;
  cube.images.forEach((c, i) => {
    const x = c.getContext("2d");
    if (i === 2 || i === 3) { x.fillStyle = css(i === 2 ? top : low); x.fillRect(0, 0, 16, 16); return; }      // (+y, -y)
    const g = x.createLinearGradient(0, 0, 0, 16);
    g.addColorStop(0, css(top)); g.addColorStop(0.5, css(mid)); g.addColorStop(1, css(low));
    x.fillStyle = g; x.fillRect(0, 0, 16, 16);
  });
  cube.needsUpdate = true;
}
function standInKey(slot, type) {
  if (/Shadow$/.test(type)) return "lit";
  if (type === "sampler3D") return "vol";
  if (type === "samplerCube") return "cube";
  if (type === "sampler2DArray") return "arr";
  if (/^_n\d/.test(slot)) return "flat";
  if (/^_r\d/.test(slot)) return "grey";
  // (gsys_color_buffer: the picture already drawn behind, which a crystal bends and tints: the real one (behind). A flat colour there made
  // Nabooru's red stones flat pink, then purple (a design decision, 2026-11-18): the red is the stone
  // inside, seen through the crystal's pink. "dim" only where the stage has no room for one more picture)
  if (/gsys_color_buffer/.test(slot)) return "behind";
  if (/gbuffer_material_id|normal_modify|gsys_user|emission/.test(slot)) return "black";
  return "white";
}
const MAX_PICTURES = 16;   // (WebGL2's least MAX_TEXTURE_IMAGE_UNITS, a stage)
async function gameTexture(name) {
  try {
    const r = await fetch(`/api/gameshaders/tex?name=${encodeURIComponent(name)}`);
    if (!r.ok) return null;
    const bmp = await createImageBitmap(await r.blob(), { premultiplyAlpha: "none", colorSpaceConversion: "none" });
    const t = new THREE.Texture(bmp);
    t.colorSpace = r.headers.get("X-Srgb") === "1" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.flipY = false;   // (the game's UVs start at the picture's top row)
    t.premultiplyAlpha = false;
    t.needsUpdate = true;
    return t;
  } catch (e) { return null; }
}

// ---------- how the game draws a material ----------
// The material's own render info (oot/gameshaders.py "state") as three's material settings: which faces, the depth test, and the blend
// (an eye's shadow laid over it by alpha, its cornea added on top, a crystal over the stone inside it). Drawn solid and both-sided, as
// everything was, those layers hid the eye, so the eyes and the stones kept the viewer's own look (2026-11-18).
const FACTOR = { zero: THREE.ZeroFactor, one: THREE.OneFactor, src_color: THREE.SrcColorFactor, one_minus_src_color: THREE.OneMinusSrcColorFactor,
  src_alpha: THREE.SrcAlphaFactor, one_minus_src_alpha: THREE.OneMinusSrcAlphaFactor, dst_alpha: THREE.DstAlphaFactor,
  one_minus_dst_alpha: THREE.OneMinusDstAlphaFactor, dst_color: THREE.DstColorFactor, one_minus_dst_color: THREE.OneMinusDstColorFactor };
const EQUATION = { add: THREE.AddEquation, sub: THREE.SubtractEquation, rsub: THREE.ReverseSubtractEquation, min: THREE.MinEquation, max: THREE.MaxEquation };
const DEPTH = { never: THREE.NeverDepth, less: THREE.LessDepth, equal: THREE.EqualDepth, lequal: THREE.LessEqualDepth, greater: THREE.GreaterDepth,
  notequal: THREE.NotEqualDepth, gequal: THREE.GreaterEqualDepth, always: THREE.AlwaysDepth };
function renderState(s) {
  const mode = s.gsys_render_state_mode || "opaque";
  const blend = (s.gsys_render_state_blend_mode || "none") === "color" && (mode !== "opaque" || s.gsys_color_blend_rgb_dst_func !== "zero");
  const face = s.gsys_render_state_display_face;
  const material = {
    // (both: also when the file does not say. A cut-out, hair and lashes, shows both of its sides whatever it says: it is a card)
    side: mode === "mask" || !face || face === "both" ? THREE.DoubleSide : face === "back" ? THREE.BackSide : THREE.FrontSide,
    depthTest: s.gsys_depth_test_enable !== "false",
    depthWrite: s.gsys_depth_test_write !== "false",
    depthFunc: DEPTH[s.gsys_depth_test_func] ?? THREE.LessEqualDepth,
  };
  if (blend) Object.assign(material, { transparent: true, blending: THREE.CustomBlending,
    blendEquation: EQUATION[s.gsys_color_blend_rgb_op] ?? THREE.AddEquation, blendSrc: FACTOR[s.gsys_color_blend_rgb_src_func] ?? THREE.SrcAlphaFactor,
    blendDst: FACTOR[s.gsys_color_blend_rgb_dst_func] ?? THREE.OneMinusSrcAlphaFactor,
    blendEquationAlpha: EQUATION[s.gsys_color_blend_alpha_op] ?? THREE.AddEquation, blendSrcAlpha: FACTOR[s.gsys_color_blend_alpha_src_func] ?? THREE.OneFactor,
    blendDstAlpha: FACTOR[s.gsys_color_blend_alpha_dst_func] ?? THREE.OneFactor });
  return { blend, material };
}

// ---------- the blocks ----------
function f32(view, at, vals) { vals.forEach((v, i) => view.setFloat32(at + 4 * i, v, true)); }
function u32(view, at, v) { view.setUint32(at, v >>> 0, true); }
function rows(view, at, m, n) {   // (the first n rows of a THREE.Matrix4, as the game keeps them: row after row, 16 bytes each)
  const e = m.elements;
  for (let r = 0; r < n; r++) f32(view, at + 16 * r, [e[r], e[4 + r], e[8 + r], e[12 + r]]);
}

// type: the model's type; geometry: the viewer's (its groups' material index: userData.textures[i].m); rig: living.js makeRig's (or null)
// -> { materials: [THREE.RawShaderMaterial | null per group], before: a mesh's onBeforeRender, why, dispose() } or null (no recomp, nothing runs)
// onProgress(done, total): each program built; stopped(): true when the look is no longer wanted (the build ends, -> null)
export async function makeGameLook(type, geometry, renderer, rig, { onProgress = null, stopped = null } = {}) {
  let data;
  try { const r = await fetch(`/api/gameshaders?type=${encodeURIComponent(type)}`); data = r.ok ? await r.json() : null; } catch (e) { data = null; }
  if (!data || !data.ok) return { materials: [], why: (data && data.why) || "The game's shaders could not be read.", before() {}, dispose() {}, count: 0 };
  const gl = renderer.getContext();
  const S = standIns();
  const owned = [...Object.values(S)];   // (textures and materials to free)
  // THE PICTURE BEHIND: what is drawn so far this frame (the backdrop, the floor, every solid part: a crystal's stone inside), copied from the
  // canvas just before the first material that reads it is drawn (look.before). Made only when one does, the canvas's size, one copy a frame.
  const behind = { tex: null, users: [], frame: -1, at: new THREE.Vector2() };
  const behindTex = () => behind.tex || (behind.tex = new THREE.FramebufferTexture(1, 1));
  const bufs = {};
  for (const k of SHARED) { const b = gl.createBuffer(); gl.bindBuffer(gl.UNIFORM_BUFFER, b); gl.bufferData(gl.UNIFORM_BUFFER, BYTES, gl.DYNAMIC_DRAW); bufs[k] = b; }
  const bytes = {}, views = {};
  for (const k of SHARED) { bytes[k] = new Uint8Array(BYTES); views[k] = new DataView(bytes[k].buffer); }
  const upload = (k) => { gl.bindBuffer(gl.UNIFORM_BUFFER, bufs[k]); gl.bufferSubData(gl.UNIFORM_BUFFER, 0, bytes[k]); };
  const b64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  // (the archive's defaults where it has them)
  for (const [name, s] of Object.entries(data.defaults || {})) if (bytes[name]) bytes[name].set(b64(s).subarray(0, BYTES));
  const look = {
    env: { ...ENV }, exposure: 1, debug: 0, flipT: 1,      // (flipT: the tangents' w as given: modelview.js gives the model file's own)
    fill() {      // (the light, and the one bone that does nothing: call again after changing look.env. The rest came with the blocks)
      const E = views.gsys_environment;
      for (const [at, v] of Object.entries(look.env)) f32(E, +at, v);
      const sk = views.gsys_skeleton;
      for (let b = 0; b < 64; b++) { f32(sk, b * 48, [1, 0, 0, 0]); f32(sk, b * 48 + 16, [0, 1, 0, 0]); f32(sk, b * 48 + 32, [0, 0, 1, 0]); }
      for (const k of SHARED) if (k !== "gsys_context") upload(k);
    },
    // the light card's light (modelview.js): L = { dir: [x, y, z] the way the key light shines, key: [r, g, b] its colour times its strength,
    // fill, sky, ground: colours (linear), exposure }
    light(L) {
      const n = Math.hypot(...L.dir) || 1;
      look.env[112] = L.dir.map((v) => v / n);
      look.env[128] = L.key;
      look.env[1376] = L.fill;
      look.env[1392] = [-look.env[112][0], 0.3, -look.env[112][2]];      // (the fill from the other side, a little from below)
      look.env[1168] = L.sky;
      look.env[1184] = L.ground;
      look.env[1120] = L.sky.map((v, i) => (v + L.ground[i]) / 2);
      look.exposure = L.exposure;
      paintSky(S.cube, L.sky, look.env[1120], L.ground);
      look.fill();
    },
  };
  look.fill();

  // ---------- the materials ----------
  const groups = geometry.userData.textures || [];
  const pics = new Map();
  const pic = (n) => { if (!pics.has(n)) pics.set(n, gameTexture(n).then((t) => { if (t) owned.push(t); return t; })); return pics.get(n); };
  const progs = data.programs || {};
  const matBufs = [];
  const ghostAt = ((data.vars || {}).gsys_material || {}).p_gohst_efficiency_ratio;
  const materials = await Promise.all(groups.map(async (gr) => {
    const m = (data.materials || [])[gr.m];
    if (!m || !m.program || !progs[m.program]) return null;
    try { const only = localStorage.getItem("gameshade.only"); if (only && !only.split(",").includes(m.program)) return null; } catch (e) { /* (all) */ }      // (developer: try one program at a time)
    const P = progs[m.program];
    const all = [...P.vs.layout.samplers, ...P.fs.layout.samplers];
    if (all.some((s) => !KINDS.includes(s.type))) return null;   // (integer pictures: not yet)
    const rs = renderState(m.state || {});
    const uniforms = { gsExposure: { value: look.exposure }, gsDebug: { value: look.debug }, gsFlipT: { value: look.flipT }, gsBlend: { value: rs.blend ? 1 : 0 },
      sp_loop_cap: { value: LOOP_CAP } };   // (spvglsl: every loop of the game's stops after this many turns)
    const text = { vs: m.vs || P.vs.source, fs: m.fs || P.fs.source };      // (the material's own: its program made smaller for the studio, oot/glslfold.py)
    if (!text.vs || !text.fs) return null;
    for (const stage of ["vs", "fs"]) {
      const stand = [];
      for (const s of P[stage].layout.samplers) {
        const slot = P.samplers[s.name] || "";
        const tex = m.textures[slot];
        let t = tex && s.type === "sampler2D" ? await pic(tex) : null;
        // (an iris the game's files do not have: Nabooru's model names Npc_Gerudo_GEU_Nabooru_Eye_Alb. Her people's own iris, else the
        // game's shared one, as the viewer's own eye takes: materials.js IRIS_STAND_IN)
        if (!t && tex && slot === "_a0" && /^Mt_Eye_Inner/.test(m.name || "")) t = await pic(/Gerudo/.test(tex) ? "Eye_Iris_Npc_Gerudo_GEN_001_Alb" : "Eye_Inner_Iris_CmnTex_Chara_Eye_Alb");
        if (t) uniforms[s.uniform] = { value: t };
        else stand.push({ s, key: tex && s.type === "sampler2D" ? "unbound" : standInKey(slot, s.type) });
      }
      // (stand-ins as numbers in the text: all but the sky's cube, and the cube too when the stage is still over the limit; see foldSampler)
      // (the picture behind first, then the cube, while there is room)
      const real = P[stage].layout.samplers.length - stand.length;
      const backs = stand.filter((x) => x.key === "behind" && x.s.type === "sampler2D");
      const keepB = real + backs.length <= MAX_PICTURES ? backs : [];
      const cubes = stand.filter((x) => x.key === "cube");
      const keep = real + keepB.length + cubes.length <= MAX_PICTURES ? cubes : [];
      if (real + keepB.length + keep.length > MAX_PICTURES) return null;      // (more of the model's own pictures than WebGL takes: the viewer's look)
      for (const x of stand) {
        if (keep.includes(x)) uniforms[x.s.uniform] = { value: S[x.key] };
        else if (keepB.includes(x)) { uniforms[x.s.uniform] = { value: behindTex() }; text[stage] = wrapSampler(text[stage], x.s.uniform, "gsBehind"); behind.users.push(uniforms[x.s.uniform]); }
        else text[stage] = foldSampler(text[stage], x.s.uniform, STAND_VALUE[x.key === "behind" ? "dim" : x.key], x.s.type);
      }
    }
    // A cut-out material (the model's own render state says so: a belt's charms, hair, eyelashes): the game cuts it in an earlier depth pass
    // and its colour program draws the whole quad, so here the charms were black squares (2026-11-18). The same cut, at the end of the
    // colour program: where the colour picture's alpha (the program's own read of it) is under the material's line, nothing is drawn.
    let cut = "";
    if (/^cut/.test(gr.mode || "")) {
      const a0 = P.fs.layout.samplers.find((x) => P.samplers[x.name] === "_a0");
      const read = a0 && uniforms[a0.uniform] && new RegExp(String.raw`^    (t\d+) = texture\(${a0.uniform}, `, "m").exec(text.fs);
      if (read) cut = `if (${read[1]}.w < ${alphaRef(gr.mode).toFixed(4)}) discard; `;
    }
    const skinned = !!(rig && rig.boneTexture && geometry.attributes.aBone);
    if (skinned) uniforms.uBones = { value: rig.boneTexture };
    const mat = new THREE.RawShaderMaterial({ glslVersion: THREE.GLSL3, uniforms,
      vertexShader: vertexText(text.vs, skinned, skinned && !!geometry.attributes.aBone2), fragmentShader: fragmentText(text.fs, cut), ...rs.material });
    mat.name = "game:" + (m.name || "") + ":" + m.program;
    const mb = gl.createBuffer(), mbytes = new Uint8Array(BYTES);
    mbytes.set(b64(m.material));
    // "Ghost" light (p_gohst_efficiency_ratio): a few models' materials (adult Ruto, Impa, Dampe's ring) are stored with it full on: the
    // model lit by its own blue ambient, not the scene, as a spirit is. The game shows them without it in play (pictures of
    // Ruto, 2026-11-18), so the viewer does too: the ratio at the archive's own default, 0.
    if (ghostAt !== undefined) new DataView(mbytes.buffer).setFloat32(ghostAt, 0, true);
    gl.bindBuffer(gl.UNIFORM_BUFFER, mb); gl.bufferData(gl.UNIFORM_BUFFER, mbytes, gl.STATIC_DRAW);
    matBufs.push(mb);
    mat.userData.gs = { buf: mb, P, bytes: mbytes, behind: Object.values(uniforms).some((u) => behind.users.includes(u)) };
    owned.push(mat);
    return mat;
  }));
  // (the tangents are the viewer's: the model file's own, modelview.js fileTangents. three's computeTangents is wrong for these packed normals)
  // (compiled before they are drawn, in the background where the browser can (KHR_parallel_shader_compile): one of these programs is ~300 KB of
  // text, and four compiled in the frame that first draws them held the GPU process long enough for the browser to reset it)
  // A FEW AT A TIME. All at once, a model's 13 programs held an 8-core, 16-thread processor at 50 to 98% for 20 s (seen in testing,
  // 2026-11-18: the whole PC lagged, not shippable, and far worse on a weak laptop). Each program takes about two threads
  // (its two stages); so many together as leave three quarters of the processor free: 2 on 16 threads, 1 on 8 or fewer.
  const used = materials.filter(Boolean);
  if (used.length) {
    const cam = new THREE.PerspectiveCamera();
    const lanes = Math.max(1, Math.min(4, Math.floor((navigator.hardwareConcurrency || 4) / 8)));
    let next = 0, done = 0, halt = false;
    const lane = async () => {
      while (next < used.length && !halt) {
        const m = used[next++];
        const tmp = new THREE.Scene(), x = new THREE.Mesh(geometry, m);
        x.frustumCulled = false; tmp.add(x);
        try { await renderer.compileAsync(tmp, cam); } catch (e) { /* (drawn as it comes) */ }
        done++;
        if (stopped && stopped()) halt = true;
        else if (onProgress) onProgress(done, used.length);
        await new Promise((r) => setTimeout(r, 0));      // (the page breathes between two)
      }
    };
    await Promise.all(Array.from({ length: lanes }, lane));
    if (halt) {
      for (const k of SHARED) gl.deleteBuffer(bufs[k]);
      for (const b of matBufs) gl.deleteBuffer(b);
      for (const x of owned) { try { x.dispose(); if (x.image && x.image.close) x.image.close(); } catch (e) { /* (gone) */ } }
      return null;
    }
  }

  // ---------- each draw: the blocks bound where the program reads them ----------
  const bound = new WeakSet();
  const role = (P, stage, name) => (name === "c0" ? "driver" : name === "c1" ? "handles" : P.blocks[stage][name] || P.storage[stage][name] || "other");
  let frame = -1;
  const size = new THREE.Vector2();
  look.before = (r, scene, camera, geo, material) => {
    const G = material && material.userData.gs;
    if (!G) return;
    if (r.info.render.frame !== frame) {
      frame = r.info.render.frame;
      const C = views.gsys_context;
      rows(C, 0, camera.matrixWorldInverse, 3);
      rows(C, 112, camera.projectionMatrix, 4);
      rows(C, 176, camera.matrixWorld, 3);
      r.getDrawingBufferSize(size);
      f32(C, 288, [size.x, size.y]); f32(C, 296, [1 / size.x, 1 / size.y]);
      upload("gsys_context");
    }
    if (G.behind && behind.frame !== frame && !r.getRenderTarget()) {
      behind.frame = frame;
      let t = behind.tex;
      if (t.image.width !== size.x || t.image.height !== size.y) {      // (the canvas resized: a new one its size, given to every reader)
        t.dispose();
        t = behind.tex = new THREE.FramebufferTexture(size.x, size.y);
        t.minFilter = t.magFilter = THREE.LinearFilter;
        for (const u of behind.users) u.value = t;
      }
      r.copyFramebufferToTexture(behind.at, t);
    }
    const prog = r.properties.get(material).currentProgram;
    const p = prog && prog.program;
    if (p && !bound.has(p)) {
      bound.add(p);
      for (const [stage, L] of [["vs", G.P.vs.layout], ["fs", G.P.fs.layout]]) {
        for (const b of L.buffers) {
          const i = gl.getUniformBlockIndex(p, b.block);
          if (i === gl.INVALID_INDEX) continue;
          const k = role(G.P, stage, b.name);
          gl.uniformBlockBinding(p, i, POINT[k] !== undefined ? POINT[k] : POINT.other);
        }
      }
    }
    for (const k of SHARED) gl.bindBufferBase(gl.UNIFORM_BUFFER, POINT[k], bufs[k]);
    gl.bindBufferBase(gl.UNIFORM_BUFFER, POINT.gsys_material, G.buf);
    material.uniforms.gsExposure.value = look.exposure;
    material.uniforms.gsDebug.value = look.debug;
    material.uniforms.gsFlipT.value = look.flipT;
  };
  look.materials = materials;
  look.count = materials.filter(Boolean).length;
  look.why = look.count ? null : "None of this model's materials can be drawn with the game's shaders yet.";
  look.data = data;
  look.groups = groups;      // (which material each part of the mesh is, for the console)
  look.views = views;
  look.dispose = () => {
    for (const k of SHARED) gl.deleteBuffer(bufs[k]);
    for (const b of matBufs) gl.deleteBuffer(b);
    for (const x of owned) { try { x.dispose(); if (x.image && x.image.close) x.image.close(); } catch (e) { /* (gone) */ } }
    owned.length = 0;
    if (behind.tex) { behind.tex.dispose(); behind.tex = null; }
  };
  lastLook = look;
  return look;
}
export let lastLook = null;   // (the newest, for reading in the console while its numbers are tuned)

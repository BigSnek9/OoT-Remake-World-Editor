// THE POISON BOG (a reported bug, 2026-11-23: Obj_WaterPlaneDirty_A_06 in the graveyard drawn red; in the game it is a sickly green, a poison
// water). The game draws it with its own sum, read from its program (oot/bfres.py "THE POISON BOG", experiments/shaders/README.md): the model's first
// picture is a hue ramp the sum reads at one point per pixel, not a picture to lay over the plane (drawn as one, the plane was its red first row).
// "@poison:<alb>:<nrm>:<emm>:<ind>:<su,sv,rot,tu,tv x 4>:<scalar0,1,5,6,7>:<color0>:<color1>:<color2>:<color3>:<emission>" (bfres.poison_marker).
//
// FROM THE GAME (program, files): the four texture coordinates, each ns_tex_mtx<k> (the Maya matrix, as living.js maSrt) on the world's x, z; the
// ripples N from the normal map at uv0 and uv1; the noise n from the _Emm at uv2 moved by the _Ind at uv3 and N; the colour (base, rainbow sheen) and the
// glow from color0 … color3; roughness scalar5, a reflectance of 0.02 (ior 1.33 here); the picture behind, read at the screen point moved by
// N * scalar0 / depth and tinted by color1; how deep the bog is at each point, from the scene's depth (depthF over scalar7, the move's fade over
// 1 / scalar1). All four pictures repeat (the material's samplers). The _Emm and _Ind are data (their formats are UNORM: ASTC 0x3701 / 0x3401, BC5
// 0x1e01), the ramp is sRGB (BC1 0x1a06). The clip that moves the four (Obj_WaterPlane_PoisonBog_A_0n, the one the actor table plays on the type) plays
// through living.js.
// THE PICTURE BEHIND (the game's gsys_color_buffer) and ITS DEPTH: the frame drawn so far, copied once a frame where a bog is drawn, as the Model
// Viewer's game shaders do (gameshade.js behind). In the Game look's Full quality the frame is drawn into an HDR target (sky.js Post): its colour and
// its depth are copied as they are. On the screen (the Edit look, Fast quality) it is the finished picture, so its sRGB is undone, and in Fast its
// tone curve too (three's ACES, inverted); the screen's depth cannot be read there.
// NOT FROM THE GAME, labelled:
//   - outside Full quality the bog is taken as deep everywhere (no depth to read): it does not thin to what is behind it at its shores (the game:
//     over scalar7, 0.5 m);
//   - the glow's divisor exp2(env[908]) (a number of the game's environment block, unnamed) is taken as the game's pre-exposure, so color2 is light
//     in the scene's own units, as the picture behind and the lighting it is mixed with are (inferred). Read the other way, the glow as a fixed
//     brightness on the screen, the bog of Obj_WaterPlaneDirty_A_02 (color2 60 x 0.55) went white and A_06's neon, not the game's "sickly green".
//     The Game look takes it as the scene's light (lux, the hour's exposure after it); the other looks are not in those units, so there it is
//     put through the hour's exposure first;
//   - c9[276], the screen offset's divisor beside depth, is taken as tan(half the vertical view) (the program rebuilds view positions with it);
//   - the lighting's tangent frame is the projection's world x and z (the program takes its vertex stage's tangent: not traced);
//   - the vertex colour's red (the glow and the tint behind are times its square) is taken as 1: the editor's meshes carry none. It is 1 on
//     every bog but Obj_WaterPlaneDirty_A_07 (model _A_02, the Wide one), whose red runs 0 to 1.
import * as THREE from "three";
import { S, ENV } from "./state.js";
import { loadTexture } from "./materials.js";

export const isPoison = (t) => typeof t === "string" && t.startsWith("@poison:");

// the marker's numbers, or null
export function parsePoison(tex) {
  if (!isPoison(tex)) return null;
  const p = tex.split(":").slice(1);
  if (p.length !== 11) return null;
  const nums = (s) => s.split(",").map(Number);
  const mtx = p[4].split(";").map(nums);
  const [sc, c0, c1, c2, c3] = p.slice(5, 10).map(nums), e = Number(p[10]);
  if (mtx.length !== 4 || mtx.some((m) => m.length !== 5) || sc.length !== 5 || c0.length !== 4 || c1.length !== 3 || c2.length !== 4 || c3.length !== 4) return null;
  if ([...mtx.flat(), ...sc, ...c0, ...c1, ...c2, ...c3, e].some((v) => !Number.isFinite(v))) return null;
  return { alb: p[0], nrm: p[1], emm: p[2], ind: p[3], mtx, s0: sc[0], s1: sc[1], s5: sc[2], s6: sc[3], s7: sc[4], c0, c1, c2, c3, e };
}

// the plane's colour on a card (thumbs.js, the Model Viewer's own look): its colour3, the deep bog's (no light, nothing behind on a card)
export function poisonCardColor(tex) {
  const p = parsePoison(tex);
  return p ? new THREE.Color().setRGB(p.c3[0], p.c3[1], p.c3[2], THREE.LinearSRGBColorSpace) : new THREE.Color(0x1d3a24);
}

// the picture behind and its depth, shared by every bog (one copy a frame)
const blank = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
blank.needsUpdate = true;
const blankDepth = new THREE.DataTexture(new Float32Array([1]), 1, 1, THREE.RedFormat, THREE.FloatType);
blankDepth.needsUpdate = true;
const behind = {
  u: { value: blank }, mode: { value: 0 }, aces: { value: 0 }, inv: { value: new THREE.Vector2(1, 1) },
  depth: { value: blankDepth }, hasDepth: { value: 0 }, nf: { value: new THREE.Vector2(0.1, 5000) },
  frame: -1, target: undefined, screen: null, hdr: null, hdrDepth: null, fbo: null, gl: null, size: new THREE.Vector2(), at: new THREE.Vector2(),
};
function grab(r, cam, u) {
  u.uPTan.value = 1 / cam.projectionMatrix.elements[5];
  u.uPGlow.value = S.look === "game" || !ENV.light ? 1 : ENV.light.exposure;
  behind.nf.value.set(cam.near, cam.far);
  const rt = r.getRenderTarget();
  if (behind.frame === r.info.render.frame && behind.target === rt) return;
  behind.frame = r.info.render.frame;
  behind.target = rt;
  if (!rt) {   // (the screen: the finished picture, no depth)
    r.getDrawingBufferSize(behind.size);
    let t = behind.screen;
    if (!t || t.image.width !== behind.size.x || t.image.height !== behind.size.y) {
      if (t) t.dispose();
      t = behind.screen = new THREE.FramebufferTexture(behind.size.x, behind.size.y);
      t.minFilter = t.magFilter = THREE.LinearFilter;
    }
    r.copyFramebufferToTexture(behind.at, t);
    behind.u.value = t;
    behind.mode.value = 0;
    behind.aces.value = r.toneMapping === THREE.ACESFilmicToneMapping ? r.toneMappingExposure : 0;
    behind.depth.value = blankDepth;
    behind.hasDepth.value = 0;
  } else if (!copyTarget(r, rt)) {   // (a target of some other pass: nothing behind is known there)
    behind.size.set(rt.width, rt.height);
    behind.u.value = blank;
    behind.mode.value = 1;
    behind.depth.value = blankDepth;
    behind.hasDepth.value = 0;
  }
  behind.inv.value.set(1 / behind.size.x, 1 / behind.size.y);
}
// an HDR target (sky.js Post: half floats, 4 samples, a 24-bit depth): its colour and depth resolved into pictures of ours by the GPU, as three resolves
// the colour after the frame. (three has no call for that mid-frame: its own framebuffers are read from its properties, and the framebuffer it had
// bound is bound again)
function copyTarget(r, rt) {
  const gl = r.getContext(), p = r.properties.get(rt);
  const src = p.__webglMultisampledFramebuffer || p.__webglFramebuffer;
  if (!src || Array.isArray(src) || rt.texture.type !== THREE.HalfFloatType || rt.depthTexture) return false;
  const deep = rt.depthBuffer && !rt.stencilBuffer;   // (DEPTH_COMPONENT24 there, as ours: three's setupRenderBufferStorage)
  behind.size.set(rt.width, rt.height);
  let t = behind.hdr;
  if (!t || t.image.width !== rt.width || t.image.height !== rt.height || behind.gl !== gl) {
    if (t) t.dispose();
    if (behind.hdrDepth) behind.hdrDepth.dispose();
    if (behind.fbo && behind.gl) behind.gl.deleteFramebuffer(behind.fbo);
    t = behind.hdr = new THREE.DataTexture(null, rt.width, rt.height, THREE.RGBAFormat, THREE.HalfFloatType);
    t.minFilter = t.magFilter = THREE.LinearFilter;
    t.generateMipmaps = false;
    t.needsUpdate = true;   // (else initTexture makes nothing: three uploads a texture only once it is marked)
    r.initTexture(t);
    const dt = behind.hdrDepth = deep ? new THREE.DepthTexture(rt.width, rt.height, THREE.UnsignedIntType) : null;
    if (dt) { dt.minFilter = dt.magFilter = THREE.NearestFilter; dt.needsUpdate = true; r.initTexture(dt); }
    behind.gl = gl;
    behind.fbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, behind.fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, r.properties.get(t).__webglTexture, 0);
    if (dt) gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, r.properties.get(dt).__webglTexture, 0);
  }
  const scissor = gl.isEnabled(gl.SCISSOR_TEST);
  if (scissor) gl.disable(gl.SCISSOR_TEST);
  gl.bindFramebuffer(gl.READ_FRAMEBUFFER, src);
  gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, behind.fbo);
  gl.blitFramebuffer(0, 0, rt.width, rt.height, 0, 0, rt.width, rt.height, gl.COLOR_BUFFER_BIT | (behind.hdrDepth ? gl.DEPTH_BUFFER_BIT : 0), gl.NEAREST);
  gl.bindFramebuffer(gl.FRAMEBUFFER, src);
  if (scissor) gl.enable(gl.SCISSOR_TEST);
  behind.u.value = t;
  behind.mode.value = 1;
  behind.aces.value = 0;
  behind.depth.value = behind.hdrDepth || blankDepth;
  behind.hasDepth.value = behind.hdrDepth ? 1 : 0;
  return true;
}

// the program's sum (oot/bfres.py "THE POISON BOG"), in three's lit material: albedo into diffuseColor, N into the normal, the rest as emission
const HEAD = `
uniform sampler2D uPA, uPN, uPE, uPI, uPB, uPD;
uniform vec3 uPS[4]; uniform vec2 uPT[4];
uniform vec4 uPC0, uPC2, uPC3; uniform vec3 uPC1, uPK; uniform vec2 uPK2, uPNF;
uniform float uPTan, uPGlow, uPMode, uPAces, uPHasD; uniform vec2 uPInv;
varying vec2 vPW;
vec2 pSrt(vec2 uv, vec3 s, vec2 t) { float c = cos(s.z), n = sin(s.z);
  return s.xy * vec2(c * uv.x + n * uv.y + 0.5 - 0.5 * c - 0.5 * n - t.x, -n * uv.x + c * uv.y + 0.5 + 0.5 * n - 0.5 * c + t.y); }
// the screen's picture back to the light it was: sRGB undone, then three's ACES curve (r160) undone where it was applied
vec3 pBehind(vec3 c) {
  if (uPMode > 0.5) return c;
  vec3 y = mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
  if (uPAces <= 0.0) return y;
  y = clamp(mat3(0.643038, 0.059269, 0.005962, 0.311187, 0.931436, 0.063929, 0.045775, 0.009295, 0.930118) * clamp(y, 0.0, 0.999), 0.0, 0.999);
  vec3 a = 1.0 - 0.983729 * y, b = 0.0245786 - 0.432951 * y, k = -(0.000090537 + 0.238081 * y);
  vec3 v = (-b + sqrt(max(b * b - 4.0 * a * k, 0.0))) / (2.0 * a);
  return max(mat3(1.764741, -0.147028, -0.036337, -0.675778, 1.160252, -0.162436, -0.088963, -0.013224, 1.198773) * v, 0.0) * (0.6 / uPAces);
}
`;
// (after <packing> and vViewPosition: how far behind the surface the scene is at a pixel of the copied depth; none known: far)
const THICK = `
float pThick(ivec2 q) {
  if (uPHasD < 0.5) return 1e4;
  q = clamp(q, ivec2(0), ivec2(1.0 / uPInv + 0.5) - 1);
  return -perspectiveDepthToViewZ(texelFetch(uPD, q, 0).r, uPNF.x, uPNF.y) - vViewPosition.z;
}
`;
const mats = new Map();
const IOR = (1 + Math.sqrt(0.02)) / (1 - Math.sqrt(0.02));   // (a reflectance of 0.02 head on: the program's)
export function poisonMaterial(tex) {
  if (mats.has(tex)) return mats.get(tex);
  const p = parsePoison(tex);
  if (!p) return null;
  const m = new THREE.MeshPhysicalMaterial({ color: 0xffffff, roughness: p.s5, metalness: 0, ior: IOR, transparent: true, blending: THREE.NoBlending,
    depthWrite: true, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -4 });
  const u = {
    uPA: { value: blank }, uPN: { value: blank }, uPE: { value: blank }, uPI: { value: blank },
    uPB: behind.u, uPMode: behind.mode, uPAces: behind.aces, uPInv: behind.inv, uPD: behind.depth, uPHasD: behind.hasDepth, uPNF: behind.nf,
    uPS: { value: p.mtx.map((x) => new THREE.Vector3(x[0], x[1], x[2])) }, uPT: { value: p.mtx.map((x) => new THREE.Vector2(x[3], x[4])) },
    uPC0: { value: new THREE.Vector4(...p.c0) }, uPC1: { value: new THREE.Vector3(...p.c1) }, uPC2: { value: new THREE.Vector4(...p.c2) },
    uPC3: { value: new THREE.Vector4(...p.c3) }, uPK: { value: new THREE.Vector3(p.s0, p.s6, p.e) }, uPK2: { value: new THREE.Vector2(p.s1, p.s7) },
    uPTan: { value: 0.577 }, uPGlow: { value: 1 },
  };
  m.userData.poison = { u, p };
  m.customProgramCacheKey = () => "poison";
  m.onBeforeRender = (r, scene, cam) => grab(r, cam, u);
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, u);
    sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nvarying vec2 vPW;")
      .replace("#include <project_vertex>", `#include <project_vertex>
{ vec4 w = vec4(transformed, 1.0);
#ifdef USE_INSTANCING
  w = instanceMatrix * w;
#endif
  vPW = (modelMatrix * w).xz; }`);
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", "#include <common>\n" + HEAD)
      .replace("#include <packing>", "#include <packing>\n" + THICK)
      .replace("#include <map_fragment>", `
vec2 pUv0 = pSrt(vPW, uPS[0], uPT[0]), pUv1 = pSrt(vPW, uPS[1], uPT[1]), pUv2 = pSrt(vPW, uPS[2], uPT[2]), pUv3 = pSrt(vPW, uPS[3], uPT[3]);
vec2 pN = clamp((texture2D(uPN, pUv0).xy + texture2D(uPN, pUv1).xy) * 2.0 - 2.0, -1.0, 1.0);
float pn = texture2D(uPE, pUv2 + (texture2D(uPI, pUv3).xy + pN) * uPK.y).r;
vec2 pSc = gl_FragCoord.xy * uPInv;
float pShallow = 1.0 - clamp(pThick(ivec2(gl_FragCoord.xy)) / uPK2.y, 0.0, 1.0);
float pDepth = clamp(1.0 - pShallow * pShallow * pShallow * pShallow, 0.0, 1.0);   // (how deep the bog is here, over scalar7)
vec3 pBase = mix(vec3(0.005), uPC3.rgb, pn * pDepth * uPC3.w);
diffuseColor.rgb = mix(pBase, texture2D(uPA, vec2(0.0, 1.5 + 3.0 * pn)).rgb * uPC0.rgb, clamp(2.5 * pn - 0.5, 0.0, 1.0) * uPC0.w);
diffuseColor.a = 1.0;`)
      .replace("#include <normal_fragment_maps>", `
{ vec2 q = pN * 1.00394 - 0.00394;
  vec3 tn = vec3(q, sqrt(clamp(1.0 - dot(q, q), 0.0, 1.0)));
  vec3 tx = normalize((viewMatrix * vec4(1.0, 0.0, 0.0, 0.0)).xyz), tz = normalize((viewMatrix * vec4(0.0, 0.0, 1.0, 0.0)).xyz);
  normal = normalize(tx * tn.x + tz * tn.y + normal * tn.z); }`)
      .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
{ vec2 off = vec2(pN.x, -pN.y) * (uPK.x / (max(vViewPosition.z, 1e-3) * uPTan));   // (the game's screen runs down: its y turned)
  // (faded where what is behind the moved point is near the surface: the nearest of the four depths there, as the program gathers them)
  ivec2 q = ivec2(floor((pSc + off) / uPInv - 0.5));
  float near = min(min(pThick(q), pThick(q + ivec2(1, 0))), min(pThick(q + ivec2(0, 1)), pThick(q + ivec2(1, 1))));
  vec2 sc = pSc + off * clamp(near * uPK2.x, 0.0, 1.0);
  sc = abs(fract(sc * 0.5 + 0.5) - 0.5) * 2.0;
  float w = pDepth * (0.2 + 0.8 * pn) * uPC2.w;
  totalEmissiveRadiance = mix(pBehind(texture2D(uPB, sc).rgb) * uPC1, uPC2.rgb * uPGlow, w) * uPK.z; }`);
  };
  const want = (name, slot, data) => loadTexture(name).then((r) => {
    if (!r) return;
    let t = r.t;
    if (data) { t = r.t.clone(); t.colorSpace = THREE.NoColorSpace; t.needsUpdate = true; }   // (data, not colour: their formats are UNORM)
    u[slot].value = t;
  });
  want(p.alb, "uPA", false); want(p.nrm, "uPN", false); want(p.emm, "uPE", true); want(p.ind, "uPI", true);
  mats.set(tex, m);
  return m;
}

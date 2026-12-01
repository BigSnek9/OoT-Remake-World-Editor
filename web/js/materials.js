// Textures and the plain materials of the Edit (textured), Roles and Game looks.
import * as THREE from "three";
import { renderer } from "./core.js";
import { texAsked, texDone } from "./loader.js";
import { makeQueue } from "./fetchq.js";
import { isPoison, poisonMaterial } from "./poison.js";
import { isFlame, flameMaterial } from "./flame.js";

export const shapeMaterial = new THREE.MeshLambertMaterial();   // (shared by every type's mesh; colour per instance)
export const plainMaterial = new THREE.MeshLambertMaterial({ color: 0x9a9a9a });   // (a textured look's untextured parts)

// Textures (server.py texture()): each fetched once. X-Alpha-Cut says its alpha has holes (leaves, grass): cut out
// and seen from both sides. Normal maps (_Nrm) are data, not colour.
const texLoads = new Map();
// (a few at a time, a failed one tried again: fetchq.js. A picture that still could not be had is forgotten, so the next
// ask for it, an area opened again, tries afresh; it is named once in the console)
const pictures = makeQueue({ max: 8, tries: 4 });
const failed = new Set();
const lost = (name) => { texLoads.delete(name); if (!failed.has(name)) { failed.add(name); console.warn(`picture not loaded: ${name}`); } return null; };
// ("@terrain", "@water", "@add:", "@shade:": markers, not pictures. "@eye:" is one, made from three: eyePicture)
export const isPicture = (name) => !!name && (!name.startsWith("@") || name.startsWith("@eye:"));
// "picture~rrggbb" (the server's /api/models, oot/variant.py): a kind that is the same model in another colour (each Bubble):
// the picture, multiplied by the colour. tintOf → [the picture's name, "rrggbb" | null]
export const tintOf = (name) => { const i = typeof name === "string" ? name.indexOf("~") : -1; return i < 0 ? [name, null] : [name.slice(0, i), name.slice(i + 1)]; };
const tinted = (m, name) => { const t = tintOf(name)[1]; if (t) m.color.set("#" + t); return m; };
// "<colour>*<carving>*<scale>" (server.py mixed_colour, oot/bfres.py `mixed`): a material whose colour the game mixes from
// several pictures (Desert Colossus's statue and cliffs: a tiling rock picture, and the piece's own pale grey carving). One
// picture is made of the two here: the colour laid `scale` times each way, darkened by the carving stretched over it.
// "<colour>*<first>*<scale>*<amount>": the game's own multiplying graph (oot/bfres.py MULTIPLY_GRAPH; the Spirit Temple's Wall Deco, 2026-11-18): the
// first picture times mix(white, the colour, amount), so the colour goes over white at that strength before the multiply. No amount: all of it.
async function mixedPicture(name) {
  const [colour, carving, k, amt] = name.split("*");
  const amount = amt === undefined ? 1 : Math.max(0, Math.min(1, Number(amt)));
  const [a, b] = await Promise.all([colour, carving].map((n) => pictures.get(`/api/tex?name=${encodeURIComponent(n)}`)));
  if (!a || !b) return null;
  const [ia, ib] = await Promise.all([createImageBitmap(a.blob), createImageBitmap(b.blob)]);
  const n = Math.max(1, Math.min(16, Number(k) || 1)), S = n >= 3 ? 1024 : 512, step = S / n;
  const c = new OffscreenCanvas(S, S), g = c.getContext("2d");
  if (amount < 1) { g.fillStyle = "#fff"; g.fillRect(0, 0, S, S); g.globalAlpha = Number.isFinite(amount) ? amount : 1; }
  for (let y = 0; y < S; y += step) for (let x = 0; x < S; x += step) g.drawImage(ia, x, y, step + 0.5, step + 0.5);
  g.globalAlpha = 1;
  g.globalCompositeOperation = "multiply";
  g.drawImage(ib, 0, 0, S, S);
  ia.close(); ib.close();
  const t = new THREE.Texture(c.transferToImageBitmap());
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.flipY = false;
  t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  t.needsUpdate = true;
  return { t, cut: false };
}
// "<own>^<leaves>^<flowers>" (server.py leaves(): the castle's hedges and the Market's low trees, whose leaves the game scatters while it runs): the own
// picture, then each layer over it where the layer's alpha says, one picture. Cut out where the own picture is (the twig shell), now with the leaves too.
async function layeredPicture(name) {
  const parts = name.split("^");
  const got = await Promise.all(parts.map((n) => pictures.get(`/api/tex?name=${encodeURIComponent(n)}`)));
  if (got.some((r) => !r)) return null;
  const ims = await Promise.all(got.map((r) => createImageBitmap(r.blob)));
  const S = 512, c = new OffscreenCanvas(S, S), g = c.getContext("2d");
  for (const im of ims) { g.drawImage(im, 0, 0, S, S); im.close(); }
  const t = new THREE.Texture(c.transferToImageBitmap());
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.flipY = false;
  t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  t.needsUpdate = true;
  return { t, cut: got[0].headers.get("X-Alpha-Cut") === "1" };
}
// "<own>%<layer>%<amount>%<tiles>" (server.py terra_bands: a ground that blends in a terrain layer, the castle garden's grass): the own picture, then the
// layer over it at that amount, laid `tiles` times each way, one picture.
async function blendPicture(name) {
  const [own, layer, amt, k] = name.split("%");
  const got = await Promise.all([own, layer].map((n) => pictures.get(`/api/tex?name=${encodeURIComponent(n)}`)));
  if (got.some((r) => !r)) return null;
  const [ia, ib] = await Promise.all(got.map((r) => createImageBitmap(r.blob, { premultiplyAlpha: "none" })));
  const n = Math.max(1, Math.min(8, Math.round(Number(k) || 1))), S = n >= 3 ? 1024 : 512, step = S / n;
  // (a terrain layer's alpha is its height, not see-through: each picture is copied solid first, or the gravel showed through the grass.
  // The own picture can be a layer too: the castle's lower garden, two layers)
  const solidOf = (im) => {
    const cv = new OffscreenCanvas(im.width, im.height), sg = cv.getContext("2d");
    sg.drawImage(im, 0, 0);
    const px = sg.getImageData(0, 0, im.width, im.height);
    for (let i = 3; i < px.data.length; i += 4) px.data[i] = 255;
    sg.putImageData(px, 0, 0);
    return cv;
  };
  const solid = solidOf(ib);
  const c = new OffscreenCanvas(S, S), g = c.getContext("2d");
  g.drawImage(solidOf(ia), 0, 0, S, S);
  g.globalAlpha = Math.max(0, Math.min(1, Number(amt) || 0));
  for (let y = 0; y < S; y += step) for (let x = 0; x < S; x += step) g.drawImage(solid, x, y, step + 0.5, step + 0.5);
  ia.close(); ib.close();
  const t = new THREE.Texture(c.transferToImageBitmap());
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.flipY = false;
  t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  t.needsUpdate = true;
  return { t, cut: false };
}
export function loadTexture(name) {
  name = tintOf(name)[0];
  if (!isPicture(name)) return Promise.resolve(null);
  if (name.includes("%") && !texLoads.has(name)) texLoads.set(name, blendPicture(name).then((r) => r || lost(name), () => lost(name)));
  if (name.includes("^") && !texLoads.has(name)) texLoads.set(name, layeredPicture(name).then((r) => r || lost(name), () => lost(name)));
  if (name.includes("*") && !texLoads.has(name)) texLoads.set(name, mixedPicture(name).then((r) => r || lost(name), () => lost(name)));
  if (name.startsWith("@eye:") && !texLoads.has(name)) texLoads.set(name, eyePicture(name).catch(() => null));
  if (!texLoads.has(name)) texAsked();   // (the loading card counts the pictures: loader.js)
  if (!texLoads.has(name)) texLoads.set(name, fetchPicture(name).then((r) => r || lost(name)).catch(() => lost(name)).finally(texDone));
  return texLoads.get(name);
}
// one picture from the server as a texture ({t, cut}), or null when the server has none
// (big: the picture at the game's own size, up to 1024 px, not the level's small copy: the Model Viewer, where one model fills the screen)
const BIG = "&big=1";
async function fetchPicture(name, big = false) {
  const r = await pictures.get(`/api/tex?name=${encodeURIComponent(name)}${big ? BIG : ""}`);
  if (!r) return null;
  const cut = r.headers.get("X-Alpha-Cut") === "1";
  // (premultiplyAlpha "none": the browser's default multiplied the colour by the alpha and the upload could not undo it where the alpha is 0, so a
  // picture whose alpha holds other data went black there: a Zora's skin, and Ruto's, seen in testing, 2026-11-18)
  const t = new THREE.Texture(await createImageBitmap(r.blob, { premultiplyAlpha: "none" }));
  t.colorSpace = /_Nrm(\.\d+)?$/.test(name) ? THREE.NoColorSpace : THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.flipY = false;   // (the game's UVs start at the picture's top row)
  t.anisotropy = Math.min(big ? 16 : 4, renderer.capabilities.getMaxAnisotropy());
  t.needsUpdate = true;
  return { t, cut };
}
// A picture of the caller's own (the model viewer, modelview.js): made the same way, but not in the area's cache, so
// an area change (releaseTextures) cannot free it under the caller. The caller frees it: t.dispose(), and
// t.image.close() where the image has one. (A model opened while an area was still loading went black: its pictures
// were the area's, and the area let them go.)
export function ownTexture(name, big = false) {
  name = tintOf(name)[0];
  if (!isPicture(name)) return Promise.resolve(null);
  if (name.includes("%")) return blendPicture(name).catch(() => null);
  if (name.includes("^")) return layeredPicture(name).catch(() => null);
  if (name.includes("*")) return mixedPicture(name).catch(() => null);
  if (name.startsWith("@eye:")) return eyePicture(name, big).catch(() => null);
  return fetchPicture(name, big).catch(() => null);
}
// An eyeball (oot/bfres.py "@eye:<iris>:<sclera>:<mask>:<scalar3>:<h>,<s>,<v>,<w>:<scalar2>"): the white and the iris
// mixed where the mask's red says, done once here, on the GPU, into one picture every look can use. THE SUM IS THE
// GAME'S OWN, read from its eye shader (oot/bfres.py says where and how); with p = uv - 0.5, in linear light:
//   mask   = Mask(p * scalar3 + 0.5).r
//   iris   = HSV(Iris(p * (scalar2 + scalar3) + 0.5)), each of h, s, v moved by 2 * shift - 1 and held in 0..1
//   white  = Sclera(uv) * 2 * w, held in 0..1
//   colour = mix(white, iris, mask)
// Not drawn: the game also slides the iris a little with the viewing angle (the cornea's refraction), and lights it.
// (Read unpremultiplied and as plain numbers: the mask's alpha is 0 everywhere and would wipe its red.)
const IRIS_STAND_IN = [{ when: /Gerudo/, name: "Eye_Iris_Npc_Gerudo_GEN_001_Alb" }, { when: /./, name: "Eye_Inner_Iris_CmnTex_Chara_Eye_Alb" }];
async function eyePicture(name, big = false) {
  const all = name.slice(5).split(":"), parts = all.slice(0, 3);
  const num = (t, d) => (t !== undefined && t !== "" && Number.isFinite(Number(t)) ? Number(t) : d);
  const s3 = num(all[3], 1), s2 = num(all[5], 0);
  const sh = (all[4] || "").split(",");
  const shift = [num(sh[0], 0.5), num(sh[1], 0.5), num(sh[2], 0.5), num(sh[3], 0.5)];
  const maps = await Promise.all(parts.map(async (n, i) => {
    let r = await pictures.get(`/api/tex?name=${encodeURIComponent(n)}${big ? BIG : ""}`);
    // (an iris the game's files do not have: Nabooru's model names Npc_Gerudo_GEU_Nabooru_Eye_Alb, the only such NPC, 2026-11-18; without it the eye
    // was a blank white ball. Her people's own iris stands in, else the game's shared one, so the eye has a pupil)
    if (!r && i === 0) for (const k of IRIS_STAND_IN) if (k.when.test(n) && (r = await pictures.get(`/api/tex?name=${encodeURIComponent(k.name)}${big ? BIG : ""}`))) break;
    if (!r) return null;
    const t = new THREE.Texture(await createImageBitmap(r.blob, { premultiplyAlpha: "none", colorSpaceConversion: "none" }));
    t.flipY = false; t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; t.needsUpdate = true;
    return t;
  }));
  if (maps.some((t) => !t)) { for (const t of maps) if (t) t.dispose(); return null; }
  const [iris, sclera, mask] = maps, w = sclera.image.width, h = sclera.image.height;
  const mat = new THREE.ShaderMaterial({ uniforms: { uI: { value: iris }, uS: { value: sclera }, uM: { value: mask }, uS3: { value: s3 }, uS2: { value: s2 }, uShift: { value: new THREE.Vector4(...shift) } },
    vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: `uniform sampler2D uI, uS, uM; uniform float uS3, uS2; uniform vec4 uShift; varying vec2 vUv;
      vec3 lin(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
      vec3 enc(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
      vec3 toHsv(vec3 c) { vec4 K = vec4(0.0, -1.0 / 3.0, 2.0 / 3.0, -1.0); vec4 p = mix(vec4(c.bg, K.wz), vec4(c.gb, K.xy), step(c.b, c.g));
        vec4 q = mix(vec4(p.xyw, c.r), vec4(c.r, p.yzx), step(p.x, c.r)); float d = q.x - min(q.w, q.y);
        return vec3(abs(q.z + (q.w - q.y) / (6.0 * d + 1e-10)), d / (q.x + 1e-10), q.x); }
      vec3 toRgb(vec3 c) { vec3 p = abs(fract(c.xxx + vec3(1.0, 2.0 / 3.0, 1.0 / 3.0)) * 6.0 - 3.0); return c.z * mix(vec3(1.0), clamp(p - 1.0, 0.0, 1.0), c.y); }
      void main() {
        vec2 p = vUv - 0.5;
        vec2 uvM = p * uS3 + 0.5;
        float inside = step(0.0, uvM.x) * step(uvM.x, 1.0) * step(0.0, uvM.y) * step(uvM.y, 1.0);
        vec3 hsv = clamp(toHsv(lin(texture2D(uI, clamp(p * (uS2 + uS3) + 0.5, 0.0, 1.0)).rgb)) + (2.0 * uShift.xyz - 1.0), 0.0, 1.0);
        vec3 white = clamp(lin(texture2D(uS, vUv).rgb) * 2.0 * uShift.w, 0.0, 1.0);
        gl_FragColor = vec4(enc(mix(white, toRgb(hsv), texture2D(uM, uvM).r * inside)), 1.0); }` });
  const quad = new THREE.Scene().add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mat));
  const rt = new THREE.WebGLRenderTarget(w, h), was = renderer.getRenderTarget(), px = new Uint8Array(w * h * 4);
  renderer.setRenderTarget(rt);
  renderer.render(quad, new THREE.Camera());
  renderer.readRenderTargetPixels(rt, 0, 0, w, h, px);
  renderer.setRenderTarget(was);
  rt.dispose(); mat.dispose(); quad.children[0].geometry.dispose();
  for (const t of maps) { t.dispose(); t.image.close(); }
  const t = new THREE.DataTexture(px, w, h);   // (row 0 is the pictures' top row, like every texture here: flipY off)
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true;
  t.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
  t.needsUpdate = true;
  return { t, cut: false };
}
// An eye's other layers, drawn as their render info says, the same in every look (null: not one of them):
// "@add:<emc>:<strength>[:<size>:<turn>]" the outer shell: translucent, blended one + one, so only its highlight
// shows (it was an opaque grey shell over the eye), as strong as the material's own glow strength says, and for an eye
// read as the game's shader reads it: turn(<turn> turns) * ((uv - 0.5) * <size>) + 0.5 (oot/bfres.py
// `highlight_place`; the game also slides it with the viewing angle, not drawn); "@shade:<alb>" the eye shadow:
// translucent, blended by alpha, dark where the picture's red is high (it was an opaque red layer).
// "@glow:<picture>" an effect's glow (a fairy note's marking: oot/markers.py LOOKS, oot/vfxmesh.py): blended one + one like "@add", and the picture is one
// channel whose file says to read it as red, red, red, red (its BNTX channel selectors), so its red is the brightness, white. The particle's own colour is
// not read (oot/vfxmesh.py): white.
// layerOf(tex) -> { add, name, strength, size, turn, red } for one of these, or null.
// placed(t, layer): the picture as that layer reads it (a view of t when it is read another way than plainly).
export function layerOf(tex) {
  if (!tex || !(tex.startsWith("@add:") || tex.startsWith("@shade:") || tex.startsWith("@glow:"))) return null;
  const [kind, name, s, z, r] = tex.split(":");
  const num = (v, d) => (v !== undefined && v !== "" && Number.isFinite(Number(v)) ? Number(v) : d);
  return { add: kind === "@add" || kind === "@glow", name, strength: num(s, 1), size: num(z, 1), turn: num(r, 0), red: kind === "@glow" };
}
// A material whose map's RED is all of its colour (a one-channel picture read red, red, red: "@glow")
function redGrey(m) {
  m.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace("#include <map_fragment>",
    `#ifdef USE_MAP
      diffuseColor.rgb *= vec3( texture2D( map, vMapUv ).r );
    #endif`); };
  m.customProgramCacheKey = () => "redgrey";
  return m;
}
export function placed(t, layer) {
  if (!layer || (layer.size === 1 && layer.turn === 0)) return t;
  const c = t.clone();   // (shares the picture; its own place)
  c.center.set(0.5, 0.5);
  c.repeat.set(layer.size, layer.size);
  c.rotation = layer.turn * 2 * Math.PI;
  c.wrapS = c.wrapT = THREE.ClampToEdgeWrapping;   // (past the picture's edge: its black border, not the glints again)
  c.needsUpdate = true;
  return c;
}
const layerMats = new Map();
export function eyeLayer(tex) {
  if (isFlame(tex)) return flameMaterial(tex);   // (the Fire Temple's fire wall: its flame cards, flame.js; unlit, its own blending)
  const l = layerOf(tex);
  if (!l) return null;
  if (layerMats.has(tex)) return layerMats.get(tex);
  const add = l.add;
  const m = new THREE.MeshBasicMaterial({ color: add ? new THREE.Color().setScalar(l.strength) : 0x000000, transparent: true, depthWrite: false,
    blending: add ? THREE.AdditiveBlending : THREE.NormalBlending, opacity: add ? 1 : 0 });
  if (!add) redAlpha(m);   // (the picture's red is the shadow's alpha)
  if (l.red) { redGrey(m); m.side = THREE.DoubleSide; }   // (an effect's glow: seen from both sides, as a flat particle is)
  loadTexture(l.name).then((r) => {
    if (!r) return;
    if (add) m.map = placed(r.t, l); else { m.alphaMap = r.t; m.opacity = 1; }
    m.needsUpdate = true;
  });
  layerMats.set(tex, m);
  return m;
}
// A material whose alphaMap's RED is its alpha (three.js reads green): the eye shadow's picture is red only.
// The game lays this black layer over the eye in light (linear) values; the canvas mixes in display values, where the
// same alpha darkens far more (0.38 leaves 62 % instead of 80 %: the whites of the eyes went dark grey). So the alpha
// is the one that leaves, on the display, what the game's mix leaves: 1 - (1 - a)^(1 / 2.2).
export function redAlpha(m) {
  m.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace("#include <alphamap_fragment>",
    `#ifdef USE_ALPHAMAP
      diffuseColor.a = 1.0 - pow( 1.0 - clamp( diffuseColor.a * texture2D( alphaMap, vAlphaMapUv ).r, 0.0, 1.0 ), 1.0 / 2.2 );
    #endif`); };
  m.customProgramCacheKey = () => "eyeshade";
  return m;
}
// A material's alpha rule (bfres.alpha_rule, POST /api/matmodes): "keep" = the game's alpha test is off for it, so its
// texture's alpha is other data and it is drawn solid (the Jabu-Jabu lift's walls were cut away to nothing); "cut" or ""
// (not known): holes where the texture's alpha is low, as before.
export const keepsAlpha = (mode) => mode === "keep";
// "cut:<gain>" (bfres.alpha_gain): a spider web, whose faint alpha the game raises by that gain before cutting at one half (the webs drew as their knots
// alone). alphaRef(mode): where to cut the picture's own alpha. modeKey(mode): what a material cache key adds for the mode ("" for a plain one).
export const alphaGain = (mode) => { const m = /^cut:([\d.]+)$/.exec(mode || ""), g = m ? Number(m[1]) : 1; return Number.isFinite(g) && g > 1 && g <= 64 ? g : 1; };
export const alphaRef = (mode) => 0.5 / alphaGain(mode);
export const modeKey = (mode) => (keepsAlpha(mode) ? "|keep" : alphaGain(mode) > 1 ? "|cut" + alphaGain(mode) : "");
export function withTexture(m, name, slot, mode = "") {   // (the material's map or normalMap, when the picture arrives)
  loadTexture(name).then((r) => {
    if (!r) { if (slot === "map") m.color.set(0x9a9a9a); return; }
    m[slot] = r.t;
    if (slot === "map" && r.cut && !keepsAlpha(mode)) { m.alphaTest = alphaRef(mode); m.side = THREE.DoubleSide; }
    m.needsUpdate = true;
  });
}
// water, in every look: the game's ripple normals, scrolled in tick(); it reflects the sky in the Game view. This one is
// for water on its own UVs (the waterfalls); the water planes take waterMaterial() below.
export const water = new THREE.MeshStandardMaterial({ color: 0x1d5868, roughness: 0.04, metalness: 0, transparent: true,
  opacity: 0.82, depthWrite: false, normalScale: new THREE.Vector2(0.45, 0.45) });
loadTexture("Water__Common_A_Nrm").then((r) => {
  if (!r) return;
  r.t.repeat.set(5, 5);
  water.normalMap = r.t;
  water.needsUpdate = true;
});
// "@water" or "@water:<su0>,<sv0>:<su1>,<sv1>" (oot.bfres.water_marker); "@watervol": a water plane's volume box
export const isWater = (t) => t === "@water" || (typeof t === "string" && t.startsWith("@water:"));
// The water planes (oot.bfres.water_marker): the material's own ripple normal map, through its own texture matrix
// ns_tex_mtx0 (0.1 on the planes: a 10 m tile; the river 0.07), on texture coordinates the game makes in its shader from
// a projection (ns_texcoord0_mapping "100"). The projection is not readable: the viewer takes world x / z in metres
// (an inference, the one allowed). living.js moves it by the material's own clip, where it has one (translate, in
// metres: the slide is translate x scale tiles). Seen through, more at a steep angle and less at a grazing one (a
// Fresnel term), and drawn just in front of what lies in its plane, so the volume box and the shore never fight it.
// Not from the files: the colour and see-through amount (the game's water colour is worked out by its shader graph
// from depth and what is behind, not stored), and the second texture (the _Fx mask or flow map on ns_tex_mtx1), whose
// use in that graph is not decoded, is not drawn.
export const waterVolume = new THREE.MeshBasicMaterial({ visible: false });
const waterMats = new Map();
export function waterMaterial(x) {
  const tex = isWater(x.tex) ? x.tex : "@water", nmap = x.nmap || "Water__Common_A_Nrm";
  const s = tex.split(":").slice(1).map((p) => p.split(",").map(Number));
  if (s.length !== 2 || s.flat().some((v) => !Number.isFinite(v))) return water;
  const key = tex + "|" + nmap;
  if (waterMats.has(key)) return waterMats.get(key);
  const m = new THREE.MeshStandardMaterial({ color: 0x1d5868, roughness: 0.04, metalness: 0, transparent: true,
    opacity: 0.6, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -4,
    normalScale: new THREE.Vector2(0.45, 0.45) });
  const u = { uWS: { value: new THREE.Vector2(s[0][0], s[0][1]) }, uWT: { value: new THREE.Vector2() } };
  m.userData.water = { scale: s, u };
  m.customProgramCacheKey = () => "water-xz";
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, u);
    sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nuniform vec2 uWS; uniform vec2 uWT;")
      .replace("#include <project_vertex>", `#include <project_vertex>
#ifdef USE_NORMALMAP
{ vec4 w = vec4(transformed, 1.0);
#ifdef USE_INSTANCING
  w = instanceMatrix * w;
#endif
  w = modelMatrix * w;
  vNormalMapUv = (w.xz + uWT) * uWS; }
#endif`);
    sh.fragmentShader = sh.fragmentShader.replace("#include <opaque_fragment>", `
{ float fr = pow(1.0 - clamp(dot(normal, normalize(vViewPosition)), 0.0, 1.0), 5.0);
  diffuseColor.a = mix(diffuseColor.a, 1.0, 0.02 + 0.98 * fr); }
#include <opaque_fragment>`);
  };
  waterMats.set(key, m);
  loadTexture(nmap).then((r) => { if (r) { m.normalMap = r.t; m.needsUpdate = true; } });
  return m;
}
const texMats = new Map();   // the Textured look: a plain material per colour texture
texMats.set("@terrain", new THREE.MeshLambertMaterial({ color: 0x7d7350 }));   // (a terrain blend not decoded)
// "@none": a shape whose colour picture is in none of the game's files and has no stand-in (server.py stand_ins): not drawn
const noneMaterial = new THREE.MeshBasicMaterial({ visible: false });
export function texMaterial(name, mode = "") {
  if (name === "@none") return noneMaterial;
  if (!name) return plainMaterial;
  if (name === "@watervol") return waterVolume;
  if (isWater(name)) return waterMaterial({ tex: name });
  if (isPoison(name)) return poisonMaterial(name) || plainMaterial;   // (the poison bog: its own sum, poison.js)
  const layer = eyeLayer(name);
  if (layer) return layer;
  // (a terrain blend: always its own colour, whatever the alpha rule says. Its "|keep" variant used to be a new white
  // material that fetched "@terrain" as a picture, got a 404 and turned flat grey: the Hyrule Field riverbanks went
  // grey once /api/matmodes answered, "sometimes", depending on when that came in)
  if (!isPicture(name)) return texMats.get("@terrain") && name === "@terrain" ? texMats.get("@terrain") : plainMaterial;
  const key = name + modeKey(mode);
  if (texMats.has(key)) return texMats.get(key);
  const m = tinted(new THREE.MeshLambertMaterial({ color: 0xffffff }), name);
  texMats.set(key, m);
  withTexture(m, name, "map", mode);
  return m;
}
const gameMats = new Map();   // the Game view: lit like the game, with normal maps
export function gameMaterial({ tex, nmap, mode = "" }) {
  if (tex === "@none") return noneMaterial;
  if (tex === "@watervol") return waterVolume;
  if (isWater(tex)) return waterMaterial({ tex, nmap });
  if (isPoison(tex)) return poisonMaterial(tex) || plainMaterial;
  const layer = eyeLayer(tex);
  if (layer) return layer;
  const key = tex + "|" + nmap + modeKey(mode);
  if (gameMats.has(key)) return gameMats.get(key);
  const m = new THREE.MeshStandardMaterial({ color: tex === "@terrain" ? 0x7d7350 : tex ? 0xffffff : 0x9a9a9a,
    roughness: 0.88, metalness: 0 });
  if (isPicture(tex)) withTexture(tinted(m, tex), tex, "map", mode);
  if (nmap) withTexture(m, nmap, "normalMap");
  gameMats.set(key, m);
  return m;
}
// On an area change: free every colour and normal texture and the materials that use them (the water's ripples and
// the shared plain materials stay). Without this the GPU kept every texture of every area visited.
const KEEP = new Set(["Water__Common_A_Nrm"]);
export function releaseTextures() {
  for (const [name, p] of texLoads) {
    if (KEEP.has(name)) continue;
    texLoads.delete(name);
    p.then((r) => { if (r) { r.t.dispose(); if (r.t.image && r.t.image.close) r.t.image.close(); } });
  }
  for (const [name, m] of texMats) if (name !== "@terrain") { m.dispose(); texMats.delete(name); }
  for (const m of gameMats.values()) m.dispose();
  gameMats.clear();
  for (const m of waterMats.values()) m.dispose();   // (their ripple pictures were freed above)
  waterMats.clear();
  for (const m of layerMats.values()) m.dispose();
  layerMats.clear();
}
// A material lit like the game, for bake and probe variants (lighting.js)
export function litMaterial(x) {
  const m = new THREE.MeshStandardMaterial({ color: x.tex === "@terrain" ? 0x7d7350 : x.tex ? 0xffffff : 0x9a9a9a,
    roughness: 0.88, metalness: 0 });
  if (isPicture(x.tex)) withTexture(tinted(m, x.tex), x.tex, "map", x.mode || "");
  if (x.nmap) withTexture(m, x.nmap, "normalMap");
  return m;
}

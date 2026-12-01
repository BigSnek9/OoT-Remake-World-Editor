// THE FIRE TEMPLE'S FIRE WALL AS FLAME, NOT A BOX (a design decision, 2026-11-24: the effect's own flame model, animated when
// animation is on, still when not; 2026-11-25: the look of the flames, kept subtle, not a 1 to 1 copy).
// The server (oot/flame.py) sends the segment's five flame cards: its effect's own card mesh (a 1 m disc) at each card's place, and the tex
// "@flame:<fire>,<distortion>,<noise>:<line>:<cards>:<turn y>:<sx>,<sy>,<sz>:<random y %>:<points>" (the effect's own pictures and numbers).
// Drawn in the manner of the game's program for it (0x83b713f03b989ce7, tasks/atlas/areas/tiles.md), simplified for a look, not a copy:
// each card turns about Y to face the camera, the fire picture scrolls up (the program's own speeds) bent by the distortion picture, the
// noise picture eats its tips, its foot fades into the floor, and its strength picks a colour from the game's own fire ramp (dark red to
// white). Unlike the game's card (centred on the floor line, half under it) each card stands ON the floor, its whole height shown: in the game
// the tall rolling sheet also has the bursts of other emitters (Fire_Burst_FireWall), not drawn here, nor the warning flames.
// isFlame(tex), flameMaterial(tex): one material per tex, shared by every segment. tickFlame(now, on): main.js, every frame; the clock runs
// while the Living switch is on (living.js), else the flames hold still.
// STARTS OFF (Logic, fef2ecf: the segment's Starts option, oot/options.py; the build, oot/multi.py control_fire): a segment set to start Off is
// not there until a wire turns it on (the game deletes and creates it: Logic_Delete, Logic_Create), so it is drawn faint, DIM of its strength,
// still in place to pick and wire. A part of a Fire Wall Row follows its anchor's setting, as the build does (the anchor's module drives every
// segment). Kept per instance in the mesh's instance colour (its red is the strength): set as the scene is made (scene.js calls shineFlames)
// and again in place when the level's changes change, no scene rebuild.
import * as THREE from "three";
import { S, changesApi, on } from "./state.js";

export const isFlame = (tex) => typeof tex === "string" && tex.startsWith("@flame:");

export const DIM = 0.2;
// true when this piece starts Off, as the build reads it (oot/multi.py control_fire, fire_row, in_fire_row): its own setting; a part of a merged piece
// never its own: a Fire Wall Row's part (its anchor a segment too) its anchor's, a part of any other merged piece none (the build gives it no module: it burns)
const typeOf = (ch, h) => { const a = (typeof ch.current === "function" && ch.current(h)) || (S.objs && S.objs.get(h)); return a ? a.type : null; };
export function startsOff(hash, ch = changesApi()) {
  if (!ch || typeof ch.tuneOf !== "function") return false;
  try {
    let h = hash;
    const own = typeof ch.ownerOf === "function" ? ch.ownerOf(hash) : null;
    if (own && own !== hash) {
      if (typeOf(ch, own) !== typeOf(ch, hash)) return false;
      h = own;
    }
    const t = ch.tuneOf(h);
    return !!(t && t.options && t.options.starts === "off");
  } catch (e) { return false; }
}
const shining = new Set();   // the flame meshes in the scene ({mesh, ids}); dropped once a redraw has taken them out
const white = new THREE.Color(1, 1, 1), faint = new THREE.Color(DIM, DIM, DIM);
function shine(f, ch) {
  let changed = false;
  for (let i = 0; i < f.ids.length; i++) {
    const v = startsOff(f.ids[i], ch) ? DIM : 1;
    if (f.mesh.instanceColor && Math.abs(f.mesh.instanceColor.getX(i) - v) < 1e-3) continue;   // (float32 in the buffer)
    f.mesh.setColorAt(i, v === 1 ? white : faint);
    changed = true;
  }
  if (changed) f.mesh.instanceColor.needsUpdate = true;
}
// scene.js, for each instanced mesh drawn with a flame material: ids[i] is instance i's piece
export function shineFlames(mesh, ids) {
  const f = { mesh, ids };
  shine(f, changesApi());
  shining.add(f);
}
function reshine() {
  const ch = changesApi();
  for (const f of shining) {
    if (!f.mesh.parent) { shining.delete(f); continue; }   // (a redraw made new ones)
    shine(f, ch);
  }
}
let unhook = null;
function hook() {
  if (unhook) { try { unhook(); } catch (e) { /* */ } unhook = null; }
  const ch = changesApi();
  if (ch && typeof ch.on === "function") { const off = ch.on("changes:updated", reshine); unhook = typeof off === "function" ? off : null; }
  reshine();
}
on("changes:attached", hook);

const clock = { value: 0 };      // (the effect clock in frames, 60 a second: shared by every flame material)
let last = null;
export function tickFlame(now, on) {
  if (on && last !== null) clock.value = (clock.value + Math.min(0.25, (now - last) / 1000) * 60) % 1e5;   // (a hidden tab: no jump)
  last = now;
}

const pics = new Map();   // name -> Promise<{t, snorm}>
const blank = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1);
blank.needsUpdate = true;
function picture(name) {   // (the picture as the game's GPU reads it: its channel view, signed ones as 128 + 127 x value. oot/routes_gameshaders.py)
  if (!pics.has(name)) pics.set(name, (async () => {
    try {
      const r = await fetch(`/api/gameshaders/tex?name=${encodeURIComponent(name)}`);
      if (!r.ok) return null;
      const bmp = await createImageBitmap(await r.blob(), { premultiplyAlpha: "none", colorSpaceConversion: "none" });
      const t = new THREE.Texture(bmp);
      t.colorSpace = THREE.NoColorSpace;
      t.wrapS = t.wrapT = THREE.RepeatWrapping;   // (the pictures scroll without end)
      t.flipY = false;   // (the game's UVs start at the picture's top row)
      t.needsUpdate = true;
      return { t, snorm: r.headers.get("X-Snorm") === "1" };
    } catch (e) { return null; }
  })());
  return pics.get(name);
}

const VERT = /* glsl */`
uniform float uClock, uLine, uCards, uTurn, uRandY, uPoints;
uniform vec3 uSize;
out vec2 vFire, vDist, vNoise;
out float vV, vRise, vDist2, vSeed, vOn;
#include <fog_pars_vertex>
float fr(float x) { return x - floor(x); }
float hash(vec3 p, float k) { return fr(sin(dot(p, vec3(12.9898, 78.233, 37.719)) + k * 19.19) * 43758.5453); }
void main() {
  float card = floor(float(gl_VertexID) / uPoints);
  float z = uCards > 1.0 ? -0.5 * uLine + uLine * card / (uCards - 1.0) : 0.0;
  vec3 at = vec3(z * sin(uTurn), 0.0, z * cos(uTurn));      // (the card's place on the segment; position - at: the disc's own point)
  vec3 own = position - at;
  mat4 m = modelMatrix;
#ifdef USE_INSTANCING
  m = m * instanceMatrix;
#endif
  vec3 c = (m * vec4(at, 1.0)).xyz;
  float r0 = hash(c, card), r1 = hash(c, card + 7.0), r2 = hash(c, card + 13.0), r3 = hash(c, card + 29.0);
  float sy = uSize.y * (1.0 - uRandY * 0.01 * r3);
  vec2 d = cameraPosition.xz - c.xz;
  d = length(d) > 1e-4 ? normalize(d) : vec2(0.0, 1.0);
  vec3 side = vec3(d.y, 0.0, -d.x);                           // (turned about Y to face the camera)
  vec3 w = c + side * own.x * uSize.x + vec3(0.0, (own.y + 0.5) * sy, 0.0);   // (stood on the floor)
  float age = uClock, v = uv.y, u = r0 > 0.5 ? uv.x : 1.0 - uv.x;
  vFire = vec2(u, 0.16 * sy * v - 0.08 + 0.023 * age - (2.0 * fr(r1 * 222.222) - 1.0) + 0.5);
  vDist = vec2(1.5 - 2.0 * fr(r0 * 444.444), 0.05 * sy * v + 0.005 * age + fr(r1 * 333.333));
  vNoise = vec2(u * 0.5 + 1.25 - 2.0 * fr(r0 * 555.555), 0.245 * sy * v - 0.1225 + 0.025 * age - 2.0 * fr(r1 * 444.444) + 1.14);
  vV = v;
  vRise = (w.y - c.y) / (r2 * 0.15 + 0.35);
  vDist2 = distance(w, cameraPosition);
  vSeed = r2;
#ifdef USE_INSTANCING_COLOR
  vOn = instanceColor.r;      // (1, or DIM for a segment that starts Off: shineFlames)
#else
  vOn = 1.0;
#endif
  vec4 mvPosition = viewMatrix * vec4(w, 1.0);
  gl_Position = projectionMatrix * mvPosition;
  #include <fog_vertex>
}`;

// the game's fire ramp (FirePillar's colour curve, read from the program and the effect file: strength 0, .2, .51, .69, .8, .89, .96, 1)
const FRAG = /* glsl */`
uniform sampler2D uFire, uDistort, uNoise;
uniform float uSigned;
in vec2 vFire, vDist, vNoise;
in float vV, vRise, vDist2, vSeed, vOn;
#include <fog_pars_fragment>
vec3 ramp(float t) {
  const float X[8] = float[8](0.0, 0.2, 0.51, 0.69, 0.8, 0.89, 0.96, 1.0);
  const vec3 C[8] = vec3[8](vec3(0.5, 0.075, 0.0), vec3(1.0, 0.15, 0.0), vec3(2.0, 0.334, 0.04), vec3(4.0, 0.668, 0.08),
                            vec3(8.0, 1.905, 0.4), vec3(64.0, 15.238, 3.2), vec3(256.0, 60.954, 12.8), vec3(4096.0, 975.258, 204.8));
  for (int i = 1; i < 8; i++) if (t <= X[i]) return min(mix(C[i - 1], C[i], (t - X[i - 1]) / (X[i] - X[i - 1])), vec3(5.0));
  return vec3(5.0);
}
void main() {
  float v = clamp(vV, 0.0, 1.0), top = 1.0 - v;     // (v: 1 at the card's foot, 0 at its top)
  float bend = texture(uDistort, vDist).r;
  bend = uSigned > 0.5 ? (bend * 255.0 - 128.0) / 127.0 : bend * 2.0 - 1.0;
  float fire = texture(uFire, vec2(vFire.x + bend * top * 0.1, vFire.y)).r;
  float noise = texture(uNoise, vNoise).r;
  float tips = clamp((v * 1.6 - 0.35 + noise) * 2.0 - 0.6, 0.0, 1.0);   // (the noise eats the flame from the top down)
  float a = fire * tips * 0.9 * clamp(vDist2 * 0.5 - 0.5, 0.0, 1.0);
  float rise = clamp(vRise, 0.0, 1.0);
  float shown = clamp(a * rise * rise * (3.0 - 2.0 * rise), 0.0, 1.0) * vOn;
  if (shown <= 0.002) discard;
  float strength = clamp((vSeed * 0.1 + 0.9) * pow(a, 0.9) * (0.55 + 0.35 * v), 0.0, 1.0);
  gl_FragColor = vec4(ramp(strength), shown);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
  #include <fog_fragment>
}`;

const mats = new Map();
export function flameMaterial(tex) {
  if (mats.has(tex)) return mats.get(tex);
  const [, p, line, cards, turn, size, randY, points] = tex.split(":");
  const [fire, distort, noise] = (p || "").split(",");
  const num = (v, d) => (Number.isFinite(Number(v)) && v !== "" ? Number(v) : d);
  const sz = (size || "").split(",").map((v) => num(v, 1));
  const u = {
    uClock: clock, uLine: { value: num(line, 0) }, uCards: { value: Math.max(1, num(cards, 1)) }, uTurn: { value: num(turn, 0) * Math.PI / 180 },
    uSize: { value: new THREE.Vector3(sz[0] ?? 1, sz[1] ?? 1, sz[2] ?? 1) }, uRandY: { value: num(randY, 0) }, uPoints: { value: Math.max(1, num(points, 1)) },
    uFire: { value: blank }, uDistort: { value: blank }, uNoise: { value: blank }, uSigned: { value: 0 },
  };
  const m = new THREE.ShaderMaterial({ uniforms: THREE.UniformsUtils.merge([THREE.UniformsLib.fog, {}]), vertexShader: VERT, fragmentShader: FRAG,
    transparent: true, depthWrite: false, side: THREE.DoubleSide, fog: true });
  Object.assign(m.uniforms, u);   // (after the merge: uClock stays the one shared object)
  m.userData.flame = true;
  for (const [name, slot] of [[fire, "uFire"], [distort, "uDistort"], [noise, "uNoise"]]) {
    if (!name) continue;
    picture(name).then((r) => {
      if (!r) return;
      m.uniforms[slot].value = r.t;
      if (slot === "uDistort") m.uniforms.uSigned.value = r.snorm ? 1 : 0;
    });
  }
  mats.set(tex, m);
  return m;
}

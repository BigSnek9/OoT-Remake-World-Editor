// The game's sky and light (server.py /api/env, oot/env.py; FINDINGS.md "Sky and light").
// An area names palettes by time of day: the sun's light in lux and its colour temperature, the exposure (EV), white
// balance, haze, and how strongly the sky scatters (Rayleigh and Mie amplifiers). The sky itself is single scattering
// through the game's atmosphere (agl SkyParam: planet and atmosphere radii in km, scattering coefficients per km, scale
// heights). The Game view renders in those physical units into an HDR target; post() applies the exposure, the white
// balance and a filmic curve. Not decoded (yet): the game's exact sky shader, its tone curve, volume fog, clouds,
// stars, and the baked light (Bake/), which carries most indirect light in the game.
import * as THREE from "three";

const GLSL = /* glsl */ `
#ifndef PI
#define PI 3.141592653589793
#endif
uniform vec3 uSunDir, uSunE, uBetaR, uGround, uWB;
uniform float uBetaM, uHR, uHM, uG, uRg, uRt, uCamH, uSunDisk, uExposure;
uniform int uDisplay;
vec2 raySphere(vec3 o, vec3 d, float r) {
  float b = dot(o, d), c = dot(o, o) - r * r, h = b * b - c;
  if (h < 0.0) return vec2(-1.0);
  h = sqrt(h);
  return vec2(-b - h, -b + h);
}
vec2 depthToTop(vec3 p, vec3 d) {   // (Rayleigh, Mie) optical depth from p to the top of the atmosphere along d
  float ds = raySphere(p, d, uRt).y / 6.0;
  vec2 od = vec2(0.0);
  for (int i = 0; i < 6; i++) od += exp(-(length(p + d * ds * (float(i) + 0.5)) - uRg) / vec2(uHR, uHM)) * ds;
  return od;
}
vec3 skyRadiance(vec3 dir) {   // cd/m2 (km units inside)
  vec3 o = vec3(0.0, uRg + uCamH, 0.0);
  float tEnd = raySphere(o, dir, uRt).y;
  vec2 gnd = raySphere(o, dir, uRg);
  bool ground = gnd.x > 0.0;
  if (ground) tEnd = gnd.x;
  float ds = tEnd / 16.0;
  vec3 rs = vec3(0.0), ms = vec3(0.0);
  vec2 odV = vec2(0.0);
  for (int i = 0; i < 16; i++) {
    vec3 p = o + dir * ds * (float(i) + 0.5);
    vec2 dh = exp(-(length(p) - uRg) / vec2(uHR, uHM)) * ds;
    odV += dh * 0.5;
    if (raySphere(p, uSunDir, uRg).x <= 0.0) {   // (not in the planet's shadow)
      vec2 odS = depthToTop(p, uSunDir);
      vec3 att = exp(-(uBetaR * (odV.x + odS.x) + 1.1 * uBetaM * (odV.y + odS.y)));
      rs += dh.x * att;
      ms += dh.y * att;
    }
    odV += dh * 0.5;
  }
  vec3 trans = exp(-(uBetaR * odV.x + 1.1 * uBetaM * odV.y));
  float mu = dot(dir, uSunDir), g = uG, g2 = g * g;
  float pr = 3.0 / (16.0 * PI) * (1.0 + mu * mu);
  float pm = 3.0 / (8.0 * PI) * (1.0 - g2) * (1.0 + mu * mu) / ((2.0 + g2) * pow(max(1e-4, 1.0 + g2 - 2.0 * g * mu), 1.5));
  vec3 L = uSunE * (rs * uBetaR * pr + ms * uBetaM * pm);
  if (ground) L += trans * uSunE * uGround * max(0.0, uSunDir.y) / PI;
  else if (uSunDisk > 0.0 && mu > 0.99998) L += trans * uSunE * uSunDisk;
  return L;
}
vec3 aces(vec3 x) { return clamp(x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
vec3 toDisplay(vec3 L) {
  vec3 c = aces(L * uExposure * uWB);
  return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}`;

const VERT = "varying vec3 vDir; void main() { vDir = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); gl_Position.z = gl_Position.w * 0.99999; }";
const FRAG = `${GLSL}
varying vec3 vDir;
void main() { vec3 L = skyRadiance(normalize(vDir)); gl_FragColor = vec4(uDisplay == 1 ? toDisplay(L) : L, 1.0); }`;

// colour of a black body at T kelvin, linear RGB with luminance 1 (Tanner Helland's fit)
export function kelvin(T) {
  const t = T / 100;
  const r = t <= 66 ? 255 : 329.7 * Math.pow(t - 60, -0.1332);
  const g = t <= 66 ? 99.47 * Math.log(t) - 161.12 : 288.12 * Math.pow(t - 60, -0.0755);
  const b = t >= 66 ? 255 : t <= 19 ? 0 : 138.52 * Math.log(t - 10) - 305.04;
  const c = [r, g, b].map((v) => Math.pow(Math.min(255, Math.max(0, v)) / 255, 2.2));
  const y = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  return new THREE.Vector3(c[0] / y, c[1] / y, c[2] / y);
}
const rgb = (c, d = [1, 1, 1]) => (c ? new THREE.Vector3(c.R, c.G, c.B) : new THREE.Vector3(...d));
const hermite = (t) => t * t * (3 - 2 * t);

function lerpPalette(a, b, t) {   // numbers and colours blend; anything else is b's
  const out = {};
  for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) {
    const x = a[k], y = b[k];
    if (typeof x === "number" && typeof y === "number") out[k] = x + (y - x) * t;
    else if (x && y && typeof x === "object" && typeof y === "object" && "R" in x && "R" in y)
      out[k] = Object.fromEntries("RGBA".split("").map((c) => [c, (x[c] ?? 0) + ((y[c] ?? 0) - (x[c] ?? 0)) * t]));
    else out[k] = y === undefined ? x : y;
  }
  return out;
}

export class GameSky {
  constructor(renderer) {
    this.renderer = renderer;
    this.u = {
      uSunDir: { value: new THREE.Vector3(0, 1, 0) }, uSunE: { value: new THREE.Vector3(1, 1, 1) },
      uBetaR: { value: new THREE.Vector3(0.0041, 0.0113, 0.0284) }, uBetaM: { value: 0.0018 }, uHR: { value: 5 }, uHM: { value: 1 },
      uG: { value: 0.8 }, uRg: { value: 6360 }, uRt: { value: 6420 }, uCamH: { value: 0.1 }, uGround: { value: new THREE.Vector3(0.5, 0.4, 0.3) },
      uSunDisk: { value: 1 }, uExposure: { value: 1 }, uWB: { value: new THREE.Vector3(1, 1, 1) }, uDisplay: { value: 1 },
    };
    const mat = (extra) => new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, fog: false, toneMapped: false,
      uniforms: { ...this.u, ...extra }, vertexShader: VERT, fragmentShader: FRAG });
    this.mesh = new THREE.Mesh(new THREE.SphereGeometry(4000, 64, 32), mat({}));
    this.mesh.renderOrder = -1;
    this.mesh.frustumCulled = false;
    this.capture = new THREE.Scene();   // (for the light it gives: raw radiance, no sun disk)
    this.capture.add(new THREE.Mesh(new THREE.SphereGeometry(50, 64, 32), mat({ uDisplay: { value: 0 }, uSunDisk: { value: 0 } })));
    this.envTex = null;
    this.data = null;
    this.state = null;
  }

  // the set's settings (GET /api/env), or null
  setData(d) { this.data = d; this.envDirty = true; }
  hasTimes() { return !!(this.data && (this.data.bluesky?.entries?.length || this.data.cloudy?.entries?.length)); }

  // the palette at an hour (0-24): each one holds from its hour, blending in from the one before over its BlendTime
  palette(hour, weather) {
    const d = this.data;
    if (!d) return {};
    const tt = (weather === "cloudy" && d.cloudy?.entries?.length ? d.cloudy : d.bluesky);
    if (!tt?.entries?.length) return d.default || {};
    const es = tt.entries.map((e) => ({ ...e, at: e.hour + e.min / 60 })).sort((a, b) => a.at - b.at);
    let k = es.findLastIndex((e) => e.at <= hour);
    if (k < 0) k = es.length - 1;
    const cur = es[k], prev = es[(k - 1 + es.length) % es.length];
    const since = ((hour - cur.at + 24) % 24) * 60;   // game minutes
    const t = cur.blend > 0 ? Math.min(1, since / cur.blend) : 1;
    return t < 1 ? lerpPalette(prev.palette || {}, cur.palette || {}, hermite(t)) : (cur.palette || {});
  }

  // light settings for an hour; also sets the sky's uniforms. Returns what the Game view's lights and post pass need.
  update(hour, weather, camY) {
    const d = this.data || {}, w = d.world || {}, p = this.palette(hour, weather), sky = d.sky || {};
    const tt = (weather === "cloudy" && d.cloudy?.entries?.length ? d.cloudy : d.bluesky) || {};
    const force = tt.IsForceMainLight;   // (a time table's own sun angle counts only when it says so)
    const az = THREE.MathUtils.degToRad(force ? tt.MainLight_Azimuth : w.MainLightAzimuth ?? 145);
    const el = THREE.MathUtils.degToRad(force ? tt.MainLight_Elevation : w.MainLightElevation ?? 50);
    // (azimuth: degrees from north, -z, towards east, +x; not confirmed against the game)
    const sunDir = new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el)).normalize();
    let sunCol = rgb(p.BgDifColor);
    if (p.BgDifUseTemperature && p.BgDifTemperature) sunCol.multiply(kelvin(p.BgDifTemperature));
    const sunLux = p.BgDifIntensity ?? 0;
    const ev = p.ExposureValue ?? 12;
    const exposure = 1 / (1.2 * Math.pow(2, ev));
    const wb = kelvin(6500).divide(kelvin(p.WhiteBalanceTemperature || 6500));
    const amp = (k, dflt) => (typeof p[k] === "number" ? p[k] : dflt);
    const sc = sky.StaticRayleighScatteringCoeff || { X: 0.00411, Y: 0.011275, Z: 0.028364 };
    const u = this.u;
    u.uSunDir.value.copy(sunDir);
    u.uSunE.value.copy(sunCol).multiplyScalar(sunLux);
    u.uBetaR.value.set(sc.X, sc.Y, sc.Z).multiplyScalar(amp("SkyRParam_rayleigh_amplifier", 1));
    u.uBetaM.value = (sky.StaticMieScatteringCoeff ?? 0.0018) * amp("SkyRParam_mie_amplifier", sky.MieAmplifierRendering ?? 8);
    u.uG.value = Math.min(0.95, amp("SkyRParam_mie_symmetrical", sky.StaticMieSymmetricalProp ?? 0.8));
    u.uHR.value = sky.StaticRayleighBaseHeight ?? 5;
    u.uHM.value = sky.StaticMieBaseHeight ?? 1;
    u.uRg.value = sky.RadiusGround ?? 6360;
    u.uRt.value = sky.RadiusAtmosphere ?? 6420;
    u.uGround.value.copy(rgb(sky.GroundColor, [0.5, 0.4, 0.3]));
    u.uCamH.value = Math.max(0.001, (camY + (sky.AltitudeOffset ?? 0)) / 1000);
    const sunUp = w.IsExistSunMoon !== false && hour >= (w.SunriseHoure ?? 5) && hour < (w.SunsetHoure ?? 19);
    u.uSunDisk.value = sunUp ? 40000 * (sky.RenderSunSize ?? 1) : 0;
    u.uExposure.value = exposure;
    u.uWB.value.copy(wb);
    const key = JSON.stringify([hour, weather, this.data && this.data.worldFile]);
    if (key !== this.state) { this.state = key; this.envDirty = true; }
    return {
      sunDir, sunColor: new THREE.Color(sunCol.x, sunCol.y, sunCol.z), sunLux, exposure, wb, ev,
      hemiTop: new THREE.Color().setRGB(...rgb(p.HemiLightColorTop).toArray()),
      hemiBottom: new THREE.Color().setRGB(...rgb(p.HemiLightColorBottom, [0.25, 0.25, 0.25]).toArray()),
      hemiLux: p.HemiLightIntensity ?? 1,
      fog: { density: p.SfParam_density ?? 1, near: p.SfParam_near ?? 0, atten: p.SfParam_attenuation ?? 1 }, hasSky: this.hasTimes(), palette: p,
    };
  }

  // the sky's light on the scene (an environment map), rebuilt when the hour or area changes
  envMap() {
    if (this.envDirty || !this.envTex) {
      const pm = new THREE.PMREMGenerator(this.renderer);
      const rt = pm.fromScene(this.capture, 0, 0.1, 100);
      pm.dispose();
      if (this.envRT) this.envRT.dispose();   // (the whole target: freeing only its texture left a GPU texture per rebuild)
      else if (this.envTex) this.envTex.dispose();
      this.envRT = rt;
      this.envTex = rt.texture;
      this.envDirty = false;
    }
    return this.envTex;
  }

  // the sky's radiance in one direction, on the CPU (for the haze colour); same model as the shader, fewer steps
  radiance(dir) {
    const u = this.u, out = new THREE.Vector3();
    const Rg = u.uRg.value, Rt = u.uRt.value, HR = u.uHR.value, HM = u.uHM.value, bR = u.uBetaR.value, bM = u.uBetaM.value;
    const sun = u.uSunDir.value;
    const hit = (o, d, r) => { const b = o.dot(d), c = o.dot(o) - r * r, h = b * b - c; return h < 0 ? [-1, -1] : [-b - Math.sqrt(h), -b + Math.sqrt(h)]; };
    const o = new THREE.Vector3(0, Rg + u.uCamH.value, 0);
    const tEnd = hit(o, dir, Rt)[1], n = 12, ds = tEnd / n;
    const rs = new THREE.Vector3(), ms = new THREE.Vector3(), p = new THREE.Vector3(), q = new THREE.Vector3();
    let odR = 0, odM = 0;
    for (let i = 0; i < n; i++) {
      p.copy(o).addScaledVector(dir, ds * (i + 0.5));
      const h = p.length() - Rg, dR = Math.exp(-h / HR) * ds, dM = Math.exp(-h / HM) * ds;
      odR += dR / 2; odM += dM / 2;
      if (hit(p, sun, Rg)[0] <= 0) {
        const ss = hit(p, sun, Rt)[1] / 4;
        let sR = 0, sM = 0;
        for (let j = 0; j < 4; j++) { q.copy(p).addScaledVector(sun, ss * (j + 0.5)); const hh = q.length() - Rg; sR += Math.exp(-hh / HR) * ss; sM += Math.exp(-hh / HM) * ss; }
        const att = (c) => Math.exp(-(c * (odR + sR) + 1.1 * bM * (odM + sM)));
        const a = new THREE.Vector3(att(bR.x), att(bR.y), att(bR.z));
        rs.addScaledVector(a, dR); ms.addScaledVector(a, dM);
      }
      odR += dR / 2; odM += dM / 2;
    }
    const mu = dir.dot(sun), g = u.uG.value, g2 = g * g;
    const pr = 3 / (16 * Math.PI) * (1 + mu * mu);
    const pmie = 3 / (8 * Math.PI) * (1 - g2) * (1 + mu * mu) / ((2 + g2) * Math.pow(Math.max(1e-4, 1 + g2 - 2 * g * mu), 1.5));
    out.set(rs.x * bR.x * pr + ms.x * bM * pmie, rs.y * bR.y * pr + ms.y * bM * pmie, rs.z * bR.z * pr + ms.z * bM * pmie);
    return out.multiply(u.uSunE.value);
  }

  // scattering per metre at the camera (Rayleigh at blue-green, plus Mie): the haze's base density
  hazePerMetre() {
    const u = this.u, h = u.uCamH.value;
    return (u.uBetaR.value.y * Math.exp(-h / u.uHR.value) + 1.1 * u.uBetaM.value * Math.exp(-h / u.uHM.value)) / 1000;
  }
}

// the Game view's last step: exposure, white balance, a filmic curve, sRGB
export class Post {
  constructor() {
    this.rt = null;
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
      depthTest: false, depthWrite: false, toneMapped: false,
      uniforms: { tSrc: { value: null }, uExposure: { value: 1 }, uWB: { value: new THREE.Vector3(1, 1, 1) } },
      vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }",
      fragmentShader: `uniform sampler2D tSrc; uniform float uExposure; uniform vec3 uWB; varying vec2 vUv;
vec3 aces(vec3 x) { return clamp(x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
void main() { vec3 c = aces(texture2D(tSrc, vUv).rgb * uExposure * uWB);
  gl_FragColor = vec4(mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)), 1.0); }`,
    }));
    this.quad.frustumCulled = false;
    this.scene = new THREE.Scene();
    this.scene.add(this.quad);
    this.cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  }
  render(renderer, scene, camera, exposure, wb) {
    const s = renderer.getDrawingBufferSize(new THREE.Vector2());
    if (!this.rt || this.rt.width !== s.x || this.rt.height !== s.y) {
      if (this.rt) this.rt.dispose();
      this.rt = new THREE.WebGLRenderTarget(s.x, s.y, { type: THREE.HalfFloatType, samples: 4 });
    }
    renderer.setRenderTarget(this.rt);
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    const u = this.quad.material.uniforms;
    u.tSrc.value = this.rt.texture;
    u.uExposure.value = exposure;
    u.uWB.value.copy(wb);
    renderer.render(this.scene, this.cam);
  }
  dispose() { if (this.rt) this.rt.dispose(); this.rt = null; }
}

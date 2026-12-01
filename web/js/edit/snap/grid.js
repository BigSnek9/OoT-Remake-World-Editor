// The visible grid (tasks\MAKER.md 5): one plane, drawn by a shader, at the working height, centred on the working
// point (the piece being placed or dragged, else the ground under the mouse). Lines are anchored at the world origin,
// so they line up across the whole map; they are antialiased with screen-space derivatives (fwidth) and fade out where
// a cell gets smaller than a few pixels, so they never shimmer or moiré. Every 4th line is thicker. The plane fades
// out radially over the fade range and is fully transparent beyond it: it is only ever as big as 2 × the range.
// When hidden, the mesh is out of the scene and nothing runs.
import * as THREE from "three";

const VERT = `
varying vec3 vW;
void main() {
  vec4 w = modelMatrix * vec4(position, 1.0);
  vW = w.xyz;
  gl_Position = projectionMatrix * viewMatrix * w;
}`;
const FRAG = `
uniform float uStep;
uniform float uFade;
uniform vec3 uCenter;
uniform vec3 uColor;
varying vec3 vW;
float lines(vec2 c, float width) {
  vec2 d = fwidth(c);
  vec2 g = abs(fract(c - 0.5) - 0.5) / max(d, vec2(1e-6));
  float l = 1.0 - min(min(g.x, g.y) / width, 1.0);
  return l * (1.0 - smoothstep(0.2, 0.45, max(d.x, d.y)));   // (cells under ~3 px: the lines fade, no moire)
}
void main() {
  vec2 c = vW.xz / uStep;
  float minor = lines(c, 1.0);
  float major = lines(c * 0.25, 1.6);
  float r = length(vW.xz - uCenter.xz);
  float f = 1.0 - smoothstep(uFade * 0.45, uFade, r);
  float a = max(minor * 0.32, major * 0.7) * f;
  if (a < 0.004) discard;
  gl_FragColor = vec4(uColor, a);
}`;

export function gridLayer(scene) {
  const uniforms = { uStep: { value: 0.5 }, uFade: { value: 12 }, uCenter: { value: new THREE.Vector3() }, uColor: { value: new THREE.Color(0xbfe6ff) } };
  const mat = new THREE.ShaderMaterial({ uniforms, vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthWrite: false,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2, side: THREE.DoubleSide });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2).rotateX(-Math.PI / 2), mat);
  mesh.name = "tool grid";
  mesh.renderOrder = 5;
  mesh.frustumCulled = false;
  let shown = false;
  const layer = {
    mesh,
    get shown() { return shown; },
    show(on) {
      if (on === shown) return;
      shown = on;
      if (on) scene.add(mesh); else scene.remove(mesh);
    },
    // the working point and the settings: the plane follows the point (a little above it, so the ground does not hide it)
    update(point, s) {
      uniforms.uStep.value = s.step;
      uniforms.uFade.value = s.fade;
      if (point) {
        uniforms.uCenter.value.set(point[0], point[1], point[2]);
        mesh.position.set(point[0], point[1] + 0.03, point[2]);
      }
      mesh.scale.set(s.fade * 1.05, 1, s.fade * 1.05);
      mesh.updateMatrixWorld(true);
    },
    dispose() { scene.remove(mesh); mesh.geometry.dispose(); mat.dispose(); },
  };
  return layer;
}

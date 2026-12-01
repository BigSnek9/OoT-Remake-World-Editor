// The editing tools' marks (outlines, link frames and lines, the path, the grid, placing boxes) stay bright in the lit view.
// The lit view (the viewer's: Lighting on, Full quality) renders the scene with the game's light in physical units and then
// multiplies by a tiny exposure (about 0.00005), so an unlit colour of 1.0 came out black. Every unlit material under
// a scene child whose name starts "tool " gets one shared gain uniform, 1 / (exposure × white balance) while that view is on and
// 1 otherwise, applied right after its colour is worked out; such marks are not fogged.
//   installGlow(editor) → dispose()
import * as THREE from "three";
import { sizedGizmo } from "../gizmosize.js";

const GAIN = { value: new THREE.Vector3(1, 1, 1) };
const patched = new WeakSet();
const unlit = (m) => m && (m.isMeshBasicMaterial || m.isLineBasicMaterial || m.isPointsMaterial || m.isSpriteMaterial);

function patch(m) {
  if (patched.has(m) || !unlit(m)) return;
  patched.add(m);
  const prev = m.onBeforeCompile;
  m.fog = false;
  m.onBeforeCompile = (sh, r) => {
    if (prev) prev.call(m, sh, r);
    sh.uniforms.uLaneCGain = GAIN;
    sh.fragmentShader = "uniform vec3 uLaneCGain;\n" + sh.fragmentShader.replace("#include <opaque_fragment>", "#include <opaque_fragment>\n\tgl_FragColor.rgb *= uLaneCGain;");
  };
  const key = m.customProgramCacheKey;
  m.customProgramCacheKey = () => (key ? key.call(m) : "") + "|laneCGain";
  m.needsUpdate = true;
}

// the editing tools' arrows and rings (a TransformControls; MAKER 16): named so they get the gain above, and in clear colours,
// red / green / blue axes (blue a little lighter, readable on dark ground), yellow while hovered or dragged (three's own)
const CLEAR = { 0xff0000: 0xff4040, 0x00ff00: 0x40e040, 0x0000ff: 0x4080ff };
export function brightGizmo(gizmo, name = "tool arrows") {
  gizmo.name = name;
  sizedGizmo(gizmo);      // (drawn at the user's Gizmo size: gizmosize.js)
  gizmo.traverse((o) => {
    for (const m of [].concat(o.material || [])) {
      const to = m && m.color && CLEAR[m.color.getHex()];
      if (to !== undefined) { m.color.setHex(to); if (m._color) m._color.setHex(to); }
    }
  });
  return gizmo;
}

// marks the materials of the scene's children named "tool …" (new ones too: looked for a few times a second) and keeps the gain
export function installGlow(editor, { every = 200 } = {}) {
  let st = null;   // (the viewer's state module: the look, the quality and the light's exposure; read only)
  import("../state.js").then((m) => { st = m; }).catch(() => {});
  function tick() {
    const three = editor.scene && editor.scene.three;
    if (!three || !three.scene) return;
    for (const o of three.scene.children) {
      if (!/^tool /.test(o.name || "")) continue;
      o.traverse((x) => { for (const m of [].concat(x.material || [])) patch(m); });
    }
    const L = st && st.ENV && st.ENV.light, on = st && st.S && st.S.look === "game" && st.S.quality === "full" && L && L.exposure > 0;
    if (!on) { GAIN.value.set(1, 1, 1); return; }
    const wb = L.wb || { x: 1, y: 1, z: 1 };
    GAIN.value.set(1 / (L.exposure * (wb.x || 1)), 1 / (L.exposure * (wb.y || 1)), 1 / (L.exposure * (wb.z || 1)));
  }
  tick();
  const id = setInterval(tick, every);
  return { tick, gain: GAIN, dispose: () => clearInterval(id) };
}

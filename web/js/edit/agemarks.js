// Link's age in the 3D view (a design decision, 2026-11-15): a small dot floats over each piece whose age the map does not already
// say (age.js ageMark: a piece shown by the game's age flag, one in both ages' maps): green Child, red Adult, half and half for both. Hidden pieces
// (the eye, the state lens) have none.
//   installAgeMarks(editor, changes, {scene}) → {group, paint, dispose}
import * as THREE from "three";
import { ageMark } from "./age.js";
import { shownInState, eyeHidden } from "../state.js";

const COLOR = { Child: ["#46C487"], Adult: ["#E5605A"], Both: ["#46C487", "#E5605A"] };
function dotTexture(cols) {
  const c = document.createElement("canvas");
  c.width = c.height = 32;
  const g = c.getContext("2d");
  if (g) {
    const half = cols.length > 1;
    g.fillStyle = cols[0]; g.beginPath(); g.arc(16, 16, 12, half ? Math.PI / 2 : 0, half ? Math.PI * 1.5 : Math.PI * 2); g.fill();
    if (half) { g.fillStyle = cols[1]; g.beginPath(); g.arc(16, 16, 12, -Math.PI / 2, Math.PI / 2); g.fill(); }
    g.lineWidth = 2.5; g.strokeStyle = "rgba(0,0,0,.65)"; g.beginPath(); g.arc(16, 16, 12, 0, Math.PI * 2); g.stroke();
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export function installAgeMarks(editor, changes, { scene } = {}) {
  const group = new THREE.Group();
  group.name = "tool age marks";   // (named "tool …": glow.js keeps it bright in the lit view)
  if (scene) scene.add(group);
  const mats = {};
  const mat = (age) => mats[age] || (mats[age] = new THREE.SpriteMaterial({ map: dotTexture(COLOR[age]), depthTest: false, transparent: true, sizeAttenuation: false }));
  // (over the piece: the top of its box, scaled, a little above)
  const top = (a) => {
    const b = editor.scene && editor.scene.boundsOf ? editor.scene.boundsOf(a.type) : null, s = a.s || [1, 1, 1];
    return a.p[1] + (b ? b[1][1] * s[1] : 1) + 0.25;
  };
  function paint() {
    const want = [];
    for (const a of editor.objects && editor.objects.all ? editor.objects.all() : []) {
      if (!a || !Array.isArray(a.p)) continue;
      const age = ageMark(a);
      if (age && shownInState(a) && !eyeHidden(a)) want.push([a, age]);
    }
    while (group.children.length > want.length) group.children.pop();
    while (group.children.length < want.length) { const s = new THREE.Sprite(mat("Both")); s.scale.set(0.022, 0.022, 1); s.renderOrder = 997; s.raycast = () => {}; group.add(s); }   // (never in the way of a click or a ray)
    want.forEach(([a, age], i) => { const s = group.children[i]; s.material = mat(age); s.position.set(a.p[0], top(a), a.p[2]); s.userData.hash = a.hash; s.userData.age = age; });
  }
  const offs = [];
  if (changes && changes.on) offs.push(changes.on("changes:updated", () => paint()));
  // (not "object:changed": the viewer sends one per piece and then "objects:changed" for them all, in the same call (shell.js upsert, remove), and
  // each paint walks every piece of the area: 2 ms in Hyrule Field, so a paste or an undo of thirty pieces painted thirty-two times)
  if (editor.on) for (const ev of ["objects:changed", "layout:loaded", "lens:changed", "models:loaded"]) offs.push(editor.on(ev, () => paint()));
  paint();
  return {
    group, paint,
    dispose() { for (const f of offs) if (typeof f === "function") f(); group.removeFromParent(); for (const m of Object.values(mats)) { m.map.dispose(); m.dispose(); } },
  };
}

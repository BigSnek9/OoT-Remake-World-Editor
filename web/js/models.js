// The real shapes of an area's types (server.py models()): one merged geometry per type, in S.geo.
import * as THREE from "three";
import { S, emit } from "./state.js";
import { api, fetchBig } from "./api.js";
import { BAKE_SLOTS } from "./lighting.js";
import { draw } from "./scene.js";
import { part, readCounting, knownSize, rememberSize, breathe } from "./loader.js";

export function disposeModels() {
  for (const g of S.geo.values()) g.dispose();
  S.geo = new Map();
}

// The Keese's element (MAKER.md 16): Keese, Fire Keese and Ice Keese are one model, coloured by the game at run time
// (its "Erement_Change" texture swap; which picture each type gets is not in the files). Fire Keese wear the model's own
// fiery body texture (Alb.1), Ice Keese its frosty one (Alb.2): chosen by what the pictures show. (The flame around a
// Fire Keese is an effect, not part of the model: not drawn.)
const ELEMENT = [[/^Enemy_Keese_Fire/, "Mt_Body_Enemy_Keese_Alb.0", "Mt_Body_Enemy_Keese_Alb.1"],
  [/^Enemy_Keese_Ice/, "Mt_Body_Enemy_Keese_Alb.0", "Mt_Body_Enemy_Keese_Alb.2"]];
const elementTex = (t, tex) => { for (const [re, a, b] of ELEMENT) if (tex === a && re.test(t)) return b; return tex; };

// the server's binary: u32 header length, JSON {shapes: {type: [shape]}, packed: [types]}, then the arrays
// byMaterial: a group per game material too, not only per picture pair (the Model Viewer's Game shaders run each material's own program on
// its own triangles: a Gerudo guard's cloth, metal and see-through parts share one picture, and drawn as one group with the metal's program
// her clothes vanished, 2026-11-18). Off for the level: there fewer groups are fewer draws.
export function parseModels(buf, { byMaterial = false } = {}) {
  const n = new DataView(buf).getUint32(0, true);
  const { shapes: index, packed } = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  const base = 4 + n, out = new Map();
  for (const [t, unsorted] of Object.entries(index)) {
    for (const s of unsorted) s.tex = elementTex(t, s.tex);
    const key = byMaterial ? (s) => s.tex + "|" + (s.nmap || "") + "|" + s.m : (s) => s.tex + "|" + (s.nmap || "");
    const shapes = [...unsorted].sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));   // (a group per texture pair)
    let nv = 0, ni = 0;
    for (const s of shapes) { nv += s.v; ni += s.n; }
    const pos = new Float32Array(nv * 3), nrm = new Int8Array(nv * 3), uv = new Float32Array(nv * 2), idx = new Uint32Array(ni);
    // (baked light: the "bake" coordinates, and per vertex which of the instance's lightmap patches it uses: a slot per
    // model material that has them, at most BAKE_SLOTS; -1 none)
    const slots = [...new Set(shapes.filter((s) => s.bk !== undefined).map((s) => s.m))].slice(0, BAKE_SLOTS);
    const bkuv = slots.length ? new Float32Array(nv * 2) : null, bkm = slots.length ? new Float32Array(nv).fill(-1) : null;
    const g = new THREE.BufferGeometry();
    const mats = [];   // {tex, nmap} per group
    const order = [];   // [the shape's index in the server's list (/api/skin uses it), first vertex, vertices] in draw order
    let vo = 0, io = 0;
    for (const s of shapes) {
      order.push([unsorted.indexOf(s), vo, s.v]);
      pos.set(new Float32Array(buf, base + s.pos, s.v * 3), vo * 3);
      nrm.set(new Int8Array(buf, base + s.nrm, s.v * 3), vo * 3);
      uv.set(new Float32Array(buf, base + s.uv, s.v * 2), vo * 2);
      if (bkuv && s.bk !== undefined && slots.includes(s.m)) {
        bkuv.set(new Float32Array(buf, base + s.bk, s.v * 2), vo * 2);
        bkm.fill(slots.indexOf(s.m), vo, vo + s.v);
      }
      const ii = new Uint32Array(buf, base + s.idx, s.n);
      for (let k = 0; k < s.n; k++) idx[io + k] = ii[k] + vo;
      if (!mats.length || key(mats[mats.length - 1]) !== key(s)) { mats.push({ tex: s.tex, nmap: s.nmap || "", m: s.m, mode: "" }); g.addGroup(io, s.n, mats.length - 1); }
      else g.groups[g.groups.length - 1].count += s.n;
      vo += s.v; io += s.n;
    }
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("normal", new THREE.BufferAttribute(nrm, 3, true));
    g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    if (bkuv) { g.setAttribute("bakeUv", new THREE.BufferAttribute(bkuv, 2)); g.setAttribute("bakeMat", new THREE.BufferAttribute(bkm, 1)); }
    g.userData.bakeSlots = slots;
    g.userData.textures = mats;
    g.userData.order = order;
    g.computeBoundingSphere();
    g.userData.keep = true;
    out.set(t, g);
  }
  return { geos: out, packed: new Set(packed) };
}

// the set's shapes, downloaded (the loading card counts the bytes): started with the layout, so the area being left
// stays on screen until the new one's shapes are here (shell.js load)
export async function fetchModels(area, set, signal) {
  part("models", { step: "get", got: 0, total: knownSize("models", set) });
  const r = await fetchBig(`/api/models?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}`, { signal });
  return readCounting(r, (got) => { if (!signal || !signal.aborted) part("models", { got }); });
}
// pre: fetchModels' promise when it was started earlier
export async function loadModels(area, set, signal, pre = null) {
  S.modelsLoading = true;
  const token = (S.modelsToken = (S.modelsToken || 0) + 1);
  let buf;
  try {
    buf = await (pre || fetchModels(area, set, signal));
  } catch (e) {
    if (token !== S.modelsToken) return;
    S.modelsLoading = false;
    if (e.name !== "AbortError") { console.warn("models", e); emit("load:error", { what: "models", error: e }); part("models", { state: "fail" }); }
    draw();
    return;
  }
  if (token !== S.modelsToken) return;   // (another area was opened meanwhile)
  rememberSize("models", set, buf.byteLength);
  part("models", { step: "build", got: buf.byteLength, total: buf.byteLength });
  await breathe();   // (the card shows Build before the page is busy)
  if (token !== S.modelsToken) return;
  const { geos, packed } = parseModels(buf);
  S.packed = packed;
  disposeModels();
  S.geo = geos;
  S.modelsLoading = false;
  draw();
  emit("models:loaded", { area, set, types: geos.size });
  part("models", { step: "pics" });   // (the shapes' pictures, counted by the card: loader.js)
  applyModes(geos, token);
  // objects added to this area (re-applied by the editing tools before the area's shapes came in) keep their shapes
  const added = [...new Set([...S.objs.values()].filter((a) => !S.orig.has(a.hash) && !geos.has(a.type)).map((a) => a.type))];
  if (added.length) ensureModels(added).catch(() => {});
}

// Each material's render mode (POST /api/matmodes, the server's route): which textures are cut where their alpha is low.
// Asked after the shapes are drawn, so a slow first read never holds the area back; the area is redrawn once it is in.
export async function materialModes(types) {
  if (!types.length) return {};
  try { return await api.post("/api/matmodes", { types }); } catch (e) { return {}; }
}
export function setModes(geos, modes) {
  let changed = false;
  for (const [t, g] of geos) {
    const m = modes[t];
    if (!m) continue;
    for (const x of g.userData.textures) { const v = m[x.m] || ""; if (x.mode !== v) { x.mode = v; changed = true; } }
  }
  return changed;
}
async function applyModes(geos, token) {
  const modes = await materialModes([...geos.keys()]);
  if (token !== S.modelsToken || S.geo !== geos) return;
  if (setModes(geos, modes)) draw();
}

// shapes for types not in the layout (added objects): GET /api/models?types=a,b (the server); merged into S.geo
// (a solid clone, <base>_MkS, written by the build for kit pieces marked solid: recipe, draws as its base type)
export const baseType = (t) => (t.endsWith("_MkS") ? t.slice(0, -4) : t);
export async function ensureModels(types) {
  const need = [...new Set(types)].filter((t) => !S.geo.has(t));
  if (!need.length) return [];
  const area = S.area, set = S.set;
  const ask = [...new Set(need.map(baseType))];
  const r = await fetchBig(`/api/models?area=${encodeURIComponent(area)}&set=${encodeURIComponent(set)}&types=${encodeURIComponent(ask.join(","))}`);
  if (!r.ok || S.area !== area || S.set !== set) return [];
  const { geos, packed } = parseModels(await r.arrayBuffer());
  setModes(geos, await materialModes([...geos.keys()]));
  if (S.area !== area || S.set !== set) { for (const g of geos.values()) g.dispose(); return []; }
  for (const t of need) if (t !== baseType(t) && geos.has(baseType(t)) && !geos.has(t)) geos.set(t, geos.get(baseType(t)).clone());
  const got = [];
  for (const [t, g] of geos) { if (S.geo.has(t)) g.dispose(); else { S.geo.set(t, g); got.push(t); } }
  for (const t of packed) (S.packed || (S.packed = new Set())).add(t);
  if (got.length) draw();
  return got;
}

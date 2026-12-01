// What a chest holds, in the view (MAKER.md 26): a small round badge with the item's icon floats over each
// chest (Obj_TBox_*), from its `Drop__DropActor` (the game's own key: an edited chest shows what it gives now; undo / redo
// carry it, the store's objects:changed repaints). The icon is the item table's own (the server's GET /api/items: `icon`, a
// URL or a UI/Tex/Icon stem); until the table names one, only an item whose value is itself an icon's name has one
// (Obj_Rupee_Green, Item_Hammer...: the same name, not a guess). No icon known: no badge (a TBox_Rupee_Red chest shows
// none until the table says). Overlays: never in the game look's shadows or post; they fade out 30 to 50 m away, and the
// selected chest's always shows. The picture comes from GET /api/icon (oot/routes_b.py).
//   initContents() once; tickContents() each frame (main.js); badgeOf(hash) → the badge sprite or null (tests);
//   iconUrl(value, size?) → the item's icon URL or null (from the item table, else the same-name icon)
import * as THREE from "three";
import { S, on, shownObject } from "./state.js";
import { scene, camera, asOverlay } from "./core.js";
import { actorMatrix, drawMode } from "./scene.js";
import { roomOf, inRoom } from "./lens.js";
import { api } from "./api.js";

const CHEST = /^Obj_TBox_/i;
const KEY = "Drop__DropActor";
const PX = 128;                 // badge texture size
const NEAR = 30, FAR = 50;      // m: shown whole up to NEAR, gone at FAR
const MIN = 0.7, ANG = 0.05;   // world size: at least MIN m, else ANG x distance (a steady size on screen far off)
const live = new Map();         // hash -> {key, sprite}
let root = null, want = new Set();
let table = null, names = null, asked = false;   // item value -> its icon (A's table), and every icon stem

const STEM = /^[A-Za-z0-9_]{1,80}$/;
const urlOf = (stem, size = 64) => `/api/icon?name=${encodeURIComponent(stem)}&size=${size}`;
// the item's icon URL, or null when none is known yet
export function iconUrl(v, size = 64) {
  if (typeof v !== "string" || !v) return null;
  const own = table && table.get(v);
  if (own) return STEM.test(own) ? urlOf(own, size) : own;
  return names && names.has(v) ? urlOf(v, size) : null;
}
// (asked once, when the first chest shows; a failed answer is asked again on the next change)
function ask() {
  if (asked) return;
  asked = true;
  Promise.all([api.get("/api/items").catch(() => null), api.get("/api/icons").catch(() => null)]).then(([it, ic]) => {
    const list = Array.isArray(it) ? it : it && Array.isArray(it.items) ? it.items : [];
    table = new Map(list.filter((i) => i && typeof i.icon === "string" && i.icon).map((i) => [i.value || i.id, i.icon]));
    names = new Set(ic && Array.isArray(ic.names) ? ic.names : []);
    if (!it || !ic) asked = false;
    for (const h of [...live.keys()]) drop(h);
  });
}

// the badge picture: a dark disc with a light rim, the icon inside (made once per URL)
const tex = new Map();   // url -> THREE.CanvasTexture
function badgeTexture(url) {
  if (tex.has(url)) return tex.get(url);
  const cv = document.createElement("canvas");
  cv.width = cv.height = PX;
  const g = cv.getContext("2d");
  const disc = () => {
    g.clearRect(0, 0, PX, PX);
    g.beginPath(); g.arc(PX / 2, PX / 2, PX / 2 - 4, 0, Math.PI * 2);
    g.fillStyle = "rgba(18, 20, 26, 0.78)"; g.fill();
    g.lineWidth = 4; g.strokeStyle = "rgba(255, 236, 190, 0.9)"; g.stroke();
  };
  disc();
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace;
  const img = new Image();
  img.onload = () => { disc(); const m = PX * 0.17; g.drawImage(img, m, m, PX - 2 * m, PX - 2 * m); t.needsUpdate = true; };
  img.src = url;
  tex.set(url, t);
  return t;
}

const dynOf = (a) => (a && ((a.raw && a.raw.Dynamic) || a.dynamic)) || {};
// the world point over the chest's top (its model box, else a metre over its origin)
function topOf(a) {
  const b = S.data && S.data.bounds[a.type];
  const p = b ? new THREE.Vector3((b[0][0] + b[1][0]) / 2, b[1][1], (b[0][2] + b[1][2]) / 2) : new THREE.Vector3(0, 1, 0);
  return p.applyMatrix4(actorMatrix(a));
}
function drop(h) { const g = live.get(h); if (g) { g.sprite.material.dispose(); g.sprite.removeFromParent(); live.delete(h); } }

// which objects are chests (asked again when objects change or an area loads)
function index() {
  want = new Set();
  for (const a of S.objs.values()) if (CHEST.test(a.type || "")) want.add(a.hash);
  for (const h of [...live.keys()]) if (!want.has(h)) drop(h);
  if (want.size) ask();
}
const v = new THREE.Vector3();
export function tickContents() {
  if (!root || !want.size) return;
  const cam = camera.getWorldPosition(new THREE.Vector3());
  for (const h of want) {
    const base = S.objs.get(h);
    const a = base && shownObject(base);   // (a drag's preview position too)
    const sel = !!a && S.selection.includes(h);
    const url = a && iconUrl(dynOf(a)[KEY]);
    const shown = url && S.data && drawMode(a) && (sel || roomOf(a) === null || inRoom(a));
    if (!shown) { drop(h); continue; }
    const p = topOf(a);
    const d = v.copy(p).sub(cam).length();
    const fade = sel ? 1 : Math.max(0, Math.min(1, (FAR - d) / (FAR - NEAR)));
    let g = live.get(h);
    if (g && g.key !== url) { drop(h); g = null; }
    if (!g) {
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: badgeTexture(url), transparent: true, depthWrite: false, fog: false }));
      sprite.name = "contents:" + h;
      sprite.center.set(0.5, 0);
      sprite.renderOrder = 4;
      asOverlay(sprite);
      root.add(sprite);
      g = { key: url, sprite };
      live.set(h, g);
    }
    const s = Math.max(MIN, d * ANG) * (sel ? 1.25 : 1);
    g.sprite.position.set(p.x, p.y + 0.2, p.z);
    g.sprite.scale.set(s, s, 1);
    g.sprite.material.opacity = fade;
    g.sprite.visible = fade > 0.01;
  }
}
export function initContents() {
  if (root) return;
  root = new THREE.Group();
  root.name = "contents";
  scene.add(root);
  on("objects:changed", index);
  on("layout:loaded", () => { for (const h of [...live.keys()]) drop(h); index(); });
  index();
}
export const badgeOf = (h) => { const g = live.get(h); return g ? g.sprite : null; };

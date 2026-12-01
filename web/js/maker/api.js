// editor.maker: the Maker's shared state and the hand-off between the Toolbox and the editing tools' placing.
// Exact contract in web\js\README.md ("editor.maker"). Created when editor.js loads, so the editing tools' install() can use it.
import { local, emit } from "../state.js";
import { api } from "../api.js";

export const GRID_STEPS = [0.25, 0.5, 1, 2, 4];
// (turnStep (a design decision, 2026-11-15: one fixed turn was too many degrees): how far Q / E and Alt+wheel turn a piece that is held, being placed
// or selected. 0 = each piece's own step (45 or 90 by its kit entry, 45 for a held one): the way it was. The Grid snap menu's "Turn step")
export const TURN_STEPS = [0, 5, 10, 15, 30, 45, 90];
export const DEFAULTS = Object.freeze({ magnets: false, gridSnap: false, gridVisible: true, gridStep: 0.5, vStep: 0.25, gridFade: 12, turn: 90, turnStep: 0 });
const KEY = "maker.settings";

function clean(s) {
  const o = { ...DEFAULTS };
  for (const k of ["magnets", "gridSnap", "gridVisible"]) if (typeof s[k] === "boolean") o[k] = s[k];
  if (GRID_STEPS.includes(Number(s.gridStep))) o.gridStep = Number(s.gridStep);
  if (Number(s.vStep) > 0 && Number(s.vStep) <= 4) o.vStep = Number(s.vStep);
  if (Number.isFinite(Number(s.gridFade))) o.gridFade = Math.max(4, Math.min(40, Number(s.gridFade)));
  if ([15, 30, 45, 90].includes(Number(s.turn))) o.turn = Number(s.turn);
  if (TURN_STEPS.includes(Number(s.turnStep))) o.turnStep = Number(s.turnStep);
  return Object.freeze(o);
}
let settings = clean(local.get(KEY, {}));

// A piece's magnets in its local space (metres, Y up): its own, or base / top / four faces from its size
// (size [x, y, z] with y the height; pivot "bottom" puts the origin on the base, else at the centre).
export function magnetsOf(piece) {
  if (piece && Array.isArray(piece.magnets) && piece.magnets.length) return piece.magnets;
  const [w, h, d] = (piece && Array.isArray(piece.size) && piece.size.length === 3) ? piece.size.map(Number) : [1, 1, 1];
  const bottom = !piece || piece.pivot !== "center";
  const y0 = bottom ? 0 : -h / 2, y1 = bottom ? h : h / 2, ym = (y0 + y1) / 2;
  return [
    { p: [0, y0, 0], n: [0, -1, 0], kind: "base" }, { p: [0, y1, 0], n: [0, 1, 0], kind: "top" },
    { p: [w / 2, ym, 0], n: [1, 0, 0], kind: "face" }, { p: [-w / 2, ym, 0], n: [-1, 0, 0], kind: "face" },
    { p: [0, ym, d / 2], n: [0, 0, 1], kind: "face" }, { p: [0, ym, -d / 2], n: [0, 0, -1], kind: "face" },
  ];
}

// the honesty marks a tile shows as tiny badges, each with a one-line tip: works in the game / not tried yet, not solid /
// might not be solid (several can apply)
const PROOF_MARK = false;
export function marksOf(piece) {
  const m = [];
  // (one badge for collision, like the moon, and the card says in a line whether it may not be solid, lacks
  // its collision file, or is not solid on all surfaces: a design decision, 2026-11-18. oot/collision.py checks each piece's collision against its model from the
  // game's files: `collide` is its one line, and a piece solid all over has none. Not asked of creatures, pick-ups or the Logic tab's boxes)
  if (piece.collide) m.push({ cls: "solid", text: String(piece.collide).replace(/\.$/, ""), note: piece.collide });
  // (MAKER 30 B2: experimental is the flask; works-in-the-game has no mark of its own: no mark means it works)
  // (OFF, a design decision, 2026-11-13: few pieces have been tried in the game, so no talk of it: no flask on a tile; see PROOF_TALK in toolbox.js)
  if (PROOF_MARK && piece.proven !== "game") m.push({ cls: "untested", text: "Untested" });
  // (the bosses keep a subtle untested mark: a design decision, 2026-11-14. A boss or mini-boss is made
  // for its own room: one tried in testing says what it did there (the kit's `quirk`), one not tried yet says so)
  // (a mark on every object that won't light properly indoors: a design decision, 2026-11-15. oot/lit.py reads it from the piece's model: its
  // light comes from the game's baked light, made for the game's own places. The tile is drawn as its chosen skin, so the skin's own answer counts when it has one)
  if (darkIndoors(piece)) m.push({ cls: "dark", text: DARK_INDOORS, note: "May look dark indoors." });
  // (a badge, like the moon, on every ready-made group of pieces, as which ones can be separated was not obvious:
  // a design decision, 2026-11-18): a piece with `parts` is placed as several, and Break apart separates them)
  const n = Array.isArray(piece.parts) ? piece.parts.length : 0;
  if (n) m.push({ cls: "group", text: `Group of ${n + 1} objects`, note: `A group of ${n + 1} objects. Break apart separates them once placed.` });
  if (piece.quirk) m.push({ cls: "quirk", text: piece.quirk, note: piece.quirk });
  else if ((piece.kind === "boss" || piece.kind === "miniboss") && piece.proven !== "game") m.push({ cls: "untried", text: "Not tried outside its room", note: "Made for its own room: not yet tried anywhere else." });
  return m;
}

export const DARK_INDOORS = "May look dark indoors";
export function darkIndoors(piece) {
  if (!piece) return false;
  const sk = skinOf(piece);
  return sk && sk.value ? !!sk.value.darkIndoors : !!piece.darkIndoors;
}

// ---- one piece per thing, with options (MAKER.md 25) ----
// A kit piece may carry the server's `options`: [{key, label, explain, default, values: [{value, label, explain, type?}]}].
// Its skin is the first option whose values name a game actor (`type`): Keese Normal / Fire / Ice, a Bubble's colours,
// a Floor Switch's looks. The bar shows one tile per piece, drawn as the skin chosen last (per browser), else the
// option's default; the placer places that type (typeOf), so the placed model is that skin too.
export function skinOption(piece) {
  const o = piece && Array.isArray(piece.options) ? piece.options : [];
  return o.find((x) => x && Array.isArray(x.values) && x.values.some((v) => v && typeof v.type === "string" && v.type)) || null;
}
const SKINS = "maker.skins";
let skins = local.get(SKINS, {}) || {};
// the chosen value of a piece's skin option ({option, value} or null)
export function skinOf(piece) {
  const opt = skinOption(piece);
  if (!opt) return null;
  const want = Object.prototype.hasOwnProperty.call(skins, piece.id) ? skins[piece.id] : opt.default;
  const value = opt.values.find((v) => v && v.value === want && v.type) || opt.values.find((v) => v && v.value === opt.default && v.type)
    || opt.values.find((v) => v && v.type);
  return { option: opt, value };
}
// the game actor a piece is drawn and placed as: its chosen skin's, else its own type
export const typeOf = (piece) => { const s = skinOf(piece); return (s && s.value && s.value.type) || (piece && piece.type) || null; };

let kit = null, kitLoad = null, kitRawLoad = null, placer = null, held = null, thumbFn = null, spinFn = null;

// Seen working in the game in testing (tasks/TODO.md "Proven in your game", the signal-layer levels of 2026-11-13) while
// the server's kit still marks them "files" or "no": shown as proven (no Experimental flask) until the kit says so itself.
// It only ever raises a mark to "game", never lowers one. type -> what was seen.
export const SEEN_IN_GAME = Object.freeze({
  Obj_StepSwitch_A_01: "Tried in the game: stepping on it opened a gate, and it stayed pressed after you left.",
  Obj_EyeSwitch_A_02: "Tried in the game: shooting it opened a gate.",
  Obj_FireWallPlane_A_08: "Tried in the game: beating the enemies put the fire wall out.",
});
export const seenInGame = (p) => (p.proven !== "game" && SEEN_IN_GAME[p.type] ? { proven: "game", provenNote: SEEN_IN_GAME[p.type] } : null);
function prepare(k, sample) {
  const pieces = (Array.isArray(k && k.pieces) ? k.pieces : []).filter((p) => p && p.id && p.type)
    .map((p) => Object.freeze({ ...p, ...seenInGame(p), dynamic: p.dynamic || {}, grid: Number(p.grid) || 0.5, turn: Number(p.turn) || 90, magnets: magnetsOf(p) }));
  return Object.freeze({ version: k && k.version, themes: (k && k.themes) || {}, sections: Array.isArray(k && k.sections) ? k.sections : null, categories: Array.isArray(k && k.categories) ? k.categories : [...new Set(pieces.map((p) => p.category))],
    // (MAKER 36, commit 539d476: the Toolbox's seven tabs and the enemy groups)
    tabs: Array.isArray(k && k.tabs) ? k.tabs : null, enemyGroups: Array.isArray(k && k.enemyGroups) ? k.enemyGroups : null, sceneGroups: Array.isArray(k && k.sceneGroups) ? k.sceneGroups : null,      // (the Game Scene's areas, oot/kit.py with_scene)
    pieces, sample: !!sample, byId: new Map(pieces.map((p) => [p.id, p])) });
}

// (until the server serves /api/kit: a small built-in sample, every piece marked untested and of unknown solidity)
const SAMPLE = { version: 0, categories: ["Treasure", "Props", "Doors", "Enemies", "Nature"], pieces: [
  { id: "chest_small", type: "Obj_TBox_A_01", name: "Chest", category: "Treasure", dynamic: { Drop__DropActor: "TBox_Rupee_Blue" }, size: [0.74, 0.66, 0.65] },
  { id: "pot", type: "Obj_Pot_A_01", name: "Pot", category: "Props", dynamic: { Drop__DropActor: "Obj_Rupee_Green" }, size: [0.67, 0.61, 0.67] },
  { id: "sign", type: "Obj_SignBoard_A_01", name: "Sign", category: "Props", size: [1, 1.4, 0.3] },
  { id: "rock_lift", type: "Obj_LiftRock_A_01", name: "Liftable rock", category: "Props", size: [0.8, 0.6, 0.8] },
  { id: "rupee_green", type: "Obj_Rupee_Green", name: "Green Rupee", category: "Treasure", size: [0.3, 0.5, 0.3], solid: "no" },
  { id: "door", type: "Obj_Kokiri_Door_A_02", name: "Door", category: "Doors", size: [1.4, 2.4, 0.4] },
  { id: "skulltula_gold", type: "Enemy_Skulltula_Gold", name: "Gold Skulltula", category: "Enemies", size: [1, 1, 1] },
  { id: "rock_mossy", type: "Land_Kokiri_RockMossy_A_01", name: "Mossy rock", category: "Nature", size: [2, 1.5, 2] },
].map((p) => ({ solid: "unknown", proven: "no", grid: 0.5, turn: 90, pivot: "bottom", note: "A built-in sample object.", ...p })) };

export const maker = {
  // (v1.0: the Maker is the only screen; the advanced editor went. Kept, always true, for the editing tools that ask)
  active: true,
  // the kit: {version, categories, pieces, sample, byId}; null until loaded
  get kit() { return kit; },
  // the kit as the server sends it (6.5 MB), asked for once: the rails' block is read from it too (edit/rails.js asked for a second copy)
  kitRaw(force = false) {
    if (!kitRawLoad || force) { const p = kitRawLoad = api.get("/api/kit"); p.catch(() => { if (kitRawLoad === p) kitRawLoad = null; }); }
    return kitRawLoad;
  },
  loadKit(force = false) {
    if (kitLoad && !force) return kitLoad;
    kitLoad = maker.kitRaw(force).then((k) => prepare(k, false)).catch((e) => (e.status === 404 || e.code === "no-route" ? prepare(SAMPLE, true) : Promise.reject(e)))
      .then((k) => { kit = k; emit("maker:kit", { kit }); return kit; })
      .catch((e) => { kitLoad = null; throw e; });
    return kitLoad;
  },
  piece: (id) => (kit && kit.byId.get(id)) || null,
  // MAKER.md 25: a piece's skin option, the value chosen ({option, value} or null), the type it draws and places as;
  // setSkin(pieceId, value): the editing tools' card chose a skin (on a placed piece or before placing): the bar's tile and its
  // picture follow it, and so does the next one placed. Per browser. Emits maker:skin {id, value}.
  skinOption,
  skinOf,
  typeOf,
  setSkin(id, value) {
    const p = kit && kit.byId.get(id), opt = skinOption(p);
    if (!opt || !opt.values.some((v) => v && v.value === value)) return false;
    if (skins[id] === value) return true;
    skins = { ...skins, [id]: value };
    local.set(SKINS, skins);
    emit("maker:skin", { id, value });
    return true;
  },
  magnetsOf,
  marksOf,
  darkIndoors,
  // per-browser settings (never in the mod)
  get settings() { return settings; },
  set(partial) {
    const next = clean({ ...settings, ...(partial || {}) });
    if (JSON.stringify(next) === JSON.stringify(settings)) return settings;
    settings = next;
    local.set(KEY, settings);
    emit("maker:settings", { settings });
    return settings;
  },
  // the piece being placed from the palette (dragged, or picked for click-to-place), or null
  get held() { return held; },
  // the editing tools: the placer. {pick(piece), drag(piece, ev), drop(piece, ev), cancel(piece)}; returns a detach function
  attach(p) { placer = p || null; emit("maker:placer", { attached: !!placer }); return () => { if (placer === p) { placer = null; emit("maker:placer", { attached: false }); } }; },
  get placer() { return placer; },
  // (the palette calls these; the placer answers with done())
  _hold(piece) { held = piece || null; emit("maker:held", { piece: held }); },
  // the placer: click-to-place finished (placed without Shift, or Esc); the palette clears its picked tile
  done() { if (held) { held = null; emit("maker:held", { piece: null }); } },
  // the editing tools: a piece locked onto a magnet or the grid at p [x, y, z]: the snap ring (fx.js)
  snapped(p, kind = "magnet") { if (Array.isArray(p) && p.length === 3) emit("maker:snap", { p: p.slice(), kind }); },
  // the placer: a piece was placed (the palette remembers recent pieces; hash as editor.changes.add returned it)
  placed(piece, hash) { emit("maker:placed", { piece, hash }); },
  cancel() { const p = held; if (!p) return; if (placer && placer.cancel) { try { placer.cancel(p); } catch (e) { console.error(e); } } maker.done(); },
  // a sign's text box (Round 2; the editing tools' right-click menu "Edit text"): Promise of true when it opened, false when the
  // object takes no text. signInfo(type): Promise of the server's /api/sign answer ({limits, proven, ...}) or null
  editText: (hash) => import("./signtext.js").then((m) => m.editText(hash)),
  signInfo: (type) => import("./signtext.js").then((m) => m.signInfo(type)),
  // a piece's picture: Promise of an image URL, or null when it has none (model not decoded)
  thumb: (type) => (thumbFn ? thumbFn(type) : Promise.resolve(null)),
  _setThumb(fn, spin = null) { thumbFn = fn; spinFn = spin; },
  // the turning model of a type for the Pieces hover window (thumbs.js spinner): a promise of {draw(canvas, angle), size} or null
  spinner: (type) => (spinFn ? spinFn(type) : Promise.resolve(null)),
};

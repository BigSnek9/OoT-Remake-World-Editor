// THE CUTSCENE STUDIO (oot/cutstudio.py; a design decision, 2026-11-23: a simple, contained way to build cutscenes, using the 3D view). A track strip under the 3D view: lanes Camera, Words, Link, People, Sound,
// Screen side by side, as the game's own scenes run their steps (a FORK / JOIN: Dm_Kokiri_0045, the door out of Link's house). Each shot is your 3D view, a Cut
// or a Glide with the game's own easing; the ending glides back, holds the view or snaps behind Link. Preview plays the camera in the editor with the game's
// maths (tasks/atlas/cutscenes.md "The event camera"). Stored as a trigger change {when, then: {kind: "cutscene", studio}} (changes.js cutStudio).
//   installCutStudio(editor, changes) → {open(id | null), close, isOpen, play, stop, get current, get playing, dispose}
// Pure (no DOM, tested in web/tests.html): EASES, ease, cleanStudio, cameraTimes, laneTimes, length, poseAt.
import { h } from "./dom.js";
import { SOUNDS, MUSIC } from "./cutsteps.js";
import { parseCheck, checkSay, withCount, checkMenu, COUNTS, isCheck } from "./checks.js";

// ---------------------------------------------------------------------------------------------------- the rules (the build's: oot/cutstudio.py; tests/test_cutstudio.py reads them)
export const EASES = { smooth: [0, 1, false], steady: [0, 0, true], speedup: [0, 0, false] };      // (StartAccelerateRate, EndRecelerateRate, IsLinearMove)
export const MOVE_WORDS = { cut: "Cut", glide: "Glide", fly: "Fly path" };
export const EASE_WORDS = { smooth: "Smooth", steady: "Steady", speedup: "Speed up" };
export const WAYS = { straight: "Straight", around: "Around" };      // (MoveTotargetPosType 1, 0: a straight line, or round the point it looks at)
export const ENDS = { glide: "Glide back", keep: "Hold view", reset: "Behind Link" };
export const WORLDS = { pause: "World paused", run: "World runs" };
export const LANES = ["camera", "words", "link", "people", "sound", "screen"];
export const LANE_WORDS = { camera: "Camera", words: "Words", link: "Link", people: "People", sound: "Sound", screen: "Screen" };
export const LIMITS = { time: [0, 30, 1.5], hold: [0, 60, 1], at: [0, 600, 0], fov: [10, 120, 50], end: [0, 10, 1], speed: [0.2, 3, 1], face: [-180, 180, 0], rumble: [0.1, 10, 2] };
export const LINK_ANIMS = ["EvtWait", "EvtTalk", "EvtTalkYes", "EvtTalkNo", "EvtTalkWonder", "EvtCaution", "EvtTalkingL", "EvtTalkingS", "LockOnWait", "EvtSurprise",
  "DemoWaitHalf", "EvtLookAround", "EvtNotice", "EvtLookAroundAttention", "DemoGet_Smile", "EvtGet", "EvtTalkHandOver", "EvtShowItemSuccess"];
// the game's place names (RSDB/Location: 36 rows, read 2026-11-23), the area name card a Screen step shows
export const PLACES = ["BottomOfTheWell", "DeathMountainCrater", "DeathMountainTrail", "DesertColossus", "DodongoCavern", "DreamWorld", "FireTemple", "ForestTemple",
  "GanonCastle", "GerudoFortress", "GerudoTrainingGround", "GerudoValley", "GoronCity", "Graveyard", "HountedWasteland", "HyruleCastle", "HyruleField", "IceCavern",
  "IngoRanch", "InsideGanonCastle", "InsideJabuJabuBelly", "InsideTheDekuTree", "KakarikoVillage", "KokiriForest", "LakeHylia", "LonLonRanch", "LostWood", "Market",
  "SacredForestMeadow", "ShadowTemple", "SpiritTemple", "TimeTemple", "WaterTemple", "ZoraDomain", "ZoraFountain", "ZoraRiver"];
export const STARTS = { load: "Link enters the area", near: "Link walks into a box", switch: "A switch is pressed", torch: "A torch is lit", enemies: "Enemies are defeated",
  chest: "A chest is opened", talk: "A talk ends", flag: "A flag is set", check: "Link's state" };      // (check: his hearts, rupees, age ... checks.js)
// the camera's shakes and the pad's rumbles: each the game's own (oot/cutstudio.py SHAKES, RUMBLES: a game event's settings, the game's RumbleCall names)
export const SHAKES = { small: "Small", medium: "Medium", big: "Big", huge: "Huge" };
export const RUMBLES = { light: "Light", tap: "Tap", thud: "Thud", boom: "Boom", big: "Big thud", big_boom: "Big boom", rattle: "Rattle", quake: "Quake" };
export const LONG_RUMBLES = ["rattle", "quake"];      // (these run as long as they are told; a bump is over at once)
const MAX_SHOTS = 24, MAX_LANE = 32;
export const MAX_KEYS = 600, FLY_RATE = 10;      // (a Fly path's points at most (the build's), and how many a second the view is recorded at)
// how long a step takes in the preview (seconds; the game waits for the real thing: words for the button, a walk for Link to get there)
const ROUGH = { words: 2.5, walk: 1.5, anim: 1, fade: 0.5, place: 2, turn: 0.5, put: 0.5 };
const KEEP_S = 2;      // (Hold view: the game keeps the view for KeepManualModeFrame 120, then blends back: Common_Camera_Pln Event24)

const num = (v, [lo, hi, d]) => (typeof v === "number" && Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : d);
const pt = (v) => (Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === "number" && Number.isFinite(x)) ? v.slice() : null);

// a studio with its defaults filled in (the build's): what the strip draws and the preview plays
export function cleanStudio(s) {
  const o = s && typeof s === "object" ? s : {};
  const out = { name: String(o.name || "Cutscene").slice(0, 40), world: o.world === "run" ? "run" : "pause", shots: [] };
  for (const [i, sh] of (Array.isArray(o.shots) ? o.shots : []).slice(0, MAX_SHOTS).entries()) {
    const path = sh && sh.move === "fly" ? cleanPath(sh.path) : null;
    if (path) { out.shots.push({ pos: path[0].slice(1, 4), at: path[0].slice(4, 7), fov: path[0][7], move: "fly", path, time: path[path.length - 1][0], hold: num(sh.hold, LIMITS.hold) }); continue; }
    const pos = pt(sh && sh.pos), at = pt(sh && sh.at);
    if (!pos || !at) continue;
    const move = sh.move === "cut" || sh.move === "glide" ? sh.move : i ? "glide" : "cut";
    const one = { pos, at, fov: num(sh.fov, LIMITS.fov), move, hold: num(sh.hold, LIMITS.hold) };
    if (move === "glide") Object.assign(one, { time: Math.max(0.05, num(sh.time, LIMITS.time)), ease: sh.ease in EASES ? sh.ease : "smooth", way: sh.way in WAYS ? sh.way : "straight" });
    out.shots.push(one);
  }
  for (const lane of LANES.slice(1)) {
    out[lane] = (Array.isArray(o[lane]) ? o[lane] : []).slice(0, MAX_LANE).filter((x) => x && typeof x === "object").map((x) => ({ ...x, at: num(x.at, LIMITS.at) }));
    out[lane].sort((a, b) => a.at - b.at);
  }
  const e = o.end && typeof o.end === "object" ? o.end : {};
  out.end = { how: e.how in ENDS ? e.how : "glide" };
  if (out.end.how === "glide") out.end.time = num(e.time, LIMITS.end);
  return out;
}
// a Fly path's points [t, x,y,z, ax,ay,az, fov] as the build takes them (oot/cutstudio.py _fly), or null: from 0, each a frame or more after the last
export function cleanPath(path) {
  if (!Array.isArray(path)) return null;
  const out = [];
  for (const k of path.slice(0, MAX_KEYS)) {
    if (!Array.isArray(k) || k.length !== 8 || !k.every((x) => typeof x === "number" && Number.isFinite(x))) continue;
    const t = out.length ? k[0] : 0;
    if (out.length && (t < out[out.length - 1][0] + 1 / 60 || t > LIMITS.time[1])) continue;
    out.push([Math.round(t * 1000) / 1000, ...k.slice(1, 7), Math.min(LIMITS.fov[1], Math.max(LIMITS.fov[0], k[7]))]);
  }
  return out.length >= 2 ? out : null;
}
// the camera lane: [{start, arrive, end}] per shot (seconds from the start), and when it is over
export function cameraTimes(s) {
  let t = 0;
  const out = s.shots.map((sh) => { const start = t, arrive = t + (sh.move === "cut" ? 0 : sh.time); t = arrive + sh.hold; return { start, arrive, end: t }; });
  return { shots: out, end: t };
}
const rough = (lane, st) => (lane === "words" ? ROUGH.words
  : lane === "link" ? ("walk" in st ? ROUGH.walk : "turn" in st ? ROUGH.turn : "put" in st ? ROUGH.put : ROUGH.anim)
  : lane === "screen" ? ("fade" in st ? ROUGH.fade : "place" in st ? ROUGH.place : 0) : 0);      // (a shake and a rumble don't wait: the game's are triggers)
// another lane: [{start, end}] per step: at its time, or when the step before it in the lane is over if that is later (the game's lane is one step after another)
export function laneTimes(s, lane) {
  let t = 0;
  return s[lane].map((st) => { const start = Math.max(st.at, t); t = start + rough(lane, st); return { start, end: t }; });
}
// {main: when the lanes are all over (the JOIN), end: when the camera is Link's again}
export function length(s) {
  let main = cameraTimes(s).end;
  for (const lane of LANES.slice(1)) for (const x of laneTimes(s, lane)) main = Math.max(main, x.end);
  const e = s.end.how === "glide" ? s.end.time : s.end.how === "keep" ? KEEP_S : 0;
  return { main, end: main + e };
}
// the game's move progress: x(t) = 3(1-t)^2 t SA + 3(1-t) t^2 ER + t^3 (its cubic, [program] node 0x296ac20), or t for IsLinearMove
export function ease(kind, x) {
  const [sa, er, lin] = EASES[kind] || EASES.smooth, t = Math.min(1, Math.max(0, x)), u = 1 - t;
  return lin ? t : 3 * u * u * t * sa + 3 * u * t * t * er + t * t * t;
}
// (into `out` {p: [3], at: [3], fov}: a pose between two poses at progress u; "around" turns round the point it looks at, its distance, yaw and pitch
// each going from one to the other (MoveTotargetPosType 0), "straight" moves the camera and the look point in lines (1). No arrays made: run each frame)
function blend(a, b, u, way, out) {
  for (let i = 0; i < 3; i++) out.at[i] = a.at[i] + (b.at[i] - a.at[i]) * u;
  out.fov = a.fov + (b.fov - a.fov) * u;
  if (way !== "around") { for (let i = 0; i < 3; i++) out.p[i] = a.p[i] + (b.p[i] - a.p[i]) * u; return out; }
  const ax = a.p[0] - a.at[0], ay = a.p[1] - a.at[1], az = a.p[2] - a.at[2], bx = b.p[0] - b.at[0], by = b.p[1] - b.at[1], bz = b.p[2] - b.at[2];
  const ra = Math.hypot(ax, ay, az) || 1e-6, rb = Math.hypot(bx, by, bz) || 1e-6;
  const ya = Math.atan2(ax, az), yb = Math.atan2(bx, bz), pa = Math.asin(Math.max(-1, Math.min(1, ay / ra))), pb = Math.asin(Math.max(-1, Math.min(1, by / rb)));
  let dy = yb - ya;
  if (dy > Math.PI) dy -= 2 * Math.PI; else if (dy < -Math.PI) dy += 2 * Math.PI;      // (the short way round)
  const r = ra + (rb - ra) * u, y = ya + dy * u, p = pa + (pb - pa) * u, c = Math.cos(p);
  out.p[0] = out.at[0] + r * c * Math.sin(y); out.p[1] = out.at[1] + r * Math.sin(p); out.p[2] = out.at[2] + r * c * Math.cos(y);
  return out;
}
const copyPose = (a, out) => { for (let i = 0; i < 3; i++) { out.p[i] = a.p[i]; out.at[i] = a.at[i]; } out.fov = a.fov; return out; };
// the camera at `t` seconds (`from`: where it was as the cutscene began, the game's save point; {p, at, fov}); into `out`, which is returned. `shots` in
// pose form ({p, at, fov} per shot) is made once with posesOf, not each frame
// (a Fly path's pose: where it ends, and its curves: the points' times and values and a slope per point, Catmull-Rom as oot/camclip.py hermite_keys)
export const posesOf = (s) => s.shots.map((sh) => {
  if (sh.move !== "fly") return { p: sh.pos.slice(), at: sh.at.slice(), fov: sh.fov };
  const P = sh.path, n = P.length, last = P[n - 1], t = new Float64Array(n), v = new Float64Array(n * 7), d = new Float64Array(n * 7);
  for (let i = 0; i < n; i++) { t[i] = P[i][0]; for (let c = 0; c < 7; c++) v[i * 7 + c] = P[i][c + 1]; }
  for (let i = 0; i < n; i++) {
    const a = Math.max(i - 1, 0), b = Math.min(i + 1, n - 1), h = t[b] - t[a];
    for (let c = 0; c < 7; c++) d[i * 7 + c] = h > 0 ? (v[b * 7 + c] - v[a * 7 + c]) / h : 0;
  }
  return { p: last.slice(1, 4), at: last.slice(4, 7), fov: last[7], fly: { t, v, d, n } };
});
// the game's cubic between a Fly path's points (cubic Hermite, a slope per point: tasks/refs/cutscenes/camera_clips.md 5), at `x` seconds into it
function flyAt(f, x, out) {
  let lo = 0, hi = f.n - 1;
  if (x <= f.t[0]) hi = 0; else if (x >= f.t[hi]) lo = hi; else while (hi - lo > 1) { const m = (lo + hi) >> 1; if (f.t[m] <= x) lo = m; else hi = m; }
  if (lo === hi) { const o = lo * 7; for (let i = 0; i < 3; i++) { out.p[i] = f.v[o + i]; out.at[i] = f.v[o + 3 + i]; } out.fov = f.v[o + 6]; return out; }
  const h = f.t[hi] - f.t[lo], u = (x - f.t[lo]) / h, u2 = u * u, u3 = u2 * u;
  const h00 = 2 * u3 - 3 * u2 + 1, h10 = (u3 - 2 * u2 + u) * h, h01 = -2 * u3 + 3 * u2, h11 = (u3 - u2) * h, a = lo * 7, b = hi * 7;
  for (let c = 0; c < 7; c++) {
    const val = h00 * f.v[a + c] + h10 * f.d[a + c] + h01 * f.v[b + c] + h11 * f.d[b + c];
    if (c < 3) out.p[c] = val; else if (c < 6) out.at[c - 3] = val; else out.fov = val;
  }
  return out;
}
export function poseAt(s, poses, t, from, out, len = length(s)) {
  let prev = from, start = 0;
  for (let k = 0; k < s.shots.length; k++) {
    const sh = s.shots[k], mv = sh.move === "cut" ? 0 : sh.time;
    if (t < start + mv) return sh.move === "fly" ? flyAt(poses[k].fly, t - start, out) : blend(prev, poses[k], ease(sh.ease, (t - start) / mv), sh.way, out);
    start += mv + sh.hold;
    if (t < start) return copyPose(poses[k], out);
    prev = poses[k];
  }
  if (t < len.main || s.end.how === "keep" && t < len.end) return copyPose(prev, out);
  if (s.end.how === "glide" && t < len.end && s.end.time > 0) return blend(prev, from, ease("smooth", (t - len.main) / s.end.time), "straight", out);      // (EventMoveCameraToSavePoint: the game's smooth glide)
  return copyPose(from, out);
}

// ---------------------------------------------------------------------------------------------------- the strip
const ICON = '<svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2 4.5h8.5v7H2zM10.5 7l3.5-2v6l-3.5-2"/></svg>';
const PX = 64;      // (pixels a second on the tracks)
const LOOK = 10;      // (a recorded view's look point: this far ahead, as the shot from the view without a hit)
// a recorded path with the points the game's cubic draws the same without taken out: every point taken out is within 2 cm (0.2 degrees of fov) of the
// path the points kept make (the clip's cubic, flyAt), first and last always kept. Lines first (the points that bend it), then the cubic checked
export function thin(keys, tol = 0.02, tolFov = 0.2) {
  const n = keys.length;
  if (n <= 2) return keys.slice();
  const keep = new Uint8Array(n);
  keep[0] = keep[n - 1] = 1;
  const off = (k, c, v) => Math.abs(k[c] - v) / (c === 7 ? tolFov : tol);
  const stack = [[0, n - 1]];
  while (stack.length) {
    const [a, b] = stack.pop();
    let worst = -1, at = -1;
    for (let i = a + 1; i < b; i++) {
      const u = (keys[i][0] - keys[a][0]) / (keys[b][0] - keys[a][0]);
      for (let c = 1; c < 8; c++) { const d = off(keys[i], c, keys[a][c] + (keys[b][c] - keys[a][c]) * u); if (d > worst) { worst = d; at = i; } }
    }
    if (worst > 1) { keep[at] = 1; stack.push([a, at], [at, b]); }
  }
  const o = { p: [0, 0, 0], at: [0, 0, 0], fov: 0 };
  for (let round = 0; round < n; round++) {      // (the cubic overshoots where lines don't: a point it misses goes back in, until none does)
    const kept = keys.filter((_, i) => keep[i]), f = posesOf({ shots: [{ move: "fly", path: kept }] })[0].fly;
    let worst = 1, at = -1;
    for (let i = 0; i < n; i++) {
      if (keep[i]) continue;
      flyAt(f, keys[i][0], o);
      for (let c = 1; c < 8; c++) { const d = off(keys[i], c, c < 4 ? o.p[c - 1] : c < 7 ? o.at[c - 4] : o.fov); if (d > worst) { worst = d; at = i; } }
    }
    if (at < 0) return kept;
    keep[at] = 1;
  }
  return keys.slice();
}
const MIN_W = 48;
const COVER = ["lg-open", "dgs-open", "brn-open", "mdl-open", "std-open"];      // (the pages that cover the 3D view: main.js COVERS)
const covered = () => { const c = document.body.classList; for (let i = 0; i < COVER.length; i++) if (c.contains(COVER[i])) return true; return false; };      // (no allocation: run every preview frame)
const GAME_WHO = "game:";      // (a talk start on one of the game's people: GAME_WHO + its actor type, oot/trigger.py GAME_WHO; the build sets a flag at every end of
                                // every talk of that kind, oot/gametalk.py, as the Logic graph's Talked to)
const FLAG_RE = /^[A-Za-z0-9_.-]{1,96}$/;
const fmt = (v) => (Math.round(v * 10) / 10).toFixed(1).replace(/\.0$/, "") + " s";

function cssOnce() {
  if (document.querySelector("link[data-cs-css]")) return;
  const l = document.createElement("link");
  l.rel = "stylesheet"; l.href = new URL("../../cutstudio.css", import.meta.url).href; l.dataset.csCss = "";
  document.head.append(l);
}
export function installCutStudio(editor, changes) {
  cssOnce();
  const offs = [];
  let el = null, over = null, cur = null, sel = null, playhead = 0, playing = null, people = [];
  const toast = (m, k = "info") => (editor.ui && editor.ui.toast ? editor.ui.toast(m, k, { ms: 3500 }) : undefined);
  const viewEl = () => document.getElementById("view") || document.body;
  const ro = () => !changes.cutStudio || !!changes.readOnly;
  const anims = new Map();      // base -> Promise<[command]>
  let story = null;      // GET /api/story: {gives: [{actor, label}]}
  const getJson = (u) => fetch(u).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
  const animsOf = (base) => {
    if (!anims.has(base)) anims.set(base, getJson(`/api/animations?actor=${encodeURIComponent(base)}`).then((r) => ((r && r.commands) || []).filter((c) => c.usable === "yes" || c.usable === "partly").map((c) => c.command), () => []));
    return anims.get(base);
  };
  // (the game's people Link can talk to, by kind: GET /api/triggers/people (oot/trigger.py game_people), asked once; the ones standing in this area are offered)
  let castP = null, cast = null;
  const castOf = () => (castP = castP || getJson("/api/triggers/people").then((r) => {
    cast = new Map((Array.isArray(r) ? r : []).filter((c) => c && c.type).map((c) => [c.type, c]));
    return cast;
  }, () => { castP = null; return null; }));      // (asked again next time: the server may have been down)
  const kitName = (type) => { try { const k = changes.kitPieceOf ? changes.kitPieceOf(type) : null; return (k && k.name) || null; } catch (e) { return null; } };
  const gameName = (type) => (cast && cast.get(type) && cast.get(type).name) || kitName(type) || "One of the game's people";
  const gamePeople = () => {
    if (!cast) return [];
    const seen = new Map();
    for (const a of (editor.objects && editor.objects.all && editor.objects.all()) || []) if (a && !a.ghost && !seen.has(a.type) && cast.has(a.type)) seen.set(a.type, { who: GAME_WHO + a.type, name: gameName(a.type) });
    return [...seen.values()].sort((p, q) => p.name.localeCompare(q.name));
  };
  const gives = () => (story = story || getJson("/api/story").then((r) => (r && r.gives) || [], () => { story = null; return []; }));

  // ---- the document
  function load(id) {
    const c = (changes.cutStudios ? changes.cutStudios() : []).find((x) => String(x.id) === String(id));
    if (!c) return null;
    const start = { when: c.when, on: c.on, who: c.who, flag: c.flag || null, ...(c.not ? { not: true } : {}), repeat: c.repeat };      // (the shape startOf makes: kept and saved compare equal)
    return { id: c.id, set: c.set, ...start, kept: start, studio: cleanStudio(c.studio) };
  }
  // a start the store takes (changes.js cutStudio): the area's entry, a person's talk with the person, else the pieces picked. While a new start is
  // half picked (a box chosen, no piece yet) the strip saves with the start last saved (`kept`), so a shot changed meanwhile is never lost
  const NO_PIECE = ["load", "talk", "flag", "check"];      // (changes.js: the starts with no piece)
  const FLAGGY = ["flag", "check"];      // (a flag's name or a check rides in `flag`, turned round by `not`)
  const startOk = (c) => (c.when === "load" ? true : c.when === "talk" ? !!c.who : c.when === "flag" ? FLAG_RE.test(c.flag || "") : c.when === "check" ? isCheck(c.flag) : c.on.length > 0);
  const startOf = (c) => ({ when: c.when, on: c.on.slice(), who: c.when === "talk" ? c.who : null, flag: FLAGGY.includes(c.when) ? c.flag : null,
    ...(FLAGGY.includes(c.when) && c.not ? { not: true } : {}), repeat: !!c.repeat });
  // save the working copy (one undo step); false when the store said no (its words in a toast)
  function save(label) {
    if (ro() || !cur) return false;
    const st = startOk(cur) ? startOf(cur) : cur.kept;
    if (!st) { toast(`${label}: pick how it starts first.`, "warn"); return false; }
    try {
      const id = changes.cutStudio(cur.id, { ...st, studio: cur.studio });
      if (!id) { const back = cur.id ? load(cur.id) : null; if (back) cur = back; return false; }
      cur.id = id;
      if (startOk(cur)) cur.kept = startOf(cur);
      return true;
    } catch (e) { toast(`${label}: ${e.message || e}`, "warn"); const back = cur.id ? load(cur.id) : null; if (back) cur = back; paint(); return false; }
  }
  const edit = (label, fn) => { fn(cur.studio); cur.studio = cleanStudio(cur.studio); save(label); paint(); };

  // ---- open and close
  function open(id = null) {
    people = changes.characters ? changes.characters() : [];
    if (id) { cur = load(id); if (!cur) { toast("That cutscene is gone.", "warn"); return api; } }
    else {
      cur = { id: null, when: "load", on: [], who: null, flag: null, repeat: false, kept: null, studio: cleanStudio({ name: "New cutscene" }) };
      const v = changes.shotFromView ? changes.shotFromView() : null;
      if (v) cur.studio.shots.push({ pos: v.pos, at: v.at, fov: v.fov, move: "cut", hold: LIMITS.hold[2] });
      if (!save("New cutscene")) { cur = null; return api; }
      cur.set = (load(cur.id) || {}).set || null;
    }
    if (changes.wordsPanel && changes.wordsPanel.isOpen) changes.wordsPanel.close();
    sel = cur.studio.shots.length ? { lane: "camera", i: 0 } : null;
    playhead = 0;
    make();
    el.hidden = false;
    document.body.classList.add("cs-open");
    paint();
    return api;
  }
  function close() {
    endRecord(true);
    stop();
    if (el) el.hidden = true;
    document.body.classList.remove("cs-open");
    cur = null;
    return api;
  }
  const isOpen = () => !!el && !el.hidden && !!cur;
  function backToList() { close(); const w = changes.wordsPanel; if (w && w.cuts) w.cuts(); }

  // ---- drawing (on a change only; the playhead moves by transform while playing)
  let tracks = null, head = null, insp = null, top = null;
  function make() {
    if (el) return;
    top = h("div.cs-top");
    tracks = h("div.cs-tracks", { "data-k": "cs-tracks" });
    head = h("div.cs-play", { "aria-hidden": "true" });
    insp = h("div.cs-insp", { "data-k": "cs-insp" });
    el = h("section.cs-strip", { hidden: true, "aria-label": "Cutscene", "data-k": "cutstudio" }, top, h("div.cs-body", h("div.cs-scroll", tracks, head), insp));
    over = h("div.cs-over", { hidden: true, "aria-hidden": "true" });
    viewEl().append(over, el);
    tracks.addEventListener("pointerdown", (e) => {
      if (e.target.closest(".cs-item, .cs-add, .cs-lanehead")) return;
      const r = tracks.getBoundingClientRect();
      playhead = Math.max(0, (e.clientX - r.left - LANE_HEAD) / PX);
      placeHead();
    });
  }
  const LANE_HEAD = 92;
  const placeHead = () => { if (head) head.style.transform = `translateX(${LANE_HEAD + playhead * PX}px)`; };
  const btn = (k, label, title, fn, cls = "") => h("button.z-btn.sm" + cls, { type: "button", "data-k": k, title: title || label, onclick: fn }, label);
  const sel_ = (k, opts, value, fn, label) => {
    const s = h("select.z-input.cs-select", { "data-k": k, "aria-label": label || k, disabled: ro() }, ...Object.entries(opts).map(([v, t]) => h("option", { value: v, selected: v === value || null }, t)));
    s.onchange = () => fn(s.value);
    return s;
  };
  const numIn = (k, v, [lo, hi], fn, step = 0.1, label = "") => {
    const i = h("input.z-input.cs-num", { type: "number", min: lo, max: hi, step, value: String(v), "data-k": k, "aria-label": label || k, disabled: ro() });
    i.onchange = () => { const x = parseFloat(i.value); if (Number.isFinite(x)) fn(Math.min(hi, Math.max(lo, x))); };
    return i;
  };
  const field = (label, ...kids) => h("label.cs-field", h("span.cs-label", label), ...kids);

  function paint() {
    if (!el || !cur) return;
    const s = cur.studio;
    // the bar: name, start, once, world, ending, play, back, close
    const name = h("input.z-input.cs-name", { value: s.name, maxLength: 40, "data-k": "cs-name", "aria-label": "Name", disabled: ro() });
    name.onchange = () => edit("Name", (x) => { x.name = name.value.trim() || "Cutscene"; });
    const startKind = sel_("cs-start", STARTS, cur.when, (v) => setStart(v), "Start");
    let startMore = null;
    if (cur.when === "talk") {
      // (your people: anyone, the talk's end is a saved flag read in any area; the game's: the kinds standing in this area, as the Logic graph offers them)
      const own = people.map((p) => h("option", { value: p.id, selected: p.id === cur.who || null }, p.name || p.id));
      const game = gamePeople().map((p) => h("option", { value: p.who, selected: p.who === cur.who || null }, p.name));
      const lost = cur.who && !people.some((p) => p.id === cur.who) && !gamePeople().some((p) => p.who === cur.who)
        ? [h("option", { value: cur.who, selected: true }, `${whoName(cur.who)} (not here)`)] : [];
      startMore = h("select.z-input.cs-select", { "data-k": "cs-who", "aria-label": "Whose talk", disabled: ro() }, h("option", { value: "", selected: !cur.who || null }, "Pick a person"),
        ...lost, ...(own.length ? [h("optgroup", { label: "Your people" }, ...own)] : []), ...(game.length ? [h("optgroup", { label: "The game's people" }, ...game)] : []));
      startMore.onchange = () => { cur.who = startMore.value || null; if (cur.who) save("Start"); paint(); };
      if (!cast) castOf().then((c) => { if (c && isOpen() && cur.when === "talk") paint(); });
    } else if (cur.when === "flag") {
      startMore = h("input.z-input.cs-flag", { value: cur.flag || "", maxLength: 96, placeholder: "Flag name", "data-k": "cs-start-flag", "aria-label": "Flag that starts it", disabled: ro() });
      startMore.onchange = () => { const v = startMore.value.trim().replace(/\s+/g, "_"); if (!FLAG_RE.test(v)) { toast("A flag name is letters, digits and _ only.", "warn"); return; } cur.flag = v; save("Start"); paint(); };
    } else if (cur.when === "check") {
      // (Link's state: which check, a count's number, as the Logic panel says it)
      const c = parseCheck(cur.flag);
      const pick = h("select.z-input.cs-select", { "data-k": "cs-check-pick", "aria-label": "What about Link", disabled: ro() }, h("option", { value: "", selected: !c || null }, "Pick one"),
        ...checkMenu().map((m) => h("option", { value: m.spec, selected: (c && parseCheck(m.spec).k === c.k && (c.k !== "has" || m.spec === cur.flag)) || null }, m.say)));
      pick.onchange = () => { const v = pick.value, k = v ? parseCheck(v).k : null; if (!v) return; cur.flag = c && c.k === k ? cur.flag : v; save("Start"); paint(); };
      const n = c && c.k in COUNTS ? numIn("cs-check-n", c.v, [COUNTS[c.k][0], COUNTS[c.k][1]], (v) => { cur.flag = withCount(cur.flag, v); save("Start"); paint(); }, 1, "How many") : null;
      startMore = h("span.cs-checkstart", pick, n, c ? h("span.cs-say", { title: checkSay(cur.flag, cur.not) }, checkSay(cur.flag, cur.not)) : null);
    } else if (cur.when !== "load") {
      startMore = btn("cs-use-sel", cur.on.length ? `${cur.on.length} picked` : "Use selected", "The objects picked in the 3D view start it", () => useSelection());
    }
    // (a flag or a check turned round: on while it is not so)
    const notBox = FLAGGY.includes(cur.when) ? h("label.cs-check", { title: "On while it is not so" }, h("input", { type: "checkbox", checked: !!cur.not, disabled: ro(), "data-k": "cs-not",
      onchange: (e) => { cur.not = e.target.checked; if (startOk(cur)) save("Turned round"); paint(); } }), "Not") : null;
    const once = h("label.cs-check", h("input", { type: "checkbox", checked: !!cur.repeat, disabled: ro(), "data-k": "cs-repeat",
      onchange: (e) => { cur.repeat = e.target.checked; save("Every time"); paint(); } }), "Every time");
    const world = sel_("cs-world", WORLDS, s.world, (v) => edit("World", (x) => { x.world = v; }), "World");
    const ending = sel_("cs-end", ENDS, s.end.how, (v) => edit("Ending", (x) => { x.end = { how: v, ...(v === "glide" ? { time: LIMITS.end[2] } : {}) }; }), "Ending");
    const endT = s.end.how === "glide" ? numIn("cs-end-time", s.end.time, LIMITS.end, (v) => edit("Ending time", (x) => { x.end.time = v; }), 0.1, "Glide back seconds") : null;
    const len = length(s);
    const ic = h("span.cs-ico"); ic.innerHTML = ICON;
    top.replaceChildren(...[h("span.cs-title", ic, "Cutscene"), name, h("span.cs-sep"), startKind, startMore, notBox, once, h("span.cs-sep"), world, ending, endT,
      h("span.cs-grow"), h("span.cs-len", fmt(len.end)),
      btn("cs-play", playing ? "Stop" : "Play", playing ? "Stop the preview" : "Play from the playhead in the 3D view", () => (playing ? stop() : play()), playing ? "" : ".primary"),
      btn("cs-list", "List", "Back to the list of cutscenes", backToList), btn("cs-close", "Close", "Close the strip", close)].filter(Boolean));
    // the lanes
    const ct = cameraTimes(s);
    const width = Math.max(10, len.end + 3) * PX + LANE_HEAD;
    const ruler = h("div.cs-ruler", { style: { width: width + "px" } });
    for (let t = 0; t <= len.end + 3; t++) ruler.append(h("span.cs-tick", { style: { transform: `translateX(${LANE_HEAD + t * PX}px)` } }, t % 5 === 0 ? `${t}s` : ""));
    const rows = [ruler];
    for (const lane of LANES) {
      const track = h("div.cs-track", { style: { width: width - LANE_HEAD + "px" } });
      const items = lane === "camera" ? s.shots : s[lane], times = lane === "camera" ? ct.shots : laneTimes(s, lane);
      items.forEach((st, i) => {
        const t = times[i], w = Math.max(MIN_W, (t.end - t.start) * PX);      // (a step with no length of its own, a sound or a flag, still a block to click)
        const on = sel && sel.lane === lane && sel.i === i;
        const why = whyOut(lane, st);
        const b = h("button.cs-item." + lane + (on ? ".on" : "") + (why ? ".out" : ""), { type: "button", "data-k": `cs-item-${lane}`, title: itemWords(lane, st, i) + (why ? "\n" + why : ""),
          style: { transform: `translateX(${t.start * PX}px)`, width: w + "px" } }, h("span.cs-itext", itemWords(lane, st, i)));
        b.onclick = () => { sel = { lane, i }; playhead = t.start; paint(); };
        track.append(b);
      });
      const add = ro() ? null : h("button.cs-add", { type: "button", "data-k": `cs-add-${lane}`, title: lane === "camera" ? "A shot from your 3D view" : `Add to ${LANE_WORDS[lane]}` }, "+");
      if (add) add.onclick = () => addTo(lane);
      rows.push(h("div.cs-lane", { "data-lane": lane }, h("div.cs-lanehead", LANE_WORDS[lane], add), track));
    }
    tracks.replaceChildren(...rows);
    placeHead();
    insp.replaceChildren(...inspector());
  }
  function itemWords(lane, st, i) {
    if (lane === "camera") return `${i + 1} ${MOVE_WORDS[st.move]}`;
    if (lane === "words") return `${st.who === "navi" ? "Navi" : whoName(st.who)}: ${String(st.text || "").replace(/\{[^}]*\}/g, "").slice(0, 40)}`;
    if (lane === "link") return "walk" in st ? "Walk" : "turn" in st ? "Turn" : "put" in st ? "Put here" : st.anim;
    if (lane === "people") return `${whoName(st.who)}: ${"give" in st ? "gives " + st.give : st.anim}`;
    if (lane === "sound") return "sound" in st ? SOUNDS[st.sound] || st.sound : MUSIC[st.music] || st.music;
    return "fade" in st ? (st.fade === "out" ? "Fade out" : "Fade in") : "place" in st ? st.place : "shake" in st ? `Shake: ${SHAKES[st.shake] || st.shake}`
      : "rumble" in st ? `Rumble: ${RUMBLES[st.rumble] || st.rumble}` : `Flag ${st.flag}`;
  }
  // (the way the 3D view looks, as a piece's turn: degrees about up, 0 = +Z, as the Link Spot's arrow and the build's anchor)
  const viewFace = () => {
    const cam = editor.scene && editor.scene.three && editor.scene.three.camera;
    if (!cam) return 0;
    cam.updateMatrixWorld(true);
    const e = cam.matrixWorld.elements, fx = -e[8], fz = -e[10];
    return Math.hypot(fx, fz) < 1e-6 ? 0 : Math.round(Math.atan2(fx, fz) * 180 / Math.PI);
  };
  const whoName = (id) => {
    if (String(id || "").startsWith(GAME_WHO)) return gameName(String(id).slice(GAME_WHO.length));
    const p = people.find((x) => x.id === id); return p ? p.name || p.id : id || "?";
  };
  // (a person acts only in a cutscene of their own area: the build leaves out a step whose person stands elsewhere or is gone, oot/cutstudio.py place)
  const sameSet = (a, b) => !a || !b || a === b || a.endsWith("/" + b) || b.endsWith("/" + a);
  const local = () => people.filter((p) => sameSet(p.set, cur && cur.set));
  const whyOut = (lane, st) => {
    if ((lane !== "words" && lane !== "people") || st.who === "navi") return "";
    const p = people.find((x) => x.id === st.who);
    return !p ? "That person is gone: left out when built." : !sameSet(p.set, cur.set) ? `${p.name || p.id} is in another area: left out when built.` : "";
  };

  // ---- the start
  function setStart(v) {
    cur.when = v;
    if (NO_PIECE.includes(v)) cur.on = [];      // (Every time stays: Link entering the area plays it each time he arrives, a flag or a check each time it turns on)
    if (v !== "talk") cur.who = null;
    if (!FLAGGY.includes(v) || (v === "check") !== isCheck(cur.flag)) { cur.flag = null; cur.not = false; }
    if (v === "load") save("Start");
    else if (v === "talk") { if (cur.who) save("Start"); else toast("Pick whose talk starts it."); }
    else if (v === "flag") toast("Type the flag's name: one your people's talks set, or the game's.");
    else if (v === "check") toast("Pick what about Link starts it: his hearts, rupees, age …");
    else if (cur.on.length) save("Start");
    else toast("Pick the objects in the 3D view, then Use selected.");
    paint();
  }
  function useSelection() {
    const picked = editor.selection ? editor.selection() : [];
    if (!picked.length) { toast("Pick the objects that start it in the 3D view first."); return; }
    cur.on = picked;
    save("Start");
    paint();
  }

  // ---- adding and the inspector
  function addTo(lane) {
    const at = Math.round(playhead * 10) / 10;
    if (lane === "camera") {
      const v = changes.shotFromView ? changes.shotFromView() : null;
      if (!v) { toast("No 3D view to take the shot from.", "warn"); return; }
      if (cur.studio.shots.length >= MAX_SHOTS) { toast(`At most ${MAX_SHOTS} shots.`, "warn"); return; }
      edit("Shot", (x) => x.shots.push({ pos: v.pos, at: v.at, fov: v.fov, move: x.shots.length ? "glide" : "cut", time: LIMITS.time[2], hold: LIMITS.hold[2] }));
      sel = { lane, i: cur.studio.shots.length - 1 };
      paint();
      return;
    }
    if (cur.studio[lane].length >= MAX_LANE) { toast(`At most ${MAX_LANE} in a lane.`, "warn"); return; }
    const first = { words: { at, who: "navi", text: "Hey! Listen!" }, link: { at, anim: "EvtSurprise" }, people: local().length ? { at, who: local()[0].id, anim: "Wait" } : null,
      sound: { at, sound: "appear" }, screen: { at, fade: "out" } }[lane];
    if (!first) { toast("No people of your own in this area: add one in NPC Dialogue.", "warn"); return; }
    if (lane === "screen") {      // (a fade out comes with its fade in, so the screen never stays black: the build refuses that)
      edit("Screen", (x) => { x.screen.push(first, { at: at + 1, fade: "in" }); });
    } else edit(LANE_WORDS[lane], (x) => x[lane].push(first));
    const list = cur.studio[lane];
    sel = { lane, i: list.findIndex((x) => x.at === at && JSON.stringify(x).includes(JSON.stringify(first).slice(1, 12))) };
    if (sel.i < 0) sel.i = list.length - 1;
    paint();
  }
  const item = () => (sel ? (sel.lane === "camera" ? cur.studio.shots : cur.studio[sel.lane])[sel.i] || null : null);
  const change = (label, fn) => { const lane = sel.lane, i = sel.i; edit(label, (x) => fn((lane === "camera" ? x.shots : x[lane])[i])); };
  function remove() {
    const lane = sel.lane, i = sel.i;
    edit("Remove", (x) => (lane === "camera" ? x.shots : x[lane]).splice(i, 1));
    sel = null;
    paint();
  }
  function inspector() {
    const st = item();
    if (!st) return [h("div.cs-hint", "Pick a block, or + on a lane. A shot is your 3D view: fly there, then + Camera.")];
    const lane = sel.lane, out = [h("div.cs-ihead", LANE_WORDS[lane], ro() ? null : btn("cs-remove", "Remove", "Take it out", remove, ".danger"))];
    if (lane !== "camera") out.push(field("At", numIn("cs-at", st.at, LIMITS.at, (v) => change("Time", (x) => { x.at = v; }), 0.1, "Seconds from the start")));
    if (lane === "camera") {
      out.push(field("Move", sel_("cs-move", MOVE_WORDS, st.move, (v) => change("Move", (x) => {
        if (v === "fly" && x.move !== "fly") { const d = x.time || LIMITS.time[2], k = (t) => [t, ...x.pos, ...x.at, x.fov]; x.path = [k(0), k(d)]; }
        if (v !== "fly") delete x.path;
        x.move = v;
        if (v === "glide") Object.assign(x, { time: x.time || LIMITS.time[2], ease: x.ease || "smooth", way: x.way || "straight" }); }), "Move")));
      if (st.move === "fly") {
        const on = rec && rec.i === sel.i;
        out.push(field("Length", h("span.cs-value", { "data-k": "cs-rec-time" }, on ? `Recording ${fmt(rec.t)}` : `${fmt(st.time)} · ${st.path.length} points`)));
        out.push(field("Hold", numIn("cs-hold", st.hold, LIMITS.hold, (v) => change("Hold", (x) => { x.hold = v; }), 0.1, "Hold seconds")));
        out.push(h("div.cs-row", ro() ? null : btn("cs-record", on ? "Stop" : "Record", on ? "Stop recording (Esc)" : "Record the 3D view as you fly it, up to 30 s", () => (on ? endRecord(true) : record(sel.i)), on ? ".danger" : ".primary"),
          btn("cs-look", "Look through", "Put the 3D view on the path's start", () => lookThrough(st))));
        out.push(h("div.cs-hint", on ? "Fly the 3D view now. Esc or Stop ends it." : "Press Record, then fly the 3D view: the path is what it sees."));
        return out;
      }
      if (st.move === "glide") {
        out.push(field("Time", numIn("cs-time", st.time, [0.05, LIMITS.time[1]], (v) => change("Glide time", (x) => { x.time = v; }), 0.1, "Glide seconds")));
        out.push(field("Ease", sel_("cs-ease", EASE_WORDS, st.ease, (v) => change("Ease", (x) => { x.ease = v; }), "Ease")));
        out.push(field("Path", sel_("cs-way", WAYS, st.way, (v) => change("Path", (x) => { x.way = v; }), "Path")));
      }
      out.push(field("Hold", numIn("cs-hold", st.hold, LIMITS.hold, (v) => change("Hold", (x) => { x.hold = v; }), 0.1, "Hold seconds")));
      out.push(field("FOV", numIn("cs-fov", st.fov, LIMITS.fov, (v) => change("FOV", (x) => { x.fov = v; }), 1, "Field of view, degrees")));
      out.push(h("div.cs-row", ro() ? null : btn("cs-set-view", "Set to view", "This shot becomes your 3D view", () => { const v = changes.shotFromView && changes.shotFromView(); if (v) change("Set to view", (x) => { x.pos = v.pos; x.at = v.at; x.fov = v.fov; }); }),
        btn("cs-look", "Look through", "Put the 3D view on this shot", () => lookThrough(st))));
    } else if (lane === "words") {
      const who = sel_("cs-who-say", Object.fromEntries([["navi", "Navi"], ...[...local(), ...people.filter((p) => p.id === st.who && !local().includes(p))].map((p) => [p.id, p.name || p.id])]), st.who, (v) => change("Who", (x) => { x.who = v; }), "Who");
      const text = h("textarea.z-input.cs-text", { rows: 3, maxLength: 400, "data-k": "cs-text", "aria-label": "Words", disabled: ro() }, st.text || "");
      text.onchange = () => change("Words", (x) => { x.text = text.value; });
      out.push(field("Who", who), field("Says", text), h("div.cs-hint", "One box. The game waits for the button."));
    } else if (lane === "link") {
      const lk = "walk" in st ? "walk" : "turn" in st ? "turn" : "put" in st ? "put" : "anim";
      const spot = () => (changes.groundFromView && changes.groundFromView()) || (cur.studio.shots[0] ? cur.studio.shots[0].at.slice() : [0, 0, 0]);
      out.push(field("Does", sel_("cs-link-kind", { anim: "Animation", walk: "Walk", turn: "Turn to", put: "Put here" }, lk, (v) => change("Link", (x) => {
        for (const k of ["walk", "speed", "turn", "slow", "put", "face", "anim"]) delete x[k];
        if (v === "walk") { x.walk = spot(); x.speed = 1; }
        else if (v === "turn") { x.turn = spot(); x.slow = false; }
        else if (v === "put") { x.put = spot(); x.face = viewFace(); }
        else x.anim = "EvtSurprise"; }), "Link does")));
      if ("turn" in st) {
        out.push(h("div.cs-row", ro() ? null : btn("cs-turn-here", "Set to view", "Link turns to face where the middle of your view meets the ground", () => { const g = changes.groundFromView && changes.groundFromView(); if (g) change("Turn to", (x) => { x.turn = g; }); else toast("Point the middle of the view at the ground."); })));
        out.push(h("label.cs-check", h("input", { type: "checkbox", checked: !!st.slow, disabled: ro(), "data-k": "cs-slow", onchange: (e) => change("Slow turn", (x) => { x.slow = e.target.checked; }) }), "Slow turn"));
      } else if ("put" in st) {
        out.push(h("div.cs-row", ro() ? null : btn("cs-put-here", "Set to view", "Link stands where the middle of your view meets the ground, facing the way you look", () => { const g = changes.groundFromView && changes.groundFromView(); if (g) change("Put here", (x) => { x.put = g; x.face = viewFace(); }); else toast("Point the middle of the view at the ground."); })));
        out.push(field("Facing", numIn("cs-face", st.face || 0, LIMITS.face, (v) => change("Facing", (x) => { x.face = v; }), 5, "Facing, degrees")));
        out.push(h("div.cs-hint", "Fade out first: the game warps him at once."));
      } else if ("walk" in st) {
        out.push(h("div.cs-row", ro() ? null : btn("cs-walk-here", "Set to view", "Link walks to where the middle of your view meets the ground", () => { const g = changes.groundFromView && changes.groundFromView(); if (g) change("Walk to", (x) => { x.walk = g; }); else toast("Point the middle of the view at the ground."); })));
        out.push(field("Speed", numIn("cs-speed", st.speed || 1, LIMITS.speed, (v) => change("Speed", (x) => { x.speed = v; }), 0.1, "Walk speed")));
      } else out.push(field("Animation", sel_("cs-link-anim", Object.fromEntries(LINK_ANIMS.map((a) => [a, a])), st.anim, (v) => change("Animation", (x) => { x.anim = v; }), "Animation")));
    } else if (lane === "people") {
      out.push(field("Who", sel_("cs-who-act", Object.fromEntries([...local(), ...people.filter((p) => p.id === st.who && !local().includes(p))].map((p) => [p.id, p.name || p.id])), st.who, (v) => change("Who", (x) => { x.who = v; }), "Who")));
      out.push(field("Does", sel_("cs-act-kind", { anim: "Animation", give: "Gives an item" }, "give" in st ? "give" : "anim", (v) => change("Does", (x) => {
        if (v === "give") { delete x.anim; x.give = "Item_Ocarina_Fairy"; } else { delete x.give; x.anim = "Wait"; } }), "Does")));
      const pick = h("select.z-input.cs-select", { "data-k": "give" in st ? "cs-give" : "cs-act-anim", disabled: true }, h("option", { value: st.give || st.anim }, st.give || st.anim));
      const p = people.find((x) => x.id === st.who);
      ("give" in st ? gives().then((l) => l.map((g) => [g.actor, g.label])) : animsOf(p ? p.base : "").then((l) => l.map((a) => [a, a]))).then((l) => {
        if (!pick.isConnected && !insp.contains(pick)) return;
        const v = st.give || st.anim;
        pick.replaceChildren(...l.map(([a, t]) => h("option", { value: a, selected: a === v || null }, t)));
        if (!l.some(([a]) => a === v)) pick.prepend(h("option", { value: v, selected: true }, v));
        pick.disabled = ro();
      });
      pick.onchange = () => change("give" in st ? "Item" : "Animation", (x) => { if ("give" in x) x.give = pick.value; else x.anim = pick.value; });
      out.push(field("give" in st ? "Item" : "Animation", pick));
    } else if (lane === "sound") {
      const opts = Object.fromEntries([...Object.entries(SOUNDS).map(([k, v]) => ["s:" + k, v]), ...Object.entries(MUSIC).map(([k, v]) => ["m:" + k, v])]);
      out.push(field("Plays", sel_("cs-sound", opts, "sound" in st ? "s:" + st.sound : "m:" + st.music, (v) => change("Sound", (x) => { delete x.sound; delete x.music; if (v.startsWith("s:")) x.sound = v.slice(2); else x.music = v.slice(2); }), "Plays")));
    } else {
      const kind = "fade" in st ? "fade" : "place" in st ? "place" : "shake" in st ? "shake" : "rumble" in st ? "rumble" : "flag";
      out.push(field("Does", sel_("cs-screen-kind", { fade: "Fade", place: "Place name", shake: "Shake", rumble: "Pad rumble", flag: "Set a flag" }, kind, (v) => change("Screen", (x) => {
        for (const k of ["fade", "place", "flag", "value", "shake", "rumble", "length"]) delete x[k];
        if (v === "fade") x.fade = "in"; else if (v === "place") x.place = PLACES[0]; else if (v === "shake") x.shake = "medium"; else if (v === "rumble") x.rumble = "thud";
        else { x.flag = "my_flag"; x.value = true; } }), "Screen does")));
      if (kind === "shake") out.push(field("Strength", sel_("cs-shake", SHAKES, st.shake, (v) => change("Shake", (x) => { x.shake = v; }), "Strength")));
      else if (kind === "rumble") {
        out.push(field("Rumble", sel_("cs-rumble", RUMBLES, st.rumble, (v) => change("Rumble", (x) => { x.rumble = v; if (LONG_RUMBLES.includes(v)) x.length = x.length || LIMITS.rumble[2]; else delete x.length; }), "Rumble")));
        if (LONG_RUMBLES.includes(st.rumble)) out.push(field("Length", numIn("cs-rumble-length", st.length || LIMITS.rumble[2], LIMITS.rumble, (v) => change("Length", (x) => { x.length = v; }), 0.1, "Rumble seconds")));
      } else if (kind === "fade") out.push(field("Fade", sel_("cs-fade", { out: "Out (to black)", in: "In (back)" }, st.fade, (v) => change("Fade", (x) => { x.fade = v; }), "Fade")));
      else if (kind === "place") out.push(field("Place", sel_("cs-place", Object.fromEntries(PLACES.map((p) => [p, p.replace(/([a-z])([A-Z])/g, "$1 $2")])), st.place, (v) => change("Place", (x) => { x.place = v; }), "Place")));
      else {
        const f = h("input.z-input.cs-flag", { value: st.flag, maxLength: 96, "data-k": "cs-flag", "aria-label": "Flag", disabled: ro() });
        f.onchange = () => { const v = f.value.trim().replace(/\s+/g, "_"); if (FLAG_RE.test(v)) change("Flag", (x) => { x.flag = v; }); else toast("A flag name is letters, digits and _ only.", "warn"); };
        out.push(field("Flag", f), field("Value", sel_("cs-flag-value", { true: "On", false: "Off" }, String(st.value !== false), (v) => change("Value", (x) => { x.value = v === "true"; }), "Value")),
          h("div.cs-hint", "A name of your own: your people's talks can ask it."));
      }
    }
    return out;
  }
  // ---- recording a Fly path: the 3D view sampled FLY_RATE times a second while the user flies it (a timer only while recording), then its
  // points thinned to what changes the path (2 cm, 0.2 degrees) and saved as the shot's path, one undo step
  let rec = null;      // {i, keys, t0, t, timer}
  function record(i) {
    const cam = editor.scene && editor.scene.three && editor.scene.three.camera;
    if (!cam || ro()) return;
    if (playing) stop();
    rec = { i, keys: [], t0: performance.now(), t: 0, timer: 0 };
    // (a timer FLY_RATE times a second, not the frame loop: it runs as often as it needs to and keeps going with the pane hidden; t from the clock)
    const sample = () => {
      if (!rec) return;
      const t = rec.keys.length ? Math.min(LIMITS.time[1], (performance.now() - rec.t0) / 1000) : 0;
      if (rec.keys.length && t < rec.keys[rec.keys.length - 1][0] + 1 / 60) return;
      rec.t = t;
      cam.updateMatrixWorld();
      const e = cam.matrixWorld.elements, n = Math.hypot(e[8], e[9], e[10]) || 1, r = (v) => Math.round(v * 1000) / 1000;
      const p = [e[12], e[13], e[14]], f = [-e[8] / n, -e[9] / n, -e[10] / n];
      rec.keys.push([r(t), ...p.map(r), ...p.map((v, k) => r(v + f[k] * LOOK)), Math.round(cam.fov * 10) / 10]);
      const lab = insp && insp.querySelector('[data-k="cs-rec-time"]');
      if (lab) lab.textContent = `Recording ${fmt(t)}`;
      if (t >= LIMITS.time[1] || rec.keys.length >= MAX_KEYS) endRecord(true);
    };
    sample();
    rec.timer = setInterval(sample, 1000 / FLY_RATE);
    if (document.activeElement && el.contains(document.activeElement)) document.activeElement.blur();      // (the keys fly the view, not the button)
    paint();
  }
  function endRecord(keep) {
    if (!rec) return;
    const r = rec;
    rec = null;
    clearInterval(r.timer);
    if (keep && cur) {
      const path = thin(r.keys);
      if (path.length < 2 || path[path.length - 1][0] < 0.1) toast("Too short: fly for a moment while it records.", "warn");
      else edit("Fly path", (x) => { const sh = x.shots[r.i]; if (sh) { sh.move = "fly"; sh.path = path; } });
    }
    paint();
  }
  function lookThrough(st) {
    const d = [st.at[0] - st.pos[0], st.at[1] - st.pos[1], st.at[2] - st.pos[2]], n = Math.hypot(...d) || 1;
    const yaw = Math.atan2(-d[0], -d[2]), pitch = Math.asin(Math.max(-1, Math.min(1, d[1] / n)));
    const cam = editor.scene && editor.scene.three && editor.scene.three.camera;
    if (!cam || !editor.camera || !editor.camera.turn) return;
    cam.position.set(st.pos[0], st.pos[1], st.pos[2]);
    editor.camera.turn(yaw, pitch);
  }

  // ---- the preview: the camera as the game moves it, from the playhead (words and walks timed roughly: the game waits for the real thing)
  const pose = { p: [0, 0, 0], at: [0, 0, 0], fov: 50 };
  function play() {
    if (!cur || playing || rec || !editor.camera || !editor.camera.drive) return;
    const cam = editor.scene && editor.scene.three && editor.scene.three.camera;
    if (!cam) return;
    cam.updateMatrixWorld();
    const e = cam.matrixWorld.elements, f = [-e[8], -e[9], -e[10]];
    const from = { p: [cam.position.x, cam.position.y, cam.position.z], at: [cam.position.x + f[0] * 10, cam.position.y + f[1] * 10, cam.position.z + f[2] * 10], fov: cam.fov };
    const s = cur.studio, poses = posesOf(s), len = length(s), back = { pos: cam.position.clone(), yaw: editor.camera.yaw, pitch: editor.camera.pitch, fov: cam.fov };
    const wt = laneTimes(s, "words"), st_ = laneTimes(s, "screen");
    let t = playhead >= len.end ? 0 : playhead, lastWords = -1, lastPlace = -1, lastBlack = -1;
    const words = h("div.cs-words", { hidden: true }), fade = h("div.cs-fade"), card = h("div.cs-card", { hidden: true });
    over.replaceChildren(fade, card, words);
    over.hidden = false;
    playing = { back, stop: () => {} };
    editor.camera.drive((dt) => {
      if (covered()) { stop(); return false; }      // (a page over the view: the preview stops, the view is put back)
      t += dt;
      if (t >= len.end) { stop(); return false; }
      poseAt(s, poses, t, from, pose, len);
      cam.position.set(pose.p[0], pose.p[1], pose.p[2]);
      cam.lookAt(pose.at[0], pose.at[1], pose.at[2]);
      if (Math.abs(cam.fov - pose.fov) > 1e-3) { cam.fov = pose.fov; cam.updateProjectionMatrix(); }
      if (head) head.style.transform = `translateX(${LANE_HEAD + t * PX}px)`;
      // the words box, the black, the place card: changed only when what shows changes
      // (plain loops: nothing made each frame)
      let wi = -1, pi = -1, black = 0;
      for (let i = 0; i < wt.length; i++) if (t >= wt[i].start && t < wt[i].end) { wi = i; break; }
      for (let i = 0; i < st_.length; i++) {
        const st = s.screen[i], x = st_[i];
        if (t < x.start) break;
        if (st.fade === "out") black = Math.min(1, (t - x.start) / ROUGH.fade); else if (st.fade === "in") black = Math.max(0, 1 - (t - x.start) / ROUGH.fade);
        else if (st.place && t < x.end) pi = i;
      }
      if (wi !== lastWords) { lastWords = wi; const st = s.words[wi]; words.hidden = !st; if (st) words.replaceChildren(h("b", st.who === "navi" ? "Navi" : whoName(st.who)), h("span", String(st.text).replace(/\{[^}]*\}/g, ""))); }
      if (black !== lastBlack) { lastBlack = black; fade.style.opacity = black; }
      if (pi !== lastPlace) { lastPlace = pi; card.hidden = pi < 0; if (pi >= 0) card.textContent = s.screen[pi].place.replace(/([a-z])([A-Z])/g, "$1 $2"); }
      return true;
    });
    paint();
  }
  function stop() {
    if (!playing) return;
    const { back } = playing;
    playing = null;
    if (editor.camera && editor.camera.drive) editor.camera.drive(null);
    const cam = editor.scene && editor.scene.three && editor.scene.three.camera;
    if (cam) { cam.position.copy(back.pos); if (cam.fov !== back.fov) { cam.fov = back.fov; cam.updateProjectionMatrix(); } }
    if (editor.camera && editor.camera.turn) editor.camera.turn(back.yaw, back.pitch);
    if (over) { over.hidden = true; over.replaceChildren(); }
    paint();
  }

  // ---- the store changed (an undo, another panel): the working copy again from it
  if (changes.on) offs.push(changes.on("changes:updated", () => {
    if (!isOpen() || !cur.id) return;
    if (el.contains(document.activeElement) && /^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) return;
    const c = load(cur.id);
    if (!c) { close(); return; }
    // (people added, renamed, moved or removed in NPC Dialogue: the pickers and the marks follow)
    const ppl = changes.characters ? changes.characters() : [];
    const pKey = (l) => l.map((p) => `${p.id}${p.name || ""}${p.set || ""}`).join("");
    const peopleMoved = pKey(ppl) !== pKey(people);
    people = ppl;
    // (the store's own version against what the strip last saved: a start still being picked stays as it is)
    if (JSON.stringify([c.studio, c.kept]) !== JSON.stringify([cur.studio, cur.kept])) { cur = startOk(cur) || JSON.stringify(c.kept) !== JSON.stringify(cur.kept) ? c : { ...c, when: cur.when, on: cur.on, who: cur.who, flag: cur.flag, not: cur.not }; if (sel && !item()) sel = null; paint(); }
    else if (peopleMoved) paint();
  }));
  // (another area opened: this cutscene is that area's no more)
  if (editor.on) { const off = editor.on("layout:loaded", () => { if (isOpen()) close(); }); if (typeof off === "function") offs.push(off); }
  const store_ = changes.store;
  if (store_) { store_.whoLabel = (who) => whoName(who); offs.push(() => { if (store_.whoLabel) delete store_.whoLabel; }); }
  const onKey = (e) => { if (e.key !== "Escape") return; if (rec) { endRecord(true); e.preventDefault(); } else if (playing) { stop(); e.preventDefault(); } };
  addEventListener("keydown", onKey);
  offs.push(() => removeEventListener("keydown", onKey));

  const api = { open, close, play, stop, get isOpen() { return isOpen(); }, get current() { return cur ? JSON.parse(JSON.stringify(cur)) : null; }, get playing() { return !!playing; }, get recording() { return !!rec; },
    get el() { return el; }, select: (lane, i) => { sel = { lane, i }; paint(); }, at: (t) => { playhead = Math.max(0, +t || 0); placeHead(); },
    dispose() { close(); for (const o of offs) { try { o(); } catch (e) { /* */ } } if (el) el.remove(); if (over) over.remove(); } };
  return api;
}
